"""Daily drop list: download GoDaddy's public expired-auction list each morning and score it.

GoDaddy publishes every expired and closeout auction as one zipped JSON file (about 1.1 million
names, 70 MB zipped). No account or API key is needed. Each day this service downloads it, scores
every name on all CPU cores, keeps the best ones with their auction details, emails them to you
and, if you switch it on, adds them to Auto-register so the app tries to catch any that drop.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import zipfile
from array import array
from datetime import datetime, timezone
from operator import itemgetter

from .aside import in_order, politely
from .db import DB, now_iso
from .notify import Notifier
from .scoring.bulk import get_ready
from .shelf import Shelf
from .whole import WholeLists

log = logging.getLogger("dropcatch.feeds")

GODADDY_URL = "https://inventory.auctions.godaddy.com/all_expiring_auctions.json.zip"
LINK = "https://www.godaddy.com/domain-auctions/{name}-{item}?isc="  # {item}: the number of the listing
DEFAULTS = {"enabled": False, "hour_utc": 6, "min_score": 75, "top": 100, "email": True,
            "auto_watch": False, "watch_registrar": "", "watch_every_min": 60}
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


# GoDaddy's file is one JSON text of over a gigabyte: a heading, then "data": a million records with a comma in between.
# Reading it line by line took a minute. Now it comes in pieces of some 80 records, which Python's own JSON reader takes
# in one step each; and where only a few names matter, just those records are opened.
_PIECE = 1 << 16
_NEXT = re.compile(rb"\}\s*,\s*(?=\{)")  # from the end of one record to the start of the next
_NAME = re.compile(rb'"domainName"\s*:\s*"([^"]*)"')


def _pieces(path: str):
    """The records of the zipped file as text, many at a time, without the commas at either end."""
    with zipfile.ZipFile(path) as z:
        member = next(i for i in z.infolist() if i.filename.lower().endswith(".json"))
        with z.open(member) as raw:
            buf = b""
            while (at := re.search(rb'"data"\s*:\s*\[', buf)) is None:
                if not (part := raw.read(_PIECE)):
                    raise ValueError("the file has no list of names in it")
                buf += part
            buf = buf[at.end():]
            while part := raw.read(_PIECE):
                buf += part
                cut = None
                for cut in _NEXT.finditer(buf, max(0, len(buf) - 5000)):  # the last one
                    pass
                if cut:
                    yield buf[:cut.start() + 1]
                    buf = buf[cut.end():]
            if (end := buf.rfind(b"}", 0, buf.rfind(b"]"))) > 0:
                yield buf[:end + 1]


def _records(text: bytes) -> list[dict]:
    try:
        return json.loads(b"[" + text + b"]")
    except ValueError:  # one damaged record must not cost the other million
        out = []
        for part in _NEXT.sub(b"}\0", text).split(b"\0"):
            try:
                out.append(json.loads(part))
            except ValueError:
                pass
        return out


def _named(recs: list[dict]):
    for r in recs:
        if name := str(r.get("domainName") or "").lower():
            r["domainName"] = name
            yield r


def read_records(path: str, wanted: set[str] | None = None):
    """The records of the zipped JSON file, or only those whose name is in `wanted`, without loading it whole."""
    if wanted is not None:
        yield from (r for r, _ in read_hits(path, lambda d: d in wanted))
        return
    for text in politely(_pieces(path), 4):
        yield from _named(_records(text))


def read_hits(path: str, hit, count: list | None = None):
    """(record, what hit(name) says) for every name it says something about. count[0] grows by the names looked at."""
    for text in politely(_pieces(path), 2):
        n, got = _hits_in(text, hit)
        if count is not None:
            count[0] += n
        yield from got


def _hits_in(text: bytes, hit) -> tuple[int, list[tuple[dict, object]]]:
    """(how many names a piece has, its hits)"""
    said, names = {}, _NAME.findall(text)
    for raw in names:
        name = raw.decode("utf-8", "replace").lower()
        if h := hit(name):
            said[name] = h
    return len(names), [(r, h) for r in _named(_records(text)) if (h := said.get(r["domainName"])) is not None] if said else []


def share_of_hits(path: str, hit, turn: int, turns: int):
    """(place, how many names, hits) of every so-manyth piece of the file: several processes take turns, and none reads it twice."""
    for i, text in enumerate(_pieces(path)):
        if i % turns == turn:
            yield i, *_hits_in(text, hit)


def _num(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace("$", "").replace(",", "") or 0)
    except ValueError:
        return 0.0


class AuctionMetrics:
    """Every name's auction numbers, kept compactly (a million names fit in about 150 MB)."""
    COLS = (*METRIC_FIELDS.values(), "auction_type", "end_ts", "item")

    def __init__(self):
        self.index: dict[str, int] = {}
        self.cols = {k: array("d") for k in self.COLS}
        self._put = [(f, self.cols[k].append) for f, k in METRIC_FIELDS.items()]
        self._ends: dict[str, float] = {"": 0.0}  # many auctions end at the same moment

    def add(self, rec: dict) -> None:
        name = rec.get("domainName")
        if not name or name in self.index:
            return
        self.index[name] = len(self.index)
        get = rec.get
        for f, put in self._put:
            v = get(f, 0)
            put(v if type(v) is int or type(v) is float else _num(v))
        self.cols["auction_type"].append(_TYPE.get(str(get("auctionType", "")).lower().replace(" ", ""), 0))
        end = str(get("auctionEndTime") or "")
        at = self._ends.get(end)
        if at is None:
            try:
                at = datetime.fromisoformat(end.replace("Z", "+00:00")).timestamp()
            except ValueError:
                at = 0.0
            if len(self._ends) < 200_000:
                self._ends[end] = at
        self.cols["end_ts"].append(at)
        link = str(get("link") or "")
        item = link[link.rfind("-") + 1:link.find("?") if "?" in link else None]
        self.cols["item"].append(int(item) if item.isdigit() and len(item) < 16 else 0)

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

    def facts(self, names: list[str]) -> dict[str, list]:
        """What the list says about these names, for whole.py."""
        at = [self.index.get(d, -1) for d in names]

        def col(k, none=False):  # none: the file writes 0 for "not known"
            c = self.cols[k]
            return [None if i < 0 or (none and not c[i]) else int(c[i]) if c[i] == int(c[i]) else c[i] for i in at]
        return {"price": col("auction_price"), "sale": col("auction_type"), "bids": col("bids"), "value": col("appraisal", True), "ends": col("end_ts", True),
                "tlds": [n and max(0, n - 1) for n in col("tld_count", True)], "age": col("listed_age", True), "item": col("item", True)}

    def for_part(self, now: float, memory: dict):
        return lambda part: {d: self.get(d, now, memory) for d in part}


