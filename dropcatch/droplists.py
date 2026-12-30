"""Daily drops: find valuable names you can register by hand.

Each day this service downloads drop lists (names that dropped yesterday and are free again, and names that
are expiring and will drop soon), scores every name, keeps the best, and checks the registry for each of
them. "Dropped" names that the registry reports as free can be registered at the normal price, by hand
with one click, or by the app on its own when they score at or above your auto-register minimum (95 by
default). Names still expiring can be watched: the app emails you, or catches them, when they drop.

Lists come from any address that serves a CSV or TXT file of names (a provider you subscribe to, or the
free WhoisFreaks feed on GitHub) or from a file you import, such as a member export from a drop-list site.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import re
import threading
import zipfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import wraps

from . import known
from .aside import politely
from .avoid import Avoid
from .db import DB, now_iso
from .dnscount import asker, overlooked, quick_rows
from .droptimes import is_order
from .known import STAGE_STATUS
from .rivals import Use
from .tldcount import carry, count_rows, spread
from .names import clean
from .lifecycle import TLD_POLICIES
from .minimum import Minimum
from .namebio import DROP_ORDER_URL
from .notify import Notifier
from .scoring.bulk import get_ready
from .shelf import Shelf
from .whole import WholeLists

log = logging.getLogger("dropcatch.droplists")

WF = "https://raw.githubusercontent.com/WhoisFreaks/daily-expired-and-dropped-domains/main/"
# PendingDelete.net welcomes one download a day of its name lists and asks for a link. {day} is today or tomorrow there.
PD_URL = "https://pendingdelete.net/datasets/org,xyz,info,top,shop,online,store,vip,site,app,biz,pro,bond/dropping/{day}/drop.csv"
SE_URL = "https://data.internetstiftelsen.se/bardate_domains.txt"
DEFAULT_SOURCES = [
    {"name": "WhoisFreaks free feed: dropped", "url": WF + "0-latest-free-dropped-domains.csv", "kind": "dropped",
     "enabled": True},
    {"name": "WhoisFreaks free feed: expiring", "url": WF + "0-latest-free-expired-domains.csv", "kind": "expiring",
     "enabled": True},
    {"name": "NameBio drop order: upcoming .com/.net deletions", "url": DROP_ORDER_URL, "kind": "expiring",
     "enabled": True},
    {"name": "PendingDelete.net: .org .xyz .info .top .online and 8 more, today", "url": PD_URL, "kind": "expiring", "enabled": True},
    {"name": "Sweden's registry: .se names free in two to four weeks", "url": SE_URL, "kind": "expiring", "enabled": False},
]
DEFAULTS = {"enabled": True, "hour_utc": 4, "min_score": 50, "top": 300, "check_top": 200, "tld_top": 100, "email": True,
            "auto_register": False, "registrar": "", "watch_expiring": False, "watch_min": 75,
            "buy_dropping": False, "buy_tlds": 1, "buy_a_day": 5,
            "after_drop": True, "after_hour": 14, "after_min": 75, "wider": 3000}
RETRY_AFTER, MAX_TRIES = timedelta(hours=1), 6  # a day's run in which a list could not be downloaded
KINDS = ("dropped", "expiring")
MAX_BYTES = 200 << 20  # a list bigger than this is not a drop list
_DOMAIN_COLS = ("domain", "domainname", "domain name", "name", "domain_name", "url")


def unzipped(raw: bytes) -> bytes:
    """The list in a zip file. Anything else comes back as it is."""
    if raw[:2] != b"PK":
        return raw
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            member = next((n for n in z.infolist() if n.filename.lower().endswith((".csv", ".txt"))), None)
            if member is None:
                raise ValueError("the zip has no .csv or .txt file")
            if member.file_size > MAX_BYTES:
                raise ValueError(f"the list is over {MAX_BYTES >> 20} MB")
            return z.read(member)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:  # damaged, or locked with a password
        raise ValueError("the zip can't be opened") from e


def parse_list(raw: bytes) -> list[str]:
    """Domain names from a CSV, TXT or zipped list, whatever the provider's columns are."""
    text = unzipped(raw).decode("utf-8-sig", "replace")
    lines = text.splitlines()
    if not lines:
        return []
    first = lines[0]
    delim = next((d for d in (",", ";", "\t", "|") if d in first), None)
    if delim:
        rows = csv.reader(lines, delimiter=delim)
        head = [h.strip().lower() for h in next(rows)]
        col = next((head.index(c) for c in _DOMAIN_COLS if c in head), None)
        items = [] if col is not None else [head[0]]  # no header row: the first line is a name
        col = 0 if col is None else col
        items += [r[col] for r in rows if len(r) > col]
    else:
        items = [ln.strip() for ln in lines]
    return clean(items)[0]


def parse_drop_order(raw: bytes, now: datetime) -> dict[str, tuple[str, int]] | None:
    """NameBio's Verisign drop-order file ("NAME.COM:2026-12-20" lines, in release order): the names of
    every run that has not happened yet (about six days), each with (day, position in that day's run). None if `raw`
    is some other list."""
    if not is_order(raw):
        return None
    # the run starts around the registry's .com drop hour, 12:00 UTC; after that, today's names are gone
    first = (now.date() + timedelta(days=now.hour >= TLD_POLICIES["com"].drop_hour_utc)).isoformat()
    out: dict[str, tuple[str, int]] = {}
    count: dict[str, int] = {}
    for line in politely(raw.decode("utf-8-sig", "replace").splitlines()[1:], 1000):
        name, _, day = line.strip().rpartition(":")
        if name and day >= first:
            count[day] = count.get(day, 0) + 1
            out.setdefault(name.lower(), (day, count[day]))
    if not out:
        raise ValueError("the drop-order file has no upcoming day")
    return out


