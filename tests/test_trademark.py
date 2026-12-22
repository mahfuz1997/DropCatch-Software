import httpx
import pytest
import respx
from conftest import FakePool, FakeReg, NullNotifier

from dropcatch.jobs import Watcher
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.registrars.base import CAUGHT
from dropcatch.scoring.service import ScoreService
from dropcatch.trademark import API, TOKEN_URL, Trademarks, query


def mark(text, status="REGISTERED"):
    return {"applicationNumber": "018000001", "status": status, "niceClasses": [9], "applicants": [{"name": "Acme SA"}],
            "wordMarkSpecification": {"verbalElement": text}}


@pytest.fixture
def tm(db):
    db.set_setting("trademarks", {"client_id": "id", "client_secret": "sec", "block": True})
    return Trademarks(db, ScoreService(db))


def answers(*marks, status=200):
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={"access_token": "tok", "expires_in": 3600}))
    return respx.get(API).mock(return_value=httpx.Response(status, json={"trademarks": list(marks), "totalElements": len(marks)}))


def test_every_usual_spelling_is_asked_and_dead_marks_are_not():
    q = query("solarpanel", ["solar", "panel"])
    for v in ('"solarpanel"', '"SOLAR PANEL"', '"Solar Panel"', '"SOLAR-PANEL"'):
        assert f"wordMarkSpecification.verbalElement=={v}" in q
    assert q.endswith("status=out=(WITHDRAWN,REFUSED,CANCELLED,SURRENDERED,EXPIRED,REMOVED_FROM_REGISTER)")


@respx.mock
async def test_a_made_up_registered_word_is_a_conflict_and_an_ordinary_word_is_only_noted(tm):
    route = answers(mark("ZORVEXA"), mark("Zorvexa Plus"))
    r = await tm.look("zorvexa.com")
    assert r["level"] == "conflict" and [m["mark"] for m in r["marks"]] == ["ZORVEXA"]
    sent = route.calls.last.request
    assert sent.headers["authorization"] == "Bearer tok" and sent.headers["x-ibm-client-id"] == "id"
    assert "Acme SA" in await tm.why_not("zorvexa.com")
    answers(mark("RIVER"))
    assert (await tm.look("river.com"))["level"] == "common" and await tm.why_not("river.com") is None
    answers()
    assert (await tm.look("kivora.net"))["level"] == "clear"


@respx.mock
async def test_no_answer_never_holds_a_purchase_back_and_isnt_stored(tm):
    route = answers(status=500)
    assert await tm.why_not("zorvexa.com") is None and tm.known("zorvexa.com") is None and "500" in tm.error
    assert await tm.why_not("zorvexa.com") is None and route.call_count == 1  # and it doesn't wait again at once


async def test_without_a_key_or_switched_off_nothing_is_asked(db):
    t = Trademarks(db, ScoreService(db))
    assert await t.why_not("zorvexa.com") is None
    db.set_setting("trademarks", {"client_id": "id", "client_secret": "s", "block": False})
    assert await t.why_not("zorvexa.com") is None


@respx.mock
async def test_auto_register_leaves_a_conflict_alone_but_your_own_click_buys_it(db, tm):
    answers(mark("ZORVEXA"))

    class Rdap:
        async def lookup_any(self, d):
            return DomainState(d, Stage.AVAILABLE)
    reg = FakeReg(outcomes=(CAUGHT,))
    n = NullNotifier()
    w = Watcher(db, FakePool([reg]), n, Rdap(), None)
    w.trademarks = tm
    w.add(["zorvexa.com"], 15, "fake", min_score=0)
    assert tm.due() == ["zorvexa.com"]
    await w.check(1)
    row = db.one("SELECT * FROM watches")
    assert reg.calls == 0 and row["status"] == "available" and "registered EU trademark" in row["note"]
    assert n.sent and tm.due() == []
    assert (await w.register_now(1, manual=True))["ok"]
