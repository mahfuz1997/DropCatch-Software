"""NameHot's sales: its pages are read politely, each sale counts once, and they teach only what you allow.

Every page, name, price and seller in here is made up."""
import asyncio
import json
import sqlite3
from datetime import timedelta

import httpx
import pytest

from dropcatch import namehot as N
from dropcatch import salesreport
from dropcatch.clock import utcnow
from dropcatch.comps import Comps
from dropcatch.db import DB
from dropcatch.namehot import NameHotService
from test_salesreport import svc  # noqa: F401 - fixture
from test_web import H, client, login  # noqa: F401 - fixture

DAY, X = "2026-12-20", "https://x.com/"


def item(name, price, kind="Seller-reported", place="Sedo", who="@made_up_seller", day=DAY):
    return (f'<item><title>{name} — {price} ({place})</title><link>https://namehot.com/sale/{name.lower()}</link><guid isPermaLink="false">1|{name}</guid>'
            f"<pubDate>Sat, 19 Dec 2026 23:44:51 GMT</pubDate><description>Platform: {place} | Source: {who} | Type: {kind} | Channel: Live (X) | "
            f"Posted: {day} 07:44:51 (UTC+8) | Source link: https://x.com/made_up_seller/status/1</description></item>\n")


def rss(*items):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel><title>NameHot — live domain sales</title><link>https://namehot.com/</link>\n'
            + "".join(items) + "</channel></rss>")


def row(name, price, place="Sedo", link=X + "made_up_seller/status/1", day=DAY):
    return (f'<li class="ssr-list-item">\n  <span class="ssr-list-name"><a class="name" href="/sale/{name.lower()}">{name}</a></span>\n  <span class="price">{price}</span>\n'
            f'  <span class="time">{day} 18:44:51 (UTC+8)</span>\n  <span class="plat">{place}</span>\n  <a class="src" href="{link}" target="_blank">Original post ↗</a>\n</li>\n')


def line(name, price, level="reported", place="Sedo", who="@made_up_seller", day=DAY, link=X + "made_up_seller/status/1"):
    return (f'<tr><td><a href="/sale/{name}">{name}</a></td><td>{price}</td><td>{day}</td><td>{place}</td><td>{who}</td><td><span class="conf conf-{level}">Words'
            f'</span></td><td><a href="{link}" rel="nofollow noopener" target="_blank">Source</a></td></tr>')


def table(*rows):
    return "<table><thead><tr><th>Domain</th><th>Price (USD)</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>"


def index(**n):
    return "<ul>" + "".join(f'<li><a href="/tld/{t}">.{t}</a> ({k:,} records)</li>\n' for t, k in n.items()) + '</ul><a href="/tld">All</a>'


# ---------------------------------------------------------------- the pages
def brief(sales):
    return [(s["domain"], s["price"], s["day"], s["venue"], s["level"], s["reporter"]) for s in sales]


def test_the_feed_is_read():
    text = rss(item("BlueHarbor.com", "$21,500"), item("solarkite.io", "$9.5K", "Auction ended", "Namecheap Auction", "namecheap.com"), item("quietfox.ai", "$4,250.50", who="@NameBio", place="—"),
               item("tinyowl.com", "Six figures"), item("greenmill.co.uk", "£3,000"), item("hugeprice.com", "$1.2M", place="Atom.com"), item("xn--bcher-kva.com", "$800 USD"),
               item("nodate.com", "$700", day="soon"), item("not a name", "$700"), item("almostgratis.com", "$1"))
    assert brief(N.feed(text)) == [
        ("blueharbor.com", 21500, DAY, "Sedo", "reported", "@made_up_seller"), ("solarkite.io", 9500, DAY, "Namecheap Auction", "seen", ""),
        ("quietfox.ai", 4250.5, DAY, "", "reported", "NameBio"), ("hugeprice.com", 1_200_000, DAY, "Atom", "reported", "@made_up_seller"),
        ("xn--bcher-kva.com", 800, DAY, "Sedo", "reported", "@made_up_seller")]
    assert all(s["sure"] for s in N.feed(text)) and N.feed("<html>We are moving</html>") == [] == N.feed("")


