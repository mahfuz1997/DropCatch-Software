"""The investor parameters: word data, sales history, auction file numbers, SEO value and registry signals."""
from datetime import datetime, timezone

import pytest
from test_feeds import godaddy_zip

from dropcatch.feeds import read_metrics
from dropcatch.scoring import FACTORS, score_domain
from dropcatch.scoring import lexdata as X
from dropcatch.scoring.engine import SOFT_PILLARS
from dropcatch.scoring.factors import PILLARS
from dropcatch.scoring.sales import SalesStats
from dropcatch.scoring.service import ScoreService, auction_metrics, parse_metrics


def ids(s, prefix=""):
    return {f["id"]: f["points"] for f in s.factors if f["id"].startswith(prefix)}


def test_catalogue_counts_and_pillars():
    assert len(FACTORS) >= 260 and len({f.id for f in FACTORS}) == len(FACTORS)
    assert {"econ", "signals"} <= set(PILLARS)
    assert SOFT_PILLARS["econ"] < 0 and SOFT_PILLARS["signals"] < 0
    new = [f for f in FACTORS if f.id.split("_")[0] in ("sem", "snd", "str", "lang", "dem", "auc", "seo", "reg",
                                                         "sal", "eco", "pol")]
    assert len(new) >= 138
    for f in new:
        assert f.source and f.description and f.points


def test_bundled_word_data_loads():
    assert X.wn("coffee") and "n" in X.wn("coffee")[0]
    assert X.cmu()["coffee"]
    assert X.valence()["happy"] > 0
    assert X.foreign("de").get("haus", 0) > 3
    assert "merde" in X.bad_foreign()


@pytest.mark.parametrize("d,fid,sign", [
    ("paypallogin.com", "pol_brand_commerce", -1),
    ("irsrefund.com", "pol_authority", -1),
    ("worldcup2018.com", "sem_event", -1),
    ("coffeeshop.com", "sem_pos_pattern", 1),
    ("coffeeshop.com", "sem_concrete", 1),
])
def test_name_factors_fire(d, fid, sign):
    pts = ids(score_domain(d)).get(fid)
    assert pts is not None and pts * sign > 0, (d, fid, pts)


def test_brand_plus_login_is_a_deal_breaker():
    assert score_domain("paypallogin.com").score <= 10


def test_new_signals_never_fire_on_numbers_alone():
    s = score_domain("8848.com")
    assert not ids(s, "sem_") and not ids(s, "dem_")


# ------------------------------------------------------------------ sales history
KW = ("keyword,exact_sale_count,exact_price_avg,exact_price_max,exact_price_stddev,start_sale_count,start_price_avg,"
      "start_price_max,start_price_stddev,end_sale_count,end_price_avg,end_price_max,end_price_stddev,"
      "middle_sale_count,middle_price_avg,1y_sale_count,5y_sale_count\n"
      "coffee,40,9000,250000,20000,900,2600,120000,6000,300,1800,40000,3000,20,900,120,500\n"
      "shop,60,30000,900000,90000,700,2000,80000,5000,4000,2400,300000,7000,50,800,900,4000\n"
      "zorb,0,0,0,0,1,60,60,0,0,0,0,0,0,0,0,1\n")
TLD = ("extension,all_sale_count,1y_sale_count,1y_price_avg,1y_price_sum,5y_price_sum,3y_price_avg,3m_sale_count,"
       "all_retail_price_avg,all_wholesale_price_avg\n"
       ".com,900000,200000,1400,280000000,1200000000,1500,52000,9000,700\n"
       ".zz,300,10,100,1000,20000,90,1,100,100\n")


@pytest.fixture
def svc(db):
    s = ScoreService(db)
    s.import_sales(KW)
    s.import_sales(TLD)
    return s


def test_sales_v2_keeps_record_spread_and_trend(svc, db):
    st = SalesStats.load(db)
    assert st.kw4("shop", "end") == (4000, 2400, 300000, 7000)
    assert st.kw("shop", "end") == (4000, 2400)
    assert st.trend("coffee") == (120, 500)
    assert st.tld("com")["3y_price_avg"] == 1500 and st.tld("com")["n_1y"] == 200000


