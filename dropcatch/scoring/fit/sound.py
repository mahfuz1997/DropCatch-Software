"""How a name sounds: said aloud, heard and spelled back (the `phon_` parameters).

Phones come from the bundled CMU dictionary; names that aren't in it are read with English spelling rules."""

from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache

from .. import lexdata as X
from .. import lexicon as L
from .. import text as T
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


@lru_cache(20_000)
def g2p(w):
    """letters -> list of phones with stress digits; ordered spelling rules"""
    s = w
    i = 0
    out = []
    if s[:2] in ("kn", "gn", "pn"):
        s = s[1:]
    elif s[:2] == "wr":
        s = s[1:]
    elif s[:2] == "ps":
        s = s[1:]
    n = len(s)
    isv = lambda ch: ch in "aeiou"
    while i < n:
        ch = s[i]
        rest = s[i:]
        if ch == "g" and rest == "gh":
            i += 2
            continue
        for a, b in RULES:
            if rest.startswith(a) and (not (a == "ue" and i + 2 < n)) and (not (a == "dge" and i + 3 < n)):
                out += b
                i += len(a)
                break
        else:
            nx = s[i + 1] if i + 1 < n else ""
            nn = s[i + 2] if i + 2 < n else ""
            if ch in "aeiou" and nx == "r" and (nn == "" or not isv(nn)):
                out += {"a": ["AA", "R"], "o": ["AO", "R"]}.get(ch, ["ER"])
                i += 2
                continue
            if not isv(ch) and ch not in "yw" and (nx == ch):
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
                i += 2 if nn == "" or (not isv(nn) and nn not in "lr") else 1
                continue
            elif ch == "n" and nx == "k":
                out.append("NG")
            elif ch == "y":
                if i == 0 or (isv(nx) and nx):
                    out.append("Y")
                elif i == n - 1:
                    out.append("IY" if any((p in V for p in out)) else "AY")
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
            elif isv(ch):
                if ch == "e" and i == n - 1 and (i > 0) and any((p in V for p in out)):
                    if s[i - 1] == "l" and i >= 2 and (not isv(s[i - 2])) and (s[i - 2] != "l"):
                        out.insert(len(out) - 1, "AH")
                    i += 1
                    continue
                magic = nx and (not isv(nx)) and (nx not in "xyw") and (nn == "e") and (i + 3 == n)
                opn = nx == "" or isv(nx) or (nx not in "xw" and nn and (isv(nn) or nn == "y") and (nx != ""))
                if magic:
                    out.append(dict(a="EY", e="IY", i="AY", o="OW", u="UW")[ch])
                elif nx == "":
                    out.append(dict(a="AH", e="IY", i="IY", o="OW", u="UW")[ch])
                elif opn:
                    out.append(dict(a="AA", e="EH", i="IY", o="OW", u="UW")[ch])
                else:
                    out.append(dict(a="AE", e="EH", i="IH", o="AA", u="AH")[ch])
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


base = lambda p: p.rstrip("012")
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


def alone(t):
    """No known word differs from it by one sound."""
    words = sound_index()
    for i, own in enumerate(t):
        before, after = " ".join([*t[:i], ""]), " ".join(["", *t[i + 1 :]])
        for p in PHONES:
            if p != own and (w := words.get(f"{before}{p}{after}")) and ZIPF(w) >= 3:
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


@lru_cache(20_000)
def _heard(w):
    """A word's phones and syllables: common words come up in name after name."""
    p = phones(w)
    return p, sylls(p)


class Spoken:
    """One name as sounds: phones of every word, its vowels, consonants, syllables and stress."""

    def __init__(self, c):
        self.c, self.k, self.s = c, c.kind, c.letters
        self.w = list(c.words) or ([c.letters] if c.letters else [])
        heard = [_heard(w) for w in self.w]
        self.pw = [p for p, _ in heard]
        self.ph = [p for w in self.pw for p in w]
        self.b = [base(p) for p in self.ph]
        self.vw = [p for p in self.ph if p[-1].isdigit()]
        self.vb = [base(p) for p in self.vw]
        self.cb = [p for p in self.b if p not in V]
        self.sy = [y for _, y in heard]
        self.fs = [x for y in self.sy for x in y]
        self.nsy = len(self.vw)
        self.ok = self.k in ("word", "words", "brandable") and self.nsy > 0
        self.coined = self.k == "brandable"
        self.two = self.k == "words" and len(self.w) == 2
        self.ind = {n for n, _, _ in c.industries()}
        stress = ""  # a one-syllable content word counts as stressed, grammar words as weak
        for w, p in zip(self.w, self.pw):
            d = [x[-1] for x in p if x[-1].isdigit()]
            stress += ("0" if w in L.FUNCTION_WORDS else "1") if len(d) == 1 else "".join(d)
        self.st = stress


