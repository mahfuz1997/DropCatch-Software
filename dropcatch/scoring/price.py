"""What a name would likely bring when someone who wants to use it buys it.

Two questions, answered separately:

* How much do such names sell for? An additive model on the logarithm of the price: every feature (kind of name, score,
  length, what its words sold for, extension...) adds or takes off a percentage, so an estimate can show its work. It was
  fitted on 10,000 sales to end users that Domain Name Wire reported from 2013 to 2026. Such lists leave out small sales, so
  the fit uses a price distribution that is cut off where the reports begin.
* How often do such names sell at all? Those sales against 28,000 expiring .com names nobody kept. A name of a kind that is
  hardly ever sold is worth less than the few that did sell, so its price is lowered and its chance of a sale is small.

The numbers are in data/price_model.json, made by tools/fit_prices.py; no name and no sale is in it. What single words sold
for comes from the sales statistics in your own database, and the daily sales reports correct the numbers (see
dropcatch/salesreport.py).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from statistics import NormalDist

from . import investor as I
from . import investor_lists, lexicon, local
from . import text as T
from .engine import context, score_domain

FLOOR = 2000.0      # the reports the model learned from begin at this price
SPAN = 0.2          # low and high leave out this share of such sales on each side; on names new to the model half fell between them
PER_YEAR = 0.0007   # sales a year of an average expiring name; names investors hold sell 10 to 30 times as often, 1 to 2% a year
LEAST_A_YEAR, MOST_A_YEAR = 0.0002, 0.04
TLD_SELLS = (0.1, 0.25, 0.5, 1.0)  # by liquidity of the extension, against .com
# Short names are hardly among the expiring ones, as someone always keeps them. So their odds come from what exists: the
# 456,976 names of four letters are 0.3% of all .com names and 4.9% of those that sold, the 17,576 of three 0.01% and 0.7%.
SHORT = {"L1": 300.0, "L2": 300.0, "L3": 60.0, "L4": 17.0}
RETAIL = 3.0        # numbers alone: buyers for use pay about this many times what investors do
_NUMBERS = frozenset("1 2 3 4 5 6 7 8 9 10 11 12 20 21 22 23 24 30 33 40 44 50 55 60 66 77 80 88 90 99 100 101 111 123 180 200 247 300 "
                     "360 365 411 500 777 888 911 999 1000 1st 2nd 3rd".split())  # that people put into names on purpose
USUAL = {"exact": math.log(2500), "start": math.log(2000), "end": math.log(2000)}  # when there are too few statistics to know
PULL = {"exact": 2, "start": 20, "end": 20}  # this many sales of its own weigh as much as the usual price of the place
THIN = 30           # sales to end users an extension needs before a name in it gets a price
FEE = 0.15          # what a marketplace usually keeps
YEARS = 5           # how long a name is kept waiting for a buyer, if keeping it pays

_VOWELS, _RARE = frozenset("aeiou"), frozenset("jqxzvkwuy")
_LENGTHS = {"word": (3, 4, 5, 6, 8, 10, 13), "two": (6, 9, 12, 15, 19), "more": (9, 13, 17, 22, 28),
            "coined": (5, 6, 7, 8, 10, 13), "mixed": (2, 3, 4, 6, 9, 14)}
_SCORES = (10, 30, 45, 55, 65, 75, 85, 95)
_TLDS = frozenset("com de org uk net co eu fr ch ai io in at ca it nl me us cn info tv se be es app xyz".split())
_WORD_TLDS = frozenset("ai io co org net de".split())
TOPICS: dict[str, tuple[str, ...]] = {}  # word -> the trades it belongs to
for _topic, (_, _words) in lexicon.INDUSTRIES.items():
    for _w in _words:
        TOPICS[_w] = (*TOPICS.get(_w, ()), _topic)
_N = NormalDist()

# feature -> what it is about, for the explanation
FAMILY = {"s": "score", "len": "length", "st": "prices", "en": "prices", "w1": "prices", "w2": "prices", "ex": "prices", "rec": "prices",
          "stn": "sales", "enn": "sales", "w1n": "sales", "w2n": "sales", "exn": "sales", "used": "sales", "zw": "common", "zmin": "common",
          "ph": "common", "t": "extension", "wt": "extension", "vow": "letters", "rare": "letters", "rep": "letters", "cvcv": "letters",
          "hyphen": "hyphen", "geo": "place"}


def _hat(key: str, x: float, knots: tuple) -> list[tuple[str, float]]:
    """A smooth step: x between two knots counts partly for each."""
    if x <= knots[0]:
        return [(f"{key}:{knots[0]:g}", 1.0)]
    if x >= knots[-1]:
        return [(f"{key}:{knots[-1]:g}", 1.0)]
    for a, b in zip(knots, knots[1:]):
        if x <= b:
            w = (x - a) / (b - a)
            return [(f"{key}:{a:g}", 1 - w), (f"{key}:{b:g}", w)]
    return []


def kind(c) -> str | None:
    """word, two, more, coined, mixed (letters and digits), L1-L4 (letters), N1-N6 (digits; 6 or more); None for IDNs."""
    if c.kind == "idn":
        return None
    if (g := c.cache.get("group")) is None:
        g = c.cache["group"] = _group(c)
    return g


def _group(c) -> str:
    s = c.sld.replace("-", "")
    if s.isdigit():
        return f"N{min(6, len(s))}"
    if any(ch.isdigit() for ch in s):
        return "mixed"
    if c.words:
        return ("word", "two", "more")[min(2, len(c.words) - 1)]
    return f"L{len(s)}" if len(s) <= 4 else "coined"


def with_a_market(c, g: str) -> bool:
    """Nobody buys solar69420.com or xqzvk.com: numbers inside a name have to be ones people choose, letters need a vowel."""
    if g == "mixed":
        return len(c.sld) <= 4 or all(n in _NUMBERS for n in re.findall(r"\d+", c.sld))
    return g != "coined" or any(ch in "aeiouy" for ch in c.sld)


def usual_of(sales) -> dict[str, float]:
    """The usual price of a word in each place: the middle one of all words sold 10 times or more (3 for whole names)."""
    if sales is None:
        return _usual(None)
    if sales.usual is None:
        sales.usual = _usual(sales)
    return sales.usual


def _usual(sales) -> dict[str, float]:
    logs: dict[str, list[float]] = {p: [] for p in USUAL}
    for v in sales.keywords.values() if sales else ():
        for pos, got in logs.items():
            x = v.get(pos)
            if x and x[0] >= (3 if pos == "exact" else 10):
                t = I._typical(x[0], x[1], x[2] if len(x) > 2 else x[1], x[3] if len(x) > 3 else 0.0)
                if t >= 1:
                    got.append(math.log(t))
    return {p: sorted(x)[len(x) // 2] if len(x) >= 200 else USUAL[p] for p, x in logs.items()}


def _own(stats: tuple, usual: float, pull: float) -> float:
    """How far a word's own typical price is from the usual one; few sales count little."""
    n, avg, mx, sd = stats
    if n < 1:
        return 0.0
    t = math.log(max(30.0, I._typical(n, avg, mx, sd) if n >= 2 else avg))
    return (t - usual) * n / (n + pull)


