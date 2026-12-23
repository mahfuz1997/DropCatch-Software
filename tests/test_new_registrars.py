"""The nine registrars added in 0.11, against answers in the form their documentation shows. Nothing reaches a real API."""

import json
from urllib.parse import parse_qs
from xml.etree import ElementTree

import httpx
import pytest
import respx
from test_registrars import make

from dropcatch.registrars import REGISTRARS, base
from dropcatch.registrars.inwx import totp
from dropcatch.registrars.opensrs import decode, envelope, signature
from dropcatch.speed import HOSTS

J = httpx.Response
CFG = {
    "cloudflare": dict(account_id="acc", token="t"), "vercel": dict(token="t", team_id="team_1"),
    "namebright": dict(client_id="nb:a:b", client_secret="s"),
    "opensrs": dict(username="u", api_key="k", reg_username="user1", reg_password="pw12345678"),
    "centralnic": dict(login="l", password="p", contact_id="P-A", ns1="ns1.x.net", ns2="ns2.x.net"),
    "realtimeregister": dict(api_key="k", customer="me", contact_id="c1"),
    "inwx": dict(username="u", password="p", contact_id=7), "internetbs": dict(api_key="k", password="p"), "netim": dict(login="l", secret="s", owner="O1", contact_id="C1"),
}


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(base, "SPEED", 0.001)
    monkeypatch.setattr(base, "FOLLOW_FOR", 5000)  # five seconds: a slow machine can stand still for one


def new(key, **kw):
    return make(key, **CFG[key], **kw)


def sent(route, i=-1):
    return json.loads(route.calls[i].request.content)


# Cloudflare
C = "https://api.cloudflare.com/client/v4/accounts/acc/registrar/"


def cf(result=None, code=200, error=None):
    return J(code, json={"success": not error, "errors": [error] if error else [], "messages": [], "result": result})


def cf_check(**kw):
    respx.post(C + "domain-check").mock(return_value=cf({"domains": [{"name": "a.com", "registrable": True, "tier": "standard",
                                        "pricing": {"currency": "USD", "registration_cost": "8.57"}, **kw}]}))


@respx.mock
async def test_cloudflare_waits_for_the_workflow():
    cf_check()
    buy = respx.post(C + "registrations").mock(return_value=cf({"domain_name": "a.com", "state": "in_progress"}, 202))
    st = respx.get(C + "registrations/a.com/registration-status").mock(side_effect=[
        cf({"state": "pending"}), cf({"state": "blocked"}), cf({"state": "succeeded", "completed": True})])
    assert (await new("cloudflare").check("a.com")).price == 8.57
    r = await new("cloudflare").register("a.com")
    assert r.status == "caught" and st.call_count == 3
    assert sent(buy) == {"domain_name": "a.com", "auto_renew": False, "years": 1}
    assert buy.calls[0].request.headers["authorization"] == "Bearer t"


@respx.mock
@pytest.mark.parametrize("look,expected", [
    ({"registrable": False, "reason": "domain_unavailable"}, "taken"),
    ({"registrable": False, "reason": "extension_not_supported_via_api"}, "error"), ({"tier": "premium"}, "error")])
async def test_cloudflare_never_orders_what_it_cannot_sell(look, expected):
    cf_check(**look)
    buy = respx.post(C + "registrations").mock(return_value=cf({}, 201))
    assert (await new("cloudflare").register("a.com")).status == expected and not buy.called


@respx.mock
async def test_cloudflare_failures():
    cf_check()
    buy = respx.post(C + "registrations").mock(return_value=cf(
        {"state": "failed", "error": {"code": "x", "message": "Domain is not available"}}, 201))
    assert (await new("cloudflare").register("a.com")).status == "taken"
    buy.mock(return_value=cf(None, 400, {"code": 10000, "message": "Domain limit reached: you cannot register more than 500 domains."}))
    assert (await new("cloudflare").register("a.com")).status == "error"
    respx.post(C + "domain-check").mock(return_value=cf(None, 401, {"code": 10000, "message": "Authentication error"}))
    assert (await new("cloudflare").register("a.com")).status == "error"
    respx.post(C + "domain-check").mock(return_value=cf(None, 429, {"code": 971, "message": "slow"}))
    assert (await new("cloudflare").register("a.com")).status == "rate_limited"


