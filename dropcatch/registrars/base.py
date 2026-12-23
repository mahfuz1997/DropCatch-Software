"""Registrar adapter interface.

Every adapter turns a registrar's API answer into one of five outcomes so the
race table can show them side by side: caught, taken, rate_limited, error, timeout.
"""

from __future__ import annotations

import asyncio
import re
import secrets
import time
import uuid
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass

import httpx

CAUGHT = "caught"
TAKEN = "taken"
RATE_LIMITED = "rate_limited"
ERROR = "error"
TIMEOUT = "timeout"

_TAKEN_RE = re.compile(
    r"not.?available|unavailable|already (?:registered|exists)|exists|is taken|"
    r"\btaken\b|not free|(?<!not )(?<!not yet )registered|object exists|cause_exist|2302", re.I)
_RATE_RE = re.compile(r"rate.?limit|too many|throttl|slow down|quota|\b429\b|exceeded|system.?busy|"
                      r"at a time|still processing|multiple connections", re.I)
# Something only you can fix at the registrar. Checked first: "monthly spend limit exceeded" is not a
# rate limit, and "IP is not registered" is not a taken name.
_ACCOUNT_RE = re.compile(
    r"insufficient|not enough|(?:low|account) (?:balance|funds?|credit)|spend.?limit|payment|billing|"
    r"domainlimitexceeded|invalid (?:api.?)?(?:key|token|user|contact|password)|unauthori[sz]ed|unauthenticated|"
    r"forbidden|whitelist|allow.?list|not verified|verify your|access denied|(?:pric\w+|cost)\b.{0,30}"
    r"(?:match|incorrect|unavailable)", re.I)
_DOWN_RE = re.compile(r"service (?:is )?(?:temporarily )?unavailable|try again later|temporarily|"
                      r"not responding|internal (?:server|system) error|bad gateway", re.I)

FOLLOW_EVERY = 2.0    # seconds between looks at an order the registrar accepted but hasn't finished
FOLLOW_FOR = 90.0     # how long one attempt waits for it; the next attempt picks up the same order
ORDER_MEMORY = 6 * 3600.0
SPEED = 1.0           # tests shorten the waits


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
    if http_status == 429:
        return RATE_LIMITED
    if http_status in (401, 402) or _ACCOUNT_RE.search(text):
        return ERROR
    if (http_status or 0) >= 500 or _DOWN_RE.search(text):
        return TIMEOUT  # the registrar is having trouble, not you: worth trying again
    if _RATE_RE.search(text):
        return RATE_LIMITED
    if _TAKEN_RE.search(text):
        return TAKEN
    return ERROR


def contact_problems(contact: dict) -> list[str]:
    """What a registrar would refuse in the Settings contact."""
    out = [f"{f.replace('_', ' ')} is empty" for f in
           ("first_name", "last_name", "email", "phone", "address1", "city", "postal_code", "country")
           if not str(contact.get(f) or "").strip()]
    phone, country = str(contact.get("phone") or "").strip(), str(contact.get("country") or "").strip()
    if phone and not re.fullmatch(r"\+\d{1,3}\.\d{4,14}", phone):
        out.append(f"phone {phone!r} must look like +1.5555550100 (country code, a dot, then digits only)")
    if country and not re.fullmatch(r"[A-Za-z]{2}", country):
        out.append(f"country {country!r} must be a two-letter code such as US")
    if country.upper() in ("US", "CA", "AU") and not str(contact.get("state") or "").strip():
        out.append(f"state is empty (needed for {country.upper()})")
    email = str(contact.get("email") or "").strip()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        out.append(f"email {email!r} doesn't look right")
    return out


def dig(data, *words: str) -> float | None:
    """The first number stored under a key containing one of `words`, anywhere in an API answer."""
    if isinstance(data, dict):
        for k, v in data.items():
            if any(w in str(k).lower() for w in words):
                n = number(v)
                if n is not None:
                    return n
        for v in data.values():
            n = dig(v, *words)
            if n is not None:
                return n
    elif isinstance(data, list):
        for v in data:
            n = dig(v, *words)
            if n is not None:
                return n
    return None


