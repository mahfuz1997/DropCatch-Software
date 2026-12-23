"""Daily drop list: download GoDaddy's public expired-auction list each morning and score it.

GoDaddy publishes every expired and closeout auction as one zipped JSON file (about 1.1 million
names, 70 MB zipped). No account or API key is needed. Each day this service downloads it, scores
every name on all CPU cores, keeps the best ones with their auction details, emails them to you
and, if you switch it on, adds them to Auto-register so the app tries to catch any that drop.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import tempfile
import zipfile
from array import array
from datetime import datetime, timedelta, timezone

import httpx

from .aside import politely
from .db import DB, now_iso
from .notify import Notifier

log = logging.getLogger("dropcatch.feeds")


# Waits (seconds) before each retry of a refused or broken download. Big list files are sometimes
# refused for a moment (403/429/5xx) while the host refreshes them; one refusal shouldn't cost a day.
RETRY_WAITS = (5, 20, 60)
_RETRY_STATUS = {403, 408, 425, 429, 500, 502, 503, 504}


async def download(url: str, dest: str, waits=None) -> int:
    """Stream `url` into `dest`, retrying temporary refusals and dropped connections."""
    waits = RETRY_WAITS if waits is None else waits
    for attempt in range(len(waits) + 1):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60, read=120), follow_redirects=True) as c:
                async with c.stream("GET", url, headers={"User-Agent": "DropCatch"}) as r:
                    r.raise_for_status()
                    n = 0
                    with open(dest, "wb") as f:
                        async for chunk in r.aiter_bytes(1 << 20):
                            f.write(chunk)
                            n += len(chunk)
            return n
        except (httpx.HTTPStatusError, httpx.TransportError) as e:
            temporary = (not isinstance(e, httpx.HTTPStatusError)
                         or e.response.status_code in _RETRY_STATUS)
            if not temporary or attempt >= len(waits):
                raise
            log.warning("download %s failed (%s); retrying in %ss", url, e, waits[attempt])
            await asyncio.sleep(waits[attempt])
    raise AssertionError("unreachable")

GODADDY_URL = "https://inventory.auctions.godaddy.com/all_expiring_auctions.json.zip"
DEFAULTS = {"enabled": False, "hour_utc": 6, "min_score": 75, "top": 100, "email": True,
            "auto_watch": False, "watch_registrar": "", "watch_every_min": 60}
_FIELD = re.compile(r'^\s*"(\w+)"\s*:\s*(.*?),?\s*$')
KEEP = ("domainName", "link", "auctionType", "auctionEndTime", "price", "numberOfBids", "valuation", "domainAge",
        "pageviews", "majesticTf", "majesticBacklinks", "majesticReferringDomains", "exactMatchTlds",
        "semrushSearchVolume", "semrushCpc", "semrushAs", "keywordRegistrations", "developedTlds")
# GoDaddy field -> the metric the scoring factors read
METRIC_FIELDS = {"numberOfBids": "bids", "price": "auction_price", "valuation": "appraisal", "pageviews": "pageviews",
                 "majesticTf": "trust_flow", "majesticBacklinks": "backlinks",
                 "majesticReferringDomains": "ref_domains", "exactMatchTlds": "tld_count", "domainAge": "listed_age",
                 "semrushSearchVolume": "search_volume", "semrushCpc": "cpc", "semrushAs": "authority_score",
                 "keywordRegistrations": "keyword_regs", "developedTlds": "developed_tlds"}
# Not used: Semrush's referring-domain and backlink counts. In the 17 Dec 2026 file nearly every name had hundreds
# of "referring domains" from domain-listing spam sites, so they say nothing about the name.
_TYPE = {"bid": 1, "buynow": 2, "closeout": 3, "offer": 4}


def other_tlds(n) -> dict:
    """GoDaddy's exactMatchTlds (from Estibot) counts every extension where the exact name is registered, this
    one included (184,000 of 273,000 closeouts show 1). The app shows other extensions, as its own lookups do."""
    if n is None or n == "":
        return {}
    n = int(_num(n))
    return {"tlds": max(0, n - 1), "tlds_all": n, "tld_source": "estibot"}


def _value(raw: str):
    raw = raw.strip()
    if raw.startswith('"'):
        return raw[1:-1] if raw.endswith('"') else raw[1:]
    try:
        return int(raw)
    except ValueError:
        try:
            return float(raw)
        except ValueError:
            return raw


def read_records(path: str, wanted: set[str] | None = None):
    """Stream the records of the zipped JSON file without loading it whole.

    Yields dicts with the KEEP fields; with `wanted`, only records whose name is in it."""
    with zipfile.ZipFile(path) as z:
        member = next(i for i in z.infolist() if i.filename.lower().endswith(".json"))
        with z.open(member) as raw:
            rec: dict = {}
            for line in (b.decode("utf-8", "replace") for b in politely(raw, 500)):
                s = line.strip()
                if s.startswith("}"):
                    name = str(rec.get("domainName", "")).lower()
                    if name and (wanted is None or name in wanted):
                        rec["domainName"] = name
                        yield rec
                    rec = {}
                    continue
                m = _FIELD.match(line)
                if m and m.group(1) in KEEP:
                    if m.group(1) == "domainName" and wanted is not None and m.group(2).strip('"').lower() not in wanted:
                        rec["domainName"] = ""  # skip the rest of this record cheaply
                        continue
                    rec[m.group(1)] = _value(m.group(2))


def _num(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace("$", "").replace(",", "") or 0)
    except ValueError:
        return 0.0


class AuctionMetrics:
    """Every name's auction numbers, kept compactly (a million names fit in about 150 MB)."""
    COLS = (*METRIC_FIELDS.values(), "auction_type", "end_ts")

    def __init__(self):
        self.index: dict[str, int] = {}
        self.cols = {k: array("d") for k in self.COLS}

    def add(self, rec: dict) -> None:
        name = rec.get("domainName")
        if not name or name in self.index:
            return
        self.index[name] = len(self.index)
        for f, k in METRIC_FIELDS.items():
            self.cols[k].append(_num(rec.get(f, 0)))
        self.cols["auction_type"].append(_TYPE.get(str(rec.get("auctionType", "")).lower().replace(" ", ""), 0))
        end = 0.0
        try:
            end = datetime.fromisoformat(str(rec.get("auctionEndTime", "")).replace("Z", "+00:00")).timestamp()
        except ValueError:
            pass
        self.cols["end_ts"].append(end)

    def names(self) -> list[str]:
        return list(self.index)

    def get(self, name: str, now: float, memory: dict) -> dict:
        i = self.index.get(name)
        if i is None:
            return {}
        out = {k: self.cols[k][i] for k in METRIC_FIELDS.values()}
        t = self.cols["auction_type"][i]
        if t:
            out["auction_type"] = t
        end = self.cols["end_ts"][i]
        if end:
            e = datetime.fromtimestamp(end, timezone.utc)
            out.update(hours_left=round((end - now) / 3600, 1), end_hour_utc=e.hour, end_weekday=e.weekday())
        if name in memory:
            prev, first = memory[name]
            out["prev_bids"] = prev
            out["days_seen"] = max(1, (datetime.fromtimestamp(now, timezone.utc).date()
                                       - datetime.fromisoformat(first).date()).days + 1)
        return out

    def for_part(self, now: float, memory: dict):
        return lambda part: {d: self.get(d, now, memory) for d in part}


