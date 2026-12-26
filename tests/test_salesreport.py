"""Sales reports you paste: read from any layout, kept, checked against the estimates, and learned from where that is allowed.

Every report in here is made up."""
import json
import math
import random
from datetime import date, datetime, timedelta, timezone

import pytest

from conftest import NullNotifier
from dropcatch import salesreport
from dropcatch.advice import Advisor
from dropcatch.comps import Comps
from dropcatch.learning import DAYS, Learning
from dropcatch.salesreport import MOST, SalesReports, read
from dropcatch.scoring import lessons
from dropcatch.scoring import price as P
from dropcatch.scoring.engine import context, score_domain
from dropcatch.scoring.sales import Less, SalesStats
from dropcatch.scoring.service import ScoreService
from test_advice import HEAD
from test_web import H, client, login  # noqa: F401 - fixture

TODAY = date(2026, 12, 24)
TABLE = "blueharbor.com\t$21,500\tGoDaddy\nsolarkite.io\t$9,000\tSedo\nquietfox.ai\t$4,250\tDan.com\n"
FULL = [("blueharbor.com", 21500), ("solarkite.io", 9000), ("quietfox.ai", 4250)]


def got(text):
    return [(s["domain"], s["price"]) for s in read(text, TODAY)["sales"]]


@pytest.mark.parametrize("text", [
    "Domain\tPrice\tVenue\n" + TABLE,
    TABLE,
    "Domain  Price   Venue\nblueharbor.com 21500 GoDaddy\nsolarkite.io 9000 Sedo\nquietfox.ai 4250 Sedo",
    "blueharbor.com 21500\nsolarkite.io 9000\nquietfox.ai 4250",
    "blueharbor.com $21,500\nsolarkite.io $9,000\nquietfox.ai $4,250",
    "Domain,Price,Venue\nblueharbor.com,21500,GoDaddy\nsolarkite.io,\"9,000\",Sedo\nquietfox.ai,4250,Sedo",
    "Domain\nPrice\nVenue\nblueharbor.com\n$21,500\nGoDaddy\nsolarkite.io\n$9,000\nDan.com\nquietfox.ai\n$4,250\nSedo\nTotal\n$34,750",
    "blueharbor.com$21,500GoDaddy\nsolarkite.io$9,000Sedo\nquietfox.ai$4,250Sedo",
    "1. BlueHarbor.com – $21,500 (GoDaddy)\n2. SolarKite.io – $9,000\n3) quietfox.ai: 4.25k USD",
    "$21,500 blueharbor.com GoDaddy\n$9,000 solarkite.io Sedo\n$4,250 quietfox.ai Sedo",
    "The top sale was BlueHarbor.com, sold for $21,500 at GoDaddy, then SolarKite.io at $9,000 and QuietFox.ai at $4,250. NameBio.com has more.",
    "<h2>Sales</h2><table><tr><th>Domain</th><th>Price</th><th>Venue</th></tr><tr><td><a href='https://namebio.com/blueharbor.com'>blueharbor.com</a>"
    "</td><td>$21,500</td><td>GoDaddy</td></tr><tr><td>solarkite.io</td><td>$9,000</td><td>Sedo</td></tr><tr><td>quietfox.ai</td><td>$4,250</td><td>Sedo"
    "</td></tr></table><p>Subscribe at namebio.com for $25 a month</p>",
])
def test_a_report_is_read_from_any_layout(text):
    assert got(text) == FULL


def test_what_is_not_a_sale_is_left_alone():
    assert got("Hello world. Version 2.4.1 costs nothing. See report.pdf from 2026-12-01.") == [] == got("")
    assert got("blueharbor.co.uk\t£3,000\tSedo\nblueharbor.co.uk\t£3,000\tSedo") == [("blueharbor.co.uk", 3990)]  # once, in dollars
    assert ("dan.com", 50000) in got("dan.com\t$50,000\tPrivate\n" + TABLE)  # sold itself, not where names are sold
    many = "\n".join(f"name{i}one.com $5,{i:03} Sedo.com" for i in range(5))
    assert "sedo.com" not in dict(got(many)) and len(got(many)) == 5


