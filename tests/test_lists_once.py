"""Each list is downloaded once a day (shelf.py), read quickly (feeds.py), and shown as soon as it is scored."""
import asyncio
import io
import json
import os
import time
import zipfile

import httpx
import pytest
import respx
from conftest import NullNotifier

from dropcatch import feeds, shelf
from dropcatch.closeouts import DYNADOT_API, GODADDY_URL, CloseoutService
from dropcatch.db import DB
from dropcatch.droplists import DropListService
from dropcatch.feeds import FeedService, read_hits, read_names, read_records
from dropcatch.geo import GeoService
from dropcatch.jobs import RegistrarPool, Scheduler, Watcher
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.scoring.service import ScoreService
from dropcatch.shelf import Shelf

URL = "https://example.test/list.csv"


class Rdap:
    """Answers when it is allowed to."""

    def __init__(self, stages=None):
        self.stages, self.go, self.asked = stages or {}, asyncio.Event(), []

    async def lookup_any(self, domain):
        self.asked.append(domain)
        await self.go.wait()
        return DomainState(domain, self.stages.get(domain, Stage.ACTIVE))

    async def lookup(self, domain):
        return DomainState(domain, Stage.AVAILABLE)


async def text_of(s: Shelf, url=URL, **k) -> bytes:
    async with s.file(url, **k) as path:
        return path.read_bytes()


def older(s: Shelf, seconds: float, key=URL) -> None:
    s.have[key]["at"] -= seconds


# ------------------------------------------------------------------------ one download
@pytest.mark.asyncio
@respx.mock
async def test_a_list_is_downloaded_again_only_when_there_is_a_newer_one(tmp_path):
    asked = []

    def server(req):
        asked.append(req.headers.get("if-none-match"))
        return httpx.Response(304) if asked[-1] == tag[0] else httpx.Response(200, content=body[0], headers={"etag": tag[0]})

    tag, body = ['"one"'], [b"first"]
    respx.get(URL).mock(side_effect=server)
    s = Shelf(tmp_path / "lists")
    assert await text_of(s) == b"first" and await text_of(s) == b"first"
    assert asked == [None]  # a moment later nobody asks again
    older(s, 120)
    assert await text_of(s, keep=6 * 3600) == b"first" and asked == [None, '"one"']  # asking costs nothing, so a copy's age is no excuse
    tag[0], body[0] = '"two"', b"second"
    older(s, 120)
    assert await text_of(s) == b"second" and asked[2:] == ['"one"']
    assert len([f for f in (tmp_path / "lists").iterdir() if f.name != shelf.INDEX]) == 1  # the old copy is gone
    # after a restart it is still known
    again = Shelf(tmp_path / "lists")
    older(again, 120)
    assert await text_of(again) == b"second" and asked[3:] == ['"two"']


@pytest.mark.asyncio
@respx.mock
async def test_a_server_that_cannot_say_whether_its_list_changed(tmp_path):
    route = respx.get(URL).respond(200, content=b"x")
    s = Shelf(tmp_path / "lists")
    await text_of(s)
    older(s, 3600)
    await text_of(s, keep=6 * 3600)
    assert route.call_count == 1   # the finders take the copy of an hour ago
    await text_of(s)
    assert route.call_count == 2   # the daily run wants the newest
    older(s, 7 * 3600)
    await text_of(s, keep=6 * 3600)
    assert route.call_count == 3
    older(s, 20 * 3600)
    await text_of(s, fixed=True)
    assert route.call_count == 3   # a list that never changes once it is out


@pytest.mark.asyncio
@respx.mock
async def test_two_who_want_a_list_at_once_share_one_download_and_nobody_loses_the_file_they_read(tmp_path):
    n = 0

    async def slow(req):
        nonlocal n
        n += 1
        await asyncio.sleep(0.02)
        return httpx.Response(200, content=b"%d" % n)

    respx.get(URL).mock(side_effect=slow)
    s = Shelf(tmp_path / "lists")
    assert await asyncio.gather(text_of(s), text_of(s), text_of(s)) == [b"1"] * 3 and n == 1
    async with s.file(URL) as first:
        older(s, 120)
        assert await text_of(s) == b"2"
        assert first.read_bytes() == b"1"  # still there for whoever is reading it
    assert not first.exists()


