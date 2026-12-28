"""Registrar adapter interface.

Every adapter turns a registrar's API answer into one of five outcomes so the
race table can show them side by side: caught, taken, rate_limited, error, timeout.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import time
import uuid
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

import httpx

from .. import ready
from ..proxy import FLAG, why

log = logging.getLogger("dropcatch.registrars")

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
_BLOCKED_RE = re.compile(r"suspend|\bblocked\b|\bbanned\b|account.{0,20}(?:disabled|locked|closed|inactive)", re.I)
_DOWN_RE = re.compile(r"service (?:is )?(?:temporarily )?unavailable|try again later|temporarily|"
                      r"not responding|internal (?:server|system) error|bad gateway", re.I)

FOLLOW_EVERY = 2.0    # seconds between looks at an order the registrar accepted but hasn't finished
FOLLOW_FOR = 90.0     # how long one attempt waits for it; the next attempt picks up the same order
ORDER_MEMORY = 6 * 3600.0
MAX_PAGES = 200
WARM_FOR = 15.0       # seconds an early connection is good for
SPEED = 1.0           # tests shorten the waits


@dataclass
class RegisterResult:
    status: str
    message: str = ""
    error_code: str = ""
    http_status: int | None = None
    price: float | None = None
    waited: bool = field(default=False, compare=False, repr=False)  # it is about an accepted order, some time later
    no_coupon: str = field(default="", compare=False, repr=False)  # why your coupon did not count for this order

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
    renewal: float | None = None  # what each further year costs, where the registrar says so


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
COUPON_MEMORY = 3600.0  # seconds a refused code is left out for names of the same extension, so a race loses no time on it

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


def account_trouble(res: "RegisterResult") -> bool:
    """Refused for a reason that lies with the account (no money, blocked, a bad key), not with the name."""
    if res.status != ERROR or res.error_code in ("PENDING", "COUPON_REFUSED"):
        return False
    text = f"{res.message} {res.error_code}"
    return res.http_status in (401, 402, 403) or bool(_ACCOUNT_RE.search(text) or _BLOCKED_RE.search(text))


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


_NAME_KEYS = ("domain", "domainname", "domain_name", "fqdn", "name")
_ENDS_KEYS = ("expires", "expiredate", "expirationdate", "expiration_date", "expiration", "expires_at", "expiresat", "expirydate", "expiry", "exdate",
              "registry_ends_at", "expiration-date")
_MADE_KEYS = ("createdat", "createdate", "created", "registrationdate", "registration_date", "registration", "created_at", "createddate", "crdate",
              "registry_created_at", "creation_date")


def when(v) -> str | None:
    """A date in any of the ways registrars write one, as an ISO time in UTC."""
    if v in (None, "", 0, "0") or isinstance(v, bool):
        return None
    text = str(v).strip()
    try:
        if re.fullmatch(r"\d{9,13}(\.\d+)?", text):
            n = float(text)
            d = datetime.fromtimestamp(n / 1000 if n > 1e11 else n, timezone.utc)
        elif m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4}).*", text):
            d = datetime(int(m[3]), int(m[1]), int(m[2]), tzinfo=timezone.utc)
        elif m := re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", text):
            d = datetime(int(m[1]), int(m[2]), int(m[3]), tzinfo=timezone.utc)
        else:
            d = datetime.fromisoformat(text.replace("Z", "+00:00").replace(" UTC", ""))
            d = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None
    return d.astimezone(timezone.utc).isoformat()


def owned_rows(items) -> list[dict]:
    """[{"domain", "expires", "registered"}] from the entries of a registrar's list of your names."""
    out = []
    for x in items if isinstance(items, list) else [items]:
        if isinstance(x, str):
            x = {"domain": x}
        if not isinstance(x, dict):
            continue
        low = {str(k).lower(): v for k, v in x.items()}
        low |= {str(k).lower(): v for sub in ("dates",) for k, v in (low.get(sub) or {}).items() if isinstance(low.get(sub), dict)}
        name = next((str(low[k]) for k in _NAME_KEYS if isinstance(low.get(k), str) and "." in low[k]), "").strip().lower().rstrip(".")
        if name:
            out.append({"domain": name, "expires": next((d for k in _ENDS_KEYS if (d := when(low.get(k)))), None),
                        "registered": next((d for k in _MADE_KEYS if (d := when(low.get(k)))), None)})
    return out


