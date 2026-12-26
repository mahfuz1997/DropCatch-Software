"""The parameter catalogue: every signal DropCatch uses to judge a domain, and how it's measured.

Each factor belongs to a pillar (what part of the score it feeds) and has a kind:
  auto    computed from the name itself, offline
  lookup  needs a free registry (RDAP) lookup
  import  needs a number you import from another tool (backlinks, search volume, sales...)
  manual  a check you do yourself; listed so nothing is forgotten, never scored
Points are the default contribution; the weight you set in the app multiplies them.

A list has up to a million names, and most rules have nothing to say about most of them. So a rule tells when it can have
something to say, and is only called then (engine.Rules; tests/test_marks.py checks every mark against the rule itself):
  kinds   only about these kinds of name
  on      only when one of these words is among the words of the name, or is the whole name
  inside  the same, or when one of them with five letters or more sits anywhere in the name
  same    the same about every name of an extension
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Collection

from . import lexicon as L
from . import local, synergy
from . import text as T
from .lexdata import wn

# Share of the 0-100 name score each pillar carries. Meaning matters most to investors.
PILLAR_WEIGHTS = {"extension": 20, "length": 10, "words": 35, "brand": 10}

PILLARS = {  # name: (cap in factor points, label)
    "extension": (20, "Extension"),
    "length": (15, "Length & shape"),
    "words": (25, "Words & meaning"),
    "brand": (15, "Brandability"),
    "market": (25, "Market signals"),  # added on top, not weighted
    "econ": (1, "Sales & economics"),  # added on top, from imported sales history: mostly penalties (see engine)
    "signals": (10, "Investor signals"),  # added on top, with less room near the top of the scale
    "fit": (8, "Company & brand fit"),  # would a company choose it? added on top the same way
    "demand": (6, "Buyer demand"),  # do buyers bid on names like it? added on top the same way
    "risk": (0, "Risks"),
    "info": (0, "Notes"),
}


@dataclass
class Ctx:
    domain: str
    sld: str
    tld: str
    letters: str                       # sld without hyphens/digits
    words: list[str]                   # recognised words (empty if none)
    kind: str                          # numeric | short | word | words | brandable | mixed | idn | junk
    lookup: dict = field(default_factory=dict)   # RDAP facts: age_years, registrar, ns, statuses, taken_tlds...
    metrics: dict = field(default_factory=dict)  # imported numbers: backlinks, search_volume, cpc, ...
    cache: dict = field(default_factory=dict)
    sales: object = None                          # SalesStats you imported, or None
    sold: object = None                           # SoldWords with the sales of your own reports in them, or None

    @property
    def tld_info(self) -> dict:
        info = L.TLDS.get(self.tld)
        if info:
            return info
        return {**L.OTHER_TLD, "pts": L.CCTLD_HINT + 2} if len(self.tld) == 2 else L.OTHER_TLD

    @property
    def is_letters(self) -> bool:
        return self.kind in ("short", "word", "words", "brandable")

    def industries(self) -> list[tuple[str, int, str]]:
        out = self.cache.get("industries")
        if out is None:
            out = self.cache["industries"] = [(name, tier, w) for w in self.words for name, tier in _TRADES.get(w, ())]
        return out


_TRADES: dict[str, list[tuple[str, int]]] = {}  # word -> the industries it belongs to
for _name, (_tier, _words) in L.INDUSTRIES.items():
    for _w in _words:
        _TRADES.setdefault(_w, []).append((_name, _tier))


Result = tuple[float, str] | None


@dataclass
class Factor:
    id: str
    category: str
    pillar: str
    name: str
    description: str
    kind: str
    points: str                      # human summary of the points it gives
    source: str                      # where the idea comes from (see docs/domain-scoring.md)
    fn: Callable[[Ctx], Result] | None = None
    twin: str = ""                   # parameters that reward the same idea share a name here: only the strongest counts
    kinds: frozenset | None = None   # the kinds of name it can say something about (None: any)
    on: Collection | Callable | None = None      # the words that set it off, or a function that gives them
    inside: Collection | Callable | None = None  # ... or that do so from anywhere in the name
    same: bool = False               # it says the same about every name of an extension
    quick: Callable[[Ctx], bool] | None = None   # does it have something to say? For lists, while its weight is 0


FACTORS: list[Factor] = []

# Factors that start at weight 0: they still run and show their note in a name's breakdown (typical price, sales
# depth...), but add no points unless you raise the weight on the Rules page. Checked on 18 Dec 2026 against real
# GoDaddy bids (1.1M names, plus a forward test on names that drew their first bids a day later): at an equal score
# without sales data, names these factors lifted drew no more bids than names they didn't (0.6x to 1.0x), so with
# NameBio imported they crowded weak names into 90+ (534 names at 90+ vs 161 without sales data, half as many with
# bids). Comparable sales, sell-through, break-even, yearly value and end-user extensions did predict bids and
# keep their full weight.
_OFF = {f: 0.0 for f in (
    "imp_keyword_sales", "imp_extension_sales", "sal_kw_sell_through", "sal_typical_price", "sal_depth", "sal_record",
    "sal_position_fit", "sal_variant_ratio", "sal_dispersion", "sal_buyer_breadth", "sal_upper_tail", "eco_price",
    "eco_bin_band", "eco_liquidation", "eco_payback", "eco_lease_to_own", "appraisal_model_gap")}

# Weights found in the December 2026 review: one set for four independent tests (which expiring names drew bids, which
# deleted names were caught, which names were reported sold to end users 2012-2026, which names companies carry), each
# against names that did not. Weights learned on one half of 69,709 .com names ranked the other half better in all four
# tests; they are pulled towards 1, so only parameters with much evidence moved. The level is held: as many expiring
# names reach 50, 62 and 70 as before. Not touched: extensions, numbers, short letters, cities, languages, sales figures
# and risks.
DEFAULT_WEIGHTS: dict[str, float] = {
    **json.loads((T.DATA / "default_weights.json").read_text(encoding="utf-8")), **_OFF}
# Raise this when the rules or weights above change: what the daily learning found out was a correction to the old ones.
RULES = 2


def default_weight(fid: str) -> float:
    return DEFAULT_WEIGHTS.get(fid, 1.0)


def factor(id, category, pillar, name, description, points, source, kind="auto", kinds="", on=None, inside=None, same=False, quick=None):
    def wrap(fn):
        FACTORS.append(Factor(id, category, pillar, name, description, kind, points, source, fn, "",
                              frozenset(kinds.split()) or None, on, inside, same, quick))
        return fn
    return wrap


def manual(id, category, name, description, source):
    FACTORS.append(Factor(id, category, "info", name, description, "manual", "not scored: check it yourself", source))


def _pts(table: list[tuple[float, float]], value: float) -> float:
    """First points value whose threshold `value` reaches, in a descending threshold table."""
    for threshold, pts in table:
        if value >= threshold:
            return pts
    return 0.0


def shape(c) -> str:
    """The letters of the name as vowels (V) and consonants (C)."""
    if "shape" not in c.cache:
        c.cache["shape"] = T.cv_pattern(c.letters)
    return c.cache["shape"]


def doubles(c) -> list[str]:
    """Each letter or digit that is the same as the one before it."""
    if "doubles" not in c.cache:
        s = c.sld
        c.cache["doubles"] = [a for a, b in zip(s, s[1:]) if a == b]
    return c.cache["doubles"]


def threes(c) -> list[str]:
    """Every three letters in a row."""
    if "threes" not in c.cache:
        s = c.letters
        c.cache["threes"] = [s[i:i + 3] for i in range(len(s) - 2)]
    return c.cache["threes"]


def longs(c) -> list[str]:
    """The words of five letters or more that some rule looks for inside names and that are in this one, longest first."""
    hit = c.cache.get("longs")
    if hit is None or hit[0] != len(T.LONG.seen):
        hit = c.cache["longs"] = (len(T.LONG.seen), T.LONG.find(c.letters))
    return hit[1]


# =========================================================================== extension
@factor("ext_tier", "Extension", "extension", "Extension tier",
        ".com is worth most; then .ai, .io, .net, .org, .co; most new extensions sell rarely.",
        "0 to 16", "S1 S2 S6", same=True)
def _(c):
    pts = c.tld_info["pts"] * 0.8
    return pts, f".{c.tld}"


@factor("ext_liquidity", "Extension", "extension", "Aftermarket liquidity of the extension",
        "How easily names in this extension resell to investors (wholesale) and end users.",
        "0 to 4", "S5 S6", same=True)
def _(c):
    liq = c.tld_info["liquidity"]
    return liq * 4 / 3, ["very thin", "thin", "fair", "deep"][liq] + " resale market"


@factor("ext_renewal", "Extension", "extension", "Renewal cost (carrying cost)",
        "Expensive yearly renewals eat into profit while you wait for a buyer.",
        "0 to -3", "S11", same=True)
def _(c):
    r = c.tld_info["renew"]
    if r >= 60:
        return -3, f"about ${r}/year"
    if r >= 40:
        return -2, f"about ${r}/year"
    if r >= 25:
        return -1, f"about ${r}/year"
    return 0, f"about ${r}/year"


@factor("ext_restricted", "Extension", "extension", "Restricted extension",
        "Extensions that require local presence shrink the pool of buyers.",
        "0 or -2", "S6", same=True)
def _(c):
    return (-2, "registration restrictions apply") if c.tld_info["restricted"] else None


@factor("ext_hack", "Extension", "extension", "Domain hack",
        "The name and extension read as one word (e.g. instagr.am). A niche, but real, buyer pool.",
        "0 or +3", "S6")
def _(c):
    if c.tld in ("com", "net", "org"):
        return None
    joined = c.sld.replace("-", "") + c.tld.replace(".", "")
    return (3, f"reads as '{joined}'") if T.zipf(joined) >= 3.0 else None


@factor("ext_keyword_match", "Extension", "extension", "Extension matches the topic",
        "A topical extension that fits the keyword (e.g. pizza.menu, solar.energy).",
        "0 or +2", "S6", on=_TRADES)
def _(c):
    t = c.tld
    if t in _TRADES:
        mine = {name for name, _ in _TRADES[t]}
        if any(name in mine for name, _, _ in c.industries()):
            return 2, f".{t} fits the keyword"
    return None


# =========================================================================== length & shape
_LENGTH_POINTS = {1: 15, 2: 15, 3: 15, 4: 14, 5: 13, 6: 12, 7: 11, 8: 10, 9: 8, 10: 7, 11: 6, 12: 5, 13: 4, 14: 3, 15: 2}


@factor("len_chars", "Length & shape", "length", "Length of the name",
        "Shorter names are rarer, easier to remember and sell more often.",
        "15 (1-3 chars) down to 0 (19+)", "S1 S2 S4 S9")
def _(c):
    n = len(c.sld)
    pts = _LENGTH_POINTS.get(n, 1 if n <= 18 else 0)
    if c.kind == "word" and n <= 12 and T.zipf(c.words[0]) >= 3.5:
        return max(pts, 12), f"{n} characters (one common word: length matters less)"
    if c.kind == "brandable" and T.pronounceability(c.letters) < 0.3:
        return pts / 2, f"{n} characters (unpronounceable, so shortness counts for less)"
    return pts, f"{n} characters"


@factor("len_words", "Length & shape", "risk", "Number of words",
        "One or two words is the sweet spot. Three-word .coms draw bids a third as often as two-word ones; four or "
        "more rarely sell. Taken straight off the score.",
        "0, -10 (three), -15 (four), -20 (five or more)", "S4 S10 S19", kinds="words")
def _(c):
    n = _units(c)
    if not c.is_letters or n <= 2:
        return None
    return {3: (-10, "three words"), 4: (-15, "four words")}.get(n, (-20, f"{n} words"))


@factor("len_syllables", "Length & shape", "length", "Syllables",
        "Fewer syllables are easier to say and remember.",
        "+2 to -2", "S8", kinds="word words brandable")
def _(c):
    if not c.is_letters or c.kind == "short":
        return None
    s = sum(T.syllables(w) for w in (c.words or [c.letters]))
    return (2 if s <= 2 else 1 if s == 3 else 0 if s == 4 else -2), f"{s} syllable{'s' if s != 1 else ''}"


@factor("len_total", "Length & shape", "length", "Total typed length",
        "Name plus extension; very long addresses are rarely typed.",
        "0 or -2", "S8")
def _(c):
    n = len(c.domain)
    return (-2, f"{n} characters with extension") if n >= 22 else None


@factor("len_repeats", "Length & shape", "length", "Three or more identical characters in a row",
        "Hard to read in word names (e.g. 'baaad'); fine in numeric and letter patterns.",
        "0 or -2", "S12", kinds="word words brandable mixed idn")
def _(c):
    if c.kind in ("numeric", "short"):
        return None
    return (-2, "triple letter") if len(doubles(c)) > 1 and re.search(r"(.)\1\1", c.sld) else None


# =========================================================================== numeric names
def _numeric(c):
    return c.kind == "numeric"


@factor("num_length", "Numeric names", "words", "Digits in a numeric name",
        "NN and NNN .coms are scarce and liquid; value falls quickly after four digits.",
        "25 (1-2 digits) down to 1 (7+)", "S3 S13 S19", kinds="numeric")
def _(c):
    if not _numeric(c):
        return None
    n = len(c.sld)
    return {1: 25, 2: 25, 3: 22, 4: 18, 5: 12, 6: 3}.get(n, 1), f"{n} digits"


@factor("pattern_not_com", "Numeric names", "words", "Number or letter name outside .com",
        "NNNN and LLLL value is almost entirely a .com market; the same pattern in .net or .org sells for a fraction.",
        "0 or -10 (-5 for .ai/.io/.co/.cn)", "S3 S13", kinds="numeric short")
def _(c):
    if c.kind not in ("numeric", "short") or c.tld == "com":
        return None
    return (-5 if c.tld in ("ai", "io", "co", "cn") else -10), f"pattern name in .{c.tld}"


@factor("num_eights", "Numeric names", "words", "Lucky 8s",
        "8 sounds like 'prosper' in Chinese; more 8s, higher value with Chinese buyers.",
        "+2 per 8, up to +6", "S13", kinds="numeric")
def _(c):
    if not _numeric(c):
        return None
    k = c.sld.count("8")
    return (min(6, 2 * k), f"{k} eights") if k else None


@factor("num_fours", "Numeric names", "words", "Unlucky 4s",
        "4 sounds like 'death' in Chinese; buyers avoid it.",
        "-3 per 4, down to -9", "S13", kinds="numeric")
def _(c):
    if not _numeric(c):
        return None
    k = c.sld.count("4")
    return (-min(9, 3 * k), f"{k} fours") if k else None


@factor("num_leading_zero", "Numeric names", "words", "Leading zero",
        "Numbers that start with 0 are usually worth less.",
        "0 or -4", "S13", kinds="numeric")
def _(c):
    return (-4, "starts with 0") if _numeric(c) and c.sld.startswith("0") and len(c.sld) > 1 else None


@factor("num_pattern", "Numeric names", "words", "Repeating digit pattern",
        "All-same (8888), pairs (1188) and alternating (1212) digits are prized.",
        "+3 to +5", "S13", kinds="numeric")
def _(c):
    if not _numeric(c) or len(c.sld) < 2:
        return None
    s = c.sld
    if len(set(s)) == 1:
        return 5, "all the same digit"
    if len(s) == 4 and (s[0] == s[1] and s[2] == s[3] or s[0] == s[2] and s[1] == s[3] or s == s[::-1]):
        return 3, "AABB / ABAB / ABBA pattern"
    return None


@factor("num_sequence", "Numeric names", "words", "Sequential digits",
        "Runs like 123 or 9876 are memorable.",
        "0 or +3", "S13", kinds="numeric")
def _(c):
    s = c.sld.replace("-", "")
    if not _numeric(c) or len(s) < 3 or not s.isdigit():
        return None
    d = [int(x) for x in s]
    steps = {d[i + 1] - d[i] for i in range(len(d) - 1)}
    return (3, "sequential digits") if steps in ({1}, {-1}) else None


@factor("palindrome", "Numeric names", "brand", "Palindrome",
        "Reads the same both ways (1221, abba): a small memorability boost.",
        "0 or +1", "S12")
def _(c):
    s = c.sld.replace("-", "")
    return (1, "palindrome") if len(s) >= 3 and s == s[::-1] and len(set(s)) > 1 else None


# =========================================================================== short letter names
def _short(c):
    return c.kind == "short"


@factor("short_length", "Short letter names", "words", "Short name (LL / LLL / LLLL, or letters and digits)",
        "Two- and three-character names are finite and always in demand; four-letter .coms are plentiful "
        "but liquid (over half of those in a day's expired auctions draw bids).",
        "25 / 22 / 10 (letters and digits: 25 / 22 / 5)", "S3 S7 S19", kinds="short mixed")
def _(c):
    n = len(c.sld)
    if c.kind == "mixed" and n <= 4 and "-" not in c.sld:
        return {1: 25, 2: 25, 3: 22, 4: 5}[n], f"{n} characters"
    if not _short(c):
        return None
    return {1: 25, 2: 25, 3: 22, 4: 10}.get(n, 1), f"{n} letters"


@factor("short_premium_letters", "Short letter names", "words", "Premium letters (Western buyers)",
        "Letters common in acronyms and brands (A-I, L-P, R-T) are worth more.",
        "0 to +4", "S3 S7", kinds="short")
def _(c):
    if not _short(c):
        return None
    share = sum(ch in L.WESTERN_PREMIUM for ch in c.sld) / len(c.sld)
    return round(4 * share, 1), f"{share:.0%} premium letters"


@factor("short_weak_letters", "Short letter names", "words", "Weak letters",
        "J, K, Q, V, W, X, Y and Z lower demand among Western buyers.",
        "-1 each, down to -4", "S3 S7", kinds="short")
def _(c):
    if not _short(c):
        return None
    k = sum(ch in L.WEAK_LETTERS for ch in c.sld)
    return (-min(4, k), f"{k} weak letters") if k else None


@factor("short_chips", "Short letter names", "words", "Chinese premium ('chips')",
        "Four-letter names with no vowels and no V suit Chinese pinyin initials, a deep wholesale market.",
        "0 or +4", "S3", kinds="short")
def _(c):
    if not _short(c) or len(c.sld) != 4:
        return None
    return (4, "no vowels, no V") if all(ch in L.CHINESE_PREMIUM for ch in c.sld) else None


@factor("short_cvcv", "Short letter names", "words", "Pronounceable four letters (CVCV)",
        "Four letters that say like a word (e.g. 'kivo') double as brandables.",
        "0 or +6", "S7 S8", kinds="short")
def _(c):
    if not _short(c) or len(c.sld) != 4:
        return None
    return (6, "pronounceable") if T.cv_pattern(c.sld) in ("CVCV", "CVVC", "VCVC", "CVCC") and T.pronounceability(c.sld) >= 0.4 else None


@factor("short_pattern", "Short letter names", "words", "Repeating letter pattern",
        "AAAA, ABAB and AABB letter patterns have collector appeal.",
        "0 or +2", "S3", kinds="short")
def _(c):
    if not _short(c) or len(c.sld) < 3:
        return None
    s = c.sld
    if len(set(s)) == 1 or (len(s) == 4 and (s[0] == s[2] and s[1] == s[3] or s[0] == s[1] and s[2] == s[3])):
        return 2, "letter pattern"
    return None


# =========================================================================== words & meaning
@factor("word_single", "Words & meaning", "words", "Single dictionary word",
        "One real, common word is the classic premium name. A grammar word (their, were) is one that nobody can own: +8.",
        "+8 to +18", "S1 S2 S10", kinds="word")
def _(c):
    if c.kind != "word":
        return None
    if c.words[0] in L.FUNCTION_WORDS:
        return 8, f"'{c.words[0]}' (a grammar word)"
    z = T.zipf(c.words[0])
    return min(18, 12 + max(0, z - 3) * 2.5), f"'{c.words[0]}' (frequency {z:.1f})"


@factor("word_all_recognised", "Words & meaning", "words", "Every part is a real word",
        "Two or three real words. Full points when they form a real phrase, fewer when one word at least gives the name "
        "a buyer (an industry keyword, a city, a brand prefix/suffix); random pairs like clothswait get almost nothing.",
        "0 to +8", "S10", kinds="words")
def _(c):
    if c.kind != "words" or len(c.words) > 3:
        return None
    if _phrase_strength(c) > 0 and not _with_grammar(c):
        return {2: 8, 3: 5}[len(c.words)], " + ".join(c.words) + " (a real phrase)"
    if _has_buyer(c):
        return {2: 5, 3: 3}[len(c.words)], " + ".join(c.words)
    return {2: 2, 3: 0}[len(c.words)], " + ".join(c.words) + " (no clear buyer)"


# a name can't end on these: "interior and" is common on the web only as the start of a longer phrase.
# Kept to words of 3+ letters that can't be the tail of a misread brand (sent+an, carolinian+a, oil+my,
# terry+nor), and in, on, up, to stay allowed: login, addon, checkin, goto are real names.
_NEVER_END = {"and", "the", "of", "for", "from", "than", "your", "their"}


def _phrase_strength(c) -> float:
    """Weakest adjacent pair's web frequency (log10), 0 when any pair isn't a common phrase or the name
    ends on a word that only starts a phrase."""
    if "phrase" not in c.cache:
        ws = c.words
        c.cache["phrase"] = 0.0 if c.kind != "words" or ws[-1] in _NEVER_END else \
            min((T.phrase(ws[i], ws[i + 1]) for i in range(len(ws) - 1)), default=0.0)
    return c.cache["phrase"]


_ONLY_GRAMMAR = L.FUNCTION_WORDS - L.PREFIXES_GOOD


def _with_grammar(c) -> bool:
    """Is one of the words a grammar word? Then the web's counts come from running text ("there are air bags") unless
    they are very high (for sale, at home, rock and roll)."""
    return not _ONLY_GRAMMAR.isdisjoint(c.words) \
        and (c.words[0] in _NEVER_LEAD or _phrase_strength(c) < (5.5 if len(c.words) == 2 else 6.0))


@factor("word_phrase", "Words & meaning", "words", "Real phrase people use",
        "The words form a phrase people actually search and write (car insurance, coffee shop), measured against "
        "counts from a web-scale corpus. Phrases rank as keywords and have obvious buyers. With a grammar word in it "
        "(are air, for cameras) the counts come from running text and say less: +2, unless they are very high (for sale).",
        "+2 to +7", "S1 S10 S49", kinds="words")
def _(c):
    f = _phrase_strength(c)
    if f <= 0:
        return None
    note = f"used about {10 ** f:,.0f} times on the web"
    if _with_grammar(c):
        return 2, note
    return _pts([(6.0, 7), (5.5, 5), (5.0, 3)], f) or 2, note


@factor("word_commonness", "Words & meaning", "words", "How common the words are",
        "Everyday words have more buyers than obscure ones.",
        "+5 to -2", "S1 S10", kinds="word words")
def _(c):
    if c.kind not in ("word", "words"):
        return None
    place = _place_words(c)  # everybody there knows the name of the place, however rare it is in books
    avg = sum(max(3.5, T.zipf(w)) if i < place else T.zipf(w) for i, w in enumerate(c.words)) / len(c.words)
    return (_pts([(4.5, 5), (4.0, 4), (3.5, 2)], avg) if avg >= 3.0 else -2), f"average frequency {avg:.1f}"


# A preposition can lead a business name (forsale, athome, ontime, instyle); other grammar words can't (areair, orgift).
_NEVER_LEAD = {"of", "and", "or", "nor", "than", "but"}
_LEAD_OK = {"in", "on", "at", "for", "to", "by", "with", "up", "out", "off", "over", "into", "from", "under"}


@factor("word_function", "Words & meaning", "words", "Grammar word",
        "their, were, quite: frequent words with no subject, alone, leading a name (areair, orgift) or ending it. Nouns "
        "and verbs a business could be named after sell far better. In the middle of a name they cost nothing: such "
        "names are sold and bid on as often as their score says.",
        "0 to -12", "S1 S10 S49", on=L.FUNCTION_WORDS | _NEVER_LEAD | _LEAD_OK)
def _(c):
    if c.kind == "word" and c.words[0] in L.FUNCTION_WORDS:
        return -8, f"'{c.words[0]}' is a grammar word"
    if c.kind == "words" and c.words[0] in _NEVER_LEAD:
        # 330 such names in GoDaddy's 17 Dec expiring list drew no bids (1.7 expected); "of voice" counts on
        # the web come from "tone of voice", so the phrase credit is no help here
        return -12, f"no name starts with '{c.words[0]}'"
    if c.kind == "words":
        first, last = c.words[0], c.words[-1]
        if last in L.FUNCTION_WORDS and last not in L.SUFFIXES_GOOD:
            return -3, f"ends on the grammar word '{last}'"
        if first in L.FUNCTION_WORDS and first not in _LEAD_OK and first not in L.PREFIXES_GOOD \
                and first not in L.PREFIXES_WEAK:
            return -1, f"starts with the grammar word '{first}'"
        if first in _LEAD_OK and first not in L.PREFIXES_GOOD and _phrase_strength(c) < 5.5:
            # forsale, athome, intouch are phrases people use; forcameras, ontitle, withspeed are not
            # (GoDaddy expiring lists: 7 bids where their scores predicted 14)
            return -5, f"'{first} {' '.join(c.words[1:])}' is not a phrase people use"
    return None


def _inflection(w: str) -> str | None:
    """'-ed' past tense, '-ly' adverb or '-ing' form of a more common base word."""
    if len(w) < 5:
        return None
    for suf, kind in (("ed", "past tense"), ("ly", "adverb")):
        if w.endswith(suf):
            bases = [w[: -len(suf)], w[: -len(suf)] + "e", w[:-3] if len(w) > 5 and w[-3] == w[-4] else ""]
            if suf == "ly":
                bases += [w[:-1] + "e", w[:-3] + "y"]   # horribly -> horrible, easily -> easy
            for base in bases:
                if base and T.zipf(base) >= 3.0 and T.zipf(base) >= T.zipf(w):
                    return kind
    return None


@factor("word_inflected", "Words & meaning", "words", "Inflected word form",
        "Past tenses (passed, yanked) and adverbs (kindly) make weak names; the base form (pass, kind) sells better.",
        "-3 to -8", "S10 S11", kinds="word words")
def _(c):
    if c.kind not in ("word", "words"):
        return None
    hits = [(w, k) for w in c.words if (k := _inflection(w))]
    if not hits:
        return None
    if c.kind == "word":
        return -8, f"'{hits[0][0]}' is a {hits[0][1]}"
    return -min(6, 3 * len(hits)), ", ".join(f"'{w}' ({k})" for w, k in hits)


def _same_kind(a: str, b: str) -> bool:
    """Two forms of one word (dental, dentist), or two places or first names: close in meaning, but no phrase."""
    if a[:4] == b[:4]:
        return True
    places = T.cities(), T.places()
    return all(any(w in p for p in places) and w not in L.NOT_A_CITY for w in (a, b)) or not (wn(a) or wn(b))


def _synergy(c) -> float | None:
    """How well the words of a two- or three-word name hold together (synergy.pair, the weakest join), or None."""
    if "synergy" not in c.cache:
        got = None
        if c.kind == "words" and len(c.words) in (2, 3) and "-" not in c.sld and not profane(c) \
                and L.GRIM.isdisjoint(c.words):
            joins = [None if _same_kind(a, b) else synergy.pair(a, b) for a, b in zip(c.words, c.words[1:])]
            got = None if None in joins else min(joins)
        c.cache["synergy"] = got
    return c.cache["synergy"]


_BUYER_WORDS = None


def _buyer_words() -> set[str]:
    global _BUYER_WORDS
    if _BUYER_WORDS is None:
        _BUYER_WORDS = frozenset().union(*(w for _, w in L.INDUSTRIES.values()), L.GEO_SERVICES, L.TRENDING,
                                         L.BRANDABLE_WORDS)
    return _BUYER_WORDS


def _has_buyer(c) -> bool:
    """A word that tells you who'd buy the name: an industry keyword, a city or place, or a brand prefix/suffix."""
    if "buyer" not in c.cache:
        c.cache["buyer"] = _buyer_beside(c) or bool(_city(c)) or not T.places().isdisjoint(c.words)
    return c.cache["buyer"]


