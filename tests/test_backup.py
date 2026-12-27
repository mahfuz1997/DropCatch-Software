import gzip
import os
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from dropcatch import backup
from dropcatch.backup import Backups
from dropcatch.clock import utcnow
from dropcatch.db import DB


def cfg(db, **kw):
    db.set_setting("backup", {**db.setting("backup"), **kw})


async def test_a_backup_holds_everything_and_is_kept_twice(db, tmp_path):
    second = tmp_path / "other disk"
    second.mkdir()
    cfg(db, folder=str(second))
    db.save_account("porkbun", {"api_key": "k"})
    b = Backups(db)
    assert b.due()
    st = await b.make()
    assert st["ok"] and st["second"] == str(second) and not b.due()
    [f] = b.files()
    for folder in (b.folder, second):
        raw = tmp_path / "check.db"
        raw.write_bytes(gzip.decompress((folder / f["name"]).read_bytes()))
        assert sqlite3.connect(raw).execute("SELECT registrar FROM accounts").fetchall() == [("porkbun",)]
    assert not [p for p in b.folder.iterdir() if p.suffix != ".gz"]  # no leftovers


async def test_only_the_newest_are_kept_and_other_files_are_left_alone(db):
    b = Backups(db)
    cfg(db, keep=2)
    b.folder.mkdir(parents=True)
    for d in ("20260101", "20260102", "20260103"):
        (b.folder / f"dropcatch-{d}-040000.db.gz").write_bytes(b"x")
    (b.folder / "my notes.txt").write_text("keep")
    await b.make()
    names = sorted(p.name for p in b.folder.iterdir())
    assert len(names) == 3 and "my notes.txt" in names and "dropcatch-20260103-040000.db.gz" in names


async def test_when_the_second_folder_is_gone_the_first_copy_is_made_and_it_says_so(db, tmp_path):
    cfg(db, folder=str(tmp_path / "unplugged"))
    b = Backups(db)
    st = await b.make()
    assert not st["ok"] and "unplugged" in st["message"] and st["last_ok"] is None and len(b.files()) == 1
    db.set_setting("backup_state", {**st, "at": (utcnow() - timedelta(hours=2)).isoformat()})
    assert b.due()  # tried again


async def test_restore_swaps_the_database_at_the_next_start(tmp_path):
    path = tmp_path / "d.db"
    db = DB(path)
    db.set_setting("selling", {"email": "before@example.com"})
    b = Backups(db)
    name = (await b.make())["name"]
    db.set_setting("selling", {"email": "after@example.com"})
    b.restore(name)
    assert b.pending() and db.setting("selling")["email"] == "after@example.com"  # nothing changes yet
    db.close()
    old = backup.apply_pending(str(path))
    assert DB(path).setting("selling")["email"] == "before@example.com"
    assert DB(old).setting("selling")["email"] == "after@example.com"  # what it replaced is kept
    assert backup.apply_pending(str(path)) is None


async def test_a_damaged_backup_is_refused(db):
    b = Backups(db)
    name = (await b.make())["name"]
    (b.folder / name).write_bytes(gzip.compress(b"not a database at all" * 500))
    with pytest.raises(ValueError, match="damaged"):
        b.restore(name)
    (b.folder / name).write_bytes(b"junk")
    with pytest.raises(ValueError, match="can't be read"):
        b.restore(name)
    for bad in ("../../t.db", "", "x.db.gz"):
        with pytest.raises(ValueError):
            b.restore(bad)
    assert not b.pending()


def test_the_second_folder_must_exist_be_absolute_and_differ(db, tmp_path):
    b = Backups(db)
    b.folder.mkdir(parents=True)
    assert b.check_folder("") == "" and b.check_folder(f'"{tmp_path}"') == str(Path(tmp_path))
    for bad in ("backups", str(tmp_path / "none"), str(b.folder)):
        with pytest.raises(ValueError):
            b.check_folder(bad)


def test_no_backup_while_something_is_being_raced(db):
    assert not Backups(db, busy=lambda: True).due()


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such permissions")
async def test_no_copy_can_be_read_by_others_not_even_while_it_is_made(db, tmp_path, monkeypatch):
    second, seen = tmp_path / "other disk", []
    second.mkdir()
    cfg(db, folder=str(second))
    b, good = Backups(db), backup._good
    monkeypatch.setattr(backup, "_good", lambda p: seen.append(p.stat().st_mode & 0o777) or good(p))
    st = await b.make()
    assert st["ok"] and seen == [0o600]
    assert [(f / st["name"]).stat().st_mode & 0o777 for f in (b.folder, second)] == [0o600, 0o600]
