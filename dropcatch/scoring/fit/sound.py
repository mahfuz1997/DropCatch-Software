"""How a name sounds: said aloud, heard and spelled back (the `phon_` parameters).

Phones come from the bundled CMU dictionary; names that aren't in it are read with English spelling rules."""

from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache

from .. import lexdata as X
from .. import lexicon as L
from .. import text as T
from ..factors import doubles, shape
from ..ready import table

CMU = X.cmu()
PHONES = "AA AE AH AO AW AY B CH D DH EH ER EY F G HH IH IY JH K L M N NG OW OY P R S SH T TH UH UW V W Y Z ZH".split()
V = {"AA", "AE", "AH", "AO", "AW", "AY", "EH", "ER", "EY", "IH", "IY", "OW", "OY", "UH", "UW"}
FRONT = {"IY", "IH", "EY", "EH", "AE"}
PLOS = {"P", "B", "T", "D", "K", "G"}
VOB = {"B", "D", "G", "V", "Z", "ZH", "JH", "DH"}
RULES = [
    (a, b.split())
    for a, b in [
        ("tion", "SH AH N"),
        ("sion", "ZH AH N"),
        ("eigh", "EY"),
        ("tch", "CH"),
        ("igh", "AY"),
        ("ough", "OW"),
        ("augh", "AO"),
        ("sch", "S K"),
        ("dge", "JH"),
        ("ck", "K"),
        ("ch", "CH"),
        ("sh", "SH"),
        ("th", "TH"),
        ("ph", "F"),
        ("wh", "W"),
        ("qu", "K W"),
        ("gh", "G"),
        ("ee", "IY"),
        ("ea", "IY"),
        ("oo", "UW"),
        ("oi", "OY"),
        ("oy", "OY"),
        ("ai", "EY"),
        ("ay", "EY"),
        ("au", "AO"),
        ("aw", "AO"),
        ("ew", "UW"),
        ("oa", "OW"),
        ("ou", "AW"),
        ("ei", "IY"),
        ("eu", "Y UW"),
        ("ia", "IY AH"),
        ("io", "IY OW"),
        ("eo", "IY OW"),
        ("ua", "UW AH"),
        ("ue", "UW"),
        ("ui", "UW IY"),
        ("uo", "UW OW"),
    ]
]
BY_LETTER: dict = {}  # first letter -> its spellings, in the same order
for _a, _b in RULES:
    BY_LETTER.setdefault(_a[0], []).append((_a, _b))
CON = dict(
    b="B",
    d="D",
    f="F",
    h="HH",
    j="JH",
    k="K",
    l="L",
    m="M",
    n="N",
    p="P",
    q="K",
    r="R",
    s="S",
    t="T",
    v="V",
    w="W",
    z="Z",
)


MAGIC = dict(a="EY", e="IY", i="AY", o="OW", u="UW")
AT_END = dict(a="AH", e="IY", i="IY", o="OW", u="UW")
OPEN = dict(a="AA", e="EH", i="IY", o="OW", u="UW")
SHORT = dict(a="AE", e="EH", i="IH", o="AA", u="AH")
BEFORE_R = {"a": ("AA", "R"), "o": ("AO", "R")}