def test_sales_and_economics_factors(svc):
    s = svc.score("coffeeshop.com")
    sal = ids(s, "sal_")
    # these run and explain themselves but start at weight 0 (they didn't predict bids); weight 1 brings the points back
    assert sal["sal_depth"] == 0 and "sal_record" in sal and "sal_typical_price" in sal
    svc.set_factor("sal_depth", weight=1)
    assert ids(svc.score("coffeeshop.com"), "sal_")["sal_depth"] > 0
    assert svc.catalog()["factors"][[f.id for f in FACTORS].index("sal_record")]["weight"] == 0
    eco = {f["id"]: f for f in s.factors if f["id"].startswith("eco_")}
    assert {"eco_price", "eco_sell_through", "eco_ev_year", "eco_break_even"} <= set(eco)
    assert "$" in eco["eco_price"]["note"]
    lo, hi = SOFT_PILLARS["econ"], PILLARS["econ"][0]
    assert lo <= s.pillars["econ"]["points"] <= hi


def test_no_sales_words_is_a_warning_only_with_data(svc, db):
    assert ids(svc.score("zorbquix.com"), "sal_").get("sal_depth", 0) <= 0
    plain = score_domain("coffeeshop.com")
    assert not ids(plain, "sal_") and not ids(plain, "eco_price") and "econ" not in plain.pillars


def test_cooling_extension_is_flagged(svc):
    assert ids(svc.score("coffeeshop.zz"), "eco_tld_momentum").get("eco_tld_momentum", 0) < 0
    assert "eco_tld_momentum" not in ids(svc.score("coffeeshop.com"))


# ------------------------------------------------------------------ auction file numbers
def test_parse_metrics_reads_godaddy_columns():
    text = ("domainName,numberOfBids,price,auctionType,auctionEndTime,majesticTf,pageviews\n"
            "coffeeshop.com,7,$420,Bid,2099-01-01T18:00:00Z,22,150\n")
    m = parse_metrics(text)["coffeeshop.com"]
    assert m["bids"] == 7 and m["auction_price"] == 420 and m["auction_type"] == 1
    assert m["trust_flow"] == 22 and m["pageviews"] == 150 and m["hours_left"] > 0 and m["end_hour_utc"] == 18


def test_auction_metrics_converts_type_and_end():
    now = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    m = auction_metrics({"auction_type": "Buy Now", "auction_end": "2026-12-18T00:00:00Z"}, now)
    assert m == {"auction_type": 2, "hours_left": 12.0, "end_hour_utc": 0, "end_weekday": 4}
    assert auction_metrics({"auction_end": "not a date"}) == {}


def test_bids_raise_the_score():
    base = score_domain("coffeeshop.net")
    hot = score_domain("coffeeshop.net", metrics={"bids": 25, "auction_price": 900})
    assert hot.score > base.score and ids(hot, "auc_bids")["auc_bids"] > 0


def test_auction_file_metrics_and_bid_memory(tmp_path):
    p = tmp_path / "g.zip"
    p.write_bytes(godaddy_zip(["A.COM", "COFFEESHOP.NET", "C.ORG"]))
    m = read_metrics(str(p))
    assert m.names() == ["a.com", "coffeeshop.net", "c.org"]
    now = datetime(2026, 12, 17, 18, tzinfo=timezone.utc).timestamp()
    got = m.get("coffeeshop.net", now, {"coffeeshop.net": [0, "2026-12-15"]})
    assert got["bids"] == 1 and got["auction_price"] == 1 and got["auction_type"] == 1
    assert got["hours_left"] == 24.0 and got["prev_bids"] == 0 and got["days_seen"] == 3
    assert m.get("missing.com", now, {}) == {}
    assert m.for_part(now, {})(["a.com"])["a.com"]["bids"] == 0


# ------------------------------------------------------------------ SEO buyers
def test_seo_value_replaces_a_weak_name_score():
    weak = score_domain("zorvexqu.com")
    linked = score_domain("zorvexqu.com", metrics={"trust_flow": 45, "ref_domains": 600, "backlinks": 3000})
    assert linked.score > weak.score + 20
    assert any(f["id"] == "seo_used" for f in linked.factors)


def test_link_farm_footprint_halves_seo_value():
    clean = score_domain("zorvexqu.com", metrics={"trust_flow": 30, "ref_domains": 200, "backlinks": 2000})
    farm = score_domain("zorvexqu.com", metrics={"trust_flow": 30, "ref_domains": 200, "backlinks": 200000})
    assert farm.score < clean.score


# ------------------------------------------------------------------ registry signals and settings
def test_registry_lookup_signals():
    look = {"statuses": ["client hold", "redemption period"], "registrant_org": "Example Holdings LLC",
            "created": "1997-03-01T00:00:00Z", "age_years": 29}
    s = score_domain("coffeeshop.net", lookup=look)
    reg = ids(s, "reg_")
    assert "reg_pre2000" in reg and reg["reg_pre2000"] > 0


