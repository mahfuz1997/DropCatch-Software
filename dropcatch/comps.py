"""Real sales like a name: your own, and any list of sales you import (domain, price and, if it has them, date and place).

No free source gives single sales for automatic use: NameBio's comparable-sales commands are paid. So the closest sales come
from your own files and the sales reports you paste (salesreport.py), and NameBio's free averages for the same words stand
beside them.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from operator import itemgetter

from .db import DB
from .names import normalize
from .scoring.engine import context, split_domain

MOST = 500_000
OWN = "Your own finds"     # sales you came across yourself: any day, any number
SAME_PRICE, SAME_DAYS = 0.05, 366  # two notes of one sale: about the same price, and days that are not further apart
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


def _same(a: dict, b: dict) -> bool:
    """One sale noted twice, for the same name: about the same price, and days that are not too far apart if both are known."""
    if abs(a["price"] - b["price"]) > SAME_PRICE * max(a["price"], b["price"]):
        return False
    return not a["sold_at"] or not b["sold_at"] or abs((date.fromisoformat(a["sold_at"]) - date.fromisoformat(b["sold_at"])).days) <= SAME_DAYS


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

    def totals(self) -> dict:
        """How many sales each source has: "report" the daily reports, "own" your finds, "import" your files, "sold" what you sold. reports: what to call the first."""
        names = [r["source"] for r in self.db.q("SELECT DISTINCT source FROM reports WHERE source<>?", (OWN,))]
        own, every = self.db.one("SELECT COUNT(*) n FROM report_sales WHERE report IN (SELECT id FROM reports WHERE source=?)", (OWN,)), self.db.one("SELECT COUNT(*) n FROM report_sales")
        return {"report": every["n"] - own["n"], "own": own["n"], "import": self.total(),
                "sold": self.db.one("SELECT COUNT(*) n FROM portfolio WHERE status='sold' AND sold_price > 0")["n"],
                "reports": names[0] if len(names) == 1 and names[0] else "Daily reports"}

    def near(self, domain: str, most: int = 8) -> list[dict]:
        """The closest sales of all sources in one list, each sale once: shared words in the same place count most, then the same
        extension and a similar length."""
        c = context(domain)
        words = [w for w in c.words if len(w) > 2]
        if not words:
            return []
        ask, args = " OR ".join("words LIKE ?" for _ in words), [f"% {w} %" for w in words]
        sold = [{**r, "sold_at": (r["sold_at"] or "")[:10] or None, "venue": "Your sale", "words": " ".join(["", *context(r["domain"]).words, ""])}
                for r in self.db.q("SELECT domain, sold_price price, sold_at FROM portfolio WHERE status='sold' AND sold_price > 0") if r["domain"] != domain]
        pasted = self.db.q("SELECT s.domain, s.price, r.day sold_at, r.source venue, s.words FROM report_sales s JOIN reports r ON r.id=s.report "
                           f"WHERE {ask} ORDER BY r.day DESC LIMIT 20000", args)
        files = self.db.q(f"SELECT domain, price, sold_at, venue, words FROM comps WHERE {ask} LIMIT 20000", args)
        place, last, size, long, end = [(w, c.words.index(w)) for w in words], c.words[-1], len(c.words), len(c.sld), "." + c.tld
        once, every = {}, []
        for rows in (sold, pasted, files):
            for r in rows:
                name, other, src = r["domain"], r["words"].split(), r["venue"]
                shared = [w for w, _ in place if w in other]
                if not shared:
                    continue
                seen = once.setdefault(name, [])
                if twin := next((x for x in seen if _same(x[2], r)), None):  # in two sources: shown once, with both
                    if src and src not in twin[3]:
                        twin[3].append(src)
                    continue
                fit = -abs(len(other) - size) * .8 - abs(name.index(".") - long) * .08
                if name.endswith(end) and split_domain(name)[1] == c.tld:
                    fit += 1.5
                fit += sum(2.0 + (at == other.index(w)) + (last == w == other[-1]) for w, at in place if w in shared) / len(words)
                x = (-round(fit, 2), -r["price"], r, [src] if src else [], shared)
                seen.append(x)
                every.append(x)
        every.sort(key=itemgetter(0, 1))
        return [{k: r[k] for k in ("domain", "price", "sold_at")} | {"venue": " + ".join(src), "fit": -fit, "shared": shared}
                for fit, _, r, src, shared in every[:most]]
