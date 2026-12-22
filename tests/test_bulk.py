import random

import pytest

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


def test_word_lists_inside_a_name_match_a_plain_search():
    from dropcatch.scoring import industry, industry_lists as N, text as T
    look = T.Inside(N.CELEBRITIES, 6)
    for s in ("shoptaylorswiftnow", "carinsurance", "ab", "", *N.CELEBRITIES):
        plain = {w for w in N.CELEBRITIES if len(w) >= 6 and w in s}
        assert (look.first(s) in plain) if plain else look.first(s) is None
    assert industry._listed({"abc", "terrorgroup"}, T.Inside({"terrorgroup"}), ["abc"], "abcx") == "abc"
