"""Background services: manual races, scheduled drop windows and registry watches."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import practice, quotes
from .avoid import Avoid
from .rivals import Use
from .choice import AUTO, Book, Choice, Switch, pick, pick_all
from .db import DB, now_iso, parse_dt
from .engine import Racer, RegistrarPool, utcnow
from .lanes import FREE, YOURS, Lane
from .known import DROPPING
from .lifecycle import DomainState, Stage
from .money import BLOCKED, Spending, is_real
from .names import clean, normalize
from .twins import Twins
from .notify import Notifier
from .rdap import RdapClient
from .registrars import CAUGHT
from .registrars.base import RATE_LIMITED, TAKEN, TIMEOUT, account_trouble
from .scoring.service import ScoreService, tables

log = logging.getLogger("dropcatch.jobs")


def known_scores(db: DB, domains: list[str]) -> dict[str, float]:
    """Scores already in the database: they decide who goes first when names share an account's limit."""
    out: dict[str, float] = {}
    for i in range(0, len(domains), 400):
        part = domains[i:i + 400]
        marks = ",".join("?" * len(part))
        for r in db.q(f"SELECT domain, score FROM domain_scores WHERE domain IN ({marks}) UNION ALL "
                      f"SELECT domain, score FROM watches WHERE domain IN ({marks})", (*part, *part)):
            if r["score"] is not None:
                out[r["domain"]] = r["score"]
    return out


_TASKS: set[asyncio.Task] = set()


def keep(coro) -> asyncio.Task:
    """Run it in the background, and hold on to it until it is done."""
    t = asyncio.create_task(coro)
    _TASKS.add(t)
    t.add_done_callback(_TASKS.discard)
    return t


# --------------------------------------------------------------------------- after a crash

def settle_all(regs: list, names: list[str]) -> None:
    for reg in regs:
        if is_real(reg):
            for d in names:
                keep(reg.settle(d))


def cut_off(db: DB) -> list[tuple[str, str]]:
    """(name, where from) of requests that were under way when the app stopped, for runs that are over by now."""
    now, out = utcnow(), {}
    for r in db.q("SELECT domains, started_at, max_seconds FROM races WHERE status='running'"):
        if parse_dt(r["started_at"]) + timedelta(seconds=r["max_seconds"] or 600) - now <= timedelta(seconds=5):
            out.update(dict.fromkeys(json.loads(r["domains"]), "race"))
    for r in db.q("SELECT domain, end_at FROM schedules WHERE status='running'"):
        if parse_dt(r["end_at"]) <= now:
            out[r["domain"]] = "schedule"
    out.update(dict.fromkeys((r["domain"] for r in db.q("SELECT domain FROM watches WHERE status='registering'")), "watch"))
    return list(out.items())[:50]


async def recover_names(db: DB, pool: RegistrarPool, notifier: Notifier, names: list[tuple[str, str]]) -> dict[str, str]:
    """Ask your accounts whether one of those requests got the name after all."""
    regs, got = [], {}
    for a in db.accounts(enabled_only=True):
        try:
            if is_real(reg := pool.get(a["registrar"])):
                regs.append(reg)
        except (KeyError, ValueError):
            continue
    for d, source in names:
        since = (utcnow() - timedelta(days=2)).isoformat()
        for reg in regs:
            if db.one("SELECT 1 FROM portfolio WHERE domain=? AND status='owned'", (d,)):
                break  # yours already, from before
            if len(names) > 10 and not db.one("SELECT 1 FROM attempts WHERE domain=? AND registrar=? AND at > ?", (d, reg.key, since)):
                continue  # many names: only the accounts that asked for this one
            if await reg.settle(d):
                got[d] = reg.key
                await came_through(db, notifier, reg, d, source, "The last request before DropCatch stopped went through")
                break
    return got


async def came_through(db: DB, notifier: Notifier, reg, name: str, source: str, how: str) -> None:
    """A name is yours by an order whose answer never came."""
    Spending.of(db).record(name, reg.key, None, source)
    how += f": it is in your {reg.label} account"
    db.x("UPDATE watches SET status='secured', note=? WHERE domain=?", (how, name))
    db.x("UPDATE schedules SET status='caught', caught_by=? WHERE domain=? AND status IN ('running', 'missed') AND end_at > ?",
         (reg.key, name, (utcnow() - timedelta(days=2)).isoformat()))
    db.decide(name, "bought", how, registrar=reg.key)
    await notifier.send("caught", f"Caught {name}", f"{name} is yours. {how}.")


# --------------------------------------------------------------------------- manual race

class RaceService:
    def __init__(self, db: DB, pool: RegistrarPool, notifier: Notifier):
        self.db, self.pool, self.notifier = db, pool, notifier
        self.racers: dict[int, Racer] = {}

    def start(self, domains: list[str], registrars: list[str], interval_ms: int, max_seconds: int = 600,
              coupon: str | None = None) -> int:
        domains, bad = clean(domains)
        if bad:
            raise ValueError(f"not a domain name: {', '.join(bad[:5])}")
        if not domains:
            raise ValueError("no domains given")
        if not registrars:
            raise ValueError("pick at least one registrar")
        regs = [self.pool.get(k) for k in registrars]
        max_seconds = max(5, min(int(max_seconds), 24 * 3600))
        coupon = (coupon or "").strip()
        rid = self.db.x("INSERT INTO races(domains, registrars, interval_ms, max_seconds, status, started_at, coupon) "
                        "VALUES (?,?,?,?, 'running', ?, ?)",
                        (json.dumps(domains), json.dumps(registrars), int(interval_ms), max_seconds, now_iso(), coupon))
        self._go(rid, domains, regs, int(interval_ms), utcnow() + timedelta(seconds=max_seconds), coupon)
        return rid

    def _go(self, rid: int, domains: list[str], regs: list, interval_ms: int, until: datetime, coupon: str | None) -> None:
        switch = Switch(self.db, self.pool)

        def on_result(domain, reg, res):
            if switch(racer, domain, reg, res):
                row = self.db.one("SELECT registrars FROM races WHERE id=?", (rid,))
                had = json.loads(row["registrars"]) if row else []
                self.db.update("races", rid, registrars=json.dumps([*had, *(r.key for r in racer.registrars if r.key not in had)]))

        racer = Racer(self.db, "race", rid, domains, regs, interval_ms, until, coupon=coupon, scores=known_scores(self.db, domains),
                      on_result=on_result)
        self.racers[rid] = racer
        keep(self._run(rid, racer))

    async def _run(self, rid: int, racer: Racer) -> None:
        try:
            caught = await racer.run()
        except Exception as e:  # noqa: BLE001
            log.exception("race %s crashed", rid)
            self.db.update("races", rid, status="error", ended_at=now_iso())
            self.db.log_attempt("race", rid, "-", "-", "error", "CRASH", None, str(e))
            return
        finally:
            self.racers.pop(rid, None)
        status = "caught" if caught else ("stopped" if racer.stopped else "finished")
        self.db.update("races", rid, status=status, ended_at=now_iso())
        for d, reg in caught.items():
            await self.notifier.send("caught", f"Caught {d}", f"{d} was registered through {reg} (manual race #{rid}).")

    def stop(self, rid: int) -> bool:
        r = self.racers.get(rid)
        if r:
            r.stop()
        return bool(r)

    def recover(self) -> None:
        """Races the app was in the middle of when it stopped: go on with the names not caught yet. One whose time has
        passed is over, but the last request may still have bought a name (recover_names)."""
        for r in self.db.q("SELECT * FROM races WHERE status='running'"):
            names = [d for d in json.loads(r["domains"]) if not self.db.one(
                "SELECT 1 FROM attempts WHERE kind='race' AND ref_id=? AND domain=? AND status='caught'", (r["id"], d.lower()))]
            until = parse_dt(r["started_at"]) + timedelta(seconds=r["max_seconds"] or 600)
            if names and until - utcnow() > timedelta(seconds=5):
                try:
                    regs = [self.pool.get(k) for k in json.loads(r["registrars"])]
                except (KeyError, ValueError) as e:
                    self.db.log_attempt("race", r["id"], "-", "-", "error", "RESUME", None, str(e))
                else:
                    log.info("race %s goes on with %s names", r["id"], len(names))
                    self._go(r["id"], names, regs, r["interval_ms"], until, r["coupon"])
                    settle_all(regs, names[:50])
                    continue
            self.db.update("races", r["id"], status="stopped" if names else "caught", ended_at=now_iso())

    def close(self) -> None:
        """You quit the app: these races are over, unlike those a crash cut off."""
        for r in self.racers.values():
            r.stop()
        self.db.x("UPDATE races SET status='stopped', ended_at=? WHERE status='running'", (now_iso(),))


