"""Names companies choose: length for the type, distinct word + trade, borrowed images (the `corp_` parameters)."""

from __future__ import annotations

import re

from .. import industry_lists as IL
from .. import lexdata as X
from .. import lexicon as L
from .. import local
from .. import text as T

S_ = lambda s: frozenset(s.split())
Z = T.zipf


def pos(w):
    e = X.wn(w)
    return e[0] if e else ""


COLOR = S_("""
blue red green black white gold golden silver amber crimson scarlet indigo violet teal coral ivory cobalt azure
jade emerald ruby gray grey orange purple pink olive copper bronze
""")
ANIMAL = S_("""
fox wolf bear lion tiger eagle hawk falcon owl raven crow robin sparrow lark heron crane swan duck goose penguin
parrot dove finch hound dog puppy cat panda koala monkey gorilla elephant rhino hippo zebra giraffe horse pony
mustang stag deer elk moose bison buffalo bull ox ram goat sheep lamb rabbit bunny hare otter beaver badger
squirrel hedgehog mouse whale dolphin shark seal octopus squid salmon trout fish turtle frog lizard gecko dragon
snake cobra viper bee hornet wasp ant spider butterfly firefly beetle bird kiwi llama alpaca camel lynx puma
jaguar leopard cheetah panther phoenix unicorn griffin
""")
LAND = S_("""
summit ridge peak mountain hill valley canyon mesa cliff glacier basin prairie meadow field forest woods grove
glen island cape bay cove harbor shore coast reef delta river creek lake brook falls spring ocean sea desert
dune oasis terrain horizon highland lowland plateau volcano lagoon marsh plains bluff
""")
WATER = S_("""
river creek lake brook falls ocean sea wave tide current stream harbor cove bay reef lagoon rain drip ripple
surf anchor sail drift flow pool
""")
SKY = S_("""
sun moon star stars sky orbit comet meteor nova cosmos galaxy lunar solar solstice eclipse apollo mars venus
mercury saturn jupiter pluto aurora zenith nebula polaris satellite rocket stellar
""")
TREE = S_("""
oak cedar pine maple birch willow elm ash aspen cypress juniper sequoia redwood spruce fir olive palm laurel
sage basil clover fern ivy moss reed bamboo lotus rose lily iris thistle heather hazel acorn root branch leaf
bloom blossom petal seed sprout canopy grove orchard bark thorn
""")
METAL = S_("""
iron steel copper silver gold bronze cobalt chrome titanium platinum nickel granite marble slate flint quartz
onyx obsidian amber opal pearl ruby sapphire emerald diamond crystal basalt sand clay stone rock pebble carbon
""")
LIGHT = S_("""
light spark flare glow beam ray lumen lantern lamp torch candle beacon bright shine flash gleam ember blaze
flame fire bolt lightning dawn daylight sunrise sunset dusk shadow prism halo
""")
WEATHER = S_("""
storm thunder cloud rain snow frost breeze wind gale mist fog hail blizzard cyclone tempest monsoon lightning
""")
DIRN = S_("north south east west northern southern eastern western upper lower inner outer")
SHAPE = S_("""
circle square triangle cube sphere loop ring arc arch curve spiral helix dot line grid hexagon pyramid prism
wedge angle vertex edge radius ellipse stripe
""")
TOOL = S_("""
hammer anvil chisel lever pulley gear cog wrench needle compass ladder hinge bolt rivet lens key lock hook crane
plow axe blade brush kettle bucket toolbox
""")
STRUCT = S_("""
bridge gate harbor tower castle fort lighthouse mill forge foundry arch pillar column keystone cornerstone
foundation beam scaffold dock pier depot barn cabin lodge cottage terrace atrium vault porch window door doorway
hearth
""")
TEXTILE = S_("""
thread weave fabric stitch loom knit cotton linen silk velvet denim canvas yarn tapestry wool needle quilt
tailor ribbon patch felt
""")
NAV = S_("""
compass anchor harbor beacon pilot navigator voyage voyager atlas map trail path route waypoint passage
lighthouse helm captain scout pioneer expedition journey explorer ranger trek
""")
SIGNAL = S_("""
signal echo ping pulse beacon wave radar sonar antenna relay frequency spectrum static broadcast chime bell
siren hum buzz
""")
MUSIC = S_("""
chord tempo rhythm melody harmony tune note opus sonata symphony chorus lyric cadence octave tenor allegro
ballad duet encore quartet piano drum fiddle harp
""")
MATH = S_("""
atom axiom vector matrix tensor lambda sigma delta alpha beta gamma omega theorem proof scalar quantum photon
proton neutron electron neuron ion isotope catalyst enzyme molecule element helix entropy fractal integral
cipher logic constant variable infinity
""")
PAPER = S_("""
page paper note notebook ledger script quill ink pencil pen folio chapter novel story draft letter envelope post
stamp journal scroll margin index footnote bookmark library
""")
FOOD1 = S_("""
mango olive apple banana peach plum pear cherry berry lemon lime orange coconut papaya kiwi fig melon avocado
tomato potato carrot pumpkin pepper ginger honey sugar salt butter bread toast bagel pretzel waffle pancake
cookie biscuit muffin donut taco noodle ramen bento sushi dumpling mochi cocoa coffee espresso mocha latte tea
chai almond walnut pecan peanut hazelnut
""")
MOTION = S_("""
ramp drift glide leap jump sprint dash swift rush zip roll slide climb bounce launch soar rally march stride run
spin swing pivot shift merge surge flow flip tilt lift
""")
MYTH = S_("""
atlas apollo athena hermes zeus hera artemis ares orion titan phoenix pegasus odyssey olympus oracle muse nike
minerva juno vulcan mercury janus aurora luna sol iris helios prometheus thor odin loki freya valkyrie anubis
osiris isis merlin excalibur avalon camelot arthur galahad
""")
GATHER = S_("""
gather rally assembly squad guild council circle tribe hive colony village commons forum union crew huddle
league collective pack flock nest tandem alliance
""")
CRAFT = S_("""
forge foundry workshop craft maker atelier mill smith builder studio artisan loom kiln bench brew bakery press
""")
SHELTER = S_("""
haven harbor nest roost lodge cabin shelter refuge sanctuary home hearth den cove oasis canopy umbrella porch
burrow
""")
BODY = S_("""
hand hands heart mind head face eye eyes brain arm shoulder bone spine muscle nerve lung skin palm finger thumb
foot knee smile
""")
CLEARV = S_("""
clear true open bright simple honest modern good bold calm kind fair pure clean direct easy happy brave noble
sound steady nimble
""")
EVOC = S_("""
little big wild silent hidden secret deep high lost lazy crazy happy curious humble mighty brave quiet loud rare
raw fresh warm cool cold sweet sharp swift quick hungry noble gentle sunny lucky
""")
METAPHOR = (
    ANIMAL
    | LAND
    | WATER
    | SKY
    | TREE
    | METAL
    | LIGHT
    | WEATHER
    | SHAPE
    | TOOL
    | STRUCT
    | TEXTILE
    | NAV
    | SIGNAL
    | MUSIC
    | MATH
    | PAPER
    | MOTION
    | MYTH
    | GATHER
    | CRAFT
    | SHELTER
)
BM = (METAPHOR | COLOR | CLEARV | DIRN) - S_(
    "solar home foundation studio builder page post pool map run brew bakery press"
)
GENERIC = S_("""
best top cheap free my your our the a an all pro super mega ultra new real online quality premium affordable
discount professional reliable trusted perfect ultimate elite global digital express total complete
""")
H_CAP = S_("""
capital partners ventures equity holdings wealth advisors advisory asset assets fund funds investments financial
""")
H_HEALTH = S_("health healthcare care clinic medical medicine wellness therapy dental med")
H_BIO = S_("""
bio biosciences bioscience therapeutics genomics biotech biologics pharma pharmaceuticals diagnostics sciences
lifesciences
""")
H_DEEP = S_("""
robotics dynamics aerospace space defense systems semiconductor semiconductors photonics machines materials
aviation quantum compute computing silicon
""")
H_ENERGY = S_("energy power solar electric grid fuel battery renewables nuclear fusion climate utilities")
H_SEC = S_("security secure defense shield guard protect cyber privacy sentry vault")
H_LOG = S_("""
logistics freight shipping transport cargo supply delivery trucking couriers warehouse fulfillment fleet
""")
H_LEGAL = S_("law legal counsel attorneys compliance patent")
H_FOOD = S_("""
foods kitchen provisions farms brewing coffee roasters bakery bistro snacks beverage tea juice grill eats
""")
H_BUILD = S_("""
builders building construction contracting homes interiors roofing design architects engineering remodeling
""")
H_PROP = S_("""
properties property realty residences living estates apartments land development rentals housing
""")
H_EDU = S_("academy learning education school schools university tutoring institute college prep")
H_FIN = S_("""
pay bank card lend lending ledger finance money cash credit payments payroll tax billing treasury
""")
H_DEV = S_("data base stack cloud code dev ops api logic software server sync cache deploy query")
H_STUDIO = S_("studio studios creative media films pictures productions games interactive")
H_RETAIL = S_("goods supply market shop store box club kit apparel clothing outfitters threads wear")
H_PROF = S_("consulting associates group management strategies strategy solutions services partners")
H_INS = S_("insurance insure cover coverage risk underwriting claims assurance benefits")
H_MFG = S_("""
industries manufacturing works steel tools metals fabrication components controls machinery
""")
H_HR = S_("talent staffing hire hiring recruiting careers jobs workforce people")
H_AUTO = S_("motors auto automotive mobility cars vehicles charging bikes scooters rides")
H_TRAVEL = S_("travel hotels hospitality resorts stays trips tours hotel vacations")
ALLH = (
    H_CAP
    | H_HEALTH
    | H_BIO
    | H_DEEP
    | H_ENERGY
    | H_SEC
    | H_LOG
    | H_LEGAL
    | H_FOOD
    | H_BUILD
    | H_PROP
    | H_EDU
    | H_FIN
    | H_DEV
    | H_STUDIO
    | H_RETAIL
    | H_PROF
    | H_INS
    | H_MFG
    | H_HR
    | H_AUTO
    | H_TRAVEL
    | S_("ai labs lab tech technologies")
)
SOLO = S_("""
photography photo podcast coaching creations designs gifts boutique blog diaries official nails lashes crochet
events salon barber
""")
HYPE = S_("""
elite premium ultimate perfect superior quality professional trusted reliable affordable leading supreme finest
exclusive luxury best top expert experts
""")
AUD = S_("""
mom moms men mens women womens ladies kids teens seniors girls guys boys dads brides students veterans christian
vegan nurses teachers
""")
NARROW = S_("""
shoes shirts socks hats mattress mattresses pillows candles cups mugs wigs lashes knives keys tires batteries
lamps blinds curtains rugs carpets sofas chairs desks beds towels bags purses wallets watches rings earrings
necklaces sunglasses glasses jeans leggings bras boots sandals sneakers toys dolls balloons cakes cupcakes
cookies pies pizza burgers tacos wings donuts bagels smoothies vitamins soap soaps perfume perfumes stickers
posters mugs cases cables chargers printers toner filters gutters windows doors fences decks pools spas saunas
grills smokers trailers kayaks bikes scooters guitars pianos drums
""")
FIRST_UP = S_("""
open hyper deep stack flow snap zero light magic agent data code bit general standard poly air clear modern
super human brain claim send micro cloud care mind bio super auto one moon true fire simple
""")
LAST_UP = S_("""
layer trace stream base pad loop note sync dash bird form key eye wing wise port force board joy pass shift desk
kit lane line link stone space flow stack able bit work box machines compute industries
""")
HERIT = S_("""
american national united general first standard allied pacific atlantic continental universal international
federal republic liberty union central colonial
""")
SN = frozenset(IL.SURNAMES)
GOOD_END = (
    "ora",
    "ara",
    "ura",
    "ium",
    "ata",
    "tic",
    "ics",
    "ent",
    "nta",
    "tra",
    "ble",
    "bio",
    "iq",
    "io",
    "ix",
    "ex",
    "um",
    "us",
    "ra",
    "lo",
    "to",
    "ta",
    "mo",
    "th",
    "ic",
)
BAD_END = ("ng", "rs", "ts", "ss", "ls", "ns", "ds", "sa", "as", "es", "re")
GOOD_ST = (
    "syn",
    "ver",
    "ven",
    "vel",
    "vo",
    "av",
    "rel",
    "rev",
    "ret",
    "rep",
    "alt",
    "lum",
    "luc",
    "ple",
    "plu",
    "tre",
    "flo",
    "cov",
    "env",
    "fin",
    "sig",
    "mor",
    "un",
    "en",
    "ze",
    "nu",
    "sy",
)
BAD_ST = ("jo", "ho", "sh", "th", "ja", "di", "ge", "ga", "ba", "an", "ch", "sa", "la", "ha")
HIGHF = S_("""
therapeutics pharma pharmaceuticals biosciences bio energy solar semiconductor semiconductors networks medical
systems wireless biotech genomics robotics aerospace power storage
""")
LABC = S_("industries company robotics machines systems line wise dev loop")
VERBO = S_("""
drop snap pay send pick grab stitch share find track book ship lend build swap plug draft map scan sort spin tap
wash fix cut press push pull chat meet match learn teach read watch play cook grow make mail post link fold
weave type sign clip click
""")
W2 = lambda k, w: k == "words" and len(w) == 2
nr = lambda w: w not in L.FUNCTION_WORDS and w not in GENERIC and (Z(w) >= 2.4) and (len(w) >= 3)


