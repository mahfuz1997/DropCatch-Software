"""Invented names and two-word brands: letters, joins, endings, blends and roots (the `brnd_` parameters)."""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from functools import lru_cache

from .. import lexdata as X
from .. import text as T
from ..ready import table

EN = T.english()
Z = T.zipf
FOR = {l: X.foreign(l) for l in ("fr", "it", "pt")}
ES = T.spanish()
V = set("aeiou")


def isv(s, i):
    return s[i] in V or (s[i] == "y" and i > 0 and (s[i - 1] not in V) and (not (i + 1 < len(s) and s[i + 1] in V)))


@lru_cache(4096)
def cv(s):
    return "".join(("V" if isv(s, i) else "C" for i in range(len(s))))


def syl(s):
    return T.syllables(s)


@table
def common():
    return frozenset(w for w, z in EN.items() if z >= 3.8 and len(w) >= 4)


@table
def consonants():
    """How many words start with these consonants, how many end with them, and in how many a pair stands between vowels."""
    on, co, med = Counter(), Counter(), Counter()
    for w, z in EN.items():
        if z < 3.0 or len(w) < 3:
            continue
        p = cv(w)
        if "V" not in p or "C" not in p:
            continue
        i = p.index("V")
        on[w[:i]] += 1
        j = p.rindex("V")
        co[w[j + 1 :]] += 1
        for m in re.finditer("(?<=V)CC(?=V)", p):
            med[w[m.start() : m.end()]] += 1
    return dict(on), dict(co), dict(med)


COM = common()
on, co, med = map(Counter, consonants())


def onset(s):
    p = cv(s)
    return s[: p.index("V")] if "V" in p else s


def coda(s):
    p = cv(s)
    return s[p.rindex("V") + 1 :] if "V" in p else s


@lru_cache(4096)
def root(s):
    best = None
    for n in range(len(s) - 1, 3, -1):
        for i in range(0, len(s) - n + 1):
            w = s[i : i + n]
            if w in COM:
                if best is None or Z(w) > Z(best[0]):
                    best = (w, i)
        if best:
            return best
    return None


def tab(side):
    mass = defaultdict(float)
    top, power = {}, {}
    for w, z in EN.items():
        if z < 3.3 or len(w) < 4:
            continue
        f = power.get(z) or power.setdefault(z, 10**z)
        for n in range(3, min(len(w), 9) + 1):
            k = w[:n] if side == "p" else w[-n:]
            mass[k] += f
            if k not in top or f > top[k][1]:
                top[k] = (w, f)
    return {k: (top[k][0], top[k][1] / mass[k]) for k in mass if Z(top[k][0]) >= 3.8}


PRE = table(lambda: tab("p"), "fit.coined.starts")()
SUF = table(lambda: tab("s"), "fit.coined.ends")()
GRAM = set("""
ing ness tion sion ment able ible ally ings ious ous ful less est ers ity ive ism ist ies ter ted tes ate ent
ant nce ion ics ure ine ist ial eral ical
""".split())


@lru_cache(4096)
def blend(s):
    """(w1,w2,overlap,p,q,dom) or None. Front piece = longest start that begins a common word, back = longest end that ends one."""
    if len(s) < 6:
        return None
    p = max((n for n in range(3, len(s) - 1) if s[:n] in PRE), default=0)
    q = max((n for n in range(3, len(s) - 1) if s[-n:] in SUF), default=0)
    if not p or not q or p + q < len(s):
        return None
    best = None
    for a in range(3, p + 1):
        for b in (len(s) - a,):
            if b < 3 or b > q or s[-b:] in GRAM:
                continue
            w1, d1 = PRE[s[:a]]
            w2, d2 = SUF[s[-b:]]
            if w1 == w2:
                continue
            d = min(d1, d2)
            if best is None or d > best[-1]:
                best = (w1, w2, p + q - len(s), a, b, d)
    return best


def sub(s, words=T.common_neighbours):
    """classify the single edit to the commonest neighbour: (word,type,pos)"""
    h = words(s)
    if not h:
        return None
    w = max(h, key=Z)
    if len(w) == len(s):
        d = [i for i in range(len(s)) if s[i] != w[i]]
        return (w, "swap", d[0]) if len(d) == 2 else (w, "sub", d[0])
    if len(w) > len(s):
        i = 0
        while i < len(s) and s[i] == w[i]:
            i += 1
        return (w, "del", i)
    i = 0
    while i < len(w) and s[i] == w[i]:
        i += 1
    return (w, "ins", i)