# --------------------------------------------------------------------------- scheduled windows

PRICE_HOLDS, PRICE_WAIT = 3 * 3600, 5.0  # seconds a price is good for, and to wait for one when a window is opening
PRICE_AHEAD = timedelta(minutes=5)       # prices are asked this long before a window opens


@dataclass
class Quote:
    price: float | None = None
    renewal: float | None = None
    sure: bool = False     # the price is this name's own, not what others with its ending cost
    premium: bool = False  # it has a price of its own that the registrar didn't tell
    failed: bool = False   # the question wasn't answered


class Scheduler:
    ARM_MINUTES = 10
    AHEAD = timedelta(seconds=3)  # before a window opens its race is made ready, so that the first request leaves on the dot

    def __init__(self, db: DB, pool: RegistrarPool, notifier: Notifier):
        self.db, self.pool, self.notifier = db, pool, notifier
        self.racers: dict[int, Racer] = {}
        self.times = None  # set by the app: when each name should drop (droptimes.py)
        self._warm: set[int] = set()
        self.live = None  # set by the app: how early or late today's run is (follow.py)
        self._prices: dict[tuple[str, str], tuple[float, Quote]] = {}  # (account, name or extension) -> (when asked, what it costs)
        self._asking: dict[str, asyncio.Lock] = {}
        self._priced: set[int] = set()
        self._starting: set[int] = set()  # being made ready, or running
        self._told = (0.0, 0)

    def expect(self, row: dict) -> dict | None:
        return self.times.expect(row["domain"], parse_dt(row["start_at"]), parse_dt(row["end_at"])) if self.times else None

    # ---- your max price
    def most(self, domain: str) -> float | None:
        """The max price you set for this name on Auto-register."""
        r = self.db.one("SELECT max_price FROM watches WHERE domain=?", (domain,))
        return r["max_price"] if r else None

    async def quote(self, reg, domain: str) -> Quote:
        """What this account asks for the name, now and each further year, before it is free. .com and .net cost the same
        for every name, so one question does for all of them. Elsewhere the name is asked about first; a registrar that
        names no price for a taken name is asked for a free one with the same ending, which says what names there usually
        cost, and not that this one isn't dearer."""
        tld = domain.partition(".")[2]
        same = tld in ("com", "net")
        key = (reg.key, tld if same else domain)
        async with self._asking.setdefault(reg.key, asyncio.Lock()):  # one after the other: accounts have limits
            at, q = self._prices.get(key, (-1e9, None))
            if q and time.monotonic() - at < (PRICE_HOLDS if q.price else 10 if q.failed else 60):
                return q
            q, free = Quote(), f"{secrets.token_hex(8)}.{tld}"
            for name in ([free] if same else [domain, free]):
                chk = await reg.check(name)
                q.failed = chk.available is None and chk.price is None
                q.renewal = q.renewal if q.renewal is not None else chk.renewal
                if chk.price:
                    q.price, q.sure = float(chk.price), same or name == domain
                    break
                if chk.premium and name == domain:  # what others cost says nothing about it
                    q.premium = True
                    break
            if not q.price and not q.premium:
                r = self.db.one("SELECT cost FROM purchases WHERE registrar=? AND estimated=0 AND tld=? ORDER BY id DESC LIMIT 1", (reg.key, tld))
                q.price, q.sure = (r["cost"], same) if r else (None, False)
            self._prices[key] = (time.monotonic(), q)
            return q

    def minds(self, domain: str) -> bool:
        """Do you have a limit that a price or a renewal price must be known for?"""
        return self.most(domain) is not None or bool(float(Spending.of(self.db).config().get("max_renewal") or 0))

    async def barred(self, domain: str) -> tuple[dict[str, tuple[float, str]], bool]:
        """({account: (its price, why it may not buy this name)}, whether asking again soon could change that)."""
        cfg, most, out, again = Spending.of(self.db).config(), self.most(domain), {}, []
        renewal, need = float(cfg.get("max_renewal") or 0), bool(cfg.get("need_price")) and most is not None
        if most is None and not renewal:
            return out, False

        async def one(key: str) -> None:
            try:
                reg = self.pool.get(key)
            except (KeyError, ValueError):
                return
            if not is_real(reg):
                return
            try:
                q = await asyncio.wait_for(self.quote(reg, domain), PRICE_WAIT)
            except Exception:  # noqa: BLE001 - no answer: as if it named no price
                q = Quote(failed=True)
            if most is not None and q.price and q.price > most:
                out[key] = q.price, f"price {q.price:,.2f} is over your max {most:,.2f}"
            elif need and not q.sure:
                out[key] = 1e9, f"{reg.label} doesn't say what it costs, and you chose not to buy without knowing the price"
                again.append(q.failed)
            elif renewal and (why := quotes.too_dear(domain, reg.label, q.renewal, q.premium, renewal)):
                out[key] = 1e9, why
        await asyncio.gather(*(one(a["registrar"]) for a in self.db.accounts(enabled_only=True)))
        return out, any(again)

    def score_of(self, domain: str) -> float | None:
        if not tables.ready:  # never load them here: a race may be on
            return known_scores(self.db, [domain]).get(domain)
        try:
            return ScoreService(self.db).score(domain, save=False).score
        except Exception:  # noqa: BLE001 - then it goes through one account, as usual
            return None

    def add(self, domain: str, start_at: datetime, end_at: datetime, interval_ms: int, registrar: str,
            source: str = "manual", coupon: str | None = None) -> int:
        if end_at <= start_at:
            raise ValueError("end time must be after start time")
        name = normalize(domain)
        if not name:
            raise ValueError(f"not a domain name: {domain}")
        pick(self.db, self.pool, registrar, name)  # validate now, not at drop time
        # The requests of a deleted window stay on record under its number, so that isn't given out again.
        return self.db.x(
            "INSERT INTO schedules(id, domain, start_at, end_at, interval_ms, registrar, status, created_at, source, coupon) "
            "VALUES (1 + MAX((SELECT COALESCE(MAX(id), 0) FROM schedules), (SELECT COALESCE(MAX(ref_id), 0) FROM attempts WHERE kind='schedule'), "
            "(SELECT COALESCE(MAX(ref_id), 0) FROM request_totals WHERE kind='schedule')), ?,?,?,?,?, 'queued', ?, ?, ?)",
            (name, start_at.isoformat(), end_at.isoformat(), int(interval_ms), registrar,
             now_iso(), source, (coupon or "").strip()))

    def pause(self, sid: int, paused: bool) -> None:
        row = self.db.one("SELECT * FROM schedules WHERE id=?", (sid,))
        if not row or row["status"] in ("caught", "missed"):
            return
        if paused:
            if sid in self.racers:
                self.racers[sid].stop()
            self.db.update("schedules", sid, status="paused")
        else:
            self.db.update("schedules", sid, status="queued")

    def delete(self, sid: int) -> None:
        if sid in self.racers:
            self.racers[sid].stop()
        self.db.x("DELETE FROM schedules WHERE id=?", (sid,))

    def _practice(self, row: dict) -> None:
        """Practice mode: say what the window would have done, and send nothing."""
        name, x = row["domain"], self.expect(row)
        try:
            reg = pick_all(self.db, self.pool, row["registrar"], name, None, x)[0]
        except KeyError as e:
            self.db.update("schedules", row["id"], status="missed", last_response=str(e))
            return
        score, price = known_scores(self.db, [name]).get(name), Spending.of(self.db).expected(name, reg.key)
        held = Spending.of(self.db).why_not(name, reg)
        self.db.update("schedules", row["id"], status="practiced", last_response=f"practice: {held or f'would have raced through {reg.label}'}"[:200])
        self.db.x("UPDATE watches SET status='practiced', note='Practice: a window would have raced for it' WHERE domain=? AND mode='auto'", (name,))
        if held:
            self.db.decide(name, "held", held, score, reg.key)
            return
        practice.Practice.note(self.db, name, "race", reg.key, price, score, (x["at"] if x else utcnow()).isoformat())
        self.db.decide(name, "practice", f"Would have raced for it through {reg.label}, at about ${price:,.2f}", score, reg.key)

    async def _run(self, row: dict) -> None:
        sid = row["id"]
        if row["source"] == "watch" and (why := Avoid(self.db).why_not(row["domain"])):  # you added the topic after it was planned
            self.db.update("schedules", sid, status="missed", last_response=f"not auto-registered: {why}"[:200])
            self.db.decide(row["domain"], "skipped", why)
            return
        x, name = self.expect(row), row["domain"]
        until = x["from"] - timedelta(seconds=PRICE_WAIT) if x else parse_dt(row["start_at"]) + timedelta(seconds=20)
        while True:
            dear, again = await self.barred(name)
            now = self.db.one("SELECT status FROM schedules WHERE id=?", (sid,))
            if not now or now["status"] == "paused":  # you deleted or paused it while the price was being asked
                return
            why = dear[row["registrar"]] if row["registrar"] in dear else min(dear.values()) if dear and row["registrar"] == AUTO and all(
                a["registrar"] in dear or a["registrar"] == "dryrun" for a in self.db.accounts(enabled_only=True)) else None
            if not why or not again or utcnow() >= until:
                break
            await asyncio.sleep(5)  # the registrar gave no answer, and the name isn't due yet
        if why:
            self.db.update("schedules", sid, status="missed", last_response=why[1][:200])
            self.db.decide(name, "skipped", why[1])
            return
        if practice.on(self.db):
            return self._practice(row)

        resumed = row["status"] == "running"  # the app stopped in the middle of it
        book, switch = Choice.of(self.db).book, Switch(self.db, self.pool, row["registrar"] == AUTO)
        switch.tried.update(dear)  # never go on with one of those

        def on_result(domain, reg, res):
            with self.db.quick(not res.ok):
                self.db.update("schedules", sid, last_response=f"{res.status}: {res.error_code or res.message}"[:200])
            if switch(racer, domain, reg, res, Book.span(expect), sid):
                book.drop(sid)
                for r in racer.registrars:
                    book.add(r.key, sid, Book.span(expect))

        try:
            expect = self.expect(row)
            score = self.score_of(row["domain"]) if self.db.setting("boost")["enabled"] else None
            regs = pick_all(self.db, self.pool, row["registrar"], row["domain"], score, expect, who=sid)
            regs = [r for r in regs if r.key not in dear] or [self.pool.get(Choice.of(self.db).place(row["domain"], Book.span(expect), avoid=set(dear), who=sid))]
            if regs[0].key in dear:
                raise KeyError(dear[regs[0].key][1])
            for r in regs:
                book.add(r.key, sid, Book.span(expect))
            racer = Racer(self.db, "schedule", sid, [row["domain"]], regs, row["interval_ms"], parse_dt(row["end_at"]),
                          on_result=on_result, coupon=row.get("coupon"), expect=expect, since=parse_dt(row["start_at"]),
                          scores=known_scores(self.db, [row["domain"]]),
                          fast_ms=int(self.db.setting("droptimes")["fast_ms"] or 200),
                          first=bool((self.db.one("SELECT top FROM watches WHERE domain=?", (row["domain"],)) or {}).get("top")))
        except KeyError as e:
            book.drop(sid)
            self.db.update("schedules", sid, status="missed", last_response=str(e))
            return
        self.racers[sid] = racer
        if resumed:
            self.db.decide(row["domain"], "resumed", "DropCatch had stopped in the middle of this window, and went on with it")
            settle_all(regs, [row["domain"]])
        if expect:  # kept to compare with what really happened (results.py)
            self.db.update("schedules", sid, expected_at=expect["at"].isoformat())
        try:
            caught = await racer.run()
        finally:
            self.racers.pop(sid, None)
            book.drop(sid)
        cur = self.db.one("SELECT status FROM schedules WHERE id=?", (sid,))
        if not cur:
            return
        if caught:
            self.db.update("schedules", sid, status="caught", caught_by=caught[row["domain"]])
            self.db.x("UPDATE watches SET status='secured' WHERE domain=?", (row["domain"],))
            self.db.decide(row["domain"], "bought", "Caught in its drop window", score, caught[row["domain"]])
            await self.notifier.send("caught", f"Caught {row['domain']}",
                                     f"{row['domain']} was registered through {caught[row['domain']]} "
                                     f"in its scheduled window.")
        elif cur["status"] in ("queued", "armed", "running"):  # it may have been over before the clock marked it as running
            if utcnow() >= parse_dt(row["end_at"]):
                self.db.update("schedules", sid, status="missed")
                n = self.db.attempt_stats("schedule", sid)
                last = self.db.one("SELECT last_response r FROM schedules WHERE id=?", (sid,))["r"]
                self.db.decide(row["domain"], "missed", f"The window ended after {n['sent']:,} requests without it. Last answer: {last or 'none'}", score)
            else:  # stopped by the master switch
                self.db.update("schedules", sid, status="armed")

    async def warm(self, row: dict) -> None:
        """Connections open and signed in before the window starts."""
        try:
            for reg in pick_all(self.db, self.pool, row["registrar"], row["domain"], known_scores(self.db, [row["domain"]]).get(row["domain"])):
                if is_real(reg):
                    await reg.warm()
                    await reg.prepare(row["domain"])
        except (KeyError, ValueError):
            pass  # the window itself says so

    def tick(self) -> None:
        now = utcnow()
        enabled = self.db.setting("schedule_enabled")
        if not enabled:
            for r in list(self.racers.values()):
                r.stop()
        for row in self.db.q("SELECT * FROM schedules WHERE status IN ('queued','armed','running')"):
            start, end = parse_dt(row["start_at"]), parse_dt(row["end_at"])
            if enabled and row["id"] not in self._priced and timedelta(seconds=10) < start - now <= PRICE_AHEAD:
                self._priced.add(row["id"])
                if self.minds(row["domain"]):
                    keep(self.barred(row["domain"]))  # the answer is there when the window opens
            if row["id"] in self._starting or row["id"] in self.racers:
                if start <= now and row["status"] != "running":
                    self.db.update("schedules", row["id"], status="running")
            elif now >= end:
                self.db.update("schedules", row["id"], status="missed")
            elif start - self.AHEAD <= now and enabled:
                if start <= now:
                    self.db.update("schedules", row["id"], status="running")
                self._starting.add(row["id"])
                keep(self._run(row)).add_done_callback(lambda _, i=row["id"]: self._starting.discard(i))
            elif enabled and row["id"] not in self._warm and timedelta(0) < start - now <= timedelta(seconds=10):
                self._warm.add(row["id"])
                keep(self.warm(row))
            elif now < start and row["status"] == "queued" and start - now <= timedelta(minutes=self.ARM_MINUTES):
                self.db.update("schedules", row["id"], status="armed")

    def follow(self) -> None:
        """Today's run is a little early or late: the races that are on move with it."""
        if not self.live or not self.racers or time.monotonic() - self._told[0] < 2 and self.live.version == self._told[1]:
            return
        self._told = (time.monotonic(), self.live.version)
        for sid, racer in list(self.racers.items()):
            if racer.expect and (row := self.db.one("SELECT * FROM schedules WHERE id=?", (sid,))) and (x := self.expect(row)):
                racer.expect = x
                if utcnow() < x["at"] and abs((x["at"] - (parse_dt(row["expected_at"]) or utcnow())).total_seconds()) >= 1:
                    with self.db.quick():  # what it thought until the moment came: results.py compares that with the real one
                        self.db.update("schedules", sid, expected_at=x["at"].isoformat())

    def arrange(self, domain: str, first: bool | None, registrar: str | None) -> None:
        """For names that drop together: this one goes first, or another account races for it."""
        if not self.db.one("SELECT 1 FROM watches WHERE domain=? AND mode='auto'", (domain,)):
            raise LookupError("you aren't racing for this name")
        if registrar is not None:
            if registrar != AUTO and not any(a["registrar"] == registrar for a in self.db.accounts(enabled_only=True)):
                raise KeyError("that account isn't switched on")
            pick(self.db, self.pool, registrar, domain)
            if self.db.one("SELECT 1 FROM schedules WHERE domain=? AND status='running'", (domain,)):
                raise KeyError("its window is open already: the account can't be changed any more")
            self.db.x("UPDATE watches SET registrar=? WHERE domain=?", (registrar, domain))
            self.db.x("UPDATE schedules SET registrar=? WHERE domain=? AND status IN ('queued', 'armed', 'paused')", (registrar, domain))
        if first is not None:
            self.db.x("UPDATE watches SET top=? WHERE domain=?", (int(bool(first)), domain))
            for racer in self.racers.values():
                if domain in racer.pending:
                    racer.first = bool(first)

    async def loop(self) -> None:
        while True:
            try:
                self.tick()
                self.follow()
            except Exception:  # noqa: BLE001
                log.exception("scheduler tick failed")
            await asyncio.sleep(0.5)


