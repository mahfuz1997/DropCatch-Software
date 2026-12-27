import math
from datetime import timedelta

import pytest
from conftest import NullNotifier

from dropcatch.advice import Advisor, nice
from dropcatch.clock import utcnow
from dropcatch.money import Portfolio
from dropcatch.offers import Offers
from dropcatch.scoring.service import ScoreService
from test_web import H, client, login  # noqa: F401 - fixture

HEAD = ("keyword,exact_sale_count,exact_price_avg,exact_price_max,exact_price_stddev,start_sale_count,start_price_avg,start_price_max,"
        "start_price_stddev,end_sale_count,end_price_avg,end_price_max,end_price_stddev\n")


@pytest.fixture
def adv(db):
    s = ScoreService(db)
    a = Advisor(db, s)
    assert a.price("solarhome.com") is None  # no sales figures, no suggestion
    s.import_sales(HEAD + "solar,5,9000,30000,8000,900,3000,90000,4000,400,2500,60000,3000\n"
                          "home,5,9000,30000,8000,900,2600,50000,3000,900,2800,80000,4000\n"
                          "zebra,0,0,0,0,4,120,200,40,4,110,200,40\nlamp,0,0,0,0,5,130,200,40,5,120,220,40\n")
    return Advisor(db, s)


def own(**kw):
    return {"domain": "solarhome.com", "status": "owned", "renewal": 11, "score": 88, "registered_at": utcnow().isoformat(), **kw}


def test_a_price_comes_with_its_figures(adv):
    p = adv.price("solarhome.com")
    assert p["low"] < p["price"] < p["high"] and 3000 < p["price"] < 15000
    assert '"solar" at the start: 900 sales, $3,000 on average, highest $90,000' in p["why"] and p["strength"] == 3
    assert p["usual"]["text"] == "Two-word .com names usually sell for about" and 2000 < p["usual"]["price"] < p["price"]
    assert any(x["text"].startswith("Its score of ") and x["share"] > 0 for x in p["parts"])
    whole = p["usual"]["price"] * math.prod(1 + x["share"] for x in p["parts"])
    assert whole == pytest.approx(p["price"], rel=0.12)  # the parts make up the price; the smallest ones aren't shown
    assert [nice(v) for v in (12, 1234, 98765)] == [50, 1200, 99000]


def test_better_names_get_better_prices(adv):
    """What an estimate has to get right in any case: the order of names of one kind, and that weak ones cost little."""
    price = lambda d: (adv.price(d) or {}).get("price", 0)  # noqa: E731
    assert price("home.com") > 5 * price("solarhome.com") > 5 * price("solarhome.net")
    assert price("solarhome.com") > price("solar-home.com") and price("solarhome.com") > 1.5 * price("zebralamp.com")
    assert price("clothswait.com") < 3000 and price("qwertplikas.com") < 2000 and price("mybestcheapshoes4u.com") < 2000  # hardly ever sold
    assert price("kivo.com") > price("kivoranda.com") and price("abc.com") > price("abcd.com")
    assert adv.price("clothswait.com")["parts"][-1]["share"] < 0 and "less often" in adv.price("clothswait.com")["parts"][-1]["text"]
    assert price("8888.com") == 6000 and price("58172.com") == 180 and adv.price("581725555.com") is None and adv.price("8888.net") is None
    assert adv.price("solarhome.rocks") is None and adv.price("xn--mnchen-3ya.de") is None  # no market there, and no figures for it


def test_a_word_that_sold_for_a_fortune(db):
    s = ScoreService(db)
    s.import_sales(HEAD + "solar,12,80000,900000,250000,20,3000,90000,4000,20,2500,60000,3000\n"
                          "lunar,2,3000,5000,2000,20,3000,90000,4000,20,2500,60000,3000\n")
    a = Advisor(db, s)
    solar, lunar = a.price("solar.com"), a.price("lunar.com")
    record = lambda p: [x["share"] for x in p["parts"] if "highest price" in x["text"]]  # noqa: E731
    assert solar["price"] > 2 * lunar["price"] and record(solar)[0] > 0.3
    assert not record(lunar)                  # its record is below what the name should bring
    assert not record(a.price("solar.net"))   # such a sale was the .com