def head(H):

    def f(k, w, s):
        if not W2(k, w) or w[1] not in H:
            return 0
        a = w[0]
        if a in GENERIC:
            return -1
        if a in BM or (a in SN and a not in GENERIC):
            return 2
        if nr(a) and a not in ALLH and (len(a) <= 7) and (2.6 <= Z(a) <= 5.3) and set(pos(a)) & set("na"):
            return 1
        return 0

    return f


def fld(F, p1=1, p2=1):

    def f(k, w, s):
        if k == "word" and w[0] in F:
            return p1
        if W2(k, w) and w[0] in F and (w[1] not in L.FUNCTION_WORDS) and (len(s) <= 13) and (w[1] not in SOLO):
            return p2
        return 0

    return f


def f_uncommon(k, w, s):
    return 3 if k == "word" and 4 <= len(s) <= 8 and (2.6 <= Z(s) < 4.3) and pos(s).strip("r") else 0


def f_plural(k, w, s):
    x = w[-1] if w else s
    if k not in ("word", "words") or x in LABC or x in ALLH:
        return 0
    return -1 if x.endswith("s") and (not x.endswith(("ss", "us", "is"))) and (len(x) > 4) and (Z(x[:-1]) >= 3) else 0


def f_beat(k, w, s):
    return (
        1
        if W2(k, w) and all([len(x) >= 3 and T.syllables(x) == 1 for x in w]) and (w[0] not in L.FUNCTION_WORDS)
        else 0
    )


