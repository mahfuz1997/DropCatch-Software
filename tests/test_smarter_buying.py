"""The never-buy list, what a minimum would let through, estimates from few sales, and one switch for the daily lists."""
import json
from datetime import timedelta

import httpx
import pytest
import respx
from conftest import FakePool, FakeReg, NullNotifier
from test_droplists import DROPPED, EXPIRING, service
from test_web import client, login  # noqa: F401

from dropcatch.advice import Advisor
from dropcatch.avoid import TOPICS, clean_settings, why_not
from dropcatch.clock import utcnow
from dropcatch.jobs import Scheduler, Watcher
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.minimum import Minimum
from dropcatch.registrars.base import CAUGHT
from dropcatch.scoring.sales import SalesStats
from dropcatch.scoring.service import ScoreService

H = {"X-Requested-With": "dropcatch"}
ALL = {"topics": list(TOPICS), "words": []}


def test_topics_are_read_in_whole_words():
    for d, topic in {"pornserver.com": "adult", "xxxvideos.net": "adult", "pornhqz.com": "adult", "casinoroyal.com": "gambling",
                     "kansascbd.com": "drugs", "ammocards.com": "weapons", "debtleave.com": "dark"}.items():
        assert why_not({"topics": [topic]}, d), d
        assert why_not({"topics": [t for t in TOPICS if t != topic]}, d) is None, d
    for d in ("essexhotel.com", "whoreads.com", "trafficcam.com", "analytica.com", "cockpit.com", "solarhome.com"):
        assert why_not(ALL, d) is None, d
    assert why_not({"topics": []}, "pornserver.com") is None


def test_your_own_words_match_anywhere():
    cfg = clean_settings({"topics": ["adult", "nonsense"], "words": "Crypto, tik-tok crypto"})
    assert cfg == {"topics": ["adult"], "words": ["crypto", "tiktok"]}
    assert "crypto" in why_not(cfg, "mycryptos.com") and why_not(cfg, "tik-tokfan.com") and not why_not(cfg, "solar.com")
    with pytest.raises(ValueError):
        clean_settings({"words": ["ab"]})


def watcher(db, stage):
    class Rdap:
        async def lookup_any(self, d):
            return DomainState(d, stage, source="t", estimated_drop=utcnow() + timedelta(hours=2) if stage is Stage.PENDING_DELETE else None)
    reg = FakeReg("a", (CAUGHT,))
    pool = FakePool([reg])
    return Watcher(db, pool, NullNotifier(), Rdap(), Scheduler(db, pool, NullNotifier())), reg


async def test_auto_register_leaves_a_listed_topic_to_you(db):
    w, reg = watcher(db, Stage.AVAILABLE)
    w.add(["pornserver.com"], 5, "a", min_score=0)
    await w.check(1)
    row = db.one("SELECT * FROM watches")
    assert reg.calls == 0 and row["status"] == "available" and "never-buy list (adult)" in row["note"]
    assert (await w.buy("pornserver.com", "a"))["ok"]  # your own click still buys it
    assert reg.calls == 1 and db.one("SELECT * FROM watches")["status"] == "secured"


async def test_no_window_is_planned_and_a_planned_one_does_not_run(db):
    w, reg = watcher(db, Stage.PENDING_DELETE)
    w.add(["pornserver.com"], 5, "a", min_score=0)
    await w.check(1)
    assert not db.q("SELECT * FROM schedules")
    db.set_setting("avoid", {"topics": [], "words": []})
    await w.check(1)
    row = db.one("SELECT * FROM schedules")
    db.set_setting("avoid", {"topics": ["adult"], "words": []})  # ticked after it was planned
    await w.scheduler._run(row)
    assert reg.calls == 0 and db.one("SELECT status FROM schedules")["status"] == "missed"


@respx.mock
async def test_the_daily_run_counts_scores_and_skips_listed_topics(db):
    respx.get(DROPPED).mock(return_value=httpx.Response(200, text="lawyer.com\npornserver.com\n"))
    respx.get(EXPIRING).mock(return_value=httpx.Response(200, text=""))
    svc, _, reg = service(db, {"lawyer.com": Stage.AVAILABLE, "pornserver.com": Stage.AVAILABLE})
    svc.save_config({"auto_register": True, "registrar": "a", "min_score": 0})
    svc.scores.save_settings(min_score=1)
    await svc.run()
    rows = {r["domain"]: r for r in svc.state()["rows"]}
    assert rows["lawyer.com"]["status"] == "secured" and rows["pornserver.com"]["status"] == "available" and reg.calls == 1
    assert "never-buy" in rows["pornserver.com"]["note"] and "scores" not in svc.state()
    rep = Minimum(db).report()
    free = next(d for d in rep["days"] if d["kind"] == "free")
    assert sum(free["scores"].values()) == 2 and list(rep["held"]) == ["pornserver.com"] and rep["buys_free"]