def test_a_list_of_the_newest_is_read():
    text = "<ul>" + row("BlueHarbor.com", "$21,500") + row("solarkite.io", "$456", "Namecheap Auction", "https://www.namecheap.com/market/buynow/solarkite.io/") + row(
        "quietfox.ai", "$4,250", "Alibaba Cloud (RMB 30,000)", X + "NameBio/status/2") + row("tinyowl.com", "$7,777", "unknown", "https://www.example.com/news/1") + row("noprice.com", "—") + "</ul>"
    got = N.newest(text)
    assert brief(got) == [("blueharbor.com", 21500, DAY, "Sedo", "reported", "@made_up_seller"), ("solarkite.io", 456, DAY, "Namecheap Auction", "seen", ""),
                          ("quietfox.ai", 4250, DAY, "Alibaba Cloud", "reported", "NameBio"), ("tinyowl.com", 7777, DAY, "", "reported", "example.com")]
    assert not any(s["sure"] for s in got)  # these pages don't say it


def test_the_page_with_all_sales_of_an_extension_is_read():
    text = table(line("blueharbor.com", "$21,500"), line("greenmill.com", "$456", "last_observed", "Namecheap Auction", "namecheap.com"), line("tinyowl.com", "$7,777", "confirmed", who="—", link="https://www.example.com/a"),
                 line("noprice.com", "Undisclosed"), "<tr><td>an advert</td></tr>")
    assert brief(N.every(text)) == [("blueharbor.com", 21500, DAY, "Sedo", "reported", "@made_up_seller"), ("greenmill.com", 456, DAY, "Namecheap Auction", "seen", ""),
                                    ("tinyowl.com", 7777, DAY, "Sedo", "confirmed", "example.com")]
    assert N.extensions(index(com=5550, ai=754, zone=3, club=2)) == ["com", "ai", "zone"]  # two sales aren't worth a page


# ---------------------------------------------------------------- the visits
class Site:
    """A made-up namehot.com."""
    def __init__(self, **pages):
        self.pages = {"robots.txt": "User-agent: *\nAllow: /\n", "feed.xml": rss(item("blueharbor.com", "$21,500")), "tld": index(com=12, io=4), "tld/com": table(line("greenmill.com", "$19,000")),
                      "tld/io": table(line("solarkite.io", "$9,000")), **{k.replace("_", "/"): v for k, v in pages.items()}}
        self.asked, self.since, self.then, self.made = [], {}, lambda path: None, "Thu, 17 Dec 2026 04:58:31 GMT"

    def __call__(self, r):
        path = r.url.path[1:]
        assert r.url.host == "namehot.com" and r.headers["user-agent"] == "DropCatch" and not path.startswith("api")
        self.asked.append(path)
        self.since[path] = r.headers.get("if-modified-since")
        self.then(path)
        page = self.pages.get(path, row("tinyowl.com", "$7,777") if path in N.LISTS else 404)
        if isinstance(page, int):
            return httpx.Response(page, text="secret inside of the server")
        if path.startswith("tld") and self.since[path] == self.made:
            return httpx.Response(304)
        return httpx.Response(200, text=page, headers={"last-modified": self.made})


ALL = ["robots.txt", "feed.xml", *N.LISTS, "tld", "tld/com", "tld/io"]


@pytest.fixture
def hot(svc, monkeypatch):  # noqa: F811
    monkeypatch.setattr(N, "PAUSE", 0)
    site = Site()
    h = NameHotService(svc.db, svc, httpx.MockTransport(site))
    h.site = site
    return h


def names(s):
    return sorted((r["domain"], r["price"], r["source"]) for r in s.db.q("SELECT s.domain, s.price, r.source FROM report_sales s JOIN reports r ON r.id=s.report WHERE s.twin=0"))


