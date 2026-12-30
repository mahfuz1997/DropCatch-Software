"""Every list is downloaded once a day, and read by all parts of the app that need it.

GoDaddy's auctions are 87 MB, and the daily GoDaddy list, the self-learning and each finder tab want them. So a downloaded
list stays in the folder "lists" beside the database. Whoever needs it next only asks the server whether there is a newer
one, which costs nothing when there isn't. A list nobody has asked for in two days is deleted. When a server refuses a list,
you can bring the file yourself (give): it counts as that day's download.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
import tempfile
import time
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncIterator, Awaitable, Callable

import httpx

from .aside import politely

log = logging.getLogger("dropcatch.shelf")
MOMENT = 60           # seconds: a copy this new is not asked about again
UNUSED = 2 * 86400    # seconds after which a list nobody reads is deleted
INDEX = "index.json"

# Waits (seconds) before each retry of a refused or broken download. Big list files are sometimes
# refused for a moment (403/429/5xx) while the host refreshes them; one refusal shouldn't cost a day.
RETRY_WAITS = (5, 20, 60)
_RETRY_STATUS = {403, 408, 425, 429, 500, 502, 503, 504}


async def fetch(url: str, dest: str, known: dict | None = None, waits=None, most: int | None = None) -> dict | None:
    """Stream `url` into `dest`, retrying temporary refusals and dropped connections. Returns its size and what the server
    says to recognise it by. With `known` (that same answer from last time) the server sends the list only when it has
    changed: None means it hasn't."""
    waits = RETRY_WAITS if waits is None else waits
    ask = {"User-Agent": "DropCatch"}
    if known and known.get("etag"):
        ask["If-None-Match"] = known["etag"]
    elif known and known.get("modified"):
        ask["If-Modified-Since"] = known["modified"]
    for attempt in range(len(waits) + 1):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60, read=120), follow_redirects=True) as c:
                async with c.stream("GET", url, headers=ask) as r:
                    if r.status_code == 304 and len(ask) > 1:
                        return None
                    r.raise_for_status()
                    n = 0
                    with open(dest, "wb") as f:
                        async for chunk in r.aiter_bytes(1 << 18):
                            f.write(chunk)
                            n += len(chunk)
                            if most and n > most:
                                raise ValueError(f"the list is over {most >> 20} MB")
                    return {"size": n, "etag": r.headers.get("etag"), "modified": r.headers.get("last-modified")}
        except (httpx.HTTPStatusError, httpx.TransportError) as e:
            temporary = (not isinstance(e, httpx.HTTPStatusError)
                         or e.response.status_code in _RETRY_STATUS)
            if not temporary or attempt >= len(waits):
                raise
            log.warning("download %s failed (%s); retrying in %ss", url, e, waits[attempt])
            await asyncio.sleep(waits[attempt])
    raise AssertionError("unreachable")


async def download(url: str, dest: str, waits=None) -> int:
    return (await fetch(url, dest, waits=waits))["size"]


def _today(at: float) -> bool:
    return datetime.fromtimestamp(at, timezone.utc).date() == datetime.now(timezone.utc).date()


def save_rows(path: Path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for r in politely(rows, 500):
            f.write(json.dumps(r, separators=(",", ":")) + "\n")


def load_rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in politely(f, 500)]


