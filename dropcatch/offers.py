"""People who asked about your names: who, how much, and what you answered. Kept in your own database only.

What someone really offered says more about a name than any average, so the suggested price and the renewal advice
(advice.py) read this list.
"""
from __future__ import annotations

from datetime import timedelta

from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .names import normalize

STATES = ("open", "answered", "accepted", "declined", "gone")
RECENT = 3 * 365  # days an offer still says something about the price
FIELDS = {"who": str, "contact": str, "notes": str, "amount": float, "reply": float, "at": "date", "status": "status"}


class Offers:
    def __init__(self, db: DB):
        self.db = db

    def _clean(self, body: dict) -> dict:
        out: dict = {}
        for k, kind in FIELDS.items():
            if k not in body:
                continue
            v = body[k]
            if kind == "status":
                if v not in STATES:
                    raise ValueError("unknown status")
                out[k] = v
            elif kind == "date":
                try:
                    out[k] = parse_dt(str(v)).isoformat() if v else now_iso()
                except (AttributeError, ValueError) as e:
                    raise ValueError("enter the date as YYYY-MM-DD") from e
            elif v in (None, ""):
                out[k] = None
            elif kind is float:
                out[k] = float(v)
                if not 0 < out[k] < 1e9:
                    raise ValueError("the amount must be more than 0")
            else:
                out[k] = str(v).strip()[:2000]
        return out

    def add(self, body: dict) -> int:
        d = normalize(str(body.get("domain") or ""))
        if not d:
            raise ValueError("enter the domain name they asked about")
        f = {"at": now_iso(), "status": "open", **self._clean(body)}
        return self.db.x(f"INSERT INTO offers(domain, {', '.join(f)}) VALUES (?{', ?' * len(f)})", (d, *f.values()))

    def edit(self, oid: int, body: dict) -> None:
        if not self.db.one("SELECT 1 FROM offers WHERE id=?", (oid,)):
            raise KeyError(oid)
        if new := self._clean(body):
            self.db.update("offers", oid, **new)

    def rows(self) -> list[dict]:
        return self.db.q("SELECT o.*, p.asking, p.score, p.status owned FROM offers o LEFT JOIN portfolio p ON p.domain=o.domain "
                         "ORDER BY o.status='open' DESC, o.at DESC, o.id DESC")

    def by_name(self) -> dict[str, dict]:
        """name -> {"offer": the best recent one or None, "asked": how many people asked}"""
        since = (utcnow() - timedelta(days=RECENT)).isoformat()
        return {r["domain"]: {"offer": r["best"], "asked": r["n"]} for r in self.db.q(
            "SELECT domain, MAX(amount) best, COUNT(*) n FROM offers WHERE at > ? GROUP BY domain", (since,))}

    def summary(self) -> dict:
        r = self.db.one("SELECT COUNT(*) n, SUM(status='open') open, MAX(amount) best FROM offers")
        return {"total": r["n"], "open": r["open"] or 0, "best": r["best"]}
