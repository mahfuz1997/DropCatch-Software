from datetime import timedelta

import httpx
import pytest
import respx
from conftest import FakePool, NullNotifier

from dropcatch.backorders import Backorders
from dropcatch.clock import utcnow
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.registrars.dynadot import DynadotRegistrar, v2_signature

URL = "https://api.dynadot.com/restful/v2/aftermarket/backorders/requests"


class Rdap:
    state = None

    async def lookup_any(self, d):
        if self.state is None:
            raise RuntimeError("no answer")
        return self.state


@pytest.fixture
def bo(db):
    db.save_account("dynadot", {"api_key": "k", "api_secret": "s"})
    return Backorders(db, FakePool([DynadotRegistrar(api_key="k", api_secret="s")]), Rdap(), NullNotifier())


def status(db):
    return {r["service"]: r["status"] for r in db.q("SELECT * FROM backorders")}


def test_the_best_names_about_to_drop_are_offered_once(db, bo):
    today, past = utcnow().date().isoformat(), (utcnow() - timedelta(days=2)).date().isoformat()
    row = lambda d, s, day, st="pending_delete": {"domain": d, "score": s, "kind": "expiring", "status": st, "drop_day": day}  # noqa: E731
    db.set_setting("droplists_state", {"rows": [row("good.com", 80, today), row("best.com", 95, today), row("low.com", 40, today),
                                                row("gone.com", 99, past), row("kept.com", 99, today, "taken")]})
    assert [r["domain"] for r in bo.candidates()] == ["best.com", "good.com"]
    bo.add(["best.com"], "dropcatch")
    assert [r["domain"] for r in bo.candidates()] == ["good.com"]
    [r] = bo.rows()
    assert r["link"] == "https://www.dropcatch.com/domain/best.com" and r["drop_at"].startswith(today)


async def test_when_a_name_drops_is_looked_up_once_for_all_orders(db, bo, monkeypatch):
    soon, day = (utcnow() + timedelta(days=2)).isoformat(), (utcnow() + timedelta(days=3)).date().isoformat()
    db.set_setting("droplists_state", {"rows": [{"domain": "listed.com", "drop_day": day}, {"domain": "timed.com", "drop": soon, "drop_day": day},
                                                {"domain": "both.com", "drop_day": day}, {"domain": "other.com", "drop_day": day}, {"domain": "none.com"}]})
    db.x("INSERT INTO watches(domain, registrar, estimated_drop) VALUES ('both.com', 'dryrun', ?)", (soon,))
    names = ["listed.com", "timed.com", "both.com", "none.com", "unknown.com"]
    want = {"listed.com": f"{day}T18:00:00+00:00", "timed.com": soon, "both.com": soon}  # your own watch knows better than the list
    assert bo._drops(names) == want
    look, asked = bo._drops, []
    monkeypatch.setattr(bo, "_drops", lambda n: asked.append(list(n)) or look(n))
    bo.add(names, "dropcatch")
    assert asked == [names]  # the long list is read once, not for every name
    assert {r["domain"]: r["drop_at"] for r in db.q("SELECT * FROM backorders") if r["drop_at"]} == want


async def test_after_the_drop_the_registry_says_which_service_got_it(db, bo):
    bo.add(["a.com"], "dropcatch")
    bo.add(["a.com"], "snapnames")
    assert await bo.look("a.com") is None and set(status(db).values()) == {"placed"}  # no answer changes nothing
    bo.rdap.state = DomainState("a.com", Stage.ACTIVE, registered=utcnow() - timedelta(days=900), registrar="Old Inc")
    await bo.look("a.com")
    assert set(status(db).values()) == {"placed"}  # still the old owner's
    bo.rdap.state = DomainState("a.com", Stage.ACTIVE, registered=utcnow(), registrar="DropCatch.com 1021 LLC")
    assert await bo.look("a.com") == "caught"
    assert status(db) == {"dropcatch": "caught", "snapnames": "lost"} and len(bo.notifier.sent) == 1


async def test_a_name_nobody_caught_is_reported_free(db, bo):
    bo.add(["a.com"], "namejet")
    bo.rdap.state = DomainState("a.com", Stage.AVAILABLE)
    assert await bo.look("a.com") == "free" and "still free" in bo.notifier.sent[0][1]


def test_a_won_name_goes_to_the_portfolio_at_what_it_cost(db, bo):
    bo.add(["a.com"], "dropcatch")
    bo.edit(1, "won", "69")
    p = db.one("SELECT * FROM portfolio")
    assert p["domain"] == "a.com" and p["cost"] == 69 and p["registrar"] == "dropcatch"
    bo.edit(1, "won")
    assert db.one("SELECT COUNT(*) n FROM purchases")["n"] == 1


@respx.mock
async def test_an_order_at_dynadot_is_signed_and_tracked_only_when_accepted(db, bo):
    route = respx.post(f"{URL}/a.com").mock(return_value=httpx.Response(200, json={"code": "200", "message": "Success"}))
    respx.post(f"{URL}/b.com").mock(return_value=httpx.Response(400, json={"code": 400, "message": "Bad Request",
                                                                          "error": {"description": "not in pending delete"}}))
    res = await bo.place(["a.com", "b.com"])
    assert [(r["domain"], r["ok"]) for r in res] == [("a.com", True), ("b.com", False)] and "pending delete" in res[1]["message"]
    q = route.calls.last.request
    assert q.content == b"{}" and q.headers["x-signature"] == v2_signature("k", "s", "/restful/v2/aftermarket/backorders/requests/a.com", "{}")
    assert [r["domain"] for r in bo.rows()] == ["a.com"]
    respx.delete(f"{URL}/a.com").mock(return_value=httpx.Response(200, json={"code": "200"}))
    assert (await bo.cancel(1))["ok"] and status(db) == {"dynadot": "cancelled"}


async def test_the_stop_button_stops_backorders_too(db, bo):
    db.set_setting("spending", {**db.setting("spending"), "stopped": True})
    with pytest.raises(ValueError, match="stopped"):
        await bo.place(["a.com"])


@respx.mock
async def test_orders_placed_on_dynadots_site_are_added(db, bo):
    respx.get(URL).mock(return_value=httpx.Response(200, json={"code": "200", "data": {"backorder_request_list": [
        {"domain_name": "TestDrop.com", "cut_off_time": 1903914140000, "backorder_request_status": "Active"}]}}))
    assert await bo.sync() == {"found": 1, "added": 1}
    assert await bo.sync() == {"found": 1, "added": 0}
    [r] = bo.rows()
    assert r["domain"] == "testdrop.com" and r["drop_at"].startswith("2030")
    respx.get(URL).mock(side_effect=httpx.ConnectError("no connection"))
    with pytest.raises(ValueError, match="Dynadot didn't answer"):  # words you can read, not an error 500
        await bo.sync()


@respx.mock
async def test_without_the_secret_key_the_older_api_places_the_order(db):
    r = respx.get("https://api.dynadot.com/api3.json").mock(return_value=httpx.Response(200, json={
        "AddBackorderRequestResponse": {"ResponseCode": 0, "Status": "success"}}))
    assert await DynadotRegistrar(api_key="k").backorder("a.com") == (True, "")
    assert dict(r.calls.last.request.url.params) == {"key": "k", "command": "add_backorder_request", "domain": "a.com"}
    respx.get("https://api.dynadot.com/api3.json").mock(side_effect=httpx.ReadTimeout("x"))
    ok, why = await DynadotRegistrar(api_key="k").backorder("a.com")
    assert not ok and "before trying again" in why
