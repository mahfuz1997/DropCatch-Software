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
from datetime import datetime, timedelta, timezone

import httpx

from .db import DB, now_iso
from .notify import Notifier

log = logging.getLogger("dropcatch.feeds")

GODADDY_URL = "https://inventory.auctions.godaddy.com/all_expiring_auctions.json.zip"
DEFAULTS = {"enabled": False, "hour_utc": 6, "min_score": 75, "top": 100, "email": True,
            "auto_watch": False, "watch_registrar": "", "watch_every_min": 60}
_FIELD = re.compile(r'^\s*"(\w+)"\s*:\s*(.*?),?\s*$')
KEEP = ("domainName", "link", "auctionType", "auctionEndTime", "price", "numberOfBids", "valuation", "domainAge")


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
            for line in (b.decode("utf-8", "replace") for b in raw):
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
        async with httpx.AsyncClient(timeout=httpx.Timeout(60, read=120), follow_redirects=True) as c:
            async with c.stream("GET", self.url, headers={"User-Agent": "DropCatch"}) as r:
                r.raise_for_status()
                n = 0
                with open(dest, "wb") as f:
                    async for chunk in r.aiter_bytes(1 << 20):
                        f.write(chunk)
                        n += len(chunk)
        return n

    def _score(self, path: str, cfg: dict) -> dict:
        names = read_names(path)
        res = self.scores.score_bulk(names, keep=cfg["top"], min_score=cfg["min_score"])
        details = {r["domainName"]: r for r in read_records(path, {x["domain"] for x in res["rows"]})}
        rows = []
        for r in res["rows"]:
            d = details.get(r["domain"], {})
            rows.append({**r, "auction": d.get("auctionType"), "price": d.get("price"), "bids": d.get("numberOfBids"),
                         "value": d.get("valuation"), "ends": d.get("auctionEndTime"), "age": d.get("domainAge"),
                         "link": d.get("link")})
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
