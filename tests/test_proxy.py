"""Your own proxy for chosen accounts, and what the go-live check says when no answer comes."""
import asyncio
import base64

import httpx
import pytest
from test_golive import CONTACT, make, ok
from test_web import H, client, login  # noqa: F401

from dropcatch import proxy
from dropcatch.engine import RegistrarPool
from dropcatch.registrars import REGISTRARS


def test_proxy_addresses_in_any_form():
    want = "http://me:pa%40ss@203.0.113.10:3128"
    assert proxy.clean("http://me:pa%40ss@203.0.113.10:3128/") == proxy.clean("203.0.113.10:3128:me:pa@ss") == want
    assert proxy.clean("203.0.113.10:3128") == "http://203.0.113.10:3128" and proxy.clean(" ") == ""
    assert proxy.place(want) == "203.0.113.10:3128"
    for bad in ("socks5://203.0.113.10:1080", "http://203.0.113.10", "nonsense", "http://a:b@c:99999"):
        with pytest.raises(ValueError):
            proxy.clean(bad)


def test_only_accounts_that_ask_for_it_use_the_proxy(db):
    url = "http://me:word@203.0.113.10:3128"
    db.save_account("dynadot", {"api_key": "k", "use_proxy": True})
    db.save_account("spaceship", {"api_key": "k", "api_secret": "s", "contact_id": "c"})
    pool = RegistrarPool(db)
    with pytest.raises(ValueError, match="no proxy is set up"):  # never silently over the normal connection
        pool.get("dynadot")
    db.set_setting("proxy", {"proxy_url": url})
    assert pool.get("dynadot").via == url and pool.get("spaceship").via is None
    assert not REGISTRARS["epp"].takes_proxy and "use_proxy" in [f["name"] for f in REGISTRARS["godaddy"].describe()["fields"]]


async def test_requests_really_go_through_it_and_a_wrong_login_is_named():
    seen = []
    good = "Basic " + base64.b64encode(b"me:word").decode()

    async def serve(r, w):
        head = (await r.readuntil(b"\r\n\r\n")).decode()
        seen.append(head.split("\r\n")[0])
        yes = f"proxy-authorization: {good}".lower() in head.lower()
        w.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n" if yes else b"HTTP/1.1 407 Proxy Authentication Required\r\nContent-Length: 0\r\n\r\n")
        await w.drain()
        w.close()
    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    ask = lambda pw: REGISTRARS["dynadot"](contact={}, proxy=f"http://me:{pw}@127.0.0.1:{port}", api_key="k").check("a.com")  # noqa: E731
    a, b = await ask("word"), await ask("wrong")
    server.close()
    assert a.available is None and "couldn't reach Dynadot" in a.message and "refused the user name" in b.message
    assert seen[0].startswith("CONNECT api.dynadot.com:443") and "word" not in a.message + b.message.replace("password", "")
    c = await ask("word")
    assert "doesn't answer" in c.message


async def test_one_lost_answer_is_asked_again(respx_mock):
    r = respx_mock.get("https://api.dynadot.com/api3.json").mock(side_effect=[
        httpx.ReadTimeout("x"), ok(AccountInfoResponse={"ResponseCode": 0, "Status": "success", "AccountInfo": {"AccountBalance": "$50.00"}})])
    notes = await make("dynadot", api_key="k").ready()
    assert r.call_count == 2 and "fail" not in [n.level for n in notes]
    r.mock(side_effect=httpx.ReadTimeout("x"))
    bad = [n for n in await make("dynadot", api_key="k").ready() if n.level == "fail"]
    assert len(bad) == 1 and bad[0].unsure and "Tried twice" in bad[0].text


async def test_an_empty_contact_is_one_line_and_the_token_is_still_checked(respx_mock):
    respx_mock.get(url__regex=r".*/v3/domains/check-availability.*").mock(return_value=ok(available=True))
    notes = await REGISTRARS["godaddy"](contact={}, pat="t").ready()
    bad = [n for n in notes if n.level == "fail"]
    assert len(bad) == 1 and bad[0].link == "/settings" and any("token works" in n.text for n in notes)
    some = await REGISTRARS["godaddy"](contact={**CONTACT, "city": "", "email": ""}, pat="t").ready()
    assert [n.text for n in some if n.level == "fail"] == ["Fill in under Registrant contact in Settings: email, city"]


def test_the_login_of_the_proxy_never_comes_back(client, monkeypatch):  # noqa: F811
    login(client)
    assert client.put("/api/proxy", json={"url": "socks5://1.2.3.4:1"}, headers=H).status_code == 400
    r = client.put("/api/proxy", json={"url": "http://me:hidden-word@203.0.113.10:3128", "ip": "203.0.113.10"}, headers=H)
    assert r.json() == {"place": "203.0.113.10:3128", "ip": "203.0.113.10", "login": True, "used_by": []}
    client.put("/api/accounts/dynadot", json={"config": {"api_key": "k", "use_proxy": True}}, headers=H)
    assert client.get("/api/proxy").json()["used_by"] == ["dynadot"]
    assert all("hidden-word" not in client.get(u).text for u in ("/api/proxy", "/api/settings", "/api/accounts"))

    async def tried(db, url):
        return {"ok": url.endswith("@203.0.113.10:3128")}
    monkeypatch.setattr(proxy, "test", tried)
    assert client.post("/api/proxy/test", json={}, headers=H).json()["ok"]  # the saved one
    client.delete("/api/proxy", headers=H)
    assert client.get("/api/proxy").json() == {"place": "", "ip": "", "login": False, "used_by": []}
