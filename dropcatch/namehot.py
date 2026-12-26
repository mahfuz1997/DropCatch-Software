"""NameHot's sales, read every day: https://namehot.com

NameHot collects domain sales from sellers' posts, marketplaces and auctions, and says for each who reported it and how sure
its price is. Programs may read its public pages (robots.txt). Its llms.txt adds: the pages and the feed, never /api/; name
NameHot and link to the page of the sale; keep "reported" or "last observed" beside a price; don't publish the collection
again. So what is read stays in your own database, and wherever a sale of theirs is shown, its link and that word are too.

1. Every three hours: the feed, with the 50 newest sales.
2. Once a day: the newest 100 of twelve lists. Together they reach back two days or more, so a day with the app closed for
   most of it loses nothing.
3. When NameHot has made its pages with all sales of an extension anew, about once a week: those pages. The first time that
   brings every sale since June 2026, later what was missed while the app was closed for longer.

One page every two seconds and none while a race is near. robots.txt is asked again each day, and a "no" from the site ends
the visit until the next day. What happens to a sale, and that each counts once, is in salesreport.py.
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
import time
from datetime import timedelta
from urllib.parse import unquote
from urllib.robotparser import RobotFileParser

import httpx

from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .names import normalize
from .salesreport import HOT

log = logging.getLogger("dropcatch.namehot")

SITE, AGENT = "https://namehot.com/", "DropCatch"
FEED, INDEX = "feed.xml", "tld"
# Chosen by how many sales of the last three days they hold together: letters only, with digits, two words, one word, ...
LISTS = tuple(f"sales/{x}" for x in ("l", "l-com", "alnum", "2word", "word", "org", "n", "hyphen", "l-ai", "py", "net", "io"))
WORTH = 3       # sales an extension needs before its page is read: the others together have one sale in sixty
PAUSE = 2.0     # seconds between two pages
FIRST = 150     # seconds after the start: the app opens first
EVERY, AGAIN, REST = timedelta(hours=3), timedelta(hours=1), timedelta(hours=20)  # after a visit, after a failure, after a "no"
WEEK = timedelta(days=6)

_PRICE = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+(?:\.\d\d?)?|\d+(?:\.\d\d?)?)\s?([km])?\b", re.I)
_DAY = re.compile(r"\b20\d\d-\d\d-\d\d\b")
_SALE = re.compile(r"/sale/([^\"'?#<\s]+)")
_TAGS = re.compile(r"<[^>]*>")
_NOTE = re.compile(r"\s*[(（].*", re.S)  # "Alibaba Cloud (RMB 30,000)"
_NOWHERE = {"", "—", "-", "–", "unknown", "undisclosed", "bin", "n/a", "none"}
_LINK = re.compile(r"https?://(?:www\.)?([^/\"]+)/?([^/\"?]*)")
_KNOWN = {"namebio": "NameBio", "domainnamewire": "Domain Name Wire", "domainnamewire.com": "Domain Name Wire", "namebio.com": "NameBio"}


class Refused(Exception):
    """NameHot doesn't want to be read by programs just now."""


# ---------------------------------------------------------------- reading its pages
def _text(t: str | None) -> str:
    return " ".join(html.unescape(_TAGS.sub("", t or "")).split())


def _venue(t: str) -> str:
    t = _NOTE.sub("", _text(t))
    return "" if t.lower() in _NOWHERE else re.sub(r"(?i)^atom\.com$", "Atom", t)[:40]


def _who(t: str) -> str:
    """Who told NameHot: "@someone", or by the name the app knows them by."""
    t = _text(t).lstrip("@")
    return "" if t.lower() in _NOWHERE else _KNOWN.get(t.lower()) or (t if "." in t else "@" + t)[:40]


def _poster(link: str) -> str:
    """The same from the link to the original: x.com/someone/status/... or a page elsewhere."""
    m = _LINK.match(html.unescape(link))
    return _who(m.group(2) if m.group(1).lower() in ("x.com", "twitter.com") else m.group(1).lower()) if m else ""


def _sale(name: str | None, price: str, day: str, venue: str, level: str, reporter: str = "", sure: bool = True) -> dict | None:
    """One sale, or None: no price in dollars ("Six figures", £195), or something is missing. Its day is the one NameHot shows."""
    domain, p, d = normalize(unquote(name or "")), _PRICE.search(price), _DAY.search(day)
    if not domain or not p or not d:
        return None
    v = float(p.group(1).replace(",", "")) * {"k": 1e3, "m": 1e6}.get((p.group(2) or "").lower(), 1)
    if not 10 <= v < 1e9:
        return None
    return {"domain": domain, "price": v, "day": d.group(), "venue": _venue(venue), "level": level, "reporter": "" if level == "seen" else reporter, "sure": sure}


