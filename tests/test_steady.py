"""Version 0.14: account switching and crash recovery, practice mode, checks after a purchase, filters, short and brand
names, bulk prices, sale stages, reading names from accounts, the calendar and encrypted keys."""
import base64
import json
from datetime import timedelta
from types import SimpleNamespace as NS

import httpx
import pytest
from conftest import FakePool, FakeReg, NullNotifier
from test_catching import drops
from test_web import H, client, login  # noqa: F401

from dropcatch import calendar, importer, practice, quotes, selling, vault
from dropcatch.choice import Switch
from dropcatch.clock import utcnow
from dropcatch.confirm import Confirm
from dropcatch.db import DB, now_iso
from dropcatch.engine import Racer
from dropcatch.finder import Finder, clean_rules, fits
from dropcatch.jobs import cut_off, recover_names
from dropcatch.money import Spending
from dropcatch.namekinds import brand_value, short_value
from dropcatch.offers import Offers
from dropcatch.registrars import REGISTRARS
from dropcatch.registrars.base import CAUGHT, ERROR, TAKEN, CheckResult, RegisterResult, account_trouble, owned_rows, when
from dropcatch.shortlist import Rejected
from dropcatch.twins import Twins, near


def account(db, *keys):
    for k in keys:
        db.x("INSERT INTO accounts(registrar, config, enabled) VALUES (?, '{}', 1)", (k,))


class Broke(FakeReg):
    """An account without money."""
    async def _register(self, domain, years, coupon=""):
        self.calls += 1
        return RegisterResult(ERROR, "Insufficient funds in your account", "BALANCE", 200)


class Rdap:
    def __init__(self, stage, registered=None):
        self.answer = NS(stage=NS(value=stage), registered=registered, registrar="Other Inc")

    async def lookup_any(self, domain):
        return self.answer


# ------------------------------------------------------------------ catching
def test_what_counts_as_trouble_with_the_account():
    assert account_trouble(RegisterResult(ERROR, "Insufficient funds", "X", 200)) and account_trouble(RegisterResult(ERROR, "no", "X", 401))
    assert not account_trouble(RegisterResult(TAKEN, "Insufficient funds", "X", 200)) and not account_trouble(RegisterResult(ERROR, "try again", "PENDING", 200))


async def test_another_account_takes_over_when_one_has_no_money(db):
    account(db, "godaddy", "porkbun")
    a, b = Broke("godaddy"), FakeReg("porkbun", [CAUGHT])
    pool = FakePool([a, b])
    switch = Switch(db, pool)
    r = Racer(db, "race", 1, ["bluefox.com"], [a], 20, utcnow() + timedelta(seconds=30))

    async def done(domain, reg, res):
        switch(r, domain, reg, res)
    r.on_result = done
    assert await r.run() == {"bluefox.com": "porkbun"} and a.calls >= Switch.REFUSALS
    assert db.one("SELECT domain, registrar FROM decisions WHERE do='switched'") == {"domain": "bluefox.com", "registrar": "porkbun"}


def test_no_swap_while_the_old_account_has_an_order(db):
    a, b = FakeReg("a"), FakeReg("b")
    r = Racer(db, "race", 1, ["x.com"], [a], 20, utcnow())
    a._orders["x.com"] = (0, None)
    assert not r.swap(a, b)
    a._orders.clear()
    assert r.swap(a, b) and r.registrars == [b]


def test_better_names_get_more_requests(db):
    r = Racer(db, "race", 1, ["a.com", "b.com"], [FakeReg("a")], 20, utcnow(), scores={"a.com": 98, "b.com": 70})
    assert r.share("a.com") > 3 * r.share("b.com") > 0


async def test_connections_are_opened_once_and_a_failure_is_no_problem():
    reg, n = FakeReg("a"), []

    async def opened(k):
        n.append(k)
        raise httpx.ConnectError("down")
    reg._warm = opened
    assert await reg.warm(2) is False and await reg.warm(2) is True and n == [2]


async def test_the_next_best_name_takes_the_place_of_a_renewed_one(db):
    svc, row, _ = drops(db, buy_a_day=1, buy_tlds=0)
    rows = [row("bestname.com", 97), row("nextname.com", 93)]
    await svc._act(rows, svc.config())
    db.set_setting("droplists_state", {"rows": rows})
    names = lambda: {x["domain"] for x in db.q("SELECT domain FROM watches WHERE mode='auto'")}  # noqa: E731
    assert names() == {"bestname.com"}
    assert svc.fell_out("bestname.com", "the owner renewed it") == ["nextname.com"] and "nextname.com" in names()
    assert svc.fell_out("stranger.com", "x") == []


