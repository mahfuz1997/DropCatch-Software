"""The domain-industry parameters (third catalogue) and the name history they read."""
from dropcatch import history
from dropcatch.scoring.engine import score_domain
from dropcatch.scoring.factors import FACTORS
from dropcatch.scoring.sales import SalesStats


def hits(domain, **kw):
    s = score_domain(domain, **kw)
    return s, {r["id"]: r["points"] for r in s.factors}


def test_the_catalogue_has_exactly_666_parameters():
    ids = [f.id for f in FACTORS]
    assert len(ids) == len(set(ids)) == 666


def test_name_history_remembers_closeouts_cycles_drops_and_growth(db):
    history.record(db, "dynadot", [{"domain": "slowseller.com", "price": 30, "refs": 120, "kwregs": 50}], "2026-11-01")
    history.record(db, "dynadot", [{"domain": "slowseller.com", "price": 15, "refs": 40}], "2026-11-20")
    history.record(db, "dynadot", [{"domain": "slowseller.com", "price": 5, "kwregs": 60}], "2026-12-10")
    history.record(db, "godaddy_auction", [{"domain": "again.com", "bids": 3, "price": 40}], "2025-12-01")
    history.record(db, "godaddy_auction", [{"domain": "again.com", "bids": 0, "price": 12}], "2026-12-17")
    history.record(db, "godaddy_auction", [{"domain": "again.com", "bids": 0, "price": 12}], "2026-12-18")
    history.record(db, "drops", [{"domain": "lonely.com", "status": "available"}], "2026-12-08")
    history.record(db, "drops", [{"domain": "fresh.com", "status": "available"}], "2026-12-18")
    m = history.enrich(db, ["slowseller.com", "again.com", "lonely.com", "fresh.com", "never.com"], now="2026-12-18")
    s = m["slowseller.com"]
    assert s["hist_closeout_steps"] == 2 and s["hist_floor_unsold"] == 1
    assert s["hist_refs_old"] == 120 and s["hist_kwregs_old"] == 50
    a = m["again.com"]
    assert a["hist_cycles"] == 1 and a["hist_prev_bids"] == 3 and a["hist_flat_days"] == 1
    assert m["lonely.com"]["drop_days"] == 10
    assert "fresh.com" not in m and "never.com" not in m  # the drop day itself is no verdict yet
    # the same day recorded twice keeps what either list said
    history.record(db, "dynadot", [{"domain": "slowseller.com", "refs": 41}], "2026-11-20")
    row = db.one("SELECT price, refs FROM name_history WHERE domain='slowseller.com' AND day='2026-11-20'")
    assert (row["price"], row["refs"]) == (15, 41)


def test_catch_rates_count_only_planned_follow_ups_and_siblings_count_other_extensions(db):
    rows = [{"domain": f"n{i}abc.com", "status": "available"} for i in range(40)]
    history.record(db, "drops", rows, "2026-12-01")
    # still on a later free list: survivors by definition, so they must not make the kind look never caught
    history.record(db, "drops", rows, "2026-12-02")
    assert history.catch_rates(db) == {}
    due = history.followup_due(db, day="2026-12-06")
    assert len(due) == 40 and history.followup_due(db, day="2026-12-03") == []  # under 3 days: too soon
    history.record(db, history.FOLLOWUP, [{"domain": d, "status": "taken" if i < 12 else "available"}
                                          for i, d in enumerate(due)], "2026-12-06")
    assert history.catch_rates(db)[history.segment("n1abc.com")] == (12, 40)
    assert history.followup_due(db, day="2026-12-07") == []  # each name is followed up once
    assert history.followup_due(db, day="2026-12-20") == []  # over 14 days: too late to say
    assert history.siblings(["cool.com", "cool.net", "cool.org", "solo.com"]) == {"cool.com": 2, "cool.net": 2,
                                                                                    "cool.org": 2}
    assert history.siblings(["cool.co.uk", "cool.com", "cooler.com"]) == {"cool.co.uk": 1, "cool.com": 1}
    assert history.siblings(["cool.com", "solo.com"]) == {}


