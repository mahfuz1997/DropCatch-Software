"""Offline text analysis for domain names: word splitting, syllables, pronounceability.

Word frequencies are Zipf values (wordfreq): 7 is "the", 4 is a common word, 2 is rare.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data"
MIN_ZIPF = 2.4          # rarer words than this aren't used to split names
SHORT_MIN_ZIPF = 3.6    # 3-letter pieces must be common words ("car", "pet")
TRADE_ZIPF = 3.0        # how common a trade word outside the frequency list counts as
TWO_LETTER = {"go", "my", "me", "we", "us", "up", "in", "on", "at", "to", "do", "be", "by", "it", "is", "of",
              "or", "so", "no", "an", "as", "he", "if", "hi", "ok", "ai", "tv", "uk", "pc", "id", "ex", "oh",
              "am", "pr", "hr", "vr", "ar", "ev", "bi", "dj", "ad"}


_NOT_LETTER = re.compile(r"[^a-z]")
_VOWELS = re.compile(r"[aeiouy]+")
_CONSONANTS = re.compile(r"[bcdfghjklmnpqrstvwxz]+")
_PIECES = re.compile(r"[a-z]+|[0-9]+")


def _load_tsv(name: str) -> dict[str, float]:
    out: dict[str, float] = {}
    with open(DATA / name, encoding="utf-8") as f:
        for line in f:
            w, _, z = line.rstrip("\n").partition("\t")
            out[w] = float(z)
    return out


@lru_cache(maxsize=1)
def english() -> dict[str, float]:
    return _load_tsv("words_en.tsv")


@lru_cache(maxsize=1)
def spanish() -> dict[str, float]:
    return _load_tsv("words_es.tsv")


@lru_cache(maxsize=1)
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


@lru_cache(maxsize=1)
def phrases() -> dict[str, float]:
    """Common English two-word phrases -> log10 of their web count ('car insurance' -> 6.8)."""
    import gzip
    out: dict[str, float] = {}
    with gzip.open(DATA / "phrases_en.tsv.gz", "rt", encoding="utf-8") as f:
        for line in f:
            k, _, v = line.rstrip("\n").partition("\t")
            out[k] = float(v)
    return out


def phrase(a: str, b: str) -> float:
    return phrases().get(f"{a} {b}", 0.0)


@lru_cache(maxsize=1)
def places() -> set[str]:
    return set((DATA / "places.txt").read_text(encoding="utf-8").split())


def zipf(word: str) -> float:
    return english().get(word, 0.0)


@lru_cache(maxsize=1)
def trade_words() -> frozenset[str]:
    """Trade and technology words the frequency list leaves out or rates too rare to split on (roofer, ebike, cpa)."""
    return frozenset((DATA / "extra_words.txt").read_text(encoding="utf-8").split())


def _usable(w: str) -> float | None:
    if w in trade_words():
        return max(TRADE_ZIPF, zipf(w))
    z = english().get(w)
    if z is None:
        return None
    if len(w) == 1:
        return z if w in ("a", "i") else None
    if len(w) == 2:
        return z if w in TWO_LETTER else None
    if len(w) == 3 and z < SHORT_MIN_ZIPF:
        return None
    return z if z >= MIN_ZIPF else None


@lru_cache(maxsize=1)
def _costs() -> tuple[dict[str, float], int]:
    """What each usable word costs a split (3 + 8 - its zipf), and the longest one: looked up for every substring."""
    out = {w: 3 + (8 - z) for w in {*english(), *trade_words()} if len(w) <= 24 and (z := _usable(w)) is not None}
    return out, max(map(len, out))


@lru_cache(maxsize=50_000)
def segment(s: str) -> tuple[str, ...] | None:
    """Best split of a letters-only string into dictionary words, or None.

    Fewer, more common words win: cost = 3 per word + (8 - zipf) per word."""
    n = len(s)
    if n == 0 or n > 40:
        return None
    costs, longest = _costs()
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
    return tuple(reversed(words))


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
    w = _NOT_LETTER.sub("", word.lower())
    if not w:
        return 0
    groups = _VOWELS.findall(w)
    n = len(groups)
    if w.endswith("e") and not w.endswith(("le", "ee", "ye")) and n > 1:
        n -= 1
    return max(1, n)


@lru_cache(maxsize=1)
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
    s = _NOT_LETTER.sub("", s)
    if len(s) < 2:
        return 0.5
    probs, floor = _trigrams()
    p = f"^{s}$"
    vals = [probs.get(p[k:k + 3], floor) for k in range(len(p) - 2)]
    avg = sum(vals) / len(vals)
    # empirically: common words ~ -7..-8, gibberish ~ -12 or lower
    return max(0.0, min(1.0, (avg + 13.0) / 5.5))


def max_consonant_run(s: str) -> int:
    runs = _CONSONANTS.findall(s)
    return max((len(r) for r in runs), default=0)


def cv_pattern(s: str) -> str:
    return "".join("V" if c in "aeiou" else "C" if c.isalpha() else "N" if c.isdigit() else "-" for c in s)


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


@lru_cache(maxsize=512)  # two word lists are checked for every name
def _near_keys(s: str) -> frozenset[str]:
    return frozenset(_deletes(s) | {s})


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

    def first(self, s: str) -> str | None:
        """The first entry, in list order, that is inside s."""
        if self.starts.isdisjoint(grams(s, self.k)):
            return None
        return next((w for w in self.words if w in s), None)


_DEL_INDEX: dict[int, tuple] = {}  # id(words) -> (words, index); keyed by identity: hashing a big tuple each call is slow


def deletion_index(words: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    """Map each word and each one-letter deletion of it to the words it came from (symmetric delete)."""
    hit = _DEL_INDEX.get(id(words))
    if hit is not None and hit[0] is words:
        return hit[1]
    idx: dict[str, set[str]] = {}
    for w in words:
        for k in _deletes(w) | {w}:
            idx.setdefault(k, set()).add(w)
    out = {k: tuple(v) for k, v in idx.items()}
    _DEL_INDEX[id(words)] = (words, out)  # holding `words` keeps its id from being reused
    return out


def one_edit_matches(s: str, words: tuple[str, ...]) -> list[str]:
    """Words in `words` within one edit (insert, delete, substitute, swap of neighbours) of s."""
    idx = deletion_index(words)
    found: set[str] = set()
    for k in _near_keys(s):
        if k in idx:
            found.update(idx[k])
    return [w for w in found if w != s and edit_distance_le1(s, w)]


@lru_cache(maxsize=1)
def _common_words() -> tuple[str, ...]:
    return tuple(w for w, z in english().items() if z >= 4.0 and len(w) >= 4)


@lru_cache(maxsize=4096)
def common_neighbours(s: str) -> tuple[str, ...]:
    """Common words (zipf 4+, 4+ letters) one edit from s; cached, as two factors ask for each name."""
    return tuple(sorted(one_edit_matches(s, _common_words())))


def near_word(s: str) -> str | None:
    """A common word one typo away from s (s itself not being a word), e.g. 'insurace' -> 'insurance'."""
    if len(s) < 5 or zipf(s) >= MIN_ZIPF:
        return None
    hits = common_neighbours(s)
    return max(hits, key=zipf) if hits else None
