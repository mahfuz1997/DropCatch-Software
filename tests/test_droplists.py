import io
import zipfile
from datetime import datetime, timezone

import httpx
import pytest
import respx
from conftest import FakePool, FakeReg, NullNotifier
from test_web import H, client, login  # noqa: F401

from dropcatch.db import DB
from dropcatch.droplists import DEFAULT_SOURCES, DropListService, parse_list
from dropcatch.jobs import Scheduler, Watcher
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.registrars.base import CAUGHT
from dropcatch.scoring.service import ScoreService

DROPPED = DEFAULT_SOURCES[0]["url"]
EXPIRING = DEFAULT_SOURCES[1]["url"]


class StageRdap:
    """Registry answers by name; anything not listed is registered."""

    def __init__(self, stages):
        self.stages, self.asked = stages, []

    async def lookup_any(self, domain):
        self.asked.append(domain)
        st = self.stages.get(domain, Stage.ACTIVE)
        if isinstance(st, Exception):
            raise st
        drop = {Stage.PENDING_DELETE: datetime(2026, 12, 22, 19, tzinfo=timezone.utc),
                Stage.ACTIVE: datetime(2027, 12, 24, 19, tzinfo=timezone.utc)}.get(st)  # the registry's "if not renewed"
        return DomainState(domain, st, estimated_drop=drop)

    async def lookup(self, domain):  # other extensions: anything not listed is registered
        return await self.lookup_any(domain)


def service(db, stages, outcomes=(CAUGHT,)):
    reg = FakeReg("a", outcomes)
    pool = FakePool([reg])
    n = NullNotifier()
    rdap = StageRdap(stages)
    w = Watcher(db, pool, n, rdap, Scheduler(db, pool, n))
    return DropListService(db, ScoreService(db), w, n, rdap), n, reg


def test_parse_list_reads_any_provider_format():
    assert parse_list(b"Lawyer.com\nwww.petcare.com\n\nnot a name\n") == ["lawyer.com", "petcare.com"]
    assert parse_list(b"Domain,BL,Price\ncarinsurance.com,5,$9\nlawyer.com,1,$9\n") == ["carinsurance.com", "lawyer.com"]
    assert parse_list(b"\xef\xbb\xbfid;domainName;end\n1;petcare.com;x\n") == ["petcare.com"]
    assert parse_list(b"lawyer.com,2026-12-17\npetcare.com,2026-12-17\n") == ["lawyer.com", "petcare.com"]  # no header
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("list.txt", "lawyer.com\n")
    assert parse_list(buf.getvalue()) == ["lawyer.com"]


def test_default_auto_buy_minimum_is_95(db):
    assert ScoreService(db).settings()["min_score"] == 95


def test_old_default_62_moves_to_95_once(tmp_path):
    p = tmp_path / "old.db"
    d = DB(p)
    d.x("DELETE FROM settings WHERE key='migrated_min95'")
    d.set_setting("scoring", {"gate": True, "min_score": 62})
    assert DB(p).setting("scoring")["min_score"] == 95
    d2 = DB(p)
    d2.set_setting("scoring", {"gate": True, "min_score": 62})  # chosen again by the user: kept
    assert DB(p).setting("scoring")["min_score"] == 62


@pytest.mark.asyncio
@respx.mock
async def test_run_finds_free_names_and_expiring_ones(db):
    respx.get(DROPPED).mock(return_value=httpx.Response(200, text="lawyer.com\npetcare.com\nxqztvb.com\nzzqxj-kk.net\n"))
    respx.get(EXPIRING).mock(return_value=httpx.Response(200, text="domain\ncarinsurance.com\nlawyer.com\n"))
    svc, n, reg = service(db, {"lawyer.com": Stage.AVAILABLE, "petcare.com": Stage.ACTIVE,
                               "carinsurance.com": Stage.PENDING_DELETE})
    svc.save_config({"min_score": 60})
    assert (await svc.run())["ok"]
    st = svc.state()
    rows = {r["domain"]: r for r in st["rows"]}
    assert st["total"] == 5 and "xqztvb.com" not in rows
    assert rows["lawyer.com"]["kind"] == "dropped"  # on both lists: it has dropped already
    assert rows["lawyer.com"]["status"] == "available" and rows["petcare.com"]["status"] == "taken"
    assert rows["carinsurance.com"]["status"] == "pending_delete" and rows["carinsurance.com"]["drop"].startswith("2026-12-22")
    assert rows["petcare.com"]["drop"] is None  # a registered name has no drop day to show
    assert rows["lawyer.com"]["tlds"] == 9 and rows["carinsurance.com"]["tlds"] == 9  # .net .org .io ... all taken
    assert "tlds" not in rows["petcare.com"]  # someone else's name: not counted
    assert st["free"] == 1 and st["bought"] == 0 and reg.calls == 0  # auto-register is off by default
    assert n.sent and n.sent[0][0] == "daily_list" and "1 good names" in n.sent[0][1]


