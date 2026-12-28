"""Tests for the VPS launcher. Run from the repository root:  python -m pytest deploy/vps"""
import os
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(__file__))
import vps_server  # noqa: E402

from dropcatch import auth  # noqa: E402
from dropcatch.db import DB  # noqa: E402
from dropcatch.web.app import create_app  # noqa: E402

H = {"X-Requested-With": "dropcatch"}


def guarded(tmp_path, admin=True):
    db = str(tmp_path / "v.db")
    if admin:
        auth.set_admin(DB(db), "admin", "correct horse")
    return TestClient(vps_server.VpsGuard(create_app(db, start_services=False), db), base_url="https://testserver")


def test_no_first_run_page_on_the_internet(tmp_path):
    with guarded(tmp_path, admin=False) as c:
        r = c.post("/api/auth/setup", json={"username": "admin", "password": "correct horse"})
        assert r.status_code == 403 and "vps_server.py admin" in r.json()["detail"]
        assert c.get("/api/auth/state").json()["setup_needed"] is True  # the app itself is unchanged


def test_https_cookie_headers_and_health(tmp_path):
    with guarded(tmp_path) as c:
        assert c.get("/healthz").json() == {"ok": True}
        r = c.post("/api/auth/login", json={"username": "admin", "password": "correct horse"})
        assert r.status_code == 200 and "secure" in r.headers["set-cookie"].lower()
        assert r.headers["x-frame-options"] == "DENY" and r.headers["cache-control"] == "no-store"
        assert c.get("/api/summary", headers=H).status_code == 200  # signed in through the wrapper


def test_password_guessing_is_slowed_down(tmp_path):
    with guarded(tmp_path) as c:
        for _ in range(5):
            assert c.post("/api/auth/login", json={"username": "admin", "password": "wrong!!!"}).status_code == 401
        r = c.post("/api/auth/login", json={"username": "admin", "password": "correct horse"})
        assert r.status_code == 429 and "try again" in r.json()["detail"]


def test_a_good_login_clears_the_count(tmp_path):
    with guarded(tmp_path) as c:
        for _ in range(4):
            c.post("/api/auth/login", json={"username": "admin", "password": "wrong!!!"})
        assert c.post("/api/auth/login", json={"username": "admin", "password": "correct horse"}).status_code == 200
        for _ in range(4):
            assert c.post("/api/auth/login", json={"username": "admin", "password": "wrong!!!"}).status_code == 401


def test_backup_keeps_the_newest(tmp_path):
    import time
    db = tmp_path / "live.db"
    DB(db).set_setting("telegram", {"bot_token": "", "chat_id": "7", "enabled": True})
    for _ in range(3):
        vps_server.main(["--db", str(db), "backup", str(tmp_path / "bk"), "--keep", "2"])
        time.sleep(1.1)
    files = sorted((tmp_path / "bk").iterdir())
    assert len(files) == 2 and DB(files[-1]).setting("telegram")["chat_id"] == "7"


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such permissions, and the server runs on Linux")
def test_backups_are_private(tmp_path):
    """They hold registrar keys. Copies made by an older version are put right as well."""
    db, folder = tmp_path / "live.db", tmp_path / "bk"
    DB(db).set_setting("telegram", {"bot_token": "", "chat_id": "7", "enabled": True})
    folder.mkdir()
    old, other = folder / "dropcatch-backup-20260101-031700.db", folder / "notes.txt"
    for f in (old, other):
        f.write_text("x")
        f.chmod(0o644)
    vps_server.main(["--db", str(db), "backup", str(folder), "--keep", "14"])
    made = [f for f in folder.glob("*.db") if f != old]
    assert len(made) == 1 and [f.stat().st_mode & 0o777 for f in (*made, old, other)] == [0o600, 0o600, 0o644]
