"""Two more finders over the same daily lists: short names (3 letters, 4 letters, numbers) and made-up brand names.

The scan is the one City + service and Dictionary words use (geo.GeoService); only what counts as a match differs.
"""
from __future__ import annotations

import re
from functools import lru_cache

from .geo import DEFAULTS as GEO_DEFAULTS, GeoService
from .scoring import lexicon as L
from .scoring import text as T

SCORE_AT_MOST = 40_000  # only the best this many matches get the full score
MAIN = ("net", "org", "io", "ai", "co", "app", "dev")


def _tld_share(tld: str) -> float:
    """What is left of a name's worth outside .com."""
    return 1.0 if tld == "com" else 0.6 if tld in MAIN else 0.45 if len(tld) == 2 else 0.2 if "." in tld else 0.3


class KindService(GeoService):
    OPTIONS: dict[str, str] = {}

    def config(self) -> dict:
        cfg = {**GEO_DEFAULTS, "hour_utc": 17, "kinds": {}, **(self.db.setting(self.CONFIG_KEY) or {})}
        cfg["sources"] = {**GEO_DEFAULTS["sources"], **(cfg.get("sources") or {})}
        cfg["kinds"] = {**dict.fromkeys(self.OPTIONS, True), **{k: bool(v) for k, v in (cfg.get("kinds") or {}).items() if k in self.OPTIONS}}
        return cfg

    def save_config(self, body: dict) -> dict:
        body = dict(body)
        kinds = body.pop("kinds", None)
        super().save_config(body)
        cfg = self.config()
        if isinstance(kinds, dict):
            cfg["kinds"].update({k: bool(v) for k, v in kinds.items() if k in self.OPTIONS})
            if not any(cfg["kinds"].values()):
                raise ValueError("keep at least one kind on")
        self.db.set_setting(self.CONFIG_KEY, cfg)
        self.changed()
        return cfg

    def _on(self) -> set[str]:
        now = self._index
        if now is None:
            now = self._index = {k for k, v in self.config()["kinds"].items() if v}  # type: ignore[assignment]
        return now  # type: ignore[return-value]

    def carried(self) -> set[str]:
        return self._on()

    def lists_summary(self) -> dict:
        return {"kinds": self.OPTIONS}

    def match(self, sld: str, tld: str) -> dict | None:
        raise NotImplementedError

    def hit(self, domain: str) -> dict | None:
        m = self.match(*domain.partition(".")[::2])
        return m if m and m["nkind"] in self._on() else None

    def _score(self, found: dict[str, dict], keep: int) -> list[dict]:
        if len(found) > SCORE_AT_MOST:
            found = {d: found[d] for d in sorted(found, key=lambda d: -found[d][self.VALUE])[:SCORE_AT_MOST]}
        return super()._score(found, keep)


# --------------------------------------------------------------------------- short names

_GOOD, _WEAK = L.WESTERN_PREMIUM, set("qxzjv")


@lru_cache(maxsize=1)
def _known() -> frozenset[str]:
    return frozenset(w for w, z in T.english().items() if 3 <= len(w) <= 4 and z >= 3.5)


def short_value(sld: str) -> tuple[str, str, float] | None:
    """(kind, pattern in words, 0-100 worth in .com) of a name of up to 4 letters or 5 numbers."""
    n = len(sld)
    if sld.isdigit():
        if not 2 <= n <= 5:
            return None
        v = {2: 100, 3: 96, 4: 84, 5: 50}[n]
        same = len(set(sld))
        v += 10 if same == 1 else 5 if same == 2 else 0
        v += 5 if sld == sld[::-1] else 0
        v += 3 * sum(sld.count(c) for c in "8") - 5 * ("4" in sld) - 4 * (sld[0] == "0")
        return "numbers", f"{n} numbers", v
    if not sld.isalnum() or not sld.isascii():
        return None
    if sld.isalpha():
        if not 2 <= n <= 4:
            return None
        cv = T.cv_pattern(sld)
        weak = sum(c in _WEAK for c in sld)
        if n == 2:
            return "letters3", "2 letters", 100
        if n == 3:
            v = 90 + (6 if all(c in _GOOD for c in sld) else 0) - 5 * weak
            v += 5 if len(set(sld)) < 3 else 0
            v += 5 if cv in ("CVC", "VCV") else 0
            return "letters3", "3 letters", v + (8 if sld in _known() else 0)
        chips = all(c in L.CHINESE_PREMIUM for c in sld)
        v = 80 if cv == "CVCV" else 66 if cv == "VCVC" else 60 if chips else 48
        v += (6 if all(c in _GOOD for c in sld) else 0) - (0 if chips else 5 * weak)
        v += 8 if len(set(sld)) <= 2 else 0
        v += 6 if cv in ("CVCC", "CVVC", "CCVC") and T.pronounceability(sld) >= .55 else 0
        return "letters4", "4 letters, easy to say" if cv in ("CVCV", "VCVC") else "4 letters", v + (22 if sld in _known() else 0)
    if n > 3:
        return None
    v = 78 if n == 2 else 40
    return "mixed", "letters and numbers", v + (4 if len(set(sld)) < n else 0) - 5 * sum(c in "0o1li" for c in sld)


