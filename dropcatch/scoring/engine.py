"""Score a domain from the factor catalogue. Offline, deterministic, no AI.

name score = extension share + (length + words + brand shares) x m     from the name alone (0-100)
  each pillar's points are scaled to its weight: extension 20, length 10, words & meaning 35, brandability 10
  (then /75 x 100), and m = 0.4 + 0.6 x extension/20 (1.0 for .com): the extension scales the rest
      + market signals (-10 to +25)                         only when lookup or imported data exists
      + risks (penalties)
clamped to 0-100. A trademark hit caps it at 10. Missing data never lowers a score.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import text as T
from .factors import FACTORS, PILLAR_WEIGHTS, PILLARS, Ctx, Factor

GRADES = [(85, "A+"), (75, "A"), (62, "B"), (50, "C"), (35, "D"), (0, "F")]
TYPE_LABELS = {
    "numeric": "Numeric", "short": "Short letters", "word": "Dictionary word", "words": "Keywords",
    "brandable": "Brandable", "mixed": "Letters + digits", "idn": "IDN",
}
DEAL_BREAKERS = {"risk_trademark", "risk_trademark_typo", "imp_trademark"}
_LABEL_RE = re.compile(r"^[a-z0-9-]{1,63}$")


def split_domain(domain: str) -> tuple[str, str]:
    d = domain.strip().lower().rstrip(".")
    d = re.sub(r"^[a-z]+://", "", d).split("/")[0]
    if d.startswith("www.") and d.count(".") >= 2:
        d = d[4:]
    for two in ("co.uk", "org.uk", "com.au", "co.nz", "com.br", "co.za", "co.in"):
        if d.endswith("." + two):
            return d[: -len(two) - 1], two
    sld, _, tld = d.rpartition(".")
    return sld, tld


def classify(sld: str) -> tuple[str, list[str]]:
    if sld.startswith("xn--") or not sld.isascii():
        return "idn", []
    plain = sld.replace("-", "")
    if plain.isdigit():
        return "numeric", []
    if re.search(r"\d", plain):
        return "mixed", [t for t in T.tokens(sld) if not t.isdigit() and T.zipf(t) > 0]
    words = list(T.segment(plain) or [])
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
    letters = re.sub(r"[^a-z]", "", sld)
    return Ctx(name, sld, tld, letters, words, kind, lookup or {}, metrics or {}, sales=sales or None)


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
        and re.fullmatch(r"[a-z]{2,24}(\.[a-z]{2,3})?|xn--[a-z0-9-]+", tld) is not None


def score_domain(domain: str, weights: dict[str, float] | None = None, lookup: dict | None = None,
                 metrics: dict | None = None, enabled: dict[str, bool] | None = None, sales=None) -> Score:
    """weights: factor id -> multiplier (1.0 default); enabled: factor id -> on/off."""
    c = context(domain, lookup, metrics, sales)
    weights = weights or {}
    enabled = enabled or {}
    raw = {p: 0.0 for p in PILLARS}
    rows = []
    breaker = False
    for f in FACTORS:
        if f.fn is None or not enabled.get(f.id, True):
            continue
        try:
            res = f.fn(c)
        except Exception as e:  # a broken factor must never stop a batch
            res = (0, f"error: {e}")
        if res is None:
            continue
        pts, note = res
        w = float(weights.get(f.id, 1.0))
        got = round(pts * w, 2)
        raw[f.pillar] += got
        if f.id in DEAL_BREAKERS and got < 0:
            breaker = True
        rows.append({"id": f.id, "name": f.name, "category": f.category, "pillar": f.pillar,
                     "kind": f.kind, "points": got, "note": note})

    pillars = {}
    for p, (cap, label) in PILLARS.items():
        if p in ("risk", "info"):
            continue
        low = -10.0 if p == "market" else 0.0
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
    has_market = any(r["pillar"] == "market" for r in rows)
    total = base + pillars["market"]["points"] if has_market else base
    if not has_market:
        pillars.pop("market")
    risk = raw["risk"]
    pillars["risk"] = {"label": PILLARS["risk"][1], "points": round(risk, 1), "max": 0}
    total = max(0.0, min(100.0, total + risk))
    if breaker:
        total = min(total, 10.0)
    total = round(total)
    rows.sort(key=lambda r: (r["pillar"] == "info", -abs(r["points"])))
    g = grade_for(total)
    return Score(c.domain, total, g, TYPE_LABELS.get(c.kind, c.kind) + (" (hyphenated)" if "-" in c.sld else ""),
                 c.words, pillars, rows, _verdict(total, rows, breaker), not has_market)


def _verdict(score: int, rows: list[dict], breaker: bool) -> str:
    if breaker:
        return "Avoid: trademark risk."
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
