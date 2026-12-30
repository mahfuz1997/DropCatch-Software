"""The word tables, ready-made in one file.

Scoring turns about thirty word lists from data/ into tables: a second and a half of work, in the app and again in each of
up to 16 worker processes. So the app puts the finished tables into a file in its data folder, once. From then on they are
read from there, in a fraction of the time. Without that file, or when another version of the program, other word lists or
another Python made it, or when it is damaged, the tables are worked out as before, and the app writes a new one.
"""
from __future__ import annotations

import hashlib
import logging
import marshal
import os
import sys
import tempfile
import time
import zlib
from functools import lru_cache, update_wrapper
from itertools import islice
from pathlib import Path
from typing import Callable, Iterable

log = logging.getLogger("dropcatch.scoring")
PLACE = "DROPCATCH_TABLES"  # where the file is, in the environment: worker processes start with a copy of that
MARK = b"DropCatch tables"
PART = 100_000              # bytes of a table read in one go, about a millisecond: in between, a race gets its turn
ALL: dict[str, Callable] = {}  # name -> the function that returns the table


def table(make: Callable, name: str = "") -> Callable:
    """For a function that works out a table of plain dicts, sets, lists, tuples, texts and numbers. Call it as often as you
    like: the table is read or worked out once."""
    name = name or f"{make.__module__.rpartition('scoring.')[2]}.{make.__name__}"

    @lru_cache(maxsize=None)
    def get():
        found = _read(name)
        return make() if found is None else found
    ALL[name] = get
    return update_wrapper(get, make)


def use(folder: Path) -> None:
    """Look for the file in this folder from now on, here and in the worker processes."""
    try:
        os.environ[PLACE] = str(Path(folder) / f"tables-{_version()}.bin")
    except OSError as e:  # then without it
        log.warning("cannot tell which word tables belong to this program: %s", e)


def _version() -> str:
    """Another one when the program, its word lists or Python change."""
    from .. import __version__
    here, frozen = Path(__file__).parent, getattr(sys, "frozen", False)
    code = [sys.executable, getattr(sys, "_pyinstaller_pyz", sys.executable)] if frozen else [*here.rglob("*.py"), here.parent / "geo_lists.py", here.parent / "words.py"]
    files = [(os.path.basename(p), (s := os.stat(p)).st_size, s.st_mtime_ns) for p in sorted(map(str, [*code, *(here / "data").iterdir()]))]
    return hashlib.sha256(repr((__version__, sys.version, files)).encode()).hexdigest()[:16]


@lru_cache(maxsize=4)
def _contents(path: str) -> dict[str, list[tuple[int, int, int]]]:
    """name -> (where, how long, checksum) of each part of the table. Empty: there is no file, or not a good one."""
    try:
        with open(path, "rb") as f:
            size = f.seek(-len(MARK) - 24, os.SEEK_END)
            end = f.read()
            at, n, check = (int.from_bytes(end[i:i + 8]) for i in (0, 8, 16))
            if end[24:] == MARK and at + n == size:
                f.seek(at)
                if zlib.crc32(b := f.read(n)) == check:
                    return marshal.loads(b)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, EOFError, TypeError):
        pass
    log.warning("the file with the word tables is damaged; it will be made again")
    return {}


def _read(name: str, path: str | None = None):
    """The table from the file, or None."""
    path = path or os.environ.get(PLACE)
    if not path or not (parts := _contents(path).get(name)):
        return None
    out = None
    try:
        with open(path, "rb", buffering=0) as f:
            for at, n, check in parts:
                f.seek(at)
                if zlib.crc32(b := f.read(n)) != check:
                    raise ValueError("wrong checksum")
                piece = marshal.loads(b)
                if out is None:
                    out = piece
                else:
                    out.update(piece)
        return out
    except (OSError, ValueError, EOFError, TypeError) as e:
        log.warning("could not read the word table %s: %s", name, e)
        _contents(path).clear()  # not from this file any more; save() makes a new one
        return None


def _parts(made):
    """A table in the form it is kept in: large ones in parts, which update() puts together again."""
    if type(made) is not dict or not made:
        yield marshal.dumps(made)
        return
    n, rows = 500, iter(made.items())
    while piece := dict(islice(rows, n)):
        yield (b := marshal.dumps(piece))
        n = min(20_000, max(20, n * PART // len(b)))


def load() -> None:
    for get in list(ALL.values()):
        get()


def save() -> None:
    """Write the file, unless there is a good one with every table."""
    path = os.environ.get(PLACE)
    if not path or ALL.keys() <= _contents(path).keys():
        return
    _write(path, "tables", ((name, get()) for name, get in list(ALL.items())))


def kept(name: str, make: Callable[[], dict[str, dict]]) -> dict[str, dict]:
    """Tables that only some work needs, in a file of their own beside the other one: whoever asks first makes that file."""
    place = os.environ.get(PLACE)
    if not place:
        return make()
    path = os.path.join(os.path.dirname(place), os.path.basename(place).replace("tables", name, 1))
    out = {k: _read(k, path) for k in list(_contents(path))}
    if not out or None in out.values():
        out = make()
        _write(path, name, out.items())
    return out


def _write(path: str, kind: str, tables: Iterable[tuple[str, object]]) -> None:
    folder, new = os.path.dirname(path), None
    try:
        fd, new = tempfile.mkstemp(prefix=f"{kind}-", suffix=".new", dir=folder)
        with os.fdopen(fd, "wb") as f:
            contents = {}
            for name, made in tables:
                contents[name] = parts = []
                for b in _parts(made):
                    parts.append((f.tell(), len(b), zlib.crc32(b)))
                    f.write(b)
            at, b = f.tell(), marshal.dumps(contents)
            f.write(b + b"".join(x.to_bytes(8) for x in (at, len(b), zlib.crc32(b))) + MARK)
            f.flush()
            os.fsync(f.fileno())
        os.replace(new, path)
        _contents.cache_clear()
    except (OSError, ValueError) as e:
        log.warning("could not keep the word tables in %s: %s", folder, e)
        if new:
            _forget(new)
        return
    for old in Path(folder).glob(f"{kind}-*.*"):  # those of earlier versions, and what a crash left behind
        if str(old) != path and old.suffix in (".bin", ".new") and (kind == "tables" or old.suffix == ".bin" or _old(old)):
            _forget(old)


def _old(path: Path) -> bool:
    """Another process may be writing the same tables right now."""
    try:
        return time.time() - path.stat().st_mtime > 3600
    except OSError:
        return False


def _forget(path) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass  # another program has it open: next time
