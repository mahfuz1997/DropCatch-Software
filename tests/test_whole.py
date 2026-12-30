"""Every name of a long list: a number and the names behind it come from one filter."""
import csv
import io
import json
import time

import pytest
from fastapi.testclient import TestClient

from dropcatch.db import DB
from dropcatch.scoring.service import ScoreService
from dropcatch.web.app import create_app
from dropcatch.whole import DAY, WholeLists

NOW = int(time.time())
NAMES = {  # price, sale, bids, value, ends, tlds, age, item
    "carinsurance.com": (5, 2, 0, 3000, NOW + 3600, 7, 9, 11), "dallasroofing.com": (50, 2, 0, 900, NOW + 3600, 2, 3, 12),
    "solarpanels.net": (1, 1, 4, 500, NOW + 7200, 5, 1, 13), "xqzvkw.info": (5, 2, 0, None, NOW - 60, 0, None, 14),
    "bluefox.io": (120, 1, 9, 100, NOW + 3 * DAY, 1, 2, None)}


def facts(names):
    return {k: [NAMES[d][i] for d in names] for i, k in enumerate(("price", "sale", "bids", "value", "ends", "tlds", "age", "item"))}


@pytest.fixture
def lists():
    db = DB(":memory:")
    w, s = WholeLists.of(db), ScoreService(db)
    s.score_bulk(list(NAMES), keep=1, whole=w.making("godaddy_auctions", facts, shop="godaddy", link="https://x.test/{name}-{item}"))
    return w


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path / "w.db"), start_services=False)) as c:
        c.post("/api/auth/setup", json={"username": "admin", "password": "correct horse"})
        c.headers["x-requested-with"] = "dropcatch"
        yield c


def got(w, f, sort="", down=True, **k):
    return [r["domain"] for r in w.find("godaddy_auctions", f, sort, down, **k)["rows"]]


FILTERS = [({}, 4), ({"ended": True}, 5), ({"sale": "auction"}, 2), ({"sale": "closeout"}, 2), ({"maxp": 5}, 2), ({"mintld": 5}, 2), ({"q": "Roof"}, 1), ({"minage": 3}, 2), ({"maxage": 2}, 2), ({"minage": 2, "maxage": 3}, 2),
           ({"tld": "com"}, 2), ({"max": 100}, 4), ({"min": 101}, 0), ({"ended": True, "tld": "info"}, 1), ({"q": "%"}, 0)]


@pytest.mark.parametrize("f,n", FILTERS)
def test_a_number_and_its_names_agree(lists, f, n):
    assert lists.counts("godaddy_auctions", [f]) == [n] == [len(got(lists, f))]


def test_all_numbers_in_one_look(lists):
    assert lists.counts("godaddy_auctions", [f for f, _ in FILTERS]) == [n for _, n in FILTERS]


def test_hidden_names_are_left_out_and_come_back(lists):
    assert lists.counts("godaddy_auctions", [{}], {"bluefox.io"}) == [3] and "bluefox.io" not in got(lists, {}, hidden={"bluefox.io"})
    assert lists.counts("godaddy_auctions", [{}], {"solarpanels.net", }) == [3] and "bluefox.io" in got(lists, {})


def test_a_row_says_what_the_list_said(lists):
    r = next(r for r in lists.find("godaddy_auctions", {})["rows"] if r["domain"] == "dallasroofing.com")
    assert (r["price"], r["auction"], r["value"], r["tlds"], r["age"], r["link"]) == ("$50", "BuyNow", "$900", 2, 3, "https://x.test/dallasroofing-com-12")
    assert r["ends"] == time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW + 3600)) and r["words"] == ["dallas", "roofing"] and r["grade"]
    assert "link" not in next(r for r in lists.find("godaddy_auctions", {})["rows"] if r["domain"] == "bluefox.io")


def test_closeouts_get_cheaper_with_the_days(lists, monkeypatch):
    assert "dallasroofing.com" not in got(lists, {"maxp": 11})
    monkeypatch.setattr("dropcatch.whole.time.time", lambda: NOW + 3 * DAY)  # $50 -> $40 -> $30 -> $11
    assert got(lists, {"maxp": 11}) == ["dallasroofing.com"]
    assert got(lists, {"maxp": 10}) == []
    monkeypatch.setattr("dropcatch.whole.time.time", lambda: NOW + 5 * DAY)
    assert "dallasroofing.com" not in got(lists, {})  # over