F = {}


def f(id, app="coined", **kw):

    def d(fn):
        F[id] = (fn, app)
        return fn

    return d


@f("brnd_letters_per_syllable")
def _(s, t, k, w):
    r = len(s) / syl(s)
    return 0.5 if r <= 2.5 else -1 if r >= 4.5 else None


S4 = {"CVCV": 3, "VCVC": 1, "VCCV": 1, "CVVC": 1, "CVCC": 0, "CCVC": 0}
S5 = {
    "CVCVV": 2,
    "VCVCV": 2,
    "CVCCV": 2,
    "CVVCV": 1.5,
    "CVCVC": 1.5,
    "VCVVC": 1,
    "CCVCV": 1,
    "VCCVV": 1,
    "CVCCC": -1,
    "CCCVC": -2,
    "VCCCC": -2,
    "CCCCV": -3,
    "CCCCC": -3,
    "VVCCC": -2,
    "VCCCV": -1,
}
S6 = {
    "CVCVCV": 2,
    "VCCVCV": 1.5,
    "CVVCVV": 1,
    "VCVCVV": 1,
    "CVCCVV": 1,
    "VCVCCV": 1,
    "CVVCCV": 1,
    "CCVCCV": 1,
    "CVCVVC": 1,
    "CVCCVC": 1,
    "CCVCCC": -1,
    "VCCCVC": -0.5,
    "CVVCCC": -1,
    "CCCVCV": -1,
    "CVCCCC": -1.5,
    "CCCVVC": -1,
    "CCCVCC": -2,
    "VCVCCC": -1.5,
    "CCCCVC": -3,
    "CCCCCV": -3,
    "CCCCCC": -3,
    "VCCCCC": -3,
}
S7 = {
    "VCCVCVV": 2,
    "VCCVCVC": 2,
    "CCVVCVC": 1,
    "VCVCVCV": 1,
    "VCVCCVC": 1,
    "CVCCVCV": 1,
    "CVCVCCV": 1,
    "CVCVCVV": 1,
    "CCVCVCV": 1,
    "CCVCCVC": 0.5,
    "CVCCVVC": 0.5,
    "CCVCVCC": -1,
    "VCCVCCC": -1,
    "CCCVCVC": -1,
    "CCVCCCC": -1.5,
    "CVCVCCC": -1,
    "CCCVCCC": -1.5,
    "CCCVCCV": -1,
    "CVCCCCC": -2,
    "CCCCVCC": -2,
    "CCCCVCV": -2,
    "CCCCCCC": -3,
    "CCCCCVC": -3,
}
S8 = {
    "VCCVCCVC": 1.5,
    "VCCVCVCV": 1.5,
    "CVCVCVCV": 1,
    "CCVCCVCV": 1,
    "CVCVCVVC": 1,
    "CCVCVCVC": 1,
    "VCCVCVCC": 0.5,
    "CVCCVCVC": 0.5,
    "CVCVCCVC": 0.5,
    "CCCVCCVC": -1,
    "CCCVCVCV": -1,
    "CVCVCCCC": -1.5,
    "CCVCCCCC": -1.5,
    "CCCCVCVC": -2,
    "CCCCVCCC": -2,
}
for n, S in ((4, S4), (5, S5), (6, S6), (7, S7), (8, S8)):

    def g(s, t, k, w, n=n, S=S):
        return S.get(cv(s)) or None if len(s) == n else None

    F["brnd_shape_%d" % n] = (g, "coined")


@f("brnd_open_syllables")
def _(s, t, k, w):
    return 1 if re.fullmatch("V?(CV){2,4}", cv(s)) and len(s) >= 5 else None


@f("brnd_opening_cluster")
def _(s, t, k, w):
    o = onset(s)
    if s[:2] == "qu" and cv(s)[2:3] == "V":
        return 1
    if len(o) < 2:
        return None
    if o in ("pl", "pr", "sp", "st", "tr", "cl", "fl", "sc", "ph", "gl", "cr", "gr", "sk"):
        return 1
    return -2 if on[o] < 3 else None


