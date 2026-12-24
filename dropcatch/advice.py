"""For any name what it would likely bring, and for the names you own what to ask and whether to renew.

The estimate comes from a model of real sales (scoring/price.py) that knows the kind of name, its score, its length and
extension, and what its words sold for according to the statistics in your database (NameBio's figures). It always comes with
the parts it is made of and the figures behind it. Nobody can know the price of one name: of real sales the model hadn't seen,
half fell between its low and high.
"""
from __future__ import annotations

import math

from .clock import utcnow
from .db import DB, parse_dt
from .rivals import Rivals, Use
from .scoring import investor as I
from .scoring import price as P
from .scoring.engine import context

PLACE = {"exact": "as the whole name", "start": "at the start", "end": "at the end", "middle": "in the middle"}
FEE = 0.15  # what a marketplace usually keeps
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


def income(chance: float, price: float, wanted: float, renew: float) -> tuple[int, float, int]:
    """(what a name brings in on average, its chance to sell in a year, the years to keep it)"""
    sells = chance * wanted
    year = sells * price * (1 - FEE)
    years, left, total = YEARS if year > renew else 1, 1.0, 0.0
    for y in range(years):
        total += left * (year - (renew if y else 0))
        left *= 1 - sells
    return round(total), sells, years


class Advisor:
    def __init__(self, db: DB, scores):
        self.db, self.scores = db, scores
        self._cache: dict[str, dict | None] = {}
        self._of = None
        self._usual: dict[str, float] = {}  # place in the name -> log of the usual price there
        self._level: dict[str, int] = {}    # how strong each estimate is, for filters
        self.lessons: dict[str, float] = {}  # corrections to the model from the daily sales reports (salesreport.py)
        self._own: tuple = ()  # (what was sold, {"sales", "need", "factor"})
        self.offers = None  # set by the app (offers.py)

    def price(self, domain: str) -> dict | None:
        """{"price", "low", "high", "chance" (a year), "strength", "basis", "usual", "parts", "why"} or None with too little to go on."""
        p, own = self._raw(domain), self.learned()
        if not p or not own["factor"]:
            return p
        f = own["factor"]
        return {**p, "price": nice(p["price"] * f), "low": nice(p["low"] * f), "high": nice(p["high"] * f),
                "parts": [*p.get("parts", []), {"text": f"Your own {own['sales']} sales", "share": round(f - 1, 3)}]}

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
        offers, sales = self.offers.by_name() if self.offers else {}, self._now()
        if not sales or not sales.keywords:
            return {d: 3 if (offers.get(d) or {}).get("offer") else 0 for d in domains}
        level = self._level
        for d in domains:
            if d not in level:
                level[d] = P.strength(context(d, sales=sales))[0]
        return {d: level[d] or (3 if (offers.get(d) or {}).get("offer") else 0) for d in domains}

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
            total, sells, years = income(p["chance"], p["price"], wanted, I._renewal(context(d)))
            out[d] = {"income": total, "cost": round(usual, 2), "wanted": wanted, "sells": round(sells, 5), "years": years, "counted": taken is not None}
        return out

    def for_all(self) -> dict:
        """What whole.py needs to work out the price and the likely profit of every name of a list, as `short` does."""
        rivals = Rivals(self.db)
        return {"sales": self.scores.sales(), "lessons": self.lessons, "factor": self.learned()["factor"],
                "wanted": [rivals.wanted(s, 0) for s in range(101)], "cost": float(self.db.setting("spending")["usual_price"])}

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

    def _now(self):
        """The sales statistics; everything worked out from older ones is forgotten."""
        sales = self.scores.sales()
        if self._of is not sales:
            self._cache, self._level, self._of, self._usual = {}, {}, sales, P.usual_of(sales)
        if len(self._cache) > 50_000:
            self._cache = {}  # a new one: other threads may be reading the old
        if len(self._level) > 500_000:
            self._level = {}
        return sales

    def usual(self) -> dict[str, float]:
        """The usual price of a word in each place of a name."""
        self._now()
        return self._usual

    def learn(self, lessons: dict[str, float]) -> None:
        """New corrections from the daily sales reports: prices are worked out again when asked for."""
        self.lessons, self._cache, self._own = lessons, {}, ()

    def _raw(self, domain: str) -> dict | None:
        sales, cache = self._now(), self._cache
        if domain not in cache:
            cache[domain] = self._price(domain, sales)
        return cache[domain]

    def _price(self, domain: str, sales) -> dict | None:
        e = P.model().estimate(domain, sales, self._usual, self.lessons) if sales and sales.keywords else None
        if not e:
            return None
        c = context(domain, sales=sales)
        strength, basis = P.strength(c)
        why, words = [], c.words if e.kind in ("word", "two", "more") else []
        for i, w in enumerate(words):
            pos = P._place(i, len(words))
            n, avg, mx, _ = sales.kw4(w, pos)
            why.append(f"\"{w}\" {PLACE[pos]}: {n:,.0f} sale{'s' * (n != 1)}, ${avg:,.0f} on average, highest ${mx:,.0f}" if n
                       else f"\"{w}\" {PLACE[pos]}: no sales reported")
        name = P.NAMES[e.kind] + (" .com names" if c.tld == "com" else " names outside .com")
        return {"price": nice(e.price), "low": nice(e.low), "high": nice(e.high), "chance": round(e.chance, 4), "why": why, "strength": strength,
                "basis": basis, "usual": {"text": f"{name} usually sell for about", "price": nice(e.usual)},
                "parts": P.explain(c, e)}

    @staticmethod
    def with_offer(p: dict | None, offer: float | None) -> dict | None:
        """A real offer is a floor: the first one is rarely the most someone would pay."""
        if not offer:
            return p
        why = [f"Someone offered ${offer:,.0f}, and a first offer usually leaves room"]
        low, mid, high = nice(offer), nice(offer * 1.5), nice(offer * 2.5)
        if not p:
            return {"price": mid, "low": low, "high": high, "chance": None, "why": why, "strength": 3, "basis": "It rests on a real offer", "usual": None, "parts": []}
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
