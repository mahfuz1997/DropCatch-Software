"""Names left after the drop, names the score misses, the bonus in your minimum, the chance per name, test purchases."""
from datetime import datetime, timedelta, timezone

import pytest
from conftest import FakePool, FakeReg
from test_droplists import StageRdap, service
from test_web import H, client, login  # noqa: F401

from dropcatch import dnscount
from dropcatch.clock import utcnow
from dropcatch.lifecycle import Stage
from dropcatch.minimum import Minimum
from dropcatch.plan import Planner
from dropcatch.rivals import Rivals, Use

DAY = "2026-12-22"
AT = datetime(2026, 12, 22, 14, 5, tzinfo=timezone.utc)


def row(d, score=80, **k):
    return {"domain": d, "score": score, "kind": "expiring", "status": "pending_delete", "drop_day": DAY, "drop_order": 1, **k}


def after(db, stages, rows, **cfg):
    svc, n, reg = service(db, stages)
    svc.save_config({"enabled": True, "registrar": "a", **cfg})
    db.set_setting("droplists_state", {"ok": True, "ran_on": DAY, "rows": rows})
    return svc, n, reg


async def test_what_is_still_free_after_the_run_is_shown_and_told_once(db):
    svc, n, reg = after(db, {"left.com": Stage.AVAILABLE, "weak.com": Stage.AVAILABLE},
                        [row("left.com", 70, tlds=2, all_list=["net", "org"]), row("weak.com", 70), row("gone.com", 90), row("later.com", drop_day="2026-12-23")])
    assert not svc.due_after(AT.replace(hour=13)) and svc.due_after(AT)
    res = await svc.after_drop(AT)
    assert res == {"ok": True, "left": 2, "good": 1, "bought": 0} and reg.calls == 0
    got = {r["domain"]: r for r in svc.state()["rows"]}
    assert got["left.com"]["left"] and got["left.com"]["kind"] == "dropped" and got["left.com"]["dropped_on"] == DAY and "drop_day" not in got["left.com"]
    assert got["gone.com"]["status"] == "taken" and got["later.com"]["status"] == "pending_delete"
    assert svc.state()["after"]["taken"] == 1
    text = svc._after_text([got["left.com"]], Use(db))
    assert n.sent == [("available", "1 good name is still free after today's drop")] and "80 left.com, also taken in 2" in text[1]
    assert not svc.due_after(AT)


async def test_a_left_name_is_bought_only_when_that_is_switched_on(db):
    svc, _, reg = after(db, {"lawyer.com": Stage.AVAILABLE}, [row("lawyer.com", 99)], auto_register=True)
    svc.scores.save_settings(min_score=10)
    assert (await svc.after_drop(AT))["bought"] == 1 and reg.calls == 1
    assert svc.state()["rows"][0]["status"] == "secured" and svc.state()["rows"][0]["left"]


async def test_left_names_stay_for_three_days_while_free(db):
    svc, *_ = service(db, {"a.com": Stage.AVAILABLE, "old.com": Stage.AVAILABLE, "b.com": Stage.AVAILABLE})
    on = lambda n: (utcnow() - timedelta(days=n)).date().isoformat()  # noqa: E731
    was = [{"domain": d, "score": 80, "left": True, "dropped_on": on(n), "status": "available", "kind": "dropped"}
           for d, n in (("a.com", 1), ("old.com", 5), ("taken.com", 1), ("b.com", 0))]
    now = [row("b.com")]
    assert [r["domain"] for r in await svc._still_left({"rows": was}, now)] == ["a.com"]
    assert now[0]["left"] and now[0]["kind"] == "dropped"  # a second run on the same day


async def test_low_scores_used_in_several_extensions_are_found(monkeypatch):
    async def ask(client, name):
        d, _, t = name.partition(".")
        return t in {"many": ("de", "net", "io"), "one": ("de",)}.get(d, ())
    monkeypatch.setattr(dnscount, "_ask", ask)
    got = await dnscount.overlooked(object(), [{"domain": f"{d}.com", "score": 45} for d in ("none", "one", "many")])
    assert [r["domain"] for r in got] == ["many.com"] and got[0]["tld_bonus"] == 12


