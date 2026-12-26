"""The right time, whatever the PC's clock says.

A drop is decided in fractions of a second, and a PC clock can be seconds off. This asks several internet time
servers (NTP) how far off it is, and everything timed in the app uses the corrected time. The PC's own clock is never
changed. Where NTP is blocked, the time in ordinary web answers is used: right to about a second, so it only corrects
a clock that is clearly wrong.
"""
from __future__ import annotations

import asyncio
import logging
import os
import socket
import statistics
import struct
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

log = logging.getLogger("dropcatch.clock")

NTP_SERVERS = ("time.cloudflare.com", "time.google.com", "time.windows.com", "pool.ntp.org")
WEB_SERVERS = ("https://cloudflare-dns.com/", "https://dns.google/")
NTP_EPOCH = 2_208_988_800  # seconds from 1900 to 1970
AGREE = 0.5       # servers further apart than this don't count as agreeing
WARN_FROM = 2.0   # seconds off before the app mentions it
EVERY = 1800

_offset = 0.0  # seconds to add to this PC's clock


def utcnow() -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=_offset)


def ask_ntp(host: str, port: int = 123, timeout: float = 2.0) -> tuple[float, float]:
    """(how many seconds this PC's clock is behind, round trip in seconds) by one time server."""
    nonce = os.urandom(8)  # sent as our "transmit time" and returned by an honest server
    packet = bytes([0x23]) + bytes(39) + nonce
    family, kind, proto, _, addr = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)[0]
    with socket.socket(family, kind, proto) as s:
        s.settimeout(timeout)
        s.connect(addr)
        t1, m1 = time.time(), time.monotonic()
        s.send(packet)
        data = s.recv(512)
        trip = time.monotonic() - m1
    if len(data) < 48 or data[24:32] != nonce or data[0] & 7 != 4 or data[0] >> 6 == 3 or not 1 <= data[1] <= 15:
        raise ValueError("not a usable answer")
    t2, t3 = (sec + frac / 2**32 - NTP_EPOCH for sec, frac in
              (struct.unpack("!II", data[32:40]), struct.unpack("!II", data[40:48])))
    return ((t2 - t1) + (t3 - (t1 + trip))) / 2, trip


def agree(answers: list[tuple[float, float]]) -> float | None:
    """The offset at least two servers agree on, by the one that answered fastest."""
    if len(answers) < 2:
        return None
    mid = statistics.median_low([o for o, _ in answers])
    same = [a for a in answers if abs(a[0] - mid) <= AGREE]
    return min(same, key=lambda a: a[1])[0] if len(same) >= 2 else None


async def ask_web(client, url: str) -> tuple[float, float]:
    t1, m1 = time.time(), time.monotonic()
    r = await client.head(url)
    trip = time.monotonic() - m1
    return parsedate_to_datetime(r.headers["date"]).timestamp() + 0.5 - (t1 + trip / 2), trip


class Clock:
    def __init__(self):
        self.state: dict = {"ok": None, "offset": 0.0, "checked": None, "source": ""}

    async def measure(self) -> dict:
        global _offset
        got = await asyncio.gather(*(asyncio.to_thread(ask_ntp, h) for h in NTP_SERVERS), return_exceptions=True)
        off, source = agree([g for g in got if isinstance(g, tuple)]), "time servers"
        if off is None:
            import httpx  # here, as the processes that score names need the time but no network
            source = "web servers"
            async with httpx.AsyncClient(timeout=5) as c:
                got = await asyncio.gather(*(ask_web(c, u) for u in WEB_SERVERS), return_exceptions=True)
            good = [g[0] for g in got if isinstance(g, tuple)]
            if len(good) == len(WEB_SERVERS) and max(good) - min(good) <= 2:
                off = statistics.mean(good)
                off = off if abs(off) >= WARN_FROM else 0.0  # too coarse to correct less
        if off is None:
            self.state = {**self.state, "ok": False}
            return self.state
        if abs(off - _offset) > 0.5:
            log.warning("this PC's clock is %.2f s %s; correcting for it", abs(off), "slow" if off > 0 else "fast")
        _offset = off
        self.state = {"ok": True, "offset": round(off, 3), "checked": utcnow().isoformat(), "source": source}
        return self.state

    def status(self) -> dict:
        return {**self.state, "wrong": abs(self.state["offset"]) >= WARN_FROM}

    async def loop(self) -> None:
        global _offset
        due, last = 0.0, time.time() - time.monotonic()
        while True:
            gap = time.time() - time.monotonic()
            if abs(gap - last) > 0.2:  # the clock was set (or the PC slept): the old correction no longer holds
                _offset, due = 0.0, 0.0
            last = gap
            if time.monotonic() >= due:
                try:
                    ok = (await self.measure())["ok"]
                except Exception:  # noqa: BLE001
                    log.exception("clock check failed")
                    ok = False
                due = time.monotonic() + (EVERY if ok else 300)
            await asyncio.sleep(5)
