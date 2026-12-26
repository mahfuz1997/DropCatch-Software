import random
import threading
import types

import pytest
from fastapi.testclient import TestClient

from dropcatch.scoring import bulk
from dropcatch.scoring.service import ScoreService

WORDS = ["solar", "pet", "care", "smart", "home", "blue", "star", "law", "car", "shop", "green", "cloud"]


def names(n, seed=3):
    rnd = random.Random(seed)
    out = {f"{rnd.choice(WORDS)}{rnd.choice(WORDS)}{i}.com" for i in range(n)}
    return sorted(out | {"carinsurance.com", "xqztvb.com", "lawyer.com"})


@pytest.fixture
def parallel(monkeypatch):
    monkeypatch.setattr(bulk, "PARALLEL_FROM", 10)
    monkeypatch.setattr(bulk, "BATCH", 40)
    monkeypatch.setenv("DROPCATCH_WORKERS", "2")


def test_parallel_matches_one_core(db, parallel, monkeypatch):
    svc = ScoreService(db)
    lst = names(300)
    multi = svc.score_bulk(lst, save=False, keep=None)
    monkeypatch.setenv("DROPCATCH_WORKERS", "1")
    single = svc.score_bulk(lst, save=False, keep=None)
    assert multi == single and multi["total"] == len(lst)
    assert {r["domain"] for r in multi["rows"][:2]} == {"carinsurance.com", "lawyer.com"}


def test_keep_min_score_and_grade_totals(db):
    svc = ScoreService(db)
    lst = names(200)
    full = svc.score_bulk(lst, save=False, keep=None)
    top = svc.score_bulk(lst, save=False, keep=10, min_score=0)
    assert top["rows"] == full["rows"][:10]
    assert sum(top["grades"].values()) == top["total"] == len(lst)
    good = svc.score_bulk(lst, save=False, keep=None, min_score=62)["rows"]
    assert good and all(r["score"] >= 62 for r in good)
    assert len(good) == sum(r["score"] >= 62 for r in full["rows"])


def test_big_lists_save_only_useful_names_and_rebuild_detail(db, monkeypatch):
    svc = ScoreService(db)
    monkeypatch.setattr(ScoreService, "BIG_LIST", 50)
    res = svc.score_bulk(names(100), keep=5)
    saved = db.q("SELECT domain, score, breakdown FROM domain_scores")
    assert saved and all(r["score"] >= ScoreService.SAVE_MIN and r["breakdown"] is None for r in saved)
    assert len(saved) < res["total"]
    assert svc.detail("carinsurance.com")["breakdown"]["factors"]


def test_broken_workers_fall_back_to_one_core(db, parallel, monkeypatch):
    class Broken:
        def __init__(self, *a, **k):
            raise OSError("no processes allowed")
    monkeypatch.setattr(bulk, "ProcessPoolExecutor", Broken)
    res = ScoreService(db).score_bulk(names(100), save=False, keep=None)
    assert res["total"] == 103 and res["rows"][0]["domain"] == "lawyer.com"


def test_extract_reads_only_the_domain_column_or_field():
    from dropcatch.scoring.service import extract_domains
    csv_text = "domain,link,description\nfoo.com,https://www.godaddy.com/x,like bar.net\nWWW.Baz.ORG,,\n"
    assert extract_domains(csv_text) == ["foo.com", "baz.org"]
    js = ('{"meta":{"title":"x"},"data":[{"domainName":"KOL.ORG","link":"https://www.godaddy.com/a",'
          '"description":"see x.com"},{"domainName":"b.io"}]}')
    assert extract_domains(js) == ["kol.org", "b.io"]
    assert extract_domains("Domain Name\tBids\nfoo.com\t3\n") == ["foo.com"]
    assert extract_domains("carinsurance.com\nsolar.net, petcare.io") == ["carinsurance.com", "solar.net", "petcare.io"]


def test_api_takes_two_million_names():
    from dropcatch.web import app
    assert app.MAX_SCORE_LIST == 2_000_000


@pytest.fixture
def fresh_pool():
    bulk.POOL.close()
    yield bulk.POOL
    bulk.POOL.close()


def test_workers_stay_ready_and_are_shared(db, parallel, fresh_pool):
    from concurrent.futures import ThreadPoolExecutor
    svc = ScoreService(db)
    svc.score_bulk(names(60), save=False, keep=None)
    pool = fresh_pool.pool
    assert pool is not None and fresh_pool.users == 0 and fresh_pool.timer
    with ThreadPoolExecutor(2) as ex:  # two lists at once use the same workers
        a, b = ex.map(lambda k: svc.score_bulk(names(200, seed=k), save=False, keep=None), (4, 5))
    assert fresh_pool.pool is pool and a["total"] and b["total"] and a != b
    fresh_pool.close()
    assert fresh_pool.pool is None