@pytest.mark.asyncio
@respx.mock
async def test_a_refusal_leaves_todays_copy_and_a_broken_list_is_fetched_again(tmp_path):
    respx.get(URL).respond(200, content=b"good", headers={"etag": '"a"'})
    s = Shelf(tmp_path / "lists")
    await text_of(s)
    s.have[URL]["at"] = time.time() - 61 if shelf._today(time.time() - 61) else time.time() + 61  # earlier today, whatever the hour
    respx.get(URL).respond(503)
    assert await text_of(s) == b"good"
    with pytest.raises(httpx.HTTPStatusError):
        await text_of(s, strict=True)
    s.have[URL]["at"] -= 2 * 86400
    with pytest.raises(httpx.HTTPStatusError):  # the day before yesterday's is no use
        await text_of(s)
    # what can't be read isn't kept: the next one to ask gets it anew, without "only if it changed"
    route = respx.get(URL).respond(200, content=b"new", headers={"etag": '"a"'})
    with pytest.raises(ValueError):
        async with s.file(URL):
            raise ValueError("not a list")
    assert URL not in s.have
    assert await text_of(s) == b"new" and "if-none-match" not in route.calls.last.request.headers


@pytest.mark.asyncio
@respx.mock
async def test_lists_nobody_reads_are_deleted_and_so_is_a_half_download(tmp_path):
    respx.get(URL).respond(200, content=b"x")
    respx.get(URL + "2").respond(200, content=b"y")
    s = Shelf(tmp_path / "lists")
    await text_of(s)
    left = tmp_path / "lists" / "abc-123"
    left.write_bytes(b"half a download")
    for f in (left, tmp_path / "lists" / s.have[URL]["file"]):
        os.utime(f, (time.time() - 7200,) * 2)  # nothing is deleted while it may still be coming in
    s.have[URL]["used"] -= 3 * 86400
    await text_of(s, URL + "2")
    assert list(s.have) == [URL + "2"] and not left.exists()
    assert sorted(f.name for f in (tmp_path / "lists").iterdir()) == sorted([s.have[URL + "2"]["file"], shelf.INDEX])
    respx.get(URL + "3").respond(200, content=b"far too long")
    with pytest.raises(ValueError, match="over 0 MB"):
        await text_of(s, URL + "3", most=5)
    assert list(s.have) == [URL + "2"] and len(list((tmp_path / "lists").iterdir())) == 2


# ------------------------------------------------------------------------ GoDaddy's format
def gd_zip(records, indent=2, head='{"meta": {"title": "x", "data": "none"}, "data": [', gap=",\r\n"):
    body = head + gap.join(json.dumps(r, indent=indent).replace("\n", "\r\n") if isinstance(r, dict) else r for r in records) + "\r\n]}"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("list.json", body)
    return buf.getvalue()


def test_every_record_is_read_wherever_the_pieces_fall(tmp_path, monkeypatch):
    recs = [{"domainName": f"Name{i}-{'x' * (i % 37)}.com", "price": f"${i}", "numberOfBids": i % 3, "note": "a, {b} and [c]"} for i in range(400)]
    want = [{**r, "domainName": r["domainName"].lower()} for r in recs]
    p = tmp_path / "f.zip"
    for size in (300, 1000, 4096, 1 << 16):
        monkeypatch.setattr(feeds, "_PIECE", size)
        for kind in ({"indent": 2}, {"indent": None, "gap": ","}, {"indent": None, "gap": "\r\n,"}):
            p.write_bytes(gd_zip(recs, **kind))
            assert list(read_records(str(p))) == want
            assert read_names(str(p)) == [r["domainName"] for r in want]
    seen = [0]
    got = list(read_hits(str(p), lambda d: "hit" if d.startswith("name7") else None, seen))
    assert seen == [400] and [(r["domainName"], h) for r, h in got] == [(r["domainName"], "hit") for r in want if r["domainName"].startswith("name7")]
    p.write_bytes(gd_zip([]))
    assert list(read_records(str(p))) == [] == read_names(str(p))


