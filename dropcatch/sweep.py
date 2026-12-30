"""Millions of names in minutes: which are registered, and which of those are websites.

One question over https costs a hundred times the work of the same question in a plain DNS packet, so for a long list the
packets are made here. It runs in worker processes of its own: neither the window nor a race feels it. The public name
servers are asked as fast as they answer and no faster: when answers stay away, the pace goes down at once.
"""
from __future__ import annotations

import asyncio
import gc
import os
import secrets
import select
import socket
import struct
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import httpx

from . import buyers

# Google's own limit is 1,500 questions a second from one address (developers.google.com/speed/public-dns/docs/isp, read
# 30 Dec 2026). Cloudflare names none. Neither leaves names out, as resolvers that block "bad" sites do.
PUBLIC = [{"at": [["1.1.1.1", 53], ["1.0.0.1", 53]], "most": 4000}, {"at": [["8.8.8.8", 53], ["8.8.4.4", 53]], "most": 1300}]
START, LEAST = 800, 50     # questions a second to begin with, and at the slowest
WAIT, TRIES = 2.0, 4       # seconds for an answer, and how often a name is asked about
GRACE = 1.0                # seconds the last answers of a batch have, when there is a next one
LOST = 0.08                # more than this share without an answer: too fast
NXDOMAIN, SERVFAIL = 3, 2
AT_ONCE, PATIENCE = 48, 12  # front pages open at the same time in one process, seconds for one
PAGE = 64_000              # bytes of a front page that are enough to judge it
AGENT = {"User-Agent": "Mozilla/5.0 (compatible; DropCatch)"}
LIVE = ("site", "moved")   # a site that leads to its owner's other address counts too, as under "Who might buy it"


# ---------------------------------------------------------------- DNS
def packet(number: int, name: str) -> bytes:
    """"What is the address of this name?" """
    return struct.pack(">HHHHHH", number, 0x0100, 1, 0, 0, 0) + b"".join(bytes((len(p),)) + p for p in name.lower().encode("ascii").split(b".")) + b"\0\0\1\0\1"


def _skip(data: bytes, i: int) -> int:
    """Past a name in an answer."""
    while (n := data[i]) and n < 192:
        i += n + 1
    return i + (2 if n else 1)


def answer(data: bytes) -> bool | None:
    """True: the name has an address on the open internet. False: it has none, or nobody has the name. None: no answer."""
    code = data[3] & 15
    if code == NXDOMAIN:
        return False
    if code:
        return None
    try:
        i, count = _skip(data, 12) + 4, struct.unpack_from(">H", data, 6)[0]
        for _ in range(count):
            i = _skip(data, i)
            kind, _, _, size = struct.unpack_from(">HHIH", data, i)
            if kind == 1 and size == 4 and data[i + 10] not in (0, 10, 127):
                return True
            i += 10 + size
    except (IndexError, struct.error):
        return bool(data[2] & 2) or None  # cut short: so many addresses that they didn't fit
    return False


class _Server:
    """One company's name servers, and the pace they keep up with."""

    def __init__(self, about: dict):
        self.socks = []
        for host, port in about["at"]:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setblocking(False)
            for size in (1 << 22, 1 << 20):
                try:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, size)
                    break
                except OSError:
                    pass
            s.connect((host, port))  # answers from anywhere else are not even seen
            self.socks.append(s)
        self.most, self.rate = about["most"], min(about["most"], about.get("rate") or START)
        self.allowance = self.sent = self.lost = self.turn = 0
        self.since = time.monotonic()

    def pace(self, now: float) -> None:
        """Every second: faster while all is answered, slower as soon as it isn't."""
        if (took := now - self.since) < 1:
            return
        if self.lost > max(5, self.sent * LOST):
            self.rate = max(LEAST, self.rate * 0.6)
        elif self.sent > 0.7 * self.rate * took:
            self.rate = min(self.most, self.rate * 1.5)
        self.sent = self.lost = 0
        self.since = now


