"""The names you starred, from any list, with your notes. And what they have in common: names like them get a small mark.

The taste bonus is shown beside the score and helps sorting. It never lowers anything, and automatic buying ignores it.
"""
from __future__ import annotations

import math
import threading
from collections import Counter

from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .names import normalize
from .scoring.engine import split_domain

LEARN = 8       # starred or bought names before a taste shows
MOST = 3.0      # points
SAMPLE = 3000   # names to compare yours with


class Shortlist:
    def __init__(self, db: DB, scores):
        self.db, self.scores = db, scores

    def add(self, domains: list[str], note: str | None = None) -> int:
        have = set(self.names())
        new = dict.fromkeys(n for d in domains if (n := normalize(d)) and n not in have)
        return self.db.many("INSERT OR IGNORE INTO shortlist(domain, added_at, note) VALUES (?,?,?)", [(n, now_iso(), (note or "")[:2000]) for n in new], safe=True)

    def note(self, domain: str, text: str) -> None:
        self.db.x("UPDATE shortlist SET note=? WHERE domain=?", (str(text or "")[:2000], domain))

    def remove(self, domains: list[str]) -> None:
        self.db.many("DELETE FROM shortlist WHERE domain=?", [(str(d).lower(),) for d in domains], safe=True)

    def names(self) -> list[str]:
        return [r["domain"] for r in self.db.q("SELECT domain FROM shortlist")]

    def rows(self) -> list[dict]:
        rows = self.db.q("SELECT s.domain, s.added_at, s.note, d.score, d.grade, d.type, d.words, p.status owned, w.status watch, w.mode, "
                         "w.estimated_drop drops, b.status ordered FROM shortlist s LEFT JOIN domain_scores d ON d.domain=s.domain LEFT JOIN "
                         "portfolio p ON p.domain=s.domain LEFT JOIN watches w ON w.domain=s.domain LEFT JOIN (SELECT domain, MIN(status) status "
                         "FROM backorders WHERE status IN ('placed', 'caught') GROUP BY domain) b ON b.domain=s.domain ORDER BY s.added_at DESC")
        listed = {}
        for key in ("droplists_state", "closeouts_state", "feed_godaddy_state"):
            st = self.db.setting(key) or {}
            for part in [st, *(v for v in st.values() if isinstance(v, dict))]:
                for r in part.get("rows") or []:
                    if isinstance(r, dict) and r.get("domain"):
                        listed.setdefault(r["domain"], r)
        for r in rows:
            if r["score"] is None:
                s = self.scores.score(r["domain"])
                r.update(score=s.score, grade=s.grade, type=s.type)
            x = listed.get(r["domain"]) or {}
            r["drops"] = r["drops"] or x.get("drop_at") or x.get("drop_day") or x.get("drop")
            r["ends"], r["listed"], r["price"] = x.get("ends"), x.get("status"), x.get("price")
            r["tlds"] = x.get("tlds")
        return rows


class Rejected:
    """Names you don't want to see again. Every list leaves them out, and the app never buys them by itself."""

    def __init__(self, db: DB):
        self.db = db

    def names(self) -> set[str]:
        return self.db.kept("rejected", self.db.stamps.get("rejected", 0), lambda: {r["domain"] for r in self.db.q("SELECT domain FROM rejected")})

    def add(self, domains: list[str]) -> int:
        got = [n for d in domains if (n := normalize(d))]
        self.db.many("DELETE FROM shortlist WHERE domain=?", [(d,) for d in got])
        self.db.many("INSERT OR IGNORE INTO rejected(domain, at) VALUES (?,?)", [(d, now_iso()) for d in got], safe=True)
        self.db.saved("rejected")
        return len(got)

    def remove(self, domains: list[str]) -> None:
        self.db.many("DELETE FROM rejected WHERE domain=?", [(str(d).lower(),) for d in domains], safe=True)
        self.db.saved("rejected")

    def rows(self) -> list[dict]:
        return self.db.q("SELECT r.domain, r.at, d.score, d.grade, d.type, d.words FROM rejected r LEFT JOIN domain_scores d ON d.domain=r.domain "
                         "ORDER BY r.at DESC LIMIT 5000")


