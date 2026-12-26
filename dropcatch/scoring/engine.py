"""Score a domain from the factor catalogue. Offline, deterministic, no AI.

name score = extension share + (length + words + brand shares) x m     from the name alone (0-100)
  each pillar's points are scaled to its weight: extension 20, length 10, words & meaning 35, brandability 10
  (then /75 x 100), and m = 0.4 + 0.6 x extension/20 (1.0 for .com): the extension scales the rest
      + market signals (-10 to +25)                         only when lookup or imported data exists
      + investor signals (-10 to +10)                       meaning, sound, demand, language; gains shrink
                                                            near the top: x (100 - name score) / 50, at most x1
      + company & brand fit (-6 to +8)                      meaning, sound, invented names; gains shrink the same way
      + buyer demand (-5 to +6)                             trades, and where real bids disagree with the score
      + sales & economics (-8 to +1)                        only when sales history is imported; mostly warnings
                                                            (the upside of a word's sales is in market signals)
      + risks (penalties)
above 80 it bends toward 100 (tanh) rather than clipping, then 0-100. A trademark hit caps it at 10. When backlink data gives an SEO-buyer value higher than the
result, that value is used instead (an expired-domain SEO buyer pays for links, not the name).
Missing data never lowers a score.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from dataclasses import dataclass
from operator import itemgetter

from . import fit, local
from . import text as T
from .factors import FACTORS, PILLAR_WEIGHTS, PILLARS, Ctx, default_weight, longs

GRADES = [(85, "A+"), (75, "A"), (62, "B"), (50, "C"), (35, "D"), (0, "F")]
TYPE_LABELS = {
    "numeric": "Numeric", "short": "Short letters", "word": "Dictionary word", "words": "Keywords",
    "brandable": "Brandable", "mixed": "Letters + digits", "idn": "IDN",
}
DEAL_BREAKERS = {"risk_trademark", "risk_trademark_typo", "imp_trademark", "pol_brand_commerce", "pol_premium_renewal"}
SOFT_TOP = 80.0
# Hyphenated names keep 40% of every point above 50. On the 17 Dec 2026 GoDaddy list, hyphenated .coms scoring 70-89
# drew bids as rarely as plain names scoring 40-60.
HYPHEN_KNEE, HYPHEN_SLOPE = 50.0, 0.4     # above this the score bends toward 100 (tanh) rather than clipping at it
SIGNAL_SPAN = 50.0  # positive signals shrink as the name score nears 100: x (100 - score) / SPAN
# lowest points of the pillars added on top of the name score
SOFT_PILLARS = {"market": -10.0, "econ": -8.0, "signals": -10.0, "fit": -6.0, "demand": -5.0}
ON_TOP = ("signals", "fit", "demand")  # their gains shrink as the name score nears 100 (SIGNAL_SPAN)
SPOILERS = {"risk_profanity", "risk_negative"}
_LIMITS = [(p, cap, SOFT_PILLARS.get(p, 0.0)) for p, (cap, _) in PILLARS.items() if p not in ("risk", "info")]
_WHOLE = sum(PILLAR_WEIGHTS.values())
SECOND_SECTOR = 0.5  # a name in two trades (dental + insurance) counts its second trade at half value
_LABEL_RE = re.compile(r"^[a-z0-9-]{1,63}$")


# Endings sold as if they were extensions: country second levels and CentralNic-style names like .in.net, .us.com
TWO_PART = frozenset("""
co.uk org.uk me.uk ltd.uk plc.uk net.uk ac.uk com.au net.au org.au co.nz net.nz org.nz com.br net.br co.za
co.in net.in org.in firm.in gen.in ind.in co.jp ne.jp or.jp co.kr or.kr com.cn net.cn org.cn com.hk com.tw
com.sg com.my com.ph com.vn com.mx com.ar com.co com.pe com.tr com.pk com.ng com.ua com.eg com.sa co.id
co.th co.il co.ke com.np com.bd com.gh
in.net us.com uk.com eu.com br.com cn.com de.com jpn.com sa.com za.com ru.com co.com gb.net uk.net se.net
hu.net jp.net us.org
""".split())


_SCHEME_RE = re.compile(r"^[a-z]+://")
_TLD_RE = re.compile(r"[a-z]{2,24}(\.[a-z]{2,3})?|xn--[a-z0-9-]+")
_PLAIN_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.[a-z]{2,24}")
_DIGIT_RE = re.compile(r"\d")
_NOT_LETTER = re.compile(r"[^a-z]")


def split_domain(domain: str) -> tuple[str, str]:
    d = domain.strip().lower().rstrip(".")
    if "/" in d:
        d = _SCHEME_RE.sub("", d).split("/")[0]
    if d.startswith("www.") and d.count(".") >= 2:
        d = d[4:]
    head, _, last = d.rpartition(".")
    rest, _, second = head.rpartition(".")
    if rest and f"{second}.{last}" in TWO_PART:
        return rest, f"{second}.{last}"
    return head, last


def classify(sld: str) -> tuple[str, list[str]]:
    if sld.startswith("xn--") or not sld.isascii():
        return "idn", []
    plain = sld.replace("-", "")
    if plain.isdigit():
        return "numeric", []
    if _DIGIT_RE.search(plain):
        return "mixed", [t for t in T.tokens(sld) if not t.isdigit() and T.zipf(t) > 0]
    words = list(T.segment(plain) or local.read(plain) or [])
    if "-" in sld:  # respect the owner's own split if every part is a word
        parts = [p for p in sld.split("-") if p]
        segs = [T.segment(p) for p in parts]
        if all(segs):
            words = [w for s in segs for w in s]
    if len(plain) <= 4:
        if len(words) == 1 and T.zipf(plain) >= 3.5:
            return "word", words
        return "short", []
    if not words:
        return "brandable", []
    return ("word" if len(words) == 1 else "words"), words


def context(domain: str, lookup: dict | None = None, metrics: dict | None = None, sales=None) -> Ctx:
    sld, tld = split_domain(domain)
    name = f"{sld}.{tld}"
    if sld.startswith("xn--"):  # judge the Unicode name the buyer sees, not its punycode spelling
        try:
            sld = sld.encode("ascii").decode("idna")
        except UnicodeError:
            pass
    kind, words = classify(sld)
    letters = _NOT_LETTER.sub("", sld)
    return Ctx(name, sld, tld, letters, words, kind, lookup or {}, metrics or {}, sales=sales or None, sold=getattr(sales, "sold", None))


@dataclass
class Score:
    domain: str
    score: int
    grade: str
    type: str
    words: list[str]
    pillars: dict
    factors: list[dict]
    verdict: str
    offline_only: bool

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def grade_for(score: float) -> str:
    return next(g for floor, g in GRADES if score >= floor)


@lru_cache(maxsize=2_000)
def _is_tld(tld: str) -> bool:
    return _TLD_RE.fullmatch(tld) is not None


def proper(domain: str) -> str:
    """The domain in its plain form ("www.Name.com/" is name.com), or "" when it isn't one."""
    if _PLAIN_RE.fullmatch(domain):  # as it should be, like nearly every name of a list
        return domain
    sld, tld = split_domain(domain)
    return f"{sld}.{tld}" if sld and sld[0] != "-" != sld[-1] and _LABEL_RE.match(sld) and _is_tld(tld) else ""


