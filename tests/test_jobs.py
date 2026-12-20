import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from conftest import FakePool, FakeReg, NullNotifier

from dropcatch.engine import Racer
from dropcatch.jobs import MAX_REJECTIONS, Scheduler, Watcher
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.prices import PriceService, Quote
from dropcatch.rdap import RdapError
from dropcatch.registrars.base import CAUGHT, ERROR, RATE_LIMITED, TAKEN, TIMEOUT

now = lambda: datetime.now(timezone.utc)  # noqa: E731


@pytest.mark.asyncio
async def test_racer_stops_domain_after_catch(db):
    a = FakeReg("a", [TAKEN, TAKEN, CAUGHT])
    b = FakeReg("b", [TAKEN])
    racer = Racer(db, "race", 1, ["x.com"], [a, b], 20, now() + timedelta(seconds=5))
    caught = await racer.run()
    assert caught == {"x.com": "a"}
    calls = a.calls + b.calls
    await asyncio.sleep(0.1)
    assert a.calls + b.calls == calls  # nothing fired after the catch
    assert db.attempt_stats("race", 1)["catches"] == 1


@pytest.mark.asyncio
async def test_racer_caps_in_flight(db):
    slow = FakeReg("slow", [TAKEN], delay=0.3)
    racer = Racer(db, "race", 2, ["x.com"], [slow], 20, now() + timedelta(seconds=0.25), max_in_flight=2)
    await racer.run()
    assert slow.calls == 2


@pytest.mark.asyncio
async def test_scheduler_runs_window_and_marks_caught(db):
    reg = FakeReg("a", [TAKEN, CAUGHT])
    n = NullNotifier()
    sch = Scheduler(db, FakePool([reg]), n)
    sid = sch.add("win.com", now() - timedelta(seconds=1), now() + timedelta(seconds=5), 20, "a")
    sch.tick()
    assert db.one("SELECT status FROM schedules WHERE id=?", (sid,))["status"] == "running"
    for _ in range(50):
        await asyncio.sleep(0.05)
        if db.one("SELECT status FROM schedules WHERE id=?", (sid,))["status"] == "caught":
            break
    row = db.one("SELECT * FROM schedules WHERE id=?", (sid,))
    assert row["status"] == "caught" and row["caught_by"] == "a"
    assert n.sent and n.sent[0][0] == "caught"


def test_scheduler_arms_and_misses(db):
    sch = Scheduler(db, FakePool([FakeReg("a")]), NullNotifier())
    soon = sch.add("soon.com", now() + timedelta(minutes=5), now() + timedelta(minutes=10), 100, "a")
    later = sch.add("later.com", now() + timedelta(hours=5), now() + timedelta(hours=6), 100, "a")
    gone = sch.add("gone.com", now() - timedelta(hours=2), now() - timedelta(hours=1), 100, "a")
    sch.tick()
    st = {r["id"]: r["status"] for r in db.q("SELECT id, status FROM schedules")}
    assert st == {soon: "armed", later: "queued", gone: "missed"}


def test_scheduler_master_switch_holds_fire(db):
    db.set_setting("schedule_enabled", False)
    sch = Scheduler(db, FakePool([FakeReg("a")]), NullNotifier())
    sid = sch.add("x.com", now() - timedelta(seconds=1), now() + timedelta(minutes=1), 100, "a")
    sch.tick()
    assert db.one("SELECT status FROM schedules WHERE id=?", (sid,))["status"] != "running"


class FakeRdap:
    def __init__(self, result):
        self.result = result

    async def lookup_any(self, domain):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def watcher(db, reg, rdap_result, notifier=None):
    pool = FakePool([reg])
    n = notifier or NullNotifier()
    return Watcher(db, pool, n, FakeRdap(rdap_result), Scheduler(db, pool, n))


