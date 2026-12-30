"""Old history is packed and tidied without losing anything you would miss."""
from __future__ import annotations

import asyncio
import sqlite3
import threading
from datetime import timedelta
from types import SimpleNamespace

import pytest

from dropcatch import tidy
from dropcatch.clock import utcnow
from dropcatch.db import DB, now_iso
from dropcatch.tidy import YOURS, Tidy


def ago(days: float) -> str:
    return (utcnow() - timedelta(days=days)).isoformat(timespec="milliseconds")


class Calm:
    def __init__(self):
        self.now, self.asked = False, []

    def busy(self, ahead=120):
        self.asked.append(ahead)
        return self.now


def make(db, enabled=True, memory=False) -> Tidy:
    return Tidy(db, Calm(), SimpleNamespace(memory=memory, config=lambda: {"enabled": enabled}))


def lines(db, run, name, n, days, status="taken", registrar="dryrun"):
    for i in range(n):
        db.x("INSERT INTO attempts(kind, ref_id, at, domain, registrar, status, error_code, http_status, message, ms) VALUES ('schedule',?,?,?,?,?,?,?,?,?)",
             (run, ago(days - i / 86400), name, registrar, status, "X1" if i % 3 else "", 200, f"answer {i % 4} é", 100 + i if i % 5 else None))


def shown(db, runs=(1, 2, 3), names=("one.com", "two.com", "three.com")) -> dict:
    """Everything the app can show about these requests."""
    return {"stats": db.runs_stats("schedule", list(runs)),
            "lines": [db.attempts("schedule", r, most, status, old) for r in runs for most in (7, 5000)
                      for status in (None, "taken", "caught") for old in (False, True)],
            "names": [db.lines_of(d) for d in names]}


def test_packed_lines_read_exactly_as_before(db):
    lines(db, 1, "one.com", 450, 100)
    lines(db, 1, "two.com", 30, 99.9, registrar="other")
    lines(db, 1, "one.com", 1, 99.8, "caught")
    lines(db, 2, "two.com", 40, 95)
    lines(db, 3, "three.com", 25, 5)
    # this one is still going to be looked up: who caught it?
    db.x("INSERT INTO outcomes(domain, added_at, reason, check_at) VALUES ('two.com', ?, 'lost', ?)", (ago(95), now_iso()))
    db.fold()
    before, t = shown(db), make(db)
    assert t.lines(ago(90)) == 0  # two.com's lines are needed, and it is in both old runs
    db.x("UPDATE outcomes SET check_at=NULL")
    assert t.lines(ago(90)) == 521
    left = db.q("SELECT ref_id, status, COUNT(*) n FROM attempts GROUP BY 1, 2 ORDER BY 1")
    assert [tuple(r.values()) for r in left] == [(1, "caught", 1), (3, "taken", 25)]  # a catch stays where the rest of the app looks for it
    assert shown(db) == before
    assert t.lines(ago(90)) == 0 and db.one("SELECT COUNT(*) n FROM old_requests")["n"] == 2

    lines(db, 1, "one.com", 60, 98)  # more for the same run: a second piece
    db.fold()
    more = shown(db)
    assert t.lines(ago(90)) == 60 and shown(db) == more and more != before


def test_lines_that_are_not_in_the_totals_yet_stay(db):
    lines(db, 1, "one.com", 10, 100)
    db.fold()
    lines(db, 1, "one.com", 5, 99)
    before = shown(db)
    assert make(db).lines(ago(90)) == 10
    assert db.one("SELECT COUNT(*) n FROM attempts")["n"] == 5 and shown(db) == before


def test_after_months_without_a_race_new_requests_still_count(db):
    lines(db, 1, "one.com", 20, 200)
    lines(db, 2, "two.com", 20, 190)
    db.fold()
    before, t = shown(db), make(db)
    assert t.lines(ago(90)) == 40 and shown(db) == before
    lines(db, 3, "three.com", 5, 0)  # the first requests after a long break
    db.fold()
    assert db.runs_stats("schedule", [1, 2, 3])[3]["sent"] == 5
    assert db.one("SELECT SUM(n) n FROM requests")["n"] == 45
    now = shown(db)
    assert t.lines(ago(90)) == 0 and shown(db) == now
    assert db.one("SELECT COUNT(*) n FROM attempts")["n"] == 5  # what was kept for its number is gone as well


def put(db, table, domain):
    """A row with this name in any table, whatever else the table insists on."""
    cols = [c for c in db.q(f"PRAGMA table_info({table})") if c["name"] != "id" and (c["name"] == "domain" or (c["notnull"] and c["dflt_value"] is None) or c["pk"])]
    db.x(f"INSERT INTO {table}({', '.join(c['name'] for c in cols)}) VALUES ({', '.join('?' * len(cols))})", [domain if c["name"] == "domain" else 1 for c in cols])


