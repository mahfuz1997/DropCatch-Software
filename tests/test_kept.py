"""Answers that are kept until something changes are always the answers a fresh look would give."""
from __future__ import annotations

import asyncio
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from test_web import H, client, login  # noqa: F401 - client is a fixture

from dropcatch.aside import Raw, to_json
from dropcatch.clock import utcnow
from dropcatch.db import DB, now_iso
from dropcatch.geo import GeoService
from dropcatch.money import Spending
from dropcatch.plan import Planner
from dropcatch.results import Results
from dropcatch.rivals import Rivals
from dropcatch.scoring.sales import SalesStats
from dropcatch.shortlist import Rejected, Taste

ROOT = Path(__file__).resolve().parents[1]
KEYWORDS = "keyword,start_sale_count,start_price_avg\nsolar,20,900\nhome,10,500\n"


def elsewhere(work):
    """On a background thread, as the pages are answered: it reads through a connection of its own."""
    with ThreadPoolExecutor(1) as pool:
        return pool.submit(work).result(10)


def names(n: int, **more) -> list[dict]:
    return [{"domain": f"kept{i}.com", "score": 60 + i % 40, "type": "two words", "words": "kept name", "tlds": i % 4,
             "kind": "expiring", "status": "pending_delete" if i % 2 else "available", **more} for i in range(n)]


# ------------------------------------------------------------------ when something counts as changed
@pytest.mark.parametrize("value", [{"on": True}, {"rows": names(300)}, {"find": {"rows": names(150), "ok": True}}])
def test_a_setting_counts_as_changed_only_once_the_new_value_is_there(db, value, monkeypatch):
    seen, saved = [], db.saved
    monkeypatch.setattr(db, "saved", lambda key: (seen.append(elsewhere(lambda: db.setting(key))), saved(key)))
    db.set_setting("something", value)
    assert seen == [value] and db.stamps["something"] == 1


def test_an_old_rule_is_not_kept_by_someone_who_looks_while_the_new_one_is_saved(db, monkeypatch):
    db.set_setting("rule", {"block": ["old"]})
    write = db.x

    def slow(*a):
        assert db.look("rule") == {"block": ["old"]}  # it is not there yet
        return write(*a)
    monkeypatch.setattr(db, "x", slow)
    db.set_setting("rule", {"block": ["new"]})
    assert db.look("rule") == {"block": ["new"]}


def test_what_was_worked_out_is_kept_until_its_key_changes(db):
    done = []
    get = lambda key: db.kept("it", key, lambda: done.append(key) or [key])  # noqa: E731
    first = get(1)
    assert get(1) is first and get(2) == [2] and get(2) == [2] and get(1) == [1] and done == [1, 2, 1]
    assert db.kept("nothing", 1, lambda: done.append("n")) is None and db.kept("nothing", 1, lambda: 5) is None  # also an empty answer


def test_an_answer_from_before_a_change_does_not_last(db):
    """Somebody starts to work it out, it changes meanwhile, and the old answer comes in last."""
    db.saved("it")
    key = db.stamps["it"]

    def work():
        db.saved("it")
        return "old"
    assert db.kept("it", key, work) == "old"
    assert db.kept("it", db.stamps["it"], lambda: "new") == "new"


def test_rows_as_tuples_and_as_dicts(db):
    db.x("INSERT INTO rejected(domain, at) VALUES ('a.com', 'x')")
    sql = "SELECT domain, at FROM rejected"
    for look in (lambda w: w(), elsewhere):
        assert look(lambda: db.q(sql, plain=True)) == [("a.com", "x")]
        assert look(lambda: db.q(sql)) == [{"domain": "a.com", "at": "x"}]  # and the next one is as usual