def feed(text: str) -> list[dict]:
    out = []
    for m in re.finditer(r"<item>(.*?)</item>", text, re.S):
        part = {k: html.unescape(v) for k, v in re.findall(r"<(title|link|description)>(.*?)</\1>", m.group(1), re.S)}
        about = dict(x.split(": ", 1) for x in part.get("description", "").split(" | ") if ": " in x)
        name = _SALE.search(part.get("link", ""))
        out.append(_sale(name and name.group(1), part.get("title", ""), about.get("Posted", ""), about.get("Platform", ""),
                         "seen" if "auction" in about.get("Type", "").lower() else "reported", _who(about.get("Source", ""))))
    return [x for x in out if x]


def newest(text: str) -> list[dict]:
    """A list with the newest sales of a kind. It doesn't say how sure a price is; an auction gives itself away."""
    out = []
    for m in re.finditer(r'<li class="ssr-list-item">(.*?)</li>', text, re.S):
        row = m.group(1)
        part = {k: v for k, v in re.findall(r'<\w+ class="(price|time|plat)"[^>]*>(.*?)</', row, re.S)}
        name, link = _SALE.search(row), re.search(r'class="src" href="([^"]+)"', row)
        link = link.group(1) if link else ""
        auction = "auction" in part.get("plat", "").lower() or "namecheap.com/market" in link
        out.append(_sale(name and name.group(1), part.get("price", ""), part.get("time", ""), part.get("plat", ""),
                         "seen" if auction else "reported", _poster(link), sure=False))
    return [x for x in out if x]


def every(text: str) -> list[dict]:
    """The page with all sales of an extension: domain, price, date, platform, seller, how sure, source."""
    out = []
    for m in re.finditer(r"<tr>\s*(<td.*?)</tr>", text, re.S):
        cells = re.split(r"</td>", m.group(1))
        if len(cells) < 7 or not (name := _SALE.search(cells[0])):
            continue
        sure = re.search(r"conf-(\w+)", cells[5])
        level = {"last_observed": "seen", "reported": "reported", "confirmed": "confirmed"}.get(sure.group(1) if sure else "", "")
        link = re.search(r'href="([^"]+)"', cells[6])
        out.append(_sale(name.group(1), cells[1], cells[2], cells[3], level, _who(cells[4]) or _poster(link.group(1) if link else ""), sure=bool(level)))
    return [x for x in out if x]


def extensions(text: str) -> list[str]:
    """The extensions with enough sales for a page of their own, from the overview."""
    return [unquote(t) for t, n in re.findall(r'href="/tld/([^"/]+)">[^<]*</a>\s*\(([\d,]+)', text) if int(n.replace(",", "")) >= WORTH]


