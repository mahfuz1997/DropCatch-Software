"""A copy of the database every day, kept beside it and, if you name one, in a second folder on another disk.

A backup is a gzipped SQLite file: `dropcatch-20261222-040000.db.gz`. It holds everything, registrar keys included.
Restoring unpacks one next to the database and swaps it in the next time DropCatch starts, because the open database
can't be replaced under the running app. The database it replaces is kept.
"""
from __future__ import annotations

import asyncio
import contextlib
import gzip
import logging
import os
import re
import shutil
import sqlite3
from datetime import timedelta
from pathlib import Path

from .clock import utcnow
from .db import DB, now_iso, parse_dt

log = logging.getLogger("dropcatch.backup")

NAME = re.compile(r"dropcatch-\d{8}-\d{6}\.db\.gz")
PENDING = "restore-on-start.db"


def folder_of(db_path: str) -> Path:
    return Path(db_path).resolve().parent / "backups" / "daily"


def _good(path: Path) -> bool:
    """A readable DropCatch database?"""
    con = sqlite3.connect(path)
    try:
        return con.execute("PRAGMA quick_check").fetchone()[0] == "ok" and bool(
            con.execute("SELECT 1 FROM sqlite_master WHERE name='settings'").fetchone())
    except sqlite3.DatabaseError:
        return False
    finally:
        con.close()


def apply_pending(db_path: str) -> str | None:
    """Called before the database is opened: put a restored backup in place. Returns where the old database went."""
    path = Path(db_path).resolve()
    new = path.parent / PENDING
    if db_path == ":memory:" or not new.exists():
        return None
    if not _good(new):
        log.error("the backup to restore can't be read: carrying on with the current database")
        new.replace(new.with_suffix(".bad"))
        return None
    kept = ""
    if path.exists():
        con = sqlite3.connect(path)
        try:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")  # what the log still holds belongs to the old database
        except sqlite3.DatabaseError:
            pass  # damaged, which may be why it is being replaced
        finally:
            con.close()
        old = path.parent / "backups" / f"before-restore-{utcnow():%Y%m%d-%H%M%S}.db"
        old.parent.mkdir(exist_ok=True)
        path.replace(old)
        kept = str(old)
        for ext in ("-wal", "-shm"):
            Path(str(path) + ext).unlink(missing_ok=True)
    new.replace(path)
    log.info("restored a backup; the database it replaced is %s", kept or "gone")
    return kept


