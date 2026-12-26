"""Offline text analysis for domain names: word splitting, syllables, pronounceability.

Word frequencies are Zipf values (wordfreq): 7 is "the", 4 is a common word, 2 is rare.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from functools import lru_cache
from itertools import repeat
from pathlib import Path

from .ready import table

DATA = Path(__file__).parent / "data"
MIN_ZIPF = 2.4          # rarer words than this aren't used to split names
SHORT_MIN_ZIPF = 3.6    # 3-letter pieces must be common words ("car", "pet")
TRADE_ZIPF = 3.0        # how common a trade word or short form outside the frequency list counts as
TWO_LETTER = {"go", "my", "me", "we", "us", "up", "in", "on", "at", "to", "do", "be", "by", "it", "is", "of",
              "or", "so", "no", "an", "as", "he", "if", "hi", "ok", "ai", "tv", "uk", "pc", "id", "ex", "oh",
              "am", "pr", "hr", "vr", "ar", "ev", "bi", "dj", "ad"}
# Two-letter short forms that read as such only at the start (ezrent, rvpark) or the end (clearrx, pairdb) of a name
EDGE_START = {"ez", "rv", "rx", "hd", "ux", "ui", "qr", "dr", "mr", "xr", "ip", "iq", "mc", "db", "av", "fx", "uv"}
EDGE_END = {"hq", "iq", "rx", "db", "md", "rv", "av", "fx", "hd", "xr", "ux", "ui", "io", "fi", "vc"}
EDGE_COST = 9.0
TRUST = 0.6             # a split with a one- or two-letter piece needs this much trust
# A name seldom ends on a grammar word: "land distraction of" is "land of distraction" cut in the wrong place
ODD_END = {"a", "an", "the", "my", "of", "and", "or", "as", "he", "we", "if", "how", "its", "your", "our", "their", "his",
           "i", "is", "was", "that", "than", "but", "are"}
# "cloudskill" and "powerseven" can be cut two ways when the first word also exists with an s: these words take it
TAKES_THE_S = frozenset("""
sailing sails saint sale sales salon sample sander saudi scale scam scams scan scans scape scent scents scope score scuba
season select selection self seller sender seven sewing shade shades share shark sharp shelter shine ship shock shoes shoot
shop shopping shops show sight simply single singles skill skills skin slice slot slots smart smiles snap snaps space spaces
speed spike spin spins spine sport sports spot squad stack stake staking star stars start state stats stick sticker stock
stone stones store stores stories story strike stripe stuff surge sweep swing switch
""".split())
SAINTS = frozenset("""
diego antonio francisco jose marcos juan mateo fernando bernardino pedro rafael bruno luis angelo clemente leandro gabriel
miguel martin carlos ramon felipe
""".split())


_NOT_LETTER = re.compile(r"[^a-z]")
_SUNG = {i: "V" if chr(i) in "aeiouy" else "C" for i in range(128)}
_PIECES = re.compile(r"[a-z]+|[0-9]+")


def numbers(text: str) -> dict[str, float]:
    """"word<tab>number" lines. The same few hundred numbers come again and again, so each is read once."""
    both = text.rstrip("\n").replace("\n", "\t").split("\t")
    texts = both[1::2]
    known = {t: float(t) for t in set(texts)}
    return dict(zip(both[::2], map(known.__getitem__, texts)))


def _load_tsv(name: str) -> dict[str, float]:
    return numbers((DATA / name).read_text(encoding="utf-8"))


@table
def english() -> dict[str, float]:
    return _load_tsv("words_en.tsv")


@table
def spanish() -> dict[str, float]:
    return _load_tsv("words_es.tsv")


@table
def cities() -> dict[str, tuple[int, str]]:
    out = {}
    with open(DATA / "cities.tsv", encoding="utf-8") as f:
        for line in f:
            name, pop, cc = line.rstrip("\n").split("\t")
            out[name] = (int(pop), cc)
    for name, v in list(out.items()):  # "newyorkcity" is also "newyork"
        if name.endswith("city") and len(name) > 8 and name[:-4] not in out:
            out[name[:-4]] = v
    return out


@table
def phrases() -> dict[str, dict[str, float]]:
    """Common English two-word phrases: first word -> second word -> log10 of their web count ('car', 'insurance' -> 6.8)."""
    import gzip
    out: dict[str, dict[str, float]] = {}
    once: dict[str, str] = {}  # one copy of every second word
    for pair, n in numbers(gzip.decompress((DATA / "phrases_en.tsv.gz").read_bytes()).decode("utf-8")).items():
        a, _, b = pair.partition(" ")
        out.setdefault(a, {})[once.setdefault(b, b)] = n
    return out


def phrase(a: str, b: str) -> float:
    after = phrases().get(a)
    return after.get(b, 0.0) if after else 0.0


@lru_cache(maxsize=1)
def places() -> set[str]:
    return set((DATA / "places.txt").read_text(encoding="utf-8").split())


@lru_cache(maxsize=1)
def trade_words() -> dict[str, tuple[str, ...]]:
    """Trade and technology words the frequency list leaves out or rates too rare to split on (roofer, ebike), each
    with the words it is read as: "rv+park" in the file is found as one piece and read as two words."""
    parts = [tuple(w.split("+")) for w in (DATA / "extra_words.txt").read_text(encoding="utf-8").split()]
    return {"".join(p): p for p in parts}


@lru_cache(maxsize=1)
def short_words() -> frozenset[str]:
    """Short words and short forms (vpn, zap, crm) that read fine next to a common word but would cut invented names to
    pieces: only used on names that can't be read without them."""
    return frozenset((DATA / "short_words.txt").read_text(encoding="utf-8").split())


