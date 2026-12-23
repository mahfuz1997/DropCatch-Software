from datetime import datetime, timedelta, timezone

import dropcatch.droptimes as DT
from conftest import FakePool, FakeReg, NullNotifier
from dropcatch.registrars.base import CAUGHT, TAKEN
from dropcatch.droptimes import DropTimes, pace_of
from dropcatch.engine import Racer
from dropcatch.jobs import Scheduler
from dropcatch.lifecycle import DomainState, Stage

NOW = datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc)
NOON = NOW.replace(hour=12)
T = lambda s: NOON + timedelta(seconds=s)  # noqa: E731


def word(i):
    return "".join(chr(97 + i // 26 ** k % 26) for k in range(5))


def listing(day="2026-12-22", n=40_000):
    return ("DOMAIN:EXPIRES_DATE\n" + "".join(f"{word(i).upper()}.COM:{day}\n" for i in range(n))).encode()


def test_pace_comes_from_the_names_taken_at_once():
    quick = [(p, p * 0.0246 + 1) for p in range(21_000, 100_000, 5_000)]
    late = [(p, p * 0.0246 + 900) for p in range(22_000, 90_000, 9_000)]
    pace, n = pace_of(quick + late)
    assert abs(pace - 0.0246) < 0.0002 and n == len(quick)
    assert pace_of(late) is None and pace_of(quick[:5]) is None
    assert pace_of([(50_000, 50_000 * 0.2)] * 20) is None  # a run that didn't work as expected teaches nothing


async def test_a_watched_name_gets_its_moment_and_the_pace_is_learned(db, monkeypatch):
    monkeypatch.setattr(DT, "utcnow", lambda: NOW)

    class Rdap:
        asked = 0

        async def lookup_any(self, d):
            self.asked += 1
            return DomainState(d, Stage.ACTIVE, registered=T(places[d] * 0.03))
    raw = listing()
    places = {word(i) + ".com": i + 1 for i in range(40_000)}
    t = DropTimes(db, Rdap())
    t.keep(b"<html>not the list</html>")
    assert not t.file.exists()
    t.keep(raw)
    name = word(30_000) + ".com"
    db.x("INSERT INTO watches(domain, registrar, mode, status) VALUES (?, 'auto', 'auto', 'pending_delete')", (name,))
    assert await t.place() == 1 and await t.place() == 0
    e = t.expect(name, T(-300), T(3600))
    assert abs((e["at"] - T(30_001 * DT.PACE)).total_seconds()) < 1 and e["from"] < e["at"] < e["to"]
    assert t.due() == "2026-12-22"
    pace, _ = await t.learn("2026-12-22")
    assert abs(pace - 0.03) < 0.0003 and t.rdap.asked == DT.SAMPLE and t.due() is None
    assert abs((t.expect(name, T(-300), T(3600))["at"] - T(900)).total_seconds()) < 12
    assert t.expect(name, T(5000), T(6000)) is None      # a window for some other moment isn't slowed down
    assert t.expect("unknown.com", T(0), T(60)) is None
    db.set_setting("droptimes", {"focus": False, "fast_ms": 200})
    assert t.expect(name, T(-300), T(3600)) is None and t.due() is None


async def test_nothing_is_learned_when_the_registry_doesnt_answer(db, monkeypatch):
    monkeypatch.setattr(DT, "utcnow", lambda: NOW)

    class Down:
        async def lookup_any(self, d):
            raise RuntimeError("no")
    t = DropTimes(db, Down())
    t.keep(listing(n=30_000))
    assert await t.learn("2026-12-22") is None and t.due() == "2026-12-22"  # tried again later


def test_other_extensions_go_by_the_names_you_lost(db):
    t = DropTimes(db, None)
    for i in range(9):
        db.x("INSERT INTO outcomes(domain, added_at, reason, result, registered_at, gap) VALUES (?,?,'lost','taken',?,-5)",
             (f"n{i}.io", NOW.isoformat(), (NOON + timedelta(days=-i, seconds=600 + i)).isoformat()))
    e = t.expect("new.io", T(0), T(3600))
    assert T(595) < e["at"] < T(615) and "9 .io names" in e["how"]
    assert t.expect("new.co", T(0), T(3600)) is None


def test_a_race_asks_fastest_around_the_drop(db):
    e = {"from": T(100), "at": T(150), "to": T(200)}
    r = Racer(db, "race", 1, ["a.com"], [FakeReg()], 500, T(3600), expect=e, fast_ms=100)
    assert (r.pause(T(0)), r.pause(T(150)), r.pause(T(300))) == (2.0, 0.1, 0.5)
    assert abs(r.pause(T(99.7)) - 0.3) < 0.01  # wakes when the name can drop
    assert Racer(db, "race", 1, ["a.com"], [FakeReg()], 50, T(3600), expect=e, fast_ms=100).pause(T(150)) == 0.05
    assert Racer(db, "race", 1, ["a.com"], [FakeReg()], 500, T(3600)).pause(T(0)) == 0.5


async def test_a_window_uses_the_expected_moment(db):
    class Times:
        def expect(self, d, s, e):
            return {"from": s, "at": s, "to": e, "how": "x"}
    reg = FakeReg(outcomes=(TAKEN,) * 7 + (CAUGHT,))  # at the slow pace the window would end after one request
    s = Scheduler(db, FakePool([reg]), NullNotifier())
    s.times = Times()
    now = datetime.now(timezone.utc)
    db.set_setting("droptimes", {"focus": True, "fast_ms": 30})
    sid = s.add("a.com", now, now + timedelta(seconds=4), 5000, "fake")
    await s._run(db.one("SELECT * FROM schedules WHERE id=?", (sid,)))
    assert reg.calls > 6