# Vercel
V = "https://api.vercel.com/v1/registrar/"


def ve_look(**kw):
    return respx.post(V + "domains/search").mock(return_value=J(200, json={"results": [
        {"domain": "a.com", "available": True, "years": 1, "price": 11.9, "premium": False, **kw}]}))


@respx.mock
async def test_vercel_orders_at_the_shown_price():
    look = ve_look()
    buy = respx.post(V + "domains/a.com/buy").mock(return_value=J(200, json={"orderId": "o1"}))
    respx.get(V + "orders/o1").mock(side_effect=[J(200, json={"status": "purchasing", "domains": []}),
                                                 J(200, json={"status": "completed", "domains": []})])
    assert (await new("vercel").register("a.com", 2)).status == "caught"
    b = sent(buy)
    assert (b["expectedPrice"], b["years"], b["autoRenew"]) == (23.8, 2, False)
    assert b["contactInformation"]["zip"] == "90000" and buy.calls[0].request.url.params["teamId"] == "team_1"
    assert "authorization" not in look.calls[0].request.headers  # the search is public


@respx.mock
async def test_vercel_refusals():
    buy = respx.post(V + "domains/a.com/buy").mock(return_value=J(400, json={"status": 400, "code": "domain_not_available",
                                                                            "message": "Domain is not available"}))
    ve_look(premium=True, price=5000)
    assert (await new("vercel").register("a.com")).status == "error" and not buy.called
    ve_look(available=False)
    assert (await new("vercel").register("a.com")).status == "taken" and not buy.called
    ve_look()
    assert (await new("vercel").register("a.com")).status == "taken" and buy.called
    buy.mock(return_value=J(200, json={"orderId": "o2"}))
    respx.get(V + "orders/o2").mock(return_value=J(200, json={"status": "failed", "error": {"code": "payment_failed"}, "domains": []}))
    assert (await new("vercel").register("a.com")).status == "error"


# NameBright
N = "https://api.namebright.com/"


@respx.mock
async def test_namebright_pays_once_and_waits_for_the_name():
    login = respx.post(N + "auth/token").mock(return_value=J(200, json={"access_token": "T", "expires_in": 1800}))
    buy = respx.post(N + "purchase/register").mock(return_value=J(202, json={"message": "", "customerOrderNumber": "9"}))
    respx.get(N + "domains/a.com").mock(side_effect=[J(404), J(404), J(200, json={"domainName": "a.com"})])
    reg = new("namebright")
    assert (await reg.register("a.com")).status == "caught"
    assert buy.call_count == login.call_count == 1 and sent(buy) == {"domainName": "a.com", "years": 1}
    buy.mock(return_value=J(400, json={"title": "Bad Request", "detail": "Domain not available for registration"}))
    assert (await reg.register("b.com")).status == "taken"
    buy.mock(return_value=J(409, json={"detail": "A previous request is still being processed"}))
    assert (await reg.register("b.com")).error_code == "PENDING"
    buy.mock(return_value=J(422, json={"detail": "Insufficient funds"}))
    assert (await reg.register("b.com")).status == "error"
    assert login.call_count == 1  # one token for all of them


@respx.mock
async def test_namebright_says_when_the_ip_is_not_allowed():
    respx.post(N + "auth/token").mock(return_value=J(403, json={}))
    notes = await new("namebright").ready()
    assert notes[0].level == "fail" and "allow list" in notes[0].text


# OpenSRS
O = "https://rr-n1-tor.opensrs.net:55443/"


def srs(code, text="", **attributes):
    xml = envelope("REPLY", attributes).replace('<item key="object">', f'<item key="response_code">{code}</item><item key="is_success">'
                                                f'{int(code < 300)}</item><item key="response_text">{text}</item><item key="object">')
    return J(200, text=xml)