# --------------------------------------------------------------------------- registry watches

STAGE_TO_STATUS = {
    Stage.ACTIVE: "taken", Stage.GRACE: "expired", Stage.REDEMPTION: "redemption",
    Stage.PENDING_DELETE: "pending_delete", Stage.AVAILABLE: "available", Stage.UNKNOWN: "taken",
}
# A free name keeps being tried while the registry shows it free. Only real account problems (bad
# credentials, no funds, premium or over-price refusals) count, and 5 of those in a row stop the watch
# as "needs_attention": you didn't lose the name, the account needs fixing. Taken, rate-limited and
# timed-out attempts never count. A name is "lost" only when the registry shows someone else has it.
MAX_REJECTIONS = 5
RETRY_FREE_SECONDS = 10
AT_ONCE, A_SECOND = 40, 4  # lookups under way together, and started each second
RETRY_HELD_SECONDS = 60  # held back by your spending limits or the stop button
RETRY_TOLD_SECONDS = 600  # free, and you were told: DropCatch doesn't buy it by itself
TRANSIENT = (TAKEN, RATE_LIMITED, TIMEOUT)
STOPPED = ("secured", "lost", "needs_attention", "practiced")
# Add such a name once more and it starts again. A name you really own doesn't.
AGAIN = ("(status IN ('lost', 'needs_attention', 'practiced') OR status='secured' AND NOT EXISTS "
         "(SELECT 1 FROM portfolio p WHERE p.domain=watches.domain AND p.status='owned'))")