def lst(F, i, p, n=2):
    return lambda k, w, s: p if k == "words" and (len(w) == 2 or (p < 0 and len(w) == 3)) and (w[i] in F) else 0


def f_solo(k, w, s):
    return -2 if k == "words" and w[-1] in SOLO else 0


def f_theco(k, w, s):
    return 1 if k == "words" and len(w) == 3 and (w[0] == "the") and (w[-1] in ("company", "co")) else 0


def f_hype(k, w, s):
    return -1 if k == "words" and not HYPE.isdisjoint(w) else 0


def anyin(F, p):
    return lambda k, w, s: p if k == "words" and not F.isdisjoint(w) else 0


def f_resp(k, w, s):
    return 0.5 if k == "brandable" and len(s) <= 9 and (f_vdrop(k, w, s) or f_y(k, w, s) or f_kz(k, w, s) or f_dbl(k, w, s)) else 0


def f_vdrop(k, w, s):
    if k != "brandable" or not 4 <= len(s) <= 8:
        return 0
    if s[-1] in "rln" and s[-2] in "bcdfgkmpstvz":
        if Z(s[:-1] + "e" + s[-1]) >= 3 or Z(s[:-1] + "o" + s[-1]) >= 3:
            return -1
    return 0


def f_y(k, w, s):
    if k != "brandable" or not 4 <= len(s) <= 8 or "y" not in s:
        return 0
    for i, c in enumerate(s):
        if c == "y" and 0 < i < len(s) - 1 and (Z(s[:i] + "i" + s[i + 1 :]) >= 3.3):
            return -1
    return 0