def ask(jobs: list[tuple[str, tuple[str, ...]]], every: bool, servers: list[dict], patient: bool = True) -> tuple[list[tuple[tuple[str, ...], bool] | None], list[dict]]:
    """jobs: (word, extensions in the order to ask). For each: the extensions in which it has an address, and whether an answer
    is missing. every: a word is out as soon as one extension has none, so the rest are not asked. Also returns the servers
    with the pace they were left at. patient=False: the last few slow ones aren't waited for. They come back as None, to be
    asked along with the next names."""
    had: list[list[str]] = [[] for _ in jobs]
    unsure = [False] * len(jobs)
    fresh = iter([(j, 0, 0, None) for j in range(len(jobs))] if every else [(j, k, 0, None) for j, (_, exts) in enumerate(jobs) for k in range(len(exts))])
    again: deque = deque()                      # those to be asked next: the following extension, or once more
    waiting: dict[tuple, tuple] = {}            # (socket, number) -> what was asked
    order: deque = deque()                      # the same by time, the oldest first
    those = [_Server(s) for s in servers]
    whose = {s: v for v in those for s in v.socks}
    last, more, over = time.monotonic(), True, float("inf")

    def settle(q: tuple, got: bool | None) -> None:
        j, k, tries, by = q
        word, exts = jobs[j]
        if got is None and tries + 1 < TRIES:
            again.append((j, k, tries + 1, by))
        elif got:
            had[j].append(exts[k])
            if every and k + 1 < len(exts):
                again.append((j, k + 1, 0, None))
        else:
            unsure[j] |= got is None
            if every:
                had[j].clear()

    try:
        while more or again or waiting:
            now = time.monotonic()
            if not patient and now > over + GRACE:
                break
            for v in those:
                v.pace(now)
                v.allowance = min(v.allowance + v.rate * (now - last), max(2, v.rate * 0.05))
            last = now
            # ---- ask, as far as the pace allows
            while more or again:
                able = [v for v in those if v.allowance >= 1]
                if not able:
                    break
                if again:
                    q = again.popleft()
                elif (q := next(fresh, None)) is None:
                    more, over = False, now
                    break
                v = max((x for x in able if x is not q[3]), key=lambda x: x.allowance / x.rate, default=able[0])  # somebody else, the second time
                v.allowance -= 1
                v.sent += 1
                v.turn += 1
                s = v.socks[v.turn % len(v.socks)]
                number = secrets.randbits(16)
                while (s, number) in waiting:
                    number = (number + 1) & 0xFFFF
                word, exts = jobs[q[0]]
                data = packet(number, f"{word}.{exts[q[1]]}")
                try:
                    s.send(data)
                except OSError:  # its buffer is full, or there is no way there: as if nothing came back
                    pass
                waiting[s, number] = ((*q[:3], v), data[12:])
                order.append((now + WAIT, s, number, data[12:]))
            # ---- listen
            for s in select.select(list(whose), [], [], 0.004 if more or again else 0.05)[0]:
                for _ in range(2000):
                    try:
                        data = s.recv(2048)
                    except BlockingIOError:
                        break
                    except OSError:  # Windows says here that an earlier packet was turned away
                        continue
                    if len(data) < 12 or not data[2] & 128:
                        continue
                    key = (s, data[0] << 8 | data[1])
                    if not (asked := waiting.get(key)) or data[12:12 + len(asked[1])].lower() != asked[1]:
                        continue
                    del waiting[key]
                    q, code = asked[0], data[3] & 15
                    if code == SERVFAIL and q[2]:  # twice: its own name servers are dead, so there is no website
                        settle(q, False)
                        continue
                    if code not in (0, NXDOMAIN, SERVFAIL):  # refused: it has had enough of us
                        whose[s].lost += 1
                    settle(q, answer(data))
            now = time.monotonic()
            while order and order[0][0] <= now:
                _, s, number, what = order.popleft()
                if (asked := waiting.get((s, number))) and asked[1] == what:
                    del waiting[s, number]
                    whose[s].lost += 1
                    settle(asked[0], None)
    finally:
        for s in whose:
            s.close()
    slow = {q[0] for q in again} | {q[0] for q, _ in waiting.values()}
    return [None if j in slow else (tuple(h), u) for j, (h, u) in enumerate(zip(had, unsure))], [{**about, "rate": v.rate} for about, v in zip(servers, those)]