def test_the_bonus_helps_a_name_reach_the_minimum_unless_switched_off(db):
    svc, *_ = service(db, {})
    score = svc.scores.score("lawyer.com").score
    svc.scores.save_settings(gate=True, min_score=min(100, score + 5))
    w = {"id": 1, "domain": "lawyer.com", "score": score, "min_score": None}
    assert svc.watcher.below_gate(w)
    Use(db).save([{"domain": "lawyer.com", "all_list": ["net", "org"]}])
    assert svc.watcher.below_gate(w) is None
    svc.scores.save_settings(count_bonus=False)
    assert svc.watcher.below_gate(w) and Use(db).total({"score": 80, "all_list": ["net"]}) == 80


def test_the_minimum_guide_counts_the_bonus_too(db):
    m = Minimum(db)
    m.record(utcnow().date().isoformat(), [row("a.com", 85, all_list=["net", "io"]), row("b.com", 85)], 50)
    d = next(d for d in m.report()["days"] if d["kind"] == "dropping")
    assert d["scores"]["96"] == 1 and d["scores"]["85"] == 1 and d["top"][0] == ["a.com", 96]
    db.set_setting("scoring", {**db.setting("scoring"), "count_bonus": False})
    assert next(d for d in m.report()["days"] if d["kind"] == "dropping")["scores"]["85"] == 2


def test_the_chance_rises_with_use_and_learns_from_your_lists(db):
    r = Rivals(db)
    assert r.chance("a.com", 70, 0) < 0.25 < 0.45 < r.chance("a.com", 70, 1) and r.chance("a.org", 70, 1) is None and r.chance("a.com", 70, None) is None
    before = r.chance("a.com", 70, 0)
    for i in range(60):
        db.x("INSERT INTO outcomes(domain, added_at, score, reason, tlds, result, registered_at, expected_at) VALUES (?,?,70,'skipped',0,'taken',?,?)",
             (f"n{i}.com", DAY, f"{DAY}T{'12' if i % 2 else '20'}:10:05+00:00", f"{DAY}T12:10:00+00:00"))
    assert before < Rivals(db).chance("a.com", 70, 0) < 0.5  # half went at the drop, the rest that evening


def test_the_plan_races_quiet_names_and_backs_up_wanted_ones(db):
    svc, *_ = service(db, {})
    svc.scores.save_settings(min_score=80)
    day = (utcnow() + timedelta(days=1)).date().isoformat()
    db.set_setting("droplists_state", {"rows": [row("quiet.com", 81, drop_day=day, tlds=0, all_list=[]),
                                                row("wanted.com", 76, drop_day=day, tlds=2, all_list=["net", "io"])]})
    got = {r["domain"]: r for r in Planner(db, svc.scores, None).report()["rows"]}
    assert got["quiet.com"]["do"] == "race" and got["wanted.com"]["do"] == "both"  # 76 and its bonus reach 80
    assert "taken by others" in got["wanted.com"]["why"]


# ------------------------------------------------------------------ test purchase
@pytest.fixture
def shop(client, monkeypatch):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    reg = FakeReg("porkbun", ("caught",), price=11.0)
    monkeypatch.setattr(svc.pool, "get", FakePool([reg]).get)
    svc.watcher.rdap = StageRdap({"cheap-name.com": Stage.AVAILABLE})
    return client, reg


def test_a_test_purchase_buys_once_at_the_price_you_saw(shop):
    c, reg = shop
    ask = lambda **b: c.post("/api/accounts/porkbun/trial", json=b, headers=H)  # noqa: E731
    assert ask(domain="not a name").status_code == 400
    assert ask(domain="cheap-name.com", price=9).status_code == 409 and ask(domain="cheap-name.com").status_code == 409 and reg.calls == 0
    r = ask(domain="cheap-name.com", price=11)
    assert r.json()["ok"], r.json()
    assert reg.calls == 1
