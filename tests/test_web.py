import re

import pytest
from fastapi.testclient import TestClient

from dropcatch.web.app import create_app

H = {"X-Requested-With": "dropcatch"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path / "w.db"), start_services=False)) as c:
        yield c


def login(c):
    r = c.post("/api/auth/setup", json={"username": "admin", "password": "correct horse"})
    assert r.status_code == 200


def test_first_run_setup_then_login(client):
    assert client.get("/api/auth/state").json()["setup_needed"] is True
    assert client.get("/api/summary").status_code == 401
    login(client)
    assert client.get("/api/summary").status_code == 200
    assert client.post("/api/auth/setup", json={"username": "x", "password": "another one"}).status_code == 403
    client.post("/api/auth/logout", headers=H)
    assert client.post("/api/auth/login", json={"username": "admin", "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin", "password": "correct horse"}).status_code == 200


def test_writes_need_csrf_header(client):
    login(client)
    assert client.put("/api/settings", json={"watch_enabled": False}).status_code == 403
    assert client.put("/api/settings", json={"watch_enabled": False}, headers=H).status_code == 200


@pytest.mark.parametrize("registrar,field", [("dynadot", "api_key"), ("godaddy", "pat")])
def test_secrets_are_masked_and_kept(client, registrar, field):
    login(client)
    r = client.put(f"/api/accounts/{registrar}", json={"config": {field: "SECRET"}}, headers=H)
    assert r.status_code == 200
    acct = client.get("/api/accounts").json()[0]
    assert acct["config"][field] == "••••••••"
    client.put(f"/api/accounts/{registrar}", json={"config": acct["config"], "enabled": False}, headers=H)
    from dropcatch.db import DB
    db = DB(client.app.state.svc.db.path)
    assert db.account(registrar)["config"][field] == "SECRET"


def test_missing_required_field(client):
    login(client)
    r = client.put("/api/accounts/spaceship", json={"config": {"api_key": "k"}}, headers=H)
    assert r.status_code == 400


def test_dryrun_race_end_to_end(client):
    login(client)
    r = client.post("/api/races", json={"domains": "a.com\nb.com\na.com", "registrars": ["dryrun"],
                                        "interval_ms": 50, "max_seconds": 5}, headers=H)
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    import time
    for _ in range(40):
        time.sleep(0.05)
        if client.get(f"/api/races/{rid}").json()["stats"]["sent"] >= 4:
            break
    race = client.get(f"/api/races/{rid}").json()
    assert race["domains"] == ["a.com", "b.com"] and race["stats"]["sent"] >= 4
    client.post(f"/api/races/{rid}/stop", headers=H)
    csv = client.get(f"/api/attempts/race/{rid}.csv")
    assert csv.status_code == 200 and csv.text.startswith("#,time_utc,domain")


def test_schedule_window_crossing_midnight(client):
    login(client)
    r = client.post("/api/schedules", json={"domain": "x.com", "date": "2027-01-05", "start": "23:58",
                                            "end": "00:10", "interval_ms": 300, "registrar": "dryrun"}, headers=H)
    assert r.status_code == 200, r.text
    s = client.get("/api/schedules").json()[0]
    assert s["start_at"].startswith("2027-01-05T23:58") and s["end_at"].startswith("2027-01-06T00:10")


def test_watch_and_price_endpoints(client):
    login(client)
    assert client.post("/api/watches", json={"domains": "a.com, b.net", "registrar": "dryrun"}, headers=H).json() == {"added": 2, "skipped": []}
    assert len(client.get("/api/watches").json()) == 2
    assert client.post("/api/prices", json={"domains": "c.com", "source": "sedo", "every_min": 1}, headers=H).json() == {"added": 1}
    assert client.get("/api/prices").json()[0]["every_min"] == 5  # floor
    assert {s["key"] for s in client.get("/api/price-sources").json()} >= {"sedo", "godaddy_auctions"}


def test_ui_served(client):
    page = client.get("/race")
    assert "DropCatch" in page.text and page.headers["cache-control"] == "no-cache"
    files = re.findall(r'(?:src|href)="(/static/[^"]+)"', page.text)
    assert any(f.endswith(".js") for f in files) and any(f.endswith(".css") for f in files)
    for f in [*files, "/static/favicon.ico", "/static/assets/licenses.md"]:  # the installer takes its icon from here
        assert client.get(f).status_code == 200, f


def test_attempts_numbered_per_run_and_sortable(client):
    login(client)
    db = client.app.state.svc.db
    for kind, ref in [("race", 1), ("race", 2), ("race", 1), ("race", 1)]:
        db.log_attempt(kind, ref, "a.com", "dryrun", "taken", "", 200, "x")
    newest = client.get("/api/attempts/race/1").json()["results"]
    oldest = client.get("/api/attempts/race/1?order=oldest").json()["results"]
    assert [r["n"] for r in newest] == [3, 2, 1]
    assert [r["n"] for r in oldest] == [1, 2, 3]
    assert [r["n"] for r in client.get("/api/attempts/race/2").json()["results"]] == [1]


def test_check_records_lookup_history(client):
    login(client)
    from datetime import datetime, timezone
    from dropcatch.lifecycle import DomainState, Stage

    async def fake(domain):
        return DomainState(domain=domain, stage=Stage.AVAILABLE, registrar="R", nameservers=["ns1.x.net"])
    client.app.state.svc.rdap.lookup_any = fake
    r = client.get("/api/check?domain=Free-One.com").json()
    assert r["stage"] == "available" and r["registrar"] == "R" and r["nameservers"] == ["ns1.x.net"]
    assert r["checked_at"] and datetime.fromisoformat(r["checked_at"]).tzinfo == timezone.utc
    client.get("/api/check?domain=free-one.com")
    h = client.get("/api/lookups").json()
    assert h["stats"] == {"lookups": 2, "available": 1, "dropping": 0}
    assert h["rows"][0]["domain"] == "free-one.com"
    assert client.delete("/api/lookups", headers=H).status_code == 200
    assert client.get("/api/lookups").json()["stats"]["lookups"] == 0
