import asyncio
import gc
from datetime import timedelta

from dropcatch import calm
from dropcatch.calm import Calm, Hold
from dropcatch.clock import utcnow


def window(db, start, end, status="queued"):
    now = utcnow()
    db.x("INSERT INTO schedules(domain, start_at, end_at, interval_ms, registrar, status) VALUES ('a.com',?,?,500,'fake',?)",
         ((now + timedelta(seconds=start)).isoformat(), (now + timedelta(seconds=end)).isoformat(), status))


def test_a_race_and_a_window_about_to_start_are_busy(db):
    racing = []
    c = Calm(db, lambda: bool(racing))
    assert not c.busy()
    racing.append(1)
    assert c.busy()
    racing.clear()
    window(db, -60, -10)              # over
    window(db, -10, 60, "paused")     # not going to run
    window(db, 3600, 7200)            # an hour away
    assert not c.busy()
    window(db, 60, 600)
    assert c.busy()


async def test_memory_is_looked_through_in_quiet_moments_only(db, monkeypatch):
    monkeypatch.setattr(calm, "FIRST", 0)
    sleep, racing, looks = asyncio.sleep, [1], []
    monkeypatch.setattr(calm.asyncio, "sleep", lambda s: sleep(0.001))
    before = gc.get_threshold()
    c = Calm(db, lambda: bool(racing))
    tidy = c.tidy
    monkeypatch.setattr(c, "tidy", lambda: looks.append(1) or tidy())
    t = asyncio.create_task(c.loop())
    await sleep(0.05)
    assert not looks and gc.get_threshold()[2] == calm.AT_MOST
    racing.clear()
    for _ in range(500):
        await sleep(0.01)
        if looks:
            break
    await sleep(0.05)
    assert len(looks) == 1 and gc.get_freeze_count() > 0  # and not again before EVERY has passed
    t.cancel()
    await asyncio.gather(t, return_exceptions=True)
    assert gc.get_threshold() == before


def test_what_was_set_aside_is_freed_once_it_is_no_longer_used(db):
    import weakref

    class Ring:
        pass
    c, a = Calm(db, lambda: False), Ring()
    a.me, ref = a, weakref.ref(a)
    c.tidy()
    del a
    gc.collect()
    assert ref() is not None  # set aside: not looked at
    c.tidy()
    assert ref() is None


def test_list_runs_wait_for_a_race_that_is_close_but_not_for_ever(db, monkeypatch):
    clock, racing = [1000.0], []
    monkeypatch.setattr(calm.time, "monotonic", lambda: clock[0])
    hold = Hold(Calm(db, lambda: bool(racing)))
    assert not hold()                       # nothing planned
    window(db, calm.NEAR - 30, calm.NEAR + 600)
    assert hold() and not hold.calm.busy()  # close enough to wait, long before the race itself
    clock[0] += calm.LATEST - 1
    assert hold()
    clock[0] += 2
    assert not hold()                       # it has waited long enough: the list comes first now
    clock[0] += 60
    assert hold()                           # the next list waits again
    db.x("DELETE FROM schedules")
    assert not hold()
    racing.append(1)
    assert hold()
    clock[0] += 24 * 3600                   # tomorrow's list has not been waiting since today
    assert hold()
