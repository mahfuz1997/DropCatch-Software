"""When requests leave, to the millisecond. Time is simulated here: nothing waits, and a slow machine changes nothing."""
import asyncio
import bisect
import time
from datetime import datetime, timedelta, timezone

import pytest
from conftest import FakePool, FakeReg, NullNotifier

from dropcatch import engine, jobs
from dropcatch.engine import Racer
from dropcatch.jobs import Scheduler, Watcher
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.registrars.base import CAUGHT, TAKEN, RegisterResult

NOON = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


class Simulated(asyncio.SelectorEventLoop):
    """Its clock jumps to the next planned moment. 1000 seconds on it is noon."""

    def __init__(self):
        super().__init__()
        self.now, look = 1000.0, self._selector.select

        def select(wait=None):
            if wait is None:
                raise RuntimeError("waiting for something that will never happen")
            self.now += max(0, wait)
            return look(0)
        self._selector.select = select

    def time(self):
        return self.now

    def utc(self):
        return NOON + timedelta(seconds=self.now - 1000)


@pytest.fixture
def sim(monkeypatch):
    loop = Simulated()
    monkeypatch.setattr(time, "monotonic", loop.time)
    monkeypatch.setattr(engine, "utcnow", loop.utc)
    monkeypatch.setattr(jobs, "utcnow", loop.utc)
    yield loop
    monkeypatch.undo()
    loop.close()


class Account(FakeReg):
    """Answers after `takes` seconds. `log`: when each request left, its name, and when it got to the registry."""

    def __init__(self, key, loop, gap=0.0, takes=0.4, work=0.0, outcomes=(TAKEN,)):
        super().__init__(key, outcomes)
        self.loop, self.min_gap, self.takes, self.work, self.log, self.kept = loop, gap, takes, work, [], []

    async def _register(self, domain, years, coupon=""):
        self.log.append((self.loop.now, domain, self.loop.now + self.takes / 2))
        self.loop.now += self.work  # what the app itself needs for a request
        await asyncio.sleep(self.takes)
        return RegisterResult(self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0], "", "", 200)

    def keep(self, n=1):
        self.kept.append((self.loop.now, n))


def race(db, loop, names, regs, secs=60.0, interval=200, after=0.0, n=1, **k):
    return Racer(db, "race", n, names, regs, interval, loop.utc() + timedelta(seconds=secs), since=loop.utc() + timedelta(seconds=after), **k).run()


def together(*races):
    async def go():
        return await asyncio.gather(*races)
    return go()


def wait_for(name, *accounts, start=1010.0, end=1050.0):
    """How long a name that drops at any moment waits for the next request to get there, on average."""
    there = sorted(x[2] for a in accounts for x in a.log if x[1] == name)
    moments = [start + (end - start) * i / 5000 for i in range(5000)]
    return sum(there[bisect.bisect_left(there, m)] - m for m in moments) / len(moments)


def pauses(a):
    return [y[0] - x[0] for x, y in zip(a.log, a.log[1:])]


def test_the_first_request_leaves_at_the_start_and_not_before(db, sim):
    a, b = Account("a", sim), Account("b", sim, gap=1.0)
    sim.run_until_complete(together(race(db, sim, ["one.com"], [a], after=3), race(db, sim, ["two.com"], [b], after=2.75, n=2)))
    assert a.log[0][0] == pytest.approx(1003, abs=0.002) and b.log[0][0] == pytest.approx(1002.75, abs=0.002)
    assert a.kept[0][0] == b.kept[0][0] == 1000  # connections are opened well before


def test_the_work_does_not_make_the_pauses_longer(db, sim):
    a = Account("a", sim, takes=0.1, work=0.02)
    sim.run_until_complete(race(db, sim, ["one.com"], [a], secs=20, interval=100))
    assert 199 <= len(a.log) <= 201  # ten a second. The 20 ms of work used to be added to every pause: 167


@pytest.mark.parametrize("takes, pace, before", [
    ((0.5, 0.5), (1.0, 1.0), 0.46), ((0.3, 0.9), (1.0, 1.0), 0.30), ((0.4, 0.5, 0.8), (1.0, 1.0, 1.0), 0.34), ((0.4, 0.7), (1.0, 1.2), 0.36),
    ((3.0, 0.4), (1.0, 1.0), 0.29), ((3.0, 0.4, 0.6), (1.0, 1.0, 1.0), 0.27)])
