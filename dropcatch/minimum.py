"""How often names reach a score, so the auto-buy minimum can be chosen from what really drops.

Each daily run stores how many names had each score: one count for every drop day of the deletion lists, and one a day for
names that were free to register. A drop day is on the lists for several days in a row; the last count replaces the rest.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import timedelta

from .avoid import Avoid
from .clock import utcnow
from .db import DB, now_iso

TOP = 60    # names kept with each count
DAYS = 60   # how far back the report looks
FREE = ("available", "secured", "registering")


class Minimum:
    def __init__(self, db: DB):
        self.db = db

    def _put(self, day: str, kind: str, low: float, scores: Counter, rows: list[dict]) -> None:
        top = [[r["domain"], r["score"]] for r in sorted(rows, key=lambda r: -r["score"])[:TOP]]
        self.db.x("INSERT INTO score_days(day, kind, low, scores, top, at) VALUES (?,?,?,?,?,?) ON CONFLICT(day, kind) DO UPDATE "
                  "SET low=excluded.low, scores=excluded.scores, top=excluded.top, at=excluded.at",
                  (day, kind, low, json.dumps({str(int(s)): n for s, n in sorted(scores.items())}), json.dumps(top), now_iso()))

    def record(self, day: str, rows: list[dict], low: float, scores: dict[str, Counter] | None = None) -> None:
        """rows: what the daily run kept. scores: every scored name of each drop day, not only the kept ones."""
        by: dict[str, list[dict]] = {}
        for r in rows:
            if r.get("drop_day"):
                by.setdefault(r["drop_day"], []).append(r)
        for d, part in by.items():
            full = (scores or {}).get(d)
            self._put(d, "dropping", low if full else min(r["score"] for r in part),
                      full or Counter(r["score"] for r in part), part)
        free = [r for r in rows if r.get("kind") == "dropped" and r.get("status") in FREE]
        self._put(day, "free", low, Counter(r["score"] for r in free), free)

    def _seed(self) -> None:
        """After an update: start from the list that is already there."""
        st = self.db.setting("droplists_state") or {}
        if st.get("rows") and st.get("ran_on") and not st.get("imported"):
            self.record(st["ran_on"], st["rows"], min(r["score"] for r in st["rows"]))

    def report(self) -> dict:
        if not self.db.one("SELECT 1 FROM score_days LIMIT 1"):
            self._seed()
        since = (utcnow() - timedelta(days=DAYS)).date().isoformat()
        days = [{"day": r["day"], "kind": r["kind"], "low": r["low"], "scores": json.loads(r["scores"]), "top": json.loads(r["top"])}
                for r in self.db.q("SELECT * FROM score_days WHERE day >= ? ORDER BY day DESC, kind", (since,))]
        held = Avoid(self.db).flags({t[0] for d in days for t in d["top"]})
        spending, drops = self.db.setting("spending"), self.db.setting("droplists") or {}
        return {"days": days, "held": held, "price": spending["usual_price"], "names_day": spending["names_day"] if spending["limits"] else 0,
                "max_day": spending["max_day"] if spending["limits"] else 0, "buys_free": bool(drops.get("auto_register")), "buys_dropping": bool(drops.get("buy_dropping"))}