def valid(domain: str) -> bool:
    return bool(proper(domain))


class Settings(dict):
    """Weights or switches that never change once made: a bulk run needn't compare them again for every name."""


_ZERO = dict.fromkeys(PILLARS, 0.0)
_NONE: dict = {}
_PLAN: dict = {}  # (has lookup, has metrics/sales, kind of name, words...) -> (weights, enabled, plan): reused while the settings don't change
_place = itemgetter(0)

# What is said about a name: (place of the rule in the catalogue, rule, points, note, may it rule the name out)
Hit = tuple


@lru_cache(maxsize=1)
def _set_off() -> dict[str, tuple[int, ...]]:
    """word -> places in the catalogue of the rules it sets off (Factor.on and Factor.inside)"""
    out: dict[str, set[int]] = {}
    for at, f in enumerate(FACTORS):
        for words, anywhere in ((f.on, False), (f.inside, True)):
            if words is None:
                continue
            words = words() if callable(words) else words
            if anywhere:
                T.LONG.add(words)
            for w in words:
                out.setdefault(w, set()).add(at)
    return {w: tuple(sorted(v)) for w, v in out.items()}


def _clues(c: Ctx) -> list[str]:
    """All that may set a rule off: the words of the name, the whole name, and the longer words that sit anywhere in it."""
    s, plain = c.letters, c.sld.replace("-", "")
    if s == plain:
        return [*c.words, s, *longs(c)]
    return [*c.words, s, plain, *longs(c), *T.LONG.find(plain)]


