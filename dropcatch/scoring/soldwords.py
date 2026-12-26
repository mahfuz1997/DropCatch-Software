"""Words that keep selling: how much more often a word stands in front, or at the end, of .com names that sold to end users
than of names that expire.

data/sold_words.tsv.gz holds counts and no names: on how many of the sales (reported by Domain Name Wire since 2012) and of the
expiring names (the free daily lists of WhoisFreaks) a word stands in that place. tools/fit_sold_words.py makes it. The newest
sales of the reports you paste add to the counts (salesreport.py), so a word that begins to sell is noticed without a new version.

Checked on 489 two-word names that sold in 2025 and 2026, with the counts of the sales until 2024 only: 26% of them scored
above the best 1% of two-word names that expired, against 24% without these counts.
"""
from __future__ import annotations

import gzip
import math
from collections import Counter
from collections.abc import Iterable
from functools import lru_cache

from . import text as T
from .ready import table

TABLE = T.DATA / "sold_words.tsv.gz"
PLACES = ("first", "last", "any")
LEAST = 3        # sales with the word in this place before it counts
HOLD = 3.0       # added on both sides: with few sales the difference may be chance
FEW = 10         # the table leaves out how often a word expires below this; half of it is assumed
CHANCE = 2.0     # a word that only your reports bring in must beat its usual number by so many standard deviations
EACH, MOST = 3.0, 1.5  # points for e times as often, and how much of it counts


def count(names: Iterable[list[str]]) -> dict:
    """{"names": how many, "first": {word: names it stands in front of}, "last": ..., "any": ...} from the words of names."""
    out, n = {p: Counter() for p in PLACES}, 0
    for words in names:
        n += 1
        out["any"].update(set(words))
        if len(words) > 1:
            out["first"][words[0]] += 1
            out["last"][words[-1]] += 1
    return {"names": n, **out}


@table
def shipped() -> dict:
    """{"sales", "expiring": how many names were counted, "first": {word: (sold, expiring)}, ...}"""
    out: dict = {p: {} for p in PLACES}
    with gzip.open(TABLE, "rt", encoding="utf-8") as f:
        sales, expiring = next(f).split("\t")
        for line in f:
            place, word, sold, free = line.rstrip("\n").split("\t")
            out[place][word] = (int(sold), int(free) if free else None)
    return {"sales": int(sales), "expiring": int(expiring), **out}


class SoldWords:
    """What the counts say, those of your own reports included: place -> word -> (gain, sales with it, times as often as usual)."""

    def __init__(self, own: dict | None = None):
        known = usual().gain if own else None
        base, own = shipped(), own or {}
        self.sales = base["sales"] + own.get("names", 0)
        share = self.sales / base["expiring"]
        self.gain: dict[str, dict[str, tuple[float, int, float]]] = {}
        for p in PLACES:
            mine, table = own.get(p) or {}, base[p]
            self.gain[p] = got = {}
            for w in table.keys() | mine.keys():
                sold, free = table.get(w, (0, None))
                n = sold + mine.get(w, 0)
                often = ((FEW / 2 if free is None else free) + .5) * share  # so many if it sold as often as it expires
                if n >= LEAST and n > often + (CHANCE * often ** .5 if known and w not in known[p] else 0):
                    got[w] = (math.log((n + HOLD) / (often + HOLD)), n, n / often)
        alone = self.gain["any"]  # what a name of one word goes by: there the plural is worth no more than the singular
        for w in [w for w in alone if w.endswith("s") and not w.endswith("ss") and T.zipf(w[:-1]) >= 3]:
            if one := alone.get(w[:-1]):
                alone[w] = (min(one[0], alone[w][0]), *alone[w][1:])
            else:
                del alone[w]

    def find(self, words: list[str]) -> list[tuple[str, str, float, int, float]]:
        """(word, where it stands, gain, sales, times as often as usual) for the words of a name that count."""
        spots = [("any", words[0])] if len(words) == 1 else [("first", words[0]), ("last", words[-1])]
        return [(w, p, *g) for p, w in spots if len(w) > 1 and (g := self.gain[p].get(w))]


@lru_cache(None)
def usual() -> SoldWords:
    return SoldWords()
