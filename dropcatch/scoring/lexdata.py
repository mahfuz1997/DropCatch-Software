"""Bundled word resources for the investor parameters (see data/NOTICE.md for sources and licences).

Each table loads once per process, on first use.
"""
from __future__ import annotations

import gzip
from functools import lru_cache

from .ready import table
from .text import DATA, numbers

LANGS = ("de", "fr", "it", "pt", "nl")
# More languages. The second group is not written in the Latin alphabet: its words are spelled the way people type
# them in a domain (namaste, sakura, spasibo, zhongguo).
MORE_LATIN = {"pl": "Polish", "sv": "Swedish", "da": "Danish", "nb": "Norwegian", "fi": "Finnish", "cs": "Czech",
              "sk": "Slovak", "hu": "Hungarian", "ro": "Romanian", "sh": "Croatian/Serbian", "ca": "Catalan",
              "tr": "Turkish", "id": "Indonesian", "ms": "Malay", "fil": "Filipino", "vi": "Vietnamese"}
ROMANISED = {"zh": "Chinese (pinyin)", "ja": "Japanese (romaji)", "ko": "Korean (romanised)", "hi": "Hindi (romanised)",
             "ur": "Urdu (romanised)", "bn": "Bengali (romanised)", "ru": "Russian (romanised)"}
MORE_LANGS = {**MORE_LATIN, **ROMANISED}


_NO_DIGITS = dict.fromkeys(map(ord, "0123456789"))


def _text(name: str) -> str:
    """A packed table in one go: line by line takes twice as long, and every worker process reads them all."""
    return gzip.decompress((DATA / name).read_bytes()).decode("utf-8")


def _lines(name: str) -> list[str]:
    return _text(name).rstrip("\n").split("\n")


@table
def wordnet() -> dict[str, tuple[str, int, str, bool]]:
    """word -> (parts of speech 'anrv', number of senses, lexicographer file of first noun sense, multi-word entry)."""
    out, known = {}, {}  # a few hundred different entries for 143,000 words: each is kept once
    for line in _lines("wordnet.tsv.gz"):
        w, _, rest = line.partition("\t")
        if (entry := known.get(rest)) is None:
            pos, n, lex, phrase = rest.split("\t")
            entry = known[rest] = (pos, int(n), lex, phrase == "1")
        out[w] = entry
    return out


def wn(word: str) -> tuple[str, int, str, bool] | None:
    return wordnet().get(word)


@table
def cmu() -> dict[str, str]:
    """word -> ARPAbet phones of its first pronunciation, with stress digits (0, 1, 2) on vowels."""
    return dict(line.split("\t", 1) for line in _lines("cmudict.tsv.gz"))


@table
def homophones() -> dict[str, tuple[str, ...]]:
    """phones (without stress) -> words pronounced that way."""
    idx: dict[str, list[str]] = {}
    for w, ph in cmu().items():
        idx.setdefault(ph.translate(_NO_DIGITS), []).append(w)
    return {k: tuple(v) for k, v in idx.items() if len(v) > 1}


@table
def valence() -> dict[str, float]:
    out = {}
    with open(DATA / "valence.tsv", encoding="utf-8") as f:
        for line in f:
            w, _, v = line.rstrip("\n").partition("\t")
            out[w] = float(v)
    return out


_FOREIGN = {lang: table(lambda lang=lang: numbers(_text(f"words_{lang}.tsv.gz")), f"lexdata.foreign {lang}") for lang in LANGS}


def foreign(lang: str) -> dict[str, float]:
    """word (folded to ASCII) -> Zipf frequency, for de/fr/it/pt/nl."""
    return _FOREIGN[lang]()


def read_words(lang: str):
    """(word, Zipf frequency, inflected form) of one of MORE_LANGS."""
    with gzip.open(DATA / f"words_{lang}.tsv.gz", "rt", encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            yield p[0], float(p[1]), len(p) > 2


@lru_cache(maxsize=1)
def bad_foreign() -> frozenset[str]:
    return frozenset((DATA / "bad_foreign.txt").read_text(encoding="utf-8").split())


@table
def common_suffixes() -> frozenset[str]:
    """Endings (4-6 letters) of common English words of 6+ letters: the second half of a blend (groupon)."""
    from .text import english
    out = set()
    for w, z in english().items():
        if z >= 3.8 and len(w) >= 6 and w.isalpha():
            for k in (4, 5, 6):
                if len(w) > k:
                    out.add(w[-k:])
    return frozenset(out)


@table
def common_prefixes() -> frozenset[str]:
    """Starts (5-7 letters) of common English words, to spot arbitrary truncations (insura)."""
    from .text import english
    out = set()
    for w, z in english().items():
        if z >= 3.8 and len(w) >= 7 and w.isalpha():
            for k in (5, 6, 7):
                if len(w) > k:
                    out.add(w[:k])
    return frozenset(out)
