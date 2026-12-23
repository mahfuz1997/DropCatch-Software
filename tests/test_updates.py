import hashlib
import io
import json
import os
import subprocess
import sys
import time
import zipfile
from datetime import timedelta

import httpx
import pytest
import respx
from conftest import NullNotifier

from dropcatch import __version__, updates
from dropcatch.clock import utcnow

posix = pytest.mark.skipif(os.name == "nt", reason="the stand-in programs are shell scripts")
GOOD = "#!/bin/sh\n[ -n \"$DROPCATCH_UPDATED\" ] && echo up > \"$DROPCATCH_UPDATED\"\necho new \"$@\" >> \"$(dirname \"$0\")/ran\"\nsleep 1\n"
OLD = "#!/bin/sh\necho old \"$@\" >> \"$(dirname \"$0\")/ran\"\n"


def release(pack=b"zip", tag="v99.1", digest=None, assets=True):
    a = {"name": "DropCatch-99.1-windows-portable.zip", "size": len(pack), "state": "uploaded",
         "digest": "sha256:" + (digest or hashlib.sha256(pack).hexdigest()),
         "browser_download_url": updates.DOWNLOADS + "v99.1/DropCatch-99.1-windows-portable.zip"}
    return {"tag_name": tag, "body": "Better", "html_url": "https://github.com/x", "assets": [a] if assets else []}


