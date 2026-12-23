"""Practice mode: automatic buying runs on the real lists, with your real settings, but nothing is ordered.

Every name it would have bought or raced for is written down, and the registry is asked later what became of it. A name
that stayed free after the drop was yours for the taking. For one that someone else registered in the same minute nobody
can say who would have won, so it is never counted as caught.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from .clock import utcnow
from .db import DB, now_iso, parse_dt

log = logging.getLogger("dropcatch.practice")

WHY = "practice mode is on: nothing is bought"
FIRST_LOOK = timedelta(hours=2)
AGAIN = timedelta(days=1)
FOLLOW = timedelta(days=14)


def on(db: DB) -> bool:
    return bool(db.setting("practice").get("on"))


class Practice:
    def __init__(self, db: DB, rdap):
        self.db, self.rdap = db, rdap

    @staticmethod
    def note(db: DB, domain: str, how: str, registrar: str, price: float | None, score: float | None = None, at: str | None = None,
             renewal: float | None = None) -> None:
        """how: free (it could be registered at once) or race (it was about to drop)."""
        db.x("INSERT INTO practice(domain, at, how, registrar, price, renewal, score) VALUES (?,?,?,?,?,?,?) ON CONFLICT(domain) DO UPDATE SET "
             "at=excluded.at, how=excluded.how, registrar=excluded.registrar, price=excluded.price, renewal=excluded.renewal, "
             "score=excluded.score, outcome=NULL, checked_at=NULL, by_whom=NULL",
             (domain, at or now_iso(), how, registrar, price, renewal, score))

    def due(self) -> list[dict]:
        now, out = utcnow(), []
        for r in self.db.q("SELECT * FROM practice WHERE outcome IS NULL OR outcome='free' ORDER BY at DESC LIMIT 500"):
            at, seen = parse_dt(r["at"]), parse_dt(r["checked_at"])
            if FIRST_LOOK <= now - at <= FOLLOW and (seen is None or now - seen >= AGAIN):
                out.append(r)
        return out[:20]

    async def look(self, r: dict) -> None:
        try:
            st = await self.rdap.lookup_any(r["domain"])
        except Exception:  # noqa: BLE001 - says nothing about the name
            return
        free = st.stage.value == "available"
        # a race that found nobody else: the name would have been yours, whoever took it later
        kept = "stayed" if r["outcome"] == "free" and not free else None
        self.db.x("UPDATE practice SET outcome=?, checked_at=?, by_whom=? WHERE domain=?",
                  ("free" if free else kept or "taken", now_iso(), "" if free else getattr(st, "registrar", None) or "", r["domain"]))

    def report(self) -> dict:
        rows = self.db.q("SELECT * FROM practice ORDER BY at DESC LIMIT 1000")
        sure = [r for r in rows if r["how"] == "free" or r["outcome"] in ("free", "stayed")]
        return {"on": on(self.db), "rows": rows, "names": len(rows), "sure": len(sure),
                "contested": sum(r["how"] == "race" and r["outcome"] == "taken" for r in rows),
                "waiting": sum(r["how"] == "race" and not r["outcome"] for r in rows),
                "cost": round(sum(r["price"] or 0 for r in sure), 2)}

    def clear(self) -> None:
        self.db.x("DELETE FROM practice")

    async def loop(self) -> None:
        await asyncio.sleep(90)
        while True:
            try:
                for r in self.due():
                    await self.look(r)
                    await asyncio.sleep(1)
            except Exception:  # noqa: BLE001
                log.exception("practice follow-up failed")
            await asyncio.sleep(600)