def test_auctions_between_investors_are_noticed():
    kinds = {s["domain"]: s["auction"] for s in read("Domain\tPrice\tVenue\n" + TABLE, TODAY)["sales"]}
    assert kinds == {"blueharbor.com": True, "solarkite.io": False, "quietfox.ai": False}


def test_the_day_is_found():
    day = lambda t: read(t + "\n" + TABLE, TODAY)["day"]  # noqa: E731
    assert day("$301k in Sales on December 23rd - BlueHarbor.com sold for $21,500 - Daily Market Report\nUp from sales on December 22nd") == "2026-12-23"
    assert day("https://namebio.com/blog/34-7k-in-sales-on-november-11th-2026-blueharbor-com/") == "2026-11-11"
    assert day("Daily Market Report for December 31st") == "2025-12-31"  # not the one still to come
    assert day("Market 10 open. Published 2026-12-02") == "2026-12-02" and day("") is None
    page = ("$301k in Sales on December 23rd - Daily Market Report\nDomain\tPrice\tVenue\n" + TABLE
            + "$268k in Sales on December 22nd - Daily Market Report\nDomain\tPrice\tVenue\ngreenmill.com\t$19,000\tSedo\ntinyowl.com\t$7,777\tSedo\n")
    r = read(page, TODAY)
    assert r["day"] == "2026-12-23" and {s["domain"]: s["day"] for s in r["sales"]}["greenmill.com"] == "2026-12-22"


BY_DAY = {"2026-12-22": FULL, "2026-12-21": [("greenmill.com", 19000), ("tinyowl.com", 7777)], "2026-12-20": [("rivergarden.com", 3100)]}
EACH = {(d, n, p) for d, v in BY_DAY.items() for n, p in v}


def days_of(text):
    return {(s["day"], s["domain"], s["price"]) for s in read(text, TODAY)["sales"]}


def said(day, form):
    return date.fromisoformat(day).strftime(form).replace(" 0", " ")


@pytest.mark.parametrize("form", ["%d %B\t%Y", "%d %B%Y", "%d %b", "%A, %B %d, %Y", "%Y-%m-%d", "%m/%d/%Y", "%d %B %Y (3 sales)", "%d %b: $34.7k total",
                                  "Sales on %B %d", "%d %B\n%Y"])
@pytest.mark.parametrize("row", ["{}\t${:,}", "{}\n${:,}", "{}\n${:,}\nSedo"])
def test_a_line_with_a_day_begins_that_day(form, row):
    text = "\n".join("\n".join([said(d, form), *(row.format(*x) for x in v)]) for d, v in BY_DAY.items())
    assert days_of(text) == EACH == days_of(text + "\n24 December 2026")  # the page's own date at the foot
    if "Sales" not in form:
        assert days_of("Report 20 December to 22 December 2026\nDomain\tPrice\n" + text) == EACH


def test_a_day_after_each_sale_or_under_a_headline_begins_nothing():
    rows = [f"{n}\n${p:,}\nSedo\n{d}" for d, n, p in sorted(EACH)]
    assert days_of("\n".join(rows)) == EACH == days_of("December 24, 2026\n" + "\n".join(rows))
    def post(day, sales):  # a blog names the day it was published under the title  # noqa: E306
        return (f"$34.7k in Sales on {said(day, '%B %d')} - Daily Market Report\nDecember 24, 2026\nDomain\tPrice\tVenue\n"
                + "".join(f"{n}\t${p:,}\tSedo\n" for n, p in sales))
    assert days_of(post("2026-12-22", FULL) + "Related\nDecember 21, 2026\nDecember 20, 2026") == {x for x in EACH if x[0] == "2026-12-22"}
    assert days_of("\n".join(post(d, v) for d, v in BY_DAY.items())) == EACH
    r = read("Up from sales on December 21st\n" + TABLE, TODAY)  # a sentence
    assert r["day"] == "2026-12-21" and {s["day"] for s in r["sales"]} == {None}


