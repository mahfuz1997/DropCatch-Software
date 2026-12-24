"""The database under load: nobody waits for a long write, and a list is saved whole or not at all."""
from __future__ import annotations

import asyncio
import json
import random
import sqlite3
import threading
import time

import pytest

from dropcatch.db import APART, DB, PIECE


def in_thread(f, *a):
    got = []
    t = threading.Thread(target=lambda: got.append(f(*a)))
    t.start()
    t.join(5)
    assert got, "still waiting"
    return got[0]


def test_reading_from_a_thread_waits_for_nobody(db):
    db.x("INSERT INTO sales_tlds(tld, n_1y) VALUES ('com', 1)")
    with db.lock:  # somebody is writing
        assert in_thread(db.one, "SELECT n_1y FROM sales_tlds")["n_1y"] == 1
    with db.together():
        db.x("UPDATE sales_tlds SET n_1y=2")
        assert db.one("SELECT n_1y FROM sales_tlds")["n_1y"] == 2  # its own writing is seen
        assert in_thread(db.one, "SELECT n_1y FROM sales_tlds")["n_1y"] == 1  # nobody else sees half of it
    assert in_thread(db.one, "SELECT n_1y FROM sales_tlds")["n_1y"] == 2


def test_a_reading_connection_cannot_write(db):
    def write():
        c = db._reader()
        try:
            c.execute("DELETE FROM settings")
        except sqlite3.OperationalError as e:
            return str(e)
        finally:
            db._readers.append(c)
    assert "readonly" in in_thread(write)


def test_all_of_it_or_nothing(db):
    with pytest.raises(sqlite3.IntegrityError):
        with db.together():
            db.x("INSERT INTO sales_tlds(tld, n_1y) VALUES ('com', 1)")
            with db.together():  # part of the larger one
                db.x("INSERT INTO sales_tlds(tld, n_1y) VALUES ('net', 1)")
            db.x("INSERT INTO sales_tlds(tld, n_1y) VALUES ('com', 2)")
    assert db.q("SELECT * FROM sales_tlds") == [] and not db.conn.in_transaction


def test_writes_that_need_not_wait_for_the_disk_end_where_they_should(db):
    level = lambda: db.conn.execute("PRAGMA synchronous").fetchone()[0]  # noqa: E731
    assert level() == 2
    with db.quick():
        assert level() == 1
        with db.quick(), db.together(), db.quick():
            assert level() == 1
        assert level() == 1  # the outermost one decides
    assert level() == 2
    with db.quick(False):
        assert level() == 2
        with db.quick():
            assert level() == 1
        assert level() == 2


def test_a_long_list_lets_others_in_between(db):
    waits, stop = [], threading.Event()

    def other():
        while not stop.is_set():
            t = time.perf_counter()
            with db.lock:
                waits.append(time.perf_counter() - t)
            time.sleep(0.001)
    t = threading.Thread(target=other)
    t.start()
    try:
        assert db.many("INSERT INTO tld_use(domain, taken, at) VALUES (?, '', '')", [(f"{i}.com",) for i in range(20_000)]) == 20_000
    finally:
        stop.set()
        t.join()
    assert db.one("SELECT COUNT(*) n FROM tld_use")["n"] == 20_000
    assert len(waits) > 10  # it got a turn between the pieces, again and again


def test_refilling_a_table_keeps_its_shape(db):
    shape = lambda: db.one("SELECT sql FROM sqlite_master WHERE name='sales_tlds'")["sql"].replace('"', "").split("(", 1)[1]  # noqa: E731
    before = shape()
    for rows in ([("com", 1), ("net", 2)], [("org", 3), ("org", 4)]):
        db.refill("sales_tlds", "tld, n_1y", rows)
        assert {r["tld"]: r["n_1y"] for r in db.q("SELECT tld, n_1y FROM sales_tlds")} == dict(rows)
        assert shape() == before and not db.one("SELECT 1 FROM sqlite_master WHERE name='sales_tlds_new'")


# ------------------------------------------------------------------ settings with a long list

def rows(n, tag="a"):
    return [{"domain": f"{tag}{i}.com", "score": i, "note": "é"} for i in range(n)]