_NONE = (0.0, 0.0, 0.0, 0.0)


def features(c, score: float, usual: dict[str, float], year: float = 2026.9) -> list[tuple[str, float]]:
    """(feature, amount) pairs: the logarithm of the price is the sum of amount x number in the model."""
    g, s = kind(c), c.sld.replace("-", "")
    com = c.tld == "com"
    o = "com" if com else "x"
    out = [(f"g:{g}|{o}", 1.0)]
    last = c.tld.rsplit(".", 1)[-1]
    if not com:
        out.append((f"t:{last if last in _TLDS else 'cc' if len(last) == 2 else 'new'}", 1.0))
        if g == "word":
            out.append((f"wt:{last if last in _WORD_TLDS else 'x'}", 1.0))
    if g in _LENGTHS:
        out += _hat(f"len:{g}", len(s), _LENGTHS[g])
    out += _hat({"word": f"s|w{o}", "two": "s|k", "more": "s|k"}.get(g, "s|c" if g in ("coined", "mixed") else f"s|s{o}"), score, _SCORES)
    if "-" in c.sld:
        out.append(("hyphen", 1.0))
    kw = c.sales.kw4 if c.sales and c.sales.keywords else (lambda w, pos: _NONE)
    if g == "word":
        w = c.words[0]
        e = kw(w, "exact")
        out.append((f"ex|{o}", _own(e, usual["exact"], PULL["exact"])))
        out += _hat(f"exn|{o}", math.log1p(e[0]), (0, 1, 2, 3, 4))
        out += _hat(f"rec|{o}", math.log(max(e[2], 1.0)) if e[0] else 6.0, (6, 8, 10, 12, 14))
        out += _hat("zw", T.zipf(w), (2, 3, 4, 5, 6))
        out += _hat("used", math.log1p(max(kw(w, "start")[0], kw(w, "end")[0])), (0, 2, 4, 6, 8))
    elif g in ("two", "more"):
        a, b = c.words[0], c.words[-1]
        st, en, ea, eb = kw(a, "start"), kw(b, "end"), kw(a, "exact"), kw(b, "exact")
        out += [("st", _own(st, usual["start"], PULL["start"])), ("en", _own(en, usual["end"], PULL["end"])),
                ("w1", _own(ea, usual["exact"], PULL["exact"])), ("w2", _own(eb, usual["exact"], PULL["exact"]))]
        out += _hat("stn", math.log1p(st[0]), (0, 2, 4, 6, 8)) + _hat("enn", math.log1p(en[0]), (0, 2, 4, 6, 8))
        out += _hat("w1n", math.log1p(ea[0]), (0, 1.5, 3)) + _hat("w2n", math.log1p(eb[0]), (0, 1.5, 3))
        out += _hat("zmin", min(T.zipf(w) for w in c.words), (2.5, 3.5, 4.5, 5.5))
        out += _hat("ph", min(T.phrase(x, y) for x, y in zip(c.words, c.words[1:])), (0, 3, 4.5, 6))
        if local.find(c.words):
            out.append(("geo", 1.0))
    elif g[0] == "L":
        out += [(f"vow:{g}", float(sum(ch in _VOWELS for ch in s))), (f"rare:{g}", float(sum(ch in _RARE for ch in s))),
                (f"rep:{g}", float(len(s) - len(set(s))))]
        if g == "L4":
            out.append(("cvcv", float(T.cv_pattern(s) == "CVCV")))
    return out + _hat("year", year, (2013.5, 2016, 2019, 2022, 2026))


