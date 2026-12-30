"""What was made faster still gives the same answers: searches in several processes, tables read from a file, lists sent only when they changed."""
import json
import os
import random
import time
from concurrent.futures.process import BrokenProcessPool

import pytest
from fastapi.testclient import TestClient

from dropcatch import feeds, geo
from dropcatch import words as W
from dropcatch.db import DB
from dropcatch.scoring import bulk, ready
from dropcatch.web.app import create_app
from dropcatch.whole import Filter
from tests.test_lists_once import gd_zip
from tests.test_whole import lists  # noqa: F401

HITS = ("austinplumber", "kuwaitdiving", "bluefox", "harbor", "funchalcarrental", "lantern", "caymanscubadiving", "nicecleaning")


def names(n):
    r = random.Random(4)
    return [f"{r.choice(HITS)}.{r.choice(('com', 'net', 'org'))}" if i % 9 == 0 else f"x{r.randrange(10**9)}q.com" for i in range(n)]


@pytest.fixture(params=["places", "words"])
def finder(request, tmp_path):
    db = DB(tmp_path / "f.db")
    return geo.GeoService(db, *[None] * 5) if request.param == "places" else W.WordService(db, *[None] * 5)


@pytest.fixture
def three(monkeypatch):
    """Three processes, also for a short list. started: how often they were."""
    started, spread = [], bulk.spread
    monkeypatch.setattr(bulk, "workers", lambda: 3)
    monkeypatch.setattr(bulk, "spread", lambda *a: started.append(1) or spread(*a))
    shared = geo.GeoService._shared
    monkeypatch.setattr(geo.GeoService, "_shared", lambda self, work, size, *a: shared(self, work, 3 if size else 0, *a))
    return started


def alone(monkeypatch, work):
    with monkeypatch.context() as m:
        m.setattr(bulk, "workers", lambda: 1)
        return work()


def test_several_processes_find_what_one_finds(finder, three, tmp_path, monkeypatch):
    monkeypatch.setattr(feeds, "_PIECE", 4096)
    all_ = names(3000)
    p = tmp_path / "f.zip"
    p.write_bytes(gd_zip([{"domainName": d, "price": f"${i}", "auctionType": "BuyNow" if i % 5 == 0 else "Bid"} for i, d in enumerate(all_)]))
    look = lambda: finder._scan_file(str(p), "godaddy_auctions", "auction")  # noqa: E731
    seen, found = alone(monkeypatch, look)
    assert not three and seen == 3000 and found
    again = look()
    assert three and again == (seen, found) and list(again[1]) == list(found)
    items = {d: {"source": "drops", "n": i} for i, d in enumerate(all_)}
    one = alone(monkeypatch, lambda: finder._match_all(items))
    many = finder._match_all(items)
    assert len(three) == 2 and one and many == one and list(many) == list(one)


def test_a_search_goes_on_in_one_process_when_the_others_fail(finder, three, monkeypatch):
    items = {d: {"n": 1} for d in names(300)}
    want = alone(monkeypatch, lambda: finder._match_all(items))

    def fail(*a):
        raise BrokenProcessPool("gone")
    monkeypatch.setattr(bulk, "spread", fail)
    assert want and finder._match_all(items) == want


def test_every_piece_of_a_file_is_looked_at_by_exactly_one(tmp_path, monkeypatch):
    monkeypatch.setattr(feeds, "_PIECE", 700)
    p = tmp_path / "f.zip"
    p.write_bytes(gd_zip([{"domainName": f"n{i}.com"} for i in range(500)]))
    got = sorted((x for t in range(4) for x in feeds.share_of_hits(str(p), lambda d: d, t, 4)), key=lambda x: x[0])
    assert [x[0] for x in got] == list(range(len(got))) and len(got) > 4 and sum(x[1] for x in got) == 500
    assert [h for x in got for _, h in x[2]] == [f"n{i}.com" for i in range(500)]


@pytest.fixture
def place(tmp_path, monkeypatch):
    monkeypatch.setenv(ready.PLACE, str(tmp_path / "tables-one.bin"))
    ready._contents.cache_clear()
    yield tmp_path
    ready._contents.cache_clear()


def test_tables_of_one_search_have_a_file_of_their_own(place):
    made, what = [], {"en": {"harbor": (4.5, False)}, "de": {f"wort{i}": (i / 7, True) for i in range(30_000)}}

    def ask():
        ready._contents.cache_clear()  # as in a new process
        return ready.kept("words", lambda: made.append(1) or what)
    (place / "tables-one.bin").write_bytes(b"not ours")
    (place / "words-older.bin").write_bytes(b"an earlier version")
    (place / "words-busy.new").write_bytes(b"another process writes this")
    (place / "words-crash.new").write_bytes(b"left behind")
    os.utime(place / "words-crash.new", (time.time() - 9000,) * 2)
    assert ask() == what == ask() and made == [1]
    assert sorted(p.name for p in place.iterdir()) == ["tables-one.bin", "words-busy.new", "words-one.bin"]
    b = bytearray((place / "words-one.bin").read_bytes())
    b[len(b) // 3] ^= 255
    (place / "words-one.bin").write_bytes(b)
    assert ask() == what and made == [1, 1] and ask() == what and made == [1, 1]  # damaged: made anew, once


def test_without_a_place_the_tables_are_just_made(monkeypatch):
    monkeypatch.delenv(ready.PLACE, raising=False)
    assert ready.kept("words", lambda: {"en": {}}) == {"en": {}}


def test_a_list_the_window_has_already_is_not_sent_again(tmp_path):
    with TestClient(create_app(str(tmp_path / "w.db"), start_services=False)) as c:
        c.post("/api/auth/setup", json={"username": "admin", "password": "correct horse"})
        c.headers["x-requested-with"] = "dropcatch"
        path = "/api/shortlist"
        first = c.get(path)
        mark = first.headers["etag"]
        same = c.get(path, headers={"If-None-Match": mark})
        assert first.status_code == 200 and same.status_code == 304 and not same.content and same.headers["etag"] == mark
        assert c.get(path, headers={"If-None-Match": '"other"'}).content == first.content
        c.post("/api/shortlist", json={"domains": ["bluefox.com"]})
        new = c.get(path, headers={"If-None-Match": mark})
        assert new.status_code == 200 and new.headers["etag"] != mark and "bluefox.com" in new.text
        c.cookies.clear()
        assert c.get(path, headers={"If-None-Match": new.headers["etag"]}).status_code == 401  # signed out: never "you have it"


def test_the_days_kept_with_a_list_are_those_counted_from_it(lists):  # noqa: F811
    about = lists.about("godaddy_auctions")
    kept = lists.days("godaddy_auctions")
    lists._said.clear()
    old = {k: v for k, v in about.items() if k != "days"}  # as an earlier version made it
    lists.about = lambda key: old
    assert "days" in about and json.loads(json.dumps(lists.days("godaddy_auctions"))) == kept and Filter(old, 0).live != "1"
