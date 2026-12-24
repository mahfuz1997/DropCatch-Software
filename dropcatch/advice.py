"""For the names you own: what to ask, and whether to renew.

Prices come from the sales statistics in your database (NameBio's keyword and extension figures): how often names with
the same words, in the same place, sold and for how much. They are averages over many sales, not a list of comparable
names, so a suggestion is a starting point and always comes with the figures behind it.
"""
from __future__ import annotations

import math

from .clock import utcnow
from .db import DB, parse_dt
from .rivals import Rivals, Use
from .scoring import investor as I
from .scoring import investor_lists
from .scoring.engine import context

PLACE = {"exact": "as the whole name", "start": "at the start", "end": "at the end", "middle": "in the middle"}
FEE = 0.15  # what a marketplace usually keeps
# How many sales a word's own average needs before it counts as much as the usual price in that place of a name. Measured
# on NameBio's figures (Dec 2026): words with over 100 sales hardly differ at the start or end of names (a spread of 0.2),
# while words with 3 or 4 sales seem to differ three times as much, which is chance. One-word names do differ.
TRUST = {"exact": 2, "start": 20, "end": 20, "middle": 20}
STRONG, FAIR = 30, 10  # sales of the least-sold word
ENOUGH = 200           # words needed to know the usual price of a place
YEARS = 5    # how long a name is kept waiting for a buyer, if keeping it pays
CUTS = (0.10, 0.15, 0.20)  # what to take off the asking price after each half year without an offer
CUT_AFTER = 182            # days
LEARN = 20  # sales of your own before they correct the suggestions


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
        self._usual: dict[str, float] = {}  # place in the name -> log of the usual price there
        self._own: tuple = ()  # (what was sold, {"sales", "need", "factor"})
        self.offers = None  # set by the app (offers.py)

    def price(self, domain: str) -> dict | None:
        """{"price", "low", "high", "chance" (a year), "why"} or None with too little to go on."""
        p, own = self._raw(domain), self.learned()
        if not p or not own["factor"]:
            return p
        f = own["factor"]
        return {**p, "price": nice(p["price"] * f), "low": nice(p["low"] * f), "high": nice(p["high"] * f),
                "why": [*p["why"], f"your own {own['sales']} sales went for {f:.0%} of these averages, so the price is adjusted"]}

    def short(self, domains: list[str]) -> dict:
        """For lists: domain -> [price, low, high, chance a year, strength 1-3, likely income, cost], or None with too little to go on."""
        worth = self.worths(domains)
        offers = self.offers.by_name() if self.offers else {}
        out = {}
        for d in domains:
            p = self.with_offer(self.price(d), (offers.get(d) or {}).get("offer"))
            w = worth.get(d)
            out[d] = [p["price"], p["low"], p["high"], p["chance"], p["strength"], w and w["income"], w and w["cost"]] if p else None
        return out

    def strengths(self, domains: list[str]) -> dict[str, int]:
        """For filters: 3 for a strong estimate, 2 fair, 1 weak, 0 with too little to go on. The same as the lists show."""
        offers = self.offers.by_name() if self.offers else {}
        got = ((d, self.with_offer(self._raw(d), (offers.get(d) or {}).get("offer"))) for d in domains)
        return {d: p["strength"] if p else 0 for d, p in got}

    def worths(self, domains: list[str]) -> dict[str, dict]:
        """What a name is likely to bring in on average, before what you pay for it.

        About 2% of the names investors hold sell in a year. That is no figure for any free name: most of them nobody wants
        to hold. So the chance counts for the share of such names that someone cared to register when they dropped."""
        from .jobs import known_scores
        rivals, use, scores, usual = Rivals(self.db), Use(self.db), known_scores(self.db, domains), float(self.db.setting("spending")["usual_price"])
        out = {}
        for d in domains:
            p = self.price(d)
            if not p or not p["chance"]:
                continue
            score = scores.get(d)
            if score is None:
                score = self.scores.score(d, save=False).score
            taken = use.taken(d)
            wanted = rivals.wanted(score, len(taken or []))
            sells = p["chance"] * wanted
            renew = I._renewal(context(d))
            year = sells * p["price"] * (1 - FEE)
            years, left, income = YEARS if year > renew else 1, 1.0, 0.0
            for y in range(years):
                income += left * (year - (renew if y else 0))
                left *= 1 - sells
            out[d] = {"income": round(income), "cost": round(usual, 2), "wanted": wanted, "sells": round(sells, 5), "years": years, "counted": taken is not None}
        return out

    def learned(self) -> dict:
        """What your own sales say about the suggestions. They count from LEARN sales on, and more with each one."""
        sold = self.db.q("SELECT domain, sold_price FROM portfolio WHERE status='sold' AND sold_price > 0 ORDER BY domain")
        key = (self.scores.sales(), tuple((r["domain"], r["sold_price"]) for r in sold))
        if not self._own or self._own[0] != key:
            logs = sorted(math.log(r["sold_price"] / (p["price"] * (1 - FEE))) for r in sold if (p := self._raw(r["domain"])))
            n, factor = len(logs), None
            if n >= LEARN:
                mid = (logs[(n - 1) // 2] + logs[n // 2]) / 2
                factor = round(min(4.0, max(0.25, math.exp(mid * n / (n + 10)))), 3)
            self._own = (key, {"sales": n, "need": LEARN, "factor": factor})
        return self._own[1]

    def _raw(self, domain: str) -> dict | None:
        sales = self.scores.sales()
        if self._of is not sales:
            self._cache, self._of, self._usual = {}, sales, self._places(sales)
        cache = self._cache
        if len(cache) > 50_000:
            cache = self._cache = {}  # a new one: other threads may be reading the old
        if domain not in cache:
            cache[domain] = self._price(domain, sales)
        return cache[domain]

    @staticmethod
    def _places(sales) -> dict[str, float]:
        """The usual price of a name with a known word in each place: the middle one of all words sold 10 times or more
        (3 or more for one-word names, where few words have sold that often)."""
        logs: dict[str, list[float]] = {p: [] for p in TRUST}
        for v in sales.keywords.values() if sales else ():
            for pos, got in logs.items():
                x = v.get(pos)
                if x and x[0] >= (3 if pos == "exact" else 10):
                    n, avg = x[0], x[1]
                    typical = I._typical(n, avg, x[2] if len(x) > 2 else avg, x[3] if len(x) > 3 else 0.0)
                    if typical >= 1:
                        got.append(math.log(typical))
        return {p: sorted(x)[len(x) // 2] for p, x in logs.items() if len(x) >= ENOUGH}

    def _pull(self, stats: list[tuple]) -> float:
        """What to multiply the plain estimate by, so that words with few sales lean on the usual price instead."""
        moves = []
        for _, pos, n, avg, mx, sd in stats:
            if n < 3:
                continue  # not in the plain estimate either
            own, usual = math.log(max(I._typical(n, avg, mx, sd), 1.0)), self._usual.get(pos)
            moves.append(0.0 if usual is None else (usual - own) * TRUST[pos] / (n + TRUST[pos]))
        return math.exp(sum(moves) / len(moves)) if moves else 1.0

    def _price(self, domain: str, sales) -> dict | None:
        c = context(domain, sales=sales)
        p = I._price(c)
        if not p or p < 1:
            return None
        why, spread, strength, basis = [], 1.0, 2, "Prices of short names follow the market, not single words"
        pattern = I._pattern(c)
        if not pattern and "".join(c.words) != c.sld.replace("-", ""):
            return None  # ai69420.com is not a sale of "ai": the figures are for the words alone
        if pattern:
            why.append(f"{pattern} .com names: investors pay from about ${investor_lists.COM_FLOORS[pattern]:,}, buyers for use about three times that")
        else:
            seen, stats = [], I._wstats(c)
            p *= self._pull(stats)
            least = min(stats, key=lambda x: x[2])
            strength = 3 if least[2] >= STRONG else 2 if least[2] >= FAIR else 1
            basis = (f"\"{least[0]}\" has {least[2]:,.0f} sale{'s' * (least[2] != 1)} in this place"
                     + (", so the usual price of such names counts for more than its own" if strength == 1 and least[2] >= 3 else ""))
            for w, pos, n, avg, mx, sd in stats:
                why.append(f"\"{w}\" {PLACE[pos]}: {n:,.0f} sale{'s' * (n != 1)}, ${avg:,.0f} on average, highest ${mx:,.0f}" if n
                           else f"\"{w}\" {PLACE[pos]}: no sales reported")
                if n >= 3:
                    seen.append(I._lognormal(n, avg, sd)[1])
            spread = sum(seen) / len(seen) if seen else 1.0
            if c.tld != "com":
                why.append(f".{c.tld} names sell at about {I._tld_factor(c):.0%} of .com prices")
        room = math.exp(0.67 * min(spread, 1.6))  # about half of such sales fall between low and high
        return {"price": nice(p), "low": nice(p / room), "high": nice(p * room), "chance": round(I._str(c) or 0, 4), "why": why,
                "strength": strength, "basis": basis}

    @staticmethod
    def with_offer(p: dict | None, offer: float | None) -> dict | None:
        """A real offer is a floor: the first one is rarely the most someone would pay."""
        if not offer:
            return p
        why = [f"someone offered ${offer:,.0f}, and a first offer usually leaves room"]
        low, mid, high = nice(offer), nice(offer * 1.5), nice(offer * 2.5)
        if not p:
            return {"price": mid, "low": low, "high": high, "chance": None, "why": why, "strength": 3, "basis": "It rests on a real offer"}
        return {**p, "price": max(p["price"], mid), "low": max(p["low"], low), "high": max(p["high"], high), "why": why + p["why"]}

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
        asked = r.get("asked") or 0
        if price and price["chance"] is not None:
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
        if do == "drop" and asked:
            do, why = "think", why + f". But {asked} {'person' if asked == 1 else 'people'} asked about it"
        elif do == "drop" and score >= 85:
            do, why = "think", why + f". But it scores {score}"
        elif do == "keep" and years >= 4 and not asked and not offer:
            do, why = "think", why + f". But you have had it {years:.0f} years without an offer"
        return {"do": do, "why": why, "cost": round(cost, 2)}

    @staticmethod
    def cut(r: dict, suggest: dict | None) -> dict | None:
        """A lower asking price for a name nobody has asked about in half a year: {"price", "why", "step"}. Never under your
        lowest price, what you paid, or the low end of what such names sell for."""
        asking, step = r.get("asking"), r.get("cuts") or 0
        since = parse_dt(r.get("asking_since") or r.get("registered_at"))
        if r.get("status") != "owned" or not asking or not since or step >= len(CUTS):
            return None
        days = (utcnow() - since).days
        last = parse_dt(r.get("last_asked"))
        if days < CUT_AFTER or last and last > since:
            return None
        least = max(r.get("floor") or 0, (r.get("cost") or 0) + (r.get("renewals") or 0), suggest["low"] if suggest else 0)
        price = nice(asking * (1 - CUTS[step]))
        if price < least:
            price = nice(least)
        if price >= asking:
            return None
        return {"price": price, "step": step + 1, "why": f"{days // 30} months at ${asking:,.0f} without an offer: try {1 - price / asking:.0%} less"}

    def add(self, rows: list[dict]) -> list[dict]:
        asked = self.offers.by_name() if self.offers else {}
        for r in rows:
            own = r["status"] == "owned"
            r.update(asked.get(r["domain"]) or {"offer": None, "asked": 0, "last_asked": None})
            r["suggest"] = self.with_offer(self.price(r["domain"]), r["offer"]) if own else None
            r["advice"] = self.renew(r, r["suggest"]) if own else None
            r["cut"] = self.cut(r, r["suggest"])
        return rows

    def line(self, r: dict) -> str:
        """A few words for the reminder message."""
        r = {**r, **((self.offers.by_name() if self.offers else {}).get(r["domain"]) or {})}
        a = self.renew(r, self.with_offer(self.price(r["domain"]), r.get("offer")))
        return {"keep": ": worth renewing", "think": ": your call", "drop": ": probably not worth renewing"}[a["do"]] if a else ""
