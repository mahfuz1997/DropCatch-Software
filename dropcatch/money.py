"""Money: what may be spent, what was spent, and the names you own.

`Spending.buy()` is the only way the app registers a name. It applies the stop button and your limits, and writes
down every purchase. Requests in flight hold their place in the day's limits, so forty names racing at once can't slip
past a limit of ten. `Portfolio` is the list of names you own, with renewal reminders.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta

from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .registrars.base import CAUGHT, ERROR, RATE_LIMITED, TAKEN, RegisterResult

log = logging.getLogger("dropcatch.money")

BLOCKED = "LIMIT"  # error code of a purchase this app refused to make
REMIND_DAYS = (30, 7, 1)
ORDER_DAYS = 14  # a caught backorder you never marked Won or Lost stops counting then
SETTLE_DAYS = 3  # a registry may take a while to show a new name
KEEPS, GROWS = 2.0, 2.0  # with too few places: how much more a name must be needed to take one that is in use, and the seconds
                         # without a request after which a name counts double


def is_real(reg) -> bool:
    """False for the simulator and for accounts on a registrar's test system: no money moves there."""
    return reg.key != "dryrun" and not any(reg.config.get(k) for k in ("ote", "test", "sandbox"))


class Spending:
    @classmethod
    def of(cls, db: DB) -> "Spending":
        """One per database, so every race, window and watch shares the same limits."""
        if getattr(db, "_spending", None) is None:
            db._spending = cls(db)
        return db._spending

    def __init__(self, db: DB):
        self.db = db
        self._held: dict[str, float] = {}  # name -> expected price, for requests on their way
        self._count: dict[str, int] = {}
        self._open: dict[tuple[str, str], tuple] = {}  # (name, account) -> what gives the place of its accepted order back, and the account
        self._cache: tuple[float, dict, dict] | None = None
        self._turn = 0  # one more after each purchase or change of the limits
        self._want: dict[str, list] = {}  # name raced for -> [how much it matters now, until when that holds, price, last request]
        self._first: tuple[float, set[str]] = (0.0, set())

    def config(self) -> dict:
        return self.db.setting("spending")

    def practice(self) -> bool:
        return bool(self.db.setting("practice").get("on"))

    def fresh(self) -> None:
        self._turn += 1
        self._cache = None

    def _now(self) -> tuple[dict, dict]:
        """Settings and totals; read at most twice a second, as a race asks for every name on every tick."""
        now = self._cache
        if now is None or time.monotonic() - now[0] > 0.5:
            turn, tot = self._turn, self.totals()
            if self.practice():  # names it would have bought today use up the day's limits like real ones
                r = self.db.one("SELECT COUNT(*) n, COALESCE(SUM(price), 0) s FROM practice WHERE how='free' AND at >= ?", (utcnow().strftime("%Y-%m-%d"),))
                tot = {**tot, "day_names": tot["day_names"] + r["n"], "day": tot["day"] + r["s"], "month": tot["month"] + r["s"]}
            now = (time.monotonic(), self.config(), tot)
            if turn == self._turn:  # nothing was bought or changed while this was read
                self._cache = now
        return now[1], now[2]

    def totals(self) -> dict:
        now = utcnow()
        day, month = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m-01")
        q = lambda since: self.db.one("SELECT COUNT(DISTINCT domain) n, COALESCE(SUM(cost), 0) s FROM purchases WHERE at >= ?",  # noqa: E731
                                      (since,))
        d, m = q(day), q(month)
        out = {"day_names": d["n"], "day": round(d["s"], 2), "month_names": m["n"], "month": round(m["s"], 2)}
        orders = self.orders()
        today = [p for day_, p in orders.values() if day_ == now.strftime("%Y-%m-%d")]
        this = [p for day_, p in orders.values() if day_[:7] == now.strftime("%Y-%m")]
        return {**out, "orders": orders, "ordered_day": len(today), "ordered_day_cost": round(sum(today), 2),
                "ordered_month_cost": round(sum(this), 2)}

    def orders(self) -> dict[str, tuple[str, float]]:
        """Backorders that may still be charged: name -> (the day it drops, or today when that is past; its price)."""
        cfg = self.config()
        if not cfg["backorders"]:
            return {}
        today, out = utcnow().strftime("%Y-%m-%d"), {}
        old = (utcnow() - timedelta(days=ORDER_DAYS)).isoformat()
        for r in self.db.q("SELECT domain, price, drop_at FROM backorders WHERE status='placed' OR (status='caught' AND checked_at > ?)",
                           (old,)):
            p = float(r["price"] if r["price"] is not None else cfg["backorder_price"] or 0)
            day = max(today, (r["drop_at"] or "")[:10])
            if r["domain"] in out:  # ordered at several services: one of them gets it
                day, p = min(day, out[r["domain"]][0]), max(p, out[r["domain"]][1])
            out[r["domain"]] = (day, p)
        return out

    def why_not_order(self, domain: str, drop_at: str | None) -> str | None:
        """Why a backorder would pass your limits on the day the name drops, or None."""
        cfg = self.config()
        if cfg["stopped"]:
            return "all buying is stopped: resume it to place backorders"
        if not cfg["limits"] or not cfg["backorders"]:
            return None
        tot, today = self.totals(), utcnow().strftime("%Y-%m-%d")
        day, price = max(today, (drop_at or "")[:10]), float(cfg["backorder_price"] or 0)
        rest = [(d, p) for n, (d, p) in tot["orders"].items() if n != domain]
        here = [p for d, p in rest if d == day]
        month = [p for d, p in rest if d[:7] == day[:7]]
        names, spent = (tot["day_names"], tot["day"]) if day == today else (0, 0)
        when = "that day" if day != today else "today"
        if cfg["names_day"] and names + len(here) >= cfg["names_day"]:
            return f"your limit of {cfg['names_day']:g} names a day is reached for {when}"
        if cfg["max_day"] and spent + sum(here) + price > cfg["max_day"]:
            return f"it would pass your limit of ${cfg['max_day']:,.0f} a day for {when}"
        if cfg["max_month"] and (tot["month"] if day[:7] == today[:7] else 0) + sum(month) + price > cfg["max_month"]:
            return f"it would pass your limit of ${cfg['max_month']:,.0f} a month"
        return None

    def expected(self, domain: str, reg_key: str) -> float:
        """What the name will probably cost: the last price paid for its extension there, else your usual price."""
        r = self.db.one("SELECT cost FROM purchases WHERE registrar=? AND estimated=0 AND tld=? ORDER BY id DESC LIMIT 1",
                        (reg_key, domain.partition(".")[2]))
        return r["cost"] if r else float(self._now()[0].get("usual_price") or 0)

    def why_not(self, domain: str, reg, manual: bool = False, waiting: bool = True) -> str | None:
        """Why this name may not be bought now, or None. Limits hold back what the app buys by itself; `manual`
        (you pressed Register) is only held back by the stop button. waiting=False leaves out requests on their way,
        which tells a limit that is reached from places that are merely taken for the moment."""
        if not is_real(reg):
            return None
        cfg, tot = self._now()
        if cfg["stopped"]:
            return "all buying is stopped: resume it to register names"
        if manual or not cfg["limits"]:
            return None
        others = {d: p for d, p in self._held.items() if d != domain} if waiting else {}
        now = utcnow().strftime("%Y-%m-%d")
        ordered = {d: x for d, x in tot["orders"].items() if d != domain and d not in others}
        due = [p for day, p in ordered.values() if day == now]
        note = f", with {len(due)} open backorder{'s' * (len(due) > 1)}" if due else ""
        if cfg["names_day"] and tot["day_names"] + len(others) + len(due) >= cfg["names_day"]:
            return f"your limit of {cfg['names_day']:g} names a day is reached{note}"
        if cfg["max_day"] or cfg["max_month"]:
            more = sum(others.values()) + (self._held[domain] if domain in self._held else self.expected(domain, reg.key))
            month = [p for day, p in ordered.values() if day[:7] == now[:7]]
            for limit, spent, open_, word in ((cfg["max_day"], tot["day"], due, "day"), (cfg["max_month"], tot["month"], month, "month")):
                if limit and spent + sum(open_) + more > limit:
                    return (f"it would pass your limit of ${limit:,.0f} a {word} (${spent:,.2f} spent"
                            + (f", ${sum(open_):,.2f} in open backorders)" if open_ else ")"))
        return None

    def want(self, domain: str, reg, weight: float, keep: float = 3.0) -> None:
        """This name is raced for, and matters this much now. Say it again within `keep` seconds, or unwant() it."""
        if not is_real(reg):
            return
        now = time.monotonic()
        if w := self._want.get(domain):
            w[0], w[1] = weight, now + keep
        else:
            self._want[domain] = [weight, now + keep, self.expected(domain, reg.key), now]
            self._first = (0.0, set())

    def unwant(self, domain: str) -> None:
        if self._want.pop(domain, None):
            self._first = (0.0, set())

    def turn(self, domain: str, reg) -> bool:
        """Is this name one of those the free places in your limits are for? With more names in a race than places, the
        requests under way would keep the places, also for names that drop much later. So the places go to the names that
        matter most at this moment, and among equals to the one that waited longest."""
        if domain not in self._want or not is_real(reg):
            return True
        now = time.monotonic()
        if now - self._first[0] > 0.05:
            self._first = (now, self._choose(now))
        return domain in self._first[1]

    def _choose(self, now: float) -> set[str]:
        for d in [d for d, w in self._want.items() if w[1] < now]:
            del self._want[d]
        want, (cfg, tot) = self._want, self._now()
        if not cfg["limits"]:
            return set(want)
        today = utcnow().strftime("%Y-%m-%d")
        rest = [p for d, p in self._held.items() if d not in want]
        orders = [x for d, x in tot["orders"].items() if d not in want and d not in self._held]
        due = [p for day, p in orders if day == today]
        month = [p for day, p in orders if day[:7] == today[:7]]
        places = cfg["names_day"] - tot["day_names"] - len(rest) - len(due) if cfg["names_day"] else 1e9
        money = min(cfg["max_day"] - tot["day"] - sum(rest) - sum(due) if cfg["max_day"] else 1e9,
                    cfg["max_month"] - tot["month"] - sum(rest) - sum(month) if cfg["max_month"] else 1e9)
        out: set[str] = set()
        for d in sorted(want, key=lambda d: -want[d][0] * (KEEPS if d in self._held else 1 + (now - want[d][3]) / GROWS)):
            if places < 1:
                break
            if want[d][2] <= money + 1e-6:
                out.add(d)
                places, money = places - 1, money - want[d][2]
        return out

    async def room(self, domain: str, reg, weight: float, wait: float = 6.0) -> str | None:
        """Wait until names that matter less give a place back. Why there still is none, or None. unwant() it afterwards."""
        end = time.monotonic() + wait
        while (why := self.why_not(domain, reg)) and time.monotonic() < end and not self.why_not(domain, reg, waiting=False):
            self.want(domain, reg, weight, 40)
            await asyncio.sleep(0.02)
        return why

    def hold(self, domain: str, reg) -> None:
        """Take a place in the limits for a request about to be sent; give it back with release()."""
        if is_real(reg):
            self._held[domain] = max(self._held.get(domain, 0.0), self.expected(domain, reg.key))
            self._count[domain] = self._count.get(domain, 0) + 1
            if w := self._want.get(domain):
                w[3] = time.monotonic()

    def release(self, domain: str, reg) -> None:
        if is_real(reg) and self._count.get(domain):
            self._count[domain] -= 1
            if not self._count[domain]:
                del self._count[domain]
                self._held.pop(domain, None)

    async def buy(self, domain: str, reg, coupon: str | None = None, manual: bool = False,
                  source: str = "") -> RegisterResult:
        why = self.why_not(domain, reg, manual)
        if why:
            return RegisterResult(ERROR, why, BLOCKED)
        if not manual and source != "race" and self.practice():  # nothing automatic gets past this, whatever asked for it
            return RegisterResult(ERROR, "practice mode is on: nothing is bought", BLOCKED)
        if manual:
            reg.retry_coupons(domain)
        if not is_real(reg):
            return await reg.register(domain, coupon=coupon)
        self.hold(domain, reg)
        open_order = False
        try:
            res = await reg.register(domain, coupon=coupon)
            open_order = res.error_code == "PENDING"  # accepted, not finished: it may still be charged
            if res.waited and res.status in (TAKEN, ERROR, RATE_LIMITED):  # the accepted order was refused after all
                self.settled(domain, reg)
            if res.status == CAUGHT:
                self.record(domain, reg.key, res.price, source)
            return res
        finally:
            if open_order and (domain, reg.key) not in self._open:  # one place for an order, however often it is asked about
                self._open[domain, reg.key] = asyncio.get_running_loop().call_later(86400, self.settled, domain, reg), reg
            else:
                self.release(domain, reg)

    def settled(self, domain: str, reg) -> None:
        """An accepted order won't be charged any more: it gives its place in the limits back."""
        if got := self._open.pop((domain, reg.key), None):
            got[0].cancel()
            self.release(domain, got[1])

    def record(self, domain: str, registrar: str, price: float | None, source: str = "", at: str | None = None) -> None:
        self._held.pop(domain, None)  # counted as bought from here on
        self._count.pop(domain, None)
        for k in [k for k in self._open if k[0] == domain]:
            self._open.pop(k)[0].cancel()
        self.unwant(domain)
        cost = round(price if price is not None else self.expected(domain, registrar), 2)
        at = at or now_iso()
        with self.db.lock:
            if self.db.one("SELECT 1 FROM purchases WHERE domain=? AND registrar=? AND at > ?",
                           (domain, registrar, (parse_dt(at) - timedelta(days=30)).isoformat())):
                return  # the same purchase reported twice; two registrars both charging for a name do count
            self.db.x("INSERT INTO purchases(domain, tld, at, registrar, cost, estimated, source) VALUES (?,?,?,?,?,?,?)",
                      (domain, domain.partition(".")[2], at, registrar, cost, int(price is None), source))
            expires = parse_dt(at) + timedelta(days=365)
            score = self.db.one("SELECT score FROM domain_scores WHERE domain=?", (domain,))
            self.db.x("INSERT INTO portfolio(domain, registrar, registered_at, expires, cost, estimated, renewal, score, "
                      "source, status) VALUES (?,?,?,?,?,?,?,?,?,'owned') ON CONFLICT(domain) DO UPDATE SET "
                      "registrar=excluded.registrar, registered_at=excluded.registered_at, expires=excluded.expires, "
                      "cost=excluded.cost, estimated=excluded.estimated, status='owned', sold_price=NULL, sold_at=NULL, "
                      "renewals=0, reminded=NULL, checked_at=NULL",
                      (domain, registrar, at, expires.isoformat(), cost, int(price is None), getattr(self.db, "_renewals", {}).get(domain) or cost or None,
                       score["score"] if score else None, source or "caught"))
        self.fresh()

    def backfill(self) -> None:
        """Names caught before the app kept a portfolio. Runs once."""
        if self.db.setting("portfolio_started"):
            return
        for r in self.db.q("SELECT domain, registrar, kind, MIN(at) at FROM attempts WHERE status='caught' "
                           "AND registrar NOT IN ('dryrun', '-') GROUP BY domain"):
            acct = self.db.account(r["registrar"])
            if acct and any(acct["config"].get(k) for k in ("ote", "test", "sandbox")):
                continue
            self.record(r["domain"], r["registrar"], None, r["kind"], r["at"])
        self.db.set_setting("portfolio_started", True)