def about(c, score: float) -> list[tuple[str, float]]:
    """What recent sales may correct in the price of a name (lessons.py): the level of all prices, of its kind, its extension
    and its topics, and how much more a better name brings."""
    com, last = c.tld == "com", c.tld.rsplit(".", 1)[-1]
    out = [("all", 1.0), (f"g:{kind(c)}|{'com' if com else 'x'}", 1.0), ("better", (score - 60) / 20)]
    if not com:
        out.append((f"t:{last if last in _TLDS else 'cc' if len(last) == 2 else 'new'}", 1.0))
    return out + [(f"in:{t}", 1.0) for t in sorted({t for w in c.words for t in TOPICS.get(w, ())})]


def retail(c) -> float:
    """Sales to end users ever reported in this extension."""
    t = c.sales.tld(c.tld) or c.sales.tld(c.tld.rsplit(".", 1)[-1]) if c.sales and c.sales.tlds else None
    return float(t.get("all_retail_sale_count") or 0) if t else 0.0


STRONG, FAIR = 30, 10  # sales of the least-sold word


def strength(c) -> tuple[int, str]:
    """How much an estimate rests on: (3 strong, 2 fair, 1 weak, 0 too little for any, why). Quick: it needs no score."""
    g = kind(c)
    if g is None or not with_a_market(c, g):
        return 0, "Names like this are hardly ever sold"
    last, sold = c.tld.rsplit(".", 1)[-1], retail(c)
    if last not in _TLDS and sold < THIN:
        return 0, f"There are hardly any reported sales of .{c.tld} names"
    if g[0] in "LN":
        if c.tld != "com":
            return (0, "Numbers outside .com are hardly ever sold") if g[0] == "N" else (1, "Prices of short names outside .com differ a lot")
        if g[0] == "N":
            return (2, "Numbers follow the market between investors") if 3 <= len(c.sld) <= 5 else (0, "There are no usual prices for numbers this long")
        return 2, "Prices of short names follow their length and letters, not words"
    if g == "coined":
        return 1, "Prices of invented names follow no words, only their length and how good they sound"
    if g == "mixed":
        return 1, "Names with letters and numbers are seldom sold"
    kw = c.sales.kw if c.sales else (lambda w, p: (0.0, 0.0))
    got = [(kw(w, _place(i, len(c.words)))[0], w) for i, w in enumerate(c.words)]
    n, w = min(got)
    top = 3 if n >= STRONG else 2 if n >= FAIR else 1
    why = f"\"{w}\" has {n:,.0f} sale{'s' * (n != 1)} in this place" if n else f"There are no reported sales with \"{w}\" in this place"
    if top > 1 and c.tld != "com" and last not in _TLDS and sold < 300:
        return top - 1, f"There are only {sold:,.0f} reported sales of .{c.tld} names"
    return top, why


