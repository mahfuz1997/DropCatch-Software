"""How many other extensions of the same name are registered (.com, .net, .org, .io, .ai, ...).

Investors read a high count as demand: other people already paid for the same word. GoDaddy's own files carry
this number (exactMatchTlds); for every other list the app asks each extension's registry (free RDAP lookups).
A lookup that fails is left out of the count, never counted as free or taken, and the row says how many
extensions answered.
"""
from __future__ import annotations

import asyncio

from .scoring import lexicon as L
from .scoring.engine import split_domain


async def count_tlds(rdap, domain: str, sem: asyncio.Semaphore | None = None) -> dict:
    sld, tld = split_domain(domain)
    others = [t for t in L.CHECK_TLDS if t != tld]
    sem = sem or asyncio.Semaphore(4)

    async def one(t):
        async with sem:
            try:
                return t, (await rdap.lookup(f"{sld}.{t}")).stage.value != "available"
            except Exception:  # noqa: BLE001 - unknown, not free and not taken
                return t, None

    res = dict(await asyncio.gather(*(one(t) for t in others)))
    taken = sorted(t for t, v in res.items() if v)
    return {"tlds": len(taken), "tld_list": taken, "tld_checked": sum(v is not None for v in res.values()),
            "tld_of": len(others)}


async def count_rows(rdap, rows: list[dict], limit: int, concurrency: int = 8) -> None:
    """Fill tlds / tld_list / tld_checked on the first `limit` rows that don't have a count yet."""
    sem = asyncio.Semaphore(concurrency)
    todo = [r for r in rows[:max(0, limit)] if r.get("tlds") is None]

    async def one(r):
        r.update(await count_tlds(rdap, r["domain"], sem))

    await asyncio.gather(*(one(r) for r in todo))