def later(h, **time):
    """As if the last visit were this long ago."""
    st = h.db.setting("namehot_state")
    h.db.set_setting("namehot_state", {**st, "tried": (utcnow() - timedelta(**time)).isoformat()})


@pytest.mark.asyncio
async def test_a_visit_brings_all_sales_and_the_next_ones_only_what_is_new(hot):
    assert hot.due() and hot.on()  # by itself, without anything to set up
    await hot.update()
    assert hot.site.asked == ALL and not any(hot.site.since.values())
    st = hot.state()
    assert st["ok"] and st["new"] == st["sales"] == 4 and st["twins"] == 0 and not st["running"] and st["message"] == "" and st["first"] == st["last"] == DAY
    assert [x[0] for x in names(hot.reports)] == ["blueharbor.com", "greenmill.com", "solarkite.io", "tinyowl.com"]
    assert not hot.due()
    later(hot, hours=2, minutes=50)
    assert not hot.due()
    later(hot, hours=3, minutes=1)
    assert hot.due()

    hot.site.asked.clear()
    hot.site.pages["feed.xml"] = rss(item("quietfox.ai", "$4,250"), item("blueharbor.com", "$21,500"))
    await hot.update()  # the same day: only the feed, and a question whether the big pages are new
    assert hot.site.asked == ["feed.xml", "tld"] and hot.site.since["tld"] == hot.site.made and hot.state()["new"] == 1 and hot.state()["sales"] == 5

    hot.site.asked.clear()
    hot.db.set_setting("namehot_state", {**hot.db.setting("namehot_state"), "allowed": "2026-01-01", "lists": "2026-01-01"})
    hot.site.made = "Thu, 24 Dec 2026 04:58:31 GMT"
    hot.site.pages["tld/com"] = table(line("greenmill.com", "$19,000"), line("rivergarden.com", "$3,100", day="2026-12-18"))
    await hot.update()  # another day, and they were made anew
    assert hot.site.asked == ALL and hot.state()["new"] == 1 and hot.state()["first"] == "2026-12-18"


@pytest.mark.asyncio
async def test_an_app_that_is_closed_in_between_goes_on_where_it_stopped(hot):
    def off(path):
        if path == "tld/io":
            raise asyncio.CancelledError
    hot.site.then = off
    with pytest.raises(asyncio.CancelledError):
        await hot.update()
    assert not hot.running and "greenmill.com" in [x[0] for x in names(hot.reports)]
    again = NameHotService(hot.db, hot.reports, httpx.MockTransport(hot.site))
    hot.site.then = lambda path: None
    hot.site.asked.clear()
    assert (await again.update()) is None and hot.site.asked == ["feed.xml", "tld", "tld/com", "tld/io"]
    assert hot.site.since["tld/com"] == hot.site.made and hot.site.since["tld/io"] is None  # the first is only asked about: nothing is sent twice
    assert again.state()["ok"] and len(names(hot.reports)) == 4


@pytest.mark.asyncio
async def test_a_site_without_dates_on_its_pages_is_read_once_a_week(hot):
    hot.site.made = ""
    await hot.update()
    hot.site.asked.clear()
    await hot.update()
    assert hot.site.asked == ["feed.xml"]
    st = hot.db.setting("namehot_state")
    hot.db.set_setting("namehot_state", {**st, "all": (utcnow() - timedelta(days=7)).isoformat()})
    await hot.update()
    assert hot.site.asked[1:] == ["feed.xml", "tld", "tld/com", "tld/io"]


