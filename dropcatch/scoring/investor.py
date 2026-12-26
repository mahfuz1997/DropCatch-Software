"""Investor parameters, second catalogue (docs/domain-scoring.md, "Investor parameters", sources S20-S35).

How a domain investor prices a name beyond its letters: what the words mean and how they sound, who buys them,
what the auction and the registry already reveal, what NameBio's sales history says the name is worth and how fast
it sells, and the legal and policy risks that come with it.

Every factor follows the rules of factors.py: it returns None when it doesn't apply or its data is missing (missing
data never lowers a score), else (points, note). Points are starting values from the research; set your own weights
in the app.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from functools import lru_cache
from operator import eq

from . import investor_lists as I
from . import lexdata as X
from . import lexicon as L
from . import soldwords
from . import text as T
from .factors import _BIG_BRANDS, _SHORT_BRANDS, _TRADES, _city, _find_brand, _metric, _phrase_strength, _position, _pts, doubles, factor, longs, threes
from .ready import table

YEAR = datetime.now(timezone.utc).year


def _wordy(c) -> bool:
    return c.kind in ("word", "words")


def _head(c) -> str | None:
    """The word a name is 'about': the last word of a compound, or the word itself."""
    return c.words[-1] if c.words else None


def _has(c, words: set[str]) -> str | None:
    for w in c.words:
        if w in words:
            return w
    T.LONG.add(words)
    return next((x for x in longs(c) if x in words), None)  # joined forms: nearme, sameday


# =========================================================================== meaning and semantics
@lru_cache(maxsize=8192)
def _thing(w: str) -> str:
    """c: a noun for something you can see or touch, a: for an idea, o: for something else; "": no noun."""
    e = X.wn(w)
    return ("c" if e[2] in I.CONCRETE_LEX else "a" if e[2] in I.ABSTRACT_LEX else "o") if e and "n" in e[0] and e[2] else ""


@factor("sem_concrete", "Meaning", "signals", "Concrete words",
        "Names made of things you can picture (apple, rocket, harbor) are recalled better than abstract ideas "
        "(notion, quality). Uses WordNet's noun classes.",
        "+2 / -1", "S23 S34", kinds="word words")
def _(c):
    if not _wordy(c):
        return None
    kinds = [k for w in c.words if (k := _thing(w))]
    if not kinds:
        return None
    if kinds[-1] == "c" or kinds.count("c") * 2 > len(kinds):
        return 2, "words you can picture"
    if all(k == "a" for k in kinds):
        return -1, "only abstract words"
    return None


@factor("sem_valence", "Meaning", "signals", "Positive or negative tone",
        "Average sentiment of the words (VADER lexicon): positive, trustworthy words (bright, happy, trust) help; "
        "soft negatives (dull, lonely, gloomy) hurt even when they aren't offensive.",
        "+1 / -3", "S23 S34", on=X.valence)
def _(c):
    if not c.words:
        return None
    vals = [(w, X.valence()[w]) for w in c.words if w in X.valence() and w not in L.NEGATIVE]
    if not vals:
        return None
    avg = sum(v for _, v in vals) / len(vals)
    if avg >= 1.5:
        return 1, f"positive ({', '.join(w for w, _ in vals)})"
    if avg <= -1.0:
        return -3, f"negative tone ({', '.join(w for w, v in vals if v < 0)})"
    return None


@factor("sem_dominance", "Meaning", "signals", "Strong or alarming words",
        "High-alarm words (panic, chaos) put off brand buyers. (Strength words like titan showed no lift in bid data.)",
        "0 or -1", "S23", inside=I.HIGH_AROUSAL_NEG)
def _(c):
    if (w := _has(c, I.HIGH_AROUSAL_NEG)):
        return -1, f"'{w}' is alarming"
    return None


@factor("sem_pos_pattern", "Meaning", "signals", "Word-type pattern",
        "Noun + noun (coffeeshop), adjective + noun (bluesky) and verb + noun (paybill) are how products are named; "
        "noun + adjective or adjective + adjective (bluebright) read as broken English. Uses WordNet.",
        "+2 / -2", "S22 S34", kinds="words")
def _(c):
    if c.kind != "words" or len(c.words) != 2:
        return None
    a, b = (X.wn(w) for w in c.words)
    if not a or not b:
        return None
    pa, pb = a[0], b[0]
    if "n" in pb and ("n" in pa or "a" in pa or "v" in pa):
        return 2, "a natural noun phrase"
    if "n" not in pb and pb.strip("r") and "n" in pa and "a" in pb:
        return -2, "noun followed by an adjective"
    if pa == "r" or (pa == "a" and pb == "a"):
        return -2, "no noun to anchor it"
    return None


@factor("sem_word_order", "Meaning", "signals", "Words in the wrong order",
        "People say 'red car', not 'car red': when the reverse order is far more common, buyers want that one.",
        "0 or -3", "S1 S22", kinds="words")
def _(c):
    if c.kind != "words" or len(c.words) != 2:
        return None
    a, b = c.words
    here, rev = T.phrase(a, b), T.phrase(b, a)
    if rev >= 4.0 and rev - here >= 1.0:
        return -3, f"'{b} {a}' is the usual order"
    return None


@factor("sem_category_head", "Meaning", "signals", "Ends in a category word",
        "Commercial names usually end in what the business is: -hub, -labs, -pay, -health, -capital, -group. These "
        "endings recur in reported sales.",
        "+1 to +2", "S20", on=I.CATEGORY_HEADS)
def _(c):
    if c.kind != "words" or len(c.words) < 2:
        return None
    h = c.words[-1]
    if h in I.CATEGORY_HEADS_TOP:
        return 2, f"ends in '{h}'"
    if h in I.CATEGORY_HEADS:
        return 1, f"ends in '{h}'"
    return None


@factor("sem_compound", "Meaning", "signals", "A real compound word",
        "Joined words that form an established compound or term (sunflower, firewall, realestate) are worth more "
        "than an ad-hoc pair.",
        "0 or +2", "S34", kinds="words")
def _(c):
    if c.kind != "words" or len(c.words) < 2:
        return None
    e = X.wn(c.letters)
    return (2, f"'{c.letters}' is a dictionary entry") if e else None


@factor("sem_polysemy", "Meaning", "signals", "Many meanings, many buyers",
        "A word with several everyday senses (spring, bank, pilot) has buyers in several industries; a single "
        "technical sense narrows the market.",
        "+1 / -1", "S34", kinds="word words")
def _(c):
    h = _head(c)
    if not h or not _wordy(c):
        return None
    e = X.wn(h)
    if not e:
        return None
    if 3 <= e[1] <= 15 and T.zipf(h) >= 3.5:
        return 1, f"'{h}' has {e[1]} senses"
    if e[1] == 1 and T.zipf(h) < 3.0:
        return -1, f"'{h}' has one narrow sense"
    return None


@factor("sem_product_class", "Meaning", "signals", "Names a product category",
        "The main word is a thing people buy (shoes, coffee, boats, paint) rather than a feeling or quality. "
        "Retail and e-commerce are the largest group of domain buyers.",
        "0 or +1", "S33 S34", kinds="word words")
def _(c):
    h = _head(c)
    e = X.wn(h) if h and _wordy(c) else None
    return (1, f"'{h}' is a {e[2]}") if e and e[2] in I.PRODUCT_LEX else None


@factor("sem_proven_root", "Meaning", "signals", "Word that keeps selling",
        "The first or the last word stands there more often in .com names that sold to end users (6,940 sales since 2012, and "
        "those of the sales reports you paste) than in .com names that expire (248,501). Cloud, pay and energy lead; the, "
        "bet and studio sell no more often than they expire.",
        "0 to +4.5", "S50", kinds="word words mixed")
def _(c):
    hits = (c.sold or soldwords.usual()).find(c.words) if c.words else None
    if not hits:
        return None
    place = {"first": " in front", "last": " at the end", "any": ""}
    return (round(soldwords.EACH * min(soldwords.MOST, sum(h[2] for h in hits)), 1),
            "; ".join(f"'{w}'{place[p]}: {n} sales, {times:.{1 if times < 2 else 0}f} times as often as in expiring names" for w, p, _, n, times in hits))


@factor("sem_agentic", "Meaning", "signals", "AI-agent vocabulary",
        "agent, agentic, copilot, workflow, llm: the fastest-growing AI words in registrations and sales.",
        "0 or +1", "S20 S22", inside=I.AGENTIC)
def _(c):
    w = _has(c, I.AGENTIC)
    return (1, f"'{w}'") if w else None


@factor("sem_ai_decay", "Meaning", "signals", "'AI' tacked onto a .com",
        "Explicit 'ai' in new startup names fell about 42% from 2023 to 2026: the bonus for word+ai.com is fading.",
        "-1 to -2", "S22", on={"ai"})
def _(c):
    if c.tld != "com" or len(c.words) < 2 or "ai" not in c.words:
        return None
    return (-1 if YEAR <= 2026 else -2), "word + 'ai' is becoming common"


@factor("sem_volatile_root", "Meaning", "signals", "Boom-and-bust keyword",
        "crypto, token, dao, defi, coin: prices swing with the market (bet went from 5th to 18th in a month).",
        "0 or -2", "S20 S27", on=I.VOLATILE_ROOTS)
def _(c):
    w = next((x for x in c.words if x in I.VOLATILE_ROOTS and x not in L.FADING), None)
    return (-2, f"'{w}' sells in waves") if w else None


@factor("dem_ad_restricted", "End-user demand", "signals", "Ad-restricted industry",
        "Pharmacy, loans, casino, CBD, crypto: these businesses can't easily buy search ads, so a keyword domain is "
        "worth more to them. (The regulated-industry risk still applies.)",
        "0 or +2", "S21", inside=I.AD_RESTRICTED)
def _(c):
    w = _has(c, I.AD_RESTRICTED)
    return (2, f"'{w}' businesses depend on organic traffic") if w else None


@factor("dem_lead_value", "End-user demand", "signals", "Valuable service leads",
        "How much a lead for the service costs: roofing, solar and injury law leads cost $200+; cleaning leads "
        "a few dollars. Lead-gen buyers pay for names in expensive trades.",
        "+1 to +4", "S21", inside=I.LEAD_A | I.LEAD_B | I.LEAD_C)
def _(c):
    if (w := _has(c, I.LEAD_A)):
        return 4, f"'{w}' leads are expensive"
    if (w := _has(c, I.LEAD_B)):
        return 3, f"'{w}' leads are valuable"
    if (w := _has(c, I.LEAD_C)):
        return 1, f"'{w}' leads are cheap"
    return None


@factor("dem_emergency", "End-user demand", "signals", "Emergency service",
        "emergency / same-day / 24-hour plus a service: urgent calls pay the most per lead.",
        "0 or +2", "S21", inside=I.SERVICE_WORDS)
def _(c):
    e = _has(c, I.EMERGENCY) or ("247" in c.sld and "247")
    return (2, f"'{e}' + service") if e and _has(c, I.SERVICE_WORDS) else None


_SERVES = I.SERVICE_WORDS | _TRADES.keys()


@factor("dem_leadgen_intent", "End-user demand", "signals", "Buyer-intent word",
        "service + quotes / estimate / cost / near me: the words people type when ready to buy.",
        "0 or +1", "S21", inside=I.LEADGEN_INTENT)
def _(c):
    i = _has(c, I.LEADGEN_INTENT)
    return (1, f"'{i}'") if i and _has(c, _SERVES) else None


@factor("dem_portal", "End-user demand", "signals", "Directory or comparison site",
        "category + compare / finder / directory / reviews: lead-gen portals are steady buyers.",
        "0 or +2", "S21", on=I.PORTAL_WORDS)
def _(c):
    if c.kind != "words" or c.words[-1] not in I.PORTAL_WORDS or not c.industries():
        return None
    return 2, f"a {c.words[-1]} for {c.industries()[0][2]}"


@factor("dem_high_ticket", "End-user demand", "signals", "High-ticket product",
        "mortgage, yacht, implants, luxury, realty: one customer is worth thousands, so buyers pay more for names.",
        "0 or +1", "S21", inside=I.HIGH_TICKET)
def _(c):
    w = _has(c, I.HIGH_TICKET)
    return (1, f"'{w}' is a big-ticket purchase") if w else None


@factor("dem_b2b", "End-user demand", "words", "Industrial / B2B word",
        "Industrial firms (valves, forklifts, freight, packaging) buy exact-match names and rarely haggle.",
        "0 or +1", "S33", inside=I.B2B)
def _(c):
    w = _has(c, I.B2B)
    return (1, f"'{w}'") if w else None


@factor("dem_wellness", "End-user demand", "signals", "Health and wellness tone",
        "health was in Afternic's top-20 sold keywords 11 months of 12; calm, sleep, therapy follow.",
        "0 or +2", "S20", inside=I.WELLNESS)
def _(c):
    if c.industries():
        return None  # the industry factor already counts it
    w = _has(c, I.WELLNESS)
    return (2, f"'{w}'") if w else None


@factor("dem_family", "End-user demand", "signals", "Kids and family",
        "kids, baby, family, toys: a broad consumer market.",
        "0 or +1", "S33", inside=I.FAMILY)
def _(c):
    w = _has(c, I.FAMILY)
    return (1, f"'{w}'") if w else None


@factor("dem_eco", "End-user demand", "signals", "Eco and green",
        "eco, green, carbon, renewable: steady demand from energy and consumer brands.",
        "0 or +0.5", "S33", inside=I.ECO)
def _(c):
    w = _has(c, I.ECO)
    return (0.5, f"'{w}'") if w else None


@factor("sem_event", "Meaning", "signals", "Tied to a dated event",
        "worldcup2026, election2028: valuable before the event, worthless after it.",
        "+1 / -3", "S11", inside=I.EVENTS)
def _(c):
    w = _has(c, I.EVENTS)
    if not w:
        return None
    m = re.search(r"(20\d\d)", c.sld)
    if not m:
        return None
    y = int(m.group(1))
    return (1, f"{w} {y} is still ahead") if y >= YEAR else (-3, f"{w} {y} is over")


@factor("dem_reg_opening", "End-user demand", "signals", "Newly legal market",
        "sportsbook, telehealth, psilocybin, stablecoin: new legal markets create new buyers.",
        "0 or +1", "S33", inside=I.REG_OPENING)
def _(c):
    w = _has(c, I.REG_OPENING)
    return (1, f"'{w}'") if w else None


# =========================================================================== sound and spelling
def _phones(c) -> str | None:
    if "phones" not in c.cache:
        cmu = X.cmu()
        c.cache["phones"] = cmu.get(c.letters) or (cmu.get(c.words[0]) if c.words else None)
    return c.cache["phones"]


@factor("snd_stress", "Sound & spelling", "signals", "Stress on the first syllable",
        "English brand names stressed up front (TAR-get, AP-ple) are easier to say and remember.",
        "0 or +1", "S23 S34", kinds="short word words brandable mixed idn")
def _(c):
    ph = _phones(c)
    first = _MARK.search(ph) if ph else None  # each vowel ends in a digit: 1 is the main stress
    if first is None or first.group() != "1" or not _MARK.search(ph, first.end()):
        return None  # later stress showed no penalty in bid data
    return 1, "stressed on the first syllable"


_MARK = re.compile(r"\d")


@factor("snd_plosive", "Sound & spelling", "signals", "Strong opening sound",
        "Names that start with p, b, t, d, k or g (Pepsi, Kodak, Google) are punchy and memorable.",
        "0 or +1", "S23", kinds="short word words brandable")
def _(c):
    if c.kind not in ("brandable", "word", "words", "short") or not c.letters:
        return None
    s = c.letters
    if s[0] in "pbtdkg" or (s[0] == "c" and len(s) > 1 and s[1] in "aour"):
        return 1, f"starts with '{s[0]}'"
    return None


@factor("snd_category_fit", "Sound & spelling", "signals", "Sound fits the industry",
        "Front vowels and soft sounds (i, e, f, s) feel small, fast and light; back vowels and stops (o, u, k, g) "
        "feel big and strong. A match with the industry helps.",
        "+1 / -1", "S23", on=_TRADES)
def _(c):
    inds = {name for name, _, _ in c.industries()}
    if not inds or not c.letters:
        return None
    s = c.letters
    light = sum(s.count(x) for x in "iefsvz")
    heavy = sum(s.count(x) for x in "oubdgk")
    idx = light - heavy
    if inds & I.SMALL_FAST:
        return (1, "light sound suits it") if idx > 0 else (-1, "heavy sound for a light product") if idx <= -3 else None
    if inds & I.BIG_STRONG:
        return (1, "strong sound suits it") if idx < 0 else (-1, "light sound for a heavy industry") if idx >= 3 else None
    return None


@factor("snd_vowel_ending", "Sound & spelling", "signals", "Open vowel ending",
        "Short invented names ending in a or o (Nokia, Volvo) are easy to say. Reported sales and companies hold about "
        "twice as many as chance would; longer ones, and names ending in i or u, are no more common than others.",
        "0 or +1", "S23 S49", kinds="brandable")
def _(c):
    s = c.letters
    return (1, f"ends in '{s[-1]}'") if c.kind == "brandable" and len(s) <= 8 and s[-1:] in ("a", "o") else None


_AMBIG = ("ph", "ck", "ee", "ea", "ie", "ei", "ai", "ay", "ey", "ou", "ow", "oo", "tion", "sion", "gh", "kn", "wr",
          "qu", "x", "z", "y", "c")


@factor("snd_spellings", "Sound & spelling", "signals", "One way to spell it",
        "Say it on the phone: how many ways could someone write it down? (ph/f, c/k, ee/ea, double letters...) Counts for "
        "names that can be said at all.",
        "+0.5 / -1", "S23 S49", kinds="brandable")
def _(c):
    if c.kind != "brandable":
        return None
    s = c.letters
    twice = doubles(c)
    n = sum(map(s.count, _AMBIG)) + (len(twice) if len(twice) < 2 and c.sld == s else len(re.findall(r"(.)\1", s))) + s.endswith("e")
    if n == 0:
        return (0.5, "spelled the way it sounds") if T.pronounceability(s) >= 0.7 else None
    if n >= 3:
        return -1, f"{n} spots where spelling is a guess"
    return None


@table
def _taken_for() -> dict[str, str]:
    """A word -> the far more common one that sounds the same."""
    out = {}
    for same in X.homophones().values():
        for w in same:
            others = [o for o in same if o != w and T.zipf(o) > T.zipf(w) + 0.5]
            if others:
                out[w] = max(others, key=T.zipf)
    return out


@factor("snd_homophone", "Sound & spelling", "signals", "A more common word sounds the same",
        "If the name sounds like a more common word (pear / pair, nite / night), buyers type the other one.",
        "0 or -2", "S23 S34", kinds="short word words brandable mixed idn")
def _(c):
    likes = _taken_for()
    for w in (c.words or (c.letters,)):
        if w in likes:
            return -2, f"'{w}' sounds like '{likes[w]}'"
    return None


@factor("snd_fluency", "Sound & spelling", "signals", "Clunky letter sequence",
        "Easy-to-read names sell better (pronounceable stock tickers earned more on day one). Catches names in "
        "the grey zone between fluent and gibberish.",
        "0 or +1", "S23", kinds="brandable")
def _(c):
    if c.kind != "brandable":
        return None
    p = T.pronounceability(c.letters)
    if p >= 0.85:
        return 1, "reads fluently"
    return None


@factor("snd_neighbours", "Sound & spelling", "signals", "Echoes a familiar word",
        "A short invented name one letter away from a common word (klassroom, pictory, uboost) sounds familiar at once. "
        "Among reported sales and companies such names are many times more common than among random names of the same "
        "length, and bidders do not avoid them.",
        "0, +3 or +4", "S23 S49", kinds="brandable")
def _(c):
    s = c.letters
    if c.kind != "brandable" or not 5 <= len(s) <= 9:
        return None
    hits = T.common_neighbours(s)
    if not hits or (len(s) >= 7 and all(s[0] == w[0] and s[-1] == w[-1] for w in hits)):
        return None  # a slip inside a longer word is a misspelling (risk_typo)
    return 4 if len(hits) >= 2 else 3, "close to " + ", ".join(sorted(hits)[:3])


@factor("snd_early_alpha", "Sound & spelling", "signals", "Starts with A, B or C",
        "Alphabetical lists put A-names first: a small attention edge.",
        "0 or +0.5", "S23")
def _(c):
    return (0.5, f"starts with '{c.letters[0]}'") if c.letters[:1] in ("a", "b", "c") else None


_HANDS = str.maketrans({**dict.fromkeys("qwertasdfgzxcvb", "L"), **dict.fromkeys("yuiophjklnm", "R")})
_FINGERS = str.maketrans({k: str(i) for i, keys in enumerate("qaz wsx edc rfvtgb yhnujm ik ol p".split()) for k in keys})


@factor("str_keyboard", "Sound & spelling", "signals", "Easy to type",
        "Letters that alternate hands type fast; the same finger twice in a row (ce, my, ed) slows typing.",
        "+1 / -1", "S23", kinds="brandable")
def _(c):
    if c.kind != "brandable" or len(c.letters) < 4:
        return None
    s = c.letters
    hands, fingers = s.translate(_HANDS), s.translate(_FINGERS)
    alt = (hands.count("LR") + hands.count("RL")) / (len(s) - 1)
    same = sum(map(eq, fingers, fingers[1:])) - sum(map(eq, s, s[1:]))
    if same >= 2:
        return -1, f"{same} same-finger pairs"
    if alt >= 0.6:
        return 1, "alternates hands"
    return None


@factor("str_il_cluster", "Sound & spelling", "signals", "Hard-to-read i/l runs",
        "Three or more thin letters in a row (illi, lil1) blur together in logos and address bars.",
        "0 or -2", "S12", kinds="numeric short brandable mixed idn")
def _(c):
    m = None if c.words else re.search(r"[ilj1t]{3,}", c.sld)
    return (-2, f"'{m.group(0)}'") if m else None


@factor("str_descenders", "Sound & spelling", "signals", "Wordmark shape",
        "Many letters that hang below the line (g, j, p, q, y) make a cluttered logo.",
        "0 or -1", "S12")
def _(c):
    s = c.letters
    if len(s) < 4:
        return None
    d = s.count("g") + s.count("j") + s.count("p") + s.count("q") + s.count("y")
    return (-1, f"{d} descending letters") if d / len(s) >= 0.5 else None


_ROT = {"b": "q", "q": "b", "d": "p", "p": "d", "n": "u", "u": "n", "m": "w", "w": "m", "o": "o", "s": "s", "x": "x",
        "z": "z", "l": "l"}


@factor("str_letter_palindrome", "Sound & spelling", "signals", "Letter palindrome or ambigram",
        "Reads the same backwards (level, abba) or upside down (suns, pod): memorable and logo-friendly.",
        "0 or +2", "S12", kinds="short word words brandable mixed idn")
def _(c):
    s = c.letters
    if len(s) < 4 or not s.isalpha():
        return None
    if s == s[::-1]:
        return 2, "reads the same backwards"
    if _ROT.get(s[-1]) == s[0] and all(ch in _ROT for ch in s) and "".join(_ROT[ch] for ch in reversed(s)) == s:
        return 1, "reads the same upside down"
    return None


# =========================================================================== structure and word-building
@factor("str_segmentation", "Structure", "signals", "Splits two ways",
        "If the letters also split into other words (nowhere = now here / no where), people misread it.",
        "0 or -2", "S12", kinds="word words")
def _(c):
    if c.kind not in ("word", "words") or "-" in c.sld:
        return None
    s, best = c.letters, tuple(c.words)
    for i in range(3, len(s) - 2):
        a = s[:i]
        if T.zipf(a) >= 4.0 and T.zipf(b := s[i:]) >= 4.0 and (a, b) != best and a not in best:
            if len(best) == 1 and T.zipf(s) >= 4.0 and T.phrase(a, b) < 4.0:
                continue  # a common word with no real competing phrase
            return -2, f"also reads as '{a} {b}'"
    return None


@factor("str_boundary_digraph", "Structure", "signals", "Letters blend at the join",
        "hothouse, pothole, mishap: the join forms 'th', 'sh', 'ph' or 'ng' and changes how it's read.",
        "0 or -2", "S12", kinds="words")
def _(c):
    if c.kind != "words" or X.wn(c.letters):
        return None
    for a, b in zip(c.words, c.words[1:]):
        if a[-1] + b[0] in ("th", "sh", "ch", "ph", "ng", "gh", "wh") and len(a) > 2:
            return -2, f"'{a[-1]}{b[0]}' at {a}|{b}"
    return None


@factor("str_dated_affix", "Structure", "signals", "Dated naming trend",
        "-ly, -ify, -ster, -zilla and e-/i- prefixes peaked a decade ago: 600,000 .com names already end in -ly. Only a "
        "small loss: they are still sold and chosen by companies as often as other names.",
        "-0.5", "S22 S49")
def _(c):
    s = c.letters
    if s.endswith(I.DATED_SUFFIXES) and T.zipf(s) < 3.0:
        for suf in I.DATED_SUFFIXES:
            if s.endswith(suf) and len(s) > len(suf) + 2:
                return -0.5, f"'-{suf}'"
    if c.words and c.words[0] in I.DATED_PREFIXES and len(c.words) >= 2:
        return -0.5, f"'{c.words[0]}-' prefix"
    if c.kind == "brandable" and s.endswith("r") and T.zipf(s[:-1] + "er") >= 4.0:
        return -0.5, "dropped-vowel '-r' (flickr style)"
    return None


@factor("str_command_prefix", "Structure", "signals", "get- / try- / use- prefix",
        "Only about half of startups get their exact .com; prefixed names are the fallback and sell for roughly "
        "half of the bare word.",
        "-1 to -2", "S22", on=I.COMMAND_PREFIXES)
def _(c):
    if len(c.words) < 2 or c.words[0] not in I.COMMAND_PREFIXES:
        return None
    rest = c.words[1:]
    if len(rest) == 1 and T.zipf(rest[0]) >= 4.0:
        return -1, f"worth about half of {rest[0]}.{c.tld}"
    return -2, f"'{c.words[0]}-' on a weak word"


@factor("str_article_prefix", "Structure", "signals", "'the' prefix",
        "'the' is the most frequent word in sold names (thebakery, theguide).",
        "+1", "S20", on={"the"})
def _(c):
    return (1, "'the' + word") if len(c.words) == 2 and c.words[0] == "the" and T.zipf(c.words[1]) >= 4.0 else None


@factor("str_filler", "Structure", "signals", "Filler words",
        "global, central, world, zone, 247, express: padding that adds length but no meaning.",
        "-1 to -4", "S11 S49", on=I.FILLER_EXTRA)
def _(c):
    fill = [w for w in c.words if w in I.FILLER_EXTRA]
    if len(fill) >= 2:
        return -4, ", ".join(fill)
    if fill and fill[0] not in L.SUFFIXES_WEAK and len(c.words) >= 2:
        return -1, f"'{fill[0]}'"
    return None


@factor("str_blend", "Structure", "signals", "Clever blend",
        "An invented name built from two recognisable words (groupon = group + coupon) reads as a brand with "
        "meaning.",
        "0 or +2", "S22", kinds="brandable")
def _(c):
    if c.kind != "brandable" or len(c.letters) < 6:
        return None
    s = c.letters
    if s.endswith(I.DATED_SUFFIXES):
        return None
    for i in range(3, len(s) - 3):
        if T.zipf(s[:i]) < 4.0 or (right := s[i:]).startswith(_GRAMMAR):
            continue
        if s[i - 1:] in X.common_suffixes() or right in X.common_suffixes():
            return 2, f"{s[:i]} + …{right}"
    return None


_GRAMMAR = ("ing", "ness", "tion", "sion", "ment", "able", "ible", "ally", "ings", "ious", "ous", "ful", "less",
            "est", "ers", "ity", "ive", "ism", "ist")


_ROOTS = T.Inside(I.LATIN_ROOTS)


@factor("str_latin_root", "Structure", "signals", "Latin or Greek root",
        "Coined names built on two roots like bio, terra, nova, lux, vita sound established.",
        "0 or +1", "S22", kinds="brandable")
def _(c):
    if c.kind != "brandable" or not _ROOTS.may(threes(c)):
        return None
    roots = [r for r in I.LATIN_ROOTS if r in c.letters]
    if len(roots) >= 2:
        return 1, " + ".join(roots[:2])
    return None


@factor("str_clipping", "Structure", "signals", "Natural or awkward short form",
        "Accepted clips (auto, info, promo, bio) are fine; chopped-off words (insura, financ) look like mistakes.",
        "+1 / -1", "S12", kinds="words brandable")
def _(c):
    if c.words and any(w in I.CLIPS for w in c.words) and c.kind == "words":
        return 1, next(w for w in c.words if w in I.CLIPS)
    if c.kind == "brandable" and len(c.letters) >= 5 and c.letters in X.common_prefixes():
        return -1, f"'{c.letters}' looks like a cut-off word"
    return None


@factor("str_numeral_suffix", "Structure", "signals", "Roman numeral or company suffix",
        "-ii, -iii, -corp, -intl, -mgmt at the end: reads like a second-choice name.",
        "0 or -2", "S11")
def _(c):
    s = c.letters
    if not s.endswith(I.NUMERAL_SUFFIXES):
        return None
    for suf in I.NUMERAL_SUFFIXES:
        if s.endswith(suf) and len(s) > len(suf) + 2 and T.zipf(s[: -len(suf)]) >= 3.0:
            return -2, f"'-{suf}'"
    return None


@factor("str_tld_length", "Structure", "signals", "Length and extension together",
        "Names of 1 to 5 characters sell for about 1.6 times the market average in strong extensions; for long "
        "names the .com premium shrinks, so .net and .org close the gap.",
        "+1 to +2", "S27")
def _(c):
    n = len(c.sld.replace("-", ""))
    if n <= 5 and c.tld in ("com", "ai", "io", "co", "net", "org"):
        return 2, f"{n} characters in .{c.tld}"
    if n >= 15 and c.tld in ("net", "org"):
        return 1, f"long name: .{c.tld} is close to .com here"
    return None


# =========================================================================== languages and markets
def _never_pinyin() -> re.Pattern:
    """A letter that is followed by one it never stands before in pinyin, inside a syllable or where two of them meet, or that
    never ends one: a single look rules out nearly every name."""
    after: dict[str, set[str]] = {a: set() for a in "abcdefghijklmnopqrstuvwxyz"}
    last = {x[-1] for x in I.PINYIN}
    for x in I.PINYIN:
        for a, b in zip(x, x[1:]):
            after[a].add(b)
    for a in last:
        after[a] |= {x[0] for x in I.PINYIN}
    alike: dict[tuple, str] = {}
    for a, then in after.items():
        key = "".join(sorted(then)), a in last
        alike[key] = alike.get(key, "") + a
    return re.compile("|".join(f"[{a}]" + (f"(?=[^{then}])" if ends else f"(?![{then}])" if then else "") for (then, ends), a in alike.items()))


_NEVER_PINYIN = _never_pinyin()


def _pinyin_parse(s: str) -> list[str] | None:
    """Fewest legal pinyin syllables that spell s, or None."""
    if _NEVER_PINYIN.search(s):
        return None
    n = len(s)
    best: list = [None] * (n + 1)
    best[0] = []
    for i in range(1, n + 1):
        for j in range(max(0, i - 6), i):
            if best[j] is not None and s[j:i] in I.PINYIN and (best[i] is None or len(best[j]) + 1 < len(best[i])):
                best[i] = best[j] + [s[j:i]]
    return best[n]


@factor("lang_pinyin", "Languages & markets", "signals", "Chinese pinyin name",
        "Spells one or two Mandarin syllables (yi, haoren, jinfu): Chinese buyers pay well for short pinyin, "
        "especially lucky syllables.",
        "+1 to +5", "S32", kinds="short brandable")
def _(c):
    if c.kind not in ("brandable", "short") or c.tld not in ("com", "net", "cn", "cc", "co") or T.zipf(c.letters) >= 3:
        return None
    p = _pinyin_parse(c.letters)
    if not p or len(p) > 3:
        return None
    pts = 3 if len(p) <= 2 else 1
    lucky = [x for x in p if x in I.PINYIN_LUCKY]
    if lucky:
        pts += 1 if len(p) == 3 else 2
    return pts, f"{len(p)}-pin: {' '.join(p)}" + (f" (lucky: {', '.join(lucky)})" if lucky else "")


@factor("lang_cn_numbers", "Languages & markets", "signals", "Chinese lucky number pattern",
        "168 (prosperity all the way), 518, 520, 888: Chinese buyers pay up; 14 and 74 sound like 'death'.",
        "+2 / -2", "S32", kinds="numeric")
def _(c):
    if c.kind != "numeric":
        return None
    s = c.sld
    if (seq := next((x for x in I.CN_LUCKY_SEQ if x in s), None)):
        return 2, f"contains {seq}"
    if (seq := next((x for x in I.CN_UNLUCKY_SEQ if x in s), None)):
        return -2, f"contains {seq}"
    return None


@table
def _abroad() -> dict[str, tuple[str, ...]]:
    """An everyday word (3.8 or more) of another language -> the languages it is one in."""
    out: dict[str, tuple[str, ...]] = {}
    for lang in X.LANGS:
        for w, z in X.foreign(lang).items():
            if z >= 3.8:
                out[w] = (*out.get(w, ()), lang)
    return out


@table
def _german_halves() -> tuple[frozenset, frozenset]:
    """Common German words, for the first (unless common in English too) and the second half of a compound."""
    words = [w for w, z in X.foreign("de").items() if z >= 4.0 and len(w) >= 3]
    return frozenset(w for w in words if T.zipf(w) < 4.0), frozenset(words)


@factor("lang_euro_generic", "Languages & markets", "signals", "European generic word",
        "A common German, French, Italian, Portuguese or Dutch word that isn't English (ferienhaus, voyage, "
        "seguros). European end users buy their own language's generics; ferienhaus.de sold for $414,156.",
        "+2 to +4", "S33 S34", kinds="short word words brandable mixed idn")
def _(c):
    s = c.letters
    if not s or T.zipf(s) >= 3.0 or c.kind == "numeric":
        return None
    if s in I.EURO_COMMERCIAL:
        return 4, f"'{s}' is a commercial term"
    langs = _abroad().get(s)
    if langs and len(s) >= 4:
        return 2, f"'{s}' is a common {', '.join(langs)} word"
    # German compounds: two German words joined (autoversicherung)
    first, second = _german_halves()
    for i in range(3, len(s) - 3):
        if s[:i] in first and s[i:] in second:
            return 2, f"German compound {s[:i]} + {s[i:]}"
    return None


@factor("lang_foreign_vulgar", "Languages & markets", "risk", "Rude in another language",
        "Offensive in German, French, Italian, Portuguese, Dutch or Spanish: a problem for global buyers.",
        "0 or -4", "S34", inside=X.bad_foreign)
def _(c):
    bad = X.bad_foreign()
    parts = set(c.words) | {c.letters}
    hit = next((p for p in parts if p in bad and T.zipf(p) < 3.0), None)
    if not hit:
        T.LONG.add(bad)
        hit = next((x for x in longs(c) if x in bad and T.zipf(x) < 3.0), None)
    return (-4, f"'{hit}' is offensive in another language") if hit else None


@factor("lang_cognate", "Languages & markets", "signals", "Understood in many languages",
        "Words spelled the same in English and three or more major languages (hotel, taxi, radio, pizza) have a "
        "global buyer pool.",
        "0 or +2", "S33 S34", kinds="word")
def _(c):
    if c.kind != "word":
        return None
    w = c.words[0]
    langs = [lang for lang in X.LANGS if X.foreign(lang).get(w, 0) >= 3.5]
    if T.spanish().get(w, 0) >= 3.5:
        langs.append("es")
    return (2, f"also a word in {', '.join(langs)}") if len(langs) >= 3 else None


# =========================================================================== end-user demand and buyer pool
def _imp(id_, name, desc, key, table, src, unit=""):
    """An imported-number factor: points from a descending threshold table of (value, points)."""
    @factor(id_, "End-user demand", "market", name, desc + f" Import it as column '{key}'.",
            f"{min(p for _, p in table):+g} to {max(p for _, p in table):+g}", src, kind="import")
    def _(c):
        v = _metric(c, key)
        if v is None:
            return None
        return _pts(table, v), f"{v:,.0f}{unit}"
    return _


_imp("dem_tm_count", "Live trademarks using the word",
     "How many live USPTO trademarks contain the main word: many companies are potential buyers.",
     "tm_count", [(1000, 6), (300, 4), (100, 3), (20, 2), (3, 1)], "S33")
_imp("dem_sec_count", "Public companies using the word",
     "How many SEC EDGAR registrant names contain the word.", "sec_count", [(500, 3), (100, 2), (10, 1)], "S33")
_imp("dem_tm_growth", "Trademark filings growing",
     "New trademark filings with the word in the last 3 years compared with the 3 before (1.0 = flat).",
     "tm_growth", [(1.5, 3), (1.2, 1), (0, 0)], "S33", "x")
_imp("dem_zone_count", "Names registered with the word",
     "How many .com names contain the word as a part (from zone files): a busy word has buyers.",
     "zone_count", [(50_000, 4), (10_000, 3), (2_000, 2), (300, 1)], "S33")
_imp("dem_prefixed_taken", "Startup on a prefixed version",
     "get/try/use + this word in .com is registered (1): that company is a natural buyer for the bare name.",
     "prefixed_taken", [(1, 2)], "S22")
_imp("dem_alt_tld_active", "Brand live on .ai / .io",
     "The same name (or name+ai) runs a site on .ai or .io (1): an upgrade buyer for the .com.",
     "alt_tld_active", [(1, 4)], "S22")
_imp("dem_developed_tlds", "Live sites on other extensions",
     "How many other extensions of the same name run a real website (GoDaddy's auction list gives it as developedTlds): "
     "businesses already using the name are buyers. Names with 3+ drew bids 4.5x as often as similar names on the "
     "17 Dec 2026 list.",
     "developed_tlds", [(3, 3), (1, 2)], "S24")
_imp("dem_keyword_regs", "Registrations containing the name",
     "How many registered domains contain this exact name (GoDaddy's keywordRegistrations): others building on the same "
     "term. 10+ drew bids 4x as often as similar names on the 17 Dec 2026 list.",
     "keyword_regs", [(10, 3), (2, 1)], "S24")


@factor("seo_authority_score", "SEO signals", "market", "Semrush Authority Score",
        "Semrush's 0-100 score of the old site's link profile, which filters out spam links (GoDaddy's auction list "
        "gives it as semrushAs). Most dropped names score 2; 10+ drew bids about 40x as often as similar names on the "
        "17 Dec 2026 list. Import it as column 'authority_score'.",
        "0 to +6", "S24 S25", kind="import")
def _(c):
    v = _metric(c, "authority_score")
    if v is None:
        return None
    return _pts([(20, 6), (10, 4), (5, 2), (3, 1)], v), f"Authority Score {v:.0f}"


@factor("dem_com_developed", "End-user demand", "market", ".com is a working business",
        "For a .net/.org/.io name: a .com that runs a real site means a business may want the match; a free "
        ".com means buyers will pick that instead.",
        "-4 / +1", "S5 S28", kind="lookup")
def _(c):
    if c.tld == "com" or "com_taken" not in c.lookup:
        return None
    if not c.lookup["com_taken"]:
        return -4, ".com is unregistered"
    ns = " ".join(c.lookup.get("com_nameservers") or [])
    if ns and any(h in ns for h in I.HOSTING_NS) and not any(p in ns for p in L.PARKING_NS):
        return 1, ".com hosts a live site"
    return None


@factor("dem_obvious_term", "End-user demand", "signals", "Obvious search term",
        "Very common words and phrases (insurance, car rental) get unsolicited offers: buyers come to you.",
        "0 or +0.5", "S1 S26", kinds="word words")
def _(c):
    if c.kind == "word" and T.zipf(c.words[0]) >= 5.0:
        return 0.5, f"'{c.words[0]}' is an everyday word"
    if c.kind == "words" and _phrase_strength(c) >= 6.0:
        return 0.5, "an everyday phrase"
    return None


# =========================================================================== auction signals (GoDaddy file)
AUCTION_TYPES = {1: "bid auction", 2: "Buy Now", 3: "closeout", 4: "offer"}


@factor("auc_bids", "Auction signals", "market", "Bids already placed",
        "Real bidders are the strongest demand signal in an auction file (a lower bound: bids after the snapshot "
        "are missing).",
        "0 to +10", "S24", kind="import")
def _(c):
    b = _metric(c, "bids")
    if b is None:
        return None
    return round(min(10.0, 3 * math.log1p(b)), 1), f"{b:,.0f} bids"


@factor("auc_conviction", "Auction signals", "market", "Early or fast bidding",
        "Investors avoid bidding early (it starts wars), so bids with days to go, or bids arriving fast, show "
        "conviction.",
        "+2 to +4", "S24", kind="import")
def _(c):
    b, left, seen = _metric(c, "bids"), _metric(c, "hours_left"), _metric(c, "days_seen")
    if not b:
        return None
    if seen and b / max(seen, 1) >= 5:
        return 4, f"{b / max(seen, 1):.0f} bids a day"
    if left is not None and left > 72:
        return 2, f"bid with {left / 24:.0f} days left"
    return None


@factor("auc_passed_over", "Auction signals", "market", "Passed over by bidders",
        "No bids with under 12 hours left, or already in closeout: the market has looked and declined.",
        "-4 to -6", "S24", kind="import")
def _(c):
    b, left, typ = _metric(c, "bids"), _metric(c, "hours_left"), _metric(c, "auction_type")
    if b is None or b > 0:
        return None
    if typ == 3:
        return -6, "in closeout with no bids"
    if left is not None and left < 12:
        return -4, "no bids with under 12 hours left"
    return None


@factor("auc_type", "Auction signals", "market", "Auction type",
        "A bid auction is normal; Buy Now means no one bid at the start price; closeout means it went unsold.",
        "0 to -4", "S24", kind="import")
def _(c):
    t = _metric(c, "auction_type")
    if t is None:
        return None
    if t == 3 and not _metric(c, "bids"):
        return -4, "closeout"
    if t == 2:
        return -1, "Buy Now listing"
    return 0, AUCTION_TYPES.get(int(t), "auction")


@factor("auc_price_value", "Auction signals", "market", "Price against GoDaddy's estimate",
        "Current price divided by GoDaddy's valuation. Valuations of $1,399-1,499 are a known floor that says "
        "little, so they count less.",
        "+3 / -3", "S24", kind="import")
def _(c):
    p, v = _metric(c, "auction_price"), _metric(c, "appraisal")
    if not p or not v:
        return None
    r = p / v
    floor = 1399 <= v <= 1499
    if r <= 0.1 and not floor:
        return 3, f"${p:,.0f} against an estimate of ${v:,.0f}"
    if r >= 1.5:
        return -3, f"price is {r:.1f}x the estimate"
    return None


@factor("auc_bids_value", "Auction signals", "market", "Bids and estimate agree",
        "Many bids and a high estimate confirm each other; a high estimate nobody bids on near the end doesn't.",
        "+3 / -3", "S24", kind="import")
def _(c):
    b, v, left = _metric(c, "bids"), _metric(c, "appraisal"), _metric(c, "hours_left")
    if b is None or not v:
        return None
    if b >= 5 and v >= 2000:
        return 3, f"{b:.0f} bids and a ${v:,.0f} estimate"
    if b == 0 and v >= 2500 and left is not None and left < 24:
        return -3, f"${v:,.0f} estimate but no bids near the end"
    return None


@factor("auc_price_per_bid", "Auction signals", "market", "Broad or narrow interest",
        "Many small bids mean broad interest; a high price from very few bids means two people fighting.",
        "+2 / -2", "S24", kind="import")
def _(c):
    b, p = _metric(c, "bids"), _metric(c, "auction_price")
    if not b or not p:
        return None
    ppb = p / b
    if b >= 8 and ppb <= 30:
        return 2, f"{b:.0f} bids, ${ppb:,.0f} a bid"
    if b <= 2 and p >= 500:
        return -2, f"${p:,.0f} from {b:.0f} bid(s)"
    return None


@factor("auc_momentum", "Auction signals", "market", "Bids rising since yesterday",
        "Compares today's bids with yesterday's file: rising interest is a strong buy signal.",
        "0 to +3", "S24", kind="import")
def _(c):
    b, prev = _metric(c, "bids"), _metric(c, "prev_bids")
    if b is None or prev is None or b <= prev:
        return None
    d = b - prev
    return (3 if d >= 5 else 2 if d >= 2 else 1), f"+{d:.0f} bids since the last file"


@factor("auc_off_peak", "Auction signals", "info", "Ends at a quiet time",
        "Auctions ending overnight in the US or on weekends draw fewer bidders: a buying chance, not a value signal.",
        "not scored", "S24", kind="import")
def _(c):
    h = _metric(c, "end_hour_utc")
    wd = _metric(c, "end_weekday")
    if h is None:
        return None
    quiet = 5 <= h <= 12 or (wd is not None and wd >= 5)
    return (0, "ends at a quiet time: fewer competing bidders") if quiet else None


@factor("auc_value_per_char", "Auction signals", "market", "Estimate per character",
        "GoDaddy's estimate divided by length: a tie-breaker that favours short names with high estimates.",
        "+1 / -1", "S24", kind="import")
def _(c):
    v = _metric(c, "appraisal")
    if not v:
        return None
    per = v / max(1, len(c.sld))
    return (1, f"${per:,.0f} a character") if per >= 500 else (-1, f"${per:,.0f} a character") if per < 25 else None


# =========================================================================== SEO and backlink signals
def _seo(c) -> float | None:
    """Value to expired-domain SEO buyers (0-100), after a 20% cut for Google's 2024 expired-domain abuse policy."""
    if "seo" not in c.cache:
        tf, rd, bl = _metric(c, "trust_flow"), _metric(c, "ref_domains"), _metric(c, "backlinks")
        a = _metric(c, "authority_score")
        if tf is None and rd is None and a is None:
            c.cache["seo"] = None
        else:
            s = _pts([(40, 60), (30, 50), (20, 38), (15, 28), (10, 18), (5, 8)], tf or 0)
            s += _pts([(500, 35), (200, 28), (100, 20), (50, 13), (20, 7), (5, 2)], rd or 0)
            if rd and bl and bl / rd > 50:
                s *= 0.5
            s *= 0.8
            # Semrush Authority Score filters spam links itself, so it stands on its own. GoDaddy's list now gives
            # Majestic as zeros, and dropped names with AS 10-14 drew bids as often as names scoring 80-89.
            if a and a >= 5:
                y = c.lookup.get("age_years")
                y = c.metrics.get("listed_age") if y is None else y
                v = _pts([(25, 82), (20, 76), (15, 70), (10, 62), (5, 48)], a)
                v += 6 if (y or 0) >= 15 else 3 if (y or 0) >= 5 else 0
                s = max(s, v)
            s -= 24 * (_metric(c, "spam_content") or 0)
            c.cache["seo"] = max(0.0, min(100.0, s))
    return c.cache["seo"]