@f("brnd_closing_cluster")
def _(s, t, k, w):
    c = coda(s)
    if len(c) < 2:
        return None
    return (
        1
        if c in ("nt", "ct", "nd", "st", "lt", "rk", "rt", "ck", "sh", "ch", "ll", "ss", "x", "ft", "rn")
        and co[c] >= 3
        and (c in ("nt", "ct"))
        else -2 if co[c] < 3 else None
    )


@f("brnd_join_unseen")
def _(s, t, k, w):
    p = cv(s)
    m = [s[x.start() : x.end()] for x in re.finditer("(?<=V)CC(?=V)", p)]
    if not m:
        return None
    lo = min((med[x] for x in m))
    return -1 if lo <= 2 else 0.5 if lo >= 60 else None


@f("brnd_three_consonants")
def _(s, t, k, w):
    m = re.search("(?<=V)CCC(?=V)", cv(s))
    if not m:
        return None
    c = s[m.start() : m.end()]
    return None if any((on[c[i:]] >= 5 and co[c[:i]] >= 5 for i in (1, 2))) else -1


@f("brnd_vowel_pair_odd")
def _(s, t, k, w):
    return -1 if re.search("uo|iu|ao|ae|uu|ii|aa|yi|iy|uy|ue(?!$)|eu|oe", s) else None


@f("brnd_vowel_run")
def _(s, t, k, w):
    return -1.5 if "VVV" in cv(s) else None


@f("brnd_vowel_opening")
def _(s, t, k, w):
    return 1 if re.match("VCV|VCCV", cv(s)) and len(s) <= 8 and (s[0] in "aeiov") else None


L1 = {**dict.fromkeys("cvep", 1), **dict.fromkeys("jh", -1)}


@f("brnd_first_letter")
def _(s, t, k, w):
    return L1.get(s[0])


LL = {**dict.fromkeys("yeo", 1), "x": 1, "r": 0.5, **dict.fromkeys("fjwbvg", -1.5), **dict.fromkeys("hpzk", -1)}


@f("brnd_last_letter")
def _(s, t, k, w):
    return LL.get(s[-1])


A2 = {
    **dict.fromkeys("en ap co sy pl re tr fl cl op vi sp ph pr ce ed".split(), 1.5),
    **dict.fromkeys("ad im in ac ci mo ne st me ve qu sc te si vo nu bi".split(), 1),
    **dict.fromkeys(
        """
dr je ja th hi us ic ps bs gs ds mm tt cc bb cm sb mr aa ia sd ml gh dj dm cb db ms ct bt fy mt ry ny mc ah qa
sr as am er il ol
""".split(),
        -1,
    ),
}


@f("brnd_opening_pair")
def _(s, t, k, w):
    return A2.get(s[:2])


Z2 = {
    **dict.fromkeys("ix io fy ly ic le um ze iq nt is er".split(), 1.5),
    **dict.fromkeys("ty gy ce se ta us te go do on oo ox ve ry to lo eo".split(), 1),
    **dict.fromkeys(
        """
ts es as ps ms ds ls gs hs sa si wa ha aa ai ae au uk yu nc lp rp mm pp tt nn lc cc dc tc cm cr bd sd td gt pg
xa xs aw ew ws sc uz az yz ur oi ah ub eb af ef
""".split(),
        -1,
    ),
}


@f("brnd_closing_pair")
def _(s, t, k, w):
    return Z2.get(s[-2:])


@f("brnd_both_ends_brand")
def _(s, t, k, w):
    a, b = (A2.get(s[:2], 0), Z2.get(s[-2:], 0))
    return 1 if a > 0 and b > 0 else -1.5 if a < 0 and b < 0 else None


def end(id, ends, pt, minstem=2, no=()):
    F[id] = (
        lambda s, t, k, w: (
            pt
            if len(s) >= 5
            and s.endswith(ends)
            and (not s.endswith(no or ("§",)))
            and (len(s) - min((len(e) for e in ends if s.endswith(e))) >= minstem)
            else None
        ),
        "coined",
    )


end("brnd_end_ium_ion", ("ium", "eum", "ion", "eon"), 1.5)
end("brnd_end_ix_ox", ("ix", "ox", "yx"), 1.5)
end("brnd_end_ic", ("ic", "iq", "ics"), 1.5)
end("brnd_end_io_eo", ("io", "eo"), 1.5)
end("brnd_end_ent_ant", ("ent", "ant", "ience", "ance", "ence"), 1.5)
end("brnd_end_ity", ("ity", "ety"), 1.5)
end("brnd_end_plural_z", ("z",), -1)
end("brnd_end_double_vowel", ("aa", "ii", "uu", "oa", "ae", "ao"), -1.5)