def f_kz(k, w, s):
    if k != "brandable" or not 4 <= len(s) <= 9:
        return 0
    for a, b in (("k", "c"), ("z", "s"), ("x", "cks"), ("k", "ck")):
        if a not in s:
            continue
        for i, c in enumerate(s):
            if c == a and Z(s[:i] + b + s[i + 1 :]) >= 3.3:
                return -1
    return 0


def f_dbl(k, w, s):
    if k != "brandable" or not 4 <= len(s) <= 8:
        return 0
    for i in range(1, len(s)):
        if s[i] == s[i - 1] and Z(s[:i] + s[i + 1 :]) >= 3.3:
            return -1
    return 0


def co(k, s, a, b):
    return k == "brandable" and a <= len(s) <= b and (T.pronounceability(s) >= 0.4)


def f_gend(k, w, s):
    return 1 if co(k, s, 5, 9) and s.endswith(GOOD_END) else 0


def f_bend(k, w, s):
    return -1 if k == "brandable" and len(s) >= 5 and s.endswith(BAD_END) else 0


def f_gst(k, w, s):
    return 1 if co(k, s, 5, 9) and s.startswith(GOOD_ST) else 0


def f_bst(k, w, s):
    return -0.5 if k == "brandable" and s.startswith(BAD_ST) else 0


