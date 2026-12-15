"""Registrar pool and the racer that fires registration requests on an interval."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Awaitable, Callable

from .db import DB
from .registrars import REGISTRARS, Registrar, RegisterResult

log = logging.getLogger("dropcatch.engine")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RegistrarPool:
    """One live adapter per account, so HTTP connections (and EPP/DMAPI sessions) are reused."""

    def __init__(self, db: DB):
        self.db = db
        self._cache: dict[str, tuple[str, Registrar]] = {}

    def get(self, key: str) -> Registrar:
        if key not in REGISTRARS:
            raise KeyError(f"unknown registrar '{key}'")
        acct = self.db.account(key)
        if acct is None:
            if key == "dryrun":
                acct = {"config": {}, "enabled": 1}
            else:
                raise KeyError(f"no account set up for {REGISTRARS[key].label}")
        contact = self.db.setting("contact")
        fp = json.dumps([acct["config"], contact], sort_keys=True)
        cached = self._cache.get(key)
        if cached and cached[0] == fp:
            return cached[1]
        reg = REGISTRARS[key](contact=contact, **dict(acct["config"]))
        if cached:
            asyncio.ensure_future(cached[1].aclose())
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
    so a slow API can't pile up thousands of open requests."""

    def __init__(self, db: DB, kind: str, ref_id: int | None, domains: list[str],
                 registrars: list[Registrar], interval_ms: int, until: datetime,
                 max_in_flight: int = 4, on_result: ResultHook | None = None, coupon: str | None = None):
        self.db, self.kind, self.ref_id = db, kind, ref_id
        self.pending = list(dict.fromkeys(d.lower().strip() for d in domains if d.strip()))
        self.registrars = registrars
        self.interval = max(interval_ms, 20) / 1000
        self.until = until
        self.max_in_flight = max_in_flight
        self.on_result = on_result
        self.coupon = coupon or None  # None: each account's default coupon
        self.caught: dict[str, str] = {}
        self.stopped = False
        self._in_flight = {r.key: 0 for r in registrars}
        self._cap = {r.key: min(max_in_flight, r.max_in_flight or max_in_flight) for r in registrars}
        self._tasks: set[asyncio.Task] = set()

    def stop(self) -> None:
        self.stopped = True

    async def _fire(self, domain: str, reg: Registrar) -> None:
        try:
            if domain not in self.pending:
                return
            res = await reg.register(domain, coupon=self.coupon)
            self.db.log_attempt(self.kind, self.ref_id, domain, reg.key, res.status,
                                res.error_code, res.http_status, res.message)
            if res.ok and domain in self.pending:
                self.pending.remove(domain)
                self.caught[domain] = reg.key
                log.info("CAUGHT %s via %s", domain, reg.key)
            if self.on_result:
                out = self.on_result(domain, reg, res)
                if asyncio.iscoroutine(out):
                    await out
        finally:
            self._in_flight[reg.key] -= 1

    async def run(self) -> dict[str, str]:
        while self.pending and not self.stopped and utcnow() < self.until:
            for domain in list(self.pending):
                for reg in self.registrars:
                    if self._in_flight[reg.key] >= self._cap[reg.key]:
                        continue
                    self._in_flight[reg.key] += 1
                    t = asyncio.create_task(self._fire(domain, reg))
                    self._tasks.add(t)
                    t.add_done_callback(self._tasks.discard)
            await asyncio.sleep(self.interval)
        if self._tasks:
            await asyncio.wait(set(self._tasks), timeout=30)
        return self.caught
