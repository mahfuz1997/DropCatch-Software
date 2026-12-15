"""Registrar adapter interface.

Every adapter turns a registrar's API answer into one of five outcomes so the
race table can show them side by side: caught, taken, rate_limited, error, timeout.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass

import httpx

CAUGHT = "caught"
TAKEN = "taken"
RATE_LIMITED = "rate_limited"
ERROR = "error"
TIMEOUT = "timeout"

_TAKEN_RE = re.compile(
    r"not.?available|unavailable|already (?:registered|exists)|exists|is taken|"
    r"\btaken\b|not free|registered|object exists|cause_exist|2302", re.I)
_RATE_RE = re.compile(r"rate.?limit|too many|throttl|slow down|quota|\b429\b|exceeded", re.I)


@dataclass
class RegisterResult:
    status: str
    message: str = ""
    error_code: str = ""
    http_status: int | None = None
    price: float | None = None

    @property
    def ok(self) -> bool:
        return self.status == CAUGHT


@dataclass
class CheckResult:
    available: bool | None  # None = the check itself failed
    price: float | None = None
    currency: str = "USD"
    premium: bool = False
    message: str = ""


@dataclass
class Field:
    name: str
    label: str
    secret: bool = False
    kind: str = "text"  # text | bool | number
    required: bool = True
    default: object = None
    help: str = ""


COUPON_FIELDS = [
    Field("coupon", "Default coupon / promo code", required=False, default="",
          help="optional, e.g. SAVE10"),
    Field("coupon_fallback", "If the coupon is refused, register at the normal price", kind="bool",
          required=False, default=True,
          help="Off: a refused coupon means no purchase, so the attempt fails instead."),
]
_COUPON_RE = re.compile(r"coupon|promo", re.I)

CONTACT_FIELDS = [
    "first_name", "last_name", "organization", "email", "phone",
    "address1", "address2", "city", "state", "postal_code", "country",
]


def classify_failure(message: str, error_code: str = "", http_status: int | None = None) -> str:
    text = f"{message} {error_code}"
    if http_status == 429 or _RATE_RE.search(text):
        return RATE_LIMITED
    if _TAKEN_RE.search(text):
        return TAKEN
    return ERROR


class Registrar(ABC):
    key: str = "base"
    label: str = "Base"
    protocol: str = ""
    rate_note: str = ""
    fields: list[Field] = []
    needs_contact: bool = False
    max_in_flight: int | None = None  # registrar-imposed cap on concurrent requests
    supports_coupon: bool = False  # the API takes a coupon/promo code on registration (add COUPON_FIELDS)

    def __init__(self, contact: dict | None = None, client: httpx.AsyncClient | None = None,
                 timeout: float = 15.0, **config):
        self.contact = contact or {}
        for f in self.fields:
            if f.name not in config or config[f.name] in (None, ""):
                if f.required and f.default is None:
                    raise ValueError(f"{self.label}: '{f.label}' is required")
                config[f.name] = f.default
        self.config = config
        self.client = client or httpx.AsyncClient(timeout=timeout)
        self._refused_coupons: set[str] = set()

    @classmethod
    def describe(cls) -> dict:
        return {
            "key": cls.key, "label": cls.label, "protocol": cls.protocol,
            "rate_note": cls.rate_note, "needs_contact": cls.needs_contact,
            "supports_coupon": cls.supports_coupon,
            "fields": [asdict(f) for f in cls.fields],
        }

    def c(self, name: str, default: str = "") -> str:
        """A contact value."""
        return str(self.contact.get(name) or default)

    async def aclose(self) -> None:
        await self.client.aclose()

    @abstractmethod
    async def _check(self, domain: str) -> CheckResult: ...

    @abstractmethod
    async def _register(self, domain: str, years: int, coupon: str = "") -> RegisterResult:
        """Register `domain`. Adapters with supports_coupon apply `coupon` when it isn't empty."""

    async def check(self, domain: str) -> CheckResult:
        try:
            return await self._check(domain)
        except httpx.TimeoutException:
            return CheckResult(None, message="timeout")
        except Exception as e:  # noqa: BLE001 - a broken check must never look like "available"
            return CheckResult(None, message=f"{type(e).__name__}: {e}")

    async def register(self, domain: str, years: int = 1, coupon: str | None = None) -> RegisterResult:
        """Never raises. `coupon` overrides the account's default coupon; "" means none.

        If the registrar refuses the coupon, the attempt is retried at once without it (unless the
        account says not to), and that code isn't sent again by this adapter instance."""
        code = self.coupon_for(coupon)
        fallback = self.config.get("coupon_fallback", True) not in (False, "false", "0", 0)
        if code in self._refused_coupons:
            if not fallback:
                return RegisterResult(ERROR, f"coupon {code} was refused earlier; not buying without it",
                                      "COUPON_REFUSED")
            code = ""
        res = await self._safe_register(domain, years, code)
        if code and res.status != CAUGHT and _COUPON_RE.search(f"{res.message} {res.error_code}"):
            self._refused_coupons.add(code)
            if not fallback:
                return RegisterResult(ERROR, f"coupon {code} refused, not buying without it: {res.message}",
                                      "COUPON_REFUSED", res.http_status)
            res = await self._safe_register(domain, years, "")
            res.message = f"coupon {code} refused, tried the normal price: {res.message}"
        elif code:
            res.message = f"with coupon {code}: {res.message}"
        return res

    def coupon_for(self, coupon: str | None) -> str:
        if not self.supports_coupon:
            return ""
        code = self.config.get("coupon") or "" if coupon is None or coupon == "" else coupon
        return str(code).strip()

    async def _safe_register(self, domain: str, years: int, coupon: str) -> RegisterResult:
        try:
            return await self._register(domain, years, coupon)
        except httpx.TimeoutException:
            return RegisterResult(TIMEOUT, "request timed out", "ETIMEDOUT", 504)
        except httpx.HTTPError as e:
            return RegisterResult(ERROR, f"{type(e).__name__}: {e}", "HTTP_ERROR")
        except Exception as e:  # noqa: BLE001
            return RegisterResult(ERROR, f"{type(e).__name__}: {e}", "EXCEPTION")

    @staticmethod
    def fail(message: str, error_code: str = "", http_status: int | None = None) -> RegisterResult:
        return RegisterResult(classify_failure(message, error_code, http_status), message,
                              str(error_code), http_status)

    @staticmethod
    def split(domain: str) -> tuple[str, str]:
        sld, _, tld = domain.partition(".")
        return sld, tld


def json_or_text(r: httpx.Response):
    try:
        return r.json()
    except ValueError:
        return {"_text": r.text[:500]}


__all__ = [
    "CAUGHT", "TAKEN", "RATE_LIMITED", "ERROR", "TIMEOUT", "CONTACT_FIELDS", "COUPON_FIELDS",
    "RegisterResult", "CheckResult", "Field", "Registrar", "classify_failure", "json_or_text",
]