def test_accounts_take_turns_for_a_name(db, sim, takes, pace, before):
    """`before`: the average wait when each account followed only its own pace. With slow answers several requests of an
    account are on their way at once: the other one must not wait for the last of them, or it never gets its turn."""
    regs = [Account(f"r{i}", sim, gap=g, takes=t) for i, (t, g) in enumerate(zip(takes, pace))]
    sim.run_until_complete(race(db, sim, ["one.com"], regs))
    for r, g in zip(regs, pace):
        assert min(pauses(r)) >= g - 1e-6 and sum(pauses(r)) / len(pauses(r)) < max(pace) * 1.03  # never over its limit, and hardly less than it
    assert wait_for("one.com", *regs) < min(1.13 / 2 / sum(1 / g for g in pace), before)  # nearly as short as these limits allow


def test_two_names_on_two_accounts(db, sim):
    a, b = Account("a", sim, gap=1.0, takes=0.4), Account("b", sim, gap=1.0, takes=0.6)
    sim.run_until_complete(together(*(race(db, sim, [d], [a, b], after=i * 0.21, n=i) for i, d in enumerate(("one.com", "two.com")))))
    for d in ("one.com", "two.com"):  # 0.9 s when both accounts always went for the same name
        assert wait_for(d, a, b) < 0.6
    assert min(pauses(a) + pauses(b)) >= 1.0 - 1e-6


def test_the_best_name_gets_more(db, sim):
    a, b, scores = Account("a", sim, gap=1.0), Account("b", sim, gap=1.0), {"best.com": 96, "good.com": 80, "fair.com": 65}
    sim.run_until_complete(together(*(race(db, sim, [d], [a, b], n=i, scores=scores) for i, d in enumerate(scores))))
    assert wait_for("best.com", a, b) < 0.55 < 0.9 < wait_for("good.com", a, b) < 1.1


def test_a_name_that_is_due_gives_no_turn_to_one_that_is_not(db, sim):
    """Between two of its turns an account must not go to a name that can't be free yet: it would miss the next one."""
    def due(sec):
        at = sim.utc() + timedelta(seconds=sec)
        return {"from": at - timedelta(seconds=30), "at": at, "to": at + timedelta(seconds=30), "how": ""}
    a, b = Account("a", sim, gap=1.0, takes=0.4), Account("b", sim, gap=1.0, takes=0.6)
    sim.run_until_complete(together(race(db, sim, ["now.com"], [a, b], expect=due(30)), race(db, sim, ["later.com"], [a, b], n=2, expect=due(200))))
    assert wait_for("now.com", a, b) < 0.27  # 0.25 with both accounts for itself


def test_an_account_waits_for_the_best_name_but_never_stands_idle_for_long(db, sim):
    """The best name on both accounts, two others only on the first: that one goes to them while the second asks for the best."""
    a, b = Account("a", sim, gap=1.0, takes=0.4), Account("b", sim, gap=1.0, takes=0.6)
    sim.run_until_complete(together(race(db, sim, ["best.com"], [a, b], scores={"best.com": 96}),
                                    *(race(db, sim, [d], [a], n=2, scores={d: 80}) for d in ("b.com", "c.com"))))
    assert wait_for("best.com", a, b) < 0.55 and max(wait_for(d, a) for d in ("b.com", "c.com")) < 1.1  # 1.5 s before
    assert sum(pauses(a)) / len(pauses(a)) < 1.03


def test_with_many_names_no_account_stands_idle(db, sim):
    regs = [Account(f"r{i}", sim, gap=g, takes=t) for i, (t, g) in enumerate(((0.5, 1.0), (1.0, 1.0), (2.0, 1.2)))]
    names = [f"n{i}.com" for i in range(5)]
    sim.run_until_complete(together(*(race(db, sim, [d], regs, n=i) for i, d in enumerate(names))))
    for r in regs:
        assert min(pauses(r)) >= r.min_gap - 1e-6 and sum(pauses(r)) / len(pauses(r)) < r.min_gap * 1.06
    assert max(wait_for(d, *regs) for d in names) < 1.3  # 1.7 s when they asked for the same name at the same moment