def read_metrics(path: str) -> AuctionMetrics:
    m = AuctionMetrics()
    for rec in read_records(path):
        m.add(rec)
    return m


def read_names(path: str) -> list[str]:
    out = []
    with zipfile.ZipFile(path) as z:
        member = next(i for i in z.infolist() if i.filename.lower().endswith(".json"))
        with z.open(member) as raw:
            for b in raw:
                if b'"domainName"' in b:
                    m = _FIELD.match(b.decode("utf-8", "replace"))
                    if m:
                        out.append(str(_value(m.group(2))).lower())
    return out


class FeedService:
    """Runs the daily download at the hour you choose (UTC), or when you press Run now."""

    def __init__(self, db: DB, scores, watcher, notifier: Notifier, url: str = GODADDY_URL):
        self.db, self.scores, self.watcher, self.notifier, self.url = db, scores, watcher, notifier, url
        self.running = False

    def config(self) -> dict:
        return {**DEFAULTS, **(self.db.setting("feed_godaddy") or {})}

    def state(self) -> dict:
        st = self.db.setting("feed_godaddy_state") or {}
        return {**st, "running": self.running}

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
        cfg["watch_every_min"] = max(1, cfg["watch_every_min"])
        if cfg["auto_watch"]:
            self.watcher.pool.get(cfg["watch_registrar"] or "dryrun")  # KeyError if no such account
        self.db.set_setting("feed_godaddy", cfg)
        return cfg

    def due(self, now: datetime | None = None) -> bool:
        cfg = self.config()
        if not cfg["enabled"] or self.running:
            return False
        now = now or datetime.now(timezone.utc)
        last = (self.db.setting("feed_godaddy_state") or {}).get("ran_on")
        return now.hour >= cfg["hour_utc"] and last != now.date().isoformat()

    async def _download(self, dest: str) -> int:
        return await download(self.url, dest)

    def _score(self, path: str, cfg: dict) -> dict:
        """Score every name with its auction numbers (bids, price, GoDaddy value, traffic, Majestic, age)."""
        met = read_metrics(path)
        memory = self.db.setting("feed_godaddy_bids") or {}
        now = datetime.now(timezone.utc)
        res = self.scores.score_bulk(met.names(), keep=cfg["top"], min_score=cfg["min_score"],
                                     metrics_for=met.for_part(now.timestamp(), memory))
        today = now.date().isoformat()
        bids = met.cols["bids"]
        self.db.set_setting("feed_godaddy_bids", {d: [bids[i], memory.get(d, [0, today])[1]]
                                                  for d, i in met.index.items() if bids[i] > 0})
        del met
        details = {r["domainName"]: r for r in read_records(path, {x["domain"] for x in res["rows"]})}
        rows = []
        for r in res["rows"]:
            d = details.get(r["domain"], {})
            rows.append({**r, "auction": d.get("auctionType"), "price": d.get("price"), "bids": d.get("numberOfBids"),
                         "value": d.get("valuation"), "ends": d.get("auctionEndTime"), "age": d.get("domainAge"),
                         "link": d.get("link"), **other_tlds(d.get("exactMatchTlds"))})
        from . import history
        history.record(self.db, "godaddy_auction",
                       [{"domain": r["domain"], "price": details.get(r["domain"], {}).get("price"),
                         "bids": details.get(r["domain"], {}).get("numberOfBids"),
                         "refs": details.get(r["domain"], {}).get("majesticReferringDomains"),
                         "kwregs": details.get(r["domain"], {}).get("keywordRegistrations")} for r in res["rows"]])
        return {"total": res["total"], "grades": res["grades"], "rows": rows}

    async def run(self) -> dict:
        if self.running:
            return {"ok": False, "message": "already running"}
        self.running = True
        cfg, started = self.config(), now_iso()
        state = {"ran_on": datetime.now(timezone.utc).date().isoformat(), "started": started}
        fd, path = tempfile.mkstemp(prefix="dropcatch-godaddy-", suffix=".zip")
        os.close(fd)
        try:
            size = await self._download(path)
            res = await asyncio.to_thread(self._score, path, cfg)
            added = 0
            if cfg["auto_watch"] and res["rows"]:
                added = self.watcher.add([r["domain"] for r in res["rows"]], cfg["watch_every_min"],
                                         cfg["watch_registrar"] or "dryrun", mode="auto")
            state.update(ok=True, finished=now_iso(), size=size, total=res["total"], grades=res["grades"],
                         kept=len(res["rows"]), watched=added, rows=res["rows"], message="")
            if cfg["email"]:
                await self.notifier.send("daily_list", *self._email(res, cfg, added))
            log.info("daily list: scored %s names, kept %s at %s+", res["total"], len(res["rows"]), cfg["min_score"])
        except Exception as e:  # noqa: BLE001 - report it in the UI, retry tomorrow or on Run now
            log.exception("daily list failed")
            old = self.db.setting("feed_godaddy_state") or {}
            state.update(ok=False, finished=now_iso(), message=f"{type(e).__name__}: {e}"[:300],
                         rows=old.get("rows", []), total=old.get("total"), grades=old.get("grades"))
        finally:
            self.running = False
            try:
                os.remove(path)
            except OSError:
                pass
        self.db.set_setting("feed_godaddy_state", state)
        return {"ok": state["ok"], "message": state.get("message", "")}

    @staticmethod
    def _email(res: dict, cfg: dict, added: int) -> tuple[str, str]:
        rows = res["rows"]
        lines = [f"{len(rows)} of {res['total']:,} expiring names scored {cfg['min_score']}+ today.", ""]
        for r in rows[:200]:
            lines.append(f"{r['score']:>3} {r['grade']:<2}  {r['domain']:<34} {r.get('auction') or '':<6} "
                         f"{r.get('price') or '':>7}  {r.get('bids') or 0} bids  ends {str(r.get('ends') or '')[:16]}")
        if len(rows) > 200:
            lines.append(f"... and {len(rows) - 200} more in the app.")
        if added:
            lines += ["", f"{added} of them were added to Auto-register."]
        lines += ["", "These are GoDaddy expired auctions: you can bid on them now, or let Auto-register try to "
                      "catch any that go unsold and drop."]
        return f"Daily list: {len(rows)} names at {cfg['min_score']}+", "\n".join(lines)

    async def loop(self) -> None:
        while True:
            try:
                if self.due():
                    await self.run()
            except Exception:  # noqa: BLE001
                log.exception("daily list loop failed")
            await asyncio.sleep(60)