def test_renew_or_drop(adv):
    good, poor = adv.price("solarhome.com"), adv.price("zebralamp.com")
    assert adv.renew(own(), good)["do"] == "keep"
    a = adv.renew(own(domain="zebralamp.com", score=40), poor)
    assert a["do"] == "drop" and "against $11 to renew" in a["why"]
    assert adv.renew(own(domain="zebralamp.com", score=90), poor)["do"] == "think"  # a high score isn't thrown away
    assert adv.renew(own(registered_at=(utcnow() - timedelta(days=1700)).isoformat()), good)["do"] == "think"
    assert adv.renew(own(domain="zebralamp.com", score=40, offer=200), poor)["do"] == "keep"
    assert adv.renew(own(status="sold"), good) is None
    assert adv.renew(own(score=None), None) is None


async def test_the_reminder_says_what_the_advice_is(db, adv):
    p = Portfolio(db, None, n := NullNotifier())
    p.advisor = adv
    body = []

    async def send(event, subject, text, **kw):
        body.append(text)
    n.send = send
    p.add(["zebralamp.com"], "Porkbun", 11)
    db.x("UPDATE portfolio SET expires=?, score=40", ((utcnow() + timedelta(days=5)).isoformat(),))
    assert await p.remind() == 1 and "(Porkbun): probably not worth renewing" in body[0]


def test_short_prices_for_lists(adv):
    got = adv.short(["solarhome.com", "xqzvk.com"])
    full = adv.price("solarhome.com")
    assert got == {"solarhome.com": [full["price"], full["low"], full["high"], full["chance"], full["strength"], *got["solarhome.com"][5:]], "xqzvk.com": None}
    assert len(got["solarhome.com"]) == 7 and got["solarhome.com"][6] == 12  # likely income and cost


def test_how_strong_an_estimate_is_for_filters(adv, db):
    names = ["solarhome.com", "zebralamp.com", "xqzvk.com"]
    assert adv.strengths(names) == {"solarhome.com": 3, "zebralamp.com": 1, "xqzvk.com": 0}
    assert {d: p[4] if p else 0 for d, p in adv.short(names).items()} == adv.strengths(names)  # what the lists show
    adv.offers = Offers(db)
    for d in names[1:]:
        adv.offers.add({"domain": d, "who": "Ann", "amount": 900})
    assert adv.strengths(names) == {"solarhome.com": 3, "zebralamp.com": 1, "xqzvk.com": 3}  # the last price is the offer itself


def test_prices_for_any_name(client):  # noqa: F811
    login(client)
    assert client.get("/api/estimates/solarhome.com").json() == {"domain": "solarhome.com", "suggest": None, "sales": False, "own": None, "worth": None, "buyers": None, "buyers_auto": True,
        "past": None, "blocklist": {"on": True, "listed": None, "state": {}, "error": ""}, "sales_near": [],
        "comps": {"report": 0, "own": 0, "hot": 0, "import": 0, "sold": 0, "reports": "Daily reports"}, "taste": None}
    client.app.state.svc.scores.import_sales(HEAD + "solar,5,9000,30000,8000,900,3000,90000,4000,400,2500,60000,3000\n"
                                             "home,5,9000,30000,8000,900,2600,50000,3000,900,2800,80000,4000\n")
    r = client.get("/api/estimates/SolarHome.com").json()
    assert r["sales"] and r["suggest"]["low"] < r["suggest"]["price"] < r["suggest"]["high"]
    db = client.app.state.svc.db
    db.x("INSERT INTO portfolio (domain, status) VALUES ('solarhome.com', 'owned')")
    own = client.get("/api/estimates/solarhome.com").json()["own"]
    assert own["asking"] is None
    assert client.patch(f"/api/portfolio/{own['id']}", json={"asking": r["suggest"]["price"]}, headers=H).status_code == 200  # Use it
    assert client.get("/api/estimates/solarhome.com").json()["own"]["asking"] == r["suggest"]["price"]
    many = client.post("/api/estimates", json={"domains": ["solarhome.com", "not a name", 5]}, headers=H).json()
    assert list(many) == ["solarhome.com"] and many["solarhome.com"][0] == r["suggest"]["price"]
    assert client.get("/api/estimates/nonsense").status_code == 400


def test_names_with_numbers(adv):
    assert adv.price("solar.com") and adv.price("solar-home.com")
    assert adv.price("solar69420.com") is None and adv.price("confirmation-id2189.com") is None
    p = adv.price("solar24.com")  # a number people choose; no figures of the word alone are used for it
    assert p["strength"] == 1 and p["why"] == [] and p["usual"]["text"].startswith("Letter-and-number .com names")


def test_corrections_from_the_daily_reports_change_prices_at_once(adv):
    before = adv.price("solarhome.com")["price"]
    adv.learn({"g:two|com": 0.5})
    assert adv.price("solarhome.com")["price"] > 1.2 * before
    adv.learn({})
    assert adv.price("solarhome.com")["price"] == before