def _buyer_beside(c, place: str = "") -> bool:
    """The same, for the words beside the place."""
    ws = c.words
    if _local(c) or any([w != place for w in ws if w in _buyer_words()]):
        return True
    if c.sales and any([n >= 10 for w, (n, _) in _word_sales(c) if w != place]):
        return True
    return len(ws) >= 2 and (ws[0] in L.PREFIXES_GOOD or ws[-1] in L.SUFFIXES_GOOD)


@factor("word_no_buyer", "Words & meaning", "words", "No obvious buyer",
        "Two or more words with no industry keyword, city or brand convention: who would buy it? (e.g. clothswait, tulipstrip).",
        "0 or -4", "S5 S10", kinds="words")
def _(c):
    if c.kind != "words" or _has_buyer(c) or _phrase_strength(c) > 0:
        return None
    return -4, "no industry keyword, place, brand pattern or common phrase"


@factor("word_not_phrase", "Words & meaning", "words", "Words don't form a phrase",
        "A keyword plus an unrelated word (solarwandering, windcompliant) isn't something anyone searches for. "
        "Exempt: city + service, brand prefixes/suffixes (getbloom, bloomhq), two brand words (bluestar), and "
        "pairs whose words both sell in those positions (when sales statistics are imported).",
        "0 or -4", "S10", kinds="words")
