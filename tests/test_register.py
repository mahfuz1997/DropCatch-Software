"""Registering a name from any list: what is known about a name by now, your click, and what it will cost. All names are made up."""
from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from conftest import FakePool, FakeReg, NullNotifier
from test_web import H, client  # noqa: F401 - client is a fixture
from test_web import login as sign_in

from dropcatch import jobs, known, quotes
from dropcatch.clock import utcnow
from dropcatch.db import now_iso
from dropcatch.engine import Racer
from dropcatch.finder import Finder, clean_rules
from dropcatch.jobs import Scheduler, Watcher
from dropcatch.lanes import Lane
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.money import Spending
from dropcatch.registrars.base import CAUGHT, ERROR, RATE_LIMITED, TAKEN, TIMEOUT, CheckResult, RegisterResult
from dropcatch.shortlist import Rejected, Shortlist
from dropcatch.tidy import Tidy

ago = lambda **k: (utcnow() - timedelta(**k)).isoformat()  # noqa: E731


def login(c):
    sign_in(c)
    c.headers.update(H)


class Registry:
    """What the registry says about each name. A list of answers is used up one by one; the last one stays."""

    def __init__(self, default=Stage.AVAILABLE, slow=0.0, **says):
        self.says, self.default, self.slow, self.asked = {k.replace("_", "."): v for k, v in says.items()}, default, slow, []

    async def lookup_any(self, d):
        self.asked.append(d)
        if self.slow:
            await asyncio.sleep(self.slow)
        st = self.says.get(d, self.default)
        if isinstance(st, list):
            st = st.pop(0) if len(st) > 1 else st[0]
        if isinstance(st, Exception):
            raise st
        return DomainState(d, st, estimated_drop=utcnow() + timedelta(days=3) if st in (Stage.PENDING_DELETE, Stage.REDEMPTION) else None)


def watcher(db, *regs, registry=None):
    pool, n = FakePool(list(regs)), NullNotifier()
    return Watcher(db, pool, n, registry or Registry(), Scheduler(db, pool, n)), n


def watch(db, name="bluelamp.com"):
    return db.one("SELECT * FROM watches WHERE domain=?", (name,))


# ------------------------------------------------------------------ where a name stands now
def test_what_is_known_about_names_by_now(db):
    add = "INSERT INTO watches(domain, registrar, mode, status, last_checked) VALUES (?,'fake','auto',?,?)"
    db.many(add, [("lostlamp.com", "lost", ago(hours=1)), ("freelamp.com", "available", ago(hours=1)), ("oldlamp.com", "taken", ago(days=20)),
                  ("simulated.com", "secured", ago(hours=1)), ("soldlamp.com", "secured", ago(hours=1)), ("minelamp.com", "secured", ago(hours=1)),
                  ("newlamp.com", "queued", None)])
    db.many("INSERT INTO seen(domain, status, at) VALUES (?,?,?)", [("freelamp.com", "taken", ago(minutes=5)), ("lostlamp.com", "available", ago(hours=5)),
                                                                   ("starlamp.com", "redemption", ago(days=1)), ("yearold.com", "taken", ago(days=300))])
    db.many("INSERT INTO portfolio(domain, status) VALUES (?,?)", [("minelamp.com", "owned"), ("soldlamp.com", "sold"), ("bought.com", "owned")])
    db.many("INSERT INTO purchases(domain, at, registrar) VALUES (?,?,'fake')", [("minelamp.com", ago(minutes=59)), ("removed.com", ago(minutes=59)), ("raced.com", ago(days=2)),
                                                                               ("starlamp.com", ago(days=5)), ("longago.com", ago(days=90))])
    db.x("INSERT INTO watches(domain, registrar, mode, status, last_checked) VALUES ('removed.com','fake','auto','secured',?)", (ago(hours=1),))
    got = {d: x[0] for d, x in known.news(db).items()}
    assert got == {"removed.com": "taken", "raced.com": "taken", "lostlamp.com": "taken", "freelamp.com": "taken", "simulated.com": "available", "starlamp.com": "redemption", "minelamp.com": "secured", "bought.com": "secured"}


def test_the_newest_answer_counts_and_a_name_you_own_always(db):
    rows = [{"domain": "a.com", "status": "available", "checked": ago(hours=2)}, {"domain": "b.com", "status": "available"}, {"domain": "c.com", "status": "not checked"},
            {"domain": "d.com", "status": "for sale"}, {"domain": "e.com", "status": "auction"}, {"domain": "f.com", "status": "taken", "checked": ago(hours=1)}]
    before = json.dumps(rows)
    seen = {d: ("taken", ago(hours=1)) for d in ("a.com", "b.com", "c.com", "d.com")} | {"e.com": ("secured", ""), "f.com": ("available", ago(hours=3))}
    state = lambda since: {r["domain"]: r["status"] for r in known.onto(rows, seen, since)}  # noqa: E731
    same = {"d.com": "for sale", "e.com": "secured", "f.com": "taken", "a.com": "taken"}
    assert state(ago(hours=3)) == {**same, "b.com": "taken", "c.com": "taken"}
    assert state(ago(minutes=5)) == {**same, "b.com": "available", "c.com": "taken"}  # the list is newer, but nobody asked about c.com for it
    assert state(None)["b.com"] == "taken" and json.dumps(rows) == before and known.onto(rows, {}, None) is rows


def test_a_name_you_bought_or_lost_is_free_on_no_list(client):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    row = lambda d, **k: {"domain": d, "score": 80, "type": "two words", "words": "blue lamp", "status": "available", **k}  # noqa: E731
    lists = {"drops": "droplists_state", "geo": "geo_state", "words": "words_state", "short": "short_state", "brands": "brands_state"}
    for path, key in lists.items():
        rows = [row(f"bought{path}.com", kind="dropped"), row(f"lost{path}.com", kind="dropped"), row(f"free{path}.com", kind="dropped")]
        svc.db.set_setting(key, {"rows": rows, "finished": ago(hours=1)} if path == "drops" else {"find": {"rows": rows, "finished": ago(hours=1)}})

    def states(path):
        st = client.get(f"/api/{path}?rows=true").json()["state"]
        return [r["status"] for r in (st if path == "drops" else st["find"])["rows"]]
    free = lambda: {r["domain"] for r in client.post("/api/filters/try", json={"rules": {"kinds": ["dropped"]}}).json()["rows"]}  # noqa: E731
    assert all(states(p) == ["available"] * 3 for p in lists)
    texts = {k: svc.rows_of(k) for k in lists.values()}
    svc.db.many("INSERT INTO portfolio(domain, status) VALUES (?,'owned')", [(f"bought{p}.com",) for p in lists if p != "words"])
    svc.db.many("INSERT INTO watches(domain, registrar, mode, status, last_checked) VALUES (?,'fake','auto','lost',?)", [(f"lost{p}.com", now_iso()) for p in lists if p != "words"])
    assert all(states(p) == (["available"] * 3 if p == "words" else ["secured", "taken", "available"]) for p in lists)
    assert svc.rows_of("words_state") is texts["words_state"]  # made again only for the lists the names are on
    assert free() == {"boughtwords.com", "lostwords.com", *(f"free{p}.com" for p in lists)}
    again = svc.rows_of("geo_state")
    svc.db.x("UPDATE watches SET last_checked=?", (now_iso(),))  # looked at once more, with the same result
    assert svc.rows_of("geo_state") is again


