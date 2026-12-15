"""The drop-catch engine: track domains, then race to register them when they drop."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from .config import CatchSettings
from .db import Store, WatchItem
from .lifecycle import Stage
from .rdap import RdapClient, RdapError
from .registrars import Registrar, RegisterResult

log = logging.getLogger("dropcatch")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Catcher:
    def __init__(self, store: Store, rdap: RdapClient, registrars: list[Registrar],
                 settings: CatchSettings | None = None):
        if not registrars:
            raise ValueError("at least one registrar is required")
        self.store = store
        self.rdap = rdap
        self.registrars = registrars
        self.s = settings or CatchSettings()
        self._active: dict[str, asyncio.Task] = {}

    # ---------- tracking ----------

    async def refresh(self, domains: list[str] | None = None) -> None:
        items = [self.store.get(d) for d in domains] if domains else self.store.all("watching")
        for item in filter(None, items):
            try:
                st = await self.rdap.lookup(item.domain)
            except (RdapError, Exception) as e:  # noqa: BLE001 - keep going on any lookup failure
                log.warning("RDAP lookup failed for %s: %s", item.domain, e)
                continue
            drop = st.estimated_drop or (utcnow() if st.stage is Stage.AVAILABLE else None)
            self.store.update_state(item.domain, st.stage.value, drop, st.note)
            log.info("%-30s %-15s drop≈%s", item.domain, st.stage.value, drop)

    def due(self, now: datetime | None = None) -> list[WatchItem]:
        """Watched domains whose catch window is open now."""
        now = now or utcnow()
        lead = timedelta(minutes=self.s.lead_minutes)
        after = timedelta(minutes=self.s.window_minutes)
        out = []
        for item in self.store.all("watching"):
            if item.stage == Stage.AVAILABLE.value:
                out.append(item)
            elif item.stage == Stage.PENDING_DELETE.value and item.estimated_drop:
                if item.estimated_drop - lead <= now <= item.estimated_drop + after:
                    out.append(item)
        return out

    # ---------- catching ----------

    async def _available(self, domain: str) -> bool:
        # Registrar check is usually fresher than RDAP right at drop time; RDAP is the fallback.
        try:
            avail, _ = await self.registrars[0].check(domain)
            if avail:
                return True
        except Exception as e:  # noqa: BLE001
            log.debug("registrar check failed for %s: %s", domain, e)
        try:
            return await self.rdap.is_available(domain)
        except Exception:  # noqa: BLE001
            return False

    async def _try_register(self, item: WatchItem) -> RegisterResult | None:
        async def one(reg: Registrar) -> tuple[Registrar, RegisterResult]:
            try:
                if item.max_price is not None:
                    _, price = await reg.check(item.domain)
                    if price is not None and price > item.max_price:
                        return reg, RegisterResult(False, f"price {price} over max {item.max_price}")
                res = await reg.register(item.domain)
            except Exception as e:  # noqa: BLE001
                res = RegisterResult(False, f"error: {e}")
            self.store.log_attempt(item.domain, reg.name, res.ok, res.message)
            return reg, res

        if self.s.strategy == "parallel":
            for coro in asyncio.as_completed([one(r) for r in self.registrars]):
                reg, res = await coro
                if res.ok:
                    self.store.set_status(item.domain, "caught", reg.name)
                    return res
            return None

        for reg in self.registrars:
            reg_, res = await one(reg)
            if res.ok:
                self.store.set_status(item.domain, "caught", reg_.name)
                return res
        return None

    async def catch(self, item: WatchItem) -> bool:
        """Poll until the domain drops, then register it. Returns True if caught."""
        end = (item.estimated_drop or utcnow()) + timedelta(minutes=self.s.window_minutes)
        log.info("catch window open for %s (until %s)", item.domain, end.isoformat())
        while utcnow() <= end:
            if self.s.blind_register or await self._available(item.domain):
                res = await self._try_register(item)
                if res:
                    log.info("CAUGHT %s: %s", item.domain, res.message)
                    return True
                # Someone else may have it already.
                try:
                    st = await self.rdap.lookup(item.domain)
                    if st.stage is Stage.ACTIVE:
                        log.info("LOST %s: registered by someone else", item.domain)
                        self.store.set_status(item.domain, "lost")
                        return False
                except Exception:  # noqa: BLE001
                    pass
            await asyncio.sleep(self.s.poll_interval)
        log.info("window closed for %s without a catch", item.domain)
        # Leave it watching; a refresh will reclassify it.
        return False

    async def tick(self) -> None:
        for item in self.due():
            task = self._active.get(item.domain)
            if task is None or task.done():
                self._active[item.domain] = asyncio.create_task(self.catch(item))

    async def run_forever(self, tick_seconds: float = 30.0) -> None:
        last_refresh = datetime.min.replace(tzinfo=timezone.utc)
        while True:
            if utcnow() - last_refresh >= timedelta(hours=self.s.refresh_hours):
                await self.refresh()
                last_refresh = utcnow()
            await self.tick()
            await asyncio.sleep(tick_seconds)