def test_a_long_list_is_stored_in_pieces_and_reads_the_same(db):
    value = {"ok": True, "rows": rows(230), "find": {"rows": rows(101, "f"), "at": "x"}, "paste": {"rows": rows(3, "p")}, "sources": [1, 2]}
    db.set_setting("k", value)
    assert db.setting("k") == value and in_thread(db.setting, "k") == value
    assert db.setting("k", rows=False) == {"ok": True, "find": {"at": "x"}, "paste": {"rows": rows(3, "p")}, "sources": [1, 2]}
    kept = {(r["part"], r["n"]): r["data"] for r in db.q("SELECT * FROM setting_rows WHERE key='k'")}
    assert len(kept) == -(-230 // PIECE) + -(-101 // PIECE) and APART not in db.setting("k")

    value["rows"][60]["score"] = -1  # one name changes: one piece is written again
    n = db.conn.total_changes
    db.set_setting("k", value)
    assert db.conn.total_changes - n == 2 and db.setting("k") == value

    short = {"ok": True, "rows": rows(5)}
    db.set_setting("k", short)
    assert db.setting("k") == short and not db.q("SELECT * FROM setting_rows")


def test_a_list_saved_by_an_older_version(db):
    value = {"ok": True, "rows": rows(300)}
    db.x("INSERT INTO settings(key, value) VALUES ('k', ?)", (json.dumps(value),))
    assert db.setting("k") == value and db.setting("k", rows=False) == {"ok": True}
    db.set_setting("k", value)
    assert db.setting("k") == value and db.one("SELECT COUNT(*) n FROM setting_rows")["n"] == 6


# ------------------------------------------------------------------ requests, added up

def test_the_totals_say_what_counting_every_line_says(db):
    rnd = random.Random(4)

    def more(n):
        db.many("INSERT INTO attempts(kind, ref_id, at, domain, registrar, status, error_code, message, ms) VALUES (?,?,?,?,?,?,?,?,?)",
                [(rnd.choice(("schedule", "race")), rnd.choice((None, 1, 2)), f"2026-12-{rnd.randint(1, 9):02d}T12:00:{rnd.randint(10, 59)}+00:00",
                  rnd.choice(("a.com", "b.com")), rnd.choice(("x", "y")), rnd.choice(("taken", "error", "caught")), rnd.choice((None, "", "E1")),
                  rnd.choice((None, "no", "yes")), rnd.choice((None, 5, 80))) for _ in range(n)])

    def check():
        want = db.q("SELECT substr(at, 1, 10) day, kind, COALESCE(ref_id, 0) ref_id, domain, registrar, status, COALESCE(error_code, '') error_code, COUNT(*) n, "
                    "SUM(ms) ms, COUNT(ms) timed, MAX(COALESCE(message, '')) message, MIN(at) first, MAX(at) last FROM attempts GROUP BY 1,2,3,4,5,6,7 ORDER BY 1,2,3,4,5,6,7")
        assert want == db.q("SELECT day, kind, ref_id, domain, registrar, status, error_code, SUM(n) n, SUM(ms) ms, SUM(timed) timed, MAX(message) message, "
                            "MIN(first) first, MAX(last) last FROM requests GROUP BY 1,2,3,4,5,6,7 ORDER BY 1,2,3,4,5,6,7")
    check()
    for n in (700, 1, 0, 900):
        more(n)
        check()                                  # nothing added up yet, or only a part
        assert db.fold(piece=333) == n
        check()
    assert db.one("SELECT upto FROM request_fold")["upto"] == 1601


def test_the_log_is_emptied_in_the_background(db):
    db.checkpoint()
    assert not db.checkpoint()  # nothing new
    db.x("INSERT INTO sales_tlds(tld, n_1y) VALUES ('com', 1)")
    assert in_thread(db.checkpoint) and not db.checkpoint()
    raw = sqlite3.connect(f"file:{db.path}?mode=ro&immutable=1", uri=True)  # the file by itself, without the log
    assert raw.execute("SELECT n_1y FROM sales_tlds").fetchall() == [(1,)]
    raw.close()


def test_closing_closes_every_connection(tmp_path):
    db = DB(tmp_path / "c.db")
    in_thread(db.q, "SELECT 1")
    assert len(db._readers) == 1
    db.close()
    (tmp_path / "c.db").rename(tmp_path / "moved.db")  # Windows refuses this while anything has it open
    assert DB(":memory:").q("SELECT 1 n") == [{"n": 1}]


@pytest.mark.asyncio
async def test_a_deleted_windows_number_is_not_used_again(db):
    from datetime import timedelta

    from conftest import FakePool, FakeReg, NullNotifier
    from dropcatch.clock import utcnow
    from dropcatch.jobs import Scheduler
    s = Scheduler(db, FakePool([FakeReg()]), NullNotifier())
    add = lambda: s.add("a.com", utcnow() + timedelta(hours=1), utcnow() + timedelta(hours=2), 500, "fake")  # noqa: E731
    first = add()
    db.log_attempt("schedule", first, "a.com", "fake", "taken")
    s.delete(first)
    second = add()
    assert second == first + 1 and db.attempt_stats("schedule", second)["sent"] == 0
    db.log_attempt("schedule", second, "a.com", "fake", "taken")
    db.fold()
    db.x("DELETE FROM attempts")  # packed away long ago
    s.delete(second)
    assert add() == second + 1


@pytest.mark.asyncio
async def test_the_main_loop_reads_what_it_just_wrote(db):
    db.x("INSERT INTO sales_tlds(tld, n_1y) VALUES ('com', 1)")
    assert db.one("SELECT n_1y FROM sales_tlds")["n_1y"] == 1 and not db._readers
    assert (await asyncio.to_thread(db.one, "SELECT n_1y FROM sales_tlds"))["n_1y"] == 1 and len(db._readers) == 1
