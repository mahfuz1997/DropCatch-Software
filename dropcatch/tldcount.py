"""How many other extensions of the same name are registered (.com, .net, .org, .io, .ai, ...).

Investors read a high count as demand: other people already paid for the same word. GoDaddy's own files carry
this number (exactMatchTlds); for every other list the app asks each extension's registry (free RDAP lookups), and the name
servers where the registry allows only a few questions (STRICT).
A lookup that fails is left out of the count, never counted as free or taken, and the row says how many
extensions answered.
"""
from __future__ import annotations

import asyncio
import time

import httpx

from .scoring import lexicon as L
from .scoring.engine import split_domain


# Bonus points beside the score when the same name is taken in other extensions. Tuned on half of 2,179 names that dropped on
# 22 Dec 2026 and tested on the rest: of the 25 names it ranks highest others registered 68%, by score alone 36%.
# Checked on 2,336 names of 23 Dec, counted before they dropped: 76% against 56% in the top 25, 66% against 50% in the top 50.
BONUS_POINTS = {"com": 6, "ai": 6, "io": 6, "net": 5, "org": 5, "app": 5, "co": 5, "info": 4, "biz": 4, "us": 4, "de": 4, "uk": 4,
                "shop": 4, "online": 4}
BONUS_MOST = 12


def bonus(taken: list[str]) -> float:
    """.com/.ai/.io 6, .net/.org/.app/.co 5, seven more 4 each, 12 at most: other people already use the word. Shown beside
    the score, never in it; it counts towards your auto-buy minimum unless you switch that off."""
    return min(BONUS_MOST, sum(BONUS_POINTS.get(t, 0) for t in taken))


# These share a registry server that refuses after some 160 to 230 questions and then asks to be left alone for a day (24
# Dec 2026). One daily list used that up, and the names you watch there couldn't be looked up either. So the name servers
# are asked first: they agreed with this registry in 759 of 760 cases. A name registered without name servers reads as free.
STRICT = ("ai", "info", "io")
PER_SERVER = 2                 # lookups at once per registry server
RETRY_WAITS = (2.0, 4.0, 8.0, 16.0, 30.0)  # seconds a registry is left alone each time it refuses again
GIVEN_UP = 900.0               # and how long when that didn't help, or when it asks for more than a minute
PATIENCE = 180.0               # seconds a list waits for the slowest registry
MISSES, AWAY = 5, 60.0         # not reached so many times in a row: left out for so many seconds


class Door:
    """One registry's server. When it refuses, nobody asks it until the pause is over: asking on only makes that longer.
    When it can't be reached, a long list doesn't try that again for every name: each try takes up to 20 seconds."""

    def __init__(self):
        self.sem, self.until, self.refused, self.missed = asyncio.Semaphore(PER_SERVER), 0.0, 0, 0

    @property
    def shut(self) -> bool:
        if self.refused > len(RETRY_WAITS) and time.monotonic() >= self.until:
            self.refused = 0  # see whether it answers again
        return self.refused > len(RETRY_WAITS)

    async def turn(self, end: float = float("inf")) -> bool:
        """Wait until a question may be asked. False when the registry isn't answering for now, or not before the end."""
        while not self.shut and max(self.until, time.monotonic()) < end:
            if (left := self.until - time.monotonic()) <= 0:
                return True
            await asyncio.sleep(left)
        return False

    def refuse(self, wait: float | None) -> None:
        now = time.monotonic()
        if now < self.until:
            return  # the lookup beside it was refused too: one pause for both
        waits = (*RETRY_WAITS, GIVEN_UP)
        self.refused = len(waits) if (wait or 0) > 60 else self.refused + 1
        self.until = now + max(waits[self.refused - 1], min(wait or 0, 60))

    def miss(self) -> None:
        self.missed += 1
        if self.missed >= MISSES:
            self.refused, self.until = len(RETRY_WAITS) + 1, time.monotonic() + AWAY


_doors: dict[tuple[int, str], Door] = {}  # per event loop and server


async def _door(rdap, name: str) -> Door:
    try:
        key = await rdap.server_for(name)
    except Exception:  # noqa: BLE001 - no known server: the lookup itself will say so
        key = name.rsplit(".", 1)[-1]
    return _doors.setdefault((id(asyncio.get_running_loop()), key), Door())


