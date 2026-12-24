"""Fit dropcatch/scoring/data/price_model.json, the numbers behind the price estimates (dropcatch/scoring/price.py).

    python tools/fit_prices.py --sales sales.csv --expiring expiring.txt --db dropcatch.db [--until 2025-01-01] [--out FILE]

sales.csv: domain,price,date of sales to end users, in USD. expiring.txt: random expiring .com names, one a line.
--db: a database with the sales statistics (read only); each sale is taken out of them before its name is looked at, or the
model would learn to read the answer. None of these files is part of DropCatch: only the fitted numbers are, and they name
no name. Needs numpy and scipy, which the app itself doesn't.
"""
import argparse
import csv
import json
import math
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import log_ndtr

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dropcatch.scoring import price as P  # noqa: E402
from dropcatch.scoring.engine import context, score_domain  # noqa: E402
from dropcatch.scoring.sales import POSITIONS, SalesStats  # noqa: E402

OUT = ROOT / "dropcatch" / "scoring" / "data" / "price_model.json"
SOFT, LOW, SMOOTH = 8.0, 0.3, 8.0  # pull towards 0; for the few names with a market of their own; between neighbouring steps
FEW = ("ex|", "exn|", "rec|", "zw", "used", "s|w", "s|s", "g:word", "g:L", "len:word", "wt", "vow", "rare", "rep", "cvcv")


def without(v, p):
    """A word's statistics without one sale at price p."""
    n, a, m, s = v
    if n < 1 or n * a < p * .98 or m < p * .98:
        return None  # that sale isn't in there
    if n < 2:
        return 0.0, 0.0, 0.0, 0.0
    k = n - 1
    a2 = max(1.0, (n * a - p) / k)
    s2 = math.sqrt(max(0.0, (n * (s * s + a * a) - p * p) / k - a2 * a2))
    return float(k), a2, m if m > p * 1.01 else min(p, max(a2, a2 + (2.2 * s2 if k > 2 else s2))), s2 if k > 1 else 0.0


class Less(SalesStats):
    """The statistics as they were before this name sold."""

    def __init__(self, st, words, price):
        self.keywords, self.tlds, self.st, self.cut = st.keywords, st.tlds, st, {}
        for i, w in enumerate(words):
            pos = "exact" if len(words) == 1 else "start" if i == 0 else "end" if i == len(words) - 1 else "middle"
            v = without(st.kw4(w, pos), price)
            if v:
                self.cut[w, pos] = v

    def __bool__(self):
        return True

    def kw4(self, w, pos):
        return self.cut.get((w, pos)) or self.st.kw4(w, pos)

    def kw(self, w, pos):
        return self.kw4(w, pos)[:2]

    def all_positions(self, w):
        return {p: self.kw4(w, p) for p in POSITIONS}


def stats(db):
    from dropcatch.db import DB
    return SalesStats.load(DB(db))


def start(st):
    global STATS, USUAL
    STATS, USUAL = st, P.usual_of(st)


def look(x):
    """(kind|com or x, features of the price, features of the demand)"""
    d, price, year = x
    c = context(d)
    g = P.kind(c)
    if g is None or not c.sld or g[0] == "N":
        return None  # numbers alone have floor prices of their own
    c = context(d, sales=Less(STATS, c.words, price) if price else STATS)
    s = score_domain(d, lean=True).score
    return f"{g}|{'com' if c.tld == 'com' else 'x'}", P.features(c, s, USUAL, year), P.demand_features(c, s) if c.tld == "com" else None


def matrix(rows, keys):
    ix, x = {k: i for i, k in enumerate(keys)}, np.zeros((len(rows), len(keys)))
    for n, f in enumerate(rows):
        for k, v in f:
            if k in ix:
                x[n, ix[k]] += v
    return x


def pull(keys, soft, low, smooth):
    """Every number is pulled towards 0, and neighbouring steps of one feature towards each other."""
    r, by = np.diag([low if k.startswith(FEW) else soft for k in keys]).astype(float), defaultdict(list)
    for i, k in enumerate(keys):
        a, _, b = k.rpartition(":")
        try:
            by[a].append((float(b), i))
        except ValueError:
            pass
    for v in by.values():
        v.sort()
        for (_, i), (_, j) in zip(v, v[1:]):
            r[i, i] += smooth
            r[j, j] += smooth
            r[i, j] -= smooth
            r[j, i] -= smooth
    return r


def hazard(a):
    return np.exp(-a * a / 2 - math.log(math.sqrt(2 * math.pi)) - log_ndtr(-a))


def fit_price(x, y, cut, s, r):
    """The most likely numbers when log prices are normal around the sum, and none under `cut` was reported."""
    base, th = float(np.median(y)) - .6, np.zeros(x.shape[1])
    for _ in range(60):
        mu = base + x @ th
        a = (cut - mu) / s
        h = hazard(a)
        g = x.T @ (((y - mu) / s - h) / s) - r @ th
        step = np.linalg.solve((x.T * (np.clip(1 - h * (h - a), .03, 1) / s ** 2)) @ x + r, g)
        th += step
        if np.abs(step).max() < 1e-4:
            break
    return base, th


