"""Likely profit, possible buyers, and a rehearsal of a drop."""
import asyncio
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
import respx
from conftest import NullNotifier

from dropcatch import buyers, rehearsal
from dropcatch.advice import Advisor
from dropcatch.buyers import Buyers, judge
from dropcatch.clock import utcnow
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.rehearsal import Rehearsal
from dropcatch.rivals import Use


# ------------------------------------------------------------------ likely profit
def test_a_name_others_use_is_worth_more_than_one_nobody_wants(db, monkeypatch):
    a = Advisor(db, SimpleNamespace(score=lambda d, save: SimpleNamespace(score=75), sales=lambda: None))
    monkeypatch.setattr(a, "price", lambda d: {"price": 2000, "low": 1000, "high": 4000, "chance": 0.02, "strength": 3, "why": []} if d != "none.com" else None)
    Use(db).save([{"domain": "used.com", "all_list": ["net", "io"]}, {"domain": "quiet.com", "all_list": []}])
    w = a.worths(["used.com", "quiet.com", "none.com"])
    assert w["used.com"]["income"] > 2 * w["quiet.com"]["income"] > 0 and w["quiet.com"]["years"] == 1 and w["used.com"]["years"] == 5 and "none.com" not in w
    assert w["quiet.com"]["income"] < w["quiet.com"]["cost"]  # not worth buying on average
    s = a.short(["used.com", "none.com"])
    assert s["used.com"][5:] == [w["used.com"]["income"], w["used.com"]["cost"]] and s["none.com"] is None


# ------------------------------------------------------------------ buyers
def test_what_a_front_page_says():
    long = "We build roofs for houses all over the country and have done so since 1987. " * 3
    kind = lambda url, page, status=200: judge("acme.net", url, status, page)["kind"]  # noqa: E731
    assert kind("https://www.acme.net/", f"<title>Acme Roofing</title><p>{long}") == "site"
    assert kind("https://acme.net/", "<title>acme.net</title>This domain is for sale. Make an offer") == "sale"
    assert kind("https://www.hugedomains.com/x", f"<title>Acme</title>{long}") == "sale"
    assert kind("https://acme-group.com/", f"<title>Acme Group</title>{long}") == "moved"
    assert kind("https://acme.net/", "<title>Welcome to nginx!</title>") == "empty" and kind("https://acme.net/", "", 200) == "empty" and kind("https://acme.net/", "x", 404) == "empty"
    assert kind("https://acme.net/", "<title>Just a moment</title>", 403) == "site"  # it protects itself, so somebody runs it
    assert kind("https://acme.net/", f"<title>Acme Homes</title><p>Houses: this home is for sale. {long * 40}") == "site"  # sells houses, not the name


@respx.mock
async def test_buyers_are_found_once_and_kept(db, monkeypatch):
    seen = []

    async def public(host):
        seen.append(host)
        return host != "acme.io"
    monkeypatch.setattr(buyers, "public", public)
    respx.get("https://acme.net/").mock(return_value=httpx.Response(301, headers={"location": "https://acme-group.com/"}))
    respx.get("https://acme-group.com/").mock(return_value=httpx.Response(200, html="<title>Acme Group</title>" + "words and more words " * 9))
    respx.get("https://acme.org/").mock(side_effect=httpx.ConnectError("no certificate"))
    respx.get("http://acme.org/").mock(return_value=httpx.Response(200, html="<title>Acme Club</title>" + "words and more words " * 9))

    async def count(domain):
        return ["net", "org", "io"]
    b = Buyers(db, count)
    assert b.known("acme.com") is None
    got = await b.look("acme.com")
    assert [(r["domain"], r["kind"]) for r in got["rows"]] == [("acme.org", "site"), ("acme.net", "moved"), ("acme.io", "none")]
    assert got["rows"][1]["to"] == "acme-group.com" and b.known("acme.com") == got and Use(db).taken("acme.com") == ["net", "org", "io"]


async def test_names_that_point_at_your_own_network_are_not_opened():
    assert not await buyers.public("127.0.0.1") and not await buyers.public("192.168.1.1") and not await buyers.public("localhost")