class Rules:
    """The single rules that can have something to say about a kind of name. rows start with (place in the catalogue, rule).
    same: about its extension only; always: about every such name; the others when one of its words sets them off."""

    def __init__(self, rows: list):
        by_word, self.same, self.always, self.others = _set_off(), [], [], {}
        for row in rows:
            f = row[1]
            if f.same:
                self.same.append(row)
            elif f.on is None and f.inside is None:
                self.always.append(row)
            else:
                self.others[row[0]] = row
        self.by_word = by_word

    def of(self, clues: list[str]) -> list:
        """The rules to run on a name (without those about its extension only), in no order."""
        by_word, others, more = self.by_word, self.others, None
        for w in clues:
            for at in by_word.get(w, ()):
                row = others.get(at)
                if row is not None:
                    if more is None:
                        more = {}
                    more[at] = row
        return self.always if more is None else [*self.always, *more.values()]


# A rule with a weight of 0 can still change what a list shows if it is one of these: the verdict quotes them.
QUOTED = {"risk", "words", "brand", "market", "info"}  # info: what the links of an old site are worth


def _briefly(f):
    """For lists: does a rule whose weight is 0 have something to say? That it does is all that counts then."""
    return lambda c: (0, "") if f.quick(c) else None


def _plan(weights: dict, enabled: dict, look: bool, data: bool, kind: str, words: int, bare: bool = False,
          lean: bool = False) -> tuple[Rules, list]:
    """The rules to run with their weights, worked out once per settings (a bulk run scores millions).
    Registry-lookup and imported-data factors are left out when there is no such data: they could only
    return nothing, and skipping them roughly halves the time a plain drop list takes.
    words: how many the name has.
    bare: there are sales figures, but no imported numbers and no lookup for this name.
    lean: only the score and the verdict are wanted.
    [place in the catalogue, rule, its function, weight, may it rule the name out]"""
    key = (look, data, kind, words, bare, lean)
    hit = _PLAN.get(key)
    if hit is None or (hit[0] is not weights and hit[0] != weights) or (hit[1] is not enabled and hit[1] != enabled):
        rows, fits = [], []
        for at, f in enumerate(FACTORS):
            if not enabled.get(f.id, True) or f.kinds is not None and kind not in f.kinds:
                continue
            w = float(weights.get(f.id, default_weight(f.id)))
            if f.id in fit.CATALOGUE:
                fits.append((at, f, w))
            elif f.fn is not None and (f.kind not in ("lookup", "import") or look or data and not (bare and _of_figures(f.fn))):
                if lean and not w and f.pillar not in QUOTED:
                    continue
                rows.append((at, f, _briefly(f) if lean and not w and f.quick else f.fn, w, f.id in DEAL_BREAKERS or f.id == "pol_tranco_near"))
        keep = [x if type(x) is Settings else dict(x) for x in (weights, enabled)]
        hit = _PLAN[key] = (*keep, (Rules(rows), fit.plan(fits, kind, words)))
    return hit[2]


def _run(rows: list, c: Ctx) -> list[Hit]:
    out = []
    for at, f, fn, w, brk in rows:
        try:
            res = fn(c)
        except Exception as e:  # noqa: BLE001 - a broken factor must never stop a batch
            res = (0, f"error: {e}")
        if res is not None:
            out.append((at, f, round(res[0] * w, 2), res[1], brk))
    return out


def _one_per_idea(hits: list[Hit], raw: dict) -> list[Hit]:
    """Of the parameters that reward (or punish) the same idea, count only the strongest gain and the strongest loss;
    the others stay in the breakdown with 0 points. A second trade counts at half value."""
    groups: dict = {}
    for i, (_, f, got, _, _) in enumerate(hits):
        if f.twin and got:
            groups.setdefault((f.twin, got > 0), []).append(i)
    for (twin, _), rows in groups.items():
        if len(rows) < 2:
            continue
        rows.sort(key=lambda i: -abs(hits[i][2]))
        for k, i in enumerate(rows[1:]):
            at, f, got, note, brk = hits[i]
            keep = round(got * SECOND_SECTOR, 2) if twin == "sector" and k == 0 else 0.0
            raw[f.pillar] += keep - got
            hits[i] = (at, f, keep, f"{note} (already counted: {hits[rows[0]][1].name.lower()})", brk)
    return hits


def _breaks(f, got: float) -> bool:
    return got < 0 and (f.id != "pol_premium_renewal" or got <= -30) and (f.id != "pol_tranco_near" or got <= -25)


