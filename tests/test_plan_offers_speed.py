import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from conftest import NullNotifier
from dropcatch import plan as P
from dropcatch.advice import LEARN, Advisor
from dropcatch.offers import Offers
from dropcatch.plan import Planner
from dropcatch.results import BEATEN, LATE, REFUSED, SLOW, Results
from dropcatch.speed import Speed, measure
from test_results import Rdap, Scores as S95, attempt

NOW = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
DAY, NEXT = (f"{NOW + timedelta(days=i):%Y-%m-%d}" for i in (0, 1))


class Prices:
    keywords: dict = {}
    usual = None

    def settings(self):
        return {"min_score": 95}

    def sales(self):
        return self


# -------------------------------------------------------------------- the day plan
@pytest.fixture
def planner(db, monkeypatch):
    monkeypatch.setattr(P, "utcnow", lambda: NOW)
    rows = [{"domain": d, "score": s, "status": st, "drop_day": day, "drop_order": o} for d, s, st, day, o in (
        ("harborlight.com", 97, "pending_delete", DAY, 50_000), ("cedarloan.com", 96, "pending_delete", DAY, 50_900),
        ("quietriver.io", 95, "pending_delete", DAY, None), ("maplebank.com", 81, "pending_delete", DAY, 9),
        ("weak.com", 60, "pending_delete", DAY, 7), ("tomorrow.com", 99, "pending_delete", NEXT, 7),
        ("gone.com", 99, "taken", DAY, 7))]
    db.set_setting("droplists_state", {"rows": rows})
    db.save_account("porkbun", {"api_key": "k", "secret_key": "s"})
    return Planner(db, Prices(), NullNotifier())


def test_the_plan_of_the_day(db, planner):
    db.x("INSERT INTO watches(domain, every_min, registrar, mode, status, score, estimated_drop) VALUES "
         "('cedarloan.com', 15, 'auto', 'auto', 'pending_delete', 96, ?)", (f"{DAY}T18:00:00+00:00",))
    db.x("INSERT INTO backorders(domain, service, status, drop_at) VALUES ('harborlight.com', 'dynadot', 'placed', ?)", (DAY,))
    rep = planner.report()
    by = {r["domain"]: r for r in rep["rows"]}
    assert rep["day"] == DAY and list(by) == ["harborlight.com", "cedarloan.com", "quietriver.io", "maplebank.com"]
    assert [by[d]["do"] for d in by] == ["both", "both", "race", "skip"]
    assert by["harborlight.com"]["at"].startswith(f"{DAY}T12:20:20") and by["quietriver.io"]["at"] is None
    assert by["harborlight.com"]["ordered"] and by["cedarloan.com"]["racing"]
    assert by["harborlight.com"]["crowd"] == 1 and by["quietriver.io"]["crowd"] == 0
    assert rep["room"] == {"names": 9, "money": 180.0}


def test_your_own_record_changes_the_advice(db, planner):
    for i in range(40):
        db.log_attempt("schedule", i, f"n{i}.com", "porkbun", "taken")
    assert planner.record()["com"] == (0, 40)
    db.x("UPDATE attempts SET at=?", ((NOW - timedelta(days=20)).isoformat(),))
    top = planner.report()["rows"][0]
    assert top["do"] == "backorder" and "0 of the 40" in top["why"]


def test_a_trademark_is_skipped(planner):
    class T:
        def known(self, d):
            return {"level": "conflict"} if d == "harborlight.com" else None
    planner.trademarks = T()
    assert planner.report()["rows"][0]["do"] == "skip"


async def test_the_morning_message_goes_out_once(db, planner, monkeypatch):
    assert await planner.morning() and not await planner.morning()
    assert planner.notifier.sent == [("plan", f"3 good names drop on {NOW:%d %b}")]
    db.set_setting("plan_state", {})
    for hour in (5, 13):
        monkeypatch.setattr(P, "utcnow", lambda h=hour: NOW.replace(hour=h))
        assert not await planner.morning()
    monkeypatch.setattr(P, "utcnow", lambda: NOW)
    planner.busy = lambda: True
    assert not await planner.morning()
    planner.busy = lambda: False
    db.set_setting("notify", {**db.setting("notify"), "plan": False})
    assert not await planner.morning()


