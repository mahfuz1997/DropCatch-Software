"""Live Twins: names you can have whose twins, the same word with other extensions, are live websites.

You tick the extensions and say whether a name needs a website in all of them or in any one. The names come from every
list the app has: the best names with all that is known about them, then the whole lists, best scores first. Name servers
are asked first, which is quick and leaves few names; only then is each site's front page opened once, as in buyers.py.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta
from typing import Callable

import httpx

from . import buyers, known
from .avoid import Avoid
from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .dnscount import TOP_TLDS, _ask, asker
from .finder import DEFAULTS as ANY_NAME, KINDS, Finder, clean_rules
from .whole import WholeLists

log = logging.getLogger("dropcatch.livetwins")
KEY = "livetwins_state"
DEFAULTS = {"own": ["com"], "live": ["org", "net", "io", "ai", "app"], "every": True, "min_score": 50, "most": 10_000, "kinds": []}
EXTS = tuple(t for t in TOP_TLDS if t != "top")  # the ones to tick: .top was not wanted here
LIVE = ("site", "moved")     # a site that leads to its owner's other address counts too, as under "Who might buy it"
MOST, TICKS = 100_000, 12    # names in one search, extensions ticked
SHOW = 2000                  # names found: more than anyone reads
AT_ONCE, VISITS = 48, 12     # names, and front pages
KEEP, SHORT = 14, 1          # days a site's answer is good for, and that of one that didn't answer
FREE = 6 * 3600              # seconds "nobody has it" stays good
SITES = {"closeout": ("godaddy_closeouts", "dynadot_closeouts"), "auction": ("godaddy_auctions",)}
LABEL = {"drops": "Daily drops", "godaddy_auctions": "GoDaddy auctions", "godaddy_closeouts": "Expired closeouts", "dynadot_closeouts": "Expired closeouts"}
AGENT = {"User-Agent": "Mozilla/5.0 (compatible; DropCatch)"}


def clean_config(v: dict) -> dict:
    v = v if isinstance(v, dict) else {}
    out = {**DEFAULTS, **{k: v[k] for k in DEFAULTS if v.get(k) is not None}}
    listed = lambda x: list(dict.fromkeys(str(t).lower().strip(" .") for t in x)) if isinstance(x, list) else []  # noqa: E731
    out["own"], out["live"] = ([t for t in listed(out[k]) if t in EXTS] for k in ("own", "live"))
    if not out["live"]:
        raise ValueError("tick at least one extension that needs a live website")
    if len(out["live"]) > TICKS:
        raise ValueError(f"tick at most {TICKS} extensions")
    if len(out["own"]) == 1 and out["live"] == out["own"]:
        raise ValueError(f"tick another extension than .{out['own'][0]}: a name's own extension is left out")
    out["kinds"] = [k for k in KINDS if k in listed(out["kinds"])]
    out["every"] = bool(out["every"])
    try:
        out["min_score"], out["most"] = min(100, max(0, int(float(out["min_score"])))), min(MOST, max(1, int(float(out["most"]))))
    except (TypeError, ValueError, OverflowError) as e:
        raise ValueError("the score and the number of names have to be numbers") from e
    return out


class LiveTwins:
    def __init__(self, db: DB, finder: Finder, rdap, busy: Callable[[], bool] = lambda: False, client: httpx.AsyncClient | None = None):
        self.db, self.finder, self.rdap, self.busy, self.client = db, finder, rdap, busy, client
        self.task: asyncio.Task | None = None
        self.making: dict = {}                 # the search that is going on
        self._free: dict[str, float] = {}      # nobody has these: too many to write down
        self._ending = False

    # ---------------------------------------------------------------- what the page shows
    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()

    def state(self) -> dict:
        st = self.making or self.db.setting(KEY) or {}
        return {**st, "rows": sorted(self.finder.current(st.get("rows") or []), key=lambda r: -(r["score"] or 0)), "running": self.running}

    def start(self, config: dict) -> None:
        cfg = clean_config(config)
        if self.running:
            raise RuntimeError("already running")
        self._ending = False
        self.making = {"used": cfg, "rows": [], "done": 0, "total": 0, "silent": 0, "progress": "Reading the lists…"}
        self.task = asyncio.create_task(self._run(cfg))

    def stop(self) -> None:
        """What was found so far stays."""
        self._ending = True

    # ---------------------------------------------------------------- the names, from everywhere
    def names(self, cfg: dict) -> list[dict]:
        rules = {**clean_rules({**ANY_NAME, "min_score": cfg["min_score"], "hyphens": True, "digits": True, "avoid": False, "kinds": cfg["kinds"]}), "tlds": cfg["own"]}
        out = {r["domain"]: r for r in self.finder.matches(rules)}
        gone, listed = self.finder.rejected.names() if self.finder.rejected else set(), self.finder.names()
        whole, kinds = WholeLists.of(self.db), cfg["kinds"] or list(KINDS)
        asks = [("drops", {"kind": k}, k) for k in ("dropped", "expiring") if k in kinds] + [(key, {}, k) for k, keys in SITES.items() if k in kinds for key in keys]
        for key, f, kind in asks:
            got = whole.find(key, {**f, "min": cfg["min_score"], "exts": cfg["own"]}, limit=cfg["most"], hidden=gone)
            rows = [{"domain": r["domain"], "score": r["score"], "grade": r["grade"], "type": r["type"], "words": r["words"], "kind": kind, "list": LABEL[key], "status": r.get("status"),
                     "price": r.get("price"), "ends": r.get("ends"), "drops": r.get("drop_at") or r.get("drop_day"), "link": r.get("link"), "tlds": r.get("tlds"), "checked": ""}
                    for r in (got or {}).get("rows", []) if r["domain"] not in out and r["domain"] not in listed]  # a listed name that isn't among the matches is taken
            for r in self.finder.current(rows):
                out.setdefault(r["domain"], r)
        return sorted(out.values(), key=lambda r: -(r["score"] or 0))[:cfg["most"]]

    # ---------------------------------------------------------------- one search
    async def _run(self, cfg: dict) -> None:
        st, ok, message = self.making, True, ""
        client = self.client or httpx.AsyncClient(timeout=httpx.Timeout(8), headers=AGENT, limits=httpx.Limits(max_connections=2 * VISITS, max_keepalive_connections=0))
        try:
            now = time.monotonic()
            self._free = {n: t for n, t in self._free.items() if now - t < FREE}
            self.db.x("DELETE FROM sites WHERE at < ?", ((utcnow() - timedelta(days=KEEP)).isoformat(),))
            # without a connection every site would seem to be gone
            if (dns := asker(self.rdap)) is None or await _ask(dns, "example.com") is not True:
                raise ConnectionError("no answer from the name servers. Check the connection and try again")
            todo = await asyncio.to_thread(self.names, cfg)
            st.update(total=len(todo), progress="")
            left, visits = iter(todo), asyncio.Semaphore(VISITS)

            async def worker():
                for r in left:
                    while not self._ending and self.busy():
                        st["progress"] = "Waiting for a race to be over…"
                        await asyncio.sleep(3)
                    if self._ending or len(st["rows"]) >= SHOW:
                        return
                    st["progress"] = ""
                    try:
                        await self._look(r, cfg, dns, client, visits, st)
                    except Exception as e:  # noqa: BLE001 - the next name may work
                        st["silent"] += 1
                        log.info("no answer about %s: %s", r["domain"], e)
                    st["done"] += 1
            await asyncio.gather(*(worker() for _ in range(AT_ONCE)))
        except asyncio.CancelledError:  # the app is closing: what was found so far is there the next time
            self._save(cfg, True, "", True)
            raise
        except Exception as e:  # noqa: BLE001 - the page says what went wrong
            ok, message = False, str(e) or type(e).__name__
            if not isinstance(e, ConnectionError):
                log.exception("the search for live twins failed")
        finally:
            if self.client is None:
                await client.aclose()
        await asyncio.to_thread(self._save, cfg, ok, message, self._ending)
        self.making = {}

    def _save(self, cfg: dict, ok: bool, message: str, stopped: bool) -> None:
        st = self.making if ok else self.db.setting(KEY) or {"used": cfg, "rows": []}  # after a failure, what the last search found stays
        self.db.set_setting(KEY, {**{k: v for k, v in st.items() if k != "progress"}, "ok": ok, "message": message, "finished": now_iso(),
                                  "stopped": ok and stopped, "full": len(st["rows"]) >= SHOW})

    async def aclose(self) -> None:
        if self.running:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def _has(self, dns, name: str) -> bool | None:
        """Whether somebody has this name, by the name servers. None: no answer."""
        if time.monotonic() - self._free.get(name, float("-inf")) < FREE:
            return False
        async with getattr(dns, "sem", None) or self._sem():
            got = await _ask(dns, name)
        if got is False:
            self._free[name] = time.monotonic()
        return got

    def _sem(self) -> asyncio.Semaphore:
        if getattr(self, "_own_sem", None) is None:
            self._own_sem = asyncio.Semaphore(AT_ONCE)
        return self._own_sem

    def _kept(self, name: str) -> dict | None:
        r = self.db.one("SELECT domain, kind, title, moved, at FROM sites WHERE domain=?", (name,))
        if not r or parse_dt(r["at"]) < utcnow() - timedelta(days=SHORT if r["kind"] == "none" else KEEP):
            return None
        return {"domain": name, "kind": r["kind"], "title": r["title"], "to": r["moved"]}

    async def _site(self, client, visits: asyncio.Semaphore, name: str) -> dict:
        if got := self._kept(name):
            return got
        async with visits:
            try:
                got = await asyncio.wait_for(buyers.visit(client, name), 25)
            except asyncio.TimeoutError:
                got = {"domain": name, "kind": "none", "title": "", "to": None}
        self.db.x("INSERT INTO sites(domain, kind, title, moved, at) VALUES (?,?,?,?,?) ON CONFLICT(domain) DO UPDATE SET kind=excluded.kind, title=excluded.title, "
                  "moved=excluded.moved, at=excluded.at", (name, got["kind"], got["title"], got["to"], now_iso()))
        return got

    async def _look(self, r: dict, cfg: dict, dns, client, visits: asyncio.Semaphore, st: dict) -> None:
        sld, own = r["domain"].partition(".")[::2]
        exts = [t for t in cfg["live"] if t != own]
        if not exts:
            return
        had, unsure = [], False
        for t in sorted(exts, key=EXTS.index, reverse=True):  # the rare ones first: most names are out after one question
            has = await self._has(dns, f"{sld}.{t}")
            if has:
                had.append(t)
            elif cfg["every"]:
                st["silent"] += has is None
                return
            unsure |= has is None
        if cfg["every"]:
            sites = []
            for t in had:
                if self._ending:
                    return
                sites.append(await self._site(client, visits, f"{sld}.{t}"))
                if sites[-1]["kind"] not in LIVE:
                    return
        else:
            sites = [s for s in await asyncio.gather(*(self._site(client, visits, f"{sld}.{t}") for t in had)) if s["kind"] in LIVE]
        st["silent"] += unsure and not sites
        if not sites or Avoid(self.db).why_not(r["domain"]):
            return
        if (r := await self._still(r)) and len(st["rows"]) < SHOW:
            by = {s["domain"].partition(".")[2]: s for s in sites}
            st["rows"] = [*st["rows"], {**r, "live": [{"tld": t, "title": by[t]["title"], "to": by[t]["to"]} for t in cfg["live"] if t in by]}]

    async def _still(self, r: dict) -> dict | None:
        """A name that has dropped may be somebody's by now: the registry is asked about the few that are left."""
        if r["kind"] != "dropped" and not (r["kind"] == "expiring" and r["drops"] and str(r["drops"]) < now_iso()[:len(str(r["drops"]))]):
            return r
        try:
            status = known.heard(self.db, await self.rdap.lookup_any(r["domain"]))
        except Exception:  # noqa: BLE001 - it stays, without a state
            status = None
        if status == "taken":
            return None
        return {**r, "status": status or "unknown", "checked": now_iso(), "kind": "dropped" if status == "available" else r["kind"] if not status else "expiring"}