def _traits(domain: str, kind: str | None, words) -> list[str]:
    sld, tld = split_domain(domain)
    n = len(sld)
    parts = words.split() if isinstance(words, str) else list(words or [])
    parts = [w.strip(",").lower() for w in parts if len(w) > 2]
    out = [f".{tld}", f"{'up to 5' if n <= 5 else '6 to 8' if n <= 8 else '9 to 12' if n <= 12 else 'over 12'} letters", f"{min(len(parts), 3)} words"]
    if kind:
        out.append(str(kind))
    return out + [f'"{w}"' for w in parts]


class Taste:
    """What the names you starred or bought share, against the names you usually see."""

    def __init__(self, db: DB):
        self.db = db
        self._learning = threading.Lock()  # two lists asked for at once learn it once
        self._of: tuple = ()
        self._points: dict[str, float] = {}

    def on(self) -> bool:
        return bool(self.db.setting("taste").get("enabled", True))

    def _learn(self) -> dict[str, float]:
        with self._learning:
            key = tuple(self.db.one("SELECT (SELECT COUNT(*) FROM shortlist) a, (SELECT MAX(added_at) FROM shortlist) b, (SELECT COUNT(*) FROM portfolio) c").values())
            if key == self._of:
                return self._points
            q = ("SELECT l.domain, d.type, d.words FROM (SELECT domain FROM shortlist UNION SELECT domain FROM portfolio) l LEFT JOIN "
                 "domain_scores d ON d.domain=l.domain")
            mine, points = self.db.q(q), {}
            if len(mine) >= LEARN:
                base = self.db.q("SELECT domain, type, words FROM domain_scores WHERE score >= 50 AND domain NOT IN (SELECT domain FROM shortlist UNION "
                                 "SELECT domain FROM portfolio) ORDER BY rowid DESC LIMIT ?", (SAMPLE,))
                count = lambda rows: Counter(t for r in rows for t in set(_traits(r["domain"], r["type"], r["words"])))  # noqa: E731
                a, b = count(mine), count(base)
                for t, n in a.items():
                    word = t[0] == '"'
                    if n < (2 if word else 3):
                        continue
                    lift = ((n + .5) / (len(mine) + 1)) / ((b[t] + .5) / (len(base) + 1)) if base else 1
                    if lift > 1.3:
                        points[t] = round(min(1.5 if word else 1.0, math.log2(lift) * (.4 if word else .5)), 2)
            self._of, self._points = key, points
            return points

    def version(self) -> tuple:
        return self.on(), self._learn() and self._of

    def bonus(self, domain: str, kind=None, words=None) -> float:
        if not self.on() or not (p := self._learn()):
            return 0.0
        return self._sum(p, domain, kind, words)

    @staticmethod
    def _sum(p: dict[str, float], domain: str, kind, words) -> float:
        return round(min(MOST, sum(p.get(t, 0) for t in set(_traits(domain, kind, words)))), 1)

    def of(self, domain: str) -> dict | None:
        """The bonus of one name and what it comes from."""
        r = self.db.one("SELECT type, words FROM domain_scores WHERE domain=?", (domain,)) or {}
        b = self.bonus(domain, r.get("type"), r.get("words"))
        return {"points": b, "from": [t for t in _traits(domain, r.get("type"), r.get("words")) if t in self._points]} if b >= 1 else None

    def mark(self, rows: list[dict]) -> list[dict]:
        """Add `taste` to list rows where there is any."""
        if not self.on() or not (p := self._learn()):  # asked once for the whole list
            return rows
        return [{**r, "taste": b} if (b := self._sum(p, r["domain"], r.get("type"), r.get("words"))) >= 1 else r for r in rows]

    def report(self) -> dict:
        p = self._learn()
        n = self.db.one("SELECT COUNT(*) n FROM (SELECT domain FROM shortlist UNION SELECT domain FROM portfolio)")["n"]
        return {"on": self.on(), "names": n, "need": LEARN, "likes": sorted(({"what": k, "points": v} for k, v in p.items()), key=lambda x: -x["points"])[:12]}


def due_soon(db: DB, days: int = 3) -> list[dict]:
    """Starred names that drop in the next days (weekly summary, Today)."""
    now = utcnow()
    out = []
    for r in db.q("SELECT s.domain, w.estimated_drop at FROM shortlist s JOIN watches w ON w.domain=s.domain WHERE w.estimated_drop IS NOT NULL"):
        at = parse_dt(r["at"])
        if at and 0 <= (at - now).total_seconds() <= days * 86400:
            out.append(r)
    return out