def number(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"-?\d[\d,]*(?:\.\d+)?", v)
        return float(m.group(0).replace(",", "")) if m else None
    return None


@dataclass
class Note:
    """One line of the go-live check."""
    level: str  # ok | warn | fail
    text: str


Poll = Callable[[], Awaitable["RegisterResult | None"]]


class Registrar(ABC):
    key: str = "base"
    label: str = "Base"
    protocol: str = ""
    rate_note: str = ""
    fields: list[Field] = []
    needs_contact: bool = False
    max_in_flight: int | None = None  # registrar-imposed cap on concurrent requests
    min_gap: float = 0.0  # seconds between registration requests that keep a race inside the published limit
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
        self.contact = {k: v.strip() if isinstance(v, str) else v for k, v in self.contact.items()}
        self.following: dict[str, int] = {}               # orders being waited on right now
        self._orders: dict[str, tuple[float, Poll]] = {}  # accepted orders that hadn't finished when we stopped waiting
        self._unsure: set[str] = set()                    # names whose request got no answer: it may have gone through
        self._idem: dict[str, str] = {}

    @classmethod
    def describe(cls) -> dict:
        return {
            "key": cls.key, "label": cls.label, "protocol": cls.protocol,
            "rate_note": cls.rate_note, "needs_contact": cls.needs_contact,
            "supports_coupon": cls.supports_coupon, "sets_ns": cls.sets_ns, "lists_sale": cls.lists_sale,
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

    async def _owned(self, domain: str) -> bool | None:
        """Is the name in this account? None when the adapter can't tell."""
        return None

    # ---- selling: only ever called by a button you press
    sets_ns = False    # set_nameservers() is written for this registrar
    lists_sale = ""    # name of its own marketplace, where list_for_sale() is written

    async def _nameservers(self, domain: str, hosts: list[str]) -> str:
        """Set them. Returns "" or what the registrar said against it."""
        raise NotImplementedError

    async def _list_sale(self, domain: str, price: float, floor: float | None) -> str:
        raise NotImplementedError

    async def _tell(self, job) -> tuple[bool, str]:
        try:
            why = await job
        except httpx.HTTPError as e:
            return False, f"{self.label} didn't answer ({type(e).__name__}): look at the name there before trying again"
        except Exception as e:  # noqa: BLE001
            return False, f"{type(e).__name__}: {e}"
        return not why, why

    async def set_nameservers(self, domain: str, hosts: list[str]) -> tuple[bool, str]:
        return await self._tell(self._nameservers(domain, hosts))

    async def list_for_sale(self, domain: str, price: float, floor: float | None = None) -> tuple[bool, str]:
        return await self._tell(self._list_sale(domain, price, floor))

    async def _ready(self) -> list[Note]:
        """Read-only checks of the account: credentials, balance, contact IDs. Must never buy."""
        return []

    async def ready(self) -> list[Note]:
        """Everything worth knowing before spending real money. Never raises and never buys."""
        notes = []
        if any(self.config.get(k) for k in ("ote", "test", "sandbox")):
            notes.append(Note("warn", "This account uses the test environment: names aren't really registered"))
        if self.needs_contact:
            bad = contact_problems(self.contact)
            notes += [Note("fail", f"Settings contact: {b}") for b in bad] or [Note("ok", "Contact details are complete")]
        try:
            notes += await asyncio.wait_for(self._ready(), 45)
        except (httpx.TimeoutException, asyncio.TimeoutError):
            notes.append(Note("fail", f"{self.label} didn't answer in time"))
        except Exception as e:  # noqa: BLE001
            notes.append(Note("fail", f"{e}" if isinstance(e, (RuntimeError, ValueError)) else f"{type(e).__name__}: {e}"))
        for n in notes:
            n.text = re.sub(r"\.\.(?= |$)", ".", n.text)
        return notes

    @staticmethod
    def balance_note(amount: float | None, currency: str = "USD") -> list[Note]:
        if amount is None:
            return [Note("warn", "Connected, but the balance couldn't be read")]
        money = f"{amount:,.2f} {currency}"
        if amount <= 0:
            return [Note("fail", f"Balance is {money}: add funds, or no order will go through")]
        if amount < 15:
            return [Note("warn", f"Balance is {money}: enough for one cheap name at most")]
        return [Note("ok", f"Balance is {money}")]

    @staticmethod
    def spare_name() -> str:
        """A name nobody owns, for free quotes and rehearsals."""
        return f"dropcatch-check-{secrets.token_hex(6)}.com"

    def idem(self, domain: str) -> str:
        """An idempotency key that stays the same until the registrar answers, so a retry after a
        lost answer can't buy twice."""
        return self._idem.setdefault(domain, str(uuid.uuid4()))

    async def follow(self, domain: str, poll: Poll, what: str = "order", every: float | None = None) -> RegisterResult:
        """Wait for an accepted order to finish. `poll` returns the final result, or None while pending.

        "Accepted" isn't "registered": a name is only reported caught when the registrar says so. If the
        order is still open when we stop waiting, the next register() for the name resumes it instead of
        ordering again."""
        self.following[domain] = self.following.get(domain, 0) + 1
        self._orders.setdefault(domain, (time.monotonic(), poll))
        every, end = FOLLOW_EVERY if every is None else every, time.monotonic() + FOLLOW_FOR * SPEED
        problem = ""
        try:
            while True:
                try:
                    res = await poll()
                    if res is not None:
                        self._orders.pop(domain, None)
                        return res
                except Exception as e:  # noqa: BLE001 - one failed look says nothing about the order
                    problem = f"; last look failed: {type(e).__name__}"
                if time.monotonic() >= end:
                    return RegisterResult(TIMEOUT, f"{self.label} accepted the {what} and is still processing it"
                                          f"{problem}. It will be looked at again, not ordered twice", "PENDING", 202)
                await asyncio.sleep(every * SPEED)
        finally:
            self.following[domain] -= 1
            if not self.following[domain]:
                del self.following[domain]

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
        if domain in self.following:
            return RegisterResult(TIMEOUT, f"an order for this name is already open at {self.label}", "PENDING", 202)
        started, poll = self._orders.get(domain, (0.0, None))
        if poll and time.monotonic() - started < ORDER_MEMORY:
            return await self.follow(domain, poll)
        self._orders.pop(domain, None)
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
            res = await self._register(domain, years, coupon)
            self._idem.pop(domain, None)
            if res.status == TAKEN and domain in self._unsure:
                # An earlier request got no answer, and now the name is gone. It may be yours.
                try:
                    mine = await self._owned(domain)
                except Exception:  # noqa: BLE001
                    mine = None
                if mine:
                    res = RegisterResult(CAUGHT, "registered (an earlier request got no answer; "
                                         "the name is in your account)", "", res.http_status)
                elif mine is False:
                    self._unsure.discard(domain)
            if res.status == CAUGHT:
                self._unsure.discard(domain)
            elif res.status == TIMEOUT and res.error_code != "PENDING":
                self._unsure.add(domain)
            return res
        except (httpx.TimeoutException, asyncio.TimeoutError):
            self._unsure.add(domain)
            return RegisterResult(TIMEOUT, "request timed out", "ETIMEDOUT", 504)
        except (httpx.TransportError, OSError, EOFError) as e:
            self._unsure.add(domain)
            return RegisterResult(TIMEOUT, f"connection problem: {type(e).__name__}: {e}", "HTTP_ERROR")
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


def json_or_text(r: httpx.Response) -> dict:
    try:
        d = r.json()
    except ValueError:
        text = r.text
        if text.lstrip()[:1] == "<":  # a web page, e.g. "503 Service Unavailable": keep its words
            text = " ".join(re.sub(r"(?is)<(style|script|title)\b.*?</\1>|<[^>]*>", " ", text).split())
        return {"_text": text[:500]}
    return d if isinstance(d, dict) else {"_list": d} if isinstance(d, list) else {"_text": str(d)}


__all__ = [
    "CAUGHT", "TAKEN", "RATE_LIMITED", "ERROR", "TIMEOUT", "CONTACT_FIELDS", "COUPON_FIELDS",
    "RegisterResult", "CheckResult", "Field", "Note", "contact_problems", "dig", "number", "Registrar", "classify_failure", "json_or_text",
]
