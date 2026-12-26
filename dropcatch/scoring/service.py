"""Scoring inside the app: stored weights, scored lists, imported metrics and free registry lookups."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import threading
import zipfile
from datetime import datetime, timezone

from ..aside import in_order
from ..db import DB, now_iso
from ..findnames import find_names
from . import lexicon as L
from . import ready
from .engine import Score, score_domain, split_domain, valid
from .factors import FACTORS, PILLARS, default_weight
from .learn import merge
from .sales import SalesStats
from .soldwords import SoldWords

# Header names other tools use for the same number. Keys are what the factors read.
METRIC_SYNONYMS = {
    "backlinks": ["backlinks", "bl", "links", "external links", "majestic bl", "total backlinks", "majesticbacklinks"],
    "ref_domains": ["ref_domains", "referring domains", "rd", "refdomains", "ref domains", "domain pop", "dp",
                    "majesticreferringdomains"],
    "search_volume": ["semrushsearchvolume", "search_volume", "search volume", "volume", "sv", "searches", "monthly searches", "avg monthly searches"],
    "cpc": ["semrushcpc", "cpc", "cost per click", "top of page bid (high range)", "avg cpc"],
    "archive_year": ["archive_year", "wayback", "wb", "archive", "birth", "first seen", "aby", "archive birth year"],
    "snapshots": ["snapshots", "wayback snapshots", "archive snapshots", "acr"],
    "comps": ["comps", "comparable", "comparables", "comparable sales", "namebio"],
    "tld_count": ["tld_count", "tld", "tlds", "tld count", "tlds registered", "extensions", "exactmatchtlds"],
    "traffic": ["traffic", "visits", "type-in", "type in traffic", "monthly visits"],
    "appraisal": ["appraisal", "estibot", "godaddy appraisal", "gdv", "value", "valuation", "govalue"],
    "end_users": ["end_users", "end users", "businesses", "companies", "buyers"],
    "authority": ["authority", "da", "dr", "domain authority", "domain rating", "cf"],
    "trust_flow": ["trust_flow", "tf", "trust flow", "majestictf", "majestic tf"],
    "last_sale": ["last_sale", "last sale", "sale price", "sold", "previous sale"],
    "backorders": ["backorders", "backorder", "bids", "bidders"],
    "spam_score": ["spam_score", "spam score", "spam"],
    "blacklisted": ["blacklisted", "blacklist", "blocklisted", "unsafe"],
    "trademark": ["trademark", "tm", "tm conflict"],
    # auction files (GoDaddy's expired-auction inventory uses these column names)
    "bids": ["numberofbids", "number of bids", "bid count", "auction bids"],
    "auction_price": ["auction_price", "price", "current price", "auction price", "current bid", "min bid"],
    "pageviews": ["pageviews", "page views"],
    "listed_age": ["listed_age", "domainage", "domain age", "age"],
    "auction_type": ["auction_type", "auctiontype", "auction type", "listing type"],
    "auction_end": ["auction_end", "auctionendtime", "auction end", "end time", "ends"],
}
# Investor parameters you can import under their own names (docs/domain-scoring.md lists what each means).
METRIC_SYNONYMS.update(authority_score=["authority_score", "authority score", "semrushas"],
                       keyword_regs=["keyword_regs", "keywordregistrations", "keyword registrations"],
                       developed_tlds=["developed_tlds", "developedtlds", "developed tlds"])
for _k in ("tm_count", "sec_count", "tm_growth", "zone_count", "prefixed_taken", "alt_tld_active", "pbn_share",
           "topic_drift", "spam_content", "churn", "catch_history", "cert_count", "dangling", "ex_gov", "cluster_size",
           "malware_months", "dbl_listed", "disposable_email", "brand_ppc", "tranco_near_rank", "tld_abuse_rate",
           "tm_after_creation", "renewal_price", "reserved", "pattern_change_3y", "portfolio_share",
           "portfolio_avg_renewal", "best_tld", "unsold_drops", "acq_cost", "hours_left", "days_seen", "prev_bids"):
    METRIC_SYNONYMS.setdefault(_k, [_k])
AUCTION_TYPES = {"bid": 1, "auction": 1, "buynow": 2, "buy now": 2, "bin": 2, "closeout": 3, "expiredcloseout": 3,
                 "offer": 4, "makeoffer": 4}


def auction_metrics(vals: dict, now: datetime | None = None) -> dict:
    """Turn auction text fields (type, end time) into the numbers the factors read."""
    out = dict(vals)
    t = out.pop("auction_type", None)
    if isinstance(t, str):
        code = AUCTION_TYPES.get(t.strip().lower().replace("_", ""))
        if code:
            out["auction_type"] = code
    elif t is not None:
        out["auction_type"] = t
    end = out.pop("auction_end", None)
    if isinstance(end, str) and end:
        try:
            e = datetime.fromisoformat(end.replace("Z", "+00:00"))
            e = e if e.tzinfo else e.replace(tzinfo=timezone.utc)
            now = now or datetime.now(timezone.utc)
            out["hours_left"] = round((e - now).total_seconds() / 3600, 1)
            out["end_hour_utc"] = e.astimezone(timezone.utc).hour
            out["end_weekday"] = e.astimezone(timezone.utc).weekday()
        except ValueError:
            pass
    return out
_HEADER = {s: key for key, names in METRIC_SYNONYMS.items() for s in names}


def extract_domains(data: bytes | str, filename: str = "") -> list[str]:
    """Every domain in a drop list: any text, however noisy, CSV in any layout, or a zip of those."""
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
    return find_names(data)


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
    dcol = next((i for i, h in enumerate(head) if h in ("domain", "domain name", "domainname", "name", "url", "domains")), 0)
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
                if key in ("auction_type", "auction_end"):
                    vals[key] = r[i].strip()
                    continue
                n = _number(r[i])
                if n is not None:
                    vals[key] = n
        vals = auction_metrics(vals)
        if vals:
            out[f"{sld}.{tld}"] = vals
    return out


_SALES = threading.Lock()


class tables:
    """The word tables: up to two seconds of work at the first name after a start (see ready.py)."""
    ready = False
    lock = threading.Lock()


def load_tables() -> None:
    """All of them, and what one name of each kind needs besides. Call it in a thread: the rest of the app goes on meanwhile."""
    with tables.lock:
        if not tables.ready:
            for d in ("solarhome.com", "plumber.net", "kuvora.io", "best-pizza.org", "4821.com", "xkqz.com"):
                score_domain(d)
            ready.load()
            tables.ready = True


class ScoreService:
    def __init__(self, db: DB, rdap=None):
        self.db, self.rdap = db, rdap

    def warm(self) -> bool:
        """Can a name be scored in a few milliseconds?"""
        return tables.ready and getattr(self.db, "_sales_stats", None) is not None

    def get_warm(self) -> None:
        load_tables()
        self.sales()
        ready.save()

    # ---- the parameter database ----
    def weights(self) -> tuple[dict[str, float], dict[str, bool]]:
        """What names are scored with: your own weights, and the learned ones where you set none."""
        w, en = self.own_weights()
        m = self.learned()
        return (merge(w, m, default_weight) if m else w), en

    def learned(self) -> dict[str, float]:
        return self.db.setting("learned")["weights"] if self.db.setting("learning")["enabled"] else {}

    def own_weights(self) -> tuple[dict[str, float], dict[str, bool]]:
        rows = self.db.q("SELECT id, weight, enabled FROM score_factors")
        return {r["id"]: r["weight"] for r in rows}, {r["id"]: bool(r["enabled"]) for r in rows}

    def catalog(self) -> dict:
        w, en = self.own_weights()
        m = self.learned()
        items = []
        for f in FACTORS:
            items.append({"id": f.id, "category": f.category, "pillar": f.pillar, "name": f.name,
                          "description": f.description, "kind": f.kind, "points": f.points, "source": f.source,
                          "weight": w.get(f.id, default_weight(f.id)), "default": default_weight(f.id), "enabled": en.get(f.id, True),
                          "learned": m.get(f.id) if f.id not in w else None, "scored": f.kind != "manual"})
        return {"factors": items, "pillars": {k: {"label": v[1], "max": v[0]} for k, v in PILLARS.items()},
                "settings": self.settings()}

    def set_factor(self, fid: str, weight: float | None = None, enabled: bool | None = None) -> None:
        if fid not in {f.id for f in FACTORS}:
            raise KeyError(fid)
        cur = self.db.one("SELECT weight, enabled FROM score_factors WHERE id=?", (fid,)) or {"weight": default_weight(fid), "enabled": 1}
        w = cur["weight"] if weight is None else max(0.0, min(5.0, float(weight)))
        e = cur["enabled"] if enabled is None else int(bool(enabled))
        self.db.x("INSERT INTO score_factors(id, weight, enabled) VALUES (?,?,?) "
                  "ON CONFLICT(id) DO UPDATE SET weight=excluded.weight, enabled=excluded.enabled", (fid, w, e))

    def reset(self) -> None:
        self.db.x("DELETE FROM score_factors")

    def settings(self) -> dict:
        return {**{"gate": False, "min_score": 95, "count_bonus": True}, **(self.db.setting("scoring") or {})}

    def save_settings(self, gate: bool | None = None, min_score: float | None = None, count_bonus: bool | None = None) -> dict:
        s = self.settings()
        if count_bonus is not None:
            s["count_bonus"] = bool(count_bonus)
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
            with _SALES:  # built once, however many ask for it at the same moment
                cached = getattr(self.db, "_sales_stats", None)
                if cached is None:
                    cached = SalesStats.load(self.db)
                    cached.sold = self._own_sold()
                    self.db._sales_stats = cached
        return cached

    def _own_sold(self) -> SoldWords | None:
        from ..salesreport import own_words  # it needs this module first
        own = own_words(self.db)
        return SoldWords(own) if own else None

    def recount(self) -> None:
        """There are other sales reports to learn from: count the words of their names again."""
        with _SALES:
            old = getattr(self.db, "_sales_stats", None)
            if old is not None:
                self.db._sales_stats = SalesStats(old.keywords, old.tlds, self._own_sold())

    def import_sales(self, text: str) -> dict:
        res = SalesStats.import_csv(self.db, text)
        with _SALES:  # a load that began before this must not come back later
            self.db._sales_stats = None
        return res

    def clear_sales(self) -> None:
        SalesStats.clear(self.db)
        with _SALES:  # a load that began before this must not come back later
            self.db._sales_stats = None

    def sales_summary(self) -> dict:
        return SalesStats.summary(self.db)

    # ---- metrics ----
    def import_metrics(self, text: str) -> int:
        data = parse_metrics(text)
        old = self._all_metrics(list(data))
        return self.db.many("INSERT INTO domain_metrics(domain, data, updated_at) VALUES (?,?,?) "
                            "ON CONFLICT(domain) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
                            [(d, json.dumps({**old.get(d, {}), **vals}), now_iso()) for d, vals in data.items()], safe=True)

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
        rows = self.db.among("SELECT domain, lookup FROM domain_scores WHERE lookup IS NOT NULL AND domain IN", domains)
        return {r["domain"]: json.loads(r["lookup"]) for r in rows}

    def _all_metrics(self, domains: list[str]) -> dict[str, dict]:
        return {r["domain"]: json.loads(r["data"]) for r in self.db.among("SELECT domain, data FROM domain_metrics WHERE domain IN", domains)}

    def score(self, domain: str, lookup: dict | None = None, save: bool = True) -> Score:
        w, en = self.weights()
        sld, tld = split_domain(domain)
        d = f"{sld}.{tld}"
        if lookup is None:
            lookup = self._lookups([d]).get(d, {})
        from .. import history
        s = score_domain(d, weights=w, enabled=en, lookup=lookup,
                         metrics={**history.enrich(self.db, [d]).get(d, {}), **self.metrics(d)}, sales=self.sales())
        if save:
            with self.db.quick():
                self.db.x(self._UPSERT, self._row(s, lookup))
        return s

    _UPSERT_SHORT = ("INSERT INTO domain_scores(domain, score, grade, type, words, verdict, breakdown, scored_at) "
                     "VALUES (?,?,?,?,?,?,NULL,?) ON CONFLICT(domain) DO UPDATE SET score=excluded.score, "
                     "grade=excluded.grade, type=excluded.type, words=excluded.words, verdict=excluded.verdict, "
                     "breakdown=NULL, scored_at=excluded.scored_at")
    BIG_LIST = 20_000  # lists this long only keep names scoring SAVE_MIN+ in history
    SAVE_MIN = 50

    def score_bulk(self, domains: list[str], save: bool = True, keep: int | None = 5000,
                   min_score: float = 0, metrics_for=None, whole=None) -> dict:
        """Score a list of any size (tested to 1,000,000) on every CPU core.

        Returns {"total", "grades" (over the whole list), "rows" (best `keep` at or above min_score)}.
        Saved history keeps the short result; the breakdown is rebuilt when a name is opened.
        whole: where every name of the list is written down (whole.py)."""
        from .bulk import score_many
        w, en = self.weights()
        once = {}
        for x in dict.fromkeys(x.strip().lower() for x in domains):
            if valid(x):
                sld, tld = split_domain(x)
                once[f"{sld}.{tld}"] = None
        names = in_order(once)  # they are saved in this order, see DB.many. The result is in order of score anyway
        save_min = self.SAVE_MIN if len(names) >= self.BIG_LIST else -1
        stamp = now_iso()

        from .. import history
        sib = history.siblings(names)
        rates = history.catch_rates(self.db)

        def extra(part):
            mets = self._all_metrics(part)
            for d, m in history.enrich(self.db, part, rates=rates).items():
                mets[d] = {**m, **mets.get(d, {})}
            for d in part:
                if d in sib:
                    mets.setdefault(d, {})["siblings"] = sib[d]
            if metrics_for is not None:  # numbers that came with the list (e.g. an auction file)
                for d, m in metrics_for(part).items():
                    if m:
                        mets[d] = {**m, **mets.get(d, {})}
            return self._lookups(part), mets

        def on_batch(rows):
            if not save:
                return
            self.db.many(self._UPSERT_SHORT, [(*r, stamp) for r in rows if r[1] >= save_min])

        try:
            res = score_many(names, w, en, self.sales(), extra, on_batch, keep, min_score, whole)
            if whole:
                whole.done()
            return res
        finally:
            if whole:
                whole.drop()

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
            out["statuses"] = list(st.statuses or [])
            for key, val in (("created", st.registered), ("expires", st.expires), ("updated", st.last_changed)):
                if val:
                    out[key] = val.isoformat()
            if st.registrant_org:
                out["registrant_org"] = st.registrant_org
        except Exception as e:  # noqa: BLE001 - a failed lookup just means fewer signals
            out["error"] = str(e)[:200]
        out.update(await self._dns(domain, out.get("nameservers") or []))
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
                if known["com"] and tld != "com":
                    try:
                        out["com_nameservers"] = (await self.rdap.lookup(f"{sld}.com")).nameservers or []
                    except Exception:  # noqa: BLE001
                        pass
        return out

    DOH = "https://cloudflare-dns.com/dns-query"

    async def _dns(self, domain: str, nameservers: list[str]) -> dict:
        """Mail and web records over DNS-over-HTTPS: was the name really used? Failures just mean no signal."""
        client = getattr(self.rdap, "_client", None)  # the app's own HTTP client (no client: no DNS signals)
        if client is None:
            return {}
        out: dict = {}
        try:
            for rtype, key in (("MX", "mx"), ("A", "a_record")):
                r = await client.get(self.DOH, params={"name": domain, "type": rtype},
                                     headers={"accept": "application/dns-json"}, timeout=5)
                if r.status_code == 200:
                    out[key] = bool(r.json().get("Answer"))
        except Exception:  # noqa: BLE001
            return {}
        ns = " ".join(nameservers).lower()
        if any(p in ns for p in L.PARKING_NS) or any(p in ns for p in ("expired", "pendingrenewaldeletion", "parking")):
            out["parked_ip"] = True
        return out

    def best(self, columns: str, text: str, limit: int, min_score: float = 0, start: bool = False) -> list[dict]:
        """The best-scored names with this text in them (start=True: at their start), best first.

        A year of lists is two million names. For a common text the best-scored ones hold enough matches; for a rare one
        it is quicker to go through all names, which their index holds side by side, and open only those that match."""
        match, text = ("GLOB", f"{text}*") if start else ("LIKE", f"%{text}%")
        order = "ORDER BY score DESC, domain LIMIT ?"
        last = self.db.one("SELECT score FROM domain_scores ORDER BY score DESC LIMIT 1 OFFSET ?", (limit * 100,))
        if last:
            got = self.db.q(f"SELECT {columns} FROM domain_scores WHERE score >= ? AND +domain {match} ? {order}", (max(min_score, last["score"]), text, limit))
            if len(got) == limit or min_score >= last["score"]:
                return got
        return self.db.q(f"SELECT {columns} FROM domain_scores WHERE rowid IN (SELECT rowid FROM domain_scores WHERE domain {match} ?) "
                         f"AND score >= ? {order}", (text, min_score, limit))

    def history(self, limit: int = 500, min_score: int = 0, q: str = "") -> list[dict]:
        return self.best("domain, score, grade, type, words, verdict, scored_at, lookup IS NOT NULL AS deep", q.lower(), limit, min_score)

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
