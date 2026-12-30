"""Dictionary-word domains: names that are one real word (harbor.com, lantern.net) or two real words joined
(bluefox.com, smartlane.com), in English or in one of 29 other languages.

It is the same scan as City + service (geo.GeoService: the daily drop lists, GoDaddy and Dynadot closeouts and
GoDaddy's expired auctions, or a list you paste), with a different matcher:

* English words are WordNet dictionary entries (base forms). Names of cities, countries and states that are only
  nouns (london, aachen) are left out.
* Other languages use the bundled wordfreq lists (common words, Zipf 3+), without words that are also English.
  Those are frequency lists rather than dictionaries, so a few names and loan words get through.
* Chinese, Japanese, Korean, Hindi, Urdu, Bengali and Russian words are matched in the Latin spelling people type
  (nihao, sakura, namaste). Short words and pairs in the added languages must be more common to count, because random
  letters are often a rare word somewhere.
* Plurals, -ing forms and past forms (gardens, wedding <- wed, baked <- bake) are found but marked, and hidden
  unless you show them. So are other English word forms that are not dictionary entries.
* Two-word names need both words to be common (Zipf 3+ in English, 3.3+ elsewhere) and from the same language.

Each match gets a word value (0-100): one English word ranks highest, then common words, short names and .com.
"""
from __future__ import annotations

from pathlib import Path
import json
import logging
import re
import threading
from functools import lru_cache

from .geo import DEFAULTS as GEO_DEFAULTS, FIND_SOURCES, GeoService
from .scoring import lexdata as X
from .scoring import lexicon as L
from .scoring import ready
from .scoring import text as T

log = logging.getLogger("dropcatch.words")

LANGS = {"en": "English", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian", "pt": "Portuguese",
         "nl": "Dutch", **X.MORE_LANGS}
DEFAULTS = {**GEO_DEFAULTS, "hour_utc": 17, "langs": {k: True for k in LANGS}, "two_words": True}
MIN_SINGLE = 3          # letters in a one-word name
MIN_PART = 3            # letters in each word of a two-word name
EN_PART_ZIPF = 3.0      # both words of an English two-word name are at least this common
FOREIGN_ZIPF = 3.0      # a foreign word counts at this frequency or more
FOREIGN_PART_ZIPF = 3.3
MORE_SHORT_ZIPF = 4.6   # a word of 3 or 4 letters in an added language
MORE_PART = 4           # letters in each word of a two-word name in an added language
MORE_PART_ZIPF = 4.0
MAX_LEN = 18
SCORE_AT_MOST = 40_000  # only the best this many matches (by word value) get the full score
_BLOCK = L.PROFANITY | L.ADULT
# Grammar words are in the dictionary but are not names: "then", "have", "after".
STOP = L.FUNCTION_WORDS | {
    "have", "has", "had", "having", "then", "than", "also", "just", "very", "been", "being", "does", "doing", "done",
    "did", "was", "were", "are", "is", "am", "would", "could", "should", "shall", "might", "must", "will", "can",
    "may", "whom", "whose", "which", "what", "who", "when", "where", "why", "how", "this", "that", "these", "those",
    "there", "here", "their", "theirs", "they", "them", "you", "your", "yours", "she", "her", "hers", "him", "his",
    "its", "our", "ours", "mine", "myself", "after", "before", "since", "until", "while", "though", "although",
    "because", "unless", "whether", "either", "neither", "nor", "yet", "too", "not", "off", "out", "upon", "onto",
    "into", "unto", "via", "per", "amid", "among", "about", "above", "below", "under", "over", "again", "ever",
    "never", "always", "often", "soon", "already", "almost", "quite", "rather", "really", "such", "much", "many",
    "more", "most", "less", "least", "some", "any", "each", "every", "other", "another", "same", "own", "both",
    "few", "several", "only", "even", "still", "else", "thus", "hence", "therefore", "however", "indeed", "anyway"}