@factor("seo_trust_flow", "SEO signals", "market", "Majestic Trust Flow",
        "Link quality from Majestic. Expired-domain buyers screen for Trust Flow of 10-20+.",
        "0 to +9", "S25", kind="import")
def _(c):
    tf = _metric(c, "trust_flow")
    if tf is None:
        return None
    return _pts([(30, 9), (20, 6), (15, 4), (10, 2), (5, 1)], tf), f"Trust Flow {tf:.0f}"


@factor("seo_link_ratio", "SEO signals", "risk", "Backlinks per linking site",
        "Many links from few sites (50+ each) means sitewide or network links: a spam footprint.",
        "+2 to -5", "S25", kind="import")
def _(c):
    bl, rd = _metric(c, "backlinks"), _metric(c, "ref_domains")
    if not bl or not rd:
        return None
    r = bl / rd
    if r > 200:
        return -5, f"{r:,.0f} links per site"
    if r >= 50:
        return -3, f"{r:,.0f} links per site"
    return (2, f"{r:,.0f} links per site: natural") if r <= 15 and rd >= 10 else None


@factor("seo_tf_per_site", "SEO signals", "market", "Strong links from few sites",
        "High Trust Flow from a handful of sites can be one great link, or a manipulated profile: verify it.",
        "0 or +1", "S25", kind="import")
