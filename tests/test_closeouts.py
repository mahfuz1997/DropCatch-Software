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


def test_dynadot_answers_are_read_whatever_their_shape():
    nested = {"GetExpiredCloseoutDomainsResponse": {"ResponseCode": 0, "Status": "success", "ExpiredCloseoutDomains": [
        {"DomainName": "Lawyer.com", "Price": "15.00", "EndTime": "2026-12-20"}, {"DomainName": "petcare.com"}]}}
    recs, err = parse_dynadot(nested)
    assert err is None and [r["domain"] for r in recs] == ["lawyer.com", "petcare.com"]
    assert recs[0]["price"] == "15.00" and recs[0]["ends"] == "2026-12-20"
    flat, _ = parse_dynadot({"status": "success", "data": {"closeouts": [{"domain": "bluewidget.com", "current_price": 5}]}})
    assert flat == [{"domain": "bluewidget.com", "price": 5, "ends": None}]
    _, err = parse_dynadot({"Response": {"ResponseCode": "-1", "Error": "invalid key"}})
    assert err == "invalid key"
    assert parse_dynadot({"GetExpiredCloseoutDomainsResponse": {"ResponseCode": 0}}) == ([], None)  # empty list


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
    page0 = {"GetExpiredCloseoutDomainsResponse": {"ResponseCode": 0, "Status": "success", "CloseoutDomains": [
        {"Domain": f"name{i}x.com", "Price": "30"} for i in range(99)] + [{"Domain": "lawyerpro.com", "Price": "15"}]}}
    page1 = {"GetExpiredCloseoutDomainsResponse": {"ResponseCode": 0, "CloseoutDomains": [{"Domain": "carshop.com", "Price": "5"}]}}
    route = respx.get(DYNADOT_API).mock(side_effect=[httpx.Response(200, json=page0), httpx.Response(200, json=page1)])
    svc.save_config({"dynadot": True, "min_score": 0, "tld_top": 5})
    assert (await svc.run("dynadot"))["ok"]
    assert route.call_count == 2 and route.calls[0].request.url.params["command"] == "get_expired_closeout_domains"
    assert route.calls[1].request.url.params["page_index"] == "1"
    st = svc.state("dynadot")
    rows = {r["domain"]: r for r in st["rows"]}
    assert st["total"] == 101 and rows["carshop.com"]["price"] == "5"
    assert rows["lawyerpro.com"]["price"] == "15" and rows["lawyerpro.com"]["tlds"] == 2
    assert sum(r.get("tlds") is not None for r in st["rows"]) == 5  # only the best 5 are looked up


@pytest.mark.asyncio
@respx.mock
async def test_a_dynadot_refusal_keeps_the_old_list(db):
    db.save_account("dynadot", {"api_key": "bad"})
    db.set_setting("closeouts_state", {"dynadot": {"rows": [{"domain": "kept.com", "score": 60}], "total": 1}})
    respx.get(DYNADOT_API).mock(return_value=httpx.Response(200, json={"Response": {"ResponseCode": "-1", "Error": "invalid key"}}))
    res = await service(db).run("dynadot")
    assert not res["ok"] and "invalid key" in res["message"]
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