# Irregular past forms ("made" from make): marked like the -ed forms. Words that are also common nouns or
# adjectives in their own right (found, saw, left, rose, ground, bound) are not listed.
IRREGULAR_PAST = {
    "made", "went", "gone", "came", "took", "taken", "gave", "given", "said", "told", "sold", "bought", "brought",
    "thought", "caught", "taught", "fought", "sought", "ran", "began", "begun", "drank", "drove", "driven", "ate",
    "eaten", "fell", "fallen", "felt", "flew", "flown", "forgot", "forgotten", "froze", "got", "gotten", "grew",
    "grown", "hid", "hidden", "held", "kept", "knew", "known", "laid", "led", "lent", "lost", "meant", "met",
    "paid", "rode", "ridden", "rang", "rung", "risen", "sang", "sung", "sank", "sunk", "sat", "seen", "sent",
    "shook", "shone", "showed", "shown", "slept", "spent", "spoke", "spoken", "stood", "stole", "stolen", "struck",
    "stuck", "swam", "swum", "swore", "sworn", "threw", "thrown", "understood", "woke", "woken", "wore", "worn",
    "won", "wrote", "written", "built", "burnt", "dealt", "dreamt", "dug", "fled", "hung", "lit", "slid", "spun",
    "spat", "sped", "sprang", "stung", "stank", "strode", "swept", "swung", "tore", "torn", "wept", "chose",
    "chosen", "broke", "broken", "bit", "bitten", "blew", "blown", "drew", "drawn", "forbade", "forgave",
    "forgiven", "hurt", "mistook", "overcame", "rid", "shrank", "slung", "strung", "thrust", "trod", "withdrew"}


def _place_names() -> set[str]:
    return set(T.cities()) | T.places()


def _verb_form(w: str, verbs: set) -> bool:
    """An -ing or past (-ed) form of a verb: wedding <- wed, making <- make, baked <- bake, stopped <- stop,
    carried <- carry."""
    for end in ("ing", "ed"):
        if len(w) > len(end) + 2 and w.endswith(end):
            st = w[:-len(end)]
            if st in verbs or st + "e" in verbs or (len(st) > 2 and st[-1] == st[-2] and st[:-1] in verbs):
                return True
            if end == "ed" and st.endswith("i") and st[:-1] + "y" in verbs:
                return True
    return len(w) > 4 and w.endswith("d") and w[:-1].endswith("e") and w[:-1] in verbs  # agreed <- agree


def _inflected(w: str, nouns: set, verbs: set) -> bool:
    """A plural (gardens, boxes, cities), -ing or past form of another English word."""
    if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
        if w[:-1] in nouns or w[:-1] in verbs or (w.endswith("es") and w[:-2] in nouns | verbs) \
                or (w.endswith("ies") and w[:-3] + "y" in nouns):
            return True
    return _verb_form(w, verbs)


def _foreign_inflected(w: str, base: dict, lang: str) -> bool:
    """Common plural endings: -s/-es (Spanish, Portuguese, French, Dutch), -en/-er/-n (German, Dutch),
    -i/-e for -o/-a (Italian), and past participles (-ado/-ido, -é, -ato/-ito, ge-...-t/-d)."""
    if len(w) <= 4:
        return False
    if lang in ("es", "pt", "fr", "nl") and w.endswith("s") and (w[:-1] in base or (w.endswith("es") and w[:-2] in base)):
        return True
    if lang in ("de", "nl") and ((w.endswith(("en", "er")) and len(w) > 6 and w[:-2] in base)
                                 or (w.endswith("n") and w[-2] == "e" and w[:-1] in base)):
        return True
    if lang == "it" and ((w.endswith("i") and (w[:-1] + "o" in base or w[:-1] + "e" in base))
                         or (w.endswith("e") and w[:-1] + "a" in base)):
        return True
    if lang in ("es", "pt") and w.endswith(("ado", "ido", "ada", "ida")) and (w[:-3] + "ar" in base or w[:-3] + "er" in base or w[:-3] + "ir" in base):
        return True
    if lang == "it" and w.endswith(("ato", "ito", "uto")) and (w[:-3] + "are" in base or w[:-3] + "ire" in base or w[:-3] + "ere" in base):
        return True
    if lang == "fr" and w.endswith("e") and w[:-1] + "er" in base:  # folded "é": aime <- aimer
        return True
    return lang in ("de", "nl") and w.startswith("ge") and w.endswith(("t", "d")) and len(w) > 6 \
        and (w[2:-1] + "en" in base or w[2:-2] + "en" in base)


