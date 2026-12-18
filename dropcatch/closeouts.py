"""Expired closeouts: names that went through a registrar's expired auction with no bids and are now sold at a
fixed low price, first come, first served. Two separate lists:

* GoDaddy: the public closeout_listings.json.zip inventory file (about 270,000 names, Buy Now from $5, no account
  needed), with GoDaddy's own value, traffic, age and "same name taken in N other extensions" for every name.
* Dynadot: the get_expired_closeout_domains command of Dynadot's API, using the API key of your Dynadot account
  in Registrar accounts. Dynadot's price drops day by day ($30, $15, $5).

Each list is scored the same way as everything else, the best names are kept with their price, and you buy the
ones you like at the registrar (closeouts are not hand-registrations, so the app never buys them by itself).
"""
from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from datetime import datetime, timezone

import httpx

from .db import DB, now_iso
from .feeds import AuctionMetrics, other_tlds, read_metrics, read_records
from .notify import Notifier
from .tldcount import count_rows

log = logging.getLogger("dropcatch.closeouts")

GODADDY_URL = "https://inventory.auctions.godaddy.com/closeout_listings.json.zip"
DYNADOT_API = "https://api.dynadot.com/api3.json"
SOURCES = {"godaddy": "GoDaddy closeouts", "dynadot": "Dynadot expired closeouts"}
DEFAULTS = {"enabled": False, "hour_utc": 15, "min_score": 50, "top": 500, "email": True, "godaddy": True,
            "dynadot": False, "tld_top": 100}
# A closeout has no bids by definition: leave the auction-bid numbers out so they don't drag every name down.
_AUCTION_ONLY = {"bids", "auction_price", "prev_bids", "days_seen", "hours_left", "end_hour_utc", "end_weekday",
                 "auction_type"}
_DOMAIN_KEYS = ("domain", "domain_name", "domainname", "name", "utf_name", "ascii_name")
DYNADOT_PAGE = 100
DYNADOT_MAX_PAGES = 500


def _closeout_metrics(met: AuctionMetrics):
    def part(names):
        return {d: {k: v for k, v in met.get(d, 0, {}).items() if k not in _AUCTION_ONLY} for d in names}
    return part


def _find_list(obj, depth: int = 0) -> list[dict] | None:
    """The first list of records that look like domains, wherever Dynadot puts it in the answer."""
    if depth > 6:
        return None
    if isinstance(obj, list):
        if obj and all(isinstance(x, dict) for x in obj) and any(
                k.lower() in _DOMAIN_KEYS for x in obj[:3] for k in x):
            return obj
        for x in obj:
            got = _find_list(x, depth + 1)
            if got is not None:
                return got
    elif isinstance(obj, dict):
        for v in obj.values():
            got = _find_list(v, depth + 1)
            if got is not None:
                return got
    return None


def _field(rec: dict, *needles: str):
    for k, v in rec.items():
        if any(n in k.lower() for n in needles):
            return v
    return None


def parse_dynadot(data: dict) -> tuple[list[dict], str | None]:
    """(records, error). Records are {domain, price, ends}; error is Dynadot's message when it refused."""
    if not isinstance(data, dict):
        return [], "Dynadot's answer was not JSON"
    resp = next((v for k, v in data.items() if k.endswith("Response") and isinstance(v, dict)), data)
    code, status = resp.get("ResponseCode"), str(resp.get("Status", "")).lower()
    if (code is not None and str(code) != "0") or status in ("error", "failed", "failure"):
        return [], str(resp.get("Error") or f"Dynadot answered with code {code}")
    found = _find_list(data)
    if found is None:
        return [], None
    out = []
    for rec in found:
        name = next((rec[k] for k in rec if k.lower() in _DOMAIN_KEYS and rec[k]), None)
        if not name:
            continue
        out.append({"domain": str(name).strip().lower().rstrip("."), "price": _field(rec, "price"),
                    "ends": _field(rec, "end", "expir", "time", "date")})
    return out, None