@pytest.mark.asyncio
@respx.mock
async def test_auto_register_only_at_or_above_the_minimum(db):
    respx.get(DROPPED).mock(return_value=httpx.Response(200, text="lawyer.com\ngreenkite.com\n"))
    respx.get(EXPIRING).mock(return_value=httpx.Response(200, text=""))
    svc, _, reg = service(db, {"lawyer.com": Stage.AVAILABLE, "greenkite.com": Stage.AVAILABLE})
    svc.save_config({"auto_register": True, "registrar": "a", "min_score": 0})
    scores = {r["domain"]: r["score"] for r in ScoreService(db).score_bulk(["lawyer.com", "greenkite.com"], save=False)["rows"]}
    svc.scores.save_settings(min_score=min(scores.values()) + 1, count_bonus=False)  # only the better one clears it
    await svc.run()
    rows = {r["domain"]: r for r in svc.state()["rows"]}
    best = max(scores, key=scores.get)
    other = min(scores, key=scores.get)
    assert rows[best]["status"] == "secured" and rows[other]["status"] == "available"
    assert reg.calls == 1 and svc.state()["bought"] == 1


@pytest.mark.asyncio
async def test_register_by_hand_ignores_the_gate_and_records_the_result(db):
    svc, _, reg = service(db, {"bluewidget.com": Stage.AVAILABLE})
    db.set_setting("droplists_state", {"rows": [{"domain": "bluewidget.com", "status": "available", "score": 40}]})
    res = await svc.register("bluewidget.com", "a")
    assert res["ok"] and reg.calls == 1
    assert svc.state()["rows"][0]["status"] == "secured"
    svc2, _, reg2 = service(db, {"taken.com": Stage.ACTIVE})
    res = await svc2.register("taken.com", "a")
    assert not res["ok"] and reg2.calls == 0  # the registry says it's held: no purchase attempt


@pytest.mark.asyncio
@respx.mock
async def test_watch_expiring_adds_notify_watches_but_keeps_yours(db):
    respx.get(DROPPED).mock(return_value=httpx.Response(200, text=""))
    respx.get(EXPIRING).mock(return_value=httpx.Response(200, text="lawyer.com\ncarinsurance.com\n"))
    svc, _, _ = service(db, {"lawyer.com": Stage.REDEMPTION, "carinsurance.com": Stage.PENDING_DELETE})
    svc.watcher.add(["lawyer.com"], 5, "a", mode="auto")
    svc.save_config({"watch_expiring": True, "watch_min": 0, "registrar": "a", "min_score": 0})
    await svc.run()
    modes = {w["domain"]: w["mode"] for w in db.q("SELECT domain, mode FROM watches")}
    assert modes == {"lawyer.com": "auto", "carinsurance.com": "notify"}


@pytest.mark.asyncio
@respx.mock
async def test_a_broken_source_is_reported_and_the_rest_still_run(db):
    respx.get(DROPPED).mock(return_value=httpx.Response(404))
    respx.get(EXPIRING).mock(return_value=httpx.Response(200, text="lawyer.com\n"))
    respx.get(DEFAULT_SOURCES[2]["url"]).mock(return_value=httpx.Response(200, text="DOMAIN:EXPIRES_DATE\n"))
    svc, _, _ = service(db, {"lawyer.com": RuntimeError("registry down")})
    svc.save_config({"min_score": 0})
    assert (await svc.run())["ok"]
    st = svc.state()
    # each list in its own place: not there, fine, no upcoming day in it, no answer
    assert [s["ok"] for s in st["sources"]] == [False, True, False, False] and "404" in st["sources"][0]["message"]
    assert st["rows"][0]["status"] == "unknown"  # a failed lookup never reads as free