def _place(i: int, n: int) -> str:
    return "exact" if n == 1 else "start" if i == 0 else "end" if i == n - 1 else "middle"


def depth(c) -> float | None:
    """How many sales the least-sold word has in its place; None when the name has no words or there are no statistics."""
    if not c.words or not (c.sales and c.sales.keywords):
        return None
    kw = c.sales.kw
    if len(c.words) == 1:
        w = c.words[0]
        return max(kw(w, "exact")[0] * 5, kw(w, "start")[0], kw(w, "end")[0])
    return min([kw(c.words[0], "start")[0], kw(c.words[-1], "end")[0]] + [kw(w, "middle")[0] * 3 + kw(w, "start")[0] * .3 for w in c.words[1:-1]])


def demand_features(c, score: float) -> list[tuple[str, float]]:
    """What tells names that get sold from expiring ones nobody keeps. score: of the name as a .com."""
    g, d = kind(c), depth(c)
    out = [(f"g:{g}", 1.0)] + _hat("s", score, (0, 10, 20, 30, 40, 50, 60, 70, 80, 90))
    if d is not None:
        out += _hat("d" if len(c.words) > 1 else "d1", math.log1p(d), (0, 1, 2, 3, 4, 5, 6, 7))
    if len(c.words) > 1 and local.find(c.words):
        out.append(("geo", 1.0))
    return out


@dataclass
class Estimate:
    price: float
    low: float
    high: float
    sold: float                 # times as often as an average expiring name
    chance: float               # of a sale in a year
    kind: str
    usual: float                # what such names usually sell for
    parts: list[tuple[str, float]] = field(default_factory=list)  # (what, share): 0.2 is 20% more
    score: float = 0.0


def _reported(mu: float, s: float, q: float) -> float:
    """Log price that the share q of the reported sales (from FLOOR on) stays under, for names around exp(mu)."""
    tail = 0.5 * math.erfc((math.log(FLOOR) - mu) / s / math.sqrt(2))
    return mu - s * _N.inv_cdf(max(1e-300, min(1 - 1e-12, (1 - q) * tail)))


