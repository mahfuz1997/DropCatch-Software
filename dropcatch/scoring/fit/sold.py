"""Where real bids and sales disagree with the rest of the score (the `sell_` parameters).

Checked on GoDaddy's expired auctions of December 2026: names with bids against names without."""

from __future__ import annotations

import re
from functools import lru_cache

from .. import industry_lists as N
from .. import investor_lists as I
from .. import lexdata as X
from .. import lexicon as L
from .. import text as T
from ..ready import table

S = lambda s: set(s.split())
z = T.zipf
ph = T.phrase


@lru_cache(None)
def P(w):
    a = X.wn(w)
    return a[0] if a else ""


@lru_cache(None)
def lex(w):
    a = X.wn(w)
    return a[2] if a else ""


@lru_cache(None)
def sing(w):
    if len(w) < 4 or not w.endswith("s") or w.endswith(("ss", "us", "is")):
        return None
    for b in (
        ((w[:-3] + "y",) if w.endswith("ies") else ())
        + ((w[:-2],) if w.endswith(("ches", "shes", "xes", "sses", "zes")) else ())
        + (w[:-1],)
    ):
        if P(b) and z(b) >= 2.8:
            return b
    return None


def plural(w):
    b = sing(w)
    return b if b and "n" in P(b) else None


def participle(w):
    return len(w) >= 5 and w.endswith("ed") and any(["v" in P(b) for b in (w[:-2], w[:-1], w[:-3])])


def two(r):
    return r.kind == "words" and len(r.w) == 2


def wordy(r):
    return r.kind in ("word", "words")


COMM = set().union(*(w for _, w in L.INDUSTRIES.values()))


class Name:
    """One name, as the rules read it."""

    __slots__ = ("d", "s", "t", "kind", "w")

    def __init__(self, c):
        self.d, self.s, self.t, self.kind, self.w = c.domain, c.sld, c.tld, c.kind, c.words


RULES = {}
PAY = S("pay bank cash money credit loan loans wallet card cards coin finance")


def rule(id, pts=None, kw=None):

    def deco(f):
        RULES[id] = (f, kw)
        return f

    return deco


def tail(id, words, minw=2, maxw=3):
    ws = S(words)
    RULES[id] = (lambda r: r.kind == "words" and minw <= len(r.w) <= maxw and (r.w[-1] in ws), (ws, "end"))


def lead(id, words, minw=2, maxw=3):
    ws = S(words)
    RULES[id] = (lambda r: r.kind == "words" and minw <= len(r.w) <= maxw and (r.w[0] in ws), (ws, "start"))


def anyw(id, words):
    ws = S(words)
    RULES[id] = (lambda r: wordy(r) and any((x in ws for x in r.w)), (ws, "any"))


@rule("sell_participle_tail")
def _(r):
    return r.kind == "words" and participle(r.w[-1])


V3 = S("""
loves eats needs wants makes says knows goes does has gives takes keeps finds gets helps thinks wins sells buys
brings becomes saves lives meets
""")


@rule("sell_third_person_verb")
def _(r):
    return r.kind == "words" and any([w in V3 or (sing(w) and P(sing(w)) == "v") for w in r.w])


BADPL = S("""
informations softwares furnitures equipments advices luggages homeworks knowledges hardwares feedbacks jewelries
researches stuffs childs childrens mans womans womens mens peoples foots tooths mouses gooses sheeps fishes
datas medias musics trainings financings evidences traffics machineries sceneries moneys monies cashes
""")


@rule("sell_firstname_lead")
def _(r):
    return two(r) and r.w[0] in N.FIRST_NAMES and (not P(r.w[0])) and (r.w[1] not in N.SURNAMES)


@rule("sell_firstname_tail")
def _(r):
    return r.kind == "words" and len(r.w) >= 2 and (r.w[-1] in N.FIRST_NAMES) and (not P(r.w[-1]))


@rule("sell_word_plus_coined")
def _(r):
    s, n = r.s, len(r.s)
    if r.kind != "brandable" or not 7 <= n <= 16 or not s.isalpha():
        return False
    for i in range(4, n - 2):
        if s[:i] in EVERYDAY or s[i:] in EVERYDAY:
            return True
    return False