def test_a_run_shows_them_too_while_it_is_going_on(client):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    svc.db.x("INSERT INTO portfolio(domain, status) VALUES ('bluelamp.com','owned')")
    rows = [{"domain": "bluelamp.com", "score": 70, "status": "available"}]
    svc.drops.making, svc.drops.running, svc.geo.making["paste"] = {"rows": rows}, True, {"rows": rows}
    assert client.get("/api/drops?rows=true").json()["state"]["rows"][0]["status"] == "secured"
    assert client.get("/api/geo?rows=true").json()["state"]["paste"]["rows"][0]["status"] == "secured" and rows[0]["status"] == "available"


def test_a_taken_name_that_came_free_is_found_by_your_filters(db):
    db.set_setting("geo_state", {"find": {"rows": [{"domain": "limalamps.com", "score": 85, "status": "expired", "kind": "expiring"}], "finished": ago(hours=2)}})
    f, rules = Finder(db, NullNotifier(), Rejected(db)), clean_rules({"kinds": ["dropped"]})
    assert f.matches(rules) == []
    db.x("INSERT INTO watches(domain, registrar, mode, status, last_checked) VALUES ('limalamps.com','fake','notify','available',?)", (now_iso(),))
    assert [r["domain"] for r in f.matches(rules)] == ["limalamps.com"]


# ------------------------------------------------------------------ the shortlist
def starred(db, listed=None, *names):
    class Scores:
        def score(self, d):
            return type("S", (), {"score": 50, "grade": "C", "type": "x"})()
    s = Shortlist(db, Scores(), lambda: listed or {})
    s.add(list(names))
    return s


def test_the_shortlist_says_where_each_name_stands(db):
    listed = {"freelamp.com": {"status": "available", "checked": ago(hours=1)}, "saleword.com": {"status": "for sale", "ends": "2030-01-01T10:00:00Z", "price": 11, "link": "https://example.com/x"},
              "minelamp.com": {"status": "available", "checked": ago(hours=1)}, "drops.com": {"status": "pending_delete", "drops": "2030-01-02", "checked": ago(hours=1)},
              "nobodyasked.com": {"status": "not checked", "tlds": 3}}
    s = starred(db, listed, *listed, "nowhere.com")
    db.x("INSERT INTO portfolio(domain, status) VALUES ('minelamp.com','owned')")
    r = {x["domain"]: x for x in s.rows()}
    assert {d: x["state"] for d, x in r.items()} == {"freelamp.com": "available", "saleword.com": "for sale", "minelamp.com": "secured", "drops.com": "pending_delete",
                                                     "nobodyasked.com": None, "nowhere.com": None}
    assert r["saleword.com"]["ends"] == "2030-01-01T10:00:00Z" and r["saleword.com"]["price"] == 11 and r["drops.com"]["drops"] == "2030-01-02" and r["nobodyasked.com"]["tlds"] == 3
    assert not any("listed" in x for x in r.values())  # that word means "on a list of phishing sites" to the pages


def test_a_starred_name_that_is_for_sale_says_so_until_the_sale_is_over(client):  # noqa: F811
    """GoDaddy's and Dynadot's lists have no state of their own. The registry calls such names taken or expired, which is
    true, but not what you want to know."""
    login(client)
    svc = client.app.state.svc
    row = lambda d, **k: {"domain": d, "score": 80, "grade": "A", "type": "x", "words": [], "price": "$11", "link": f"https://example.com/{d}", **k}  # noqa: E731
    svc.db.set_setting("feed_godaddy_state", {"rows": [row("bidlamp.com", ends="2030-01-01T10:00:00Z"), row("soldlamp.com", ends="2020-01-01T10:00:00Z")], "finished": ago(hours=2)})
    svc.db.set_setting("closeouts_state", {"godaddy": {"rows": [row("lastlamp.com", ends="2030-01-01T10:00:00Z")], "finished": ago(hours=2)}})
    names = ["bidlamp.com", "soldlamp.com", "lastlamp.com"]
    svc.shortlist.add(names)
    svc.rdap.lookup_any = (r := Registry(bidlamp_com=Stage.GRACE, soldlamp_com=Stage.ACTIVE)).lookup_any
    assert client.post("/api/shortlist/check", json={}).json()["answered"] == 1 and r.asked == ["soldlamp.com"]
    got = {x["domain"]: x for x in client.get("/api/shortlist").json()["rows"]}
    assert {d: (x["state"], x.get("link")) for d, x in got.items()} == {"bidlamp.com": ("auction", "https://example.com/bidlamp.com"), "soldlamp.com": ("taken", None),
                                                                        "lastlamp.com": ("for sale", "https://example.com/lastlamp.com")}
    assert client.post("/api/shortlist/check", json={"domains": names}).json()["answered"] == 3
    assert [client.get(f"/api/score/domain/{d}").json()["state"] for d in names] == ["auction", "taken", "for sale"]


def test_a_red_shield_only_for_names_on_a_blocklist(client):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    svc.db.set_setting("droplists_state", {"rows": [{"domain": "bluelamp.com", "score": 70, "status": "available", "kind": "dropped"}], "finished": now_iso()})
    svc.shortlist.add(["bluelamp.com"])
    row = client.get("/api/shortlist").json()["rows"][0]
    assert row["state"] == "available" and not row.get("listed")