def _(c):
    if c.kind != "words" or _phrase_strength(c) > 0 or not _has_buyer(c):
        return None
    ws = c.words
    if ws[0] in L.PREFIXES_GOOD or ws[-1] in L.SUFFIXES_GOOD:
        return None
    if all(w in L.BRANDABLE_WORDS or w in _buyer_words() for w in ws):
        return None  # two brand words (bluestar, smartnest) are a normal brand pattern
    if c.sales and c.sales.keywords and all(n >= 10 for _, (n, _) in _word_sales(c)):
        return None  # every word sells in this position
    if _local(c) or _city(c) and any(w in L.GEO_SERVICES or w in _buyer_words() for w in ws):
        return None
    return -4, " + ".join(ws) + " isn't a common phrase"


@factor("word_rarest", "Words & meaning", "words", "Obscure word",
        "One rare word drags a combination down.",
        "0 or -3", "S10", kinds="word words")
def _(c):
    if c.kind not in ("word", "words"):
        return None
    w = min(c.words[_place_words(c):], key=T.zipf)
    return (-3, f"'{w}' is rare") if T.zipf(w) < 2.8 else None


@factor("word_commercial", "Words & meaning", "words", "Commercial keyword",
        "Words from industries with strong advertising value (finance, insurance, legal, health, real estate, AI...). "
        "In 6,972 names deleted on 22 Dec 2026, those with such a word were caught a quarter less often than their "
        "scores said, and GoDaddy bids agreed, so it counts for less than it used to.",
        "+1 to +4", "S1 S2 S4 S10", on=_TRADES)