@f("brnd_end_ify_on_word")
def _(s, t, k, w):
    if not s.endswith(("ify", "efy")) or len(s) < 6:
        return None
    st = s[:-3]
    return 1.5 if max(Z(st), Z(st + "e"), Z(st + "y")) >= 3.3 else None


@f("brnd_end_scene_word")
def _(s, t, k, w):
    for e in (
        "verse",
        "sphere",
        "scape",
        "wave",
        "forge",
        "craft",
        "stack",
        "flow",
        "base",
        "kit",
        "box",
        "ware",
        "works",
        "mind",
        "loop",
        "grid",
        "nest",
        "path",
        "bridge",
        "point",
        "spark",
        "mint",
        "leaf",
    ):
        if s.endswith(e) and 2 <= len(s) - len(e) <= 4:
            return 1


@f("brnd_start_verb_prefix")
def _(s, t, k, w):
    for p in ("re", "en", "un", "em", "im", "in", "co", "con", "pro", "trans", "inter", "over"):
        if s.startswith(p) and len(s) - len(p) >= 3 and (max(Z(s[len(p) :]), 0) >= 3.8):
            return 1


ROOTS = (
    "nova",
    "neo",
    "omni",
    "lumi",
    "lumen",
    "lux",
    "vita",
    "viva",
    "vera",
    "veri",
    "opti",
    "quant",
    "astra",
    "aero",
    "terra",
    "sol",
    "syn",
    "cogni",
    "cardio",
    "neuro",
    "bio",
    "medi",
    "cura",
    "sana",
    "geno",
    "cyto",
    "nano",
    "poly",
    "proto",
    "axi",
    "alti",
    "inno",
    "inte",
    "nex",
    "nexa",
    "zeta",
    "aura",
    "stella",
    "luna",
    "nimb",
    "cap",
    "cor",
    "fid",
    "ver",
    "digi",
    "evo",
    "evi",
    "nu",
    "virt",
    "vis",
    "voc",
    "san",
    "kine",
    "chrono",
    "eco",
    "hydro",
    "helio",
)
RT = tuple((r for r in ROOTS if len(r) >= 4))


@f("brnd_start_classic_root")
def _(s, t, k, w):
    r = next((r for r in RT if s.startswith(r)), None)
    return (
        1
        if r and 2 <= len(s) - len(r) <= 5 and (s[len(r) :] not in EN) or (r and 2 <= len(s) - len(r) <= 4)
        else None
    )


@f("brnd_end_classic_root")
def _(s, t, k, w):
    return (
        1
        if len(s) >= 6
        and s.endswith(
            (
                "gen",
                "nova",
                "tera",
                "terra",
                "vera",
                "vita",
                "lux",
                "genix",
                "genics",
                "lytics",
                "metrics",
                "metrix",
                "nomics",
                "sphere",
                "scope",
                "logix",
                "bionics",
                "dyne",
                "cura",
                "med",
                "bio",
            )
        )
        else None
    )


# log-probability of each letter pair (with start ^ and end $) in the coined first words of US-listed company names
PAIRS = json.loads((T.DATA / "letter_pairs.json").read_text(encoding="utf-8"))
NEXT = {c: i for i, c in enumerate("abcdefghijklmnopqrstuvwxyz$")}


def B2(s):
    s = s.replace("-", "")
    return [PAIRS[a][NEXT[b]] for a, b in zip("^" + s, s + "$")]


@table
def letter_triples():
    """How usual each letter is after the two before it, in common English words."""
    seen, before = Counter(), Counter()
    for w, z in EN.items():
        if z >= 3.5 and 4 <= len(w) <= 12:
            p = f"^^{w}$"
            for i in range(2, len(p)):
                seen[p[i - 2 : i + 1]] += 1
                before[p[i - 2 : i]] += 1
    return {t: math.log((n + 0.3) / (before[t[:2]] + 8.1)) for t, n in seen.items()}, dict(before)


TRIPLES, BEFORE = letter_triples()