async def test_a_request_cut_off_by_a_crash_is_looked_up_afterwards(db):
    account(db, "porkbun")
    reg = FakeReg("porkbun")
    long_ago = (utcnow() - timedelta(hours=1)).isoformat()
    db.x("INSERT INTO races(domains, registrars, interval_ms, max_seconds, status, started_at) VALUES (?, '[\"porkbun\"]', 500, 60, 'running', ?)",
         (json.dumps(["bluefox.com", "greenfox.com"]), long_ago))
    names = cut_off(db)
    assert names == [("bluefox.com", "race"), ("greenfox.com", "race")]

    async def owned(domain):
        return domain == "bluefox.com"
    reg._owned = owned
    n = NullNotifier()
    assert await recover_names(db, FakePool([reg]), n, names) == {"bluefox.com": "porkbun"} and len(n.sent) == 1
    assert db.one("SELECT registrar FROM portfolio WHERE domain='bluefox.com'")["registrar"] == "porkbun"
    assert await recover_names(db, FakePool([reg]), n, names) == {}  # not twice


# ------------------------------------------------------------------ buying safely
async def test_practice_mode_reports_only_what_is_certain(db):
    old = (utcnow() - timedelta(hours=3)).isoformat()
    for d, how in (("free.com", "free"), ("nobody.com", "race"), ("wanted.com", "race")):
        practice.Practice.note(db, d, how, "porkbun", 10, 96, old)
    p = practice.Practice(db, Rdap("available"))
    await p.look({"domain": "nobody.com", "outcome": None})
    p.rdap = Rdap("registered")
    await p.look({"domain": "wanted.com", "outcome": None})
    r = p.report()
    assert (r["names"], r["sure"], r["contested"], r["cost"]) == (3, 2, 1, 20)
    await p.look({"domain": "nobody.com", "outcome": "free"})
    assert db.one("SELECT outcome FROM practice WHERE domain='nobody.com'")["outcome"] == "stayed"


async def test_a_purchase_is_looked_for_in_the_account(db):
    s = Spending.of(db)
    s.record("here.com", "porkbun", 10)
    s.record("gone.com", "porkbun", 10)
    reg = FakeReg("porkbun")

    async def owned(domain):
        return domain == "here.com"
    reg._owned = owned
    n = NullNotifier()
    c = Confirm(db, FakePool([reg]), Rdap("available"), n)
    rows = {r["domain"]: r for r in db.q("SELECT * FROM purchases")}
    assert c.due() == []  # bought a moment ago
    assert await c.look(rows["here.com"]) == "yes" and await c.look(rows["gone.com"]) is None and not n.sent
    assert await c.look({**rows["gone.com"], "looks": 9}) == "no" and "not in your account" in n.sent[0][1]


async def test_the_price_of_the_next_years_is_shown_before_buying(db):
    reg = FakeReg("porkbun")

    async def check(domain):
        return CheckResult(True, 2.0, renewal=30.0)
    reg._check = check
    q = quotes.price(db, reg, "bluefox.com", await reg.check("bluefox.com"))
    assert q["price"] == 2 and q["renewal"] == 30 and "15 times" in q["warning"] and not q["renewal_usual"]
    assert quotes.warning(10, 11) is None and quotes.warning(10, 11, True)
    assert quotes.price(db, FakeReg("porkbun"), "bluefox.com", CheckResult(True))["renewal_usual"]


def test_nearly_the_same_names(db):
    assert near("bluefox", "bluefix") and near("bluefox", "blufeox") and near("bluefox", "blueffox") and not near("bluefox", "redfoxy") and not near("cat", "car")
    db.x("INSERT INTO portfolio(domain) VALUES ('bluefox.com')")
    t = Twins(db)
    assert {d: t.of(d)[0]["how"] for d in ("bluefox.net", "blue-fox.com", "bluefoxes.com")} == {
        "bluefox.net": "the same name in .com", "blue-fox.com": "the same name without the hyphen", "bluefoxes.com": "the same word, singular or plural"}
    assert t.of("bluefox.com") == [] and t.of("harbor.com") == []