# ---------------------------------------------------------------- keeping them
@pytest.fixture
def svc(db, monkeypatch):
    monkeypatch.setenv("DROPCATCH_WORKERS", "1")
    s = ScoreService(db)
    rows = "".join(f"{w},6,9000,30000,8000,300,{2500 + 10 * i},60000,4000,250,{2600 + 10 * i},60000,4000\n" for i, w in enumerate(WORDS))
    s.import_sales(HEAD + rows)
    return SalesReports(db, s, Advisor(db, s))


WORDS = "blue harbor green mill tiny owl solar kite quiet fox home garden river stone travel cloud smart coffee pet health city light".split()


def test_a_day_is_kept_merged_and_removed(svc):
    res = svc.add("blueharbor.com $21,500\ngreenmill.com $19,000", "2026-12-20", "namebio")
    assert res == {"days": ["2026-12-20"], "added": 2, "found": 2, "double": 0}
    assert svc.add("blueharbor.com $21,500\ntinyowl.com 7777 USD", "2026-12-20", "NameBio")["added"] == 1  # the same day again
    st = svc.state()
    assert [(r["day"], r["source"], r["sales"], r["high"], r["low"], r["top"]) for r in st["reports"]] == \
        [("2026-12-20", "NameBio", 3, 21500, 7777, "blueharbor.com")]
    rid = st["reports"][0]["id"]
    sales = svc.sales(rid)["sales"]
    assert [s["domain"] for s in sales] == ["blueharbor.com", "greenmill.com", "tinyowl.com"] and all(s["low"] < s["est"] < s["high"] for s in sales)
    near = Comps(svc.db).near("blueharbor.net")
    assert near[0]["domain"] == "blueharbor.com" and near[0]["venue"] == "NameBio" and near[0]["sold_at"] == "2026-12-20"
    assert svc.remove(rid) and not svc.remove(rid) and svc.sales(rid) is None and Comps(svc.db).near("blueharbor.net") == []
    with pytest.raises(ValueError):
        svc.add("nothing in here", None, "")


def test_your_own_finds_stand_beside_the_reports_and_no_sale_twice(svc):
    before = svc.missing()
    assert svc.add("blueharbor.com 21000\ntinyowl.com $7,777\ngreenmill.com $900", "2026-12-10", "NameBio", own=True)["added"] == 3
    assert svc.missing() == before and svc.usual() == "NameBio"  # no daily report: it is still asked for
    look = svc.preview("tinyowl.com $7,800\nsolarkite.io $9,000", own=True)
    assert [x["domain"] for x in look["double"]] == ["tinyowl.com"] and look["learns"] and look["source"] == salesreport.OWN
    res = svc.add("tinyowl.com $7,800\nsolarkite.io $9,000", "2026-12-22", own=True)
    assert res["added"] == 1 and res["double"] == 1  # you had that one
    res = svc.add("blueharbor.com $21,500\nquietfox.ai $4,250\ngreenmill.com $19,000", "2026-12-20", "NameBio")
    assert res["added"] == 3 and res["double"] == 1  # greenmill.com was sold twice, for $900 and for $19,000
    kept = sorted((r["domain"], r["price"], r["source"]) for r in svc.db.q("SELECT s.domain, s.price, r.source FROM report_sales s JOIN reports r ON r.id=s.report"))
    assert kept == [("blueharbor.com", 21500, "NameBio"), ("greenmill.com", 900, salesreport.OWN), ("greenmill.com", 19000, "NameBio"),
                    ("quietfox.ai", 4250, "NameBio"), ("solarkite.io", 9000, salesreport.OWN), ("tinyowl.com", 7777, salesreport.OWN)]
    assert svc.add("blueharbor.com $21,500", "2026-12-23", own=True) == {"days": ["2026-12-23"], "added": 0, "found": 1, "double": 1}
    assert "2026-12-23" not in [r["day"] for r in svc.state()["reports"]]  # no empty day is left
    assert len([x for x in Comps(svc.db).near("blueharbor.net") if x["domain"] == "blueharbor.com"]) == 1
    assert {(d, p): low for d, p, _, low in svc._rows()}.get(("solarkite.io", 9000)) == 7777  # the least you note, not that day's only sale


