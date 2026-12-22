import io
import json
import zipfile

import httpx
import pytest
import respx
from conftest import NullNotifier
from test_web import H, client, login  # noqa: F401

from dropcatch.closeouts import DYNADOT_API, GODADDY_URL, CloseoutService, parse_dynadot
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.scoring.service import ScoreService
from dropcatch.tldcount import count_rows, count_tlds


class TldRdap:
    """Registry by name: listed names are registered, 'down' TLDs fail, everything else is free."""

    def __init__(self, taken=(), down=()):
        self.taken, self.down, self.asked = set(taken), set(down), []

    async def lookup(self, domain):
        self.asked.append(domain)
        if domain.rsplit(".", 1)[-1] in self.down:
            raise httpx.ConnectError("no answer")
        return DomainState(domain, Stage.ACTIVE if domain in self.taken else Stage.AVAILABLE)


def godaddy_zip(records):
    """The layout GoDaddy uses: pretty-printed, one field per line, CRLF."""
    body = json.dumps({"meta": {"title": "closeouts"}, "data": records}, indent=2).replace("\n", "\r\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("closeout_listings.json", body)
    return buf.getvalue()


def service(db, rdap=None):
    return CloseoutService(db, ScoreService(db), None, NullNotifier(), rdap or TldRdap())


@pytest.mark.asyncio
async def test_tld_count_counts_only_registries_that_answered():
    rdap = TldRdap(taken={"lawyer.net", "lawyer.org", "lawyer.io"}, down={"ai", "co"})
    r = await count_tlds(rdap, "lawyer.com")
    assert r["tlds"] == 3 and r["tld_list"] == ["io", "net", "org"]
    assert r["tld_of"] == 9 and r["tld_checked"] == 7  # .ai and .co didn't answer: neither free nor taken
    rows = [{"domain": "lawyer.com"}, {"domain": "petcare.com", "tlds": 4}, {"domain": "other.com"}]
    await count_rows(rdap, rows, 2)
    assert rows[0]["tlds"] == 3 and rows[1]["tlds"] == 4 and "tlds" not in rows[2]  # kept, and limited to the best 2


def item(name, price="1500", **kw):
    """One record in the shape Dynadot's REST API answers with (checked against the live API on 18 Dec 2026)."""
    return {"domain_name": name, "domain_name_utf": name, "current_price": price, "is_idn": "No",
            "end_time_stamp": 1797713981000, "renewal_price": "880", "expired_revenue": "0",
            "estibot_appraisal": "3500", "inbound_links": 0, "monthly_visitors": 1, "currency": price,
            "is_active": "Yes", "auction_id": 48933098, "closeout_id": 33956083, "age": 1,
            "current_price_usd": int(price), "price_usd": int(price), **kw}


def page(*items):
    return {"code": 200, "message": "Success", "data": {"closeout_item_list": list(items)}}


def test_dynadot_answers_are_read_from_the_real_format():
    recs, err = parse_dynadot(page(item("Lawyer.com"), item("petcare.app", "500", estibot_appraisal="-1",
                                                             monthly_visitors=-1, age=8)))
    assert err is None and [r["domain"] for r in recs] == ["lawyer.com", "petcare.app"]
    r = recs[0]
    assert (r["price"], r["renewal"], r["value"], r["links"], r["visitors"], r["age"]) == (15.0, 8.8, 35.0, 0, 1, 1)
    assert r["ends"] == "2026-12-19T20:59:41Z"  # end_time_stamp is in milliseconds
    assert recs[1]["price"] == 5.0 and recs[1]["value"] is None and recs[1]["visitors"] is None  # -1 means unknown
    _, err = parse_dynadot({"code": 401, "message": "Unauthorized",
                            "error": {"description": "The IP 1.2.3.4 is not authorized to access the API."}})
    assert err == "The IP 1.2.3.4 is not authorized to access the API."
    assert parse_dynadot(page()) == ([], None)


@pytest.mark.asyncio
@respx.mock
async def test_godaddy_closeouts_are_scored_without_auction_bid_numbers(db):
    recs = [{"domainName": "LAWYERSHOP.COM", "link": "https://gd/l", "auctionType": "BuyNow", "price": "$5",
             "numberOfBids": 0, "domainAge": 12, "valuation": "$2,400", "exactMatchTlds": 6,
             "auctionEndTime": "2026-12-20T16:00:00Z"},
            {"domainName": "xqzv-kkj.net", "price": "$5", "numberOfBids": 0, "exactMatchTlds": 0}]
    respx.get(GODADDY_URL).mock(return_value=httpx.Response(200, content=godaddy_zip(recs)))
    svc = service(db)
    svc.save_config({"min_score": 30})
    assert (await svc.run("godaddy"))["ok"]
    st = svc.state("godaddy")
    assert st["total"] == 2 and [r["domain"] for r in st["rows"]] == ["lawyershop.com"]
    r = st["rows"][0]
    assert (r["price"], r["value"], r["age"], r["link"]) == ("$5", "$2,400", 12, "https://gd/l")
    assert r["tlds"] == 5 and r["tlds_all"] == 6  # Estibot counts the name itself; the column shows other extensions
    # a closeout has no bids by definition: the auction-bid numbers are left out, the listing numbers kept
    from dropcatch.closeouts import _closeout_metrics
    from dropcatch.feeds import AuctionMetrics
    met = AuctionMetrics()
    met.add({"domainName": "lawyershop.com", "numberOfBids": 0, "price": "$5", "exactMatchTlds": 6, "valuation": "$2,400",
             "auctionType": "BuyNow", "auctionEndTime": "2026-12-20T16:00:00Z"})
    m = _closeout_metrics(met)(["lawyershop.com"])["lawyershop.com"]
    assert m["tld_count"] == 6 and m["appraisal"] == 2400
    assert not {"bids", "auction_price", "auction_type", "hours_left"} & set(m)


@pytest.mark.asyncio
@respx.mock
async def test_dynadot_closeouts_need_your_account_then_page_through(db):
    svc = service(db, TldRdap(taken={"lawyerpro.net", "lawyerpro.org"}))
    res = await svc.run("dynadot")
    assert not res["ok"] and "Dynadot account" in res["message"]
    with pytest.raises(ValueError):
        svc.save_config({"dynadot": True})
    db.save_account("dynadot", {"api_key": "k", "currency": "USD"})
    big = [item(f"name{i}x.com", "3000") for i in range(999)] + [item("lawyerpro.com")]
    pages = [httpx.Response(200, json=page(*big)), httpx.Response(200, json=page(item("carshop.com", "500")))]
    route = respx.get(DYNADOT_API).mock(side_effect=pages * 2)  # the list is read twice
    svc.save_config({"dynadot": True, "min_score": 0, "tld_top": 5})
    assert (await svc.run("dynadot"))["ok"]
    assert route.call_count == 4 and route.calls[0].request.headers["authorization"] == "Bearer k"
    assert "k" not in route.calls[0].request.url.params.values()  # the key goes in a header, never the address
    assert route.calls[1].request.url.params["page"] == "2" and route.calls[1].request.url.params["page_size"] == "1000"
    st = svc.state("dynadot")
    rows = {r["domain"]: r for r in st["rows"]}
    assert st["total"] == 1001 and rows["carshop.com"]["price"] == 5.0
    assert rows["lawyerpro.com"]["price"] == 15.0 and rows["lawyerpro.com"]["value"] == 35.0
    assert rows["lawyerpro.com"]["tlds"] == 2
    assert sum(r.get("tlds") is not None for r in st["rows"]) == 5  # only the best 5 are looked up


@pytest.mark.asyncio
@respx.mock
async def test_a_dynadot_refusal_keeps_the_old_list(db):
    db.save_account("dynadot", {"api_key": "bad"})
    db.set_setting("closeouts_state", {"dynadot": {"rows": [{"domain": "kept.com", "score": 60}], "total": 1}})
    respx.get(DYNADOT_API).mock(return_value=httpx.Response(401, json={
        "code": 401, "message": "Unauthorized", "error": {"description": "The IP 1.2.3.4 is not authorized to access the API."}}))
    res = await service(db).run("dynadot")
    assert not res["ok"] and "not authorized" in res["message"]
    assert service(db).state("dynadot")["rows"][0]["domain"] == "kept.com"


def test_due_runs_each_chosen_list_once_a_day(db):
    from datetime import datetime, timezone
    svc = service(db)
    at = datetime(2026, 12, 18, 15, 5, tzinfo=timezone.utc)
    assert svc.due(at) == []  # off by default
    svc.save_config({"enabled": True})
    assert svc.due(at) == ["godaddy"] and svc.due(at.replace(hour=14)) == []
    db.set_setting("closeouts_state", {"godaddy": {"ran_on": "2026-12-18"}})
    assert svc.due(at) == []


def test_closeouts_api(client):  # noqa: F811
    login(client)
    r = client.get("/api/closeouts", headers=H).json()
    assert r["config"]["godaddy"] is True and r["config"]["dynadot"] is False and set(r["sources"]) == {"godaddy", "dynadot"}
    assert r["dynadot_account"] is False
    assert client.put("/api/closeouts", json={"top": 99999}, headers=H).json()["top"] == 5000
    assert client.put("/api/closeouts", json={"dynadot": True}, headers=H).status_code == 400  # no Dynadot account
    assert client.post("/api/closeouts/run", json={"source": "dynadot"}, headers=H).status_code == 400
    assert client.post("/api/closeouts/run", json={"source": "sedo"}, headers=H).status_code == 400
    assert "closeouts" not in client.get("/api/settings", headers=H).json()


@pytest.mark.asyncio
@respx.mock
async def test_dynadot_past_the_last_page_is_a_server_error_and_ends_the_list(db):
    db.save_account("dynadot", {"api_key": "k", "currency": "USD"})
    full = [item(f"name{i}x.com") for i in range(1000)]
    end = httpx.Response(500, json={"code": 500, "message": "Internal Server Error",
                                    "error": {"description": "Error get the closeout list, please try again."}})
    respx.get(DYNADOT_API).mock(side_effect=[httpx.Response(200, json=page(*full)), end] * 2)
    recs = await service(db).fetch_dynadot("k", "USD")
    assert len(recs) == 1000


@pytest.mark.asyncio
@respx.mock
async def test_dynadot_names_skipped_when_the_list_shifts_are_read_on_the_second_pass(db, monkeypatch):
    import dropcatch.closeouts as co
    monkeypatch.setattr(co, "DYNADOT_PAGE", 3)
    a, b, c, d, e = (item(f"n{i}.com") for i in range(5))
    # first pass: the list shifts after page 1 and "n3" falls between the pages; the second pass reads it whole
    respx.get(DYNADOT_API).mock(side_effect=[httpx.Response(200, json=page(a, b, c)), httpx.Response(200, json=page(e)),
                                             httpx.Response(200, json=page(a, b, c)), httpx.Response(200, json=page(d, e))])
    recs = await service(db).fetch_dynadot("k", "USD")
    assert sorted(r["domain"] for r in recs) == ["n0.com", "n1.com", "n2.com", "n3.com", "n4.com"]


def test_dynadot_numbers_reach_the_scoring_engine():
    from dropcatch.closeouts import dynadot_metrics
    recs, _ = parse_dynadot(page(item("lawyer.com", inbound_links=40, monthly_visitors=300), item("x.app", estibot_appraisal="-1")))
    m = dynadot_metrics({r["domain"]: r for r in recs})(["lawyer.com", "x.app"])
    assert m["lawyer.com"] == {"appraisal": 35.0, "backlinks": 40, "pageviews": 300, "listed_age": 1, "revenue": 0,
                               "closeout_price": 15.0, "closeout_renewal": 8.8}
    assert "appraisal" not in m["x.app"]


def test_dynadot_names_open_on_dynadot(db):
    recs, _ = parse_dynadot(page(item("Lawyer.com")))
    assert recs[0]["link"] == "https://www.dynadot.com/domain/search?domain=lawyer.com"
    assert recs[0]["ends"].endswith("Z") and "T" in recs[0]["ends"]
    db.set_setting("closeouts_state", {"dynadot": {"rows": [{"domain": "old.com"}]}})  # saved by an older version
    assert CloseoutService(db, None, None, None, None).state("dynadot")["rows"][0]["link"].endswith("=old.com")
