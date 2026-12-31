"""Live Twins: names you can have whose twins in the ticked extensions are live websites."""
import asyncio
import time
from concurrent.futures.process import BrokenProcessPool
from datetime import timedelta
from types import SimpleNamespace

import pytest

from dropcatch import buyers, known, livetwins, sweep
from dropcatch.clock import utcnow
from dropcatch.finder import Finder
from dropcatch.livetwins import LiveTwins, clean_config
from dropcatch.shortlist import Rejected
from dropcatch.whole import Walk, WholeLists, put

SITES = {"alpha.net": "site", "alpha.org": "moved", "beta.net": "site", "beta.org": "sale", "gamma.org": "site", "delta.net": "site", "delta.org": "site", "taken.net": "site", "taken.org": "site",
         "deep.net": "site", "deep.org": "site", "alpha.com": "site", "hidden.net": "site", "hidden.org": "site"}


@pytest.fixture
def twins(db, monkeypatch):
    """A made-up internet: SITES exist, everything else is free."""
    asked, seen = [], []

    async def ask(client, name):
        asked.append(name)
        return True if name == "example.com" or name in SITES else None if name.startswith("silent") else False

    async def visit(client, name, most=0):
        seen.append(name)
        return {"domain": name, "kind": SITES[name], "title": f"About {name}", "to": "group.com" if SITES[name] == "moved" else None}

    async def lookup(name):
        return SimpleNamespace(domain=name, stage=SimpleNamespace(value="active" if name.startswith("taken") else "available"), estimated_drop=None)
    monkeypatch.setattr(livetwins, "_ask", ask)
    monkeypatch.setattr(buyers, "visit", visit)
    rows = [{"domain": d, "score": s, "kind": k, "status": "available" if k == "dropped" else "pending_delete"} for d, s, k in
            (("alpha.com", 90, "dropped"), ("beta.com", 80, "dropped"), ("gamma.com", 70, "expiring"), ("delta.net", 75, "dropped"), ("taken.com", 85, "dropped"), ("hidden.com", 88, "dropped"), ("silent.com", 60, "dropped"), ("weak.com", 20, "dropped"))]
    db.set_setting("droplists_state", {"rows": rows, "finished": "2026-01-01T00:00:00+00:00"})
    rejected = Rejected(db)
    rejected.add(["hidden.com"])
    t = LiveTwins(db, Finder(db, None, rejected), SimpleNamespace(dns=object(), lookup_any=lookup), client=object())
    t.asked, t.seen, t.servers = asked, seen, []  # over https: test_sweep.py has the quick way
    return t


async def found(t, **cfg):
    t.start({"live": ["net", "org"], **cfg})
    await t.task
    st = t.state()
    assert st["ok"] and not st["running"] and st["done"] == st["total"]
    return {r["domain"]: [x["tld"] for x in r["live"]] for r in t.rows()}


async def test_all_or_any(twins):
    assert await found(twins) == {"alpha.com": ["net", "org"]}   # beta.org is for sale, gamma.net is free, taken.com went to someone else
    assert twins.rows()[0]["live"][1] == {"tld": "org", "title": "About alpha.org", "to": "group.com"} and twins.state()["silent"] == 1
    assert await found(twins, every=False) == {"alpha.com": ["net", "org"], "beta.com": ["net"], "gamma.com": ["org"]}


async def test_a_names_own_extension_is_left_out(twins):
    assert await found(twins, own=[]) == {"alpha.com": ["net", "org"], "delta.net": ["org"]}
    assert "delta.net" not in twins.asked and await found(twins, own=["net"]) == {"delta.net": ["org"]}


async def test_nothing_is_asked_twice(twins):
    await found(twins)
    twins.asked.clear()
    before = list(twins.seen)
    assert len(before) == len(set(before)) and await found(twins) == {"alpha.com": ["net", "org"]}
    assert twins.seen == before and "gamma.net" not in twins.asked


async def test_the_whole_lists_are_searched_too(twins, db):
    making = WholeLists.of(db).making("drops")
    names = [("deep.com", 61, "", "Keywords", "deep", "fine"), ("deep.io", 60, "", "Keywords", "deep", "fine"), ("alpha.com", 90, "", "Keywords", "alpha", "fine"), ("taken.com", 85, "", "Keywords", "x", "fine")]
    put(making.folder, {"kind": [0] * 4}, names)
    making.done()
    got = await found(twins)
    assert got == {"alpha.com": ["net", "org"], "deep.com": ["net", "org"]} and [r["list"] for r in twins.rows() if r["domain"] == "deep.com"] == ["Daily drops"]
    assert twins.state()["total"] == 6  # the five on the list that can be had, and deep.com
    assert set(await found(twins, own=["io"])) == {"deep.io"} and await found(twins, sources=["godaddy_auctions"]) == {}