_DATED_HEAD = re.compile(rb"^domain,drop_utc\b", re.I)
ORG_FREE = 17  # UTC hour: .org names wait in a dropzone and are open to every registrar at noon in New York


def parse_dated(raw: bytes, now: datetime) -> dict[str, tuple[str, str | None]] | None:
    """A list that says when each name drops: PendingDelete.net's CSV (to the minute) or the Swedish registry's file (the
    day). Returns {name: (day, moment or None)} for names still to come, or None if `raw` is some other list."""
    raw = raw.lstrip(b"\xef\xbb\xbf")
    out: dict[str, tuple[str, str | None]] = {}
    if _DATED_HEAD.match(raw):
        for r in csv.reader(politely(raw.decode("utf-8", "replace").splitlines()[1:], 500)):
            if len(r) < 2:
                continue
            try:
                at = datetime.fromisoformat(r[1]).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            name = r[0].strip().lower()
            if name.endswith(".org"):
                at = at.replace(hour=ORG_FREE, minute=0, second=0)
            if at > now:
                out[name] = (at.date().isoformat(), at.isoformat())
        return out
    if raw[:1] == b"{" and b'"release_at"' in raw[:400]:
        items = [(x.get("name"), x.get("release_at")) for x in json.loads(raw).get("data") or []]
    elif m := re.match(rb"[^\s]+\.(se|nu)\t\d{4}-\d\d-\d\d", raw):
        items = [ln.split("\t")[:2] for ln in raw.decode("utf-8", "replace").splitlines() if "\t" in ln]
    else:
        return None
    today, last = now.date().isoformat(), (now + timedelta(days=35)).date().isoformat()
    for name, day in items:
        if name and today <= str(day)[:10] <= last:
            out[name.strip().lower()] = (str(day)[:10], None)
    return out


def _bonus_note(r: dict) -> str:
    """The extension bonus beside the score, as the app shows it (not part of the score)."""
    b = r.get("tld_bonus")
    return f"   +{b:g} bonus: also taken in .{', .'.join(r.get('tld_list') or [])}" if b else ""


def one_at_a_time(f):
    """The names chosen for the next drop are counted against a number a day, from more than one thread."""
    @wraps(f)
    def only(self, *a, **k):
        with self._choosing:
            return f(self, *a, **k)
    return only