def test_closest_sales_come_from_every_list_and_each_once(svc):
    comps = Comps(svc.db)
    files = "".join(f"blueharbor{x}.net,{1000 + i},2020-01-01,Elsewhere\n" for i, x in enumerate(("shop", "cafe", "land", "city", "home", "farm", "park", "team", "club", "tour")))
    comps.add(("domain,price,date,venue\nblueharbor.com,21400,2026-12-19,Elsewhere\n" + files).encode())
    svc.add("blueharbor.com $21,500\ntheblueharborstoreonline.org $5,000", "2026-12-20", "NameBio")
    svc.add("blueharborspa.net $900", "2026-12-21", own=True)
    got = comps.near("blueharbor.net")
    assert len(got) == 8 and got[0]["domain"] == "blueharbor.com" and got[0]["venue"] == "NameBio + Elsewhere" and got[0]["price"] == 21500  # about the same price: one sale
    assert ("blueharborspa.net", salesreport.OWN, "2026-12-21") in [(r["domain"], r["venue"], r["sold_at"]) for r in got]
    assert [r["fit"] for r in got] == sorted((r["fit"] for r in got), reverse=True) and comps.near("blueharbor.net", 1)[0] == got[0]
    assert comps.totals() == {"report": 2, "own": 1, "hot": 0, "import": 11, "sold": 0, "reports": "NameBio"}
    svc.add("bluemill.com $700", "2026-12-20", "DNJournal")
    assert comps.totals()["reports"] == "Daily reports" and comps.near("12.com") == []


def test_a_find_without_a_date_does_not_get_its_neighbours(svc, monkeypatch):
    text = "solarkite.io 9000 on 14 December 2026\nblueharbor.com went for $21,000"
    look = svc.preview(text, own=True)
    today = salesreport.here().date().isoformat()
    assert look["day"] == today and not look["dated"] and svc.add(text, None, own=True)["days"] == ["2026-12-14", today]


def test_an_endless_word_holds_up_nothing():
    from time import monotonic
    from dropcatch.findnames import find_names
    t, junk = monotonic(), "x" * 400_000
    assert got(f"{junk}\nblueharbor.com $21,500 {junk}") == [("blueharbor.com", 21500)] and find_names(f"{junk}.a b.c blueharbor.com {junk}") == ["blueharbor.com"]
    assert monotonic() - t < 5


def test_many_own_finds_of_one_day_are_all_kept(svc):
    names = [f"{a}{b}.com ${3000 + 7 * n:,}" for n, (a, b) in enumerate((a, b) for a in WORDS for b in WORDS if a != b)]
    assert svc.add("\n".join(names[:250]), None, own=True)["added"] == 250


def test_only_the_highest_hundred_of_a_day_count(svc):
    lines = [f"{a}{b}.com ${3000 + 7 * n:,}" for n, (a, b) in enumerate((a, b) for a in WORDS for b in WORDS if a != b)]
    assert svc.add("\n".join(lines[:80]), "2026-12-20", "x")["added"] == 80
    svc.add("\n".join(lines[80:240]), "2026-12-20", "x")
    r = svc.state()["reports"][0]
    assert r["sales"] == MOST and r["high"] == 3000 + 7 * 239 and r["low"] == 3000 + 7 * 140


def test_several_days_in_one_paste(svc):
    page = "Sales report for December 21st, 2026\nblueharbor.com $21,500\nSales report for December 20th, 2026\ngreenmill.com $19,000\n"
    assert svc.add(page, "2026-12-22", "x")["days"] == ["2026-12-20", "2026-12-21"]
    assert svc.add("Sales report for December 21st, 2026\ntinyowl.com $5,000", "2026-12-19", "x")["days"] == ["2026-12-19"]  # the day you chose