async def test_it_can_be_stopped_and_waits_for_a_race(twins, monkeypatch):
    racing = [True]
    twins.busy = lambda: racing[0]
    twins.start({"live": ["net"]})
    with pytest.raises(RuntimeError):
        twins.start({"live": ["net"]})
    for _ in range(200):
        if "race" in twins.state().get("progress", ""):
            break
        await asyncio.sleep(0.01)
    assert twins.state()["running"] and twins.asked == ["example.com"]
    twins.stop()
    racing[0] = False
    t = time.monotonic()
    await asyncio.wait_for(twins.task, 10)
    assert twins.state()["stopped"] and twins.asked == ["example.com"] and time.monotonic() - t < 5


async def test_closing_the_app_keeps_what_was_found(twins, db):
    twins.start({"live": ["net"]})
    twins.busy = lambda: bool(twins.making.get("rows"))
    for _ in range(200):
        if twins.making.get("rows") or not twins.running:
            break
        await asyncio.sleep(0.01)
    await twins.aclose()
    assert db.setting("livetwins_state")["rows"]


async def test_without_a_connection_the_last_result_stays(twins, monkeypatch):
    await found(twins)

    async def silent(client, name):
        return None
    monkeypatch.setattr(livetwins, "_ask", silent)
    twins.start({"live": ["io"]})
    await twins.task
    st = twins.state()
    assert not st["ok"] and "name servers" in st["message"] and [r["domain"] for r in twins.rows()] == ["alpha.com"]


async def test_a_name_bought_since_is_no_longer_shown(twins, db, monkeypatch):
    await found(twins)
    monkeypatch.setattr(known, "now_iso", lambda: (utcnow() + timedelta(seconds=1)).isoformat())  # not in the same millisecond
    known.remember(db, ("alpha.com", "taken", None))
    assert twins.rows() == []


@pytest.mark.parametrize("bad", [{"live": []}, {"live": ["nonsense", "../x", "top"]}, {"live": ["com"], "own": ["com"]}, {"min_score": "x"}, {"most": [1]}, {"most": "inf"}, {"live": ["net"], "max_len": "1e999"}, {"live": ["net"], "min_len": 9, "max_len": 3}, {"live": ["net"], "max_price": "x"}, {"live": "net"},
                                 {"live": ["com", "net", "org", "info", "biz", "us", "co", "io", "ai", "app", "dev", "xyz", "online"]}])
def test_what_makes_no_sense_is_refused(bad):
    with pytest.raises(ValueError):
        clean_config(bad)


def test_settings_are_kept_in_bounds():
    c = clean_config({"own": [".COM", "com", "zz"], "live": ["NET"], "min_score": 900, "most": -4, "sources": ["godaddy_auctions", "x"], "every": 0, "max_len": "12", "max_price": 0})
    assert c == {**livetwins.DEFAULTS, "own": ["com"], "live": ["net"], "min_score": 100, "sources": ["godaddy_auctions"], "every": False, "max_len": 12}


def listed(db, key, names, facts=None, **about):
    """A whole list: names with a score each."""
    making = WholeLists.of(db).making(key, **about)
    put(making.folder, facts or {}, [(d, s, "", "Keywords", d.split(".")[0], "fine") for d, s in names])
    making.done()


async def test_both_closeout_shops_are_told_apart(twins, db):
    listed(db, "godaddy_closeouts", [("deep.com", 61)], {"tlds": [4], "price": [11], "sale": [3]}, shop="godaddy")
    listed(db, "dynadot_closeouts", [("alpha.io", 60), ("deep.com", 61)], {"price": [15, 15], "sale": [3, 3]}, shop="dynadot")
    assert set(await found(twins, own=[])) == {"alpha.com", "delta.net", "deep.com", "alpha.io"}
    where = {r["domain"]: r["list"] for r in twins.rows()}
    assert where["deep.com"] == "GoDaddy closeouts" and where["alpha.io"] == "Dynadot closeouts"  # in both: once, where it was seen first
    assert set(await found(twins, own=[], sources=["dynadot_closeouts"])) == {"deep.com", "alpha.io"}
    have = {x["id"]: x["names"] for x in twins.sources()}
    assert have["godaddy_closeouts"] == 1 and have["dynadot_closeouts"] == 2 and have["godaddy_auctions"] == 0 and have["dropped"] == 7


