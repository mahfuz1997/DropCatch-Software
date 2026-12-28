import asyncio
from datetime import timedelta

import pytest
from conftest import FakePool, FakeReg, NullNotifier

from dropcatch.clock import utcnow
from dropcatch.engine import Racer
from dropcatch.jobs import Scheduler, Watcher
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.money import BLOCKED, Portfolio, Spending
from dropcatch.registrars.base import CAUGHT, TAKEN, RegisterResult


def limits(db, **kw):
    db.set_setting("spending", {**db.setting("spending"), "names_day": 0, "max_day": 0, "max_month": 0, **kw})
    Spending.of(db).fresh()


class Priced(FakeReg):
    async def _register(self, domain, years, coupon=""):
        r = await super()._register(domain, years, coupon)
        r.price = self.price
        return r


class Rdap:
    def __init__(self, **states):
        self.states = {k.replace("_", "."): v for k, v in states.items()}

    async def lookup_any(self, d):
        s = self.states.get(d)
        if s is None:
            raise RuntimeError("no answer")
        return s


async def race(db, names, reg, seconds=0.6):
    return await Racer(db, "race", 1, names, [reg], 20, utcnow() + timedelta(seconds=seconds)).run()


async def test_a_race_never_buys_more_names_than_the_daily_limit(db):
    limits(db, names_day=3)
    reg = FakeReg(outcomes=(CAUGHT,), delay=0.02)
    told = []
    racer = Racer(db, "race", 1, [f"n{i}.com" for i in range(12)], [reg], 20, utcnow() + timedelta(seconds=30),
                  on_result=lambda d, r, res: told.append(d) if res.error_code == BLOCKED else None)
    going = asyncio.create_task(racer.run())
    while len(told) < 9 and not going.done():  # a slow disk may need seconds to save the three purchases
        await asyncio.sleep(0.02)
    await asyncio.sleep(0.2)  # some more rounds
    racer.stop()
    caught = await going
    bought = {r["domain"] for r in db.q("SELECT domain FROM purchases")}
    assert len(caught) == 3 and bought == set(caught)
    assert {r["domain"] for r in db.q("SELECT domain FROM attempts WHERE status='caught'")} == bought  # nobody else was even asked for
    held = db.q("SELECT * FROM attempts WHERE error_code=?", (BLOCKED,))
    assert len(held) == 9 and "3 names a day" in held[0]["message"]  # said once each, not every tick


async def test_limit_counts_only_names_bought_so_a_race_for_taken_names_keeps_going(db):
    limits(db, names_day=1)
    reg = FakeReg(outcomes=(TAKEN,), delay=0.005)
    await race(db, ["a.com", "b.com", "c.com"], reg, 2)
    assert reg.calls > 6
    assert {r["domain"] for r in db.q("SELECT DISTINCT domain FROM attempts WHERE status='taken'")} == {"a.com", "b.com", "c.com"}
    assert not db.q("SELECT 1 FROM attempts WHERE error_code=?", (BLOCKED,))


async def test_money_limits_use_the_reported_price(db):
    limits(db, max_day=25, usual_price=10)
    reg = Priced(outcomes=(CAUGHT,), price=11.0)
    sp = Spending.of(db)
    assert (await sp.buy("a.com", reg)).ok and (await sp.buy("b.com", reg)).ok
    res = await sp.buy("c.com", reg)
    assert res.error_code == BLOCKED and "$25 a day" in res.message
    assert sp.totals()["day"] == 22
    assert (await sp.buy("c.com", reg, manual=True)).ok  # you pressed Register


async def test_stop_button_stops_everything_even_by_hand(db):
    limits(db, stopped=True, limits=False)
    reg = FakeReg(outcomes=(CAUGHT,))
    assert (await Spending.of(db).buy("a.com", reg, manual=True)).error_code == BLOCKED
    assert not await race(db, ["a.com"], reg, 0.2) and reg.calls == 0


