"""Keyword synergy: do two words make sense together, even when nobody has written the pair before?

Two questions, answered offline from data/synergy.bin.gz (built once by tools/build_synergy.py, no AI service involved):
are the words close in meaning (pet, insurance), and does the second look like the words that usually follow the first
("job search" and "doctor search" make "dentist search" plausible)? The file holds a short vector for each of 25,000
words and for the kinds of word found before and after it in real phrases.
"""
from __future__ import annotations

import gzip
import math
from functools import lru_cache
from operator import mul

from .ready import table
from .text import DATA

DIM = 48
SCALE = 127 / 0.6
_UNIT = SCALE * SCALE
# average and spread of the two measures over 16,000 two-word names from real drop lists and auctions
CLOSE, BESIDE = (0.188, 0.178), (0.372, 0.336)


_dot = getattr(math, "sumprod", lambda a, b: sum(map(mul, a, b)))  # sumprod came with Python 3.12


def _file() -> list[bytes]:
    """The words, one a line, and all vectors in one piece."""
    return gzip.decompress((DATA / "synergy.bin.gz").read_bytes()).split(b"\n\n", 1)


@table
def _packed() -> bytes:
    return _file()[1]


@table
def _spots() -> dict[str, tuple[int, int, int]]:
    """word -> (which vector is its own, how many after it are of what follows the word, and how many after those of
    what comes before it)"""
    at, out = 0, {}
    for line in _file()[0].decode().split("\n"):
        word, after, before = line.split(" ")
        out[word] = at, int(after), int(before)
        at += 1 + int(after) + int(before)
    return out


@lru_cache(maxsize=1)
def _numbers() -> memoryview:
    return memoryview(_packed()).cast("b")


@lru_cache(maxsize=8_000)
def _vectors(word: str) -> tuple | None:
    """(its vector, vectors of what follows it, vectors of what comes before it)"""
    spot = _spots().get(word)
    if spot is None:
        return None
    (at, after, before), numbers = spot, _numbers()
    v = [tuple(numbers[i * DIM:(i + 1) * DIM]) for i in range(at, at + 1 + after + before)]
    return v[0], v[1:1 + after], v[1 + after:]


@lru_cache(maxsize=20_000)
def pair(a: str, b: str) -> float | None:
    """How well `a b` holds together: 0 is an average two-word name, 2 is clearly related. None: a word isn't known."""
    x, y = _vectors(a), _vectors(b)
    if x is None or y is None:
        return None
    close = _dot(x[0], y[0]) / _UNIT
    beside = (max([_dot(v, y[0]) for v in x[1]], default=0) + max([_dot(v, x[0]) for v in y[2]], default=0)) / _UNIT
    return (close - CLOSE[0]) / CLOSE[1] + (beside - BESIDE[0]) / BESIDE[1]
