"""Live Twins: names you can have whose twins, the same word with other extensions, are live websites.

You tick the extensions and say whether a name needs a website in all of them or in any one. The names come from every
list the app has: the best names with all that is known about them, and the whole lists, millions of names, best scores
first. Name servers are asked first, thousands of names a second (sweep.py), which leaves few; only then is each site's
front page opened once, as in buyers.py. A network that lets no plain name server questions through is asked over https,
which takes longer.
"""
from __future__ import annotations

import asyncio
import heapq
import logging
import time
from array import array
from bisect import bisect_left
from concurrent.futures import BrokenExecutor
from datetime import timedelta
from itertools import islice
from typing import Callable, Iterable

import httpx

from . import known, sweep
from .avoid import Avoid
from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .dnscount import TOP_TLDS, _ask, asker
from .finder import DEFAULTS as ANY_NAME, SHOPS, Finder, clean_rules
from .sweep import LIVE
from .whole import Walk, WholeLists

log = logging.getLogger("dropcatch.livetwins")
KEY = "livetwins_state"
# most: the best so many names, 0 for every one. trust: names that GoDaddy counts in too few extensions are passed over
DEFAULTS = {"own": ["com"], "live": ["org", "net", "io", "ai", "app"], "every": True, "min_score": 50, "most": 0, "sources": [], "min_len": None, "max_len": None,
            "max_price": None, "hyphens": True, "digits": True, "trust": True}
# the ones to tick, the most used first: .top was not wanted here, .co.uk was. Names lie under it as under .uk, and more of them
EXTS = tuple(x for t in TOP_TLDS if t != "top" for x in (("co.uk", "uk") if t == "uk" else (t,)))
COUNTED = ("com", "net", "org", "info", "biz", "us")  # extensions any count of registered names is sure to include
SOURCES = {"dropped": "Free now", "expiring": "Dropping soon", "godaddy_closeouts": SHOPS["godaddy"], "dynadot_closeouts": SHOPS["dynadot"], "godaddy_auctions": "GoDaddy auctions"}
TICKS = 12                   # extensions ticked
SHOW = 5000                  # names found: more than anyone reads
KEEP, SHORT = 14, 1          # days a site's answer is good for, and that of one that didn't answer
FREE = 6 * 3600              # seconds "no address there" stays good
FEW, MANY, SECONDS = 2000, 40_000, 6  # names asked about in one go: what the name servers manage in so many seconds
HTTPS = 400                  # the same over https
SITES = 60                   # names whose front pages are opened in one go
REMEMBER = 5_000_000         # names without an address, 8 bytes each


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
    out["sources"] = [k for k in SOURCES if k in listed(out["sources"])]
    for k in ("every", "hyphens", "digits", "trust"):
        out[k] = bool(out[k])
    try:
        out["min_score"], out["most"] = min(100, max(0, int(float(out["min_score"])))), max(0, int(float(out["most"])))
    except (TypeError, ValueError, OverflowError) as e:
        raise ValueError("the score and the number of names have to be numbers") from e
    rules = clean_rules({**ANY_NAME, **{k: out[k] or None for k in ("min_len", "max_len", "max_price")}})  # refuses what makes no sense
    return {**out, **{k: rules[k] for k in ("min_len", "max_len", "max_price")}}