def test_the_exam_leaves_the_sale_out_of_the_figures():
    st = SalesStats({"solar": {"start": (3.0, 10000.0, 20000.0, 7071.0)}, "home": {"end": (1.0, 20000.0, 20000.0, 0.0)}}, {})
    x = Less(st, ["solar", "home"], 20000)
    n, avg, top, _ = x.kw4("solar", "start")
    assert (n, avg) == (2, 5000) and top < 20000 and x.kw("home", "end") == (0, 0)
    assert Less(st, ["solar", "home"], 90000).kw4("solar", "start") == st.kw4("solar", "start")  # that sale can't be among them


def test_the_marks():
    row = lambda price, est, auction=0: {"price": price, "est": est, "low": est / 2, "high": est * 2, "auction": auction}  # noqa: E731
    rows = [row(4000, 4000), row(8000, 4000), row(2000, 10000), row(500, 9000), row(9000, 100, 1), row(5000, 0)]
    assert SalesReports.marks(rows) == {"checked": 3, "miss": 2.0, "inside": .667, "close": .667} and SalesReports.marks([]) == {"checked": 0}


# ---------------------------------------------------------------- learning from them
def paste(svc, days, source, shift, seed=3):
    """Days of made-up sales the way the model describes them, all prices moved by the same factor. Under $2,000 none is reported."""
    rng, names, m, usual = random.Random(seed), [f"{a}{b}.com" for a in WORDS for b in WORDS if a != b], P.model(), svc.advisor.usual()
    level = {n: m.log_price(P.features(context(n, sales=svc.scores.sales()), score_domain(n, lean=True).score, usual)) for n in names}
    for d in range(1, days + 1):
        sales = {n: round(p) for n in rng.sample(names, 200) if (p := math.exp(level[n] + rng.gauss(0, m.spreads["two"])) * shift) >= 2000}
        svc.add("\n".join(f"{n}\t${p:,}" for n, p in sales.items()), f"2026-12-{d:02}", source)


async def test_a_real_change_is_learned_shown_and_taken_back(svc):
    before = svc.advisor.price("greenkite.com")["price"]
    paste(svc, 6, "My list", 2.0)
    res = await svc.learn()
    assert res["what"] == "changed" and res["after"] < res["before"] and res["tested_on"] > 50
    assert .45 < sum(svc.advisor.lessons.get(k, 0) for k in ("all", "g:two|com")) < .8  # log 2 is .69
    after = svc.advisor.price("greenkite.com")
    assert 1.2 * before < after["price"] < 2 * before
    assert any("sales reports" in p["text"] and p["share"] > .2 for p in after["parts"])
    st = svc.state()
    assert st["lessons"][0]["text"] in ("All names", "Two-word .com names") and st["lessons"][0]["share"] > .1 and st["log"][0]["what"] == "changed"
    again = SalesReports(svc.db, svc.scores, Advisor(svc.db, svc.scores))  # after a restart
    assert again.advisor.price("greenkite.com")["price"] == after["price"]
    svc.forget()
    assert svc.advisor.price("greenkite.com")["price"] == before and svc.state()["lessons"] == [] and svc.state()["log"][0]["what"] == "reset"


async def test_nothing_is_learned_without_a_reason_or_with_too_little(svc):
    paste(svc, 3, "My list", 2.0)
    assert (await svc.learn())["what"] == "wait" and svc.state()["log"] == []
    for r in svc.state()["reports"]:
        svc.remove(r["id"])
    paste(svc, 6, "My list", 1.0)  # the estimates were right
    before = svc.advisor.price("greenkite.com")["price"]
    await svc.learn()
    assert .85 * before < svc.advisor.price("greenkite.com")["price"] < 1.15 * before


def test_a_handful_of_sales_proves_nothing(svc):
    names, stats, usual = [f"{a}{b}.com" for a in WORDS for b in WORDS if a != b], svc.scores.sales(), svc.advisor.usual()

    def study(*sold):  # how many names sold on each day, the newest day last
        left = iter(names)
        return lessons.study([(next(left), 5000 + 10 * n, day, 2000) for day, many in enumerate(sold) for n in range(many)], stats, usual, {})
    assert study(150, 2, 2, 2, 2)["what"] == "wait"
    res = study(60, 60, 60, 3, 3)  # two quiet days: the day before them helps with the proof
    assert res["what"] != "wait" and (res["learned_from"], res["tested_on"]) == (120, 66)
    assert (res := study(40, 40, 40, 40, 40))["tested_on"] == 80 and res["learned_from"] == 120


