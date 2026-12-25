"""Catching on time: places in the limits, your max price, slow registries, word tables, and following the day's run."""
import asyncio
import math
import random
import statistics
import time
from datetime import datetime, timedelta, timezone

import pytest
from conftest import FakePool, FakeReg, NullNotifier
from dropcatch import follow, jobs
from dropcatch.clock import utcnow
from dropcatch.droptimes import DropTimes
from dropcatch.engine import Racer
from dropcatch.jobs import Scheduler, Watcher
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.money import Spending
from dropcatch.rdap import RateLimited
from dropcatch.registrars.base import CAUGHT, TAKEN, CheckResult, RegisterResult
from dropcatch.scoring.service import tables


def limits(db, **kw):
    db.set_setting("spending", {**db.setting("spending"), "names_day": 0, "max_day": 0, "max_month": 0, **kw})
    Spending.of(db).fresh()


class Noted(FakeReg):
    def __init__(self, key="fake", took=0.05, price=10.0, status=TAKEN):
        super().__init__(key, price=price)
        self.took, self.log, self.asked, self.status, self.on, self.most = took, [], [], status, set(), 0

    async def _check(self, d):
        self.asked.append(d)
        return CheckResult(True, self.price)

    async def _register(self, d, years, coupon=""):
        self.log.append((utcnow(), d))
        self.on.add((d, len(self.log)))
        self.most = max(self.most, len({x for x, _ in self.on}))
        me = (d, len(self.log))
        await asyncio.sleep(self.took)
        self.on.discard(me)
        return RegisterResult(self.status, "")


def due(at, room=0.3):
    return {"from": at - timedelta(seconds=room), "at": at, "to": at + timedelta(seconds=room), "how": ""}


# ---------------------------------------------------------------- places in the limits

async def test_places_go_to_the_names_that_drop_now(db):
    for gap in (0.0, 0.02):  # an account without a limit, and one with a lane
        limits(db, names_day=2)
        reg, t = Noted(took=0.25), utcnow()
        reg.min_gap = gap
        at = {f"n{i}.com": t + timedelta(seconds=0.6 + 0.6 * i) for i in range(5)}
        await asyncio.gather(*(Racer(db, "schedule", i, [d], [reg], 50, t + timedelta(seconds=4.2), expect=due(x), fast_ms=20).run()
                               for i, (d, x) in enumerate(at.items())))
        for d, x in at.items():
            first = min((a for a, n in reg.log if n == d and a >= x), default=None)
            assert first and (first - x).total_seconds() < 0.5, d
        assert reg.most <= 2  # never more names under way than the limit allows


@pytest.mark.parametrize("takes", [0.02, 0.3, 1.5])  # seconds until an answer comes
def test_equal_names_take_turns_for_the_places(db, monkeypatch, takes):
    """A minute of racing on a clock of its own, so that a slow machine can't change what comes out."""
    now = [100.0]
    monkeypatch.setattr("dropcatch.money.time.monotonic", lambda: now[0])
    limits(db, max_day=25)  # two names of $10
    s, reg, names = Spending.of(db), FakeReg(), [f"n{i}.com" for i in range(6)]
    under, sent, last, longest = [], dict.fromkeys(names, 0), dict.fromkeys(names, 100.0), 0.0
    while now[0] < 160:
        for x in [x for x in under if x[0] <= now[0]]:
            under.remove(x)
            s.release(x[1], reg)
        for d in names:
            s.want(d, reg, 1.0)
        for d in names:
            if not s.why_not(d, reg) and s.turn(d, reg):
                longest = max(longest, now[0] - last[d])
                s.hold(d, reg)
                under.append((now[0] + takes, d))
                sent[d], last[d] = sent[d] + (now[0] > 110), now[0]  # the first two have one longer turn at the start
        assert len({d for _, d in under}) <= 2
        now[0] += 0.1
    assert min(sent.values()) >= 0.7 * max(sent.values()) and longest < 8, (sent, longest)


async def test_a_race_that_is_over_leaves_nothing_behind(db):
    limits(db, max_day=25)
    reg, names = Noted(took=0.02), [f"n{i}.com" for i in range(6)]
    await Racer(db, "race", 1, names, [reg], 20, utcnow() + timedelta(seconds=1)).run()
    assert 0 < reg.most <= 2 and not Spending.of(db)._want


async def test_a_free_name_gets_a_place_at_once(db):
    limits(db, names_day=1)
    reg = Noted(took=0.2)
    s = Spending.of(db)
    going = asyncio.create_task(Racer(db, "race", 1, ["other.com"], [reg], 20, utcnow() + timedelta(seconds=5)).run())
    await asyncio.sleep(0.15)
    assert s.why_not("free.com", reg)
    t = time.monotonic()
    assert await s.room("free.com", reg, 40) is None and time.monotonic() - t < 1
    going.cancel()


async def test_a_used_up_limit_is_told_at_once(db):
    limits(db, names_day=1)
    s, reg = Spending.of(db), FakeReg()
    s.record("had.com", "fake", 10)
    t = time.monotonic()
    assert "1 names a day" in await s.room("free.com", reg, 40) and time.monotonic() - t < 0.5


