"""How names are read: short trade words, letters that belong to the next word, towns, and strings that are no words at all."""
import json

import pytest

from dropcatch.scoring import local, score_domain
from dropcatch.scoring import text as T
from dropcatch.scoring.factors import DEFAULT_WEIGHTS, FACTORS, RULES


def ids(d):
    return {f["id"]: f["points"] for f in score_domain(d).factors}


@pytest.mark.parametrize("name, words", [
    ("denverroofer", "denver roofer"), ("tampachiropractor", "tampa chiropractor"), ("orlandomedspa", "orlando med spa"),
    ("phoenixlandscaper", "phoenix landscaper"), ("padelclub", "padel club"), ("austinrvpark", "austin rv park"),
    ("denveracrepair", "denver ac repair"), ("orlandoduilawyer", "orlando dui lawyer"), ("cdltraining", "cdl training"),
    ("cloudskill", "cloud skill"), ("landofdistraction", "land of distraction"), ("findmealoan", "find me a loan"),
    ("clearrx", "clear rx"), ("ezrent", "ez rent"), ("crmtools", "crm tools"), ("vpnservice", "vpn service"),
    ("sanantoniohomes", "san antonio homes"), ("toplatindj", "top latin dj"), ("buymeacoffee", "buy me a coffee")])
def test_names_are_read_as_people_mean_them(name, words):
    assert T.segment(name) == tuple(words.split())


@pytest.mark.parametrize("name", ["configo", "podia", "listia", "gocopia", "getkashikoi", "embeddables", "mongodb", "xqzjkw"])
def test_crumbs_are_not_words(name):
    assert T.segment(name) is None  # "conf i go", "pod i a": no one would write that


def test_places_and_services():
    w = local.find(["mission", "viejo", "real", "estate"])
    assert (w.place, w.service) == ("missionviejo", "real estate") and w.place_words == 2
    assert local.find(["denver", "roofer"]).people > 500_000
    assert local.find(["roofer", "denver"]) is None and local.find(["denver", "banana"]) is None  # city first, then a service
    assert list(local.read("escondidoheating")) == ["escondido", "heating"]  # no word list holds the town
    assert len(local.towns()) > 40_000


def test_a_place_and_its_service_score_whatever_the_size_of_the_town():
    big, middle, small = ids("denverroofing.com"), ids("tampachiropractor.com"), ids("moabroofing.com")
    assert (big["geo_service"], middle["geo_service"], small["geo_service"]) == (5, 3, 2)
    one, two = score_domain("denverrealestate.com").score, score_domain("missionviejorealestate.com").score
    assert two >= 45 and one > two  # a two-word town is one place, not a long name of four words


def test_misspellings_and_brands_one_letter_from_a_word():
    assert ids("insurnace.com")["risk_typo"] == ids("sheduled.com")["risk_typo"] == -25  # swapped, left out
    assert -10 < ids("newspapor.com")["risk_typo"] < 0
    for brand in ("gcheck.com", "uboost.com", "pictory.com", "klassroom.com"):
        got = ids(brand)
        assert "risk_typo" not in got and got.get("snd_neighbours", 1) > 0, brand


def test_the_shipped_weights_belong_to_real_parameters():
    known = {f.id: f for f in FACTORS}
    raw = json.loads((T.DATA / "default_weights.json").read_text(encoding="utf-8"))
    assert raw and set(DEFAULT_WEIGHTS) <= set(known) and RULES >= 2
    for i, w in raw.items():
        assert 0.4 <= w <= 1.6 and known[i].kind == "auto" and known[i].pillar not in ("risk", "extension", "market", "econ"), i
    plain = {i: 1.0 for i in raw}  # the review's weights count for both kinds of rules, old and new
    s, t = score_domain("pressbridge.com"), score_domain("pressbridge.com", weights=plain)
    a, b = ({f["id"]: f["points"] for f in x.factors} for x in (s, t))
    assert a["brand_pronounce"] == pytest.approx(b["brand_pronounce"] * raw["brand_pronounce"], abs=.02)
    assert a["corp_fluency_composite"] == pytest.approx(b["corp_fluency_composite"] * raw["corp_fluency_composite"], abs=.02)


def test_the_catalogue_still_has_666():
    assert len(FACTORS) == 666
