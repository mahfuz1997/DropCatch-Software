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
from dataclasses import dataclass

from . import fit, local
from . import text as T
from .factors import FACTORS, PILLAR_WEIGHTS, PILLARS, Ctx, Factor, default_weight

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


def valid(domain: str) -> bool:
    sld, tld = split_domain(domain)
    return bool(tld) and bool(_LABEL_RE.match(sld)) and not sld.startswith("-") and not sld.endswith("-") \
        and _TLD_RE.fullmatch(tld) is not None


class Settings(dict):
    """Weights or switches that never change once made: a bulk run needn't compare them again for every name."""


_PLAN: dict = {}  # (has lookup, has metrics/sales, kind of name) -> (weights, enabled, plan): reused while the settings don't change


def _plan(weights: dict, enabled: dict, look: bool, data: bool, kind: str) -> tuple[list, list]:
    """The factors to run with their weights, worked out once per settings (a bulk run scores millions).
    Registry-lookup and imported-data factors are left out when there is no such data: they could only
    return nothing, and skipping them roughly halves the time a plain drop list takes."""
    key = (look, data, kind)
    hit = _PLAN.get(key)
    if hit is None or (hit[0] is not weights and hit[0] != weights) or (hit[1] is not enabled and hit[1] != enabled):
        plan = [(f, float(weights.get(f.id, default_weight(f.id))), f.id in DEAL_BREAKERS or f.id == "pol_tranco_near") for f in FACTORS
                if f.fn is not None and enabled.get(f.id, True)
                and (f.kind != "lookup" or look or data) and (f.kind != "import" or look or data)]
        together = fit.plan([(i, f, float(weights.get(f.id, default_weight(f.id)))) for i, f in enumerate(FACTORS)
                             if f.id in fit.CATALOGUE and kind in f.kinds and enabled.get(f.id, True)])
        keep = [x if type(x) is Settings else dict(x) for x in (weights, enabled)]
        hit = _PLAN[key] = (*keep, (plan, together))
    return hit[2]


def _one_per_idea(hits: list, raw: dict) -> list:
    """Of the parameters that reward (or punish) the same idea, count only the strongest gain and the strongest loss;
    the others stay in the breakdown with 0 points. A second trade counts at half value."""
    groups: dict = {}
    for i, (f, got, _) in enumerate(hits):
        if f.twin and got:
            groups.setdefault((f.twin, got > 0), []).append(i)
    for (twin, _), rows in groups.items():
        if len(rows) < 2:
            continue
        rows.sort(key=lambda i: -abs(hits[i][1]))
        for k, i in enumerate(rows[1:]):
            f, got, note = hits[i]
            keep = round(got * SECOND_SECTOR, 2) if twin == "sector" and k == 0 else 0.0
            raw[f.pillar] += keep - got
            hits[i] = (f, keep, f"{note} (already counted: {hits[rows[0]][0].name.lower()})")
    return hits