@lru_cache(maxsize=1)
def _frequency() -> dict[str, float]:
    out = dict(english())
    for w in {*short_words(), *(w for w, p in trade_words().items() if len(p) == 1)}:
        out[w] = max(TRADE_ZIPF, out.get(w, 0.0))
    return out


def zipf(word: str) -> float:
    """How common a word is. The list comes from books, films and web pages, where trade words are rare or missing:
    roofer, podiatrist or vpn count as at least TRADE_ZIPF, as they are everyday words in names."""
    return _frequency().get(word, 0.0)


def _usable(w: str) -> float | None:
    z = english().get(w)
    if w in trade_words():
        return max(TRADE_ZIPF, z or 0.0)
    if z is None:
        return None
    if len(w) == 1:
        return z if w in ("a", "i") else None
    if len(w) == 2:
        return z if w in TWO_LETTER else None
    if len(w) == 3 and z < SHORT_MIN_ZIPF:
        return None
    return z if z >= MIN_ZIPF else None


@table
def _word_costs() -> dict[str, float]:
    return {w: 3 + (8 - z) for w in {*english(), *trade_words()} if len(w) <= 24 and (z := _usable(w)) is not None}


@lru_cache(maxsize=1)
def _costs() -> tuple[dict[str, float], dict[str, float], int]:
    """What each usable word costs a split (3 + 8 - its zipf), the same with the short words, and the longest word:
    looked up for every substring."""
    first = _word_costs()
    more = {w: 3 + (8 - max(TRADE_ZIPF, english().get(w, 0.0))) for w in short_words()}
    return first, {**more, **first}, max(map(len, first))


@lru_cache(maxsize=1)
def _trust_weights() -> dict[str, float]:
    # endings too rare in those names to fit, set like "tv"
    return {"dj last": 1.0, "vr last": 1.0, "pc last": 0.8, **json.loads((DATA / "split_trust.json").read_text(encoding="utf-8"))}