# ------------------------------------------------------------------ sums over the requests
def test_sums_over_your_requests_follow_every_request_however_it_is_stored(db):
    results, plan = Results(db, None, None), Planner(db, None, None)
    day = (utcnow() - timedelta(days=5)).isoformat()

    def right() -> list[dict]:
        since = (utcnow() - timedelta(days=30)).date().isoformat()
        got = elsewhere(lambda: results.registrars(30))
        assert got == results._registrars(since) == results.registrars(30)
        assert elsewhere(plan.record) == plan._record((utcnow() - timedelta(days=90)).date().isoformat())
        return got

    def ask(name, status, n=1):
        for _ in range(n):
            db.x("INSERT INTO attempts(kind, ref_id, at, domain, registrar, status, error_code, message, ms) VALUES ('race', 1, ?, ?, 'porkbun', ?, '', 'm', 90)",
                 (day, name, status))
    assert right() == []
    ask("one.com", "taken", 5)
    assert right()[0]["requests"] == 5
    ask("one.com", "caught")
    assert right()[0]["caught"] == 1 and plan.record()["com"] == (1, 1)
    db.fold()
    assert right()[0]["requests"] == 6
    ask("two.net", "taken", 3)
    assert right()[0]["requests"] == 9 and plan.record()["net"] == (0, 1)
    db.fold()
    db.pack("race", 1, db.last_request())  # the lines go into one packed piece
    assert db.one("SELECT COUNT(*) n FROM attempts")["n"] < 9 and right()[0]["requests"] == 9
    for i in range(6):  # as many as were deleted: no line may get the number of an old one
        ask("three.org", "taken")
        assert right()[0]["requests"] == 10 + i


# ------------------------------------------------------------------ the lists on the pages
def fresh(svc, key: str, part: str = ""):
    """What the page has to show, worked out now."""
    st = svc.db.setting(key) or {}
    rows = (st[part] if part else st).get("rows") or []
    return json.loads(to_json(svc.with_rivals(rows) if key == "droplists_state" else svc.mark(rows)))


def test_daily_drops_shows_every_change_at_once(client):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    db = svc.db

    def look() -> list[dict]:
        got = client.get("/api/drops?rows=true").json()["state"]["rows"]
        assert got == fresh(svc, "droplists_state") and client.get("/api/drops?rows=true").json()["state"]["rows"] == got
        assert "rows" not in client.get("/api/drops").json()["state"]
        return got
    assert client.get("/api/drops?rows=true").json()["state"]["rows"] == []
    db.set_setting("droplists_state", {"rows": names(300), "kept": 300, "ok": True})
    first = look()
    assert len(first) == 300 and first[1]["rivals"] is not None and "rivals" not in first[0]
    top = [r["domain"] for r in first]

    assert client.post("/api/rejected", json={"domains": top[:3]}, headers=H).status_code == 200
    assert [r["domain"] for r in look()] == top[3:]
    svc.rejected.remove(top[:3])
    assert len(look()) == 300

    svc.blocklist.keep("\n".join([top[4], "other.example"]).encode())
    assert [r["domain"] for r in look() if r.get("listed")] == [top[4]]
    db.set_setting("blocklist", {"enabled": False, "block": True})
    assert not any(r.get("listed") for r in look())

    before = look()[1]["rivals"]
    now = now_iso()
    db.many("INSERT INTO outcomes(domain, added_at, score, reason, tlds, expected_at, check_at) VALUES (?,?,?,'skipped',?,?,?)",
            [(f"gone{i}.com", now, first[1]["score"], first[1]["tlds"], "2026-12-22T12:10:00+00:00", now) for i in range(20)])
    for i in range(20):
        svc.results._found(f"gone{i}.com", {"result": "taken", "registered_at": "2026-12-22T12:10:01+00:00"})
    assert look()[1]["rivals"] > before

    db.set_setting("droplists_state", {"rows": names(150, type="one word"), "kept": 150, "ok": True})
    assert len(look()) == 150
    db.set_setting("droplists_state", {"rows": names(20), "kept": 20, "ok": True})  # short enough to be stored in one piece
    assert len(look()) == 20