def _(c):
    found = c.industries()
    if not found:
        return None
    name, tier, w = max(found, key=lambda x: x[1])
    return {3: 4, 2: 3, 1: 1}[tier], f"'{w}' ({name})"


@factor("word_two_commercial", "Words & meaning", "words", "Two commercial keywords",
        "Keyword + keyword in money industries (e.g. car + insurance).",
        "0 or +1", "S10", on=_TRADES)
def _(c):
    hits = {w for _, _, w in c.industries()}
    return (1, " + ".join(sorted(hits))) if len(hits) >= 2 else None


@factor("word_trending", "Words & meaning", "words", "Trending term",
        "Terms in rising sectors (AI, agents, robotics, energy, biotech...).",
        "0 or +3", "S6 S14", on=L.TRENDING)
def _(c):
    hit = next((w for w in c.words if w in L.TRENDING), None)
    return (3, f"'{hit}'") if hit else None


@factor("word_stutter", "Words & meaning", "words", "Stutter",
        "A word that repeats the end of the one before (downloadload, homelessless, leisuresure) reads as a typo. "
        "None of 80 such names in GoDaddy's 17 Dec expiring list drew a bid.",
        "0 or -10", "S1", kinds="words mixed")
def _(c):
    for a, b in zip(c.words, c.words[1:]):
        if len(b) >= 3 and a != b and a.endswith(b) and b not in L.FUNCTION_WORDS:
            return -10, f"'{b}' repeats the end of '{a}'"
    return None


@factor("word_crowded", "Words & meaning", "words", "Crowded trend",
        "Names built on today's buzzwords (...ai, ...hub, ...labs, smart..., solar...) flood the drop lists. In GoDaddy's "
        "expiring auctions, 'ai' compounds drew about a sixth of the bids of names with the same score, and other "
        "buzzword or startup-suffix compounds under half; plain two-word names drew as expected.",
        "0, -6 or -14", "S6 S14", on=L.TRENDING | L.SUFFIXES_GOOD | {"ai"})
def _(c):
    if len(c.words) < 2:
        return None
    if "ai" in c.words:
        return -14, "an 'ai' compound: buyers already have thousands to choose from"
    hit = next((w for w in c.words if w in L.TRENDING or w in L.SUFFIXES_GOOD), None)
    return (-6, f"'{hit}' compound: a crowded style") if hit else None


@factor("word_fading", "Words & meaning", "words", "Fading fad",
        "Terms whose moment has passed (NFT, metaverse...).",
        "0 or -4", "S14", on=L.FADING)
def _(c):
    hit = next((w for w in c.words if w in L.FADING), None)
    return (-4, f"'{hit}'") if hit else None


def _local(c):
    """The place and the service when the name is a place followed by a service phrase (see local.py), else None."""
    if "local" not in c.cache:
        c.cache["local"] = local.find(c.words) if c.kind == "words" else None
    return c.cache["local"]


def _place_words(c) -> int:
    hit = _local(c)
    return hit.place_words if hit else 0


def _units(c) -> int:
    """How many words a reader counts: a city ("las vegas") and a service ("real estate") are one each."""
    hit = _local(c)
    if hit:
        return hit.units
    n = len(c.words)
    if n > 2 and (city := _city(c)) and city[0] not in c.words and city[0] != "".join(c.words):
        n -= 1
    return n


def _city(c):
    if "city" not in c.cache:
        c.cache["city"] = _find_city(c)
    return c.cache["city"]


def _find_city(c):
    best, ws, cities = None, c.words, T.cities()
    for w in (*ws, "".join(ws)):
        if w in cities and w not in L.NOT_A_CITY and (best is None or cities[w][0] > best[1][0]):
            best = (w, cities[w])
    for a, b in zip(ws, ws[1:]):  # two-word cities: newyork, losangeles
        if (w := a + b) in cities and not (a in L.FUNCTION_WORDS and b in L.FUNCTION_WORDS) \
                and (best is None or cities[w][0] > best[1][0]):  # "and + a" is no Anda
            best = (w, cities[w])
    return best


@factor("geo_city", "Words & meaning", "words", "City name",
        "A real city: bigger cities have more local businesses to buy the name.",
        "+2 to +4", "S15", kinds="word words mixed")
def _(c):
    hit = _city(c)
    if not hit:
        return None
    w, (pop, cc) = hit
    pts = _pts([(1_000_000, 4), (300_000, 3), (100_000, 2)], pop)
    others = [x for x in c.words if x not in w]
    if others and not _buyer_beside(c, w) and not any(x in L.GEO_SERVICES for x in others):
        return pts / 2, f"{w} ({cc}, {pop:,}), but the other word doesn't fit a local business"
    return pts, f"{w} ({cc}, {pop:,})"


@factor("geo_service", "Words & meaning", "words", "City + service",
        "City plus a local service (DallasRoofing) converts well for lead generation. Full points for a city and a trade "
        "that buys leads (roofing, law, insurance), fewer for other services of the City + service tab and for smaller "
        "towns, counties and islands. In GoDaddy auctions that closed on 17-18 and 22-23 Dec 2026 such names drew twice "
        "the bids their scores promised, and 1.4 times as many reported end-user sales as expected, but those that "
        "dropped were seldom caught.",
        "0 or +2 to +5", "S15", kinds="word words mixed")
def _(c):
    hit, whole = _city(c), _local(c)
    # the service must be another word than the city ("tours" is a French city and a service word)
    svc = next((w for w in c.words if w in L.GEO_SERVICES and w not in hit[0]), None) if hit else None
    if svc:
        return 5, f"service '{svc}'"
    if whole:
        return 3 if whole.people >= 100_000 else 2, f"service '{whole.service}' in {whole.place}"
    return None


@factor("geo_place", "Words & meaning", "words", "Country or US state",
        "Country and state names attract tourism, media and government buyers. A small plus: such names are neither sold "
        "nor bid on more often than others of the same kind and length.",
        "0 or +1", "S15 S49", kinds="word words mixed")
def _(c):
    for w in c.words + ["".join(c.words)]:
        if w in T.places():
            return 1, w
    return None


@factor("word_plural", "Words & meaning", "words", "Plural form",
        "The singular usually sells for more than the plural, though plurals sell just as often.",
        "0 or -0.5", "S11 S49", kinds="word words")