def test_history_and_closeout_numbers_move_the_score():
    tired = {"hist_closeout_steps": 3, "hist_floor_unsold": 1, "drop_days": 12, "closeout_price": 5}
    _, h = hits("tourkansas.com", metrics=tired)
    common = {"seg_followed": 300, "seg_caught": 9, "seg_base": 0.03}
    assert "seg_catch_rate" not in hits("bluewidget.com", metrics=common)[1]  # the usual rate: no points
    hot = {"seg_followed": 300, "seg_caught": 40, "seg_base": 0.03}
    assert hits("bluewidget.com", metrics=hot)[1]["seg_catch_rate"] == 4
    assert h["auc_closeout_depth"] == -3 and h["hist_market_rejection"] == -4 and h["drop_unclaimed_days"] == -3
    paying = {"revenue": 2, "closeout_price": 5, "closeout_renewal": 11, "pageviews": 60}
    _, h = hits("tourkansas.com", metrics=paying)
    assert h["dyn_revenue_yield"] == 5 and h["dyn_revenue_per_visitor"] == 2
    bots = {"revenue": 0, "closeout_price": 5, "pageviews": 4000}
    assert hits("tourkansas.com", metrics=bots)[1]["dyn_revenue_per_visitor"] == -3
    shell = {"ref_domains": 400, "trust_flow": 1, "authority_score": 35, "pageviews": 0, "listed_age": 2}
    _, h = hits("bluewidget.com", metrics=shell)
    assert h["seo_traffic_per_link"] == -2 and h["seo_link_age_balance"] == -2 and "seo_trust_mismatch" not in h
    _, h = hits("qwplmx.com", metrics={"tld_count": 1, "keyword_regs": 1, "developed_tlds": 0})
    assert h["dem_zero_echo"] == -3
    # registrations for a 10-letter name: 1 is normal (the name itself), 0 is far below its length's norm
    assert "dem_keyword_regs_density" not in hits("bluewidget.com", metrics={"keyword_regs": 1})[1]
    assert hits("bluewidget.com", metrics={"keyword_regs": 0})[1]["dem_keyword_regs_density"] == -2


def test_namebio_category_and_dormant_words():
    kw = {"roofing": {"start": (40, 900, 9000, 300), "_trend": (12, 30)},
          "roof": {"start": (30, 700, 5000, 200), "_trend": (10, 25)},
          "fax": {"start": (25, 600, 4000, 100), "_trend": (0, 1)}}
    sales = SalesStats(kw)
    _, h = hits("faxhub.com", sales=sales)
    assert h["sal_kw_dormant"] == -3
    _, h = hits("roofingpros.com", sales=sales)
    assert h.get("vert_momentum", 0) > 0  # 22 sales last year against 11 a year on average


def test_buyer_fit_and_sound_parameters():
    assert hits("precisionroofing.com")[1]["smb_trade_name"] == 2
    assert hits("dallasbitcoin.com")[1]["geo_nonlocal_pairing"] == -3
    assert hits("johnsmith.com")[1]["buy_personal_name"] == -2
    assert hits("dvdrental.com")[1]["sem_obsolete_tech"] == -3
    assert hits("dogswalker.com")[1]["hr_plural_modifier"] == -2
    assert "hr_plural_modifier" not in hits("sportsbar.com")[1]
    assert hits("colourpaint.com")[1]["lang_regional_spelling"] == -1
    assert "lang_regional_spelling" not in hits("colourpaint.co.uk")[1]
    assert hits("bodika.com")[1]["snd_inward"] == 0.5
    assert hits("amzaon.com")[1]["orth_transposition_neighbour"] == -1
    assert hits("growwithus.com")[1]["sem_pronoun_phrase"] == 1
    assert hits("christmaslights.com")[1]["eco_seasonal_keyword"] == -1


def test_legal_vetoes():
    s, h = hits("teensex.com")
    assert h["leg_child_safety"] == -15 and s.score <= 5
    assert "leg_child_safety" not in hits("teenbooks.com")[1]
    s, h = hits("1488.com")
    assert h["leg_extremist_terms"] == -12 and s.score <= 10
    assert "leg_extremist_terms" not in hits("88.com")[1]  # a lucky number in China
    assert hits("taylorswiftfan.com")[1]["leg_celebrity_name"] == -12
    assert hits("securebanklogin.com")[1]["leg_generic_phish_finance"] == -8
    assert hits("buydiploma.com")[1]["leg_credential_claim"] == -10
    assert hits("olympicbet.com")[1]["leg_charity_emblem"] == -10
    assert hits("jesusbeer.com")[1]["cul_religious_misuse"] == -8
    assert "cul_religious_misuse" not in hits("jesusloves.com")[1]
    assert hits("amazonsucks.com")[1]["leg_gripe_pattern"] == -10
    assert hits("fitta.com")[1]["lang_vulgar_extended"] == -5
