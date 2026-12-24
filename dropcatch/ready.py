"""The way to a registrar: connections that are open before they are needed, and requests that leave at once.

Opening a connection takes three round trips before the request itself leaves, and more through a proxy in another
country. So a spare one is opened while nothing waits for it: during a race for every registrar, and always for those
that hang up after every answer (Dynadot). Opening one sends no request and no key.

A request is written in one piece, the moment it is made. The usual web library passes the parts of a request through
several waiting points, where whatever else the app is doing goes first, and it only notices that a connection was
closed by asking the system every time. It still makes the requests and reads the answers here: this is only the part
underneath, which it lets you replace.
"""
from __future__ import annotations

import asyncio
import base64
import ssl
import time
from collections import deque
from functools import partial
from urllib.parse import unquote, urlsplit
from urllib.request import getproxies

import h11
import httpx

FRESH = 20.0   # seconds a connection that was never used is trusted: Dynadot hangs up on a silent one after about 34
IDLE = 30.0    # and one that was used
KEEP = 60.0    # seconds after the last request, or the last word from a race, during which a spare one is kept waiting
MOST = 100     # requests on their way at once
DIRECT = True  # tests switch it off, where they answer in place of the registrar
OPEN = httpx.Limits(max_connections=MOST, max_keepalive_connections=MOST, keepalive_expiry=IDLE)

Where = tuple[str, int, bool]  # host, port, encrypted


class Wire(asyncio.Protocol):
    """One open connection. Python reads from it all the time, so it is known at once when the other side hangs up."""

    def __init__(self):
        self.transport: asyncio.Transport | None = None
        self.talk = h11.Connection(h11.CLIENT)  # puts requests into words and reads the answers
        self.parts: deque[bytes] = deque()      # what came in and wasn't read yet
        self.over = False                       # the other side hung up
        self.error: Exception | None = None
        self.at, self.used = time.monotonic(), False
        self._wake: asyncio.Future | None = None
        self._full: asyncio.Future | None = None

    def connection_made(self, transport) -> None:
        self.transport = transport

    def data_received(self, data) -> None:
        self.parts.append(bytes(data))
        self._tell(self._wake)

    def eof_received(self) -> None:
        self.over = True
        self._tell(self._wake)

    def connection_lost(self, exc) -> None:
        self.over, self.error = True, exc
        self._tell(self._wake)
        self._tell(self._full)

    def pause_writing(self) -> None:
        self._full = asyncio.get_running_loop().create_future()

    def resume_writing(self) -> None:
        self._tell(self._full)
        self._full = None

    @staticmethod
    def _tell(waiting: asyncio.Future | None) -> None:
        if waiting and not waiting.done():
            waiting.set_result(None)

    async def read(self) -> bytes:
        """What came in, or b"" once the other side has hung up."""
        if not self.parts and not self.over:
            self._wake = asyncio.get_running_loop().create_future()
            await self._wake
        if self.parts:
            return self.parts.popleft()
        if self.error and not isinstance(self.error, ssl.SSLError):  # hanging up without the closing word is common
            raise self.error
        return b""

    async def written(self) -> None:
        if self._full:
            await self._full

    def good(self) -> bool:
        """Still open. Nothing comes in on a waiting connection, unless the other side is about to close it."""
        return not (self.over or self.parts or self.transport.is_closing())

    def left(self) -> float:
        """Seconds for which it can still be trusted."""
        return (IDLE if self.used else FRESH) - (time.monotonic() - self.at)


