"""The database file, looked after while nobody waits for it.

Every few seconds, what was written lately moves from SQLite's log into the file: left alone, a request of a race would
have to do it. Every minute the new request lines are added to the totals. Once a day, after the backup and away from any
race, the history is tidied:
- Request lines older than three months are packed, a run at a time. They can still be opened.
- Scores of names that were only ever on a list are deleted after a month. A name you opened, watch, starred, own,
  ordered, raced for or decided about keeps everything.
"""
from __future__ import annotations

import asyncio
import logging
import sqlite3
from datetime import timedelta

from . import known
from .clock import utcnow
from .db import DB

log = logging.getLogger("dropcatch.tidy")

LINES, SCORES = 90, 30  # days
EVERY = 15              # seconds
QUIET = 1800            # no race this many seconds ahead
SOME = 2000
# where a name is written down because you, or the app for you, did something with it
YOURS = ("schedules", "watches", "price_watches", "purchases", "portfolio", "outcomes", "backorders", "offers", "buyers", "closeout_alerts",
         "trademarks", "lookups", "shortlist", "past_use", "ledger", "decisions", "practice", "rejected", "domain_metrics", "request_totals")


class Tidy:
    def __init__(self, db: DB, calm, backups):
        self.db, self.calm, self.backups = db, calm, backups
        self.over = False  # the app is closing

    def _stop(self) -> bool:
        return self.over or self.calm.busy()

    # ---------------------------------------------------------------- request lines
    def lines(self, before: str) -> int:
        """Pack the runs that ended before. A lost name that is still to be looked up needs its lines (results.py)."""
        n, upto = 0, self.db.one("SELECT upto FROM request_fold")["upto"]
        for r in self.db.q("SELECT kind, ref_id FROM request_totals t GROUP BY kind, ref_id HAVING MAX(last) < ? AND EXISTS (SELECT 1 FROM attempts a "
                           "WHERE a.kind=t.kind AND a.ref_id=t.ref_id AND a.status != 'caught') AND NOT SUM(domain IN "
                           "(SELECT domain FROM outcomes WHERE reason='lost' AND check_at IS NOT NULL))", (before,)):
            if self._stop():
                break
            n += self.db.pack(r["kind"], r["ref_id"], upto)
        return n

    # ---------------------------------------------------------------- scores
    def scores(self, before: str) -> int:
        yours = {r["domain"] for r in self.db.q(" UNION ".join(f"SELECT domain FROM {t}" for t in YOURS))}
        n = at = 0
        while not self._stop() and (rows := self.db.q(
                "SELECT rowid id, domain FROM domain_scores WHERE rowid > ? AND scored_at < ? AND breakdown IS NULL AND lookup IS NULL "
                "ORDER BY rowid LIMIT ?", (at, before, SOME))):
            at = rows[-1]["id"]
            n += self.db.many("DELETE FROM domain_scores WHERE rowid=? AND scored_at < ?", [(r["id"], before) for r in rows if r["domain"] not in yours], 100)
        return n

    # ---------------------------------------------------------------- once a day
    def due(self) -> bool:
        """Only on a day with a good backup, unless you switched those off."""
        day = utcnow().date().isoformat()
        if (self.db.setting("tidy_state") or {}).get("day") == day or self.calm.busy(QUIET):
            return False
        if self.backups.memory or not self.backups.config().get("enabled"):
            return True
        st = self.db.setting("backup_state")
        return bool(st.get("ok")) and (st.get("at") or "")[:10] == day

    def tidy(self) -> dict:
        now = utcnow()
        before = lambda days: (now - timedelta(days=days)).isoformat()  # noqa: E731
        got = {"day": now.date().isoformat(), "packed": self.lines(before(LINES)), "forgotten": self.scores(before(SCORES))}
        self.db.x("DELETE FROM seen WHERE at < ?", (before(known.DAYS),))
        if self._stop():
            return got  # the rest when it is quiet again
        try:
            got["shrunk"] = self.db.shrink()
        except sqlite3.OperationalError as e:  # it needs room for a copy. The file stays as it is, and tomorrow is another day
            log.warning("the database file could not be made smaller: %s", e)
            got["shrunk"] = False
        self.db.set_setting("tidy_state", got)
        if got["packed"] or got["forgotten"]:
            log.info("history tidied: %s request lines packed, %s old list scores deleted", got["packed"], got["forgotten"])
        return got

    async def loop(self) -> None:
        await asyncio.sleep(EVERY)
        n = 0
        try:
            while True:
                try:
                    await asyncio.to_thread(self.db.checkpoint)
                    if not n % 4:
                        await asyncio.to_thread(self._minute, n >= 20)  # let the app start first
                except Exception:  # noqa: BLE001 - tried again at the next turn
                    log.exception("could not tidy the database")
                n += 1
                await asyncio.sleep(EVERY)
        finally:
            self.over = True

    def _minute(self, started: bool) -> None:
        self.db.fold()
        if started and self.due():
            self.tidy()
