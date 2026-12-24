"""Requests to a registrar: on connections that are open before they are needed, written in one piece, and never sent twice."""
import asyncio
import base64
import gzip
import ssl
from contextlib import asynccontextmanager

import httpx
import pytest
import trustme

from dropcatch import ready
from dropcatch.registrars import REGISTRARS
from dropcatch.registrars.base import TIMEOUT

CA = trustme.CA()  # certificates for localhost that only these tests know
LOCAL = CA.issue_cert("localhost", "127.0.0.1")


@pytest.fixture(autouse=True)
def _direct(monkeypatch, tmp_path):
    monkeypatch.setattr(ready, "DIRECT", True)
    monkeypatch.setattr(ready, "getproxies", dict)
    CA.cert_pem.write_to_path(tmp_path / "ca.pem")
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "ca.pem"))


class Far:
    """A registrar. `answer` is what it writes back; None hangs up without a word, a number waits that long first."""

    def __init__(self):
        self.opened, self.live, self.heads, self.pieces, self.logins = 0, [], [], [], set()
        self.answer, self.hang_up, self.proxy, self.refuse = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nhi", False, False, False

    async def serve(self, r, w):
        self.opened += 1
        self.live.append(w)
        try:
            if self.proxy:
                head = (await r.readuntil(b"\r\n\r\n")).decode()
                self.logins.add(next((x.split()[-1] for x in head.split("\r\n") if x.startswith("Proxy-Auth")), ""))
                w.write(b"HTTP/1.1 407 No\r\n\r\n" if self.refuse else b"HTTP/1.1 200 OK\r\n\r\n")
                if self.refuse:
                    return
            while part := await r.read(65536):
                self.pieces.append(part)
                head, _, body = part.partition(b"\r\n\r\n")
                self.heads.append(head.decode().split("\r\n")[0])
                a = self.answer(self.heads[-1], body) if callable(self.answer) else self.answer
                if isinstance(a, float):
                    await asyncio.sleep(a)
                elif a is None:
                    return
                else:
                    w.write(a)
                if self.hang_up:
                    return
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            w.close()


@asynccontextmanager
async def far_side(tls=False, **kw):
    f = Far()
    f.__dict__.update(kw)
    ctx = None
    if tls:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        LOCAL.configure_cert(ctx)
    server = await asyncio.start_server(f.serve, "127.0.0.1", 0, ssl=ctx)
    f.port = server.sockets[0].getsockname()[1]
    f.url = f"http{'s' * tls}://localhost:{f.port}/"
    f.via = f"http://me:pa%40ss@127.0.0.1:{f.port}"
    f.where = ("localhost", f.port, tls)
    try:
        yield f
    finally:
        server.close()


@asynccontextmanager
async def client(proxy=None, timeout=5, spares=0):
    c = ready.client(proxy, timeout, spares)
    try:
        yield c, ready.ahead(c)
    finally:
        await c.aclose()


@pytest.mark.parametrize("tls", [False, True])
async def test_one_connection_carries_all_requests_and_each_leaves_in_one_piece(tls):
    async with far_side(tls) as far, client() as (c, a):
        for n in range(1, 4):
            r = await c.post(far.url, json={"name": "bluehouse.com"}, headers={"X-Key": "k"})
            assert (r.text, r.status_code, r.http_version, r.reason_phrase) == ("hi", 200, "HTTP/1.1", "OK")
            assert (far.opened, len(far.pieces)) == (1, n)
        assert far.pieces[0].endswith(b'{"name":"bluehouse.com"}') and b"X-Key: k" in far.pieces[0]
        assert len(a.idle[far.where]) == 1


