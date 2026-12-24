"""Alerts for closeouts: tell me when this name costs $11.

Both shops lower an unsold closeout's price once a day at a fixed time. GoDaddy's list gives the time of the next step and
Dynadot's the time the offer ends (each checked on two real lists a day apart in December 2026), so every later price and
its moment is known from one row. A fresh list corrects the times and shows which names are gone.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta

from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .notify import Notifier

log = logging.getLogger("dropcatch.pricedrops")
STEPS = {"godaddy": (50, 40, 30, 11, 5), "dynadot": (30, 15, 5)}
SHOP = {"godaddy": "GoDaddy", "dynadot": "Dynadot"}
DAY = timedelta(days=1)
AHEAD = timedelta(minutes=10)   # closeouts are first come, first served: the alert comes before the price does


def amount(v) -> float | None:
    m = re.search(r"\d+(?:\.\d+)?", str(v if v is not None else "").replace(",", ""))
    return float(m.group()) if m else None


def timetable(source: str, price, ends) -> list[tuple[int, datetime, datetime]]:
    """[(price, from, to)] for this step and every later one, or [] when the row doesn't follow the usual steps."""
    steps, p = STEPS[source], amount(price)
    if p not in steps or not ends:
        return []
    try:
        end = parse_dt(str(ends))
    except ValueError:
        return []
    i, last = steps.index(p), len(steps) - 1
    if source == "godaddy":  # the file's time is this step's end
        end += (last - i) * DAY
    return [(steps[k], end - (last - k + 1) * DAY, end - (last - k) * DAY) for k in range(i, last + 1)]


class CloseoutAlerts:
    def __init__(self, db: DB, notifier: Notifier):
        self.db, self.notifier = db, notifier

    def _times(self, source: str, target: float, price, ends) -> tuple[str, str] | None:
        """(when the price reaches the target, when the offer ends)"""
        t = timetable(source, price, ends)
        hit = next((x for x in t if x[0] <= target), None)
        return (hit[1].isoformat(), t[-1][2].isoformat()) if hit else None

    def add(self, source: str, row: dict, target: float) -> dict:
        if source not in STEPS:
            raise ValueError("source must be godaddy or dynadot")
        if str(row.get("currency") or "USD") != "USD":
            raise ValueError("price alerts need a list in US dollars")
        times = self._times(source, target, row.get("price"), row.get("ends"))
        if not times:
            raise ValueError(f"{row['domain']} never reaches ${target:g} at {SHOP[source]}")
        now = utcnow().isoformat()
        if times[1] <= now:
            raise ValueError(f"the offer for {row['domain']} has ended")
        if times[0] <= now:
            raise ValueError(f"{row['domain']} already costs ${target:g} or less")
        self.db.x("INSERT INTO closeout_alerts(domain, source, target, due_at, ends, link, score, status, added_at) VALUES "
                  "(?,?,?,?,?,?,?,'waiting',?) ON CONFLICT(domain, source) DO UPDATE SET target=excluded.target, due_at=excluded.due_at, "
                  "ends=excluded.ends, link=excluded.link, score=excluded.score, status='waiting', added_at=excluded.added_at",
                  (row["domain"], source, target, *times, row.get("link"), row.get("score"), now_iso()))
        return self.db.one("SELECT * FROM closeout_alerts WHERE domain=? AND source=?", (row["domain"], source))

    def list(self) -> list[dict]:
        return self.db.q("SELECT * FROM closeout_alerts ORDER BY status != 'waiting', due_at")

    def remove(self, domain: str, source: str) -> None:
        self.db.x("DELETE FROM closeout_alerts WHERE domain=? AND source=?", (domain, source))

    def waiting(self, source: str) -> set[str]:
        return {r["domain"] for r in self.db.q("SELECT domain FROM closeout_alerts WHERE source=? AND status='waiting'", (source,))}

    def refresh(self, source: str, rows: dict[str, dict]) -> int:
        """rows: what the shop's new, complete list says about the waiting names. A name it no longer has is gone."""
        gone, moved = [], []
        for r in self.db.q("SELECT * FROM closeout_alerts WHERE source=? AND status='waiting'", (source,)):
            now = rows.get(r["domain"])
            if now is None:
                gone.append((r["domain"], source))
            elif times := self._times(source, r["target"], now.get("price"), now.get("ends")):
                moved.append((*times, r["domain"], source))
        self.db.many("UPDATE closeout_alerts SET due_at=?, ends=? WHERE domain=? AND source=?", moved)
        return self.db.many("UPDATE closeout_alerts SET status='gone' WHERE domain=? AND source=?", gone)

    async def tick(self) -> int:
        now, sent = utcnow(), 0
        for r in self.db.q("SELECT * FROM closeout_alerts WHERE status='waiting' AND due_at <= ?", ((now + AHEAD).isoformat(),)):
            over = r["ends"] <= now.isoformat()
            self.db.x("UPDATE closeout_alerts SET status=? WHERE domain=? AND source=?", ("ended" if over else "sent", r["domain"], r["source"]))
            if over:  # the app was closed the whole time
                continue
            due, shop = parse_dt(r["due_at"]), SHOP[r["source"]]
            when = f"drops to ${r['target']:g} at {due:%H:%M} UTC" if due > now else f"has been ${r['target']:g} or less since {due:%d %b %H:%M} UTC"
            await self.notifier.send(
                "price_change", f"{r['domain']} {when}",
                f"{r['domain']} (score {r['score']}) {when} at {shop}, unless somebody bought it first. The offer ends "
                f"{parse_dt(r['ends']):%d %b %H:%M} UTC. Closeouts are first come, first served.\n{r['link'] or ''}".rstrip())
            sent += 1
        return sent

    async def loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001
                log.exception("closeout alerts failed")
            await asyncio.sleep(20)
