"""The names you starred, from any list, with your notes. And what they have in common: names like them get a small mark.

The taste bonus is shown beside the score and helps sorting. It never lowers anything, and automatic buying ignores it.
"""
from __future__ import annotations

import asyncio
import math
import threading
from collections import Counter
from datetime import timedelta

from . import known
from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .names import normalize
from .scoring.engine import split_domain

LEARN = 8       # starred or bought names before a taste shows
MOST = 3.0      # points
SAMPLE = 3000   # names to compare yours with


class Shortlist:
    AGAIN, LATER = timedelta(minutes=30), timedelta(days=1)  # after which the registry is asked again: a name that may be free, any other
    MOST = 200  # names looked up in one go
    AT_ONCE = 4
    PAUSE = 1.0  # seconds before the second try

    def __init__(self, db: DB, scores, listed=dict):
        self.db, self.scores, self.listed = db, scores, listed  # listed(): the names on your lists, each with its row
        self._looking = False

    def add(self, domains: list[str], note: str | None = None) -> int:
        have, at = set(self.names()), now_iso()  # one time for all, so they stay in the order you gave
        new = dict.fromkeys(n for d in domains if (n := normalize(d)) and n not in have)
        return self.db.many("INSERT OR IGNORE INTO shortlist(domain, added_at, note) VALUES (?,?,?)", [(n, at, (note or "")[:2000]) for n in new], safe=True)

    def note(self, domain: str, text: str) -> None:
        self.db.x("UPDATE shortlist SET note=? WHERE domain=?", (str(text or "")[:2000], domain))

    def remove(self, domains: list[str]) -> None:
        self.db.many("DELETE FROM shortlist WHERE domain=?", [(str(d).lower(),) for d in domains], safe=True)

    def names(self) -> list[str]:
        return [r["domain"] for r in self.db.q("SELECT domain FROM shortlist")]

    def rows(self) -> list[dict]:
        """`state`: where the name stands by now (known.py), None as long as nobody looked."""
        rows = self.db.q("SELECT s.domain, s.added_at, s.note, d.score, d.grade, d.type, d.words, p.status owned, w.status watch, w.mode, "
                         "COALESCE(w.estimated_drop, n.drop_at) drops, b.status ordered FROM shortlist s LEFT JOIN domain_scores d ON d.domain=s.domain LEFT JOIN "
                         "seen n ON n.domain=s.domain LEFT JOIN portfolio p ON p.domain=s.domain LEFT JOIN watches w ON w.domain=s.domain LEFT JOIN (SELECT domain, MIN(status) status "
                         "FROM backorders WHERE status IN ('placed', 'caught') GROUP BY domain) b ON b.domain=s.domain ORDER BY s.added_at DESC")
        listed, seen = self.listed() if rows else {}, known.news(self.db)
        for r in rows:
            if r["score"] is None:
                s = self.scores.score(r["domain"])
                r.update(score=s.score, grade=s.grade, type=s.type)
            x, asked = listed.get(r["domain"]) or {}, seen.get(r["domain"], ("", ""))[1]
            r["state"] = known.state(r["domain"], x, seen)
            if known.over(x):  # sold, or not: only the registry can tell
                x = {**x, "checked": None, "ends": None, "price": None, "link": None}
            r["checked"] = max(x.get("checked") or "", asked) or None
            r["drops"] = None if r["state"] in ("available", "taken", "secured") else r["drops"] or x.get("drops")
            for k in ("ends", "price", "link", "tlds", "tld_list", "all_list", "all_checked", "tld_checked"):
                if x.get(k) is not None:
                    r[k] = x[k]
        return rows

    # ---------------------------------------------------------------- is it still free?
    def due(self) -> list[str]:
        """The names to ask the registry about again. The ones you own, those on Auto-register, which have a watch of their
        own, and those someone sells are left out."""
        now, out = utcnow(), []
        for r in self.rows():
            if r["owned"] == "owned" or r["state"] in known.FOR_SALE or r["watch"] in ("queued", "error", "taken", *known.DROPPING, "available", "registering"):
                continue
            wait = self.LATER if r["state"] == "taken" or (r["state"] in known.DROPPING and (r["drops"] or "")[:10] > now.date().isoformat()) else self.AGAIN
            at = parse_dt(r["checked"])
            if not at or now - at >= wait:
                out.append(r["domain"])
        return out[:self.MOST]

    async def look(self, rdap, domains: list[str] | None = None) -> dict[str, str]:
        """Ask the registry about these names, or about those whose state may have changed. Each answer is saved as it
        comes. Returns them: name -> state. Names you asked for yourself get a second try."""
        if self._looking and domains is None:
            return {}
        self._looking, sem, said = True, asyncio.Semaphore(self.AT_ONCE), {}

        async def one(d: str) -> None:
            async with sem:
                for wait in (0, self.PAUSE)[:1 if domains is None else 2]:
                    await asyncio.sleep(wait)
                    try:
                        if state := known.heard(self.db, await rdap.lookup_any(d)):
                            said[d] = state
                            return
                    except Exception:  # noqa: BLE001 - a lookup that failed says nothing about the name
                        pass
        try:
            names = domains if domains is not None else await asyncio.to_thread(self.due)
            await asyncio.gather(*(one(d) for d in dict.fromkeys(names[:self.MOST])))
            return said
        finally:
            self._looking = False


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
    out = [f".{tld}", f"{'up to 5' if n <= 5 else '6 to 8' if n <= 8 else '9 to 12' if n <= 12 else 'over 12'} letters", ("no words", "1 word", "2 words", "3 or more words")[min(len(parts), 3)]]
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
    for r in db.q("SELECT s.domain, COALESCE(w.estimated_drop, n.drop_at) at FROM shortlist s LEFT JOIN watches w ON w.domain=s.domain "
                  "LEFT JOIN seen n ON n.domain=s.domain WHERE COALESCE(w.estimated_drop, n.drop_at) IS NOT NULL"):
        at = parse_dt(r["at"])
        if at and 0 <= (at - now).total_seconds() <= days * 86400:
            out.append(r)
    return out