def test_sorting_and_pages(lists):
    scores = [r["score"] for r in lists.find("godaddy_auctions", {})["rows"]]
    assert scores == sorted(scores, reverse=True)
    assert got(lists, {}, "price") == ["bluefox.io", "dallasroofing.com", "carinsurance.com", "solarpanels.net"]
    assert got(lists, {}, "domain", False) == sorted(got(lists, {}))
    a = lists.find("godaddy_auctions", {}, limit=3)
    assert len(a["rows"]) == 3 and a["more"] and got(lists, {}, start=3) == got(lists, {})[3:] and not lists.find("godaddy_auctions", {}, start=3)["more"]


def test_days_are_when_an_offer_really_ends(lists):
    days = dict(map(tuple, lists.days("godaddy_auctions")))
    end = time.strftime("%Y-%m-%d", time.gmtime(NOW + 3600 + 4 * DAY))
    assert sum(days.values()) == 4 and days[end] >= 1
    assert "dallasroofing.com" in got(lists, {"from": end, "to": end}) and got(lists, {"from": "none"}) == []


def test_prices_come_afterwards_and_a_new_list_replaces_the_old(lists):
    from dropcatch.scoring.sales import SalesStats
    sales = SalesStats({w: {"start": [50, 3000], "end": [50, 3000], "exact": [5, 9000]} for w in ("car", "insurance", "dallas", "roofing")}, {})
    how = {"sales": sales, "wanted": [0.5] * 101, "cost": 10.0}
    old = lists.files["godaddy_auctions"]
    assert not lists.about("godaddy_auctions")["priced"] and got(lists, {"minest": 1}) == []
    assert lists.price_all("godaddy_auctions", how) and lists.about("godaddy_auctions")["priced"]
    assert not lists.price_all("godaddy_auctions", how)  # once is enough
    assert set(got(lists, {}, "worth")[:2]) == {"carinsurance.com", "dallasroofing.com"}
    assert not old.exists() and set(got(lists, {"sure": 3})) == {"carinsurance.com", "dallasroofing.com"} == set(got(lists, {"minest": 100, "sure": 3}))
    assert len(list(lists.folder.iterdir())) == 1


def test_a_restart_finds_the_newest_file(tmp_path):
    db = DB(str(tmp_path / "a.db"))
    for names in (["a.com"], ["bluefox.io", "redfox.com"]):
        ScoreService(db).score_bulk(names, whole=WholeLists.of(db).making("scored"))
    (tmp_path / "names" / "scored-0.names").write_bytes(b"old")
    again = WholeLists(tmp_path / "names")
    assert again.about("scored")["total"] == 2 and len(list((tmp_path / "names").iterdir())) == 1


def test_worker_processes_write_the_same_list(tmp_path, monkeypatch):
    from dropcatch.scoring import bulk
    names = [f"blue{w}{i}.com" for w in ("fox", "car", "tree") for i in range(120)]
    db = DB(":memory:")
    one = ScoreService(db)
    monkeypatch.setenv("DROPCATCH_WORKERS", "1")
    one.score_bulk(names, whole=WholeLists.of(db).making("scored"))
    a = WholeLists.of(db).find("scored", {})["rows"]
    monkeypatch.setenv("DROPCATCH_WORKERS", "2")
    monkeypatch.setattr(bulk, "PARALLEL_FROM", 10)
    one.score_bulk(names, whole=WholeLists.of(db).making("scored"))
    bulk.POOL.close()
    assert WholeLists.of(db).find("scored", {})["rows"] == a and len(a) == 360


def test_a_full_disk_only_costs_the_whole_list(monkeypatch):
    db = DB(":memory:")
    monkeypatch.setattr("dropcatch.whole.build", lambda *a: 1 / 0)
    assert ScoreService(db).score_bulk(["bluefox.io"], whole=WholeLists.of(db).making("scored"))["total"] == 1
    assert WholeLists.of(db).about("scored") is None and not list(WholeLists.of(db).folder.iterdir())


