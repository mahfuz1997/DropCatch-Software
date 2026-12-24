"""A quick count of the 50 most-used extensions a name is registered in, over DNS.

The precise count (tldcount.py) asks each registry and is slow by design: registries limit how fast they answer.
This one asks a public DNS resolver whether the name has nameservers in each extension: fast and without registry
limits, but approximate. A name registered without nameservers (on hold, about to be deleted) reads as free, and an
extension whose DNS answers for every name ("wildcard") is left out of the count for the run. A failed answer is
left out too, never counted as free or taken.
"""
from __future__ import annotations

import asyncio
import secrets
import ssl
import time

import httpx

from .scoring.engine import split_domain

# The 50 extensions with the most registrations where a name is registered directly under the extension.
TOP_TLDS = (
    "com", "net", "org", "info", "biz", "us", "co", "io", "ai", "app",
    "dev", "xyz", "online", "site", "store", "shop", "top", "tech", "me", "tv",
    "cc", "pro", "club", "live", "vip", "de", "uk", "nl", "eu", "fr",
    "it", "es", "ca", "au", "in", "ch", "be", "at", "se", "dk",
    "pl", "ru", "br", "mx", "jp", "cn", "nz", "ie", "pt", "cz",
)
# The dozen where other people's use of a name shows most; asked for every kept name.
QUICK_TLDS = ("net", "org", "info", "co", "io", "ai", "app", "de", "uk", "us", "shop", "online")
RESOLVERS = ("https://cloudflare-dns.com/dns-query", "https://dns.google/resolve")
CONCURRENCY = 48  # questions at once, whoever asks
NXDOMAIN, NOERROR = 3, 0
SILENT = 20.0  # seconds without a question before the connections are closed


class Lines:
    """Connections to the resolvers, each asking one question after the other. A daily list asks 50 at once, and httpx goes
    through all connections of a client several times for every request: with so many that took longer than the answers."""

    def __init__(self, ctx: ssl.SSLContext):
        self.ctx, self.free = ctx, []
        self.sem = asyncio.Semaphore(CONCURRENCY)
        self._used, self._closing = 0.0, None
        self._opening = asyncio.Lock()

    async def _open(self) -> httpx.AsyncClient:
        async with self._opening:  # one after the other: 50 at the same moment would hold up everything else
            await asyncio.sleep(0)
            return httpx.AsyncClient(verify=self.ctx, limits=httpx.Limits(max_connections=2, keepalive_expiry=SILENT))

    async def get(self, url: str, **kw) -> httpx.Response:
        line = self.free.pop() if self.free else await self._open()
        try:
            return await line.get(url, **kw)
        finally:
            self.free.append(line)
            self._used = time.monotonic()
            if self._closing is None:
                self._closing = asyncio.create_task(self._close())

    async def _close(self) -> None:
        while (left := self._used + SILENT - time.monotonic()) > 0:
            await asyncio.sleep(left)
        self._closing = None
        await self.aclose()

    async def aclose(self) -> None:
        if self._closing:
            self._closing.cancel()
            self._closing = None
        while self.free:
            await self.free.pop().aclose()


def asker(rdap) -> Lines | httpx.AsyncClient | None:
    """What the resolvers are asked through."""
    return getattr(rdap, "dns", None) or getattr(rdap, "_client", None)


async def _ask(client: Lines | httpx.AsyncClient, name: str) -> bool | None:
    """True: the name exists in DNS (registered), False: it does not (NXDOMAIN), None: no clear answer."""
    for url in RESOLVERS:
        try:
            r = await client.get(url, params={"name": name, "type": "NS"},
                                 headers={"accept": "application/dns-json"}, timeout=6)
            if r.status_code != 200:
                continue
            st = r.json().get("Status")
            if st == NXDOMAIN:
                return False
            if st == NOERROR:
                return True
        except (httpx.HTTPError, ValueError):
            continue
    return None


