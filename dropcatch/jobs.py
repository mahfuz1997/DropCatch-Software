"""Background services: manual races, scheduled drop windows and registry watches."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import zlib
from datetime import datetime, timedelta

from .avoid import Avoid
from .rivals import Use
from .choice import AUTO, Book, Choice, pick, pick_all
from .db import DB, now_iso, parse_dt
from .engine import Racer, RegistrarPool, utcnow
from .lanes import FREE, YOURS, Lane
from .lifecycle import Stage
from .money import BLOCKED, Spending, is_real
from .names import clean, normalize
from .notify import Notifier
from .rdap import RdapClient
from .registrars import CAUGHT
from .registrars.base import ERROR, RATE_LIMITED, TAKEN, TIMEOUT
from .scoring.service import ScoreService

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
        racer = Racer(self.db, "race", rid, domains, regs, int(interval_ms),
                      utcnow() + timedelta(seconds=max_seconds), coupon=coupon, scores=known_scores(self.db, domains))
        self.racers[rid] = racer
        asyncio.create_task(self._run(rid, racer))
        return rid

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
        """Races don't survive a restart: mark any left 'running' as stopped."""
        self.db.x("UPDATE races SET status='stopped', ended_at=? WHERE status='running'", (now_iso(),))


# --------------------------------------------------------------------------- scheduled windows

