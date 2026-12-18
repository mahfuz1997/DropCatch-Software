import base64
import io
import zipfile

import pytest

from dropcatch.lifecycle import DomainState, Stage
from dropcatch.registrars import CAUGHT
from dropcatch.scoring import FACTORS, score_domain
from dropcatch.scoring import text as T
from dropcatch.scoring.engine import classify
from dropcatch.scoring.service import ScoreService, extract_domains, parse_metrics

from conftest import FakeReg
from test_jobs import watcher
from test_web import H, client, login  # noqa: F401 - fixture


def test_catalogue_has_over_100_parameters_with_unique_ids():
    assert len(FACTORS) >= 100
    assert len({f.id for f in FACTORS}) == len(FACTORS)
    for f in FACTORS:
        assert f.kind in ("auto", "lookup", "import", "manual") and f.description and f.source


def test_segmentation_and_typos():
    assert T.segment("carinsurance") == ("car", "insurance")
    assert T.segment("dallasroofing") == ("dallas", "roofing")
    assert T.segment("xqzt") is None
    assert T.near_word("insurace") == "insurance"
    assert T.pronounceability("kivo") > T.pronounceability("xqzt")


@pytest.mark.parametrize("name,kind", [
    ("8888", "numeric"), ("bdfh", "short"), ("cat", "word"), ("carinsurance", "words"),
    ("zorvex", "brandable"), ("best4u", "mixed"), ("xn--80ak6aa92e", "idn"),
])
def test_classify(name, kind):
    assert classify(name)[0] == kind


def test_good_names_beat_bad_names():
    s = {d: score_domain(d).score for d in [
        "lawyer.com", "carinsurance.com", "dallasroofing.com", "8888.com", "xqzt.com",
        "best-cheap-loans-online.info", "2day4u.biz", "fjkqwz.com", "lawyer.site"]}
    assert s["lawyer.com"] >= 85
    assert s["carinsurance.com"] >= 70 and s["dallasroofing.com"] >= 70
    assert s["lawyer.com"] > s["lawyer.site"]
    assert s["8888.com"] > s["xqzt.com"] > s["fjkqwz.com"]
    assert s["best-cheap-loans-online.info"] < 20 and s["2day4u.biz"] < 30


def test_trademarks_are_deal_breakers():
    for d in ["googleshop.com", "gooogle.com", "netflixdeals.com", "zillowa.com"]:
        r = score_domain(d)
        assert r.score <= 10 and r.verdict.startswith("Avoid"), d
    assert score_domain("nbaplayer.com").score <= 10           # short brand as a whole word
    assert score_domain("unbalanced.com").score > 10            # not inside another word


def test_weights_and_disabled_factors_change_the_score():
    base = score_domain("hyphen-name.com").score
    assert score_domain("hyphen-name.com", weights={"risk_hyphen": 0}).score > base
    assert score_domain("hyphen-name.com", enabled={"risk_hyphen": False}).score > base
    assert score_domain("hyphen-name.com", weights={"risk_hyphen": 2}).score < base


def test_market_data_only_adds_signals():
    off = score_domain("carinsurance.com")
    on = score_domain("carinsurance.com", metrics={"search_volume": 20000, "cpc": 20, "ref_domains": 150},
                      lookup={"age_years": 22, "taken_tlds": 6})
    assert off.offline_only and not on.offline_only
    assert on.score > off.score
    bad = score_domain("carinsurance.com", metrics={"blacklisted": 1, "spam_score": 50})
    assert bad.score < off.score


