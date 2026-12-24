"""The "Best for the name" registrar: which of your accounts to use for an extension, from what each one did before.

Your own order decides until there are results. An account only moves ahead of it with at least ENOUGH names tried and
a clearly better record: more of the names caught, fewer refusals, faster answers. An account whose last requests were
all refused (no balance, a bad key) is passed over.

Names that drop at the same moment are spread over the accounts: one stays with that choice unless the account is
crowded then and another one would give it clearly more requests.
"""
from __future__ import annotations

import logging
import time
from datetime import timedelta

from .clock import utcnow
from .db import DB
from .money import BLOCKED, Spending, is_real
from .registrars import REGISTRARS
from .registrars.base import ERROR, account_trouble

log = logging.getLogger("dropcatch.choice")

AUTO = "auto"
DAYS, ENOUGH, LEAD, FRESH, STREAK = 90, 10, 1.15, 900, 5


COMMON = ("com", "net", "org", "info", "biz")  # every registrar here sells these; others must have shown it
DEARER = 1.5   # an account that charges this much more isn't used only to spread names
NEEDS = 5.0    # requests a second one name can use


class Book:
    """Which names use which account, and when each one is due: what an account's request limit is shared by."""

    def __init__(self):
        self.names: dict[tuple[str, object], tuple[float, float] | None] = {}  # (account, who) -> (moment, room) or None

    @staticmethod
    def span(expect: dict | None) -> tuple[float, float] | None:
        return (expect["at"].timestamp(), (expect["to"] - expect["at"]).total_seconds()) if expect else None

    def add(self, key: str, who, span) -> None:
        self.names[(key, who)] = span

    def drop(self, who) -> None:
        for k in [k for k in self.names if k[1] == who]:
            del self.names[k]

    def load(self, key: str, span, who=None) -> float:
        """How many other names compete for the account's requests at that moment. One whose moment isn't known asks
        all through its window, but gets few turns while another is due (lanes.py)."""
        n = 0.0
        for (k, w), s in self.names.items():
            if k != key or w == who:
                continue
            if span and s:
                n += max(0.0, 1 - abs(span[0] - s[0]) / (span[1] + s[1]))
            else:
                n += 0.2 if span else 1.0
        return n


