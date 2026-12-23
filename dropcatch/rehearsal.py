"""A rehearsal of a real drop: everything a race does, at the real time and the real pace, but the requests go to a simulator.

Afterwards the registry says when each name was really taken, so you see whether your requests would have been in time.
Nothing is sent to a registrar except the one round trip that measures how far away it is.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from .choice import AUTO
from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .engine import Racer
from .registrars import REGISTRARS
from .registrars.base import TAKEN, RegisterResult
from .registrars.dryrun import DryRunRegistrar

log = logging.getLogger("dropcatch.rehearsal")

NAMES = 12
EARLY, LATE = timedelta(seconds=45), timedelta(seconds=45)
ASLEEP = 5       # seconds without a heartbeat: the PC slept, or was far too busy
SETTLE = 300     # seconds to wait before asking the registry who got the names
NEAR = 1.5       # seconds: the registry gives whole seconds, so closer than this can't be told apart
RTT = 150        # ms, until it has been measured


class Stand(DryRunRegistrar):
    """Stands in for one of your accounts: its limits and its distance, but it never catches anything."""

    def __init__(self, key: str | None, ms: int | None):
        super().__init__()
        cls = REGISTRARS.get(key or "")
        self.stands_for, self.ms = key, ms or RTT
        self.min_gap = getattr(cls, "min_gap", 0) or 0
        self.max_in_flight = getattr(cls, "max_in_flight", None)
        self.sent: dict[str, list[datetime]] = {}

    async def _register(self, domain, years, coupon=""):
        self.sent.setdefault(domain, []).append(utcnow())
        await asyncio.sleep(self.ms / 1000)
        return RegisterResult(TAKEN, "rehearsal", "not_available", 200)


class Quiet:
    """The race's own log would fill with requests that never happened."""

    def __init__(self, db: DB):
        self._db = db

    def log_attempt(self, *a, **k) -> None:
        pass

    def __getattr__(self, name):
        return getattr(self._db, name)


