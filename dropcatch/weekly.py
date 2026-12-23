"""Once a week, one message: what was caught, lost and spent, and what is coming up."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from .clock import utcnow
from .db import DB, parse_dt

log = logging.getLogger("dropcatch.weekly")

DAY, HOUR = 0, 8  # Monday, UTC


class Weekly:
    def __init__(self, db: DB, notifier, results=None, busy=lambda: False):
        self.db, self.notifier, self.results, self.busy = db, notifier, results, busy

    def report(self) -> dict:
        now = utcnow()
        since, soon = (now - timedelta(days=7)).isoformat(), (now + timedelta(days=30)).isoformat()
        one = lambda sql, *a: self.db.one(sql, a)  # noqa: E731
        got = self.db.q("SELECT domain, cost, registrar FROM purchases WHERE at >= ? ORDER BY at", (since,))
        lost = [r for r in (self.results.losses() if self.results else []) if r["added_at"] >= since and r["result"] == "taken"]
        sold = self.db.q("SELECT domain, sold_price FROM portfolio WHERE status='sold' AND sold_at >= ?", (since,))
        renew = self.db.q("SELECT domain, expires, renewal FROM portfolio WHERE status='owned' AND expires BETWEEN ? AND ? ORDER BY expires", (now.isoformat(), soon))
        return {"from": since, "to": now.isoformat(), "caught": got, "spent": round(sum(r["cost"] for r in got), 2), "lost": [
            {"domain": r["domain"], "why": r["why"], "who": (r["who"] or {}).get("name")} for r in lost], "sold": sold, "renew": renew,
            "renew_cost": round(sum(r["renewal"] or 0 for r in renew), 2),
            "offers": one("SELECT COUNT(*) n FROM offers WHERE status='open'")["n"],
            "watched": one("SELECT COUNT(*) n FROM watches WHERE status IN ('pending_delete', 'redemption')")["n"],
            "starred": self.db.q("SELECT s.domain, w.estimated_drop at FROM shortlist s JOIN watches w ON w.domain=s.domain WHERE w.estimated_drop "
                                 "BETWEEN ? AND ? ORDER BY 2", (now.isoformat(), (now + timedelta(days=7)).isoformat()))}

    @staticmethod
    def text(r: dict) -> tuple[str, str]:
        n = lambda k, one, many: f"{k} {one if k == 1 else many}"  # noqa: E731
        lines = [f"Caught: {n(len(r['caught']), 'name', 'names')}, ${r['spent']:,.2f} spent."]
        lines += [f"  {x['domain']} (${x['cost']:,.2f}, {x['registrar']})" for x in r["caught"][:15]]
        lines.append(f"Lost: {n(len(r['lost']), 'name', 'names')}.")
        lines += [f"  {x['domain']}" + (f", taken by {x['who']}" if x["who"] else "") for x in r["lost"][:10]]
        if r["sold"]:
            lines.append(f"Sold: {n(len(r['sold']), 'name', 'names')} for ${sum(x['sold_price'] or 0 for x in r['sold']):,.0f}.")
        lines += ["", "Coming up:"]
        lines += [f"  {x['domain']} drops on {x['at'][:10]} (on your shortlist)" for x in r["starred"][:10]]
        if r["watched"]:
            lines.append(f"  {n(r['watched'], 'watched name is', 'watched names are')} close to dropping.")
        if r["renew"]:
            lines.append(f"  {n(len(r['renew']), 'name', 'names')} to renew in 30 days, about ${r['renew_cost']:,.0f}: " + ", ".join(x["domain"] for x in r["renew"][:8]))
        if r["offers"]:
            lines.append(f"  {n(r['offers'], 'offer waits', 'offers wait')} for your answer.")
        if lines[-1] == "Coming up:":
            lines.append("  nothing planned.")
        return f"Your week: {len(r['caught'])} caught, {len(r['lost'])} lost, ${r['spent']:,.0f} spent", "\n".join(lines)

    def due(self) -> bool:
        now = utcnow()
        last = parse_dt((self.db.setting("weekly_state") or {}).get("sent"))
        monday = (now - timedelta(days=(now.weekday() - DAY) % 7)).replace(hour=HOUR, minute=0, second=0, microsecond=0)
        if last is None:  # a new install: start with the next Monday, not at once
            self.db.set_setting("weekly_state", {"sent": now.isoformat()})
            return False
        return now >= monday > last and not self.busy() and self.notifier.configured()

    async def loop(self) -> None:
        await asyncio.sleep(120)
        while True:
            try:
                if self.due():
                    self.db.set_setting("weekly_state", {"sent": utcnow().isoformat()})
                    await self.notifier.send("weekly", *self.text(self.report()))
            except Exception:  # noqa: BLE001
                log.exception("weekly summary failed")
            await asyncio.sleep(900)