def E3(s):
    p = f"^^{s.replace('-', '')}$"
    return [TRIPLES.get(p[i - 2 : i + 1]) or math.log(0.3 / (BEFORE.get(p[i - 2 : i], 0) + 8.1)) for i in range(2, len(p))]


def mean(x):
    return sum(x) / len(x)


@f("brnd_listed_company_pairs")
def _(s, t, k, w):
    m = mean(B2(s))
    return 1.5 if m >= -2.45 else -1.5 if m <= -3.25 else None


@f("brnd_weakest_pair")
def _(s, t, k, w):
    m = min(B2(s))
    return -1.5 if m <= -4.9 else 1 if m >= -3.35 else None


@f("brnd_fresh_not_odd")
def _(s, t, k, w):
    if not 5 <= len(s) <= 8:
        return None
    e = mean(E3(s))
    b = mean(B2(s))
    return 1 if -3.0 <= e <= -2.3 and b >= -2.7 and (not T.common_neighbours(s)) else None


@f("brnd_word_front_short_tail")
def _(s, t, k, w):
    r = root(s)
    return (
        1
        if r
        and r[1] == 0
        and (1 <= len(s) - len(r[0]) <= 3)
        and (
            s[len(r[0]) :]
            in (
                "ify",
                "ly",
                "r",
                "er",
                "y",
                "a",
                "o",
                "io",
                "eo",
                "i",
                "ia",
                "ium",
                "ix",
                "able",
                "ist",
                "en",
                "ade",
                "ella",
                "ery",
                "ity",
                "ary",
                "ory",
                "us",
                "um",
                "is",
                "on",
                "ize",
                "al",
                "ic",
                "ive",
                "ant",
                "ent",
                "le",
                "el",
                "ie",
                "era",
                "ora",
                "ana",
                "ara",
                "ino",
                "ito",
                "oo",
                "ee",
                "ex",
                "ox",
            )
        )
        else None
    )


@f("brnd_word_back_open_head")
def _(s, t, k, w):
    r = root(s)
    if not r or r[1] == 0 or r[1] + len(r[0]) != len(s):
        return None
    h = s[: r[1]]
    return (
        0.5
        if re.fullmatch("C?V|CVC|VC", cv(h)) and len(r[0]) >= 4 and (len(s) <= 9)
        else -1.5 if "V" not in cv(h) and (not len(h) == 1) else None
    )


@f("brnd_word_buried")
def _(s, t, k, w):
    r = root(s)
    return -1 if r and r[1] >= 2 and (len(s) - r[1] - len(r[0]) >= 2) and (len(r[0]) >= 4) else None


BIZ = set("""
health care data cloud code pay cash fund bank bio med tech soft net link media mobile video music game play
shop store trade food energy solar power light water home travel learn school work task team plan track talk
chat mail send ship cargo auto drive secure safe trust lock smart quick fast clear cure life heart gene lab
sense signal wave spark logic logis meter scan view vision sight sound voice snap photo print design craft build
grid stack space
""".split())


@f("brnd_root_business")
def _(s, t, k, w):
    r = root(s)
    return 1 if r and r[0] in BIZ and (r[1] == 0 or r[1] + len(r[0]) == len(s)) else None


@f("brnd_clipped_root_clear")
def _(s, t, k, w):
    if len(s) < 5:
        return None
    for n in (6, 5, 4):
        if len(s) > n and s[:n] in PRE:
            a, d = PRE[s[:n]]
            if d >= 0.5 and Z(a) >= 4 and (1 <= len(s) - n <= 4) and (len(a) > n) and ("V" in cv(s)[n:]):
                return 1
    return None


def fz(x):
    return max(ES.get(x, 0), *(FOR[l].get(x, 0) for l in FOR))


@f("brnd_romance_word")
def _(s, t, k, w):
    return 1.5 if len(s) >= 4 and fz(s) >= 3.3 and (len(s) <= 9) else None


@f("brnd_romance_near")
def _(s, t, k, w):
    if len(s) < 5 or fz(s) >= 3.3 or len(s) > 9:
        return None
    for v in "aoei":
        for b in (s[:-1] + v, s + v):
            if b != s and fz(b) >= 3.8:
                return 0.5


@f("brnd_long_no_root")
def _(s, t, k, w):
    return -1.5 if len(s) >= 8 and (not root(s)) and (not blend(s)) and (fz(s) < 3) else None


