"""Who might want to buy a name: whoever already runs a website on the same name with another extension.

Each site's front page is opened once, like a browser would. Nothing is sent to anyone: writing to them is up to you.
The names that matter most to you are looked up ahead, a few every minute, so the answer is there when you open one.
"""
from __future__ import annotations

import asyncio
import html
import ipaddress
import json
import logging
import re
import socket
from datetime import timedelta
from typing import Callable
from urllib.parse import urljoin, urlsplit

import httpx

from .clock import utcnow
from .db import DB, now_iso
from .rivals import Use
from .scoring.engine import split_domain

log = logging.getLogger("dropcatch.buyers")
KEEP = 14          # days an answer is good for
A_DAY = 100        # names looked up by themselves
LIST_FROM = 70     # score from which the names of today's lists are looked up ahead
FIRST, PAUSE, REST = 120, 15, 300  # seconds: after the start, between two names, when there is nothing to do
MOST = 20          # sites opened for one name
BYTES = 200_000
FOR_SALE = re.compile(r"(domain|name|website|url)[^.<]{0,40}\b(is|may be|might be)\b[^.<]{0,12}\bfor sale\b|buy this domain|make (an|your) offer|domain (is )?available for purchase|"
                      r"purchase this domain|get this domain|this domain name has been registered with|is for sale\b", re.I)
SALE_HOSTS = ("hugedomains.com", "dan.com", "afternic.com", "sedo.com", "sedoparking.com", "atom.com", "squadhelp.com", "bodis.com", "parkingcrew.net",
              "above.com", "undeveloped.com", "brandbucket.com", "efty.com", "domainmarket.com", "buydomains.com", "godaddy.com", "namebio.com", "spaceship.com",
              "dynadot.com", "sav.com", "saw.com", "parklogic.com", "domaineasy.com")
EMPTY = re.compile(r"coming soon|under construction|welcome to nginx|apache2? .{0,20}default page|default web ?site page|index of /|parked (domain|free)|"
                   r"domain (is )?parked|future home of|account suspended|site not found|just another wordpress site|window\.location\.href=\"/lander\"", re.I)
TITLE, TAG = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S), re.compile(r"<(script|style)\b.*?</\1>|<[^>]+>", re.I | re.S)


async def public(host: str) -> bool:
    """Only the open internet: a name pointing at your own network is not a buyer."""
    try:
        got = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False
    return bool(got) and all(ipaddress.ip_address(g[4][0].split("%")[0]).is_global for g in got)


def judge(name: str, url: str, status: int, page: str) -> dict:
    """What a front page says about its owner: {"kind": site|moved|sale|empty, "title", "to"}."""
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    title = html.unescape(" ".join((m[1] if (m := TITLE.search(page)) else "").split()))[:120]
    text = " ".join(html.unescape(TAG.sub(" ", page)).split())
    away = host != name and not host.endswith("." + name)
    if away and any(host == h or host.endswith("." + h) for h in SALE_HOSTS) or FOR_SALE.search(title) or FOR_SALE.search(text[:3000]) and len(text) < 6000:
        return {"kind": "sale", "title": title, "to": host if away else None}
    if status >= 400 and status not in (401, 403, 429) or EMPTY.search(title) or len(text) < 3000 and EMPTY.search(page) \
            or status < 400 and len(text) < 60 and not title:
        return {"kind": "empty", "title": title, "to": None}
    if away:
        return {"kind": "moved", "title": title, "to": host}
    return {"kind": "site", "title": title, "to": None}


async def visit(client: httpx.AsyncClient, name: str, most: int = BYTES) -> dict:
    url = f"https://{name}/"
    for _ in range(6):
        if not await public(urlsplit(url).hostname or ""):
            return {"domain": name, "kind": "none", "title": "", "to": None}
        try:
            async with client.stream("GET", url) as r:
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    if urlsplit(url).scheme not in ("http", "https"):
                        break
                    continue
                buf = bytearray()
                async for part in r.aiter_bytes():
                    buf += part
                    if len(buf) > most:
                        break
                return {"domain": name, **judge(name, url, r.status_code, buf.decode(r.encoding or "utf-8", "replace"))}
        except (httpx.HTTPError, httpx.InvalidURL, LookupError, UnicodeError):
            if url == f"https://{name}/":
                url = f"http://{name}/"  # an old site without a certificate is still a site
                continue
            break
    return {"domain": name, "kind": "none", "title": "", "to": None}


RANK = {"site": 0, "moved": 1, "sale": 2, "empty": 3, "none": 4}


