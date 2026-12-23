"""The arithmetic of daily learning: from names and what became of them to small changes in the scoring weights.

Plain statistics, no AI service. Each name has its score, the points every parameter gave it, and whether somebody caught
it. A logistic regression asks which parameters explain the catches better than the score already does; the answer is a
multiplier for each, held close to 1 unless many names speak for a change (ridge penalty). A change is kept only if it
ranks names it was *not* learned from better than before, scored by the real engine, in both sources: deleted names
(caught or not) and expiring auctions (bids or none). Tested on 22 Dec 2026: learning from the drops alone made the
app worse at telling which names draw bids, so neither source may teach it anything that costs the other.

The registry warnings, trademarks, adult words and other risks are never learned: catchers do take such names, and that
is no reason to buy them.
"""
from __future__ import annotations

import math
import random

from .engine import PILLAR_WEIGHTS, SIGNAL_SPAN, Settings, score_domain
from .factors import FACTORS, PILLARS

LOW, HIGH = 0.5, 1.5     # a learned multiplier never leaves this range
STEP = 0.1               # nor moves more than this in one day
SPREAD = 0.25            # how far a multiplier is expected to stray from 1, before any names speak
MIN_NAMES = 60           # a parameter must have touched this many names, and...
MIN_CAUGHT = 5           # ...this many catches must have been expected among them
ROUNDS = 60
SURE = 0.8               # share of the bootstrap runs that must agree a change is an improvement
TOP_DRIFT = 1.0          # the best names' average score may rise by this much: your auto-buy limit must keep its meaning

_PILLARS = ("length", "words", "brand", "signals", "fit", "demand")
LEARNABLE = {f.id: f.pillar for f in FACTORS if f.kind == "auto" and f.pillar in _PILLARS
             and not f.id.startswith("pol_") and f.id not in ("word_slang", "dem_ad_restricted")}


def _slope(pillar: str) -> float:
    """What one point of a parameter is worth in the final score, about."""
    if pillar in PILLAR_WEIGHTS:
        return PILLAR_WEIGHTS[pillar] / PILLARS[pillar][0] / sum(PILLAR_WEIGHTS.values()) * 100
    return 40 / SIGNAL_SPAN


SLOPE = {p: _slope(p) for p in set(LEARNABLE.values())}


def points(domain: str, weights: dict, enabled: dict, sales) -> tuple[int, dict[str, float]]:
    """(score, parameter -> points) of a name, from the name and sales statistics alone."""
    s = score_domain(domain, weights=weights, enabled=enabled, sales=sales)
    return s.score, {f["id"]: f["points"] for f in s.factors if f["points"] and f["id"] in LEARNABLE}


def _sig(x: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, x))))


def _line(s: list[float], y: list[int]) -> tuple[float, float]:
    """Logistic fit of caught on the score alone (Newton's method)."""
    a, b = -2.0, 0.0
    for _ in range(25):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for x, t in zip(s, y):
            p = _sig(a + b * x)
            r, w = t - p, p * (1 - p)
            g0 += r
            g1 += r * x
            h00 += w
            h01 += w * x
            h11 += w * x * x
        det = h00 * h11 - h01 * h01
        if det <= 1e-9:
            break
        da, db = (h11 * g0 - h01 * g1) / det, (h00 * g1 - h01 * g0) / det
        a, b = a + da, b + db
        if abs(da) + abs(db) < 1e-6:
            break
    return a, b


def fit(rows: list[tuple[int, dict, int, str]]) -> dict[str, float]:
    """rows: (score, points, caught, source) with the points given at today's own weights. Returns id -> multiplier.

    Each source (drops, auction bids) has its own rate of success and its own trust in the score; the multipliers are
    shared, so a parameter moves only as far as the sources together ask for."""
    y = [r[2] for r in rows]
    eta, trust = [0.0] * len(rows), {}
    for src in {r[3] for r in rows}:
        at = [n for n, r in enumerate(rows) if r[3] == src]
        mid = sum(rows[n][0] for n in at) / len(at)
        s = [(rows[n][0] - mid) / 10 for n in at]
        a, b = _line(s, [y[n] for n in at])
        if b <= 0.02:  # the score doesn't tell names apart here: nothing to correct against
            return {}
        trust[src] = b / 10, sum(y[n] for n in at) / len(at)
        for n, x in zip(at, s):
            eta[n] = a + b * x
    seen: dict[str, list] = {}
    due: dict[str, float] = {}
    for n, (_, pts, _, src) in enumerate(rows):
        b, rate = trust[src]
        for i, p in pts.items():
            if i in LEARNABLE:
                seen.setdefault(i, []).append((n, p * SLOPE[LEARNABLE[i]] * b))
                due[i] = due.get(i, 0) + rate
    u = {i: 0.0 for i, v in seen.items() if len(v) >= MIN_NAMES and due[i] >= MIN_CAUGHT}
    ridge = 1 / SPREAD ** 2
    for _ in range(ROUNDS):  # one parameter at a time, each a small Newton step
        moved = 0.0
        for i in sorted(u):
            g, h = -ridge * u[i], ridge
            for n, q in seen[i]:
                p = _sig(eta[n])
                g += (y[n] - p) * q
                h += p * (1 - p) * q * q
            new = max(LOW - 1, min(HIGH - 1, u[i] + g / h))
            d = new - u[i]
            if abs(d) > 1e-4:
                for n, q in seen[i]:
                    eta[n] += d * q
                u[i] = new
                moved = max(moved, abs(d))
        if moved < 0.004:
            break
    return {i: round(1 + v, 3) for i, v in u.items() if abs(v) >= 0.02}


