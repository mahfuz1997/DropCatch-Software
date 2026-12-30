"""Live Twins: names you can have whose twins in the ticked extensions are live websites."""
import asyncio
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest

from dropcatch import buyers, known, livetwins
from dropcatch.clock import utcnow
from dropcatch.finder import Finder
from dropcatch.livetwins import LiveTwins, clean_config
from dropcatch.shortlist import Rejected
from dropcatch.whole import WholeLists

SITES = {"alpha.net": "site", "alpha.org": "moved", "beta.net": "site", "beta.org": "sale", "gamma.org": "site", "delta.net": "site", "delta.org": "site", "taken.net": "site", "taken.org": "site",
         "deep.net": "site", "deep.org": "site", "alpha.com": "site", "hidden.net": "site", "hidden.org": "site"}


@pytest.fixture
def twins(db, monkeypatch):
    """A made-up internet: SITES exist, everything else is free."""
    asked, seen = [], []

    async def ask(client, name):
        asked.append(name)
        return True if name == "example.com" or name in SITES else None if name.startswith("silent") else False

    async def visit(client, name):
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
    t.asked, t.seen = asked, seen
    return t


async def found(t, **cfg):
    t.start({"live": ["net", "org"], **cfg})
    await t.task
    st = t.state()
    assert st["ok"] and not st["running"] and st["done"] == st["total"]
    return {r["domain"]: [x["tld"] for x in r["live"]] for r in st["rows"]}


async def test_all_or_any(twins):
    assert await found(twins) == {"alpha.com": ["net", "org"]}   # beta.org is for sale, gamma.net is free, taken.com went to someone else
    assert twins.state()["rows"][0]["live"][1] == {"tld": "org", "title": "About alpha.org", "to": "group.com"} and twins.state()["silent"] == 1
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
    from dropcatch.whole import put
    names = [("deep.com", 61, "", "Keywords", "deep", "fine"), ("deep.io", 60, "", "Keywords", "deep", "fine"), ("alpha.com", 90, "", "Keywords", "alpha", "fine"), ("taken.com", 85, "", "Keywords", "x", "fine")]
    put(making.folder, {"kind": [0] * 4}, names)
    making.done()
    got = await found(twins)
    assert got == {"alpha.com": ["net", "org"], "deep.com": ["net", "org"]} and [r["list"] for r in twins.state()["rows"] if r["domain"] == "deep.com"] == ["Daily drops"]
    assert twins.state()["total"] == 6  # the five on the list that can be had, and deep.com
    assert set(await found(twins, own=["io"])) == {"deep.io"} and await found(twins, kinds=["auction"]) == {}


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
        if twins.making.get("rows"):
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
    assert not st["ok"] and "name servers" in st["message"] and [r["domain"] for r in st["rows"]] == ["alpha.com"]


async def test_a_name_bought_since_is_no_longer_shown(twins, db, monkeypatch):
    await found(twins)
    monkeypatch.setattr(known, "now_iso", lambda: (utcnow() + timedelta(seconds=1)).isoformat())  # not in the same millisecond
    known.remember(db, ("alpha.com", "taken", None))
    assert twins.state()["rows"] == []


@pytest.mark.parametrize("bad", [{"live": []}, {"live": ["nonsense", "../x", "top"]}, {"live": ["com"], "own": ["com"]}, {"min_score": "x"}, {"most": [1]}, {"most": "inf"}, {"live": "net"},
                                 {"live": ["com", "net", "org", "info", "biz", "us", "co", "io", "ai", "app", "dev", "xyz", "online"]}])
def test_what_makes_no_sense_is_refused(bad):
    with pytest.raises(ValueError):
        clean_config(bad)


def test_settings_are_kept_in_bounds():
    c = clean_config({"own": [".COM", "com", "zz"], "live": ["NET"], "min_score": 900, "most": 1e9, "kinds": ["auction", "x"], "every": 0})
    assert c == {"own": ["com"], "live": ["net"], "min_score": 100, "most": livetwins.MOST, "kinds": ["auction"], "every": False}