def score_domain(domain: str, weights: dict[str, float] | None = None, lookup: dict | None = None,
                 metrics: dict | None = None, enabled: dict[str, bool] | None = None, sales=None,
                 lean: bool = False) -> Score:
    """weights: factor id -> multiplier (1.0 default); enabled: factor id -> on/off.
    lean: leave out the per-factor breakdown (Score.factors) and the pillar details: bulk lists only need the score."""
    c = context(domain, lookup, metrics, sales)
    rules, together = _plan(weights if weights is not None else _NONE, enabled if enabled is not None else _NONE, bool(lookup),
                            bool(metrics) or bool(sales), c.kind, len(c.words), not metrics and not lookup, lean)
    return _finish(c, [*_run(rules.same, c), *_run(rules.of(_clues(c)), c), *fit.run(c, together)], lean)


OUTSIDE = {"sales", "metrics", "lookup", "sold", "getattr", "__dict__"}


@lru_cache(maxsize=None)
def _touches(fn) -> frozenset[str]:
    """Every name in a rule's code and in that of all it calls: what it may look at. So a new rule needs no mark of its own."""
    seen, out, todo = set(), set(), [fn]
    while todo:
        g = todo.pop()
        g = getattr(g, "__wrapped__", g)  # behind an lru_cache
        code = getattr(g, "__code__", None)
        if code is None or id(code) in seen or not str(g.__module__).startswith(__package__):
            continue
        seen.add(id(code))
        names, inner = set(), [code]
        while inner:
            one = inner.pop()
            names.update(one.co_names)
            inner += [k for k in one.co_consts if hasattr(k, "co_names")]
        out |= names
        todo += [x for n in names if callable(x := g.__globals__.get(n))]
        todo += [x for cell in g.__closure__ or () if callable(x := cell.cell_contents)]
        todo += [x for x in (*(g.__defaults__ or ()), *(g.__kwdefaults__ or {}).values()) if callable(x)]
    return frozenset(out)


def _of_name(fn) -> bool:
    """Does this rule look at nothing but the name?"""
    return not _touches(fn) & OUTSIDE


def _of_figures(fn) -> bool:
    """Has this rule nothing to say when there are neither imported numbers nor a lookup?"""
    return not _touches(fn) & {"sales", "sold", "getattr", "__dict__"} and bool(_touches(fn) & {"metrics", "lookup"})


def _by_extension(fn) -> bool:
    return bool(_touches(fn) & {"tld", "tld_info", "domain"})


class Both:
    """The rules of two scores at once: the app's own, and the plain one that prices are worked out from (standard weights,
    nothing but the name), for the name and for its .com. A rule that only looks at the name runs once for all of them."""

    def __init__(self, mine: tuple[Rules, list], plain: tuple[Rules, list]):
        def rows(plan: tuple[Rules, list]) -> dict:
            r = plan[0]
            return {row[0]: row for row in (*r.same, *r.always, *r.others.values())}
        own, std = rows(mine), rows(plain)
        together, beyond, beyond_tld, by_tld = [], [], [], []
        for at in sorted(own.keys() | std.keys()):
            a, b = own.get(at), std.get(at)
            row = b or a
            f, fn, w0 = row[1], row[2], b and b[3]
            tld = _by_extension(f.fn)
            if b and not f.same:
                if not _of_name(f.fn):  # what it says of the name alone is another matter
                    (beyond_tld if tld else beyond).append(b)
                    w0 = None
                elif tld:
                    by_tld.append(b)
            if a or w0 is not None:
                together.append((at, f, fn, a and a[3], w0, row[4], tld))
        self.rules, self.beyond, self.beyond_tld, self.by_tld = Rules(together), Rules(beyond), Rules(beyond_tld), Rules(by_tld)
        self.same, self.same_plain = mine[0].same, plain[0].same
        self.fits = fit.plan_both(mine[1], plain[1])
        self.fits_again = fit.by_extension(self.fits)
        self.kept: tuple = (None, {})  # the sales figures, and what the rules about the extension only say: once per extension
        self.kept_plain: dict = {}

    def of_extension(self, c: Ctx) -> list[Hit]:
        sales, kept = self.kept
        if sales is not c.sales:
            kept = {}
            self.kept = (c.sales, kept)
        if (hit := kept.get(c.tld)) is None:
            hit = kept[c.tld] = _run(self.same, c)
        return hit

    def of_plain_extension(self, c: Ctx) -> list[Hit]:
        if (hit := self.kept_plain.get(c.tld)) is None:
            hit = self.kept_plain[c.tld] = _run(self.same_plain, c)
        return hit