async def test_simulator_and_test_systems_dont_count(db):
    limits(db, stopped=True)
    dry, ote = FakeReg("dryrun", (CAUGHT,)), FakeReg("godaddy", (CAUGHT,))
    ote.config["ote"] = True
    for r in (dry, ote):
        assert (await Spending.of(db).buy("a.com", r)).ok
    assert not db.q("SELECT * FROM purchases") and not db.q("SELECT * FROM portfolio")


async def test_an_open_order_keeps_its_place(db):
    limits(db, names_day=1)

    class Slow(FakeReg):
        async def register(self, domain, years=1, coupon=None):
            return RegisterResult("timeout", "accepted", "PENDING", 202)
    sp = Spending.of(db)
    await sp.buy("a.com", Slow())
    assert (await sp.buy("b.com", FakeReg(outcomes=(CAUGHT,)))).error_code == BLOCKED
    assert (await sp.buy("a.com", FakeReg(outcomes=(CAUGHT,)))).ok  # its own follow-up isn't blocked


async def test_the_same_catch_twice_is_one_purchase_but_two_registrars_are_two(db):
    limits(db)
    sp, a, b = Spending.of(db), Priced("a", (CAUGHT,), delay=0.02), Priced("b", (CAUGHT,), delay=0.02)
    await asyncio.gather(sp.buy("x.com", a), sp.buy("x.com", a), sp.buy("x.com", b))
    assert sp.totals()["day"] == 20 and sp.totals()["day_names"] == 1
    assert db.one("SELECT COUNT(*) n FROM portfolio")["n"] == 1


async def test_watch_is_held_back_and_told_once_then_buys_when_you_press_register(db):
    limits(db, names_day=1)
    reg, note = FakeReg(outcomes=(CAUGHT,)), NullNotifier()
    pool = FakePool([reg])
    w = Watcher(db, pool, note, Rdap(b_com=DomainState("b.com", Stage.AVAILABLE)), Scheduler(db, pool, note))
    db.set_setting("scoring", {"gate": False, "min_score": 95})
    Spending.of(db).record("a.com", "fake", 10)
    w.add(["b.com"], 15, "fake")
    await w.check(1)
    await w.check(1)
    row = db.one("SELECT * FROM watches")
    assert row["status"] == "available" and "1 names a day" in row["note"] and reg.calls == 0
    assert [e for e, _ in note.sent] == ["available"]
    await w.register_now(1, manual=True)
    assert db.one("SELECT status FROM watches")["status"] == "secured"


async def test_backfill_takes_real_catches_once(db):
    for d, r in (("a.com", "fake"), ("b.com", "dryrun")):
        db.log_attempt("race", 1, d, r, "caught")
    sp = Spending.of(db)
    sp.backfill()
    db.x("DELETE FROM portfolio")
    sp.backfill()
    assert not db.q("SELECT * FROM portfolio") and db.one("SELECT COUNT(*) n FROM purchases")["n"] == 1


# ------------------------------------------------------------------ portfolio
def owned(db, d="a.com", days=200, **kw):
    p = Portfolio(db, Rdap(), NullNotifier())
    p.add([d], "fake", 10)
    row = db.one("SELECT id FROM portfolio WHERE domain=?", (d,))["id"]
    db.update("portfolio", row, expires=(utcnow() + timedelta(days=days)).isoformat(), **kw)
    return p, row


def test_profit_counts_renewals_and_only_finished_names(db):
    p, i = owned(db, renewals=12)
    p.edit(i, {"asking": "500"})
    assert p.rows()[0]["profit"] is None and p.summary(p.rows())["asking"] == 500
    p.edit(i, {"status": "sold", "sold_price": 322})
    s = p.summary(p.rows())
    assert s["profit"] == 300 and s["owned"] == 0 and s["sold"] == 1 and p.rows()[0]["sold_at"]


@pytest.mark.parametrize("bad", [{"cost": -1}, {"cost": "x"}, {"status": "gone fishing"}, {"expires": "soon"}, {"cost": "nan"}])
def test_bad_edits_are_refused(db, bad):
    p, i = owned(db)
    with pytest.raises(ValueError):
        p.edit(i, bad)