class CloseoutService:
    def __init__(self, db: DB, scores, pool, notifier: Notifier, rdap, godaddy_url: str = GODADDY_URL):
        self.db, self.scores, self.pool, self.notifier, self.rdap = db, scores, pool, notifier, rdap
        self.godaddy_url = godaddy_url
        self.running: set[str] = set()

    # ---------------------------------------------------------------- settings
    def config(self) -> dict:
        return {**DEFAULTS, **(self.db.setting("closeouts") or {})}

    def state(self, source: str | None = None) -> dict:
        st = self.db.setting("closeouts_state") or {}
        if source:
            return {**st.get(source, {}), "running": source in self.running}
        return {s: {**st.get(s, {}), "running": s in self.running} for s in SOURCES}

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
        st = self.db.setting("closeouts_state") or {}
        return [s for s in SOURCES if cfg[s] and s not in self.running
                and st.get(s, {}).get("ran_on") != now.date().isoformat()]

    # ---------------------------------------------------------------- sources
    async def _download(self, url: str, dest: str) -> int:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60, read=120), follow_redirects=True) as c:
            async with c.stream("GET", url, headers={"User-Agent": "DropCatch"}) as r:
                r.raise_for_status()
                n = 0
                with open(dest, "wb") as f:
                    async for chunk in r.aiter_bytes(1 << 20):
                        f.write(chunk)
                        n += len(chunk)
        return n

    def _score_godaddy(self, path: str, cfg: dict) -> dict:
        met = read_metrics(path)
        res = self.scores.score_bulk(met.names(), keep=cfg["top"], min_score=cfg["min_score"],
                                     metrics_for=_closeout_metrics(met))
        del met
        details = {r["domainName"]: r for r in read_records(path, {x["domain"] for x in res["rows"]})}
        rows = []
        for r in res["rows"]:
            d = details.get(r["domain"], {})
            rows.append({**r, "price": d.get("price"), "value": d.get("valuation"), "ends": d.get("auctionEndTime"),
                         "age": d.get("domainAge"), "link": d.get("link"), **other_tlds(d.get("exactMatchTlds"))})
        return {"total": res["total"], "grades": res["grades"], "rows": rows}

    async def _godaddy(self, cfg: dict) -> dict:
        fd, path = tempfile.mkstemp(prefix="dropcatch-closeouts-", suffix=".zip")
        os.close(fd)
        try:
            size = await self._download(self.godaddy_url, path)
            res = await asyncio.to_thread(self._score_godaddy, path, cfg)
            return {**res, "size": size}
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    async def fetch_dynadot(self, key: str, currency: str, client: httpx.AsyncClient | None = None) -> list[dict]:
        own = client is None
        client = client or httpx.AsyncClient(timeout=60)
        out: dict[str, dict] = {}
        try:
            for page in range(DYNADOT_MAX_PAGES):
                r = await client.get(DYNADOT_API, params={"key": key, "command": "get_expired_closeout_domains",
                                                         "currency": currency, "page_index": page,
                                                         "count_per_page": DYNADOT_PAGE})
                try:
                    data = r.json()
                except ValueError:
                    raise RuntimeError(f"Dynadot answered HTTP {r.status_code} without JSON") from None
                recs, err = parse_dynadot(data)
                if err:
                    raise RuntimeError(f"Dynadot: {err}")
                if not recs:
                    if page == 0:
                        keys = ", ".join(list(data)[:5]) if isinstance(data, dict) else type(data).__name__
                        log.warning("Dynadot closeouts: no names found in the answer (top-level keys: %s)", keys)
                    break
                new = [x for x in recs if x["domain"] not in out]
                for x in new:
                    out[x["domain"]] = x
                if not new or len(recs) < DYNADOT_PAGE:
                    break
                await asyncio.sleep(1)  # one request at a time on regular Dynadot accounts
        finally:
            if own:
                await client.aclose()
        return list(out.values())

    async def _dynadot(self, cfg: dict) -> dict:
        key, currency = self.dynadot_key()
        recs = await self.fetch_dynadot(key, currency)
        by = {x["domain"]: x for x in recs}
        res = await asyncio.to_thread(self.scores.score_bulk, list(by), True, cfg["top"], cfg["min_score"])
        rows = [{**r, "price": by.get(r["domain"], {}).get("price"), "ends": by.get(r["domain"], {}).get("ends"),
                 "currency": currency} for r in res["rows"]]
        await count_rows(self.rdap, rows, cfg["tld_top"])
        for r in rows:
            if r.get("tlds") is not None:
                r["tld_source"] = "registry lookups"
        return {**res, "rows": rows}

    # ---------------------------------------------------------------- run
    async def run(self, source: str) -> dict:
        if source not in SOURCES:
            raise KeyError(source)
        if source in self.running:
            return {"ok": False, "message": "already running"}
        self.running.add(source)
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
            old = (self.db.setting("closeouts_state") or {}).get(source, {})
            state.update(ok=False, finished=now_iso(), message=f"{e}"[:300] or type(e).__name__,
                         rows=old.get("rows", []), total=old.get("total"), grades=old.get("grades"))
        finally:
            self.running.discard(source)
        all_st = self.db.setting("closeouts_state") or {}
        all_st[source] = state
        self.db.set_setting("closeouts_state", all_st)
        return {"ok": state["ok"], "message": state.get("message", "")}

    @staticmethod
    def _email(source: str, res: dict, cfg: dict) -> tuple[str, str]:
        rows = res["rows"]
        lines = [f"{len(rows)} of {res['total']:,} {SOURCES[source]} scored {cfg['min_score']}+.", ""]
        for r in rows[:150]:
            t = "" if r.get("tlds") is None else f"{r['tlds']} TLDs"
            lines.append(f"{r['score']:>3} {r['grade']:<2}  {r['domain']:<34} {str(r.get('price') or ''):>7}  {t}")
        if len(rows) > 150:
            lines.append(f"... and {len(rows) - 150} more in the app.")
        lines += ["", "Closeouts are first come, first served at a fixed price: buy the ones you want at the registrar."]
        return f"{SOURCES[source]}: {len(rows)} names at {cfg['min_score']}+", "\n".join(lines)

    async def loop(self) -> None:
        while True:
            try:
                for s in self.due():
                    await self.run(s)
            except Exception:  # noqa: BLE001
                log.exception("closeouts loop failed")
            await asyncio.sleep(60)