class Direct(httpx.AsyncBaseTransport):
    def __init__(self, proxy: str | None = None, spares: int = 0):
        self.ssl = httpx.create_ssl_context()
        self.ssl.set_alpn_protocols(["http/1.1"])
        self.proxy, self.always = proxy, spares
        self.idle: dict[Where, list[Wire]] = {}
        self.opening: dict[Where, list[asyncio.Task]] = {}
        self.wanted: dict[Where, tuple[float, int]] = {}  # until when, and how many spare ones
        self.room = asyncio.Semaphore(MOST)
        self.keeper: asyncio.Task | None = None
        self.closed = False

    # ---- requests
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        u, wait = request.url, request.extensions.get("timeout") or {}
        secure = u.scheme == "https"
        where = (u.host, u.port or (443 if secure else 80), secure)
        body = await request.aread()
        async with self.room:
            wire = self._waiting(where) or await self._get(where, wait.get("connect"))
            try:
                answer = await self._ask(wire, request, body, wait)
            except BaseException:
                wire.transport.abort()
                raise
            if self._again(wire):
                self.idle.setdefault(where, []).append(wire)
                self._watch()
            else:
                wire.transport.close()
            return answer

    async def _ask(self, wire: Wire, request: httpx.Request, body: bytes, wait: dict) -> httpx.Response:
        talk = wire.talk
        try:
            out = talk.send(h11.Request(method=request.method, target=request.url.raw_path, headers=request.headers.raw))
            if body:
                out += talk.send(h11.Data(data=body))
            wire.transport.write(out + talk.send(h11.EndOfMessage()))
        except h11.LocalProtocolError as e:
            raise httpx.LocalProtocolError(str(e)) from e
        self._spare(request.url)
        head, parts = None, []
        try:
            async with asyncio.timeout(wait.get("write")):
                await wire.written()
            while True:
                event = talk.next_event()
                if event is h11.NEED_DATA:
                    async with asyncio.timeout(wait.get("read")):
                        data = await wire.read()
                    if not data and head is None:
                        raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
                    talk.receive_data(data)
                elif isinstance(event, h11.Response):
                    head = event
                elif isinstance(event, h11.Data):
                    parts.append(bytes(event.data))
                elif isinstance(event, h11.EndOfMessage):
                    break
                elif not isinstance(event, h11.InformationalResponse):
                    raise httpx.RemoteProtocolError("Server disconnected in the middle of its answer.")
        except TimeoutError as e:
            raise httpx.ReadTimeout("no answer in time") from e
        except OSError as e:
            raise httpx.ReadError(f"{e}" or type(e).__name__) from e
        except h11.RemoteProtocolError as e:
            raise httpx.RemoteProtocolError(str(e)) from e
        return httpx.Response(head.status_code, headers=head.headers.raw_items(), stream=httpx.ByteStream(b"".join(parts)),
                              extensions={"http_version": b"HTTP/" + head.http_version, "reason_phrase": bytes(head.reason)})

    def _again(self, wire: Wire) -> bool:
        """Whether the connection can carry another request."""
        if self.closed or not wire.good() or not wire.talk.our_state is wire.talk.their_state is h11.DONE or wire.talk.trailing_data[0]:
            return False
        wire.talk.start_next_cycle()
        wire.at, wire.used = time.monotonic(), True
        return True

    # ---- connections
    def _waiting(self, where: Where) -> Wire | None:
        """An open one. The one used last goes first, so that those not needed grow old."""
        line = self.idle.get(where)
        while line:
            wire = line.pop()
            if wire.good() and wire.left() > 0:
                return wire
            wire.transport.close()
        return None

    async def _get(self, where: Where, timeout: float | None) -> Wire:
        """None is open: the one being opened right now is ahead of a new one."""
        while tasks := self.opening.get(where):
            try:
                wire = await tasks.pop(0)
            except httpx.TransportError:
                continue
            if wire.good():
                return wire
        return await self._open(where, timeout)

    async def _open(self, where: Where, timeout: float | None) -> Wire:
        (host, port, secure), loop, wire = where, asyncio.get_running_loop(), Wire()
        tls = {"ssl": self.ssl, "server_hostname": host, "ssl_shutdown_timeout": 1} if secure else {}
        try:
            async with asyncio.timeout(timeout):
                if not self.proxy:
                    await loop.create_connection(lambda: wire, host, port, happy_eyeballs_delay=0.25, **tls)
                    return wire
                via = await self._tunnel(host, port)
                if not secure:
                    return via
                wire.transport = await loop.start_tls(via.transport, wire, tls.pop("ssl"), **tls)
                return wire
        except TimeoutError as e:
            raise httpx.ConnectTimeout("no connection in time") from e
        except OSError as e:
            raise httpx.ConnectError(f"{e}" or type(e).__name__) from e

    async def _tunnel(self, host: str, port: int) -> Wire:
        u, wire = urlsplit(self.proxy), Wire()
        await asyncio.get_running_loop().create_connection(
            lambda: wire, u.hostname, u.port, happy_eyeballs_delay=0.25, ssl=httpx.create_ssl_context() if u.scheme == "https" else None)
        try:
            login = ""
            if u.username:
                word = base64.b64encode(f"{unquote(u.username)}:{unquote(u.password or '')}".encode()).decode()
                login = f"Proxy-Authorization: Basic {word}\r\n"
            wire.transport.write(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n{login}\r\n".encode())
            head = b""
            while b"\r\n\r\n" not in head:
                part = await wire.read()
                if not part or len(head) > 65536:
                    raise httpx.ProxyError("the proxy hung up")
                head += part
            line = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ", 1)[-1]
            if not line.startswith("2"):
                raise httpx.ProxyError(line)
            return wire
        except BaseException:
            wire.transport.abort()
            raise

    # ---- the spare ones
    def keep(self, host: str, port: int = 443, n: int = 1, secure: bool = True) -> None:
        """Have this many waiting for the next minute, and replace them before they get old."""
        if not self.closed:
            self.wanted[host, port, secure] = (time.monotonic() + KEEP, n)
            self._fill((host, port, secure))
            self._watch()

    def _spare(self, u: httpx.URL) -> None:
        """A request has just used one."""
        secure = u.scheme == "https"
        where = (u.host, u.port or (443 if secure else 80), secure)
        if self.always:
            self.keep(*where[:2], self.always, secure)
        elif where in self.wanted:
            self._fill(where)

    def _fill(self, where: Where) -> None:
        until, n = self.wanted[where]
        if time.monotonic() > until:
            del self.wanted[where]
            return
        tasks = self.opening.setdefault(where, [])
        n -= sum(w.good() and w.left() > 4 for w in self.idle.get(where, ()))  # one that gets old is replaced before it goes
        while len(tasks) < n:
            t = asyncio.create_task(self._open(where, 10))
            tasks.append(t)
            t.add_done_callback(partial(self._opened, where))

    def _opened(self, where: Where, t: asyncio.Task) -> None:
        bad = t.cancelled() or t.exception() is not None  # looked at, or Python complains
        if t in (tasks := self.opening.get(where, [])):   # else a request has taken it already, and reports the problem
            tasks.remove(t)
            if bad:
                self.wanted.pop(where, None)  # don't keep knocking: the next request, or the race, tries again
            elif self.closed:
                t.result().transport.abort()
            else:
                self.idle.setdefault(where, []).append(t.result())

    def _watch(self) -> None:
        if self.keeper is None or self.keeper.done():
            self.keeper = asyncio.create_task(self._keeper())

    async def _keeper(self) -> None:
        while not self.closed and (self.wanted or any(self.idle.values())):
            await asyncio.sleep(1)
            for line in self.idle.values():
                for wire in [w for w in line if not w.good() or w.left() < 1.5]:
                    line.remove(wire)
                    wire.transport.close()
            for where in list(self.wanted):
                self._fill(where)

    async def settled(self) -> bool:
        """Wait until the spare ones are open (or failed). Is one?"""
        if tasks := [t for line in self.opening.values() for t in line]:
            await asyncio.wait(tasks, timeout=10)
            await asyncio.sleep(0)
        return any(w.good() for line in self.idle.values() for w in line)

    async def aclose(self) -> None:
        self.closed = True
        for t in [self.keeper, *(t for line in self.opening.values() for t in line)]:
            if t:
                t.cancel()
        for wire in [w for line in self.idle.values() for w in line]:
            wire.transport.abort()
        self.idle.clear()
        await asyncio.sleep(0)


def client(proxy: str | None, timeout: float, spares: int = 0) -> httpx.AsyncClient:
    """A web client for one registrar. `spares`: connections to have waiting at all times, where it hangs up after every
    answer. The others get them while a race is on: keep()."""
    if not DIRECT or not proxy and getproxies().keys() & {"https", "all"}:
        return httpx.AsyncClient(timeout=timeout, proxy=proxy, limits=OPEN)  # a proxy of the computer itself: httpx knows the way
    return httpx.AsyncClient(timeout=timeout, transport=Direct(proxy, min(3, spares)))


def ahead(c: httpx.AsyncClient) -> Direct | None:
    t = getattr(c, "_transport", None)
    return t if isinstance(t, Direct) else None