async def test_only_names_whose_state_may_have_changed_are_asked_about(db):
    listed = {"fresh.com": {"status": "available", "checked": ago(minutes=5)}, "stale.com": {"status": "available", "checked": ago(hours=1)},
              "later.com": {"status": "pending_delete", "drops": "2030-01-02", "checked": ago(hours=1)}, "today.com": {"status": "pending_delete", "drops": utcnow().date().isoformat(), "checked": ago(hours=1)},
              "forsale.com": {"status": "for sale", "ends": "2030-01-01T10:00:00Z"}, "ended.com": {"status": "for sale", "ends": "2020-01-01 10:00"},
              "taken.com": {"status": "taken", "checked": ago(hours=3)}, "longago.com": {"status": "taken", "checked": ago(days=2)}, "watched.com": {}, "mine.com": {}, "unknown.com": {}}
    s = starred(db, listed, *listed)
    db.x("INSERT INTO watches(domain, registrar, mode, status) VALUES ('watched.com','fake','auto','queued')")
    db.x("INSERT INTO portfolio(domain, status) VALUES ('mine.com','owned')")
    r = Registry(unknown_com=RuntimeError("no answer"), today_com=Stage.PENDING_DELETE, ended_com=Stage.ACTIVE)
    assert len(await s.look(r)) == 4 and set(r.asked) == {"stale.com", "today.com", "ended.com", "longago.com", "unknown.com"}
    got = {x["domain"]: x for x in s.rows()}
    assert [got[d]["state"] for d in ("stale.com", "today.com", "ended.com", "longago.com", "unknown.com")] == ["available", "pending_delete", "taken", "available", None]
    assert got["today.com"]["drops"] > now_iso()
    r.asked.clear()
    assert len(await s.look(r)) == 0 and r.asked == ["unknown.com"]  # the others were asked about a moment ago
    r.asked.clear()
    assert len(await s.look(r, ["later.com", "later.com"])) == 1 and r.asked == ["later.com"] and {x["domain"]: x["state"] for x in s.rows()}["later.com"] == "available"


async def test_the_state_stays_when_the_name_is_on_no_list_any_more(db):
    listed = {"bluelamp.com": {"status": "available", "checked": ago(hours=1)}}
    s = starred(db, listed, "bluelamp.com")
    await s.look(Registry())
    listed.clear()  # the next day's list
    assert s.rows()[0]["state"] == "available"
    s.look_twice = await asyncio.gather(s.look(Registry(slow=.05), ["bluelamp.com"]), s.look(Registry()))
    assert s.look_twice == [{"bluelamp.com": "available"}, {}]  # one look at a time, unless you ask


def test_what_the_registry_says_once_counts_on_every_page(client, monkeypatch):  # noqa: F811
    """Asked in the Availability checker, in the price window or by Recheck: from then on no page calls a taken name free."""
    login(client)
    svc = client.app.state.svc
    row = {"score": 90, "status": "available", "kind": "dropped", "words": [], "type": "x", "grade": "A"}
    names = ["bluelamp.com", "greenlamp.com", "redlamp.com", "slowlamp.com"]
    svc.db.set_setting("droplists_state", {"rows": [{**row, "domain": d} for d in names], "finished": ago(hours=3)})
    svc.shortlist.add(names)
    reg = FakeReg()
    monkeypatch.setattr(svc.pool, "get", lambda key: {"fake": reg}[key])
    monkeypatch.setattr(svc.rdap, "lookup_any", Registry(bluelamp_com=Stage.ACTIVE, greenlamp_com=Stage.ACTIVE, redlamp_com=Stage.REDEMPTION, slowlamp_com=RuntimeError("down")).lookup_any)
    assert client.get("/api/check?domain=bluelamp.com").json()["stage"] == "active"
    assert client.get("/api/quote/greenlamp.com?registrar=fake&many=true").json()["state"] == "taken"
    assert client.post("/api/shortlist/check", json={"domains": ["redlamp.com", "slowlamp.com"]}).json()["answered"] == 1
    want = {"bluelamp.com": "taken", "greenlamp.com": "taken", "redlamp.com": "redemption", "slowlamp.com": "available"}
    assert {r["domain"]: r["status"] for r in client.get("/api/drops?rows=true").json()["state"]["rows"]} == want
    assert {r["domain"]: r["state"] for r in client.get("/api/shortlist").json()["rows"]} == want
    assert {r["domain"]: r["state"] for r in client.post("/api/compare", json={"domains": names}).json()} == want
    assert {d: client.get(f"/api/score/domain/{d}").json()["state"] for d in names} == want
    assert client.get("/api/score/domain/never-seen.com").json()["state"] is None
    monkeypatch.setattr(svc.scores.rdap, "lookup", Registry(slowlamp_com=Stage.PENDING_DELETE).lookup_any)
    assert client.post("/api/score/deep", json={"domains": "slowlamp.com", "cross_tlds": False}).json()[0]["state"] == "pending_delete"  # a deep check asks it too
    assert client.get("/api/shortlist").json()["rows"][-1]["state"] == "pending_delete" == client.get("/api/score/domain/slowlamp.com").json()["state"]


def test_only_a_real_answer_is_remembered_and_not_for_ever(db):
    known.remember(db, ("bluelamp.com", "available", "2030-01-02"), ("redlamp.com", "redemption", "2030-01-02"), ("nolamp.com", "unknown", None), ("nolamp.net", None, None))
    seen = lambda: [tuple(r.values()) for r in db.q("SELECT domain, status, drop_at FROM seen ORDER BY domain")]  # noqa: E731
    assert seen() == [("bluelamp.com", "available", None), ("redlamp.com", "redemption", "2030-01-02")]
    db.x("UPDATE seen SET at=? WHERE domain='redlamp.com'", (ago(days=known.DAYS + 1),))
    Tidy(db, SimpleNamespace(busy=lambda *_: False), SimpleNamespace(memory=True)).tidy()
    assert seen() == [("bluelamp.com", "available", None)]


# ------------------------------------------------------------------ your click
async def test_your_click_buys_once_and_says_so(db):
    reg = FakeReg(outcomes=(CAUGHT,))
    w, note = watcher(db, reg)
    assert await w.buy(" BlueLamp.com ", "fake") == {"ok": True, "status": "secured", "message": "ok", "label": "Fake", "account": False, "ask": False, "tries": False, "open": False, "no_coupon": ""}
    assert ("caught", "Secured bluelamp.com") in note.sent and db.one("SELECT source FROM portfolio WHERE status='owned'")["source"] == "watch"
    again = await w.buy("bluelamp.com", "fake")
    assert not again["ok"] and again["status"] == "secured" and again["message"] == "You already have this name" and reg.calls == 1
    assert (await w.press(watch(db)["id"]))["message"] == "You already have this name" and reg.calls == 1
    assert (await w.buy("no name", "fake"))["message"] == "not a domain name"
    with pytest.raises(KeyError):
        await w.buy("greenlamp.com", "gone")
    assert db.one("SELECT COUNT(*) n FROM watches")["n"] == 1


