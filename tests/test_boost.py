from datetime import timedelta

import pytest
from conftest import FakePool, FakeReg, NullNotifier
from test_web import H, client, login  # noqa: F401

from dropcatch.backorders import Backorders
from dropcatch.choice import Choice, pick_all
from dropcatch.clock import utcnow
from dropcatch.engine import Racer
from dropcatch.jobs import Watcher
from dropcatch.money import BLOCKED, Spending
from dropcatch.registrars.base import CAUGHT, ERROR, RATE_LIMITED, TAKEN, TIMEOUT, RegisterResult


@pytest.fixture
def three(db):
    for i, k in enumerate(("godaddy", "porkbun", "namecheap")):
        db.x("INSERT INTO accounts(registrar, config, enabled, position) VALUES (?, '{}', 1, ?)", (k, i)) \
            if "position" in {r["name"] for r in db.q("PRAGMA table_info(accounts)")} \
            else db.x("INSERT INTO accounts(registrar, config, enabled) VALUES (?, '{}', 1)", (k,))
    return db


def boost(db, **kw):
    db.set_setting("boost", {"enabled": True, "min_score": 90, "accounts": 3, **kw})


def limits(db, **kw):
    db.set_setting("spending", {**db.setting("spending"), "names_day": 0, "max_day": 0, "max_month": 0, **kw})
    Spending.of(db).fresh()


def keys(regs):
    return [r.key for r in regs]


def test_only_the_best_names_use_several_accounts(three):
    pool = FakePool([FakeReg(k) for k in ("godaddy", "porkbun", "namecheap", "dryrun")])
    assert keys(pick_all(three, pool, "auto", "a.com", 99)) == ["godaddy"]  # off until you switch it on
    boost(three)
    assert keys(pick_all(three, pool, "auto", "a.com", 95)) == ["godaddy", "porkbun", "namecheap"]
    assert keys(pick_all(three, pool, "namecheap", "a.com", 95)) == ["namecheap", "godaddy", "porkbun"]
    assert keys(pick_all(three, pool, "auto", "a.com", 89)) == ["godaddy"]
    assert keys(pick_all(three, pool, "auto", "a.com", None)) == ["godaddy"]
    assert keys(pick_all(three, pool, "dryrun", "a.com", 99)) == ["dryrun"]  # a simulation never spends money
    boost(three, accounts=2)
    Choice.of(three).failing = {"porkbun"}
    assert keys(pick_all(three, pool, "auto", "a.com", 95)) == ["godaddy", "namecheap"]


async def test_no_second_account_while_an_order_is_open(db):
    a, b = FakeReg("a"), FakeReg("b")
    a.following["x.com"] = 1
    r = Racer(db, "race", 1, ["x.com", "y.com"], [a, b], 20, utcnow() + timedelta(seconds=0.3))
    await r.run()
    asked = {(x["domain"], x["registrar"]) for x in db.q("SELECT DISTINCT domain, registrar FROM attempts")}
    assert asked == {("y.com", "a"), ("y.com", "b")}


async def test_one_name_at_two_accounts_takes_one_place_in_the_limits(db):
    limits(db, names_day=1)
    a, b = FakeReg("a", (TAKEN, CAUGHT), delay=0.02), FakeReg("b", (TAKEN,), delay=0.02)
    caught = await Racer(db, "race", 1, ["x.com"], [a, b], 20, utcnow() + timedelta(seconds=1)).run()
    assert caught == {"x.com": "a"} and b.calls and not db.q("SELECT 1 FROM attempts WHERE error_code=?", (BLOCKED,))


async def buy(db, *regs, manual=False):
    pool = FakePool(list(regs))
    boost(db, min_score=0)
    limits(db)
    db.x("INSERT INTO watches(domain, registrar, mode, status, score) VALUES ('a.com', 'godaddy', 'auto', 'available', 96)")
    w = Watcher(db, pool, NullNotifier(), None, None)
    return await w.register_now(db.one("SELECT id FROM watches")["id"], manual), db.one("SELECT * FROM watches")


@pytest.mark.parametrize("first, second_asked", [(ERROR, True), (RATE_LIMITED, True), (TAKEN, False), (TIMEOUT, False)])
async def test_a_free_name_goes_to_the_next_account_when_one_refuses(three, first, second_asked):
    a, b = FakeReg("godaddy", (first,)), FakeReg("porkbun", (CAUGHT,))
    res, w = await buy(three, a, b, FakeReg("namecheap"))
    assert res["ok"] is second_asked and b.calls == second_asked
    assert w["status"] == ("secured" if second_asked else "available") and "next" not in res


async def test_an_open_order_or_your_own_click_stays_with_one_account(three):
    class Open(FakeReg):
        async def _register(self, *a, **k):
            return RegisterResult(ERROR, "still processing", "PENDING")
    b = FakeReg("porkbun", (CAUGHT,))
    assert not (await buy(three, Open("godaddy"), b))[0]["ok"] and not b.calls
    three.x("DELETE FROM watches")
    assert not (await buy(three, FakeReg("godaddy", (ERROR,)), b, manual=True))[0]["ok"] and not b.calls