# ---------------------------------------------------------------- your max price

def window(db, regs, most, registrar, secs=1.0, name="bluecar.com"):
    for r in regs:
        db.x("INSERT INTO accounts(registrar, config, enabled) VALUES (?,'{}',1)", (r.key,))
    db.x("INSERT INTO watches(domain, registrar, mode, status, max_price) VALUES (?,?,'auto','pending_delete',?)", (name, registrar, most))
    s, t = Scheduler(db, FakePool(regs), NullNotifier()), utcnow()
    sid = s.add(name, t, t + timedelta(seconds=secs), 50, registrar)
    return s, sid


async def run(db, s, sid):
    await s._run(db.one("SELECT * FROM schedules WHERE id=?", (sid,)))
    return db.one("SELECT * FROM schedules WHERE id=?", (sid,))


async def test_a_window_keeps_to_your_max_price(db):
    reg = Noted("dynadot", price=30, status=CAUGHT)
    s, sid = window(db, [reg], 10, "dynadot")
    row = await run(db, s, sid)
    assert row["status"] == "missed" and "30.00 is over your max 10.00" in row["last_response"] and not reg.log
    assert len(reg.asked) == 1 and reg.asked[0] != "bluecar.com" and reg.asked[0].endswith(".com")  # one question for all of .com
    db.x("UPDATE watches SET max_price=40")
    db.x("UPDATE schedules SET status='queued'")
    assert (await run(db, s, sid))["status"] == "caught" and len(reg.asked) == 1


async def test_without_a_max_price_nobody_is_asked(db):
    reg = Noted("dynadot", price=30, status=CAUGHT)
    s, sid = window(db, [reg], None, "dynadot")
    assert (await run(db, s, sid))["status"] == "caught" and not reg.asked


async def test_best_for_the_name_goes_to_an_account_within_your_price(db):
    dear, cheap = Noted("dynadot", price=30, status=CAUGHT), Noted("porkbun", price=9, status=CAUGHT)
    s, sid = window(db, [dear, cheap], 10, "auto")
    row = await run(db, s, sid)
    assert row["status"] == "caught" and row["caught_by"] == "porkbun" and not dear.log


async def test_a_name_no_price_is_told_for_is_raced_for_as_before(db):
    reg = Noted("dynadot", price=None, status=CAUGHT)
    s, sid = window(db, [reg], 10, "dynadot", name="bluecar.xyz")
    assert (await run(db, s, sid))["status"] == "caught" and reg.asked[0] == "bluecar.xyz" and len(reg.asked) == 2


async def test_a_window_deleted_while_the_price_is_asked_does_not_start(db):
    reg = Noted("dynadot", price=5, status=CAUGHT)
    s, sid = window(db, [reg], 10, "dynadot")

    async def slow(d):
        await asyncio.sleep(0.2)
        return CheckResult(True, 5)
    reg._check = slow
    s.tick()
    s.tick()  # not started twice
    await asyncio.sleep(0.05)
    s.delete(sid)
    await asyncio.sleep(0.4)
    assert not reg.log and not s.racers and not s._starting


# ---------------------------------------------------------------- slow registries, word tables

async def test_one_slow_registry_holds_up_nobody_else(db, monkeypatch):
    monkeypatch.setattr(jobs, "RETRY_FREE_SECONDS", 1)
    seen = []

    class Slow:
        async def lookup_any(self, d):
            seen.append((time.monotonic(), d))
            if d.startswith("slow"):
                await asyncio.sleep(30)
            return DomainState(d, Stage.AVAILABLE)
    pool = FakePool([FakeReg()])
    w = Watcher(db, pool, NullNotifier(), Slow(), Scheduler(db, pool, NullNotifier()))
    for i in range(60):
        db.x("INSERT INTO watches(domain, registrar, mode, status, every_min) VALUES (?,'fake','notify','pending_delete',15)", (f"slow{i}.de",))
    db.x("INSERT INTO watches(domain, registrar, mode, status, every_min) VALUES ('free.com','fake','notify','available',15)")
    t = asyncio.create_task(w.loop())
    await asyncio.sleep(5.5)
    t.cancel()
    at = [a for a, d in seen if d == "free.com"]
    slow = [d for _, d in seen if d != "free.com"]
    assert len(at) >= 3 and len(slow) == len(set(slow)) <= 6 * jobs.A_SECOND  # each once, and not all at the same moment


async def test_scoring_never_loads_the_tables_where_it_holds_up_a_race(db, monkeypatch):
    monkeypatch.setattr(tables, "ready", False)
    pool = FakePool([FakeReg()])
    s = Scheduler(db, pool, NullNotifier())
    assert s.score_of("solarhome.com") is None  # nothing known yet, and nothing is loaded for it
    w = Watcher(db, pool, NullNotifier(), None, s)
    assert not w.scorer.warm()
    await asyncio.to_thread(w.scorer.get_warm)
    assert w.scorer.warm() and s.score_of("solarhome.com") > 0


