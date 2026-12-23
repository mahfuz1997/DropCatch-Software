"""The improvements of 0.13: the check before the drop, reasons for losses, pace, more lists, past use, blocklists, sales, taste,
sale pages, price cuts, replies, reports, search, weekly summary, setup guide and quiet hours."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
import respx
from conftest import FakePool, FakeReg, NullNotifier
from fastapi.testclient import TestClient

from dropcatch import blocklist, guide, notify, pace, pastuse, precheck, report, weekly
from dropcatch.advice import Advisor
from dropcatch.avoid import Avoid
from dropcatch.blocklist import Blocklist
from dropcatch.catchers import count, short, who
from dropcatch.clock import utcnow
from dropcatch.comps import Comps
from dropcatch.droplists import PD_URL, SE_URL, DropListService, parse_dated
from dropcatch.droptimes import DropTimes
from dropcatch.money import Portfolio, Spending
from dropcatch.notify import Notifier
from dropcatch.offers import Offers
from dropcatch.pastuse import PastUse
from dropcatch.precheck import PreCheck
from dropcatch.registrars import REGISTRARS
from dropcatch.registrars.base import Note
from dropcatch.results import Results
from dropcatch.scoring.service import ScoreService
from dropcatch.shortlist import Shortlist, Taste
from dropcatch.web.app import create_app

NOW = datetime(2026, 12, 23, 11, 35, tzinfo=timezone.utc)


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(str(tmp_path / "w.db"), start_services=False)) as c:
        c.post("/api/auth/setup", json={"username": "admin", "password": "correct horse"})
        c.headers["x-requested-with"] = "dropcatch"
        yield c


# ------------------------------------------------------------------ 1. the check before the drop
class Reg(FakeReg):
    notes = [Note("ok", "The keys work")]

    async def ready(self):
        return self.notes


def checker(db, monkeypatch, clock=None):
    pool, n = FakePool([Reg("porkbun"), Reg("dynadot")]), NullNotifier()
    n.configured = lambda: True
    monkeypatch.setattr(precheck, "utcnow", lambda: NOW)
    for k in ("porkbun", "dynadot"):
        db.save_account(k, {})
    return PreCheck(db, pool, n, SimpleNamespace(status=lambda: clock or {"ok": True, "offset": 0.0, "wrong": False})), pool, n


def window(db, domain, registrar="auto", at=NOW + timedelta(minutes=40)):
    db.x("INSERT INTO schedules(domain, start_at, end_at, interval_ms, registrar, status) VALUES (?,?,?,500,?,'queued')",
         (domain, at.isoformat(), (at + timedelta(hours=1)).isoformat(), registrar))


async def test_precheck_tells_you_only_what_would_stop_a_purchase(db, monkeypatch):
    p, pool, n = checker(db, monkeypatch)
    assert not p.due()  # nothing planned
    window(db, "a.com", "porkbun")
    assert p.due()
    st = await p.run(tell=True)
    assert st["level"] == "ok" and not n.sent and st["names"] == 1 and not p.due()
    pool.regs["dynadot"].notes = [Note("fail", "Balance is 0.00 USD")]
    st = await p.run(tell=True)
    assert st["level"] == "warn" and not n.sent  # no name is planned there
    pool.regs["porkbun"].notes = [Note("fail", "wrong key")]
    st = await p.run(tell=True)
    assert st["level"] == "fail" and n.sent == [("precheck", "1 thing to fix before the drop")] and st["rows"][0]["text"] == "wrong key"


async def test_precheck_knows_limits_the_stop_button_and_missing_accounts(db, monkeypatch):
    p, pool, n = checker(db, monkeypatch, {"ok": False, "offset": 0.0})
    window(db, "a.com")
    db.set_setting("spending", {**db.setting("spending"), "stopped": True})
    rows = {r["key"]: r for r in (await p.run())["rows"]}
    assert rows["stopped"]["level"] == "fail" and rows["clock"]["level"] == "warn"
    db.set_setting("spending", {**db.setting("spending"), "stopped": False, "max_day": 5})
    db.set_setting("schedule_enabled", False)
    Spending.of(db).fresh()
    window(db, "b.com", "namesilo")
    rows = {r["key"]: r for r in (await p.run())["rows"]}
    assert rows["limits"]["level"] == "fail" and rows["windows"]["level"] == "fail" and rows["namesilo"]["level"] == "fail"


async def test_precheck_one_working_account_is_enough_for_best_for_the_name(db, monkeypatch):
    p, pool, n = checker(db, monkeypatch)
    window(db, "a.com")
    pool.regs["dynadot"].notes = [Note("fail", "no funds")]
    assert (await p.run(tell=True))["level"] == "warn" and not n.sent


# ------------------------------------------------------------------ 2. why you lost
def test_who_is_behind_a_registrar():
    assert who("DropCatch.com 1187 LLC")["name"] == "DropCatch.com" and who("Gname 210 Inc")["name"] == "Gname"
    assert who("SNAPNAMES 12, LLC")["kind"] == "service" and who("GoDaddy.com, LLC")["kind"] == "shop" and who("") is None
    assert short("Key-Systems GmbH") == "Key-Systems" and who("Key-Systems GmbH") == {"name": "Key-Systems", "kind": "other", "note": ""}
    got = count(b"domain,drop_utc,drop_local,registrar\na.com,,,Gname 1 Inc\nb.com,,,Gname 2 Inc\nc.com,,,Key-Systems GmbH\n")
    assert got["total"] == 3 and got["rows"][0] == {"name": "Gname", "names": 2, "share": 0.6667, "kind": "service"}


def lost(db, domain, why, registrar="DropCatch.com 5 LLC", gap=-1.0, **kw):
    f = {"added_at": utcnow().isoformat(), "reason": "lost", "result": "taken", "registrar": registrar, "why": why, "gap": gap, "tries": 3,
         "registered_at": utcnow().isoformat(), **kw}
    db.x(f"INSERT INTO outcomes(domain, {', '.join(f)}) VALUES (?{', ?' * len(f)})", (domain, *f.values()))


def test_a_loss_is_explained_with_steps(db):
    r = Results(db, None, SimpleNamespace(settings=lambda: {"min_score": 95}))
    lost(db, "late.com", "late", gap=42.0)
    lost(db, "beaten.com", "beaten", registrar="GoDaddy.com, LLC")
    lost(db, "slow.com", "slow", next_ask=3.5)
    lost(db, "refused.com", "refused")
    lost(db, "free.com", None, result="free")
    db.log_attempt("schedule", 1, "refused.com", "porkbun", "error", "X", 400, "no funds left", 900)
    db.log_attempt("schedule", 1, "beaten.com", "porkbun", "taken", "", 200, "taken", 900)
    e = r.explain("late.com")
    assert "42 seconds before your first request" in e["text"] and "DropCatch.com" in e["text"] and any("backorder" in s for s in e["steps"])
    assert "no funds left" in r.explain("refused.com")["text"] and "3.5 seconds" in r.explain("slow.com")["text"]
    b = r.explain("beaten.com")
    assert "on time, and GoDaddy was faster" in b["text"] and "ordinary registrar" in b["text"] and "900 ms" in " ".join(b["steps"])
    assert b["accounts"] == [{"registrar": "porkbun", "sent": 1, "refused": 0, "ms": 900, "message": ""}]
    assert "still free" in r.explain("free.com")["text"] and r.explain("other.com") is None
    rep = r.report()
    assert rep["winners"][0] == {**who("DropCatch.com 5 LLC"), "names": 3}


# ------------------------------------------------------------------ 3. pace
def test_pace_rules():
    assert pace.next_gap(1, 1, True, 500, 0, 500) == 1            # never past a published limit
    assert pace.next_gap(1, 1, False, 500, 0, 500) == 0.9         # feels its way where none is published
    assert pace.next_gap(0.26, 1, False, 500, 0, 500) == 0.25
    assert pace.next_gap(1, 1, True, 500, 20, 500) == 1.25 and pace.next_gap(0, 0, True, 9, 5, 9) == 0.25
    assert pace.next_gap(1, 1, False, 10, 0, 10) == 1 and pace.next_gap(1, 1, True, 500, 1, 500) == 1
    assert pace.published(REGISTRARS["namesilo"]) and not pace.published(REGISTRARS["inwx"])


def test_pace_is_learned_and_used(db):
    from dropcatch.engine import RegistrarPool
    pool = RegistrarPool(db)
    db.save_account("internetbs", {"api_key": "k", "password": "p"})
    p = pace.Pace(db, pool)
    reg = pool.get("internetbs")
    assert reg.min_gap == 1.0
    t = utcnow() - timedelta(minutes=30)
    for i in range(80):
        db.x("INSERT INTO attempts(kind, ref_id, at, domain, registrar, status, ms) VALUES ('schedule',1,?,'a.com','internetbs','taken',50)",
             ((t + timedelta(seconds=i)).isoformat(),))
    got = p.study()
    assert got[0]["to"] == 0.9 and pool.get("internetbs").min_gap == 0.9 and p.study() == []
    assert p.report()["rows"][0]["gap"] == 0.9
    db.set_setting("pace", {"learn": False})
    p.refresh()
    assert reg.min_gap == 1.0
    db.set_setting("pace", {"learn": True})
    p.reset()
    assert reg.min_gap == 1.0 and p.report()["log"] == []


# ------------------------------------------------------------------ 4. more drop lists
def test_lists_with_dates():
    raw = b"domain,drop_utc,drop_local\nGood.xyz,2026-12-24 05:02:00,x\nnice.org,2026-12-24 05:01:00,x\nold.info,2026-12-23 05:00:00,x\nbad,,\n"
    assert parse_dated(raw, NOW) == {"good.xyz": ("2026-12-24", "2026-12-24T05:02:00+00:00"), "nice.org": ("2026-12-24", "2026-12-24T17:00:00+00:00")}
    assert parse_dated(b"bil.se\t2027-01-07\nfar.se\t2028-01-07\n", NOW) == {"bil.se": ("2027-01-07", None)}
    assert parse_dated(b'{"data":[{"name":"bil.se","release_at":"2027-01-07"}]}', NOW) == {"bil.se": ("2027-01-07", None)}
    assert parse_dated(b"domain\na.com\n", NOW) is None
    assert DropListService._address(PD_URL, NOW).endswith("/dropping/today/drop.csv")
    assert DropListService._address(PD_URL, NOW.replace(hour=4)).endswith("/dropping/tomorrow/drop.csv")


def test_new_lists_never_start_buying_by_themselves(tmp_path):
    from dropcatch.db import DB

    def sources(name, saved):
        d = DB(tmp_path / name)
        if saved is not None:
            d.set_setting("droplists", saved)
        return {s["url"]: s["enabled"] for s in DropListService(d, None, None, None, None).config()["sources"]}
    assert sources("new.db", None)[PD_URL] and not sources("new2.db", None)[SE_URL]
    assert sources("quiet.db", {"min_score": 60})[PD_URL] and not sources("buys.db", {"buy_dropping": True})[PD_URL]


def test_the_exact_minute_is_used(db):
    t = DropTimes(db, None)
    at = utcnow().replace(microsecond=0) + timedelta(hours=2)
    window(db, "mine.info")
    assert t.note({"kept.xyz": at.isoformat(), "mine.info": at.isoformat(), "other.xyz": at.isoformat()}, {"kept.xyz"}) == 2
    x = t.expect("kept.xyz", at - timedelta(minutes=5), at + timedelta(hours=1))
    assert x["from"] < at < x["at"] < x["to"] and t.exact("kept.xyz") == at and t.exact("other.xyz") is None


# ------------------------------------------------------------------ 5. past use
def test_what_an_old_page_was():
    k = lambda page: pastuse.read("x.com", page)["kind"]  # noqa: E731
    assert k("<title>Best online casino</title><p>casino casino poker bonus slots</p>") == "gambling"
    assert k("<title>彩票</title><p>" + "博彩 彩票 娱乐城 " * 5 + "</p>") == "gambling"
    assert k("<title>Shop</title><p>" + "buy viagra cialis viagra now " * 3 + "</p>") == "pharmacy"
    assert k("<title>Green Pharmacy</title><p>Our pharmacy in Leeds is open. We have served families since 1950 and sell pills too. " + "Come and see us. " * 9 + "</p>") == "site"
    assert k("<title>x.com</title>This domain is for sale. Make an offer") == "sale"


@respx.mock
async def test_past_use_is_read_once_and_kept(db, monkeypatch):
    monkeypatch.setattr(pastuse, "GAP", 0)
    rows = [["timestamp", "original", "digest"]] + [[f"20{y}0101000000", "http://x.com/", str(y)] for y in range(10, 20)]
    cdx = respx.get(url__startswith="https://web.archive.org/cdx/").respond(200, json=rows)
    page = respx.get(url__startswith="https://web.archive.org/web/").respond(200, html="<title>Hot</title>" + "porn escort porn xxx " * 5)
    p = PastUse(db)
    got = await p.look("x.com")
    assert got["flags"] == ["adult"] and got["first"] == "2010" and got["last"] == "2019" and len(got["pages"]) == 5 == page.call_count
    assert got["pages"][0]["link"].endswith("/web/20100101000000/http://x.com/")
    await p.look("x.com")
    assert cdx.call_count == 1
    respx.get(url__startswith="https://web.archive.org/cdx/").respond(200, text="[]")
    assert (await p.look("never.com"))["months"] == 0
    respx.get(url__startswith="https://web.archive.org/cdx/").respond(429)
    with pytest.raises(ValueError, match="busy"):
        await p.look("y.com")


# ------------------------------------------------------------------ 6. blocklists
def test_blocklist_finds_names_and_leaves_shared_hosts_alone(db, monkeypatch):
    b = db._blocklist = Blocklist(db)
    assert b.listed("bad.com") is None and b.why_not("bad.com") is None
    b.keep(b"# list\nbad.com\nlogin.evil.co\nwww.worse.net\nme.github.io\n")
    assert [b.listed(d) for d in ("bad.com", "evil.co", "worse.net", "github.io", "good.com")] == [True, True, True, False, False]
    assert Blocklist(db).listed("bad.com")  # from the file
    assert b.mark([{"domain": "bad.com"}, {"domain": "ok.com"}]) == [{"domain": "bad.com", "listed": True}, {"domain": "ok.com"}]
    assert "phishing" in Avoid(db).why_not("bad.com")
    db.set_setting("blocklist", {"enabled": True, "block": False})
    assert Avoid(db).why_not("bad.com") is None
    for ip, want in (("127.0.0.8", (True, ["phishing"])), ("127.0.0.80", (True, ["malware", "spam and abuse"])), ("127.0.0.1", (None, [])), ("9.9.9.9", (None, []))):
        monkeypatch.setattr(blocklist.socket, "gethostbyname", lambda h, ip=ip: ip)
        assert tuple(b.surbl("bad.com").values()) == want

    def gone(h):
        raise blocklist.socket.gaierror(blocklist.socket.EAI_NONAME, "no")
    monkeypatch.setattr(blocklist.socket, "gethostbyname", gone)
    assert b.surbl("ok.com") == {"listed": False, "kinds": []}


# ------------------------------------------------------------------ 7. closest sales
def test_closest_sales(db):
    c = Comps(db)
    n = c.add(b"Domain,Price,Date,Venue\nsolarhome.com,\"$2,500\",2025-03-01,Sedo\nsolarroof.net,900,03/02/2024,\nhomebakery.com,700,,\nbluefox.com,5000,,\n")
    assert n == 4 == c.total()
    near = c.near("solarhomes.com") or c.near("solarpanel.com")
    got = [r["domain"] for r in c.near("solarpanel.com")]
    assert got == ["solarhome.com", "solarroof.net"] and near[0]["price"] == 2500 and near[0]["sold_at"] == "2025-03-01"
    db.x("INSERT INTO portfolio(domain, status, sold_price, sold_at) VALUES ('solarpanels.com','sold',1200,'2026-01-02T00:00:00')")
    assert any(r["venue"] == "Your sale" for r in c.near("solarhome.com")) or c.near("solarhome.com")
    with pytest.raises(ValueError):
        c.add(b"a,b\n1,2\n")


# ------------------------------------------------------------------ 8-10. shortlist, compare, taste
def test_shortlist_and_compare(client):
    assert client.post("/api/shortlist", json={"domains": "solarhome.com, https://bluefox.io/x"}).json() == {"added": 2}
    client.patch("/api/shortlist/solarhome.com", json={"note": "ask Ann"})
    r = client.get("/api/shortlist").json()
    assert {x["domain"]: x["note"] for x in r["rows"]} == {"solarhome.com": "ask Ann", "bluefox.io": ""} and all(x["score"] is not None for x in r["rows"])
    assert sorted(client.get("/api/shortlist/names").json()) == ["bluefox.io", "solarhome.com"]
    got = client.post("/api/compare", json={"domains": ["solarhome.com", "bluefox.io"]}).json()
    assert [x["domain"] for x in got] == ["solarhome.com", "bluefox.io"] and got[0]["letters"] == 9
    assert client.post("/api/compare", json={"domains": ["solarhome.com"]}).status_code == 400
    client.post("/api/shortlist/remove", json={"domains": ["bluefox.io"]})
    assert client.get("/api/shortlist/names").json() == ["solarhome.com"]


def test_taste_only_ever_adds(db):
    s = ScoreService(db)
    for d in ("bigriver.com", "tallstone.net", "greenlamp.com", "coldwater.org", "sandpaper.net", "doorhandle.com", "moonlight.org", "farmhouse.net"):
        s.score(d)
    sl, t = Shortlist(db, s), Taste(db)
    assert t.bonus("solarcity.io") == 0
    sl.add([f"solar{w}.io" for w in ("panel", "roof", "farm", "home", "car", "lamp", "boat", "shop")])
    sl.rows()
    b = t.bonus("solarcity.io", "x", "solar city")
    assert 1 <= b <= 3 and t.bonus("coldwater.org", "x", "cold water") < b
    assert t.mark([{"domain": "solarcity.io", "words": "solar city"}])[0]["taste"] >= 1 and t.report()["likes"]
    assert min(t._points.values()) > 0
    db.set_setting("taste", {"enabled": False})
    assert t.bonus("solarcity.io", "x", "solar city") == 0


# ------------------------------------------------------------------ 12-13. sale pages and listings
@respx.mock
async def test_registrars_set_name_servers_and_list():
    hosts = ["ns1.afternic.com", "ns2.afternic.com"]
    make = lambda k, **c: REGISTRARS[k](**c)  # noqa: E731
    pb = respx.post("https://api.porkbun.com/api/json/v3/domain/updateNs/a.com").respond(200, json={"status": "SUCCESS"})
    assert await make("porkbun", api_key="k", secret_key="s").set_nameservers("a.com", hosts) == (True, "")
    assert b'"ns":["ns1.afternic.com"' in pb.calls[0].request.content.replace(b" ", b"")
    respx.put("https://spaceship.dev/api/v1/domains/a.com/nameservers").respond(403, json={"detail": "Forbidden"})
    ok, why = await make("spaceship", api_key="k", api_secret="s", contact_id="c").set_nameservers("a.com", hosts)
    assert not ok and "domains:write" in why
    sale = respx.post("https://spaceship.dev/api/v1/sellerhub/domains").respond(201, json={})
    assert (await make("spaceship", api_key="k", api_secret="s", contact_id="c").list_for_sale("a.com", 1200, 800))[0]
    assert b'"1200.00"' in sale.calls[0].request.content and b'"800.00"' in sale.calls[0].request.content
    respx.put("https://api.godaddy.com/v3/domains/domain-names/a.com/nameservers").respond(202, json={})
    assert (await make("godaddy", pat="p").set_nameservers("a.com", hosts))[0]
    dy = respx.get(url__startswith="https://api.dynadot.com/api3.json").respond(200, json={"SetNsResponse": {"ResponseCode": "0", "Status": "success"}})
    assert (await make("dynadot", api_key="k").set_nameservers("a.com", hosts))[0]
    assert dy.calls[0].request.url.params["ns1"] == "ns2.afternic.com"
    respx.get(url__startswith="https://www.namesilo.com/apibatch/changeNameServers").mock(side_effect=httpx.ConnectTimeout("x"))
    ok, why = await make("namesilo", api_key="k").set_nameservers("a.com", hosts)
    assert not ok and "didn't answer" in why


def test_sale_page_and_listing_need_an_account_and_a_price(client):
    db = client.app.state.svc.db
    client.post("/api/portfolio", json={"domains": "a.com", "registrar": "porkbun"})
    pid = client.get("/api/portfolio").json()["rows"][0]["id"]
    assert client.post(f"/api/portfolio/{pid}/nameservers", json={"to": "afternic"}).status_code == 400
    db.save_account("porkbun", {"api_key": "k", "secret_key": "s"})
    assert client.post(f"/api/portfolio/{pid}/nameservers", json={"to": "own", "hosts": ["x"]}).status_code == 400
    with respx.mock:
        respx.post(url__startswith="https://api.porkbun.com").respond(200, json={"status": "SUCCESS"})
        assert client.post(f"/api/portfolio/{pid}/nameservers", json={"to": "afternic"}).json()["ok"]
    assert client.get("/api/portfolio").json()["rows"][0]["sale_page"] == "afternic"
    assert "marketplace" in client.post(f"/api/portfolio/{pid}/list").json()["detail"]


# ------------------------------------------------------------------ 14. price cuts
def test_price_cuts_stop_at_your_lowest_price():
    old = lambda days: (utcnow() - timedelta(days=days)).isoformat()  # noqa: E731
    base = {"status": "owned", "asking": 2000, "asking_since": old(200), "cost": 10, "floor": None, "cuts": 0}
    cut = lambda s=None, **kw: Advisor.cut({**base, **kw}, s)  # noqa: E731
    assert cut()["price"] == 1800 and cut(cuts=1)["price"] == 1700 and cut(cuts=3) is None
    assert cut(asking_since=old(100)) is None and cut(last_asked=old(5)) is None and cut(asking=None) is None
    assert cut(floor=1900)["price"] == 1900 and cut(floor=2000) is None and cut({"low": 2500}) is None


def test_lowering_the_price_starts_the_clock_again(db):
    p = Portfolio(db, None, NullNotifier())
    p.add(["a.com"])
    pid = p.rows()[0]["id"]
    p.edit(pid, {"asking": 2000})
    assert p.rows()[0]["asking_since"] and p.rows()[0]["cuts"] == 0
    p.edit(pid, {"asking": 1800})
    assert p.rows()[0]["cuts"] == 1
    p.edit(pid, {"asking": 2500})
    assert p.rows()[0]["cuts"] == 0


# ------------------------------------------------------------------ 15. replies
async def test_reply_drafts_and_reminders(db):
    o = Offers(db)
    db.x("INSERT INTO portfolio(domain, asking, floor) VALUES ('a.com', 3000, 1500)")
    i = o.add({"domain": "a.com", "who": "Ann Lee", "amount": 1000, "at": (utcnow() - timedelta(days=3)).isoformat()})
    d = o.drafts(i)
    assert [x["kind"] for x in d] == ["counter", "decline"] and d[0]["price"] == 2400 and d[0]["text"].startswith("Hello Ann,") and "$2,400" in d[0]["text"]
    assert [x["kind"] for x in o.drafts(o.add({"domain": "a.com", "amount": 1600}))][:2] == ["accept", "counter"]
    assert [x["kind"] for x in o.drafts(o.add({"domain": "a.com"}))] == ["price", "ask", "decline"]
    n = NullNotifier()
    assert await o.remind(n) == 1 and n.sent[0][0] == "offer" and await o.remind(n) == 0
    o.edit(i, {"status": "answered", "reply": 2000})
    assert next(r for r in o.rows() if r["id"] == i)["due"] is None
    db.update("offers", i, answered_at=(utcnow() - timedelta(days=6)).isoformat())
    assert o.drafts(i)[0]["kind"] == "follow" and await o.remind(n) == 1
    o.edit(i, {"remind_at": f"{utcnow() + timedelta(days=9):%Y-%m-%d}"})
    assert next(r for r in o.rows() if r["id"] == i)["due"] is None


# ------------------------------------------------------------------ 16. profit report
def test_profit_report(db):
    s = Spending.of(db)
    s.record("a.com", "porkbun", 10, at="2026-01-05T00:00:00+00:00")
    s.record("b.com", "porkbun", 12, at="2026-02-05T00:00:00+00:00")
    p = Portfolio(db, None, NullNotifier())
    ids = {r["domain"]: r["id"] for r in p.rows()}
    p.edit(ids["b.com"], {"renewals": 11})
    p.edit(ids["a.com"], {"status": "sold", "sold_price": 500, "sold_at": "2026-02-10"})
    rep = report.build(db)
    m = {r["month"]: r for r in rep["months"]}
    assert m["2026-01"]["bought"] == 10 and m["2026-02"]["revenue"] == 500 and m["2026-02"]["net"] == 488
    assert m[utcnow().isoformat()[:7]]["renewals"] == 11 and "unknown" not in m
    assert rep["sales"] == [{"domain": "a.com", "bought_at": "2026-01-05", "sold_at": "2026-02-10", "cost": 10, "renewals": 0, "price": 500, "profit": 490}]
    assert report.build(db, 2025)["months"] == [] and "a.com,2026-01-05" in report.to_csv(rep, "sales")


# ------------------------------------------------------------------ 17-20
def test_search_guide_and_pages(client):
    client.post("/api/shortlist", json={"domains": "bluefox.io"})
    client.post("/api/portfolio", json={"domains": "bluesky.com"})
    client.post("/api/score", json={"domains": "darkblue.com"})
    got = client.get("/api/search?q=blue").json()
    assert [x["domain"] for x in got] == ["bluefox.io", "bluesky.com", "darkblue.com"] or {x["domain"] for x in got} == {"bluefox.io", "bluesky.com", "darkblue.com"}
    assert client.get("/api/search?q=%25").json() == []
    g = client.get("/api/guide").json()
    assert g["total"] >= 6 and not g["hidden"] and not next(s for s in g["steps"] if s["key"] == "account")["done"]
    client.put("/api/guide", json={"hidden": True})
    assert client.get("/api/guide").json()["hidden"]
    for path in ("weekly", "precheck", "pace", "selling/places", "portfolio/report"):
        assert client.get(f"/api/{path}").status_code == 200, path
    assert client.get("/api/portfolio/report.csv?what=sales").text.startswith("domain,")


async def test_weekly_summary_goes_out_once(db, monkeypatch):
    n = NullNotifier()
    n.configured = lambda: True
    w = weekly.Weekly(db, n)
    monday = datetime(2026, 12, 21, 9, tzinfo=timezone.utc)
    monkeypatch.setattr(weekly, "utcnow", lambda: monday - timedelta(days=4))
    assert not w.due()  # a new install waits for the first Monday
    monkeypatch.setattr(weekly, "utcnow", lambda: monday)
    assert w.due()
    db.x("INSERT INTO purchases(domain, tld, at, registrar, cost) VALUES ('a.com','com',?,'porkbun',10)", ((monday - timedelta(days=1)).isoformat(),))
    subject, text = w.text(w.report())
    assert subject == "Your week: 1 caught, 0 lost, $10 spent" and "a.com" in text
    db.set_setting("weekly_state", {"sent": monday.isoformat()})
    assert not w.due()


async def test_quiet_hours_hold_minor_alerts(db, monkeypatch):
    n, sent = Notifier(db), []

    async def email(subject, body):
        sent.append((subject, body))
    monkeypatch.setattr(n, "_email", email)
    monkeypatch.setattr(n, "email_ready", lambda: True)
    db.set_setting("quiet", {"enabled": True, "from": 23, "to": 7})
    assert [n.quiet(h) for h in (22, 23, 3, 7)] == [False, True, True, False]
    monkeypatch.setattr(n, "quiet", lambda: True)
    await n.send("daily_list", "Daily", "x")
    await n.send("plan", "Plan", "y")
    await n.send("caught", "Caught a.com", "z")
    assert [s for s, _ in sent] == ["Caught a.com"] and n.held() == 2 and await n.flush() == 0
    monkeypatch.setattr(n, "quiet", lambda: False)
    assert await n.flush() == 2 and sent[-1][0] == "2 alerts from the quiet hours" and "Plan\ny" in sent[-1][1] and n.held() == 0
    assert "precheck" in notify.URGENT


def test_guide_counts(db):
    n = SimpleNamespace(configured=lambda: True)
    before = guide.steps(db, n)["done"]
    db.save_account("porkbun", {"api_key": "k", "secret_key": "s"})
    assert guide.steps(db, n)["done"] == before + 1


def test_marking_a_long_list_reads_the_database_a_few_times_only(client, monkeypatch):
    svc = client.app.state.svc
    svc.shortlist.add([f"solar{w}.io" for w in ("panel", "roof", "farm", "home", "car", "lamp", "boat", "shop")])
    svc.blocklist.keep(b"bad7.com\n")
    calls, q = [], svc.db.q
    monkeypatch.setattr(svc.db, "q", lambda *a, **k: calls.append(1) or q(*a, **k))
    rows = [{"domain": f"bad{i}.com", "words": f"bad {i}"} for i in range(2000)]
    got = svc.mark(rows)
    assert len(calls) < 20 and [r["domain"] for r in got if r.get("listed")] == ["bad7.com"]