def _(c):
    tf, rd = _metric(c, "trust_flow"), _metric(c, "ref_domains")
    if tf is None or not rd:
        return None
    return (1, f"TF {tf:.0f} from {rd:.0f} sites (check them)") if tf >= 15 and rd <= 10 else None


_imp_seo = [("seo_pbn", "Private blog network footprint", "pbn_share",
             "Share of linking sites on the same IP block or nameservers (0-1): a link network Google penalises.",
             [(0.5, -10), (0.2, -5)]),
            ("seo_topic_drift", "Topic changed in its history", "topic_drift",
             "1 when archived pages show the site's subject changed (a hallmark of expired-domain abuse).",
             [(1, -10)]),
            ("seo_spam_content", "Spam content in its past", "spam_content",
             "Share of archived snapshots with gambling, pharma or slot content (0-1).",
             [(0.3, -15), (0.01, -5)])]
for _id, _name, _key, _desc, _tab in _imp_seo:
    def _mk(_id=_id, _name=_name, _key=_key, _desc=_desc, _tab=_tab):
        @factor(_id, "SEO signals", "risk", _name, _desc + f" Import it as column '{_key}'.",
                f"{min(p for _, p in _tab)} to 0", "S25 S29", kind="import")
        def _(c):
            v = _metric(c, _key)
            if v is None:
                return None
            pts = _pts(_tab, v)
            return (pts, f"{v:g}") if pts else None
    _mk()


