"""Registrar pool and the racer that fires registration requests on an interval."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from functools import partial
from datetime import datetime, timedelta
from typing import Awaitable, Callable

from . import proxy
from .clock import utcnow
from .db import DB
from .lanes import DROP, SENT, SKIP, WAIT, Lane
from .money import BLOCKED, Spending, is_real
from .registrars import REGISTRARS, Registrar, RegisterResult
from .registrars.base import ERROR

log = logging.getLogger("dropcatch.engine")

WARM_AHEAD = timedelta(seconds=8)  # before the moment a name can drop


class RegistrarPool:
    """One live adapter per account, so HTTP connections (and EPP/DMAPI sessions) are reused."""

    def __init__(self, db: DB):
        self.db = db
        self._cache: dict[str, tuple[str, Registrar]] = {}
        self.pace = None  # set by the app: the pace learned for each account (pace.py)

    def get(self, key: str) -> Registrar:
        if key == "auto":  # chosen without a name in mind; choice.pick() looks at the name too
            from .choice import Choice
            key = Choice.of(self.db).best()
        if key not in REGISTRARS:
            raise KeyError(f"unknown registrar '{key}'")
        acct = self.db.account(key)
        if acct is None:
            if key == "dryrun":
                acct = {"config": {}, "enabled": 1}
            else:
                raise KeyError(f"no account set up for {REGISTRARS[key].label}")
        contact = self.db.setting("contact")
        via = proxy.route(self.db, acct["config"])
        fp = json.dumps([acct["config"], contact, via], sort_keys=True)
        cached = self._cache.get(key)
        if cached and cached[0] == fp:
            return cached[1]
        reg = REGISTRARS[key](contact=contact, proxy=via, **dict(acct["config"]))
        if cached:
            asyncio.ensure_future(cached[1].aclose())
        if self.pace:
            self.pace.apply(reg)
        self._cache[key] = (fp, reg)
        return reg

    def invalidate(self, key: str | None = None) -> None:
        for k in [key] if key else list(self._cache):
            if k in self._cache:
                asyncio.ensure_future(self._cache.pop(k)[1].aclose())

    async def aclose(self) -> None:
        for _, reg in self._cache.values():
            await reg.aclose()
        self._cache.clear()


ResultHook = Callable[[str, Registrar, RegisterResult], Awaitable[None] | None]


class Racer:
    """Each tick, send a registration request for every pending domain to every registrar in
    the pool. A domain stops being raced the moment any registrar catches it. Requests to a
    registrar that already has `max_in_flight` requests outstanding are skipped for that tick,
    so a slow API can't pile up thousands of open requests. A registrar with a published limit
    shares it between every window and race (lanes.py): a refused request would only use up the allowance.

    With several registrars, a name one of them has an accepted order for isn't sent to the others until that order
    is settled, so two accounts can't both be charged for it. `expect` (droptimes.py) says when the name should drop:
    requests go out every `fast_ms` then, and less often before."""

    def __init__(self, db: DB, kind: str, ref_id: int | None, domains: list[str],
                 registrars: list[Registrar], interval_ms: int, until: datetime,
                 max_in_flight: int = 4, on_result: ResultHook | None = None, coupon: str | None = None,
                 expect: dict | None = None, fast_ms: int = 200, scores: dict[str, float] | None = None):
        self.db, self.kind, self.ref_id = db, kind, ref_id
        self.pending = list(dict.fromkeys(d.lower().strip() for d in domains if d.strip()))
        self.registrars = registrars
        self.interval = max(interval_ms, 20) / 1000
        self.until = until
        self.expect, self.fast = expect, min(self.interval, max(fast_ms, 20) / 1000)
        self.max_in_flight = max_in_flight
        self.scores = scores or {}
        self.on_result = on_result
        self.coupon = coupon or None  # None: each account's default coupon
        self.spending = Spending.of(db)
        self._told: dict[str, str] = {}  # name -> why it is held back, logged once
        self.caught: dict[str, str] = {}
        self.stopped = False
        self._in_flight = {r.key: 0 for r in registrars}
        self._cap = {r.key: min(max_in_flight, r.max_in_flight or max_in_flight) for r in registrars}
        self._turns: dict[str, dict[str, float]] = {}     # account -> name -> requests had, counted against its weight
        self._tasks: set[asyncio.Task] = set()
        self._warmed: int | None = None
        self._warming: set[asyncio.Task] = set()

    def swap(self, old: Registrar, new: Registrar) -> bool:
        """Use another account from now on. Not while the old one may still have an order for a name."""
        if old not in self.registrars or new in self.registrars or any(
                d in old.following or d in old._orders or d in old._unsure for d in self.pending):
            return False
        self.registrars[self.registrars.index(old)] = new
        self._in_flight.setdefault(new.key, 0)
        self._cap[new.key] = min(self.max_in_flight, new.max_in_flight or self.max_in_flight)
        Lane.of(old).forget(self)
        return True

    def stop(self) -> None:
        self.stopped = True

    async def _fire(self, domain: str, reg: Registrar) -> None:
        try:
            if domain not in self.pending:
                return
            t = time.monotonic()
            res = await self.spending.buy(domain, reg, self.coupon, source=self.kind)
            if res.error_code == BLOCKED:
                return self._hold(domain, reg)
            self.db.log_attempt(self.kind, self.ref_id, domain, reg.key, res.status,
                                res.error_code, res.http_status, res.message, round((time.monotonic() - t) * 1000))
            if res.ok and domain in self.pending:
                self.pending.remove(domain)
                self.caught[domain] = reg.key
                log.info("CAUGHT %s via %s", domain, reg.key)
            if self.on_result:
                out = self.on_result(domain, reg, res)
                if asyncio.iscoroutine(out):
                    await out
        finally:
            self.spending.release(domain, reg)
            self._in_flight[reg.key] -= 1
            if Lane.limited(reg):
                Lane.of(reg).release(domain)

    def share(self, domain: str) -> float:
        """How many requests a name gets for every one a name scoring 70 gets."""
        return max(0.3, (self.scores.get(domain) or 70) / 70) ** 4

    def weight(self, domain: str, now: datetime | None = None) -> float:
        """How much this name needs the account's next request, against the names of other windows."""
        w = ((self.scores.get(domain) or 70) / 70) ** 2
        if not self.expect:
            return 2 * w
        now, x = now or utcnow(), self.expect
        if now < x["from"]:
            return 0.2 * w  # it can't be free yet
        if now > x["to"]:
            return 2 * w
        room = max((x["to"] - x["at"]).total_seconds(), 1)
        return 8 * w * (2 - min(1, abs((now - x["at"]).total_seconds()) / room))

    def _turn(self, domain: str, reg: Registrar) -> str:
        """The lane offers this name a request."""
        following = getattr(reg, "following", {})
        if self.stopped or domain not in self.pending or utcnow() >= self.until \
                or any(domain in getattr(r, "following", {}) for r in self.registrars):
            return DROP
        if self._in_flight[reg.key] - sum(d in following for d in self.pending) >= self._cap[reg.key]:
            return SKIP
        if self.spending.why_not(domain, reg):
            if self.spending.why_not(domain, reg, waiting=False):
                self._hold(domain, reg)
                return DROP
            return WAIT
        self._send(domain, reg)
        return SENT

    def _send(self, domain: str, reg: Registrar) -> None:
        self.spending.hold(domain, reg)
        self._in_flight[reg.key] += 1
        t = asyncio.create_task(self._fire(domain, reg))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    def _hold(self, domain: str, reg: Registrar) -> None:
        """Held back by your limits or the stop button: say so once, and go on as soon as they allow it."""
        why = self.spending.why_not(domain, reg, waiting=False)
        if why and self._told.get(domain) != why:
            self._told[domain] = why
            self.db.log_attempt(self.kind, self.ref_id, domain, reg.key, ERROR, BLOCKED, None, why)
            if self.on_result:
                self.on_result(domain, reg, RegisterResult(ERROR, why, BLOCKED))

    def _tick(self, reg: Registrar) -> None:
        """Send this registrar the names whose turn it is, inside its limits. Orders it has accepted and
        is still processing don't hold a slot and aren't sent again."""
        names = list(self.pending)
        if Lane.limited(reg):
            lane, now = Lane.of(reg), utcnow()
            for d in names:
                lane.claim(self, d, self.weight(d, now), partial(self._turn, d, reg))
            return lane.pump()
        following = getattr(reg, "following", {})
        waiting = sum(d in following for d in names)
        # The one that is furthest behind its share goes first. A better name's share is larger, so when there are more
        # names than free slots it is asked for more often; none ever starves.
        turns = self._turns.setdefault(reg.key, {})
        if not turns:
            turns.update(dict.fromkeys(names, 0.0))
        for domain in sorted(names, key=lambda d: turns.get(d, 0.0)) if len(names) > 1 else names:
            if domain in following or any(domain in getattr(r, "following", {}) for r in self.registrars):
                continue
            if self._in_flight[reg.key] - waiting >= self._cap[reg.key]:
                return
            if self.spending.why_not(domain, reg):
                if self.spending.why_not(domain, reg, waiting=False):
                    self._hold(domain, reg)
                    continue
                return  # only waiting for a place in your limits: it's next, so names already being asked for can't keep it out
            turns[domain] = turns.get(domain, 0.0) + 1 / self.share(domain)
            self._send(domain, reg)

    def pause(self, now: datetime | None = None) -> float:
        """Seconds until the next round: shortest around the expected drop, longest before it."""
        if not self.expect:
            return self.interval
        now = now or utcnow()
        if now < self.expect["from"]:  # it can't be free yet; never sleep past the moment it can
            return min(max(self.interval, min(self.interval * 4, 2.0)), max(0.02, (self.expect["from"] - now).total_seconds()))
        return self.fast if now <= self.expect["to"] else self.interval

    def _warm(self) -> None:
        """Connections ready for the first request, and again just before the name should drop."""
        now, x = utcnow(), self.expect
        due = 0 if self._warmed is None else 1 if x and x["from"] - WARM_AHEAD <= now < x["from"] else None
        if due is None or self._warmed == due:
            return
        self._warmed = due
        for reg in self.registrars:
            if is_real(reg):
                t = asyncio.create_task(reg.warm(max(1, min(3, self._cap[reg.key]))))
                self._warming.add(t)
                t.add_done_callback(self._warming.discard)

    async def run(self) -> dict[str, str]:
        while self.pending and not self.stopped and utcnow() < self.until:
            self._warm()
            for reg in list(self.registrars):
                self._tick(reg)
            await asyncio.sleep(self.pause())
        for reg in self.registrars:
            Lane.of(reg).forget(self)
        if self._tasks:
            await asyncio.wait(set(self._tasks), timeout=100)  # long enough for an open order to finish
        return self.caught
