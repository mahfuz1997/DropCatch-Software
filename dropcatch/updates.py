"""Updates from inside the app.

It asks GitHub for the newest release, downloads the Windows build, checks its size and SHA-256 against what GitHub
lists, unpacks it beside your data, and starts the *new* DropCatch.exe as a helper (`--apply-update`). The helper gets
the new files ready while the app keeps running; only then does the app close. The helper swaps the files, starts the
new version, and waits until it answers. If it doesn't, the old version is put back and started again.

Your data, the `sales` folder, `portable.txt` and the shortcuts are left alone, so it works the same for the
installer, the portable zip and a private installer. Anywhere else (Python, a VPS) it only says how to update.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from . import __version__
from .clock import utcnow
from .db import DB, now_iso, parse_dt

log = logging.getLogger("dropcatch.updates")

LATEST = "https://api.github.com/repos/mahfuz1997/DropCatch-Software/releases/latest"
PAGE = "https://github.com/mahfuz1997/DropCatch-Software/releases/latest"  # leads to the newest release's own page
DOWNLOADS = "https://github.com/mahfuz1997/DropCatch-Software/releases/download/"
WORK = "dropcatch-update"  # a folder beside your data, used while updating and removed afterwards
EVERY = timedelta(hours=6)
RETRY = timedelta(minutes=20)  # GitHub unreachable, or the build of a new release isn't finished
MAX_BYTES = 500 * 1024 * 1024
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall" "\\"
UNINSTALL_KEYS = ("{6B0E8F2A-4C1D-4F7B-9A57-3D2C1E8B5A90}_is1", "DropCatch-Private")
KEEP = ("portable.txt", "data", "sales")  # never replaced: they decide where your data lives, or are yours
START_WAIT = 180


def version_of(text: str) -> tuple[int, ...]:
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", str(text).strip())
    if not m:
        return ()
    v = [int(x) for x in m[1].split(".")]
    while len(v) > 1 and v[-1] == 0:
        v.pop()
    return tuple(v)


def exe_name() -> str:
    return "DropCatch.exe" if os.name == "nt" else "DropCatch"


class Updater:
    def __init__(self, db: DB, notifier, data: Path | None = None, app: Path | None = None):
        self.db, self.notifier = db, notifier
        self.data = data or (Path(db.path).resolve().parent if getattr(db, "path", ":memory:") != ":memory:" else None)
        self.app = app or (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None)
        self.quit = None       # set by the desktop app: closes it
        self.phase = "idle"    # idle|downloading|preparing|restarting
        self.progress = 0.0
        self.error = ""

    # ---------------------------------------------------------------- what's new
    def state(self) -> dict:
        st = self.db.setting("update_state") or {}
        new = version_of(st.get("latest", "")) > version_of(__version__)
        return {**st, **self.db.setting("updates"), "current": __version__, "available": new, "phase": self.phase,
                "progress": round(self.progress, 3), "error": self.error, "blocked": self.cannot(),
                "ready": new and bool(st.get("asset"))}

    async def check(self) -> dict:
        st = dict(self.db.setting("update_state") or {})
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as c:
                r = await c.get(LATEST, headers={"Accept": "application/vnd.github+json", "User-Agent": "DropCatch"})
                if r.status_code in (403, 429):  # 60 questions an hour for everyone behind the same internet address
                    d = await self._from_the_page(c)
                else:
                    r.raise_for_status()
                    d = r.json()
            v = str(d.get("tag_name") or "").lstrip("v")
            if not version_of(v):
                raise ValueError("the newest release has no version number")
            asset = next(({"url": a["browser_download_url"], "size": a["size"], "sha256": a["digest"][7:].lower()}
                          for a in d.get("assets", []) if a.get("name") == f"DropCatch-{v}-windows-portable.zip"
                          and str(a.get("digest") or "").startswith("sha256:") and a.get("state", "uploaded") == "uploaded"
                          and str(a.get("browser_download_url")).startswith(DOWNLOADS)), None)
            st.update(ok=True, message="", latest=v, asset=asset, notes=str(d.get("body") or "")[:20_000],
                      page=str(d.get("html_url") or ""), published=d.get("published_at"), checked=now_iso())
        except Exception as e:  # noqa: BLE001 - shown in the app, tried again later
            log.info("update check: %s: %s", type(e).__name__, e)
            st.update(ok=False, message=self._why(e), checked=now_iso())
        self.db.set_setting("update_state", st)
        now = self.state()
        if now["ready"] and st.get("told") != st["latest"]:
            self.db.set_setting("update_state", {**st, "told": st["latest"]})
            await self.notifier.send("update", f"DropCatch {st['latest']} is available",
                                     f"You have {__version__}. Open DropCatch and press Update to install it.\n\n{st['notes']}")
        return self.state()

    @staticmethod
    async def _from_the_page(c: httpx.AsyncClient) -> dict:
        """The same facts from GitHub's website, which has no such limit: the newest version from where the "latest"
        link leads, the size and checksum from a small file the build puts beside the download."""
        r = await c.head(PAGE, headers={"User-Agent": "DropCatch"}, follow_redirects=False)
        tag = re.search(r"/releases/tag/(v?[\d.]+)$", r.headers.get("location", ""))
        if not tag:
            raise ValueError("GitHub is too busy to answer")
        v, d = tag[1].lstrip("v"), {"tag_name": tag[1], "html_url": r.headers["location"], "assets": []}
        if version_of(v) > version_of(__version__):
            zipped = f"DropCatch-{v}-windows-portable.zip"
            r = await c.get(f"{DOWNLOADS}{tag[1]}/{zipped}.json", headers={"User-Agent": "DropCatch"})
            if r.status_code != 404:  # 404: its build isn't finished yet
                r.raise_for_status()
                f = r.json()
                d["body"] = f.get("notes")
                d["assets"] = [{"name": zipped, "size": int(f["size"]), "digest": f"sha256:{f['sha256']}",
                                "browser_download_url": f"{DOWNLOADS}{tag[1]}/{zipped}"}]
        return d

    @staticmethod
    def _why(e: Exception) -> str:
        if isinstance(e, httpx.HTTPStatusError):
            return f"it answered with error {e.response.status_code}. DropCatch tries again by itself."
        if isinstance(e, httpx.TransportError):
            return "no connection. DropCatch tries again by itself."
        return str(e)[:200]

    # ---------------------------------------------------------------- may it be installed now?
    def cannot(self) -> str:
        """Why this copy can't update itself, or ''."""
        if self.app is None or self.quit is None:
            return "This copy runs from Python or on a server, so it is updated where it was installed."
        try:
            with tempfile.TemporaryFile(dir=self.app):
                pass
        except OSError:
            return "DropCatch is installed in a folder it may not change. Download the installer and run it once."
        return ""

    def busy(self, ahead: timedelta = timedelta(minutes=10)) -> str:
        """Why now is a bad moment: the app is closed for a few seconds while it updates."""
        now = utcnow()
        soon = (now + ahead).isoformat()
        if self.db.one("SELECT 1 FROM races WHERE status='running'"):
            return "a race is running"
        if self.db.setting("schedule_enabled"):
            if r := self.db.one("SELECT domain FROM schedules WHERE status IN ('queued','armed','running') "
                                "AND start_at <= ? AND end_at > ?", (soon, now.isoformat())):
                return f"the window for {r['domain']} is open or about to open"
        if self.db.setting("watch_enabled"):
            if r := self.db.one("SELECT domain FROM watches WHERE mode='auto' AND (status IN ('available','registering') OR "
                                "(status='pending_delete' AND estimated_drop BETWEEN ? AND ?))",
                                ((now - ahead).isoformat(), soon)):
                return f"{r['domain']} is dropping about now"
        return ""

    # ---------------------------------------------------------------- download and hand over
    def start(self, background: bool = False) -> None:
        st = self.state()
        why = self.cannot() or (self.busy() and f"Not now: {self.busy()}. Try again afterwards.")
        if why:
            raise ValueError(why)
        if self.phase != "idle":
            raise ValueError("the update is already running")
        if not st["ready"]:
            raise ValueError("there is no newer version ready to install")
        self.phase, self.progress, self.error = "downloading", 0.0, ""
        self._task = asyncio.create_task(self._install(st["latest"], st["asset"], background))

    async def _install(self, version: str, asset: dict, background: bool) -> None:
        try:
            root = self.data / WORK
            await asyncio.to_thread(shutil.rmtree, root, True)
            root.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(root).free < 6 * asset["size"]:
                raise ValueError("there isn't enough free disk space")
            pack = root / "update.zip"
            await self._download(asset, pack)
            self.phase = "preparing"
            new = await asyncio.to_thread(self._unpack, pack, root / f"{version}-{os.getpid()}")
            await asyncio.to_thread(self._backup, version)
            ready = root / "ready"
            helper = await asyncio.to_thread(self._helper, new, version, ready, background)
            for _ in range(600):  # copying the files beside the old ones; the app keeps working meanwhile
                if ready.exists():
                    break
                if helper.poll() is not None:
                    raise RuntimeError("the new version could not start")
                await asyncio.sleep(0.5)
            else:
                helper.kill()
                raise RuntimeError("preparing the new version took too long")
            if why := self.busy():
                (root / "cancel").write_text("1")
                raise RuntimeError(f"not installed: {why}")
            log.info("updating to %s: closing", version)
            self.phase = "restarting"
            (root / "go").write_text("1")
            await asyncio.sleep(1.5)  # let the page learn that a restart is coming
            self.quit()
        except Exception as e:  # noqa: BLE001 - the running version carries on
            log.exception("update failed")
            self.phase, self.error = "idle", str(e)[:300] or type(e).__name__

    async def _download(self, asset: dict, to: Path) -> None:
        size, digest, got = int(asset["size"]), hashlib.sha256(), 0
        if not asset["url"].startswith(DOWNLOADS) or not 0 < size <= MAX_BYTES:
            raise ValueError("the download isn't what was expected")
        async with httpx.AsyncClient(timeout=httpx.Timeout(30, read=60), follow_redirects=True) as c:
            async with c.stream("GET", asset["url"], headers={"User-Agent": "DropCatch"}) as r:
                r.raise_for_status()
                with open(to, "wb") as f:
                    async for chunk in r.aiter_bytes(1 << 18):
                        got += len(chunk)
                        if got > size:
                            break
                        digest.update(chunk)
                        f.write(chunk)
                        self.progress = got / size
        if got != size or digest.hexdigest() != asset["sha256"]:
            raise ValueError("the download is damaged (its checksum doesn't match GitHub's)")

    @staticmethod
    def _unpack(pack: Path, to: Path) -> Path:
        with zipfile.ZipFile(pack) as z:
            z.extractall(to)
        pack.unlink()
        new = to / "DropCatch"
        if not (new / exe_name()).is_file():
            raise ValueError("the download doesn't contain DropCatch")
        if os.name != "nt":
            (new / exe_name()).chmod(0o755)
        return new

    def _backup(self, version: str) -> None:
        folder = self.data / "backups"
        folder.mkdir(exist_ok=True)
        to = folder / f"dropcatch-{__version__}-before-{version}.db"
        src, dst = sqlite3.connect(self.db.path), sqlite3.connect(to)
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        for old in sorted(folder.glob("dropcatch-*-before-*.db"), key=lambda p: p.stat().st_mtime)[:-2]:
            old.unlink(missing_ok=True)

    def _helper(self, new: Path, version: str, ready: Path, background: bool) -> subprocess.Popen:
        job = ready.parent / "job.json"
        job.write_text(json.dumps({"app": str(self.app), "new": str(new), "pid": os.getpid(), "version": version,
                                   "from": __version__, "background": background}), encoding="utf-8")
        return launch(new / exe_name(), ["--apply-update", str(job)])

    # ---------------------------------------------------------------- after the restart
    def finished(self) -> dict | None:
        """What the last update did, told once by the app that starts after it."""
        f = self.data / WORK / "result.json" if self.data else None
        if not f or not f.exists():
            return None
        try:
            res = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            res = None
        f.unlink(missing_ok=True)
        if res:
            st = self.db.setting("update_state") or {}
            self.db.set_setting("update_state", {**st, "result": {**res, "at": now_iso()}})
        return res

    @staticmethod
    def _failed(st: dict) -> bool:
        """This version was tried here and didn't work: leave the next try to you."""
        r = st.get("result") or {}
        return bool(r.get("failed")) and r.get("version") == st.get("latest")

    def seen(self) -> None:
        st = self.db.setting("update_state") or {}
        if st.get("result"):
            self.db.set_setting("update_state", {**st, "result": {**st["result"], "seen": True}})

    async def loop(self) -> None:
        if self.app is None:  # a copy run from Python still hears about new versions, but daily is enough
            await asyncio.sleep(60)
        tried = float("-inf")
        while True:
            try:
                self.finished()
                if self.data and self.app and self.quit and self.phase == "idle" and not (self.data / WORK / "job.json").exists() \
                        and not (self.data / WORK / "result.json").exists():
                    await asyncio.to_thread(shutil.rmtree, self.data / WORK, True)
                cfg, st = self.db.setting("updates"), self.state()
                if cfg["check"]:
                    wait = EVERY if st.get("ok") and not (st["available"] and not st.get("asset")) else RETRY
                    last = parse_dt(st.get("checked"))
                    if not last or not timedelta(0) <= utcnow() - last < wait:
                        st = await self.check()
                    if cfg["auto"] and st["ready"] and self.phase == "idle" and not st["blocked"] \
                            and time.monotonic() - tried > EVERY.total_seconds() and not self._failed(st) \
                            and not self.busy(timedelta(hours=1)):
                        tried = time.monotonic()
                        self.start(background=True)
            except Exception:  # noqa: BLE001
                log.exception("update check failed")
            await asyncio.sleep(60)