async def test_a_source_that_wants_to_be_asked_teaches_nothing_until_you_say_so(svc):
    before = svc.advisor.price("greenkite.com")["price"]
    paste(svc, 6, "NameBio", 2.0)
    assert not svc.learns("NameBio") and (await svc.learn())["what"] == "wait" and svc.sold("2026-01-01") == []
    st = svc.state()
    assert st["sources"] == [{"name": "NameBio", "learns": False, "note": st["sources"][0]["note"]}] and "permission" in st["sources"][0]["note"]
    assert st["total"]["checked"] > 100 and st["total"]["miss"] > 1.5  # the check needs no permission
    svc.allow("namebio", True)
    assert (await svc.learn())["what"] == "changed" and svc.advisor.price("greenkite.com")["price"] > 1.2 * before and len(svc.sold("2026-12-04")) > 100
    svc.allow("NameBio", False)
    assert svc.advisor.price("greenkite.com")["price"] == before


def test_a_report_without_a_source_gets_the_one_its_text_gives_away(svc):
    svc.add("$42k in Sales on December 20th - Daily Market Report\ngreenkite.com\t$9,000\nbluetable.com\t$7,000")
    assert [r["source"] for r in svc.state()["reports"]] == ["NameBio"] and svc._allowed() == []
    svc.add("silverfarm.com $8,000", "2026-12-21")
    st = svc.state()
    assert [r["source"] for r in st["reports"]] == ["", "NameBio"] and st["usual"] == "NameBio" and svc.preview("redfox.com $5,000")["source"] == "NameBio"


def test_the_corrections_can_be_said_in_words():
    said = [lessons.words(k) for k in ("all", "g:two|com", "g:L4|x", "t:ai", "t:cc", "in:home_services", "better")]
    assert said == ["All names", "Two-word .com names", "4-letter names outside .com", ".ai names", "Names in smaller country extensions",
                    "Names about home services", "Every 20 points of score"]


def test_sold_names_join_the_daily_learning_of_the_score():
    lr = Learning.__new__(Learning)
    days = [f"2026-12-{d:02}" for d in range(10, 10 + DAYS)]
    free = [(f"drop{i}.com", 0, "drops") for i in range(40)]
    lr.sold = lambda since: [(f"sold{i}.com", d) for i, d in enumerate(days * 3)]
    old, new = list(free), list(free)
    lr._add_sold(old, new)
    assert sum(y for _, y, s in new if s == "sales") == 3 and sum(y for _, y, s in old if s == "sales") == 3 * (DAYS - 1)
    assert sum(not y for _, y, s in new if s == "sales") == 6  # against dropped names nobody wanted
    lr.sold = lambda since: [("sold1.com", days[0])]
    old = list(free)
    lr._add_sold(old, [])
    assert old == free  # too few days


def at(monkeypatch, day, hour, minute=0, zone=6):
    """The PC's clock shows this, in a zone some hours ahead of UTC."""
    monkeypatch.setattr(salesreport, "here", lambda: datetime(2026, 12, day, hour, minute, tzinfo=timezone(timedelta(hours=zone))))