@pytest.mark.asyncio
async def test_watch_failed_lookup_is_not_available(db):
    reg = FakeReg("a", [CAUGHT])
    w = watcher(db, reg, RdapError("down"))
    w.add(["x.com"], 15, "a")
    wid = db.one("SELECT id FROM watches")["id"]
    await w.check(wid)
    row = db.one("SELECT * FROM watches WHERE id=?", (wid,))
    assert row["status"] == "error" and reg.calls == 0


@pytest.mark.asyncio
async def test_watch_auto_registers_when_free(db):
    reg = FakeReg("a", [CAUGHT])
    n = NullNotifier()
    w = watcher(db, reg, DomainState("x.com", Stage.AVAILABLE), n)
    w.add(["x.com"], 15, "a", min_score=0)
    await w.check(db.one("SELECT id FROM watches")["id"])
    assert db.one("SELECT status FROM watches")["status"] == "secured"
    assert ("caught", "Secured x.com") in n.sent


@pytest.mark.asyncio
async def test_watch_notify_only_does_not_register(db):
    reg = FakeReg("a", [CAUGHT])
    n = NullNotifier()
    w = watcher(db, reg, DomainState("x.com", Stage.AVAILABLE), n)
    w.add(["x.com"], 15, "a", mode="notify")
    wid = db.one("SELECT id FROM watches")["id"]
    await w.check(wid)
    await w.check(wid)
    assert reg.calls == 0 and db.one("SELECT status FROM watches")["status"] == "available"
    assert [e for e, _ in n.sent] == ["available"]  # mailed once
    assert (await w.register_now(wid))["ok"]