async def test_two_clicks_at_once_are_one_order(db):
    reg = FakeReg(outcomes=(CAUGHT,), delay=.05)
    w, _ = watcher(db, reg)
    got = await asyncio.gather(w.buy("bluelamp.com", "fake", free=True), w.buy("bluelamp.com", "fake", free=True), w.buy("bluelamp.com", "fake"))
    assert reg.calls == 1 and all(x["ok"] for x in got) and Spending.of(db).totals()["day_names"] == 1


async def test_a_click_while_dropcatch_looks_at_the_name_is_not_lost(db):
    reg, registry = FakeReg(outcomes=(CAUGHT,)), Registry(slow=.1)
    w, _ = watcher(db, reg, registry=registry)
    w.add(["bluelamp.com"], 15, "fake", mode="notify")
    look = asyncio.create_task(w.check(watch(db)["id"]))
    await asyncio.sleep(.02)
    assert (await w.buy("bluelamp.com", "fake"))["ok"] and look.done() and reg.calls == 1 and watch(db)["status"] == "secured"
    w.add(["greenlamp.com"], 15, "fake", mode="notify")
    w._busy.add(wid := watch(db, "greenlamp.com")["id"])
    w._my_turn = lambda wid: Watcher._my_turn(w, wid, .05)
    assert "Try again in a moment" in (await w.buy("greenlamp.com", "fake"))["message"] and "Try again in a moment" in (await w.press(wid))["message"] and reg.calls == 1


async def test_a_name_the_account_calls_free_is_ordered_without_asking_the_registry(db):
    registry, reg = Registry(Stage.ACTIVE), FakeReg(outcomes=(CAUGHT,))
    w, _ = watcher(db, reg, registry=registry)
    assert (await w.buy("bluelamp.com", "fake", free=True))["ok"] and not registry.asked
    db.x("DELETE FROM portfolio")
    got = await w.buy("greenlamp.com", "fake")  # nobody said so: the registry is asked, and it is taken
    assert got["status"] == "taken" and registry.asked == ["greenlamp.com"] and reg.calls == 1


async def test_the_order_goes_to_the_account_whose_price_you_saw(db):
    """With "Best for the name" another account may be the best one by the time you press Register."""
    for i, key in enumerate(("namesilo", "dynadot")):
        db.x("INSERT INTO accounts(registrar, config, enabled, position) VALUES (?, '{}', 1, ?)", (key, i))
    first, second = FakeReg("namesilo", (CAUGHT,)), FakeReg("dynadot", (CAUGHT, TAKEN))
    w, _ = watcher(db, first, second)
    assert (await w.buy("bluelamp.com", "auto", free=True, account="dynadot"))["ok"] and (first.calls, second.calls) == (0, 1)
    assert watch(db)["registrar"] == "auto"  # what you had chosen stays
    assert not (await w.buy("greenlamp.com", "auto", account="dynadot"))["ok"] and (first.calls, second.calls) == (0, 2)
    assert (await w.buy("redlamp.com", "auto", free=True))["ok"] and (first.calls, second.calls) == (1, 2)


async def test_too_late_is_final_for_a_click_and_nobody_is_mailed(db):
    w, note = watcher(db, FakeReg(outcomes=(TAKEN,)), registry=Registry(Stage.ACTIVE))
    for name, free in (("bluelamp.com", True), ("greenlamp.com", False)):  # the registrar says so, or the registry
        got = await w.buy(name, "fake", free=free)
        assert (got["ok"], got["status"], got["message"]) == (False, "taken", "someone else has it") and watch(db, name)["status"] == "lost"
    assert not note.sent and known.news(db)["bluelamp.com"][0] == "taken" and w.look() == 0


async def test_when_the_registry_does_not_answer_the_registrar_decides(db):
    reg = FakeReg(outcomes=(CAUGHT, TAKEN))
    w, _ = watcher(db, reg, registry=Registry(RuntimeError("down")))
    assert (await w.buy("bluelamp.com", "fake"))["ok"]
    got = await w.buy("greenlamp.com", "fake")
    assert not got["ok"] and got["status"] == "unknown" and not got["tries"] and reg.calls == 2 and "greenlamp.com" not in known.news(db)
    w.add(["redlamp.com"], 15, "fake", min_score=0)
    await w.check(watch(db, "redlamp.com")["id"])
    assert watch(db, "redlamp.com")["status"] == "error" and reg.calls == 2  # by itself DropCatch never buys on a failed lookup


@pytest.mark.parametrize("refusal", [TAKEN, RATE_LIMITED, ERROR])
async def test_a_name_nobody_called_free_is_not_shown_as_free_after_a_refusal(db, refusal):
    w, _ = watcher(db, FakeReg(outcomes=(refusal,)), registry=Registry(RuntimeError("down")))
    got = await w.buy("bluelamp.com", "fake")
    x = watch(db)
    assert (got["status"], got["tries"], x["status"], x["mode"]) == ("unknown", False, "error", "notify") and not x["available_since"]
    assert x["note"] == f"the registry doesn't answer; Fake: {refusal}"
    assert "bluelamp.com" not in known.news(db) and x["next_check"] > (utcnow() + timedelta(minutes=50)).isoformat()
    w.add(["greenlamp.com"], 15, "fake", mode="auto", min_score=90)
    db.x("UPDATE watches SET status='pending_delete' WHERE domain='greenlamp.com'")
    await w.buy("greenlamp.com", "fake")
    x = watch(db, "greenlamp.com")
    assert (x["status"], x["min_score"], x["mode"]) == ("pending_delete", 90, "auto")  # what was known, and what you had chosen


async def test_the_last_word_about_a_refused_name_is_the_registrys(db):
    free = lambda *answers: Registry(bluelamp_com=list(answers))  # noqa: E731
    down = RuntimeError("down")
    w, _ = watcher(db, FakeReg(outcomes=(TAKEN,)), registry=free(down))
    assert (await w.buy("bluelamp.com", "fake", free=True))["status"] == "unknown" and watch(db)["status"] == "error"  # the account had called it free
    w.rdap = free(down, Stage.AVAILABLE)
    got = await w.buy("bluelamp.com", "fake")
    assert got["status"] == "available" and got["tries"] and watch(db)["next_check"] < (utcnow() + timedelta(seconds=20)).isoformat()
    w.rdap = free(down)  # it was free a moment ago: a busy account changes nothing about that
    w.pool.regs["fake"].outcomes = (RATE_LIMITED,)
    got = await w.buy("bluelamp.com", "fake")
    assert got["status"] == "available" and got["tries"]
    w.pool.regs["fake"].outcomes = (TAKEN,)
    w.rdap = free(Stage.PENDING_DELETE)
    got = await w.buy("bluelamp.com", "fake", free=True)
    assert got["status"] == "pending_delete" and got["message"] == "it isn't free yet (pending delete)" and not got["tries"]
    w.rdap = free(down, Stage.ACTIVE)
    assert (await w.buy("bluelamp.com", "fake"))["status"] == "taken"