@pytest.mark.asyncio
async def test_a_no_from_the_site_is_kept_for_the_day(hot):
    hot.site.pages["robots.txt"] = "User-agent: *\nDisallow: /sales/\n"
    await hot.update()
    st = hot.state()
    assert hot.site.asked == ["robots.txt"] and not st["ok"] and "robots.txt" in st["message"] and st["sales"] == 0
    later(hot, hours=19)
    assert not hot.due()
    later(hot, hours=21)
    assert hot.due()
    hot.site.pages["robots.txt"] = "User-agent: *\nAllow: /\n\nUser-agent: DropCatch\nDisallow: /\n"
    await hot.update()
    assert hot.site.asked == ["robots.txt"] * 2
    hot.site.pages["robots.txt"] = 404  # no rules: everything may be read
    await hot.update()
    assert hot.state()["ok"]


@pytest.mark.parametrize("code", [401, 403, 429])
@pytest.mark.asyncio
async def test_when_it_is_turned_away_it_stops_at_once(hot, code):
    hot.site.pages[N.LISTS[2]] = code
    await hot.update()
    st = hot.state()
    assert hot.site.asked == ["robots.txt", "feed.xml", *N.LISTS[:3]] and str(code) in st["message"] and st["sales"] == 2  # what it had read stays
    later(hot, hours=19)
    assert not hot.due()


@pytest.mark.asyncio
async def test_a_site_that_is_down_or_looks_different_is_asked_again_in_an_hour(hot):
    hot.site.pages["feed.xml"] = 502
    await hot.update()
    assert hot.state()["message"] == "NameHot can't be reached at the moment"
    later(hot, minutes=50)
    assert not hot.due()
    later(hot, minutes=61)
    assert hot.due()
    hot.site.pages["feed.xml"] = "<html>All new!</html>"
    await hot.update()
    assert "looks different" in hot.state()["message"] and names(hot.reports) == []


@pytest.mark.asyncio
async def test_switching_off_ends_the_visit_and_removing_leaves_nothing(hot):
    def off(path):
        if path == N.LISTS[1]:
            hot.enable(False)
    hot.site.then = off
    await hot.update()
    st = hot.state()
    assert hot.site.asked == ["robots.txt", "feed.xml", *N.LISTS[:2]] and not st["enabled"] and st["sales"] == 2 and not hot.due()

    def away(path):
        if path == N.LISTS[1]:
            hot.clear()
    hot.db.set_setting("namehot", {"enabled": True})
    hot.site.then = away
    await hot.update()
    st = hot.state()
    assert not st["enabled"] and st["sales"] == 0 and st["updated"] is None and hot.db.q("SELECT * FROM report_sales") == [] == hot.db.q("SELECT * FROM reports")


@pytest.mark.asyncio
async def test_it_waits_while_a_race_is_near_unless_you_ask(hot, monkeypatch):
    naps = []

    async def nap(s, real=asyncio.sleep):
        naps.append(s)
        await real(0)
        if len(naps) == 3:
            hot.hold = lambda: False
    monkeypatch.setattr(N.asyncio, "sleep", nap)
    hot.hold = lambda: True
    await hot.update()
    assert naps[:3].count(10) >= 2 and hot.state()["ok"]
    hot.hold, naps[:] = (lambda: True), [0] * 5
    await hot.update(asked_for=True)
    assert 10 not in naps and hot.state()["ok"]


@pytest.mark.asyncio
async def test_it_takes_its_time_between_two_pages(hot, monkeypatch):
    monkeypatch.setattr(N, "PAUSE", .05)
    t = asyncio.get_running_loop().time()
    await hot.update()
    assert asyncio.get_running_loop().time() - t >= .05 * (len(ALL) - 1)
    assert N.LISTS and len(ALL) < 20


# ---------------------------------------------------------------- one copy of each sale
def sale(domain, price, day=DAY, level="reported", reporter="@made_up_seller", venue="Sedo", sure=True):
    return {"domain": domain, "price": price, "day": day, "level": level, "reporter": reporter, "venue": venue, "sure": sure}