class Model:
    def __init__(self, data: dict):
        self.data = data
        self.base, self.w, self.spreads, self.top = data["base"], data["price"], data["spread"], data.get("top", {})
        self.d0, self.dw, self.typical = data["demand_base"], data["demand"], data["typical"]

    def log_price(self, feats: list[tuple[str, float]]) -> float:
        w = self.w
        return self.base + sum(w.get(k, 0.0) * v for k, v in feats)

    def steep(self, group: str, mu: float) -> float:
        """The best one-word .com names bring more than the sum says."""
        at = self.top.get(group)
        return mu + at[1] * max(0.0, mu - at[0]) if at else mu

    def times(self, c, score: float) -> float:
        """How many times as often as an average expiring name such a name is sold."""
        g, there = kind(c), TLD_SELLS[max(0, min(3, c.tld_info["liquidity"]))]
        if g in SHORT:
            return SHORT[g] * math.exp(max(-1.2, min(1.2, (score - 75) / 15))) * there
        return math.exp(min(12.0, self.d0 + sum(self.dw.get(k, 0.0) * v for k, v in demand_features(c, score)))) * there

    def estimate(self, domain: str, sales=None, usual: dict | None = None, taught: dict | None = None,
                 score: float | None = None, as_com: float | None = None, c=None) -> Estimate | None:
        """None when there is too little to go on: IDNs, odd numbers inside a name, extensions that hardly ever sell.
        taught: the corrections learned from recent sales (lessons.py).
        score, as_com, c: what engine.score_both found, so that the name needn't be scored again."""
        c = c or context(domain, sales=sales)
        if not strength(c)[0]:
            return None
        g = kind(c)
        if g[0] == "N":
            return self._number(c, g)
        score = score_domain(domain, lean=True).score if score is None else score
        if as_com is None:
            as_com = score if c.tld == "com" else score_domain(f"{c.sld}.com", lean=True).score
        feats = features(c, score, usual or usual_of(sales))
        group = f"{g}|{'com' if c.tld == 'com' else 'x'}"
        recent = sum(taught.get(k, 0.0) * v for k, v in about(c, score)) if taught else 0.0
        plain, s = self.log_price(feats) + recent, self.spreads.get(g, self.spreads["two"])
        mu, typ = self.steep(group, plain), self.typical.get(group) or {"mu": plain}
        sold = self.times(c, as_com)
        less = min(1.0, sold)  # sold half as often as an average expiring name: half the price
        mid, start = _reported(mu, s, .5), _reported(typ["mu"], s, .5)
        own = self._own_sale(c, g, mid)
        by: dict[str, float] = {}
        for k, v in feats:
            fam = FAMILY.get(k.split(":")[0].split("|")[0])
            if fam:
                by[fam] = by.get(fam, 0.0) + self.w.get(k, 0.0) * v
        moves = {f: x - typ.get(f, 0.0) for f, x in by.items()}
        moves["recent"] = recent
        whole = plain - typ["mu"]
        moves["other"] = whole - sum(moves.values())
        slope = (mid - start) / whole if abs(whole) > 1e-6 else 1.0  # from the plain sum to the price that is shown
        parts = [(f, math.exp(x * slope) - 1) for f, x in sorted(moves.items(), key=lambda m: -abs(m[1]))]
        if own:
            parts.append(("record", math.exp(own) - 1))
        if less < 1:
            parts.append(("demand", less - 1))
        price, low, high = (math.exp(_reported(mu, s, q) + own) * less for q in (.5, SPAN, 1 - SPAN))
        return Estimate(price, low, high, sold,
                        max(LEAST_A_YEAR, min(MOST_A_YEAR, PER_YEAR * sold)), g, math.exp(start), parts, score)

    @staticmethod
    def _own_sale(c, g: str, mid: float) -> float:
        """A word that once sold for far more: nearly all such sales are of its .com, so that is what this very name brought.
        The statistics don't say which extension it was, so it counts more the higher the price was."""
        if g != "word" or c.tld != "com" or not (c.sales and c.sales.keywords):
            return 0.0
        n, _, top, _ = c.sales.kw4(c.words[0], "exact")
        if n < 1 or top <= 0 or math.log(top) <= mid:
            return 0.0
        return (math.log(top) - mid) * 0.75 / (1 + math.exp((math.log(30_000) - math.log(top)) / 0.7))

    @staticmethod
    def _number(c, g: str) -> Estimate | None:
        """Numbers alone are traded between investors; their floor prices are known, sales to end users hardly are."""
        floor = investor_lists.COM_FLOORS.get("N" * len(c.sld)) if c.tld == "com" else None
        if not floor:
            return None
        price, sold = floor * RETAIL, {"N3": 60.0, "N4": 25.0}.get(g, 5.0)
        return Estimate(price, price / 1.95, price * 1.95, sold, PER_YEAR * sold, g, price)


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


@lru_cache(maxsize=1)
def model() -> Model:
    return Model(json.loads((T.DATA / "price_model.json").read_text(encoding="utf-8")))


NAMES = {"word": "One-word", "two": "Two-word", "more": "Longer", "coined": "Invented", "mixed": "Letter-and-number", "L1": "1-letter",
         "L2": "2-letter", "L3": "3-letter", "L4": "4-letter", "N3": "3-digit", "N4": "4-digit", "N5": "5-digit"}


def explain(c, e: Estimate) -> list[dict]:
    """The parts of a price in words: [{"text", "share"}], the largest first; 0.2 is 20% more, and they multiply."""
    one, n = len(c.words) == 1, len(c.sld)
    words = "the word" if one else "its words"
    text = {"score": f"Its score of {e.score:g}", "length": f"{n} characters", "prices": f"What {words} sold for", "sales": f"How often {words} sold",
            "common": "How well known the word is" if one else "How well known its words are, and whether people say them together",
            "extension": f"The .{c.tld} extension", "letters": "Which letters it has", "hyphen": "The hyphen", "place": "The place in it",
            "record": "The highest price the word ever brought", "demand": f"Such names are sold {1 / max(e.sold, .001):.1f} times less often than the average expiring one",
            "recent": "What the sales reports you added taught", "other": "Everything else"}
    return [{"text": text[f], "share": round(x, 3)} for f, x in e.parts if abs(x) >= 0.03]
