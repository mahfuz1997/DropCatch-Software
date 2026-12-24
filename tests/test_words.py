import pytest

from dropcatch import words as W

H = {"X-Requested-With": "dropcatch"}


@pytest.fixture(scope="module")
def idx():
    return W.WordIndex({k: True for k in W.LANGS}, True)


def m(idx, name):
    return idx.match(name.partition(".")[0])


def test_one_english_word_and_two_words_joined(idx):
    assert m(idx, "harbor.com")["words"] == ["harbor"] and m(idx, "harbor.com")["lang"] == "en"
    assert m(idx, "lantern.net")["wkind"] == "one word"
    two = m(idx, "bluefox.com")
    assert two["words"] == ["blue", "fox"] and two["wkind"] == "two words" and not two["inflected"]
    assert m(idx, "blue-fox.com")["words"] == ["blue", "fox"]


def test_plurals_ing_and_past_forms_are_marked(idx):
    for name in ("gardens.com", "glasses.com", "wedding.com", "baked.com", "stopped.com", "carried.com",
                 "agreed.com", "bluegardens.com"):
        assert m(idx, name)["inflected"], name
    for name in ("harbor.com", "red.com", "seed.com", "speed.com", "hundred.com", "news.com", "morning.com",
                 "sacred.com"):
        assert not m(idx, name)["inflected"], name
    assert m(idx, "gardens.com")["lang"] == "en"  # an English word form, never "gard" + "ens" in French


def test_other_languages_places_and_junk(idx):
    assert m(idx, "haus.com")["lang"] == "de" and not m(idx, "haus.com")["inflected"]
    assert m(idx, "comprado.com")["lang"] == "es" and m(idx, "comprado.com")["inflected"]  # past participle
    assert m(idx, "london.com") is None and m(idx, "paris.com") is None  # places, not words
    assert m(idx, "xqzt.com") is None and m(idx, "sex.com") is None and m(idx, "harbor7.com") is None


def test_word_value_order(idx):
    def v(name):
        return W.word_value(m(idx, name), name)
    assert v("harbor.com") > v("bluefox.com") > v("schoenhaus.de")
    assert v("harbor.com") > v("harbor.info")
    assert v("harbor.com") > v("gardens.com")
    assert 1 <= v("bloodshed.com") <= 100


def test_languages_can_be_switched_off():
    en_only = W.WordIndex({k: k == "en" for k in W.LANGS}, False)
    assert en_only.match("haus") is None and en_only.match("bluefox") is None and en_only.match("harbor")


def test_dictionary_words_tab_api(tmp_path):
    import asyncio

    from fastapi.testclient import TestClient

    from dropcatch.web.app import create_app
    app = create_app(str(tmp_path / "w.db"), start_services=False)
    with TestClient(app) as c:
        assert c.post("/api/auth/setup", json={"username": "admin", "password": "correct horse"}).status_code == 200
        asyncio.run(app.state.svc.words.run_paste("Harbor.com\nzqxv.com\nbluefox.com\ngardens.com", check=False))
        r = c.get("/api/words?rows=true").json()
        p = r["state"]["paste"]
        assert p["ok"] and p["total"] == 4 and p["found"] == 3
        assert p["rows"][0]["domain"] == "harbor.com" and p["rows"][0]["wv"] > 0
        assert p["rows"][-1]["domain"] == "zqxv.com" and not p["rows"][-1].get("word")
        assert r["lists"]["languages"]["en"]["words"] > 50_000 and r["langs"]["de"] == "German"
        assert c.post("/api/words/paste", json={"text": "1234\n"}, headers=H).status_code == 400
        cfg = c.put("/api/words", json={"langs": {"de": False}, "two_words": False}, headers=H).json()
        assert cfg["langs"]["de"] is False and cfg["two_words"] is False
        assert c.put("/api/words", json={"langs": {k: False for k in W.LANGS}}, headers=H).status_code == 400
        # City + service keeps its own settings and state
        assert c.get("/api/geo").json()["config"].get("langs") is None