def step(old: dict[str, float], goal: dict[str, float], size: float = STEP) -> dict[str, float]:
    """One day's move from the multipliers in use towards the goal."""
    out = {}
    for i in old.keys() | goal.keys():
        a, b = old.get(i, 1.0), goal.get(i, 1.0)
        v = round(max(LOW, min(HIGH, a + max(-size, min(size, b - a)))), 3)
        if abs(v - 1) >= 0.01:
            out[i] = v
    return out


def merge(weights: dict, learned: dict, default) -> dict:
    """The weights to score with: yours where you set one, else the default times what was learned."""
    return {**{i: default(i) * m for i, m in learned.items() if i not in weights}, **weights}


def auc(good: list[float], bad: list[float]) -> float:
    """How often a caught name scores above one nobody wanted (0.5: no better than chance)."""
    if not good or not bad:
        return 0.5
    alls = sorted(good + bad)
    first: dict[float, int] = {}
    last: dict[float, int] = {}
    for k, v in enumerate(alls):
        first.setdefault(v, k)
        last[v] = k
    ranks = sum((first[v] + last[v]) / 2 for v in good)
    return (ranks - len(good) * (len(good) - 1) / 2) / len(good) / len(bad)


def compare(before: list[float], after: list[float], y: list[int], src: list[str], rounds: int = 120) -> dict:
    """Ranking before and after on the same names, source by source, and how sure the average gain is (bootstrap)."""
    groups = [[n for n, x in enumerate(src) if x == k] for k in sorted(set(src))]

    def rank(v, pick):
        return auc([v[n] for n in pick if y[n]], [v[n] for n in pick if not y[n]])
    rng, better = random.Random(1), 0
    for _ in range(rounds):
        gain = 0.0
        for g in groups:
            pick = rng.choices(g, k=len(g))
            gain += rank(after, pick) - rank(before, pick)
        better += gain > 0
    each = {k: [round(rank(before, g), 4), round(rank(after, g), 4)] for k, g in zip(sorted(set(src)), groups)}
    return {"sources": each, "sure": round(better / rounds, 2),
            "before": round(sum(v[0] for v in each.values()) / len(each), 4),
            "after": round(sum(v[1] for v in each.values()) / len(each), 4)}


def study(old_rows: list[tuple], new_rows: list[tuple], own: dict, enabled: dict, learned: dict, sales, default) -> dict:
    """Learn from old_rows, prove it on new_rows. Rows: (domain, caught, source). `own`: the weights you set yourself.

    Returns {"weights": multipliers to use from now on, "kept": bool, ...the figures behind it}."""
    base, en = Settings(own), Settings(enabled)
    goal = {i: m for i, m in fit([(*points(d, base, en, sales), y, src) for d, y, src in old_rows]).items() if i not in own}

    def scores(m: dict) -> list[int]:
        w = Settings(merge(own, m, default))
        return [score_domain(d, weights=w, enabled=en, sales=sales, lean=True).score for d, _, _ in new_rows]
    plain, now = scores({}), scores(learned)
    top = sorted(range(len(plain)), key=lambda k: -plain[k])[:max(1, len(plain) // 50)]
    for _ in range(4):
        new = step(learned, goal)
        got = scores(new)
        if sum(got[k] - plain[k] for k in top) / len(top) <= TOP_DRIFT:
            break
        # too generous at the top: hold the rises back, let the falls through
        goal = {i: (1 + (m - 1) / 2 if m > 1 else m) for i, m in goal.items()}
    else:
        new, got = learned, now
    y = [c for _, c, _ in new_rows]
    res = compare(now, got, y, [x for _, _, x in new_rows])
    kept = (new != learned and res["after"] > res["before"] and res["sure"] >= SURE
            and all(b >= a - 0.0005 for a, b in res["sources"].values()))  # a gain in one must not cost the other
    return {"weights": new if kept else learned, "kept": kept, **res, "learned_from": len(old_rows),
            "tested_on": len(y)}