def score_domain(domain: str, weights: dict[str, float] | None = None, lookup: dict | None = None,
                 metrics: dict | None = None, enabled: dict[str, bool] | None = None, sales=None,
                 lean: bool = False) -> Score:
    """weights: factor id -> multiplier (1.0 default); enabled: factor id -> on/off.
    lean: leave out the per-factor breakdown (Score.factors) and the pillar details: bulk lists only need the score."""
    c = context(domain, lookup, metrics, sales)
    raw = {p: 0.0 for p in PILLARS}
    hits = []
    breaker = False
    single, together = _plan(weights if weights is not None else {}, enabled if enabled is not None else {}, bool(lookup), bool(metrics) or bool(sales), c.kind)
    for f, w, brk in single:
        try:
            res = f.fn(c)
        except Exception as e:  # a broken factor must never stop a batch
            res = (0, f"error: {e}")
        if res is None:
            continue
        got = round(res[0] * w, 2)
        raw[f.pillar] += got
        if brk and got < 0 and ((f.id != "pol_premium_renewal" or got <= -30)
                                and (f.id != "pol_tranco_near" or got <= -25)):
            breaker = True
        hits.append((f, got, res[1]))
    for f, got, note in fit.run(c, together):
        raw[f.pillar] += got
        hits.append((f, got, note))
    hits = _one_per_idea(hits, raw)
    fired = {f.pillar for f, _, _ in hits}
    if lean:  # only the rows the verdict reads
        rows = [{"name": f.name, "pillar": f.pillar, "points": got} for f, got, _ in hits
                if f.pillar in ("risk", "words", "brand", "market")]
    else:
        rows = [{"id": f.id, "name": f.name, "category": f.category, "pillar": f.pillar,
                 "kind": f.kind, "points": got, "note": note} for f, got, note in hits]

    pillars = {}
    for p, (cap, label) in PILLARS.items():
        if p in ("risk", "info"):
            continue
        low = SOFT_PILLARS.get(p, 0.0)
        pillars[p] = {"label": label, "points": round(max(low, min(cap, raw[p])), 1), "max": cap}
    if c.kind in ("numeric", "short"):
        # number and letter names are valued on pattern, not on how they sound: brandability follows that value
        derived = round(pillars["words"]["points"] / PILLARS["words"][0] * PILLARS["brand"][0], 1)
        pillars["brand"]["points"] = max(pillars["brand"]["points"], derived)
    # The extension scales everything else: a great word is worth far less in .xyz than in .com.
    share = {p: pillars[p]["points"] / PILLARS[p][0] * PILLAR_WEIGHTS[p] for p in PILLAR_WEIGHTS}
    m = 0.4 + 0.6 * pillars["extension"]["points"] / PILLARS["extension"][0]
    base = (share["extension"] + (share["length"] + share["words"] + share["brand"]) * m) / sum(PILLAR_WEIGHTS.values()) * 100
    for p, w in PILLAR_WEIGHTS.items():
        pillars[p]["weight"] = w
    has_market = "market" in fired
    room = min(1.0, max(0.0, (100 - base) / SIGNAL_SPAN))
    if any(f.id in SPOILERS and got < 0 for f, got, _ in hits):  # no company picks a swear word or a grim one
        reach = 0.0
    else:
        reach = m  # a fine name is worth less in a weak extension
    for p in ON_TOP:
        got = pillars[p]["points"]
        if p == "signals":
            base += got * room if got > 0 else got
        else:  # gains shrink near the top, each loss counts in full
            loss = max(SOFT_PILLARS[p], sum(g for f, g, _ in hits if f.pillar == p and g < 0))
            base += max(0.0, got - loss) * room * reach + loss
        if p not in fired:
            pillars.pop(p)
    total = base + pillars["market"]["points"] if has_market else base
    if not has_market:
        pillars.pop("market")
    if "econ" in fired:
        total += pillars["econ"]["points"]
    else:
        pillars.pop("econ")
    risk = raw["risk"]
    pillars["risk"] = {"label": PILLARS["risk"][1], "points": round(risk, 1), "max": 0}
    total += risk
    if total > SOFT_TOP:  # bend the top instead of cutting it off, so strong names still rank against each other
        total = SOFT_TOP + (100 - SOFT_TOP) * math.tanh((total - SOFT_TOP) / (100 - SOFT_TOP))
    if "-" in c.sld and total > HYPHEN_KNEE:  # buyers shun hyphens far more than a flat penalty says
        total = HYPHEN_KNEE + (total - HYPHEN_KNEE) * HYPHEN_SLOPE
    total = max(0.0, min(100.0, total))
    seo = c.cache.get("seo")
    if seo:  # link buyers shrug off half of the name's risks; an adult name gets no lift from its links
        seo = None if any(f.id == "risk_adult" and got < 0 for f, got, _ in hits) else seo + risk / 2
    seo_used = bool(seo and seo > total and not breaker and "cap" not in c.cache)
    if seo_used:
        total = seo
        rows.insert(0, {"id": "seo_used", "name": "Scored as an SEO asset", "category": "SEO signals", "pillar": "info",
                        "kind": "import", "points": 0, "note": f"its link value ({seo:.0f}) beats the name score"})
    if breaker:
        total = min(total, 10.0)
    if "cap" in c.cache:  # a factor that vetoes the name outright (child safety) caps it lower still
        total = min(total, float(c.cache["cap"]))
    total = round(total)
    rows.sort(key=lambda r: (r["pillar"] == "info", -abs(r["points"])))  # also sets the verdict's tie order
    g = grade_for(total)
    verdict = _verdict(total, rows, breaker, seo_used)
    return Score(c.domain, total, g, TYPE_LABELS.get(c.kind, c.kind) + (" (hyphenated)" if "-" in c.sld else ""),
                 c.words, {} if lean else pillars, [] if lean else rows, verdict, not has_market)


def _verdict(score: int, rows: list[dict], breaker: bool, seo_used: bool = False) -> str:
    if breaker:
        return "Avoid: trademark risk."
    if seo_used:
        head = ("Worth catching for its links" if score >= 62 else
                "Marginal: some link value" if score >= 50 else "Skip")
        return head + " (an SEO asset: the old site's links, not the name, carry the value)."
    worst = min((r for r in rows if r["pillar"] == "risk"), key=lambda r: r["points"], default=None)
    best = max((r for r in rows if r["pillar"] in ("words", "brand", "market")), key=lambda r: r["points"],
               default=None)
    if score >= 75:
        head = "Strong investor name"
    elif score >= 62:
        head = "Good, worth catching"
    elif score >= 50:
        head = "Marginal: catch only if cheap"
    else:
        head = "Skip"
    bits = []
    if best:
        bits.append(f"best: {best['name'][0].lower() + best['name'][1:]}")
    if worst and worst["points"] <= -3:
        bits.append(f"held back by: {worst['name'][0].lower() + worst['name'][1:]}")
    return head + (" (" + "; ".join(bits) + ")" if bits else "") + "."


def score_many(domains, **kw) -> list[Score]:
    return [score_domain(d, **kw) for d in domains]