F = {}


def f(fn):
    F["phon_" + fn.__name__] = fn
    return fn


def share(xs, S):
    return sum((x in S for x in xs)) / len(xs) if xs else 0


def first(ph):
    return base(ph[0]) if ph else ""


def last(ph):
    return base(ph[-1]) if ph else ""


def join(n):
    return (last(n.pw[0]), first(n.pw[1]))


@f
def bright_vowels(n):
    if n.ok and n.nsy >= 2 and all((v in FRONT for v in n.vb)):
        return 0.5


HARSH_OK = {"auto", "security", "gaming", "energy", "fitness_sports", "outdoors"}


@f
def harsh_load(n):
    if n.ok and sum((x in VOB for x in n.cb)) >= 3 and (share(n.cb, VOB) >= 0.6) and (not n.ind & HARSH_OK):
        return -0.5


@f
def lively_start(n):
    if n.k in ("word", "brandable") and n.b[0] in ("V", "Z") and n.nsy:
        return 0.5


@f
def dactyl(n):
    if n.ok and re.fullmatch("1[02]0", n.st):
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
    if n.ok and any((len(o) >= 3 for o, _, _ in n.fs)):
        return -0.5


@f
def heavy_ending(n):
    if not n.ok:
        return None
    c = [base(x) for x in n.fs[-1][2]]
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
    if n.coined:
        o = re.match("[^aeiouy]*", n.s).group(0)
        if len(o) >= 2 and o not in SPELL_ON and (not o[0] == o[1]):
            return -1


@table
def spelled_starts():
    starts = [(re.match("[^aeiouy]*", w).group(0), z) for w, z in T.english().items() if z >= 3.2 and w in CMU]
    often = Counter(o for o, _ in starts)
    return {o for o, z in starts if z >= 3.6 and often[o] >= 6}


SPELL_ON = spelled_starts()


@f
def respelled_word(n):
    if n.coined or (n.k == "short" and n.nsy and (len(n.s) == 4)):
        z, w = sidx([base(x) for x in g2p(n.s)])
        if z >= 3.5 and w != n.s and (ZIPF(n.s) < 3):
            return -2


@f
def dropped_vowel(n):
    if n.coined and re.search("[bcdfgkpstvz][rln]$", n.s):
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


def added(n):
    k = 0
    for o, v, c in n.fs:
        k += max(0, len([x for x in o if x not in ("Y",)]) - 1) + len([x for x in c if x not in ("N", "NG", "R")])
    return k


@f
def ja_added_vowels(n):
    if n.ok:
        k = added(n)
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
    m = min((WORLD[x] for x in n.cb))
    return (
        1
        if m >= 70 and (not any((len(o) > 1 for o, _, _ in n.fs))) and (not any((v in ("ER", "AE") for v in n.vb)))
        else None
    )


@f
def same_everywhere(n):
    if (
        n.coined
        and re.fullmatch("(?:[bdfklmnprst]?[aeou]|[bdfklmnprst]i(?=[bdfklmnprst]))+[nslr]?", n.s)
        and (not re.search("[aeiou]{2}", n.s))
    ):
        return 0.5


@f
def many_doubles(n):
    if n.ok:
        k = len(re.findall("(.)\\1", n.s))
        return -1 if k >= 3 else -0.5 if k == 2 else None


@f
def tongue_twister(n):
    if not n.ok:
        return None
    b = n.cb
    if "SH" in b and "S" in b and (sum((x in ("S", "SH") for x in b)) >= 3):
        return -1
    if sum((x in ("R", "L") for x in b)) >= 4 and "R" in b and ("L" in b):
        return -1
