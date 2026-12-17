import io
import zipfile
from datetime import datetime, timezone

import httpx
import pytest
import respx
from conftest import FakePool, FakeReg, NullNotifier
from test_web import H, client, login  # noqa: F401

from dropcatch.feeds import GODADDY_URL, FeedService, read_names, read_records
from dropcatch.jobs import Scheduler, Watcher
from dropcatch.scoring.service import ScoreService


def record(name, bids=0, price="$1", kind="Bid"):
    return ('{\r\n  "domainName": "%s",\r\n  "link": "https://www.godaddy.com/domain-auctions/x?isc=json_expiring",\r\n'
            '  "auctionType": "%s",\r\n  "auctionEndTime": "2026-12-18T18:00:00Z",\r\n  "price": "%s",\r\n'
            '  "numberOfBids": %d,\r\n  "domainAge": 12,\r\n  "valuation": "$1,200",\r\n  "isAdult": false,\r\n'
            '  "semrushTopReferringDomains": "a.com, b.net",\r\n  "semrushCpc": 0.0\r\n}\r\n') % (name, kind, price, bids)


def godaddy_zip(names):
    body = ('{\r\n"meta":\r\n{\r\n  "title": "Go Daddy Auctions"\r\n},\r\n"data": [\r\n'
            + ",".join(record(n, bids=i) for i, n in enumerate(names)) + "]\r\n}\r\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("all_expiring_auctions.json", body)
    return buf.getvalue()


NAMES = ["CARINSURANCE.COM", "LAWYER.COM", "XQZTVB.COM", "KOLCOACHINGACADEMY.ORG", "PETCARE.COM", "ZZQXJ-KK.NET"]


def test_stream_reader(tmp_path):
    p = tmp_path / "g.zip"
    p.write_bytes(godaddy_zip(NAMES))
    assert read_names(str(p)) == [n.lower() for n in NAMES]
    recs = list(read_records(str(p), {"lawyer.com"}))
    assert len(recs) == 1 and recs[0]["numberOfBids"] == 1 and recs[0]["price"] == "$1"
    assert recs[0]["valuation"] == "$1,200" and recs[0]["link"].startswith("https://")


def service(db, notifier=None):
    pool = FakePool([FakeReg("a")])
    n = notifier or NullNotifier()
    w = Watcher(db, pool, n, None, Scheduler(db, pool, n))
    return FeedService(db, ScoreService(db), w, n), n


def test_due_once_a_day_after_the_hour(db):
    feed, _ = service(db)
    feed.save_config({"enabled": True, "hour_utc": 6})
    assert not feed.due(datetime(2026, 12, 17, 5, 59, tzinfo=timezone.utc))
    assert feed.due(datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc))
    db.set_setting("feed_godaddy_state", {"ran_on": "2026-12-17"})
    assert not feed.due(datetime(2026, 12, 17, 23, 0, tzinfo=timezone.utc))
    assert feed.due(datetime(2026, 12, 18, 7, 0, tzinfo=timezone.utc))
    feed.save_config({"enabled": "false"})
    assert not feed.due(datetime(2026, 12, 18, 7, 0, tzinfo=timezone.utc))


@pytest.mark.asyncio
@respx.mock
async def test_run_scores_emails_and_watches(db):
    respx.get(GODADDY_URL).mock(return_value=httpx.Response(200, content=godaddy_zip(NAMES)))
    feed, n = service(db)
    feed.save_config({"min_score": 70, "top": 10, "auto_watch": True, "watch_registrar": "a"})
    assert (await feed.run())["ok"]
    st = feed.state()
    assert st["total"] == 6 and not st["running"]
    kept = [r["domain"] for r in st["rows"]]
    assert {"lawyer.com", "carinsurance.com", "petcare.com"} <= set(kept) and "xqztvb.com" not in kept
    lawyer = next(r for r in st["rows"] if r["domain"] == "lawyer.com")
    assert lawyer["bids"] == 1 and lawyer["auction"] == "Bid" and lawyer["value"] == "$1,200"
    assert st["watched"] == len(kept) and {w["domain"] for w in db.q("SELECT domain FROM watches")} == set(kept)
    assert n.sent and n.sent[0][0] == "daily_list" and "70+" in n.sent[0][1]
    memory = db.setting("feed_godaddy_bids")  # names with bids are remembered for the momentum signals
    assert memory["lawyer.com"][0] == 1 and "carinsurance.com" not in memory


@pytest.mark.asyncio
@respx.mock
async def test_failed_download_is_reported_and_keeps_old_results(db):
    feed, n = service(db)
    db.set_setting("feed_godaddy_state", {"rows": [{"domain": "old.com"}], "total": 9})
    respx.get(GODADDY_URL).mock(return_value=httpx.Response(503))
    res = await feed.run()
    st = feed.state()
    assert not res["ok"] and "503" in st["message"] and st["rows"] == [{"domain": "old.com"}]
    assert not n.sent


def test_feed_api(client):  # noqa: F811
    login(client)
    r = client.get("/api/feed", headers=H).json()
    assert r["config"]["enabled"] is False and r["config"]["min_score"] == 75
    assert client.put("/api/feed", json={"enabled": True, "hour_utc": 30, "top": 50}, headers=H).json()["hour_utc"] == 23
    assert client.put("/api/feed", json={"auto_watch": True, "watch_registrar": "nope"}, headers=H).status_code == 400
    assert "feed_godaddy" not in client.get("/api/settings", headers=H).json()