@dataclass
class Note:
    """One line of the go-live check."""
    level: str  # ok | warn | fail
    text: str
    link: str = ""        # the page that fixes it
    unsure: bool = False  # no answer came, which says nothing about the account itself


Poll = Callable[[], Awaitable["RegisterResult | None"]]


PROXY_FIELD = Field(FLAG, "Use my proxy", kind="bool", required=False, default=False,
                    help="Sends this account's requests through the proxy set up on the accounts page. For a registrar that "
                    "doesn't answer on your normal connection, or that only accepts a fixed address.")


class Registrar(ABC):
    key: str = "base"
    label: str = "Base"
    protocol: str = ""
    rate_note: str = ""
    fields: list[Field] = []
    needs_contact: bool = False
    max_in_flight: int | None = None  # registrar-imposed cap on concurrent requests
    min_gap: float = 0.0  # seconds between registration requests that keep a race inside the published limit
    check_gap: float = 0.0  # seconds between questions about names, where an account allows far fewer of those than orders
    homes: tuple[str, ...] = ()  # where its API is; the second one is its test system
    takes_proxy: bool = True
    hangs_up: bool = False  # closes the connection after every answer: the next one is opened ahead (ready.py)
    supports_coupon: bool = False  # the API takes a coupon/promo code on registration (add COUPON_FIELDS)

    def __init__(self, contact: dict | None = None, client: httpx.AsyncClient | None = None,
                 timeout: float = 15.0, proxy: str | None = None, **config):
        self.contact = contact or {}
        self.via = proxy if self.takes_proxy else None
        for f in self.fields:
            if f.name not in config or config[f.name] in (None, ""):
                if f.required and f.default is None:
                    raise ValueError(f"{self.label}: '{f.label}' is required")
                config[f.name] = f.default
        self.config = config
        self.client = client or ready.client(self.via, timeout, self.lanes(config) if self.hangs_up else 0)
        self._warmed = -1e9
        self._refused_coupons: dict[tuple[str, str], tuple[float, str]] = {}  # (code, extension) -> (when, what the registrar said)
        self.contact = {k: v.strip() if isinstance(v, str) else v for k, v in self.contact.items()}
        self.following: dict[str, int] = {}               # orders being waited on right now
        self._orders: dict[str, tuple[float, Poll]] = {}  # accepted orders that hadn't finished when we stopped waiting
        self._unsure: set[str] = set()                    # names whose request got no answer: it may have gone through
        self._idem: dict[str, str] = {}
        self._took: deque[float] = deque(maxlen=7)
        self.took = 0.0   # seconds an answer to a refused order usually takes
        self.swing = 0.0  # and how much that differs, leaving out the odd one
        self.racing = 0  # names that race through it right now

    @classmethod
    def describe(cls) -> dict:
        return {
            "key": cls.key, "label": cls.label, "protocol": cls.protocol,
            "rate_note": cls.rate_note, "needs_contact": cls.needs_contact,
            "supports_coupon": cls.supports_coupon, "sets_ns": cls.sets_ns, "lists_sale": cls.lists_sale,
            "lists_names": cls._names is not Registrar._names,
            "fields": [asdict(f) for f in cls.all_fields()],
        }

    @classmethod
    def all_fields(cls) -> list[Field]:
        return [*cls.fields, *([PROXY_FIELD] if cls.takes_proxy else [])]

    def c(self, name: str, default: str = "") -> str:
        """A contact value."""
        return str(self.contact.get(name) or default)

    async def aclose(self) -> None:
        await self.client.aclose()

    # ---- ready before the drop
    def keep(self, n: int = 1) -> None:
        """Have this many spare connections open for the next minute, so that no request of a race waits for a new one."""
        if self.home() and (ahead := ready.ahead(self.client)):
            u = httpx.URL(self.home())
            ahead.keep(u.host, u.port or 443, self.lanes(self.config) if self.hangs_up else n)

    async def warm(self, n: int = 2) -> bool:
        """Open the connections and sign in now, so a race's first request doesn't wait for that. Nothing is asked or bought.
        True when the registrar answered."""
        self.keep(n)
        if time.monotonic() - self._warmed < WARM_FOR:
            return True
        self._warmed = time.monotonic()
        try:
            await asyncio.wait_for(self._warm(n), 10)
            return True
        except Exception as e:  # noqa: BLE001 - only a head start: the race itself says what is wrong
            log.info("%s: no early connection: %s", self.key, type(e).__name__)
            return False

    async def prepare(self, domain: str) -> None:
        """Ask what an order for this name needs to know, such as the price it must quote, before the race and not in it."""
        try:
            await asyncio.wait_for(self._prepare(domain), 10)
        except Exception as e:  # noqa: BLE001 - then the first request asks
            log.info("%s: not prepared for %s: %s", self.key, domain, type(e).__name__)

    async def _prepare(self, domain: str) -> None:
        """Nothing, for most."""

    def lanes(self, config: dict) -> int:
        """Requests it may have open at once."""
        return self.max_in_flight or 1

    def home(self) -> str:
        test = len(self.homes) > 1 and any(self.config.get(k) for k in ("ote", "test", "sandbox"))
        return self.homes[int(test)] if self.homes else ""

    async def _warm(self, n: int) -> None:
        if not self.home():
            return
        if ahead := ready.ahead(self.client):
            if not await ahead.settled():
                raise ConnectionError("no connection")
        else:
            root = str(httpx.URL(self.home()).copy_with(raw_path=b"/"))
            await asyncio.gather(*(self.client.head(root) for _ in range(n)))
        await self._sign_in()

    async def _sign_in(self) -> None:
        """Adapters that log in first do it here."""

    @abstractmethod
    async def _check(self, domain: str) -> CheckResult: ...

    @abstractmethod
    async def _register(self, domain: str, years: int, coupon: str = "") -> RegisterResult:
        """Register `domain`. Adapters with supports_coupon apply `coupon` when it isn't empty."""

    async def _owned(self, domain: str) -> bool | None:
        """Is the name in this account? None when the adapter can't tell."""
        return None

    # ---- your names there
    async def _names(self, page: int) -> tuple[list[dict], bool]:
        """One page of the names in this account (owned_rows), counted from 0, and whether there are more."""
        raise NotImplementedError

    async def names(self) -> list[dict]:
        """Every name in the account. Only reads; raises with what the registrar said."""
        out: dict[str, dict] = {}
        for page in range(MAX_PAGES):
            rows, more = await self._names(page)
            before = len(out)
            for r in rows:
                out.setdefault(r["domain"], r)
            if not more or len(out) == before:
                break
            await asyncio.sleep(max(self.min_gap, 0.2) * SPEED)
        return list(out.values())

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
            empty = [b.split(" is empty")[0] for b in bad if " is empty" in b]
            if len(empty) >= 8:
                notes.append(Note("fail", "Your contact details are empty. Fill in Registrant contact in Settings", "/settings"))
            elif empty:
                notes.append(Note("fail", f"Fill in under Registrant contact in Settings: {', '.join(empty)}", "/settings"))
            notes += [Note("fail", f"Settings contact: {b}", "/settings") for b in bad if " is empty" not in b]
            if not bad:
                notes.append(Note("ok", "Contact details are complete"))
        try:
            try:
                notes += await asyncio.wait_for(self._ready(), 45)
            except (httpx.TimeoutException, httpx.TransportError, asyncio.TimeoutError):
                await asyncio.sleep(2 * SPEED)  # one lost answer proves nothing: ask once more
                notes += await asyncio.wait_for(self._ready(), 45)
        except (httpx.TimeoutException, httpx.TransportError, asyncio.TimeoutError) as e:
            notes.append(Note("fail", f"{why(e, self.label, self.via)}. Tried twice", unsure=True))
            if self.takes_proxy and not self.via:
                notes.append(Note("warn", "If it stays like this, your connection may not reach it: your own proxy can help (set it up under Registrar accounts)"))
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

    async def settle(self, domain: str) -> bool | None:
        """Is the name in the account already? For a name asked for just before the app stopped: until the registrar says
        no, "taken" may mean it is yours."""
        self._unsure.add(domain)
        try:
            mine = await asyncio.wait_for(self._owned(domain), 20)
        except Exception:  # noqa: BLE001
            mine = None
        if mine is False:
            self._unsure.discard(domain)
        return mine

    async def after_all(self, domain: str) -> bool | None:
        """Someone has the name now. Is it you, by an order sent here that got no answer or isn't finished yet? None: that
        can't be said now. Sends no other order."""
        if domain in self.following:
            return None
        started, poll = self._orders.get(domain, (0.0, None))
        if poll and time.monotonic() - started < ORDER_MEMORY:
            res = await self.follow(domain, poll)
            if res.status == CAUGHT or res.error_code == "PENDING":
                return True if res.status == CAUGHT else None
        return await self.settle(domain)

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
                        res.waited = True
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
        except httpx.TransportError as e:  # timeouts too
            return CheckResult(None, message=why(e, self.label, self.via))
        except Exception as e:  # noqa: BLE001 - a broken check must never look like "available"
            return CheckResult(None, message=f"{type(e).__name__}: {e}")

    async def register(self, domain: str, years: int = 1, coupon: str | None = None) -> RegisterResult:
        """Never raises. `coupon` overrides the account's default coupon; "" means none.

        If the registrar refuses the coupon, the attempt is retried at once without it (unless the
        account says not to), and for an hour that code isn't sent again for names of that extension:
        many codes only count for some extensions, so the others still get it."""
        if domain in self.following:
            return RegisterResult(TIMEOUT, f"an order for this name is already open at {self.label}", "PENDING", 202)
        started, poll = self._orders.get(domain, (0.0, None))
        if poll and time.monotonic() - started < ORDER_MEMORY:
            return await self.follow(domain, poll)
        self._orders.pop(domain, None)
        code = self.coupon_for(coupon)
        if not code:
            return await self._safe_register(domain, years, "")
        fallback = self.config.get("coupon_fallback", True) not in (False, "false", "0", 0)
        key = (code, self.split(domain)[1])
        at, said = self._refused_coupons.get(key, (0.0, ""))
        if at and time.monotonic() - at < COUPON_MEMORY:
            if not fallback:
                return RegisterResult(ERROR, f"coupon {code} was refused earlier; not buying without it: {said}",
                                      "COUPON_REFUSED")
            why = "was refused earlier"
        else:
            res = await self._safe_register(domain, years, code)
            if res.status == CAUGHT or not _COUPON_RE.search(f"{res.message} {res.error_code}"):
                res.message = f"with coupon {code}: {res.message}"
                return res
            said = res.message or res.error_code
            self._refused_coupons[key] = (time.monotonic(), said)
            if not fallback:
                return RegisterResult(ERROR, f"coupon {code} refused, not buying without it: {said}",
                                      "COUPON_REFUSED", res.http_status)
            why = "refused"
        res = await self._safe_register(domain, years, "")
        if res.status == CAUGHT:  # what the registrar said about the code must not read as why an order failed
            res.no_coupon = f"{self.label} refused coupon {code}, so this was bought at the normal price. It said: {said}"
        res.message = f"coupon {code} {why}, tried the normal price: {res.message}"
        return res

    def retry_coupons(self, domain: str) -> None:
        """You pressed Register yourself: a code refused earlier for this extension gets another chance."""
        tld = self.split(domain)[1]
        for key in [k for k in self._refused_coupons if k[1] == tld]:
            del self._refused_coupons[key]

    def coupon_for(self, coupon: str | None) -> str:
        if not self.supports_coupon:
            return ""
        code = self.config.get("coupon") or "" if coupon is None or coupon == "" else coupon
        return str(code).strip()

    async def _safe_register(self, domain: str, years: int, coupon: str) -> RegisterResult:
        try:
            began = time.monotonic()
            res = await self._register(domain, years, coupon)
            if res.status in (TAKEN, ERROR) and not res.waited:
                self._took.append(time.monotonic() - began)
                line, k = sorted(self._took), len(self._took) // 4
                self.took, self.swing = line[len(line) // 2], line[-1 - k] - line[k]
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
            if not isinstance(e, RuntimeError):  # that is a refused login, before anything is ordered
                self._unsure.add(domain)  # an answer that can't be read may have been a yes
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
    "owned_rows", "when", "RegisterResult", "CheckResult", "Field", "Note", "contact_problems", "dig", "number", "Registrar", "account_trouble", "classify_failure", "json_or_text",
]