def test_over_the_web(client):
    assert client.get("/api/whole/scored/counts").json() == {"here": False} and client.get("/api/whole/scored").status_code == 404
    r = client.post("/api/score", json={"domains": "carinsurance.com\ndallasroofing.com\nxqzvkw.info", "limit": 1}).json()
    assert r["whole"] == "scored" and len(r["rows"]) == 1 and client.post("/api/score", json={"domains": "a.com"}).json()["whole"] is None
    q = json.dumps([{}, {"tld": "com"}])
    c = client.get("/api/whole/scored/counts", params={"f": q}).json()
    assert c["counts"] == [3, 2] and c["total"] == 3 and set(c["tlds"]) == {"com", "info"}
    assert len(client.get("/api/whole/scored", params={"f": '{"tld": "com"}'}).json()["rows"]) == 2
    rows = list(csv.DictReader(io.StringIO(client.get("/api/whole/scored/names.csv").text)))
    assert [x["domain"] for x in rows][0] == r["rows"][0]["domain"] and len(rows) == 3
    for bad in ("[1]", "{", '{"a":1}'):
        assert client.get("/api/whole/scored/counts", params={"f": bad}).status_code == 400


def test_a_page_is_told_which_list_there_is(client):
    """It asks again as soon as that changes. Before, a second list took up to a minute to show."""
    svc = client.app.state.svc

    def score(names):
        return client.post("/api/score", json={"domains": names, "limit": 1}).json()["version"]

    def told():
        shops = client.get("/api/closeouts").json()["state"]
        return {"drops": client.get("/api/drops").json()["state"]["version"], "godaddy_auctions": client.get("/api/feed?rows=true").json()["state"]["version"],
                **{f"{shop}_closeouts": x["version"] for shop, x in shops.items()}}
    lists = told()
    assert len(lists) == 4 and not any(lists.values())
    first, second = score("carinsurance.com\ndallasroofing.com"), score("bluefox.io\nredfox.com")
    assert first and second and first != second
    for key in lists:
        svc.scores.score_bulk(["bluefox.io"], whole=svc.whole.making(key))
    assert told() == {key: svc.whole.version(key) for key in lists} and len(set(told().values())) == 4
    before = svc.whole.version("drops")
    assert svc.whole.price_all("drops", {"sales": _sales(), "wanted": [0.5] * 101, "cost": 10.0}) and svc.whole.version("drops") not in ("", before)


def test_whole_prices_are_the_ones_the_lists_show(client):
    from dropcatch.scoring.sales import SalesStats
    svc = client.app.state.svc
    words = ("car", "insurance", "dallas", "roofing")
    sales = SalesStats({w: {"start": [50, 3000], "end": [50, 3000], "exact": [5, 9000]} for w in words}, {})
    svc.scores.sales = lambda: sales
    client.post("/api/score", json={"domains": "\n".join(NAMES), "limit": 1})
    assert svc.whole.about("scored")["priced"]  # in the same go as the scores
    with svc.whole._open("scored") as (c, _):
        kept = {d: (e, s, w) for d, e, s, w in c.execute("SELECT domain, est, sure, worth FROM names")}
    shown = client.post("/api/estimates", json={"domains": list(NAMES)}).json()
    for d, p in shown.items():
        assert kept[d][:2] == ((p[0], p[4]) if p else (None, 0)), d
        if p and p[5] is not None:
            assert abs(kept[d][2] - (p[5] - p[6])) <= 1, d
    assert sum(p is not None for p in shown.values()) >= 2


def test_closeouts_in_the_auctions_file_are_called_closeouts(client, tmp_path):
    import json
    import zipfile
    end = "2026-12-30T16:00:00Z"
    recs = [{"domainName": d.upper(), "auctionType": t, "price": "$11", "numberOfBids": 0, "auctionEndTime": end, "link": "https://x.test/1", "valuation": "$100"}
            for d, t in (("xkq.com", "BuyNow"), ("zvw.com", "Bid"))]
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as z:
        z.writestr("a.json", json.dumps({"meta": {}, "data": recs}))
    _, got = client.app.state.svc.short._scan_file(str(tmp_path / "a.zip"), "godaddy_auctions", "auction")
    assert {d.lower(): (r["kind"], r["source"]) for d, r in got.items()} == {"xkq.com": ("closeout", "godaddy_closeouts"), "zvw.com": ("auction", "godaddy_auctions")}