async def test_reminders_at_30_7_and_1_days_once_each(db):
    p, i = owned(db, days=25)
    assert await p.remind() == 1 and await p.remind() == 0
    db.update("portfolio", i, expires=(utcnow() + timedelta(days=6)).isoformat())
    assert await p.remind() == 1 and await p.remind() == 0
    db.update("portfolio", i, expires=(utcnow() + timedelta(hours=20)).isoformat())
    assert await p.remind() == 1 and await p.remind() == 0
    assert len(p.notifier.sent) == 3


async def test_a_name_first_seen_a_day_before_expiry_gets_one_message(db):
    p, _ = owned(db, days=0.5)
    assert await p.remind() == 1 and await p.remind() == 0


async def test_renewal_is_noticed_and_paid_for(db):
    p, i = owned(db, days=10, registered_at=(utcnow() - timedelta(days=355)).isoformat(), reminded=30,
                 checked_at=utcnow().isoformat(), renewal=11)
    p.rdap = Rdap(a_com=DomainState("a.com", Stage.ACTIVE, expires=utcnow() + timedelta(days=375)))
    await p.refresh(i)
    r = p.rows()[0]
    assert r["paid"] == 21 and r["reminded"] is None and r["days_left"] in (374, 375)


async def test_failed_lookup_changes_nothing(db):
    p, i = owned(db)
    before = p.rows()[0]
    assert (await p.refresh(i))["ok"] is False
    assert p.rows()[0]["expires"] == before["expires"] and p.rows()[0]["status"] == "owned"


class Orders(FakeReg):
    """Accepts every order, and says at a later look what became of it."""
    end = None

    async def _register(self, domain, years, coupon=""):
        async def poll():
            return self.end
        return await self.follow(domain, poll)

    async def _owned(self, domain):
        return False


async def test_an_accepted_order_that_is_refused_gives_its_place_back(db):
    limits(db, names_day=1)
    reg, sp = Orders(), Spending.of(db)
    for _ in range(3):
        assert (await sp.buy("a.com", reg)).error_code == "PENDING"
    assert sp._count == {"a.com": 1}  # one order, one place, however often it is looked at
    assert (await sp.buy("b.com", FakeReg("other", (CAUGHT,)))).error_code == BLOCKED
    reg.end = RegisterResult(TAKEN, "somebody else has it")
    assert (await sp.buy("a.com", reg)).status == TAKEN
    assert not sp._held and not sp._count and not sp._open
    assert (await sp.buy("b.com", FakeReg("other", (CAUGHT,)))).ok


async def test_two_accounts_with_an_open_order_each_keep_their_own_place(db):
    limits(db, names_day=1)
    a, b, sp = Orders("a"), Orders("b"), Spending.of(db)
    await sp.buy("a.com", a)
    await sp.buy("a.com", b)
    a.end = RegisterResult(TAKEN, "somebody else has it")
    await sp.buy("a.com", a)
    assert sp.why_not("b.com", a)  # the other order may still go through
    b.end = RegisterResult(CAUGHT, "registered")
    assert (await sp.buy("a.com", b)).ok
    assert sp.totals()["day_names"] == 1 and not sp._count and not sp._open


async def test_the_place_comes_back_when_the_account_says_the_name_is_not_there(db):
    limits(db, names_day=1)
    reg, sp = Orders(), Spending.of(db)
    db.x("INSERT INTO watches(domain, registrar, status) VALUES ('a.com', 'fake', 'registering')")
    res = await sp.buy("a.com", reg)
    db.log_attempt("watch", 1, "a.com", "fake", res.status, res.error_code, 202, res.message, 1)
    reg.end = RegisterResult(TAKEN, "somebody else has it")
    pool = FakePool([reg])
    w = Watcher(db, pool, Rdap(), NullNotifier(), Scheduler(db, pool, NullNotifier()))
    assert await w._after_all(db.one("SELECT * FROM watches"), {}) is None
    assert not sp._count and sp.why_not("b.com", reg) is None