def action(call):
    top = ElementTree.fromstring(call.request.content).find("./body/data_block/dt_assoc")
    return {i.get("key"): decode(i) for i in top}


@respx.mock
async def test_opensrs_signs_and_registers():
    r = respx.post(O).mock(side_effect=[srs(210, "Domain available", status="available"), srs(200, "Domain registration successfully completed.", id=1)])
    assert (await new("opensrs").register("a.com")).status == "caught"
    look, buy = map(action, r.calls)
    assert look["action"] == "LOOKUP" and look["attributes"]["no_cache"] == "1"
    a = buy["attributes"]
    assert buy["action"] == "SW_REGISTER" and a["handle"] == "process" and a["auto_renew"] == "0" and a["reg_type"] == "new"
    assert a["contact_set"]["owner"]["org_name"] == "Jane Doe" and a["contact_set"]["billing"]["country"] == "US"
    q = r.calls[1].request
    assert q.headers["x-username"] == "u" and q.headers["x-signature"] == signature(q.content.decode(), "k")


@respx.mock
async def test_opensrs_taken_pending_and_unfinished():
    r = respx.post(O).mock(side_effect=[srs(211, "Domain taken", status="taken")])
    assert (await new("opensrs").register("a.com")).status == "taken" and r.call_count == 1  # nothing left in its queue
    r.mock(side_effect=[srs(210), srs(485, "Domain taken")])
    assert (await new("opensrs").register("a.com")).status == "taken"
    r.mock(side_effect=[srs(210), srs(200, "ok", forced_pending=5, error="Insufficient funds")])
    res = await new("opensrs").register("a.com")
    assert res.status == "error" and "cancel it there" in res.message
    r.mock(side_effect=[srs(210), srs(250, "queued"), srs(200, belongs_to_rsp=0), srs(200, belongs_to_rsp=1)])
    assert (await new("opensrs").register("a.com")).status == "caught"


# CentralNic Reseller
R = "https://api.rrpproxy.net/api/call"


def rrp(code, text="", **props):
    return J(200, text=f"[RESPONSE]\ncode = {code}\ndescription = {text}\n" + "".join(
        f"property[{k.replace('_', ' ')}][0] = {v}\n" for k, v in props.items()) + "EOF\n")


@respx.mock
async def test_centralnic():
    r = respx.post(R).mock(side_effect=[rrp(200, "ok", status="ACTIVE")])
    reg = new("centralnic")
    assert (await reg.register("a.com")).status == "caught"
    q = {k: v[0] for k, v in parse_qs(r.calls[0].request.content.decode()).items()}
    assert q["command"] == "AddDomain" and q["ownercontact0"] == "P-A" and q["nameserver1"] == "ns2.x.net" and q["period"] == "1"
    r.mock(side_effect=[rrp(200, "ok", status="REQUESTED"), rrp(200, "ok", status="REQUESTED"), rrp(200, "ok", STATUS="ACTIVE")])
    assert (await reg.register("a.com")).status == "caught"
    for code, text, want in ((554, "Domain already registered", "taken"), (211, "Domain name not available", "taken"),
                             (422, "Abuse detected!", "rate_limited"), (546, "Credit limit exceeded", "error"),
                             (421, "Command failed due to server error", "timeout"), (530, "Authentication failed", "error")):
        r.mock(side_effect=[rrp(code, text)])
        assert (await reg.register("a.com")).status == want, code
    r.mock(side_effect=[rrp(210, "Domain name available")])
    assert (await reg.check("a.com")).available is True


# Realtime Register
T = "https://api.yoursrs.com/v2/"