async def test_the_filters_before_a_search(twins, db):
    names = [("deep.com", 61), ("alpha.io", 60), ("beta.io", 55), ("deep.io", 52)]
    listed(db, "godaddy_auctions", names, {"price": [900, 20, 30, 40], "tlds": [5, 5, 0, 5]}, shop="godaddy")
    only = {"own": [], "sources": ["godaddy_auctions"], "every": False}
    assert set(await found(twins, **only)) == {"deep.com", "alpha.io", "deep.io"} and twins.state()["passed"] == 1  # nobody else has "beta", says GoDaddy
    assert set(await found(twins, **only, trust=False)) == {"deep.com", "alpha.io", "beta.io", "deep.io"}
    assert set(await found(twins, **only, max_price=100)) == {"alpha.io", "deep.io"} and set(await found(twins, **only, max_len=4)) == {"deep.com", "deep.io"}
    assert set(await found(twins, **only, min_len=5)) == {"alpha.io"} and set(await found(twins, **only, most=1)) == {"deep.com"}


def test_hyphens_and_digits_can_be_left_out(db):
    listed(db, "drops", [("a-b.com", 60), ("a1.com", 60), ("ab.com", 60)], {"kind": [0] * 3})
    whole = WholeLists.of(db)
    for f, want in (({}, 3), ({"hyphens": False}, 2), ({"digits": False}, 2), ({"hyphens": False, "digits": False}, 1), ({"minlen": 3}, 1), ({"maxlen": 2}, 2)):
        w = Walk(whole, "drops", f)
        assert w.total == want == len(list(w)), f
        w.close()


async def test_a_worker_that_dies_is_said(twins, monkeypatch):
    async def broken(self, work, *args):
        raise BrokenProcessPool("gone")
    monkeypatch.setattr(sweep.Crew, "do", broken)
    twins.start({"live": ["net"]})
    await twins.task
    assert not twins.state()["ok"] and "helper" in twins.state()["message"] and not twins.running


async def test_a_lost_connection_ends_the_search(twins, db, monkeypatch):
    listed(db, "drops", [(f"lost{i}.com", 60) for i in range(500)], {"kind": [0] * 500})
    real, n = livetwins._ask, []

    async def ask(client, name):
        n.append(name)
        return None if len(n) > 1 else await real(client, name)
    monkeypatch.setattr(livetwins, "_ask", ask)
    twins.start({"live": ["net"]})
    await twins.task
    assert not twins.state()["ok"] and "connection was lost" in twins.state()["message"]


async def test_co_uk_is_not_uk(twins, db):
    monkey = {"deep.co.uk": "site", "deep.uk": "site"}
    SITES.update(monkey)
    try:
        listed(db, "godaddy_auctions", [("deep.uk", 61), ("deep.co.uk", 60), ("deep.com", 59)], {"price": [20] * 3, "age": [12, 7, None]}, shop="godaddy")
        only = {"sources": ["godaddy_auctions"]}
        assert livetwins.EXTS.index("co.uk") < livetwins.EXTS.index("uk")
        assert await found(twins, own=["uk"], live=["co.uk"], **only) == {"deep.uk": ["co.uk"]}
        assert twins.rows()[0]["age"] == 12
        assert await found(twins, own=["co.uk"], live=["uk", "net"], **only) == {"deep.co.uk": ["uk", "net"]}
        assert await found(twins, live=["co.uk"], **only) == {"deep.com": ["co.uk"]} and twins.rows()[0]["age"] is None
        assert "deep.co.uk.co.uk" not in twins.asked
    finally:
        for d in monkey:
            del SITES[d]


async def test_a_closeout_on_another_list_keeps_its_shop(twins, db):
    db.set_setting("brands_state", {"find": {"finished": "2026-01-01T00:00:00+00:00", "rows": [
        {"domain": d, "score": 70, "kind": "closeout", "source": s, "status": "for sale", "price": 15} for d, s in (("deep.com", "dynadot"), ("alpha.io", "godaddy_closeouts"))]}})
    assert set(await found(twins, own=[], sources=["godaddy_closeouts"])) == {"alpha.io"}
    assert set(await found(twins, own=[], sources=["dynadot_closeouts"])) == {"deep.com"}
    assert [(r["list"], r["shop"]) for r in twins.rows()] == [("Brand names", "dynadot")]