@f("brnd_blend_overlap")
def _(s, t, k, w):
    b = blend(s)
    return 1.5 if b and b[2] >= 2 and (b[5] >= 0.25) else None


@f("brnd_blend_balanced")
def _(s, t, k, w):
    b = blend(s)
    return 0.5 if b and b[5] >= 0.25 and (0.4 <= b[3] / len(s) <= 0.6) else None


@f("brnd_blend_whole_front")
def _(s, t, k, w):
    b = blend(s)
    return 1 if b and b[5] >= 0.25 and (Z(s[: b[3]]) >= 4) and (b[3] >= 4) else None


@f("brnd_word_plus_open_vowel")
def _(s, t, k, w):
    if len(s) < 5:
        return None
    return 1 if s[-1] in "aoiy" and max(Z(s[:-1]), Z(s[:-1] + "e")) >= 3.6 and (s[-2] not in V) else None


@f("brnd_silent_gh")
def _(s, t, k, w):
    return -1.5 if re.search("gh|dh|bh|kh|jh|zh|rh", s) else None


def d2(s):
    out = {s}
    one = T._deletes(s)
    out |= one
    for x in one:
        out |= T._deletes(x)
    return out


@table
def two_away():
    """What is left of a common word without one or two of its letters -> the words"""
    out = defaultdict(list)
    for x, z in EN.items():
        if z >= 4.0 and 4 <= len(x) <= 9 and x.isalpha() and Z(x) >= 4.3:
            for k in d2(x):
                if len(k) >= 3:
                    out[k].append(x)
    return dict(out)


IDX = two_away()


def osa(a, b):
    p = list(range(len(b) + 1))
    for i, c in enumerate(a, 1):
        q = [i]
        for j, e in enumerate(b, 1):
            q.append(min(p[j] + 1, q[-1] + 1, p[j - 1] + (c != e)))
        p = q
    return p[-1]


@lru_cache(4096)
def near2(s):
    c = set()
    for x in d2(s):
        c.update(IDX.get(x, ()))
    return sum((osa(s, x) <= 2 for x in c))


@f("brnd_lone_island")
def _(s, t, k, w):
    return 0.5 if len(s) in (6, 7) and near2(s) == 0 and (T.pronounceability(s) >= 0.7) else None


@f("brnd_vowel_variety")
def _(s, t, k, w):
    v = [c for c in s if c in V]
    return 0.5 if len(v) == 3 and len(set(v)) == 3 and (len(s) <= 8) else None


@f("brnd_one_hook_letter")
def _(s, t, k, w):
    n = sum((c in "zxvq" for c in s))
    return 0.5 if n == 1 and len(s) <= 8 and (T.pronounceability(s) >= 0.6) else -1 if n >= 3 else None


@f("brnd_liquid_sound")
def _(s, t, k, w):
    r = sum((c in "lmnr" for c in s if c not in V)) / max(1, sum((c not in V for c in s)))
    return 0.5 if r >= 0.75 and 5 <= len(s) <= 8 and ("CCC" not in cv(s)) else None


@f("brnd_double_rare")
def _(s, t, k, w):
    return -1 if re.search("jj|hh|kk|vv|ww|xx|yy|qq|uu|aa|ii", s) else None


@f("brnd_double_two_sets")
def _(s, t, k, w):
    return -1 if len(re.findall("(.)\\1", s)) >= 2 else None


@f("brnd_double_ending")
def _(s, t, k, w):
    return -1 if re.search("([^aeiou])\\1$", s) and (not s.endswith(("ll", "ss"))) else None


@f("brnd_double_opening")
def _(s, t, k, w):
    return -1.5 if s[0] == s[1] else None


@f("brnd_vis_flat_word")
def _(s, t, k, w):
    return 0.5 if len(s) >= 5 and all((c in "aceimnorsuvwxz" for c in s)) else None


WD = dict(i=0.45, l=0.45, j=0.5, t=0.6, f=0.6, r=0.7, m=1.5, w=1.35)


@f("brnd_vis_compact")
def _(s, t, k, w):
    x = sum((WD.get(c, 1) for c in s))
    return 0.5 if x <= 5.2 and len(s) >= 6 else -0.5 if x >= 8.5 and len(s) <= 9 else None


@f("brnd_vis_wide_letters")
def _(s, t, k, w):
    return -0.5 if sum((c in "mw" for c in s)) >= 2 and len(s) <= 8 else None