def _features(g: list[str]) -> Counter:
    """What tells a real split with a one- or two-letter piece from crumbs."""
    costs, n = _costs()[1], len(g)
    f = Counter({"base": 1, "pieces": n, "letters": sum(map(len, g)) / 10})
    for i, w in enumerate(g):
        k, c = len(w), costs.get(w, EDGE_COST)
        if k <= 2:
            f["tiny"] += 1
            f[f"{w} first" if i == 0 else f"{w} last" if i == n - 1 else f"{w} inside"] = 1
        elif k == 3:
            f["three"] += 1
            f["rare three"] += max(0.0, c - 6.5)
        elif k == 4:
            f["four"] += 1
            f["rare four"] += max(0.0, c - 7)
        else:
            f["rare long"] += max(0.0, c - 7)
    f["more tiny"] = max(0, f["tiny"] - 1)
    f["side by side"] = sum(len(a) <= 2 and len(b) <= 2 for a, b in zip(g, g[1:]))
    f["phrase"] = sum(max(0.0, phrase(a, b) - 3) for a, b in zip(g, g[1:])) / max(1, n - 1)
    return f


def _trust(g: list[str]) -> float:
    """0..1: how likely a split with a one- or two-letter piece is what the owner meant. Fitted on 120,000 real names
    whose hyphens show the right split; without it "conf i go" and "pod i a" count as three words."""
    w = _trust_weights()
    return 1 / (1 + math.exp(-sum(w.get(k, 0.0) * v for k, v in _features(g).items())))


def _said(g: list[str]) -> bool:
    """Every tiny word belongs to its neighbours: people write "find me a loan", nobody writes "pod i a"."""
    costs = _costs()[0]
    return any(len(w) >= 4 and costs.get(w, 99) <= 7.5 for w in g) and \
        all(phrase(a, b) >= 5.0 for a, b in zip(g, g[1:]) if len(a) <= 2 or len(b) <= 2)


def _tidy(g: list[str]) -> list[str]:
    """Moves a cut that is one letter off: "clouds kill", "austins an antonio", "land distract ion of"."""
    costs = _costs()[0]
    if g[-1] in ODD_END:
        joined = g[-2] + g[-1]
        best = costs[g[-2]] + costs[g[-1]] + 3.0
        for i in range(1, len(joined) - 1):
            a, b = joined[:i], joined[i:]
            if a in costs and b in costs and b not in ODD_END and costs[a] + costs[b] < best:
                best, g[-2:] = costs[a] + costs[b], [a, b]
    for i in range(len(g) - 1):
        a, b = g[i], g[i + 1]
        if a[-1] == "s" and len(a) > 3 and a[:-1] in costs:
            if "s" + b in TAKES_THE_S:
                g[i], g[i + 1] = a[:-1], "s" + b
            elif b == "an" and i + 2 < len(g) and g[i + 2] in SAINTS:
                g[i], g[i + 1] = a[:-1], "san"
    return g


