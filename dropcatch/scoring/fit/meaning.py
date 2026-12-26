"""What the words say: images, ideas, tone and grammar (the `mean_` parameters).

Word facts (part of speech, noun class, ratings) come from data/word_meaning.tsv.gz, built by tools/build_word_meaning.py
from WordNet and published word-rating studies. The picture-word lists are in data/fit_lists.json."""

from __future__ import annotations

import gzip

from .. import investor_lists as I
from .. import lexicon as L
from ..ready import table
from ..text import DATA
from .lists import MEANING as LISTS

NO_FACTS = ("", "", "", None)


@table
def facts() -> dict[str, tuple]:
    """word -> (main part of speech n/v/a/r, noun class, flags, (arousal, valence, age learned, familiarity))

    flags: n v = has a noun / verb sense, b = no sense dominates, g = -ing form of a verb, a p = abstract / picturable,
    V F H T = known by sight / legs / hands / thought, h = comic, x = strongly gendered."""
    out = {}
    with gzip.open(DATA / "word_meaning.tsv.gz", "rt", encoding="utf-8") as f:
        for line in f:
            w, pos, cls, flags, nums = line.rstrip("\n").split("\t")
            out[w] = (pos, cls, flags, tuple(map(float, nums.split())) if nums else None)
    return out


FACTS = facts()
GRAMMAR = L.FUNCTION_WORDS


def pos(w):
    return "" if w in GRAMMAR else FACTS.get(w, NO_FACTS)[0]


def noun_class(w):
    return FACTS.get(w, NO_FACTS)[1]


def flag(w, k):
    return k in FACTS.get(w, NO_FACTS)[2]


def ratings(words, i):
    """Mean rating over the content words, or None unless every one of them has been rated."""
    v = [FACTS.get(w, NO_FACTS)[3] for w in words if w not in GRAMMAR]
    return sum([x[i] for x in v]) / len(v) if v and None not in v else None


IMAGE = {w: name for name, words in LISTS["images"].items() for w in words}  # word -> its theme
HEADS = I.CATEGORY_HEADS
BUSINESS = HEADS | set("""
solutions technologies technology therapeutics software robotics security analytics logistics interactive digital
consulting advisors lending payments networks learning marketing management company industries sciences genomics
""".split())
GOOD_STATES = {"safety", "peace", "opportunity", "freedom", "harmony", "comfort", "luck", "balance"}
DWELLINGS = set(
    "house home homes houses nest haven den burrow lodge cabin shelter hearth abode cottage dwelling "
    "homestead".split()
)
COLORS = LISTS["images"]["color"]
PEOPLE = LISTS["avoid"]["people_type"]
GENDER_LISTED = PEOPLE | LISTS["avoid"]["kinship"] | LISTS["avoid"]["overused_royal"]

F = {}  # id -> test on the list of words, giving points
TRIGGERS = {}  # id -> the words that can set it off, for the plain word lists


def rule(id, points, test):
    F["mean_" + id] = lambda words: points if test(words) else 0


def listed(id, points, words):
    TRIGGERS["mean_" + id] = words
    rule(id, points, lambda w: not words.isdisjoint(w))


def pair(id, points, test):
    rule(id, points, lambda w: len(w) == 2 and test(*w))


def single(id, points, test):
    rule(id, points, lambda w: len(w) == 1 and test(w[0]))


def some(id, points, test):
    rule(id, points, lambda w: any([test(x) and x not in GRAMMAR for x in w]))


def flagged(id, points, k):
    def test(words):
        for x in words:
            if k in FACTS.get(x, NO_FACTS)[2] and x not in GRAMMAR:
                return True
        return False
    rule(id, points, test)


def head(id, points, test):
    rule(id, points, lambda w: len(w) >= 2 and test(w[-1]))


for name, pts in LISTS["points"].items():
    listed(name, pts, LISTS["images"].get(name) or LISTS["avoid"].get(name) or LISTS["verbs"][name])

pair("image_business_head", 2, lambda a, b: a in IMAGE and b in BUSINESS)
pair("two_images", 1.5, lambda a, b: a in IMAGE and b in IMAGE and IMAGE[a] != IMAGE[b])
single("single_image_word", 1, lambda w: w in IMAGE)
pair(
    "color_thing",
    1,
    lambda a, b: a in COLORS and noun_class(b) in ("animal", "artifact", "plant", "food", "object", "body"),
)

# grammar of the pair
pair("verb_adjective", 1, lambda a, b: pos(a) == "v" and pos(b) == "a")
pair(
    "verb_thing",
    0.5,
    lambda a, b: pos(a) == "v" and pos(b) == "n" and noun_class(b) in ("artifact", "object", "food", "substance"),
)
pair("verb_verb", 0.5, lambda a, b: pos(a) == "v" and pos(b) == "v" and a != b)
pair("adjective_idea", 0.5, lambda a, b: pos(a) == "a" and pos(b) == "n" and noun_class(b) == "cognition")


def ends_in(cls):
    return lambda w: noun_class(w) == cls and pos(w) == "n" and w not in HEADS


head("head_idea", 1, ends_in("cognition"))
head("head_group", 0.5, ends_in("group"))
head(
    "head_condition",
    -0.5,
    lambda w: ends_in("state")(w) and w not in BUSINESS and w not in IMAGE and w not in GOOD_STATES,
)
rule(
    "head_person",
    -0.5,
    lambda w: len(w) >= 2
    and pos(w[-1]) == "n"
    and noun_class(w[-1]) == "person"
    and not (len(w) == 2 and pos(w[0]) == "a")
    and w[-1] not in PEOPLE,
)
rule("dwelling_cliche", -0.5, lambda w: not DWELLINGS.isdisjoint(w))

# what single words are like
single("noun_and_verb", 1, lambda w: w not in GRAMMAR and flag(w, "n") and flag(w, "v"))
single("balanced_senses", 1, lambda w: flag(w, "b"))
flagged("ing_word", -0.5, "g")
some("feeling_word", -0.5, lambda w: noun_class(w) == "feeling" and pos(w) == "n")
flagged("visual_strength", 0.5, "V")
flagged("body_movement", 0.5, "F")
flagged("hand_action", 0.5, "H")
flagged("thinking_strength", 0.5, "T")
flagged("funny_word", -0.5, "h")
rule("gendered_word", -0.5, lambda w: any([flag(x, "x") and x not in GRAMMAR for x in w]) and GENDER_LISTED.isdisjoint(w))
pair("idea_then_picture", 1, lambda a, b: flag(a, "a") and flag(b, "p"))
rule("neutral_tone", 0.5, lambda w: (ratings(w, 0) or 9) <= 4 and 4.5 < (ratings(w, 1) or 0) <= 5.5)
rule("learned_word", 0.5, lambda w: (ratings(w, 2) or 0) >= 4.6)
rule("very_familiar", 0.5, lambda w: (ratings(w, 3) or 0) >= 6.4)
