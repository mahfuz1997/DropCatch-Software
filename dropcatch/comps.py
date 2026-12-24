"""Real sales like a name: your own, and any list of sales you import (domain, price and, if it has them, date and place).

No free source gives single sales for automatic use: NameBio's comparable-sales commands are paid. So the closest sales come
from your own files and the sales reports you paste (salesreport.py), and NameBio's free averages for the same words stand
beside them.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime

from .db import DB
from .names import normalize
from .scoring.engine import context, split_domain

MOST = 500_000
_PRICE = ("price", "sale price", "sold", "sold price", "amount", "usd", "price usd", "price (usd)")
_DOMAIN = ("domain", "domain name", "name", "domainname")
_DATE = ("date", "sold at", "sale date", "sold date", "sold_at")
_VENUE = ("venue", "marketplace", "where", "platform", "source")


def _money(v: str) -> float | None:
    t = re.sub(r"[^\d.,]", "", v or "")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", t):  # 1.250,00
        t = t.replace(".", "").replace(",", ".")
    try:
        p = float(t.replace(",", ""))
    except ValueError:
        return None
    return p if 0 < p < 1e9 else None


def _day(v: str) -> str | None:
    v = (v or "").strip()
    for f in ("%Y-%m-%d", "%m/%d/%Y", "%d.%m.%Y", "%b %d, %Y", "%d %b %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(v[:10] if f == "%Y-%m-%d" else v, f).date().isoformat()
        except ValueError:
            continue
    return None


def parse(raw: bytes) -> list[tuple[str, float, str | None, str]]:
    text = raw.decode("utf-8-sig", "replace")
    line = next((x for x in text.splitlines() if x.strip()), "")
    rows = csv.reader(io.StringIO(text), delimiter=max(",;\t|", key=line.count))
    head = [h.strip().lower() for h in next(rows, [])]
    col = lambda names: next((head.index(n) for n in names if n in head), None)  # noqa: E731
    d, p, t, v = col(_DOMAIN), col(_PRICE), col(_DATE), col(_VENUE)
    if d is None or p is None:
        raise ValueError("the file needs a heading row with a domain column and a price column")
    out = []
    for r in rows:
        if len(r) <= max(d, p):
            continue
        name, price = normalize(r[d]), _money(r[p])
        if name and price:
            out.append((name, price, _day(r[t]) if t is not None and len(r) > t else None, r[v].strip()[:60] if v is not None and len(r) > v else ""))
        if len(out) >= MOST:
            break
    if not out:
        raise ValueError("no sales were found in this file")
    return out


class Comps:
    def __init__(self, db: DB):
        self.db = db

    def add(self, raw: bytes) -> int:
        rows = [(d, p, t, v, " ".join(["", *context(d).words, ""])) for d, p, t, v in parse(raw)]
        return self.db.many("INSERT INTO comps(domain, price, sold_at, venue, words) VALUES (?,?,?,?,?) ON CONFLICT(domain, price) DO UPDATE "
                            "SET sold_at=COALESCE(excluded.sold_at, sold_at), venue=excluded.venue, words=excluded.words", rows, safe=True)

    def clear(self) -> None:
        self.db.x("DELETE FROM comps")

    def total(self) -> int:
        return self.db.one("SELECT COUNT(*) n FROM comps")["n"]

    def near(self, domain: str, most: int = 8) -> list[dict]:
        """The closest sales: shared words in the same place first, then the same extension and a similar length."""
        c = context(domain)
        words = [w for w in c.words if len(w) > 2]
        if not words:
            return []
        ask, args = " OR ".join("words LIKE ?" for _ in words), [f"% {w} %" for w in words]
        rows = self.db.q(f"SELECT domain, price, sold_at, venue, words FROM comps WHERE {ask} LIMIT 20000", args)
        have = {(r["domain"], r["price"]) for r in rows}
        for r in self.db.q("SELECT s.domain, s.price, r.day sold_at, r.source venue, s.words FROM report_sales s JOIN reports r ON r.id=s.report "
                           f"WHERE {ask} ORDER BY r.day DESC LIMIT 20000", args):
            if (r["domain"], r["price"]) not in have:  # imported too, or in two reports
                have.add((r["domain"], r["price"]))
                rows.append(r)
        for r in self.db.q("SELECT domain, sold_price price, sold_at FROM portfolio WHERE status='sold' AND sold_price > 0"):
            rows.append({**r, "sold_at": (r["sold_at"] or "")[:10] or None, "venue": "Your sale", "words": " ".join(["", *context(r["domain"]).words, ""])})
        out = []
        for r in rows:
            other, tld = r["words"].split(), split_domain(r["domain"])[1]
            shared = [w for w in words if w in other]
            if not shared or r["domain"] == domain and r["venue"] == "Your sale":
                continue
            fit = sum(2.0 + (c.words.index(w) == other.index(w)) + (c.words[-1] == w == other[-1]) for w in shared) / max(len(words), 1)
            fit += (tld == c.tld) * 1.5 - abs(len(other) - len(c.words)) * .8 - abs(len(r["domain"].partition(".")[0]) - len(c.sld)) * .08
            out.append({k: r[k] for k in ("domain", "price", "sold_at", "venue")} | {"fit": round(fit, 2), "shared": shared})
        return sorted(out, key=lambda r: (-r["fit"], -(r["price"])))[:most]
