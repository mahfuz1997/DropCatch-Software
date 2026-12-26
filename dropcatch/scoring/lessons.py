"""What the sales reports you add teach the price estimates: a few small corrections, kept only if they prove themselves.

Plain statistics, no AI service. Every sale from FLOOR up that wasn't an auction between investors shows how far the estimate
was off. The corrections are few, and each can be said in words: the level of all prices, of one kind of name, of an
extension, of a topic, and how much more better names bring. Each is held near nothing unless many sales speak for it, and
newer sales count more. They are learned from the older days and then have to price the newest days, which they haven't
seen, better than the corrections in use. If they don't, nothing changes. Tried on made-up reports: with prices that hadn't
changed it changed nothing in 48 lessons, and when all prices were 28% lower it had three quarters of that after 16 days.
"""
from __future__ import annotations

import math
import random

from . import price as P
from .engine import context, score_domain
from .sales import Less, SalesStats

DAYS, SALES = 4, 100     # days of reports, and sales that count, before the first lesson
PULL = {"all": 0.2, "g": 0.15, "t": 0.2, "in": 0.12, "better": 0.15}  # how far each kind of correction is expected to go
LIMIT = 0.7              # and never further than this: half the price, or double
HALF = 180               # days after which a sale counts half
NEWEST = 0.3             # share of the days that is only for the proof
PROOF = 30               # sales it takes at least: with fewer, more days are
SURE = 0.8               # share of the bootstrap runs that must agree a change is an improvement
MOST = 12_000            # the newest sales looked at
ROUNDS = 40


class Sale:
    """One sale as the estimate saw it before: `plain` and what may correct it."""
    __slots__ = ("day", "y", "cut", "s", "plain", "at", "slope", "own", "about")

    def __init__(self, domain: str, price: float, day: int, lowest: float, stats: SalesStats, usual: dict):
        c = context(domain, sales=Less(stats, context(domain).words, price))
        g = P.kind(c)
        if g is None or g[0] == "N" or not P.strength(c)[0]:
            raise ValueError("no estimate")
        m, score = P.model(), score_domain(domain, lean=True).score
        group = f"{g}|{'com' if c.tld == 'com' else 'x'}"
        self.day, self.y, self.cut = day, math.log(price), math.log(max(P.FLOOR, lowest))
        self.s, self.plain = m.spreads.get(g, m.spreads["two"]), m.log_price(P.features(c, score, usual))
        self.at, self.slope = m.top.get(group, (math.inf, 0.0))
        self.own = m._own_sale(c, g, P._reported(m.steep(group, self.plain), self.s, .5))
        self.about = P.about(c, score)

    def mean(self, shift: float) -> tuple[float, float]:
        """(middle of the log prices with this correction, how much of the correction gets through)."""
        x = self.plain + shift
        over = x - self.at
        return (x + self.slope * over + self.own, 1 + self.slope) if over > 0 else (x + self.own, 1.0)

    def cost(self, taught: dict) -> float:
        """How unlikely this price was (minus the log of its likelihood): what the proof is decided on."""
        mu, _ = self.mean(sum(taught.get(k, 0.0) * v for k, v in self.about))
        return ((self.y - mu) / self.s) ** 2 / 2 + math.log(max(1e-300, 0.5 * math.erfc((self.cut - mu) / self.s / math.sqrt(2))))

    def miss(self, taught: dict) -> float:
        """How far the price was from the one expected of a report that begins at this report's lowest price: for people to read."""
        mu, _ = self.mean(sum(taught.get(k, 0.0) * v for k, v in self.about))
        tail = 0.5 * math.erfc((self.cut - mu) / self.s / math.sqrt(2))
        return abs(self.y - (mu - self.s * P._N.inv_cdf(max(1e-300, min(1 - 1e-12, tail / 2)))))


def _hazard(a: float) -> float:
    if a > 8:
        return a + 1 / a
    return math.exp(-a * a / 2) / math.sqrt(2 * math.pi) / (0.5 * math.erfc(a / math.sqrt(2)))