def _(c):
    if c.kind not in ("word", "words"):
        return None
    last = c.words[-1]
    if last.endswith("s") and not last.endswith("ss") and T.zipf(last[:-1]) >= 3.0:
        return -0.5, f"plural of '{last[:-1]}'"
    return None


@factor("word_spanish", "Words & meaning", "words", "Spanish word",
        "A common Spanish word reaches a 500-million-speaker market.",
        "0 or +6", "S6", kinds="brandable")
def _(c):
    if c.kind in ("word", "words", "numeric", "short") or len(c.letters) < 4 or c.letters != c.sld:
        return None  # digits or hyphens: 'ml4659' is not the Spanish word 'ml'
    z = T.spanish().get(c.letters, 0)
    return (6, f"'{c.letters}' (Spanish, frequency {z:.1f})") if z >= 3.5 else None


@factor("prefix_good", "Words & meaning", "words", "Startup-style prefix",
        "get-, try-, go-, use-, join-, hey-: accepted brand conventions.",
        "0 or +1", "S10", on=L.PREFIXES_GOOD)
def _(c):
    return (1, f"'{c.words[0]}-'") if len(c.words) >= 2 and c.words[0] in L.PREFIXES_GOOD else None


@factor("prefix_weak", "Words & meaning", "words", "Weak prefix",
        "best-, top-, cheap-, free-, i-, e- read as spammy or dated.",
        "0 or -2", "S11", on=L.PREFIXES_WEAK)
def _(c):
    return (-2, f"'{c.words[0]}-'") if len(c.words) >= 2 and c.words[0] in L.PREFIXES_WEAK else None


@factor("suffix_good", "Words & meaning", "words", "Startup-style suffix",
        "-hq, -app, -labs, -hub, -ly, -ify: accepted brand conventions.",
        "0 or +1", "S10", on=L.SUFFIXES_GOOD)
def _(c):
    if len(c.words) >= 2 and c.words[-1] in L.SUFFIXES_GOOD:
        return 1, f"'-{c.words[-1]}'"
    return None


@factor("suffix_weak", "Words & meaning", "words", "Weak suffix",
        "-llc, -zone, -guru, -4u, -247 lower a name's value, -usa, -web, -inc a little. -online, -world, -city and "
        "-central cost nothing: they sell at least as often as other names of the same length.",
        "0, -0.5 or -3", "S11 S49")
def _(c):
    if len(c.sld) <= 5 or not c.sld.endswith(_WEAK_ENDS):
        return None
    hit = c.words[-1] if len(c.words) > 1 else next(s for s in _WEAK_ENDS if c.sld.endswith(s))
    return (-0.5 if hit in _WEAK_ENDS_MILD else -3, f"'-{hit}'") if hit in _WEAK_ENDS else None


_WEAK_ENDS_MILD = {"usa", "info", "net", "web", "site", "inc", "corp", "biz"}
_WEAK_ENDS = tuple(sorted(L.SUFFIXES_WEAK - {"online", "world", "city", "central", "depot", "king"},
                          key=lambda s: (-len(s), s)))


@factor("word_year", "Words & meaning", "words", "Year or date",
        "A year ties the name to a moment that passes.",
        "0 or -3", "S11", kinds="mixed idn")
def _(c):
    m = re.search(r"(19[9]\d|20[0-4]\d)", c.sld)
    return (-3, m.group(1)) if m and c.kind != "numeric" else None


@factor("word_slang", "Words & meaning", "words", "Slang spelling",
        "kwik, xpress, boyz, luv: buyers must remember an odd spelling.",
        "0 or -4", "S8 S11")
def _(c):
    s = c.sld
    for hit in c.words:
        if hit in L.SLANG_SPELLINGS:
            return -4, f"'{hit}'"
    for hit in ("kwik", "xpress", "boyz", "girlz", "kidz", "toyz", "skool", "luv"):
        if hit in s:
            return -4, f"'{hit}'"
    return None


@factor("word_longest", "Words & meaning", "words", "Very long word",
        "A single word of 12+ letters is hard to type correctly.",
        "0 or -1", "S8", kinds="words")
def _(c):
    w = max(c.words, key=len) if c.words else ""
    return (-1, f"'{w}'") if len(w) >= 12 and c.kind == "words" else None


# =========================================================================== brandability
@factor("brand_pronounce", "Brandability", "brand", "Pronounceable",
        "Letter sequences that sound like English say and spell easily.",
        "0 to +6", "S7 S8", kinds="short word words brandable mixed idn")
def _(c):
    if not c.letters or c.kind in ("numeric",):
        return None
    p = T.pronounceability(c.letters)
    return round(6 * p, 1), f"{p:.0%} English-like"


@factor("brand_radio", "Brandability", "brand", "Radio test",
        "Hear it once, type it right: no digits, hyphens, odd spellings or doubled letters at a join.",
        "0 or +4", "S8", kinds="word words brandable mixed idn")
def _(c):
    if c.kind in ("numeric", "short"):
        return None
    s = c.sld
    if not s.isalpha() and _DIGIT_OR_HYPHEN.search(s) or not L.SLANG_SPELLINGS.isdisjoint(c.words) or _junction_double(c) \
            or c.kind == "brandable" and ("x" in s or "ph" in s or "ck" in s or "qu" in s):
        return 0, "fails: ambiguous to spell"
    return 4, "passes"


_DIGIT_OR_HYPHEN = re.compile(r"\d|-")


def _junction_double(c) -> bool:
    ws = c.words
    return len(ws) > 1 and any([a[-1] == b[0] for a, b in zip(ws, ws[1:])])


@factor("brand_cv", "Brandability", "brand", "Pleasant letter rhythm",
        "Alternating consonants and vowels (CVCV, CVCVC) give invented names a natural flow.",
        "0 or +3", "S8", kinds="brandable")
def _(c):
    if c.kind != "brandable":
        return None
    pat = shape(c)
    return (3, pat) if "VV" not in pat and "CCC" not in pat and _RHYTHM.fullmatch(pat) else None


_RHYTHM = re.compile(r"(CV){2,4}C?|V(CV){1,3}C?|(CV)+CCV(CV)*C?")


@factor("brand_cluster", "Brandability", "brand", "Hard consonant cluster",
        "Four or more consonants in a row are hard to say (e.g. 'strpl').",
        "0 or -3", "S8", kinds="word words brandable mixed idn")
def _(c):
    if c.kind in ("numeric", "short"):
        return None
    if "CCCC" not in shape(c):
        return None
    n = max(map(len, _CONSONANTS.findall(c.letters)), default=0)
    return (-3, f"{n} consonants in a row") if n >= 4 else None


_CONSONANTS = re.compile(r"[bcdfghjklmnpqrstvwxz]+")  # y stands for either


@factor("brand_vowel_ratio", "Brandability", "brand", "Vowel balance",
        "Too few or too many vowels makes a name awkward.",
        "0 or -2", "S8", kinds="brandable mixed idn")
def _(c):
    if len(c.letters) < 5 or c.kind in ("word", "words"):
        return None
    r = shape(c).count("V") / len(c.letters)
    return (-2, f"{r:.0%} vowels") if r < 0.2 or r > 0.7 else None


@factor("brand_invented", "Brandability", "brand", "Invented but sayable",
        "A coined word that sounds right (Zillow, Hulu) is a brandable: start-ups buy these.",
        "0 or +4", "S7 S8 S10", kinds="brandable")
def _(c):
    if c.kind != "brandable":
        return None
    p = T.pronounceability(c.letters)
    return (4, "coined, pronounceable") if p >= 0.55 and 5 <= len(c.letters) <= 9 else None


@factor("brand_ending", "Brandability", "brand", "Brandable ending",
        "Invented names ending in -ly, -ify, -io, -oo, -a, -o, -ix, -ex follow familiar brand patterns.",
        "0 or +1", "S10", kinds="brandable")
def _(c):
    if c.kind != "brandable":
        return None
    if not c.letters.endswith(_BRAND_ENDS):
        return None
    return 1, f"-{next(e for e in _BRAND_ENDS if c.letters.endswith(e))}"


_BRAND_ENDS = ("ify", "ly", "io", "oo", "ix", "ex", "a", "o")


@factor("brand_junction", "Brandability", "brand", "Doubled letter at a join",
        "visittexas: the shared letter at the join invites typos.",
        "0 or -1", "S12", kinds="words mixed")
def _(c):
    return (-1, "doubled letter where words meet") if _junction_double(c) else None


@factor("brand_alliteration", "Brandability", "brand", "Alliteration",
        "Words that start with the same sound (PayPal, Coca-Cola) stick in memory.",
        "0 or +2", "S8", kinds="words mixed")
def _(c):
    if len(c.words) >= 2 and len({w[0] for w in c.words}) == 1:
        return 2, "same first letter"
    return None


@factor("brand_rhyme", "Brandability", "brand", "Rhyme",
        "Words that rhyme (FitBit, HotShot) are memorable.",
        "0 or +2", "S8", kinds="words mixed")
def _(c):
    if len(c.words) == 2 and len(c.words[0]) >= 3 and len(c.words[1]) >= 3 and c.words[0][-2:] == c.words[1][-2:] \
            and c.words[0] != c.words[1]:
        return 2, "rhymes"
    return None


@factor("brand_lookalike", "Brandability", "brand", "Look-alike characters",
        "l/1, o/0 and 'rn'/'m' get misread.",
        "0 or -1", "S8", kinds="short word words brandable mixed idn")
