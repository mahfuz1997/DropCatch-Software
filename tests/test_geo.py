import pytest

from dropcatch import geo
from dropcatch.db import DB

H = {"X-Requested-With": "dropcatch"}  # the header the app needs on writes

EXAMPLES = {  # the user's own examples: place first, then the service
    "kuwaitdiving": ("kuwait", "diving"), "caymancarrental": ("cayman", "car rental"),
    "parisdinercruise": ("paris", "diner cruise"), "stluciadiving": ("stlucia", "diving"),
    "mallorcaprivatechef": ("mallorca", "private chef"), "mallorcaphotographer": ("mallorca", "photographer"),
    "funchalcarrental": ("funchal", "car rental"), "seychellesboattour": ("seychelles", "boat tour"),
    "caymanscubadiving": ("cayman", "scuba diving"), "lanzaroteluxuryvilla": ("lanzarote", "luxury villa"),
    "budapestprivateguide": ("budapest", "private guide"),
}


@pytest.fixture
def db(tmp_path):
    d = DB(tmp_path / "g.db")
    geo.seed(d)
    return d


def test_the_users_examples_match_place_then_service(db):
    idx = geo.Index.load(db)
    for name, (place, service) in EXAMPLES.items():
        m = idx.match(name)
        assert m and (m["place"], m["service"]) == (place, service), name
        assert not m["common"] and not m["doubtful"], name


def test_city_first_only_and_no_match_without_a_place_or_service(db):
    idx = geo.Index.load(db)
    assert idx.match("austinplumber")["category"] == "Home services"
    assert idx.match("plumberaustin") is None  # service first is not wanted
    assert idx.match("orangecountyroofing")["place_kind"] == "county"
    assert idx.match("divinginbali") is None
    assert idx.match("sydneyanddonalwedding") is None  # place "and" a person's name: a couple, not a business
    assert idx.match("parisfoodandwine")["service"] == "food and wine"
    m = idx.match("atlantastoplatindj")  # Atlanta's top Latin DJ
    assert (m["place"], m["service"]) == ("atlanta", "top latin dj")
    assert idx.match("londonsbestplumber")["service"] == "best plumber"
    assert idx.match("miamiscuba")["place"] == "miami"  # no possessive unless a "top/best..." word follows
    for name in ("mitosisproperties", "semperclothing", "caringsenioradvisors"):  # the "place" starts a longer word
        assert idx.match(name) is None, name
    for name in ("facebook", "interiorand", "austin"):
        assert idx.match(name) is None, name
    m = idx.match("carrental")  # "Car" is a village in China: kept in the list, the match marked doubtful
    assert m is None or m["doubtful"] or m["common"]


def test_everyday_word_places_and_fragments_are_kept_but_marked(db):
    idx = geo.Index.load(db)
    assert idx.match("nicecleaning")["common"]
    assert idx.match("mutantestore")["doubtful"]  # "mut" + "ante store"
    assert geo.Index.load(db).match("balidiving")["cc"] == "ID"  # the island, not a town in India


def test_lists_live_in_the_database_and_are_editable(db):
    svc = geo.GeoService(db, None, None, None, None, None)
    s = svc.lists_summary()
    assert s["places"] > 190_000 and s["services"] > 500 and s["kinds"]["destination"] > 300
    assert svc.add_places("Atlantoria, destination, XX, 0\nnot a place, planet")["added"] == 1
    assert svc.index().match("atlantoriadiving")["place"] == "atlantoria"
    assert svc.add_services("ghost tours, Travel & activities")["added"] == 1
    assert svc.index().match("atlantoriaghosttours")["service"] == "ghosttours"
    svc.set_place("atlantoria", enabled=False)
    assert svc.index().match("atlantoriadiving") is None
    assert svc.delete_place("atlantoria") == "deleted" and svc.delete_place("budapest") == "switched off"
    assert (svc.index().match("budapestprivateguide") or {}).get("place") != "budapest"
    assert svc.delete_service("chef") == "switched off" and svc.index().match("mallorcaprivatechef") is None
    svc.restore()
    assert svc.index().match("budapestprivateguide") and svc.index().match("mallorcaprivatechef")
    assert svc.index().match("atlantoriaghosttours") is None  # your own deleted place stays deleted
    assert geo.seed(db) == {"places": 0, "services": 0}  # seeded once


def test_broader_service_words_match(db):
    idx = geo.Index.load(db)
    for name, service in {"miamidentist": "dentist", "dallasdogtraining": "dog training", "londontutor": "tutor",
                          "denverroofing": "roofing", "torontoaccountant": "accountant", "balisurfcamp": "surf camp",
                          "chicagodaycare": "daycare", "phoenixpestcontrol": "pest control"}.items():
        m = idx.match(name)
        assert m and m["service"].replace(" ", "") == service.replace(" ", ""), (name, m)
    assert idx.match("parisfamily") is None and idx.match("austinhouse") is None  # too broad to be a service


def test_pasted_text_is_read_as_domain_names():
    got = geo.parse_pasted('Mallorca photographer.com\nhttps://www.KuwaitDiving.com/page\ndomain,price\n'
                           'seattle-painting.net,12\n12345\nbudapestprivateguide\n"aruba-mortgages.com";5\n')
    assert got == ["mallorcaphotographer.com", "kuwaitdiving.com", "seattle-painting.net",
                   "budapestprivateguide.com", "aruba-mortgages.com"]


def test_pasting_a_list_in_the_city_service_tab(tmp_path):
    import asyncio

    from fastapi.testclient import TestClient

    from dropcatch.web.app import create_app
    app = create_app(str(tmp_path / "p.db"), start_services=False)
    with TestClient(app) as c:
        assert c.post("/api/auth/setup", json={"username": "admin", "password": "correct horse"}).status_code == 200
        asyncio.run(app.state.svc.geo.run_paste("KuwaitDiving.com\nzqxv.com\nCaymanCarRental.com", check=False))
        p = c.get("/api/geo?rows=true").json()["state"]["paste"]
        assert p["ok"] and p["total"] == 3 and p["found"] == 2
        assert {r["domain"] for r in p["rows"][:2]} == {"kuwaitdiving.com", "caymancarrental.com"}
        assert p["rows"][2]["domain"] == "zqxv.com" and not p["rows"][2].get("place")
        assert c.post("/api/geo/paste", json={"text": "1234\n"}, headers=H).status_code == 400


def test_upgrading_older_built_in_lists(tmp_path):
    d = DB(tmp_path / "old.db")
    d.x("INSERT INTO geo_services(word, category) VALUES ('massage', 'Travel & activities'), ('house', 'Real estate')")
    d.x("INSERT INTO geo_services(word, category, custom) VALUES ('ghosttours', 'Mine', 1)")
    d.x("INSERT INTO geo_places(name, kind, cc, pop, common) VALUES ('miami', 'city', 'US', 487014, 1)")
    d.set_setting("geo_seed", 1)
    geo.seed(d)
    cat = {r["word"]: r["category"] for r in d.q("SELECT word, category FROM geo_services")}
    assert cat["massage"] == "Health & medical" and "house" not in cat and cat["ghosttours"] == "Mine"
    assert d.one("SELECT common FROM geo_places WHERE name='miami'")["common"] == 0
    assert geo.Index.load(d).match("miamidogtraining")["common"] is False