class Backups:
    def __init__(self, db: DB, busy=lambda: False):
        self.db, self.busy = db, busy
        self.memory = db.path == ":memory:"
        self.folder = None if self.memory else folder_of(db.path)
        self._lock = asyncio.Lock()

    def config(self) -> dict:
        return self.db.setting("backup")

    def check_folder(self, text: str) -> str:
        """The second folder as saved, or a ValueError that says what is wrong with it."""
        text = str(text or "").strip().strip('"')
        if not text:
            return ""
        p = Path(text).expanduser()
        if not p.is_absolute():
            raise ValueError("give the backup folder's full path, such as D:\\Backups")
        if not p.is_dir():
            raise ValueError(f"the folder {p} doesn't exist: create it first")
        if self.folder and p.resolve() == self.folder:
            raise ValueError("choose another folder: the first copy is already kept there")
        try:
            probe = p / ".dropcatch-test"
            probe.write_text("ok")
            probe.unlink()
        except OSError as e:
            raise ValueError(f"DropCatch can't write to {p}: {e.strerror or e}") from e
        return str(p)

    # ---------------------------------------------------------------- making one
    def _write(self) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        to = self.folder / f"dropcatch-{utcnow():%Y%m%d-%H%M%S}.db.gz"
        raw, part = to.with_suffix(".tmp"), to.with_suffix(".part")
        try:
            os.close(os.open(raw, os.O_CREAT | os.O_WRONLY, 0o600))  # holds registrar keys, so private from the start
            src, dst = sqlite3.connect(self.db.path), sqlite3.connect(raw)
            try:
                src.backup(dst)
                dst.execute("PRAGMA journal_mode=DELETE")
            finally:
                src.close()
                dst.close()
            if not _good(raw):
                raise RuntimeError("the copy could not be read back")
            with open(raw, "rb") as f, gzip.open(part, "wb", compresslevel=3) as g:
                shutil.copyfileobj(f, g, 1 << 20)
            os.chmod(part, 0o600)  # holds registrar keys
            part.replace(to)
        finally:
            for p in (raw, part, Path(f"{raw}-journal")):
                p.unlink(missing_ok=True)
        return to

    @staticmethod
    def _trim(folder: Path, keep: int) -> None:
        for old in sorted(p for p in folder.iterdir() if NAME.fullmatch(p.name))[:-keep]:
            old.unlink(missing_ok=True)

    def _make(self, cfg: dict) -> dict:
        keep = max(1, int(cfg.get("keep") or 14))
        made = self._write()
        self._trim(self.folder, keep)
        out = {"at": now_iso(), "ok": True, "size": made.stat().st_size, "name": made.name, "second": "", "message": ""}
        if cfg.get("folder"):
            try:
                second = Path(cfg["folder"])
                part = second / (made.name + ".part")
                shutil.copyfile(made, part)
                with contextlib.suppress(OSError):  # some disks and network folders know no permissions
                    os.chmod(part, 0o600)
                part.replace(second / made.name)
                self._trim(second, keep)
                out["second"] = str(second)
            except OSError as e:
                out.update(ok=False, message=f"the copy in {cfg['folder']} failed: {e.strerror or e}")
        return out

    async def make(self) -> dict:
        if self.memory:
            raise ValueError("there is no database file to back up")
        async with self._lock:
            old = self.db.setting("backup_state")
            try:
                st = await asyncio.to_thread(self._make, self.config())
            except Exception as e:  # noqa: BLE001 - told on the settings page, tried again in an hour
                log.exception("backup failed")
                st = {"at": now_iso(), "ok": False, "message": f"{e}"[:200]}
            st["last_ok"] = st["at"] if st["ok"] else old.get("last_ok")
            self.db.set_setting("backup_state", st)
            return st

    def due(self) -> bool:
        if self.memory or not self.config().get("enabled") or self.busy():
            return False
        st = self.db.setting("backup_state")
        at = parse_dt(st.get("at"))
        if not at:
            return True
        return utcnow() - at > timedelta(hours=1) and (not st.get("ok") or utcnow().date() != at.date())

    # ---------------------------------------------------------------- the list, and restoring
    def _places(self) -> list[tuple[str, Path]]:
        second = self.config().get("folder")
        return [(k, p) for k, p in (("main", self.folder), ("second", Path(second) if second else None)) if p and p.is_dir()]

    def files(self) -> list[dict]:
        out: dict[str, dict] = {}
        for place, folder in self._places():
            for p in folder.iterdir():
                if NAME.fullmatch(p.name) and p.name not in out:
                    d = p.name[10:25]
                    out[p.name] = {"name": p.name, "place": place, "size": p.stat().st_size,
                                   "at": f"{d[:4]}-{d[4:6]}-{d[6:8]}T{d[9:11]}:{d[11:13]}:{d[13:15]}+00:00"}
        return sorted(out.values(), key=lambda r: r["name"], reverse=True)

    def pending(self) -> bool:
        return not self.memory and (self.folder.parent.parent / PENDING).exists()

    def restore(self, name: str) -> None:
        """Unpack and check one; it takes effect at the next start."""
        if not NAME.fullmatch(name or ""):
            raise ValueError("not a DropCatch backup")
        src = next((f / name for _, f in self._places() if (f / name).exists()), None)
        if not src:
            raise ValueError("that backup is no longer there")
        root = self.folder.parent.parent
        part = root / (PENDING + ".part")
        try:
            with gzip.open(src, "rb") as g, open(part, "wb") as f:
                shutil.copyfileobj(g, f, 1 << 20)
            os.chmod(part, 0o600)
            if not _good(part):
                raise ValueError("this backup is damaged: choose another one")
            part.replace(root / PENDING)
        except (OSError, EOFError) as e:
            raise ValueError(f"this backup can't be read: {e}") from e
        finally:
            part.unlink(missing_ok=True)

    def cancel(self) -> None:
        if not self.memory:
            (self.folder.parent.parent / PENDING).unlink(missing_ok=True)

    def state(self) -> dict:
        cloud = os.environ.get("OneDrive") or ""
        return {**self.db.setting("backup_state"), "files": self.files(), "pending": self.pending(),
                "folder": str(self.folder or ""), "suggest": cloud if cloud and Path(cloud).is_dir() else ""}

    async def loop(self) -> None:
        await asyncio.sleep(60)
        while True:
            try:
                if self.due():
                    await self.make()
            except Exception:  # noqa: BLE001
                log.exception("backup loop failed")
            await asyncio.sleep(300)