def fit_demand(x, y, w, r):
    b = np.zeros(x.shape[1])
    for _ in range(40):
        p = 1 / (1 + np.exp(-np.clip(x @ b, -30, 30)))
        step = np.linalg.solve((x.T * (w * p * (1 - p))) @ x + r, x.T @ (w * (y - p)) - r @ b)
        b += step
        if np.abs(step).max() < 1e-5:
            break
    return b


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in ("sales", "expiring", "db"):
        ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--until", default="9999")
    ap.add_argument("--out", default=str(OUT))
    o = ap.parse_args()
    sales = []
    for r in csv.reader(open(o.sales, encoding="utf-8")):
        if len(r) >= 3 and r[1].replace(".", "").isdigit() and r[2] < o.until:
            sales.append((r[0].lower(), float(r[1]), r[2]))
    cut = [math.log(695) if t < "2016" else math.log(1995) for _, _, t in sales]  # the reports began at $700, then at $2,000
    keep = [i for i, (_, p, _) in enumerate(sales) if math.log(p) >= cut[i]]
    ask = [(sales[i][0], sales[i][1], int(sales[i][2][:4]) + (int(sales[i][2][5:7]) - .5) / 12) for i in keep]
    free = [(d.strip().lower(), 0.0, 2026.9) for d in open(o.expiring, encoding="utf-8") if d.strip()]
    with Pool(4, start, (stats(o.db),)) as pool:
        got = pool.map(look, ask, chunksize=100)
        none = [x for x in pool.map(look, free, chunksize=200) if x]
    ok = [i for i, x in enumerate(got) if x]
    y, cut = np.array([math.log(ask[i][1]) for i in ok]), np.array([cut[keep[i]] for i in ok])
    got = [got[i] for i in ok]
    kinds = np.array([x[0].split("|")[0] for x in got])

    seen = Counter(k for x in got for k, _ in x[1])
    keys = sorted(k for k, n in seen.items() if n >= 6)
    x, r = matrix([g[1] for g in got], keys), pull(keys, SOFT, LOW, SMOOTH)
    fold, spread, s = np.random.default_rng(3).integers(0, 5, len(y)), {}, np.full(len(y), 1.15)
    for _ in range(3):  # the spread of each kind of name, measured on names left out of the fit
        mu = np.zeros(len(y))
        for f in range(5):
            t = fold != f
            b, th = fit_price(x[t], y[t], cut[t], s[t], r)
            mu[~t] = b + x[~t] @ th
        for k in sorted(set(kinds)):
            m = kinds == k
            if m.sum() < 40:
                spread[k] = 1.3
            else:
                loss = lambda z, m=m: float(np.mean((y[m] - mu[m]) ** 2 / 2 / z ** 2 + math.log(z) + log_ndtr(-(cut[m] - mu[m]) / z)))  # noqa: E731
                spread[k] = float(minimize_scalar(loss, bounds=(.6, 2.2), method="bounded").x)
            s[m] = spread[k]
    top = {}
    m = np.array([g[0] == "word|com" for g in got])  # one-word .com names: the sum is too low for the very best
    if m.sum() >= 60:
        off = lambda z: float(((y[m] - z) ** 2 / 2 / s[m] ** 2 + log_ndtr(-(cut[m] - z) / s[m])).sum())  # noqa: E731
        _, h, more = min((off(mu[m] + b * np.maximum(0, mu[m] - h)) + b * b, h, b) for h in np.quantile(mu[m], (.35, .5, .6, .7, .8)) for b in np.arange(0, 1.51, .05))
        top["word|com"] = [round(float(h), 3), round(float(more), 3)]
    base, th = fit_price(x, y, cut, s, r)
    now = [i for i, k in enumerate(keys) if k == "year:2026"][0]
    price = {k: round(float(v), 4) for k, v in zip(keys, th)}

    # what is usual for each kind of name, to say what makes one dearer or cheaper
    typical, groups = {}, defaultdict(list)
    for g, f, _ in got:
        fam = defaultdict(float)
        for k, v in f:
            fam[P.FAMILY.get(k.split(":")[0].split("|")[0], "")] += price.get(k, 0.0) * v
            if k.startswith("year:"):
                fam["year"] += price.get(k, 0.0) * v
        fam["mu"] = base + sum(price.get(k, 0.0) * v for k, v in f) - fam["year"] + th[now]
        groups[g].append(fam)
    for g, v in groups.items():
        if len(v) >= 10:
            names = {k for f in v for k in f if k not in ("", "year")}
            typical[g] = {k: round(float(np.median([f.get(k, 0.0) for f in v]) if k == "mu" else np.mean([f.get(k, 0.0) for f in v])), 4) for k in sorted(names)}

    pos = [g[2] for g in got if g[2]]
    neg = [g[2] for g in none if g[2]]
    many = Counter(k for f in pos + neg for k, _ in f)
    dkeys = sorted(k for k, n in many.items() if n >= 15)
    dx = np.c_[matrix(pos + neg, dkeys), np.ones(len(pos) + len(neg))]
    dr = np.zeros((len(dkeys) + 1,) * 2)
    dr[:-1, :-1] = pull(dkeys, 2.0, 2.0, 10.0)
    dy, w = np.r_[np.ones(len(pos)), np.zeros(len(neg))], np.r_[np.ones(len(pos)), np.full(len(neg), 20.0)]
    b = fit_demand(dx, dy, w, dr)
    level = math.log(20.0 * len(neg) / len(pos))
    z = np.exp(dx[len(pos):] @ b + level)
    level -= math.log(float(z.mean()))  # an average expiring name counts as 1

    data = {"fitted_on": {"sales": len(got), "expiring": len(neg)}, "base": round(base, 4), "price": price,
            "top": top, "spread": {str(k): round(v, 3) for k, v in sorted(spread.items())}, "typical": dict(sorted(typical.items())),
            "demand_base": round(float(b[-1]) + level, 4), "demand": {k: round(float(v), 4) for k, v in zip(dkeys, b)}}
    Path(o.out).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"{len(got)} sales, {len(neg)} expiring names, {len(keys)} + {len(dkeys)} numbers -> {o.out}")
    print("spread:", data["spread"], "top:", top)


if __name__ == "__main__":
    main()