async def test_buyers_are_looked_up_ahead(db, monkeypatch):
    """What you starred, watch or own first, then the best of the lists, once each and never more than a day's share."""
    now, online, busy, asked = buyers.now_iso(), [False], [True], []
    db.x("INSERT INTO shortlist(domain, added_at, note) VALUES ('star.com', ?, '')", (now,))
    db.x("INSERT INTO watches(domain, registrar, mode, status) VALUES ('watch.com', 'fake', 'notify', 'expired'), ('gone.com', 'fake', 'notify', 'lost')")
    db.x("INSERT INTO portfolio(domain, status) VALUES ('mine.com', 'owned'), ('sold.com', 'sold')")
    db.x("INSERT INTO rejected(domain, at) VALUES ('hidden.com', ?)", (now,))
    rows = [{"domain": "good.com", "score": 80, "all_list": ["net"]}, {"domain": "best.com", "score": 95, "all_list": ["io"], "quick": True}, {"domain": "hidden.com", "score": 99},
            {"domain": "taken.com", "score": 90, "status": "taken"}, {"domain": "weak.com", "score": 50}]

    async def count(domain):
        asked.append(domain)
        await asyncio.sleep(.01)
        if domain == "watch.com":
            raise RuntimeError("down")
        return []

    async def public(host):
        return online[0]

    async def visit(client, name):
        return {"domain": name, "kind": "site", "title": "", "to": None}
    for k, v in {"public": public, "visit": visit, "FIRST": 0, "PAUSE": 0, "REST": .01}.items():
        monkeypatch.setattr(buyers, k, v)
    b = Buyers(db, count, listed=lambda: rows, busy=lambda: busy[0])
    assert b.due() == [("star.com", None), ("watch.com", None), ("mine.com", None), ("best.com", None), ("good.com", ["net"])]
    db.set_setting("buyers", {"auto": False})
    task = asyncio.create_task(b.loop())
    for step in (lambda: busy.__setitem__(0, False), lambda: db.set_setting("buyers", {"auto": True}), lambda: online.__setitem__(0, True)):
        await asyncio.sleep(.05)
        assert not asked  # a race is close, switched off, no connection
        step()
    for _ in range(200):
        await asyncio.sleep(.01)
        if b.known("good.com"):
            break
    assert asked == ["star.com", "watch.com", "mine.com", "best.com"] and b.known("good.com")["rows"][0]["domain"] == "good.net" and not b.due()
    task.cancel()
    asked.clear()
    assert (await asyncio.gather(b.look("star.com"), b.look("star.com")))[0] and asked == ["star.com"]  # pressed twice, done once
    monkeypatch.setattr(buyers, "A_DAY", 4)
    b._failed.clear()
    assert b.due() == []  # four today already


# ------------------------------------------------------------------ rehearsal
class Times:
    def __init__(self, at):
        self.at = at

    def on(self):
        return True

    def expect(self, domain, start, end):
        return {"from": self.at - timedelta(seconds=0.5), "at": self.at, "to": self.at + timedelta(seconds=0.5), "how": ""} if domain != "unplaced.com" else None


@pytest.fixture
def stage(db, monkeypatch):
    monkeypatch.setattr(rehearsal, "EARLY", timedelta(seconds=0.3))
    monkeypatch.setattr(rehearsal, "LATE", timedelta(seconds=0.3))
    monkeypatch.setattr(rehearsal, "SETTLE", 1)
    at = utcnow() + timedelta(seconds=150)
    day = at.date().isoformat()
    names = ["free.com", "raced.com", "early.com", "renewed.com", "unplaced.com"]
    plan = SimpleNamespace(names=lambda: (day, [{"domain": d, "score": 80} for d in names]), report=lambda: {"rows": [{"domain": "free.com", "account": "porkbun"}]})
    times = Times(at)

    class Rdap:
        async def lookup(self, d):
            if d == "free.com":
                return DomainState(d, Stage.AVAILABLE)
            when = {"raced.com": times.at, "early.com": times.at - timedelta(seconds=20)}.get(d, times.at - timedelta(days=400))
            return DomainState(d, Stage.ACTIVE, registered=when)

    async def nothing():
        return {}
    n = NullNotifier()
    r = Rehearsal(db, plan, times, SimpleNamespace(run=nothing, state=lambda: {"rows": {"porkbun": {"ms": 40}}}),
                  SimpleNamespace(measure=nothing, status=lambda: {"ok": True, "wrong": False, "offset": 0}), Rdap(), n)
    return r, times, n


async def test_a_rehearsal_sends_nothing_real_and_compares_with_the_registry(stage, db):
    r, times, n = stage
    st = r.plan()
    assert [x["domain"] for x in st["names"]] == ["free.com", "raced.com", "early.com", "renewed.com"] and r.due()
    times.at = utcnow() + timedelta(seconds=1)
    day = r.state()["day"]
    r._save(day=times.at.date().isoformat())
    rep = (await r.run())["report"]
    got = {x["domain"]: x for x in rep["rows"]}
    assert {d: x["end"] for d, x in got.items()} == {"free.com": "free", "raced.com": "close", "early.com": "late", "renewed.com": "kept"}, (day, got)
    assert got["free.com"]["account"] == "porkbun" and got["raced.com"]["sent"] >= 3 and abs(got["raced.com"]["gap"]) < 1
    assert db.one("SELECT COUNT(*) n FROM attempts")["n"] == 0 and db.one("SELECT COUNT(*) n FROM purchases")["n"] == 0
    assert n.sent == [("plan", "Your rehearsal is ready")] and not r.due()


async def test_a_rehearsal_can_be_called_off_and_needs_names(stage):
    r, times, _ = stage
    r.plan()
    assert r.cancel()["status"] == "cancelled" and not r.due()
    times.at = utcnow()  # too late for today's names
    with pytest.raises(ValueError):
        r.plan()
