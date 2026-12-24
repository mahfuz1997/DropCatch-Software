"""Daily learning: follows names, learns from both sources, keeps only what helps, and can be undone."""
import json
import random
from datetime import datetime, timedelta, timezone

import pytest

from dropcatch import learning
from dropcatch.db import DB
from dropcatch.droptimes import DropTimes
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.scoring import learn, score_domain
from dropcatch.scoring.factors import default_weight
from dropcatch.scoring.service import ScoreService
from test_web import H, client, login  # noqa: F401 - fixture

NOW = datetime(2026, 12, 22, 16, tzinfo=timezone.utc)
FRONT = "solar cloud smart green river stone maple silver golden urban happy bright rapid ocean forest coffee garden kitchen travel market".split()
BACK = "house works studio group trade point bridge field tower valley store shop table light path craft forge nest harbor corner".split()


def world(rng, n, like):
    """Names and who wanted them: `like(name)` is the chance."""
    out = []
    for _ in range(n):
        d = rng.choice(FRONT) + rng.choice(BACK) + rng.choice(["", "", str(rng.randrange(10, 999))]) + ".com" if rng.random() < .6 \
            else "".join(rng.choice("bcdfglmnprstvz") + rng.choice("aeiou") for _ in range(rng.choice([2, 3, 4]))) + "x.com"
        out.append((d, int(rng.random() < like(d))))
    return out


def test_fit_moves_a_rule_the_world_disagrees_with_and_holds_the_others():
    rng = random.Random(4)

    def like(d):  # follows the score, except that short coined names are wanted far more
        s = score_domain(d).score
        return min(.9, .03 + max(0, s - 35) / 180 + (.5 if len(d) <= 9 and d[-5] == "x" else 0))
    rows = [(*learn.points(d, {}, {}, None), y, "drops") for d, y in world(rng, 3000, like)]
    got = learn.fit(rows)
    assert got and max(got.values()) > 1.1
    assert all(learn.LOW <= m <= learn.HIGH for m in got.values())
    assert all(i in learn.LEARNABLE for i in got)


def test_risks_are_never_learned():
    assert not any(i.startswith(("risk_", "pol_", "ext_", "imp_")) for i in learn.LEARNABLE)
    assert "word_commercial" in learn.LEARNABLE and "sem_pair_relatedness" in learn.LEARNABLE


def test_one_day_is_a_small_step_and_yours_win():
    assert learn.step({}, {"a": 1.5, "b": .97, "c": .5}) == {"a": 1.1, "b": .97, "c": .9}
    assert learn.step({"a": 1.1}, {}) == {}
    assert learn.merge({"word_commercial": 2.0}, {"word_commercial": .8, "word_phrase": 1.2}, default_weight) == \
        {"word_commercial": 2.0, "word_phrase": pytest.approx(1.2 * default_weight("word_phrase"))}  # on top of the shipped weight


def test_a_gain_that_costs_the_other_source_is_refused(monkeypatch):
    rows = [(d, y, src) for src in ("drops", "bids") for d, y in world(random.Random(2), 200, lambda d: .3)]
    monkeypatch.setattr(learn, "fit", lambda rows: {"word_commercial": 1.1})
    monkeypatch.setattr(learn, "compare", lambda *a: {"sources": {"drops": [.60, .66], "bids": [.63, bids]}, "sure": .99, "before": .61, "after": .64})
    for bids, kept in ((.62, False), (.63, True)):
        res = learn.study(rows, rows, {}, {}, {}, None, default_weight)
        assert res["kept"] is kept and res["weights"] == ({"word_commercial": 1.1} if kept else {})


def test_ranking_is_measured_source_by_source():
    y, src = [1, 0, 1, 0], ["bids", "bids", "drops", "drops"]
    res = learn.compare([5, 5, 5, 5], [9, 1, 1, 9], y, src)
    assert res["sources"] == {"bids": [.5, 1.0], "drops": [.5, 0.0]} and res["before"] == res["after"] == .5


class Reg:
    """A registry that remembers who registered what and when."""
    def __init__(self, known):
        self.known, self.asked = known, []

    async def lookup(self, d):
        self.asked.append(d)
        if self.known.get(d) == "down":
            raise RuntimeError("no answer")
        at = self.known.get(d)
        return DomainState(d, Stage.ACTIVE, registered=at) if at else DomainState(d, Stage.AVAILABLE)