@pytest.mark.asyncio
async def test_imported_file_runs_without_downloading(db):
    svc, _, _ = service(db, {"lawyer.com": Stage.AVAILABLE})
    svc.save_config({"min_score": 0, "sources": []})
    assert (await svc.run((b"Domain\nlawyer.com\n", "dropped", "export.csv")))["ok"]
    st = svc.state()
    assert st["imported"] == "export.csv" and st["rows"][0]["status"] == "available"


def test_due_and_settings(db):
    svc, _, _ = service(db, {})
    svc.save_config({"enabled": True, "hour_utc": 4})
    assert not svc.due(datetime(2026, 12, 17, 3, 59, tzinfo=timezone.utc))
    assert svc.due(datetime(2026, 12, 17, 4, 0, tzinfo=timezone.utc))
    with pytest.raises(ValueError):
        svc.save_config({"sources": [{"url": "ftp://x/list.txt"}]})
    with pytest.raises(KeyError):
        svc.save_config({"auto_register": True, "registrar": "nope"})


def test_drops_api(client):  # noqa: F811
    login(client)
    r = client.get("/api/drops", headers=H).json()
    assert r["config"]["enabled"] is True and r["auto_min"] == 95 and len(r["config"]["sources"]) == 5
    assert client.put("/api/drops", json={"hour_utc": 30}, headers=H).json()["hour_utc"] == 23
    assert client.put("/api/drops", json={"auto_register": True, "registrar": "nope"}, headers=H).status_code == 400
    assert "droplists" not in client.get("/api/settings", headers=H).json()


def test_second_level_endings_are_scored_not_dropped():
    from dropcatch.scoring.engine import split_domain
    assert split_domain("carworld.in.net") == ("carworld", "in.net")
    assert split_domain("shop.us.com") == ("shop", "us.com")
    res = ScoreService(DB(":memory:")).score_bulk(["carworld.in.net", "lawyer.com", "example.co.uk"], save=False)
    assert res["total"] == 3


@pytest.mark.asyncio
async def test_follow_up_asks_again_about_names_free_days_ago(db):
    from datetime import date, timedelta

    from dropcatch import history
    day = (date.today() - timedelta(days=5)).isoformat()
    history.record(db, "drops", [{"domain": d, "status": "available"} for d in ("caught.com", "stillfree.com", "down.com")], day)
    svc, _, _ = service(db, {"stillfree.com": Stage.AVAILABLE, "down.com": httpx.ConnectError("no answer")})
    assert await svc.follow_up() == 2  # a failed lookup is skipped, never counted
    got = {r["domain"]: r["status"] for r in db.q("SELECT domain, status FROM name_history WHERE source=?", (history.FOLLOWUP,))}
    assert got == {"caught.com": "taken", "stillfree.com": "available"}
    assert history.enrich(db, ["stillfree.com"])["stillfree.com"]["drop_days"] == 5


@pytest.mark.asyncio
@respx.mock
async def test_a_list_that_failed_is_tried_again_the_same_day(db):
    from datetime import timedelta
    svc, _, _ = service(db, {"lawyer.com": Stage.AVAILABLE})
    svc.save_config({"min_score": 0})
    respx.get(url__startswith="https://raw.githubusercontent.com").respond(200, text="domain\nlawyer.com\n")
    order = respx.get(DEFAULT_SOURCES[2]["url"]).respond(503)
    respx.get(url__startswith="https://pendingdelete.net").respond(200, text="domain,drop_utc,drop_local\n")
    now = datetime.now(timezone.utc)
    late = now.replace(hour=23)
    assert svc.due(late)
    await svc.run()
    st = db.setting("droplists_state")
    db.set_setting("droplists_state", {**st, "finished": now.replace(hour=22, minute=59, second=59).isoformat()})
    assert not svc.due(late.replace(minute=30))  # an hour has not passed
    db.set_setting("droplists_state", {**st, "finished": now.replace(hour=20).isoformat()})
    assert svc.due(late)
    order.respond(200, text=f"DOMAIN:EXPIRES_DATE\nCARLOANS.COM:{(now + timedelta(days=2)).date()}\n")
    await svc.run()
    assert svc.state()["tries"] == 2 and all(s["ok"] for s in svc.state()["sources"]) and not svc.due(late)


