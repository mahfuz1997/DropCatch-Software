"""Calibration: names whose value investors broadly agree on must land in the right band.

These are judgement calls from the research in docs/domain-scoring.md, not sale prices.
If you retune weights and a line here fails, check the name's breakdown before changing the test.
"""
import pytest

from dropcatch.scoring import score_domain

PREMIUM = ["lawyer.com", "loans.com", "insurance.com", "hotels.com", "cars.com", "voice.com", "solar.com",
           "88.com", "777.com", "vpn.com", "seo.com"]
GOOD = ["carinsurance.com", "homeloans.com", "coffeeshop.com", "dogtraining.com", "petcare.com",
        "chicagolawyer.com", "dallasroofing.com", "phoenixplumber.com", "8848.com"]
FAIR = ["trybloom.com", "getnova.com", "kivo.com", "mortgage.ai", "bluebird.com", "cloud-hosting.com",
        "solarpanels.net", "xqzt.com", "48291.com", "voice.io"]
POOR = ["zorvex.com", "pinkelephant.com", "clothswait.com", "yankedcomputing.com", "8848.net", "tinyfox.net",
        "dogwalker.org", "yogamat.co", "amazonshop.com", "their.xyz", "thebestwebsiteintheworld.com"]
AVOID = ["best-cheap-loans-online.info", "2day4u.biz", "fjkqwz.com", "mybestonlinestore2024.com", "kwikfotoz.net",
         "gooogle.com", "bestbuy.org", "buy-cheap-viagra-online.com", "insurace.com", "nftworld.xyz",
         "hireskindly.net", "qzxv7k3.net"]


@pytest.mark.parametrize("d", PREMIUM)
def test_premium_names_score_a_plus(d):
    assert score_domain(d).score >= 85, d


@pytest.mark.parametrize("d", GOOD)
def test_good_names_score_a(d):
    assert 75 <= score_domain(d).score, d


@pytest.mark.parametrize("d", FAIR)
def test_fair_names_score_b_or_c(d):
    assert 48 <= score_domain(d).score < 75, d


@pytest.mark.parametrize("d", POOR)
def test_poor_names_score_c_or_d(d):
    assert 25 <= score_domain(d).score < 55, d


@pytest.mark.parametrize("d", AVOID)
def test_bad_names_fail(d):
    assert score_domain(d).score < 35, d


def test_orderings_investors_agree_on():
    s = lambda d: score_domain(d).score  # noqa: E731
    assert s("insurance.com") > s("carinsurance.com") > s("clothswait.com")
    assert s("coffeeshop.com") > s("coffeeshop.net") > s("coffeeshop.xyz")
    assert s("8848.com") > s("8848.net")
    assert s("88.com") > s("4444.com")            # unlucky 4s
    assert s("lawyer.com") > s("lawyers.com")     # singular over plural
    assert s("voice.com") > s("their.com")        # a subject beats a grammar word
    assert s("pass.com") > s("passed.com")        # base form beats past tense
    assert s("dogtraining.com") > s("dog-training.com")