def test_the_report_that_comes_out_in_the_evening_is_about_the_day_before(svc, monkeypatch):
    for zone in (-8, 0, 6, 12):  # by this PC's own clock, wherever it stands
        at(monkeypatch, 24, 19, zone=zone)
        assert svc.newest() == date(2026, 12, 23) and svc.missing() == ["2026-12-23"], zone
        at(monkeypatch, 24, 18, 59, zone)
        assert svc.newest() == date(2026, 12, 22)
        at(monkeypatch, 25, 8, zone=zone)  # the next morning it is still the latest one
        assert svc.newest() == date(2026, 12, 23)
    svc.remind_at(True, "07:30")
    at(monkeypatch, 24, 7, 29)
    assert svc.newest() == date(2026, 12, 22)
    at(monkeypatch, 24, 7, 30)
    assert svc.newest() == date(2026, 12, 23)
    assert svc.preview("redfox.com $5,000")["day"] == "2026-12-23"  # the text names no day
    assert svc.preview("Sales on December 20th\nredfox.com $5,000")["day"] == "2026-12-20"
    for bad in ("", "25:00", "seven"):
        with pytest.raises(ValueError):
            svc.remind_at(True, bad)


def test_a_table_without_a_date_is_taken_for_the_right_day(svc, monkeypatch):
    def day(text="redfox.com $5,000\nbluefox.net $3,000"):
        return svc.preview(text)["day"]
    at(monkeypatch, 24, 19, 5)
    svc.add(TABLE, "2026-12-22", "NameBio")
    assert day() == "2026-12-23" and svc.preview("redfox.com $5,000")["known"] is None
    svc.add("silverfarm.com $8,000\ngreenkite.com $7,000\nbluetable.com $6,500", "2026-12-23", "NameBio")
    assert day() == "2026-12-23"  # the second half of the table
    at(monkeypatch, 25, 9)
    assert day() == "2026-12-23"
    at(monkeypatch, 25, 18, 20)
    assert day() == "2026-12-24"  # today's came out early
    again = svc.preview("silverfarm.com $8,000\ngreenkite.com $7,000\nbluetable.com $6,500")
    assert again["day"] == "2026-12-23" and again["known"] == {"day": "2026-12-23", "sales": 3}  # pasted twice
    part = svc.preview("silverfarm.com $8,000\ngreenkite.com $7,100\nbluetable.com $6,600")
    assert part["known"] is None and part["day"] == "2026-12-24"  # the same names at other prices are other sales
    assert svc.preview("Sales on December 21st\n" + TABLE)["day"] == "2026-12-21"  # the text's own day comes first


async def test_you_are_reminded_once_for_each_report_until_its_sales_are_in(svc, monkeypatch):
    n = svc.notifier = NullNotifier()
    n.configured = lambda: False
    at(monkeypatch, 22, 19)
    assert not await svc.remind() and svc.wanted() == {"days": ["2026-12-21"], "latest": "2026-12-21", "source": "NameBio"}  # no channel: only in the app
    n.configured = lambda: True
    assert await svc.remind() and not await svc.remind()
    svc.add(TABLE, "2026-12-21", "NameBio")
    assert svc.wanted()["days"] == []
    at(monkeypatch, 23, 18, 59)
    assert not await svc.remind()
    at(monkeypatch, 23, 19)
    assert await svc.remind() and not await svc.remind()  # nothing is pasted
    at(monkeypatch, 24, 21, 40)  # the PC was off at 19:00
    subject, text = svc.message()
    assert subject == "Paste NameBio's sales for 23 December" and "Also still to paste: 22 December." in text
    assert "https://namebio.com/blog/category/daily-market-report/" in text and "Sales reports" in text
    assert await svc.remind() and n.sent == [("report", f"Paste NameBio's sales for {d} December") for d in (21, 22, 23)]
    svc.add(TABLE, "2026-12-23", "NameBio")
    assert svc.wanted()["days"] == ["2026-12-22"] and svc.wanted()["latest"] == ""
    at(monkeypatch, 25, 19)
    svc.add(TABLE, "2026-12-24", "NameBio")
    assert not await svc.remind() and svc.wanted()["days"] == ["2026-12-22"]  # today's is in: the older one only shows in the app
    at(monkeypatch, 31, 19)
    assert "2026-12-22" not in svc.missing() and svc.missing()[0] == "2026-12-25"  # a week is enough