class Portfolio:
    EDITABLE = {"registrar": str, "registered_at": str, "expires": str, "cost": float, "renewal": float,
                "asking": float, "floor": float, "status": str, "sold_price": float, "sold_at": str, "notes": str, "renewals": float}

    def __init__(self, db: DB, rdap, notifier):
        self.db, self.rdap, self.notifier = db, rdap, notifier
        self.advisor = None  # set by the app (advice.py)

    def rows(self) -> list[dict]:
        out = self.db.q("SELECT * FROM portfolio ORDER BY status='owned' DESC, expires")
        now = utcnow()
        for r in out:
            paid = (r["cost"] or 0) + (r["renewals"] or 0)
            r["paid"] = round(paid, 2)
            r["profit"] = round((r["sold_price"] or 0) - paid, 2) if r["status"] in ("sold", "gone") else None
            exp = parse_dt(r["expires"])
            r["days_left"] = (exp - now).days if exp and r["status"] == "owned" else None
        return out

    def summary(self, rows: list[dict]) -> dict:
        own = [r for r in rows if r["status"] == "owned"]
        done = [r for r in rows if r["status"] in ("sold", "gone")]
        due = [r for r in own if r["days_left"] is not None and r["days_left"] <= 30]
        total = lambda xs, k: round(sum(x[k] or 0 for x in xs), 2)  # noqa: E731
        return {"owned": len(own), "invested": total(own, "paid"), "asking": total(own, "asking"),
                "sold": sum(r["status"] == "sold" for r in done), "revenue": total(done, "sold_price"),
                "profit": total(done, "profit"), "due": len(due), "due_cost": total(due, "renewal")}

    def add(self, names: list[str], registrar: str = "", cost: float | None = None) -> int:
        have = {r["domain"] for r in self.db.q("SELECT domain FROM portfolio")}
        new = [d for d in dict.fromkeys(names) if d not in have]
        score = {r["domain"]: r["score"] for r in self.db.among("SELECT domain, score FROM domain_scores WHERE domain IN", new)}
        return self.db.many("INSERT OR IGNORE INTO portfolio(domain, registrar, cost, renewal, score, source, status) "
                            "VALUES (?,?,?,?,?, 'added', 'owned')", [(d, registrar, cost, cost, score.get(d)) for d in new], safe=True)

    def edit(self, pid: int, fields: dict) -> None:
        row = self.db.one("SELECT * FROM portfolio WHERE id=?", (pid,))
        if not row:
            raise KeyError(pid)
        new: dict = {}
        for k, v in fields.items():
            if k not in self.EDITABLE:
                continue
            if v in (None, ""):
                new[k] = None if k != "status" else row["status"]
            elif self.EDITABLE[k] is float:
                new[k] = float(v)
                if not 0 <= new[k] < 1e9:
                    raise ValueError(f"{k.replace('_', ' ')} can't be {v}")
            elif k in ("registered_at", "expires", "sold_at"):
                new[k] = parse_dt(str(v)).isoformat()
            else:
                new[k] = str(v)[:2000]
        if new.get("status", "owned") not in ("owned", "sold", "gone"):
            raise ValueError("status is owned, sold or gone")
        if new.get("status") == "sold" and not new.get("sold_at", row["sold_at"]):
            new["sold_at"] = now_iso()
        if "cost" in new:
            new["estimated"] = 0
            self.db.x("UPDATE purchases SET cost=?, estimated=0 WHERE id=(SELECT MAX(id) FROM purchases WHERE domain=?)",
                      (new["cost"] or 0, row["domain"]))
            Spending.of(self.db).fresh()
        if "asking" in new and new["asking"] != row["asking"]:  # the clock of the price plan starts again (advice.py)
            lower = new["asking"] and row["asking"] and new["asking"] < row["asking"]
            new.update(asking_since=now_iso() if new["asking"] else None, cuts=(row["cuts"] or 0) + 1 if lower else 0)
        if "renewals" in new and (more := round((new["renewals"] or 0) - (row["renewals"] or 0), 2)) > 0:
            self.db.x("INSERT INTO ledger(domain, at, kind, amount) VALUES (?,?,'renewal',?)", (row["domain"], now_iso(), more))
        if "expires" in new and new["expires"] != row["expires"]:
            new["reminded"] = None
        self.db.update("portfolio", pid, **new)

    async def refresh(self, pid: int) -> dict:
        """Read the registry's expiry date. A later date than before means the name was renewed."""
        r = self.db.one("SELECT * FROM portfolio WHERE id=?", (pid,))
        if not r:
            raise KeyError(pid)
        try:
            st = await self.rdap.lookup_any(r["domain"])
        except Exception as e:  # noqa: BLE001 - says nothing about the name
            self.db.update("portfolio", pid, checked_at=now_iso(), registry=f"registry didn't answer: {e}"[:150])
            return {"ok": False}
        new: dict = {"checked_at": now_iso(), "registry": ""}
        had, since = parse_dt(r["expires"]), parse_dt(r["registered_at"])
        settled = not since or utcnow() - since > timedelta(days=SETTLE_DAYS)
        if st.stage.value == "available":
            if settled:
                new["registry"] = "the registry shows it unregistered"
        else:
            if st.expires:
                new["expires"] = st.expires.isoformat()
                if had and since and settled and r["checked_at"] and st.expires - had > timedelta(days=300):
                    years = round((st.expires - had).days / 365)
                    new["renewals"] = round((r["renewals"] or 0) + years * (r["renewal"] or 0), 2)
                    new["reminded"] = None
                    if years * (r["renewal"] or 0) > 0:
                        self.db.x("INSERT INTO ledger(domain, at, kind, amount) VALUES (?,?,'renewal',?)",
                                  (r["domain"], now_iso(), round(years * r["renewal"], 2)))
            if not since and st.registered:
                new["registered_at"] = st.registered.isoformat()
            if st.stage.value in ("grace", "redemption", "pending_delete"):
                new["registry"] = {"grace": "expired: renew it now", "redemption": "expired and in redemption",
                                   "pending_delete": "about to be deleted"}[st.stage.value]
        self.db.update("portfolio", pid, **new)
        return {"ok": True}

    async def remind(self) -> int:
        """One message for every name that newly came within 30, 7 or 1 day of its expiry."""
        now, lines, marks = utcnow(), [], []
        for r in self.db.q("SELECT * FROM portfolio WHERE status='owned' AND expires IS NOT NULL ORDER BY expires"):
            left = (parse_dt(r["expires"]) - now) / timedelta(days=1)
            step = min((d for d in REMIND_DAYS if left <= d), default=None)
            if step is None or left < -30 or (r["reminded"] is not None and r["reminded"] <= step):
                continue
            when = f"expires on {r['expires'][:10]}" if left > 0 else f"expired on {r['expires'][:10]}"
            lines.append(f"{r['domain']} {when}" + (f" ({r['registrar']})" if r["registrar"] else "")
                         + (self.advisor.line(r) if self.advisor else ""))
            marks.append((r["id"], step))
        if lines:
            await self.notifier.send("renewal", f"{len(lines)} {'name' if len(lines) == 1 else 'names'} to renew",
                                     "\n".join(lines) + "\n\nRenew the ones you want to keep at the registrar. DropCatch "
                                     "registers names with auto-renew off, so they lapse otherwise.")
            for pid, step in marks:
                self.db.update("portfolio", pid, reminded=step)
        return len(lines)

    def due(self) -> list[int]:
        """Names whose registry record should be read again: weekly, and daily close to the expiry."""
        now = utcnow()
        day, week, soon = ((now + timedelta(days=d)).isoformat() for d in (-1, -7, 45))
        return [r["id"] for r in self.db.q(
            "SELECT id FROM portfolio WHERE status='owned' AND (checked_at IS NULL OR checked_at < ? OR "
            "(checked_at < ? AND (expires IS NULL OR expires < ?))) ORDER BY checked_at LIMIT 20", (week, day, soon))]

    async def loop(self) -> None:
        while True:
            try:
                for pid in self.due():
                    await self.refresh(pid)
                    await asyncio.sleep(1)
                await self.remind()
            except Exception:  # noqa: BLE001
                log.exception("portfolio loop failed")
            await asyncio.sleep(600)