def test_one_damaged_record_does_not_cost_the_others(tmp_path):
    p = tmp_path / "f.zip"
    p.write_bytes(gd_zip([{"domainName": "one.com"}, '{"domainName": "two.com", "price": }', {"domainName": "three.com"}]))
    assert [r["domainName"] for r in read_records(str(p))] == ["one.com", "three.com"]
    p.write_bytes(gd_zip([], head='{"message": "come back later", "rows": ['))
    with pytest.raises(ValueError):
        list(read_records(str(p)))


# ------------------------------------------------------------------------ shared by every tab
@pytest.mark.asyncio
@respx.mock
async def test_the_list_tabs_and_the_closeouts_read_one_download(db):
    recs = [{"domainName": "KuwaitDiving.com", "link": "l", "price": "$5", "exactMatchTlds": 3, "domainAge": 4, "valuation": "$900",
             "auctionEndTime": "2026-12-20T16:00:00Z"}, {"domainName": "xqzv-kkj.net", "price": "$5"}]
    gd = respx.get(GODADDY_URL).respond(200, content=gd_zip(recs), headers={"etag": '"a"'})
    dyn = respx.get(DYNADOT_API).respond(200, json={"code": 200, "data": {"closeout_item_list": [
        {"domain_name": "austinplumber.com", "current_price": "1500"}]}})
    db.save_account("dynadot", {"api_key": "k", "currency": "USD"})
    scores, rdap = ScoreService(db), Rdap()
    rdap.go.set()
    co = CloseoutService(db, scores, None, NullNotifier(), rdap)
    co.save_config({"min_score": 0, "dynadot": True, "tld_top": 0})
    assert (await co.run("godaddy"))["ok"] and (await co.run("dynadot"))["ok"]
    assert gd.call_count == 1 and dyn.call_count == 2  # Dynadot's list is read twice, see fetch_dynadot
    geo = GeoService(db, scores, rdap, None, co, None)
    geo.save_config({"sources": {"drops": False, "godaddy_auctions": False}})
    assert (await geo.run_find())["ok"]
    assert gd.call_count == 1 and dyn.call_count == 2  # nothing was downloaded again
    st = geo.state()["find"]
    rows = {r["domain"]: r for r in st["rows"]}
    assert set(rows) == {"kuwaitdiving.com", "austinplumber.com"} and [s["names"] for s in st["sources"]] == [2, 1]
    assert rows["kuwaitdiving.com"]["tlds"] == 2 and rows["kuwaitdiving.com"]["price"] == "$5" and rows["austinplumber.com"]["price"] == 15.0


@pytest.mark.asyncio
@respx.mock
async def test_a_dated_list_is_downloaded_once_for_its_day(db, monkeypatch):
    from datetime import datetime, timezone

    from dropcatch import droplists
    asked = []
    respx.get(url__startswith="https://pendingdelete.net/").mock(side_effect=lambda r: asked.append(str(r.url)) or httpx.Response(200, text="domain,drop_utc\n"))
    at = [datetime(2026, 12, 24, 4, 0, tzinfo=timezone.utc)]

    class Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return at[0]

    monkeypatch.setattr(droplists, "datetime", Now)
    svc = DropListService(db, ScoreService(db), None, NullNotifier(), Rdap())
    for hour in (4, 16, 23):  # 23:00 and 11:00 in New York are the same list, 18:00 too
        at[0] = datetime(2026, 12, 24, hour, 0, tzinfo=timezone.utc)
        await svc.read(droplists.PD_URL, len, None if hour == 4 else 0)
    assert len(asked) == 1 and "/tomorrow/" in asked[0]
    at[0] = datetime(2026, 12, 25, 1, 30, tzinfo=timezone.utc)
    await svc.read(droplists.PD_URL, len)
    assert len(asked) == 2 and "/tomorrow/" in asked[1]


# ------------------------------------------------------------------------ names show once they are scored
def drops(db, rdap):
    pool, n = RegistrarPool(db), NullNotifier()
    svc = DropListService(db, ScoreService(db), Watcher(db, pool, n, rdap, Scheduler(db, pool, n)), n, rdap)
    svc.save_config({"min_score": 0, "check_top": 10, "tld_top": 0, "sources": []})
    return svc, n


async def until(what) -> None:
    end = time.monotonic() + 60  # the first scan fills the place lists, which takes a while on a slow machine
    while time.monotonic() < end:
        if what():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it never happened")