async def test_the_simulator_does_not_buy_what_nobody_calls_free(db):
    sim = FakeReg("dryrun", (CAUGHT,))
    w, _ = watcher(db, sim, registry=Registry(RuntimeError("down")))
    got = await w.buy("bluelamp.com", "dryrun")
    assert not got["ok"] and got["status"] == "unknown" and "nobody knows whether it is free" in got["message"] and sim.calls == 0 and "bluelamp.com" not in known.news(db)


class Silent(FakeReg):
    """Its orders get no answer. `mine`: what it says about your account afterwards, one answer after the other."""

    def __init__(self, key="fake", mine=(True,), outcomes=(TIMEOUT,)):
        super().__init__(key, outcomes)
        self.mine, self.asked = list(mine), 0

    async def _owned(self, domain):
        self.asked += 1
        x = self.mine.pop(0) if len(self.mine) > 1 else self.mine[0]
        if isinstance(x, Exception):
            raise x
        return x


def yours(db, name="bluelamp.com"):
    return watch(db, name)["status"], [x["registrar"] for x in db.q("SELECT registrar FROM purchases WHERE domain=?", (name,))], bool(Spending.of(db)._held)


async def test_an_order_without_an_answer_may_have_gone_through(db):
    reg = Silent()
    w, note = watcher(db, reg, registry=Registry(bluelamp_com=[Stage.AVAILABLE, Stage.ACTIVE]))
    got = await w.buy("bluelamp.com", "fake")
    assert not got["ok"] and got["tries"] and got["open"] and reg.calls == 1 and reg.asked == 0
    assert got["message"] == "Fake: timeout. It may have gone through: DropCatch asks again in a minute"
    await w.check(watch(db)["id"])
    assert yours(db) == ("secured", ["fake"], False) and reg.calls == 1 and note.sent == [("caught", "Caught bluelamp.com")]
    assert known.news(db)["bluelamp.com"] == ("secured", "") and "after all" in watch(db)["note"]


async def test_an_order_without_an_answer_that_did_not_go_through(db):
    reg = Silent(mine=(False,))
    w, note = watcher(db, reg, registry=Registry(bluelamp_com=[Stage.AVAILABLE, Stage.ACTIVE]))
    w.add(["bluelamp.com"], 15, "fake", min_score=0)
    for _ in range(3):
        await w.check(watch(db)["id"])
    assert yours(db) == ("lost", [], False) and reg.asked == 1 and note.sent == [("lost", "Lost bluelamp.com")]


async def test_an_account_that_cannot_say_yet_is_asked_again(db):
    reg = Silent(mine=(RuntimeError("down"), None, True))
    w, note = watcher(db, reg, registry=Registry(bluelamp_com=[Stage.AVAILABLE, Stage.ACTIVE]))
    w.add(["bluelamp.com"], 15, "fake", min_score=0)
    for _ in range(3):  # ordered, then asked twice for nothing
        await w.check(watch(db)["id"])
    assert yours(db) == ("taken", [], False) and note.sent == [("caught", "bluelamp.com may be yours")]
    assert watch(db)["note"] == "registered now, maybe by you: Fake doesn't say what became of the order. Look in your account there"
    await w.check(watch(db)["id"])
    assert yours(db)[:2] == ("secured", ["fake"]) and reg.calls == 1 and note.sent[1:] == [("caught", "Caught bluelamp.com")]

    late = Silent("late", mine=(None, False))  # or it says no in the end: then the name is lost, and you hear that too
    w, note = watcher(db, late, registry=Registry(greenlamp_com=[Stage.AVAILABLE, Stage.ACTIVE]))
    w.add(["greenlamp.com"], 15, "late", min_score=0)
    for _ in range(3):
        await w.check(watch(db, "greenlamp.com")["id"])
    assert yours(db, "greenlamp.com") == ("lost", [], False) and note.sent == [("caught", "greenlamp.com may be yours"), ("lost", "Lost greenlamp.com")]


async def test_another_account_does_not_hide_the_order_without_an_answer(db):
    first, second = Silent("first"), FakeReg("second", (TAKEN,))
    w, note = watcher(db, first, second, registry=Registry(bluelamp_com=[Stage.AVAILABLE, Stage.ACTIVE]))
    await w.buy("bluelamp.com", "first")
    db.log_attempt("watch", 1, "bluelamp.com", "first", RATE_LIMITED)  # a later refusal says nothing about the order before it
    got = await w.buy("bluelamp.com", "second", free=True)
    assert got["ok"] and got["status"] == "secured" and got["label"] == "Fake" and not got["open"] and yours(db) == ("secured", ["first"], False)
    third = Silent("third", mine=(None,))
    w, _ = watcher(db, third, second, registry=Registry(redlamp_com=[Stage.AVAILABLE, Stage.ACTIVE]))
    await w.buy("redlamp.com", "third")
    got = await w.buy("redlamp.com", "second")
    assert not got["ok"] and got["status"] == "taken" and got["message"].startswith("registered now, maybe by you") and got["open"] and not got["tries"]


async def test_an_order_nobody_said_anything_about_is_looked_at_soon(db):
    reg = Silent()
    w, note = watcher(db, reg, registry=Registry(RuntimeError("down"), bluelamp_com=[RuntimeError("down"), Stage.ACTIVE]))
    got = await w.buy("bluelamp.com", "fake")
    assert not got["ok"] and got["open"] and got["message"] == "Fake: timeout. It may have gone through: DropCatch asks again in a minute"
    assert watch(db)["next_check"] < (utcnow() + timedelta(seconds=70)).isoformat() and "bluelamp.com" not in known.news(db)
    await w.check(watch(db)["id"])
    assert yours(db) == ("secured", ["fake"], False) and note.sent == [("caught", "Caught bluelamp.com")]
    db.set_setting("watch_enabled", False)
    assert (await w.buy("redlamp.com", "fake"))["message"].endswith("It may have gone through: look in your account there")


async def test_a_name_that_may_be_yours_does_not_end_as_lost(db):
    raced, second, test = Silent("raced", mine=(None,)), FakeReg("second", (TAKEN,)), Silent("test")
    test.config["ote"] = True
    w, note = watcher(db, raced, second, test, registry=Registry(Stage.ACTIVE))
    for name, reg in (("bluelamp.com", raced), ("greenlamp.com", test)):  # by hand, so neither is on Auto-register
        db.log_attempt("race", 1, name, reg.key, TIMEOUT)
    got = await w.buy("bluelamp.com", "second", free=True)
    assert got["status"] == "taken" and "maybe by you: Fake doesn't say" in got["message"] and watch(db)["status"] == "taken"
    raced.mine = [True]
    await w.check(watch(db)["id"])
    assert yours(db)[:2] == ("secured", ["raced"])
    got = await w.buy("greenlamp.com", "second", free=True)  # a test system's word is none
    assert got["message"] == "someone else has it" and not got["open"] and yours(db, "greenlamp.com")[:2] == ("lost", []) and test.asked == 0