def _second_look(g: list[str]) -> bool:
    """A split with short words only stands when each of them sits next to a common word of four letters or more."""
    costs, n = _costs()[0], len(g)
    short = [i for i, w in enumerate(g) if w not in costs]
    if not short or len(short) > max(1, n // 3) or n > 9:
        return False
    if not all(any(len(w) >= 4 and costs.get(w, 99) <= 7.5 for w in g[max(0, i - 1):i] + g[i + 1:i + 2]) for i in short):
        return False
    tiny = sum(len(w) <= 2 for w in g if w in costs)
    return tiny == 0 or tiny == 1 and n >= 3 and _trust(g) >= 0.5


@lru_cache(maxsize=50_000)
def segment(s: str) -> tuple[str, ...] | None:
    """Best split of a letters-only string into dictionary words, or None.

    Fewer, more common words win: cost = 3 per word + (8 - zipf) per word. A split that needs one- or two-letter pieces
    must also look like something a person would write, and a name nothing else reads is tried again with short words
    (vpn, zap) and the short forms that start or end names (ez, rx, hq)."""
    n = len(s)
    if n == 0 or n > 40:
        return None
    first, more, longest = _costs()
    g = _cut(s, first, longest)
    if g and len(g) > 1:
        g = _tidy(g)
        if min(map(len, g)) <= 2 and _trust(g) < TRUST and not _said(g):
            g = None
    if g is None:
        g = _cut(s, more, longest, edges=True) if n >= 5 else None
        if g is None or not _second_look(g):
            return None
    trade = trade_words()
    return tuple(p for w in g for p in trade.get(w, (w,)))


def _cut(s: str, costs: dict[str, float], longest: int, edges: bool = False) -> list[str] | None:
    n = len(s)
    best: list[tuple[float, int] | None] = [None] * (n + 1)
    best[0] = (0.0, 0)
    reached = [0]  # where a split so far can end
    for i in range(1, n + 1):
        top = None
        for j in reached:
            if i - j <= longest and (z := costs.get(s[j:i])) is not None:
                cost = best[j][0] + z
                if top is None or cost < top[0]:
                    top = (cost, j)
        if edges and (i == 2 and s[:2] in EDGE_START or i == n and best[n - 2] and s[n - 2:] in EDGE_END):
            cost = best[i - 2][0] + EDGE_COST
            if top is None or cost < top[0]:
                top = (cost, i - 2)
        if top is not None:
            best[i] = top
            reached.append(i)
    if best[n] is None:
        return None
    words, i = [], n
    while i > 0:
        j = best[i][1]
        words.append(s[j:i])
        i = j
    return words[::-1]


def tokens(sld: str) -> list[str]:
    """Split on hyphens and letter/digit boundaries, then split letter runs into words."""
    out: list[str] = []
    for part in _PIECES.findall(sld):
        if part.isdigit():
            out.append(part)
        else:
            seg = segment(part)
            out.extend(seg if seg else [part])
    return out


@lru_cache(maxsize=20_000)
def syllables(word: str) -> int:
    w = word if word.isalpha() and word.isascii() and word.islower() else _NOT_LETTER.sub("", word.lower())
    if not w:
        return 0
    n = f"C{w.translate(_SUNG)}".count("CV")  # vowels in a row are one
    if w.endswith("e") and not w.endswith(("le", "ee", "ye")) and n > 1:
        n -= 1
    return max(1, n)


@table
def _trigrams() -> tuple[dict[str, float], float]:
    """Letter-trigram log-probabilities learned from common English words."""
    counts: Counter = Counter()
    for w, z in english().items():
        if z < 3.0:
            continue
        p = f"^{w}$"
        weight = z - 2.5
        for k in range(len(p) - 2):
            counts[p[k:k + 3]] += weight
    total = sum(counts.values())
    probs = {t: math.log(c / total) for t, c in counts.items()}
    floor = math.log(0.5 / total)
    return probs, floor


@lru_cache(maxsize=4096)  # several factors ask about the same name
def pronounceability(s: str) -> float:
    """0..1: how English-like the letter sequence is (common trigrams, no impossible clusters)."""
    if not (s.isalpha() and s.isascii() and s.islower()):
        s = _NOT_LETTER.sub("", s)
    if len(s) < 2:
        return 0.5
    probs, floor = _trigrams()
    p = f"^{s}$"
    avg = sum(map(probs.get, [p[k:k + 3] for k in range(len(s))], repeat(floor))) / len(s)
    # empirically: common words ~ -7..-8, gibberish ~ -12 or lower
    return max(0.0, min(1.0, (avg + 13.0) / 5.5))


def cv_pattern(s: str) -> str:
    """Its vowels (V), other letters (C) and digits (N)."""
    return s.translate(_CV) if s.isascii() else "".join(map(_cv, s))


def _cv(c: str) -> str:
    return "V" if c in "aeiou" else "C" if c.isalpha() else "N" if c.isdigit() else "-"


_CV = {i: _cv(chr(i)) for i in range(128)}


def edit_distance_le1(a: str, b: str) -> bool:
    """True when a and b differ by at most one insert, delete, swap of neighbours or substitution."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diff = [i for i in range(la) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]
    if la > lb:
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def _deletes(s: str) -> set[str]:
    return {s[:i] + s[i + 1:] for i in range(len(s))}


@lru_cache(maxsize=512)  # a score looks for a dozen word lists inside the same name
def grams(s: str, k: int) -> frozenset[str]:
    """Every run of k letters in s."""
    return frozenset([s[i:i + k] for i in range(len(s) - k + 1)])


class Inside:
    """Finds which entries of a word list sit inside a name. Almost no name contains any, and comparing the name's
    letter runs with the entries' first letters rules that out at once, however long the list is."""

    def __init__(self, words, shortest: int = 1):
        self.words = tuple(w for w in words if len(w) >= shortest)
        self.k = min(map(len, self.words))
        self.starts = frozenset(w[:self.k] for w in self.words)

    def may(self, runs) -> bool:
        """Can one be inside a name with these runs of k letters?"""
        return not self.starts.isdisjoint(runs)

    def first(self, s: str) -> str | None:
        """The first entry, in list order, that is inside s."""
        if not self.may(grams(s, self.k)):
            return None
        return next((w for w in self.words if w in s), None)


class Long:
    """The words of five letters or more that rules look for anywhere in a name: one search finds them all, and for nearly
    every name five letters in a row are enough to know that there are none."""

    def __init__(self):
        self.words, self.starts, self.most, self.seen = set(), set(), 5, {}

    def add(self, words) -> None:
        if id(words) in self.seen:
            return
        self.seen[id(words)] = words  # holding them keeps the id from being reused
        big = [w for w in words if len(w) >= 5]
        self.words.update(big)
        self.starts.update(w[:5] for w in big)
        self.most = max(self.most, *map(len, big), 5)

    def find(self, s: str) -> list[str]:
        """Those that sit inside s: the longest first, then from left to right."""
        n, starts = len(s), self.starts
        if n < 5 or starts.isdisjoint(five := [s[i:i + 5] for i in range(n - 4)]):
            return []
        words = self.words
        out = [x for i, a in enumerate(five) if a in starts for k in range(5, min(self.most, n - i) + 1) if (x := s[i:i + k]) in words]
        out.sort(key=len, reverse=True)
        return out


LONG = Long()

class Slips:
    """Which words of a list are one slip away from a name: a letter added, left out or changed, or two neighbours swapped.
    One slip leaves the first or the second half as it was, so for nearly every name two look-ups show that there are none."""

    def __init__(self, tables: tuple):
        self.near, self.fronts, self.backs = tables

    @staticmethod
    def tables(words) -> tuple:
        """Every word and every one-letter deletion of it -> the words it came from (symmetric delete); and for a name of so
        many letters: the first and the second halves it can have."""
        near: dict[str, set[str]] = {}
        fronts: dict[int, set[str]] = {}
        backs: dict[int, set[str]] = {}
        for w in words:
            for k in _deletes(w) | {w}:
                near.setdefault(k, set()).add(w)
            for n in (len(w) - 1, len(w), len(w) + 1):
                fronts.setdefault(n, set()).add(w[:n // 2])
                backs.setdefault(n, set()).add(w[len(w) - (n - n // 2):])
        return {k: tuple(v) for k, v in near.items()}, fronts, backs

    def of(self, s: str) -> list[str]:
        n = len(s)
        fronts = self.fronts.get(n)
        if fronts is None:
            return []
        m, near = n // 2, self.near
        if s[:m] not in fronts and s[m:] not in self.backs[n] and s[:m - 1] + s[m:m + 1] + s[m - 1:m] + s[m + 1:] not in near:
            return []
        found: set[str] = set()
        for k in _deletes(s) | {s}:
            if k in near:
                found.update(near[k])
        return [w for w in found if w != s and edit_distance_le1(s, w)]


@table
def _common_words() -> tuple:
    return Slips.tables(w for w, z in english().items() if z >= 4.0 and len(w) >= 4)


@lru_cache(maxsize=1)
def _near_common() -> Slips:
    return Slips(_common_words())


@lru_cache(maxsize=4096)
def common_neighbours(s: str) -> tuple[str, ...]:
    """Common words (zipf 4+, 4+ letters) one edit from s; cached, as several factors ask for each name."""
    return tuple(sorted(_near_common().of(s)))


def near_word(s: str) -> str | None:
    """A common word one typo away from s (s itself not being a word), e.g. 'insurace' -> 'insurance'."""
    if len(s) < 5 or zipf(s) >= MIN_ZIPF:
        return None
    hits = common_neighbours(s)
    return max(hits, key=zipf) if hits else None