# ------------------------------------------------------------------ finding
def test_filter_rules():
    row = {"domain": "bluefox.com", "sld": "bluefox", "tld": "com", "score": 85, "parts": 2, "kind": "closeout", "price": "$11", "tlds": 4}
    ok = lambda **r: fits(clean_rules(r), row)  # noqa: E731
    assert ok(tlds=["com"], words=[2], max_len=12, min_score=80) and ok(starts="blue") and ok(contains=["fox"]) and ok(max_price=11) and ok(min_tlds=4)
    assert not (ok(tlds=["ai"]) or ok(words=[1]) or ok(max_len=6) or ok(min_score=86) or ok(ends="cat") or ok(max_price=10) or ok(min_tlds=5))


async def test_a_filter_can_ask_for_a_strong_estimate(db):
    assert [clean_rules({"strength": v})["strength"] for v in (3, "3", 2, "2", 1, "", None, "x", 9)] == [3, 3, 2, 2, 0, 0, 0, 0, 0]
    known, asked = {"bluefox.com": 3, "redfox.com": 2, "oldfox.com": 1, "greenfox.com": 3}, []
    n = NullNotifier()
    f = Finder(db, n, strengths=lambda names: asked.append(names) or known)  # nothing is known about oddfox.com
    lists = lambda *names: db.set_setting("droplists_state", {"rows": [{"domain": d, "score": 90, "words": ["a", "b"], "kind": "expiring"} for d in names]})  # noqa: E731
    lists("bluefox.com", "redfox.com", "oldfox.com", "oddfox.com")
    found = lambda v: {r["domain"] for r in f.matches(clean_rules({"strength": v}))}  # noqa: E731
    assert found(3) == {"bluefox.com"} and found(2) == {"bluefox.com", "redfox.com"} and len(asked) == 2
    assert len(found(0)) == 4 and len(asked) == 2  # no estimates are worked out for a filter without this rule
    f.save({"name": "Sure ones", "rules": {"min_score": 80, "strength": 3}})
    await f.check()
    lists("bluefox.com", "redfox.com", "oldfox.com", "oddfox.com", "greenfox.com", "newfox.com")
    await f.check()
    assert n.sent == [("filter", "1 new name for Sure ones")]


async def test_a_new_name_that_fits_is_told_once_and_hidden_ones_never(db):
    n, rej = NullNotifier(), Rejected(db)
    f = Finder(db, n, rej)
    row = lambda d: {"domain": d, "score": 90, "words": ["a", "b"], "kind": "expiring"}  # noqa: E731
    db.set_setting("droplists_state", {"rows": [row("bluefox.com")]})
    f.save({"name": "Mine", "rules": {"tlds": ["com"], "min_score": 80}})
    await f.check()
    assert not n.sent  # it was there when you made the filter
    rej.add(["greenfox.com"])
    db.set_setting("droplists_state", {"rows": [row("bluefox.com"), row("redfox.com"), row("greenfox.com"), row("redfox.net")]})
    await f.check()
    assert len(n.sent) == 1 and n.sent[0] == ("filter", "1 new name for Mine")
    await f.check()
    assert len(n.sent) == 1


def test_short_and_brand_names():
    assert short_value("abc") and short_value("1234") and not short_value("bluefox")
    assert (brand_value("fallora") or [0])[0] and not brand_value("xkqzrt") and not brand_value("house")


def test_the_word_counts_file_matches_the_lists():
    from pathlib import Path

    from dropcatch import words
    saved = json.loads((Path(words.__file__).parent / "scoring" / "data" / "word_counts.json").read_text(encoding="utf-8"))
    lex = words.lexicon()
    assert saved == {k: {"name": n, "words": len(lex[k]), "base": sum(1 for v in lex[k].values() if not v[1])} for k, n in words.LANGS.items()}


# ------------------------------------------------------------------ selling
def test_prices_for_many_names():
    row = lambda i, **k: {"id": i, "domain": f"n{i}.com", "status": "owned", "score": 80, "asking": None, "floor": None, "paid": 10, "suggest": {"price": 2000, "low": 1200, "high": 3500, "strength": 3}, **k}  # noqa: E731
    p = selling.price_plan([row(1), row(2, asking=500), row(3, suggest=None), row(4, status="sold"), row(5, paid=4000)])
    got = {r["id"]: r for r in p["rows"]}
    assert set(got) == {1, 5} and p["skipped"] == {"priced": 1, "unknown": 1}
    assert got[1]["asking"] == 2000 and got[1]["floor"] == 1200 and got[5]["asking"] > 4800 and got[5]["floor"] >= 4000
    assert {r["id"] for r in selling.price_plan([row(2, asking=500)], only_empty=False)["rows"]} == {2}
    with pytest.raises(ValueError):
        selling.price_plan([], "times", 0)