def fit(sales: list[Sale]) -> dict[str, float]:
    """The most likely corrections, one at a time in turns until they settle. No sale under a report's lowest price was in it."""
    newest = max(x.day for x in sales)
    weight = [0.5 ** ((newest - x.day) / HALF) for x in sales]
    where: dict[str, list[tuple[int, float]]] = {}
    for n, x in enumerate(sales):
        for k, v in x.about:
            where.setdefault(k, []).append((n, v))
    u, shift = dict.fromkeys(where, 0.0), [0.0] * len(sales)
    for _ in range(ROUNDS):
        moved = 0.0
        for k, rows in where.items():
            held = 1 / PULL[k.split(":")[0]] ** 2
            g, h = -held * u[k], held
            for n, v in rows:
                x = sales[n]
                mu, through = x.mean(shift[n])
                a = (x.cut - mu) / x.s
                z = _hazard(a)
                q = through * v
                g += weight[n] * ((x.y - mu) / x.s - z) / x.s * q
                h += weight[n] * min(1.0, max(0.03, 1 - z * (z - a))) / x.s ** 2 * q * q
            new = max(-LIMIT, min(LIMIT, u[k] + g / h))
            d = new - u[k]
            if abs(d) > 1e-4:
                u[k] = new
                moved = max(moved, abs(d))
                for n, v in rows:
                    shift[n] += d * v
        if moved < 0.002:
            break
    return {k: round(v, 3) for k, v in u.items() if abs(v) >= 0.01}


def _better(a: list[float], b: list[float], rounds: int = 200) -> float:
    """How sure it is that b fits better than a on average (less is better)."""
    gain, rng = [x - y for x, y in zip(a, b)], random.Random(1)
    return sum(sum(rng.choices(gain, k=len(gain))) > 0 for _ in range(rounds)) / rounds


def study(rows: list[tuple], stats: SalesStats, usual: dict, now: dict) -> dict:
    """rows: (domain, price, day number, the lowest price in that day's report). now: the corrections in use.
    stats: at least the words of these names; usual: P.usual_of(all of them).

    Returns {"lessons": the corrections to use from now on, "what": changed | same | dropped | wait, ...the figures behind it}."""
    sales = []
    for d, price, day, lowest in sorted(rows, key=lambda r: -r[2])[:MOST]:
        try:
            sales.append(Sale(d, price, day, lowest, stats, usual))
        except ValueError:
            continue
    days = sorted({x.day for x in sales})
    if len(days) < DAYS or len(sales) < SALES:
        return {"lessons": {}, "what": "wait", "days": len(days), "sales": len(sales)}
    cut = len(days) - max(1, round(len(days) * NEWEST))
    while cut > 1 and sum(x.day >= days[cut] for x in sales) < PROOF:
        cut -= 1
    test = [x for x in sales if x.day >= days[cut]]
    if len(test) < PROOF:
        return {"lessons": {}, "what": "wait", "days": len(days), "sales": len(sales)}
    new = fit([x for x in sales if x.day < days[cut]])
    none, used, got = ([x.cost(t) for x in test] for t in ({}, now, new))
    out, what, sure = now, "same", _better(used, got)
    if new != now and sure >= SURE:
        out, what = new, "changed"
    elif now and _better(used, none) >= SURE:  # what it learned no longer holds
        out, what = {}, "dropped"
    mean = lambda t: round(math.exp(sum(x.miss(t) for x in test) / len(test)), 3)  # noqa: E731 - "1.8 times too high or too low"
    return {"lessons": out, "what": what, "before": mean(now), "after": mean(out if what != "same" else new), "sure": round(sure, 2),
            "learned_from": len(sales) - len(test), "tested_on": len(test), "days": len(days), "sales": len(sales)}


_GROUPS = {"word": "One-word", "two": "Two-word", "more": "Longer", "coined": "Invented", "mixed": "Letter-and-number",
           "L1": "1-letter", "L2": "2-letter", "L3": "3-letter", "L4": "4-letter"}
_TOPIC = {"ai_tech": "AI and technology", "realestate": "real estate", "home_services": "home services", "fashion_beauty": "fashion and beauty",
          "fitness_sports": "fitness and sports", "home_garden": "home and garden", "family_kids": "family and children",
          "arts_music": "arts and music", "auto": "cars", "commerce": "shopping"}


def words(key: str) -> str:
    """What a correction is about: "Two-word .com names"."""
    if key == "all":
        return "All names"
    if key == "better":
        return "Every 20 points of score"
    what, _, x = key.partition(":")
    if what == "g":
        g, _, com = x.partition("|")
        return f"{_GROUPS.get(g, g)} {'.com names' if com == 'com' else 'names outside .com'}"
    if what == "t":
        return {"cc": "Names in smaller country extensions", "new": "Names in new extensions"}.get(x, f".{x} names")
    return f"Names about {_TOPIC.get(x, x.replace('_', ' '))}"
