"""Company, brand and buyer-demand parameters (333, fourth catalogue: docs/domain-scoring.md, sources S42 on).

Two questions about a name: would a company choose it (pillar "fit": meaning, sound, invented names, company habits),
and do buyers bid on names like it (pillar "demand": trades, and where real bids disagree with the rest of the score)?
The parameters live in data/fit_catalogue.json: name, description, points and the calibration factor `x` that the
December 2026 tests gave each one. The rules themselves are in this package, one module per family, and load on the
first name scored: their tables take a few seconds, which starting the app shouldn't wait for."""
from __future__ import annotations

import json
from importlib import import_module

from ..factors import FACTORS, Factor
from ..text import DATA

CATALOGUE = json.loads((DATA / "fit_catalogue.json").read_text(encoding="utf-8"))
FAMILIES = {"phon": "sound", "brnd": "coined", "corp": "company", "mean": "meaning", "ind": "industry", "sell": "sold"}
KINDS = {"phon": "word words brandable", "mean": "word words mixed", "ind": "word words brandable mixed",
         "corp": "short word words brandable mixed", "sell": "short word words brandable mixed"}
_loaded: dict = {}  # family -> (rules, the words that can set each one off)


def _family(name: str):
    """A family's rules (id -> function) and triggers (id -> words; a rule without any runs on every name)."""
    if name not in _loaded:
        m = import_module("." + FAMILIES[name], __package__)
        if name == "sell":
            rules, triggers = {i: r[0] for i, r in m.RULES.items()}, {i: r[1][0] for i, r in m.RULES.items() if r[1]}
        elif name == "brnd":
            rules, triggers = {i: r[0] for i, r in m.F.items()}, {}
        else:
            rules, triggers = m.F, getattr(m, "TRIGGERS", {})
        _loaded[name] = rules, triggers, m
    return _loaded[name]


def _reads(name: str, c):
    """What a family's rules are called with, and the words that may set them off. None: nothing to say here."""
    if name == "phon":
        return (_loaded[name][2].Spoken(c),), ()
    if name == "brnd":  # its word rules are about pairs
        return None if c.kind == "words" and len(c.words) != 2 else ((c.sld, c.tld, c.kind, c.words), ())
    if name == "corp":
        return (c.kind, c.words, c.sld), ()
    if name == "mean":
        return ((c.words,), c.words) if c.words else None
    if name == "ind":
        p = _loaded[name][2].Parts(c.sld, c.tld, c.words)
        return ((p,), p.runs) if p.runs else None
    return (_loaded[name][2].Name(c),), c.words


def plan(rows: list) -> list:
    """Sort (position, factor, weight) rows into [(family, rows to run on every name, word -> rows it sets off)]."""
    families: dict = {}
    for at, f, w in rows:
        name, row = f.id.split("_")[0], CATALOGUE[f.id]
        rules, triggers, _ = _family(name)
        scale = row["x"] * ((row["max"] or row["min"]) if name == "sell" else 1)
        always, by_word = families.setdefault(name, ([], {}))
        entry = (at, f, w, rules[f.id], scale)
        if f.id in triggers:
            for word in triggers[f.id]:
                by_word.setdefault(word, []).append(entry)
        else:
            always.append(entry)
    return [(name, *v) for name, v in families.items()]


def run(c, families: list) -> list:
    """The planned parameters that have something to say about a name: [(factor, points, note)]."""
    out = []
    for name, always, by_word in families:
        given = _reads(name, c)
        if given is None:
            continue
        args, words = given
        found = {e[0]: e for w in words for e in by_word.get(w, ())}
        for group in (always, found.values()):
            for at, f, w, rule, scale in group:
                try:
                    got = rule(*args)
                except Exception as e:  # a broken rule must never stop a batch
                    out.append((at, f, 0.0, f"error: {e}"))
                    continue
                if got:
                    out.append((at, f, round(got * scale * w, 2), f.name))
    out.sort(key=lambda r: r[0])
    return [r[1:] for r in out]


def _span(row: dict) -> str:
    lo, hi = (f"{row[k] * row['x']:+.2f}".rstrip("0").rstrip(".") if row[k] else "0" for k in ("min", "max"))
    return f"{lo} to {hi}"


# They have no fn of their own: the engine hands them to plan() and run() together.
for _id, _row in CATALOGUE.items():
    FACTORS.append(Factor(_id, _row["group"], _row["pillar"], _row["name"],
                          _row["what"] + (" Checked on real names." if _row["tested"] else " A reasoned guess, kept small."),
                          "auto", _span(_row), _row["source"], twin=_row.get("twin", ""),
                          kinds=frozenset((_row.get("kinds") or KINDS[_id.split("_")[0]]).split())))
