"""For the names you own: what to ask, and whether to renew.

Prices come from the sales statistics in your database (NameBio's keyword and extension figures): how often names with
the same words, in the same place, sold and for how much. They are averages over many sales, not a list of comparable
names, so a suggestion is a starting point and always comes with the figures behind it.
"""
from __future__ import annotations

import math

from .clock import utcnow
from .db import DB, parse_dt
from .scoring import investor as I
from .scoring import investor_lists
from .scoring.engine import context

PLACE = {"exact": "as the whole name", "start": "at the start", "end": "at the end", "middle": "in the middle"}
FEE = 0.15  # what a marketplace usually keeps


def nice(v: float) -> int:
    """Two leading digits: anything finer would look more certain than it is."""
    if v < 100:
        return max(50, round(v / 10) * 10)
    step = 10 ** (len(str(int(v))) - 2)
    return int(round(v / step) * step)


class Advisor:
    def __init__(self, db: DB, scores):
        self.db, self.scores = db, scores
        self._cache: dict[str, dict | None] = {}
        self._of = None

    def price(self, domain: str) -> dict | None:
        """{"price", "low", "high", "chance" (a year), "why"} or None with too little to go on."""
        sales = self.scores.sales()
        if self._of is not sales:
            self._cache, self._of = {}, sales
        if domain not in self._cache:
            if len(self._cache) > 20_000:
                self._cache.clear()
            self._cache[domain] = self._price(domain, sales)
        return self._cache[domain]

    def _price(self, domain: str, sales) -> dict | None:
        c = context(domain, sales=sales)
        p = I._price(c)
        if not p or p < 1:
            return None
        why, spread = [], 1.0
        pattern = I._pattern(c)
        if pattern:
            why.append(f"{pattern} .com names: investors pay from about ${investor_lists.COM_FLOORS[pattern]:,}, buyers for use about three times that")
        else:
            seen = []
            for w, pos, n, avg, mx, sd in I._wstats(c):
                why.append(f"\"{w}\" {PLACE[pos]}: {n:,.0f} sale{'s' * (n != 1)}, ${avg:,.0f} on average, highest ${mx:,.0f}" if n
                           else f"\"{w}\" {PLACE[pos]}: no sales reported")
                if n >= 3:
                    seen.append(I._lognormal(n, avg, sd)[1])
            spread = sum(seen) / len(seen) if seen else 1.0
            if c.tld != "com":
                why.append(f".{c.tld} names sell at about {I._tld_factor(c):.0%} of .com prices")
        room = math.exp(0.67 * min(spread, 1.6))  # about half of such sales fall between low and high
        return {"price": nice(p), "low": nice(p / room), "high": nice(p * room), "chance": round(I._str(c) or 0, 4), "why": why}

    def renew(self, r: dict, price: dict | None) -> dict | None:
        """Is another year worth its cost? {"do": keep|think|drop, "why"}."""
        if r.get("status") != "owned":
            return None
        cost = r.get("renewal") or I._renewal(context(r["domain"]))
        score, offer = r.get("score") or 0, r.get("offer") or 0
        if offer >= 3 * cost:
            return {"do": "keep", "why": f"someone offered ${offer:,.0f}: that pays for {offer / cost:,.0f} years"}
        since = parse_dt(r.get("registered_at"))
        years = (utcnow() - since).days / 365 if since else 0
        if price:
            worth = price["price"] * (1 - FEE) * price["chance"]
            why = (f"about a {price['chance']:.1%} chance a year to sell near ${price['price']:,}: worth ${worth:,.0f} a year "
                   f"after fees, against ${cost:,.0f} to renew")
            ratio = worth / cost
            do = "keep" if ratio >= 1.5 else "think" if ratio >= 0.7 else "drop"
        elif score:
            why = f"too few sales with these words to judge the price; it scores {score}"
            do = "keep" if score >= 85 else "think" if score >= 50 else "drop"
        else:
            return None
        if do == "drop" and score >= 85:
            do, why = "think", why + f". But it scores {score}"
        elif do == "keep" and years >= 4 and not offer:
            do, why = "think", why + f". But you have had it {years:.0f} years without an offer"
        return {"do": do, "why": why, "cost": round(cost, 2)}

    def add(self, rows: list[dict]) -> list[dict]:
        for r in rows:
            own = r["status"] == "owned"
            r["suggest"] = self.price(r["domain"]) if own else None
            r["advice"] = self.renew(r, r["suggest"]) if own else None
        return rows

    def line(self, r: dict) -> str:
        """A few words for the reminder message."""
        a = self.renew(r, self.price(r["domain"]))
        return {"keep": ": worth renewing", "think": ": your call", "drop": ": probably not worth renewing"}[a["do"]] if a else ""