def two(w):
    return len(w) == 2


@f("brnd_pair_two_beats", "words")
def _(s, t, k, w):
    return (1 if all((syl(x) == 1 and len(x) >= 3 for x in w)) else None) if two(w) else None


@f("brnd_pair_plural_end", "words")
def _(s, t, k, w):
    return (
        (
            -1
            if w[1].endswith("s")
            and (not w[1].endswith(("ss", "us", "is")))
            and (Z(w[1][:-1]) >= 3.5)
            and (w[1] not in ("labs", "works", "news", "systems", "robotics"))
            else None
        )
        if two(w)
        else None
    )


@f("brnd_pair_scene_end", "words")
def _(s, t, k, w):
    return (1 if w[1] in set("""
box stack flow base wave forge craft loop grid nest path bridge point spark mint leaf kit works mind side sense
layer deck desk bird fox bear ship port gate field yard house
""".split()) and Z(w[0]) >= 3.5 else None) if two(w) else None


@f("brnd_pair_number_word", "words")
def _(s, t, k, w):
    return (
        (
            0.5
            if any(
                (
                    x
                    in (
                        "one",
                        "two",
                        "three",
                        "four",
                        "five",
                        "six",
                        "seven",
                        "eight",
                        "nine",
                        "ten",
                        "hundred",
                        "thousand",
                        "million",
                        "first",
                        "second",
                        "third",
                        "double",
                        "triple",
                        "zero",
                    )
                    for x in w
                )
            )
            else None
        )
        if two(w)
        else None
    )


@f("brnd_pair_rare_word", "words")
def _(s, t, k, w):
    return (-0.5 if min(map(Z, w)) < 3.2 else 0.5 if min(map(Z, w)) >= 4.6 else None) if two(w) else None


@f("brnd_short_syllable_brief")
def _(s, t, k, w):
    return 1.5 if syl(s) == 2 and 5 <= len(s) <= 7 and ("CCC" not in cv(s)) else None


@f("brnd_blend_recoverable")
def _(s, t, k, w):
    b = blend(s)
    return 1.5 if b and b[5] >= 0.6 else None


@f("brnd_blend_word_length")
def _(s, t, k, w):
    b = blend(s)
    return 0.5 if b and b[5] >= 0.25 and (syl(s) == max(syl(b[0]), syl(b[1]))) else None


@f("brnd_changed_last")
def _(s, t, k, w):
    if len(s) < 5:
        return None
    x = sub(s)
    return 1 if x and x[1] == "sub" and (x[2] == len(s) - 1) and (s[-1] in "aoiyx") else None


@f("brnd_changed_first")
def _(s, t, k, w):
    if len(s) < 5:
        return None
    x = sub(s)
    return 1 if x and x[1] == "sub" and (x[2] == 0) and (s[0] not in V) else None


@f("brnd_ext_short_coined")
def _(s, t, k, w):
    return 1 if t in ("ai", "io", "co", "app") and len(s) <= 6 and (T.pronounceability(s) >= 0.7) else None


@f("brnd_ext_echo")
def _(s, t, k, w):
    return -1 if len(t) >= 2 and t != "com" and (len(s) >= 4) and s.endswith(t) else None


@f("brnd_first_syllable_open")
def _(s, t, k, w):
    return 0.5 if re.match("CVC[V]", cv(s)) and len(s) <= 8 else None


@f("brnd_pair_total_length", "words")
def _(s, t, k, w):
    return (1 if len(s) <= 9 else -1 if len(s) >= 14 else None) if two(w) else None


@f("brnd_pair_short_front", "words")
def _(s, t, k, w):
    return (0.5 if len(w[0]) <= len(w[1]) and len(w[0]) >= 3 and (len(w[0]) <= 5) else None) if two(w) else None


@f("brnd_len_coined")
def _(s, t, k, w):
    n = len(s)
    return 1 if n == 7 else None if n <= 8 else -1 if n == 9 else -2 if n <= 11 else -3


@f("brnd_end_ly_on_word")
def _(s, t, k, w):
    st = s[:-2]
    return (
        1
        if s.endswith("ly") and len(st) >= 3 and (max(Z(st), Z(st + "e"), Z(st + "le")) >= 3.5) and (s not in EN)
        else None
    )