def test_counter_offers_step_down_and_stop_at_the_lowest_price():
    r = {"amount": 1000, "asking": 3000, "floor": 1500, "reply": None}
    c = Offers.counters(r)
    gaps = [a - b for a, b in zip([3000, *c["steps"]], c["steps"])]
    assert c["price"] == 2400 and gaps == sorted(gaps, reverse=True) and min(c["steps"]) >= 1500
    assert Offers.counters({**r, "amount": 3000})["accept"] and Offers.counters({**r, "reply": 2000})["price"] < 2000
    assert Offers.counters({**r, "amount": None}) is None


def test_a_sale_from_first_contact_to_handover(db):
    db.x("INSERT INTO portfolio(domain, asking) VALUES ('bluefox.com', 3000)")
    o = Offers(db)
    i = o.add({"domain": "bluefox.com", "who": "Ann", "amount": 1000})
    o.edit(i, {"status": "accepted", "agreed": 2500})
    assert o.summary()["moving"] == 1 and o.drafts(i)[0]["kind"] == "pay"
    o.edit(i, {"status": "paid"})
    assert o.drafts(i)[0]["kind"] == "move"
    o.note(i, "Sent the transfer code")
    o.edit(i, {"status": "transferred"})
    p = db.one("SELECT status, sold_price FROM portfolio WHERE domain='bluefox.com'")
    assert p == {"status": "sold", "sold_price": 2500} and len(o.events(i)) == 5


def test_reading_dates_and_names_from_registrar_answers():
    assert owned_rows([{"DomainName": "A.com", "ExpirationDate": "2027-01-02T00:00:00Z"}, "b.net", 5]) == [
        {"domain": "a.com", "expires": when("2027-01-02T00:00:00Z"), "registered": None}, {"domain": "b.net", "expires": None, "registered": None}]
    assert when("1798761600")[:10] == when(1798761600000)[:10] == "2027-01-01" and when("never") is None


