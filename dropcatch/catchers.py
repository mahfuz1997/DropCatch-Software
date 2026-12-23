"""Who catches dropped names: the big services by the names their registrars carry, and yesterday's count for everyone.

The count comes from PendingDelete.net's public list of names registered at the drop, downloaded once a day.
"""
from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
from collections import Counter
from datetime import timedelta

import httpx

from .clock import utcnow
from .db import DB, now_iso

log = logging.getLogger("dropcatch.catchers")

URL = "https://pendingdelete.net/datasets/com,net/caught/yesterday/drop,registrar.csv"
AT_HOUR = 16       # UTC: yesterday's file is complete by then
MAX_BYTES = 50 << 20
# registry record -> (name, can you order from it?, what to know). Only what their own sites say.
BIG: list[tuple[str, str, str, str]] = [
    (r"dropcatch|namebright|turncommerce", "DropCatch.com", "service", "It races with hundreds of registrars at once. A backorder there is the realistic way to get names it wants"),
    (r"snapnames|namejet|network solutions|register\.com", "SnapNames / NameJet", "service", "A drop-catching service: place a backorder there beside your own requests"),
    (r"gname", "Gname", "service", "A large drop catcher with many registrars. It takes backorders"),
    (r"dynadot", "Dynadot", "service", "Someone used Dynadot, which also takes backorders"),
    (r"domain science|kutatasi", "Domain Science", "own", "It catches names for its own portfolio, so expect the name to be offered for sale"),
    (r"hugedomains", "HugeDomains", "own", "It holds names to sell them. You can only buy it from them"),
    (r"godaddy", "GoDaddy", "shop", "An ordinary registrar: another person or a small script was faster"),
    (r"namecheap|spaceship", "Namecheap / Spaceship", "shop", "An ordinary registrar: another person or a small script was faster"),
    (r"porkbun|namesilo|tucows|enom|cloudflare|hostinger|ionos|squarespace|wix", "", "shop", "An ordinary registrar: another person or a small script was faster"),
]
_TAIL = re.compile(r"[\s,.]*(?:\b(?:inc|llc|ltd|limited|gmbh|corp|co|pte|sarl|srl|s\.?a|ab|bv|uab)\b\.?|\d+)+[\s,.]*$", re.I)


def short(registrar: str) -> str:
    """"Gname 210 Inc" -> "Gname"."""
    name = re.sub(r"\s+d/?b/?a\s+.*", "", registrar or "", flags=re.I).strip()
    while (cut := _TAIL.sub("", name)) != name and cut:
        name = cut
    return name


def who(registrar: str | None) -> dict | None:
    """The company behind a registrar name: {"name", "kind": service|own|shop|other, "note"}."""
    if not registrar:
        return None
    for pat, name, kind, note in BIG:
        if re.search(pat, registrar, re.I):
            return {"name": name or short(registrar), "kind": kind, "note": note}
    return {"name": short(registrar), "kind": "other", "note": ""}


def count(raw: bytes) -> dict:
    got: Counter[str] = Counter()
    kinds: dict[str, str] = {}
    n = 0
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig", "replace"))):
        w = who(r.get("registrar"))
        if not w or not r.get("domain"):
            continue
        n += 1
        got[w["name"]] += 1
        kinds[w["name"]] = w["kind"]
    if not n:
        raise ValueError("the list has no names")
    return {"total": n, "rows": [{"name": k, "names": v, "share": round(v / n, 4), "kind": kinds[k]} for k, v in got.most_common(12)]}


class Catchers:
    def __init__(self, db: DB, busy=lambda: False):
        self.db, self.busy = db, busy

    def state(self) -> dict:
        return self.db.setting("catchers_state") or {}

    async def fetch(self) -> dict:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60), follow_redirects=True, headers={"User-Agent": "DropCatch"}) as c:
            r = await c.get(URL)
            r.raise_for_status()
        if len(r.content) > MAX_BYTES:
            raise ValueError("the list is too large")
        st = {**await asyncio.to_thread(count, r.content), "day": (utcnow() - timedelta(days=1)).date().isoformat(), "at": now_iso()}
        self.db.set_setting("catchers_state", st)
        return st

    def due(self) -> bool:
        now = utcnow()
        return now.hour >= AT_HOUR and self.state().get("day") != (now - timedelta(days=1)).date().isoformat() and not self.busy()

    async def loop(self) -> None:
        await asyncio.sleep(90)
        while True:
            try:
                if self.due():
                    await self.fetch()
            except Exception as e:  # noqa: BLE001 - only a figure in a report
                log.warning("the list of caught names couldn't be read: %s", e)
            await asyncio.sleep(3600)