def test_ready_workers_follow_changed_settings(db, parallel, fresh_pool, monkeypatch):
    svc = ScoreService(db)
    lst = names(150)
    before = svc.score_bulk(lst, save=False, keep=None)
    svc.set_factor("len_chars", weight=0.0)
    after = svc.score_bulk(lst, save=False, keep=None)
    monkeypatch.setenv("DROPCATCH_WORKERS", "1")
    assert after == svc.score_bulk(lst, save=False, keep=None) != before


def test_a_failed_save_lets_the_workers_go(db, parallel, fresh_pool):
    def fail(rows):
        raise ValueError("disk full")
    with pytest.raises(ValueError):
        bulk.score_many(names(400), {}, {}, None, lambda p: ({}, {}), fail, None, 0)
    assert fresh_pool.users == 0
    assert bulk.score_many(names(100), {}, {}, None, lambda p: ({}, {}), lambda r: None, None, 0)["total"] == 103


def started():
    for t in threading.enumerate():
        if t.name == "workers":
            t.join(30)


def test_a_long_list_wakes_the_workers_before_it_is_read(db, parallel, fresh_pool):
    bulk.get_ready(bulk.LONG - 1)
    started()
    assert fresh_pool.pool is None  # a short list is scored without them
    bulk.get_ready(bulk.LONG)
    started()
    pool = fresh_pool.pool
    assert pool is not None and len(pool._processes) == 2
    assert fresh_pool.users == 0 and fresh_pool.timer  # they close again if no list comes
    assert ScoreService(db).score_bulk(names(100), save=False, keep=None)["total"] == 103
    assert fresh_pool.pool is pool


def test_one_core_needs_no_workers(fresh_pool, monkeypatch):
    monkeypatch.setenv("DROPCATCH_WORKERS", "1")
    bulk.get_ready(bulk.LONG)
    started()
    assert fresh_pool.pool is None


def test_a_failed_head_start_changes_nothing(db, parallel, fresh_pool, monkeypatch):
    class Dead:
        def __init__(self, *a, **k):
            pass

        def submit(self, *a):
            raise bulk.BrokenExecutor("a worker died")

        def shutdown(self, **k):
            pass
    with monkeypatch.context() as m:
        m.setattr(bulk, "ProcessPoolExecutor", Dead)
        bulk.get_ready(bulk.LONG)
        started()
    assert fresh_pool.pool is None and fresh_pool.users == 0
    assert ScoreService(db).score_bulk(names(100), save=False, keep=None)["total"] == 103 and fresh_pool.pool is not None


def test_every_way_a_long_list_comes_in_gives_the_head_start(db, tmp_path, monkeypatch):
    from test_feeds import godaddy_zip

    from dropcatch import droplists, feeds
    from dropcatch.web import app
    seen = []
    for where in (droplists, feeds, app):
        monkeypatch.setattr(where, "get_ready", seen.append)
    droplists.DropListService._parse(types.SimpleNamespace(times=None), b"foo.com\nbar.net\n")
    (f := tmp_path / "list.zip").write_bytes(godaddy_zip(["FOO.COM"]))
    feeds.read_metrics(str(f))
    client = TestClient(app.create_app(str(tmp_path / "x.db"), start_services=False), headers={"X-Requested-With": "dropcatch"})
    who = {"username": "admin", "password": "correct horse"}
    client.post("/api/auth/setup", json=who), client.post("/api/auth/login", json=who)
    assert client.post("/api/score", json={"text": "foo.com"}).json()["total"] == 1
    assert client.post("/api/score", json={"b64": "Zm9vLmNvbQ=="}).json()["total"] == 1
    assert seen == [16, f.stat().st_size, 7, 12]


def test_a_name_in_plain_form_is_known_at_a_look():
    from dropcatch.scoring.engine import proper
    for d in ("foo.com", "a.io", "1.com", "www.com", "co.uk", "foo.co.uk", "a--b.net", "-a.com", "a-.com", "-.com", f"{'x' * 63}.com", f"{'x' * 64}.com",
              "foo.c", "foo.c0m", "foo", ".com", "xn--p1ai.com", f"a.{'b' * 24}", f"a.{'b' * 25}", "Foo.COM", " foo.com", "foo_bar.com", "foo.com\n"):
        assert proper(d) == proper(f"{d.strip()}."), d  # with a dot at its end it is looked at with care
    assert proper("foo.com") == proper("https://www.Foo.com/shop") == "foo.com" and proper("a-.com") == ""


def test_word_lists_inside_a_name_match_a_plain_search():
    from dropcatch.scoring import industry, industry_lists as N, text as T
    look = T.Inside(N.CELEBRITIES, 6)
    for s in ("shoptaylorswiftnow", "carinsurance", "ab", "", *N.CELEBRITIES):
        plain = {w for w in N.CELEBRITIES if len(w) >= 6 and w in s}
        assert (look.first(s) in plain) if plain else look.first(s) is None
    assert industry._listed({"abc", "terrorgroup"}, T.Inside({"terrorgroup"}), ["abc"], "abcx") == "abc"
