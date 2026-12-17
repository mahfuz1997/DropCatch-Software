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