def test_names_you_star_change_the_marks_on_the_list(client):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    rows = names(200)
    for i, r in enumerate(rows):
        r["domain"], r["type"], r["words"] = f"{'solar' if i < 20 else 'paper'}{i}.com", "keyword" if i < 20 else "brandable", "solar home" if i < 20 else f"paper w{i}"
    svc.db.many("INSERT INTO domain_scores(domain, score, grade, type, words, scored_at) VALUES (?,?,'B',?,?,'')",
                [(r["domain"], r["score"], r["type"], r["words"]) for r in rows])
    svc.db.set_setting("droplists_state", {"rows": rows, "ok": True})
    get = lambda: client.get("/api/drops?rows=true").json()["state"]["rows"]  # noqa: E731
    assert not any(r.get("taste") for r in get())
    assert client.post("/api/shortlist", json={"domains": [f"solar{i}.com" for i in range(12)]}, headers=H).status_code == 200
    got = get()
    assert got == fresh(svc, "droplists_state") and any(r.get("taste") for r in got[:20]) and not any(r.get("taste") for r in got[20:])


def test_a_run_shows_its_names_before_they_are_saved(client):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    svc.db.set_setting("droplists_state", {"rows": names(200), "ok": True})
    get = lambda: client.get("/api/drops?rows=true").json()["state"]  # noqa: E731
    assert len(get()["rows"]) == 200
    svc.drops.making, svc.drops.running = {"rows": names(130, type="new"), "still": names(3)}, True
    st = get()
    assert len(st["rows"]) == 133 and st["running"] and "still" not in st
    assert "rows" not in client.get("/api/drops").json()["state"]
    svc.db.set_setting("droplists_state", {"rows": names(140), "ok": True})
    svc.drops.making, svc.drops.running = {}, False
    assert len(get()["rows"]) == 140


@pytest.mark.parametrize("path, key, part", [("closeouts", "closeouts_state", "godaddy"), ("closeouts", "closeouts_state", "dynadot"), ("geo", "geo_state", "find"),
                                             ("geo", "geo_state", "paste"), ("words", "words_state", "find"), ("short", "short_state", "find"), ("brands", "brands_state", "find")])
def test_every_other_list_shows_its_changes_too(client, path, key, part):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    s = getattr(svc, path)
    if path != "closeouts":
        assert s.STATE_KEY == key
    ask = lambda q="?rows=true": client.get(f"/api/{path}{q}").json()["state"]  # noqa: E731
    assert not ask()[part].get("rows")
    svc.db.set_setting(key, {part: {"rows": names(160), "ok": True, "total": 7}})
    got = ask()[part]
    assert len(got["rows"]) == 160 and got["total"] == 7 and not got["running"]
    link = [r.pop("link") for r in got["rows"]] if part == "dynadot" else []  # lists saved before the app added links
    assert got["rows"] == fresh(svc, key, part) and all(x.endswith(r["domain"]) for x, r in zip(link, got["rows"]))
    assert ask("")[part]["total"] == 7 and "rows" not in ask("")[part]
    svc.rejected.add(["kept0.com"])
    assert len(ask()[part]["rows"]) == 159
    s.making[part] = {"rows": names(12, type="new"), "total": 8}  # scored, but not all looked up yet
    got = ask()[part]
    assert [r["domain"] for r in got["rows"]] == [f"kept{i}.com" for i in range(1, 12)] and got["total"] == 8
    svc.db.set_setting(key, {part: {"rows": names(170), "ok": True, "total": 9}})
    s.making.pop(part)
    got = ask()[part]
    assert len(got["rows"]) == 169 and got["total"] == 9
    svc.db.set_setting(key, {part: {"rows": [], "ok": True, "total": 0}})
    assert ask()[part]["rows"] == []


def test_a_list_asked_for_many_times_at_once_is_made_once(client, monkeypatch):  # noqa: F811
    login(client)
    svc = client.app.state.svc
    svc.db.set_setting("droplists_state", {"rows": names(300), "ok": True})
    made, mark = [], svc.mark
    monkeypatch.setattr(svc, "mark", lambda rows: made.append(len(rows)) or mark(rows))
    with ThreadPoolExecutor(6) as pool:
        got = list(pool.map(lambda _: svc.rows_of("droplists_state")[""], range(6)))
    assert made == [300] and all(x is got[0] for x in got)