@factor("seo_buyer_value", "SEO signals", "info", "Value to SEO buyers",
        "Expired-domain SEO buyers pay for links, not the name. This separate score, from Majestic links (after a "
        "20% cut for Google's 2024 expired-domain abuse policy) or the Semrush Authority Score and site age, less "
        "half the name's risks, replaces the name score when it's higher. Adult names get no lift.",
        "replaces the score when higher", "S25", kind="import")
def _(c):
    s = _seo(c)
    return (0, f"SEO value {s:.0f}/100") if s else None


@factor("seo_only_asset", "SEO signals", "info", "Only worth its links",
        "Strong links but a weak name: sell it to SEO buyers, don't hold it for end users.",
        "not scored", "S25", kind="import")
def _(c):
    s = _seo(c)
    if not s or s < 40 or c.kind in ("word",) or _phrase_strength(c) > 0:
        return None
    return 0, "its value is the links, not the name"


@factor("seo_pageviews", "SEO signals", "market", "Visitors before it expired",
        "Pageviews GoDaddy recorded on the expiring name: residual or type-in traffic. Halved when the link "
        "profile looks spammy.",
        "0 to +7", "S24", kind="import")
def _(c):
    pv = _metric(c, "pageviews")
    if pv is None:
        return None
    pts = _pts([(1000, 7), (300, 5), (100, 3), (20, 1)], pv)
    bl, rd = _metric(c, "backlinks"), _metric(c, "ref_domains")
    if pts and bl and rd and bl / rd > 50:
        pts /= 2
    return (pts, f"{pv:,.0f} pageviews") if pts else None


