"""What a name was used for before, from the Internet Archive's Wayback Machine.

One question gives the months in which the archive saw a page; a few of those pages, spread over the years, are then read
for adult, gambling, pharmacy and other spam use. Only when you press the button, slowly, and the answer is kept.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
import time
from datetime import timedelta

import httpx

from .avoid import TOPICS
from .buyers import TAG, TITLE, judge
from .clock import utcnow
from .db import DB, now_iso

CDX = "https://web.archive.org/cdx/search/cdx"
PAGE = "https://web.archive.org/web/{ts}id_/{url}"
KEEP = 90          # days
READ = 5           # pages opened for one name
GAP = 2.5          # seconds between questions: the archive blocks faster callers
BYTES = 300_000
_ASIAN_BETS = ("博彩", "赌场", "彩票", "娱乐城", "体育投注", "百家乐", "カジノ", "카지노", "바카라")
_WORDS = {
    "adult": TOPICS["adult"][2] | {"porn", "xxx", "escorts", "escort", "hentai", "camgirls"},
    "gambling": TOPICS["gambling"][2] | {"judi", "togel", "sbobet", "slot", "slots", "casino", "casinos", "bandarq", "gacor", "betting"},
    "pharmacy": {"viagra", "cialis", "levitra", "tramadol", "xanax", "phentermine", "pharmacy", "pills"},
    "spam": {"replica", "replicas", "payday", "backlinks", "counterfeit", "ugg", "vuitton", "jerseys"},
}
LABEL = {"adult": "Adult content", "gambling": "Gambling", "pharmacy": "Pill shop", "spam": "Fakes or link spam"}
# ordinary words that only mean something when there are many of them
MILD = {"pharmacy", "pills", "slot", "slots", "betting", "jerseys", "payday", "backlinks", "sexy", "strip"}


def read(name: str, page: str) -> dict:
    """What one archived page shows: {"kind": site|sale|empty|adult|gambling|pharmacy|spam, "title", "words"}."""
    title = html.unescape(" ".join((m[1] if (m := TITLE.search(page)) else "").split()))[:140]
    text = html.unescape(TAG.sub(" ", page)).lower()
    words = re.findall(r"[a-z]+", text)
    head = set(re.findall(r"[a-z]+", title.lower()))
    best, hits = None, []
    for topic, bad in _WORDS.items():
        got = [w for w in words if w in bad]
        strong = [w for w in got if w not in MILD]
        if topic == "gambling":
            strong += [w for w in _ASIAN_BETS if w in text for _ in range(2)]
        if (len(strong) >= 3 or strong and head & bad - MILD or len(got) >= 12) and len(strong) + len(got) > len(hits):
            best, hits = topic, strong + got
    if best:
        return {"kind": best, "title": title, "words": list(dict.fromkeys(hits))[:5]}
    return {"kind": judge(name, f"https://{name}/", 200, page)["kind"], "title": title, "words": []}


def pick(rows: list[list[str]], most: int = READ) -> list[list[str]]:
    """The first and last page and some between, never two with the same content."""
    seen, out = set(), []
    for r in rows:
        if r[2] not in seen:
            seen.add(r[2])
            out.append(r)
    if len(out) <= most:
        return out
    return [out[round(i * (len(out) - 1) / (most - 1))] for i in range(most)]


class PastUse:
    def __init__(self, db: DB, client: httpx.AsyncClient | None = None):
        self.db, self.client = db, client
        self._last, self._lock = 0.0, asyncio.Lock()

    def known(self, domain: str) -> dict | None:
        r = self.db.one("SELECT data, at FROM past_use WHERE domain=? AND at > ?", (domain, (utcnow() - timedelta(days=KEEP)).isoformat()))
        return {**json.loads(r["data"]), "at": r["at"]} if r else None

    async def _get(self, c: httpx.AsyncClient, url: str, params=None) -> httpx.Response:
        await asyncio.sleep(max(0.0, self._last + GAP - time.monotonic()))
        try:
            r = await c.get(url, params=params)
        finally:
            self._last = time.monotonic()
        if r.status_code in (429, 503):
            raise ValueError("the Wayback Machine is busy: try again in a few minutes")
        return r

    async def look(self, domain: str) -> dict:
        async with self._lock:  # one name at a time
            if got := self.known(domain):
                return got
            c = self.client or httpx.AsyncClient(timeout=httpx.Timeout(40), follow_redirects=True, headers={"User-Agent": "DropCatch"})
            try:
                r = await self._get(c, CDX, {"url": domain, "output": "json", "fl": "timestamp,original,digest", "filter": ["statuscode:200", "mimetype:text/html"],
                                             "collapse": "timestamp:6", "limit": 400})
                if r.status_code != 200:
                    raise ValueError(f"the Wayback Machine answered HTTP {r.status_code}")
                rows = (r.json() if r.text.strip() else [])[1:]
                pages = []
                for ts, url, _ in pick(rows):
                    try:
                        p = await self._get(c, PAGE.format(ts=ts, url=url))
                    except httpx.HTTPError:
                        continue
                    if p.status_code == 200:
                        pages.append({"at": f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}", "link": f"https://web.archive.org/web/{ts}/{url}", **read(domain, p.text[:BYTES])})
            except httpx.HTTPError as e:
                raise ValueError(f"the Wayback Machine didn't answer ({type(e).__name__})") from e
            finally:
                if self.client is None:
                    await c.aclose()
            years = sorted({x[0][:4] for x in rows})
            flags = [k for k in LABEL if any(p["kind"] == k for p in pages)]
            data = {"months": len(rows), "first": years[0] if years else None, "last": years[-1] if years else None, "years": len(years),
                    "pages": pages, "flags": flags, "labels": [LABEL[f] for f in flags]}
            self.db.x("INSERT INTO past_use(domain, data, at) VALUES (?,?,?) ON CONFLICT(domain) DO UPDATE SET data=excluded.data, at=excluded.at",
                      (domain, json.dumps(data), now_iso()))
            return self.known(domain)
