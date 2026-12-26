"""How likely someone else takes a .com or .net name the moment it drops.

Starts from 4,515 names that dropped on 22 and 23 December 2026 and were looked up in the registry afterwards: a name others
already use in another extension goes about five times as often as one nobody uses, and a higher score helps them see it.
Names on your own lists are looked up the day after they drop, and those results count more with every week.
"""
from __future__ import annotations

import json
import math
from datetime import timedelta

from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .tldcount import bonus

BASE, PER_SCORE, ONE, MORE = -1.965, 0.0439, 1.808, 2.353   # logistic fit; score counted from 60
BANDS = (0, 60, 70, 75)
WEIGHT = 30    # the starting point counts as this many names of your own
OVER = 14      # UTC hour: registered before it on the drop day means taken at the drop
MANY = 0.45    # from here a backorder is worth having beside your own requests


def start(score: float, tlds: int) -> float:
    return 1 / (1 + math.exp(-(BASE + PER_SCORE * (score - 60) + (ONE if tlds == 1 else MORE if tlds else 0))))


def cell(score: float, tlds: int) -> tuple[int, int]:
    return max(i for i, low in enumerate(BANDS) if (score or 0) >= low), min(2, tlds)


class Rivals:
    @classmethod
    def of(cls, db: DB) -> "Rivals":
        """What is known now. Read again only after another result was saved (results.py)."""
        return db.kept("rivals", db.stamps.get("outcomes", 0), lambda: cls(db))

    def __init__(self, db: DB):
        self.seen: dict[tuple[int, int], list[int]] = {}
        for r in db.q("SELECT score, tlds, result, registered_at, expected_at FROM outcomes WHERE reason='skipped' AND tlds IS NOT NULL "
                      "AND expected_at IS NOT NULL AND result IN ('taken', 'free')"):
            c = self.seen.setdefault(cell(r["score"], r["tlds"]), [0, 0])
            c[1] += 1
            if r["result"] == "taken" and r["registered_at"]:
                got, day = parse_dt(r["registered_at"]), parse_dt(r["expected_at"])
                c[0] += got.date() == day.date() and got.hour < OVER and (got.hour, got.minute, got.second) != (0, 0, 0)

    def chance(self, domain: str, score: float | None, tlds: int | None) -> float | None:
        if tlds is None or domain.rpartition(".")[2] not in ("com", "net"):
            return None
        return self.wanted(score, tlds)

    def wanted(self, score: float | None, tlds: int) -> float:
        """The share of such names anyone cared to register at the drop."""
        took, n = self.seen.get(cell(score or 0, tlds), (0, 0))
        return round((start(score or 0, tlds) * WEIGHT + took) / (WEIGHT + n), 3)


class Use:
    """The extensions each name was found in, so its bonus is known wherever the name turns up."""

    def __init__(self, db: DB):
        self.db = db

    def on(self) -> bool:
        return bool((self.db.look("scoring") or {}).get("count_bonus", True))

    def save(self, rows: list[dict]) -> None:
        at = now_iso()
        self.db.many("INSERT INTO tld_use(domain, taken, at) VALUES (?,?,?) ON CONFLICT(domain) DO UPDATE SET taken=excluded.taken, at=excluded.at",
                     [(r["domain"], json.dumps(taken(r)), at) for r in rows if taken(r) is not None])
        with self.db.quick():
            self.db.x("DELETE FROM tld_use WHERE at < ?", ((utcnow() - timedelta(days=365)).isoformat(),))

    def taken(self, domain: str) -> list[str] | None:
        r = self.db.one("SELECT taken FROM tld_use WHERE domain=?", (domain,))
        return json.loads(r["taken"]) if r else None

    def bonus(self, domain: str) -> float:
        return bonus(self.taken(domain) or []) if self.on() else 0

    def total(self, r: dict) -> float:
        """The score with the bonus, as your minimum sees it. For a row that carries its own count."""
        return min(100, (r.get("score") or 0) + (bonus(taken(r) or []) if self.on() else 0))


def taken(r: dict) -> list[str] | None:
    return r["all_list"] if isinstance(r.get("all_list"), list) else r.get("tld_list")
