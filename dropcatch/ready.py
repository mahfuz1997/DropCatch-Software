"""The next connection, opened before it is needed.

Some registrars (Dynadot) hang up after every answer. Each request then first opens a connection again: three round trips
before the request itself leaves, or more when it goes through a proxy in another country. Here the next connection is
opened while nothing waits for it, so a request takes one round trip. Opening one sends no request and no key.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import time
from urllib.parse import unquote, urlsplit
from urllib.request import getproxies

import httpcore
import httpx

log = logging.getLogger("dropcatch.ready")

FRESH = 20.0  # seconds a waiting connection is trusted: Dynadot hangs up on a silent one after about 34
KEEP = 60.0  # seconds after the last request during which one is kept waiting
# httpx hangs up after an answer when more connections are open than it keeps, in use or not. Its usual 20 is passed by a few
# names racing at once or by the checks of a daily list: from there on every request had to open a new connection.
OPEN = httpx.Limits(max_connections=100, max_keepalive_connections=100, keepalive_expiry=30)


class Opened(httpcore.AsyncNetworkStream):
    """A connection that is already encrypted, so asking for that again changes nothing."""

    def __init__(self, stream: httpcore.AsyncNetworkStream):
        self.stream, self.at = stream, time.monotonic()

    async def read(self, max_bytes, timeout=None):
        return await self.stream.read(max_bytes, timeout)

    async def write(self, buffer, timeout=None):
        await self.stream.write(buffer, timeout)

    async def aclose(self):
        await self.stream.aclose()

    async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        return self

    def get_extra_info(self, info):
        return self.stream.get_extra_info(info)

    def good(self) -> bool:
        """Still open: a waiting connection only becomes readable when the other side hangs up."""
        return time.monotonic() - self.at < FRESH and not self.get_extra_info("is_readable")


class Ahead(httpcore.AsyncNetworkBackend):
    def __init__(self, ssl_context, proxy: str | None = None, spares: int = 1):
        self.ssl, self.proxy, self.spares = ssl_context, proxy, spares
        self.net = httpcore.AnyIOBackend()
        self.waiting: dict[tuple[str, int], list[asyncio.Task]] = {}
        self.used: dict[tuple[str, int], float] = {}
        self.keepers: dict[tuple[str, int], asyncio.Task] = {}
        self.closed = False

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)

    async def _open(self, host: str, port: int, timeout: float | None) -> Opened:
        if not self.proxy:
            s = await self.net.connect_tcp(host, port, timeout=timeout)
        else:
            s = await self._tunnel(host, port, timeout)
        try:
            return Opened(await s.start_tls(self.ssl, server_hostname=host, timeout=timeout))
        except BaseException:
            await s.aclose()
            raise

    async def _tunnel(self, host: str, port: int, timeout: float | None) -> httpcore.AsyncNetworkStream:
        u = urlsplit(self.proxy)
        s = await self.net.connect_tcp(u.hostname, u.port, timeout=timeout)
        try:
            if u.scheme == "https":
                s = await s.start_tls(httpx.create_ssl_context(), server_hostname=u.hostname, timeout=timeout)
            login = ""
            if u.username:
                word = base64.b64encode(f"{unquote(u.username)}:{unquote(u.password or '')}".encode()).decode()
                login = f"Proxy-Authorization: Basic {word}\r\n"
            await s.write(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n{login}\r\n".encode(), timeout)
            head = b""
            while b"\r\n\r\n" not in head:
                part = await s.read(4096, timeout)
                if not part or len(head) > 65536:
                    raise httpcore.ProxyError("the proxy hung up")
                head += part
            line = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ", 1)[-1]
            if not line.startswith("2"):
                raise httpcore.ProxyError(line)
            return s
        except BaseException:
            await s.aclose()
            raise

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        key = (host, port)
        self.used[key] = time.monotonic()
        got = None
        while got is None and (line := self.waiting.get(key)):
            # A finished one first; else the one being opened right now, which is ahead of a new one.
            t = next((x for x in line if x.done()), line[0])
            line.remove(t)
            try:
                s = await t
            except (httpcore.NetworkError, httpcore.TimeoutException, httpcore.ProxyError, OSError):
                continue
            if s.good():
                got = s
            else:
                await self._drop(s)
        if got is None:
            got = await self._open(host, port, timeout)
        self.keep(host, port)
        return got

    def keep(self, host: str, port: int) -> None:
        """Have the next one waiting, and replace it before it gets old."""
        key = (host, port)
        if self.closed:
            return
        self.used[key] = time.monotonic()
        self._fill(key)
        if key not in self.keepers or self.keepers[key].done():
            self.keepers[key] = asyncio.create_task(self._keeper(key))

    def _fill(self, key: tuple[str, int]) -> None:
        line = self.waiting.setdefault(key, [])
        while len(line) < self.spares:
            t = asyncio.create_task(self._open(*key, 10))
            t.add_done_callback(lambda x: x.cancelled() or x.exception())  # the request that needs one reports the problem
            line.append(t)

    async def _keeper(self, key: tuple[str, int]) -> None:
        while not self.closed:
            await asyncio.sleep(1)
            line, idle = self.waiting[key], time.monotonic() - self.used[key] > KEEP
            for t in [x for x in line if x.done()]:
                bad = t.cancelled() or t.exception() is not None
                if idle or bad or time.monotonic() - t.result().at > FRESH - 1.5 or not t.result().good():
                    line.remove(t)
                    if bad:
                        self.used[key], idle = -1e9, True  # don't keep knocking: the next request tries again
                    else:
                        await self._drop(t.result())
            if idle and not line:
                return
            if not idle:
                self._fill(key)

    async def settled(self) -> None:
        """Wait until the next connection is open (or failed)."""
        if tasks := [t for line in self.waiting.values() for t in line]:
            await asyncio.wait(tasks, timeout=10)

    @staticmethod
    async def _drop(s: Opened) -> None:
        try:
            await s.aclose()
        except Exception:  # noqa: BLE001 - it was being thrown away
            pass

    async def aclose(self) -> None:
        self.closed = True
        for t in self.keepers.values():
            t.cancel()
        for t in [t for line in self.waiting.values() for t in line]:
            if t.done() and not t.cancelled() and t.exception() is None:
                await self._drop(t.result())
            else:
                t.cancel()
        self.waiting.clear()


class Transport(httpx.AsyncHTTPTransport):
    def __init__(self, proxy: str | None, limits: httpx.Limits, spares: int):
        ctx = httpx.create_ssl_context()
        super().__init__(verify=ctx, limits=limits)
        self.ahead = Ahead(ctx, proxy, spares)
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ctx, max_connections=limits.max_connections, max_keepalive_connections=limits.max_keepalive_connections,
            keepalive_expiry=limits.keepalive_expiry, network_backend=self.ahead)

    async def aclose(self) -> None:
        await self.ahead.aclose()
        await super().aclose()


def client(proxy: str | None, timeout: float, spares: int = 1) -> httpx.AsyncClient:
    """A client for a registrar that hangs up after every answer."""
    if not proxy and getproxies().keys() & {"https", "all"}:
        return httpx.AsyncClient(timeout=timeout, limits=OPEN)  # the computer has a proxy of its own: leave the way to httpx
    return httpx.AsyncClient(timeout=timeout, transport=Transport(proxy, OPEN, max(1, min(3, spares))))


def ahead(c: httpx.AsyncClient) -> Ahead | None:
    return getattr(getattr(c, "_transport", None), "ahead", None)