@pytest.fixture
def svc(tmp_path, monkeypatch):
    monkeypatch.setenv("DROPCATCH_WORKERS", "1")
    clock = {"now": NOW}
    for m in ("dropcatch.learning.utcnow", "dropcatch.droptimes.utcnow"):
        monkeypatch.setattr(m, lambda: clock["now"])
    db = DB(str(tmp_path / "d.db"))
    reg = Reg({})
    lr = learning.Learning(db, ScoreService(db), reg, DropTimes(db, reg))
    lr.clock = clock
    return lr


def order(svc, day, names):
    svc.times.keep(("DOMAIN:EXPIRES_DATE\n" + "".join(f"{n.upper()}:{day}\n" for n in names)).encode())


async def test_a_day_of_drops_is_followed(svc):
    names = list(dict.fromkeys(d for d, _ in world(random.Random(1), 9000, lambda d: 0)))
    names += [f"{a}{b}{i}.com" for i, (a, b) in enumerate((a, b) for a in FRONT for b in BACK)][:400]
    names = names[:3000] if len(names) >= 1000 else names
    order(svc, "2026-12-22", names)
    n = await svc.sample()
    assert n and n == len(svc.db.q("SELECT * FROM learn_names WHERE state='waiting'"))
    assert await svc.sample() == 0  # once a day
    assert await svc.outcomes() == 0  # too early: nobody asked yet
    got = [r["domain"] for r in svc.db.q("SELECT domain FROM learn_names ORDER BY domain")]
    run = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
    svc.rdap.known.update({got[0]: run + timedelta(minutes=9), got[1]: run + timedelta(hours=30), got[2]: run - timedelta(days=900), got[3]: "down"})
    svc.clock["now"] = NOW + timedelta(days=1)
    assert await svc.outcomes() == n - 1
    st = {r["domain"]: r["state"] for r in svc.db.q("SELECT domain, state FROM learn_names")}
    assert [st[d] for d in got[:5]] == ["caught", "free", "kept", "waiting", "free"]


def test_auctions_soon_over_are_drawn(svc, monkeypatch):
    soon, later = "2026-12-23T20:00:00Z", "2026-12-29T20:00:00Z"
    recs = [dict(domainName="a.com", auctionType="Bid", numberOfBids=3, auctionEndTime=soon), dict(domainName="b.net", auctionType="Bid", numberOfBids=0, auctionEndTime=soon),
            dict(domainName="c.com", auctionType="Bid", numberOfBids=9, auctionEndTime=later), dict(domainName="d.com", auctionType="BuyNow", numberOfBids=0, auctionEndTime=soon),
            dict(domainName="e.org", auctionType="Bid", numberOfBids=5, auctionEndTime=soon)]
    monkeypatch.setattr(learning.feeds, "read_records", lambda path: iter(recs))
    assert svc._auctions("x") == [("a.com", "caught"), ("b.net", "free")]


def fill(svc, days, like):
    rng = random.Random(9)
    for back in range(1, days + 1):
        day = (NOW - timedelta(days=back)).date().isoformat()
        for src in ("drops", "bids"):
            svc._add([(d, day, src, 50, "caught" if y else "free") for d, y in world(rng, 260, like)])


async def test_it_waits_for_enough_days(svc):
    fill(svc, 4, lambda d: .3)
    assert not svc.ready() and await svc.study() is None
    assert svc.state()["have"] == {"drops": 4, "bids": 4}
    assert svc.state()["hour"] == learning.AUCTION_HOUR  # the page tells you from when the app has to run each day