@lru_cache(256)
def g2p(w):
    """letters -> list of phones with stress digits; ordered spelling rules"""
    s = w
    i = 0
    out = []
    if s[:2] in ("kn", "gn", "pn", "wr", "ps"):
        s = s[1:]
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == "g" and i == n - 2 and s[i + 1] == "h":
            break
        for a, b in BY_LETTER.get(ch, ()):
            if s.startswith(a, i) and (not (a == "ue" and i + 2 < n)) and (not (a == "dge" and i + 3 < n)):
                out += b
                i += len(a)
                break
        else:
            nx = s[i + 1] if i + 1 < n else ""
            nn = s[i + 2] if i + 2 < n else ""
            vowel = ch in "aeiou"
            if vowel and nx == "r" and (nn == "" or nn not in "aeiou"):
                out += BEFORE_R.get(ch, ("ER",))
                i += 2
                continue
            if nx == ch and not vowel and ch not in "yw":
                i += 1
                continue
            if ch == "x":
                out += ["Z"] if i == 0 else ["K", "S"]
            elif ch == "c":
                out.append("S" if nx and nx in "eiy" else "K")
            elif ch == "g":
                out.append("JH" if nx and nx in "eiy" and (i > 0) else "G")
            elif ch == "n" and nx == "g":
                out.append("NG")
                i += 2 if nn == "" or nn not in "aeioulr" else 1
                continue
            elif ch == "n" and nx == "k":
                out.append("NG")
            elif ch == "y":
                if i == 0 or (nx and nx in "aeiou"):
                    out.append("Y")
                elif i == n - 1:
                    out.append("AY" if V.isdisjoint(out) else "IY")
                else:
                    out.append("IH")
            elif ch == "o" and nx == "w":
                out.append("OW" if i + 2 >= n else "AW")
                i += 2
                continue
            elif ch == "i" and nx == "e" and (i + 2 >= n):
                out.append("IY")
                i += 2
                continue
            elif vowel:
                if ch == "e" and i == n - 1 and (i > 0) and not V.isdisjoint(out):
                    if s[i - 1] == "l" and i >= 2 and s[i - 2] not in "aeioul":
                        out.insert(len(out) - 1, "AH")
                    i += 1
                    continue
                if nx == "":
                    out.append(AT_END[ch])
                elif nn == "e" and i + 3 == n and nx not in "aeiouxyw":
                    out.append(MAGIC[ch])
                elif nx in "aeiou" or (nn and nn in "aeiouy" and nx not in "xw"):
                    out.append(OPEN[ch])
                else:
                    out.append(SHORT[ch])
            elif ch in CON:
                out.append(CON[ch])
            i += 1
    vs = [k for k, p in enumerate(out) if p in V]
    if vs:
        if len(vs) <= 2:
            st = vs[0]
        else:
            pen = vs[-2]
            closed = vs[-1] - pen > 2
            st = pen if closed or out[-1] in ("AH", "OW", "IY", "UW") else vs[-3]
        out = [p + ("1" if k == st else "0") if p in V else p for k, p in enumerate(out)]
    return tuple(out)


BASE = {p + d: p for p in PHONES for d in ("", "0", "1", "2")}  # without the stress digit
ZIPF = T.zipf


@table
def sound_index():
    """phones (without stress) -> the commonest word that sounds like that"""
    d: dict = {}
    for w, p in CMU.items():
        z = ZIPF(w)
        if z >= 2.5:
            k = p.translate(X._NO_DIGITS)
            if k not in d or d[k] < (z, w):
                d[k] = z, w
    return {k: w for k, (_, w) in d.items()}


def sidx(t):
    w = sound_index().get(" ".join(t), "")
    return (ZIPF(w), w) if w else (0, "")