async def test_the_first_screen_is_made_ready_unless_a_race_is_on(client):  # noqa: F811
    svc = client.app.state.svc
    svc.db.set_setting("droplists_state", {"rows": names(120), "ok": True})
    svc.races.racers = {1: object()}
    svc.scores.warm = lambda: True  # the sales figures have their own tests
    svc._own_warm = True

    async def a_moment():
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(svc.warm(), 1)
    await a_moment()
    assert "rows of droplists_state" not in svc.db._kept
    svc.races.racers = {}
    await a_moment()
    assert len(json.loads(svc.db._kept["rows of droplists_state"][1][""].text)) == 120


def test_ready_text_goes_in_as_it_is():
    x = [{"é": 1, "b": None}, {"c": [1, 2]}]
    for made, same in (({"a": Raw(x), "n": 1}, {"a": x, "n": 1}), ({"s": {"find": {"rows": Raw([]), "ok": True}}}, {"s": {"find": {"rows": [], "ok": True}}}),
                       (Raw(x), x), ({"a": Raw(x * 200)}, {"a": x * 200})):
        assert json.loads(to_json(made)) == same and to_json(made) == to_json(same)


# ------------------------------------------------------------------ names you hid, your taste, places, sales figures, results
def test_a_hidden_name_stays_hidden_when_someone_looks_meanwhile(db, monkeypatch):
    r, q = Rejected(db), db.q
    r.add(["a.com"])

    def slow(sql, *a, **k):
        got = q(sql, *a, **k)
        if sql == "SELECT domain FROM rejected" and len(got) == 1:
            r.add(["b.com"])  # after the names were read, before anyone has them
        return got
    monkeypatch.setattr(db, "q", slow)
    r.names()
    assert r.names() == {"a.com", "b.com"}
    r.remove(["a.com"])
    assert r.names() == {"b.com"}


def test_two_lists_at_once_learn_your_taste_once(db, monkeypatch):
    db.many("INSERT INTO shortlist(domain, added_at) VALUES (?,?)", [(f"solar{i}.com", now_iso()) for i in range(12)])
    db.many("INSERT INTO domain_scores(domain, score, grade, type, words, scored_at) VALUES (?,80,'A','keyword','solar home','')", [(f"solar{i}.com",) for i in range(12)])
    db.many("INSERT INTO domain_scores(domain, score, grade, type, words, scored_at) VALUES (?,80,'A','brandable','other','')", [(f"x{i}.com",) for i in range(300)])
    taste, learnt, q, at_once = Taste(db), [], db.q, threading.Barrier(4)

    def slow(sql, *a, **k):
        if "score >= 50" in sql:
            learnt.append(1)
        return q(sql, *a, **k)
    monkeypatch.setattr(db, "q", slow)

    def look(_):
        at_once.wait(10)
        return taste._learn()
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(look, range(4)))
    assert len(learnt) == 1 and got[0] and all(x == got[0] for x in got)
    db.x("INSERT INTO shortlist(domain, added_at) VALUES ('later.com', '2030-01-01')")
    taste._learn()
    assert len(learnt) == 2


def test_the_numbers_of_places_and_services_follow_your_changes(db, monkeypatch):
    geo = GeoService(db, None, None, None, None, None)
    first = geo.lists_summary()
    assert geo.lists_summary() is first and first == geo._summary()
    write = db.many
    monkeypatch.setattr(db, "many", lambda *a, **k: (geo.lists_summary(), write(*a, **k))[1])  # someone looks while it is saved

    def right():
        got = geo.lists_summary()
        assert got == geo._summary() and got != seen[-1]
        seen.append(got)
    seen = [first]
    geo.add_places("Zzyzx Springs, city, US, 100")
    right()
    geo.add_services("goat yoga")
    right()
    geo.set_service("goatyoga", False)
    right()
    geo.delete_service("goatyoga")
    right()
    place = db.one("SELECT name FROM geo_places WHERE custom=1")["name"]
    geo.set_place(place, enabled=False)
    right()
    geo.delete_place(place)
    right()
    geo.delete_place(db.one("SELECT name FROM geo_places WHERE custom=0 AND enabled=1 LIMIT 1")["name"])
    right()
    geo.restore()
    assert geo.lists_summary() == geo._summary() == first


