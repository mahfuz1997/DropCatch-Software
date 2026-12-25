"""Known prices before a window, names that drop together, and the check of the live drop times."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from conftest import FakePool, NullNotifier
from dropcatch import follow, jobs
from dropcatch.clock import utcnow
from dropcatch.db import parse_dt
from dropcatch.droptimes import DropTimes
from dropcatch.engine import FIRST, Racer
from dropcatch.jobs import Scheduler, Watcher
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.money import Spending
from dropcatch.plan import Planner
from dropcatch.rdap import RateLimited
from dropcatch.registrars.base import CAUGHT, CheckResult
from dropcatch.scoring.service import ScoreService
from test_ontime import Noted, limits, run, window
from test_web import H, client, login  # noqa: F401 - fixture


class Tells(Noted):
    """An account that answers price questions as `says` tells: (name) -> CheckResult."""
    def __init__(self, key, says, **kw):
        super().__init__(key, status=CAUGHT, **kw)
        self.says = says

    async def _check(self, d):
        self.asked.append(d)
        return self.says(d)


async def test_a_window_keeps_to_your_renewal_limit(db):
    premium = lambda d: CheckResult(False, premium=True, price=20, renewal=900) if d == "bluecar.xyz" else CheckResult(True, 2, renewal=12)  # noqa: E731
    limits(db, max_renewal=50)
    s, sid = window(db, [Tells("dynadot", premium)], None, "dynadot", name="bluecar.xyz")
    row = await run(db, s, sid)
    assert row["status"] == "missed" and "$900.00 a year, over your limit of $50.00" in row["last_response"]
    db.x("DELETE FROM accounts")
    db.x("DELETE FROM watches")
    s, sid = window(db, [Tells("dynadot", premium)], None, "dynadot", name="redcar.xyz")  # an ordinary name there
    assert (await run(db, s, sid))["status"] == "caught"


async def test_a_premium_name_without_a_renewal_price_is_left_alone(db):
    limits(db, max_renewal=50)
    s, sid = window(db, [Tells("dynadot", lambda d: CheckResult(False, premium=True))], None, "dynadot", name="bluecar.xyz")
    row = await run(db, s, sid)
    assert row["status"] == "missed" and "premium name" in row["last_response"]


@pytest.mark.parametrize("name,says,strict,status", [
    ("bluecar.xyz", lambda d: CheckResult(True), False, "caught"),
    ("bluecar.xyz", lambda d: CheckResult(True), True, "missed"),
    ("bluecar.xyz", lambda d: CheckResult(d != "bluecar.xyz", None if d == "bluecar.xyz" else 2), True, "missed"),  # what others cost isn't its price
    ("bluecar.com", lambda d: CheckResult(d != "bluecar.com", None if d == "bluecar.com" else 9), True, "caught"),  # all .com names cost the same
])
async def test_no_known_price_no_purchase_when_you_say_so(db, name, says, strict, status):
    limits(db, need_price=strict)
    reg = Tells("dynadot", says)
    s, sid = window(db, [reg], 20, "dynadot", name=name)
    row = await run(db, s, sid)
    assert row["status"] == status and bool(reg.log) == (status == "caught")
    assert status == "caught" or "without knowing the price" in row["last_response"]


async def test_a_registrar_that_does_not_answer_is_asked_again_until_the_name_is_due(db, monkeypatch):
    limits(db, need_price=True)
    slept = []

    async def sleep(n):
        slept.append(n)
        s._prices.clear()
    reg = Tells("dynadot", lambda d: CheckResult(None) if len(reg.asked) < 3 else CheckResult(True, 9))
    s, sid = window(db, [reg], 20, "dynadot")
    real = jobs.asyncio.sleep
    monkeypatch.setattr(jobs.asyncio, "sleep", lambda n: sleep(n) if n == 5 else real(n))
    assert (await run(db, s, sid))["status"] == "caught" and slept == [5, 5]


async def test_a_free_name_without_a_price_waits_too_unless_you_press_register(db):
    limits(db, need_price=True)
    reg = Tells("dynadot", lambda d: CheckResult(True))
    s, _ = window(db, [reg], 20, "dynadot", name="bluecar.xyz")
    w = Watcher(db, s.pool, NullNotifier(), None, s)
    wid = db.one("SELECT id FROM watches")["id"]
    assert "without knowing the price" in (await w.register_now(wid))["message"] and not reg.log
    assert (await w.register_now(wid, manual=True))["ok"]


# ---------------------------------------------------------------- names that drop together

def test_crowded_moments_are_told_and_can_be_arranged(client):  # noqa: F811
    login(client)
    svc, day = client.app.state.svc, (utcnow() + timedelta(days=1)).date().isoformat()
    db = svc.db
    for k, cfg in (("godaddy", '{"pat": "x"}'), ("namesilo", '{"api_key": "x"}')):
        db.x("INSERT INTO accounts(registrar, config, enabled) VALUES (?,?,1)", (k, cfg))
    for i, (name, place) in enumerate([("bluecar.com", 50_000), ("greencar.com", 50_100), ("redcar.com", 50_200), ("alone.com", 90_000)]):
        db.x("INSERT INTO watches(domain, registrar, mode, status, score, estimated_drop) VALUES (?,'namesilo','auto','pending_delete',?,?)", (name, 96, day))
        db.x("INSERT INTO drop_places(domain, day, place) VALUES (?,?,?)", (name, day, place))
    rep = client.get("/api/plan").json()
    (c,) = rep["crowds"]
    assert c["account"] == "namesilo" and [x["domain"] for x in c["names"]] == ["bluecar.com", "greencar.com", "redcar.com"]
    even = c["names"][0]["every"]
    assert even >= 2 and {x["every"] for x in c["names"]} == {even}
    assert client.put("/api/plan/redcar.com", json={"first": True}, headers=H).status_code == 200
    names = {x["domain"]: x["every"] for x in client.get("/api/plan").json()["crowds"][0]["names"]}
    assert names["redcar.com"] == pytest.approx(even * (2 + FIRST) / 3 / FIRST, abs=.1) and names["bluecar.com"] > even
    assert next(r for r in client.get("/api/plan").json()["rows"] if r["domain"] == "redcar.com")["first"] is True
    client.put("/api/plan/greencar.com", json={"registrar": "godaddy"}, headers=H)
    assert db.one("SELECT registrar r FROM watches WHERE domain='greencar.com'")["r"] == "godaddy"
    assert client.put("/api/plan/greencar.com", json={"registrar": "porkbun"}, headers=H).status_code == 400  # not switched on
    db.x("UPDATE accounts SET config='{}' WHERE registrar='godaddy'")
    assert client.put("/api/plan/redcar.com", json={"registrar": "godaddy"}, headers=H).status_code == 400  # its key is missing
    assert client.put("/api/plan/nobody.com", json={"first": True}, headers=H).status_code == 404


def test_the_first_name_counts_more_at_once(db):
    r = Racer(db, "schedule", 1, ["a.com"], [Noted()], 100, utcnow() + timedelta(seconds=5))
    s = Scheduler(db, FakePool([]), NullNotifier())
    s.racers[1], w = r, r.weight("a.com")
    db.x("INSERT INTO watches(domain, registrar, mode, status) VALUES ('a.com','x','auto','pending_delete')")
    s.arrange("a.com", True, None)
    assert r.weight("a.com") == FIRST * w
    s.arrange("a.com", False, None)
    assert r.weight("a.com") == w


def test_all_the_names_you_race_for_are_in_the_plan(db):
    day = (utcnow() + timedelta(days=1)).date().isoformat()
    db.set_setting("droplists_state", {"rows": [{"domain": f"n{i}.com", "score": 90, "status": "pending_delete", "drop_day": day} for i in range(80)]})
    db.x("INSERT INTO watches(domain, registrar, mode, status, score, estimated_drop) VALUES ('low.com','auto','auto','pending_delete',40,?)", (day,))
    assert "low.com" in [r["domain"] for r in Planner(db, ScoreService(db), NullNotifier()).names()[1]]


# ---------------------------------------------------------------- was the run followed well?

class After:
    """The registry after a run that was `late` seconds behind the plan."""
    def __init__(self, start, late):
        self.start, self.late, self.asked, self.full = start, late, 0, False

    async def lookup(self, d):
        self.asked += 1
        if self.full:
            raise RateLimited("60")
        place = NAMES[d]
        st = DomainState(d, Stage.ACTIVE)
        st.registered = self.start + timedelta(seconds=round(place * 0.0244 + self.late(place)))
        return st


def _word(i):
    out = ""
    for _ in range(4):
        i, k = divmod(i, 26)
        out += chr(97 + k)
    return out + ".com"


NAMES = {_word(i): i + 1 for i in range(60_000)}


def followed(db, day, late, told=17.0):
    start = datetime.fromisoformat(day).replace(hour=12, tzinfo=timezone.utc)
    times = DropTimes(db, None)
    times.keep(("DOMAIN:EXPIRES_DATE\n" + "\n".join(f"{n}:{day}" for n in NAMES)).encode())
    rdap = After(start, late)
    f = times.live = follow.Follower(db, times, rdap)
    db.many("INSERT INTO run_told(day, after, late, sure, pace) VALUES (?,?,?,?,?)", [(day, 600 + 10 * i, told, 2.0, 0.0244) for i in range(40)])
    return f, rdap


async def test_it_checks_itself_after_a_run(db, tmp_path):
    from dropcatch.db import DB
    db = DB(tmp_path / "a.db")
    day = (utcnow() - timedelta(days=1)).date().isoformat()
    f, rdap = followed(db, day, lambda p: 17 + p % 5 - 2)
    assert f.unchecked() == day
    got = await f.check(day)
    assert rdap.asked <= follow.CHECKED and got["names"] >= 100 and got["inside"] == got["names"] and got["median"] <= 2.5
    assert f.unchecked() is None and f.scale == follow.SCALE[0]  # never outside: a little narrower
    assert f.state()["checks"][0]["day"] == day


async def test_the_windows_get_wider_when_names_fall_outside(db, tmp_path):
    from dropcatch.db import DB
    db = DB(tmp_path / "a.db")
    day = (utcnow() - timedelta(days=1)).date().isoformat()
    f, rdap = followed(db, day, lambda p: 17 + (p % 41) - 20)
    before = f.room(2.0, 15)
    got = await f.check(day)
    assert got["inside"] < got["names"] and f.scale > 1 and f.room(2.0, 15) > before
    assert follow.Follower(db, f.times, rdap).scale == f.scale  # still known after a restart
    db.x("DELETE FROM run_checks")
    rdap.full = True
    assert await f.check(day) is None and f.unchecked() == day  # no answers: another time


async def test_what_was_expected_is_kept_until_the_moment_comes(db):
    s, t = Scheduler(db, FakePool([]), NullNotifier()), utcnow()
    db.x("INSERT INTO schedules(domain, start_at, end_at, interval_ms, registrar, status, expected_at) VALUES ('a.com',?,?,500,'x','running',?)",
         (t.isoformat(), (t + timedelta(minutes=9)).isoformat(), (t + timedelta(seconds=60)).isoformat()))
    x = {"from": t, "at": t + timedelta(seconds=40), "to": t + timedelta(seconds=70), "how": ""}
    s.times = type("T", (), {"expect": lambda *a: dict(x)})()
    s.live = type("L", (), {"version": 1})()
    s.racers[1] = type("R", (), {"expect": dict(x)})()
    s.follow()
    kept = lambda: parse_dt(db.one("SELECT expected_at e FROM schedules")["e"])  # noqa: E731
    assert kept() == x["at"]
    x["at"], s._told = t - timedelta(seconds=5), (0.0, 0)  # it has passed: what comes now is hindsight
    s.follow()
    assert kept() == t + timedelta(seconds=40) and s.racers[1].expect["at"] == x["at"]


def test_an_old_page_cannot_switch_the_strict_price_off(client):  # noqa: F811
    login(client)
    v = client.get("/api/settings").json()["spending"]
    client.put("/api/settings", json={"spending": {**v, "need_price": True}}, headers=H)
    v.pop("need_price")
    client.put("/api/settings", json={"spending": v}, headers=H)
    assert client.get("/api/settings").json()["spending"]["need_price"] is True and json.dumps(v)