class Scheduler:
    ARM_MINUTES = 10
    REFUSALS = 3  # account errors in a row before a "Best for the name" window goes on with another account

    def __init__(self, db: DB, pool: RegistrarPool, notifier: Notifier):
        self.db, self.pool, self.notifier = db, pool, notifier
        self.racers: dict[int, Racer] = {}
        self.times = None  # set by the app: when each name should drop (droptimes.py)

    def expect(self, row: dict) -> dict | None:
        return self.times.expect(row["domain"], parse_dt(row["start_at"]), parse_dt(row["end_at"])) if self.times else None

    def score_of(self, domain: str) -> float | None:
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
        return self.db.x(
            "INSERT INTO schedules(domain, start_at, end_at, interval_ms, registrar, status, created_at, source, coupon) "
            "VALUES (?,?,?,?,?, 'queued', ?, ?, ?)",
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

    async def _run(self, row: dict) -> None:
        sid = row["id"]
        if row["source"] == "watch" and (why := Avoid(self.db).why_not(row["domain"])):  # you added the topic after it was planned
            self.db.update("schedules", sid, status="missed", last_response=f"not auto-registered: {why}"[:200])
            return

        book, bad, tried = Choice.of(self.db).book, {}, set()

        def on_result(domain, reg, res):
            with self.db.quick(not res.ok):
                self.db.update("schedules", sid, last_response=f"{res.status}: {res.error_code or res.message}"[:200])
            if res.error_code == BLOCKED or row["registrar"] != AUTO:
                return
            bad[reg.key] = bad.get(reg.key, 0) + 1 if res.status == ERROR and res.error_code != "PENDING" else 0
            if bad[reg.key] >= self.REFUSALS and reg in racer.registrars and is_real(reg):
                tried.update((reg.key, *(r.key for r in racer.registrars)))
                other = Choice.of(self.db).place(domain, Book.span(expect), avoid=tried, who=sid)
                if other not in tried and racer.swap(reg, self.pool.get(other)):
                    log.info("%s refuses %s: going on with %s", reg.key, domain, other)
                    book.drop(sid)
                    for r in racer.registrars:
                        book.add(r.key, sid, Book.span(expect))

        try:
            expect = self.expect(row)
            score = self.score_of(row["domain"]) if self.db.setting("boost")["enabled"] else None
            regs = pick_all(self.db, self.pool, row["registrar"], row["domain"], score, expect, who=sid)
            for r in regs:
                book.add(r.key, sid, Book.span(expect))
            racer = Racer(self.db, "schedule", sid, [row["domain"]], regs, row["interval_ms"], parse_dt(row["end_at"]),
                          on_result=on_result, coupon=row.get("coupon"), expect=expect,
                          scores=known_scores(self.db, [row["domain"]]),
                          fast_ms=int(self.db.setting("droptimes")["fast_ms"] or 200))
        except KeyError as e:
            book.drop(sid)
            self.db.update("schedules", sid, status="missed", last_response=str(e))
            return
        self.racers[sid] = racer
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
            await self.notifier.send("caught", f"Caught {row['domain']}",
                                     f"{row['domain']} was registered through {caught[row['domain']]} "
                                     f"in its scheduled window.")
        elif cur["status"] == "running":
            if utcnow() >= parse_dt(row["end_at"]):
                self.db.update("schedules", sid, status="missed")
            else:  # stopped by the master switch
                self.db.update("schedules", sid, status="armed")

    def tick(self) -> None:
        now = utcnow()
        enabled = self.db.setting("schedule_enabled")
        if not enabled:
            for r in list(self.racers.values()):
                r.stop()
        for row in self.db.q("SELECT * FROM schedules WHERE status IN ('queued','armed','running')"):
            start, end = parse_dt(row["start_at"]), parse_dt(row["end_at"])
            if now >= end and row["id"] not in self.racers:
                self.db.update("schedules", row["id"], status="missed")
            elif start <= now < end and enabled and row["id"] not in self.racers:
                self.db.update("schedules", row["id"], status="running")
                asyncio.create_task(self._run(row))
            elif now < start and row["status"] == "queued" and start - now <= timedelta(minutes=self.ARM_MINUTES):
                self.db.update("schedules", row["id"], status="armed")

    async def loop(self) -> None:
        while True:
            try:
                self.tick()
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
RETRY_HELD_SECONDS = 60  # held back by your spending limits or the stop button
TRANSIENT = (TAKEN, RATE_LIMITED, TIMEOUT)
STOPPED = ("secured", "lost", "needs_attention")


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
        self.trademarks = None  # set by the app: keeps auto-register away from registered brand names
        self._busy: set[int] = set()

    def add(self, domains: list[str], every_min: int, registrar: str, mode: str = "auto",
            auto_window: bool = True, max_price: float | None = None, coupon: str | None = None,
            min_score: float | None = None) -> int:
        pick(self.db, self.pool, registrar)
        n = 0
        for d in clean(domains)[0]:
            try:
                score = self.scorer.score(d).score
            except Exception:  # noqa: BLE001 - scoring is advisory; never block a watch on it
                score = None
            self.db.x(
                "INSERT INTO watches(domain, every_min, registrar, mode, auto_window, max_price, next_check, coupon, "
                "min_score, score) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(domain) DO UPDATE SET "
                "every_min=excluded.every_min, registrar=excluded.registrar, mode=excluded.mode, "
                "auto_window=excluded.auto_window, max_price=excluded.max_price, coupon=excluded.coupon, "
                "min_score=excluded.min_score, score=excluded.score, "
                "rejections=CASE WHEN status='needs_attention' THEN 0 ELSE rejections END, "
                "status=CASE WHEN status='needs_attention' THEN 'queued' ELSE status END",
                (d, max(1, int(every_min)), registrar, mode, int(auto_window), max_price, now_iso(),
                 (coupon or "").strip(), min_score, score))
            n += 1
        return n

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
            self.db.update("watches", w["id"], score=score)
        extra = Use(self.db).bonus(w["domain"]) if score < limit else 0
        if score + extra < limit:
            return f"score {score}{f' + {extra:g} bonus' if extra else ''} is below your minimum {limit:g}: not auto-registered"
        return None

    async def check(self, wid: int, manual: bool = False) -> None:
        if wid in self._busy:
            return
        self._busy.add(wid)
        try:
            await self._check(wid, manual)
        finally:
            self._busy.discard(wid)

    async def _check(self, wid: int, manual: bool = False) -> None:
        w = self.db.one("SELECT * FROM watches WHERE id=?", (wid,))
        if not w or w["status"] in ("secured", "lost"):
            return
        now = utcnow()
        nxt = (now + timedelta(minutes=w["every_min"])).isoformat()
        try:
            st = await self.rdap.lookup_any(w["domain"])
        except Exception as e:  # noqa: BLE001 - a failed lookup is never treated as available
            self.db.update("watches", wid, checks=w["checks"] + 1, last_checked=now_iso(), next_check=nxt,
                           note=f"lookup failed, will retry: {e}"[:300],
                           status="error" if w["status"] == "queued" else w["status"])
            return

        status = STAGE_TO_STATUS.get(st.stage, "taken")
        if status == "taken" and w["status"] in ("available", "registering"):
            status = "lost"
        fields = dict(checks=w["checks"] + 1, last_checked=now_iso(), next_check=nxt, source=st.source,
                      estimated_drop=st.estimated_drop.isoformat() if st.estimated_drop else None,
                      confidence=st.confidence, note=st.note, status=status)

        auto = w["mode"] == "auto"
        gate = self.below_gate(w) if auto and status in ("pending_delete", "available") else None
        if auto and not gate and not manual and status in ("pending_delete", "available") and (why := self.avoid.why_not(w["domain"])):
            gate = f"not auto-registered: {why}"
        if auto and not gate and self.trademarks and status in ("pending_delete", "available"):
            gate = await self.trademarks.why_not(w["domain"])
        if gate:
            auto = False
            fields["note"] = gate
        if status == "pending_delete" and w["auto_window"] and auto and st.estimated_drop:
            self._arm_window(w, st.estimated_drop)

        if status == "lost":
            self.db.update("watches", wid, **fields)
            await self.notifier.send("lost", f"Lost {w['domain']}", f"{w['domain']} was registered by someone else.")
            return

        if status == "available":
            fields["available_since"] = w["available_since"] or now_iso()
            fields["next_check"] = (now + timedelta(seconds=RETRY_FREE_SECONDS)).isoformat()
            self.db.update("watches", wid, **fields)
            if auto:
                await self.register_now(wid, manual)
            elif not w["notified"]:
                self.db.update("watches", wid, notified=1)
                await self.notifier.send("available", f"{w['domain']} is available",
                                         f"{w['domain']} is free to register right now. "
                                         "Open DropCatch and press Register now to buy it.", buttons=buttons_for(w))
            return
        self.db.update("watches", wid, **fields)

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
        except (KeyError, ValueError) as e:
            log.warning("could not arm window for %s: %s", w["domain"], e)

    async def _held(self, w: dict, why: str) -> dict:
        """Free, but your limits or the stop button hold it back: tell you once, look again every minute."""
        reg = pick(self.db, self.pool, w["registrar"], w["domain"])
        full = Spending.of(self.db).why_not(w["domain"], reg, waiting=False)
        self.db.update("watches", w["id"], status="available", note=f"not bought: {why}",
                       next_check=(utcnow() + timedelta(seconds=RETRY_HELD_SECONDS if full else RETRY_FREE_SECONDS)).isoformat())
        if full and not w["notified"]:
            self.db.update("watches", w["id"], notified=1)
            await self.notifier.send("available", f"{w['domain']} is available, not bought",
                                     f"{w['domain']} is free to register, but DropCatch held back: {why}. Press Register "
                                     f"in the app to buy it anyway, or change the limits under Settings.", buttons=buttons_for(w))
        return {"ok": False, "message": why}

    async def register_now(self, wid: int, manual: bool = False) -> dict:
        """manual: you pressed Register, so the spending limits don't apply (the stop button still does)."""
        w = self.db.one("SELECT * FROM watches WHERE id=?", (wid,))
        if not w:
            return {"ok": False, "message": "not found"}
        regs = [pick(self.db, self.pool, w["registrar"], w["domain"])] if manual \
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
        wid = w["id"]
        spending = Spending.of(self.db)
        if why := spending.why_not(w["domain"], reg, manual):
            return await self._held(w, why)
        if w["max_price"] is not None:
            chk = await reg.check(w["domain"])
            if chk.price is not None and chk.price > w["max_price"]:
                msg = f"price {chk.price} is over your max {w['max_price']}"
                self.db.update("watches", wid, status="available", note=msg)
                return {"ok": False, "message": msg, "next": True}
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
            return await self._held(w, res.message)
        self.db.log_attempt("watch", wid, w["domain"], reg.key, res.status, res.error_code, res.http_status,
                            res.message, round((time.monotonic() - t) * 1000))
        if res.status == CAUGHT:
            self.db.update("watches", wid, status="secured", note=res.message)
            await self.notifier.send("caught", f"Secured {w['domain']}",
                                     f"{w['domain']} was registered through {reg.label}.")
            return {"ok": True, "message": res.message}
        if res.status in TRANSIENT:
            # Not counted: keep trying for as long as the registry shows the name free.
            self.db.update("watches", wid, status="available", rejections=0,
                           note=f"{res.status.replace('_', ' ')}: {res.message}; trying again"[:300])
            return {"ok": False, "message": res.message, "next": res.status == RATE_LIMITED}
        rejections = w["rejections"] + 1
        if rejections >= MAX_REJECTIONS:
            self.db.update("watches", wid, status="needs_attention", rejections=rejections,
                           note=f"{rejections} account errors in a row, stopped: {res.message}"[:300])
            await self.notifier.send("lost", f"{w['domain']} needs attention",
                                     f"{w['domain']} is still free, but {reg.label} refused it {rejections} times "
                                     f"in a row, so auto-register stopped. Last error: {res.message}. Fix the "
                                     f"account, then add the name again or press Check now to resume.")
        else:
            self.db.update("watches", wid, status="available", rejections=rejections,
                           note=f"account error {rejections}/{MAX_REJECTIONS}: {res.message}"[:300])
        # an accepted order that isn't settled yet may still be charged: no second account for that one
        return {"ok": False, "message": res.message, "next": res.error_code != "PENDING"}

    async def loop(self) -> None:
        while True:
            try:
                if self.db.setting("watch_enabled"):
                    due = self.db.q("SELECT id FROM watches WHERE status NOT IN ('secured','lost','needs_attention') "
                                    "AND (next_check IS NULL OR next_check <= ?) ORDER BY next_check LIMIT 20",
                                    (now_iso(),))
                    await asyncio.gather(*(self.check(r["id"]) for r in due))
            except Exception:  # noqa: BLE001
                log.exception("watch loop failed")
            await asyncio.sleep(5)
