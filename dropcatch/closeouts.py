"""Expired closeouts: names that went through a registrar's expired auction with no bids and are now sold at a
fixed low price, first come, first served. Two separate lists:

* GoDaddy: the public closeout_listings.json.zip inventory file (about 270,000 names, Buy Now from $5, no account
  needed. Its auctionEndTime is when the price drops next: $50, $40, $30, $11, $5; only a $5 name ends then), with GoDaddy's own value, traffic, age and "same name taken in N other extensions" for every name.
* Dynadot: the get_expired_closeout_domains command of Dynadot's API, using the API key of your Dynadot account
  in Registrar accounts (read through Dynadot's REST API, the key sent in a header). The price drops day by day ($30, $15, $5).

Each list is scored the same way as everything else, the best names are kept with their price, and you buy the
ones you like at the registrar (closeouts are not hand-registrations, so the app never buys them by itself).
"""
from __future__ import annotations

import asyncio
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import history
from .db import DB, now_iso
from . import ready
from .proxy import route
from .feeds import LINK, AuctionMetrics, other_tlds, read_metrics, read_records
from .notify import Notifier
from .pricedrops import CloseoutAlerts
from .shelf import Shelf, load_rows, save_rows
from .tldcount import count_rows
from .whole import WholeLists

log = logging.getLogger("dropcatch.closeouts")

GODADDY_URL = "https://inventory.auctions.godaddy.com/closeout_listings.json.zip"
DYNADOT_API = "https://api.dynadot.com/restful/v2/aftermarket/get_expired_closeout_domains"
# opens Dynadot on that one name; the API gives no address for a single closeout
DYNADOT_PAGE_URL = "https://www.dynadot.com/domain/search?domain="
SOURCES = {"godaddy": "GoDaddy closeouts", "dynadot": "Dynadot expired closeouts"}
DEFAULTS = {"enabled": False, "hour_utc": 15, "min_score": 50, "top": 500, "email": True, "godaddy": True,
            "dynadot": False, "tld_top": 100}
# A closeout has no bids by definition: leave the auction-bid numbers out so they don't drag every name down.
_AUCTION_ONLY = {"bids", "auction_price", "prev_bids", "days_seen", "hours_left", "end_hour_utc", "end_weekday",
                 "auction_type"}
DYNADOT_PAGE = 1000  # the largest page Dynadot serves; the whole list (about 57,000 names) is ~57 pages
DYNADOT_MAX_PAGES = 300
DYNADOT_PASSES = 2  # see fetch_dynadot


def _closeout_metrics(met: AuctionMetrics):
    def part(names):
        return {d: {k: v for k, v in met.get(d, 0, {}).items() if k not in _AUCTION_ONLY} for d in names}
    return part


def _cents(v) -> float | None:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return round(n / 100, 2) if n >= 0 else None


def _known(v) -> float | None:
    """Dynadot writes -1 for "not known"."""
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