# -------------------------------------------------------------------- the helper: runs from the new version's folder
def launch(exe: Path, args: list[str], env: dict | None = None) -> subprocess.Popen:
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0  # detached, own process group: outlives its starter
    return subprocess.Popen([str(exe), *args], cwd=str(Path(exe).parent), close_fds=True, creationflags=flags,
                            start_new_session=os.name != "nt", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1", **(env or {})})


def wait_for_exit(pid: int, seconds: float) -> bool:
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not h:
            return True
        try:
            return k.WaitForSingleObject(ctypes.c_void_p(h), int(seconds * 1000)) == 0
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except OSError:
            return True
        time.sleep(0.1)
    return False


def _remove(p: Path) -> None:
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p, ignore_errors=True)
    else:
        p.unlink(missing_ok=True)


def _rename(a: Path, b: Path, seconds: float = 45) -> None:
    """Windows refuses while a program (a scoring worker, a virus scanner) still has a file open: wait for it."""
    end = time.monotonic() + seconds
    while True:
        try:
            a.rename(b)
            return
        except OSError:
            if time.monotonic() > end:
                raise
            time.sleep(0.3)


def swap(app: Path, names: list[str]) -> None:
    """name.new becomes name, name becomes name.old. All of them, or none."""
    done: list[tuple[Path, Path]] = []
    try:
        for n in names:
            if (app / n).exists():
                _rename(app / n, app / f"{n}.old")
                done.append((app / f"{n}.old", app / n))
            _rename(app / f"{n}.new", app / n)
            done.append((app / n, app / f"{n}.new"))
    except OSError:
        for a, b in reversed(done):
            _rename(a, b)
        raise