_LEXICON = threading.Lock()


def lexicon() -> dict[str, dict[str, tuple[float, bool]]]:
    """The word lists, built once: a second request waits for the first instead of building them again."""
    with _LEXICON:
        return _lexicon()


@lru_cache(maxsize=1)
def _lexicon() -> dict[str, dict[str, tuple[float, bool]]]:
    return ready.kept("words", _made)


def _made() -> dict[str, dict[str, tuple[float, bool]]]:
    """language -> word -> (Zipf frequency, plural or -ing form)."""
    en_freq = T.english()
    wn = X.wordnet()
    names = _place_names()
    en: dict[str, tuple[float, bool]] = {}
    nouns = {w for w, v in wn.items() if not v[3] and "n" in v[0]}
    verbs = {w for w, v in wn.items() if not v[3] and "v" in v[0]}
    for w, (pos, _senses, _lex, multi) in wn.items():
        if multi or not w.isalpha() or not w.isascii() or len(w) < MIN_PART or w in _BLOCK:
            continue
        if pos == "n" and w in names:
            continue  # london, aachen: a place, not a word
        if w in STOP or (_ROMAN.match(w) and en_freq.get(w, 0.0) < 3.0):
            continue  # grammar words; roman numerals (xxiii), but not "mix" or "civil"
        en[w] = (en_freq.get(w, 0.0), w in IRREGULAR_PAST or _inflected(w, nouns, verbs))
    # English word forms that are not dictionary entries (gardens, baked): marked so they are hidden, and never
    # read as two foreign words ("gard" + "ens").
    for w, z in en_freq.items():
        if w not in en and z >= 2.5 and w.isalpha() and len(w) >= MIN_PART and w not in _BLOCK and w not in STOP \
                and w not in names and (w in IRREGULAR_PAST or _inflected(w, nouns, verbs)):
            en[w] = (z, True)
    out = {"en": en}
    english_like = set(en) | {w for w, z in en_freq.items() if z >= 3.0}
    bad = X.bad_foreign() | _BLOCK
    for lang in LANGS:
        if lang == "en" or lang in X.MORE_LANGS:
            continue
        src = T.spanish() if lang == "es" else X.foreign(lang)
        words = {w: z for w, z in src.items() if z >= FOREIGN_ZIPF and w.isalpha() and w.isascii()
                 and len(w) >= MIN_PART and w not in english_like and w not in bad and w not in names
                 and not _ROMAN.match(w)}
        out[lang] = {w: (z, _foreign_inflected(w, src, lang)) for w, z in words.items()}
    seen: dict[str, int] = {}
    more = {}
    for lang in X.MORE_LANGS:
        more[lang] = {w: _pair(z, infl) for w, z, infl in X.read_words(lang)
                      if w not in english_like and w not in bad and w not in names and w not in STOP and not _ROMAN.match(w)
                      and (len(w) > 4 or (len(w) > (3 if lang in X.ROMANISED else 2) and z >= MORE_SHORT_ZIPF))}
        for w in more[lang]:
            seen[w] = seen.get(w, 0) + 1
    # The same word in many unrelated languages that English also knows is nearly always a name (merkel, netflix).
    global_names = {w for w, n in seen.items() if n >= 7 and en_freq.get(w, 0.0) >= 2.0}
    for lang, words in more.items():
        out[lang] = {w: v for w, v in words.items() if w not in global_names}
    return out


@lru_cache(maxsize=None)
def _pair(z: float, infl: bool) -> tuple[float, bool]:
    return z, infl  # shared, so half a million words stay small in memory


_ROMAN = re.compile(r"^m{0,4}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$")


@lru_cache(maxsize=1)
def en_pos() -> dict[str, str]:
    """English word -> WordNet parts of speech ('n' noun, 'v' verb, 'a' adjective, 'r' adverb)."""
    return {w: v[0] for w, v in X.wordnet().items() if not v[3]}