def test_extract_domains_from_text_csv_and_zip():
    text = "Domain,Drop date\ncarinsurance.com,2026-12-20\n\"LAWYER.COM\"\nwww.trybloom.io; readme.txt"
    assert extract_domains(text) == ["carinsurance.com", "lawyer.com", "trybloom.io"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("list.txt", "a1.com\nzorvex.net\n")
    assert extract_domains(buf.getvalue(), "drops.zip") == ["a1.com", "zorvex.net"]


def test_metric_headers_from_other_tools():
    m = parse_metrics("Domain;BL;Search Volume;CPC;WB;DR\nfoo.com;1,200;22000;$18.20;2001;35\n")
    assert m == {"foo.com": {"backlinks": 1200, "search_volume": 22000, "cpc": 18.2, "archive_year": 2001,
                             "authority": 35}}


def test_service_weights_persist_and_reset(db):
    svc = ScoreService(db)
    before = svc.score("hyphen-name.com").score
    svc.set_factor("risk_hyphen", weight=0)
    assert svc.score("hyphen-name.com").score > before
    assert next(f for f in svc.catalog()["factors"] if f["id"] == "risk_hyphen")["weight"] == 0
    svc.reset()
    assert svc.score("hyphen-name.com").score == before
    with pytest.raises(KeyError):
        svc.set_factor("nope", 1)


def test_service_bulk_list_is_sorted_and_saved(db):
    svc = ScoreService(db)
    rows = svc.score_list(["xqzt.com", "lawyer.com", "not a domain", "LAWYER.com"])
    assert [r["domain"] for r in rows] == ["lawyer.com", "xqzt.com"]
    assert svc.history()[0]["domain"] == "lawyer.com"
    assert svc.detail("lawyer.com")["breakdown"]["factors"]


class FakeScoreRdap:
    def __init__(self, taken):
        self.taken = taken

    async def lookup(self, domain):
        from datetime import datetime, timedelta, timezone
        st = DomainState(domain, Stage.ACTIVE if domain in self.taken else Stage.AVAILABLE)
        if domain in self.taken:
            st.registered = datetime.now(timezone.utc) - timedelta(days=365 * 21)
            st.nameservers = ["ns1.sedoparking.com"]
        return st


@pytest.mark.asyncio
async def test_deep_lookup_counts_taken_extensions(db):
    svc = ScoreService(db, FakeScoreRdap({"zorvex.io", "zorvex.com", "zorvex.net", "zorvex.org"}))
    s = await svc.deep("zorvex.io")
    look = svc.detail("zorvex.io")["lookup"]
    assert look["age_years"] >= 20 and look["taken_tlds"] == 3 and look["com_taken"] is True
    assert not s.offline_only
    assert any(f["id"] == "mkt_parked" for f in s.factors)


@pytest.mark.asyncio
async def test_watch_below_min_score_is_not_auto_registered(db):
    reg = FakeReg("a", [CAUGHT])
    w = watcher(db, reg, DomainState("fjkqwz-xq.info", Stage.AVAILABLE))
    w.add(["fjkqwz-xq.info"], 15, "a", min_score=60)
    row = db.one("SELECT * FROM watches")
    assert row["score"] < 60
    await w.check(row["id"])
    row = db.one("SELECT * FROM watches")
    assert reg.calls == 0 and "below your minimum" in row["note"]


@pytest.mark.asyncio
async def test_global_gate_lets_good_names_through(db):
    reg = FakeReg("a", [CAUGHT])
    ScoreService(db).save_settings(gate=True, min_score=60)
    w = watcher(db, reg, DomainState("lawyer.com", Stage.AVAILABLE))
    w.add(["lawyer.com"], 15, "a")
    await w.check(db.one("SELECT id FROM watches")["id"])
    assert reg.calls == 1 and db.one("SELECT status FROM watches")["status"] == "secured"


def test_score_api(client):  # noqa: F811
    login(client)
    r = client.post("/api/score", json={"text": "lawyer.com\nxqzt.com"}, headers=H).json()
    assert r["total"] == 2 and r["rows"][0]["domain"] == "lawyer.com"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("d.csv", "domain\ncarinsurance.com\n")
    r = client.post("/api/score", json={"b64": base64.b64encode(buf.getvalue()).decode(), "filename": "d.zip"},
                    headers=H).json()
    assert r["rows"][0]["domain"] == "carinsurance.com"
    cat = client.get("/api/score/factors").json()
    assert len(cat["factors"]) >= 100
    assert client.put("/api/score/factors/risk_hyphen", json={"weight": 0.5}, headers=H).json()["ok"]
    assert client.put("/api/score/settings", json={"gate": True, "min_score": 70}, headers=H).json()["gate"]
    assert client.get("/api/score/domain/lawyer.com").json()["grade"] in ("A", "A+")
    assert client.post("/api/score/metrics", json={"text": "domain,cpc\nlawyer.com,30\n"}, headers=H).json() == {"imported": 1}


# Invented numbers, shaped like NameBio's keyword and extension stats files.
KW_CSV = """keyword,exact_sale_count,exact_price_sum,exact_price_avg,exact_price_max,exact_price_stddev,start_sale_count,start_price_sum,start_price_avg,start_price_max,start_price_stddev,end_sale_count,end_price_sum,end_price_avg,end_price_max,end_price_stddev,middle_sale_count,middle_price_sum,middle_price_avg,middle_price_max,middle_price_stddev
blue,2,0,3000,0,0,300,0,4000,0,0,40,0,2000,0,0,5,0,1000,0,0
star,1,0,2000,0,0,50,0,2500,0,0,120,0,3000,0,0,3,0,900,0,0
wait,0,0,0,0,0,0,0,0,0,0,1,0,3000,0,0,0,0,0,0,0
"""
TLD_CSV = """extension,all_sale_count,1y_sale_count,1y_price_avg,all_retail_price_avg,all_wholesale_price_avg
.com,900000,200000,1400,9000,700
.zz,3,1,100,100,100
"""


def test_sales_stats_import_and_scoring(db):
    svc = ScoreService(db)
    before = svc.score("bluestar.com").score
    assert svc.import_sales(KW_CSV) == {"kind": "keywords", "rows": 3}
    assert svc.import_sales(TLD_CSV) == {"kind": "extensions", "rows": 2}
    assert svc.sales_summary() == {"keywords": 3, "extensions": 2}
    good = svc.score("bluestar.com")
    assert good.score > before and not good.offline_only
    # keyword/extension sales start at weight 0 (no lift on real bids); at weight 1 they score as before
    assert any(f["id"] == "imp_keyword_sales" and f["points"] == 0 and f["note"] for f in good.factors)
    svc.set_factor("imp_keyword_sales", weight=1)
    svc.set_factor("imp_extension_sales", weight=1)
    good = svc.score("bluestar.com")
    assert any(f["id"] == "imp_keyword_sales" and f["points"] > 0 for f in good.factors)
    bad = svc.score("clothswait.com")
    assert any(f["id"] == "imp_keyword_sales" and f["points"] < 0 for f in bad.factors)
    assert any(f["id"] == "imp_extension_sales" and f["points"] < 0 for f in svc.score("bluestar.zz").factors)
    with pytest.raises(ValueError):
        svc.import_sales("foo,bar\n1,2\n")
    svc.clear_sales()
    svc.reset()
    assert svc.score("bluestar.com").score == before


def test_sales_stats_api(client):  # noqa: F811
    login(client)
    r = client.post("/api/score/sales", json={"b64": base64.b64encode(KW_CSV.encode()).decode()}, headers=H).json()
    assert r["kind"] == "keywords" and r["keywords"] == 3
    assert client.get("/api/score/settings").json()["sales"]["keywords"] == 3
    assert client.delete("/api/score/sales", headers=H).json()["keywords"] == 0


def test_sales_files_are_imported_on_start(tmp_path):
    from dropcatch.db import DB
    from dropcatch.scoring.sales import auto_import, sales_dirs
    (tmp_path / "sales").mkdir()
    (tmp_path / "sales" / "kw.csv").write_text(KW_CSV)
    (tmp_path / "sales" / "broken.csv").write_text("nothing,useful\n1,2\n")
    db = DB(tmp_path / "d.db")
    assert auto_import(db, sales_dirs(tmp_path / "d.db")) == ["kw.csv: 3 keywords"]
    assert auto_import(db, sales_dirs(tmp_path / "d.db")) == []          # unchanged: skipped
    assert ScoreService(db).sales_summary()["keywords"] == 3


def test_a_name_ending_on_and_or_for_is_not_a_phrase():
    # "interior and" is common on the web only inside longer phrases; 33 such names in GoDaddy's 1.1M list, no bids
    for d in ("interiorand.com", "giftsfor.com", "bookofthe.com"):
        ids = {f["id"]: f["points"] for f in score_domain(d).factors}
        assert "word_phrase" not in ids, d
    assert score_domain("interiorand.com").score < 60
    for d in ("login.com", "checkin.com", "addon.com", "goto.com", "carsandmore.com", "rockandroll.com"):
        assert score_domain(d).score >= 55, d  # real names ending on in/on/to, and "and" in the middle, keep their credit


def test_british_swear_words_are_penalised_but_split_real_words_are_not():
    from dropcatch.scoring.engine import score_domain
    for bad, clean in (("shitewear.com", "smartwear.com"), ("crapwear.com", "capwear.com"), ("arsewear.com", "artwear.com")):
        assert score_domain(bad).score + 15 < score_domain(clean).score, bad
    # "crappie" is a fish, "scrap" is scrap: the word splitter's crap + pie / polymers + crap are not swearing
    for d in ("crappie.com", "polymerscrap.com", "christmascrapper.com"):
        assert not any(f["id"] == "risk_profanity" for f in score_domain(d).factors), d