class _Names:
    """The names to look through, best first, from every list that was chosen."""

    def __init__(self, finder: Finder, whole: WholeLists, cfg: dict):
        chosen, exts = cfg["sources"] or list(SOURCES), cfg["live"]
        rules = {**clean_rules({**ANY_NAME, **{k: cfg[k] for k in ("min_score", "min_len", "max_len", "max_price", "hyphens", "digits")}, "avoid": False}), "tlds": cfg["own"]}
        self.best = {r["domain"]: r for r in finder.matches(rules) if source(r) in chosen}
        self.walks: dict[str, Walk] = {}
        f = {"min": cfg["min_score"], "exts": cfg["own"], "minlen": cfg["min_len"], "maxlen": cfg["max_len"], "hyphens": cfg["hyphens"], "digits": cfg["digits"]}
        drops = [k for k in ("dropped", "expiring") if k in chosen]
        asks = ([("drops", {"kind": drops[0]} if len(drops) == 1 else {})] if drops else []) + [(k, {"maxp": cfg["max_price"]}) for k in SOURCES if k in chosen and k.startswith(("godaddy", "dynadot"))]
        hidden = {*(finder.rejected.names() if finder.rejected else ()), *finder.names()}  # a listed name that isn't among the best is taken, or doesn't fit
        try:
            for key, more in asks:
                self.walks[key] = Walk(whole, key, {**f, **more}, without=list(self.walks), hidden=hidden)
        except Exception:
            self.close()
            raise
        self.total = len(self.best) + sum(w.total for w in self.walks.values())
        best = [(r["score"] or 0, d, "", 0, None) for d, r in self.best.items()]
        self.all = heapq.merge(best, *(self._of(k, w) for k, w in self.walks.items()), key=lambda x: -x[0])
        if cfg["most"]:
            self.total, self.all = min(self.total, cfg["most"]), islice(self.all, cfg["most"])
        self.exts, self.trust, self.every = {}, cfg["trust"], cfg["every"]
        self.live = sorted(exts, key=EXTS.index, reverse=True)  # the rare ones first: most names are out after one question

    @staticmethod
    def _of(key: str, walk: Walk) -> Iterable[tuple]:
        for i, d, score, tlds in walk:
            yield score, d, key, i, tlds

    def next(self, n: int, out: Callable[[str, tuple], bool]) -> tuple[list[tuple], int, int]:
        """([(word, extensions to ask), name, list, its number there] of up to n names worth asking about, all that were
        looked at, those GoDaddy's own count ruled out). Nothing looked at: that was all. out: known to have no address."""
        jobs, looked, passed = [], 0, 0
        for _, d, key, i, tlds in self.all:
            looked += 1
            word, _, own = d.partition(".")
            if (had := self.exts.get(own)) is None:
                exts = tuple(t for t in self.live if t != own)
                had = self.exts[own] = exts, max(1, sum(t in COUNTED for t in exts)) if self.every else 1
            exts, need = had
            if not exts:
                continue
            if self.trust and tlds is not None and tlds < need:
                passed += 1
            elif not out(word, exts):
                jobs.append(((word, exts), d, key, i))
                if len(jobs) >= n:
                    break
            if looked >= 400_000:
                break
        return jobs, looked, passed

    def rows(self, found: list[tuple]) -> list[dict]:
        """found: (name, list, number). The rows as the page shows them."""
        out = [self.best[d] for d, key, _ in found if not key]
        for key, walk in self.walks.items():
            for r in walk.shown([i for _, k, i in found if k == key]):
                kind = r["kind"] if key == "drops" else "auction" if key == "godaddy_auctions" else "closeout"
                out.append({"domain": r["domain"], "score": r["score"], "grade": r["grade"], "type": r["type"], "words": r["words"], "kind": kind, "list": "Daily drops" if key == "drops" else SOURCES[key],
                            "shop": key.partition("_")[0] if kind == "closeout" else None, "currency": r.get("currency"), "status": r.get("status"), "price": r.get("price"), "ends": r.get("ends"), "drops": r.get("drop_at") or r.get("drop_day"), "link": r.get("link"), "tlds": r.get("tlds"), "age": r.get("age"), "checked": ""})
        return out

    def close(self) -> None:
        for w in self.walks.values():
            w.close()


def source(r: dict) -> str:
    """Which of SOURCES a row of the merged list comes from."""
    return {"closeout": f"{r['shop']}_closeouts", "auction": "godaddy_auctions"}.get(r["kind"], r["kind"])


