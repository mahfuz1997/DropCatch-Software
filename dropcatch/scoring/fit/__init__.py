"""Company, brand and buyer-demand parameters (333, fourth catalogue: docs/domain-scoring.md, sources S42 on).

Two questions about a name: would a company choose it (pillar "fit": meaning, sound, invented names, company habits),
and do buyers bid on names like it (pillar "demand": trades, and where real bids disagree with the rest of the score)?
The parameters live in data/fit_catalogue.json: name, description, points and the calibration factor `x` that the
December 2026 tests gave each one. The rules themselves are in this package, one module per family, and load on the
first name scored: their tables take a few seconds, which starting the app shouldn't wait for."""
from __future__ import annotations

import json
from importlib import import_module
from operator import itemgetter

from ..factors import FACTORS, Factor
from ..text import DATA

CATALOGUE = json.loads((DATA / "fit_catalogue.json").read_text(encoding="utf-8"))
FAMILIES = {"phon": "sound", "brnd": "coined", "corp": "company", "mean": "meaning", "ind": "industry", "sell": "sold"}
KINDS = {"phon": "word words brandable", "mean": "word words mixed", "ind": "word words brandable mixed",
         "corp": "short word words brandable mixed", "sell": "short word words brandable mixed"}
_place = itemgetter(0)
_loaded: dict = {}  # what _family() found


def _family(name: str):
    """A family's rules (id -> function), triggers (id -> words; a rule without any runs on every name), module, and
    word -> ids of the rules it sets off."""
    if name not in _loaded:
        m = import_module("." + FAMILIES[name], __package__)
        if name == "sell":
            rules, triggers = {i: r[0] for i, r in m.RULES.items()}, {i: r[1][0] for i, r in m.RULES.items() if r[1]}
        elif name == "brnd":
            rules, triggers = {i: r[0] for i, r in m.F.items()}, {}
        else:
            rules, triggers = m.F, getattr(m, "TRIGGERS", {})
        set_off: dict = {}
        for id_, words in triggers.items():
            for w in words:
                set_off.setdefault(w, []).append(id_)
        _loaded[name] = rules, triggers, m, set_off
    return _loaded[name]


class Unseen:
    """Stands in for what is not known yet: any look at it is an error."""

    def _look(self, *_):
        raise LookupError

    __getattr__ = __len__ = __iter__ = __bool__ = __contains__ = __getitem__ = __eq__ = __ne__ = __lt__ = __le__ = __gt__ = __ge__ = \
        __add__ = __radd__ = __sub__ = __rsub__ = __or__ = __ror__ = __and__ = __rand__ = __mul__ = __hash__ = __str__ = __format__ = _look


class Several(Unseen):
    """The words of a name of which only their number is known."""

    def __init__(self, n: int):
        self.n = n

    def __len__(self):
        return self.n


def has_a_say(name: str, rule, kind: str, words: int) -> bool:
    """False when a rule answers "nothing" for this kind of name with so many words before it looks at anything else."""
    unseen, w = Unseen(), Several(words)
    if name == "sell":
        r = Unseen()
        r.__dict__.update(kind=kind, w=w)
        args = (r,)
    elif name in ("corp", "brnd", "mean"):
        args = {"corp": (kind, w, unseen), "brnd": (unseen, unseen, kind, w), "mean": (w,)}[name]
    else:
        return True
    try:
        return bool(rule(*args))
    except Exception:  # noqa: BLE001 - it looked at more than that
        return True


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
        p = c.cache.get("parts")
        if p is None or p.tld != c.tld:
            p = c.cache["parts"] = _loaded[name][2].Parts(c.sld, c.tld, c.words) if p is None else p.under(c.tld)
        return ((p,), p.runs) if p.runs else None
    return (_loaded[name][2].Name(c),), c.words


def plan(rows: list, kind: str = "", words: int = 0) -> list:
    """Sort (position, factor, weight) rows into [(family, rows to run on every name, id -> row that a word sets off)].
    kind, words: only for such names with so many words."""
    families: dict = {}
    for at, f, w in rows:
        name, row = f.id.split("_")[0], CATALOGUE[f.id]
        rules, triggers, _, _ = _family(name)
        rule = rules[f.id]
        if kind and not has_a_say(name, rule, kind, words):
            continue
        scale = row["x"] * ((row["max"] or row["min"]) if name == "sell" else 1)
        always, others = families.setdefault(name, ([], {}))
        entry = (at, f, w, rule, scale)
        if f.id in triggers:
            others[f.id] = entry
        else:
            always.append(entry)
    return [(name, *v) for name, v in families.items()]