def _en_pair_ok(a: str, b: str, lex: dict) -> bool:
    """An English two-word name reads as a name: a noun at the end (fox, lane, guy), and a noun or adjective
    first (blue fox, tax guy). "casual owe" ends in a verb. WordNet lists no main part of speech, so a word that
    can be a noun (put, wish) still passes."""
    pos = en_pos()
    pa, pb = pos.get(a), pos.get(b)
    if pb is None:
        return lex[b][1]  # a plural of a noun (gardens): kept, marked
    return "n" in pb and (pa is None or "n" in pa or "a" in pa)


TLD_POINTS = {"com": 12, "net": 0, "org": 0, "co": 0, "io": 0, "ai": 0, "app": 0}
CC_POINTS, OTHER_POINTS, UNDER_POINTS = -8, -22, -30


def tld_points(tld: str) -> int:
    """.com first; two-letter country extensions; other new extensions (.futbol, .immobilien) much lower; a name
    under someone else's domain (closet.in.net, name.uk.com) lowest."""
    if "." in tld:
        return UNDER_POINTS
    return TLD_POINTS.get(tld, CC_POINTS if len(tld) == 2 else OTHER_POINTS)


def word_value(m: dict, domain: str) -> int:
    """0-100: how much the word itself is worth as a name, before the general score. Only a common one-word
    English .com reaches 100."""
    sld, _, tld = domain.partition(".")
    words, z, n = m["words"], m["zipf"], len(sld.replace("-", ""))
    single, en = len(words) == 1, m["lang"] == "en"
    v = (60 if en else 45) if single else (40 if en else 28)
    v += max(0.0, min(20.0, (z - 2.0) * 5)) if single else max(0.0, min(16.0, (z - 3.0) * 8))
    if not single and en:
        v += 10 if T.phrase(*words) > 0 else 0  # a phrase people already say: "poor job", "smart home"
    v += 8 if n <= 5 else 4 if n <= 7 else 0 if n <= 10 else -6 if n <= 13 else -12
    v += tld_points(tld)
    if "-" in sld:
        v -= 10
    if m["inflected"]:
        v -= 10
    return int(max(1, min(100, round(v))))


class WordIndex:
    def __init__(self, langs: dict[str, bool], two_words: bool):
        lex = lexicon()
        self.langs = [k for k in LANGS if langs.get(k, True)]
        self.lex = {k: lex[k] for k in self.langs}
        self.two_words = two_words
        # the added languages are looked up together, so 23 more languages cost little time
        self.main = [k for k in self.langs if k not in X.MORE_LANGS]
        self.single: dict[str, tuple[str, tuple[float, bool]]] = {}
        self.parts: dict[str, dict[str, tuple[float, bool]]] = {}
        for k in self.langs:
            if k in X.MORE_LANGS:
                for w, v in self.lex[k].items():
                    if w not in self.single or v[0] > self.single[w][1][0]:
                        self.single[w] = (k, v)
                    if two_words and v[0] >= MORE_PART_ZIPF and len(w) >= MORE_PART:
                        self.parts.setdefault(w, {})[k] = v

    def _two(self, s: str, words: dict, min_z: float, cut: int = -1, en: bool = False) -> tuple | None:
        best = None
        for i in ([cut] if cut >= 0 else range(MIN_PART, len(s) - MIN_PART + 1)):
            a, b = words.get(s[:i]), words.get(s[i:])
            if a and b and a[0] >= min_z and b[0] >= min_z and (not en or _en_pair_ok(s[:i], s[i:], words)):
                key = min(a[0], b[0])
                if best is None or key > best[0]:
                    best = (key, (s[:i], s[i:]), a[1] or b[1])
        return best

    def match(self, sld: str) -> dict | None:
        raw = sld.lower()
        s = raw.replace("-", "")
        if not s.isalpha() or not MIN_SINGLE <= len(s) <= MAX_LEN or raw.count("-") > 1:
            return None
        cut = raw.find("-")  # a hyphen may only sit between two words: blue-fox, not educa-te
        # one word: English first, then the language where the word is most common
        hits = [(lang, self.lex[lang][s]) for lang in self.main if s in self.lex[lang]] if cut < 0 else []
        if cut < 0 and s in self.single:
            hits.append(self.single[s])
        if hits:
            lang, (z, infl) = next((h for h in hits if h[0] == "en"), max(hits, key=lambda h: h[1][0]))
            if lang in X.MORE_LANGS and self.two_words and "en" in self.lex:
                got = self._two(s, self.lex["en"], 4.0, cut, True)  # two common English words beat a rarer foreign one
                if got and got[0] > z:
                    return self._pair_hit(got, "en")
            return {"word": s, "words": [s], "lang": lang, "zipf": round(z, 2), "inflected": infl, "wkind": "one word"}
        if not self.two_words or len(s) < 2 * MIN_PART:
            return None
        for lang in self.main:
            if (got := self._two(s, self.lex[lang], EN_PART_ZIPF if lang == "en" else FOREIGN_PART_ZIPF, cut, lang == "en")):
                return self._pair_hit(got, lang)
        more = None
        for i in ([cut] if cut >= 0 else range(MORE_PART, len(s) - MORE_PART + 1)):
            a, b = self.parts.get(s[:i]), self.parts.get(s[i:])
            for lang in (a.keys() & b.keys() if a and b else ()):
                key = min(a[lang][0], b[lang][0])
                if more is None or (key, lang) > (more[0][0], more[1]):
                    more = ((key, (s[:i], s[i:]), a[lang][1] or b[lang][1]), lang)
        return self._pair_hit(*more) if more else None

    @staticmethod
    def _pair_hit(got: tuple, lang: str) -> dict:
        z, parts, infl = got
        return {"word": " ".join(parts), "words": list(parts), "lang": lang, "zipf": round(z, 2),
                "inflected": infl, "wkind": "two words"}


