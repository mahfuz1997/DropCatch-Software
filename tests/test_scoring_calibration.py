"""Calibration: names whose value investors broadly agree on must land in the right band.

These are judgement calls from the research in docs/domain-scoring.md, not sale prices.
If you retune weights and a line here fails, check the name's breakdown before changing the test.
"""
import pytest

from dropcatch.scoring import score_domain

PREMIUM = ["lawyer.com", "loans.com", "insurance.com", "hotels.com", "cars.com", "voice.com", "solar.com",
           "88.com", "777.com", "vpn.com", "seo.com"]
GOOD = ["carinsurance.com", "homeloans.com", "coffeeshop.com", "dogtraining.com", "petcare.com",
        "chicagolawyer.com", "dallasroofing.com", "phoenixplumber.com", "8848.com", "kivo.com",
        "mortgage.ai",  # one high-value word on .ai: these sell in five figures
        "bluebird.com"]  # one real word that people know and can see: many firms carry it
FAIR = ["pinkelephant.com", "trybloom.com", "getnova.com", "cloud-hosting.com",
        "solarpanels.net", "xqzt.com", "48291.com", "voice.io"]
POOR = ["zorvex.com", "clothswait.com", "yankedcomputing.com", "8848.net", "tinyfox.net",
        "dogwalker.org", "yogamat.co", "amazonshop.com", "their.xyz"]
AVOID = ["best-cheap-loans-online.info", "thebestwebsiteintheworld.com", "2day4u.biz", "fjkqwz.com", "mybestonlinestore2024.com", "kwikfotoz.net",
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


# Checked against bid rates in GoDaddy's expired-auction list of 17 December 2026.
def test_market_checked_orderings():
    s = lambda d: score_domain(d).score  # noqa: E731
    assert s("websit-e.com") < 45  # a hyphen splitting one word
    assert s("nmps.com") >= 62 and s("nmps.com") > s("nmps.net") + 15  # LLLL is a .com market
    assert s("13998.com") >= 62  # five-digit .com
    assert s("69v.com") >= 55  # any three-character .com
    assert s("helax.com") >= 50 and s("foundhishealth.com") < s("healthfound.com") + 5  # coined brand no longer sunk
    assert s("consultingandtax.com") < s("taxconsulting.com")
    assert s("smartmexicoinsurance.com") < s("mexicoinsurance.com")


def _ids(domain):
    return {f["id"]: f["points"] for f in score_domain(domain).factors}


@pytest.mark.parametrize("d", ["legalmale.com", "pestlook.com", "oralshop.com", "rentalhub.com", "vansale.com"])
def test_an_everyday_word_is_not_a_city(d):
    """Malé, Pest, Oral, Hub and Van are cities, but nobody reads these names as city + service."""
    got = _ids(d)
    assert "geo_city" not in got and "geo_service" not in got


def test_real_cities_still_count():
    assert _ids("phoenixplumber.com")["geo_service"] == 5
    assert _ids("seattlecooling.com")["geo_city"] > 0


def test_short_random_letters_in_com_lose_less():
    assert _ids("jhtgz.com")["risk_gibberish"] == -6
    assert _ids("sxxmjs.com")["risk_gibberish"] == -10
    assert _ids("jhtgz.net")["risk_gibberish"] == -15 and _ids("wgqeqokc.com")["risk_gibberish"] == -15