# ------------------------------------------------------------------------------- backorders in the limits
def order(db, name, days=0, price=None, **kw):
    b = Backorders(db, None, None, NullNotifier())
    b.add([name], kw.pop("service", "dynadot"), via="api", price=price)
    db.x("UPDATE backorders SET drop_at=? WHERE domain=?", ((utcnow() + timedelta(days=days)).isoformat(), name))
    Spending.of(db).fresh()
    return b


def test_open_backorders_take_a_place_on_the_day_they_drop(db):
    limits(db, names_day=2)
    reg, sp = FakeReg("godaddy"), Spending.of(db)
    order(db, "a.com")
    order(db, "later.com", days=2)
    assert sp.why_not("x.com", reg) is None
    order(db, "b.com")
    order(db, "b.com", service="snapnames")  # one name, ordered twice
    assert "2 names a day is reached, with 2 open backorders" in sp.why_not("x.com", reg)
    assert sp.why_not("a.com", reg) is None  # the ordered name itself: one name, however it is bought
    assert sp.why_not("x.com", reg, manual=True) is None
    limits(db, names_day=2, backorders=False)
    assert sp.why_not("x.com", reg) is None


def test_backorder_money_counts_and_a_won_one_only_once(db):
    limits(db, max_day=100, backorder_price=69, usual_price=10)
    sp, reg = Spending.of(db), FakeReg("godaddy")
    b = order(db, "a.com")
    assert sp.why_not("x.com", reg) is None
    order(db, "b.com", price=25)
    assert "$94.00 in open backorders" in sp.why_not("x.com", reg)
    b.edit(db.one("SELECT id FROM backorders WHERE domain='a.com'")["id"], "won", 40)
    t = sp.totals()
    assert (t["day"], t["ordered_day_cost"], t["day_names"], t["ordered_day"]) == (40, 25, 1, 1)
    db.x("UPDATE backorders SET status='caught', checked_at=? WHERE domain='b.com'", ((utcnow() - timedelta(days=20)).isoformat(),))
    assert not sp.orders()  # never marked: it stops counting


async def test_dynadot_orders_stop_at_the_limit_of_their_day(db):
    class Dyn(FakeReg):
        orders = []

        async def backorder(self, d):
            self.orders.append(d)
            return True, ""
    limits(db, names_day=2)
    db.x("INSERT INTO accounts(registrar, config, enabled) VALUES ('dynadot', '{\"api_key\": \"k\"}', 1)")
    for n in "abc":
        db.x("INSERT INTO watches(domain, registrar, mode, estimated_drop) VALUES (?, 'auto', 'notify', ?)",
             (f"{n}.com", (utcnow() + timedelta(days=3)).isoformat()))
    reg = Dyn("dynadot")
    out = await Backorders(db, FakePool([reg]), None, NullNotifier()).place(["a.com", "b.com", "c.com"])
    assert [x["ok"] for x in out] == [True, True, False] and "for that day" in out[2]["message"] and reg.orders == ["a.com", "b.com"]
    limits(db, names_day=0, max_month=0)
    assert (await Backorders(db, FakePool([reg]), None, NullNotifier()).place(["c.com"]))[0]["ok"]


def test_the_new_settings_over_the_api(client):  # noqa: F811
    login(client)
    s = client.get("/api/settings").json()
    assert s["boost"]["enabled"] is False and s["droptimes"] == {"focus": True, "live": True, "fast_ms": 200}
    put = lambda **b: client.put("/api/settings", json=b, headers=H).status_code  # noqa: E731
    assert put(droptimes={"focus": True, "fast_ms": 1}, boost={"enabled": True, "min_score": 120, "accounts": 50}) == 200
    s = client.get("/api/settings").json()
    assert s["droptimes"]["fast_ms"] == 20 and s["boost"] == {"enabled": True, "min_score": 100, "accounts": 10, "spread": True, "switch": True}
    assert put(boost={"enabled": True, "min_score": "x"}) == 400
    assert put(spending={"backorder_price": 30, "backorders": False}) == 200
    sp = client.get("/api/summary").json()["spending"]
    assert sp["backorder_price"] == 30 and sp["ordered_day"] == 0 and "orders" not in sp
    client.post("/api/portfolio", json={"domains": "solarhome.com"}, headers=H)
    assert {"suggest", "advice"} <= set(client.get("/api/portfolio").json()["rows"][0])
    client.post("/api/schedules", json={"domain": "a.com", "date": "2030-01-01", "start": "11:55", "end": "13:00", "registrar": "dryrun"}, headers=H)
    r = client.get("/api/schedules").json()[0]
    assert r["expect"] is None and r["accounts"] == []
    assert client.get("/api/results").json()["drop_times"]["runs"] == 0
