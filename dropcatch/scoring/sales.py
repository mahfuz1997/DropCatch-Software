"""Sales statistics you import yourself (e.g. NameBio's keyword and extension stats CSVs).

The data is stored only in your own database. DropCatch ships no sales data: import files you are licensed to use.

Keyword file: a `keyword` column and, per position (exact, start, end, middle), `<pos>_sale_count`,
`<pos>_price_avg` and, when present, `<pos>_price_max` and `<pos>_price_stddev`. Optional yearly columns without a
position (`1y_sale_count`, `5y_sale_count`) give a keyword's sales trend. Extension file: an `extension` column with
any of NameBio's columns (`all_`, `5y_`, `3y_`, `2y_`, `1y_`, `3m_`, `1m_`, `1w_` windows; `all_retail_` and
`all_wholesale_` splits; `_sale_count`, `_price_sum`, `_price_avg`, `_price_max`, `_price_stddev`). Every numeric
column is kept, so the history over time can be scored.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import math
import sys
from pathlib import Path

log = logging.getLogger("dropcatch.scoring")

POSITIONS = ("exact", "start", "end", "middle")
TREND = "_trend"   # pseudo-position holding a keyword's (1y sales, 5y sales) when the file has them
FORMAT = "v2"      # bump when the stored form changes, so files are imported again on start


def _f(v) -> float:
    try:
        return float(str(v).replace(",", "").replace("$", "") or 0)
    except ValueError:
        return 0.0


class SalesStats:
    def __init__(self, keywords: dict | None = None, tlds: dict | None = None, sold=None):
        # keyword -> position -> (sales count, average, record price, standard deviation)
        self.keywords: dict[str, dict[str, tuple]] = keywords or {}
        self.tlds: dict[str, dict[str, float]] = tlds or {}
        self.sold = sold  # soldwords.SoldWords with the sales of your own reports in them; None: as shipped
        self.usual: dict[str, float] | None = None  # price.usual_of

    def __bool__(self) -> bool:
        return bool(self.keywords or self.tlds)

    def plain(self) -> "SalesStats":
        """Without the sales of your own reports: the names in them teach the weights, and must not vouch for themselves."""
        return SalesStats(self.keywords, self.tlds)

    def kw(self, word: str, position: str) -> tuple[float, float]:
        """(sales count, average price) of names with `word` at `position`."""
        v = self.keywords.get(word, {}).get(position)
        return (v[0], v[1]) if v else (0.0, 0.0)

    def kw4(self, word: str, position: str) -> tuple[float, float, float, float]:
        """(sales count, average, record price, standard deviation) of names with `word` at `position`."""
        v = self.keywords.get(word, {}).get(position)
        if not v:
            return (0.0, 0.0, 0.0, 0.0)
        return (v[0], v[1], v[2] if len(v) > 2 else v[1], v[3] if len(v) > 3 else 0.0)

    def all_positions(self, word: str) -> dict[str, tuple]:
        return {p: self.kw4(word, p) for p in POSITIONS}

    def trend(self, word: str) -> tuple[float, float] | None:
        """(sales in the last year, sales in the last 5 years) for a keyword, when the file has yearly columns."""
        v = self.keywords.get(word, {}).get(TREND)
        return (v[0], v[1]) if v else None

    def tld(self, tld: str) -> dict | None:
        return self.tlds.get(tld)

    # ---- storage ----
    @classmethod
    def load(cls, db) -> "SalesStats":
        kws: dict = {}
        last = 0  # in parts: reading all of it at once would keep every request and race waiting for the database
        while rows := db.q("SELECT rowid, keyword, position, n, avg, mx, sd FROM sales_keywords WHERE rowid > ? "
                           "ORDER BY rowid LIMIT 4000", (last,), plain=True):
            last = rows[-1][0]
            for _, word, position, n, avg, mx, sd in rows:
                kws.setdefault(word, {})[position] = (n, avg, mx or avg, sd or 0.0)
        tlds = {}
        for r in db.q("SELECT * FROM sales_tlds"):
            t = json.loads(r["data"]) if r.get("data") else {}
            t.update(n_1y=r["n_1y"], avg_1y=r["avg_1y"], n_all=r["n_all"], retail_avg=r["retail_avg"],
                     wholesale_avg=r["wholesale_avg"])
            tlds[r["tld"]] = t
        return cls(kws, tlds)

    @staticmethod
    def import_csv(db, text: str) -> dict:
        rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
        if not rows:
            raise ValueError("the file is empty")
        head = {h.strip().lower() for h in rows[0].keys() if h}
        if "keyword" in head:
            data = []
            for r in rows:
                r = {k.strip().lower(): v for k, v in r.items() if k}
                kw = (r.get("keyword") or "").strip().lower()
                if not kw:
                    continue
                for pos in POSITIONS:
                    n = _f(r.get(f"{pos}_sale_count"))
                    if n:
                        avg = _f(r.get(f"{pos}_price_avg"))
                        data.append((kw, pos, n, avg, _f(r.get(f"{pos}_price_max")) or avg,
                                     _f(r.get(f"{pos}_price_stddev"))))
                if r.get("1y_sale_count") not in (None, "") and r.get("5y_sale_count") not in (None, ""):
                    data.append((kw, TREND, _f(r["1y_sale_count"]), _f(r["5y_sale_count"]), 0.0, 0.0))
            if not data:
                raise ValueError("no keyword sales columns found (expected e.g. start_sale_count, start_price_avg)")
            db.refill("sales_keywords", "keyword, position, n, avg, mx, sd", data)
            db.saved("sales figures")
            return {"kind": "keywords", "rows": len({d[0] for d in data})}
        if "extension" in head or "tld" in head:
            data = []
            for r in rows:
                r = {k.strip().lower(): v for k, v in r.items() if k}
                t = (r.get("extension") or r.get("tld") or "").strip().lower().lstrip(".")
                if t:
                    full = {k: _f(v) for k, v in r.items() if k not in ("extension", "tld") and v not in (None, "")}
                    data.append((t, _f(r.get("1y_sale_count")), _f(r.get("1y_price_avg")), _f(r.get("all_sale_count")),
                                 _f(r.get("all_retail_price_avg")), _f(r.get("all_wholesale_price_avg")),
                                 json.dumps(full)))
            db.refill("sales_tlds", "tld, n_1y, avg_1y, n_all, retail_avg, wholesale_avg, data", data)
            db.saved("sales figures")
            return {"kind": "extensions", "rows": len(data)}
        raise ValueError("unrecognised file: expected a 'keyword' or an 'extension' column")

    @staticmethod
    def summary(db) -> dict:
        return db.kept("sales figures", db.stamps.get("sales figures", 0), lambda: {
            "keywords": db.one("SELECT COUNT(DISTINCT keyword) n FROM sales_keywords")["n"],
            "extensions": db.one("SELECT COUNT(*) n FROM sales_tlds")["n"]})

    @staticmethod
    def clear(db) -> None:
        db.x("DELETE FROM sales_keywords")
        db.x("DELETE FROM sales_tlds")
        db.saved("sales figures")


def sales_dirs(db_path: str | Path) -> list[Path]:
    """Folders searched for stats CSVs on start: next to the database, and next to the program."""
    dirs = [Path(db_path).resolve().parent / "sales"]
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent / "sales")
    return list(dict.fromkeys(dirs))


def auto_import(db, dirs: list[Path]) -> list[str]:
    """Import every *.csv in `dirs` that is new or changed since the last start. Returns what was imported."""
    seen = dict(db.setting("sales_files") or {})
    done = []
    for d in dirs:
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.csv")):
            try:
                raw = f.read_bytes()
                digest = FORMAT + ":" + hashlib.sha256(raw).hexdigest()
                if seen.get(f.name) == digest:
                    continue
                res = SalesStats.import_csv(db, raw.decode("utf-8", "replace"))
                seen[f.name] = digest
                done.append(f"{f.name}: {res['rows']} {res['kind']}")
                log.info("imported sales statistics from %s (%s %s)", f, res["rows"], res["kind"])
            except Exception as e:  # noqa: BLE001 - a bad file must not stop the app
                log.warning("could not import %s: %s", f, e)
    if done:
        db.set_setting("sales_files", seen)
        db._sales_stats = None
    return done


def _without(v: tuple, price: float) -> tuple[float, float, float, float] | None:
    """A word's figures without one sale at this price; None when that sale can't be among them."""
    n, avg, top, sd = v
    if n < 1 or n * avg < price * .98 or top < price * .98:
        return None
    if n < 2:
        return 0.0, 0.0, 0.0, 0.0
    k = n - 1
    avg2 = max(1.0, (n * avg - price) / k)
    sd2 = math.sqrt(max(0.0, (n * (sd * sd + avg * avg) - price * price) / k - avg2 * avg2))
    return float(k), avg2, top if top > price * 1.01 else min(price, max(avg2, avg2 + (2.2 * sd2 if k > 2 else sd2))), sd2 if k > 1 else 0.0


class Less(SalesStats):
    """The statistics as they were before a name sold. Without this, an estimate of a past sale would peek at the answer."""

    def __init__(self, stats: SalesStats, words: list[str], price: float):
        super().__init__(stats.keywords, stats.tlds)
        self.stats, self.cut = stats, {}
        for i, w in enumerate(words):
            pos = "exact" if len(words) == 1 else "start" if i == 0 else "end" if i == len(words) - 1 else "middle"
            v = _without(stats.kw4(w, pos), price)
            if v:
                self.cut[w, pos] = v

    def kw4(self, word: str, position: str) -> tuple[float, float, float, float]:
        return self.cut.get((word, position)) or self.stats.kw4(word, position)

    def kw(self, word: str, position: str) -> tuple[float, float]:
        return self.kw4(word, position)[:2]