def _(c):
    s = c.sld
    bad = "rn" in s or "vv" in s or not s.isalpha() and c.kind != "numeric" and any(x in s for x in ("l1", "1l", "o0", "0o"))
    return (-1, "easily misread characters") if bad else None


@factor("brand_hard_letters", "Brandability", "brand", "Hard-to-spell letters in a coined name",
        "Q, X, Z and J in invented names add spelling doubt.",
        "-1 each, down to -3", "S8", kinds="brandable")
def _(c):
    if c.kind != "brandable":
        return None
    s = c.letters
    k = s.count("q") + s.count("x") + s.count("z") + s.count("j")
    return (-min(3, k), f"{k} hard letters") if k else None


# =========================================================================== risks
_BIG_BRANDS = frozenset(b for b in L.BRANDS if len(b) >= 5)
_SHORT_BRANDS = L.BRANDS - _BIG_BRANDS
T.LONG.add(_BIG_BRANDS)


@factor("risk_trademark", "Risks", "risk", "Contains a famous brand",
        "A distinctive trademark in the name invites a UDRP complaint and loss of the domain.",
        "-40 and the score is capped at 10", "S16 S11", on=_SHORT_BRANDS, inside=_BIG_BRANDS)
def _(c):
    hit = _find_brand(c)
    return (-40, f"contains '{hit}'") if hit else None


def _find_brand(c) -> str | None:
    if "brand" in c.cache:
        return c.cache["brand"]
    s = c.sld.replace("-", "")
    hits = [b for b in (s, *c.words) if b in _SHORT_BRANDS]
    hits += [x for x in (longs(c) if s == c.letters else T.LONG.find(s)) if x in _BIG_BRANDS]
    hit = min(hits, key=lambda b: (-len(b), b)) if hits else None  # the longest brand, then alphabetical
    c.cache["brand"] = hit
    return hit


@factor("risk_trademark_typo", "Risks", "risk", "Misspelling of a famous brand",
        "Typosquatting a brand (gooogle, amazom) is the clearest UDRP loss.",
        "-40 and the score is capped at 10", "S16")
def _(c):
    hits = _BRAND_SLIPS.of(c.sld.replace("-", ""))
    return (-40, f"one letter off '{min(hits)}'") if hits and not _find_brand(c) else None


_BRAND_SLIPS = T.Slips(T.Slips.tables(sorted(b for b in L.BRANDS if len(b) >= 5 and b not in L.BRAND_NO_TYPO)))


@factor("risk_typo", "Risks", "risk", "Misspelling of a common word",
        "A slip inside a longer word (sheduled, insurnace, newspapor) has little end-user value: a letter left out, doubled "
        "or swapped is what people mistype. Short names, and a letter added or changed at the start or end (gcheck, "
        "uboost, pictory), are how many brands are made: they lose nothing.",
        "0, -5 or -25", "S11 S19 S49", kinds="brandable")
def _(c):
    s = c.letters
    if c.kind != "brandable" or len(s) < 7:
        return None
    word = T.near_word(s)
    if not word or s[0] != word[0] or s[-1] != word[-1]:
        return None
    slip = len(s) < len(word) or sorted(s) == sorted(word) or \
        (len(s) > len(word) and any(a == b and s[:i] + s[i + 1:] == word for i, (a, b) in enumerate(zip(s, s[1:]))))
    return -25 if slip else -5, f"looks like a typo of '{word}'"


@factor("risk_hyphen", "Risks", "risk", "Hyphens",
        "A hyphenated name is worth a fraction of the unhyphenated one.",
        "-8 (one) or -15 (two or more); -50 if it splits one word", "S11 S8")
def _(c):
    k = c.sld.removeprefix("xn--").count("-")
    if k and c.kind == "word" and not all(T.zipf(p) >= 3 for p in c.sld.split("-") if p):
        return -50, f"the hyphen breaks '{c.words[0]}' in two"
    return ((-8 if k == 1 else -15), f"{k} hyphen{'s' if k > 1 else ''}") if k else None


@factor("risk_mixed_digits", "Risks", "risk", "Digits mixed with letters",
        "Letters plus numbers fail the radio test (except well-known forms like 247 or 360).",
        "0 or -6", "S11 S8", kinds="mixed")
def _(c):
    if c.kind != "mixed":
        return None
    if re.search(r"(24/?7|247|360|365|101|911|411)", c.sld):
        return -2, "common number form"
    return -6, "letters and digits"


@factor("risk_digit_words", "Risks", "risk", "Digits standing in for words",
        "4u, 2day, b4: the listener can't tell how to spell it.",
        "0 or -5", "S11 S8", kinds="mixed idn")
def _(c):
    return (-5, "digit used as a word") if re.search(r"(4u|4you|2day|2nite|b4|gr8|l8r|4ever|2go|4less)", c.sld) else None


@factor("risk_adult", "Risks", "risk", "Adult term",
        "Adult keywords sell for high prices, but many marketplaces, ad networks and payment processors refuse them, "
        "so fewer buyers can act. Set the weight to 0 if adult names are your niche.",
        "0 or -3", "S11 S18", on=L.ADULT)
def _(c):
    hit = next((w for w in c.words if w in L.ADULT), None)
    return (-3, f"'{hit}': fewer places to sell") if hit else None


def profane(c) -> list[str]:
    """Swear words in the name, leaving out a split real word: "crappie" (a fish) is not "crap" + "pie",
    "polymerscrap" is scrap and "crapshoot" is craps."""
    if "profane" not in c.cache:
        ws, eng = c.words, T.english()
        def split_word(i, w):  # "crappie", "scrap" (polymerscrap), "scrapper" (christmascrapper)
            nxt = ws[i + 1] if i + 1 < len(ws) else ""
            prev = ws[i - 1] if i > 0 else ""
            tries = [w + nxt, prev + w] if nxt or prev else []
            if prev:
                tries += [prev[-1] + w, prev[-1] + w + nxt]
            if len(nxt) > 3 and nxt[1:] in eng:
                tries.append(w + nxt[0])  # "craps" + "hoot" (crapshoot: a gamble)
            return any(t != w and t in eng for t in tries)
        c.cache["profane"] = [w for i, w in enumerate(ws) if w in L.PROFANITY and not split_word(i, w)]
    return c.cache["profane"]


@factor("risk_profanity", "Risks", "risk", "Swear word",
        "Swear words shut out nearly every business buyer, marketplace and ad network, and unlike adult terms there "
        "is no niche that pays for them: NameBio shows a few dozen sales ever.",
        "0 or -25", "S11", on=L.PROFANITY)
def _(c):
    hit = next(iter(profane(c)), None)
    return (-25, f"'{hit}': almost no one resells swear words") if hit else None


@factor("risk_negative", "Risks", "risk", "Negative meaning",
        "Words like death, scam, hate, fail put buyers off.",
        "0 or -8", "S11", on=L.NEGATIVE)
def _(c):
    hit = next((w for w in c.words if w in L.NEGATIVE), None)
    return (-8, f"'{hit}'") if hit else None


@factor("risk_regulated", "Risks", "risk", "Regulated industry",
        "Gambling, cannabis and pharmacy buyers need licences and face ad bans. Retail prices are strong "
        "(casino, poker), so this is a small deduction for the narrower buyer pool.",
        "0 or -1", "S11 S18", on=L.REGULATED)
def _(c):
    hit = next((w for w in c.words if w in L.REGULATED), None)
    return (-1, f"'{hit}': licensed buyers only") if hit else None


_RX_INSIDE = T.Inside(d for d in L.RX_DRUGS if d != "ambien")  # ambien sits inside 'ambient'


@factor("risk_rx_drug", "Risks", "risk", "Prescription drug",
        "Valium, Xanax, tramadol: the words of spam pharmacies. Brand names are trademarks, and every such name "
        "faces ad bans and pharmacy licensing, so no legitimate buyer pays for one.",
        "0 or -15", "S11 S18", inside=L.RX_DRUGS)
def _(c):
    hit = next((w for w in c.words if w in L.RX_DRUGS), None) or _RX_INSIDE.first(c.letters)
    return (-15, f"'{hit}': a prescription drug") if hit else None


_HIDDEN = T.Inside(("penis", "sex", "anal", "nazi", "rape", "porn", "shit", "fuck", "cum", "ass", "dick", "slut"))


@factor("risk_hidden_word", "Risks", "risk", "Unintended reading",
        "Words can run together into something else (penisland, expertsexchange).",
        "0 or -8", "S12", kinds="short word words brandable mixed idn")
def _(c):
    if not _HIDDEN.may(threes(c)):
        return None
    s = c.letters
    for bad in _HIDDEN.words:
        i = s.find(bad)
        if i == -1:
            continue
        # fine if the bad string sits wholly inside one real word (e.g. 'class', 'assistant', 'sussex')
        pos, inside = 0, False
        for w in c.words:
            if pos <= i and i + len(bad) <= pos + len(w):
                inside = w not in (bad,)
                break
            pos += len(w)
        if not inside and bad not in c.words:
            return -8, f"also reads '{bad}'"
    return None


@factor("risk_gibberish", "Risks", "risk", "Unpronounceable random letters",
        "Five or more letters that don't say like a word (fjkqwz): no end user wants them. Five and six letters in .com "
        "lose less: about a third of those checked from 22 Dec 2026 were caught within a day, mostly as Chinese initials.",
        "-6 (5-letter .com), -10 (6-letter .com), else -15", "S8 S11", kinds="brandable")