async def test_names_come_from_the_account_page_by_page(db, respx_mock):
    account(db, "porkbun")
    pages = [[{"domain": f"n{i}.com", "expireDate": "2027-05-01 10:00:00"} for i in range(1000)], [{"domain": "last.com"}]]
    respx_mock.post(url__regex=r".*/domain/listAll").mock(side_effect=lambda q: httpx.Response(200, json={
        "status": "SUCCESS", "domains": pages[int(json.loads(q.content)["start"]) // 1000]}))
    reg = REGISTRARS["porkbun"](contact={}, api_key="a", secret_key="b")
    db.x("INSERT INTO portfolio(domain, asking) VALUES ('last.com', 900)")
    got = await importer.look(db, FakePool([reg]), "porkbun")
    assert len(got["rows"]) == 1001 and got["new"] == 1000 and got["rows"][0]["expires"].startswith("2027-05-01")
    assert importer.take(db, "porkbun", got["rows"]) == {"added": 1000, "updated": 1}
    assert db.one("SELECT asking, registrar FROM portfolio WHERE domain='last.com'") == {"asking": 900, "registrar": "porkbun"}
    with pytest.raises(ValueError, match="paste"):
        await importer.look(db, FakePool([FakeReg("x")]), "x")


def test_the_calendar_file_keeps_its_entry_numbers(db):
    db.x("INSERT INTO portfolio(domain, registrar, expires, renewal) VALUES ('bluefox.com', 'porkbun', ?, 11)", ((utcnow() + timedelta(days=40)).isoformat(),))
    a, b = calendar.ics(calendar.events(db)), calendar.ics(calendar.events(db))
    text = a.decode() if isinstance(a, bytes) else a
    uid = [x for x in text.splitlines() if x.startswith("UID")]
    assert text.startswith("BEGIN:VCALENDAR") and len(uid) == 1 and uid[0] in (b.decode() if isinstance(b, bytes) else b) and "Renew bluefox.com" in text
    assert calendar.events(db)[0]["text"].startswith("Porkbun") and calendar.events(db, ["drop"]) == [] and all(len(x.encode()) <= 75 for x in text.split("\r\n"))


# ------------------------------------------------------------------ keys
def test_keys_are_encrypted_in_the_file_and_read_back(tmp_path, monkeypatch):
    p = tmp_path / "k.db"
    monkeypatch.setattr(vault, "crypt", None)  # on Windows too: start with a file of an older version
    db = DB(p)
    db.save_account("porkbun", {"api_key": "plainkey123", "secret_key": "plainsecret456"}, True)
    db.close()
    turn = lambda data, decrypt: bytes(x ^ 90 for x in data)  # noqa: E731
    monkeypatch.setattr(vault, "crypt", turn)
    db = DB(p)  # an update meets keys stored by an older version
    assert db.account("porkbun")["config"]["api_key"] == "plainkey123"
    raw = b"".join(f.read_bytes() for f in tmp_path.iterdir())
    assert b"plainkey123" not in raw and b"plainsecret456" not in raw and vault.MARK.encode() in raw and not db.lost_keys()
    db.close()

    def refuse(data, decrypt):
        raise OSError("another PC")
    monkeypatch.setattr(vault, "crypt", refuse)
    vault._plain.clear()
    db = DB(p)
    assert db.lost_keys() and db.account("porkbun")["config"]["api_key"] == ""
    vault._plain.clear()


@pytest.mark.skipif(not vault.available(), reason="Windows only")
def test_windows_own_encryption():
    v = vault.seal("secret-1")
    assert v.startswith(vault.MARK) and b"secret-1" not in base64.b64decode(v[len(vault.MARK):])
    vault._plain.clear()
    assert vault.unseal(v) == "secret-1"


# ------------------------------------------------------------------ over the web
def test_the_new_pages_answer(client):  # noqa: F811
    login(client)
    get, send = (lambda u: client.get(u).json()), (lambda m, u, **b: client.request(m, u, json=b, headers=H))
    assert send("PUT", "/api/practice", on=True).status_code == 200 and get("/api/practice")["on"] and get("/api/summary")["practice"]
    send("PUT", "/api/practice", on=False)
    fid = send("POST", "/api/filters", name="A", rules={"tlds": ["com"]}).json()["id"]
    assert send("POST", "/api/filters/try", rules={"tlds": ["com"]}).status_code == 200 and send("DELETE", f"/api/filters/{fid}").status_code == 200
    send("POST", "/api/rejected", domains=["bluefox.com"])
    assert [r["domain"] for r in get("/api/rejected")["rows"]] == ["bluefox.com"]
    send("POST", "/api/rejected/remove", domains=["bluefox.com"])
    assert get("/api/rejected")["rows"] == []
    client.post("/api/portfolio", json={"domains": "bluefox.com"}, headers=H)
    pid = get("/api/portfolio")["rows"][0]["id"]
    assert send("POST", "/api/portfolio/prices", rows=[{"id": pid, "asking": 2000, "floor": 3000}]).status_code == 400
    assert send("POST", "/api/portfolio/prices", rows=[{"id": pid + 1, "asking": 9, "floor": 1}, {"id": pid, "asking": 2000, "floor": 1200}]).json()["saved"] == 1  # the other was removed meanwhile
    assert send("POST", "/api/portfolio/prices/preview", only_empty=True).json()["skipped"]["priced"] == 1
    oid = send("POST", "/api/offers", domain="bluefox.com", amount=900).json()["id"]
    assert get(f"/api/offers/{oid}/counter")["counter"]["price"] and get(f"/api/offers/{oid}/events")
    assert client.get("/api/offers/999/counter").status_code == 404 and get("/api/decisions")["rows"] == []
    assert client.get("/api/calendar.ics").text.startswith("BEGIN:VCALENDAR") and "config" in get("/api/short") and "config" in get("/api/brands")
    assert now_iso()


async def test_background_reading_waits_for_an_answer_but_not_for_ever():
    import asyncio
    import threading
    import time

    from dropcatch import aside
    out, go = [], asyncio.Event()

    async def page(scope, receive, send):
        out.append(aside.answering())  # an answer doesn't wait for itself
        await go.wait()
    task = asyncio.create_task(aside.Answering(page)({"type": "http"}, None, None))
    await asyncio.sleep(0.01)
    done = []
    t = threading.Thread(target=lambda: done.extend(aside.politely(range(3), 1)))
    start = time.monotonic()
    t.start()
    await asyncio.sleep(0.05)
    assert out == [False] and len(done) < 3
    go.set()
    await task
    await asyncio.to_thread(t.join, 20)
    assert done == [0, 1, 2] and not aside._busy and time.monotonic() - start < 15