def test_an_account_whose_answers_take_now_this_long_now_that_long_keeps_its_own_pace(db, sim):
    from random import Random
    rnd = Random(3)

    class Uneven(Account):
        async def _register(self, domain, years, coupon=""):
            self.takes = rnd.choice((0.5, 1.5, 4.0))  # nobody knows when its request arrives
            return await super()._register(domain, years, coupon)
    a, b = Account("a", sim, gap=1.0), Uneven("b", sim, gap=1.2)
    sim.run_until_complete(race(db, sim, ["one.com"], [a, b], secs=120))
    late = [y - x for x, y in zip([t for t, *_ in a.log if t > 1015], [t for t, *_ in a.log if t > 1015][1:])]
    assert b.swing > 1.2 and sum(late) / len(late) == pytest.approx(1.0, abs=0.01) and sum(pauses(b)) / len(pauses(b)) < 1.23


@pytest.mark.parametrize("seed", range(16))
def test_whatever_the_accounts_and_names_none_goes_over_its_limit_or_stands_idle(db, sim, seed):
    from random import Random
    rnd = Random(seed)

    class Any(Account):
        async def _register(self, *a):
            self.takes = usual[self] * rnd.lognormvariate(0, uneven)
            return await super()._register(*a)
    usual, uneven = {}, rnd.choice((0, 0.1, 0.35, 0.7))
    for i in range(rnd.randint(1, 4)):
        usual[Any(f"r{i}", sim, gap=rnd.choice((0.6, 1.0, 1.0, 1.2, 1.2, 2.0)))] = rnd.choice((0.2, 0.5, 1.2, 2.0, 3.5))
    names = {f"n{k}.com": rnd.sample(list(usual), rnd.randint(1, len(usual))) for k in range(rnd.choice((1, 2, 3, 5, 9)))}
    sim.run_until_complete(together(*(race(db, sim, [d], regs, n=k, scores={d: rnd.choice((55, 70, 96))}) for k, (d, regs) in enumerate(names.items()))))
    for r in {r for regs in names.values() for r in regs}:
        assert min(pauses(r)) >= r.min_gap - 1e-6 and sum(pauses(r)) / len(pauses(r)) < 1.35 * r.min_gap
    assert all(sum(x[1] == d for r in regs for x in r.log) > 1 for d, regs in names.items())  # and no name is left out


def test_the_wait_for_an_accepted_order_is_not_how_long_an_answer_takes(db, sim, monkeypatch):
    monkeypatch.setattr("dropcatch.registrars.base.SPEED", 1.0)
    a, looks = Account("a", sim, takes=0.4), []

    async def go():
        await a.register("one.com")

        async def poll():
            looks.append(sim.now)
            return RegisterResult(TAKEN, "somebody else got it") if len(looks) == 12 else None
        a._register = lambda *_: a.follow("two.com", poll, every=3.0)
        assert (await a.register("two.com")).status == TAKEN and looks[-1] - looks[0] == pytest.approx(33)
    sim.run_until_complete(go())
    assert a.took == pytest.approx(0.4) and a.swing == 0


def test_a_name_that_leaves_for_another_account_in_the_middle_of_its_turn(db, sim):
    from dropcatch.lanes import SENT, Lane
    a, went = Account("a", sim, gap=1.0), []

    async def go():
        lane = Lane.of(a)

        def send():
            lane.forget("me")  # as Racer.swap does
            went.append(sim.now)
            return SENT
        lane.claim("me", "one.com", 1.0, send)
        lane.claim("you", "two.com", 0.5, lambda: went.append(sim.now) or SENT)
        lane.pump()
        await asyncio.sleep(3)
    sim.run_until_complete(go())
    assert went == [1000, 1001]


def test_an_account_whose_limit_goes_away_in_the_middle_of_a_race(db, sim):
    """It had slowed itself down after a refusal, and now you switch the learning of paces off."""
    a, b, wrong = Account("a", sim, gap=0.5), Account("b", sim, gap=0.5), []
    sim.set_exception_handler(lambda _, c: wrong.append(c))

    async def lift():
        await asyncio.sleep(20.2)
        a.min_gap = 0.0
    sim.run_until_complete(together(*(race(db, sim, [d], [a, b], secs=40, n=n) for n, d in enumerate(("one.com", "two.com"))), lift()))
    assert not wrong and sum(x[0] > 1021 for x in a.log) > 150 and sum(x[0] > 1021 for x in b.log) > 36  # five a second for each name