class WordService(GeoService):
    CONFIG_KEY, STATE_KEY = "words", "words_state"
    VALUE, HIT = "wv", "word"
    LABEL = "dictionary word"

    def config(self) -> dict:
        cfg = {**DEFAULTS, **(self.db.setting(self.CONFIG_KEY) or {})}
        cfg["sources"] = {**DEFAULTS["sources"], **(cfg.get("sources") or {})}
        cfg["langs"] = {**DEFAULTS["langs"], **(cfg.get("langs") or {})}
        return cfg

    def save_config(self, body: dict) -> dict:
        body = dict(body)
        langs, two = body.pop("langs", None), body.pop("two_words", None)
        super().save_config(body)
        cfg = self.config()
        if isinstance(langs, dict):
            cfg["langs"].update({k: bool(v) for k, v in langs.items() if k in LANGS})
            if not any(cfg["langs"].values()):
                raise ValueError("keep at least one language on")
        if two is not None:
            cfg["two_words"] = bool(two)
        self.db.set_setting(self.CONFIG_KEY, cfg)
        self.changed()
        return cfg

    def index(self) -> WordIndex:  # type: ignore[override]
        now = self._index
        if now is None:
            cfg = self.config()
            now = self._index = WordIndex(cfg["langs"], cfg["two_words"])
        return now

    def carried(self) -> tuple:
        cfg = self.config()
        return cfg["langs"], cfg["two_words"]

    @classmethod
    def stand_in(cls, what: tuple) -> "WordService":
        return super().stand_in(WordIndex(*what))

    def hit(self, domain: str) -> dict | None:
        m = self.index().match(domain.partition(".")[0])
        return {**m, "wv": word_value(m, domain)} if m else None

    def _forget(self) -> None:
        _lexicon.cache_clear()
        _pair.cache_clear()

    _counts = None

    def lists_summary(self) -> dict:
        if self._counts is None:  # counted ahead of time (tests/test_words.py keeps it true): reading the lists takes seconds
            type(self)._counts = {"languages": json.loads((Path(__file__).parent / "scoring" / "data" / "word_counts.json").read_text(encoding="utf-8"))}
        return self._counts

    def _score(self, found: dict[str, dict], keep: int) -> list[dict]:
        if len(found) > SCORE_AT_MOST:  # two-word names are plentiful: score the best by word value
            best = sorted(found, key=lambda d: -found[d]["wv"])[:SCORE_AT_MOST]
            found = {d: found[d] for d in best}
        return super()._score(found, keep)


__all__ = ["WordService", "WordIndex", "LANGS", "FIND_SOURCES", "word_value", "lexicon"]