async def test_a_certificate_of_someone_else_is_refused(monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE")
    async with far_side(True) as far, client() as (c, _):
        with pytest.raises(httpx.ConnectError, match="CERTIFICATE_VERIFY_FAILED"):
            await c.get(far.url)
        assert not far.pieces


@pytest.mark.parametrize("answer, text", [
    (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n2\r\nde\r\n0\r\n\r\n", "abcde"),
    (b"HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 103 Early Hints\r\nLink: x\r\n\r\nHTTP/1.1 200 OK\r\nContent-Length: 1\r\n\r\nz", "z"),
    (b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\nContent-Length: %d\r\n\r\n%s" % (len(z := gzip.compress(b"packed" * 50, mtime=0)), z), "packed" * 50),
    (b"HTTP/1.1 204 No Content\r\n\r\n", ""),
])
async def test_every_way_to_answer_is_read_and_the_connection_kept(answer, text):
    async with far_side(answer=answer) as far, client() as (c, _):
        for _ in range(2):
            assert (await c.get(far.url)).text == text
        assert far.opened == 1


async def test_an_answer_that_ends_with_the_connection():
    async with far_side(answer=b"HTTP/1.0 200 OK\r\n\r\nall of it", hang_up=True) as far, client() as (c, a):
        for n in (1, 2):
            assert (await c.get(far.url)).text == "all of it" and far.opened == n
        assert not any(a.idle.values())
    async with far_side(answer=b"HTTP/1.1 200 OK\r\nContent-Length: 50\r\n\r\nonly a part", hang_up=True) as far, client() as (c, _):
        with pytest.raises(httpx.RemoteProtocolError):
            await c.get(far.url)


async def test_many_at_once_each_get_their_own_answer():
    def answer(line, body):
        word = line.split()[1].encode()
        return b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s" % (len(word), word)
    async with far_side(answer=answer) as far, client() as (c, a):
        for _ in range(3):
            got = await asyncio.gather(*(c.get(f"{far.url}n{i}") for i in range(40)))
            assert [r.text for r in got] == [f"/n{i}" for i in range(40)]
        assert far.opened <= 40 and len(a.idle[far.where]) == far.opened


async def test_a_request_without_an_answer_is_not_sent_again():
    """It may have bought the name. What happened to it is asked separately (Registrar.settle)."""
    async with far_side(answer=None) as far, client() as (c, a):
        with pytest.raises(httpx.RemoteProtocolError, match="without sending a response"):
            await c.post(far.url, json={})
        assert len(far.pieces) == 1 and not any(a.idle.values())
        far.answer = 5.0
        with pytest.raises(httpx.ReadTimeout):
            await c.get(far.url, timeout=0.1)
        t = asyncio.create_task(c.get(far.url))
        while len(far.pieces) < 3:
            await asyncio.sleep(0.01)
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
        assert not any(a.idle.values())  # an answer that comes later must not be taken for that of the next request
        far.answer = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"
        assert (await c.get(far.url)).text == "ok"
        assert len(far.pieces) == 4 and a.room._value == ready.MOST


async def test_what_an_order_says_when_nobody_answers():
    async with far_side(answer=None) as far:
        reg = REGISTRARS["porkbun"](contact={}, api_key="k", secret_key="s")

        async def _register(domain, years, coupon=""):
            await reg.client.post(far.url, json={})
        reg._register = _register
        res = await reg.register("bluehouse.com")
        assert res.status == TIMEOUT and "bluehouse.com" in reg._unsure and len(far.pieces) == 1
        await reg.aclose()


async def test_nobody_there():
    async with far_side() as far:
        pass
    async with client() as (c, _):
        with pytest.raises(httpx.ConnectError):
            await c.get(far.url)


async def test_a_request_finds_its_connection_open():
    async with far_side(hang_up=True, proxy=True) as far, client(far.via, spares=1) as (c, a):
        for n in range(1, 4):
            assert (await c.get("http://registrar.test/")).text == "hi"
            assert await a.settled()
            assert (len(far.pieces), far.opened) == (n, n + 1)  # one is waiting, and nothing was asked on it
        assert far.logins == {base64.b64encode(b"me:pa@ss").decode()}
    assert not any(a.idle.values())


async def test_an_encrypted_connection_through_a_proxy():
    async with far_side(True) as far:
        async def tunnel(r, w):
            line = (await r.readuntil(b"\r\n\r\n")).split(b"\r\n")[0]
            assert line == f"CONNECT localhost:{far.port} HTTP/1.1".encode()
            r2, w2 = await asyncio.open_connection("127.0.0.1", far.port)
            w.write(b"HTTP/1.1 200 Connection established\r\n\r\n")

            async def pump(a, b):
                while x := await a.read(65536):
                    b.write(x)
                b.close()
            await asyncio.gather(pump(r, w2), pump(r2, w), return_exceptions=True)
        proxy = await asyncio.start_server(tunnel, "127.0.0.1", 0)
        async with client(f"http://127.0.0.1:{proxy.sockets[0].getsockname()[1]}") as (c, _):
            for _ in range(2):
                assert (await c.post(far.url, content=b"x")).text == "hi"
            assert far.opened == 1
        proxy.close()


async def test_a_connection_the_other_side_closed_is_not_used():
    async with far_side() as far, client() as (c, a):
        a.keep("localhost", far.port, 1, False)
        assert await a.settled()
        far.live[0].close()
        wire = a.idle[far.where][0]
        while wire.good():
            await asyncio.sleep(0.01)
        assert (await c.get(far.url)).text == "hi" and len(far.pieces) == 1


async def test_an_old_connection_is_replaced_before_it_goes_and_an_unused_registrar_left_alone(monkeypatch):
    async with far_side() as far, client() as (_, a):
        a.keep("localhost", far.port, 1, False)
        await a.settled()
        old = a.idle[far.where][0]
        old.at -= ready.FRESH - 3  # three seconds left
        a._fill(far.where)
        await a.settled()
        assert len(a.idle[far.where]) == 2 and a._waiting(far.where) is not old
        a.wanted[far.where] = (0.0, 1)  # the race is over
        old.at = -1e9
        await asyncio.wait_for(a.keeper, 10)
        assert not a.wanted and not any(a.idle.values()) and far.opened == 2 and not far.pieces


async def test_a_refusing_proxy_is_named_and_not_asked_over_and_over():
    async with far_side(proxy=True, refuse=True) as far, client(far.via, spares=1) as (c, a):
        with pytest.raises(httpx.ProxyError, match="407"):
            await c.get("http://registrar.test/")
        assert far.opened == 1 and not a.wanted


async def test_a_spare_connection_during_a_race_and_nothing_is_sent_on_it():
    async with far_side(answer=0.2) as far:
        reg = REGISTRARS["spaceship"](contact={}, api_key="k", api_secret="s", contact_id="c")
        a = ready.ahead(reg.client)
        a.ssl.check_hostname = False
        reg.homes = (f"https://localhost:{far.port}",)
        a.keep("localhost", far.port, 2, False)
        assert await a.settled() and (far.opened, far.pieces) == (2, [])
        ask = [asyncio.create_task(reg.client.get(far.url)) for _ in range(2)]
        await asyncio.sleep(0.1)
        assert far.opened == 4 and len(a.idle[far.where]) == 2  # both are in use, so two more wait
        for t in ask:
            t.cancel()
        await reg.aclose()


@pytest.mark.parametrize("key, more", [("dynadot", {"threads": 2}), ("spaceship", {"api_secret": "s", "contact_id": "c"})])
async def test_the_head_start_before_a_drop_sends_nothing(key, more):
    async with far_side(True) as far:
        reg = REGISTRARS[key](contact={}, api_key="k", **more)
        reg.homes = (f"https://localhost:{far.port}/",)
        assert await reg.warm()
        assert (far.opened, far.pieces) == (2, []) and list(ready.ahead(reg.client).idle) == [far.where]
        await reg.aclose()
        far.live.clear()
        reg = REGISTRARS[key](contact={}, api_key="k", **more)
        reg.homes = ("https://localhost:9/",)
        assert not await reg.warm()  # nobody there: no reason to stop, the race itself says what is wrong
        await reg.aclose()


def test_a_proxy_of_the_computer_itself_keeps_working(monkeypatch):
    monkeypatch.setattr(ready, "getproxies", lambda: {"https": "http://10.0.0.1:1"})
    assert ready.ahead(ready.client(None, 5)) is None and ready.ahead(ready.client("http://1.2.3.4:5", 5))