def test_a_sale_you_have_already_counts_once_whoever_was_first(svc):  # noqa: F811
    svc.add("blueharbor.com $21,500\ngreenmill.com $19,000", "2026-12-19", "NameBio")
    svc.add("tinyowl.com $7,777", "2026-12-21", own=True)
    assert svc.take([sale("blueharbor.com", 21499), sale("tinyowl.com", 7800), sale("greenmill.com", 900), sale("quietfox.ai", 4250)]) == 4
    svc.settle()
    mine = [("blueharbor.com", 21500, "NameBio"), ("greenmill.com", 900, "NameHot"), ("greenmill.com", 19000, "NameBio"), ("quietfox.ai", 4250, "NameHot"),
            ("tinyowl.com", 7777, salesreport.OWN)]
    assert names(svc) == mine and (svc.hot()["sales"], svc.hot()["twins"]) == (2, 2)  # greenmill.com was sold twice
    svc.add("quietfox.ai $4,250", "2026-12-20", "NameBio")  # now the report comes second
    assert ("quietfox.ai", 4250, "NameBio") in names(svc) and len(names(svc)) == 5
    look = {x["domain"]: x for x in Comps(svc.db).near("blueharbor.net")}
    assert look["blueharbor.com"]["venue"] == "NameBio + NameHot" and look["blueharbor.com"]["price"] == 21500 and look["blueharbor.com"]["place"] == "Sedo"
    assert svc.state()["total"]["sales"] == 5 and Comps(svc.db).totals() == {"report": 3, "own": 1, "hot": 1, "import": 0, "sold": 0, "reports": "NameBio"}
    for r in svc.db.q("SELECT id FROM reports WHERE source='NameBio'"):
        svc.remove(r["id"])
    assert names(svc) == [("blueharbor.com", 21499, "NameHot"), ("greenmill.com", 900, "NameHot"), ("quietfox.ai", 4250, "NameHot"), ("tinyowl.com", 7777, salesreport.OWN)]  # they come back


def test_a_sale_in_a_file_you_imported_counts_once_too(svc):  # noqa: F811
    comps = Comps(svc.db)
    svc.take([sale("blueharbor.com", 21500), sale("quietfox.ai", 4250)])
    comps.add(b"domain,price,date,venue\nblueharbor.com,21400,2026-12-19,Elsewhere\nquietfox.ai,4250,2019-01-01,Elsewhere\n")
    svc.pair()
    assert svc.hot()["twins"] == 1 and comps.totals()["hot"] == 1 and comps.totals()["import"] == 2  # seven years apart: two sales
    assert [r["venue"] for r in comps.near("blueharbor.net")] == ["NameHot + Elsewhere"]
    assert "blueharbor.com" in [d for d, _ in svc.sold("2026-01-01")]  # the file teaches nothing, so NameHot's copy still does
    comps.clear()
    svc.pair()
    assert svc.hot()["twins"] == 0


def test_what_namehot_says_twice_is_kept_once_and_the_surer_word_stays(svc):  # noqa: F811
    one = lambda: [tuple(r.values()) for r in svc.db.q("SELECT s.domain, s.price, s.level, s.reporter, s.venue, r.day FROM report_sales s JOIN reports r ON r.id=s.report ORDER BY s.domain, r.day")]  # noqa: E731
    assert svc.take([sale("blueharbor.com", 21000, level="seen", reporter="", venue="Namecheap Auction")]) == 1
    assert svc.take([sale("blueharbor.com", 21000, level="seen", reporter="", venue="Namecheap Auction")]) == 0
    assert svc.take([sale("blueharbor.com", 21500, "2026-12-22")]) == 0  # the seller says it: about the same price
    assert one() == [("blueharbor.com", 21500, "reported", "@made_up_seller", "Namecheap Auction", DAY)]
    assert svc.take([sale("blueharbor.com", 21400, "2026-12-24", "seen", "")]) == 0 and one()[0][1:3] == (21500, "reported")  # a bid doesn't change it back
    assert svc.take([sale("blueharbor.com", 32000, DAY, "seen", "")]) == 0 and one()[0][1] == 21500  # another price on the same day: the surer one
    assert svc.take([sale("blueharbor.com", 40000, "2026-12-24")]) == 1 and len(one()) == 2  # sold again
    assert svc.take([sale("tinyowl.com", 500, level="reported", sure=False)]) == 1 and svc.take([sale("tinyowl.com", 500, level="seen", reporter="")]) == 0
    assert one()[-1][:3] == ("tinyowl.com", 500, "seen")  # a page that says it, against one that doesn't
    assert svc.take([]) == 0