class Buyers:
    def __init__(self, db: DB, count, client: httpx.AsyncClient | None = None, listed: Callable[[], list[dict]] = list, busy: Callable[[], bool] = lambda: False):
        self.db, self.count, self.client = db, count, client  # count(domain) -> the extensions it is taken in
        self.listed, self.busy = listed, busy  # the names of today's lists; whether a race is on or close
        self._now: dict[str, asyncio.Task] = {}  # the names being looked up
        self._failed: set[str] = set()

    def on(self) -> bool:
        return bool(self.db.setting("buyers").get("auto", True))

    def known(self, domain: str) -> dict | None:
        r = self.db.one("SELECT rows, at FROM buyers WHERE domain=? AND at > ?", (domain, (utcnow() - timedelta(days=KEEP)).isoformat()))
        return {"rows": json.loads(r["rows"]), "at": r["at"]} if r else None

    # ---------------------------------------------------------------- ahead of you
    def due(self) -> list[tuple[str, list[str] | None]]:
        """The names to look up next, with the extensions they are taken in where a list has counted them already: the
        ones you starred, watch or own, then the best of today's lists."""
        now = utcnow()
        done = {r["domain"] for r in self.db.q("SELECT domain FROM buyers WHERE at > ?", ((now - timedelta(days=KEEP)).isoformat(),))} | self._failed
        left = A_DAY - self.db.one("SELECT COUNT(*) n FROM buyers WHERE at > ?", ((now - timedelta(days=1)).isoformat(),))["n"]
        if left <= 0:
            return []
        out: dict[str, list[str] | None] = {r["domain"]: None for r in self.db.q(
            "SELECT domain FROM (SELECT domain, 0 k, added_at at FROM shortlist UNION ALL SELECT domain, 1, '' FROM watches WHERE status NOT IN ('secured', 'lost', 'taken') "
            "UNION ALL SELECT domain, 2, '' FROM portfolio WHERE status='owned') ORDER BY k, at DESC") if r["domain"] not in done}
        if len(out) < left:
            hidden = {r["domain"] for r in self.db.q("SELECT domain FROM rejected")}
            for r in sorted(self.listed(), key=lambda r: -(r.get("score") or 0)):
                if (r.get("score") or 0) < LIST_FROM or len(out) >= left:
                    break
                d = r["domain"]
                if d not in done and d not in hidden and d not in out and r.get("status") != "taken":
                    out[d] = None if r.get("quick") else r.get("all_list")
        return list(out.items())[:left]

    async def loop(self) -> None:
        await asyncio.sleep(FIRST)
        while True:
            pause = REST
            try:
                # without a connection every site would seem to be gone
                if self.on() and not self.busy() and (names := await asyncio.to_thread(self.due)) and await public("example.com"):
                    pause, (domain, exts) = PAUSE, names[0]
                    try:
                        await self.look(domain, exts)
                    except Exception as e:  # noqa: BLE001 - the next name may work
                        self._failed.add(domain)  # until the app starts again
                        log.info("no answer about %s: %s", domain, e)
                    self.db.x("DELETE FROM buyers WHERE at < ?", ((utcnow() - timedelta(days=4 * KEEP)).isoformat(),))
            except Exception:  # noqa: BLE001 - tried again at the next turn
                log.exception("could not look for buyers")
            await asyncio.sleep(pause)

    async def look(self, domain: str, exts: list[str] | None = None) -> dict:
        """exts: the extensions the name is taken in, when they are known. Asked twice at the same time, it is done once."""
        task = self._now.get(domain)
        if task is None:
            task = self._now[domain] = asyncio.create_task(self._look(domain, exts))
            task.add_done_callback(lambda _: self._now.pop(domain, None))
        return await asyncio.shield(task)

    async def _look(self, domain: str, exts: list[str] | None) -> dict:
        sld, tld = split_domain(domain)
        if exts is None:
            exts = await self.count(domain)
            Use(self.db).save([{"domain": domain, "all_list": exts}])
        names = [f"{sld}.{t}" for t in dict.fromkeys(["com", *exts] if tld != "com" and "com" in exts else exts) if t != tld][:MOST]
        client = self.client or httpx.AsyncClient(timeout=httpx.Timeout(8), headers={"User-Agent": "Mozilla/5.0 (compatible; DropCatch)"})
        sem = asyncio.Semaphore(6)

        async def one(n):
            async with sem:
                try:
                    return await asyncio.wait_for(visit(client, n), 25)
                except asyncio.TimeoutError:
                    return {"domain": n, "kind": "none", "title": "", "to": None}
        try:
            rows = sorted(await asyncio.gather(*(one(n) for n in names)), key=lambda r: RANK[r["kind"]])
        finally:
            if self.client is None:
                await client.aclose()
        self.db.x("INSERT INTO buyers(domain, rows, at) VALUES (?,?,?) ON CONFLICT(domain) DO UPDATE SET rows=excluded.rows, at=excluded.at",
                  (domain, json.dumps(rows), now_iso()))
        return self.known(domain)
