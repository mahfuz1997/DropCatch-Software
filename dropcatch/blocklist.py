"""Is the name on a list of dangerous sites? Browsers and mail servers may go on blocking a name after it changes hands.

The list is Phishing.Database's file of active phishing addresses, downloaded once a day and searched on this computer, so
no name you look at is sent anywhere. SURBL, a list of spam and malware sites, is asked by DNS when you press the button.
"""
from __future__ import annotations

import asyncio
import bisect
import hashlib
import logging
import os
import socket
import time
from array import array
from pathlib import Path

import httpx

from .db import DB, now_iso

log = logging.getLogger("dropcatch.blocklist")

URL = "https://phish.co.za/latest/phishing-domains-ACTIVE.txt"
MAX_BYTES = 100 << 20
EVERY = 24 * 3600
SURBL = {8: "phishing", 16: "malware", 64: "spam and abuse", 128: "hacked site"}
# names whose subdomains belong to other people: a bad one says nothing about the rest
SHARED = {"github.io", "web.app", "firebaseapp.com", "pages.dev", "workers.dev", "vercel.app", "netlify.app", "weebly.com", "blogspot.com",
          "wixsite.com", "herokuapp.com", "duckdns.org", "ngrok.io", "glitch.me", "000webhostapp.com", "webflow.io", "wordpress.com", "square.site"}


def _key(name: str) -> int:
    return int.from_bytes(hashlib.blake2b(name.encode(), digest_size=8).digest(), "big")


def build(raw: bytes) -> array:
    """Every listed address and the domain it belongs to, as sorted 8-byte numbers: 3 MB instead of 60."""
    keys = set()
    for n, line in enumerate(raw.decode("utf-8", "replace").splitlines()):
        if not n % 500:
            time.sleep(.001)  # leaves room for the screens and for a race while it works
        host = line.strip().lower().rstrip(".")
        if not host or host[0] == "#" or "." not in host or " " in host:
            continue
        host = host.removeprefix("www.")
        parts = host.split(".")
        for i in range(max(0, len(parts) - 3), len(parts) - 1):
            name = ".".join(parts[i:])
            if name not in SHARED:
                keys.add(_key(name))
        keys.add(_key(host))
    if not keys:
        raise ValueError("the list is empty")
    return array("Q", sorted(keys))


class Blocklist:
    def __init__(self, db: DB):
        self.db = db
        self.file = None if db.path == ":memory:" else Path(db.path).resolve().parent / "blocklist.bin"
        self._keys: array | None = None
        self.error, self._turn = "", 1
        self.hold = lambda: False  # set by the app: a race is on or near, so the download waits a little

    def config(self) -> dict:
        return self.db.setting("blocklist")

    def load(self) -> array | None:
        if self._keys is None and self.file and self.file.exists():
            keys = array("Q")
            with open(self.file, "rb") as f:
                keys.frombytes(f.read())
            self._keys = keys
        return self._keys

    def keep(self, raw: bytes) -> int:
        keys = build(raw)
        if self.file:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_bytes(keys.tobytes())
            os.replace(tmp, self.file)
        self._keys, self._turn = keys, self._turn + 1
        self.db.set_setting("blocklist_state", {"at": now_iso(), "names": len(keys)})
        return len(keys)

    def listed(self, domain: str) -> bool | None:
        """None until the list has been downloaded."""
        keys = self.load()
        if keys is None:
            return None
        k = _key(domain)
        i = bisect.bisect_left(keys, k)
        return i < len(keys) and keys[i] == k

    def why_not(self, domain: str) -> str | None:
        """Why the app won't buy this name by itself, or None."""
        cfg = self.config()
        return "it is on a list of phishing sites" if cfg["enabled"] and cfg["block"] and self.listed(domain) else None

    def version(self) -> tuple:
        return self.config()["enabled"], self.load() is not None and self._turn

    def mark(self, rows: list[dict]) -> list[dict]:
        if not self.config()["enabled"] or self.load() is None:
            return rows
        return [{**r, "listed": True} if self.listed(r["domain"]) else r for r in rows]

    def known(self, domain: str) -> dict:
        return {"on": self.config()["enabled"], "listed": self.listed(domain), "state": self.db.setting("blocklist_state") or {}, "error": self.error}

    @staticmethod
    def surbl(domain: str) -> dict:
        """Ask SURBL through this computer's own DNS. {"listed": bool | None, "kinds": [...]}"""
        try:
            got = socket.gethostbyname(f"{domain}.multi.surbl.org")
        except socket.gaierror as e:
            missing = e.errno in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", socket.EAI_NONAME), 11001, 11004)
            return {"listed": False if missing else None, "kinds": []}
        a, *_, last = (int(x) for x in got.split("."))
        if a != 127 or last == 1:  # a DNS service that answers everything, or one SURBL doesn't serve
            return {"listed": None, "kinds": []}
        kinds = [v for k, v in SURBL.items() if last & k]
        return {"listed": bool(kinds), "kinds": kinds}

    async def look(self, domain: str) -> dict:
        return {**self.known(domain), "surbl": await asyncio.to_thread(self.surbl, domain)}

    async def fetch(self) -> int:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60, read=120), follow_redirects=True, headers={"User-Agent": "DropCatch"}) as c:
            async with c.stream("GET", URL) as r:
                r.raise_for_status()
                buf = bytearray()
                async for part in r.aiter_bytes(1 << 20):
                    buf += part
                    if len(buf) > MAX_BYTES:
                        raise ValueError("the list is too large")
        return await asyncio.to_thread(self.keep, bytes(buf))

    def due(self) -> bool:
        return bool(self.config()["enabled"] and self.file and (not self.file.exists() or time.time() - self.file.stat().st_mtime > EVERY))

    async def loop(self) -> None:
        await asyncio.sleep(45)
        while True:
            try:
                if self.due() and not self.hold():
                    await self.fetch()
                    self.error = ""
            except Exception as e:  # noqa: BLE001
                self.error = f"{type(e).__name__}: {e}"[:200]
                log.warning("the blocklist couldn't be downloaded: %s", e)
            await asyncio.sleep(1800)