@respx.mock
async def test_realtimeregister():
    buy = respx.post(T + "domains/a.com").mock(return_value=J(202, json={"domainName": "a.com"}, headers={"X-Process-Id": "5"}))
    p = respx.get(T + "processes/5").mock(side_effect=[J(200, json={"status": "RUNNING"}), J(200, json={"status": "COMPLETED"})])
    reg = new("realtimeregister")
    assert (await reg.register("a.com")).status == "caught" and p.call_count == 2
    b = sent(buy)
    assert b["period"] == 12 and b["autoRenew"] is False and "ns" not in b
    assert buy.calls[0].request.headers["authorization"] == "ApiKey k"
    p.mock(side_effect=[J(200, json={"status": "FAILED", "statusDetail": "Object exists"})])
    assert (await reg.register("a.com")).status == "taken"
    for http, kind, want in ((201, "", "caught"), (400, "ObjectExists", "taken"), (400, "InsufficientCreditException", "error"),
                             (429, "TooManyRequests", "rate_limited"), (503, "ProviderUnavailable", "timeout"),
                             (400, "BillableAcknowledgmentNeededException", "error"), (400, "ObjectDoesNotExist", "error")):
        buy.mock(return_value=J(http, json={"type": kind} if kind else {"domainName": "a.com"}))
        assert (await reg.register("a.com")).status == want, kind


# INWX
I = "https://api.domrobot.com/jsonrpc/"


def inwx(answers):
    seen = []

    def go(request):
        q = json.loads(request.content)
        seen.append((q["method"], q["params"]))
        a = answers[q["method"]]
        return J(200, json=a.pop(0) if len(a) > 1 else a[0])
    respx.post(I).mock(side_effect=go)
    return seen


OK, FREE = {"code": 1000, "msg": "ok"}, {"code": 1000, "resData": {"domain": [{"domain": "a.com", "avail": 1, "status": "free"}]}}


@respx.mock
async def test_inwx_with_two_factor_and_a_lost_session():
    seen = inwx({"account.login": [{"code": 1000, "resData": {"tfa": "GOOGLE-AUTH"}}], "account.unlock": [OK],
                 "domain.check": [{"code": 2002, "msg": "Command use error"}, FREE], "domain.create": [{"code": 1001}],
                 "domain.info": [{"code": 2303}, {"code": 1000, "resData": {"status": "OK"}}]})
    r = await new("inwx", tfa="GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ").register("a.com")
    names = [m for m, _ in seen]
    assert r.status == "caught" and names.count("account.login") == names.count("account.unlock") == 2
    p = dict(seen)["domain.create"]
    assert p["period"] == "1Y" and p["registrant"] == 7 and p["ns"] == ["ns.inwx.de", "ns2.inwx.de"]


@respx.mock
async def test_inwx_refusals():
    login = {"account.login": [{"code": 1000, "resData": {}}]}
    inwx({**login, "domain.check": [FREE], "domain.create": [{"code": 2302, "msg": "Object exists"}]})
    assert (await new("inwx").register("a.com")).status == "taken"
    inwx({**login, "domain.check": [FREE], "domain.create": [{"code": 2104, "msg": "Billing failure"}]})
    assert (await new("inwx").register("a.com")).status == "error"
    inwx({"account.login": [{"code": 2200, "msg": "Authentication error"}]})
    assert (await new("inwx").register("a.com")).status == "error"
    inwx({"account.login": [{"code": 1000, "resData": {"tfa": "GOOGLE-AUTH"}}]})
    assert "two-factor" in (await new("inwx").ready())[0].text


