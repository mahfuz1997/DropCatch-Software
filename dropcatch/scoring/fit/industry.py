"""Which trade a name belongs to, and what shape of buyer it suits (the `ind_` parameters).

A sector counts when one of its strong words is in the name, or two of its weaker ones. Lists: data/fit_lists.json."""

from __future__ import annotations

import re
from copy import copy
from functools import lru_cache

from .. import text as T
from .lists import SECTORS, SHAPES

# everyday things that show what a shape word is about (pet + store, kitchen + repair), without being a sector
THINGS = """
pet dog cat horse truck van bike nurse storage home house kitchen garden tree pool food skin stone glass coach school
hotel plant phone computer sign camera game
""".split()
STRONG: dict[str, set[str]] = {}
WEAK: dict[str, set[str]] = {}
for _name, (_strong, _weak, _points) in SECTORS.items():
    for _w in _strong:
        STRONG.setdefault(_w, set()).add(_name)
    for _w in _weak:
        WEAK.setdefault(_w, set()).add(_name)
MARKS = {w: [(n, 0) for n in STRONG.get(w, ())] + [(n, 1) for n in WEAK.get(w, ())] for w in STRONG.keys() | WEAK.keys()}
SUBJECT = {w: set(s) for w, s in STRONG.items()}
for _w in THINGS:
    SUBJECT.setdefault(_w, set()).add("plain_" + _w)

HEALTH = set("""
dental medspa weightloss mentalhealth addiction seniorcare physio eyeear womenshealth longevity sleep medpractice
petservices
""".split())
LOCAL = set("""
cleaning landscape mechanical exterior movingstorage restoration hairbarber nailslash childcare dental autorepair
petservices funeral remodel restaurants
""".split())
TECH = set("""
cyber devtools aiinfra chips quantum robotics drones biotech digitalassets payments telecom itservices space hrpayroll
marketing creator videogames
""".split())
TECH_TLDS = {"ai", "io", "dev", "app", "xyz", "gg", "tech"}
ANYWHERE = {"problem", "small_firm_trades", "cpc_high", "lifetime_value", "licensed_trade", "free_content"}
AT_THE_END = {"franchise_shape", "supply_house", "job_board", "vertical_school", "physical_store"}


@lru_cache(None)
def _runs(n: int) -> list[tuple[int, int, frozenset]]:
    """Every run of up to three neighbours among n words: (first, one after the last, the places it covers)."""
    return [(i, j, frozenset(range(i, j))) for i in range(n) for j in range(i + 1, min(i + 4, n + 1))]


class Parts:
    """The words of a name and every run of up to three neighbours (rootcanal = root + canal)."""

    def __init__(self, sld: str, tld: str, known: list[str] | None = None):
        if known and sld.isalpha():
            words = list(known)
        elif "-" in sld:
            words = [w for p in sld.split("-") if p for w in ((T.segment(p) if p.isalpha() else None) or (p,))]
        elif sld.isalpha():
            words = list(T.segment(sld) or ())
        else:
            words = re.findall(r"\d+[a-z]{1,2}(?=$|[^a-z])|[a-z]+|\d+", sld)
        self.n, self.words, self.tld = len(words), words, tld
        self.runs: dict[str, frozenset[int]] = {}
        self.sectors: dict[str, list[int]] = {}  # name -> [strong hits, weak hits]
        for i, j, places in _runs(self.n):
            w = words[i] if j == i + 1 else "".join(words[i:j])
            if w in self.runs:
                self.runs[w] |= places
                continue
            self.runs[w] = places
            for name, k in MARKS.get(w, ()):
                self.sectors.setdefault(name, [0, 0])[k] += 1

    def under(self, tld: str) -> "Parts":
        """The same name with another extension."""
        p = copy(self)
        p.tld = tld
        return p

    def about(self, outside=frozenset()) -> set[str]:
        """What the name is about, going by words outside the given positions."""
        return {s for w, ix in self.runs.items() if w in SUBJECT and ix.isdisjoint(outside) for s in SUBJECT[w]}


def sector(name: str):
    points = SECTORS[name][2]

    def test(p: Parts) -> float:
        strong, weak = p.sectors.get(name, (0, 0))
        if strong:
            return points if points < 1 or (p.n > 1 and strong + weak > 1) else points / 2
        return points / 2 if weak > 1 and points >= 1 else points if weak > 1 else 0

    return test


def _shape(name: str, p: Parts) -> bool:
    if not p.n:
        return False
    if name == "bare_category":
        return p.n <= 2 and "".join(p.words) in STRONG
    if name == "local_on_tech_tld":
        about = p.about() if p.tld in TECH_TLDS else set()
        return bool(about & LOCAL) and not about & TECH
    if p.n > 4:
        return False
    words = SHAPES[name][0]
    hits = [ix for w, ix in p.runs.items() if w in words]
    if not hits or name in ANYWHERE:
        return bool(hits)
    if name == "clinic_shape":
        return any(p.n - 1 in ix and p.about(ix) & HEALTH for ix in hits)
    if name in AT_THE_END:
        return any(p.n - 1 in ix and p.about(ix) for ix in hits)
    edge = [ix for ix in hits if 0 in ix or p.n - 1 in ix]
    return any(p.about(ix) for ix in edge) or (name == "marketplace" and p.n == 1 and bool(edge))


def shape(name: str):
    points = SHAPES[name][1]
    return lambda p: points if _shape(name, p) else 0


F = {"ind_" + n: sector(n) for n, s in SECTORS.items() if s[2]}
F.update({"ind_x_" + n: shape(n) for n, s in SHAPES.items() if s[1]})
TRIGGERS = {"ind_" + n: set(s[0]) | set(s[1]) for n, s in SECTORS.items() if s[2]}
TRIGGERS.update(
    {"ind_x_" + n: s[0] for n, s in SHAPES.items() if s[1] and n not in ("bare_category", "local_on_tech_tld")}
)