class DnsCounter:
    """One run's DNS count: works out once which extensions answer every name, then counts rows."""

    def __init__(self, client: Lines | httpx.AsyncClient, tlds: tuple[str, ...] = TOP_TLDS):
        self.client, self.tlds = client, tlds
        self.sem = getattr(client, "sem", None) or asyncio.Semaphore(CONCURRENCY)
        self.wildcard: set[str] | None = None

    async def _q(self, name: str) -> bool | None:
        async with self.sem:
            return await _ask(self.client, name)

    async def _wildcards(self) -> set[str]:
        if self.wildcard is None:
            junk = "zq" + secrets.token_hex(6) + "x"
            res = await asyncio.gather(*(self._q(f"{junk}.{t}") for t in self.tlds))
            # a made-up name that exists, or no clear answer: this extension can't be counted this run
            self.wildcard = {t for t, v in zip(self.tlds, res) if v is not False}
        return self.wildcard

    async def count(self, domain: str) -> dict:
        sld, tld = split_domain(domain)
        skip = await self._wildcards()
        others = [t for t in self.tlds if t != tld and t not in skip]
        res = dict(zip(others, await asyncio.gather(*(self._q(f"{sld}.{t}") for t in others))))
        taken = sorted((t for t, v in res.items() if v), key=self.tlds.index)
        return {"dns_tlds": len(taken), "dns_list": taken, "dns_checked": sum(v is not None for v in res.values()),
                "dns_of": len([t for t in self.tlds if t != tld]),
                "dns_answered": [t for t, v in res.items() if v is not None]}


async def quick_rows(client: Lines | httpx.AsyncClient | None, rows: list[dict]) -> int:
    """A first count over QUICK_TLDS for rows without any. Marked quick, so the precise count can still replace it."""
    from .tldcount import bonus
    todo = [r for r in rows if r.get("tlds") is None]
    if not todo or client is None:
        return 0
    counter = DnsCounter(client, QUICK_TLDS)
    try:
        await counter._wildcards()
    except Exception:  # noqa: BLE001
        return 0
    if len(counter.wildcard) == len(counter.tlds):
        return 0

    async def one(r):
        try:
            got = await counter.count(r["domain"])
        except Exception:  # noqa: BLE001
            return
        if got["dns_checked"] >= 8:  # too few answers: better no count than a wrong one
            r.update(tlds=got["dns_tlds"], all_list=got["dns_list"], all_checked=got["dns_checked"], all_of=got["dns_of"], tld_bonus=bonus(got["dns_list"]), quick=True)

    await asyncio.gather(*(one(r) for r in todo))
    return len(todo)


FIRST_TLDS = ("de", "net", "org")   # where most names used elsewhere show up


async def overlooked(client: Lines | httpx.AsyncClient | None, rows: list[dict], least: int = 2, top: int = 100) -> list[dict]:
    """Names that score too low for the list but are registered in several extensions. Asks three first, the rest on a hit."""
    if not rows or client is None:
        return []
    counter = DnsCounter(client, FIRST_TLDS)
    try:
        await counter._wildcards()
    except Exception:  # noqa: BLE001
        return []

    async def one(r):
        try:
            return (await counter.count(r["domain"]))["dns_tlds"] > 0
        except Exception:  # noqa: BLE001
            return False

    hits = [r for r, hit in zip(rows, await asyncio.gather(*(one(r) for r in rows))) if hit]
    await quick_rows(client, hits)
    hits = [r for r in hits if (r.get("tlds") or 0) >= least]
    return sorted(hits, key=lambda r: -(r["score"] + r["tld_bonus"]))[:top]


async def count_rows(client: Lines | httpx.AsyncClient | None, rows: list[dict], limit: int) -> None:
    """Fill dns_tlds / dns_list / dns_checked on the first `limit` rows that don't have them yet."""
    todo = [r for r in rows[:max(0, limit)] if r.get("dns_tlds") is None]
    if not todo or client is None:
        return
    counter = DnsCounter(client)
    try:
        await counter._wildcards()
    except Exception:  # noqa: BLE001 - no DNS: the rows just have no quick count
        return
    if len(counter.wildcard) == len(counter.tlds):
        return  # nothing answered (no network to the resolvers): leave the rows without a count

    async def one(r):
        try:
            r.update(await counter.count(r["domain"]))
        except Exception:  # noqa: BLE001
            pass

    await asyncio.gather(*(one(r) for r in todo))
