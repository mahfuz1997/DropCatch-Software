"""Is it really yours? After every purchase the registrar is asked whether the name is in your account.

"Registered" in an answer is the registrar's word at that second; now and then an order is undone afterwards. The account
is looked at a few minutes later and, if the name isn't there yet, again over the next day. Only then does the app say
so. Where a registrar can't be asked, the registry's own record of when the name was registered counts instead.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .money import is_real

log = logging.getLogger("dropcatch.confirm")

LOOKS = (3, 15, 60, 6 * 60, 24 * 60)  # minutes after the purchase


class Confirm:
    def __init__(self, db: DB, pool, rdap, notifier):
        self.db, self.pool, self.rdap, self.notifier = db, pool, rdap, notifier

    def due(self) -> list[dict]:
        now, out = utcnow(), []
        since = (now - timedelta(days=30)).isoformat()
        for r in self.db.q("SELECT * FROM purchases WHERE confirmed IS NULL AND at > ? ORDER BY id LIMIT 200", (since,)):
            n = r["looks"] or 0
            if n < len(LOOKS) and now - parse_dt(r["at"]) >= timedelta(minutes=LOOKS[n]):
                out.append(r)
        return out[:20]

    async def look(self, r: dict) -> str | None:
        """yes: in the account. registry: registered when you bought it. no: not there after the last look."""
        n, mine = (r["looks"] or 0) + 1, None
        try:
            reg = self.pool.get(r["registrar"])
            if is_real(reg):
                mine = await asyncio.wait_for(reg._owned(r["domain"]), 40)
        except Exception:  # noqa: BLE001 - an account that can't be asked says nothing about the name
            mine = None
        got = "yes" if mine else None
        if mine is None:
            try:
                st = await self.rdap.lookup_any(r["domain"])
                if st.registered and abs((st.registered - parse_dt(r["at"])).total_seconds()) < 26 * 3600:
                    got = "registry"
                elif st.stage.value == "available":
                    mine = False
            except Exception:  # noqa: BLE001
                pass
        if not got and n >= len(LOOKS):
            got = "no" if mine is False else "unknown"
        self.db.update("purchases", r["id"], looks=n, confirmed=got, confirmed_at=now_iso() if got else None)
        if got == "no":
            self.db.x("UPDATE portfolio SET registry='not found in your account' WHERE domain=? AND status='owned'", (r["domain"],))
            self.db.decide(r["domain"], "failed", f"Reported as registered, but it is not in your {r['registrar']} account a day later", registrar=r["registrar"])
            await self.notifier.send("caught", f"{r['domain']} is not in your account",
                                     f"{r['registrar']} said it registered {r['domain']} on {r['at'][:10]}, but a day later the name is not in your account. "
                                     "Look at the order there, and ask them for a refund if they charged you.")
        return got

    async def loop(self) -> None:
        await asyncio.sleep(45)
        while True:
            try:
                for r in self.due():
                    await self.look(r)
            except Exception:  # noqa: BLE001
                log.exception("confirming purchases failed")
            await asyncio.sleep(60)