async def test_a_day_can_be_left_out_and_the_reminder_switched_off(svc, monkeypatch):
    n = svc.notifier = NullNotifier()
    n.configured = lambda: True
    at(monkeypatch, 24, 20)
    svc.add(TABLE, "2026-12-20", "My own list")
    assert svc.missing() == ["2026-12-21", "2026-12-22", "2026-12-23"]
    assert svc.message()[0] == "Paste My own list's sales for 23 December" and "http" not in svc.message()[1]
    svc.skip("2026-12-22")
    svc.skip("2026-12-23")
    assert svc.missing() == ["2026-12-21"] and not await svc.remind()
    assert svc.preview("redfox.com $5,000")["day"] == "2026-12-21"  # the one that is still to come
    svc.skip("2026-12-23", False)
    svc.remind_at(False, "19:00")
    assert svc.missing() == ["2026-12-21", "2026-12-23"] and svc.wanted()["days"] == [] and not await svc.remind() and n.sent == []
    svc.remind_at(True, "19:00")
    assert await svc.remind()
    with pytest.raises(ValueError):
        svc.skip("yesterday")


def test_the_page_asks_for_the_missing_day(client):  # noqa: F811
    login(client)
    want = client.get("/api/summary").json()["reports"]
    st = client.get("/api/reports").json()
    assert want == {"days": st["missing"], "latest": st["missing"][0], "source": "NameBio"} and len(want["days"]) == 1 and st["reminder"] == {"on": True, "time": "19:00", "sends": False}
    assert client.put("/api/reports/reminder", json={"on": True, "time": "7pm"}, headers=H).status_code == 400
    assert client.post("/api/reports/skip", json={"day": "soon"}, headers=H).status_code == 400
    st = client.put("/api/reports/reminder", json={"on": True, "time": "00:00"}, headers=H).json()
    day = st["missing"][0]
    assert st["reminder"]["time"] == "00:00" and day >= want["days"][0]
    assert client.post("/api/reports/skip", json={"day": day}, headers=H).json()["missing"] == []
    assert client.get("/api/summary").json()["reports"]["days"] == []
    assert client.post("/api/reports/skip", json={"day": day, "skip": False}, headers=H).json()["missing"] == [day]
    assert client.post("/api/reports", json={"text": TABLE, "day": day, "source": "NameBio"}, headers=H).status_code == 200
    assert client.get("/api/summary").json()["reports"]["days"] == []
    assert "report_reminder" not in json.dumps(client.get("/api/settings").json())


def test_the_page(client):  # noqa: F811
    login(client)
    st = client.get("/api/reports").json()
    assert st["reports"] == [] and st["total"]["checked"] == 0 and not st["stats"]
    r = client.post("/api/reports/read", json={"text": "NameBio Daily Market Report\n" + TABLE}, headers=H).json()
    assert r["found"] == 3 and r["source"] == "NameBio" and r["learns"] is False and "permission" in r["note"] and r["first"][0]["domain"] == "blueharbor.com"
    assert client.get("/api/reports").json()["reports"] == []  # only a look
    assert client.post("/api/reports", json={"text": "no sales here"}, headers=H).status_code == 400
    assert client.post("/api/reports", json={"text": TABLE, "day": "2099-01-01"}, headers=H).status_code == 400
    assert client.post("/api/reports", json={"text": TABLE, "day": "2026-12-20", "source": "NameBio"}, headers=H).json()["added"] == 3
    st = client.get("/api/reports").json()
    rid = st["reports"][0]["id"]
    assert client.get(f"/api/reports/{rid}").json()["sales"][0]["domain"] == "blueharbor.com"
    assert client.get("/api/estimates/blueharbor.net").json()["sales_near"][0]["price"] == 21500
    assert client.put("/api/reports/source", json={"source": "NameBio", "learns": True}, headers=H).json()["sources"][0]["learns"] is True
    assert client.post("/api/reports/forget", headers=H).status_code == 200
    assert client.delete(f"/api/reports/{rid}", headers=H).json() == {"ok": True} and client.get(f"/api/reports/{rid}").status_code == 404
    kept = json.dumps(client.get("/api/settings").json())
    assert "report_sources" not in kept and "price_lessons" not in kept