@factor("seo_pageviews_per_dollar", "SEO signals", "market", "Traffic for the price",
        "Pageviews per dollar of current price: cheap traffic.",
        "0 or +3", "S24", kind="import")
def _(c):
    pv, p = _metric(c, "pageviews"), _metric(c, "auction_price")
    if not pv or not p:
        return None
    return (3, f"{pv / p:,.1f} pageviews per $") if pv / p >= 5 and pv >= 50 else None


# =========================================================================== registry, DNS and history
def _date(v) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _statuses(c) -> set[str]:
    return {s.lower().replace(" ", "") for s in (c.lookup.get("statuses") or [])}


@factor("reg_lifecycle", "Registry & history", "market", "Where it is in the drop cycle",
        "Pending delete will drop in days; redemption usually drops; an auto-renew past expiry means the "
        "registrar holds it for its own auction.",
        "+3 to -2", "S28", kind="lookup")
def _(c):
    st = _statuses(c)
    if not st:
        return None
    if "pendingdelete" in st:
        return 3, "pending delete: drops within days"
    if "redemptionperiod" in st:
        return 1, "in redemption"
    if "autorenewperiod" in st:
        return -2, "auto-renewed by the registry: the registrar is auctioning it"
    return None


@factor("reg_renewed", "Registry & history", "risk", "Already renewed",
        "The expiry date moved forward, or the record changed in the last week with a later expiry: the owner "
        "kept it and it will not drop.",
        "-2 to -10", "S28", kind="lookup")
def _(c):
    exp, upd = _date(c.lookup.get("expires")), _date(c.lookup.get("updated"))
    if not exp:
        return None
    now = datetime.now(timezone.utc)
    st = _statuses(c)
    if (exp - now).days > 300 and "autorenewperiod" not in st and "pendingdelete" not in st \
            and "redemptionperiod" not in st and upd and (now - upd).days <= 7:
        return -10, f"renewed: now expires {exp:%Y-%m-%d}"
    return None


@factor("reg_hold", "Registry & history", "risk", "Suspended by the registry",
        "serverHold or clientHold means the name was switched off, often for abuse or non-payment disputes.",
        "-4 to -15", "S28", kind="lookup")
def _(c):
    st = _statuses(c)
    if "serverhold" in st:
        return -15, "serverHold: suspended by the registry"
    if "clienthold" in st:
        return -4, "clientHold: suspended by the registrar"
    return None


@factor("reg_age_ratio", "Registry & history", "market", "Continuously registered",
        "Registry creation date compared with GoDaddy's age: if the registry says it's much younger, it dropped "
        "before (and dropped names are twice as likely to have been abused).",
        "+2 / -2", "S28", kind="lookup")
def _(c):
    created = _date(c.lookup.get("created"))
    listed = _metric(c, "listed_age")
    if not created or not listed or listed < 2:
        return None
    age = (datetime.now(timezone.utc) - created).days / 365.25
    r = age / listed
    if r < 0.5:
        return -2, f"registry age {age:.0f} y vs {listed:.0f} y: it dropped before"
    if r >= 0.9 and age >= 10:
        return 2, f"held continuously for {age:.0f} years"
    return None


@factor("reg_pre2000", "Registry & history", "market", "Registered before 2000",
        "Continuously held since the 1990s: early names are disproportionately strong.",
        "0 or +3", "S4", kind="lookup")
def _(c):
    d = _date(c.lookup.get("created"))
    return (3, f"since {d.year}") if d and d.year < 2000 else None


@factor("reg_registrar_class", "Registry & history", "market", "Who held it",
        "A corporate brand-protection registrar (MarkMonitor, CSC) means a company owned it; drop-catch and "
        "investor registrars mean it already cycled through investors.",
        "+2 / -1", "S28", kind="lookup")
def _(c):
    r = (c.lookup.get("registrar") or "").lower()
    if not r:
        return None
    if any(x in r for x in I.CORPORATE_REGISTRARS):
        return 2, f"held at {c.lookup['registrar']} (a company)"
    if any(x in r for x in I.INVESTOR_REGISTRARS):
        return -1, f"held at {c.lookup['registrar']} (investors)"
    return None


@factor("reg_hosting_ns", "Registry & history", "market", "Ran on real hosting",
        "Nameservers at Cloudflare, AWS, Shopify, Wix...: it ran a real site, so it may carry type-in traffic.",
        "+2 / -1", "S28", kind="lookup")
def _(c):
    ns = " ".join(c.lookup.get("nameservers") or []).lower()
    if not ns:
        return None
    if any(p in ns for p in L.PARKING_NS) or any(p in ns for p in I.EXPIRY_PARKING_NS):
        return None
    hit = next((h for h in I.HOSTING_NS if h in ns), None)
    return (2, f"hosted on {hit}") if hit else None


@factor("reg_email", "Registry & history", "info", "Email was in use",
        "Mail records mean people emailed this name: real past use, but you will receive the previous owner's "
        "mail. Never turn on catch-all for it.",
        "+2 / -5", "S29", kind="lookup")
def _(c):
    if not c.lookup.get("mx"):
        return None
    sensitive = {name for name, _, _ in c.industries()} & {"legal", "health", "finance", "insurance"}
    if sensitive:
        return -5, "had email for a " + min(sensitive) + " business: sensitive mail will keep arriving"
    return 2, "had email: it was really used"


@factor("reg_live_site", "Registry & history", "market", "Pointed to a real site",
        "Resolved to an address that isn't a parking page before it expired.",
        "0 or +1", "S28", kind="lookup")