def _(c):
    if c.kind != "brandable" or len(c.letters) < 5:
        return None
    p = T.pronounceability(c.letters)
    if p >= 0.25:
        return None
    short = c.tld == "com" and "-" not in c.sld and {5: -6, 6: -10}.get(len(c.letters))
    return short or -15, f"only {p:.0%} English-like"


@factor("risk_too_long", "Risks", "risk", "Too long to be practical",
        "Over 20 characters: almost no buyers.",
        "0 or -8", "S4")
def _(c):
    return (-8, f"{len(c.sld)} characters") if len(c.sld) > 20 else None


@factor("risk_idn", "Risks", "risk", "Internationalised (non-Latin) name",
        "IDNs are a separate, thinner market.",
        "0 or -10", "S6", kinds="idn")
def _(c):
    return (-10, "IDN") if c.kind == "idn" else None


@factor("risk_junk", "Risks", "risk", "Junk pattern",
        "www, http, or an extension inside the name (mysitecom).",
        "0 or -10", "S11")
def _(c):
    s = c.sld
    if len(s) > 6 and (s.startswith("www") or s.endswith(("com", "net", "org")) or "http" in s):
        return -10, "web junk in the name"
    return None


@factor("risk_brand_word", "Risks", "risk", "Brand that is also a word",
        "Words like amazon, apple or zoom are fine on their own but risky beside the brand's own trade.",
        "0 or -28", "S16", on=L.BRAND_WORDS)
def _(c):
    hit = next((w for w in c.words if w in L.BRAND_WORDS), None)
    if hit and len(c.words) >= 2:
        return -28, f"'{hit}' is also a famous brand"
    return None


# =========================================================================== more shape signals
@factor("short_acronym", "Short letter names", "words", "Known acronym",
        "Letters that already mean something (CRM, SEO, HVAC) have obvious end buyers.",
        "0 or +5", "S3 S7", kinds="short")
def _(c):
    return (5, c.sld.upper()) if c.kind == "short" and c.sld in L.ACRONYMS else None


@factor("num_lucky_six_nine", "Numeric names", "words", "Lucky 6s and 9s",
        "6 ('smooth') and 9 ('long-lasting') are also favoured by Chinese buyers.",
        "+1 each, up to +3", "S13", kinds="numeric")
def _(c):
    if not _numeric(c):
        return None
    k = c.sld.count("6") + c.sld.count("9")
    return (min(3, k), f"{k} sixes/nines") if k else None


@factor("num_year", "Numeric names", "words", "Numeric year",
        "A four-digit year (1999.com) has event and nostalgia buyers.",
        "0 or +2", "S13", kinds="numeric")
def _(c):
    return (2, "a year") if _numeric(c) and re.fullmatch(r"(19[5-9]\d|20[0-4]\d)", c.sld) else None


@factor("brand_short_coined", "Brandability", "brand", "Short coined name",
        "Invented names of six letters or fewer are the most sought-after brandables.",
        "+6 (5 letters or fewer) or +3 (6 letters)", "S7 S10 S19", kinds="brandable")
def _(c):
    if c.kind == "brandable" and len(c.letters) <= 6 and "-" not in c.sld \
            and T.pronounceability(c.letters) >= 0.45:
        return (6 if len(c.letters) <= 5 else 3), f"{len(c.letters)} letters"
    return None


@factor("ext_cctld_geo", "Extension", "extension", "Local extension matches the city",
        "A city name in its own country's extension (london.uk, toronto.ca) suits local businesses.",
        "0 or +2", "S15", kinds="word words mixed")
def _(c):
    cc = L.CCTLD_COUNTRY.get(c.tld)
    hit = _city(c) if cc else None
    return (2, f"{hit[0]} is in {cc}") if hit and hit[1][1] == cc else None


_VERBS = {"book", "ship", "hire", "learn", "build", "grow", "find", "buy", "sell", "rent", "fix", "move",
          "save", "pay", "send", "track", "earn", "invest", "trade", "teach", "cook", "travel", "fly"}


@factor("word_verb_action", "Words & meaning", "words", "Action word",
        "Short verbs (book, ship, hire, learn) make natural calls to action for brands.",
        "0 or +1", "S8", on=_VERBS)
def _(c):
    hit = next((w for w in c.words if w in _VERBS), None)
    return (1, f"'{hit}'") if hit else None


# =========================================================================== market signals (lookups)
@factor("mkt_age", "Market signals", "market", "Registered for years",
        "Someone renewed it for a long time: it had value to them. Older names also tend to carry type-in traffic. "
        "From a registry lookup, or the age an auction list gives.",
        "-2 to +6", "S4 S9", kind="lookup")
def _(c):
    y = c.lookup.get("age_years")
    if y is None:
        y = c.metrics.get("listed_age")  # the age an auction list gives (GoDaddy's domainAge)
    if y is None:
        return None
    return (_pts([(20, 6), (10, 4), (5, 2)], y) if y >= 1 else -2), f"{y:.0f} years"


@factor("mkt_taken_tlds", "Market signals", "market", "Taken in other extensions",
        "How many of .com/.net/.org/.io/.ai/.co/... are registered for the same name: a demand signal investors watch.",
        "+1.5 each, up to +9", "S5 S9", kind="lookup")
def _(c):
    n = c.metrics.get("tld_count")
    if n is None:
        n = c.lookup.get("taken_tlds")
    if n is None:
        return None
    return min(9, 1.5 * n), f"{n} other extensions taken"


@factor("mkt_com_taken", "Market signals", "market", ".com of the same name is registered",
        "For a non-.com name, a registered .com shows the term has buyers.",
        "0 or +3", "S5", kind="lookup")
def _(c):
    if c.tld == "com" or "com_taken" not in c.lookup:
        return None
    return (3, ".com is taken") if c.lookup["com_taken"] else (0, ".com is free: buyers may pick it instead")


@factor("mkt_parked", "Market signals", "market", "Was held by an investor",
        "Nameservers at a parking or for-sale service: another investor saw value.",
        "0 or +2", "S9", kind="lookup")
def _(c):
    ns = " ".join(c.lookup.get("nameservers") or [])
    hit = next((p for p in L.PARKING_NS if p in ns), None)
    return (2, f"parked at {hit}") if hit else None


@factor("mkt_dnssec", "Market signals", "market", "Was actively managed (DNSSEC)",
        "DNSSEC signing suggests a real, maintained site.",
        "0 or +1", "S9", kind="lookup")
def _(c):
    return (1, "DNSSEC signed") if c.lookup.get("dnssec") else None


@factor("info_drop_status", "Catchability", "info", "Will it actually drop?",
        "Only names in pending delete are certain to drop; in grace or redemption the owner can still renew.",
        "not scored", "S17", kind="lookup")
def _(c):
    st = c.lookup.get("stage")
    if not st:
        return None
    return 0, {"pending_delete": "pending delete: will drop", "redemption": "redemption: owner can still restore",
               "grace": "grace: owner can still renew", "available": "available now",
               "active": "not expiring yet"}.get(st, st)


@factor("info_auction_registrar", "Catchability", "info", "Registrar auctions expired names",
        "Some registrars (GoDaddy) auction expiring names before they delete, so good ones rarely drop.",
        "not scored", "S17", kind="lookup")
def _(c):
    reg = (c.lookup.get("registrar") or "").lower()
    hit = next((r for r in L.AUCTIONING_REGISTRARS if r in reg), None)
    return (0, f"at {c.lookup['registrar']}: may be auctioned before it drops") if hit else None


# =========================================================================== market signals (imported)
def _metric(c, key):
    v = c.metrics.get(key)
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


@factor("imp_backlinks", "Market signals", "market", "Backlinks",
        "Links from other sites carry traffic and SEO value (check they aren't spam).",
        "0 to +5", "S4 S9", kind="import")
def _(c):
    v = _metric(c, "backlinks")
    return None if v is None else (min(5, round(math.log10(v + 1) * 1.7, 1)), f"{v:,.0f} backlinks")


@factor("imp_ref_domains", "Market signals", "market", "Referring domains",
        "Distinct sites linking in: a stronger signal than raw backlinks.",
        "0 to +6", "S4 S9", kind="import")
def _(c):
    v = _metric(c, "ref_domains")
    return None if v is None else (_pts([(100, 6), (20, 4), (5, 2)], v), f"{v:,.0f} referring domains")


@factor("imp_search_volume", "Market signals", "market", "Search volume",
        "Monthly searches for the exact keyword: demand from people and advertisers.",
        "0 to +6", "S1 S2 S4", kind="import")
def _(c):
    v = _metric(c, "search_volume")
    return None if v is None else (_pts([(10_000, 6), (1_000, 4), (100, 2)], v), f"{v:,.0f}/month")


@factor("imp_cpc", "Market signals", "market", "Cost per click",
        "What advertisers pay per click on the keyword; $5+ signals commercial value.",
        "0 to +6", "S1 S4", kind="import")
def _(c):
    v = _metric(c, "cpc")
    return None if v is None else (_pts([(15, 6), (5, 4), (1, 2)], v), f"${v:,.2f}")


@factor("imp_archive_age", "Market signals", "market", "First seen in the Web Archive",
        "Years since the first archived snapshot: a history of real use.",
        "0 to +3", "S9", kind="import")