SET_UP = ("every_min", "registrar", "mode", "auto_window", "max_price", "coupon", "min_score")  # what you chose for a watch
YOURS_ALREADY = "You already have this name"
TOO_LATE = "You pressed Register, but someone else has it"
ONE_MOMENT = "DropCatch is asking about this name right now. Try again in a moment"


def buttons_for(w: dict) -> list[list[tuple[str, str]]]:
    """What you can press under a Telegram alert (telegram_bot.py)."""
    ref = f"{w['id']}:{zlib.crc32(w['domain'].encode()):x}"  # a deleted watch's number can be used again
    return [[("Register", f"r:{ref}"), ("Skip", f"s:{ref}")], [("Stop all buying", "x")]]


class Watcher:
    def __init__(self, db: DB, pool: RegistrarPool, notifier: Notifier, rdap: RdapClient,
                 scheduler: Scheduler):
        self.db, self.pool, self.notifier, self.rdap, self.scheduler = db, pool, notifier, rdap, scheduler
        self.scorer = ScoreService(db)
        self.avoid = Avoid(db)
        self.twins = Twins(db)
        self.on_out = None  # set by the app: a planned name won't be bought after all (droplists.py puts the next one in)
        self.trademarks = None  # set by the app: keeps auto-register away from registered brand names
        self._busy: set[int] = set()

    def add(self, domains: list[str], every_min: int, registrar: str, mode: str = "auto",
            auto_window: bool = True, max_price: float | None = None, coupon: str | None = None,
            min_score: float | None = None, keep: bool = False) -> int:
        """keep: a name that is to be bought by itself already stays as you set it up."""
        pick(self.db, self.pool, registrar)
        rows, names = [], clean(domains)[0]
        if keep:
            buys = {r["domain"] for r in self.db.among(f"SELECT domain FROM watches WHERE mode='auto' AND NOT {AGAIN} AND domain IN", names)}
            names = [d for d in names if d not in buys]
        for d in names:
            try:
                score = self.scorer.score(d).score
            except Exception:  # noqa: BLE001 - scoring is advisory; never block a watch on it
                score = None
            rows.append((d, max(1, int(every_min)), registrar, mode, int(auto_window), max_price, now_iso(), (coupon or "").strip(), min_score, score))
        return self.db.many(
            "INSERT INTO watches(domain, every_min, registrar, mode, auto_window, max_price, next_check, coupon, "
            "min_score, score) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(domain) DO UPDATE SET "
            "every_min=excluded.every_min, registrar=excluded.registrar, mode=excluded.mode, "
            "auto_window=excluded.auto_window, max_price=excluded.max_price, coupon=excluded.coupon, "
            "min_score=excluded.min_score, score=excluded.score, "
            f"rejections=CASE WHEN {AGAIN} THEN 0 ELSE rejections END, notified=CASE WHEN {AGAIN} THEN 0 ELSE notified END, "
            f"available_since=CASE WHEN {AGAIN} THEN NULL ELSE available_since END, "
            f"next_check=CASE WHEN {AGAIN} THEN excluded.next_check ELSE next_check END, status=CASE WHEN {AGAIN} THEN 'queued' ELSE status END", rows, safe=True)

    def below_gate(self, w: dict) -> str | None:
        """Why an auto watch must not buy this name, or None. Uses your current weights."""
        limit = self.scorer.threshold(w.get("min_score"))
        if limit is None:
            return None
        try:
            score = self.scorer.score(w["domain"]).score
        except Exception:  # noqa: BLE001
            return None
        if score != w.get("score"):
            with self.db.quick():
                self.db.update("watches", w["id"], score=score)
        extra = Use(self.db).bonus(w["domain"]) if score < limit else 0
        if score + extra < limit:
            return f"score {score}{f' + {extra:g} bonus' if extra else ''} is below your minimum {limit:g}: not auto-registered"
        return None

    async def check(self, wid: int) -> None:
        if wid in self._busy:
            return
        self._busy.add(wid)
        try:
            await self._check(wid)
        finally:
            self._busy.discard(wid)

    # ---- you pressed Register
    async def _my_turn(self, wid: int, wait: float = 40.0) -> bool:
        """Your click waits until the app's own look at this name, or its order, is over: one after the other, so that no
        name is ordered twice and no click is lost."""
        end = time.monotonic() + wait
        while wid in self._busy:
            if time.monotonic() > end:
                return False
            await asyncio.sleep(0.02)
        return True

    def owned(self, domain: str) -> bool:
        return self.db.one("SELECT 1 FROM portfolio WHERE domain=? AND status='owned'", (domain,)) is not None

    async def press(self, wid: int) -> dict:
        """You pressed Register for a name on Auto-register, in the app or in Telegram."""
        if not await self._my_turn(wid):
            return {"ok": False, "message": ONE_MOMENT}
        w = self.db.one("SELECT domain FROM watches WHERE id=?", (wid,))
        if w and self.owned(w["domain"]):
            return {"ok": False, "message": YOURS_ALREADY}
        self._busy.add(wid)
        try:
            return await self.register_now(wid, manual=True)
        finally:
            self._busy.discard(wid)

    def own_coupon(self, name: str, registrar: str) -> str:
        """The coupon you gave this name on Auto-register, where it counts for this account too. "": the account's own."""
        w = self.db.one("SELECT coupon, registrar FROM watches WHERE domain=?", (name,))
        return (w["coupon"] or "") if w and w["registrar"] in (registrar, "auto") else ""

    async def buy(self, domain: str, registrar: str, price: float | None = None, free: bool = False, sure: bool = False, account: str = "") -> dict:
        """You pressed Register for a name on one of the lists. It goes through Auto-register, so every request is written
        down, you are told as usual, and it is tried again while the name stays free. What you had chosen for this name
        there comes back when it isn't free.

        price: what you were shown. free: the account has just said that it is free, so the registry isn't asked first.
        sure: you were told about a trademark, and pressed Register all the same. account: whose price you saw, where you
        chose "Best for the name": this order goes there, whichever one is the best by now."""
        name = normalize(domain)
        if not name:
            return {"ok": False, "status": "unknown", "message": "not a domain name"}
        reg = pick(self.db, self.pool, account or registrar, name)
        if self.owned(name):
            return {"ok": False, "status": "secured", "message": YOURS_ALREADY}
        if why := Spending.of(self.db).why_not(name, reg, manual=True):
            return {"ok": False, "status": "unknown", "message": why}
        if not self.scorer.warm():
            await asyncio.to_thread(self.scorer.get_warm)
        old = self.db.one("SELECT id FROM watches WHERE domain=?", (name,))
        if old:
            if not await self._my_turn(old["id"]):
                return {"ok": False, "status": "unknown", "message": ONE_MOMENT}
            if self.owned(name):  # the app bought it while you pressed
                return {"ok": True, "status": "secured", "message": "registered"}
            old = self.db.one("SELECT * FROM watches WHERE id=?", (old["id"],))
        had = old or {"every_min": 60, "auto_window": 0, "coupon": "", "registrar": "", "status": "lost", "max_price": None}
        self.add([name], had["every_min"], registrar, "auto", bool(had["auto_window"]), None, self.own_coupon(name, registrar), 0)
        wid = self.db.one("SELECT id FROM watches WHERE domain=?", (name,))["id"]
        self._busy.add(wid)
        try:
            got = await self._check(wid, True, free and is_real(reg), sure, reg.key) or {}
            w = self.db.one("SELECT status, note FROM watches WHERE id=?", (wid,))
            if not w:  # deleted meanwhile
                return {"ok": self.owned(name), "status": "secured" if self.owned(name) else "unknown", "message": "removed from Auto-register"}
            state, say, back = "available", " ".join(filter(None, (got.get("from", "") and f"{got['from']}:", got.get("message") or w["note"]))), {}
            if w["status"] == "secured":
                state = "secured" if self.owned(name) else "available"  # the simulator bought nothing
            elif got.get("ask") or not got.get("told", True):
                state = "available" if got.get("told", True) else "unknown"
                back = {k: old[k] for k in SET_UP} if old else {"mode": "notify"}
            elif w["status"] in ("available", "needs_attention"):  # from now on DropCatch tries by itself, up to the price you saw
                back = {"max_price": max(had["max_price"], price or 0)} if had["max_price"] is not None else {}
            else:
                state = "taken" if w["status"] in ("taken", "lost") else w["status"]
                say = (got.get("unsure") or "someone else has it") if state == "taken" else f"it isn't free yet ({state.replace('_', ' ')})"
                back = {k: old[k] for k in SET_UP} if old else {"mode": "notify"}  # one that drops later: you are told when it is free
                if state == "taken" and had["status"] in STOPPED and not got.get("unsure"):
                    back |= {"status": "lost"}
            if back:
                self.db.update("watches", wid, **back)
            on = bool(self.db.setting("watch_enabled"))
            tries = state == "available" == w["status"] and not got.get("ask") and on
            if got.get("silent"):
                say += f". It may have gone through: {'DropCatch asks again in a minute' if on else 'look in your account there'}"
            # account: it is the account that refuses. ask: press once more if you want it all the same. tries: DropCatch goes on by itself.
            # open: nobody knows yet what became of the order. no_coupon: it is yours, but your coupon didn't count, and why
            return {"ok": w["status"] == "secured", "status": state, "message": say, "label": got.get("label", reg.label), "account": got.get("account", False),
                    "ask": got.get("ask", False), "tries": tries, "open": got.get("status") == TIMEOUT or bool(got.get("unsure")),
                    "no_coupon": got.get("no_coupon", "")}
        finally:
            self._busy.discard(wid)

    async def _order_yours(self, w: dict, sure: bool, account: str, told: bool = True) -> dict:
        """Your click. told: the account or the registry says that the name is free. Where neither of them answers, the
        registrar has the last word; one that refuses it too leaves the name as unknown as it was: no list calls it free."""
        later = {"next_check": (utcnow() + timedelta(minutes=w["every_min"])).isoformat()}
        free = {"status": "available", "available_since": w["available_since"] or now_iso(), "next_check": (utcnow() + timedelta(seconds=RETRY_FREE_SECONDS)).isoformat()}
        with self.db.quick():
            self.db.update("watches", w["id"], checks=w["checks"] + 1, last_checked=now_iso(), **(free if told else later))
        if self.trademarks and not sure and (mark := await self.trademarks.why_not(w["domain"])):
            mark = mark.removesuffix(": not auto-registered")
            self.db.update("watches", w["id"], notified=1, note=f"{mark}. Press Register again to buy it all the same")
            self.db.decide(w["domain"], "skipped", mark, w["score"])
            return {"ok": False, "ask": True, "told": told, "message": f"{mark}. Press Register again to buy it all the same"}
        if told or is_real(self.pool.get(account)):
            res = await self.register_now(w["id"], True, account)
        else:
            res = {"ok": False, "message": "the registry doesn't answer, so nobody knows whether it is free"}
        if res.get("status") == TAKEN:
            try:
                st = await self.rdap.lookup_any(w["domain"])
            except Exception:  # noqa: BLE001 - no answer
                told = False
            else:  # that counts: someone else has it, it isn't free yet, or it is free all the same
                fields = self._heard({**w, "status": "available"} if told else w, st)
                told = True
                if fields["status"] in ("taken", "lost"):
                    if late := await self._after_all(w, fields):
                        return {**late, "told": True}
                    self._too_late(w, **fields)
                else:
                    self.db.update("watches", w["id"], **(free if fields["status"] == "available" else fields))
        if not told and not res["ok"]:
            if res.get("silent"):
                later["next_check"] = (utcnow() + timedelta(seconds=RETRY_HELD_SECONDS)).isoformat()
            self.db.update("watches", w["id"], status=w["status"] if w["status"] in ("taken", *DROPPING) else "error", available_since=None, **later,
                           note=(f"the registry doesn't answer; {res['from']}: {res['message']}" if res.get("from") else f"not ordered: {res['message']}")[:300])
        return {**res, "told": told or res["ok"]}

    def _heard(self, w: dict, st: DomainState) -> dict:
        """What the registry says about a name, as its watch keeps it."""
        status = STAGE_TO_STATUS.get(st.stage, "taken")
        if status == "taken" and w["status"] in ("available", "registering"):
            status = "lost"
        return dict(checks=w["checks"] + 1, last_checked=now_iso(), next_check=(utcnow() + timedelta(minutes=w["every_min"])).isoformat(), source=st.source,
                    estimated_drop=st.estimated_drop.isoformat() if st.estimated_drop else None, confidence=st.confidence, note=st.note, status=status)

    async def _after_all(self, w: dict, fields: dict) -> dict | None:
        """Someone has the name now, says the registry. It may be you: an order that got no answer, or isn't finished, can
        have gone through. So its account is asked before a name is called lost. None: it isn't there."""
        name, unsure = w["domain"], ""
        if any(name in r.pending for r in self.scheduler.racers.values()):
            return None  # its window is still open, and finds out by itself
        for r in self.db.q("SELECT registrar, MAX(CASE WHEN status='timeout' THEN id END) sent, MAX(CASE WHEN status IN ('taken', 'caught') THEN id END) told "
                           "FROM attempts WHERE domain=? AND at > ? GROUP BY registrar", (name, (utcnow() - timedelta(days=2)).isoformat())):
            try:
                reg = self.pool.get(r["registrar"])
            except (KeyError, ValueError):
                continue  # that account is gone
            if not is_real(reg) or (r["sent"] or 0) <= (r["told"] or 0) and name not in reg._unsure:
                continue
            mine = await reg.after_all(name)
            if mine is None:
                unsure = unsure or reg.label
                continue
            self.db.log_attempt("watch", w["id"], name, reg.key, CAUGHT if mine else TAKEN, "", None, f"asked again: {'' if mine else 'not '}in your account")
            if mine:
                await came_through(self.db, self.notifier, reg, name, "watch", "The order went through after all")
                return {"ok": True, "message": "registered", "label": reg.label}
            Spending.of(self.db).settled(name, reg)
            if w["available_since"]:
                fields["status"] = "lost"
        if not unsure:
            return None
        say = f"registered now, maybe by you: {unsure} doesn't say what became of the order. Look in your account there"
        self.db.update("watches", w["id"], **{**fields, "status": "taken", "note": say})
        if w["status"] != "taken":  # told once. The account is asked again each time the name is looked at
            self.db.decide(name, "failed", say[0].upper() + say[1:], w["score"])
            await self.notifier.send("caught", f"{name} may be yours", f"{name} is {say}.")
        return {"ok": False, "unsure": say}

    def _too_late(self, w: dict, **fields) -> None:
        self.db.update("watches", w["id"], **{**fields, "note": TOO_LATE})
        self.db.decide(w["domain"], "lost", TOO_LATE, w["score"])

    async def _check(self, wid: int, manual: bool = False, free: bool = False, sure: bool = False, account: str = "") -> dict | None:
        """manual: you pressed Register (buy()), so your minimum and your rules for automatic buying don't count."""
        w = self.db.one("SELECT * FROM watches WHERE id=?", (wid,))
        if not w or w["status"] in ("secured", "lost", "practiced"):
            return
        now = utcnow()
        nxt = (now + timedelta(minutes=w["every_min"])).isoformat()
        if w["mode"] == "auto" and (manual or w["status"] in ("pending_delete", "available")):
            self._ready(w)
        if free:
            return await self._order_yours(w, sure, account)
        try:
            st = await self.rdap.lookup_any(w["domain"])
        except Exception as e:  # noqa: BLE001 - a failed lookup is never treated as available
            if manual:
                return await self._order_yours(w, sure, account, w["status"] == "available")
            with self.db.quick():
                self.db.update("watches", wid, checks=w["checks"] + 1, last_checked=now_iso(), next_check=nxt,
                               note=f"lookup failed, will retry: {e}"[:300],
                               status="error" if w["status"] == "queued" else w["status"])
            return

        fields = self._heard(w, st)
        if fields["status"] in ("taken", "lost") and (late := await self._after_all(w, fields)):
            return late
        status = fields["status"]
        if manual:
            if status == "available":
                return await self._order_yours(w, sure, account)
            return self._too_late(w, **fields) if status in ("taken", "lost") else self.db.update("watches", wid, **fields)

        auto = w["mode"] == "auto"
        buys = auto and status in ("pending_delete", "available")
        if buys and not self.scorer.warm():
            await asyncio.to_thread(self.scorer.get_warm)  # seconds of reading: never where it holds up a race
        gate = self.below_gate(w) if buys else None
        if buys and not gate and (why := self.avoid.why_not(w["domain"])):
            gate = f"not auto-registered: {why}"
        if buys and not gate and self.trademarks:
            gate = await self.trademarks.why_not(w["domain"])
        if buys and not gate:
            most, year = float(Spending.of(self.db).config().get("max_renewal") or 0), quotes.usual_renewal(w["domain"])
            if most and year and year > most:
                gate = f"not auto-registered: .{w['domain'].partition('.')[2]} names usually renew at ${year:,.2f} a year, over your limit of ${most:,.2f}"
        if gate:
            auto = False
            fields["note"] = gate
            self.db.decide(w["domain"], "skipped", gate.removeprefix("not auto-registered: "), w["score"])
        if w["mode"] == "auto" and self.on_out and w["status"] in ("queued", "pending_delete", "expired", "redemption", "error") and (gate or status == "taken"):
            await asyncio.to_thread(self.on_out, w["domain"], (gate or "the owner renewed it").removeprefix("not auto-registered: "))
        if status == "pending_delete" and w["auto_window"] and auto and st.estimated_drop:
            self._arm_window(w, st.estimated_drop)

        if status == "lost":
            self.db.update("watches", wid, **fields)
            self.db.decide(w["domain"], "lost", "Someone else registered it", w["score"])
            await self.notifier.send("lost", f"Lost {w['domain']}", f"{w['domain']} was registered by someone else.")
            return

        if status == "available":
            fields["available_since"] = w["available_since"] or now_iso()
            fields["next_check"] = (now + timedelta(seconds=RETRY_FREE_SECONDS if auto else RETRY_TOLD_SECONDS)).isoformat()
            with self.db.quick():
                self.db.update("watches", wid, **fields)
            if auto:
                await self.register_now(wid)
            elif not w["notified"]:
                self.db.update("watches", wid, notified=1)
                await self.notifier.send("available", f"{w['domain']} is available",
                                         f"{w['domain']} is free to register right now. "
                                         "Open DropCatch and press Register now to buy it.", buttons=buttons_for(w))
            return
        with self.db.quick():  # hundreds of these in an hour, and the next one finds the same again
            self.db.update("watches", wid, **fields)

    def _ready(self, w: dict) -> None:
        """The way to the registrar opens while the registry is still being asked: if the name is free, the order leaves at once."""
        try:
            for reg in pick_all(self.db, self.pool, w["registrar"], w["domain"], w["score"]):
                if is_real(reg):
                    reg.keep()
        except (KeyError, ValueError):
            pass  # the order itself says so

    def _arm_window(self, w: dict, drop: datetime) -> None:
        drop = (self.scheduler.times.exact(w["domain"]) if self.scheduler.times else None) or drop
        exists = self.db.one("SELECT id FROM schedules WHERE domain=? AND status NOT IN ('missed')", (w["domain"],))
        if exists:
            return
        win = self.db.setting("window")
        try:
            self.scheduler.add(w["domain"], drop - timedelta(minutes=win["lead_minutes"]),
                               drop + timedelta(minutes=win["after_minutes"]), win["interval_ms"],
                               w["registrar"], source="watch", coupon=w.get("coupon"))
            log.info("armed a drop window for %s at %s", w["domain"], drop)
            twin = self.twins.note(w["domain"])
            self.db.decide(w["domain"], "planned", f"Drops around {drop:%d %b %H:%M} UTC, and passes your minimum and your rules" + (f". {twin}" if twin else ""), w["score"])
        except (KeyError, ValueError) as e:
            log.warning("could not arm window for %s: %s", w["domain"], e)

    async def _held(self, w: dict, why: str, manual: bool = False) -> dict:
        """Free, but your limits or the stop button hold it back: tell you once, look again every minute."""
        reg = pick(self.db, self.pool, w["registrar"], w["domain"])
        full = Spending.of(self.db).why_not(w["domain"], reg, waiting=False)
        if full:
            self.db.decide(w["domain"], "held", why, w["score"], reg.key)
        self.db.update("watches", w["id"], status="available", note=f"not bought: {why}",
                       next_check=(utcnow() + timedelta(seconds=RETRY_HELD_SECONDS if full else RETRY_FREE_SECONDS)).isoformat())
        if full and not manual and not w["notified"]:
            self.db.update("watches", w["id"], notified=1)
            await self.notifier.send("available", f"{w['domain']} is available, not bought",
                                     f"{w['domain']} is free to register, but DropCatch held back: {why}. Press Register "
                                     f"in the app to buy it anyway, or change the limits under Settings.", buttons=buttons_for(w))
        return {"ok": False, "message": why}

    async def register_now(self, wid: int, manual: bool = False, account: str = "") -> dict:
        """manual: you pressed Register, so the spending limits don't apply (the stop button still does)."""
        w = self.db.one("SELECT * FROM watches WHERE id=?", (wid,))
        if not w:
            return {"ok": False, "message": "not found"}
        regs = [pick(self.db, self.pool, account or w["registrar"], w["domain"])] if manual \
            else pick_all(self.db, self.pool, w["registrar"], w["domain"], w["score"])
        for reg in regs:  # already free: the next account gets it at once when one refuses for a reason of its own
            res = await self._try(w, reg, manual)
            if res.pop("next", False) and reg is not regs[-1]:
                w = self.db.one("SELECT * FROM watches WHERE id=?", (wid,))
                if w:
                    continue
            break
        return res

    async def _try(self, w: dict, reg, manual: bool) -> dict:
        spending = Spending.of(self.db)
        if why := spending.why_not(w["domain"], reg, manual) if manual else await spending.room(w["domain"], reg, FREE):
            return await self._held(w, why, manual)
        try:
            return await self._order(w, reg, manual, spending)
        finally:
            spending.unwant(w["domain"])

    async def _order(self, w: dict, reg, manual: bool, spending: Spending) -> dict:
        wid, chk = w["id"], None
        if w["max_price"] is not None:
            chk = await reg.check(w["domain"])
            if chk.price is not None and chk.price > w["max_price"]:
                msg = f"price {chk.price} is over your max {w['max_price']}"
                self.db.update("watches", wid, status="available", note=msg)
                self.db.decide(w["domain"], "skipped", msg, w["score"], reg.key)
                return {"ok": False, "message": msg, "next": True}
            if chk.price is None and not manual and spending.config().get("need_price") and not (await self.scheduler.quote(reg, w["domain"])).sure:
                msg = f"{reg.label} doesn't say what it costs, and you chose not to buy without knowing the price"
                self.db.update("watches", wid, status="available", note=msg)
                self.db.decide(w["domain"], "skipped", msg, w["score"], reg.key)
                return {"ok": False, "message": msg, "next": True}
        if not manual and (most := float(spending.config().get("max_renewal") or 0)):
            chk = chk or await reg.check(w["domain"])
            if msg := quotes.too_dear(w["domain"], reg.label, chk.renewal, chk.premium, most):
                self.db.update("watches", wid, status="available", note=msg)
                self.db.decide(w["domain"], "skipped", msg, w["score"], reg.key)
                return {"ok": False, "message": msg, "next": True}
        if not manual and spending.practice():
            chk = chk or await reg.check(w["domain"])
            price = chk.price if chk.price is not None else spending.expected(w["domain"], reg.key)
            practice.Practice.note(self.db, w["domain"], "free", reg.key, price, w["score"], renewal=chk.renewal)
            spending.fresh()
            msg = f"would have bought it at {reg.label} for about ${price:,.2f}"
            self.db.update("watches", wid, status="practiced", note=f"Practice: {msg}")
            self.db.decide(w["domain"], "practice", f"Free after the drop: {msg}", w["score"], reg.key)
            return {"ok": False, "message": f"practice mode: {msg}"}
        self.db.update("watches", wid, status="registering")
        lane = Lane.of(reg)  # windows use the same account: wait for a turn inside its limit
        if not await lane.turn(w["domain"], YOURS if manual else FREE):
            msg = f"{reg.label} is busy with other names; trying again"
            self.db.update("watches", wid, status="available", note=msg)
            return {"ok": False, "message": msg, "next": True}
        t = time.monotonic()
        try:
            res = await spending.buy(w["domain"], reg, w.get("coupon"), manual, "watch")
        finally:
            lane.release(w["domain"])
        if res.error_code == BLOCKED:
            return await self._held(w, res.message, manual)
        self.db.log_attempt("watch", wid, w["domain"], reg.key, res.status, res.error_code, res.http_status,
                            res.message, round((time.monotonic() - t) * 1000))
        if res.status == CAUGHT:
            self.db.update("watches", wid, status="secured", note=res.message)
            self.db.decide(w["domain"], "bought", "You pressed Register" if manual else "Free, and it passes your minimum and your rules", w["score"], reg.key)
            await self.notifier.send("caught", f"Secured {w['domain']}",
                                     f"{w['domain']} was registered through {reg.label}." + (f" {res.no_coupon}" if res.no_coupon else ""))
            return {"ok": True, "message": res.message, "no_coupon": res.no_coupon}
        if res.status in TRANSIENT:
            # Not counted: keep trying for as long as the registry shows the name free.
            self.db.update("watches", wid, status="available", rejections=0,
                           note=f"{res.status.replace('_', ' ')}: {res.message}; trying again"[:300])
            return {"ok": False, "message": res.message, "next": res.status == RATE_LIMITED, "status": res.status, "from": reg.label,
                    "silent": res.status == TIMEOUT and res.error_code != "PENDING"}
        rejections = w["rejections"] + 1
        if rejections >= MAX_REJECTIONS:
            self.db.update("watches", wid, status="needs_attention", rejections=rejections,
                           note=f"{rejections} account errors in a row, stopped: {res.message}"[:300])
            self.db.decide(w["domain"], "failed", f"{reg.label} refused it {rejections} times in a row: {res.message}", w["score"], reg.key)
            await self.notifier.send("lost", f"{w['domain']} needs attention",
                                     f"{w['domain']} is still free, but {reg.label} refused it {rejections} times "
                                     f"in a row, so auto-register stopped. Last error: {res.message}. Fix the "
                                     f"account, then add the name again or press Check now to resume.")
        else:
            self.db.update("watches", wid, status="available", rejections=rejections,
                           note=f"account error {rejections}/{MAX_REJECTIONS}: {res.message}"[:300])
        # an accepted order that isn't settled yet may still be charged: no second account for that one
        return {"ok": False, "message": res.message, "next": res.error_code != "PENDING", "account": account_trouble(res), "from": reg.label}

    async def loop(self) -> None:
        while True:
            try:
                if self.db.setting("watch_enabled"):
                    self.look()
            except Exception:  # noqa: BLE001
                log.exception("watch loop failed")
            await asyncio.sleep(1)

    def look(self) -> int:
        """Start the lookups that are due, each on its own: a registry that takes half a minute to answer only holds up its
        own names. Free ones go first and always; of the others a few a second, and not more than AT_ONCE under way."""
        due = self.db.q("SELECT id, status FROM watches WHERE status NOT IN ('secured','lost','needs_attention','practiced') "
                        "AND (next_check IS NULL OR next_check <= ?) ORDER BY status='available' DESC, next_check LIMIT ?",
                        (now_iso(), 2 * AT_ONCE + len(self._busy)))
        due = [r for r in due if r["id"] not in self._busy]
        free = [r for r in due if r["status"] == "available"][:AT_ONCE]
        go = free + [r for r in due if r["status"] != "available"][:max(0, min(A_SECOND, AT_ONCE - len(self._busy)))]
        for r in go:
            keep(self._alone(r["id"]))
        return len(go)

    async def _alone(self, wid: int) -> None:
        try:
            await self.check(wid)
        except Exception:  # noqa: BLE001
            log.exception("watch %s could not be checked", wid)