class Choice:
    @classmethod
    def of(cls, db: DB) -> "Choice":
        if getattr(db, "_choice", None) is None:
            db._choice = cls(db)
        return db._choice

    def __init__(self, db: DB):
        self.db = db
        self.at = 0.0
        self.stats: dict[tuple[str, str], dict] = {}  # (registrar, extension or "" for all) -> what it did
        self.failing: set[str] = set()
        self.book = Book()  # the windows open right now

    def refresh(self) -> None:
        """Read the record of the last three months. Done in the background, so a drop never waits for it."""
        since = (utcnow() - timedelta(days=DAYS)).date().isoformat()
        got: dict[tuple[str, str], dict] = {}
        newest: dict[str, str] = {}
        sent: dict[str, int] = {}
        for r in self.db.q(
                "SELECT registrar, substr(domain, instr(domain, '.') + 1) tld, SUM(n) n, COUNT(DISTINCT domain) names, "
                "COUNT(DISTINCT CASE WHEN status='caught' THEN domain END) caught, SUM((status='error') * n) bad, "
                "1.0 * SUM(ms) / SUM(timed) ms, MAX(last) last FROM requests WHERE day > ? AND registrar NOT IN ('dryrun', '-') "
                "AND error_code != 'LIMIT' GROUP BY registrar, tld", (since,)):
            newest[r["registrar"]] = max(newest.get(r["registrar"], ""), r["last"])
            sent[r["registrar"]] = sent.get(r["registrar"], 0) + r["n"]
            for key in ((r["registrar"], r["tld"]), (r["registrar"], "")):
                s = got.setdefault(key, {"n": 0, "names": 0, "caught": 0, "bad": 0, "ms": 0.0, "timed": 0})
                for k in ("n", "names", "caught", "bad"):
                    s[k] += r[k] or 0
                if r["ms"] is not None:
                    s["ms"] += r["ms"] * r["n"]
                    s["timed"] += r["n"]
        day = (utcnow() - timedelta(days=1)).isoformat()
        failing = set()
        for reg in (k for k, at in newest.items() if at > day and sent[k] >= STREAK):  # one not asked since can't be refusing now
            last = self.db.q("SELECT status, at FROM attempts WHERE registrar=? AND COALESCE(error_code, '') != 'LIMIT' "
                             "ORDER BY id DESC LIMIT ?", (reg, STREAK))
            if len(last) == STREAK and all(x["status"] == "error" for x in last):
                failing.add(reg)
        self.stats, self.failing, self.at = got, failing, time.monotonic()

    def accounts(self) -> list[str]:
        """The accounts that can be chosen, in your order. Test systems only when nothing else is there."""
        on = [a for a in self.db.accounts(enabled_only=True) if a["registrar"] in REGISTRARS and a["registrar"] != "dryrun"]

        class _R:  # is_real() reads these two
            def __init__(self, a):
                self.key, self.config = a["registrar"], a["config"]
        real = [a for a in on if is_real(_R(a))]
        return [a["registrar"] for a in real or on]

    def _worth(self, reg: str, tld: str) -> tuple[float | None, dict | None]:
        """How well an account does, 0 to 1, or None with too little to go on."""
        for key in ((reg, tld), (reg, "")):
            s = self.stats.get(key)
            if s and s["names"] >= ENOUGH:
                rate = (s["caught"] + 1) / (s["names"] + 10)  # a few lucky catches shouldn't decide it
                ms = s["ms"] / s["timed"] if s["timed"] else 1000
                return rate * (1 - s["bad"] / s["n"]) / (1 + ms / 2000), {**s, "ms": round(ms), "tld": key[1]}
        return None, None

    def explain(self, tld: str = "") -> dict:
        if not self.at:
            self.refresh()
        names = self.accounts()
        if not names:
            return {"registrar": "dryrun", "why": "no account is switched on: simulated"}
        usable = [k for k in names if k not in self.failing] or names
        first = usable[0]
        base, _ = self._worth(first, tld)
        best, why = first, "first in your order"
        if first != names[0]:
            why = f"{REGISTRARS[names[0]].label} refused its last {STREAK} requests"
        if base is not None:
            top = base * LEAD
            for k in usable[1:]:
                w, s = self._worth(k, tld)
                if w is not None and w > top:
                    top, best = w, k
                    why = (f"caught {s['caught']} of {s['names']} {'.' + s['tld'] + ' ' if s['tld'] else ''}names, "
                           f"answers in {s['ms']} ms")
        return {"registrar": best, "why": why}

    def best(self, domain: str = "") -> str:
        return self.explain(domain.partition(".")[2])["registrar"]

    def place(self, domain: str, span=None, book: Book | None = None, avoid: set[str] | frozenset = frozenset(), who=None) -> str:
        """The account for a name that drops at `span`: the best one, or a quieter one when that is crowded then."""
        tld = domain.partition(".")[2]
        first = self.explain(tld)["registrar"]
        if first == "dryrun" or (first not in avoid and not self.db.setting("boost").get("spread", True)):
            return first
        book, spending = book or self.book, Spending.of(self.db)
        known = {k: self._worth(k, tld)[0] for k in self.accounts()}
        usual = known.get(first) or min((w for w in known.values() if w), default=1.0)

        def value(k: str) -> float:
            """How good the account is, times the requests a second it leaves for this name."""
            cls = REGISTRARS[k]
            rate = min(NEEDS, 1 / cls.min_gap if cls.min_gap else NEEDS, (cls.max_in_flight or 99) / 0.4)
            return (known[k] or usual) * min(NEEDS, rate / (1 + book.load(k, span, who)))
        if first not in avoid and not book.load(first, span, who):
            return first
        best, top = first, 0.0 if first in avoid else value(first) * LEAD
        price = spending.expected(domain, first)
        for k in known:
            if k == first or k in avoid or k in self.failing:
                continue
            s = self.stats.get((k, tld))
            if tld not in COMMON and not (s and s["n"] > s["bad"]):
                continue
            if price and spending.expected(domain, k) > DEARER * price:
                continue
            if (v := value(k)) > top:
                best, top = k, v * 1.001  # equals: your own order
        return best

    def several(self, domain: str, first: str, n: int) -> list[str]:
        """`first`, then your other accounts that work, best first: for a name sent through several at once."""
        if first == "dryrun":
            return [first]
        if not self.at:
            self.refresh()
        tld = domain.partition(".")[2]
        rest = [k for k in self.accounts() if k != first and k not in self.failing]
        rest.sort(key=lambda k: -(self._worth(k, tld)[0] or 0))  # equal or unknown: your own order
        return [first, *rest][:max(1, n)]

    def table(self) -> list[dict]:
        """For the Results page: the extensions with results, and what is chosen for each."""
        if time.monotonic() - self.at > FRESH or not self.at:
            self.refresh()
        tlds: dict[str, int] = {}
        for (_, t), s in self.stats.items():
            if t:
                tlds[t] = tlds.get(t, 0) + s["names"]
        return [{"tld": t, "names": n, **self.explain(t)} for t, n in sorted(tlds.items(), key=lambda x: -x[1])[:12]]