async def test_an_order_that_is_not_finished_is_followed_not_repeated(db):
    class Slow(Silent):
        looks = 0

        async def _register(self, domain, years, coupon=""):
            self.calls += 1

            async def poll():
                self.looks += 1
                return RegisterResult(CAUGHT, "registered") if self.done else None
            return await self.follow(domain, poll)
        done = False
    reg = Slow(mine=(False,))  # it isn't in the account before it is finished
    w, note = watcher(db, reg, registry=Registry(greenlamp_com=Stage.AVAILABLE, bluelamp_com=[Stage.AVAILABLE, Stage.ACTIVE]))
    got = await w.buy("greenlamp.com", "fake")
    assert not got["ok"] and got["open"] and got["tries"] and "gone through" not in got["message"]  # it was accepted: that is known
    w.add(["bluelamp.com"], 15, "fake", min_score=0)
    await w.check(watch(db)["id"])
    await w.check(watch(db)["id"])
    assert watch(db)["status"] == "taken" and note.sent == [("caught", "bluelamp.com may be yours")]
    reg.done = True
    await w.check(watch(db)["id"])
    assert watch(db)["status"] == "secured" and reg.calls == 2 and [x["domain"] for x in db.q("SELECT domain FROM portfolio")] == ["bluelamp.com"]


async def test_the_last_request_of_a_race_may_have_bought_the_name(db):
    async def race(reg, *names):
        r = Racer(db, "race", 1, list(names), [reg], 30, utcnow() + timedelta(seconds=0.1))
        return await r.run()
    assert await race(Silent(), "bluelamp.com") == {"bluelamp.com": "fake"}
    assert [x["domain"] for x in db.q("SELECT domain FROM purchases")] == ["bluelamp.com"] and not Spending.of(db)._held
    down = Silent(mine=(RuntimeError("down"),))
    assert await race(down, "greenlamp.com", "redlamp.com") == {} and down.asked == 1  # no answer for one: it isn't asked for the others
    no = Silent(mine=(False,))
    assert await race(no, "greenlamp.com", "redlamp.com") == {} and no.asked == 2 and not no._unsure


async def test_a_name_that_is_not_free_yet_is_not_ordered(db):
    reg = FakeReg(outcomes=(CAUGHT,))
    w, _ = watcher(db, reg, registry=Registry(Stage.PENDING_DELETE))
    got = await w.buy("bluelamp.com", "fake")
    assert got["status"] == "pending_delete" and got["message"] == "it isn't free yet (pending delete)" and reg.calls == 0
    assert watch(db)["mode"] == "notify" and not db.q("SELECT 1 FROM schedules")  # you will be told, nothing is bought without you


async def test_what_you_had_chosen_for_a_name_comes_back(db):
    w, _ = watcher(db, FakeReg(outcomes=(RATE_LIMITED,)), FakeReg("other", (RATE_LIMITED,)), registry=Registry(greenlamp_com=Stage.ACTIVE))
    chosen = dict(every_min=5, registrar="other", mode="notify", auto_window=True, max_price=12.0, coupon="SAVE", min_score=70.0)
    for name in ("bluelamp.com", "greenlamp.com", "redlamp.com"):
        w.add([name], **chosen)
    mine = lambda name: {k: watch(db, name)[k] for k in chosen}  # noqa: E731
    assert (await w.buy("greenlamp.com", "fake"))["status"] == "taken" and mine("greenlamp.com") == chosen and watch(db, "greenlamp.com")["status"] == "taken"
    got = await w.buy("bluelamp.com", "other", price=15, free=True)  # free, only not this second: it is tried again up to the price you saw
    assert got["status"] == "available" and mine("bluelamp.com") == {**chosen, "mode": "auto", "min_score": 0, "max_price": 15}
    await w.buy("redlamp.com", "fake", price=9)
    assert mine("redlamp.com") == {**chosen, "mode": "auto", "min_score": 0, "registrar": "fake", "coupon": ""}  # a coupon belongs to its account


async def test_the_simulator_buys_nothing_so_the_name_stays_free(db):
    sim, real = FakeReg("dryrun", (CAUGHT,)), FakeReg(outcomes=(CAUGHT,))
    registry = Registry()
    w, _ = watcher(db, sim, real, registry=registry)
    got = await w.buy("bluelamp.com", "dryrun", free=True)
    assert got["ok"] and got["status"] == "available" and registry.asked and known.news(db)["bluelamp.com"][0] == "available"
    got = await w.buy("bluelamp.com", "fake")  # now with real money
    assert got["ok"] and got["status"] == "secured" and (sim.calls, real.calls) == (1, 1)


async def test_a_trademark_is_told_first(db):
    reg, asked = FakeReg(outcomes=(CAUGHT,)), []
    w, note = watcher(db, reg)

    class Marks:
        async def why_not(self, d):
            asked.append(d)
            return "ZORVEXA is a registered EU trademark of Someone: not auto-registered"
    w.trademarks = Marks()
    w.add(["zorvexa.com"], 5, "fake", mode="auto", min_score=90)
    got = await w.buy("zorvexa.com", "fake", free=True)
    assert not got["ok"] and got["ask"] and got["message"] == "ZORVEXA is a registered EU trademark of Someone. Press Register again to buy it all the same" and reg.calls == 0
    assert watch(db, "zorvexa.com")["min_score"] == 90 and not note.sent
    w.rdap = Registry(RuntimeError("down"))
    got = await w.buy("zorvexa.com", "fake")
    assert got["ask"] and got["status"] == "available"  # it was free a moment ago
    assert (await w.buy("zorvexy.com", "fake"))["status"] == "unknown"
    assert (await w.buy("zorvexa.com", "fake", free=True, sure=True))["ok"] and asked == ["zorvexa.com", "zorvexa.com", "zorvexy.com"]


async def test_the_stop_button_holds_your_click_back_too_and_leaves_nothing_behind(db):
    reg = FakeReg(outcomes=(CAUGHT,))
    w, note = watcher(db, reg)
    db.set_setting("spending", {**db.setting("spending"), "stopped": True})
    assert "all buying is stopped" in (await w.buy("bluelamp.com", "fake"))["message"] and not watch(db) and reg.calls == 0
    w.add(["greenlamp.com"], 15, "fake", mode="notify")
    assert "stopped" in (await w.press(watch(db, "greenlamp.com")["id"]))["message"] and not note.sent  # you are looking at it already