@table
def near_sounds():
    """For the known words of 4 to 8 sounds: the first and the second halves of those with so many, and the sounds that stand
    between two others."""
    fronts: dict = {}
    backs: dict = {}
    between: dict = {}
    for k, w in sound_index().items():
        t = k.split()
        n = len(t)
        if 4 <= n <= 8 and ZIPF(w) >= 3:
            fronts.setdefault(n, set()).add(" ".join(t[: n // 2]))
            backs.setdefault(n, set()).add(" ".join(t[n // 2 :]))
            for a, p, b in zip(["", *t], t, [*t[1:], ""]):
                between.setdefault(f"{a} {b}", set()).add(p)
    return fronts, backs, {k: tuple(sorted(v)) for k, v in between.items()}


def alone(t):
    """No known word differs from it by one sound (for names of 4 to 8 sounds)."""
    fronts, backs, between = near_sounds()
    words, n = sound_index(), len(t)
    m = n // 2
    front, back = " ".join(t[:m]) in fronts[n], " ".join(t[m:]) in backs[n]
    for i in range(0 if back else m, n if front else m):  # the half that isn't changed must be that of a known word
        before, after = " ".join([*t[:i], ""]), " ".join(["", *t[i + 1 :]])
        for p in between.get(f"{t[i - 1] if i else ''} {t[i + 1] if i + 1 < n else ''}", ()):
            if p != t[i] and (w := words.get(f"{before}{p}{after}")) and ZIPF(w) >= 3:
                return False
    return True


def phones(w):
    p = CMU.get(w)
    return tuple(p.split()) if p else g2p(w)


@table
def onsets():
    s = Counter()
    for w, p in CMU.items():
        if ZIPF(w) < 3.3:
            continue
        o = []
        for x in p.split():
            if x[-1].isdigit():
                break
            o.append(x)
        s[tuple(o)] += 1
    return {k for k, v in s.items() if v >= 3}


def sylls(ph):
    """max-onset syllabification of one word -> [(onset,vowel,coda)]"""
    ph = list(ph)
    vi = [i for i, p in enumerate(ph) if p[-1].isdigit()]
    if not vi:
        return []
    out = []
    on = ph[: vi[0]]
    for a, v in enumerate(vi):
        end = vi[a + 1] if a + 1 < len(vi) else len(ph)
        cl = ph[v + 1 : end]
        if a + 1 < len(vi):
            k = 0
            while tuple(cl[k:]) not in onsets() and k < len(cl):
                k += 1
            out.append((tuple(on), ph[v], tuple(cl[:k])))
            on = cl[k:]
        else:
            out.append((tuple(on), ph[v], tuple(cl)))
    return out


def hear(w):
    """What the rules want to know of a word: its phones, the same without stress, its vowels, those without stress, its
    consonants, its syllables, its stress as digits, and how many vowels Japanese would add."""
    ph = phones(w)
    b = [BASE[p] for p in ph]
    vw = [p for p in ph if p[-1].isdigit()]
    sy = sylls(ph)
    # a one-syllable content word counts as stressed, grammar words as weak
    st = ("0" if w in L.FUNCTION_WORDS else "1") if len(vw) == 1 else "".join([p[-1] for p in vw])
    return ph, b, vw, [BASE[p] for p in vw], [p for p in b if p not in V], sy, st, added(sy)


heard = lru_cache(8192)(hear)  # common words come up in name after name


class Spoken:
    """One name as sounds: phones of every word, its vowels, consonants, syllables and stress."""

    def __init__(self, c):
        self.c, self.k, self.s = c, c.kind, c.letters
        self.coined = self.k == "brandable"
        if self.coined:
            words = [hear(self.s)]
        else:
            words = [heard(w) for w in c.words or ([self.s] if self.s else [])]
        self.pw = [w[0] for w in words]
        if len(words) == 1:
            _, self.b, self.vw, self.vb, self.cb, self.fs, self.st, self.added = words[0]
        else:
            self.b, self.vw, self.vb, self.cb, self.fs = ([x for w in words for x in w[k]] for k in range(1, 6))
            self.st, self.added = "".join([w[6] for w in words]), sum([w[7] for w in words])
        self.nsy = len(self.vw)
        self.ok = self.k in ("word", "words", "brandable") and self.nsy > 0
        self.two = self.k == "words" and len(words) == 2


F = {}


def f(fn):
    F["phon_" + fn.__name__] = fn
    return fn


def first(ph):
    return BASE[ph[0]] if ph else ""


def last(ph):
    return BASE[ph[-1]] if ph else ""


def join(n):
    return (last(n.pw[0]), first(n.pw[1]))


@f
def bright_vowels(n):
    if n.ok and n.nsy >= 2 and FRONT.issuperset(n.vb):
        return 0.5


HARSH_OK = {"auto", "security", "gaming", "energy", "fitness_sports", "outdoors"}


@f
def harsh_load(n):
    if (
        n.ok
        and len(n.cb) >= 3
        and (k := sum([x in VOB for x in n.cb])) >= 3
        and k / len(n.cb) >= 0.6
        and HARSH_OK.isdisjoint([name for name, _, _ in n.c.industries()])
    ):
        return -0.5


@f
def lively_start(n):
    if n.k in ("word", "brandable") and n.b[0] in ("V", "Z") and n.nsy:
        return 0.5


@f
def dactyl(n):
    if n.ok and n.st in ("100", "120"):
        return 0.5


@f
def equal_beats(n):
    if n.two and n.nsy == 2 and (n.st == "11"):
        return 1


@f
def letters_per_syllable(n):
    if n.ok and len(n.s) >= 7 and (len(n.s) / n.nsy >= 5):
        return -0.5


@f
def triple_onset(n):
    if n.ok and any([len(o) >= 3 for o, _, _ in n.fs]):
        return -0.5


@f
def heavy_ending(n):
    if not n.ok:
        return None
    c = n.fs[-1][2]
    if len(c) >= 3:
        return -1
    if len(c) == 2 and c[0] in PLOS and (c[1] in PLOS):
        return -0.5


@f
def vowel_gap(n):
    if n.two:
        a, b = join(n)
        if a in V and b in V:
            return -0.5


@f
def impossible_start(n):
    if n.coined and n.s[0] not in "aeiouy":
        o = OPENING.match(n.s).group(0)
        if len(o) >= 2 and o not in SPELL_ON and (not o[0] == o[1]):
            return -1


OPENING = re.compile("[^aeiouy]*")


@table
def spelled_starts():
    starts = [(OPENING.match(w).group(0), z) for w, z in T.english().items() if z >= 3.2 and w in CMU]
    often = Counter(o for o, _ in starts)
    return {o for o, z in starts if z >= 3.6 and often[o] >= 6}


SPELL_ON = spelled_starts()


@f
def respelled_word(n):
    if n.coined or (n.k == "short" and n.nsy and (len(n.s) == 4)):
        z, w = sidx([BASE[x] for x in g2p(n.s)] if n.s in CMU else n.b)
        if z >= 3.5 and w != n.s and (ZIPF(n.s) < 3):
            return -2


@f
def dropped_vowel(n):
    if n.coined and n.s[-1] in "rln" and n.s[-2] in "bcdfgkpstvz":
        return -1


@f
def weak_first_sound(n):
    if (
        n.ok
        and n.k in ("word", "brandable")
        and (n.b[0] in ("TH", "HH", "F") or (n.b[0] == "AH" and n.vw[0][-1] == "0"))
    ):
        return -0.5


@f
def distinct_and_sayable(n):
    if (
        n.coined
        and 4 <= len(n.b) <= 8
        and (T.pronounceability(n.s) >= 0.6)
        and (not T.common_neighbours(n.s))
        and alone(n.b)
    ):
        return 1


def added(syllables):
    k = 0
    for o, _, c in syllables:
        if o:
            k += max(0, len(o) - o.count("Y") - 1)
        if c:
            k += len([x for x in c if x not in ("N", "NG", "R")])
    return k


@f
def ja_added_vowels(n):
    if n.ok:
        k = n.added
        return 0.5 if k == 0 and n.nsy >= 2 else -0.5 if k >= 5 else None


WORLD = dict(
    M=96.9,
    K=96.1,
    P=90.4,
    T=92.6,
    B=65.4,
    D=61.8,
    G=59.2,
    N=92.9,
    NG=64.6,
    S=74.9,
    Z=33.4,
    L=75.5,
    R=75.0,
    W=86.1,
    Y=91.5,
    F=45.8,
    V=29.2,
    HH=61.0,
    SH=36.9,
    ZH=15.5,
    CH=44.9,
    JH=30.3,
    TH=4.0,
    DH=5.2,
)


@f
def world_sounds(n):
    if not n.ok or not n.cb or n.nsy < 2:
        return None
    if not EVERYWHERE.issuperset(n.cb) or "ER" in n.vb or "AE" in n.vb:
        return None
    return None if any([len(o) > 1 for o, _, _ in n.fs]) else 1


EVERYWHERE = {x for x, share in WORLD.items() if share >= 70}


@f
def same_everywhere(n):
    if n.coined and SAME.fullmatch(n.s) and "VV" not in shape(n.c):
        return 0.5


SAME = re.compile("(?:[bdfklmnprst]?[aeou]|[bdfklmnprst]i(?=[bdfklmnprst]))+[nslr]?")


@f
def many_doubles(n):
    if n.ok and (len(doubles(n.c)) >= 2 or n.c.sld != n.s):
        k = len(re.findall("(.)\\1", n.s))
        return -1 if k >= 3 else -0.5 if k == 2 else None


@f
def tongue_twister(n):
    if not n.ok:
        return None
    b = n.cb
    if "SH" in b and "S" in b and b.count("S") + b.count("SH") >= 3:
        return -1
    if "R" in b and "L" in b and b.count("R") + b.count("L") >= 4:
        return -1