def parse_dynadot(data) -> tuple[list[dict], str | None]:
    """(records, error) from Dynadot's REST answer:
    {"code":200,"message":"Success","data":{"closeout_item_list":[{"domain_name":..., "current_price":"1500", ...}]}}.
    Prices and the Estibot appraisal are in cents of the account currency; -1 means unknown. On a refusal the answer is
    {"code":401,"message":"Unauthorized","error":{"description":"..."}}."""
    if not isinstance(data, dict):
        return [], "Dynadot's answer was not JSON"
    code = data.get("code")
    if code is not None and str(code) != "200":
        err = data.get("error") if isinstance(data.get("error"), dict) else {}
        return [], str(err.get("description") or data.get("message") or f"Dynadot answered with code {code}")
    items = (data.get("data") or {}).get("closeout_item_list") or []
    out = []
    for it in items:
        name = str(it.get("domain_name") or "").strip().lower().rstrip(".")
        if not name:
            continue
        end = _known(it.get("end_time_stamp"))
        out.append({
            "domain": name,
            "link": DYNADOT_PAGE_URL + name,
            "price": _cents(it.get("current_price")),
            "renewal": _cents(it.get("renewal_price")),
            "value": _cents(it.get("estibot_appraisal")),
            "age": _known(it.get("age")),
            "links": _known(it.get("inbound_links")),
            "visitors": _known(it.get("monthly_visitors")),
            "revenue": _cents(it.get("expired_revenue")),  # parking revenue a month, in cents like the prices
            "ends": datetime.fromtimestamp(end / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if end else None,
        })
    return out, None


def dynadot_metrics(by: dict[str, dict]):
    """Dynadot's listing numbers in the scoring engine's terms (the GoDaddy file has the same kinds of number)."""
    keys = {"value": "appraisal", "links": "backlinks", "visitors": "pageviews", "age": "listed_age",
            "revenue": "revenue", "price": "closeout_price", "renewal": "closeout_renewal"}

    def part(names):
        return {d: {m: by[d][k] for k, m in keys.items() if by.get(d, {}).get(k) is not None} for d in names}
    return part


def dynadot_facts(by: dict[str, dict]):
    """What Dynadot says about each name, for whole.py."""
    def part(names):
        rows = [by.get(d, {}) for d in names]
        return {"price": [r.get("price") for r in rows], "sale": [3] * len(rows), "value": [r.get("value") for r in rows], "age": [r.get("age") for r in rows],
                "ends": [int(datetime.fromisoformat(r["ends"]).timestamp()) if r.get("ends") else None for r in rows]}
    return part


class CloseoutService:
    def __init__(self, db: DB, scores, pool, notifier: Notifier, rdap, godaddy_url: str = GODADDY_URL):
        self.db, self.scores, self.pool, self.notifier, self.rdap = db, scores, pool, notifier, rdap
        self.godaddy_url = godaddy_url
        self.running: set[str] = set()
        self.progress: dict[str, str] = {}
        self.making: dict[str, dict] = {}  # lists already scored, whose names are still being looked up
        self.hold = lambda: False  # set by the app: a race is on or near, so the daily run waits a little
        self.alerts = CloseoutAlerts(db, notifier)
        self._queue: asyncio.Lock | None = None
        self._saving = threading.Lock()

    def queue(self) -> asyncio.Lock:
        """The finders (geo.py) read the same long lists: one after the other."""
        if self._queue is None:
            self._queue = asyncio.Lock()
        return self._queue

    # ---------------------------------------------------------------- settings
    def config(self) -> dict:
        return {**DEFAULTS, **(self.db.setting("closeouts") or {})}

    def saved(self, rows: bool = True) -> dict:
        st = self.db.setting("closeouts_state", rows=rows) or {}
        for r in st.get("dynadot", {}).get("rows") or []:  # lists saved before the app added links
            r.setdefault("link", DYNADOT_PAGE_URL + r["domain"])
        return st

    def state(self, source: str | None = None, rows: bool = True) -> dict:
        st = self.saved(rows)
        now = lambda s: {**st.get(s, {}), **self.making.get(s, {}), "running": s in self.running,  # noqa: E731
                         "progress": self.progress.get(s, "")}
        return now(source) if source else {s: now(s) for s in SOURCES}

    def save_config(self, body: dict) -> dict:
        cfg = self.config()
        for k, v in body.items():
            if k not in DEFAULTS or v is None:
                continue
            kind = type(DEFAULTS[k])
            if kind is bool:
                cfg[k] = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "on", "yes")
            elif kind is str:
                cfg[k] = str(v).strip()
            else:
                try:
                    cfg[k] = kind(float(v))
                except (TypeError, ValueError) as e:
                    raise ValueError(f"{k}: not a number") from e
        cfg["hour_utc"] = min(23, max(0, cfg["hour_utc"]))
        cfg["min_score"] = min(100, max(0, cfg["min_score"]))
        cfg["top"] = min(5000, max(1, cfg["top"]))
        cfg["tld_top"] = min(1000, max(0, cfg["tld_top"]))
        if cfg["dynadot"]:
            self.dynadot_key()  # ValueError now, not at 3 am
        self.db.set_setting("closeouts", cfg)
        return cfg

    def dynadot_key(self) -> tuple[str, str]:
        acct = self.db.account("dynadot")
        if not acct or not acct.get("enabled", 1):
            raise ValueError("add your Dynadot account (API key) under Registrar accounts first")
        cfg = acct["config"]
        if not cfg.get("api_key"):
            raise ValueError("your Dynadot account has no API key")
        return cfg["api_key"], cfg.get("currency") or "USD"

    def due(self, now: datetime | None = None) -> list[str]:
        cfg = self.config()
        if not cfg["enabled"]:
            return []
        now = now or datetime.now(timezone.utc)
        if now.hour < cfg["hour_utc"]:
            return []
        st = self.db.setting("closeouts_state", rows=False) or {}
        return [s for s in SOURCES if cfg[s] and s not in self.running
                and st.get(s, {}).get("ran_on") != now.date().isoformat()]

    # ---------------------------------------------------------------- sources
    def _score_godaddy(self, path: str, cfg: dict) -> dict:
        met = read_metrics(path)
        self.progress["godaddy"] = f"Scoring {len(met.index):,} names…"
        res = self.scores.score_bulk(met.names(), keep=cfg["top"], min_score=cfg["min_score"],
                                     metrics_for=_closeout_metrics(met),
                                     whole=WholeLists.of(self.db).making("godaddy_closeouts", met.facts, shop="godaddy", link=LINK + "json_closeouts"))
        del met
        waiting = self.alerts.waiting("godaddy")
        details = {r["domainName"]: r for r in read_records(path, {x["domain"] for x in res["rows"]} | waiting)}
        self.alerts.refresh("godaddy", {d: {"price": details[d].get("price"), "ends": details[d].get("auctionEndTime")}
                                        for d in waiting if d in details})
        rows = []
        for r in res["rows"]:
            d = details.get(r["domain"], {})
            rows.append({**r, "price": d.get("price"), "value": d.get("valuation"), "ends": d.get("auctionEndTime"),
                         "age": d.get("domainAge"), "link": d.get("link"), **other_tlds(d.get("exactMatchTlds"))})
        history.record(self.db, "godaddy_closeout",
                       [{"domain": r["domain"], "price": details.get(r["domain"], {}).get("price"),
                         "refs": details.get(r["domain"], {}).get("majesticReferringDomains"),
                         "kwregs": details.get(r["domain"], {}).get("keywordRegistrations")} for r in res["rows"]])
        return {"total": res["total"], "grades": res["grades"], "rows": rows}

    async def _godaddy(self, cfg: dict) -> dict:
        self.progress["godaddy"] = "Downloading the list…"
        async with Shelf.of(self.db).file(self.godaddy_url) as path:
            self.progress["godaddy"] = "Reading the list…"
            return {**await asyncio.to_thread(self._score_godaddy, str(path), cfg), "size": path.stat().st_size}

    async def fetch_dynadot(self, key: str, currency: str, client: httpx.AsyncClient | None = None) -> list[dict]:
        """The whole closeout list, read twice. Dynadot pages by position in a list that changes while it is read:
        on 18 Dec a 13:06 pull skipped 52 names in a row when the list shifted under it. A second pass fills such
        gaps (a skip rarely lands in the same place twice) and picks up names listed in between."""
        own = client is None
        client = client or ready.client(route(self.db, (self.db.account("dynadot") or {}).get("config") or {}), 90, 1)
        out: dict[str, dict] = {}
        try:
            for _ in range(DYNADOT_PASSES):
                prev: list[str] = []
                for page in range(1, DYNADOT_MAX_PAGES + 1):
                    self.progress["dynadot"] = f"Reading the list from Dynadot: {len(out):,} names so far…"
                    if out:
                        await asyncio.sleep(1)  # one request at a time on regular Dynadot accounts
                    r = await client.get(DYNADOT_API, params={"page": page, "page_size": DYNADOT_PAGE, "currency": currency},
                                         headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
                    try:
                        recs, err = await asyncio.to_thread(lambda r=r: parse_dynadot(r.json()))
                    except ValueError:
                        raise RuntimeError(f"Dynadot answered HTTP {r.status_code} without JSON") from None
                    if r.status_code >= 500 and out:
                        break  # Dynadot answers a page past the end with a server error
                    if err:
                        raise RuntimeError(f"Dynadot: {err}")
                    names = [x["domain"] for x in recs]
                    for x in recs:
                        out.setdefault(x["domain"], x)
                    if not recs or names == prev or len(recs) < DYNADOT_PAGE:
                        break  # the end, or a server that ignores the page number
                    prev = names
        finally:
            if own:
                await client.aclose()
        return list(out.values())

    async def dynadot_list(self, keep: float = 0) -> tuple[list[dict], str]:
        """(Dynadot's whole closeout list, the currency of its prices). keep: a list read this many seconds ago will do."""
        key, currency = self.dynadot_key()

        async def make(path: Path) -> None:
            recs = await self.fetch_dynadot(key, currency)
            await asyncio.to_thread(save_rows, path, recs)

        try:
            async with Shelf.of(self.db).file(DYNADOT_API, key=f"dynadot closeouts {currency}", keep=keep, make=make) as path:
                return await asyncio.to_thread(load_rows, path), currency
        finally:
            self.progress.pop("dynadot", None)

    async def _dynadot(self, cfg: dict) -> dict:
        recs, currency = await self.dynadot_list()

        def score():
            by = {x["domain"]: x for x in recs}
            if recs:
                self.alerts.refresh("dynadot", by)
            res = self.scores.score_bulk(list(by), True, cfg["top"], cfg["min_score"], dynadot_metrics(by),
                                         WholeLists.of(self.db).making("dynadot_closeouts", dynadot_facts(by), shop="dynadot", currency=currency,
                                                                       link=DYNADOT_PAGE_URL + "{name}"))
            return {**res, "rows": [{**r, **{k: v for k, v in by.get(r["domain"], {}).items() if k != "domain"}, "currency": currency}
                                    for r in res["rows"]]}

        self.progress["dynadot"] = f"Scoring {len(recs):,} names…"
        res = await asyncio.to_thread(score)
        rows = res["rows"]
        # scored, so you can look at them now; the other extensions are counted meanwhile
        self.making["dynadot"] = {**res, "kept": len(rows), "min_score": cfg["min_score"], "message": ""}
        self.progress["dynadot"] = "Counting the other extensions of the best names…"
        await count_rows(self.rdap, rows, cfg["tld_top"])
        for r in rows:
            if r.get("tlds") is not None:
                r["tld_source"] = "registry lookups"
        await asyncio.to_thread(history.record, self.db, "dynadot", [{"domain": r["domain"], "price": r.get("price"), "refs": r.get("links")}
                                                                     for r in rows])
        return res

    # ---------------------------------------------------------------- run
    async def run(self, source: str) -> dict:
        if source not in SOURCES:
            raise KeyError(source)
        if source in self.running:
            return {"ok": False, "message": "already running"}
        self.running.add(source)
        try:
            return await self._run(source)
        finally:
            self.running.discard(source)
            self.making.pop(source, None)
            self.progress.pop(source, None)

    async def _run(self, source: str) -> dict:
        cfg = self.config()
        state = {"ran_on": datetime.now(timezone.utc).date().isoformat(), "started": now_iso()}
        try:
            res = await (self._godaddy(cfg) if source == "godaddy" else self._dynadot(cfg))
            state.update(ok=True, finished=now_iso(), total=res["total"], grades=res["grades"], kept=len(res["rows"]),
                         rows=res["rows"], min_score=cfg["min_score"], message="")
            if cfg["email"] and res["rows"]:
                await self.notifier.send("daily_list", *self._email(source, res, cfg))
        except Exception as e:  # noqa: BLE001 - shown in the UI; the old list stays
            log.exception("%s failed", SOURCES[source])
            state.update(ok=False, finished=now_iso(), message=f"{e}"[:300] or type(e).__name__)
        await asyncio.to_thread(self._save, source, state)
        return {"ok": state["ok"], "message": state.get("message", "")}

    def _save(self, source: str, state: dict) -> None:
        with self._saving:  # both lists sit under one key and may finish at the same moment
            all_st = self.db.setting("closeouts_state") or {}
            if not state["ok"]:
                old = all_st.get(source, {})
                state.update(rows=old.get("rows", []), total=old.get("total"), grades=old.get("grades"))
            all_st[source] = state
            self.db.set_setting("closeouts_state", all_st)

    @staticmethod
    def _email(source: str, res: dict, cfg: dict) -> tuple[str, str]:
        rows = res["rows"]
        lines = [f"{len(rows)} of {res['total']:,} {SOURCES[source]} scored {cfg['min_score']}+.", ""]
        for r in rows[:150]:
            t = "" if r.get("tlds") is None else f"{r['tlds']} TLDs"
            ends = str(r.get("ends") or "")[:16].replace("T", " ")
            lines.append(f"{r['score']:>3} {r['grade']:<2}  {r['domain']:<34} {str(r.get('price') or ''):>7}  {t:<8}"
                         + (f"  {'next price' if source == 'godaddy' and str(r.get('price')) != '$5' else 'ends'} {ends} UTC" if ends else ""))
        if len(rows) > 150:
            lines.append(f"... and {len(rows) - 150} more in the app.")
        lines += ["", "Closeouts are first come, first served at a fixed price: buy the ones you want at the registrar."]
        return f"{SOURCES[source]}: {len(rows)} names at {cfg['min_score']}+", "\n".join(lines)

    async def loop(self) -> None:
        while True:
            try:
                for s in self.due():
                    if not self.hold():
                        await self.run(s)
            except Exception:  # noqa: BLE001
                log.exception("closeouts loop failed")
            await asyncio.sleep(60)