_BOTH: dict = {}


def _plan_both(weights: dict, enabled: dict, look: bool, data: bool, kind: str, words: int, bare: bool) -> Both:
    key = (look, data, kind, words, bare)
    hit = _BOTH.get(key)
    if hit is None or hit[0] is not weights or hit[1] is not enabled:
        both = Both(_plan(weights, enabled, look, data, kind, words, bare, True), _plan(_NONE, _NONE, False, False, kind, words, False, True))
        hit = _BOTH[key] = (weights, enabled, both)
    return hit[2]


OF_THE_NAME = ("cap", "local", "city", "phrase", "profane", "longs", "brand", "industries", "parts")  # known of a name whatever its extension


def score_both(domain: str, weights: dict[str, float], lookup: dict | None, metrics: dict | None, enabled: dict[str, bool],
               sales) -> tuple[Score, int, int, Ctx]:
    """In one go: score_domain(..., lean=True), the scores the name and its .com have on their own (what a price is worked
    out from: price.Model.estimate), and what was read in the name."""
    c = context(domain, lookup, metrics, sales)
    plan = _plan_both(weights, enabled, bool(lookup), bool(metrics) or bool(sales), c.kind, len(c.words), not metrics and not lookup)
    clues, hits, said, said_tld = _clues(c), [], [], []
    for at, f, fn, w, w0, brk, tld in plan.rules.of(clues):
        try:
            res = fn(c)
        except Exception as e:  # noqa: BLE001 - a broken factor must never stop a batch
            res = (0, f"error: {e}")
        if res is None:
            continue
        if w is not None:
            hits.append((at, f, round(res[0] * w, 2), res[1], brk))
        if w0 is not None:
            (said_tld if tld else said).append((at, f, round(res[0] * w0, 2), res[1], brk))
    own, std = fit.run_both(c, plan.fits)
    alone = Ctx(c.domain, c.sld, c.tld, c.letters, c.words, c.kind)
    alone.cache = {k: c.cache[k] for k in OF_THE_NAME if k in c.cache}
    said += _run(plan.beyond.of(clues), alone)
    plain = com = _finish(alone, [*plan.of_plain_extension(alone), *said, *said_tld, *_run(plan.beyond_tld.of(clues), alone), *std], True, True)
    if c.tld != "com":
        dot = Ctx(f"{c.sld}.com", c.sld, "com", c.letters, c.words, c.kind)
        dot.cache = {k: alone.cache[k] for k in OF_THE_NAME if k in alone.cache}
        com = _finish(dot, [*plan.of_plain_extension(dot), *said, *_run(plan.by_tld.of(clues), dot), *_run(plan.beyond_tld.of(clues), dot),
                            *fit.with_tld(dot, plan.fits_again, std)], True, True)
    alone.sales, alone.sold = c.sales, c.sold  # as context(domain, sales=sales) gives it
    return _finish(c, [*plan.of_extension(c), *hits, *own], True), plain, com, alone


