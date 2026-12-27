"""Settings and accounts saved while a race is on: it goes on with the new ones."""
import asyncio
import struct
import time
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from dropcatch import engine
from dropcatch.clock import utcnow
from dropcatch.engine import Racer, RegistrarPool
from dropcatch.lanes import Lane
from dropcatch.registrars import REGISTRARS, epp
from dropcatch.registrars.base import CAUGHT, RegisterResult
from dropcatch.web.app import create_app

H = {"X-Requested-With": "dropcatch"}
KEY = {"api_key": "one", "drop_api": False}


@pytest.fixture
def sent(monkeypatch):
    """The API key of every request that reaches the registrar, whichever connection it takes."""
    got = []

    def answer(rq):
        got.append(rq.url.params.get("key"))
        return httpx.Response(200, json={"reply": {"code": 261, "detail": "domain is not available"}})
    monkeypatch.setattr("dropcatch.ready.client", lambda *a, **k: httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    return got


@pytest.fixture
def client(tmp_path, sent):
    with TestClient(create_app(str(tmp_path / "w.db"), start_services=False)) as c:
        assert c.post("/api/auth/setup", json={"username": "admin", "password": "correct horse"}).status_code == 200
        assert c.put("/api/accounts/namesilo", headers=H, json={"config": KEY}).status_code == 200
        yield c


def race(c, sent):
    r = c.post("/api/races", headers=H, json={"domains": "zzexample.com", "registrars": ["namesilo"], "interval_ms": 50, "max_seconds": 20})
    assert r.status_code == 200
    wait_for(lambda: sent)
    return r.json()["id"]


def wait_for(what):
    end = time.monotonic() + 8
    while not what() and time.monotonic() < end:
        time.sleep(0.02)
    assert what()


def errors(c, rid):
    return [r["message"] for r in c.app.state.svc.db.q("SELECT message FROM attempts WHERE kind='race' AND ref_id=? AND status='error'", (rid,))]


def test_a_race_goes_on_when_settings_are_saved(client, sent):
    rid = race(client, sent)
    assert client.put("/api/settings", headers=H, json={"contact": {"first_name": "Ann"}}).status_code == 200
    n = len(sent)
    wait_for(lambda: len(sent) > n + 1)
    assert client.app.state.svc.pool.get("namesilo").contact["first_name"] == "Ann" and not errors(client, rid)


def test_a_race_goes_on_with_the_new_key_when_its_account_is_saved(client, sent):
    rid = race(client, sent)
    assert client.put("/api/accounts/namesilo", headers=H, json={"config": {**KEY, "api_key": "two"}}).status_code == 200
    wait_for(lambda: sent.count("two") > 1)
    assert not errors(client, rid)


@pytest.mark.parametrize("off", ["deleted", "switched off"])
def test_an_account_that_is_gone_gets_no_more_orders(client, sent, off):
    rid = race(client, sent)
    if off == "deleted":
        assert client.delete("/api/accounts/namesilo", headers=H).status_code == 200
    else:
        assert client.put("/api/accounts/namesilo", headers=H, json={"config": KEY, "enabled": False}).status_code == 200
    wait_for(lambda: errors(client, rid))
    n = len(sent)
    time.sleep(1.5)
    assert len(sent) == n


async def test_what_is_known_about_open_orders_and_the_queue_stays(db, sent, monkeypatch):
    monkeypatch.setattr(engine, "LINGER", 0.05)
    db.save_account("namesilo", KEY)
    pool = RegistrarPool(db)
    reg = pool.get("namesilo")
    before, lane, key = reg.client, Lane.of(reg), reg.idem("a.com")
    pool.refresh()
    assert reg.client is before  # nothing changed: the connections stay open

    async def done():
        return RegisterResult(CAUGHT, "registered")
    reg._unsure.add("a.com")
    reg._orders["b.com"] = (time.monotonic(), done)
    db.save_account("namesilo", {**KEY, "api_key": "two"})
    pool.refresh("namesilo")
    assert pool.get("namesilo") is reg and reg.config["api_key"] == "two" and reg.client is not before
    assert Lane.of(reg) is lane and reg.idem("a.com") == key and "a.com" in reg._unsure
    assert (await reg.register("b.com")).ok and not sent  # looked at again, not ordered twice
    assert not before.is_closed  # requests may still be on their way
    await asyncio.sleep(0.2)
    assert before.is_closed and not reg.client.is_closed
    await pool.aclose()
    assert reg.client.is_closed


async def test_a_race_on_a_test_account_never_moves_to_the_real_one(db, sent):
    db.save_account("dynadot", {"api_key": "k", "sandbox": True})
    pool = RegistrarPool(db)
    test = pool.get("dynadot")
    assert test.config.get("sandbox")
    db.save_account("dynadot", {"api_key": "k", "sandbox": False})
    pool.refresh("dynadot")
    assert pool.get("dynadot") is not test and test.config["sandbox"]
    await asyncio.sleep(0.05)
    assert test.client.is_closed
    await pool.aclose()


async def test_a_saved_account_can_be_opened_from_a_worker_thread(db, sent):
    db.save_account("namesilo", KEY)
    pool = RegistrarPool(db)
    old = pool.get("namesilo").client
    db.save_account("namesilo", {**KEY, "api_key": "two"})
    assert (await asyncio.to_thread(pool.get, "namesilo")).config["api_key"] == "two"
    await pool.aclose()
    assert old.is_closed


async def test_the_racer_itself_uses_the_new_connection(db, sent):
    db.save_account("namesilo", KEY)
    pool = RegistrarPool(db)
    r = Racer(db, "race", 1, ["zzexample.com"], [pool.get("namesilo")], 20, utcnow() + timedelta(seconds=1.5))
    t = asyncio.create_task(r.run())
    await asyncio.sleep(0.4)
    db.save_account("namesilo", {**KEY, "api_key": "two"})
    pool.refresh("namesilo")
    await t
    assert "one" in sent and sent[-1] == "two" and pool.get("namesilo").racing == 0
    await pool.aclose()


class EppServer:
    """A stand-in on this computer. Notes every login and every order that arrives."""

    def __init__(self, monkeypatch, quiet=False):
        self.logins, self.orders, self.quiet = 0, 0, quiet
        real = asyncio.open_connection

        async def here(host, port, ssl=None):
            return await real("127.0.0.1", self.port)
        monkeypatch.setattr("dropcatch.registrars.epp.asyncio.open_connection", here)

    async def __aenter__(self):
        self.server = await asyncio.start_server(self.serve, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_):
        self.server.close()

    async def serve(self, r, w):
        try:
            w.write(epp.frame("<epp><greeting/></epp>"))
            while True:
                (n,) = struct.unpack(">I", await r.readexactly(4))
                xml = (await r.readexactly(n - 4)).decode()
                self.logins += "<login>" in xml
                self.orders += "<create>" in xml
                if "<create>" in xml and self.quiet:
                    continue
                code, msg = ("2302", "Object exists") if "<create>" in xml else ("1000", "OK")
                w.write(epp.frame(f'<epp><response><result code="{code}"><msg>{msg}</msg></result></response></epp>'))
        except (EOFError, OSError):
            w.close()


EPP = {"host": "epp.example", "client_id": "me", "password": "one", "registrant": "c1"}


async def test_an_epp_account_that_is_gone_does_not_connect_again(db, monkeypatch):
    async with EppServer(monkeypatch) as server:
        db.save_account("epp", EPP)
        pool = RegistrarPool(db)
        r = Racer(db, "race", 1, ["zzexample.com"], [pool.get("epp")], 50, utcnow() + timedelta(seconds=2))
        t = asyncio.create_task(r.run())
        await asyncio.sleep(0.7)
        assert server.orders and server.logins == 1
        pool.invalidate("epp")  # deleted, or switched off
        await asyncio.sleep(0.1)
        n = server.orders
        await t
        assert (server.orders, server.logins) == (n, 1)


async def test_an_epp_order_under_way_when_the_account_goes_may_have_gone_through(db, monkeypatch):
    async with EppServer(monkeypatch, quiet=True) as server:
        reg = REGISTRARS["epp"](**EPP)
        await reg.warm()
        t = asyncio.create_task(reg.register("a.com"))
        while not server.orders:
            await asyncio.sleep(0.01)
        await reg.aclose()
        assert (await t).status == "timeout" and "a.com" in reg._unsure
        assert (await reg.register("a.com")).status == "error"
        assert (server.orders, server.logins) == (1, 1)


async def test_an_epp_account_saved_again_goes_on_with_a_new_login(db, monkeypatch):
    async with EppServer(monkeypatch) as server:
        db.save_account("epp", EPP)
        pool = RegistrarPool(db)
        reg = pool.get("epp")
        assert (await reg.register("a.com")).status == "taken"
        db.save_account("epp", {**EPP, "password": "two"})
        pool.refresh("epp")
        assert (await reg.register("a.com")).status == "taken" and server.logins == 2
        await pool.aclose()
