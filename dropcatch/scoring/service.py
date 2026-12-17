"""Scoring inside the app: stored weights, scored lists, imported metrics and free registry lookups."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import re
import zipfile
from datetime import datetime, timezone

from ..db import DB, now_iso
from . import lexicon as L
from .engine import Score, score_domain, split_domain, valid
from .factors import FACTORS, PILLARS
from .sales import SalesStats

DOMAIN_RE = re.compile(r"(?<![a-z0-9.-])((?:xn--)?[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.(?:[a-z]{2,24}|xn--[a-z0-9-]+)(?:\.[a-z]{2,3})?)(?![a-z0-9-])",
                       re.I)

# Header names other tools use for the same number. Keys are what the factors read.
METRIC_SYNONYMS = {
    "backlinks": ["backlinks", "bl", "links", "external links", "majestic bl", "total backlinks"],
    "ref_domains": ["ref_domains", "referring domains", "rd", "refdomains", "ref domains", "domain pop", "dp"],
    "search_volume": ["search_volume", "search volume", "volume", "sv", "searches", "monthly searches", "avg monthly searches"],
    "cpc": ["cpc", "cost per click", "top of page bid (high range)", "avg cpc"],
    "archive_year": ["archive_year", "wayback", "wb", "archive", "birth", "first seen", "aby", "archive birth year"],
    "snapshots": ["snapshots", "wayback snapshots", "archive snapshots", "acr"],
    "comps": ["comps", "comparable", "comparables", "comparable sales", "namebio"],
    "tld_count": ["tld_count", "tld", "tlds", "tld count", "tlds registered", "extensions"],
    "traffic": ["traffic", "visits", "type-in", "type in traffic", "monthly visits"],
    "appraisal": ["appraisal", "estibot", "godaddy appraisal", "gdv", "value", "valuation"],
    "end_users": ["end_users", "end users", "businesses", "companies", "buyers"],
    "authority": ["authority", "da", "dr", "domain authority", "domain rating", "tf", "trust flow", "cf"],
    "last_sale": ["last_sale", "last sale", "sale price", "sold", "previous sale"],
    "backorders": ["backorders", "backorder", "bids", "bidders"],
    "spam_score": ["spam_score", "spam score", "spam"],
    "blacklisted": ["blacklisted", "blacklist", "blocklisted", "unsafe"],
    "trademark": ["trademark", "tm", "tm conflict"],
}
_HEADER = {s: key for key, names in METRIC_SYNONYMS.items() for s in names}


def extract_domains(data: bytes | str, filename: str = "") -> list[str]:
    """Every domain in a drop list: plain text, CSV in any layout, or a zip of those."""
    if isinstance(data, bytes):
        if filename.lower().endswith(".zip") or data[:2] == b"PK":
            out: list[str] = []
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for info in z.infolist():
                    if info.is_dir():
                        continue
                    if info.file_size > 2_000_000_000:
                        raise ValueError(f"{info.filename} is over 2 GB unpacked; split it")
                    out += extract_domains(z.read(info), info.filename)
            return list(dict.fromkeys(out))
        data = data.decode("utf-8", "replace")
    cells = _from_field(data)
    if cells is not None:  # only look inside the domain column / field
        data = "\n".join(cells)
    seen = dict.fromkeys(_strip_www(m.group(1).lower()) for m in DOMAIN_RE.finditer(data))
    return [d for d in seen if valid(d) and not d.endswith((".txt", ".csv", ".zip", ".png", ".jpg"))]


_DOMAIN_KEYS = ("domain", "domainname", "domain_name", "domain name", "fqdn", "name")
_JSON_FIELD = re.compile(r'"(?:domain|domainName|domain_name|DomainName|Domain|fqdn)"\s*:\s*"([^"]{3,260})"')


def _from_field(text: str):
    """Only the domain column of a CSV, or the domain field of a JSON export (GoDaddy, Dynadot,
    ExpiredDomains...), so links and descriptions in the same file are not mistaken for names.
    None when the file has no such column or field."""
    head = text.lstrip()[:1]
    if head in "[{" and head:
        names = _JSON_FIELD.findall(text)
        return names or None
    first, _, rest = text.partition("\n")
    if not rest:
        return None
    delim = max(",;\t|", key=first.count)
    cols = [c.strip().strip('"').strip().lower() for c in first.split(delim)]
    idx = next((cols.index(k) for k in _DOMAIN_KEYS if k in cols), None)
    if idx is None or len(cols) < 2:
        return None
    return (row[idx] for row in csv.reader(io.StringIO(rest), delimiter=delim) if len(row) > idx)


def _strip_www(d: str) -> str:
    return d[4:] if d.startswith("www.") and d.count(".") >= 2 else d


def _number(v: str):
    v = (v or "").strip().replace(",", "").replace("$", "").replace("%", "")
    if v.lower() in ("yes", "true", "y"):
        return 1.0
    if v.lower() in ("no", "false", "n"):
        return 0.0
    try:
        return float(v)
    except ValueError:
        return None


def parse_metrics(text: str) -> dict[str, dict]:
    """A CSV with a domain column and any of the known metric columns -> {domain: {metric: value}}."""
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    if not rows:
        return {}
    head = [h.strip().lower() for h in rows[0]]
    dcol = next((i for i, h in enumerate(head) if h in ("domain", "domain name", "name", "url", "domains")), 0)
    cols = {i: _HEADER[h] for i, h in enumerate(head) if h in _HEADER and i != dcol}
    out: dict[str, dict] = {}
    for r in rows[1:]:
        if len(r) <= dcol:
            continue
        d = r[dcol].strip().lower()
        if not valid(d):
            continue
        sld, tld = split_domain(d)
        vals = {}
        for i, key in cols.items():
            if i < len(r):
                n = _number(r[i])
                if n is not None:
                    vals[key] = n
        if vals:
            out[f"{sld}.{tld}"] = vals
    return out


class ScoreService:
    def __init__(self, db: DB, rdap=None):
        self.db, self.rdap = db, rdap

    # ---- the parameter database ----
    def weights(self) -> tuple[dict[str, float], dict[str, bool]]:
        rows = self.db.q("SELECT id, weight, enabled FROM score_factors")
        return {r["id"]: r["weight"] for r in rows}, {r["id"]: bool(r["enabled"]) for r in rows}

    def catalog(self) -> dict:
        w, en = self.weights()
        items = []
        for f in FACTORS:
            items.append({"id": f.id, "category": f.category, "pillar": f.pillar, "name": f.name,
                          "description": f.description, "kind": f.kind, "points": f.points, "source": f.source,
                          "weight": w.get(f.id, 1.0), "enabled": en.get(f.id, True), "scored": f.fn is not None})
        return {"factors": items, "pillars": {k: {"label": v[1], "max": v[0]} for k, v in PILLARS.items()},
                "settings": self.settings()}

    def set_factor(self, fid: str, weight: float | None = None, enabled: bool | None = None) -> None:
        if fid not in {f.id for f in FACTORS}:
            raise KeyError(fid)
        cur = self.db.one("SELECT weight, enabled FROM score_factors WHERE id=?", (fid,)) or {"weight": 1.0, "enabled": 1}
        w = cur["weight"] if weight is None else max(0.0, min(5.0, float(weight)))
        e = cur["enabled"] if enabled is None else int(bool(enabled))
        self.db.x("INSERT INTO score_factors(id, weight, enabled) VALUES (?,?,?) "
                  "ON CONFLICT(id) DO UPDATE SET weight=excluded.weight, enabled=excluded.enabled", (fid, w, e))

    def reset(self) -> None:
        self.db.x("DELETE FROM score_factors")

    def settings(self) -> dict:
        return {**{"gate": False, "min_score": 62}, **(self.db.setting("scoring") or {})}

    def save_settings(self, gate: bool | None = None, min_score: float | None = None) -> dict:
        s = self.settings()
        if gate is not None:
            s["gate"] = bool(gate)
        if min_score is not None:
            s["min_score"] = max(0, min(100, int(min_score)))
        self.db.set_setting("scoring", s)
        return s

    # ---- imported sales statistics (cached on the DB object, so every service sees a new import) ----
    def sales(self) -> SalesStats:
        cached = getattr(self.db, "_sales_stats", None)
        if cached is None:
            cached = self.db._sales_stats = SalesStats.load(self.db)
        return cached

    def import_sales(self, text: str) -> dict:
        res = SalesStats.import_csv(self.db, text)
        self.db._sales_stats = None
        return res

    def clear_sales(self) -> None:
        SalesStats.clear(self.db)
        self.db._sales_stats = None

    def sales_summary(self) -> dict:
        return SalesStats.summary(self.db)

    # ---- metrics ----
    def import_metrics(self, text: str) -> int:
        data = parse_metrics(text)
        for d, vals in data.items():
            old = self.db.one("SELECT data FROM domain_metrics WHERE domain=?", (d,))
            merged = {**(json.loads(old["data"]) if old else {}), **vals}
            self.db.x("INSERT INTO domain_metrics(domain, data, updated_at) VALUES (?,?,?) "
                      "ON CONFLICT(domain) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
                      (d, json.dumps(merged), now_iso()))
        return len(data)

    def metrics(self, domain: str) -> dict:
        r = self.db.one("SELECT data FROM domain_metrics WHERE domain=?", (domain,))
        return json.loads(r["data"]) if r else {}

    # ---- scoring ----
    _UPSERT = ("INSERT INTO domain_scores(domain, score, grade, type, words, verdict, breakdown, lookup, scored_at) "
               "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(domain) DO UPDATE SET score=excluded.score, "
               "grade=excluded.grade, type=excluded.type, words=excluded.words, verdict=excluded.verdict, "
               "breakdown=excluded.breakdown, lookup=excluded.lookup, scored_at=excluded.scored_at")

    @staticmethod
    def _row(s: Score, lookup: dict) -> tuple:
        return (s.domain, s.score, s.grade, s.type, " ".join(s.words), s.verdict,
                json.dumps({"pillars": s.pillars, "factors": s.factors, "offline_only": s.offline_only}),
                json.dumps(lookup) if lookup else None, now_iso())

    def _lookups(self, domains: list[str]) -> dict[str, dict]:
        out = {}
        for i in range(0, len(domains), 500):
            part = domains[i:i + 500]
            marks = ",".join("?" * len(part))
            for r in self.db.q(f"SELECT domain, lookup FROM domain_scores WHERE lookup IS NOT NULL AND domain IN ({marks})", part):
                out[r["domain"]] = json.loads(r["lookup"])
        return out

    def _all_metrics(self, domains: list[str]) -> dict[str, dict]:
        out = {}
        for i in range(0, len(domains), 500):
            part = domains[i:i + 500]
            marks = ",".join("?" * len(part))
            for r in self.db.q(f"SELECT domain, data FROM domain_metrics WHERE domain IN ({marks})", part):
                out[r["domain"]] = json.loads(r["data"])
        return out

    def score(self, domain: str, lookup: dict | None = None, save: bool = True) -> Score:
        w, en = self.weights()
        sld, tld = split_domain(domain)
        d = f"{sld}.{tld}"
        if lookup is None:
            lookup = self._lookups([d]).get(d, {})
        s = score_domain(d, weights=w, enabled=en, lookup=lookup, metrics=self.metrics(d), sales=self.sales())
        if save:
            self.db.x(self._UPSERT, self._row(s, lookup))
        return s

    _UPSERT_SHORT = ("INSERT INTO domain_scores(domain, score, grade, type, words, verdict, breakdown, scored_at) "
                     "VALUES (?,?,?,?,?,?,NULL,?) ON CONFLICT(domain) DO UPDATE SET score=excluded.score, "
                     "grade=excluded.grade, type=excluded.type, words=excluded.words, verdict=excluded.verdict, "
                     "breakdown=NULL, scored_at=excluded.scored_at")
    BIG_LIST = 20_000  # lists this long only keep names scoring SAVE_MIN+ in history
    SAVE_MIN = 50

    def score_bulk(self, domains: list[str], save: bool = True, keep: int | None = 5000,
                   min_score: float = 0) -> dict:
        """Score a list of any size (tested to 1,000,000) on every CPU core.

        Returns {"total", "grades" (over the whole list), "rows" (best `keep` at or above min_score)}.
        Saved history keeps the short result; the breakdown is rebuilt when a name is opened."""
        from .bulk import score_many
        w, en = self.weights()
        names = []
        for x in dict.fromkeys(x.strip().lower() for x in domains):
            if valid(x):
                sld, tld = split_domain(x)
                names.append(f"{sld}.{tld}")
        names = list(dict.fromkeys(names))
        save_min = self.SAVE_MIN if len(names) >= self.BIG_LIST else -1
        stamp = now_iso()

        def extra(part):
            return self._lookups(part), self._all_metrics(part)

        def on_batch(rows):
            if not save:
                return
            keep_rows = [(*r, stamp) for r in rows if r[1] >= save_min]
            if not keep_rows:
                return
            with self.db.lock:
                self.db.conn.execute("BEGIN")
                try:
                    self.db.conn.executemany(self._UPSERT_SHORT, keep_rows)
                    self.db.conn.execute("COMMIT")
                except Exception:
                    self.db.conn.execute("ROLLBACK")
                    raise

        return score_many(names, w, en, self.sales(), extra, on_batch, keep, min_score)

    def score_list(self, domains: list[str], save: bool = True) -> list[dict]:
        """Every valid name, best first (short rows). For big lists use score_bulk with `keep`."""
        return self.score_bulk(domains, save=save, keep=None)["rows"]

    async def deep(self, domain: str, cross_tlds: bool = True) -> Score:
        """Score with free registry facts: age, registrar, nameservers, and which other extensions are taken."""
        sld, tld = split_domain(domain)
        lookup = await self.lookup(f"{sld}.{tld}", cross_tlds)
        return self.score(f"{sld}.{tld}", lookup=lookup)

    async def lookup(self, domain: str, cross_tlds: bool = True) -> dict:
        if self.rdap is None:
            return {}
        sld, tld = split_domain(domain)
        out: dict = {}
        try:
            st = await self.rdap.lookup(domain)
            out["stage"] = st.stage.value
            if st.registered:
                out["age_years"] = round((datetime.now(timezone.utc) - st.registered).days / 365.25, 1)
            out["registrar"] = st.registrar or ""
            out["nameservers"] = st.nameservers or []
            out["dnssec"] = bool(st.dnssec)
        except Exception as e:  # noqa: BLE001 - a failed lookup just means fewer signals
            out["error"] = str(e)[:200]
        if cross_tlds:
            others = [t for t in L.CHECK_TLDS if t != tld]
            sem = asyncio.Semaphore(4)

            async def taken(t):
                async with sem:
                    try:
                        return t, (await self.rdap.lookup(f"{sld}.{t}")).stage.value != "available"
                    except Exception:  # noqa: BLE001
                        return t, None
            res = dict(await asyncio.gather(*(taken(t) for t in others)))
            known = {t: v for t, v in res.items() if v is not None}
            out["taken_tlds"] = sum(known.values())
            out["taken_list"] = sorted(t for t, v in known.items() if v)
            if "com" in known:
                out["com_taken"] = known["com"]
        return out

    def history(self, limit: int = 500, min_score: int = 0, q: str = "") -> list[dict]:
        rows = self.db.q("SELECT domain, score, grade, type, words, verdict, scored_at, lookup IS NOT NULL AS deep "
                         "FROM domain_scores WHERE score >= ? AND domain LIKE ? ORDER BY score DESC, domain LIMIT ?",
                         (min_score, f"%{q.lower()}%", limit))
        return rows

    def detail(self, domain: str) -> dict | None:
        r = self.db.one("SELECT * FROM domain_scores WHERE domain=?", (domain.lower(),))
        if not r:
            return None
        if not r["breakdown"]:  # scored in a bulk list: rebuild the breakdown now
            self.score(r["domain"], lookup=json.loads(r["lookup"]) if r["lookup"] else None)
            r = self.db.one("SELECT * FROM domain_scores WHERE domain=?", (domain.lower(),))
        r["breakdown"] = json.loads(r["breakdown"])
        r["lookup"] = json.loads(r["lookup"]) if r["lookup"] else None
        r["metrics"] = self.metrics(r["domain"])
        return r

    def clear(self) -> None:
        self.db.x("DELETE FROM domain_scores")

    # ---- the gate used by watches ----
    def threshold(self, per_watch: float | None) -> float | None:
        if per_watch is not None:
            return float(per_watch)
        s = self.settings()
        return float(s["min_score"]) if s["gate"] else None