def test_a_drop_day_is_counted_whole_and_once(db):
    from collections import Counter
    day = (utcnow() + timedelta(days=1)).date().isoformat()
    rows = [{"domain": "a.com", "score": 90, "drop_day": day, "kind": "expiring", "status": "pending_delete"}]
    m = Minimum(db)
    m.record(utcnow().date().isoformat(), rows, 50, {day: Counter({90: 1, 60: 400})})  # 400 more than the list keeps
    m.record(utcnow().date().isoformat(), rows, 50, {day: Counter({90: 1, 60: 380})})  # the same day on the next list
    got = [d for d in m.report()["days"] if d["kind"] == "dropping"]
    assert len(got) == 1 and got[0]["scores"] == {"60": 380, "90": 1} and got[0]["top"] == [["a.com", 90]]


def test_after_an_update_the_counts_start_from_the_saved_list(db):
    db.set_setting("droplists_state", {"ran_on": utcnow().date().isoformat(), "rows": [
        {"domain": "a.com", "score": 88, "drop_day": utcnow().date().isoformat(), "kind": "expiring", "status": "pending_delete"}]})
    assert [d["top"] for d in Minimum(db).report()["days"] if d["kind"] == "dropping"] == [[["a.com", 88]]]


def test_few_sales_lean_on_the_usual_price(db):
    usual = {f"word{i}": {"start": (50, 2600.0, 9000.0, 2000.0), "end": (50, 2600.0, 9000.0, 2000.0)} for i in range(300)}
    s = SalesStats({**usual, "legal": {"start": (131, 3336.0, 39392.0, 4000.0)}, "male": {"end": (7, 75997.0, 520000.0, 180000.0)},
                    "home": {"end": (300, 75997.0, 520000.0, 180000.0)}}, {})
    db._sales_stats = s
    a = Advisor(db, ScoreService(db))
    few, many = a.price("legalmale.com"), a.price("legalhome.com")
    assert few["price"] < many["price"] * 0.6 and few["strength"] == 1 and "7 sales" in few["basis"]
    assert many["strength"] == 3
    from dropcatch.scoring import investor as I
    from dropcatch.scoring.engine import context
    assert I._price(context("legalmale.com", sales=s)) > few["price"] * 1.5  # the score still uses its own figures


def test_minimum_avoid_and_daily_in_the_app(client):  # noqa: F811
    login(client)
    assert client.get("/api/score/minimum").json()["days"] == []
    r = client.get("/api/avoid").json()
    assert r["topics"] == ["adult", "swear"] and {t["key"] for t in r["all"]} == set(TOPICS)
    assert client.put("/api/settings", json={"avoid": {"topics": ["dark"], "words": ["ab"]}}, headers=H).status_code == 400
    assert client.put("/api/settings", json={"avoid": {"topics": ["dark"], "words": ["crypto"]}}, headers=H).status_code == 200
    assert client.get("/api/settings").json()["avoid"] == {"topics": ["dark"], "words": ["crypto"]}
    d = client.get("/api/daily").json()
    assert not d["all"] and {x["key"]: x["on"] for x in d["lists"]} == {"drops": True, "closeouts": False, "feed": False, "geo": False, "words": False, "short": False, "brands": False}
    assert client.put("/api/daily", json={"on": True}, headers=H).json()["all"]
    assert client.get("/api/geo").json()["config"]["enabled"] and client.get("/api/closeouts").json()["config"]["top"] == 500
    assert not client.put("/api/daily", json={"on": False}, headers=H).json()["all"]


async def test_the_first_price_is_ready_before_anyone_asks(client, monkeypatch):  # noqa: F811
    import asyncio
    svc = client.app.state.svc
    svc.scores.import_sales("keyword,start_sale_count,start_price_avg\nsolar,900,3000\n")
    svc.db._sales_stats = None
    real = asyncio.sleep
    monkeypatch.setattr("dropcatch.web.app.asyncio.sleep", lambda s: real(0.01))
    t = asyncio.create_task(svc.warm())
    for _ in range(300):
        await real(0.01)
        if getattr(svc.db, "_sales_stats", None) is not None:
            break
    t.cancel()
    assert svc.db._sales_stats.keywords


def test_json_is_plain(db):
    json.dumps(Minimum(db).report())