def _(c):
    v = _metric(c, "archive_year")
    if v is None or v < 1990:
        return None
    years = datetime.now(timezone.utc).year - v
    return _pts([(15, 3), (10, 2), (5, 1)], years), f"since {v:.0f}"


@factor("imp_comps", "Market signals", "market", "Comparable sales",
        "Reported sales of similar names (same extension, length, keyword). The most objective check.",
        "0 to +7", "S1 S2 S4", kind="import")
def _(c):
    v = _metric(c, "comps")
    return None if v is None else (_pts([(5_000, 7), (1_000, 4), (250, 2)], v), f"${v:,.0f} typical comparable")


@factor("imp_traffic", "Market signals", "market", "Type-in traffic",
        "Visitors who type the name in directly: income while you hold it.",
        "0 to +3", "S4", kind="import")
def _(c):
    v = _metric(c, "traffic")
    return None if v is None else (_pts([(1_000, 3), (100, 2), (10, 1)], v), f"{v:,.0f} visits/month")


@factor("imp_appraisal", "Market signals", "market", "Third-party appraisal",
        "An automated appraisal (EstiBot, GoDaddy). Useful for ranking, unreliable as a price.",
        "0 to +4", "S2 S3", kind="import")
def _(c):
    v = _metric(c, "appraisal")
    return None if v is None else (_pts([(5_000, 4), (1_000, 2), (250, 1)], v), f"${v:,.0f}")


@factor("imp_end_users", "Market signals", "market", "Businesses using the term",
        "How many companies use this name or keyword: your list of potential buyers.",
        "0 to +4", "S5 S10", kind="import")
def _(c):
    v = _metric(c, "end_users")
    return None if v is None else (_pts([(20, 4), (5, 2), (1, 1)], v), f"{v:,.0f} businesses")


@factor("imp_authority", "Market signals", "market", "Domain authority / rating",
        "An SEO tool's authority score for the old site.",
        "0 to +4", "S4", kind="import")
def _(c):
    v = _metric(c, "authority")
    return None if v is None else (_pts([(40, 4), (20, 2), (10, 1)], v), f"{v:,.0f}")


@factor("imp_snapshots", "Market signals", "market", "Web Archive snapshots",
        "Many snapshots over the years mean the site was real and visited.",
        "0 to +2", "S9", kind="import")
def _(c):
    v = _metric(c, "snapshots")
    return None if v is None else (_pts([(500, 2), (50, 1)], v), f"{v:,.0f} snapshots")


@factor("imp_past_sale", "Market signals", "market", "Sold before",
        "A reported past sale of this exact name sets a floor for its price.",
        "0 to +6", "S1 S4", kind="import")
def _(c):
    v = _metric(c, "last_sale")
    return None if v is None else (_pts([(10_000, 6), (2_000, 4), (500, 2)], v), f"sold for ${v:,.0f}")


@factor("imp_backorders", "Market signals", "market", "Backorders elsewhere",
        "Other investors have backordered it: proof of demand, but also of competition for the catch.",
        "0 to +3", "S17", kind="import")
def _(c):
    v = _metric(c, "backorders")
    return None if v is None else (_pts([(10, 3), (3, 2), (1, 1)], v), f"{v:,.0f} backorders")


@factor("imp_spam_score", "Risks", "risk", "Spam score",
        "A high spam score from an SEO tool means the old site did something shady.",
        "0 to -8", "S16", kind="import")
def _(c):
    v = _metric(c, "spam_score")
    return None if v is None else ((-8 if v >= 30 else -4 if v >= 10 else 0), f"{v:,.0f}%")


@factor("imp_blacklisted", "Risks", "risk", "On a blacklist",
        "Listed by Safe Browsing or a spam blocklist: email and ads won't work until it's cleared.",
        "0 or -15", "S16", kind="import")
def _(c):
    v = _metric(c, "blacklisted")
    return None if v is None else ((-15, "listed") if v else (0, "clean"))


@factor("imp_trademark", "Risks", "risk", "Trademark conflict found",
        "You (or a tool) found a live trademark for this name in its market.",
        "-40 and the score is capped at 10", "S16", kind="import")
def _(c):
    v = _metric(c, "trademark")
    return None if v is None else ((-40, "live trademark") if v else (0, "none found"))


# =========================================================================== imported sales statistics
def _position(c, i: int) -> str:
    if len(c.words) == 1:
        return "exact"
    return "start" if i == 0 else "end" if i == len(c.words) - 1 else "middle"


def _word_sales(c) -> list[tuple[str, tuple[float, float]]]:
    """Each word with (sales count, average price) at its position in the name, from your imported stats."""
    if "word_sales" not in c.cache:
        out = []
        if c.sales and c.sales.keywords:
            for i, w in enumerate(c.words):
                if len(c.words) == 1:  # a word rarely sells alone; its demand shows in every position
                    out.append((w, max((c.sales.kw(w, p) for p in ("exact", "start", "end")), key=lambda x: x[0])))
                else:
                    out.append((w, c.sales.kw(w, _position(c, i))))
        c.cache["word_sales"] = out
    return c.cache["word_sales"]


@factor("imp_keyword_sales", "Market signals", "market", "Keyword sales history",
        "How often names with these words, in this position (start, end, or the whole name), have sold at retail, "
        "and for how much. Needs keyword sales statistics imported on the Domain scoring screen (e.g. NameBio's).",
        "-6 to +9", "S18", kind="import", kinds="word words mixed", quick=lambda c: bool(c.sales and c.sales.keywords and c.words))
def _(c):
    ws = _word_sales(c)
    if not ws:
        return None
    w, (n, avg) = max(ws, key=lambda x: (x[1][0] >= 3, x[1][0] * min(x[1][1], 50_000)))
    if n == 0:
        return -4, "no reported retail sale uses these words"
    pts = _pts([(500, 6), (100, 5), (30, 3), (10, 2), (3, 0), (1, -2)], n)
    pts += _pts([(10_000, 3), (5_000, 2), (2_500, 1)], avg) if n >= 3 else 0
    note = f"'{w}': {n:,.0f} retail sales" + (f" as the {_position(c, c.words.index(w))} word" if len(ws) > 1 else "") \
        + f", avg ${avg:,.0f}"
    weak = [x for x, (k, _) in ws if x != w and k < 3 and len(x) > 2 and x not in L.FUNCTION_WORDS]
    if weak:
        pts -= 6
        note += f"; '{weak[0]}' has almost no sales history there"
    return pts, note


@factor("imp_extension_sales", "Market signals", "market", "Extension sales volume",
        "Reported sales in this extension over the last year: how liquid it really is. Adjusts the built-in "
        "extension estimate. Needs extension statistics imported on the Domain scoring screen.",
        "-3 to +1", "S18", kind="import", same=True)
def _(c):
    t = c.sales.tld(c.tld) if c.sales and c.sales.tlds else None
    if c.sales is None or not c.sales.tlds:
        return None
    if not t:
        return -3, f"no reported sales in .{c.tld}"
    n = t["n_1y"]
    pts = 1 if n >= 5_000 else 0 if n >= 200 else -1 if n >= 20 else -3
    return pts, f"{n:,.0f} sales in the last year, avg ${t['avg_1y']:,.0f}"


# =========================================================================== manual checklist
manual("chk_trademark_search", "Due diligence", "Trademark search",
       "Search USPTO, EUIPO and WIPO for the name in your target market before buying.", "S16")
manual("chk_udrp_history", "Due diligence", "UDRP history",
       "Search WIPO's UDRP case database for past disputes over the name.", "S16")
manual("chk_wayback", "Due diligence", "Past content (Wayback Machine)",
       "Look through archived snapshots for spam, pharma, adult or hacked content.", "S16")
manual("chk_blacklists", "Due diligence", "Blacklists and Safe Browsing",
       "Check Google Safe Browsing and spam blocklists such as Spamhaus.", "S16")
manual("chk_google_index", "Due diligence", "Google index",
       "A site:name search returning nothing despite many backlinks can mean a penalty.", "S16")
manual("chk_backlink_quality", "Due diligence", "Backlink quality",
       "A high share of toxic or spam backlinks is a walk-away sign.", "S16")
manual("chk_comps_namebio", "Due diligence", "Comparable sales on NameBio",
       "Look up sold names with the same extension, length and keywords.", "S1 S5")
manual("chk_other_languages", "Due diligence", "Meaning in other languages",
       "Make sure the name isn't rude or unlucky in a big market language.", "S8")
manual("chk_buyers", "Due diligence", "Who would buy it?",
       "List five businesses that would plausibly pay for it. No list, no buy.", "S5 S10")
manual("chk_social_handles", "Due diligence", "Social handles",
       "Matching handles on the big social networks make the name more attractive to a start-up.", "S10")
manual("chk_max_bid", "Due diligence", "Your maximum price",
       "Decide the most you'll pay: wholesale resale is often 40-60% of retail, and most names take years to sell.", "S5 S11")
manual("chk_drop_competition", "Due diligence", "Competition for the drop",
       "Backorders at big drop-catch services mean you'll likely be outbid; catch the names they skip.", "S17")


# The investor parameters register themselves into FACTORS (second catalogue).
from . import investor  # noqa: E402,F401

# The domain-industry parameters (December 2026 research) register themselves the same way (third catalogue).
from . import industry  # noqa: E402,F401

# The company, brand and buyer-demand parameters register from data/fit_catalogue.json (fourth catalogue).
from . import fit  # noqa: E402,F401

FACTOR_BY_ID = {f.id: f for f in FACTORS}