def test_an_account_with_a_very_different_pace_keeps_its_own(db, sim):
    quick, slow = Account("quick", sim, gap=0.3), Account("slow", sim, gap=1.2)
    sim.run_until_complete(race(db, sim, ["one.com"], [quick, slow]))
    assert max(pauses(quick)) < 0.32 and max(pauses(slow)) < 1.25


def test_accounts_without_a_limit_ask_in_rotation(db, sim):
    regs = [Account(f"r{i}", sim, takes=0.3) for i in range(3)]
    sim.run_until_complete(race(db, sim, ["one.com"], regs, interval=300))
    there = sorted(x[2] for r in regs for x in r.log)
    assert max(y - x for x, y in zip(there, there[1:])) == pytest.approx(0.1, abs=0.002)
    assert all(p == pytest.approx(0.3, abs=0.002) for r in regs for p in pauses(r))  # each one no faster than before


def test_a_slow_answer_does_not_slow_the_race(db, sim):
    a = Account("a", sim, takes=1.5)
    sim.run_until_complete(race(db, sim, ["one.com"], [a]))
    assert max(pauses(a)) == pytest.approx(0.2, abs=0.002)  # eight may be on their way. With four, a request every 0.4 s


def test_connections_are_kept_ready_as_long_as_the_race_lasts(db, sim):
    a, b = Account("a", sim), Account("b", sim, gap=1.0)
    sim.run_until_complete(together(*(race(db, sim, [f"n{i}.com"], [a, b], n=i) for i in range(4))))
    assert {n for _, n in b.kept} == {1} and max(n for _, n in a.kept) == 6  # four names may ask at the same moment
    times = sorted({t for t, _ in a.kept})
    assert max(y - x for x, y in zip(times, times[1:])) <= engine.KEPT + 0.3 and times[-1] > 1035
    assert a.racing == b.racing == 0


def window(db, loop, reg, start, end):
    s = Scheduler(db, FakePool([reg]), NullNotifier())
    sid = s.add("one.com", loop.utc() + timedelta(seconds=start), loop.utc() + timedelta(seconds=end), 200, reg.key)

    async def clock(until):
        seen = []
        while loop.now < 1000 + until:
            s.tick()
            seen.append((round(loop.now - 1000, 1), db.one("SELECT status FROM schedules WHERE id=?", (sid,))["status"]))
            await asyncio.sleep(0.5)
        return seen
    return sid, clock


def test_a_window_is_made_ready_before_it_opens(db, sim):
    a = Account("a", sim, outcomes=[TAKEN] * 7 + [CAUGHT])
    sid, clock = window(db, sim, a, 20.3, 60)
    seen = dict(sim.run_until_complete(clock(30)))
    assert a.log[0][0] == pytest.approx(1020.3, abs=0.002) and a.kept[0][0] < 1018
    assert (seen[19.5], seen[20.5], seen[29.5]) == ("armed", "running", "caught")


def test_a_window_so_short_that_it_was_never_seen_open(db, sim):
    a = Account("a", sim, takes=0.05)
    sid, clock = window(db, sim, a, 5.1, 5.4)
    sim.run_until_complete(clock(8))
    assert len(a.log) == 2 and db.one("SELECT status FROM schedules")["status"] == "missed"
    assert "2 requests" in db.one("SELECT why FROM decisions WHERE do='missed'")["why"]


async def test_the_way_to_the_registrar_opens_while_the_registry_is_asked(db):
    order = []

    class Reg(FakeReg):
        def keep(self, n=1):
            order.append("open")

        async def _register(self, *a):
            order.append("order")
            return RegisterResult(CAUGHT, "ok", "", 200)

    class Rdap:
        stage = Stage.PENDING_DELETE

        async def lookup_any(self, domain):
            await asyncio.sleep(0)
            order.append("answer")
            return DomainState(domain, self.stage)
    pool, rdap = FakePool([Reg("a")]), Rdap()
    w = Watcher(db, pool, NullNotifier(), rdap, Scheduler(db, pool, NullNotifier()))
    w.add(["bluehouse.com"], 5, "a", min_score=0)
    await w.check(1)
    rdap.stage = Stage.AVAILABLE
    await w.check(1)
    assert order == ["answer", "open", "answer", "order"]