class ShortService(KindService):
    CONFIG_KEY, STATE_KEY = "short", "short_state"
    VALUE, HIT = "sv", "short"
    LABEL = "short name"
    OPTIONS = {"letters3": "2 and 3 letters", "letters4": "4 letters", "numbers": "Numbers", "mixed": "Letters and numbers"}

    def match(self, sld, tld):
        if len(sld) > 5 or not (got := short_value(sld)):
            return None
        kind, text, v = got
        return {"short": text, "nkind": kind, "sv": int(max(1, min(100, round(v * _tld_share(tld)))))}


# --------------------------------------------------------------------------- made-up brand names

_OK = re.compile(r"(?!.*([a-z])\1\1)(?!.*[^aeiouy]{4})(?!.*[aeiou]{4})[a-z]{4,10}")
_HARD = re.compile(r"[^aeiouy]{3}")                       # three consonants: fine only in familiar groups
_SOFT3 = re.compile(r"str|spr|scr|spl|ntr|ndr|mpl|nst|ngl|ctr|ltr|rtr|mbr|ngr|nch|tch|rch|lth|rst|nks|cks")
_ODD = re.compile(r"q(?!u)|[jqvwx]$|^x[^aeiou]|^[^aeiouy]{3}|^[nmlr][^aeiouy]|(..)\1|ii|uu|aa|yy|wv|vw|jx|zx|xz|vq|kq|qk|hj|jh|wq|bk|pk|gk|fk|dk$|tl$|dl$|mt|bn$")
_ENDS = ("a", "o", "y", "i", "ia", "io", "ora", "ova", "ara", "ix", "ex", "ly", "fy", "en", "on", "er", "um", "is", "us", "el", "al")
_BAD = T.Inside((*sorted(w for w in L.PROFANITY | L.ADULT | L.NEGATIVE if len(w) >= 4), "sex", "xxx", "fag", "cum"))


@lru_cache(maxsize=1)
def _taken_words() -> frozenset[str]:
    """Real words and names in any language the app knows: not made up."""
    from .words import lexicon
    out = set(T.english()) | set(T.cities()) | T.places()
    for words in lexicon().values():
        out.update(words)
    return frozenset(out)


def _ease(s: str) -> float:
    """0-1: how readily it is said, from the letter groups of English and of listed companies' coined names."""
    from .scoring.fit.coined import B2
    pairs = sum(p := B2(s)) / len(p)
    return max(0.0, min(1.0, .6 * T.pronounceability(s) + .4 * (pairs + 3.4) / 1.1))


def brand_value(s: str) -> tuple[str, int, float] | None:
    """(kind, syllables, 0-100 worth in .com) of an invented name, or None."""
    if not _OK.fullmatch(s) or _ODD.search(s):
        return None
    vowels = sum(c in "aeiou" for c in s)
    if not .28 <= vowels / len(s) <= .7 or (_HARD.search(s) and not _SOFT3.search(s)):
        return None
    syl = T.syllables(s)
    if not 2 <= syl <= 4 or s in _taken_words() or (s[-1] == "s" and s[:-1] in _taken_words()):
        return None
    if (ease := _ease(s)) < .5 or _BAD.first(s):
        return None
    words = T.segment(s)
    if words and (len(words) < 2 or min(map(len, words)) >= 3):
        return None  # two real words: that is the Dictionary words tab
    base = len(s) >= 6 and any(s[:n] in _known_starts() for n in range(4, min(8, len(s) - 1)))
    if not base and any(s[-n:] in _known_starts() for n in range(4, min(8, len(s)))):
        return None  # a word with something stuck in front of it: licsoleads
    v = 20 + 50 * (ease - .5) / .5
    v += {4: 16, 5: 16, 6: 14, 7: 10, 8: 4, 9: -4, 10: -12}[len(s)]
    v += 8 if syl == 2 else 5 if syl == 3 else 0
    v += 6 if s.endswith(_ENDS) else 0
    v += 5 if base else 0
    if v < 45:
        return None
    return "blend" if base else "coined", syl, v


@lru_cache(maxsize=1)
def _known_starts() -> frozenset[str]:
    """Common words a brand is often built on: shop-ify, cloud-era, brand-ora."""
    return frozenset(w for w, z in T.english().items() if 4 <= len(w) <= 7 and z >= 4.6 and w.isalpha() and w not in L.FUNCTION_WORDS)


class BrandService(KindService):
    CONFIG_KEY, STATE_KEY = "brands", "brands_state"
    VALUE, HIT = "bv", "brand"
    LABEL = "brand name"
    OPTIONS = {"coined": "Invented", "blend": "Built on a word"}

    def _forget(self) -> None:
        from .words import WordService
        _taken_words.cache_clear()
        WordService._forget(self)

    def match(self, sld, tld):
        if not 4 <= len(sld) <= 10 or not (got := brand_value(sld)):
            return None
        kind, syl, v = got
        return {"brand": sld.capitalize(), "syllables": syl, "nkind": kind, "bv": int(max(1, min(100, round(v * _tld_share(tld)))))}


__all__ = ["ShortService", "BrandService", "short_value", "brand_value"]