class Rehearsal:
    def __init__(self, db: DB, planner, times, speed, clock, rdap, notifier):
        self.db, self.planner, self.times, self.speed, self.clock, self.rdap, self.notifier = db, planner, times, speed, clock, rdap, notifier
        self.running = False

    def state(self) -> dict:
        return self.db.setting("rehearsal") or {}

    def _save(self, **kv) -> dict:
        st = {**self.state(), **kv}
        self.db.set_setting("rehearsal", st)
        return st

    # ---------------------------------------------------------------- before
    def plan(self) -> dict:
        """Choose names from the next drop: the best of the day plan whose place in the run is known."""
        if self.running:
            raise ValueError("a rehearsal is running")
        if not self.times or not self.times.on():
            raise ValueError("switch on exact drop times under Scheduled windows first: a rehearsal needs them")
        day, rows = self.planner.names()
        soon = utcnow() + timedelta(minutes=2)
        names = []
        for r in rows:
            x = self._expect(r["domain"], day)
            if x and x["from"] - EARLY > soon:
                names.append({"domain": r["domain"], "score": r["score"], "at": x["at"].isoformat()})
            if len(names) == NAMES:
                break
        if not names:
            raise ValueError("no names to rehearse with yet: run Daily drops first, and try again before 12:00 UTC")
        return self._save(status="planned", day=day, names=names, made=now_iso(), report=None)

    def cancel(self) -> dict:
        self.running = False
        return self._save(status="cancelled") if self.state().get("status") in ("planned", "running") else self.state()

    def _expect(self, domain: str, day: str) -> dict | None:
        at = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
        return self.times.expect(domain, at, at + timedelta(days=1))

    # ---------------------------------------------------------------- during
    async def _heart(self, gaps: list[float]) -> None:
        """Wall time against a one-second sleep: a sleeping PC shows as a gap."""
        last = time.time()
        while True:
            await asyncio.sleep(1)
            now = time.time()
            if now - last > ASLEEP:
                gaps.append(round(now - last - 1, 1))
            last = now

    async def run(self) -> dict:
        st = self.state()
        self.running, gaps = True, []
        heart = asyncio.create_task(self._heart(gaps))
        try:
            st = self._save(status="running", began=now_iso())
            await self.speed.run()
            await self.clock.measure()
            ms = {k: v.get("ms") for k, v in (self.speed.state().get("rows") or {}).items()}
            accounts = {r["domain"]: r.get("account") for r in self.planner.report()["rows"]}
            stands: dict[str | None, Stand] = {}
            fast = int(self.db.setting("droptimes")["fast_ms"] or 200)

            async def one(n: dict) -> None:
                x = self._expect(n["domain"], st["day"])
                if not x:
                    return
                await asyncio.sleep(max(0, (x["from"] - EARLY - utcnow()).total_seconds()))
                if not self.running or utcnow() > x["to"] + LATE:
                    return
                key = accounts.get(n["domain"])
                key = None if key in (None, AUTO, "dryrun") else key
                reg = stands.setdefault(key, Stand(key, ms.get(key)))
                racer = Racer(Quiet(self.db), "rehearsal", None, [n["domain"]], [reg], 1000, x["to"] + LATE, expect=x, fast_ms=fast,
                              scores={n["domain"]: n["score"] or 70})
                job = asyncio.create_task(racer.run())
                while not job.done():
                    if not self.running:
                        racer.stop()
                    await asyncio.wait([job], timeout=1)

            await asyncio.gather(*(one(n) for n in st["names"]))
            for _ in range(SETTLE):
                if not self.running:
                    return self.state()
                await asyncio.sleep(1)
            sent = {d: at for s in stands.values() for d, at in s.sent.items()}
            used = {d: s for s in stands.values() for d in s.sent}
            rows = [await self._look(n, sent.get(n["domain"], []), used.get(n["domain"])) for n in st["names"]]
            rep = {"rows": rows, "asleep": gaps, "clock": self.clock.status(), "speed": ms,
                   "accounts": sorted(k for k in stands if k), "sent": sum(map(len, sent.values()))}
            st = self._save(status="done", ended=now_iso(), report=rep)
            await self.notifier.send("plan", "Your rehearsal is ready", self.text(rep))
            return st
        finally:
            heart.cancel()
            self.running = False

    # ---------------------------------------------------------------- after
    async def _look(self, n: dict, sent: list[datetime], reg: Stand | None) -> dict:
        out = {**n, "sent": len(sent), "account": reg.stands_for if reg else None}
        try:
            s = await self.rdap.lookup(n["domain"])
        except Exception:  # noqa: BLE001
            return {**out, "end": "unknown"}
        if s.stage.value == "available":
            return {**out, "end": "free" if sent else "asleep"}
        got = s.registered
        if got is None or got.date().isoformat() != self.state().get("day"):
            return {**out, "end": "kept"}  # renewed or restored at the last moment, so it never dropped
        out["taken_at"] = got.isoformat()
        if not sent:
            return {**out, "end": "asleep"}
        there = [t + timedelta(milliseconds=reg.ms / 2) for t in sent]  # when each request would have reached the registrar
        gap = min(((t - got).total_seconds() for t in there), key=abs)
        out["gap"] = round(gap, 2)
        return {**out, "end": "close" if abs(gap) <= NEAR else "late"}

    @staticmethod
    def text(rep: dict) -> str:
        n = {k: sum(r["end"] == k for r in rep["rows"]) for k in ("free", "close", "late", "asleep", "kept", "unknown")}
        lines = [f"{n['free']} free afterwards: you would have got them.",
                 f"{n['close']} taken by others within {NEAR:g} seconds of one of your requests: a real race.",
                 f"{n['late']} taken while your requests were further away."]
        if rep["asleep"] or n["asleep"]:
            lines.append("Your PC was asleep or too busy for a while. Keep it awake from 11:50 to 13:10 UTC.")
        return "\n".join([*lines, "", "Nothing was bought. See Day plan, Rehearse."])

    def due(self, now: datetime | None = None) -> bool:
        st, now = self.state(), now or utcnow()
        if self.running or st.get("status") not in ("planned", "running") or not st.get("names"):
            return False
        return now >= min(parse_dt(n["at"]) for n in st["names"]) - timedelta(minutes=8)

    async def loop(self) -> None:
        await asyncio.sleep(20)
        while True:
            try:
                if self.due():
                    if utcnow() > max(parse_dt(n["at"]) for n in self.state()["names"]) + timedelta(minutes=5):
                        self._save(status="missed")  # the app wasn't open during the drop
                    else:
                        await self.run()
            except Exception:  # noqa: BLE001
                log.exception("rehearsal failed")
                self._save(status="failed")
            await asyncio.sleep(15)