# ---------------------------------------------------------------- the daily visit
class NameHotService:
    def __init__(self, db: DB, reports, transport: httpx.AsyncBaseTransport | None = None):
        self.db, self.reports, self.transport = db, reports, transport
        self.running, self.doing = False, ""
        self.hold = lambda: False  # set by the app: a race is on or near, so the visit waits a little
        self._last, self._asked_for, self._task = 0.0, False, None
        self._state: dict | None = None  # of the visit going on

    def on(self) -> bool:
        return bool(self.db.setting("namehot")["enabled"])

    def enable(self, on: bool) -> None:
        """Switched on, it reads at once. Switched off, a visit ends before the next page."""
        self.db.set_setting("namehot", {"enabled": bool(on)})
        if on:
            self.now()

    def clear(self) -> None:
        """Off, and nothing of NameHot stays."""
        self.db.set_setting("namehot", {"enabled": False})
        self._state = None  # a visit going on notes nothing any more
        self.reports.forget_hot()
        self.db.set_setting("namehot_state", {})

    def state(self) -> dict:
        st = self.db.setting("namehot_state")
        return {"enabled": self.on(), "running": self.running, "doing": self.doing, **{k: st.get(k) for k in ("ok", "message", "updated", "new")},
                **self.reports.hot(), "site": SITE}

    def due(self) -> bool:
        if self.running or not self.on():
            return False
        st = self.db.setting("namehot_state")
        tried = parse_dt(st.get("tried"))
        return not tried or utcnow() - tried >= (REST if st.get("refused") else EVERY if st.get("ok") else AGAIN)

    async def _get(self, c: httpx.AsyncClient, path: str, since: str | None = None) -> httpx.Response | None:
        """A page of the site; None when it hasn't changed since then, or is no longer there."""
        while not self._asked_for and self.hold():
            await asyncio.sleep(10)
        await asyncio.sleep(max(0.0, self._last + PAUSE - time.monotonic()))
        if not self.on():
            raise Refused("Switched off")
        try:
            r = await c.get(SITE + path, headers={"If-Modified-Since": since} if since else {})
        finally:
            self._last = time.monotonic()
        if r.status_code in (401, 403, 429):
            raise Refused(f"NameHot turned the app away ({r.status_code})")
        if r.status_code in (304, 404, 410):
            return None
        r.raise_for_status()
        return r

    async def _may(self, c: httpx.AsyncClient) -> None:
        r = await self._get(c, "robots.txt")
        rules = RobotFileParser()
        rules.parse(r.text.splitlines() if r else [])
        if not all(rules.can_fetch(AGENT, SITE + p) for p in (FEED, LISTS[0], INDEX)):
            raise Refused("NameHot's robots.txt asks programs to stay away")

    async def _keep(self, read, r: httpx.Response | None) -> int:
        return await asyncio.to_thread(lambda: self.reports.take(read(r.text))) if r else 0

    async def _all(self, c: httpx.AsyncClient, st: dict) -> int:
        """The pages with every sale of an extension, if they were made anew. What was read is noted at once: an app that is
        closed in between goes on where it stopped."""
        if not st.get("index") and (at := parse_dt(st.get("all"))) and utcnow() - at < WEEK:
            return 0  # the site doesn't say when they change
        index, n = await self._get(c, INDEX, st.get("index")), 0
        if not index:
            return 0
        pages, todo = dict(st.get("pages") or {}), extensions(index.text)
        for i, t in enumerate(todo, 1):
            self.doing = f"page {i} of {len(todo)}"
            r = await self._get(c, f"tld/{t}", pages.get(t))
            if r:
                n += await self._keep(every, r)
                pages[t] = r.headers.get("last-modified")
                self._note(st, pages=pages)
        self._note(st, index=index.headers.get("last-modified"), all=now_iso())
        return n

    def _note(self, st: dict, **new) -> None:
        st.update(new)
        if st is self._state:
            self.db.set_setting("namehot_state", st)

    async def update(self, asked_for: bool = False) -> None:
        """One visit. asked_for: you pressed the button, so it doesn't wait for races."""
        if self.running:
            return
        self.running, self._asked_for, today, n = True, asked_for, utcnow().date().isoformat(), 0
        st = self._state = {**self.db.setting("namehot_state"), "tried": utcnow().isoformat()}
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(40), follow_redirects=True, headers={"User-Agent": AGENT}, transport=self.transport) as c:
                if st.get("allowed") != today:
                    await self._may(c)
                    self._note(st, allowed=today)
                r = await self._get(c, FEED)
                if not r or not feed(r.text):
                    raise ValueError("its feed looks different from what the app knows. An update of the app may help")
                n += await self._keep(feed, r)
                if st.get("lists") != today:
                    for i, p in enumerate(LISTS, 1):
                        self.doing = f"list {i} of {len(LISTS)}"
                        n += await self._keep(newest, await self._get(c, p))
                    self._note(st, lists=today)
                n += await self._all(c, st)
            st.update(ok=True, refused=False, message="", updated=now_iso(), new=n)
        except Refused as e:
            st.update(ok=False, refused=self.on(), message=str(e))
        except Exception as e:  # noqa: BLE001 - shown in the app; tried again later
            log.warning("NameHot: %s: %s", type(e).__name__, e)
            st.update(ok=False, refused=False, message=str(e) if isinstance(e, ValueError) else "NameHot can't be reached at the moment")
        finally:
            self.running, self.doing = False, ""
        if st is not self._state:  # you removed its sales meanwhile: also those of the page it was reading
            return await asyncio.to_thread(self.reports.forget_hot)
        if n:
            await asyncio.to_thread(self.reports.settle)
            if st.get("taught") != today:  # once a day: every price is worked out again after it
                st["taught"] = today
                await asyncio.to_thread(self.reports.heard)
        self._note(st)

    def now(self) -> None:
        """Read it now, because you asked for it."""
        if not self.running:
            self._task = asyncio.get_running_loop().create_task(self.update(True))

    async def loop(self) -> None:
        await asyncio.sleep(FIRST)
        while True:
            try:
                if self.due() and not self.hold():
                    await self.update()
            except Exception:  # noqa: BLE001
                log.exception("NameHot's sales could not be read")
            await asyncio.sleep(60)