@table
def everyday():
    return frozenset(w for w, v in T.english().items() if v >= 4.2 and len(w) >= 4)


EVERYDAY = everyday()


CP = S("""
realestate creditcard homecare healthcare childcare skincare daycare software website smartphone airport carwash
lifestyle network workout workshop bookstore basketball football baseball backyard bathroom bedroom kitchen
fireplace firewood hardwood waterfront downtown roadside lighthouse greenhouse warehouse farmhouse hometown
homeschool highschool socialmedia hotyoga blackfriday carinsurance lifeinsurance icecream coffeeshop petcare
eyecare lawncare haircare seafood fastfood streetwear sportswear underwear swimwear database blockchain
cybersecurity artificialintelligence machinelearning virtualreality privatejet interiordesign graphicdesign
webdesign digitalmarketing smallbusiness personaltrainer mentalhealth
""")


@rule("sell_compound_inside")
def _(r):
    if r.kind != "words" or len(r.w) != 3:
        return False
    a, b = ("".join(r.w[:2]), "".join(r.w[1:]))
    return a in CP or b in CP


syl = T.syllables


lead(
    "sell_brand_adjective_lead",
    """
true pure clear bright bold wild urban vital solid fresh open sharp brave rare calm crisp swift smart keen loyal
noble vivid lively warm
""",
)
lead("sell_intensifier_prefix", "super mega ultra hyper extreme xtreme max turbo epic power")
lead(
    "sell_science_prefix", "bio geo neuro nano micro cyber hydro aero thermo electro photo astro eco agri agro techno"
)
lead(
    "sell_trade_verb_lead", "buy sell rent find book hire shop order compare search save earn win sellmy buymy trade"
)
lead(
    "sell_time_lead",
    """
daily today tomorrow weekend morning night midnight sunday monday friday saturday weekly monthly
""",
)
lead(
    "sell_title_lead",
    """
mr mrs miss dr doctor captain sir uncle aunt aunty lady madam professor coach chef mister master
""",
)
tail(
    "sell_solutions_tail",
    """
solutions services systems enterprises consulting management associates consultants consultancy resources
concepts innovations technologies dynamics
""",
)
tail("sell_group_co_tail", "group company companies co collective consortium alliance")
tail("sell_press_tail", "news daily times post journal magazine press gazette tribune herald weekly today")
tail(
    "sell_venue_tail",
    """
house lounge cafe bar grill bistro restaurant pizzeria tavern pub kitchen diner eatery grille brewery winery
""",
)
anyw(
    "sell_church_words",
    """
church churches ministry ministries parish baptist lutheran methodist chapel gospel bible christian christ jesus
catholic pastor worship prayer faith
""",
)
tail(
    "sell_course_tail",
    """
academy coaching course courses mastery masterclass bootcamp training webinar workshop workshops method formula
blueprint secrets system mentor coach
""",
)
tail(
    "sell_event_tail",
    """
expo summit conference fest festival conf convention tour marathon race events awards gala symposium forum
challenge
""",
)
tail("sell_way_path_tail", "way ways path wise point bridge gate line link route road trail")
tail(
    "sell_stone_wood_tail",
    """
stone wood field ford brook hill wood creek ridge river lake bay shore cove rock leaf bloom
""",
)
tail(
    "sell_software_tail",
    """
base stack flow sync desk board dash deck track loop grid mesh layer wire code logic ware suite
""",
)
tail("sell_now_today_tail", "now today tonight tomorrow daily anytime 24 forever always")
tail("sell_place_tail", "place spot corner center centre station stop point space room zone")
tail("sell_life_style_tail", "life living lifestyle style world")
tail(
    "sell_book_movie_tail",
    "book books movie film series musical album band music game games song story stories novel",
)
tail(
    "sell_food_tail",
    """
food foods coffee tea pizza burger burgers bakery cake cakes cookies candy chocolate juice wine beer farm farms
""",
)
tail("sell_photo_art_tail", "photo photos photography art arts studio studios portraits prints pictures artist")
tail("sell_security_tail", "security safe guard shield lock protect defense secure alarm")
anyw("sell_federal_program", "medicare medicaid socialsecurity obamacare tricare fafsa ssdi fannie freddie fha")
anyw("sell_realtor_mark", "realtor realtors")
anyw("sell_bank_licence_word", "bank banks banking bancorp trust creditunion savings")
anyw(
    "sell_prize_draw",
    """
sweepstakes raffle raffles lottery lotto prize prizes giveaway giveaways contest contests winner
""",
)
AREA = S("""
201 202 203 205 206 207 209 210 212 213 214 215 216 217 239 248 253 254 256 260 267 281 301 302 303 304 305 310
312 313 314 315 316 317 318 319 320 321 323 330 336 347 352 401 402 404 405 407 408 410 412 413 414 415 416 417
419 424 425 432 434 443 469 470 480 484 501 502 503 504 505 508 509 510 512 513 515 516 518 520 530 540 541 551
559 561 562 571 573 585 586 602 603 604 605 606 607 608 609 610 612 614 615 616 617 618 619 623 626 630 631 646
650 651 661 678 702 703 704 706 707 708 713 714 716 717 718 719 720 724 727 732 734 740 754 757 760 763 770 772
773 774 775 781 786 801 802 803 804 805 806 808 810 813 814 815 816 817 818 828 830 831 832 843 845 847 850 856
858 859 860 863 864 865 901 903 904 907 908 910 912 913 914 915 916 917 918 919 920 925 928 940 941 949 951 952
954 956 970 971 972 973 978 979 985
""")