def _finish(c: Ctx, hits: list[Hit], lean: bool, only: bool = False):
    """Add up what the rules gave. only: just the number."""
    hits.sort(key=_place)
    raw, breaker, twins, fired = dict(_ZERO), False, 0, set()
    for _, f, got, _, brk in hits:
        pillar = f.pillar
        raw[pillar] += got
        fired.add(pillar)
        if brk and _breaks(f, got):
            breaker = True
        if f.twin and got:
            twins += 1
    if twins > 1:
        hits = _one_per_idea(hits, raw)

    points = {p: round(max(low, min(cap, raw[p])), 1) for p, cap, low in _LIMITS}
    if c.kind in ("numeric", "short"):
        # number and letter names are valued on pattern, not on how they sound: brandability follows that value
        points["brand"] = max(points["brand"], round(points["words"] / PILLARS["words"][0] * PILLARS["brand"][0], 1))
    # The extension scales everything else: a great word is worth far less in .xyz than in .com.
    share = {p: points[p] / PILLARS[p][0] * w for p, w in PILLAR_WEIGHTS.items()}
    m = 0.4 + 0.6 * points["extension"] / PILLARS["extension"][0]
    base = (share["extension"] + (share["length"] + share["words"] + share["brand"]) * m) / _WHOLE * 100
    room = min(1.0, max(0.0, (100 - base) / SIGNAL_SPAN))
    spoilt, loss = False, {"fit": 0, "demand": 0}
    for _, f, got, _, _ in hits:
        if got < 0:
            if f.pillar in loss:
                loss[f.pillar] += got
            elif f.id in SPOILERS:  # no company picks a swear word or a grim one
                spoilt = True
    reach = 0.0 if spoilt else m  # a fine name is worth less in a weak extension
    for p in ON_TOP:
        got = points[p]
        if p == "signals":
            base += got * room if got > 0 else got
        else:  # gains shrink near the top, each loss counts in full
            lost = max(SOFT_PILLARS[p], loss[p])
            base += max(0.0, got - lost) * room * reach + lost
    has_market = "market" in fired
    total = base + points["market"] if has_market else base
    if "econ" in fired:
        total += points["econ"]
    risk = raw["risk"]
    total += risk
    if total > SOFT_TOP:  # bend the top instead of cutting it off, so strong names still rank against each other
        total = SOFT_TOP + (100 - SOFT_TOP) * math.tanh((total - SOFT_TOP) / (100 - SOFT_TOP))
    if "-" in c.sld and total > HYPHEN_KNEE:  # buyers shun hyphens far more than a flat penalty says
        total = HYPHEN_KNEE + (total - HYPHEN_KNEE) * HYPHEN_SLOPE
    total = max(0.0, min(100.0, total))
    seo = c.cache.get("seo")
    if seo:  # link buyers shrug off half of the name's risks; an adult name gets no lift from its links
        seo = None if any(f.id == "risk_adult" and got < 0 for _, f, got, _, _ in hits) else seo + risk / 2
    seo_used = bool(seo and seo > total and not breaker and "cap" not in c.cache)
    if seo_used:
        total = seo
    if breaker:
        total = min(total, 10.0)
    if "cap" in c.cache:  # a factor that vetoes the name outright (child safety) caps it lower still
        total = min(total, float(c.cache["cap"]))
    total = round(total)
    if only:
        return total
    pillars, rows = {}, []
    if not lean:
        pillars = {p: {"label": PILLARS[p][1], "points": points[p], "max": PILLARS[p][0],
                       **({"weight": PILLAR_WEIGHTS[p]} if p in PILLAR_WEIGHTS else {})}
                   for p, _, _ in _LIMITS if p in PILLAR_WEIGHTS or p in fired}
        pillars["risk"] = {"label": PILLARS["risk"][1], "points": round(risk, 1), "max": 0}
        rows = [{"id": f.id, "name": f.name, "category": f.category, "pillar": f.pillar,
                 "kind": f.kind, "points": got, "note": note} for _, f, got, note, _ in hits]
        if seo_used:
            rows.insert(0, {"id": "seo_used", "name": "Scored as an SEO asset", "category": "SEO signals", "pillar": "info",
                            "kind": "import", "points": 0, "note": f"its link value ({seo:.0f}) beats the name score"})
        rows.sort(key=lambda r: (r["pillar"] == "info", -abs(r["points"])))
    return Score(c.domain, total, grade_for(total), TYPE_LABELS.get(c.kind, c.kind) + (" (hyphenated)" if "-" in c.sld else ""),
                 c.words, pillars, rows, _verdict(total, hits, breaker, seo_used), not has_market)


def _verdict(score: int, hits: list[Hit], breaker: bool, seo_used: bool = False) -> str:
    if breaker:
        return "Avoid: trademark risk."
    if seo_used:
        head = ("Worth catching for its links" if score >= 62 else
                "Marginal: some link value" if score >= 50 else "Skip")
        return head + " (an SEO asset: the old site's links, not the name, carry the value)."
    if score >= 75:
        head = "Strong investor name"
    elif score >= 62:
        head = "Good, worth catching"
    elif score >= 50:
        head = "Marginal: catch only if cheap"
    else:
        head = "Skip"
    worst = best = None  # the first in the catalogue of those with the fewest, or the most, points
    low, high = 0, -math.inf
    for _, f, got, _, _ in hits:
        if f.pillar == "risk":
            if got < low:
                worst, low = f, got
        elif got > high and f.pillar in ("words", "brand", "market"):
            best, high = f, got
    bits = []
    if best:
        bits.append(f"best: {best.name[0].lower() + best.name[1:]}")
    if worst and low <= -3:
        bits.append(f"held back by: {worst.name[0].lower() + worst.name[1:]}")
    return head + (" (" + "; ".join(bits) + ")" if bits else "") + "."


def score_many(domains, **kw) -> list[Score]:
    return [score_domain(d, **kw) for d in domains]
