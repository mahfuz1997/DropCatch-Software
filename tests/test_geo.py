import asyncio

import pytest

from dropcatch import geo
from dropcatch.db import DB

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


def test_generate_builds_city_then_service_names():
    rows = geo.GeoService.combos(["Cayman", "St Lucia"], ["scuba diving", "boat tour"], "com")
    assert [r["domain"] for r in rows] == ["caymanscubadiving.com", "caymanboattour.com", "stluciascubadiving.com",
                                           "stluciaboattour.com"]


class _State:
    def __init__(self, stage):
        from datetime import datetime, timezone
        from dropcatch.lifecycle import Stage
        self.stage, self.estimated_drop = Stage(stage), datetime(2026, 12, 20, 12, tzinfo=timezone.utc)


class _Rdap:
    async def lookup_any(self, d):
        if d.startswith("cayman"):
            return _State("available")
        if d.startswith("stlucia"):
            return _State("pending_delete")
        raise RuntimeError("timeout")


class _Scores:
    def score_bulk(self, names, save=True, keep=None, **k):
        return {"rows": [{"domain": n, "score": 70 if "diving" in n else 60, "grade": "B", "verdict": "", "type": "words"}
                         for n in names]}


def test_generate_checks_the_registry_and_never_calls_a_failed_lookup_free(db):
    svc = geo.GeoService(db, _Scores(), _Rdap(), None, None, None)
    asyncio.run(svc.run_generate(["cayman", "stlucia", "budapest"], ["diving", "boat tour"]))
    st = svc.state()["gen"]
    by = {r["domain"]: r for r in st["rows"]}
    assert st["ok"] and st["free"] == 2 and by["caymandiving.com"]["status"] == "available"
    assert by["stluciadiving.com"]["status"] == "pending_delete" and by["stluciadiving.com"]["drop"]
    assert by["budapestdiving.com"]["status"] == "unknown"
    assert st["rows"][0]["domain"] == "caymandiving.com"  # free first, best score first
    with pytest.raises(ValueError):
        asyncio.run(svc.run_generate([], ["diving"]))
