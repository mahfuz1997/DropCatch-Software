"""The next connection is opened before it is needed, for registrars that hang up after every answer."""
import asyncio
import base64
from contextlib import asynccontextmanager

import httpcore
import httpx
import pytest

from dropcatch import ready
from dropcatch.registrars import REGISTRARS


class Plain(httpcore.AsyncNetworkStream):
    """Stands in for encryption, which needs a certificate."""

    def __init__(self, s):
        self.s = s
        self.read, self.write, self.aclose, self.get_extra_info = s.read, s.write, s.aclose, s.get_extra_info

    async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        return self


class Net(httpcore.AnyIOBackend):
    async def connect_tcp(self, *a, **kw):
        return Plain(await super().connect_tcp(*a, **kw))


class Far:
    """A proxy with a registrar behind it that hangs up after each answer."""

    def __init__(self, refuse=False):
        self.opened, self.asked, self.live, self.refuse, self.logins = 0, 0, [], refuse, set()

    async def serve(self, r, w):
        self.opened += 1
        self.live.append(w)
        try:
            head = (await r.readuntil(b"\r\n\r\n")).decode()
            self.logins.add(next((x.split()[-1] for x in head.split("\r\n") if x.startswith("Proxy-Auth")), ""))
            w.write(b"HTTP/1.1 407 No\r\n\r\n" if self.refuse else b"HTTP/1.1 200 OK\r\n\r\n")
            if not self.refuse:
                await r.readuntil(b"\r\n\r\n")
                self.asked += 1
                w.write(b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 2\r\n\r\nhi")
            await w.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        w.close()


@asynccontextmanager
async def far_side():
    f = Far()
    server = await asyncio.start_server(f.serve, "127.0.0.1", 0)
    f.url = f"http://me:pa%40ss@127.0.0.1:{server.sockets[0].getsockname()[1]}"
    yield f
    server.close()


def client(far):
    c = ready.client(far.url, 5)
    ready.ahead(c).net = Net()
    return c


async def test_a_request_finds_its_connection_open():
    async with far_side() as far:
        c = client(far)
        a = ready.ahead(c)
        for n in range(1, 4):
            assert (await c.get("https://registrar.test/")).text == "hi"
            await a.settled()
            assert (far.asked, far.opened) == (n, n + 1)  # one is waiting, and nothing was asked on it
        assert far.logins == {base64.b64encode(b"me:pa@ss").decode()}
        await c.aclose()
        assert not a.waiting


async def test_a_connection_the_other_side_closed_is_not_used():
    async with far_side() as far:
        c = client(far)
        a = ready.ahead(c)
        a.keep("registrar.test", 443)
        await a.settled()
        far.live[0].close()
        s = a.waiting[("registrar.test", 443)][0].result()
        for _ in range(100):
            if not s.good():
                break
            await asyncio.sleep(0.02)
        assert (await c.get("https://registrar.test/")).text == "hi" and far.asked == 1
        await c.aclose()


async def test_an_old_connection_is_replaced_and_an_unused_registrar_left_alone(monkeypatch):
    async with far_side() as far:
        monkeypatch.setattr(ready, "FRESH", 0.0)
        c = client(far)
        a = ready.ahead(c)
        a.keep("registrar.test", 443)
        await a.settled()
        assert (await c.get("https://registrar.test/")).text == "hi" and far.asked == 1  # opened a new one
        monkeypatch.setattr(ready, "KEEP", 0.0)
        await asyncio.wait_for(a.keepers[("registrar.test", 443)], 10)
        assert not a.waiting[("registrar.test", 443)]
        await c.aclose()


async def test_a_refusing_proxy_is_named_and_not_asked_over_and_over():
    async with far_side() as far:
        far.refuse = True
        c = client(far)
        with pytest.raises(httpx.ProxyError, match="407"):
            await c.get("https://registrar.test/")
        assert far.opened == 1 and not ready.ahead(c).keepers
        await c.aclose()


async def test_the_head_start_before_a_drop_sends_nothing():
    async with far_side() as far:
        reg = REGISTRARS["dynadot"](contact={}, proxy=far.url, api_key="k", threads=2)
        a = ready.ahead(reg.client)
        a.net = Net()
        assert await reg.warm()
        assert (far.opened, far.asked) == (2, 0) and list(a.waiting) == [("api.dynadot.com", 443)]
        await reg.aclose()
        assert ready.ahead(REGISTRARS["spaceship"](contact={}, api_key="k", api_secret="s", contact_id="c").client) is None


def test_a_proxy_of_the_computer_itself_keeps_working(monkeypatch):
    monkeypatch.setattr(ready, "getproxies", lambda: {"https": "http://10.0.0.1:1"})
    assert ready.ahead(ready.client(None, 5)) is None and ready.ahead(ready.client("http://1.2.3.4:5", 5))
