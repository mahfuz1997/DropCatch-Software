"""The ready-made word tables (scoring/ready.py): the same as worked out here and now, whatever happens to their file."""
import os
import subprocess
import sys

import pytest

from dropcatch.scoring import ready


@pytest.fixture
def made(monkeypatch, tmp_path):
    """A few tables of its own, in a folder of its own. made: which of them were worked out."""
    monkeypatch.setattr(ready, "ALL", {})
    monkeypatch.setenv(ready.PLACE, "")
    monkeypatch.setattr(ready, "_version", lambda: "one")
    ready._contents.cache_clear()
    ready.use(tmp_path)
    yield Made()
    ready._contents.cache_clear()


class Made(list):
    def tables(self) -> dict:
        """As in a new process: nothing read or worked out yet."""
        ready.ALL.clear()
        ready._contents.cache_clear()
        what = {"long": lambda: {f"w{i}": i / 7 for i in range(50_000)}, "pairs": lambda: ({"a": (1, "x")}, -3.5),
                "set": lambda: frozenset("abc"), "bytes": lambda: bytes(300_000), "none": dict, "deep": lambda: {"de": {"haus": 5.5}, "fr": {}}}

        def one(name, make):
            def work():
                self.append(name)
                return make()
            return ready.table(work, name)
        return {n: one(n, m) for n, m in what.items()}

    def read(self) -> dict:
        return {n: get() for n, get in self.tables().items()}


def file(folder):
    found = sorted(p.name for p in folder.iterdir())
    assert len(found) == 1, found
    return folder / found[0]


def test_tables_are_worked_out_once_and_read_from_then_on(made, tmp_path):
    first = made.read()
    assert sorted(made) == sorted(first) and not list(tmp_path.iterdir())  # reading alone writes nothing
    ready.save()
    assert file(tmp_path).name == "tables-one.bin"
    made.clear()
    again = made.read()
    assert again == first and not made
    assert [type(v) for v in again.values()] == [type(v) for v in first.values()] and list(again["long"]) == list(first["long"])


def test_long_tables_come_in_parts(made, tmp_path):
    made.read()
    ready.save()
    parts = ready._contents(str(file(tmp_path)))["long"]
    assert len(parts) > 5 and max(n for _, n, _ in parts) < 2 * ready.PART  # a race in between never waits for the whole table


def test_a_good_file_is_left_alone(made, tmp_path):
    made.read()
    ready.save()
    before = file(tmp_path).stat().st_mtime_ns
    made.read()
    ready.save()
    assert file(tmp_path).stat().st_mtime_ns == before


@pytest.mark.parametrize("harm", ["cut short", "one letter", "the end", "empty", "text"])
def test_a_damaged_file_costs_only_time(made, tmp_path, harm):
    first = made.read()
    ready.save()
    f, b = file(tmp_path), bytearray(file(tmp_path).read_bytes())
    at = ready._contents(str(f))["long"][3][0]
    if harm == "one letter":
        b[at + 50] ^= 1
    f.write_bytes({"cut short": b[:len(b) // 2], "one letter": b, "the end": b[:-30] + b"x" + b[-29:], "empty": b"", "text": b"hello " * 50}[harm])
    made.clear()
    assert made.read() == first and "long" in made
    ready.save()
    made.clear()
    assert made.read() == first and not made


def test_another_version_makes_its_own_file(made, tmp_path, monkeypatch):
    made.read()
    ready.save()
    (tmp_path / "tables-crash.new").write_bytes(b"half")
    (tmp_path / "dropcatch.db").write_bytes(b"yours")
    (tmp_path / "tables-mine.txt").write_bytes(b"yours too")
    monkeypatch.setattr(ready, "_version", lambda: "two")
    ready.use(tmp_path)
    made.clear()
    made.read()
    assert made  # not read from the old one
    ready.save()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["dropcatch.db", "tables-mine.txt", "tables-two.bin"]


def test_a_folder_nobody_can_write_to(made, tmp_path):
    ready.use(tmp_path / "gone")
    first = made.read()
    ready.save()
    assert made.read() == first and not list(tmp_path.iterdir())


def test_only_what_can_be_written_down(made, tmp_path):
    made.tables()
    ready.table(lambda: {"a": object()}, "odd")
    ready.save()  # says so in the log, and leaves nothing half-done behind
    assert not list(tmp_path.iterdir())


def test_the_version_is_that_of_the_program_and_its_words(monkeypatch):
    a = ready._version()
    assert a == ready._version() and len(a) == 16
    monkeypatch.setattr("dropcatch.__version__", "0.0.1")
    assert ready._version() != a


SAME = """
import sys, os
from dropcatch.scoring import ready
from dropcatch.scoring.service import load_tables
ready.use(sys.argv[1])
load_tables()
assert os.listdir(sys.argv[1]) == []
ready.save()
fresh = {n: get() for n, get in ready.ALL.items()}
assert all(get.cache_info().misses == 1 for get in ready.ALL.values())
ready._contents.cache_clear()
def shape(x):
    if isinstance(x, dict): return {k: shape(v) for k, v in x.items()}
    return sorted(x) if isinstance(x, tuple) and all(isinstance(v, str) for v in x) else x  # the order of a set is any order
for n, t in fresh.items():
    again = ready._read(n)
    assert again is not None and type(again) is type(t) and shape(again) == shape(t), n
print(len(fresh))
"""
USED = """
import sys
from dropcatch.scoring import ready
from dropcatch.scoring.service import load_tables
ready.use(sys.argv[1])
real, missing = ready._read, []
def read(name):
    t = real(name)
    if t is None: missing.append(name)
    return t
ready._read = read
load_tables()
print(missing)
"""


def test_every_real_table_is_the_same_read_back(tmp_path):
    def run(code):
        r = subprocess.run([sys.executable, "-c", code, str(tmp_path)], capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__)))
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()
    assert int(run(SAME)) > 30
    assert file(tmp_path).stat().st_size < 40e6
    assert run(USED) == "[]"


def test_worker_processes_look_in_the_same_place(monkeypatch, tmp_path):
    from dropcatch.scoring import bulk
    monkeypatch.setenv(ready.PLACE, "")
    monkeypatch.setenv("DROPCATCH_WORKERS", "2")
    ready.use(tmp_path)
    bulk.POOL.close()
    try:
        assert bulk.in_worker(os.getenv, ready.PLACE) == os.environ[ready.PLACE] == str(tmp_path / f"tables-{ready._version()}.bin")
    finally:
        bulk.POOL.close()