@pytest.mark.asyncio
async def test_importing_a_file_does_not_replace_the_daily_download(db):
    svc, _, _ = service(db, {})
    svc.save_config({"min_score": 0})
    await svc.run((b"Domain\nlawyer.com\n", "dropped", "export.csv"))
    assert svc.due(datetime.now(timezone.utc).replace(hour=23))


def test_older_settings_get_the_namebio_list_and_the_daily_run_once(tmp_path):
    def upgraded(name, **old):
        d = DB(tmp_path / name)
        d.set_setting("droplists", {"enabled": False, "sources": [dict(DEFAULT_SOURCES[0])], **old})
        return d, service(d, {})[0]
    d, svc = upgraded("a.db")
    assert svc.config()["enabled"] and [s["url"] for s in svc.config()["sources"]] == [DROPPED, *(s["url"] for s in DEFAULT_SOURCES[2:])]
    svc.save_config({"enabled": False, "sources": [dict(DEFAULT_SOURCES[0])]})  # your own choice afterwards is kept
    svc = service(d, {})[0]
    assert not svc.config()["enabled"] and len(svc.config()["sources"]) == 1
    assert not upgraded("b.db", auto_register=True)[1].config()["enabled"]  # never starts buying by itself


@pytest.mark.asyncio
@respx.mock
async def test_every_coming_deletion_day_keeps_its_own_best_names(db):
    from datetime import datetime, timedelta, timezone

    from dropcatch.namebio import DROP_ORDER_URL
    d1, d2 = ((datetime.now(timezone.utc) + timedelta(days=n)).date().isoformat() for n in (1, 3))
    respx.get(DROPPED).mock(return_value=httpx.Response(200, text="petcare.com\n"))
    respx.get(EXPIRING).mock(return_value=httpx.Response(200, text=""))
    respx.get(DROP_ORDER_URL).mock(return_value=httpx.Response(
        200, text=f"DOMAIN:EXPIRES_DATE\nLAWYER.COM:{d1}\nXQZTVB.COM:{d1}\nCARINSURANCE.COM:{d2}\nZZQXJKK.COM:{d2}\n"))
    svc, n, _ = service(db, {"petcare.com": Stage.AVAILABLE, "lawyer.com": Stage.PENDING_DELETE})
    svc.save_config({"min_score": 0, "top": 1, "check_top": 2, "watch_expiring": True, "watch_min": 0, "registrar": "a"})
    assert (await svc.run())["ok"]
    st = svc.state()
    rows = {r["domain"]: r for r in st["rows"]}
    assert set(rows) == {"petcare.com", "lawyer.com", "carinsurance.com"}  # the best one of each day
    assert (rows["lawyer.com"]["drop_day"], rows["carinsurance.com"]["drop_day"]) == (d1, d2)
    assert rows["carinsurance.com"]["drop_order"] == 1 and st["days"] == {d1: 2, d2: 2}
    assert rows["lawyer.com"]["checked"] and "checked" not in rows["carinsurance.com"]  # soonest first
    assert rows["carinsurance.com"]["status"] == "pending_delete"
    assert [w["domain"] for w in db.q("SELECT domain FROM watches")] == ["lawyer.com"]  # later days wait
    body = svc._email(st, svc.config())[1]
    assert body.index("lawyer.com") < body.index("carinsurance.com") and body.count("Dropping ") == 2


# ------------------------------------------------------------------------ NameBio's file, brought by hand
def order_file(*names, days=(1, 3)):
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    return ("DOMAIN:EXPIRES_DATE\r\n" + "".join(f"{n}:{(now + timedelta(days=d)).date()}\r\n" for d in days for n in names)).encode()


