"""Registrar pool and the racer that fires registration requests on an interval."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import time
from functools import partial
from datetime import datetime, timedelta
from typing import Awaitable, Callable

from . import proxy
from .clock import utcnow
from .db import DB
from .lanes import DROP, SENT, SKIP, Lane
from .money import BLOCKED, Spending, is_real
from .registrars import REGISTRARS, Registrar, RegisterResult
from .registrars.base import CAUGHT, ERROR

log = logging.getLogger("dropcatch.engine")

WARM_AHEAD = timedelta(seconds=8)  # before the moment a name can drop
KEPT = 20.0  # seconds after which the spare connections are asked for again
SAME_PACE = 1.25  # accounts whose pauses differ less than this take turns for a name
FIRST = 4.0  # how much more a name counts that you put before the others
LINGER = 60.0  # seconds the connections of an account that was saved again stay open, for the requests still on their way
KEEPS = ("following", "_orders", "_unsure", "_idem", "_took", "took", "swing", "racing", "_lane")  # of an account that is saved again
TURN = 0.95  # of an even share of the time between two requests: a little early, so that no account falls behind


class RegistrarPool:
    """One live adapter per account, so HTTP connections (and EPP/DMAPI sessions) are reused.

    A race holds on to its adapters. So when an account, your contact details or the proxy change, the adapter stays the
    same object and gets the new settings and a new connection: the race goes on with them, and nothing is forgotten about
    open orders. Only an account that is deleted or switched off is really closed."""

    def __init__(self, db: DB):
        self.db = db
        self._cache: dict[str, tuple[str, Registrar]] = {}
        self.pace = None  # set by the app: the pace learned for each account (pace.py)
        self._old: list[Registrar] = []  # what is left of accounts that were saved again: their connections, still to be closed
        self._closing: set[asyncio.Task] = set()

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
        if self.pace:
            self.pace.apply(reg)
        if cached:
            old, same = cached[1], is_real(cached[1]) == is_real(reg)
            self._retire(copy.copy(old), LINGER if same else 0)
            if same:  # else a test account became a real one, or the other way round: a race must not cross over
                old.__dict__ = {**reg.__dict__, **{k: old.__dict__[k] for k in KEEPS if k in old.__dict__}}
                reg = old
        self._cache[key] = (fp, reg)
        return reg

    def refresh(self, key: str | None = None) -> None:
        """Settings changed: use them from now on, also in the races that are on."""
        for k in [key] if key else list(self._cache):
            if k in self._cache:
                try:
                    self.get(k)
                except (KeyError, ValueError):  # it can't be used like this
                    self.invalidate(k)

    def _retire(self, old: Registrar, wait: float) -> None:
        self._old.append(old)
        try:
            t = asyncio.get_running_loop().create_task(self._close_later(old, wait))
        except RuntimeError:
            return  # called from a worker thread: closed with the app
        self._closing.add(t)
        t.add_done_callback(self._closing.discard)

    async def _close_later(self, old: Registrar, wait: float) -> None:
        await asyncio.sleep(wait)
        self._old.remove(old)
        await old.aclose()

    def invalidate(self, key: str | None = None) -> None:
        for k in [key] if key else list(self._cache):
            if k in self._cache:
                asyncio.ensure_future(self._cache.pop(k)[1].aclose())

    async def aclose(self) -> None:
        for t in self._closing:
            t.cancel()
        for reg in [*self._old, *(reg for _, reg in self._cache.values())]:
            await reg.aclose()
        self._old.clear()
        self._cache.clear()


ResultHook = Callable[[str, Registrar, RegisterResult], Awaitable[None] | None]


class Racer:
    """Each tick, send a registration request for every pending domain to every registrar in
    the pool. A domain stops being raced the moment any registrar catches it. Requests to a
    registrar that already has `max_in_flight` requests outstanding are skipped for that tick,
    so a slow API can't pile up thousands of open requests. A registrar with a published limit
    shares it between every window and race (lanes.py): a refused request would only use up the allowance.
    `since` is when to begin: everything is made ready before it, and the first requests leave at that moment.

    With several registrars, a name one of them has an accepted order for isn't sent to the others until that order
    is settled, so two accounts can't both be charged for it. `expect` (droptimes.py) says when the name should drop:
    requests go out every `fast_ms` then, and less often before."""

    def __init__(self, db: DB, kind: str, ref_id: int | None, domains: list[str],
                 registrars: list[Registrar], interval_ms: int, until: datetime,
                 max_in_flight: int = 8, on_result: ResultHook | None = None, coupon: str | None = None,
                 expect: dict | None = None, fast_ms: int = 200, scores: dict[str, float] | None = None, since: datetime | None = None, first: bool = False):
        self.db, self.kind, self.ref_id = db, kind, ref_id
        self.pending = list(dict.fromkeys(d.lower().strip() for d in domains if d.strip()))
        self.names, self.registrars = len(self.pending), registrars
        self.interval = max(interval_ms, 20) / 1000
        self.since, self.until = since, until
        self.expect, self.fast = expect, min(self.interval, max(fast_ms, 20) / 1000)
        self.max_in_flight = max_in_flight
        self.scores = scores or {}
        self.first = first  # you want it more than the names that drop with it
        self.on_result = on_result
        self.coupon = coupon or None  # None: each account's default coupon
        self.spending = Spending.of(db)
        self._told: dict[str, str] = {}  # name -> why it is held back, logged once
        self.caught: dict[str, str] = {}
        self.stopped = False
        self._in_flight = {r.key: 0 for r in registrars}
        self._cap = {r.key: min(max_in_flight, r.max_in_flight or max_in_flight) for r in registrars}
        self._turns: dict[str, dict[str, float]] = {}     # account -> name -> requests had, counted against its weight
        self._asked: dict[str, float] = {}                # name -> when it was last asked for, by any account
        self._sent: dict[tuple[str, str], float] = {}     # (name, account) -> when it was last asked for there
        self._tasks: set[asyncio.Task] = set()
        self._warmed: int | None = None
        self._kept = 0.0
        self._warming: set[asyncio.Task] = set()

    def swap(self, old: Registrar, new: Registrar) -> bool:
        """Use another account from now on. Not while the old one may still have an order for a name."""
        if old not in self.registrars or new in self.registrars or any(
                d in old.following or d in old._orders or d in old._unsure for d in self.pending):
            return False
        self.registrars[self.registrars.index(old)] = new
        old.racing, new.racing = old.racing - self.names, new.racing + self.names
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
        w = ((self.scores.get(domain) or 70) / 70) ** 2 * (FIRST if self.first else 1)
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
            return SKIP
        if not self.spending.turn(domain, reg):  # the places in your limits are for names that need them more now
            return SKIP
        self._sent[domain, reg.key] = time.monotonic()
        self._send(domain, reg)
        return SENT

    def early(self, domain: str, reg: Registrar) -> float:
        """Seconds until this account's turn for the name. Accounts with about the same pause take turns, an even part of
        it apart: in step, they would all ask at the same moment and then leave the name alone until the next one.
        What counts is when a request gets to the registry, about half the time an answer takes. Where answers are slow,
        another account's last request may still be on its way, with the next one behind it. So this looks at its rhythm:
        how long before this request one of its requests gets there, if it goes on like that. An account whose answers
        take now this long, now that long has none, and asks at its own pace."""
        w, now = self.weight(domain), time.monotonic()
        every = {r: Lane.of(r).every(self, domain, w) for r in self.registrars if Lane.limited(r)}
        mine = every.get(reg, 0.0)
        same = [r for r, e in every.items() if 0 < max(e, mine) <= SAME_PACE * min(e, mine) and r.swing < e]
        ago = [(now + (reg.took - r.took) / 2 - at) % every[r] for r in same
               if r is not reg and (at := self._sent.get((domain, r.key), -1e9)) > now - 2 * every[r]]
        return TURN / sum(1 / every[r] for r in same) - min(ago) if ago and reg in same else 0.0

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
        names, now = list(self.pending), utcnow()
        weights, keep = {d: self.weight(d, now) for d in names}, 1 + 2 * self.pause(now)
        for d in names:
            self.spending.want(d, reg, weights[d], keep)
        if Lane.limited(reg):
            lane = Lane.of(reg)
            for d in names:
                lane.claim(self, d, weights[d], partial(self._turn, d, reg), self._asked,
                           partial(self.early, d, reg) if len(self.registrars) > 1 else None)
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
                continue  # only waiting for a place in your limits
            if not self.spending.turn(domain, reg):
                continue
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
        """Connections ready for the first request, and again just before the name should drop. A spare one stays open all
        through the race: the next request may leave before the last one is answered."""
        now, x = utcnow(), self.expect
        due = 0 if self._warmed is None else 1 if x and x["from"] - WARM_AHEAD <= now < x["from"] else None
        first = due is not None and self._warmed != due
        if not first and time.monotonic() - self._kept < KEPT:
            return
        self._kept, self._warmed = time.monotonic(), due if first else self._warmed
        for reg in self.registrars:
            if is_real(reg):
                n = 1 if reg.min_gap >= 0.5 else min(10, reg.racing + 2)  # one takes about half a second to open from far away
                if not first:
                    reg.keep(n)
                    continue
                t = asyncio.create_task(reg.warm(n))
                self._warming.add(t)
                t.add_done_callback(self._warming.discard)

    async def run(self) -> dict[str, str]:
        for reg in self.registrars:
            reg.racing += self.names
        try:
            return await self._run()
        finally:
            for reg in self.registrars:
                reg.racing -= self.names
            for d in self.pending:
                self.spending.unwant(d)

    async def _run(self) -> dict[str, str]:
        while self.since and not self.stopped and (wait := (self.since - utcnow()).total_seconds()) > 0:
            self._warm()
            await asyncio.sleep(min(wait, 0.5))
        due, turn = time.monotonic(), 0
        while self.pending and not self.stopped and utcnow() < self.until:
            self._warm()
            # Accounts without a limit ask one after the other, evenly spread over the pause, and not all at the same moment.
            free = [r for r in self.registrars if not Lane.limited(r)]
            for reg in list(self.registrars):
                if reg not in free or reg is free[turn % len(free)]:
                    self._tick(reg)
            turn += 1
            now = time.monotonic()
            due = max(now, due + self.pause() / max(1, len(free)))  # at fixed times: the work itself doesn't make the pause longer
            await asyncio.sleep(due - now)
        for reg in self.registrars:
            Lane.of(reg).forget(self)
        if self._tasks:
            await asyncio.wait(set(self._tasks), timeout=100)  # long enough for an open order to finish
        await self._unanswered()
        return self.caught

    async def _unanswered(self) -> None:
        """A last request that got no answer may have bought its name."""
        for reg in self.registrars:
            for d in [d for d in self.pending if d in reg._unsure and is_real(reg)]:
                mine = await reg.settle(d)
                if mine is None:
                    break  # this account doesn't answer now
                if mine:
                    self.spending.record(d, reg.key, None, self.kind)
                    self.db.log_attempt(self.kind, self.ref_id, d, reg.key, CAUGHT, "", None, "the last request got no answer, but it went through")
                    self.pending.remove(d)
                    self.caught[d] = reg.key