def test_weight_changes_apply_between_calls():
    a = score_domain("coffeeshop.com").score
    off = {f.id: False for f in FACTORS if f.pillar == "signals"}
    b = score_domain("coffeeshop.com", enabled=off).score
    c = score_domain("coffeeshop.com").score
    assert a == c and b != a


class _DohRdap:
    """An RDAP client stand-in that also lends its HTTP client for DNS-over-HTTPS (mocked below)."""

    def __init__(self):
        import httpx
        self._client = httpx.AsyncClient()

    async def lookup(self, domain):
        from dropcatch.lifecycle import DomainState, Stage
        st = DomainState(domain, Stage.ACTIVE)
        st.registered = datetime(1998, 5, 1, tzinfo=timezone.utc)
        st.nameservers = ["ns1.sedoparking.com"]
        st.statuses = ["client hold"]
        st.registrant_org = "Example Holdings LLC"
        return st


@pytest.mark.asyncio
async def test_lookup_adds_registry_and_dns_signals(db):
    import httpx
    import respx
    rd = _DohRdap()
    with respx.mock:
        respx.get(ScoreService.DOH).mock(side_effect=lambda req: httpx.Response(
            200, json={"Answer": [{"data": "x"}]} if req.url.params["type"] == "MX" else {}))
        look = await ScoreService(db, rd).lookup("coffeeshop.net", cross_tlds=False)
    await rd._client.aclose()
    assert look["statuses"] == ["client hold"] and look["registrant_org"] == "Example Holdings LLC"
    assert look["created"].startswith("1998-05-01") and look["mx"] is True and look["a_record"] is False
    assert look["parked_ip"] is True


@pytest.mark.asyncio
async def test_lookup_without_http_client_skips_dns(db):
    class Plain(_DohRdap):
        def __init__(self):
            self._client = None
    look = await ScoreService(db, Plain()).lookup("coffeeshop.net", cross_tlds=False)
    assert "mx" not in look and look["registrant_org"]


@pytest.mark.parametrize("d", ["coffeeshop.com", "paypallogin.com", "zorvexqu.io", "8848.com", "best-cheap-loans.info"])
def test_lean_bulk_scores_match_full_scores(d):
    full, lean = score_domain(d), score_domain(d, lean=True)
    assert (lean.score, lean.grade, lean.type, lean.verdict) == (full.score, full.grade, full.type, full.verdict)
    assert lean.factors == [] and full.factors


def test_data_factors_still_run_when_data_is_given():
    # factors needing imported data are skipped without it (speed), but must run once data arrives
    assert "auc_bids" not in ids(score_domain("coffeeshop.net"))
    assert "auc_bids" in ids(score_domain("coffeeshop.net", metrics={"bids": 3}))
    assert "auc_bids" not in ids(score_domain("coffeeshop.net"))


# ------------------------------------------------------------------ fixes from the 17 Dec 2026 live-list review
def test_hyphenated_numbers_do_not_crash():
    s = score_domain("12-34.com")
    assert not [f for f in s.factors if str(f["note"]).startswith("error:")]
    assert "num_sequence" in ids(score_domain("1234.com"))


def test_city_service_needs_two_different_words():
    assert "geo_service" not in ids(score_domain("devtours.com"))       # 'tours' is the city, not also the service
    assert ids(score_domain("dallasroofing.com")).get("geo_service", 0) > 0


def test_leading_grammar_word_is_penalised():
    assert ids(score_domain("orgift.com")).get("word_function", 0) < 0
    assert "word_function" not in ids(score_domain("getfit.com"))       # get-, my-, the- are brand prefixes


def test_age_from_auction_list_counts_without_a_lookup():
    assert ids(score_domain("coffeeshop.net", metrics={"listed_age": 22})).get("mkt_age") == 6


def test_godaddy_demand_fields_score():
    m = {"authority_score": 12, "developed_tlds": 4, "keyword_regs": 25, "search_volume": 1500, "cpc": 6}
    got = ids(score_domain("coffeeshop.net", metrics=m))
    assert got["seo_authority_score"] == 4 and got["dem_developed_tlds"] == 3 and got["dem_keyword_regs"] == 3
    assert got["imp_search_volume"] == 4 and got["imp_cpc"] == 4


def test_feed_maps_the_extra_godaddy_fields():
    from dropcatch.feeds import METRIC_FIELDS
    assert METRIC_FIELDS["semrushAs"] == "authority_score" and METRIC_FIELDS["developedTlds"] == "developed_tlds"
    assert "semrushReferringDomains" not in METRIC_FIELDS  # spam-polluted: deliberately unused
    m = parse_metrics("domain,semrushSearchVolume,semrushCpc,keywordRegistrations\ncoffeeshop.net,900,2.5,14\n")
    assert m["coffeeshop.net"] == {"search_volume": 900, "cpc": 2.5, "keyword_regs": 14}