@pytest.mark.asyncio
async def test_watch_five_account_errors_need_attention_not_lost(db):
    reg = FakeReg("a", [ERROR])
    n = NullNotifier()
    w = watcher(db, reg, DomainState("x.com", Stage.AVAILABLE), n)
    w.add(["x.com"], 15, "a", min_score=0)
    wid = db.one("SELECT id FROM watches")["id"]
    for _ in range(MAX_REJECTIONS):
        await w.check(wid)
    row = db.one("SELECT * FROM watches")
    assert row["status"] == "needs_attention" and row["rejections"] == MAX_REJECTIONS and reg.calls == MAX_REJECTIONS
    assert ("lost", "x.com needs attention") in n.sent
    # the loop leaves it alone; adding it again resumes it with a clean count
    assert not db.q("SELECT id FROM watches WHERE status NOT IN ('secured','lost','needs_attention')")
    w.add(["x.com"], 15, "a", min_score=0)
    row = db.one("SELECT * FROM watches")
    assert row["status"] == "queued" and row["rejections"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", [TAKEN, RATE_LIMITED, TIMEOUT])
async def test_watch_keeps_trying_a_free_name_on_taken_rate_limit_timeout(db, outcome):
    reg = FakeReg("a", [ERROR, ERROR, ERROR, ERROR, outcome])
    w = watcher(db, reg, DomainState("x.com", Stage.AVAILABLE))
    w.add(["x.com"], 15, "a", min_score=0)
    wid = db.one("SELECT id FROM watches")["id"]
    for _ in range(20):
        await w.check(wid)
    row = db.one("SELECT * FROM watches")
    assert row["status"] == "available" and row["rejections"] == 0 and reg.calls == 20
    nxt = datetime.fromisoformat(row["next_check"])
    assert nxt - now() < timedelta(seconds=11)  # a free name is retried within seconds


@pytest.mark.asyncio
async def test_watch_max_price(db):
    reg = FakeReg("a", [CAUGHT], price=99)
    w = watcher(db, reg, DomainState("x.com", Stage.AVAILABLE))
    w.add(["x.com"], 15, "a", max_price=10, min_score=0)
    await w.check(db.one("SELECT id FROM watches")["id"])
    assert reg.calls == 0 and "over your max" in db.one("SELECT note FROM watches")["note"]


@pytest.mark.asyncio
async def test_pending_delete_arms_a_window(db):
    drop = now() + timedelta(days=2)
    st = DomainState("x.com", Stage.PENDING_DELETE, estimated_drop=drop, confidence="HIGH")
    w = watcher(db, FakeReg("a"), st)
    w.add(["x.com"], 15, "a", min_score=0)
    await w.check(db.one("SELECT id FROM watches")["id"])
    sched = db.q("SELECT * FROM schedules")
    assert len(sched) == 1 and sched[0]["source"] == "watch"
    assert sched[0]["start_at"] == (drop - timedelta(minutes=5)).isoformat()
    await w.check(db.one("SELECT id FROM watches")["id"])
    assert len(db.q("SELECT * FROM schedules")) == 1  # not duplicated


@pytest.mark.asyncio
async def test_missed_window_rearms_for_the_next_delete_run(db):
    st = DomainState("x.com", Stage.PENDING_DELETE, estimated_drop=now() - timedelta(hours=1), confidence="HIGH")
    w = watcher(db, FakeReg("a"), st)
    w.add(["x.com"], 15, "a", min_score=0)
    wid = db.one("SELECT id FROM watches")["id"]
    await w.check(wid)
    db.x("UPDATE schedules SET status='missed'")  # the registry did not delete it in that run
    st.estimated_drop = now() + timedelta(hours=20)  # classify rolls a still-held name to the next run
    await w.check(wid)
    rows = db.q("SELECT status, start_at FROM schedules ORDER BY id")
    assert [r["status"] for r in rows] == ["missed", "queued"]
    assert rows[1]["start_at"] == (st.estimated_drop - timedelta(minutes=5)).isoformat()


@pytest.mark.asyncio
async def test_price_alert_threshold(db, monkeypatch):
    n = NullNotifier()
    svc = PriceService(db, FakePool([]), n)
    quotes = iter([Quote(100.0), Quote(95.0), Quote(80.0)])

    async def fake_quote(domain, source):
        return next(quotes)
    monkeypatch.setattr(svc, "quote", fake_quote)
    svc.add(["p.com"], "sedo", 60, 10, "both")
    pid = db.one("SELECT id FROM price_watches")["id"]
    await svc.check(pid)
    assert db.one("SELECT status FROM price_watches")["status"] == "stable"
    await svc.check(pid)
    assert db.one("SELECT status FROM price_watches")["status"] == "falling"  # -5%: emailed, not flagged
    await svc.check(pid)
    row = db.one("SELECT * FROM price_watches")
    assert row["status"] == "alert" and row["prev_price"] == 95.0
    assert len(db.q("SELECT * FROM alerts")) == 1
    assert len(n.sent) == 2  # every change is mailed
    await svc.aclose()


@pytest.mark.asyncio
async def test_racer_respects_registrar_cap(db):
    slow = FakeReg("slow", [TAKEN], delay=0.3)
    slow.max_in_flight = 1
    racer = Racer(db, "race", 3, ["x.com"], [slow], 20, now() + timedelta(seconds=0.25), max_in_flight=4)
    await racer.run()
    assert slow.calls == 1


def test_old_databases_get_the_coupon_columns(tmp_path):
    import sqlite3
    from dropcatch.db import DB
    p = tmp_path / "old.db"
    c = sqlite3.connect(p)
    c.executescript("CREATE TABLE races (id INTEGER PRIMARY KEY, domains TEXT NOT NULL, registrars TEXT NOT NULL,"
                    " interval_ms INTEGER NOT NULL, max_seconds INTEGER NOT NULL,"
                    " status TEXT NOT NULL DEFAULT 'running', started_at TEXT, ended_at TEXT);"
                    "INSERT INTO races(domains, registrars, interval_ms, max_seconds) VALUES ('[]','[]',500,60);")
    c.close()
    db = DB(p)
    assert db.one("SELECT coupon FROM races")["coupon"] is None
    for t in ("schedules", "watches"):
        assert "coupon" in {r["name"] for r in db.q(f"PRAGMA table_info({t})")}