@rule("sell_area_code_name")
def _(r):
    if r.s.isalpha():
        return False
    m = re.fullmatch("(\\d{3})([a-z]{3,})", r.s) or re.fullmatch("([a-z]{3,})(\\d{3})", r.s)
    return bool(m) and (m[1] in AREA or m[2] in AREA)


def ex(id, f):
    RULES[id] = (f, None)


ex("sell_ai_single_word", lambda r: r.kind == "word" and r.t == "ai")
CAUSE = S("""
foundation foundations hope help relief aid alliance association society institute council coalition trust
community peace justice rights charity ministry ministries church health museum heritage library research
education youth children veterans rescue shelter wildlife conservation action project movement initiative center
network fund league united world future learning climate water food
""")
ex("sell_org_cause", lambda r: wordy(r) and r.t == "org" and not CAUSE.isdisjoint(r.w))
TECHW = S("""
network net data cloud server servers host hosting tech code cyber web link systems computer digital software
wireless mobile game games online media security signal grid node connect stream internet telecom fiber sync api
logic
""")
ex("sell_net_nontech", lambda r: two(r) and r.t == "net" and TECHW.isdisjoint(r.w))
ex("sell_xyz_multi", lambda r: r.kind in ("words", "brandable") and r.t == "xyz")
ex("sell_tv_media", lambda r: wordy(r) and r.t == "tv")
NEWG = lambda t: len(t) >= 3 and t not in ("com", "net", "org", "info", "biz", "app", "dev", "xyz") and ("." not in t)
ex("sell_newgtld_single", lambda r: r.kind == "word" and NEWG(r.t))
val = X.valence()
ex(
    "sell_tone_clash",
    lambda r: two(r) and min(a := [val.get(w, 0) for w in r.w]) <= -1.0 and max(a) >= 1.0,
)
ex("sell_noun_verb_both", lambda r: two(r) and all(["n" in P(w) and "v" in P(w) for w in r.w]))
ex("sell_verb_noun_strict", lambda r: two(r) and "v" in P(r.w[0]) and (P(r.w[1]) == "n") and (P(r.w[0]) in ("v",)))
RULES["sell_latinate_adjective_lead"] = (
    lambda r: two(r)
    and P(r.w[0]).startswith("a")
    and r.w[0].endswith(("al", "ive", "ous", "ic"))
    and (len(r.w[0]) >= 6)
    and (z(r.w[0]) >= 4),
    None,
)
RULES["sell_two_full_words_com"] = (
    lambda r: two(r) and r.t == "com" and (min(map(len, r.w)) >= 7) and (min(map(z, r.w)) >= 3.5),
    None,
)
RULES["sell_short_money_no_phrase"] = (
    lambda r: two(r) and len(r.s) <= 9 and any((w in COMM for w in r.w)) and (ph(*r.w) == 0),
    None,
)
RULES["sell_noun_noun_exact"] = (
    lambda r: two(r) and P(r.w[0]) == "n" and (P(r.w[1]) == "n") and (min(map(z, r.w)) >= 3.5),
    None,
)
RULES["sell_single_long_any"] = (lambda r: r.kind == "word" and len(r.s) >= 9, None)
RULES["sell_plural_tail_after_singular"] = (
    lambda r: two(r)
    and "n" in P(r.w[0])
    and bool(plural(r.w[1]))
    and (lex(plural(r.w[1])) in ("artifact", "food", "plant", "animal", "person")),
    None,
)
RULES["sell_single_ext"] = (
    lambda r: r.kind == "word" and r.t in ("net", "org", "co", "io", "tv", "me", "cc") and (z(r.w[0]) >= 2.5),
    None,
)
lead(
    "sell_comparative_lead",
    """
better bigger faster smarter stronger higher larger smaller easier greener cleaner brighter safer deeper richer
healthier happier
""",
)
RULES["sell_abstract_lead"] = (
    lambda r: two(r)
    and P(r.w[0]) == "n"
    and (lex(r.w[0]) in I.ABSTRACT_LEX)
    and (z(r.w[0]) >= 4)
    and (not r.w[0].endswith(("tion", "ment", "ity"))),
    None,
)
RULES["sell_com_long_pair"] = (
    lambda r: two(r) and r.t == "com" and (14 <= len(r.s) <= 20) and (min(map(z, r.w)) >= 3.5),
    None,
)
RULES["sell_pay_tail_com"] = (
    lambda r: r.kind == "words" and len(r.w) <= 3 and r.t == "com" and (r.w[-1] in PAY),
    None,
)
RULES["sell_app_dev_tool"] = (
    lambda r: wordy(r) and len(r.w) <= 2 and r.t in ("app", "dev") and ("v" in P(r.w[0]) or r.w[-1] in TECHW),
    None,
)
RULES["sell_newgtld_multi"] = (lambda r: r.kind == "words" and r.t not in ("shop", "store") and NEWG(r.t), None)