def test_after_the_run_it_plans_the_next_day(planner, monkeypatch):
    monkeypatch.setattr(P, "utcnow", lambda: NOW.replace(hour=15))
    assert [r["domain"] for r in planner.report()["rows"]] == ["tomorrow.com"]


# -------------------------------------------------------------------- offers
def test_offers(db):
    o = Offers(db)
    i = o.add({"domain": "https://Solar.com/", "who": "Ann", "amount": "900"})
    o.add({"domain": "solar.com", "at": f"{NOW - timedelta(days=30):%Y-%m-%d}"})
    o.add({"domain": "old.com", "amount": 5, "at": "2015-01-01"})
    got = o.by_name()
    assert (got["solar.com"]["offer"], got["solar.com"]["asked"]) == (900, 2) and got["solar.com"]["last_asked"] and "old.com" not in got
    o.edit(i, {"status": "declined", "reply": 2500})
    assert o.summary() == {"total": 3, "open": 2, "best": 900, "moving": 0, "due": None}
    for bad in ({"domain": "??"}, {"domain": "a.com", "amount": -1}, {"domain": "a.com", "status": "x"}, {"domain": "a.com", "at": "soon"}):
        with pytest.raises(ValueError):
            o.add(bad)
    with pytest.raises(KeyError):
        o.edit(99, {})


def test_an_offer_raises_the_price_and_the_advice(db):
    a = Advisor(db, Prices())
    a.offers = Offers(db)
    a._price = lambda d, s: {"price": 200, "low": 100, "high": 400, "chance": 0.001, "why": ["w"]}
    rows = lambda: a.add([{"domain": "solar.com", "status": "owned", "score": 60, "renewal": 11}])[0]  # noqa: E731
    assert rows()["advice"]["do"] == "drop"
    a.offers.add({"domain": "solar.com"})
    assert rows()["advice"]["do"] == "think" and rows()["suggest"]["price"] == 200
    a.offers.add({"domain": "solar.com", "amount": 1000})
    r = rows()
    assert r["advice"]["do"] == "keep" and r["suggest"]["price"] == 1500 and r["suggest"]["low"] == 1000
    a._price = lambda d, s: None
    a._cache.clear()
    assert rows()["suggest"]["price"] == 1500


def test_your_own_sales_correct_the_prices(db):
    a = Advisor(db, Prices())
    a._price = lambda d, s: {"price": 1000, "low": 500, "high": 2000, "chance": 0.01, "why": []}

    def sell(i, price):
        db.x("INSERT INTO portfolio(domain, status, sold_price) VALUES (?, 'sold', ?)", (f"s{i}.com", price))
    for i in range(LEARN - 1):
        sell(i, 1700)  # twice the suggestion, after fees
    assert a.price("x.com")["price"] == 1000 and a.learned() == {"sales": LEARN - 1, "need": LEARN, "factor": None}
    sell(99, 1700)
    p = a.price("x.com")
    assert 1500 <= p["price"] <= 1700 and p["parts"][-1]["text"] == "Your own 20 sales"  # most of the way, not all of it
    db.x("UPDATE portfolio SET sold_price=1000000")
    assert a.learned()["factor"] == 4.0


# -------------------------------------------------------------------- why a name was lost
@pytest.mark.parametrize("sent,want", [
    ([(5, "taken")], LATE), ([(-2, "taken"), (0.4, "taken"), (0.9, "taken")], BEATEN),
    ([(-3, "taken"), (7, "taken")], SLOW), ([(-2, "taken")], SLOW),
    ([(-20, "taken"), (-0.5, "rate_limited"), (0.5, "rate_limited"), (1.5, "taken")], REFUSED)])