def _to_run(name: str, always: list, others: dict, words) -> list:
    """The rows of a family to run on a name with these words."""
    found = None
    if others:
        set_off = _loaded[name][3]
        for w in words:
            for id_ in set_off.get(w, ()):
                e = others.get(id_)
                if e is not None:
                    if found is None:
                        found = {}
                    found[id_] = e
    return always if found is None else [*always, *found.values()]


def run(c, families: list) -> list:
    """The planned parameters that have something to say about a name: engine.Hit rows."""
    out = []
    for name, always, others in families:
        given = _reads(name, c)
        if given is None:
            continue
        args, words = given
        for at, f, w, rule, scale in _to_run(name, always, others, words):
            try:
                got = rule(*args)
            except Exception as e:  # a broken rule must never stop a batch
                out.append((at, f, 0.0, f"error: {e}", False))
                continue
            if got:
                out.append((at, f, round(got * scale * w, 2), f.name, False))
    out.sort(key=_place)
    return out


def plan_both(mine: list, plain: list) -> list:
    """Two plans as one, for run_both: a rule in both of them runs once."""
    out = []
    mine, plain = ({name: (always, others) for name, always, others in p} for p in (mine, plain))
    for name in [*mine, *(n for n in plain if n not in mine)]:
        (a, x), (b, y) = mine.get(name, ([], {})), plain.get(name, ([], {}))
        weights: dict = {}  # id -> [row, weight, plain weight]
        for k, rows in ((1, [*a, *x.values()]), (2, [*b, *y.values()])):
            for row in rows:
                weights.setdefault(row[1].id, [row, None, None])[k] = row[2]
        rows = {id_: (at, f, rule, scale, w, w0) for id_, ((at, f, _, rule, scale), w, w0) in weights.items()}
        out.append((name, [r for i, r in rows.items() if i not in x and i not in y], {i: r for i, r in rows.items() if i in x or i in y}))
    return out


def run_both(c, families: list) -> tuple[list, list]:
    """run() for both plans at once."""
    mine, plain = [], []
    for name, always, others in families:
        given = _reads(name, c)
        if given is None:
            continue
        args, words = given
        for at, f, rule, scale, w, w0 in _to_run(name, always, others, words):
            try:
                got = rule(*args)
                if not got:
                    continue
                got, note = got * scale, f.name
            except Exception as e:  # a broken rule must never stop a batch
                got, note = 0.0, f"error: {e}"
            if w is not None:
                mine.append((at, f, round(got * w, 2), note, False))
            if w0 is not None:
                plain.append((at, f, round(got * w0, 2), note, False))
    return mine, plain


# The rules that look at the extension: only these are asked again when the same name is scored as a .com
BY_EXTENSION = frozenset("""
brnd_ext_short_coined brnd_ext_echo ind_x_local_on_tech_tld sell_ai_coined sell_ai_doubled sell_ai_single_word sell_animal_tail
sell_app_dev_tool sell_com_long_pair sell_net_nontech sell_newgtld_multi sell_newgtld_single sell_org_cause
sell_pay_tail_com sell_single_ext sell_tv_media sell_two_full_words_com sell_xyz_multi
""".split())


def by_extension(families: list) -> list:
    """What is left of a plan of plan_both with these rules only."""
    out = [(name, [r for r in always if r[1].id in BY_EXTENSION], {i: r for i, r in others.items() if i in BY_EXTENSION})
           for name, always, others in families]
    return [x for x in out if x[1] or x[2]]


def with_tld(c, again: list, plain: list) -> list:
    """The plain rows of run_both for the same name with another extension. again: what by_extension left of its plan."""
    return [r for r in plain if r[1].id not in BY_EXTENSION] + run_both(c, again)[1]


def _span(row: dict) -> str:
    lo, hi = (f"{row[k] * row['x']:+.2f}".rstrip("0").rstrip(".") if row[k] else "0" for k in ("min", "max"))
    return f"{lo} to {hi}"


# They have no fn of their own: the engine hands them to plan() and run() together.
for _id, _row in CATALOGUE.items():
    FACTORS.append(Factor(_id, _row["group"], _row["pillar"], _row["name"],
                          _row["what"] + (" Checked on real names." if _row["tested"] else " A reasoned guess, kept small."),
                          "auto", _span(_row), _row["source"], twin=_row.get("twin", ""),
                          kinds=frozenset((_row.get("kinds") or KINDS[_id.split("_")[0]]).split())))