def _(c):
    return (1, "resolved to a site") if c.lookup.get("a_record") and not c.lookup.get("parked_ip") else None


@factor("reg_registrant_org", "Registry & history", "market", "Owned by a named company",
        "The registry record shows a company name (not privacy): a business let it go.",
        "0 or +1", "S28", kind="lookup")
def _(c):
    org = (c.lookup.get("registrant_org") or "").strip()
    if not org or re.search(r"privacy|redact|proxy|whois|protect|guard", org, re.I):
        return None
    return 1, f"owned by {org[:40]}"


_imp_reg = [
    ("reg_churn", "Dropped and re-registered before", "churn", "How many times the name was deleted and "
     "registered again (zone history).", [(4, -8), (2, -3)], "risk", "S28"),
    ("reg_catch_history", "Caught at the drop before", "catch_history", "1 if it was caught on its delete day before "
     "(investors fought for it); -1 if caught then deleted within a year.", [(1, 3), (-0.5, 0), (-1, -3)], "market", "S28"),
    ("reg_cert_history", "Certificates issued", "cert_count", "Number of TLS certificates in public logs (crt.sh): "
     "a site really ran on it.", [(20, 3), (5, 1)], "market", "S28"),
    ("reg_dangling", "Other domains depend on it", "dangling", "1 if other domains still use it as a nameserver or "
     "CNAME target: traffic you inherit and a security duty.", [(1, -5)], "risk", "S28"),
    ("reg_ex_gov", "Previously a government or school site", "ex_gov", "1 if archived pages show a government, "
     "school or council owned it: attracts abuse reports and gambling-spam buyers.", [(1, -10)], "risk", "S29"),
    ("reg_cluster", "Part of a portfolio dump", "cluster_size", "Names expiring together from the same owner: "
     "a portfolio being let go (mixed signal).", [(20, 1)], "info", "S24"),
    ("reg_malware_age", "Malware or phishing history", "malware_months", "Months since it last appeared on a "
     "malware or phishing feed (URLhaus, ThreatFox, PhishTank).", [(36, -5), (12, -10), (0, -20)], "risk", "S29"),
    ("reg_dbl", "On a spam blocklist", "dbl_listed", "1 if listed on a domain blocklist (licensed Spamhaus DBL or "
     "similar): email from it won't deliver.", [(1, -15)], "risk", "S29"),
    ("reg_disposable", "On disposable-email lists", "disposable_email", "1 if listed as a throwaway email domain.",
     [(1, -10)], "risk", "S29"),
    ("reg_brand_ppc", "Parked with brand ads before", "brand_ppc", "1 if old parked pages showed ads for a brand: "
     "evidence a complainant can use.", [(1, -5)], "risk", "S30"),
]
for _id, _name, _key, _desc, _tab, _pillar, _src in _imp_reg:
    def _mk(_id=_id, _name=_name, _key=_key, _desc=_desc, _tab=_tab, _pillar=_pillar, _src=_src):
        @factor(_id, "Registry & history", _pillar, _name, _desc + f" Import it as column '{_key}'.",
                f"{min(p for _, p in _tab):+g} to {max(p for _, p in _tab):+g}", _src, kind="import")
        def _(c):
            v = _metric(c, _key)
            if v is None:
                return None
            if _key == "malware_months":
                pts = -5 if v >= 36 else -10 if v >= 12 else -20
            elif _key == "catch_history":
                pts = 3 if v >= 1 else -3 if v <= -1 else 0
            else:
                pts = _pts(_tab, v)
            return (pts, f"{v:g}") if pts or _pillar == "info" else None
    _mk()


# =========================================================================== sales history (NameBio statistics)
def _has_kw(c) -> bool:
    return bool(c.sales and c.sales.keywords and c.words)


def _wstats(c) -> list[tuple]:
    """(word, position, count, average, record, std dev) for each word, at its position in the name."""
    if "wstats" not in c.cache:
        out = []
        if _has_kw(c):
            for i, w in enumerate(c.words):
                if len(c.words) == 1:
                    allp = c.sales.all_positions(w)
                    pos = "exact" if allp["exact"][0] >= 3 else max(("start", "end"), key=lambda p: allp[p][0])
                    out.append((w, pos, *allp[pos]))
                else:
                    pos = _position(c, i)
                    out.append((w, pos, *c.sales.kw4(w, pos)))
        c.cache["wstats"] = out
    return c.cache["wstats"]


def _lognormal(n: float, avg: float, sd: float) -> tuple[float, float]:
    """(median, sigma) of a lognormal with this mean and spread: sale prices are heavily skewed."""
    if avg <= 0:
        return 0.0, 0.0
    if n < 2 or sd <= 0:
        return avg, 1.0
    s2 = math.log(1 + (sd / avg) ** 2)
    return math.exp(math.log(avg) - s2 / 2), math.sqrt(s2)


def _typical(n, avg, mx, sd) -> float:
    """A typical sale price: the lognormal median, or the average without the record sale for tiny samples."""
    if n <= 0:
        return 0.0
    if n < 5:
        return (n * avg - mx) / (n - 1) if n > 1 else avg * 0.5
    return _lognormal(n, avg, sd)[0]


def _tld_stats(c, tld: str | None = None) -> dict | None:
    return c.sales.tld(tld or c.tld) if c.sales and c.sales.tlds else None


def _tld_factor(c) -> float:
    """Price level of this extension relative to .com, from 3-year sales averages."""
    if c.tld == "com":
        return 1.0
    t, com = _tld_stats(c), _tld_stats(c, "com")
    if t and com and com.get("3y_price_avg"):
        return max(0.05, min(1.2, t.get("3y_price_avg", 0) / com["3y_price_avg"]))
    return (c.tld_info["pts"] / 20) ** 2


def _pattern(c) -> str | None:
    s = c.sld
    if c.tld != "com" or "-" in s:
        return None
    if s.isdigit() and 3 <= len(s) <= 5:
        return "N" * len(s)
    if s.isalpha() and len(s) == 3:
        return "LLL"
    if s.isalpha() and len(s) == 4:
        if T.cv_pattern(s) == "CVCV":
            return "CVCV"
        return "LLLL_chips" if all(ch in L.CHINESE_PREMIUM for ch in s) else "LLLL"
    return None


def _renewal(c) -> float:
    return _metric(c, "renewal_price") or c.tld_info["renew"]


def _acq(c) -> float:
    """What it costs to get: the auction price, your own figure, or a registration fee."""
    return _metric(c, "auction_price") or _metric(c, "acq_cost") or _renewal(c)


def _price(c) -> float | None:
    """Estimated retail sale price from NameBio history (keywords, extension level, length)."""
    if "price" in c.cache:
        return c.cache["price"]
    p = None
    pat = _pattern(c)
    if not c.sales:
        pass  # the economics layer needs imported sales history
    elif pat:
        p = I.COM_FLOORS[pat] * 3  # retail runs about 2-4x the wholesale floor
    elif _has_kw(c):
        ws = _wstats(c)
        good = [_typical(n, a, m, s) for _, _, n, a, m, s in ws if n >= 3]
        if good:
            p = math.exp(sum([math.log(max(g, 1.0)) for g in good]) / len(good))
            p *= 0.3 ** (len(ws) - len(good))
            p *= _tld_factor(c)
            n = len(c.letters)
            p *= 0.5 if n > 20 else 0.7 if n > 15 else 1.0
            if "-" in c.sld:
                p *= 0.5
    c.cache["price"] = p
    return p


def _str(c) -> float | None:
    """Expected yearly sell-through: 1.5% base, scaled by keyword depth, length and extension liquidity."""
    if "str" not in c.cache:
        c.cache["str"] = _find_str(c)
    return c.cache["str"]


def _find_str(c) -> float | None:
    p = _price(c)
    if p is None:
        return None
    base = 0.015
    ws = _wstats(c)
    depth = min([w[2] for w in ws]) if ws else 30 if _pattern(c) else 0
    base *= 2.0 if depth >= 100 else 1.5 if depth >= 30 else 1.0 if depth >= 10 else 0.6 if depth >= 3 else 0.3
    n = len(c.letters) or len(c.sld)
    base *= 1.3 if n <= 8 else 0.7 if n > 15 else 1.0
    base *= (0.4, 0.7, 1.0, 1.3)[min(3, c.tld_info["liquidity"])]
    return max(0.002, min(0.10, base))


def _money(v: float) -> str:
    return f"${v:,.0f}"


@factor("sal_depth", "Sales history", "econ", "Dollar depth of the weakest word",
        "Total reported sales (count x average) of the weakest word in its position. On a day's GoDaddy list, "
        "two-word .coms whose weaker word had $100k+ of sales drew bids 6 times as often as those under $10k.",
        "-2 to +4", "S18 S35", kind="import", kinds="word words mixed")
def _(c):
    ws = _wstats(c)
    if not ws:
        return None
    w, pos, n, a, *_ = min(ws, key=lambda x: x[2] * x[3])
    vol = n * a
    if n == 0:
        return -2, f"'{w}' has no sales as the {pos} word"
    pts = _pts([(500_000, 4), (100_000, 3), (10_000, 1)], vol)
    return pts, f"'{w}' as the {pos} word: {n:,.0f} sales, {_money(vol)} in total"


@factor("sal_typical_price", "Sales history", "econ", "Typical price of each word",
        "The typical (median-like) sale price of each word in its position, ignoring the single record sale. The "
        "weakest word sets the level.",
        "-1 to +3", "S18 S35", kind="import", kinds="word words mixed")
def _(c):
    ws = _wstats(c)
    if not ws:
        return None
    t = min(_typical(n, a, m, s) for _, _, n, a, m, s in ws)
    if t <= 0:
        return -1, "a word has no sales to price it"
    return _pts([(5000, 3), (2500, 2), (1000, 1)], t), f"typical sale {_money(t)}"


@factor("sal_record", "Sales history", "econ", "Record sale with these words",
        "The highest reported sale using these words in these positions: the upside a buyer can imagine.",
        "-1 to +1", "S18 S35", kind="import", kinds="word words mixed")
def _(c):
    ws = _wstats(c)
    if not ws:
        return None
    w, pos, n, a, mx, s = max(ws, key=lambda x: x[4])
    if n == 0:
        return None
    return (_pts([(100_000, 1)], mx) if mx >= 10_000 else -1), f"'{w}' as {pos} word sold for up to {_money(mx)}"


@factor("sal_position_fit", "Sales history", "econ", "Word in its best position",
        "Some words sell at the start (pay-), others at the end (-hub). A word used where it rarely sells loses "
        "value; one used where it sells for more gains.",
        "+1 / -2", "S18 S35", kind="import", kinds="words")
def _(c):
    if c.kind != "words" or not _has_kw(c):
        return None
    for i, w in enumerate(c.words):
        allp = c.sales.all_positions(w)
        pos = _position(c, i)
        best = max(("start", "end", "middle"), key=lambda p: allp[p][0])
        if allp[best][0] >= 30 and allp[pos][0] / allp[best][0] < 0.1:
            return -2, f"'{w}' sells as the {best} word ({allp[best][0]:,.0f} sales), rarely as the {pos} ({allp[pos][0]:,.0f})"
    for i, w in enumerate(c.words):
        allp = c.sales.all_positions(w)
        pos = _position(c, i)
        other = [allp[p][1] for p in ("start", "end") if p != pos and allp[p][0] >= 10]
        if allp[pos][0] >= 10 and other and allp[pos][1] >= 1.3 * max(other):
            return 1, f"'{w}' sells for more as the {pos} word"
    return None