def test_grammar_words_irregular_past_and_split_words(idx):
    assert m(idx, "then.works") is None and m(idx, "have.social") is None and m(idx, "after.parts") is None
    assert m(idx, "made.report")["inflected"] and m(idx, "bought.com")["inflected"]
    assert not m(idx, "found.com")["inflected"]  # also a word in its own right (to found a company)
    assert m(idx, "educa-te.com") is None  # a hyphen inside a word
    assert m(idx, "blue-fox.com")["words"] == ["blue", "fox"]


def test_extension_weighs_in_the_word_value(idx):
    def v(name):
        return W.word_value(m(idx, name), name)
    assert v("city.com") > v("city.io") > v("city.de") > v("city.immobilien") > v("closet.in.net") - 0
    assert v("city.com") > v("come.ws") and v("bluefox.com") > v("best.futbol")


def test_two_word_names_read_as_names(idx):
    assert m(idx, "casualowe.com") is None or m(idx, "casualowe.com")["lang"] != "en"  # ends in a verb
    assert m(idx, "taxguy.com")["words"] == ["tax", "guy"]
    # a phrase people say ranks above a pair of the same shape
    assert W.word_value(m(idx, "poorjob.com"), "poorjob.com") > W.word_value(m(idx, "taxwish.com"), "taxwish.com")
    assert m(idx, "xxiii.co") is None and m(idx, "mix.com")["words"] == ["mix"]


def test_more_languages_including_romanised_ones(idx):
    for name, lang in {"spasibo": "ru", "nihao": "zh", "namaste": "hi", "annyeong": "ko", "dostlar": "tr", "rakkaus": "fi",
                       "terimakasih": "id", "szerelem": "hu", "dragoste": "ro", "lyckan": "sv"}.items():
        assert idx.match(name) and idx.match(name)["lang"] == lang, name
    assert len(W.LANGS) == 30 and all(len(v) > (5000 if k != "vi" else 700) for k, v in W.lexicon().items())
    assert idx.match("yazilimkoruma")["words"] == ["yazilim", "koruma"]
    assert idx.match("bluefox")["lang"] == "en" and idx.match("harbor")["lang"] == "en"


def test_added_languages_do_not_turn_random_letters_into_words(idx):
    import random
    r = random.Random(3)
    junk = ["".join(r.choice("bcdfgklmnprstvz") + r.choice("aeiou") for _ in range(4)) for _ in range(3000)]
    assert sum(bool(idx.match(x)) for x in junk) / len(junk) < 0.03


def test_word_tables_go_some_time_after_a_scan_and_come_back_the_same(tmp_path, monkeypatch):
    """They take up to 120 MB. Nothing may be found differently after they were made again."""
    import asyncio

    from fastapi.testclient import TestClient

    from dropcatch import geo, namekinds
    from dropcatch.web.app import create_app
    clock = [1000.0]
    monkeypatch.setattr(geo.time, "monotonic", lambda: clock[0])
    app = create_app(str(tmp_path / "w.db"), start_services=False)
    with TestClient(app):
        svc = app.state.svc
        text = "Harbor.com\nzqxv.com\nbluefox.com\ngardens.com\nKuwaitDiving.com\nCaymanCarRental.com"
        for finder in (svc.geo, svc.words):
            found = lambda: finder.state()["paste"]["rows"]  # noqa: B023, E731 - used in this round only
            assert not finder.rest()                      # nothing was scanned yet
            asyncio.run(finder.run_paste(text, check=False))
            before = found()
            clock[0] += geo.KEEP_WORDS - 1
            assert not finder.rest()                      # you may well paste another list
            clock[0] += 2
            finder.running.add("find")
            assert not finder.rest()                      # not under a scan
            finder.running.clear()
            assert finder.rest() and not finder.rest() and finder._index is None
            asyncio.run(finder.run_paste(text, check=False))
            assert found() == before and any(r.get("word") or r.get("place") for r in before)
        namekinds._taken_words()
        svc.brands._used = 0.0
        assert svc.brands.rest() and not W._lexicon.cache_info().currsize and not namekinds._taken_words.cache_info().currsize
