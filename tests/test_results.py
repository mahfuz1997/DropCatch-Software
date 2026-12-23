from datetime import timedelta

import pytest

from dropcatch.clock import utcnow
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.results import ENOUGH, PER_BAND, Results


class Rdap:
    def __init__(self, state=None):
        self.state = state

    async def lookup_any(self, d):
        if self.state is None:
            raise RuntimeError("no answer")
        return self.state


class Scores:
    def settings(self):
        return {"min_score": 95}


@pytest.fixture
def res(db):
    return Results(db, Rdap(), Scores())


def attempt(db, d, at, status="taken", ms=200, reg="fake", code=""):
    db.log_attempt("race", 1, d, reg, status, code, 200, status, ms)
    db.x("UPDATE attempts SET at=? WHERE id=(SELECT MAX(id) FROM attempts)", (at.isoformat(),))


def due(db):
    db.x("UPDATE outcomes SET check_at=? WHERE check_at IS NOT NULL", ((utcnow() - timedelta(minutes=1)).isoformat(),))


async def test_how_late_we_were(db, res):
    drop = (utcnow() - timedelta(hours=3)).replace(microsecond=0)
    attempt(db, "late.com", drop + timedelta(seconds=1.7))  # answered 1.7 s after, sent 0.2 s earlier
    attempt(db, "early.com", drop - timedelta(seconds=5))
    attempt(db, "early.com", drop + timedelta(seconds=5))
    assert res.note_lost() == 2 and res.note_lost() == 0
    res.rdap.state = DomainState("x", Stage.ACTIVE, registered=drop, registrar="GoDaddy", nameservers=["ns1.afternic.com"])
    due(db)
    await res.run()
    r = {x["domain"]: x for x in res.report()["losses"]}
    assert r["late.com"]["gap"] == 1.5 and r["early.com"]["gap"] == -5.2
    assert r["late.com"]["registrar"] == "GoDaddy" and r["late.com"]["for_sale"] == 1
    rep = res.report()
    assert rep["late"] == 1 and rep["in_time"] == 1
    assert db.one("SELECT COUNT(*) n FROM outcomes WHERE check_at IS NOT NULL")["n"] == 2  # looked at again in 3 weeks


async def test_date_only_registries_give_no_seconds(db, res):
    midnight = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    attempt(db, "a.de", utcnow() - timedelta(hours=2))
    res.note_lost()
    res.rdap.state = DomainState("a.de", Stage.ACTIVE, registered=midnight)
    due(db)
    await res.run()
    row = db.one("SELECT * FROM outcomes")
    assert row["result"] == "taken" and row["gap"] is None


async def test_failed_lookups_are_never_counted(db, res):
    res.note_skipped([{"domain": "a.com", "score": 96, "status": "available"}])
    for _ in range(6):
        due(db)
        await res.run()
    row = db.one("SELECT * FROM outcomes")
    assert row["result"] is None and row["check_at"] is None and res.bands()[0]["checked"] == 0


async def test_renewed_by_its_owner_is_not_a_win_for_anyone(db, res):
    res.note_skipped([{"domain": "a.com", "score": 96, "status": "pending_delete"}])
    res.rdap.state = DomainState("a.com", Stage.ACTIVE, registered=utcnow() - timedelta(days=3000))
    due(db)
    await res.run()
    assert db.one("SELECT result FROM outcomes")["result"] == "kept" and res.bands()[0]["checked"] == 0


def test_sample_is_spread_over_the_bands(db, res):
    rows = [{"domain": f"n{s}x{i}.com", "score": s, "status": "available"} for s in (97, 92, 86) for i in range(50)]
    rows += [{"domain": f"n{s}x{i}.com", "score": s, "status": "available"} for s in (77, 60) for i in range(50)]
    assert res.note_skipped(rows + [{"domain": "t.com", "score": 99, "status": "taken"}]) == 150 + 2 * PER_BAND
    assert [b["waiting"] for b in res.bands()] == [50, 50, 50, 0, PER_BAND, PER_BAND]  # all of the top ones, a sample below 80


def test_blocked_and_simulated_requests_are_not_losses(db, res):
    t = utcnow() - timedelta(hours=2)
    attempt(db, "a.com", t, "error", code="LIMIT")
    attempt(db, "b.com", t, reg="dryrun")
    attempt(db, "c.com", t)
    attempt(db, "c.com", t, "caught")
    assert res.note_lost() == 0
    assert [r["registrar"] for r in res.report()["registrars"]] == ["fake"]




def test_advice(res):
    bands = res.bands()
    assert res.advice(bands, 95)["level"] == "wait"
    def fill(a, b):
        for x, t in ((bands[0], a), (bands[1], b)):
            x.update(checked=ENOUGH, rate=100 * t / ENOUGH)
        return res.advice(bands, 95)
    assert fill(20, 6)["level"] == "ok"
    low = fill(20, 19)
    assert low["level"] == "lower" and low["minimum"] == 90
    assert fill(0, 0)["level"] == "ok"
    bands[0].update(checked=0, rate=None)
    bands[2].update(checked=ENOUGH, rate=10)
    got = res.advice(bands, 95)  # nothing at 95: say so, don't call the minimum right
    assert got["level"] == "wait" and "minimum of 95" in got["text"]