@pytest.mark.parametrize("message, account", [("Insufficient funds", True), ("premium name, not bought", False)])
async def test_a_refusal_says_whether_it_is_the_account(db, message, account):
    class Refuses(FakeReg):
        async def _register(self, *a, **k):
            return RegisterResult(ERROR, message)
    w, _ = watcher(db, Refuses())
    got = await w.buy("bluelamp.com", "fake")
    assert got["account"] is account and got["message"] == f"{w.pool.get('fake').label}: {message}" and got["status"] == "available"


async def test_you_are_told_whether_dropcatch_goes_on_trying(db):
    w, _ = watcher(db, FakeReg(outcomes=(RATE_LIMITED, TAKEN, RATE_LIMITED, CAUGHT)), registry=Registry(greenlamp_com=Stage.ACTIVE))
    assert (await w.buy("bluelamp.com", "fake"))["tries"] and not (await w.buy("greenlamp.com", "fake"))["tries"]  # free / someone else has it
    assert (await w.buy("bluelamp.com", "fake"))["tries"]  # the registrar says taken, the registry says free
    db.set_setting("watch_enabled", False)
    assert (await w.buy("bluelamp.com", "fake"))["tries"] is False  # Auto-register is switched off
    got = await w.buy("bluelamp.com", "fake")
    assert got["ok"] and not got["tries"]


async def test_a_finished_name_starts_again_when_you_add_it_once_more(db):
    w, _ = watcher(db, FakeReg(outcomes=(CAUGHT,)))
    names = [f"lamp{s}.com" for s in ("lost", "simulated", "mine", "waiting")]
    w.add(names, 15, "fake")
    for d, st in zip(names, ("lost", "secured", "secured", "pending_delete")):
        db.x("UPDATE watches SET status=?, notified=1, available_since='x', next_check='2030-01-01' WHERE domain=?", (st, d))
    db.x("INSERT INTO portfolio(domain, status) VALUES ('lampmine.com','owned')")
    w.add(names, 15, "fake")
    assert [watch(db, d)["status"] for d in names] == ["queued", "queued", "secured", "pending_delete"]
    assert [watch(db, d)["notified"] for d in names] == [0, 0, 1, 1] and watch(db, "lamplost.com")["next_check"] < "2030"


async def test_a_free_name_you_only_want_to_know_about_is_not_asked_about_all_day(db):
    w, note = watcher(db, FakeReg())
    w.add(["bluelamp.com"], 15, "fake", mode="notify")
    await w.check(watch(db)["id"])
    assert watch(db)["next_check"] > (utcnow() + timedelta(seconds=jobs.RETRY_TOLD_SECONDS - 60)).isoformat() and len(note.sent) == 1


# ------------------------------------------------------------------ what it costs
class Shop(FakeReg):
    """Notes each question, and how many were asked at the same time."""
    min_gap, max_in_flight = 0.03, 1

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.asked, self.now, self.most = [], 0, 0

    async def _check(self, domain):
        self.asked.append(domain)
        self.now += 1
        self.most = max(self.most, self.now)
        await asyncio.sleep(.01)
        self.now -= 1
        return CheckResult(True, 2500 if domain.startswith("gold") else self.price, premium=domain.startswith("gold"), renewal=12.0)


async def test_prices_of_many_names_spare_the_account(db):
    reg, registry = Shop(), Registry(takenlamp_com=Stage.ACTIVE, nolamp_com=RuntimeError("down"))
    ask = Scheduler(db, FakePool([reg]), NullNotifier()).quote
    many = lambda *names: asyncio.gather(*(quotes.one_of_many(db, reg, d, registry, ask) for d in names))  # noqa: E731
    got = await many("bluelamp.com", "takenlamp.com", "greenlamp.com", "nolamp.com")
    assert len(reg.asked) == 1 and [x["available"] for x in got] == [True, False, True, None]  # one question for every .com
    assert all(x["price"] == 10 and x["renewal"] == 12 and not x["price_guess"] for x in got)
    reg.asked.clear()
    got = await many("bluelamp.ai", "goldlamp.ai", "greenlamp.ai")  # one after the other: each may have a price of its own
    assert len(reg.asked) == 3 and reg.most == 1 and [x["price"] for x in got] == [10, 2500, 10] and got[1]["premium"] and got[1]["warning"]
    reg.asked.clear()
    reg.racing = 2  # its questions belong to the race now
    got = await many("redlamp.ai", "redlamp.com", "redlamp.app")
    assert not reg.asked and [(x["price"], x["price_guess"]) for x in got] == [(10, True), (10, True), (None, False)] and all(x["available"] for x in got)


async def test_an_order_goes_before_every_question(db):
    reg, order = Shop(), []
    lane = Lane.of(reg)
    ask = [asyncio.create_task(quotes.one_of_many(db, reg, f"lamp{i}.ai", Registry(), None)) for i in range(6)]
    await asyncio.sleep(.045)
    waiting = len(reg.asked)
    assert await lane.turn("bluelamp.ai", 1000)
    order.append(len(reg.asked))
    lane.release("bluelamp.ai")
    await asyncio.gather(*ask)
    assert waiting < 6 and order[0] <= waiting + 1 and len(reg.asked) == 6


async def test_an_account_that_allows_few_questions_gets_few(db):
    reg = Shop()
    reg.check_gap = 10
    got = [await quotes.one_of_many(db, reg, d, Registry(), None) for d in ("bluelamp.ai", "greenlamp.ai")]
    assert reg.asked == ["bluelamp.ai"] and [(x["price"], x["price_guess"], x["available"]) for x in got] == [(10, False, True), (10, True, True)]


def test_a_premium_name_is_never_said_to_cost_what_others_do(db):
    reg = FakeReg()
    db.x("INSERT INTO purchases(domain, tld, at, registrar, cost, estimated) VALUES ('x.ai','ai','','fake',60,0)")
    say = lambda **k: quotes.price(db, reg, "goldlamp.ai", CheckResult(True, None, **k))["price"]  # noqa: E731
    assert say() == 60 and say(premium=True) is None