class DropListService:
    """Runs at the hour you choose (UTC), when you press Run now, or when you import a list."""

    def __init__(self, db: DB, scores, watcher, notifier: Notifier, rdap):
        self.db, self.scores, self.watcher, self.notifier, self.rdap = db, scores, watcher, notifier, rdap
        self.running = self.sweeping = False
        self.progress = ""
        self.making: dict = {}  # today's list, scored but not all looked up yet: you see it, nothing acts on it
        self._clicked: dict[str, str] = {}  # what you bought or tried meanwhile
        self._saving, self._choosing = threading.Lock(), threading.RLock()  # one at a time, whichever thread it comes from
        self._brought = False  # a file you brought waits for the run that is going on
        self.hold = lambda: False  # set by the app: a race is on or near
        self.times = None    # set by the app: keeps the drop file to find names in later (droptimes.py)
        self.results = None  # set by the app: remembers names that weren't bought (results.py)
        self._daily_from_now_on()
        self._more_lists()

    # ---------------------------------------------------------------- settings
    def _daily_from_now_on(self) -> None:
        """Once per database: settings saved by an older version get NameBio's pending-delete list and the daily run,
        which used to be off. It stays off where it would start buying or watching names on its own."""
        if self.db.setting("droplists_daily"):
            return
        old = self.db.setting("droplists")
        if old:
            if old.get("sources") and not any(s.get("url") == DROP_ORDER_URL for s in old["sources"]):
                old["sources"].append(next(dict(s) for s in DEFAULT_SOURCES if s["url"] == DROP_ORDER_URL))
            if not (old.get("auto_register") or old.get("watch_expiring")):
                old["enabled"] = True
            self.db.set_setting("droplists", old)
        self.db.set_setting("droplists_daily", True)

    def _more_lists(self) -> None:
        """Once per database: add the lists that came with 0.13. Where the app already buys or watches names on its own they
        come switched off, so it never starts buying other extensions unasked."""
        if self.db.setting("droplists_more"):
            return
        old = self.db.setting("droplists")
        if old:
            acts = any(old.get(k) for k in ("auto_register", "watch_expiring", "buy_dropping"))
            have = old.get("sources") or [dict(s) for s in DEFAULT_SOURCES if s["url"] not in (PD_URL, SE_URL)]
            old["sources"] = have + [{**s, "enabled": s["enabled"] and not acts} for s in DEFAULT_SOURCES
                                     if s["url"] in (PD_URL, SE_URL) and not any(h.get("url") == s["url"] for h in have)]
            self.db.set_setting("droplists", old)
        self.db.set_setting("droplists_more", True)

    def config(self) -> dict:
        cfg = {**DEFAULTS, **(self.db.setting("droplists") or {})}
        cfg["sources"] = cfg.get("sources") or [dict(s) for s in DEFAULT_SOURCES]
        return cfg

    def state(self, rows: bool = True) -> dict:
        """rows=False: only with the names of a run that is going on."""
        saved = self.db.setting("droplists_state", rows=rows) or {}
        if not rows:
            saved.pop("rows", None)  # a short list comes along
        st = {**saved, **self.making}
        if still := st.pop("still", None):
            st["rows"] = st["rows"] + still
        return {**st, "running": self.running, "sweeping": self.sweeping, "progress": self.progress,
                "brought": Shelf.of(self.db).given(DROP_ORDER_URL)}

    def auto_min(self) -> float:
        return float(self.scores.settings()["min_score"])

    def save_config(self, body: dict) -> dict:
        cfg = self.config()
        for k, v in body.items():
            if k == "sources" and isinstance(v, list):
                cfg["sources"] = self._sources(v)
                continue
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
        cfg["watch_min"] = min(100, max(0, cfg["watch_min"]))
        cfg["top"] = min(5000, max(1, cfg["top"]))
        cfg["check_top"] = min(2000, max(0, cfg["check_top"]))
        cfg["tld_top"] = min(1000, max(0, cfg["tld_top"]))
        cfg["after_hour"] = min(23, max(13, cfg["after_hour"]))  # the .com run takes most of an hour from 12:00
        cfg["after_min"] = min(100, max(0, cfg["after_min"]))
        cfg["wider"] = min(20_000, max(0, cfg["wider"]))
        cfg["buy_tlds"] = min(10, max(0, cfg["buy_tlds"]))
        cfg["buy_a_day"] = min(50, max(1, cfg["buy_a_day"]))
        if cfg["auto_register"] or cfg["watch_expiring"] or cfg["buy_dropping"]:
            self.watcher.pool.get(cfg["registrar"] or "dryrun")  # KeyError if no such account
        self.db.set_setting("droplists", cfg)
        if not cfg["buy_dropping"]:
            self._stop_dropping()
        return cfg

    @one_at_a_time
    def _stop_dropping(self) -> None:
        """Switched off: names this switch added are only watched from now on, and their planned windows go."""
        for d in self.db.setting("droplists_buying") or {}:
            if self.db.one("SELECT 1 FROM watches WHERE domain=? AND mode='auto' AND status NOT IN ('secured', 'lost')", (d,)):
                self.db.x("UPDATE watches SET mode='notify' WHERE domain=?", (d,))
                for s in self.db.q("SELECT id FROM schedules WHERE domain=? AND source='watch' AND status IN "
                                   "('queued', 'armed', 'running', 'paused')", (d,)):
                    self.watcher.scheduler.delete(s["id"])
        self.db.set_setting("droplists_buying", {})

    @one_at_a_time
    def _buy_dropping(self, rows: list[dict], cfg: dict, reg: str) -> int:
        """Put the best names of the next run on Auto-register: at your minimum, and wanted by others already."""
        first = min((r["drop_day"] for r in rows if r.get("drop_day")), default="")
        mine = self.db.setting("droplists_buying") or {}
        room = cfg["buy_a_day"] - sum(day == first for day in mine.values())
        have = {w["domain"] for w in self.db.q("SELECT domain FROM watches")}  # never change a watch you set up yourself
        avoid, use, limit, n = Avoid(self.db), Use(self.db), self.auto_min(), 0
        for r in sorted(rows, key=lambda r: (-use.total(r), -r["score"], -(r.get("tlds") or 0))):
            if use.total(r) < limit or r["kind"] != "expiring" or not first or r.get("drop_day") != first or r["domain"] in have \
                    or r["status"] not in ("pending_delete", "unknown"):
                continue
            if cfg["buy_tlds"] and (r.get("tlds") or 0) < cfg["buy_tlds"]:
                r["note"] = "not bought: " + ("no count of other extensions" if r.get("tlds") is None else
                                              f"registered in {r['tlds']} other extensions, you ask for {cfg['buy_tlds']}")
            elif why := avoid.why_not(r["domain"]):
                r["note"] = f"not bought: {why}"
                self.db.decide(r["domain"], "skipped", why, r["score"])
            elif n >= room:
                r["note"] = f"not bought: {cfg['buy_a_day']} better names that day"
                self.db.decide(r["domain"], "waiting", f"{cfg['buy_a_day']} better names that day. It takes the place of the first one that falls out", r["score"])
            else:
                self.watcher.add([r["domain"]], 60, reg, mode="auto", auto_window=True, min_score=limit)
                r["note"] = "Auto-register tries to catch it"
                twin = self.watcher.twins.note(r["domain"])
                self.db.decide(r["domain"], "chosen", f"Number {cfg['buy_a_day'] - room + n + 1} of the {cfg['buy_a_day']} a day you allow" + (f". {twin}" if twin else ""), r["score"], reg)
                mine[r["domain"]] = first
                n += 1
        keep = (datetime.now(timezone.utc) - timedelta(days=10)).date().isoformat()
        self.db.set_setting("droplists_buying", {d: day for d, day in mine.items() if day >= keep})
        return n

    @one_at_a_time
    def fell_out(self, domain: str, why: str) -> list[str]:
        """A name the app had chosen won't be bought: the owner renewed it, or your rules hold it back. The next best one
        of that day takes its place. After the drop "taken" means something else: then nothing happens here."""
        mine, cfg = self.db.setting("droplists_buying") or {}, self.config()
        day = mine.get(domain)
        now = datetime.now(timezone.utc)
        if not day or not cfg["buy_dropping"] or (now.date().isoformat(), now.hour) >= (day, 12):
            return []
        for s in self.db.q("SELECT id FROM schedules WHERE domain=? AND source='watch' AND status IN ('queued', 'armed')", (domain,)):
            self.watcher.scheduler.delete(s["id"])
        self.db.set_setting("droplists_buying", {d: x for d, x in mine.items() if d != domain})
        rows = [r for r in (self.db.setting("droplists_state") or {}).get("rows") or [] if r["domain"] != domain and r.get("drop_day") == day]
        before = set(mine)
        self._buy_dropping(rows, cfg, cfg["registrar"] or "dryrun")
        new = [d for d in self.db.setting("droplists_buying") or {} if d not in before]
        self.db.decide(domain, "replaced", f"{why[0].upper()}{why[1:]}. " + (f"{', '.join(new)} takes its place" if new else "No other name of that day reaches your minimum"))
        return new

    @staticmethod
    def _sources(items: list) -> list[dict]:
        out = []
        for s in items:
            url = str(s.get("url") or "").strip()
            if not url:
                continue
            if not url.lower().startswith(("https://", "http://")):
                raise ValueError(f"not a web address: {url}")
            kind = s.get("kind") if s.get("kind") in KINDS else "dropped"
            out.append({"name": str(s.get("name") or url.rsplit("/", 1)[-1])[:80], "url": url, "kind": kind,
                        "enabled": bool(s.get("enabled", True))})
        return out

    def due(self, now: datetime | None = None) -> bool:
        cfg = self.config()
        if not cfg["enabled"] or self.running:
            return False
        now = now or datetime.now(timezone.utc)
        st = self.db.setting("droplists_state", rows=False) or {}
        if now.hour < cfg["hour_utc"]:
            return False
        if st.get("ran_on") != now.date().isoformat():
            return True
        # a list that could not be downloaded is tried again later the same day
        failed = not st.get("ok") or any(not s.get("ok") for s in st.get("sources") or [])
        return failed and st.get("tries", 1) < MAX_TRIES and bool(st.get("finished")) \
            and now - datetime.fromisoformat(st["finished"].replace("Z", "+00:00")) >= RETRY_AFTER

    # ---------------------------------------------------------------- the daily run
    @staticmethod
    def _address(url: str, now: datetime | None = None) -> str:
        """PendingDelete counts days in New York time. Late in its evening the names of the next day are the ones to come."""
        ny = (now or datetime.now(timezone.utc)) - timedelta(hours=5)
        return url.replace("{day}", "tomorrow" if ny.hour >= 20 else "today")

    async def read(self, url: str, parse, keep: float | None = None):
        """What `parse` makes of a list. keep: for the finders, which are fine with the copy the daily run downloaded."""
        now = datetime.now(timezone.utc)
        dated = "{day}" in url  # one download a day is welcome there, and "tomorrow" is the same list as "today" some hours later
        day = now - timedelta(hours=5) + timedelta(hours=4)  # New York, where from 20:00 on the next day's list counts (_address)
        async with Shelf.of(self.db).file(self._address(url, now), key=url.replace("{day}", day.date().isoformat()), fixed=dated, keep=keep or 0,
                                          strict=keep is None, waits=(), most=MAX_BYTES) as path:
            return await asyncio.to_thread(lambda: parse(path.read_bytes()))

    def _parse(self, raw: bytes) -> tuple[list[str], dict[str, tuple[str, int | None, str | None]]]:
        """(the names, what the list says about when they drop: day, place in that day's run, exact moment)"""
        get_ready(len(raw))
        now = datetime.now(timezone.utc)
        if (found := parse_drop_order(raw, now)) is not None:
            if self.times:
                self.times.keep(raw)
            return clean(list(found))[0], {d: (day, place, None) for d, (day, place) in found.items()}
        if (dated := parse_dated(raw, now)) is not None:
            return clean(list(dated))[0], {d: (day, None, at) for d, (day, at) in dated.items()}
        return parse_list(raw), {}

    @staticmethod
    def _merge(lists: list[tuple[str, str, tuple]]) -> tuple[dict[str, tuple[str, str]], dict[str, tuple]]:
        """({name: (kind, list)}, {name: (day, place in the run, exact moment)}) of all lists together."""
        names: dict[str, tuple[str, str]] = {}
        order: dict[str, tuple[str, int | None, str | None]] = {}
        for title, kind, (got, when) in lists:
            for d, x in politely(when.items(), 2000):
                if x[1] or d not in order:  # the registry's own order says most
                    order[d] = x
            for d in politely(got, 2000):
                if d not in names or kind == "dropped":  # a name in both lists has dropped already
                    names[d] = (kind, title)
        return names, order

    @staticmethod
    def _facts(names: dict[str, tuple[str, str]], order: dict[str, tuple]):
        """What the lists say about each name, for whole.py: dropped or about to, and when."""
        moments: dict[str, int] = {}

        def moment(d: str) -> int | None:
            day, _, at = order.get(d, (None, None, None))
            if names[d][0] != "expiring" or not (at or day):
                return None
            t = at or day
            if t not in moments:
                x = datetime.fromisoformat(t)
                moments[t] = int((x if x.tzinfo else x.replace(tzinfo=timezone.utc)).timestamp())
            return moments[t]
        return lambda part: {"kind": [int(names[d][0] == "expiring") for d in part], "ends": [moment(d) for d in part]}

    def _score(self, names: dict[str, tuple[str, str]], cfg: dict, order: dict[str, tuple]) -> dict:
        """The best `top` names of each deletion day, and as many from the lists that carry no day."""
        res = self.scores.score_bulk(list(names), keep=None if order else cfg["top"], min_score=cfg["min_score"],
                                     whole=WholeLists.of(self.db).making("drops", self._facts(names, order)))
        rows, kept, days, scores, wide = [], {}, {}, {}, []
        first = min((day for day, place, _ in order.values() if place), default=None)
        for day, *_ in order.values():
            days[day] = days.get(day, 0) + 1
        for r in res["rows"]:  # best first
            kind, source = names[r["domain"]]
            day, place, at = order.get(r["domain"], (None, None, None)) if kind == "expiring" else (None, None, None)
            group = (day, bool(place)) if place or at else (None, bool(day))  # .com and .net don't crowd out the other extensions, nor the other way round
            kept[group] = kept.get(group, 0) + 1
            if place:
                scores.setdefault(day, Counter())[r["score"]] += 1
            if kept[group] > cfg["top"]:
                if place and day == first and len(wide) < cfg["wider"]:
                    wide.append({**r, "kind": kind, "source": source, "status": "pending_delete", "drop_day": day, "drop_order": place})
                continue
            row = {**r, "kind": kind, "source": source, "status": "not checked"}
            if day:  # the registry's own deletion list, so the stage is known before we ask
                row.update(drop_day=day, drop_order=place, status="pending_delete", **({"drop_at": at} if at else {}))
            rows.append(row)
        return {"total": res["total"], "grades": res["grades"], "rows": rows, "days": dict(sorted(days.items())),
                "scores": scores, "wide": wide}

    @staticmethod
    def _soonest(rows: list[dict]) -> list[dict]:
        """Rows in the order they deserve registry lookups: free now or next to drop first, best first within each."""
        first = min((r["drop_day"] for r in rows if r.get("drop_day")), default="")
        return sorted(rows, key=lambda r: (max(r.get("drop_day") or "", first), -r["score"]))

    async def check(self, rows: list[dict], limit: int, say: bool = False) -> None:
        """Ask the registry about the best `limit` rows, a few at a time."""
        sem, rows, done = asyncio.Semaphore(4), rows[:limit], 0

        async def one(r):
            nonlocal done
            async with sem:
                if say:
                    self.progress = f"Asking the registry about the best {len(rows):,} names: {done:,} done…"
                done += 1
                try:
                    st = await self.rdap.lookup_any(r["domain"])
                    r["status"] = STAGE_STATUS.get(st.stage.value, "unknown")
                    dropping = st.stage.value in ("grace", "redemption", "pending_delete")  # a taken name has no drop day
                    r["drop"] = st.estimated_drop.isoformat() if dropping and st.estimated_drop else None
                except Exception as e:  # noqa: BLE001 - never call a name free when the lookup failed
                    r["status"], r["drop"] = "unknown", None
                    r["note"] = f"lookup failed: {e}"[:120]
                r["checked"] = now_iso()

        await asyncio.gather(*(one(r) for r in rows))
        # remember what the registry said about dropped names: how long they lie free, and how often a kind of
        # name is caught, feed later scores (history.enrich)
        from . import history
        await asyncio.to_thread(history.record, self.db, "drops", [{"domain": r["domain"], "status": r["status"]} for r in rows
                                                                   if r.get("kind") == "dropped" and r["status"] in ("available", "taken")])

    async def follow_up(self, limit: int = 150) -> int:
        """Ask the registry again about names that were free 3-14 days ago: were they caught? This is what the
        'catch rate of names like it' parameter learns from. A failed lookup is skipped, never counted."""
        from . import history
        names = await asyncio.to_thread(history.followup_due, self.db, limit=limit)
        sem = asyncio.Semaphore(4)
        got: list[dict] = []

        async def one(d):
            async with sem:
                try:
                    st = await self.rdap.lookup_any(d)
                except Exception:  # noqa: BLE001
                    return
                status = STAGE_STATUS.get(st.stage.value, "unknown")
                if status in ("available", "taken"):
                    got.append({"domain": d, "status": status})

        await asyncio.gather(*(one(d) for d in names))
        await asyncio.to_thread(history.record, self.db, history.FOLLOWUP, got)
        return len(got)

    async def _buy_free(self, rows: list[dict], cfg: dict) -> int:
        """Register the names that are free and reach your minimum, if you switched that on."""
        reg, bought = cfg["registrar"] or "dryrun", 0
        if cfg["auto_register"]:
            limit, use = self.auto_min(), Use(self.db)
            for r in rows:
                if r["kind"] == "dropped" and r["status"] == "available" and use.total(r) >= limit:
                    if why := Avoid(self.db).why_not(r["domain"]):
                        r["note"] = f"not bought: {why}"
                        self.db.decide(r["domain"], "skipped", why, r["score"])
                        continue
                    res = await self.register(r["domain"], reg, min_score=limit, manual=False)
                    r["status"] = res.get("status", r["status"])
                    bought += r["status"] == "secured"
        return bought

    async def _act(self, rows: list[dict], cfg: dict) -> tuple[int, int]:
        """Auto-register free names at or above the minimum; watch the best expiring ones."""
        reg, bought, watched = cfg["registrar"] or "dryrun", await self._buy_free(rows, cfg), 0
        if cfg["buy_dropping"]:
            watched += await asyncio.to_thread(self._buy_dropping, rows, cfg, reg)
        if cfg["watch_expiring"]:
            # names of later days wait for their own day's run, so the watcher only follows what drops next
            first = min((r["drop_day"] for r in rows if r.get("drop_day")), default="")
            names = [r["domain"] for r in rows if r["kind"] == "expiring" and r["score"] >= cfg["watch_min"]
                     and (r.get("drop_day") or "") <= first
                     and r["status"] not in ("taken", "available")]
            have = {w["domain"] for w in self.db.q("SELECT domain FROM watches")}
            names = [d for d in names if d not in have]  # never change a watch you set up yourself
            if names:
                watched += await asyncio.to_thread(self.watcher.add, names, 60, reg, "notify")
        return bought, watched

    async def register(self, domain: str, registrar: str, min_score: float | None = 0, manual: bool = True, **seen) -> dict:
        """Register a free name now through Auto-register, so every attempt is logged and emailed like the rest.

        manual is your own click, from whatever list (Watcher.buy). The daily run passes your auto-register minimum."""
        if manual:
            res = await self.watcher.buy(domain, registrar, **seen)
        else:
            self.watcher.add([domain], 60, registrar, mode="auto", auto_window=False, min_score=min_score)
            w = self.db.one("SELECT id FROM watches WHERE domain=?", (domain.lower(),))
            if not w:
                return {"ok": False, "status": "unknown", "message": "not a domain name"}
            await self.watcher.check(w["id"])
            w = self.db.one("SELECT status, note FROM watches WHERE id=?", (w["id"],))
            res = {"ok": w["status"] == "secured", "status": w["status"], "message": w["note"] or ""}
        if res["status"] != "unknown":
            await asyncio.to_thread(self._mark, domain.lower(), res["status"])
        return res

    def _mark(self, domain: str, status: str) -> None:
        if self.running:
            self._clicked[domain] = status
        for r in self.making.get("rows") or []:
            if r["domain"] == domain:
                r["status"] = status
        self._update({domain: {"status": status}})

    def _edit(self, change) -> None:
        """Change the saved list. Somebody else may have done so since you read it, so it is read again here."""
        with self._saving:
            st = self.db.setting("droplists_state") or {}
            if change(st) is not False:
                self.db.set_setting("droplists_state", st)

    def _update(self, by: dict[str, dict]) -> None:
        def change(st):
            hit = [r for r in st.get("rows") or [] if r["domain"] in by]
            for r in hit:
                r.update(by[r["domain"]])
            return bool(hit)
        self._edit(change)

    async def recheck(self, domains: list[str]) -> list[dict]:
        want, making = set(domains), self.making.get("rows")
        rows = [r for r in making or (await asyncio.to_thread(self.db.setting, "droplists_state") or {}).get("rows") or [] if r["domain"] in want]
        await self.check(rows, len(rows))
        await asyncio.to_thread(self._update, {r["domain"]: r for r in rows})
        await asyncio.to_thread(known.remember, self.db, *((r["domain"], r["status"], r.get("drop")) for r in rows))
        return rows

    async def run(self, imported: tuple[bytes, str, str] | None = None) -> dict:
        """Download every enabled list (or use the imported one), score, show, check, act, report."""
        if self.running or self.sweeping:
            return {"ok": False, "message": "already running"}
        self.running = True
        try:
            return await self._run(imported)
        finally:
            self.running, self.progress, self.making, self._clicked = False, "", {}, {}

    async def bring(self, raw: bytes) -> dict | None:
        """NameBio's drop order as a file you downloaded yourself, for a day on which NameBio refuses the app. It takes the
        place of the download, and the lists are read again with it (reread). Returns {"names", "days"}, or None when
        that list isn't among yours."""
        if len(raw) > MAX_BYTES:
            raise ValueError(f"the list is over {MAX_BYTES >> 20} MB")
        found = await asyncio.to_thread(parse_drop_order, raw, datetime.now(timezone.utc))
        if found is None:
            raise ValueError("this is not NameBio's Verisign file: its first line should be DOMAIN:EXPIRES_DATE")
        if not any(s["url"] == DROP_ORDER_URL and s.get("enabled", True) for s in self.config()["sources"]):
            return None
        await Shelf.of(self.db).give(DROP_ORDER_URL, raw)
        return {"names": len(found), "days": sorted({day for day, _ in found.values()})}

    async def reread(self) -> None:
        """Run with the file you brought, once the run that is going on is over."""
        if self._brought:
            return
        self._brought = True
        try:
            while self.running or self.sweeping:
                await asyncio.sleep(0.5)
        finally:
            self._brought = False
        await self.run()

    async def _read_all(self, cfg: dict, imported: tuple[bytes, str, str] | None) -> tuple[list, list[dict]]:
        """([(list, kind, what it holds)], what to report about each list)"""
        if imported:
            raw, kind, title = imported
            todo, got = [(title, kind, "")], [await asyncio.to_thread(self._parse, raw)]
        else:
            use = [s for s in cfg["sources"] if s.get("enabled", True)]
            self.progress = f"Downloading and reading {len(use)} lists…"
            todo = [(s["name"], s["kind"], s["url"]) for s in use]
            got = await asyncio.gather(*(self.read(s["url"], self._parse) for s in use), return_exceptions=True)
        lists, report = [], []
        for (title, kind, url), x in zip(todo, got):
            if isinstance(x, Exception):  # one broken source must not stop the others
                report.append({"name": title, "ok": False, "message": f"{type(x).__name__}: {x}"[:200],
                               "bring": url == DROP_ORDER_URL})  # one you can bring yourself
            elif isinstance(x, BaseException):
                raise x
            else:
                lists.append((title, kind, x))
                report.append({"name": title, "ok": True, "names": len(x[0]), "kind": kind})
        return lists, report

    async def _count(self, rows: list[dict], wide: list[dict], cfg: dict) -> list[dict]:
        """Count the other extensions the names are registered in. Returns names that score too low for the list, but
        that others use. Side by side: the precise count waits for slow registries, the other two only ask name servers."""
        client, best = asker(self.rdap), spread(rows)[:cfg["tld_top"]]  # the best of every drop day, not only the next
        precise = {r["domain"] for r in best}
        self.progress = "Counting the other extensions these names are registered in…"
        _, _, hidden = await asyncio.gather(count_rows(self.rdap, best, len(best)),
                                            quick_rows(client, [r for r in rows if r["domain"] not in precise]),  # a quick look at all the others
                                            overlooked(client, wide))
        return hidden

    async def _run(self, imported: tuple[bytes, str, str] | None) -> dict:
        cfg = self.config()
        before = await asyncio.to_thread(self.db.setting, "droplists_state") or {}
        today = datetime.now(timezone.utc).date().isoformat()
        again = before.get("ran_on") == today
        state = {"ran_on": today, "started": now_iso(), "tries": before.get("tries", 1) + 1 if again else 1}
        if imported:  # a file you import is not the day's download
            state.update(ran_on=before.get("ran_on"), tries=before.get("tries", 1))
        try:
            lists, report = await self._read_all(cfg, imported)
            state["sources"] = report  # also when none of them could be read
            names, order = await asyncio.to_thread(self._merge, lists)
            if not names:
                raise ValueError("no names in any list" + ("" if imported else ": check the sources"))
            self.progress = f"Scoring {len(names):,} names…"
            res = await asyncio.to_thread(self._score, names, cfg, order)
            rows = res["rows"]
            carry(before.get("rows") or [], rows)
            # You see the names from here on. The app itself buys, watches and reports only when all is known about them.
            result = {"total": res["total"], "grades": res["grades"], "days": res["days"], "sources": report, "rows": rows,
                      "imported": imported[2] if imported else None, "auto_min": self.auto_min(), "message": ""}
            have = {r["domain"] for r in rows}
            self.making = {**result, "still": [] if imported else [r for r in self._left(before) if r["domain"] not in have]}
            if self.times:
                await asyncio.to_thread(lambda: self.times.note({d: x[2] for d, x in politely(order.items(), 5000) if x[2]}, have))
            soonest = self._soonest(rows)
            await self.check(soonest, cfg["check_top"], say=True)
            # other extensions of the same name: free and expiring names only, the rest are someone else's
            if cfg["tld_top"]:
                mine = [r for r in soonest if r["status"] not in ("taken", "unknown")]
                rows += [{**r, "hidden": True} for r in await self._count(mine, res["wide"], cfg)]
            await asyncio.to_thread(Use(self.db).save, rows)
            if not imported:
                rows += await self._still_left(before, rows)
                self.making["still"] = []
            for r in rows:  # what you bought while this was going on
                if self._clicked.get(r["domain"]) == "secured":
                    r["status"] = "secured"
            self.progress = "Finishing…"
            bought, watched = await self._act(rows, cfg)
            followed = await self.follow_up()
            if not imported:
                await asyncio.to_thread(Minimum(self.db).record, today, rows, cfg["min_score"], res["scores"])
                if self.results:
                    await asyncio.to_thread(self.results.note_skipped, rows)
            free = [r for r in rows if r["kind"] == "dropped" and r["status"] == "available"]
            state.update(ok=True, finished=now_iso(), **result, kept=len(rows), free=len(free), bought=bought, watched=watched, followed=followed)
            if cfg["email"] and rows and (imported or not again or not before.get("ok")):  # a retry does not mail twice
                await self.notifier.send("daily_list", *self._email(state, cfg))
            log.info("daily drops: scored %s names, kept %s, %s free to register", res["total"], len(rows), len(free))
        except Exception as e:  # noqa: BLE001 - shown in the app; tomorrow's run or Run now tries again
            log.exception("daily drops failed")
            old = await asyncio.to_thread(self.db.setting, "droplists_state") or {}
            state.update(ok=False, finished=now_iso(), message=f"{type(e).__name__}: {e}"[:300],
                         rows=old.get("rows", []), total=old.get("total"), grades=old.get("grades"),
                         days=old.get("days"))
        await asyncio.to_thread(self._replace, state)
        return {"ok": state["ok"], "message": state.get("message", "")}

    def _replace(self, state: dict) -> None:
        with self._saving:
            self.db.set_setting("droplists_state", state)

    @staticmethod
    def _email(state: dict, cfg: dict) -> tuple[str, str]:
        rows = state["rows"]
        free = [r for r in rows if r["kind"] == "dropped" and r["status"] == "available"]
        soon = [r for r in rows if r["kind"] == "expiring" and r["status"] not in ("taken", "available")]
        lines = [f"{len(free)} names scoring {cfg['min_score']}+ are free to register right now "
                 f"(of {state['total']:,} names on today's lists).", ""]
        lines += [f"{r['score']:>3} {r['grade']:<2}  {r['domain']}" + _bonus_note(r) for r in free[:100]]
        if len(free) > 100:
            lines.append(f"... and {len(free) - 100} more in the app.")
        if state.get("bought"):
            lines += ["", f"{state['bought']} scored {state.get('auto_min', 95):g}+ and were registered for you."]
        by_day: dict[str, list[dict]] = {}
        for r in soon:
            by_day.setdefault(r.get("drop_day") or (r.get("drop") or "")[:10], []).append(r)
        for day in sorted(by_day, key=lambda d: d or "9"):
            lines += ["", f"Dropping {datetime.fromisoformat(day):%a %d %b %Y}:" if day
                      else "Expiring, drop day not known yet:"]
            lines += [f"{r['score']:>3} {r['grade']:<2}  {r['domain']}" for r in by_day[day][:20]]
        if state.get("watched"):
            lines += ["", f"{state['watched']} expiring names were added to Auto-register to email you when they drop."]
        lines += ["", "Free names can be taken by anyone at any moment: register the ones you want soon."]
        return f"Daily drops: {len(free)} good names free to register", "\n".join(lines)

    # ---------------------------------------------------------------- after the drop
    @staticmethod
    def _left(before: dict) -> list[dict]:
        since = (datetime.now(timezone.utc) - timedelta(days=3)).date().isoformat()
        return [r for r in before.get("rows") or [] if r.get("left") and (r.get("dropped_on") or "") >= since
                and r["status"] in ("available", "unknown")]

    async def _still_left(self, before: dict, rows: list[dict]) -> list[dict]:
        """Good names found free after the last few drops stay on the list for three days, if they still are."""
        since = (datetime.now(timezone.utc) - timedelta(days=3)).date().isoformat()
        old = {r["domain"]: r for r in self._left(before)}
        for r in rows:  # a second run on the same day has them in the registry's list again
            if o := old.pop(r["domain"], None):
                r.pop("drop_day", None)
                r.update(kind="dropped", left=True, dropped_on=o["dropped_on"])
        # names that dropped after the last look, such as .org in the evening
        now, have = datetime.now(timezone.utc).isoformat(), {r["domain"] for r in rows}
        for r in before.get("rows") or []:
            if r.get("drop_at") and since <= r["drop_at"] < now and r["domain"] not in have and not r.get("left") \
                    and r["status"] not in ("taken", "secured"):
                old[r["domain"]] = {**{k: v for k, v in r.items() if k not in ("drop_day", "drop_at")}, "kind": "dropped", "left": True,
                                    "dropped_on": r["drop_at"][:10]}
        old = list(old.values())
        await self.check(old, len(old))
        return [r for r in old if r["status"] in ("available", "unknown")]

    def due_after(self, now: datetime | None = None) -> bool:
        """The day's .com run is over and nobody has looked at what it left."""
        cfg, now = self.config(), now or datetime.now(timezone.utc)
        day = now.date().isoformat()
        if not cfg["after_drop"] or not cfg["enabled"] or self.running or self.sweeping or now.hour < cfg["after_hour"] or self.db.setting("droplists_after") == day:
            return False
        st = self.db.setting("droplists_state") or {}
        return st.get("after_on") != day and any(r.get("drop_day") == day for r in st.get("rows") or [])

    async def after_drop(self, now: datetime | None = None) -> dict:
        """Ask the registry about today's best names once the run is over. The free ones cost the normal price, no race."""
        if self.running or self.sweeping:
            return {"ok": False, "message": "already running"}
        self.sweeping = True
        try:
            day = (now or datetime.now(timezone.utc)).date().isoformat()
            cfg, use = self.config(), Use(self.db)
            st = await asyncio.to_thread(self.db.setting, "droplists_state") or {}
            until = ((now or datetime.now(timezone.utc)) - timedelta(minutes=10)).isoformat()
            rows = sorted((r for r in st.get("rows") or [] if r.get("drop_day") == day and (r.get("drop_at") or "") <= until and r["status"] not in ("taken", "secured", "available")),
                          key=lambda r: -use.total(r))
            await self.check(rows, len(rows))
            missed = [r for r in rows if r["status"] == "unknown"]
            await self.check(missed, len(missed))
            left = [r for r in rows if r["status"] == "available"]
            for r in left:
                r.update(kind="dropped", left=True, dropped_on=r.pop("drop_day"))
            done = {r["domain"]: r for r in rows}  # you may have clicked meanwhile
            await asyncio.to_thread(self._edit, lambda st: st.update(
                rows=[done[r["domain"]] if r["domain"] in done and r["status"] != "secured" else r for r in st.get("rows") or []]))
            bought = await self._buy_free(left, cfg)
            after = {"day": day, "at": now_iso(), "asked": len(rows), "left": len(left), "bought": bought,
                     "taken": sum(r["status"] == "taken" for r in rows)}
            await asyncio.to_thread(self._edit, lambda st: st.update(after=after))
            self.db.set_setting("droplists_after", day)
            good = [r for r in left if r["status"] == "available" and (use.total(r) >= cfg["after_min"] or r.get("hidden"))]
            if good:
                await self.notifier.send("available", *self._after_text(good, use))
            log.info("after the drop: %s names asked, %s still free", len(rows), len(left))
            return {"ok": True, "left": len(left), "good": len(good), "bought": bought}
        finally:
            self.sweeping = False

    @staticmethod
    def _after_text(good: list[dict], use: Use) -> tuple[str, str]:
        lines = [f"{use.total(r):g} {r['domain']}" + (f", also taken in {r['tlds']} other extension{'s' * (r['tlds'] != 1)}" if r.get("tlds") else "")
                 for r in good[:25]]
        if len(good) > 25:
            lines.append(f"and {len(good) - 25} more under Daily drops.")
        n = len(good)
        return (f"{n} good {'name is' if n == 1 else 'names are'} still free after today's drop",
                "\n".join([*lines, "", "Nobody caught them, so they cost the normal price. Open Daily drops, Left after the drop."]))

    async def loop(self) -> None:
        while True:
            try:
                # names on the list may drop at noon, so in the hours before that it never waits for a race
                if self.due() and (9 <= datetime.now(timezone.utc).hour <= 12 or not self.hold()):
                    await self.run()
                if await asyncio.to_thread(self.due_after):
                    await self.after_drop()
            except Exception:  # noqa: BLE001
                log.exception("daily drops loop failed")
            await asyncio.sleep(60)
