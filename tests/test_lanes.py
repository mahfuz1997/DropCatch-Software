import asyncio
import time
from datetime import timedelta

import pytest

from conftest import FakeReg
from dropcatch.clock import utcnow
from dropcatch.engine import Racer
from dropcatch.lanes import DROP, SENT, SKIP, Lane
from dropcatch.registrars.base import TAKEN, RegisterResult


class Limited(FakeReg):
    def __init__(self, gap=0.05, cap=None, took=0.0):
        super().__init__()
        self.min_gap, self.max_in_flight, self.took, self.log = gap, cap, took, []
        self.now = self.most = 0

    async def _register(self, domain, years, coupon=""):
        self.log.append((time.monotonic(), domain))
        self.now += 1
        self.most = max(self.most, self.now)
        await asyncio.sleep(self.took)
        self.now -= 1
        return RegisterResult(TAKEN, "")

    def n(self, d):
        return sum(x == d for _, x in self.log)


def race(db, reg, d, secs=1.0, **k):
    return Racer(db, "schedule", 1, [d], [reg], 20, utcnow() + timedelta(seconds=secs), **k).run()


def window(before, after):
    now = utcnow()
    return {"from": now + timedelta(seconds=before), "at": now + timedelta(seconds=(before + after) / 2),
            "to": now + timedelta(seconds=after), "how": ""}


async def test_windows_share_one_limit(db):
    reg = Limited()
    await asyncio.gather(*(race(db, reg, f"n{i}.com", 3.0) for i in range(8)))
    times = [t for t, _ in reg.log]
    assert 40 <= len(times) <= 61  # one every 50 ms for three seconds, not eight
    # A busy machine may start one request late, close to the next; over a few of them the limit has to hold.
    assert min(b - a for a, b in zip(times, times[4:])) >= 0.15
    counts = [reg.n(f"n{i}.com") for i in range(8)]
    # Equal names, equal turns: about 7 each. A window that starts late on a busy machine may miss one, but the gap must not grow.
    assert min(counts) >= 4 and max(counts) - min(counts) <= 2


async def test_the_name_that_is_due_goes_first(db):
    reg = Limited()
    await asyncio.gather(race(db, reg, "due.com", expect=window(-1, 5)), race(db, reg, "later.com", expect=window(60, 90)),
                         race(db, reg, "over.com", expect=window(-90, -60)), race(db, reg, "unknown.com"))
    assert reg.n("due.com") > 1.5 * (reg.n("over.com") + reg.n("unknown.com"))
    assert reg.n("over.com") and reg.n("unknown.com") and reg.n("later.com") <= 2


async def test_a_better_name_gets_more(db):
    reg = Limited()
    await asyncio.gather(race(db, reg, "best.com", scores={"best.com": 98}), race(db, reg, "fair.com", scores={"fair.com": 60}))
    assert reg.n("best.com") > reg.n("fair.com") >= 3


async def test_one_request_at_a_time_holds_across_windows(db):
    reg = Limited(gap=0, cap=1, took=0.03)
    await asyncio.gather(*(race(db, reg, f"n{i}.com", 2.0) for i in range(4)))
    counts = [reg.n(f"n{i}.com") for i in range(4)]
    # Never two at once, and equal turns. Two seconds, so a slow machine still has several turns for each name.
    # A fast one gives about 20 turns each, where a late start costs a few: hence a share, not a fixed number.
    assert reg.most == 1 and min(counts) >= 3 and max(counts) - min(counts) <= max(2, 0.3 * max(counts))


async def test_free_names_take_turns_and_your_click_goes_first():
    reg, got = Limited(gap=0.05), []
    lane = Lane.of(reg)
    assert Lane.of(reg) is lane

    async def one(d, weight):
        assert await lane.turn(d, weight)
        got.append((d, time.monotonic()))
        lane.release(d)
    began = time.monotonic()
    await one("first.com", 40)
    await asyncio.gather(one("a.com", 40), one("b.com", 40), one("mine.com", 1000))
    assert [d for d, _ in got][:2] == ["first.com", "mine.com"]
    assert all(t - began >= i * 0.045 for i, (_, t) in enumerate(got))
    assert not lane.flying and not lane._claims


async def test_a_turn_that_never_comes():
    reg = Limited(gap=0, cap=1)
    lane = Lane.of(reg)
    assert await lane.turn("busy.com")
    assert not await lane.turn("late.com", wait=0.05)
    assert not lane._claims and dict(lane.flying) == {"busy.com": 1}
    t = asyncio.create_task(lane.turn("gone.com"))
    await asyncio.sleep(0.01)
    t.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t
    lane.release("busy.com")
    assert not lane.flying and not lane._claims


async def test_a_name_waiting_for_your_limits_leaves_the_turn_to_the_others():
    lane, sent = Lane.of(Limited(gap=0)), []
    say = {"a": SKIP}

    def send(d):
        r = say.get(d, SENT)
        if r == SENT:
            sent.append(d)
        return r
    lane.claim(1, "a", 100, lambda: send("a"))
    lane.claim(2, "b", 1, lambda: send("b"))
    lane.pump()
    assert sent == ["b"]
    del say["a"]
    lane.pump()
    assert sent == ["b", "a"]


async def test_an_account_without_a_limit_is_not_slowed(db):
    reg = FakeReg()
    assert not Lane.limited(reg)
    await asyncio.gather(*(race(db, reg, f"n{i}.com", 1.5) for i in range(5)))
    assert reg.calls > 30