# ------------------------------------------------------------------ Semrush authority feeds the SEO value
def test_authority_score_lifts_weak_names_as_seo_assets():
    d = "maplestreetbakery.com"
    plain = score_domain(d, metrics={"authority_score": 2, "listed_age": 14})
    linked = score_domain(d, metrics={"authority_score": 18, "listed_age": 14})
    assert linked.score > plain.score and linked.score >= 62
    assert "seo_used" in ids(linked) and "for its links" in linked.verdict
    lean = score_domain(d, metrics={"authority_score": 18, "listed_age": 14}, lean=True)
    assert (lean.score, lean.verdict) == (linked.score, linked.verdict)
    # older sites with the same authority are worth a bit more
    young = score_domain(d, metrics={"authority_score": 18, "listed_age": 1})
    assert young.score < linked.score


def test_adult_names_get_no_lift_from_links():
    m = {"authority_score": 25, "listed_age": 15}
    s = score_domain("hotpornvideoclub.com", metrics=m)
    assert "seo_used" not in ids(s)


def test_majestic_zeros_do_not_block_authority_path():
    m = {"trust_flow": 0, "ref_domains": 0, "backlinks": 0, "authority_score": 20, "listed_age": 9}
    assert "seo_used" in ids(score_domain("rollervalleyrink.com", metrics=m))


def test_hyphenated_names_keep_only_part_of_the_top():
    # buyers shun hyphens: a strong two-word name loses most of its points above 50 when hyphenated
    plain, hyph = score_domain("cyberphone.com"), score_domain("cyber-phone.com")
    assert hyph.score < 62 <= plain.score


def test_newer_product_brands_are_trademarks_but_their_near_misses_are_not():
    from dropcatch.scoring.engine import score_domain
    for d in ("cybercabrome.com", "cybertruckrental.com", "starlinkdrones.com", "lobubu.com"):
        assert score_domain(d).score <= 10, d  # brand (or a knock-off spelling of one) caps the score
    for d in ("cybercat.com", "startlink.com", "neuralinc.com"):
        assert score_domain(d).score > 40, d  # one letter from a product brand, but an ordinary name


def test_calibration_from_the_expiring_auction_bids():
    from dropcatch.scoring.engine import score_domain
    s = lambda d: score_domain(d).score
    # letters + digits are not Spanish words ('ml4659' was scored as Spanish 'ml')
    ids = lambda d: {f["id"] for f in score_domain(d).factors}
    assert "word_spanish" not in ids("ml4659.com") and "word_spanish" in ids("zapatos.com")
    # buzzword compounds flood the lists: an 'ai' compound no longer outscores its plain word
    assert s("mobsterai.com") < s("mobster.com") and s("careserveai.com") < s("careserve.com")
    assert "word_crowded" in ids("jewelryhub.com") and "word_crowded" not in ids("jewelrypool.com")
    # a leading preposition needs a real phrase behind it
    assert s("forcameras.com") < 70 < s("forsale.com") and s("athome.com") > 85
    # swear words: almost no resale market, unlike adult terms
    assert s("fuckdog.com") < 62 and "risk_profanity" not in ids("crapshoot.com") and "risk_profanity" not in ids("sexshop.com")


def test_closeout_audit_function_word_starts_stutters_and_drugs():
    """From the Dynadot closeout list of 18 Dec 2026, checked against GoDaddy's 17 Dec expiring-auction bids."""
    from dropcatch.scoring.engine import score_domain
    s = lambda d: score_domain(d).score
    ids = lambda d: {f["id"] for f in score_domain(d).factors}
    # no name starts with of/and/or, however often the words meet on the web ("tone of voice")
    assert s("ofvoice.com") < 65 and s("orgift.com") < 70 and s("forsale.com") > 85
    # a word that repeats the end of the one before reads as a typo; a grammar word or a real compound doesn't
    assert "word_stutter" in ids("downloadload.com") and "word_stutter" in ids("homelessless.com")
    assert "word_stutter" not in ids("landandinvestment.com") and "word_stutter" not in ids("carcare.com")
    assert s("carcare.com") > 90
    # prescription drugs: spam-pharmacy words; brand names are trademarks; no harm to ordinary lookalikes
    assert s("valiumonline.com") <= 10 and s("buyxanax.com") <= 10 and "risk_rx_drug" in ids("tramadolshop.com")
    assert s("ambient.com") > 70 and "risk_rx_drug" not in ids("ketamineclinic.com")