@factor("sal_exact_comps", "Sales history", "econ", "The word sold on its own",
        "A one-word name whose word has sold by itself (exact match) before: direct comparable sales.",
        "+1 to +3", "S18", kind="import", kinds="word")
def _(c):
    if c.kind != "word" or not _has_kw(c):
        return None
    n, a, mx, sd = c.sales.kw4(c.words[0], "exact")
    if n == 0:
        return None
    t = _typical(n, a, mx, sd)
    if n >= 3 and t >= 5000:
        return 3, f"sold alone {n:,.0f} times, typically {_money(t)}"
    return 1, f"sold alone {n:,.0f} time(s)"


@factor("sal_compound_comps", "Sales history", "econ", "The whole term has sold",
        "The joined term itself (realestate, carinsurance) appears in sales: comparables exist for this exact "
        "phrase.",
        "0 or +3", "S18 S35", kind="import", kinds="words")
def _(c):
    if c.kind != "words" or not _has_kw(c):
        return None
    if c.letters not in c.sales.keywords:
        return None
    n = sum(v[0] for v in c.sales.all_positions(c.letters).values())
    return (3, f"'{c.letters}' appears in {n:,.0f} sales") if n else None


@factor("sal_upper_tail", "Sales history", "econ", "Chance of a $5,000+ sale",
        "Share of this word's sales estimated above $5,000, from the spread of its prices.",
        "0 or +1", "S18 S26", kind="import", kinds="word words mixed")
def _(c):
    ws = [x for x in _wstats(c) if x[2] >= 10]
    if not ws:
        return None
    w, pos, n, a, mx, sd = max(ws, key=lambda x: x[3])
    med, sig = _lognormal(n, a, sd)
    if not med or not sig:
        return None
    share = 1 - 0.5 * (1 + math.erf((math.log(5000) - math.log(med)) / (sig * math.sqrt(2))))
    pts = 1 if share >= 0.25 else 0
    return (pts, f"about {share:.0%} of '{w}' sales top $5,000") if pts else None


@factor("sal_dispersion", "Sales history", "econ", "Big sales happen",
        "Prices for the word vary a lot (a few big sales among many small ones). On the auction list, wide "
        "spreads went with more bidding.",
        "0 or +1", "S35", kind="import", kinds="word words mixed")
def _(c):
    ws = [x for x in _wstats(c) if x[2] >= 20 and x[3] > 0]
    if not ws:
        return None
    cv = max(x[5] / x[3] for x in ws)
    return (1, f"price spread {cv:.1f}x the average") if cv >= 3 else None


@factor("sal_buyer_breadth", "Sales history", "econ", "How many sales use the word",
        "Sales of the main word in any position: a broad buyer pool.",
        "-1 to +1", "S18", kind="import", kinds="word words mixed")
def _(c):
    h = _head(c)
    if not h or not _has_kw(c):
        return None
    n = sum(v[0] for v in c.sales.all_positions(h).values())
    if n < 5:
        return -1, f"'{h}' appears in {n:,.0f} sales"
    pts = _pts([(1000, 1)], n)
    return (pts, f"'{h}' appears in {n:,.0f} sales") if pts else None


@factor("sal_kw_momentum", "Sales history", "econ", "Word selling more than before",
        "Sales of the word in the last year against its 5-year average (needs a keyword file with yearly "
        "columns).",
        "-3 to +3", "S27", kind="import", kinds="word words mixed")
def _(c):
    if not _has_kw(c):
        return None
    for w in c.words:
        t = c.sales.trend(w)
        if t and t[1] >= 10:
            r = t[0] / (t[1] / 5)
            pts = 3 if r >= 1.5 else 1 if r >= 1.2 else -3 if r <= 0.6 else -1 if r <= 0.8 else 0
            if pts:
                return pts, f"'{w}': {t[0]:,.0f} sales last year vs {t[1] / 5:,.0f} a year on average"
    return None


@factor("eco_price", "Investment economics", "econ", "Estimated resale price",
        "What the name would typically sell for to an end user, estimated from its words' sales, the extension's "
        "price level and length (or a pattern floor for short .coms).",
        "-2 to +4", "S18 S26", kind="import", kinds="numeric short word words mixed idn")
def _(c):
    p = _price(c)
    if p is None:
        return None
    return (_pts([(10_000, 4), (5000, 3), (2000, 2), (800, 1)], p) if p >= 250 else -2), f"about {_money(p)}"


@factor("eco_sell_through", "Investment economics", "econ", "Expected yearly sell-through",
        "The chance it sells in a given year. Portfolios average 1-2% a year; deep keywords, short names and "
        "liquid extensions sell more often.",
        "-2 to +2", "S26", kind="import", kinds="numeric short word words mixed idn")
def _(c):
    s = _str(c)
    if s is None:
        return None
    return (2 if s >= 0.03 else -2 if s <= 0.005 else 0), f"about {s:.1%} a year"


@factor("eco_ev_year", "Investment economics", "econ", "Expected profit per year held",
        "Chance of selling x price after a 15% commission, minus the renewal fee.",
        "-3 to +3", "S26", kind="import", kinds="numeric short word words mixed idn")
def _(c):
    p, s = _price(c), _str(c)
    if p is None or s is None:
        return None
    ev = s * p * 0.85 - _renewal(c)
    pts = 3 if ev >= 100 else 1 if ev >= 25 else 0 if ev >= 0 else -3 if ev < -_renewal(c) / 2 else -2
    return pts, f"{'+' if ev >= 0 else '-'}{_money(abs(ev))} a year"


@factor("eco_break_even", "Investment economics", "econ", "Sell-through needed to break even",
        "Renewal fee divided by the net sale price: a $200 name needs about 4% a year just to pay its renewals.",
        "-4 to +2", "S26", kind="import", kinds="numeric short word words mixed idn")
def _(c):
    p = _price(c)
    if not p:
        return None
    need = _renewal(c) / (p * 0.85)
    pts = 2 if need <= 0.005 else -4 if need > 0.05 else -2 if need > 0.02 else 0
    return pts, f"needs {need:.1%} a year"


@factor("eco_payback", "Investment economics", "econ", "Payback multiple",
        "Estimated price divided by what it costs to get plus three years of renewals.",
        "-3 to +2", "S26", kind="import", kinds="numeric short word words mixed idn")
def _(c):
    p = _price(c)
    if not p:
        return None
    m = p / (_acq(c) + 3 * _renewal(c))
    return (2 if m >= 20 else -3 if m < 3 else 0), f"{m:,.0f}x the 3-year cost"


@factor("eco_hold_years", "Investment economics", "econ", "Expected years to sell",
        "One divided by the sell-through rate: how long you're likely to hold it.",
        "-2 to +1", "S26", kind="import", kinds="numeric short word words mixed idn")
def _(c):
    s = _str(c)
    if s is None:
        return None
    y = 1 / s
    return (1 if y < 15 else -2 if y > 60 else 0), f"about {y:,.0f} years"


@factor("eco_bin_band", "Investment economics", "econ", "Fits a Buy Now price",
        "Names worth $1,000-5,000 sell well at a fixed Buy Now price; under $300 barely covers fees.",
        "-1 / +1", "S26", kind="import", kinds="numeric short word words mixed idn")
def _(c):
    p = _price(c)
    if p is None:
        return None
    return (1, "Buy Now range") if 1000 <= p <= 5000 else (-1, "too cheap to list") if p < 300 else None


@factor("eco_lease_to_own", "Investment economics", "econ", "Suits lease-to-own",
        "$2,500-25,000 commercial names in liquid extensions sell on payment plans, at about 35% higher average "
        "prices than Buy Now (59% of plans complete).",
        "0 or +2", "S26", kind="import", kinds="numeric short word words mixed idn")
def _(c):
    p = _price(c)
    if p is None or not (2500 <= p <= 25_000) or c.tld_info["liquidity"] < 2 or not c.industries():
        return None
    return 2, f"lease-to-own candidate (~{_money(p * 0.65 * 1.35)} expected after cancellations)"


@factor("eco_liquidation", "Investment economics", "econ", "What you could dump it for",
        "Wholesale value (what other investors pay): the downside protection if no end user comes.",
        "-1 to +2", "S26", kind="import", kinds="numeric short word words mixed idn")
def _(c):
    p = _price(c)
    if p is None:
        return None
    pat = _pattern(c)
    if pat:
        floor = I.COM_FLOORS[pat]
    else:
        t = _tld_stats(c)
        wr = (t["wholesale_avg"] / t["retail_avg"]) if t and t.get("retail_avg") and t.get("wholesale_avg") else 0.3
        floor = p * max(0.1, min(0.5, wr))
    acq = _acq(c)
    if floor >= 1.5 * acq and floor >= 200:
        return 2, f"wholesale about {_money(floor)}"
    if floor < 0.5 * acq:
        return -1, f"wholesale about {_money(floor)}, below its cost"
    return None


@factor("eco_retail_spread", "Investment economics", "econ", "Retail over wholesale",
        "How much more end users pay than investors in this extension: a wide spread rewards holding for retail.",
        "0 or -1", "S26", kind="import", same=True)
def _(c):
    t = _tld_stats(c)
    if not t or not t.get("wholesale_avg") or not t.get("retail_avg"):
        return None
    r = t["retail_avg"] / t["wholesale_avg"]
    return (-1, f"retail only {r:.1f}x wholesale") if r < 1.5 else None


@factor("eco_floor_class", "Investment economics", "econ", "Liquid .com pattern",
        "LLL, NNN, NNNN, CVCV and premium LLLL .coms trade between investors at known floors: easy to resell.",
        "0 or +2", "S26", kind="auto", kinds="numeric short word idn")
def _(c):
    pat = _pattern(c)
    if not pat or pat in ("LLLL", "NNNNN"):
        return None
    return 2, f"{pat.replace('_chips', ' (chips)')}.com floor about {_money(I.COM_FLOORS[pat])}"


@factor("eco_floor_drawdown", "Investment economics", "econ", "Pattern prices falling",
        "Median price of this pattern over 3 years (-0.3 = down 30%). JHN.net fell from $3,010 to $331.",
        "0 or -3", "S26", kind="import")
def _(c):
    v = _metric(c, "pattern_change_3y")
    return (-3, f"{v:+.0%} in 3 years") if v is not None and v <= -0.3 else None


@factor("eco_wholesale_market", "Investment economics", "econ", "Investor-only extension",
        "Most sales in this extension are cheap trades between investors: hard to reach end users.",
        "0 or -2", "S26", kind="import", same=True)
def _(c):
    t = _tld_stats(c)
    if not t or not t.get("all_sale_count"):
        return None
    ws = t.get("all_wholesale_sale_count", 0) / t["all_sale_count"]
    return (-2, f"{ws:.0%} of sales are wholesale") if ws > 0.7 and t.get("all_price_avg", 0) < 500 else None


@factor("eco_best_extension", "Investment economics", "econ", "Keyword's best-selling extension",
        "1 if this extension is where the keyword sells best, 0 if it sells far better elsewhere.",
        "-2 / +2", "S18", kind="import")
def _(c):
    v = _metric(c, "best_tld")
    if v is None:
        return None
    return (2, "its best extension") if v >= 1 else (-2, "sells better in another extension")


@factor("eco_name_history", "Investment economics", "econ", "This exact name's sales history",
        "A past sale above today's cost is a strong comparable; repeated unsold drops are a warning.",
        "-3 to +4", "S18 S24", kind="import")