def honest(servers: list[dict]) -> list[dict]:
    """The servers that can be asked from here: they know a name that exists, and say so when one doesn't. Some networks
    let no such packets out, and some providers answer for everything themselves."""
    junk = "zq" + secrets.token_hex(8)
    out = []
    for s in servers:
        try:
            got, _ = ask([("example", ("com",)), ("wikipedia", ("org",)), (junk, ("com",)), (junk, ("org",))], False, [s])
        except OSError:
            continue
        if [bool(h) for h, _ in got] == [True, True, False, False] and not any(u for _, u in got):
            out.append(s)
    return out


# ---------------------------------------------------------------- front pages
_tls = None


async def _open(jobs: list[tuple[str, tuple[str, ...]]], every: bool, client: httpx.AsyncClient | None) -> list[list[dict]]:
    global _tls
    own = client is None
    if own:
        asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(AT_ONCE))  # looking up addresses takes a thread each
        _tls = _tls or httpx.create_ssl_context()
        client = httpx.AsyncClient(timeout=httpx.Timeout(6), headers=AGENT, verify=_tls, limits=httpx.Limits(max_connections=2 * AT_ONCE, max_keepalive_connections=0))
    sem = asyncio.Semaphore(AT_ONCE)

    async def one(name: str) -> dict:
        async with sem:
            try:
                return await asyncio.wait_for(buyers.visit(client, name, PAGE), PATIENCE)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - too slow, or it speaks something else than http
                return {"domain": name, "kind": "none", "title": "", "to": None}

    async def word(w: str, exts: tuple[str, ...]) -> list[dict]:
        got, todo = [], [asyncio.ensure_future(one(f"{w}.{t}")) for t in exts]
        for t in asyncio.as_completed(todo):
            got.append(await t)
            if every and got[-1]["kind"] not in LIVE:  # out: the others needn't be opened
                for x in todo:
                    x.cancel()
                await asyncio.gather(*todo, return_exceptions=True)
                break
        return got
    try:
        return await asyncio.gather(*(word(*j) for j in jobs))
    finally:
        if own:
            await client.aclose()


def visit(jobs: list[tuple[str, tuple[str, ...]]], every: bool, client: httpx.AsyncClient | None = None) -> list[list[dict]]:
    """The front pages of each word's sites, as buyers.visit tells them. every: only until one of them is no live site."""
    return asyncio.run(_open(jobs, every, client))


# ---------------------------------------------------------------- the processes
def _begin() -> None:
    from .scoring.bulk import _start_worker
    _start_worker()  # low priority, and never outlives the app
    gc.enable()


class Crew:
    """Worker processes for one search: one that asks the name servers, the others open front pages. A computer with a single
    core does it in a thread."""

    def __init__(self, inline: bool = False):
        import multiprocessing as mp

        from .scoring.bulk import workers
        self.visitors = 1 if inline or workers() == 1 else max(2, min(4, workers() - 1))
        self.pool = None if inline or workers() == 1 else ProcessPoolExecutor(1 + self.visitors, mp_context=mp.get_context("spawn"), initializer=_begin)

    async def do(self, work, *args):
        return await (asyncio.to_thread(work, *args) if self.pool is None else asyncio.wrap_future(self.pool.submit(work, *args)))

    def close(self) -> None:
        """At once, whatever they are doing: nothing they still find is wanted."""
        if self.pool is None:
            return
        those = list((getattr(self.pool, "_processes", None) or {}).values())
        self.pool.shutdown(wait=False, cancel_futures=True)
        for p in those:
            if p.pid != os.getpid():
                p.terminate()
        self.pool = None