class Switch:
    """Goes on with another account in the middle of a race when one keeps refusing: no money, blocked, a bad key."""
    REFUSALS = 3  # in a row

    def __init__(self, db: DB, pool, any_error: bool = False):
        self.db, self.pool = db, pool
        self.any_error = any_error  # "Best for the name": the account doesn't matter to you, so any refusal counts
        self.bad: dict[str, int] = {}
        self.tried: set[str] = set()
        self.on = any_error or bool(db.setting("boost").get("switch", True))

    def __call__(self, racer, domain: str, reg, res, span=None, who=None):
        """The account that took over, or None."""
        if res.error_code == BLOCKED or not self.on:
            return None
        bad = res.status == ERROR and res.error_code != "PENDING" if self.any_error else account_trouble(res)
        self.bad[reg.key] = self.bad.get(reg.key, 0) + 1 if bad else 0
        if self.bad[reg.key] < self.REFUSALS or reg not in racer.registrars or not is_real(reg):
            return None
        self.tried.update((reg.key, *(r.key for r in racer.registrars)))
        key = Choice.of(self.db).place(domain, span, avoid=self.tried, who=who)
        if key in self.tried:
            return None
        try:
            new = self.pool.get(key)
        except (KeyError, ValueError):
            return None
        if not is_real(new) or not racer.swap(reg, new):
            return None
        log.info("%s refuses %s: going on with %s", reg.key, domain, new.key)
        self.db.decide(domain, "switched", f"{reg.label} refused {self.REFUSALS} times in a row ({res.message[:120]}), so the race goes on "
                       f"with {new.label}", registrar=new.key)
        return new


def pick(db: DB, pool, key: str, domain: str = ""):
    """The live account for a saved choice: the one named, or the best one for this name."""
    return pool.get(Choice.of(db).best(domain) if key == AUTO else key)


def pick_all(db: DB, pool, key: str, domain: str, score: float | None, expect: dict | None = None, who=None) -> list:
    """The accounts to use for a name: one, or several for the best names when you switched that on."""
    if key == AUTO:
        choice = Choice.of(db)
        key = choice.place(domain, Book.span(expect), who=who)
    first = pick(db, pool, key, domain)
    cfg = db.setting("boost")
    if not cfg["enabled"] or (score or 0) < cfg["min_score"] or not is_real(first):
        return [first]
    out = [first]
    for k in Choice.of(db).several(domain, first.key, int(cfg["accounts"]))[1:]:
        try:
            out.append(pool.get(k))
        except KeyError:  # switched off meanwhile
            continue
    return [r for r in out if is_real(r)]