def _(c):
    last, drops = _metric(c, "last_sale"), _metric(c, "unsold_drops")
    if last and last >= 2 * _acq(c):
        return 4, f"sold before for {_money(last)}"
    if drops and drops >= 2:
        return -3, f"went unsold {drops:.0f} times"
    return None


@factor("eco_tld_momentum", "Investment economics", "econ", "Extension sales trend",
        "Dollar sales in the extension last year against its yearly average over the 4 years before, compared "
        "with .com's own trend: falling behind .com is a warning sign.",
        "-2 to 0", "S27", kind="import", same=True)
def _(c):
    def ratio(t):
        if not t or not t.get("5y_price_sum"):
            return None
        prior = (t["5y_price_sum"] - t.get("1y_price_sum", 0)) / 4
        return t.get("1y_price_sum", 0) / prior if prior > 0 else None
    if c.tld == "com":
        return None
    r, rc = ratio(_tld_stats(c)), ratio(_tld_stats(c, "com"))
    if r is None or not rc:
        return None
    rel = r / rc
    pts = -2 if rel <= 0.7 else -1 if rel <= 0.9 else 0  # rising trends showed no lift: penalty only
    return (pts, f".{c.tld} sales trend {rel:.1f}x .com's") if pts else None


@factor("eco_tld_recent", "Investment economics", "econ", "Extension hot right now",
        "Sales in the last 3 months (x4) against the last year: an extension that is cooling off.",
        "0 or -1", "S27", kind="import", same=True)
def _(c):
    t = _tld_stats(c)
    if not t or t.get("1y_sale_count", 0) < 40:
        return None
    r = t.get("3m_sale_count", 0) * 4 / t["1y_sale_count"]
    # a rising extension showed no extra bids (it attracts speculators, not buyers), so only a cooling one counts
    return (-1, f"selling {r:.1f}x as fast lately") if r <= 0.6 else None


@factor("eco_tld_price_trend", "Investment economics", "econ", "Extension prices rising or falling",
        "Average sale price in the extension last year against its 5-year average.",
        "-1 / +1", "S27", kind="import", same=True)
def _(c):
    t = _tld_stats(c)
    if not t or not t.get("5y_price_avg") or t.get("1y_sale_count", 0) < 40:
        return None
    r = t.get("1y_price_avg", 0) / t["5y_price_avg"]
    return (1, f"prices {r:.1f}x the 5-year average") if r >= 1.25 else (-1, f"prices {r:.1f}x the 5-year average") if r <= 0.75 else None


@factor("eco_tld_end_users", "Investment economics", "econ", "End users buy in this extension",
        "Share of the extension's sales that went to end users (retail) rather than investors.",
        "-1 / +1", "S26", kind="import", same=True)
def _(c):
    t = _tld_stats(c)
    if not t or t.get("all_sale_count", 0) < 50:
        return None
    r = t.get("all_retail_sale_count", 0) / t["all_sale_count"]
    return (1, f"{r:.0%} retail") if r >= 0.3 else (-1, f"only {r:.0%} retail") if r <= 0.05 else None


@factor("eco_market_cycle", "Investment economics", "econ", "Market cycle",
        "The whole market's .com prices last year against the 5-year average: buy cheaper in downturns, expect "
        "less when it's hot... the index tracks tech stocks.",
        "-1 / +1", "S27", kind="import", same=True)
def _(c):
    com = _tld_stats(c, "com")
    if not com or not com.get("5y_price_avg"):
        return None
    r = com.get("1y_price_avg", 0) / com["5y_price_avg"]
    return (1, f".com prices {r:.2f}x the 5-year average: a rising market") if r >= 1.15 else \
        (-1, f".com prices {r:.2f}x the 5-year average: a soft market") if r <= 0.85 else None


@factor("eco_niche_concentration", "Investment economics", "econ", "Too many like it in your portfolio",
        "Share of your portfolio already in the same keyword or extension (0-1): concentration risk.",
        "0 to -4", "S26", kind="import")
def _(c):
    v = _metric(c, "portfolio_share")
    if v is None:
        return None
    return (-4, f"{v:.0%} of your names") if v > 0.3 else (-2, f"{v:.0%} of your names") if v > 0.15 else None


@factor("eco_renewal_burden", "Investment economics", "econ", "Renewal above your usual",
        "Renewal fee more than 3x your portfolio's average (import 'portfolio_avg_renewal').",
        "0 or -2", "S26", kind="import")
def _(c):
    avg = _metric(c, "portfolio_avg_renewal")
    if not avg:
        return None
    r = _renewal(c)
    return (-2, f"{_money(r)}/yr vs your {_money(avg)}") if r > 3 * avg else None


# =========================================================================== risk and policy
@factor("pol_tranco_near", "Policy & legal", "risk", "One typo from a top website",
        "Rank of a top-100k website one typo away (from the Tranco list; import as 'tranco_near_rank'). About 99% "
        "of typosquats are one edit away, and complainants win most disputes.",
        "-10 to -30", "S30", kind="import")
def _(c):
    r = _metric(c, "tranco_near_rank")
    if r is None or r <= 0 or (c.kind == "word" and T.zipf(c.words[0]) >= 4.0):
        return None
    if r <= 10_000:
        return (-30 if r <= 1000 else -25), f"one typo from the #{r:,.0f} website"
    return (-10, f"one typo from the #{r:,.0f} website") if r <= 100_000 else None


@factor("pol_brand_commerce", "Policy & legal", "risk", "Brand plus login / shop / pay",
        "A famous brand next to login, shop, pay, wallet or support is a phishing pattern: certain to be lost in a "
        "dispute and often blocked.",
        "-20", "S30", on=_SHORT_BRANDS, inside=_BIG_BRANDS)
def _(c):
    brand = _find_brand(c)
    if not brand:
        return None
    word = next((w for w in I.BRAND_COMMERCE if w in c.letters.replace(brand, " ")), None)
    return (-20, f"{brand} + {word}") if word else None


@factor("pol_authority", "Policy & legal", "risk", "Sounds official",
        "gov, police, passport, irs, dmv: impersonating authorities draws takedowns and complaints.",
        "-6 to -10", "S29", on=I.AUTHORITY_ACRONYMS, inside=I.AUTHORITY_WORDS)
def _(c):
    w = next((x for x in c.words if x in I.AUTHORITY_ACRONYMS), None)
    if w or (c.kind == "short" and c.letters in I.AUTHORITY_ACRONYMS):
        return -10, f"'{w or c.letters}'"
    w = _has(c, I.AUTHORITY_WORDS)
    return (-6, f"'{w}'") if w else None


@factor("pol_crypto_scam", "Policy & legal", "risk", "Crypto-scam wording",
        "airdrop, giveaway, recover, walletconnect with crypto words: classic scam names, blocked quickly.",
        "-5 to -12", "S29 S30", inside=I.CRYPTO_SCAM)
def _(c):
    w = _has(c, I.CRYPTO_SCAM)
    if not w or not _has(c, I.CRYPTO_CONTEXT):
        return None
    brand = _find_brand(c)
    return (-12, f"{w} + {brand}") if brand else (-5, f"'{w}' + crypto")


@factor("pol_tld_abuse", "Policy & legal", "risk", "Abused extension",
        "Extensions with the highest abuse rates get blocked by filters and email providers.",
        "-2 to -8", "S29", kind="auto")
def _(c):
    rate = _metric(c, "tld_abuse_rate")
    if rate is not None:
        return (-8, f"abuse rate {rate:g}") if rate >= 1 else None
    return (-2, f".{c.tld} is among the most abused extensions") if c.tld in I.HIGH_ABUSE_TLDS else None


@factor("pol_sanctions", "Policy & legal", "risk", "Sanctioned place",
        "Names tied to embargoed regions (Crimea, North Korea, Iran, Syria): registrars and payment processors "
        "may refuse them.",
        "0 or -6", "S30", inside=I.SANCTIONED)
def _(c):
    w = _has(c, I.SANCTIONED)
    return (-6, f"'{w}'") if w else None


@factor("pol_geo_indication", "Policy & legal", "risk", "Protected product name",
        "champagne, cognac, feta, parmigiano: protected geographic names whose owners police them.",
        "0 or -6", "S30", inside=I.GEO_INDICATIONS)
def _(c):
    w = _has(c, I.GEO_INDICATIONS)
    return (-6, f"'{w}' is a protected name") if w else None


@factor("pol_regulated_claim", "Policy & legal", "risk", "Illegal claim or product",
        "'no prescription', 'cure', firearms, or gambling aimed where it's illegal.",
        "-4 to -12", "S30", inside=I.MEDICAL_CLAIMS | I.PROHIBITED_GAMBLING_PLACES | I.FIREARMS)
def _(c):
    if (w := _has(c, I.MEDICAL_CLAIMS)):
        return -12, f"'{w}'"
    if c.industries() and any(n == "gambling" for n, _, _ in c.industries()) and _has(c, I.PROHIBITED_GAMBLING_PLACES):
        return -6, "gambling aimed at a market where it's restricted"
    if (w := _has(c, I.FIREARMS)):
        return -4, f"'{w}'"
    return None


@factor("pol_trademark_after", "Policy & legal", "risk", "Trademark filed after the name",
        "1 if an exact-match trademark was filed after the name was first created: catching it resets the "
        "creation date, so the owner can claim bad faith.",
        "0 or -5", "S30", kind="import")
def _(c):
    v = _metric(c, "tm_after_creation")
    if not v:
        return None
    if c.kind == "word" and T.zipf(c.words[0]) >= 4.0:
        return 0, "trademark exists, but it's a generic word"
    return -5, "trademark filed after the original registration"


@factor("pol_premium_renewal", "Policy & legal", "risk", "Premium renewal or reserved",
        "Registry premium names renew at many times the normal price; reserved names can't be registered at all.",
        "-10 to -30", "S31", kind="import")
def _(c):
    if _metric(c, "reserved"):
        return -30, "reserved by the registry"
    r = _metric(c, "renewal_price")
    if not r:
        return None
    m = r / c.tld_info["renew"]
    return (-15, f"renews at ${r:,.0f}/yr") if m > 10 else (-10, f"renews at ${r:,.0f}/yr") if m > 3 else None


@factor("pol_registry_risk", "Policy & legal", "risk", "Registry price risk",
        "Extensions whose prices are uncapped and have been raised, or whose future is uncertain (.io).",
        "-1 to -3", "S31", same=True)
def _(c):
    r = I.REGISTRY_PRICE_RISK.get(c.tld)
    return r if r else None


@factor("pol_renewal_retention", "Policy & legal", "risk", "Few owners renew in this extension",
        "When most registrations aren't renewed (.xyz, .online, .top renew in the 20s% vs ~75% for .com), the "
        "aftermarket is thin.",
        "0 or -2", "S31", same=True)
def _(c):
    return (-2, f".{c.tld} has low renewal rates") if c.tld in I.LOW_RETENTION_TLDS else None


@factor("pol_generic_defensible", "Policy & legal", "signals", "Safe generic word",
        "A plain dictionary word with no famous-brand overlap is hard to take in a dispute: reverse hijacking "
        "findings hit a record in 2025.",
        "+1 to +2", "S30", kinds="word")
def _(c):
    if c.kind != "word" or c.words[0] in L.BRAND_WORDS or any(b == c.words[0] for b in L.BRANDS):
        return None
    z = T.zipf(c.words[0])
    return (2, "a generic word") if z >= 4.5 else (1, "a generic word") if z >= 3.8 else None