# ------------------------------------------------------------------ the pages' own questions
def test_the_window_is_told_everything_before_you_press(client, monkeypatch):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    svc.db.save_account("dynadot", {"api_key": "made-up"}, True)
    reg = FakeReg("dynadot", (CAUGHT,))
    svc.rdap.lookup_any = Registry().lookup_any
    monkeypatch.setattr(svc.pool, "get", lambda key: {"dynadot": reg}[key])

    async def why_not(d, **_):
        return "ZORVEXA is a registered EU trademark: not auto-registered" if d == "zorvexa.com" else None
    monkeypatch.setattr(svc.trademarks, "why_not", why_not)
    q = client.get("/api/quote/bluelamp.com?registrar=auto").json()
    assert (q["registrar"], q["label"], q["price"], q["available"], q["trademark"], q["owned"]) == ("dynadot", "Fake", 10, True, None, False)
    assert client.get("/api/quote/zorvexa.com?registrar=dynadot&many=true").json()["trademark"] == "ZORVEXA is a registered EU trademark"
    assert client.get("/api/quote/bluelamp.com?registrar=nobody").status_code == 400
    buy = lambda **body: client.post("/api/drops/register", json=body)  # noqa: E731
    assert buy(domain="zorvexa.com", registrar="dynadot").json()["ok"] is False and reg.calls == 0
    assert buy(domain="bluelamp.com", registrar="dynadot", price=10, free=True).json()["status"] == "secured"
    assert client.get("/api/quote/bluelamp.com?registrar=dynadot").json()["owned"] is True
    for bad in ({}, {"domain": "a.com", "registrar": "nobody"}, {"domain": "a.com", "registrar": "dynadot", "price": "x"}):
        assert buy(**bad).status_code == 400
    assert buy(domain="not a name", registrar="dynadot").json()["message"] == "not a domain name"


def test_the_shortlist_page_can_ask_the_registry_again(client):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    svc.shortlist.add(["bluelamp.com", "greenlamp.com"])
    svc.rdap.lookup_any = (r := Registry(greenlamp_com=Stage.ACTIVE)).lookup_any
    assert client.post("/api/shortlist/check", json={}).json()["answered"] == 2
    assert {x["domain"]: x["state"] for x in client.get("/api/shortlist").json()["rows"]} == {"bluelamp.com": "available", "greenlamp.com": "taken"}
    assert client.post("/api/shortlist/check", json={}).json()["answered"] == 0 and len(r.asked) == 2
    assert client.post("/api/shortlist/check", json={"domains": ["bluelamp.com", "no name"]}).json()["answered"] == 1


def test_watch_on_a_list_never_switches_auto_register_off(client):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    svc.watcher.add(["bluelamp.com"], 5, "dryrun", "auto", max_price=12)
    svc.watcher.add(["greenlamp.com"], 5, "dryrun", "auto")
    svc.db.x("UPDATE watches SET status='lost' WHERE domain='greenlamp.com'")
    ask = lambda **k: client.post("/api/watches", json={"domains": ["bluelamp.com", "greenlamp.com", "redlamp.com"], "every_min": 60, "registrar": "dryrun", "mode": "notify", **k}).json()["added"]  # noqa: E731
    now = lambda: {w["domain"]: (w["mode"], w["max_price"], w["status"]) for w in svc.db.q("SELECT * FROM watches")}  # noqa: E731
    assert ask(keep=True) == 2
    assert now() == {"bluelamp.com": ("auto", 12, "queued"), "greenlamp.com": ("notify", None, "queued"), "redlamp.com": ("notify", None, "queued")}
    assert ask() == 3 and now()["bluelamp.com"][0] == "notify"  # the page Auto-register, where you choose it, still says what counts


def test_the_lookup_history_says_where_a_name_stands_now(client):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    svc.rdap.lookup_any = Registry(greenlamp_com=Stage.ACTIVE).lookup_any
    for d in ("bluelamp.com", "greenlamp.com", "redlamp.com"):
        assert client.get(f"/api/check?domain={d}").status_code == 200
    known.remember(svc.db, ("bluelamp.com", "taken", None))
    assert {r["domain"]: (r["stage"], r["state"]) for r in client.get("/api/lookups").json()["rows"]} == {
        "bluelamp.com": ("available", "taken"), "greenlamp.com": ("active", "taken"), "redlamp.com": ("available", "available")}


def test_a_name_you_bought_says_where_it_is(client):  # noqa: F811
    login(client)
    db = client.app.state.svc.db
    for d, status in (("bluelamp.com", "secured"), ("greenlamp.com", "secured"), ("redlamp.com", "queued")):
        db.x("INSERT INTO watches(domain, registrar, mode, status) VALUES (?,'auto','auto',?)", (d, status))
    Spending.of(db).record("bluelamp.com", "namesilo", 9.95)
    assert {r["domain"]: r.get("caught_by") for r in client.get("/api/watches").json()} == {"bluelamp.com": "namesilo", "greenlamp.com": "dryrun", "redlamp.com": None}


async def test_recheck_says_what_each_name_is(db, monkeypatch):
    monkeypatch.setattr(Shortlist, "PAUSE", 0)
    s = starred(db)
    down = RuntimeError("down")
    r = Registry(free_com=[down, Stage.AVAILABLE], gone_com=Stage.ACTIVE, later_com=Stage.PENDING_DELETE, dead_com=down)
    names = ["free.com", "gone.com", "later.com", "dead.com"]
    s.add(names)
    assert await s.look(r, names) == {"free.com": "available", "gone.com": "taken", "later.com": "pending_delete"}  # a second try for free.com
    assert r.asked.count("free.com") == r.asked.count("dead.com") == 2 and r.asked.count("gone.com") == 1
    assert {x["domain"]: bool(x["checked"]) for x in s.rows()}["dead.com"] is False


def test_names_starred_together_stay_in_order(db, monkeypatch):
    ticks = iter(range(100, 999))
    monkeypatch.setattr("dropcatch.shortlist.now_iso", lambda: f"2026-01-01T00:00:00.{next(ticks)}+00:00")  # the clock moves on at every look
    s, names = starred(db), ["one.com", "two.com", "three.com"]
    s.add(names)
    assert [r["domain"] for r in s.rows()] == names


async def test_an_answer_that_cannot_be_read_may_have_been_a_yes():
    class Odd(FakeReg):
        async def _register(self, domain, years, coupon=""):
            self.calls += 1
            if self.calls == 1:
                return [][0]  # the order went through, but its answer looks different from what we know
            return RegisterResult(TAKEN, "already registered")

        async def _owned(self, domain):
            return True
    reg = Odd()
    first = await reg.register("a.com")
    assert (first.status, first.error_code) == ("error", "EXCEPTION") and "a.com" in reg._unsure
    assert (await reg.register("a.com")).ok and not reg._unsure


async def test_a_refused_login_orders_nothing_so_nothing_is_unsure():
    class Out(FakeReg):
        async def _register(self, domain, years, coupon=""):
            raise RuntimeError("login failed")
    reg = Out()
    assert (await reg.register("a.com")).status == "error" and not reg._unsure