def test_totp_matches_the_rfc_example():
    assert totp("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 59) == "287082"


# Netim
M = "https://rest.netim.com/1.0/"


@respx.mock
async def test_netim():
    door = respx.post(M + "session/").mock(return_value=J(200, json={"access_token": "S"}))
    look = respx.get(M + "domain/a.com/check/").mock(return_value=J(200, json=[{"domain": "a.com", "result": "AVAILABLE", "reason": ""}]))
    buy = respx.post(M + "domain/a.com/").mock(return_value=J(200, json={"ID_OPE": 4, "STATUS": "Pending"}))
    ope = respx.get(M + "operation/4").mock(side_effect=[J(401), J(200, json={"STATUS": "Pending"}), J(200, json={"STATUS": "Done"})])
    reg = new("netim")
    assert (await reg.register("a.com")).status == "caught" and door.call_count == 2  # logged in again after the 401
    assert sent(buy)["idOwner"] == "O1" and sent(buy)["idTech"] == "C1" and sent(buy)["duration"] == 1
    ope.mock(return_value=J(200, json={"STATUS": "Failed", "MESSAGE": "Domain already registered"}))
    assert (await reg.register("a.com")).status == "taken"
    n = buy.call_count
    for result, reason, want in (("NOT AVAILABLE", "", "taken"), ("AVAILABLE", "PREMIUM", "error"),
                                 ("UNKNOWN", "TIMEOUT", "timeout"), ("CLOSED", "REGISTER", "error")):
        look.mock(return_value=J(200, json=[{"domain": "a.com", "result": result, "reason": reason}]))
        assert (await reg.register("a.com")).status == want, result
    assert buy.call_count == n


# Internet.bs: the answers are the ones its test server gave
B = "https://api.internet.bs/"


def ibs(status, **kw):
    return J(200, json={"transactid": "1", "status": status, **kw})


@respx.mock
async def test_internetbs():
    look = respx.post(B + "Domain/Check").mock(return_value=ibs("AVAILABLE", domain="a.com", price={"ispremium": "NO"}))
    done = {"currency": "USD", "price": 11.3, "product": [{"price": 11.3, "status": "SUCCESS", "domain": "a.com"}]}
    buy = respx.post(B + "Domain/Create").mock(return_value=J(200, json=done))
    r = await new("internetbs").register("a.com")
    q = {k: v[0] for k, v in parse_qs(buy.calls[0].request.content.decode()).items()}
    assert (r.status, r.price) == ("caught", 11.3)
    assert q["Billing_PhoneNumber"] == "+1.5555550100" and q["Period"] == "1Y" and q["AutoRenew"] == "NO" and "Ns_list" not in q
    buy.mock(side_effect=[ibs("FAILURE", message="Discount is not available!", code=108001), J(200, json=done)])
    r = await new("internetbs").register("a.com", coupon="NOPE")
    assert r.status == "caught" and "NOPE refused" in r.message
    buy.mock(side_effect=[J(200, json={"product": [{"status": "PENDING"}]})])
    info = respx.post(B + "Domain/Info").mock(side_effect=[
        ibs("FAILURE", code=100005, message="Permission denied!"), ibs("SUCCESS", domainstatus="PENDING"),
        ibs("SUCCESS", domainstatus="REGISTERED")])
    assert (await new("internetbs").register("a.com")).status == "caught" and info.call_count == 3
    n = buy.call_count
    look.mock(return_value=ibs("AVAILABLE", price={"ispremium": "YES", "currency": "USD", "registration": {"1": "3000.00"}}))
    assert (await new("internetbs").register("a.com")).status == "error"
    assert (await new("internetbs").check("a.com")).price == 3000
    look.mock(return_value=ibs("UNAVAILABLE"))
    assert (await new("internetbs").register("a.com")).status == "taken"
    look.mock(return_value=ibs("FAILURE", message="Invalid API key and/or Password", code=107002))
    assert (await new("internetbs").register("a.com")).status == "error" and buy.call_count == n


# All of them
@pytest.mark.parametrize("key", REGISTRARS)
def test_no_field_clashes_with_the_adapter_itself(key):
    assert not {f.name for f in REGISTRARS[key].fields} & {"contact", "client", "timeout"}


def test_each_has_a_limit_and_a_host_to_measure():
    for k in CFG:
        assert REGISTRARS[k].min_gap > 0 and k in HOSTS


@respx.mock
@pytest.mark.parametrize("key", CFG)
async def test_a_dead_connection_is_never_a_catch_or_a_free_name(key):
    respx.route().mock(side_effect=httpx.ConnectError("down"))
    reg = new(key)
    assert (await reg.register("a.com")).status == "timeout"
    assert (await reg.check("a.com")).available is None
    assert any(n.level == "fail" for n in await reg.ready())


@respx.mock
@pytest.mark.parametrize("key", CFG)
async def test_an_answer_that_makes_no_sense_is_never_a_catch(key):
    respx.route().mock(return_value=J(200, text="<html>maintenance</html>"))
    reg = new(key)
    assert (await reg.register("a.com")).status != "caught"
    assert (await reg.check("a.com")).available is None
