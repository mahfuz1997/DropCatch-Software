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
    def __init__(self, keywords: dict | None = None, tlds: dict | None = None):
        # keyword -> position -> (sales count, average, record price, standard deviation)
        self.keywords: dict[str, dict[str, tuple]] = keywords or {}
        self.tlds: dict[str, dict[str, float]] = tlds or {}

    def __bool__(self) -> bool:
        return bool(self.keywords or self.tlds)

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
        while rows := db.q("SELECT rowid id, keyword, position, n, avg, mx, sd FROM sales_keywords WHERE rowid > ? "
                           "ORDER BY rowid LIMIT 4000", (last,)):
            last = rows[-1]["id"]
            for r in rows:
                kws.setdefault(r["keyword"], {})[r["position"]] = (r["n"], r["avg"], r["mx"] or r["avg"], r["sd"] or 0.0)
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
            with db.lock:
                db.conn.execute("BEGIN")
                db.conn.execute("DELETE FROM sales_keywords")
                db.conn.executemany("INSERT OR REPLACE INTO sales_keywords(keyword, position, n, avg, mx, sd) "
                                       "VALUES (?,?,?,?,?,?)", data)
                db.conn.execute("COMMIT")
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
            with db.lock:
                db.conn.execute("BEGIN")
                db.conn.execute("DELETE FROM sales_tlds")
                db.conn.executemany("INSERT OR REPLACE INTO sales_tlds(tld, n_1y, avg_1y, n_all, retail_avg, wholesale_avg, "
                                       "data) VALUES (?,?,?,?,?,?,?)", data)
                db.conn.execute("COMMIT")
            return {"kind": "extensions", "rows": len(data)}
        raise ValueError("unrecognised file: expected a 'keyword' or an 'extension' column")

    @staticmethod
    def summary(db) -> dict:
        return {"keywords": db.one("SELECT COUNT(DISTINCT keyword) n FROM sales_keywords")["n"],
                "extensions": db.one("SELECT COUNT(*) n FROM sales_tlds")["n"]}

    @staticmethod
    def clear(db) -> None:
        db.x("DELETE FROM sales_keywords")
        db.x("DELETE FROM sales_tlds")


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