def swap_back(app: Path, names: list[str]) -> None:
    for n in names:
        if (app / f"{n}.old").exists():
            _remove(app / f"{n}.new")
            if (app / n).exists():
                _rename(app / n, app / f"{n}.new")
            _rename(app / f"{n}.old", app / n)


def note_version(version: str) -> None:
    """The version Windows shows under Installed apps."""
    if os.name != "nt":
        return
    import winreg
    for key in UNINSTALL_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL + key, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, version)
                name = re.sub(r"\d+\.\d+(\.\d+)?", version, winreg.QueryValueEx(k, "DisplayName")[0])
                winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, name)
        except OSError:
            pass


def apply(job_file: str) -> int:
    """Runs in the new version, started by the old one. Returns 0 when the new version is up."""
    job_path = Path(job_file)
    root, job = job_path.parent, json.loads(job_path.read_text(encoding="utf-8"))
    app, new = Path(job["app"]), Path(job["new"])
    logf = open(root.parent / "update.log", "a", buffering=1, encoding="utf-8")  # noqa: SIM115

    def say(text: str) -> None:
        print(datetime.now().isoformat(timespec="seconds"), text, file=logf)

    def result(ok: bool, message: str = "") -> int:
        say(message or f"updated to {job['version']}")
        (root / "result.json").write_text(json.dumps({"ok": ok, "failed": not ok, "version": job["version"],
                                                      "from": job["from"], "message": message}), encoding="utf-8")
        job_path.unlink(missing_ok=True)
        return 0 if ok else 1

    say(f"updating {app} from {job['from']} to {job['version']}")
    names = sorted(p.name for p in new.iterdir() if p.name.lower() not in KEEP)
    try:
        for n in names:
            _remove(app / f"{n}.old")
            _remove(app / f"{n}.new")
            src = new / n
            shutil.copytree(src, app / f"{n}.new") if src.is_dir() else shutil.copy2(src, app / f"{n}.new")
        (root / "ready").write_text("1")
        for _ in range(600):
            if (root / "go").exists():
                break
            if (root / "cancel").exists():
                raise RuntimeError("cancelled")
            time.sleep(0.1)
        else:
            raise RuntimeError("the app didn't answer")
        if not wait_for_exit(int(job["pid"]), 60):
            raise RuntimeError("the old version didn't close")
    except Exception as e:  # noqa: BLE001 - nothing was changed; the old version still runs
        for n in names:
            _remove(app / f"{n}.new")
        return result(False, f"nothing was changed: {e}")

    args = ["--background"] if job["background"] else []
    exe = app / exe_name()
    try:
        swap(app, names)
    except OSError as e:
        launch(exe, args)
        return result(False, f"a file was in use ({e}), so version {job['from']} was kept")
    up = root / "up"
    p = launch(exe, args, {"DROPCATCH_UPDATED": str(up)})
    end = time.monotonic() + START_WAIT
    while time.monotonic() < end and not up.exists() and p.poll() is None:
        time.sleep(0.2)
    if not up.exists():
        if p.poll() is None:
            p.kill()
            p.wait(20)
        try:
            swap_back(app, names)
        finally:
            launch(exe, args)
        return result(False, f"version {job['version']} didn't start, so version {job['from']} was put back")
    note_version(job["version"])
    for n in names:
        _remove(app / f"{n}.old")
        _remove(app / f"{n}.new")
    return result(True)


def started() -> None:
    """Called by the desktop app once its console answers: tells the helper the new version works."""
    f = os.environ.pop("DROPCATCH_UPDATED", "")
    if f:
        try:
            Path(f).write_text(__version__)
        except OSError:
            log.exception("could not confirm the update")
