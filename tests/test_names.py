from datetime import datetime, timedelta, timezone

import pytest
from conftest import FakePool, FakeReg, NullNotifier
from test_web import H, client, login  # noqa: F401

from dropcatch.jobs import Scheduler
from dropcatch.names import clean, normalize
from dropcatch.scoring.engine import score_domain


@pytest.mark.parametrize("raw,want", [
    ("WWW.Pet-Care.COM.", "pet-care.com"),
    ("https://www.solar.com/path?q=1", "solar.com"),
    ("example.com:8080", "example.com"),
    ("münchen.de", "xn--mnchen-3ya.de"),
    ("sub.example.co.uk", "sub.example.co.uk"),
    ("-lead.com", None), ("lead-.com", None), ("bad name.com", None), ("nodot", None),
    ("1.1.1.1", None), ("a..com", None), ("x" * 64 + ".com", None), ("", None),
])
def test_normalize(raw, want):
    assert normalize(raw) == want


def test_clean_dedupes_and_reports():
    assert clean(["A.com", "a.com", "", "bad name.com", "www.b.net"]) == (["a.com", "b.net"], ["bad name.com"])


def test_punycode_scores_like_unicode():
    assert score_domain("xn--mnchen-3ya.de").score == score_domain("münchen.de").score


def test_watch_api_normalizes_and_skips(client):  # noqa: F811
    login(client)
    r = client.post("/api/watches", json={"domains": ["WWW.Pet-Care.COM.", "-lead.com", "http://x.org/a"],
                                          "registrar": "dryrun"}, headers=H).json()
    assert r == {"added": 2, "skipped": ["-lead.com"]}
    assert sorted(w["domain"] for w in client.get("/api/watches", headers=H).json()) == ["pet-care.com", "x.org"]
    assert client.post("/api/watches", json={"domains": ["bad name.com"], "registrar": "dryrun"},
                       headers=H).status_code == 400


def test_race_and_schedule_reject_bad_names(client, db):  # noqa: F811
    login(client)
    r = client.post("/api/races", json={"domains": ["ok.com", "-bad.com"], "registrars": ["dryrun"]}, headers=H)
    assert r.status_code == 400 and "-bad.com" in r.text
    sch = Scheduler(db, FakePool([FakeReg("a")]), NullNotifier())
    now = datetime.now(timezone.utc)
    with pytest.raises(ValueError):
        sch.add("bad name.com", now, now + timedelta(minutes=1), 100, "a")
    sid = sch.add("WWW.Good.COM", now, now + timedelta(minutes=1), 100, "a")
    assert db.one("SELECT domain FROM schedules WHERE id=?", (sid,))["domain"] == "good.com"


def test_score_gate_is_on_by_default(db):
    from dropcatch.scoring.service import ScoreService
    assert db.setting("scoring")["gate"] is True
    assert ScoreService(db).threshold(None) == 95