def score(db, domain, days, **kw):
    row = {"domain": domain, "score": 70, "grade": "B", "scored_at": ago(days), **kw}
    db.x(f"INSERT INTO domain_scores({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))


def test_only_scores_of_names_nobody_touched_are_forgotten(db, monkeypatch):
    monkeypatch.setattr(tidy, "SOME", 7)  # several rounds
    for t in YOURS:
        put(db, t, f"{t}.com")
        score(db, f"{t}.com", 200)
    score(db, "opened.com", 200, breakdown="[]")
    score(db, "looked-up.com", 200, lookup="{}")
    score(db, "new.com", 29)
    for i in range(20):
        score(db, f"list{i}.com", 31)
    assert make(db).scores(ago(30)) == 20
    left = {r["domain"] for r in db.q("SELECT domain FROM domain_scores")}
    assert left == {*(f"{t}.com" for t in YOURS), "opened.com", "looked-up.com", "new.com"}


def test_every_table_that_names_a_domain_is_thought_of(db):
    """A new table is either something you did with a name (then the name keeps its score), or belongs in this list."""
    from_lists = {"domain_scores", "attempts", "alerts", "drop_places", "tld_use", "auction_bids", "learn_names", "drop_moments", "comps", "report_sales",
                  "filter_hits", "seen", "sites"}
    tables = [r["name"] for r in db.q("SELECT name FROM sqlite_master WHERE type='table'")]
    named = {t for t in tables if any(c["name"] == "domain" for c in db.q(f"PRAGMA table_info({t})"))}
    assert named == set(YOURS) | from_lists


def test_it_waits_for_a_good_backup_and_a_quiet_time(db):
    t = make(db)
    assert not t.due()  # no backup yet
    db.set_setting("backup_state", {"ok": False, "at": now_iso()})
    assert not t.due()
    db.set_setting("backup_state", {"ok": True, "at": ago(1.01)})
    assert not t.due()
    db.set_setting("backup_state", {"ok": True, "at": now_iso()})
    assert t.due() and t.calm.asked[-1] == tidy.QUIET
    t.calm.now = True
    assert not t.due()
    t.calm.now = False
    t.tidy()
    assert not t.due()  # once a day
    assert make(DB(":memory:"), enabled=False).due() and make(DB(":memory:"), memory=True).due()  # you want no backups


def test_a_race_stops_it_and_it_goes_on_later(db):
    lines(db, 1, "one.com", 5, 100)
    lines(db, 2, "two.com", 5, 100)
    score(db, "list.com", 100)
    db.fold()
    t, seen = make(db), []
    pack = db.pack
    db.pack = lambda *a: (seen.append(a), setattr(t.calm, "now", True), pack(*a))[2]
    got = t.tidy()
    assert len(seen) == 1 and got["packed"] == 5 and got["forgotten"] == 0 and not db.setting("tidy_state")
    t.calm.now, db.pack = False, pack
    got = t.tidy()
    assert got["packed"] == 5 and got["forgotten"] == 1 and db.setting("tidy_state")["day"] == utcnow().date().isoformat()


def test_a_full_disk_is_not_tried_again_every_minute(db, monkeypatch):
    def full():
        raise sqlite3.OperationalError("database or disk is full")
    monkeypatch.setattr(db, "shrink", full)
    t = make(db, enabled=False)
    assert t.due() and t.tidy()["shrunk"] is False
    assert not t.due()  # tomorrow again


@pytest.mark.asyncio
async def test_the_loop_adds_up_new_requests_and_stops_with_the_app(db, monkeypatch):
    monkeypatch.setattr(tidy, "EVERY", 0.01)
    lines(db, 1, "one.com", 5, 1)
    t = make(db)
    task = asyncio.create_task(t.loop())
    for _ in range(3000):
        await asyncio.sleep(0.01)
        if db.one("SELECT upto FROM request_fold")["upto"] == 5:
            break
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert db.one("SELECT SUM(n) n FROM request_totals")["n"] == 5 and t.over and t._stop()


def test_room_is_given_back_only_when_it_is_much(tmp_path):
    db = DB(tmp_path / "big.db")
    assert not db.shrink()
    db.many("INSERT INTO comps(domain, price, words) VALUES (?, ?, 1)", [(f"{i:05d}" + "x" * 6000 + ".com", i) for i in range(6000)])
    db.checkpoint()
    big = (tmp_path / "big.db").stat().st_size
    db.x("DELETE FROM comps WHERE price > 0")
    assert big > 60e6 and db.shrink() and (tmp_path / "big.db").stat().st_size < 1e6
    assert not db.shrink() and db.one("SELECT COUNT(*) n FROM comps")["n"] == 1
    db.close()


def test_the_same_database_opened_again_and_again_at_once(tmp_path):
    """The app and a command line that start in the same moment, while a running app reads on."""
    path, wrong, reads = tmp_path / "a.db", [], 0
    first = DB(path)

    def again():
        for _ in range(12):
            try:
                DB(path).close()
            except sqlite3.Error as e:
                wrong.append(str(e))
    others = [threading.Thread(target=again) for _ in range(4)]
    for t in others:
        t.start()
    while any(t.is_alive() for t in others):
        try:
            first.q("SELECT COUNT(*) n FROM requests")
            reads += 1
        except sqlite3.Error as e:
            wrong.append(str(e))
    assert wrong == [] and reads > 10


def test_an_older_view_of_the_requests_is_replaced(tmp_path):
    db = DB(tmp_path / "a.db")
    db.conn.executescript("DROP VIEW requests; CREATE VIEW requests AS SELECT 1 AS n")
    db.close()
    assert "registrar" in {r["name"] for r in DB(tmp_path / "a.db").q("PRAGMA table_info(requests)")}