async def count_tlds(rdap, domain: str, sem: asyncio.Semaphore | None = None, end: float = float("inf"), seen=None) -> dict:
    """seen() gives what the name servers say, extension -> taken. The STRICT ones are only asked for what it leaves out."""
    sld, tld = split_domain(domain)
    others = [t for t in L.CHECK_TLDS if t != tld]
    sem = sem or asyncio.Semaphore(4)

    async def one(t):
        if t in STRICT and seen and (said := (await seen()).get(t)) is not None:
            return t, said
        name = f"{sld}.{t}"
        door = await _door(rdap, name) if hasattr(rdap, "server_for") else Door()
        while True:
            async with door.sem:  # the registry's own queue first: waiting for a busy one doesn't keep the others idle
                if not await door.turn(end):
                    return t, None
                async with sem:
                    try:
                        free = (await rdap.lookup(name)).stage.value == "available"
                        door.refused = door.missed = 0
                        return t, not free
                    except httpx.TransportError:
                        door.miss()
                        return t, None
                    except Exception as e:  # noqa: BLE001 - unknown, not free and not taken
                        if "rate limited" not in str(e):
                            return t, None
                        door.refuse(getattr(e, "wait", None))

    res = dict(await asyncio.gather(*(one(t) for t in others)))
    taken = sorted(t for t, v in res.items() if v)
    return {"tlds": len(taken), "tld_list": taken, "tld_checked": sum(v is not None for v in res.values()),
            "tld_of": len(others), "tld_bonus": bonus(taken), "tld_answered": sorted(t for t, v in res.items() if v is not None)}


async def count_rows(rdap, rows: list[dict], limit: int, concurrency: int = 16) -> None:
    """Fill tlds / tld_list / tld_checked on the first `limit` rows that don't have a count yet, and the quick DNS
    count over the top 50 extensions (dns_tlds / dns_list, see dnscount.py)."""
    sem, end = asyncio.Semaphore(concurrency), time.monotonic() + PATIENCE
    todo = [r for r in rows[:max(0, limit)] if r.get("tlds") is None or r.get("quick")]

    from . import dnscount  # the quick count over the top 50 extensions runs alongside the precise one
    dns = asyncio.create_task(dnscount.count_rows(dnscount.asker(rdap), rows, limit))

    async def one(r):
        async def seen():
            await dns
            return {t: t in r["dns_list"] for t in r.get("dns_answered") or ()}
        r.update(await count_tlds(rdap, r["domain"], sem, end, seen))
        r.pop("quick", None)

    await asyncio.gather(dns, *(one(r) for r in todo))
    for r in rows[:max(0, limit)]:
        merge(r)


COUNTED = ("tlds", "tld_list", "tld_checked", "tld_of", "tld_bonus", "tld_answered", "dns_tlds", "dns_list", "dns_checked",
           "dns_of", "dns_answered", "all_list", "all_checked", "all_of", "quick")


def carry(old: list[dict], rows: list[dict]) -> None:
    """A deletion list names a domain about five days in a row: keep the count it already has."""
    have = {r["domain"]: r for r in old if r.get("tlds") is not None}
    for r in rows:
        if (o := have.get(r["domain"])) and r.get("tlds") is None:
            r.update({k: o[k] for k in COUNTED if k in o})


def spread(rows: list[dict], key: str = "drop_day") -> list[dict]:
    """Rows without a precise count, taking turns between the drop days, the best of each first."""
    by: dict[str, list[dict]] = {}
    for r in sorted(rows, key=lambda r: -r["score"]):
        if r.get("tlds") is None or r.get("quick"):
            by.setdefault(r.get(key) or "", []).append(r)
    turns = [by[k] for k in sorted(by)]
    return [t[i] for i in range(max(map(len, turns), default=0)) for t in turns if i < len(t)]


def merge(r: dict) -> None:
    """One count for the TLDs column: the registry answer where a registry answered (exact), DNS for the rest of
    the top 50 (approximate). tlds / all_list / all_checked / all_of; the registry-only fields stay as they are."""
    if r.get("tld_list") is None or r.get("tld_answered") is None:
        return
    from .dnscount import TOP_TLDS
    reg_ans, reg_taken = set(r["tld_answered"]), set(r["tld_list"])
    dns_ans, dns_taken = set(r.get("dns_answered") or []), set(r.get("dns_list") or [])
    own = r["domain"].rsplit(".", 1)[-1]
    taken = reg_taken | {t for t in dns_taken if t not in reg_ans}
    order = {t: i for i, t in enumerate((*L.CHECK_TLDS, *TOP_TLDS))}
    r["all_list"] = sorted(taken, key=lambda t: order.get(t, 999))
    r["all_checked"] = len(reg_ans | dns_ans)
    r["all_of"] = len({*L.CHECK_TLDS, *(TOP_TLDS if "dns_answered" in r else ())} - {own})
    r["tlds"] = len(taken)
    r["tld_bonus"] = bonus(r["all_list"])