async def test_a_lesson_is_used_listed_and_undone(svc, monkeypatch):
    fill(svc, 6, lambda d: .3)
    seen = {}

    def study(old, new, own, enabled, learned, sales, default):
        seen.update(old={r[2] for r in old}, new=len(new), n=len(old))
        return {"weights": {"word_commercial": .5}, "kept": True, "sure": .97, "before": .61, "after": .63,
                "sources": {"bids": [.6, .61], "drops": [.62, .65]}, "learned_from": len(old), "tested_on": len(new)}
    monkeypatch.setattr(learning.learn, "study", study)
    s0 = svc.scores.score("insurancefrog.com", save=False).score
    assert await svc.study()
    assert seen["old"] == {"drops", "bids"} and seen["n"] > seen["new"] > 0
    assert svc.scores.weights()[0] == {"word_commercial": .5 * default_weight("word_commercial")}  # on top of the shipped weight
    assert svc.scores.score("insurancefrog.com", save=False).score < s0
    assert await svc.study() is None  # one a day
    st = svc.state()
    assert st["can_undo"] and st["log"][0]["what"] == "changed" and st["log"][0]["moved"][0]["name"] == "Commercial keyword"
    assert next(f for f in svc.scores.catalog()["factors"] if f["id"] == "word_commercial")["learned"] == .5
    svc.scores.set_factor("word_commercial", weight=2)  # your own weight wins
    assert svc.scores.weights()[0]["word_commercial"] == 2 and svc.state()["weights"] == []
    svc.scores.reset()
    svc.enable(False)
    assert svc.scores.weights()[0] == {}  # off: the scores are the original ones
    svc.enable(True)
    assert svc.undo() and svc.scores.weights()[0] == {} and not svc.undo()
    svc.clock["now"] = NOW + timedelta(days=1)
    assert await svc.study() is None and svc.state()["until"]  # left alone for a week


async def test_an_update_with_better_rules_starts_the_lessons_over(svc, monkeypatch):
    fill(svc, 6, lambda d: .3)
    monkeypatch.setattr(learning.learn, "study", lambda *a: {"weights": {"word_commercial": .9}, "kept": True, "sure": .9, "before": .6, "after": .61, "sources": {}})
    assert await svc.study()
    restart = lambda: learning.Learning(svc.db, svc.scores, svc.rdap, svc.times).state()  # noqa: E731
    assert restart()["weights"] and restart()["can_undo"]  # a restart keeps what was learned
    monkeypatch.setattr(learning, "RULES", learning.RULES + 1)
    st = restart()  # what it had learned corrected the old rules
    assert st["weights"] == [] and st["log"][0]["what"] == "update" and not st["can_undo"]
    assert len(restart()["log"]) == len(st["log"]) and st["have"] == {"drops": 5, "bids": 5}  # once; the names followed stay


async def test_a_refused_lesson_changes_nothing(svc, monkeypatch):
    fill(svc, 6, lambda d: .3)
    monkeypatch.setattr(learning.learn, "study", lambda *a: {"weights": a[4], "kept": False, "sure": .4, "before": .6, "after": .6, "sources": {}})
    await svc.study()
    assert svc.scores.weights()[0] == {} and svc.state()["log"][0]["what"] == "same"


async def test_the_whole_lesson_with_the_real_arithmetic(svc):
    fill(svc, 6, lambda d: .75 if len(d) <= 9 else .1)
    res = await svc.study()
    assert res["learned_from"] > res["tested_on"] and json.dumps(res)


async def test_a_race_comes_first_and_a_broken_step_does_not_stop_the_rest(svc, monkeypatch):
    ran = []

    async def bad():
        raise RuntimeError("offline")

    async def good():
        ran.append(1)
    bad.__name__ = "sample"
    for n, f in (("sample", bad), ("outcomes", good), ("auctions", good), ("study", good)):
        monkeypatch.setattr(svc, n, f)
    await svc.tick()
    assert len(ran) == 3 and svc.doing == ""
    svc.busy = lambda: True
    await svc.tick()
    svc.busy, _ = (lambda: False), svc.enable(False)
    await svc.tick()
    assert len(ran) == 3


def test_the_page_can_read_switch_undo_and_reset(client):  # noqa: F811
    login(client)
    st = client.get("/api/learning").json()
    assert st["enabled"] and st["have"] == {"drops": 0, "bids": 0}
    assert client.put("/api/learning", json={"enabled": False}, headers=H).status_code == 200
    assert client.get("/api/learning").json()["enabled"] is False
    assert client.post("/api/learning/undo", headers=H).status_code == 409
    assert client.post("/api/learning/reset", headers=H).status_code == 200
    assert "learned" not in client.get("/api/settings").json()