# ---------------------------------------------------------------- following the run

def test_the_follower_finds_how_late_a_run_is():
    off, sure = [], []
    for seed in range(6):
        r = random.Random(seed)
        pace, plan = 0.0244 * (1 + r.gauss(0, 0.025)), 0.0244
        real = lambda p: pace * p + 12 * math.sin(p / 14000 + seed) + r.gauss(0, 2)  # noqa: E731, B023
        late, t = follow.Late(600), 600.0
        while t < 1500:
            p = round((t - late.told()[0]) / plan)
            late.gone(t - p * plan, real(p) <= t if r.random() > 0.02 else r.random() < 0.5)
            t += follow.EVERY
            late.wait(follow.EVERY)
            if t > 800:
                off.append(abs(late.told()[0] - (real(p) - p * plan)))
                sure.append(late.told()[1])
    off.sort()
    assert statistics.median(off) < 4 and off[int(len(off) * 0.9)] < 9 and 1 < statistics.median(sure) < 6


class Run:
    """A registry in the middle of a run that is `late` seconds behind the plan."""
    def __init__(self, start, late, places, pace=0.0244):
        self.start, self.late, self.places, self.pace, self.asked, self.full = start, late, places, pace, 0, False

    async def lookup(self, d):
        self.asked += 1
        if self.full:
            raise RateLimited("60")
        state = self.start + timedelta(seconds=9 + 15 * math.floor(((utcnow() - self.start).total_seconds() - 16) / 15))  # shown 7 s later
        gone = state >= self.start + timedelta(seconds=self.late + self.places[d] * self.pace)
        st = DomainState(d, Stage.AVAILABLE if gone else Stage.PENDING_DELETE)
        if not gone:
            st.raw = {"events": [{"eventAction": "last update of RDAP database", "eventDate": state.isoformat()}]}
        return st


async def test_the_windows_move_with_the_run(db, monkeypatch, tmp_path):
    now = [datetime(2026, 12, 25, 12, 10, tzinfo=timezone.utc)]
    tick = [1000.0]
    for m in (follow, __import__("dropcatch.droptimes", fromlist=["x"])):
        monkeypatch.setattr(m, "utcnow", lambda: now[0])
    monkeypatch.setitem(globals(), "utcnow", lambda: now[0])
    monkeypatch.setattr(follow.time, "monotonic", lambda: tick[0])
    names = [f"n{i}.com" for i in range(1, 60_001)]
    run_ = Run(datetime(2026, 12, 25, 12, tzinfo=timezone.utc), 17.0, {n: i + 1 for i, n in enumerate(names)})
    times = DropTimes(db, run_)
    times.keep(("DOMAIN:EXPIRES_DATE\n" + "\n".join(f"{n}:2026-12-25" for n in names)).encode())
    f = times.live = follow.Follower(db, times, run_)
    start, end = now[0], now[0] + timedelta(minutes=50)
    db.x("INSERT INTO drop_places(domain, day, place) VALUES ('n30000.com', '2026-12-25', 30000)")
    assert not f.due()  # nothing is raced for
    db.x("INSERT INTO schedules(domain, start_at, end_at, interval_ms, registrar, status) VALUES ('n30000.com',?,?,500,'x','running')",
         (start.isoformat(), end.isoformat()))
    assert f.due() and await f.prepare()
    plan = times.expect("n30000.com", start, end)
    for _ in range(18):
        await f.ask()
        now[0] += timedelta(seconds=10)
        tick[0] += 10
    x = times.expect("n30000.com", start, end)
    assert abs((x["at"] - plan["at"]).total_seconds() - 17) < 5 and "late, seen as it goes" in x["how"]
    assert (x["to"] - x["from"]) < (plan["to"] - plan["from"]) / 2 and x["from"] <= plan["at"] + timedelta(seconds=17) <= x["to"]
    tick[0] += follow.OLD + 1  # no answers for a minute: back to the plan
    assert times.expect("n30000.com", start, end)["at"] == plan["at"]
    run_.full = True
    assert await f.ask() is None and f.quiet > tick[0]  # the registry had enough: no more questions
    db.set_setting("droptimes", {"focus": True, "live": False, "fast_ms": 200})
    assert not f.on()


async def test_a_race_under_way_gets_the_new_moment(db):
    reg, t = Noted(), utcnow()
    s = Scheduler(db, FakePool([reg]), NullNotifier())
    x = {"from": t, "at": t, "to": t + timedelta(seconds=60), "how": ""}

    class Times:
        def expect(self, *a):
            return dict(x)

    class Live:
        version = 0
    s.times, s.live = Times(), Live()
    sid = s.add("a.com", t, t + timedelta(seconds=1.2), 200, "fake")
    job = asyncio.create_task(s._run(db.one("SELECT * FROM schedules WHERE id=?", (sid,))))
    await asyncio.sleep(0.2)
    x["at"], s.live.version = t + timedelta(seconds=30), 1
    s.follow()
    assert s.racers[sid].expect["at"] == t + timedelta(seconds=30)
    await job
