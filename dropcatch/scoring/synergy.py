"""Keyword synergy: do two words make sense together, even when nobody has written the pair before?

Two questions, answered offline from data/synergy.bin.gz (built once by tools/build_synergy.py, no AI service involved):
are the words close in meaning (pet, insurance), and does the second look like the words that usually follow the first
("job search" and "doctor search" make "dentist search" plausible)? The file holds a short vector for each of 25,000
words and for the kinds of word found before and after it in real phrases.
"""
from __future__ import annotations

import gzip
from array import array
from functools import lru_cache
from operator import mul

from .text import DATA

DIM = 48
SCALE = 127 / 0.6
_UNIT = SCALE * SCALE
# average and spread of the two measures over 16,000 two-word names from real drop lists and auctions
CLOSE, BESIDE = (0.188, 0.178), (0.372, 0.336)


@lru_cache(maxsize=1)
def _table() -> dict[str, tuple]:
    """word -> (its vector, vectors of what follows it, vectors of what comes before it)"""
    raw = gzip.decompress((DATA / "synergy.bin.gz").read_bytes())
    cut = raw.index(b"\n\n")
    vec, at, out = array("b", raw[cut + 2:]), 0, {}

    def take(n: int) -> tuple:
        nonlocal at
        at += n * DIM
        return tuple(vec[i:i + DIM] for i in range(at - n * DIM, at, DIM))
    for line in raw[:cut].decode().split("\n"):
        word, after, before = line.split(" ")
        out[word] = take(1)[0], take(int(after)), take(int(before))
    return out


@lru_cache(maxsize=20_000)
def pair(a: str, b: str) -> float | None:
    """How well `a b` holds together: 0 is an average two-word name, 2 is clearly related. None: a word isn't known."""
    t = _table()
    x, y = t.get(a), t.get(b)
    if x is None or y is None:
        return None
    close = sum(map(mul, x[0], y[0])) / _UNIT
    beside = (max((sum(map(mul, v, y[0])) for v in x[1]), default=0) + max((sum(map(mul, v, x[0])) for v in y[2]), default=0)) / _UNIT
    return (close - CLOSE[0]) / CLOSE[1] + (beside - BESIDE[0]) / BESIDE[1]