def test_why_it_was_lost(db, sent, want):
    r = Results(db, Rdap(), S95())
    drop = datetime(2026, 12, 20, 12, 5, tzinfo=timezone.utc)
    for s, st in sent:
        attempt(db, "a.com", drop + timedelta(seconds=s, milliseconds=200), st)
    assert r._why("a.com", drop, r._gap("a.com", drop))[0] == want


def test_how_good_the_times_were(db):
    r, at = Results(db, Rdap(), S95()), datetime.now(timezone.utc) - timedelta(days=2)
    iso = lambda s: (at + timedelta(seconds=s)).isoformat()  # noqa: E731
    for i, off in enumerate((10, -20, 40, 90_000)):
        db.x("INSERT INTO outcomes(domain, added_at, reason, result, expected_at, registered_at, why) VALUES (?,?,'lost','taken',?,?,?)",
             (f"a{i}.com", iso(0), iso(0), iso(off), "beaten"))
    db.x("INSERT INTO schedules(id, domain, start_at, end_at, interval_ms, registrar, status, expected_at) VALUES (7,'w.com',?,?,500,'fake','caught',?)",
         (iso(-60), iso(60), iso(0)))
    db.log_attempt("schedule", 7, "w.com", "fake", "caught")
    db.x("UPDATE attempts SET at=?", (iso(5),))
    assert r.accuracy() == {"names": 4, "median": 20.0, "worst": 40.0, "lean": 10.0}
    assert r.causes(r.losses())["text"] == "" or r.causes(r.losses())["top"] == "beaten"
    assert json.dumps(r.report())


# -------------------------------------------------------------------- speed
async def test_speed(db):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(403))) as c:
        m = await measure("https://x.test/", c)
    assert m["ms"] is not None and "error" not in m

    def dead(r):
        raise httpx.ConnectError("no")
    async with httpx.AsyncClient(transport=httpx.MockTransport(dead)) as c:
        assert (await measure("https://x.test/", c))["ms"] is None


def test_speed_beside_the_server(db):
    s = Speed(db)
    db.set_setting("speed_state", {"at": "x", "rows": {"godaddy": {"ms": 90}, "porkbun": {"ms": 50}, "dynadot": {"ms": None, "error": "e"}}})
    assert s.compare(None)["text"] == "" and s.compare(None)["rows"][0]["best"] is None
    got = s.compare({"at": "y", "rows": {"godaddy": {"ms": 20}, "porkbun": {"ms": 45}, "namesilo": {"ms": 9}}})
    assert [r["best"] for r in got["rows"]] == ["server", "same", None, None] and got["text"].startswith("Your server is closer")


def test_the_routes(tmp_path):
    from fastapi.testclient import TestClient

    from dropcatch.web.app import create_app
    app = create_app(str(tmp_path / "w.db"), start_services=False)
    with TestClient(app) as c:
        h = {"x-requested-with": "dropcatch"}
        c.post("/api/auth/setup", json={"username": "admin", "password": "correct horse"}, headers=h)
        i = c.post("/api/offers", json={"domain": "a.com", "amount": 5}, headers=h).json()["id"]
        assert c.patch(f"/api/offers/{i}", json={"status": "gone"}, headers=h).status_code == 200
        assert c.patch("/api/offers/99", json={}, headers=h).status_code == 404
        assert c.post("/api/offers", json={"domain": ""}, headers=h).status_code == 400
        assert c.get("/api/offers").json()["rows"][0]["status"] == "gone"
        assert c.delete(f"/api/offers/{i}", headers=h).json() == {"ok": True}
        assert c.get("/api/plan").json()["rows"] == [] and c.post("/api/speed", headers=h).json()["rows"] == []
        assert not {"plan_state", "speed_state"} & set(c.get("/api/settings").json())
        assert c.post("/api/link/speed").status_code == 401