def test_the_number_of_sales_figures_follows_a_new_set(db):
    assert SalesStats.summary(db) == {"keywords": 0, "extensions": 0}
    SalesStats.import_csv(db, KEYWORDS)
    assert SalesStats.summary(db) == {"keywords": 2, "extensions": 0}
    SalesStats.import_csv(db, "extension,1_year_sale_count,1_year_price_avg\n.com,100,900\n")
    assert SalesStats.summary(db) == {"keywords": 2, "extensions": 1}
    SalesStats.clear(db)
    assert SalesStats.summary(db) == {"keywords": 0, "extensions": 0}


def test_a_new_result_is_known_everywhere(db):
    results, now = Results(db, None, None), utcnow()
    assert Rivals.of(db) is Rivals.of(db)
    before = Rivals.of(db)
    db.x("INSERT INTO outcomes(domain, added_at, score, reason, tlds, expected_at) VALUES ('a.com', ?, 80, 'skipped', 0, '2026-12-22T12:10:00+00:00')", (now.isoformat(),))
    results._found("a.com", {"result": "free"})
    assert Rivals.of(db) is not before and Rivals.of(db).wanted(80, 0) < before.wanted(80, 0) and Rivals.of(db).seen == Rivals(db).seen


# ------------------------------------------------------------------ money
def test_a_purchase_while_the_totals_are_read_counts_at_once(db, monkeypatch):
    s = Spending(db)
    totals = s.totals

    def slow():
        got = totals()
        if not db.one("SELECT 1 FROM purchases"):  # bought after they were read
            db.x("INSERT INTO purchases(domain, tld, at, registrar, cost) VALUES ('a.com', 'com', ?, 'porkbun', 11)", (now_iso(),))
            s.fresh()
        return got
    monkeypatch.setattr(s, "totals", slow)
    s._now()
    assert s._now()[1]["day_names"] == 1


# ------------------------------------------------------------------ the window's own part
def test_what_the_window_asks_for_ahead_is_what_its_first_screen_shows(client):  # noqa: F811
    page = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    ahead = re.findall(r'"(/api/[^"]+)"', page)
    assert len(ahead) == 11 and "/api/whole/godaddy_closeouts/counts?f=" in page
    src = "".join((ROOT / "frontend/src" / f).read_text(encoding="utf-8") for f in ("pages/today.tsx", "shell.tsx", "login.tsx", "ui/list.tsx", "lib/store.ts"))
    for path in ahead:
        assert f'"{path}"' in src, f"nothing on the first screen asks for {path}"
    assert """'[{"min":70}]'""" in page and """'[{"min":70}]'""" in src
    login(client)
    for path in [*ahead, "/api/whole/godaddy_closeouts/counts?f=%5B%7B%22min%22%3A70%7D%5D"]:
        assert client.get(path).status_code == 200, path


def test_every_page_of_the_menu_is_there():
    shell, rest = ((ROOT / "frontend/src" / f).read_text(encoding="utf-8") for f in ("shell.tsx", "pages/rest.tsx"))
    menu = set(re.findall(r'\bto: "(/[a-z]*)"', shell[shell.index("NAV"):shell.index("PAGES = ")]))
    assert len(menu) == 27 and set(re.findall(r'"(/[a-z]+)": ', rest)) == menu - {"/"}


def test_old_databases_have_no_marks_to_trip_over(tmp_path):
    """The first look after a start finds a list that another run of the app saved."""
    one = DB(tmp_path / "t.db")
    one.set_setting("droplists_state", {"rows": names(200), "ok": True})
    Rejected(one).add(["kept0.com"])
    one.close()
    two = DB(tmp_path / "t.db")
    assert two.stamps == {} and Rejected(two).names() == {"kept0.com"} and len(two.setting("droplists_state")["rows"]) == 200
    two.close()