def test_decisions_and_lookups_by_group(client):
    from datetime import timedelta
    from dropcatch.clock import utcnow
    db, now = client.app.state.svc.db, utcnow()
    for i, (do, days) in enumerate((("missed", 1), ("lost", 2), ("lost", 40), ("bought", 1))):
        db.x("INSERT INTO decisions(domain, at, do, why, n) VALUES (?,?,?,'x',1)", (f"n{i}.com", (now - timedelta(days=days)).isoformat(), do))
    get = lambda q: {r["domain"] for r in client.get(f"/api/decisions?{q}").json()["rows"]}  # noqa: E731
    assert get("do=missed,lost") == {"n0.com", "n1.com", "n2.com"} and get("do=missed,lost&days=30") == {"n0.com", "n1.com"} and len(get("")) == 4
    for d, st in (("a.com", "available"), ("a.com", "available"), ("b.com", "available"), ("b.com", "registered")):
        db.x("INSERT INTO lookups(domain, at, stage) VALUES (?,?,?)", (d, now.isoformat(), st))
    r = client.get("/api/lookups?stage=available").json()
    assert [x["domain"] for x in r["rows"]] == ["b.com", "a.com"] and r["stats"]["available"] == 2
    assert len(client.get("/api/lookups").json()["rows"]) == 4


def _sales():
    from dropcatch.scoring.sales import SalesStats
    return SalesStats({w: {"start": [50, 3000], "end": [50, 3000], "exact": [5, 9000]} for w in ("car", "insurance", "dallas", "roofing")}, {})


@pytest.mark.parametrize("cores", ["1", "2"])
def test_prices_in_the_same_go_are_the_ones_worked_out_afterwards(client, monkeypatch, cores):
    from dropcatch.scoring import bulk
    svc, sales = client.app.state.svc, _sales()
    svc.scores.sales = lambda: sales
    monkeypatch.setenv("DROPCATCH_WORKERS", cores)
    monkeypatch.setattr(bulk, "PARALLEL_FROM", 3)
    got = []
    for how in (None, svc.advisor.for_all):
        svc.whole.how = how
        svc.scores.score_bulk(list(NAMES), whole=svc.whole.making("scored", facts, shop="godaddy", link="x"))
        assert svc.whole.about("scored")["priced"] == bool(how)
        if not how:
            assert svc.whole.price_all("scored", svc.advisor.for_all())
        got.append(svc.whole.find("scored", {"ended": True})["rows"])
        with svc.whole._open("scored") as (c, _):
            got[-1].append(c.execute("SELECT domain, score, est, sure, worth FROM names ORDER BY id").fetchall())
    bulk.POOL.close()
    assert got[0] == got[1] and sum(r[2] is not None for r in got[0][-1]) >= 2


@pytest.mark.parametrize("key", ["drops", "dynadot_closeouts"])
def test_tlds_sort_by_what_was_counted_since(client, key):
    """These lists say nothing about other extensions: only the best names are counted, and they come first either way."""
    svc, names = client.app.state.svc, ["bluefox.io", "greenlamp.com", "redhouse.com", "oldmill.com", "farmgate.com"]
    svc.scores.score_bulk(names, whole=svc.whole.making(key))
    rows = [{"domain": d, "score": 50, "status": "available", "tlds": n} for d, n in (("bluefox.io", 0), ("greenlamp.com", 7), ("redhouse.com", 3), ("oldmill.com", None))]
    svc.db.set_setting("droplists_state", {"rows": rows, "finished": "2026-01-01T00:00:00+00:00"})
    svc.db.set_setting("closeouts_state", {"dynadot": {"rows": rows}})

    def ask(path="", **p):
        return client.get(f"/api/whole/{key}{path}", params={"sort": "tlds", **p})
    down, up = ([r["domain"] for r in ask(down=d).json()["rows"]] for d in ("true", "false"))
    assert down[:3] == ["greenlamp.com", "redhouse.com", "bluefox.io"] and up[:3] == down[2::-1] and set(down[3:]) == set(up[3:]) == {"oldmill.com", "farmgate.com"}
    got = list(csv.DictReader(io.StringIO(ask("/names.csv", down="true").text)))
    assert [r["tlds"] for r in got] == ["7", "3", "0", "", ""]
    assert [r["domain"] for r in ask(down="true", f='{"tld": "io"}').json()["rows"]] == ["bluefox.io"]