# mild faults that only count together (sell_flaw_stack)
@rule("sell_bare_verb_tail")
def _(r):
    return two(r) and "n" in P(r.w[0]) and (P(r.w[1]) == "v")


@rule("sell_verb_verb")
def _(r):
    return two(r) and P(r.w[0]) and P(r.w[1]) and ("v" in P(r.w[0])) and (P(r.w[1]) == "v")


BETTER_AS_PLURAL = S("""
part tip deal job review supply service solution accessory product recipe coupon idea lesson rental ticket gift
tour toy shoe listing property
""")


@rule("sell_missing_plural_s")
def _(r):
    return (
        two(r)
        and r.w[1] in BETTER_AS_PLURAL
        and (
            ph(r.w[0], r.w[1]) + 0.0
            < max(ph(r.w[0], r.w[1] + "s"), ph(r.w[0], r.w[1][:-1] + "ies") if r.w[1].endswith("y") else 0)
        )
    )


@rule("sell_singular_beats_plural")
def _(r):
    if not two(r):
        return False
    b = plural(r.w[1])
    return bool(b) and ph(r.w[0], b) > ph(*r.w) + 0.3


anyw("sell_wrong_plural", " ".join(BADPL - S("mens womens childrens peoples trainings moneys fishes researches")))

lead("sell_question_lead", "what how why who where when which whats hows whos")

anyw("sell_negation", "no not never non nothing nobody without less anti none dont cant wont")

lead("sell_demonstrative_lead", "this that these those here there")


MORE_THAN_ONE = S("two three four five six seven eight nine ten")


@rule("sell_number_noun_mismatch")
def _(r):
    return (
        two(r)
        and r.w[0] in MORE_THAN_ONE
        and ("n" in P(r.w[1]))
        and (not plural(r.w[1]))
        and (r.w[1][-1] != "s")
        and (ph(*r.w) == 0)
    )


tail(
    "sell_agency_tail",
    """
agency marketing digital creative creatives media design designs branding advertising seo webdesign
""",
)

tail(
    "sell_dropship_tail",
    """
essentials finds gadgets gear goods trends apparel clothing accessories supply deals collection collections
trendz decor wear
""",
)

tail(
    "sell_property_project_tail",
    """
apartments apartment residences lofts villas condos condo estates townhomes ranch resort inn lodge suites
cottage cabin cabins towers plaza heights
""",
)