def f_bioc(k, w, s):
    return (
        1
        if k == "brandable"
        and 6 <= len(s) <= 12
        and (
            s.endswith(("gen", "thera", "vax", "mune", "nomics", "zyme", "cyte", "bio", "cell", "cura"))
            or s.startswith(("immun", "onco", "geno", "neuro", "cardio", "thera", "cyto"))
        )
        else 0
    )


def f_tpre(k, w, s):
    return (
        1
        if k in ("brandable", "words")
        and s.startswith(("hyper", "omni", "neo", "poly", "proto", "syn", "meta", "para", "inter", "super"))
        and re.match("(hyper|omni|neo|poly|proto|syn|meta|para|inter|super)[a-z]{3,7}$", s)
        else 0
    )


def f_q(k, w, s):
    return 1 if k == "brandable" and 5 <= len(s) <= 9 and s.endswith(("iq", "db", "fy", "fi")) else 0


def f_her(k, w, s):
    return 1 if W2(k, w) and w[0] in HERIT and nr(w[1]) and (w[1] not in SOLO) else 0


GROW_ALONE = METAPHOR | CLEARV | EVOC | BODY | FOOD1 - ALLH
GROW_FIRST, GROW_LAST = BM | EVOC, (METAPHOR | BODY) - ALLH


def grow(k, w, s):
    if k == "word" and len(s) <= 9 and s in GROW_ALONE:
        return 2
    if W2(k, w) and w[0] in GROW_FIRST and w[1] in GROW_LAST and len(s) <= 12:
        return 2
    return 0


def f_narrow(k, w, s):
    return -1 if k == "words" and w[-1] in NARROW else 0


def f_geo(k, w, s):
    if k != "words" or len(w) < 2:
        return 0
    pl = T.places()
    c = T.cities()
    for x in (w[0], w[-1]):
        if (
            (x in pl or (x in c and c[x][0] >= 300000))
            and x not in BM
            and (Z(x) < 5.2)
            and L.GEO_SERVICES.isdisjoint(w)
            and local.find(w) is None
        ):
            return -1
    return 0


def f_afr(k, w, s):
    return 1 if k == "word" and 4 <= len(s) <= 9 and ("n" in pos(s)) and (Z(s) < 5.3) else 0


def f_coinup(k, w, s):
    return 1 if co(k, s, 4, 7) and T.syllables(s) <= 2 else 0


def f_flu(k, w, s):
    sc = 0
    if k in ("word", "words") and all([Z(x) >= 3 for x in w]):
        sc += 1
    nw = len(w) if w else 1
    sc += (nw == 1) * 2 + (nw == 2)
    sc += T.pronounceability(s) >= 0.7
    return 2 if sc >= 4 else 1 if sc == 3 and len(s) <= 11 else -1 if sc <= 1 else 0


def f_vn(k, w, s):
    return 1 if W2(k, w) and w[0] in VERBO and ("n" in pos(w[1])) and (w[1] not in ALLH) and (len(s) <= 10) else 0


def f_pg(k, w, s):
    return -1 if k == "words" and len(w) >= 3 and (w[0] == "the") and (w[-1] not in ("company", "co")) else 0


FADING = S_("hub verse zone mania genie buddy ninja guru wizard geek nation")


def f_dashverse(k, w, s):
    return -1 if k == "words" and w[-1] in FADING else 0


def f_labs(k, w, s):
    if not W2(k, w):
        return 0
    if w[1] == "labs" and nr(w[0]) and (len(w[0]) <= 8):
        return 1
    if w[1] == "lab":
        return -0.5
    return 0