def test_a_day_of_namehot_is_no_daily_report(svc):  # noqa: F811
    want = svc.missing()
    svc.take([sale("blueharbor.com", 21500, d) for d in want] + [sale("quietfox.ai", 4250)])
    svc.settle()
    assert want and svc.missing() == want and svc.usual() == "NameBio"  # you are still asked for it
    assert svc.preview("blueharbor.com $21,500", own=True)["double"] == []  # a find of your own is kept: NameHot's copy steps back
    rid = next(r["id"] for r in svc.state()["reports"] if r["source"] == "NameHot")
    with pytest.raises(ValueError):
        svc.remove(rid)  # its next visit would bring that day back


# ---------------------------------------------------------------- what they teach
def many(n, reporter, start=0, price=5000, level="reported", days=10):
    a = "amber blue calm dawn east fern gold hill iron jade".split()
    b = "harbor garden valley market bridge meadow window summit forest island".split()
    return [sale(f"{a[k % 10]}{b[k // 10 % 10]}{'' if k < 100 else 'group'}.com", price + 40 * k, f"2026-12-{1 + k % days:02d}", level, reporter) for k in range(start, start + n)]


def test_sales_namebio_told_them_follow_your_switch_for_namebio(svc):  # noqa: F811
    svc.take(many(30, "example.com") + many(30, "NameBio", 30))
    svc.settle()
    assert svc.hot()["namebio"] == 30 and svc.hot()["learns"] and len(svc._rows()) == 30 == len(svc.sold("2026-01-01"))
    assert salesreport.own_words(svc.db)["names"] == 30
    svc.allow("NameBio", True)
    assert len(svc._rows()) == 60 == len(svc.sold("2026-01-01"))
    svc.allow("NameBio", False)
    assert len(svc._rows()) == 30
    svc.allow("NameHot", False)
    assert svc._rows() == [] == svc.sold("2026-01-01") and salesreport.own_words(svc.db) is None and not svc.hot()["learns"]
    assert len(names(svc)) == 60  # they still stand beside names like them


def test_bids_and_prices_people_post_themselves_prove_and_teach_nothing(svc):  # noqa: F811
    svc.take(many(20, "@made_up_seller") + many(20, "", 20) + many(20, "", 40, level="seen") + many(20, "example.com", 60) + many(5, "", 80, level="confirmed"))
    svc.settle()
    assert len(svc._rows()) == 25 and svc.state()["total"]["checked"] == 25
    assert len(svc.sold("2026-01-01")) == 65  # that a name found a buyer still counts
    day = svc.sales(svc.state()["reports"][-1]["id"])
    assert {(bool(x["posted"]), bool(x["auction"]), x["level"], x["reporter"]) for x in day["sales"]} == {
        (True, False, "reported", "@made_up_seller"), (True, False, "reported", ""), (False, True, "seen", ""), (False, False, "reported", "example.com"), (False, False, "confirmed", "")}


def test_each_reporter_has_its_own_lowest_price(svc):  # noqa: F811
    svc.allow("NameBio", True)
    svc.take(many(10, "NameBio", 0, 9000, days=1) + many(10, "example.com", 20, 2500, days=1) + many(2, "example.com", 40, 6000, days=1)[:1] + [sale("lonelyname.com", 8000, "2026-12-15", reporter="example.com")])
    low = {d: lowest for d, _, _, lowest in svc._rows()}
    assert low["amberharbor.com"] == 9000 and low["ambervalley.com"] == 3300 and low["lonelyname.com"] == 3300  # one sale on a day says nothing about the others