class LiveTwins:
    def __init__(self, db: DB, finder: Finder, rdap, busy: Callable[[], bool] = lambda: False, client: httpx.AsyncClient | None = None):
        """client: the sites are opened through it, in this process (for tests)."""
        self.db, self.finder, self.rdap, self.busy, self.client = db, finder, rdap, busy, client
        self.servers = sweep.PUBLIC
        self.task: asyncio.Task | None = None
        self.making: dict = {}                 # the search that is going on
        self._none, self._more, self._since = array("q"), array("q"), 0.0  # known to have no address: too many to write down
        self._ending = False

    # ---------------------------------------------------------------- what the page shows
    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()

    def state(self) -> dict:
        """All but the names found."""
        st = self.making or self.db.setting(KEY) or {}
        out = {**{k: v for k, v in st.items() if k not in ("rows", "began")}, "found": len(st.get("rows") or []), "running": self.running}
        if self.running and st.get("began") and st["done"] > 5000 and (took := time.monotonic() - st["began"]) > 5:
            out["left"] = round(took / st["done"] * max(0, st["total"] - st["done"]))  # seconds
        return out

    def rows(self) -> list[dict]:
        st = self.making or self.db.setting(KEY) or {}
        return sorted(self.finder.current(st.get("rows") or []), key=lambda r: -(r["score"] or 0))

    def sources(self) -> list[dict]:
        """Every list that can be searched, with how many names it has now: 0 for one that is switched off or hasn't run."""
        whole, have = WholeLists.of(self.db), dict.fromkeys(SOURCES, 0)
        for r in self.finder.pool():
            have[source(r)] += 1
        drops = whole.counts("drops", [{"kind": "dropped"}, {"kind": "expiring"}]) or (0, 0)
        full = {"dropped": drops[0], "expiring": drops[1], **{k: (whole.counts(k, [{}]) or [0])[0] for k in SOURCES if k not in ("dropped", "expiring")}}
        return [{"id": k, "label": label, "names": max(have[k], full[k])} for k, label in SOURCES.items()]

    def start(self, config: dict) -> None:
        cfg = clean_config(config)
        if self.running:
            raise RuntimeError("already running")
        self._ending = False
        self.making = {"used": cfg, "rows": [], "done": 0, "total": 0, "silent": 0, "passed": 0, "opening": 0, "progress": "Reading the lists…"}
        self.task = asyncio.create_task(self._run(cfg))

    def stop(self) -> None:
        """What was found so far stays."""
        self._ending = True

    # ---------------------------------------------------------------- one search
    async def _run(self, cfg: dict) -> None:
        st, ok, message, names, crew = self.making, True, "", None, sweep.Crew(inline=self.client is not None)
        opening: set[asyncio.Task] = set()
        try:
            await asyncio.to_thread(self._remembered)
            self.db.x("DELETE FROM sites WHERE at < ?", ((utcnow() - timedelta(days=KEEP)).isoformat(),))
            servers, dns = await crew.do(sweep.honest, self.servers) if self.servers else [], asker(self.rdap)
            # without a connection every site would seem to be gone
            if not servers and (dns is None or await _ask(dns, "example.com") is not True):
                raise ConnectionError("no answer from the name servers. Check the connection and try again")
            names = await asyncio.to_thread(_Names, self.finder, WholeLists.of(self.db), cfg)
            st.update(total=names.total, progress="", https=not servers, began=time.monotonic())
            gate, slow, last = asyncio.Semaphore(crew.visitors), [], []  # slow: to be asked again along with the next names, or at the very end
            more = True
            while more or slow or last:
                if not await self._clear(st):
                    break
                n = max(FEW, min(MANY, int(sum(s.get("rate") or sweep.START for s in servers) * SECONDS / (1 if cfg["every"] else len(cfg["live"]))))) if servers else HTTPS
                jobs, looked, passed = await asyncio.to_thread(names.next, n, lambda w, e: self._out(w, e, cfg["every"])) if more else ([], 0, 0)
                more, first = looked > 0, len(jobs)
                jobs += slow
                slow = []
                if not more and not jobs:
                    jobs, last = last, []
                patient = not more or not servers
                asked = [j[0] for j in jobs]
                if servers and jobs:
                    answers = await self._unless_ended(crew.do(sweep.ask, asked, cfg["every"], servers, patient))
                    got, servers = answers or ([], servers)
                else:
                    got = await self._unless_ended(self._by_https(dns, asked, cfg["every"])) or []
                if self._ending:
                    break
                fit, silent = [], 0
                for i, (j, a) in enumerate(zip(jobs, got)):
                    if a is None:
                        (slow if i < first else last).append(j)
                    elif a[0]:
                        fit.append((j, a[0]))
                    elif a[1]:
                        silent += 1
                    else:
                        self._more.append(hash((*j[0], cfg["every"])))
                if len(jobs) >= 200 and silent + sum(a is None for a in got) > 0.9 * len(jobs) and not (await crew.do(sweep.honest, servers) if servers else await _ask(dns, "example.com")):
                    raise ConnectionError("the connection was lost. Try again once it is back")
                st["silent"] += silent
                st["passed"] += passed
                st["done"] += looked
                fit.sort(key=lambda x: len(x[1]), reverse=not cfg["every"])
                for i in range(0, len(fit), SITES):
                    opening.add(asyncio.create_task(self._open(names, fit[i:i + SITES], cfg, crew, gate, st)))
                while len(opening) > (3 * crew.visitors if more or slow or last else 0):  # the front pages can't keep up, or all names have been asked
                    done, opening = await asyncio.wait(opening, timeout=1, return_when=asyncio.FIRST_COMPLETED)
                    for t in done:
                        t.result()
                    if self._ending or len(st["rows"]) >= SHOW:
                        break
                if len(st["rows"]) >= SHOW:
                    break
        except asyncio.CancelledError:  # the app is closing: what was found so far is there the next time
            self._save(cfg, True, "", True)
            raise
        except Exception as e:  # noqa: BLE001 - the page says what went wrong
            ok, message = bool(st["rows"]), "a helper program was closed" if isinstance(e, BrokenExecutor) else str(e) or type(e).__name__
            if not isinstance(e, ConnectionError):
                log.exception("the search for live twins failed")
        finally:
            for t in opening:
                t.cancel()
            crew.close()
            if opening:
                await asyncio.gather(*opening, return_exceptions=True)
            if names is not None:
                names.close()
        await asyncio.to_thread(self._save, cfg, ok, message, self._ending or bool(message))
        self.making = {}

    async def _unless_ended(self, work):
        """What it returns, or None as soon as the search is to end."""
        task = asyncio.ensure_future(work)
        try:
            while not self._ending:
                if (await asyncio.wait({task}, timeout=0.2))[0]:
                    return task.result()
        finally:
            task.cancel()
        return None

    async def _clear(self, st: dict) -> bool:
        """Waits for a race to be over. False: the search is to end."""
        while not self._ending and await asyncio.to_thread(self.busy):
            st["progress"] = "Waiting for a race to be over…"
            await asyncio.sleep(3)
        st["progress"] = ""
        return not self._ending

    def _save(self, cfg: dict, ok: bool, message: str, stopped: bool) -> None:
        st = self.making if ok else self.db.setting(KEY) or {"used": cfg, "rows": []}  # after a failure, what the last search found stays
        self.db.set_setting(KEY, {**{k: v for k, v in st.items() if k not in ("progress", "began", "opening")}, "ok": ok, "message": message, "finished": now_iso(),
                                  "stopped": ok and stopped, "full": len(st["rows"]) >= SHOW})

    async def aclose(self) -> None:
        if self.running:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    # ---------------------------------------------------------------- the name servers
    def _remembered(self) -> None:
        """What the last searches found out, in order, so that a million names are looked up in no time."""
        if time.monotonic() - self._since > FREE or len(self._none) + len(self._more) > REMEMBER:
            self._none, self._since = array("q"), time.monotonic()
        else:
            self._none = array("q", sorted({*self._none, *self._more}))
        self._more = array("q")

    def _out(self, word: str, exts: tuple, every: bool) -> bool:
        h = hash((word, exts, every))
        i = bisect_left(self._none, h)
        return i < len(self._none) and self._none[i] == h

    async def _by_https(self, dns, jobs: list[tuple], every: bool) -> list[tuple]:
        """The same answers as sweep.ask, except that a name without an address counts as well: its site is then not there."""
        sem = getattr(dns, "sem", None) or asyncio.Semaphore(48)

        async def has(name: str) -> bool | None:
            async with sem:
                return await _ask(dns, name)

        async def one(word: str, exts: tuple) -> tuple[tuple, bool]:
            if not every:
                got = await asyncio.gather(*(has(f"{word}.{t}") for t in exts))
                return tuple(t for t, g in zip(exts, got) if g), None in got
            for t in exts:
                if not (got := await has(f"{word}.{t}")):
                    return (), got is None
            return exts, False
        return await asyncio.gather(*(one(*j) for j in jobs))

    # ---------------------------------------------------------------- the front pages
    def _kept(self, sites: list[str]) -> dict[str, dict]:
        """What was seen on these sites not long ago."""
        out, now = {}, utcnow()
        for i in range(0, len(sites), 500):
            part = sites[i:i + 500]
            for r in self.db.q(f"SELECT domain, kind, title, moved, at FROM sites WHERE domain IN ({','.join('?' * len(part))})", part):
                if parse_dt(r["at"]) >= now - timedelta(days=SHORT if r["kind"] == "none" else KEEP):
                    out[r["domain"]] = {"domain": r["domain"], "kind": r["kind"], "title": r["title"], "to": r["moved"]}
        return out

    async def _open(self, names: _Names, fit: list[tuple], cfg: dict, crew: sweep.Crew, gate: asyncio.Semaphore, st: dict) -> None:
        """fit: (job, the extensions with an address). Opens their front pages and adds the names that remain to what was found."""
        every = cfg["every"]
        st["opening"] += len(fit)
        try:
            async with gate:
                if not await self._clear(st) or len(st["rows"]) >= SHOW:
                    return
                kept = await asyncio.to_thread(self._kept, [f"{j[0][0]}.{t}" for j, had in fit for t in had])
                todo: dict[str, tuple] = {}
                for (((word, _), *_), had) in fit:
                    those = [kept.get(f"{word}.{t}") for t in had]
                    if None in those and not (every and any(s and s["kind"] not in LIVE for s in those)):
                        todo[word] = tuple(dict.fromkeys([*todo.get(word, ()), *(t for t, s in zip(had, those) if s is None)]))
                try:
                    new = [s for one in await crew.do(sweep.visit, list(todo.items()), every, self.client) for s in one] if todo else []
                except (BrokenExecutor, asyncio.CancelledError):
                    raise
                except Exception:  # noqa: BLE001 - the next ones may work
                    log.exception("some front pages couldn't be opened")
                    st["silent"] += len(fit)
                    return
                at = now_iso()
                await asyncio.to_thread(self.db.many, "INSERT INTO sites(domain, kind, title, moved, at) VALUES (?,?,?,?,?) ON CONFLICT(domain) DO UPDATE SET kind=excluded.kind, "
                                        "title=excluded.title, moved=excluded.moved, at=excluded.at", [(s["domain"], s["kind"], s["title"], s["to"], at) for s in sorted(new, key=lambda s: s["domain"])])
            kept.update((s["domain"], s) for s in new)
            good: dict[str, tuple] = {}
            for (((word, exts), *it), had) in fit:
                live = {t: s for t in had if (s := kept.get(f"{word}.{t}")) and s["kind"] in LIVE}
                if live and (not every or len(live) == len(exts)):
                    good[it[0]] = (it, live)
            if good:
                await self._add(names, good, cfg, st)
        finally:
            st["opening"] -= len(fit)

    async def _add(self, names: _Names, good: dict[str, tuple], cfg: dict, st: dict) -> None:
        def look() -> list[dict]:
            avoid = Avoid(self.db)
            return [r for r in self.finder.current(names.rows([it for it, _ in good.values()])) if not avoid.why_not(r["domain"])]
        sem = asyncio.Semaphore(8)

        async def still(r: dict) -> dict | None:
            async with sem:
                return await self._still(r)
        rows = [r for r in await asyncio.gather(*(still(r) for r in await asyncio.to_thread(look))) if r]
        have = {r["domain"] for r in st["rows"]}
        st["rows"] = [*st["rows"], *({**r, "live": [{"tld": t, "title": s["title"], "to": s["to"]} for t in cfg["live"] if (s := good[r["domain"]][1].get(t))]}
                                     for r in rows if r["domain"] not in have)][:SHOW]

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