@pytest.mark.asyncio
@respx.mock
async def test_a_file_you_bring_stands_in_for_a_refused_download(db):
    from dropcatch.namebio import DROP_ORDER_URL
    respx.get(url__startswith="https://raw.githubusercontent.com").respond(200, text="domain\nlawyer.com\n")
    respx.get(url__startswith="https://pendingdelete.net").respond(200, text="domain,drop_utc,drop_local\n")
    order = respx.get(DROP_ORDER_URL).respond(429)
    svc, _, _ = service(db, {"lawyer.com": Stage.AVAILABLE})
    svc.save_config({"min_score": 0})
    await svc.run()
    bad = [s for s in svc.state()["sources"] if not s["ok"]]
    assert [s["bring"] for s in bad] == [True] and "429" in bad[0]["message"] and not svc.state()["brought"]
    got = await svc.bring(order_file("CARLOANS.COM", days=(2,)))
    assert got["names"] == 1 and len(got["days"]) == 1 and svc.state()["brought"]
    asked = order.call_count
    await svc.reread()
    st = svc.state()
    assert all(s["ok"] for s in st["sources"]) and order.call_count == asked  # NameBio is left alone for the day
    assert {"lawyer.com", "carloans.com"} <= {r["domain"] for r in st["rows"]}  # beside the other lists, not instead of them
    assert not svc.due(datetime.now(timezone.utc).replace(hour=23, minute=59))


@pytest.mark.asyncio
@respx.mock
async def test_the_file_you_bring_counts_for_one_day_and_the_next_download_replaces_it(tmp_path):
    from dropcatch.shelf import Shelf
    url = "https://example.test/order"
    route = respx.get(url).respond(200, content=b"new")
    s = Shelf(tmp_path / "lists")
    await s.give(url, b"mine")
    s = Shelf(tmp_path / "lists")  # also after a restart
    async with s.file(url, strict=True) as p:
        assert p.read_bytes() == b"mine" and not route.called
    s.have[url]["at"] -= 86400
    async with s.file(url, strict=True) as p:
        assert p.read_bytes() == b"new"
    assert not s.given(url) and len(list((tmp_path / "lists").iterdir())) == 2


@pytest.mark.asyncio
@respx.mock
async def test_when_every_list_fails_the_page_still_says_which(db):
    respx.route().respond(429)
    svc, _, _ = service(db, {})
    await svc.run()
    assert not svc.state()["ok"] and any(s["bring"] for s in svc.state()["sources"])


@pytest.mark.asyncio
async def test_a_file_brought_during_a_run_waits_for_its_end(db):
    import asyncio
    svc, _, _ = service(db, {})
    ran = []

    async def run():
        ran.append(svc.running)
    svc.run, svc.running = run, True
    tasks = [asyncio.create_task(svc.reread()) for _ in range(2)]
    await asyncio.sleep(0.1)
    assert not ran
    svc.running = False
    await asyncio.gather(*tasks)
    assert ran == [False]  # two files, one run


def test_only_namebios_file_is_taken_where_it_is_asked_for(client, monkeypatch):  # noqa: F811
    import base64
    ran = []

    async def run(self, imported=None):
        ran.append(imported)
    monkeypatch.setattr(DropListService, "run", run)
    login(client)

    def send(raw, **k):
        return client.post("/api/drops/import", json={"b64": base64.b64encode(raw).decode(), "filename": "x.csv", **k}, headers=H)
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("order.csv", order_file("LAWYER.COM"))
    for raw in (b"", b"<html>Too Many Requests</html>", b"Domain\nlawyer.com\n", b"PK\x03\x04broken", order_file("LAWYER.COM", days=(-2,))):
        assert send(raw, order=True).status_code == 400
    assert not ran
    for raw, k in ((order_file("LAWYER.COM"), {"order": True}), (packed.getvalue(), {"order": True}), (order_file("LAWYER.COM"), {"kind": "dropped"})):
        assert send(raw, **k).json()["names"] == 1 and ran.pop() is None
    client.put("/api/drops", json={"sources": [dict(DEFAULT_SOURCES[0])]}, headers=H)  # the list isn't among yours: a file like any other
    assert "days" not in send(order_file("LAWYER.COM")).json() and ran.pop()[1] == "expiring"