@pytest.mark.asyncio
async def test_new_sales_start_one_lesson_a_day(hot, monkeypatch):
    calls = []
    monkeypatch.setattr(hot.reports, "heard", lambda: calls.append(1))
    await hot.update()
    hot.site.pages["feed.xml"] = rss(item("quietfox.ai", "$4,250"))
    await hot.update()
    assert calls == [1] and hot.state()["new"] == 1


# ---------------------------------------------------------------- the page, and an older database
def test_the_page_shows_and_changes_it(client, monkeypatch):  # noqa: F811
    login(client)
    monkeypatch.setattr(N, "PAUSE", 0)
    site, service = Site(), client.app.state.svc.namehot
    service.transport = httpx.MockTransport(site)
    st = client.get("/api/reports").json()
    assert st["hot"] == "NameHot" and st["namehot"]["enabled"] and st["namehot"]["sales"] == 0 and st["namehot"]["updated"] is None and st["reports"] == []

    def wait():
        for _ in range(400):
            if not (x := client.get("/api/reports").json())["namehot"]["running"] and x["namehot"]["updated"]:
                return x
        raise AssertionError("it never ends")
    assert client.post("/api/reports/namehot", headers=H).json()["namehot"]["enabled"]
    st = wait()
    assert st["namehot"]["sales"] == 4 and [(r["day"], r["source"], r["sales"]) for r in st["reports"]] == [(DAY, "NameHot", 4)] and st["namehot"]["site"] == "https://namehot.com/"
    rid = st["reports"][0]["id"]
    one = client.get(f"/api/reports/{rid}").json()["sales"][0]
    assert (one["domain"], one["venue"], one["level"], one["reporter"]) == ("blueharbor.com", "Sedo", "reported", "@made_up_seller")
    assert client.delete(f"/api/reports/{rid}", headers=H).status_code == 400
    near = client.get("/api/estimates/blueharbor.net").json()
    assert (near["sales_near"][0]["venue"], near["sales_near"][0]["level"], near["sales_near"][0]["place"]) == ("NameHot", "reported", "Sedo")
    assert not client.put("/api/reports/namehot", json={"on": False}, headers=H).json()["namehot"]["enabled"] and client.get("/api/reports").json()["namehot"]["sales"] == 4
    st = client.delete("/api/reports/namehot", headers=H).json()
    assert st["namehot"]["sales"] == 0 and st["reports"] == [] and not st["namehot"]["enabled"]
    assert "namehot" not in json.dumps(client.get("/api/settings").json())  # its own switch
    assert client.post("/api/reports/namehot", json={}).status_code == 403  # another page can't start it


def test_a_database_from_before_gets_the_new_columns(tmp_path):
    DB(tmp_path / "old.db").close()
    c = sqlite3.connect(tmp_path / "old.db")
    c.execute("DROP TABLE report_sales")
    c.execute("CREATE TABLE report_sales (report INTEGER NOT NULL, domain TEXT NOT NULL, price REAL NOT NULL, auction INTEGER NOT NULL DEFAULT 0, est REAL, low REAL, high REAL, words TEXT NOT NULL, PRIMARY KEY(report, domain))")
    c.execute("INSERT INTO reports(id, day, source, at) VALUES (1, '2026-12-20', 'NameBio', '2026-12-21')")
    c.execute("INSERT INTO report_sales(report, domain, price, words) VALUES (1, 'blueharbor.com', 21500, ' blue harbor ')")
    c.commit()
    c.close()
    db = DB(tmp_path / "old.db")
    r = db.one("SELECT * FROM report_sales")
    assert (r["domain"], r["venue"], r["level"], r["reporter"], r["twin"]) == ("blueharbor.com", "", "", "", 0) and Comps(db).near("blueharbor.net")[0]["venue"] == "NameBio"