IMAGES, TECH_ENDS = (METAPHOR | FOOD1 | EVOC | COLOR) - ALLH, H_DEV | H_FIN | S_("ai")


def f_unl(k, w, s):
    return 1 if W2(k, w) and w[0] in IMAGES and w[1] in TECH_ENDS else 0


def f_xword(k, w, s):
    return (
        1
        if k == "brandable" and 4 <= len(s) <= 7 and s.endswith(("x", "xa", "xo")) and (T.pronounceability(s) >= 0.3)
        else 0
    )


LISTW = S_("""
advanced aerospace bank bio bioscience biosciences biotech brands citizens communications electronics energy
entertainment equity financial first front general industries interactive international investors laboratories
liberty markets materials metals micro minerals mining national pharma pharmaceuticals resorts resources
robotics royalty sciences semiconductor systems technologies technology therapeutics trans union united wire
""")


def f_and(k, w, s):
    return -1 if k == "words" and len(w) >= 3 and ("and" in w[1:-1]) else 0


def f_listw(k, w, s):
    return 1 if W2(k, w) and (w[0] in LISTW or w[1] in LISTW) and (w[0] not in GENERIC) else 0


def f_aff2(k, w, s):
    if s.endswith("hq") and len(s) >= 5:
        b = s[:-2]
        g = T.segment(b)
        return -2 if len(b) >= 10 or (g and len(g) >= 3) else 1 if g and len(g) == 1 and (len(b) <= 7) else 0
    if k != "words" or len(w) < 2:
        return 0
    b = None
    for p in ("get", "use", "try", "join", "with", "hey", "go", "run", "meet", "ask", "hello"):
        if w[0] == p:
            b = s[len(p) :]
            n = len(w) - 1
            break
    else:
        for p in ("app", "hq"):
            if w[-1] == p:
                b = s[: -len(p)]
                n = len(w) - 1
                break
    if b is None:
        return 0
    return -2 if len(b) >= 10 or n >= 3 else 1 if n == 1 and 3 <= len(b) <= 7 else 0


F = {}


def d(i, f):
    F["corp_" + i] = f


d("uncommon_real_word", f_uncommon)
d("plural_ending", f_plural)
d("two_beat", f_beat)
d("first_word_up", lst(FIRST_UP, 0, 1))
d("last_word_up", lst(LAST_UP, 1, 1))
d("solo_trade_ending", f_solo)
d("the_x_company", f_theco)
d("hype_adjective", f_hype)
d("fading_ending", f_dashverse)
d("rising_ending", lambda k, w, s: 1 if W2(k, w) and w[1] in LABC and nr(w[0]) else 0)
d("labs_not_lab", f_labs)
d("the_long", f_pg)
d("trade_capital", head(H_CAP))
d("trade_health", head(H_HEALTH))
d("trade_bio", head(H_BIO))
d("trade_deeptech", head(H_DEEP))
d("trade_energy", head(H_ENERGY))
d("trade_fintech", head(H_FIN))
d("trade_devtools", head(H_DEV))
d("trade_industrial", head(H_MFG))
d("two_color", fld(COLOR))
d("field_tree", fld(TREE))
d("field_weather", fld(WEATHER))
d("field_shape", fld(SHAPE))
d("two_virtue", fld(CLEARV))
d("verb_noun_short", f_vn)
d("metaphor_plus_tech", f_unl)
d("respelled_word", f_resp)
d("coined_ending_up", f_gend)
d("coined_ending_down", f_bend)
d("coined_opening_up", f_gst)
d("coined_opening_down", f_bst)
d("biotech_coin", f_bioc)
d("tech_prefix", f_tpre)
d("iq_db_fy_ending", f_q)
d("x_ending_coin", f_xword)
d("short_two_syllable_coin", f_coinup)
d("heritage_adjective", f_her)
d("room_to_grow", grow)
d("narrow_product", f_narrow)
d("place_limited", f_geo)
d("audience_limited", anyin(AUD, -1))
d("affix_ready_noun", f_afr)
d("fluency_composite", f_flu)
d("funded_sector_word", anyin(HIGHF, 1))
d("joined_by_and", f_and)
d("listed_company_word", f_listw)
d("affix_stem_quality", f_aff2)
