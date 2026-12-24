"""City + service names (DallasRoofing, MissionViejoRealEstate): which words of a name are the place and which the
service, with the same places and services as the City + service tab.

Without it the scoring took "mission + viejo + real + estate" for four loose words. In GoDaddy auctions that closed on
17-18 and 22-23 Dec 2026, 1,838 such names drew twice as many bids as their scores promised (84 instead of 41).
"""
from __future__ import annotations

import gzip
from dataclasses import dataclass
from functools import lru_cache

from . import lexicon as L
from . import text as T


@dataclass(frozen=True)
class Local:
    place: str
    people: int          # who live there; 0 for a county, region or island
    place_words: int     # how many words of the name make up the place
    service: str         # "carpet cleaning"
    units: int           # what a reader counts: the place, the service and each word that describes it


@lru_cache(maxsize=1)
def towns() -> dict[str, int]:
    """Towns, counties, regions and islands beyond the cities of 100,000 people, and how many people live there."""
    with gzip.open(T.DATA / "towns.tsv.gz", "rt", encoding="utf-8") as f:
        return {name: int(pop) for name, _, pop in (line.rstrip("\n").partition("\t") for line in f)}


@lru_cache(maxsize=1)
def services() -> frozenset[str]:
    """Local services in one piece, two-word ones joined: plumber, carrental, realestate."""
    from .. import geo_lists as G
    return frozenset(G.SERVICE_CATEGORY) | frozenset(G.PHRASE_CATEGORY)


def people(place: str) -> int | None:
    """How many people live in the place, or None when it isn't one (or first of all an everyday word)."""
    hit = T.cities().get(place)
    if hit is not None and place not in L.NOT_A_CITY:
        return hit[0]
    return towns().get(place)


def find(words: tuple[str, ...] | list[str]) -> Local | None:
    """The place and the service in a name that is a place followed by a service phrase."""
    n = len(words)
    for k in range(min(3, n - 1), 0, -1):  # "newport beach" before "newport"
        pop = people("".join(words[:k]))
        if pop is None or L.FUNCTION_WORDS.issuperset(words[:k]):  # "and + a" is no Anda
            continue
        rest = words[k:]
        for j in range(min(3, len(rest)), 0, -1):  # "pest control" before "control"
            if "".join(rest[-j:]) in services():
                extra = rest[:-j]
                if len(extra) <= 2 and not any(w in L.FUNCTION_WORDS for w in extra):
                    return Local("".join(words[:k]), pop, k, " ".join(rest), 2 + len(extra))
                break
    return None


@lru_cache(maxsize=20_000)
def read(s: str) -> tuple[str, ...] | None:
    """Words of a name the dictionary can't read because of its place: "escondidoheating"."""
    for i in range(len(s) - 3, 4, -1):  # the longest place first
        if people(s[:i]) is not None:
            rest = (s[i:],) if s[i:] in services() else T.segment(s[i:])
            if rest and find((s[:i], *rest)):
                return (s[:i], *rest)
    return None