@pytest.fixture
def up(db, tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    u = updates.Updater(db, NullNotifier(), app=app)
    u.quit = lambda: None
    return u


def program(folder, text, lib):
    (folder / "_internal").mkdir(parents=True)
    (folder / "_internal" / "lib").write_text(lib)
    exe = folder / updates.exe_name()
    exe.write_text(text)
    exe.chmod(0o755)


def test_versions():
    v = updates.version_of
    assert v("v0.10.0") > v("0.9.9") and v("1.0") == v("1.0.0") and v("nightly") == ()


@respx.mock
async def test_new_release_is_offered_and_told_once(up):
    respx.get(updates.LATEST).respond(json=release())
    st = await up.check()
    await up.check()
    assert st["ready"] and st["latest"] == "99.1" and st["current"] == __version__
    assert len(up.notifier.sent) == 1


@respx.mock
async def test_not_offered_while_its_build_is_still_running_or_when_not_newer(up):
    respx.get(updates.LATEST).respond(json=release(assets=False))
    st = await up.check()
    assert st["available"] and not st["ready"] and not up.notifier.sent
    respx.get(updates.LATEST).respond(json={**release(), "tag_name": "v" + __version__})
    st = await up.check()
    assert not st["available"] and not st["ready"]


@respx.mock
@pytest.mark.parametrize("status", [403, 429])
async def test_github_limit_reached_asks_the_website(up, status):
    respx.get(updates.LATEST).respond(status)
    page = respx.head(updates.PAGE).respond(302, headers={"Location": f"https://github.com/x/releases/tag/v{__version__}"})
    st = await up.check()
    assert st["ok"] and not st["available"] and st["message"] == ""
    page.respond(302, headers={"Location": "https://github.com/x/releases/tag/v99.1"})
    facts = respx.get(updates.DOWNLOADS + "v99.1/DropCatch-99.1-windows-portable.zip.json").respond(404)
    st = await up.check()
    assert st["available"] and not st["ready"]  # still being built
    facts.respond(json={"size": 3, "sha256": "ab" * 32})
    st = await up.check()
    assert st["ready"] and st["asset"] == {"url": updates.DOWNLOADS + "v99.1/DropCatch-99.1-windows-portable.zip", "size": 3, "sha256": "ab" * 32}
    page.respond(200)
    st = await up.check()
    assert not st["ok"] and "http" not in st["message"].lower()


@respx.mock
async def test_github_unreachable(up):
    respx.get(updates.LATEST).mock(side_effect=httpx.ConnectError("no"))
    st = await up.check()
    assert st["ok"] is False and not st["ready"]


@respx.mock
async def test_an_asset_from_anywhere_else_is_ignored(up):
    r = release()
    r["assets"][0]["browser_download_url"] = "https://example.com/x.zip"
    respx.get(updates.LATEST).respond(json=r)
    assert not (await up.check())["ready"]


@respx.mock
@pytest.mark.parametrize("change", ["digest", "size"])
async def test_damaged_download_is_refused_and_the_app_stays_open(up, change):
    closed = []
    up.quit = lambda: closed.append(1)
    rel = release(b"x" * 1000, digest="0" * 64 if change == "digest" else None)
    respx.get(updates.LATEST).respond(json=rel)
    respx.get(rel["assets"][0]["browser_download_url"]).respond(content=b"x" * (1000 if change == "digest" else 1500))
    await up.check()
    up.start()
    await up._task
    assert up.phase == "idle" and "checksum" in up.error and not closed


@respx.mock
async def test_never_in_the_middle_of_a_catch(up, db):
    respx.get(updates.LATEST).respond(json=release())
    await up.check()
    now = utcnow()
    db.x("INSERT INTO schedules(domain, start_at, end_at, registrar, interval_ms, status) VALUES (?,?,?,?,?,?)",
         ("a.com", (now + timedelta(minutes=5)).isoformat(), (now + timedelta(hours=1)).isoformat(), "x", 500, "armed"))
    with pytest.raises(ValueError, match="a.com"):
        up.start()
    db.x("DELETE FROM schedules")
    db.x("INSERT INTO races(domains, registrars, interval_ms, max_seconds, status, started_at) VALUES ('[]','[]',1,1,'running','')")
    with pytest.raises(ValueError, match="race"):
        up.start()


def test_copies_run_from_python_dont_update_themselves(db):
    assert "Python" in updates.Updater(db, NullNotifier()).cannot()


@posix
@respx.mock
async def test_the_whole_way(up, tmp_path, monkeypatch):
    """Download, check, unpack, helper, swap, restart; your own files stay."""
    program(up.app, OLD, "old")
    (up.app / "sales").mkdir()
    (up.app / "sales" / "k.csv").write_text("mine")
    new = tmp_path / "new"
    # as a helper this program runs the real code; as the app it says it is up
    program(new, f'#!/bin/sh\nif [ "$1" = --apply-update ]; then exec {sys.executable} -c "import sys; from dropcatch.updates '
                 f'import apply; sys.exit(apply(sys.argv[1]))" "$2"; fi\n' + GOOD.split("\n", 1)[1], "new")
    (new / "portable.txt").write_text("x")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in new.rglob("*"):
            if f.is_file():
                z.write(f, "DropCatch/" + f.relative_to(new).as_posix())
    rel = release(buf.getvalue())
    respx.get(updates.LATEST).respond(json=rel)
    respx.get(rel["assets"][0]["browser_download_url"]).respond(content=buf.getvalue())
    old = subprocess.Popen(["sleep", "60"])
    monkeypatch.setattr(updates.os, "getpid", lambda: old.pid)
    monkeypatch.setenv("PYTHONPATH", str(updates.Path(updates.__file__).parents[1]))

    def close():
        old.terminate()
        old.wait()
    up.quit = close
    await up.check()
    up.start()
    await up._task
    assert up.error == "" and up.phase == "restarting"
    end = time.time() + 20
    while not (up.data / updates.WORK / "result.json").exists() and time.time() < end:
        time.sleep(0.1)
    assert up.finished()["ok"] and up.state()["result"]["version"] == "99.1"
    assert (up.app / "_internal" / "lib").read_text() == "new"
    assert (up.app / "sales" / "k.csv").read_text() == "mine"
    assert not (up.app / "portable.txt").exists()  # or the app would look for its data somewhere else
    assert (up.app / "ran").read_text().startswith("new")
    assert not [p for p in up.app.iterdir() if p.suffix in (".old", ".new")]
    assert list((up.data / "backups").glob("*.db"))


def job(tmp_path, new_text, background=True):
    app, new, root = tmp_path / "app", tmp_path / "new", tmp_path / "data" / updates.WORK
    program(app, OLD, "old")
    program(new, new_text, "new")
    root.mkdir(parents=True)
    dead = subprocess.Popen(["true"])
    dead.wait()
    (root / "job.json").write_text(json.dumps({"app": str(app), "new": str(new), "pid": dead.pid, "version": "99.1",
                                               "from": "1.0", "background": background}))
    return app, root


@posix
def test_a_version_that_doesnt_start_is_undone(tmp_path):
    app, root = job(tmp_path, "#!/bin/sh\nexit 3\n")
    (root / "go").write_text("1")
    assert updates.apply(str(root / "job.json")) == 1
    assert (app / "_internal" / "lib").read_text() == "old" and (app / updates.exe_name()).read_text() == OLD
    time.sleep(0.3)
    assert (app / "ran").read_text() == "old --background\n"  # and it runs again
    r = json.loads((root / "result.json").read_text())
    assert r["failed"] and "put back" in r["message"]


@posix
def test_cancelled_changes_nothing(tmp_path):
    app, root = job(tmp_path, GOOD)
    (root / "cancel").write_text("1")
    assert updates.apply(str(root / "job.json")) == 1
    assert (app / "_internal" / "lib").read_text() == "old" and not (app / "_internal.new").exists()


def test_swap_is_all_or_nothing(tmp_path, monkeypatch):
    for n in ("a", "b"):
        (tmp_path / n).write_text("old")
        (tmp_path / f"{n}.new").write_text("new")
    real = updates._rename

    def rename(a, b, seconds=0):
        if a.name == "b" and b.name == "b.old":
            raise PermissionError("in use")
        real(a, b, 0)
    monkeypatch.setattr(updates, "_rename", rename)
    with pytest.raises(OSError):
        updates.swap(tmp_path, ["a", "b"])
    assert (tmp_path / "a").read_text() == "old" and (tmp_path / "b").read_text() == "old"