def read_metrics(path: str) -> AuctionMetrics:
    """What the list says about each name, to score them with."""
    get_ready(os.path.getsize(path))
    m = AuctionMetrics()
    for rec in read_records(path):
        m.add(rec)
    return m


def read_names(path: str) -> list[str]:
    return [m.decode("utf-8", "replace").lower() for text in politely(_pieces(path), 4) for m in _NAME.findall(text)]


class FeedService:
    """Runs the daily download at the hour you choose (UTC), or when you press Run now."""

    def __init__(self, db: DB, scores, watcher, notifier: Notifier, url: str = GODADDY_URL):
        self.db, self.scores, self.watcher, self.notifier, self.url = db, scores, watcher, notifier, url
        self.running = False
        self.progress = ""
        self.hold = lambda: False  # set by the app: a race is on or near, so the daily run waits a little

    def config(self) -> dict:
        return {**DEFAULTS, **(self.db.setting("feed_godaddy") or {})}

    def state(self, rows: bool = True) -> dict:
        st = self.db.setting("feed_godaddy_state", rows=rows) or {}
        return {**st, "running": self.running, "progress": self.progress}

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
        last = (self.db.setting("feed_godaddy_state", rows=False) or {}).get("ran_on")
        return now.hour >= cfg["hour_utc"] and last != now.date().isoformat()

    def _bids(self) -> dict[str, tuple[float, str]]:
        """Names that had bids in the last list -> (how many, the day they were first seen with one)."""
        if old := self.db.setting("feed_godaddy_bids"):  # where versions before 0.16 kept them, as one long text
            self.db.many("INSERT OR IGNORE INTO auction_bids(domain, bids, first) VALUES (?,?,?)", [(d, *v) for d, v in old.items()])
            self.db.x("DELETE FROM settings WHERE key='feed_godaddy_bids'")
        return {r["domain"]: (r["bids"], r["first"]) for r in self.db.q("SELECT domain, bids, first FROM auction_bids")}

    def _remember(self, was: dict, now: dict) -> None:
        self.db.many("INSERT INTO auction_bids(domain, bids, first) VALUES (?,?,?) ON CONFLICT(domain) DO UPDATE SET bids=excluded.bids, first=excluded.first",
                     in_order(((d, *v) for d, v in now.items() if was.get(d) != v), itemgetter(0)))
        self.db.many("DELETE FROM auction_bids WHERE domain=?", [(d,) for d in was if d not in now])

    def _score(self, path: str, cfg: dict) -> dict:
        """Score every name with its auction numbers (bids, price, GoDaddy value, traffic, Majestic, age)."""
        self.progress = "Reading the list…"
        met = read_metrics(path)
        memory = self._bids()
        self.progress = f"Scoring {len(met.index):,} names…"
        now = datetime.now(timezone.utc)
        res = self.scores.score_bulk(met.names(), keep=cfg["top"], min_score=cfg["min_score"],
                                     metrics_for=met.for_part(now.timestamp(), memory),
                                     whole=WholeLists.of(self.db).making("godaddy_auctions", met.facts, shop="godaddy", link=LINK + "json_expiring"))
        today = now.date().isoformat()
        bids = met.cols["bids"]
        self._remember(memory, {d: (bids[i], memory.get(d, (0, today))[1]) for d, i in met.index.items() if bids[i] > 0})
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
        try:
            return await self._run()
        finally:
            self.running, self.progress = False, ""

    async def _run(self) -> dict:
        cfg, started = self.config(), now_iso()
        state = {"ran_on": datetime.now(timezone.utc).date().isoformat(), "started": started}
        try:
            self.progress = "Downloading the list…"
            async with Shelf.of(self.db).file(self.url) as path:
                size = path.stat().st_size
                res = await asyncio.to_thread(self._score, str(path), cfg)
            added = 0
            if cfg["auto_watch"] and res["rows"]:
                self.progress = "Adding the best to Auto-register…"
                added = await asyncio.to_thread(self.watcher.add, [r["domain"] for r in res["rows"]], cfg["watch_every_min"],
                                                cfg["watch_registrar"] or "dryrun", "auto")
            state.update(ok=True, finished=now_iso(), size=size, total=res["total"], grades=res["grades"],
                         kept=len(res["rows"]), watched=added, rows=res["rows"], message="")
            if cfg["email"]:
                await self.notifier.send("daily_list", *self._email(res, cfg, added))
            log.info("daily list: scored %s names, kept %s at %s+", res["total"], len(res["rows"]), cfg["min_score"])
        except Exception as e:  # noqa: BLE001 - report it in the UI, retry tomorrow or on Run now
            log.exception("daily list failed")
            old = await asyncio.to_thread(self.db.setting, "feed_godaddy_state")
            state.update(ok=False, finished=now_iso(), message=f"{type(e).__name__}: {e}"[:300],
                         rows=old.get("rows", []), total=old.get("total"), grades=old.get("grades"))
        await asyncio.to_thread(self.db.set_setting, "feed_godaddy_state", state)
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
                if self.due() and not self.hold():
                    await self.run()
            except Exception:  # noqa: BLE001
                log.exception("daily list loop failed")
            await asyncio.sleep(60)