tail(
    "sell_club_team_tail",
    """
club team league association society foundation institute council chamber federation union committee boosters
alumni chapter
""",
)

tail("sell_campaign_tail", "project campaign initiative movement mission fund petition vote")

tail("sell_time_tail", "time day days night nights hour hours week year season weekend morning")

tail("sell_official_tail", "official original originals real authentic verified")

anyw(
    "sell_partisan_word",
    """
democrat democrats republican republicans conservative liberal liberals progressive leftist trump biden maga gop
vote votes voter voters election political politics congress senate mayor governor
""",
)

anyw(
    "sell_pandemic_words", "mask masks sanitizer quarantine vaccine vaccines ppe lockdown virus antiviral respirator"
)

anyw(
    "sell_dated_web_words",
    """
surf webmaster homepage browser download downloads email emails chat chatroom desktop laptop laptops flash
ringtone ringtones wallpaper wallpapers screensaver toolbar torrent torrents sms ebook ebooks cyber ecommerce
ebiz webcam broadband hosting domain domains wifi wireless mobile cellular cellphone cellphones pc
""",
)

anyw(
    "sell_gross_body_word",
    """
poop pee fart snot vomit urine sweat sweaty stink stinky smelly puke booger butt ass belly nipple fungus lice
worm worms rash wart warts
""",
)

tail("sell_staging_words", "test testing demo staging dev beta temp temporary backup old new draft sample template", 1, 99)

tail("sell_family_business_tail", "sons son bros brothers brother sisters family daughters twins cousins", 1, 99)

FLAWS = [
    "sell_participle_tail",
    "sell_bare_verb_tail",
    "sell_verb_verb",
    "sell_third_person_verb",
    "sell_missing_plural_s",
    "sell_singular_beats_plural",
    "sell_wrong_plural",
    "sell_firstname_lead",
    "sell_firstname_tail",
    "sell_question_lead",
    "sell_negation",
    "sell_demonstrative_lead",
    "sell_number_noun_mismatch",
    "sell_solutions_tail",
    "sell_agency_tail",
    "sell_dropship_tail",
    "sell_course_tail",
    "sell_time_tail",
    "sell_official_tail",
    "sell_photo_art_tail",
    "sell_staging_words",
    "sell_family_business_tail",
    "sell_property_project_tail",
    "sell_club_team_tail",
    "sell_event_tail",
    "sell_campaign_tail",
    "sell_dated_web_words",
    "sell_pandemic_words",
    "sell_partisan_word",
    "sell_gross_body_word",
    "sell_tone_clash",
    "sell_church_words",
    "sell_group_co_tail",
]
FLAWS_ANY = [RULES[f][0] for f in FLAWS if not RULES[f][1]]
FLAWS_OF: dict = {}  # word -> the flaws it can be a sign of
for _f in FLAWS:
    for _w in RULES[_f][1][0] if RULES[_f][1] else ():
        FLAWS_OF.setdefault(_w, []).append(RULES[_f][0])


@rule("sell_flaw_stack")
def _(r):
    if r.kind != "words":
        return False
    n = sum([1 for flaw in {f for w in r.w for f in FLAWS_OF.get(w, ())} if flaw(r)])
    for flaw in FLAWS_ANY:
        if n > 1:
            break
        if flaw(r):
            n += 1
    return n > 1


_a = S("""
fox wolf bear lion tiger hawk eagle owl bird bee cat dog horse whale shark fish frog bull deer rabbit panda koala falcon raven duck goose monkey elephant hive turtle
""")
RULES["sell_animal_tail"] = (
    lambda r: r.t == "com" and r.kind == "words" and (len(r.w) <= 3) and (r.w[-1] in _a),
    (_a, "end"),
)
RULES["sell_ai_doubled"] = (
    lambda r: r.kind == "words" and r.t == "ai" and len(r.s) > 4 and ("ai" in (r.w[0], r.w[-1])),
    None,
)
RULES["sell_ai_coined"] = (lambda r: r.kind == "brandable" and r.t == "ai" and len(r.s) >= 8, None)
_p = S("peptide peptides")
RULES["sell_peptide_word"] = (lambda r: wordy(r) and any((w in _p for w in r.w)), (_p, "any"))