class Shelf:
    """One for each database: Shelf.of(db)."""

    @classmethod
    def of(cls, db) -> "Shelf":
        if getattr(db, "_shelf", None) is None:
            db._shelf = cls(None if db.path == ":memory:" else Path(db.path).resolve().parent / "lists")
        return db._shelf

    def __init__(self, folder: Path | None):
        self._own = tempfile.TemporaryDirectory(prefix="dropcatch-lists-") if folder is None else None
        self.folder = folder or Path(self._own.name)
        self.have: dict[str, dict] = {}   # address -> {"file", "at", "size", "etag", "modified", "used"}
        self.reading: Counter = Counter()  # files somebody has open: they stay, even when a newer one has arrived
        self._one: dict[str, asyncio.Lock] = {}
        try:
            self.have = {k: v for k, v in json.loads((self.folder / INDEX).read_text("utf-8")).items() if (self.folder / v["file"]).is_file()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass  # no list yet, or a damaged index: they are downloaded again
        self.sweep()

    # ---------------------------------------------------------------- asking for a list
    @asynccontextmanager
    async def file(self, url: str, *, key: str | None = None, keep: float = 0, fixed: bool = False, strict: bool = False, waits=None,
                   most: int | None = None, make: Callable[[Path], Awaitable[None]] | None = None) -> AsyncIterator[Path]:
        """The newest copy of the list at an address, as a file. It stays at least until you are done with it.

        keep: how old (in seconds) a copy may be when the server can't say whether it has a newer one.
        key: what the list is called when the address doesn't say. fixed: a list under this key never changes once it is out.
        strict: a refusal is an error even when a copy from earlier today is here.
        make: writes the file itself, for a list that comes in many answers."""
        key = key or url
        async with self._one.setdefault(key, asyncio.Lock()):  # two who want the same list wait for one download
            path = await self._newest(key, url, math.inf if fixed else keep, strict, waits, most, make)
            self.reading[path.name] += 1
        try:
            yield path
        except Exception:  # whatever came couldn't be read: the next one to ask downloads it again
            if (bad := self.have.get(key)) and bad["file"] == path.name:
                del self.have[key]
            raise
        finally:
            self.reading[path.name] -= 1
            if not self.reading[path.name]:
                del self.reading[path.name]
                if all(v["file"] != path.name for v in self.have.values()):
                    self._drop(path)

    async def give(self, key: str, raw: bytes) -> None:
        """A list you downloaded yourself. For the rest of the day (UTC) it is used, and its server isn't asked."""
        async with self._one.setdefault(key, asyncio.Lock()):
            self.folder.mkdir(parents=True, exist_ok=True)
            path, old, now = self._path(key), self.have.get(key), time.time()
            try:
                await asyncio.to_thread(path.write_bytes, raw)
            except BaseException:
                self._drop(path)
                raise
            self.have[key] = {"file": path.name, "size": len(raw), "at": now, "used": now, "given": True}
            if old and not self.reading[old["file"]]:
                self._drop(self.folder / old["file"])
            self.sweep()

    def given(self, key: str) -> bool:
        """Is today's copy one you brought yourself?"""
        got = self.have.get(key) or {}
        return bool(got.get("given")) and _today(got["at"])

    def _path(self, key: str) -> Path:
        return self.folder / f"{hashlib.sha256(key.encode()).hexdigest()[:12]}-{time.time_ns():x}"

    async def _newest(self, key: str, url: str, keep: float, strict: bool, waits, most, make) -> Path:
        old, now = self.have.get(key), time.time()
        if old and not (self.folder / old["file"]).is_file():
            old = None
        if old and keep < math.inf and (old.get("etag") or old.get("modified")):
            keep = 0  # asking is free
        if old and (0 <= now - old["at"] < max(keep, MOMENT) or self.given(key)):
            old["used"] = now
            return self.folder / old["file"]
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self._path(key)
        try:
            got = {} if make else await fetch(url, str(path), known=old, waits=waits, most=most)
            if make:
                await make(path)
        except BaseException as e:
            self._drop(path)
            if old and not strict and isinstance(e, Exception) and _today(old["at"]):
                log.warning("%s couldn't be asked for a newer list (%s): today's earlier copy is used", key, e)
                return self.folder / old["file"]
            raise
        if got is None:  # nothing newer
            old.update(at=now, used=now)
        else:
            self.have[key] = {**got, "file": path.name, "size": path.stat().st_size, "at": now, "used": now}
            if old and not self.reading[old["file"]]:
                self._drop(self.folder / old["file"])
        self.sweep()
        return self.folder / self.have[key]["file"]

    # ---------------------------------------------------------------- tidying
    @staticmethod
    def _drop(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:  # Windows, while something still has it open: the next sweep takes it
            pass

    def sweep(self) -> None:
        """Delete lists nobody has read for two days, and what an interrupted download left behind."""
        now = time.time()
        self.have = {k: v for k, v in self.have.items() if now - v["used"] < UNUSED or self.reading[v["file"]]}
        keep = {v["file"] for v in self.have.values()} | {INDEX}
        if not self.folder.is_dir():
            return
        for f in self.folder.iterdir():
            try:
                if f.name not in keep and not self.reading.get(f.name) and now - f.stat().st_mtime > 3600:
                    self._drop(f)
            except OSError:
                pass
        try:
            tmp = self.folder / "index.tmp"
            tmp.write_text(json.dumps(self.have), "utf-8")
            os.replace(tmp, self.folder / INDEX)
        except OSError as e:  # they are then downloaded again after a restart
            log.warning("the list folder couldn't be updated: %s", e)
