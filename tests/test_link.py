import httpx
import pytest

from dropcatch import link
from dropcatch.db import DB
from dropcatch.jobs import Scheduler
from dropcatch.scoring.service import ScoreService
from dropcatch.web.app import create_app


@pytest.fixture
def pair(db, tmp_path):
    """A PC copy, and a server copy reached in memory instead of over the network."""
    app = create_app(str(tmp_path / "server.db"), start_services=False)
    far = app.state.svc
    far.db.save_account("porkbun", {"api_key": "SECRET-K", "secret_key": "SECRET-S"})
    key = link.new_key(far.db)
    near = link.Server(db, Scheduler(db, None, None), ScoreService(db), httpx.AsyncClient(transport=httpx.ASGITransport(app=app)))
    return near, far, key


async def test_the_link_key_opens_only_the_link_routes(pair):
    near, far, key = pair
    get = lambda p, k: near.client.get(f"https://s.example{p}", headers={"Authorization": f"Bearer {k}"})  # noqa: E731
    assert (await get("/api/link/state", "wrong")).status_code == 401
    ok = await get("/api/link/state", key)
    assert ok.status_code == 200 and "SECRET" not in ok.text and "hash" not in ok.text
    for p in ("/api/accounts", "/api/settings", "/api/watches"):
        assert (await get(p, key)).status_code == 401
    far.db.set_setting("link_key", {})
    assert (await get("/api/link/state", key)).status_code == 401 and (await get("/api/link/state", "")).status_code == 401


async def test_names_handed_over_are_watched_there_and_no_longer_here(pair, db: DB):
    near, far, key = pair
    await near.save("s.example", key)
    assert near.config()["url"] == "https://s.example"
    for d in ("a.com", "b.com"):
        db.x("INSERT INTO watches(domain, registrar) VALUES (?, 'auto')", (d,))
    db.x("INSERT INTO schedules(domain, start_at, end_at, interval_ms, registrar, status) VALUES ('a.com','x','y',500,'auto','running')")
    r = await near.send(["a.com"], {"mode": "auto", "min_score": 80})
    assert r["added"] == 1 and [w["domain"] for w in db.q("SELECT * FROM watches")] == ["b.com"]
    assert not db.q("SELECT * FROM schedules")
    w = far.db.one("SELECT * FROM watches")
    assert w["domain"] == "a.com" and w["registrar"] == "auto" and w["min_score"] == 80
    assert near.state()["server"]["watches"][0]["domain"] == "a.com"
    await near.drop("a.com")
    assert not far.db.q("SELECT * FROM watches")


async def test_a_moved_name_keeps_its_own_settings_and_this_copys_minimum(pair, db):
    near, far, key = pair
    await near.save("s.example", key)
    db.x("INSERT INTO watches(domain, registrar, mode, max_price, min_score) VALUES ('only-tell.com','auto','notify',NULL,NULL)")
    db.x("INSERT INTO watches(domain, registrar, mode, max_price, min_score) VALUES ('buy.com','auto','auto',30,82)")
    await near.send(["only-tell.com", "buy.com", "pasted.com"], {})
    w = {r["domain"]: r for r in far.db.q("SELECT * FROM watches")}
    assert w["only-tell.com"]["mode"] == "notify" and w["pasted.com"]["mode"] == "auto"
    assert (w["buy.com"]["max_price"], w["buy.com"]["min_score"]) == (30, 82)
    assert w["pasted.com"]["min_score"] == (ScoreService(db).threshold(None) or 0)


async def test_a_server_that_cannot_buy_refuses_and_the_name_stays_here(pair, db):
    near, far, key = pair
    await near.save("https://s.example/", key)
    far.db.x("DELETE FROM accounts")
    db.x("INSERT INTO watches(domain, registrar) VALUES ('a.com', 'auto')")
    with pytest.raises(ValueError, match="no registrar account"):
        await near.send(["a.com"], {})
    assert db.q("SELECT * FROM watches")


async def test_what_the_server_buys_counts_here_once(pair, db):
    near, far, key = pair
    await near.save("https://s.example", key)
    far.spending.record("a.com", "porkbun", 11.08, "watch")
    await near.refresh()
    await near.refresh()
    [p] = db.q("SELECT * FROM purchases")
    assert p["cost"] == 11.08 and p["source"] == "server" and db.one("SELECT * FROM portfolio")["domain"] == "a.com"


async def test_the_stop_button_reaches_the_server(pair):
    near, far, key = pair
    assert await near.stop_buying(True) == ""  # not linked: nothing to do
    await near.save("https://s.example", key)
    assert await near.stop_buying(True) == "" and far.db.setting("spending")["stopped"]
    near.db.set_setting("server", {"url": "https://s.example", "link_key": "old"})
    assert "refused the link key" in await near.stop_buying(True)


async def test_the_key_is_never_sent_in_the_clear_and_a_failed_link_is_not_saved(pair, db):
    near, _, _ = pair
    for bad in ("http://s.example", "", "ftp://x.y", "https://me:pw@s.example", "https://"):
        with pytest.raises(ValueError):
            await near.save(bad, "k")
    with pytest.raises(PermissionError):
        await near.save("https://s.example", "wrong")
    assert not near.linked() and link.check_url("http://127.0.0.1:3000/") == "http://127.0.0.1:3000"


async def test_a_name_on_the_never_buy_list_goes_to_the_server_as_an_alert(pair, db):
    near, far, key = pair
    await near.save("s.example", key)
    r = await near.send(["pornserver.com", "solarhome.com"], {"mode": "auto", "min_score": 0})
    assert r["held"] == ["pornserver.com"] and r["added"] == 2
    assert {w["domain"]: w["mode"] for w in far.db.q("SELECT * FROM watches")} == {"pornserver.com": "notify", "solarhome.com": "auto"}