@pytest.mark.asyncio
async def test_daily_names_show_before_the_registry_has_answered_and_nothing_acts_on_them(db):
    db.set_setting("droplists_state", {"ran_on": "2026-12-01", "ok": True, "rows": [{"domain": "old.com", "score": 50, "kind": "dropped", "status": "available"}]})
    rdap = Rdap({"lawyer.com": Stage.AVAILABLE, "petcare.com": Stage.ACTIVE})
    svc, n = drops(db, rdap)
    job = asyncio.create_task(svc.run((b"lawyer.com\npetcare.com\n", "dropped", "x.csv")))
    await until(lambda: len(rdap.asked) == 2)
    st = svc.state()
    assert st["running"] and {r["domain"]: r["status"] for r in st["rows"]} == {"lawyer.com": "not checked", "petcare.com": "not checked"}
    assert st["total"] == 2 and "registry" in st["progress"]
    assert [r["domain"] for r in db.setting("droplists_state")["rows"]] == ["old.com"] and not n.sent  # alerts, plans and backorders read this one
    svc._mark("lawyer.com", "secured")  # you register it while the list is still being looked up
    rdap.go.set()
    assert (await job)["ok"]
    st = svc.state()
    assert not st["running"] and not st["progress"] and {r["domain"]: r["status"] for r in st["rows"]} == {"lawyer.com": "secured", "petcare.com": "taken"}
    assert db.setting("droplists_state")["rows"] == st["rows"] and n.sent


@pytest.mark.asyncio
async def test_a_run_that_is_cut_off_leaves_the_old_list_and_is_repeated(db):
    from datetime import datetime, timezone
    rdap = Rdap()
    svc, _ = drops(db, rdap)
    db.set_setting("droplists_state", {"ran_on": "2026-12-01", "ok": True, "rows": [{"domain": "old.com", "score": 50}]})
    job = asyncio.create_task(svc.run((b"lawyer.com\n", "dropped", "x.csv")))
    await until(lambda: rdap.asked)
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job
    assert not svc.running and svc.state()["rows"] == [{"domain": "old.com", "score": 50}]
    assert svc.due(datetime.now(timezone.utc).replace(hour=23))


@pytest.mark.asyncio
@respx.mock
async def test_finds_show_before_the_registry_has_answered(db):
    rdap = Rdap({"kuwaitdiving.com": Stage.PENDING_DELETE})
    svc, _ = drops(db, rdap)
    respx.get(URL).respond(200, text="kuwaitdiving.com\nxqztvb.com\n")
    svc.save_config({"sources": [{"name": "mine", "url": URL, "kind": "expiring"}]})
    scores = ScoreService(db)
    geo = GeoService(db, scores, rdap, svc, CloseoutService(db, scores, None, NullNotifier(), rdap), FeedService(db, scores, None, NullNotifier()))
    geo.save_config({"sources": {"godaddy_closeouts": False, "godaddy_auctions": False, "dynadot": False}})
    job = asyncio.create_task(geo.run_find())
    await until(lambda: rdap.asked)
    st = geo.state()["find"]
    assert st["running"] and [r["domain"] for r in st["rows"]] == ["kuwaitdiving.com"] and st["total"] == 2 and "registry" in st["progress"]
    assert not (db.setting("geo_state") or {}).get("find")
    rdap.go.set()
    assert (await job)["ok"]
    st = geo.state()["find"]
    assert not st["running"] and st["rows"][0]["status"] == "pending_delete" and st["ok"]


# ------------------------------------------------------------------------ older databases
def test_bids_remembered_by_an_older_version_move_to_their_own_table(tmp_path):
    db = DB(tmp_path / "a.db")
    db.set_setting("feed_godaddy_bids", {"lawyer.com": [3, "2026-12-20"], "gone.com": [1, "2026-12-01"]})
    feed = FeedService(db, ScoreService(db), None, NullNotifier())
    was = feed._bids()
    assert was == {"lawyer.com": (3, "2026-12-20"), "gone.com": (1, "2026-12-01")} and not db.one("SELECT 1 FROM settings WHERE key='feed_godaddy_bids'")
    feed._remember(was, {"lawyer.com": (5, "2026-12-20"), "new.com": (1, "2026-12-24")})
    assert feed._bids() == {"lawyer.com": (5, "2026-12-20"), "new.com": (1, "2026-12-24")}
