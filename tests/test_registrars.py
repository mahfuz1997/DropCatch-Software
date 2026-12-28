"""Adapters against simulated API answers (no live accounts are touched)."""

import httpx
import pytest
import respx

from dropcatch.registrars import REGISTRARS
from dropcatch.registrars.alibaba import sign_params
from dropcatch.registrars.base import classify_failure
from dropcatch.registrars.epp import frame, result_code
from dropcatch.registrars.joker import parse_dmapi
from dropcatch.registrars.route53 import sigv4_headers

CONTACT = {"first_name": "Jane", "last_name": "Doe", "email": "j@example.com", "phone": "+1.5555550100",
           "address1": "1 Main", "city": "Town", "state": "CA", "postal_code": "90000", "country": "US"}


def make(key, **cfg):
    return REGISTRARS[key](contact=CONTACT, **cfg)


def test_every_adapter_describes_itself():
    for key, cls in REGISTRARS.items():
        d = cls.describe()
        assert d["key"] == key and d["label"] and isinstance(d["fields"], list)


def test_missing_required_field_is_rejected():
    with pytest.raises(ValueError):
        REGISTRARS["dynadot"]()


@pytest.mark.parametrize("msg,code,http,expected", [
    ("Domain not available", "", 200, "taken"),
    ("too many requests", "", 200, "rate_limited"),
    ("", "", 429, "rate_limited"),
    ("insufficient funds", "", 400, "error"),
])
def test_classify_failure(msg, code, http, expected):
    assert classify_failure(msg, code, http) == expected


@respx.mock
@pytest.mark.asyncio
async def test_dynadot():
    route = respx.get("https://api.dynadot.com/api3.json")
    route.mock(return_value=httpx.Response(200, json={"RegisterResponse": {"ResponseCode": "0", "Status": "success"}}))
    assert (await make("dynadot", api_key="k").register("a.com")).status == "caught"
    route.mock(return_value=httpx.Response(200, json={"RegisterResponse": {"ResponseCode": "-1", "Error": "not_available"}}))
    assert (await make("dynadot", api_key="k").register("a.com")).status == "taken"


@respx.mock
@pytest.mark.asyncio
async def test_spaceship():
    route = respx.post("https://spaceship.dev/api/v1/domains/a.com")
    op = respx.get("https://spaceship.dev/api/v1/async-operations/op1").mock(side_effect=[
        httpx.Response(200, json={"status": "pending"}), httpx.Response(200, json={"status": "success"})])
    route.mock(return_value=httpx.Response(202, headers={"spaceship-async-operationid": "op1"}))
    r = await make("spaceship", api_key="k", api_secret="s", contact_id="c").register("a.com")
    assert r.status == "caught" and op.call_count == 2
    op.mock(side_effect=None, return_value=httpx.Response(200, json={"status": "failed", "details": {"error": "Domain is not available"}}))
    r = await make("spaceship", api_key="k", api_secret="s", contact_id="c").register("a.com")
    assert r.status == "taken"  # accepted, then lost: never reported as caught
    route.mock(return_value=httpx.Response(422, json={"detail": "Domain is not available"},
                                           headers={"spaceship-error-code": "domains.unavailable"}))
    r = await make("spaceship", api_key="k", api_secret="s", contact_id="c").register("a.com")
    assert r.status == "taken" and r.http_status == 422 and r.error_code == "domains.unavailable"


@respx.mock
@pytest.mark.asyncio
async def test_spaceship_check():
    respx.get("https://spaceship.dev/api/v1/domains/a.com/available").mock(
        return_value=httpx.Response(200, json={"domain": "a.com", "result": "available", "premiumPricing": []}))
    c = await make("spaceship", api_key="k", api_secret="s", contact_id="c").check("a.com")
    assert c.available is True


@respx.mock
@pytest.mark.asyncio
async def test_namesilo(monkeypatch):
    monkeypatch.setattr("dropcatch.registrars.namesilo.in_drop_window", lambda: False)
    route = respx.get("https://www.namesilo.com/apibatch/registerDomain")
    route.mock(return_value=httpx.Response(200, json={"reply": {"code": 300, "detail": "success"}}))
    assert (await make("namesilo", api_key="k").register("a.com")).status == "caught"
    route.mock(return_value=httpx.Response(200, json={"reply": {"code": 261, "detail": "Domain is not available"}}))
    assert (await make("namesilo", api_key="k").register("a.com")).status == "taken"


@respx.mock
@pytest.mark.asyncio
async def test_namecom():
    respx.post("https://api.name.com/core/v1/domains").mock(return_value=httpx.Response(200, json={"totalPaid": 12.99}))
    r = await make("namecom", username="u", api_token="t").register("a.com")
    assert r.status == "caught" and r.price == 12.99


@respx.mock
@pytest.mark.asyncio
async def test_gandi_taken():
    respx.post("https://api.gandi.net/v5/domain/domains").mock(return_value=httpx.Response(
        400, json={"cause": "CAUSE_EXIST", "message": "Domain already exists"}))
    r = await make("gandi", token="t").register("a.com")
    assert r.status == "taken" and r.error_code == "CAUSE_EXIST"


GD3 = "https://api.godaddy.com/v3/domains"


def test_godaddy_needs_a_token_or_a_key():
    with pytest.raises(ValueError, match="personal access token"):
        make("godaddy")
    with pytest.raises(ValueError, match="public IP"):
        make("godaddy", api_key="k", api_secret="s")
    assert make("godaddy", pat="t").v3 and not make("godaddy", api_key="k", api_secret="s", client_ip="1.2.3.4").v3


@respx.mock
@pytest.mark.asyncio
async def test_godaddy_v3_quote_register_poll():
    import json
    quote = respx.post(f"{GD3}/registration-quotes").mock(return_value=httpx.Response(200, json={
        "available": True, "domain": "a.com", "period": 1, "quoteToken": "qt-1", "fees": [],
        "price": {"currencyCode": "USD", "value": 1199},
        "requiredAgreements": [{"agreementType": "DNRA", "title": "Registration Agreement"}]}))
    reg = respx.post(f"{GD3}/registrations").mock(return_value=httpx.Response(202, json={
        "status": "CONFIRMED", "operationId": "op-1", "registrationId": "r-1", "domain": "a.com"}))
    op = respx.get(f"{GD3}/operations/op-1").mock(side_effect=[
        httpx.Response(200, json={"status": "EXECUTING"}), httpx.Response(200, json={"status": "COMPLETED"})])
    r = await make("godaddy", pat="tok").register("a.com")
    assert r.status == "caught" and op.call_count == 2, r
    assert reg.calls.last.request.headers["Authorization"] == "Bearer tok"
    assert reg.calls.last.request.headers["Idempotency-Key"]
    sent = json.loads(reg.calls.last.request.content)
    assert sent["quoteToken"] == "qt-1" and sent["consent"]["agreementTypes"] == ["DNRA"]
    assert sent["consent"]["agreedAt"].endswith("Z") and sent["domain"] == "a.com" and sent["period"] == 1
    person = json.loads(quote.calls.last.request.content)["profile"]["contacts"]["registrant"]
    assert person["phone"] == {"countryCode": "1", "nationalNumber": "5555550100"}
    assert person["address"] == {"line1": "1 Main", "city": "Town", "countryCode": "US", "postalCode": "90000",
                                 "state": "CA"} and person["firstName"] == "Jane"


@respx.mock
@pytest.mark.asyncio
async def test_godaddy_v3_taken_premium_and_failed():
    q = respx.post(f"{GD3}/registration-quotes")
    reg = respx.post(f"{GD3}/registrations")
    q.mock(return_value=httpx.Response(200, json={"available": False, "domain": "a.com"}))
    r = await make("godaddy", pat="t").register("a.com")
    assert r.status == "taken" and not reg.called
    q.mock(return_value=httpx.Response(200, json={"available": True, "quoteToken": "x",
                                                  "fees": [{"type": "PREMIUM", "fee": {"currencyCode": "USD", "value": 250000}}]}))
    r = await make("godaddy", pat="t").register("a.com")
    assert r.status == "error" and r.error_code == "PREMIUM" and not reg.called
    q.mock(return_value=httpx.Response(200, json={"available": True, "quoteToken": "x", "fees": [], "requiredAgreements": []}))
    reg.mock(return_value=httpx.Response(202, json={"status": "CONFIRMED", "operationId": "op-2"}))
    respx.get(f"{GD3}/operations/op-2").mock(return_value=httpx.Response(200, json={
        "status": "FAILED", "error": {"name": "DOMAIN_UNAVAILABLE", "message": "the domain is not available"}}))
    r = await make("godaddy", pat="t").register("a.com")
    assert r.status == "taken" and r.error_code == "DOMAIN_UNAVAILABLE"
    q.mock(return_value=httpx.Response(403, json={"name": "insufficient_scope", "message": "token lacks domains.domain:read"}))
    r = await make("godaddy", pat="t").register("a.com")
    assert r.status == "error" and "domains.domain:read" in r.message


@respx.mock
@pytest.mark.asyncio
async def test_godaddy_v3_check_and_bad_phone():
    respx.get(f"{GD3}/check-availability").mock(return_value=httpx.Response(200, json={
        "domain": "a.com", "available": True, "definitive": True, "inventory": "REGISTRY",
        "prices": [{"period": 1, "term": "YEAR", "price": {"currencyCode": "USD", "value": 1299},
                    "firstTermPrice": {"currencyCode": "USD", "value": 999}}]}))
    c = await make("godaddy", pat="t").check("a.com")
    assert c.available is True and c.price == 9.99 and not c.premium
    g = REGISTRARS["godaddy"](contact={**CONTACT, "phone": "5555550100"}, pat="t")
    r = await g.register("a.com")
    assert r.status == "error" and "+1.5555550100" in r.message


@respx.mock
@pytest.mark.asyncio
async def test_godaddy():
    respx.get("https://api.godaddy.com/v1/domains/agreements").mock(
        return_value=httpx.Response(200, json=[{"agreementKey": "DNRA", "title": "Registration Agreement"}]))
    buy = respx.post("https://api.godaddy.com/v1/domains/purchase")
    buy.mock(return_value=httpx.Response(422, json={"code": "UNAVAILABLE_DOMAIN", "message": "unavailable"}))
    r = await make("godaddy", api_key="k", api_secret="s", client_ip="1.2.3.4").register("a.com")
    assert r.status == "taken" and r.error_code == "UNAVAILABLE_DOMAIN"
    import json
    sent = json.loads(buy.calls.last.request.content)
    assert sent["consent"]["agreementKeys"] == ["DNRA"] and sent["contactRegistrant"]["nameFirst"] == "Jane"


@respx.mock
@pytest.mark.asyncio
async def test_namecheap_rate_limit_code():
    xml = ('<ApiResponse xmlns="http://api.namecheap.com/xml.response" Status="ERROR"><Errors>'
           '<Error Number="3050900">Unknown response from provider</Error></Errors></ApiResponse>')
    respx.get("https://api.namecheap.com/xml.response").mock(return_value=httpx.Response(200, text=xml))
    r = await make("namecheap", api_user="u", api_key="k", client_ip="1.2.3.4").register("a.com")
    assert r.status == "rate_limited" and r.error_code == "3050900"


@respx.mock
@pytest.mark.asyncio
async def test_porkbun_checks_then_creates_with_cost():
    respx.post("https://api.porkbun.com/api/json/v3/domain/checkDomain/a.com").mock(return_value=httpx.Response(
        200, json={"status": "SUCCESS", "response": {"avail": "yes", "price": "9.73"}}))
    create = respx.post("https://api.porkbun.com/api/json/v3/domain/create/a.com").mock(
        return_value=httpx.Response(200, json={"status": "SUCCESS"}))
    r = await make("porkbun", api_key="k", secret_key="s").register("a.com")
    assert r.status == "caught"
    import json
    assert json.loads(create.calls.last.request.content)["cost"] == 973


@respx.mock
@pytest.mark.asyncio
async def test_enom():
    respx.get("https://reseller.enom.com/interface.asp").mock(return_value=httpx.Response(
        200, text="<interface-response><RRPCode>200</RRPCode><RRPText>Command completed</RRPText></interface-response>"))
    assert (await make("enom", uid="u", api_token="t").register("a.com")).status == "caught"


@respx.mock
@pytest.mark.asyncio
async def test_openprovider_logs_in_once():
    login = respx.post("https://api.openprovider.eu/v1beta/auth/login").mock(
        return_value=httpx.Response(200, json={"code": 0, "data": {"token": "T"}}))
    respx.post("https://api.openprovider.eu/v1beta/domains").mock(
        return_value=httpx.Response(200, json={"code": 346, "desc": "Domain already exists"}))
    reg = make("openprovider", username="u", password="p", handle="H")
    assert (await reg.register("a.com")).status == "taken"
    await reg.register("a.com")
    assert login.call_count == 1


@respx.mock
@pytest.mark.asyncio
async def test_joker():
    respx.get("https://dmapi.joker.com/request/login").mock(
        return_value=httpx.Response(200, text="Status-Code: 0\nAuth-Sid: abc\n\n"))
    respx.get("https://dmapi.joker.com/request/domain-register").mock(
        return_value=httpx.Response(200, text="Status-Code: 0\nProc-ID: 42\n\n"))
    result = respx.get("https://dmapi.joker.com/request/result-list")
    result.mock(return_value=httpx.Response(200, text="Status-Code: 0\n\n20261222 X-1 42 domain-register a.com ack -"))
    r = await make("joker", api_key="k", contact_handle="C").register("a.com")
    assert r.status == "caught" and "42" in r.message
    result.mock(return_value=httpx.Response(200, text="Status-Code: 0\n\n20261222 X-1 42 domain-register a.com nack -"))
    respx.get("https://dmapi.joker.com/request/result-retrieve").mock(
        return_value=httpx.Response(200, text="Status-Code: 0\n\nObject exists"))
    assert (await make("joker", api_key="k", contact_handle="C").register("a.com")).status == "taken"


def test_parse_dmapi():
    h, body = parse_dmapi("Status-Code: 0\r\nAuth-Sid: x\r\n\r\ndomain-status: free")
    assert h == {"status-code": "0", "auth-sid": "x"} and body == "domain-status: free"


@respx.mock
@pytest.mark.asyncio
async def test_route53_signs_requests():
    route = respx.post("https://route53domains.us-east-1.amazonaws.com/").mock(side_effect=[
        httpx.Response(200, json={"OperationId": "op-1"}), httpx.Response(200, json={"Status": "IN_PROGRESS"}),
        httpx.Response(200, json={"Status": "SUCCESSFUL"})])
    r = await make("route53", access_key_id="AKID", secret_access_key="SECRET").register("a.com")
    assert r.status == "caught" and route.call_count == 3
    req = route.calls[0].request
    assert req.headers["x-amz-target"] == "Route53Domains_v20140515.RegisterDomain"
    assert req.headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKID/")


def test_sigv4_is_deterministic():
    from datetime import datetime, timezone
    t = datetime(2026, 1, 1, tzinfo=timezone.utc)
    a = sigv4_headers("AK", "SK", "X.Y", b"{}", t)["authorization"]
    assert a == sigv4_headers("AK", "SK", "X.Y", b"{}", t)["authorization"]
    assert a != sigv4_headers("AK", "SK2", "X.Y", b"{}", t)["authorization"]


def test_alibaba_signature_shape():
    p = sign_params({"Action": "CheckDomain", "B": "2", "A": "1"}, "secret")
    assert set(p) == {"Action", "B", "A", "Signature"} and p["Signature"].endswith("=")


def test_epp_framing_and_result_code():
    f = frame("<epp/>")
    assert int.from_bytes(f[:4], "big") == len(f)
    assert result_code('<result code="2302"><msg>Object exists</msg></result>') == ("2302", "Object exists")


@respx.mock
@pytest.mark.asyncio
async def test_timeout_becomes_timeout_status():
    respx.get("https://api.dynadot.com/api3.json").mock(side_effect=httpx.ReadTimeout("slow"))
    r = await make("dynadot", api_key="k").register("a.com")
    assert r.status == "timeout" and r.error_code == "ETIMEDOUT"


@respx.mock
@pytest.mark.asyncio
async def test_failed_check_is_never_available():
    respx.get("https://api.dynadot.com/api3.json").mock(side_effect=httpx.ConnectError("down"))
    c = await make("dynadot", api_key="k").check("a.com")
    assert c.available is None


@respx.mock
@pytest.mark.asyncio
async def test_dynadot_bad_key_message_surfaces():
    # Real answer captured from api.dynadot.com for an invalid key.
    respx.get("https://api.dynadot.com/api3.json").mock(return_value=httpx.Response(
        200, json={"Response": {"ResponseCode": "-1", "Error": "invalid key"}}))
    c = await make("dynadot", api_key="k").check("a.com")
    assert c.available is None and c.message == "invalid key"


@respx.mock
@pytest.mark.asyncio
async def test_joker_bad_key_message_surfaces():
    # Real answer captured from dmapi.ote.joker.com for an invalid key.
    respx.get("https://dmapi.joker.com/request/login").mock(return_value=httpx.Response(
        200, text="Status-Code: 2400\nStatus-Text: Command failed\nTiming: 0.0002\n\nAPI key is invalid"))
    c = await make("joker", api_key="k", contact_handle="C").check("a.com")
    assert c.available is None and "API key is invalid" in c.message


@respx.mock
@pytest.mark.asyncio
async def test_godaddy_auctions_bad_key_is_an_error_not_unlisted():
    from dropcatch.prices import PriceError, godaddy_auction_quote
    # Real answer captured from auctions.godaddy.com for an invalid key.
    respx.post("https://auctions.godaddy.com/gdAuctionsWSAPI/gdAuctionsBiddingWS_v2.asmx").mock(
        return_value=httpx.Response(200, text='<soap:Envelope><soap:Body><GetAuctionDetailsResult>'
                                    '&lt;AuctionDetails IsValid="False" Message="Invalid Key and/or Secret."/&gt;'
                                    '</GetAuctionDetailsResult></soap:Body></soap:Envelope>'))
    async with httpx.AsyncClient() as cl:
        with pytest.raises(PriceError, match="Invalid Key"):
            await godaddy_auction_quote(cl, {"api_key": "k"}, "a.com")


# ---- Above.com, ConnectReseller, GNAME (answers shaped as in their official docs / live probes)

@respx.mock
@pytest.mark.asyncio
async def test_above_codes():
    route = respx.get("https://www.above.com/registrar/api/query.html")
    route.mock(return_value=httpx.Response(200, text='<results code="100"><domains total="1"/></results>'))
    reg = make("above", api_key="k")
    assert (await reg.register("a.com")).status == "caught"
    assert route.calls.last.request.headers["authorization"] == "Bearer k"
    route.mock(return_value=httpx.Response(200, text='<results code="601"><msg>Registration failed - domain already registered</msg></results>'))
    assert (await reg.register("a.com")).status == "taken"
    route.mock(return_value=httpx.Response(200, text='<results code="532"><msg>Multiple connections to API not allowed</msg></results>'))
    assert (await reg.register("a.com")).status == "rate_limited"
    route.mock(return_value=httpx.Response(200, text='<results code="508"><msg>Insufficient balance</msg></results>'))
    r = await reg.register("a.com")
    assert r.status == "error" and r.message == "Insufficient balance"


@respx.mock
@pytest.mark.asyncio
async def test_above_check_gives_price_but_never_availability():
    respx.get("https://www.above.com/registrar/api/query.html").mock(return_value=httpx.Response(
        200, text='<results code="100"><r tld="com"><register> 9.95 </register></r></results>'))
    c = await make("above", api_key="k").check("a.com")
    assert c.available is None and c.price == 9.95


def test_above_and_route53_race_one_at_a_time():
    assert REGISTRARS["above"].max_in_flight == 1 and REGISTRARS["route53"].max_in_flight == 1


@respx.mock
@pytest.mark.asyncio
async def test_connectreseller():
    chk = respx.get("https://api.connectreseller.com/ConnectReseller/ESHOP/checkdomainavailable")
    chk.mock(return_value=httpx.Response(200, json={"responseMsg": {"statusCode": 200, "message": "Available"},
                                                    "responseData": {"available": True, "registrationFee": 8.99}}))
    reg = make("connectreseller", api_key="k", customer_id=7, ns1="a.ns", ns2="b.ns")
    c = await reg.check("a.com")
    assert c.available is True and c.price == 8.99
    chk.mock(return_value=httpx.Response(200, json={"statusCode": 402, "statusText": "InvalidUser",
                                                    "responseText": "Unauthenticated user"}))
    assert (await reg.check("a.com")).available is None
    order = respx.get("https://api.connectreseller.com/ConnectReseller/ESHOP/domainorder").mock(
        return_value=httpx.Response(200, json={"responseMsg": {"statusCode": 200, "message": "Domain registered"}}))
    assert (await reg.register("a.com")).status == "caught"
    q = order.calls.last.request.url.params
    assert q["Websitename"] == "a.com" and q["Id"] == "7" and q["ns1"] == "a.ns" and q["isEnablePremium"] == "0"


@respx.mock
@pytest.mark.asyncio
async def test_gname_signs_and_parses():
    from urllib.parse import parse_qs

    from dropcatch.registrars.gname import sign
    route = respx.post("https://api.gname.com/api/domain/reg")
    route.mock(return_value=httpx.Response(200, json={"code": 1, "msg": "submit domain registration successfully", "data": 9.52}))
    reg = make("gname", app_id="ID", app_key="KEY")
    info = respx.post("https://api.gname.com/api/domain/info").mock(side_effect=[
        httpx.Response(200, json={"code": 1, "data": {"zt": 8}}), httpx.Response(200, json={"code": 1, "data": {"zt": 0}})])
    r = await reg.register("a.com")
    assert r.status == "caught" and r.price == 9.52 and info.call_count == 2
    sent = {k: v[0] for k, v in parse_qs(route.calls.last.request.content.decode()).items()}
    token = sent.pop("gntoken")
    assert sent["ym"] == "a.com" and token == sign(sent, "KEY")
    route.mock(return_value=httpx.Response(200, json={"code": -3, "msg": "premium", "data": {"price": "110.00"}}))
    r = await reg.register("a.com")
    assert r.status == "error" and "not bought" in r.message


@respx.mock
@pytest.mark.asyncio
async def test_gname_check_unavailable_vs_bad_key():
    route = respx.post("https://api.gname.com/api/domain/check")
    route.mock(return_value=httpx.Response(200, json={"code": -1, "msg": "Domain name has been registered or reservede."}))
    assert (await make("gname", app_id="x", app_key="y").check("a.com")).available is False
    route.mock(return_value=httpx.Response(200, json={"code": -1, "msg": "Sorry,APPID  is invalid"}))
    assert (await make("gname", app_id="x", app_key="y").check("a.com")).available is None


# ---------------------------------------------------------------- coupons
def test_coupon_support_is_declared_only_where_the_api_takes_one():
    assert sorted(k for k, c in REGISTRARS.items() if c.supports_coupon) == [
        "alibaba", "dynadot", "internetbs", "namecheap", "namecom", "namesilo", "openprovider"]
    for k, c in REGISTRARS.items():
        assert c.supports_coupon == any(f.name == "coupon" for f in c.fields), k


@respx.mock
@pytest.mark.asyncio
async def test_coupon_is_sent_in_each_registrars_own_field():
    ok_dd = httpx.Response(200, json={"RegisterResponse": {"ResponseCode": "0", "Status": "success"}})
    dd = respx.get("https://api.dynadot.com/api3.json").mock(return_value=ok_dd)
    await make("dynadot", api_key="k", coupon="SAVE5").register("a.com")
    assert dd.calls.last.request.url.params["coupon"] == "SAVE5"

    ns = respx.get("https://www.namesilo.com/apibatch/registerDomain").mock(
        return_value=httpx.Response(200, json={"reply": {"code": 300, "detail": "success"}}))
    await make("namesilo", api_key="k").register("a.com", coupon="NS1")
    assert ns.calls.last.request.url.params["coupon"] == "NS1"

    nc = respx.get("https://api.namecheap.com/xml.response").mock(return_value=httpx.Response(200, text=(
        '<ApiResponse Status="OK" xmlns="http://api.namecheap.com/xml.response"><CommandResponse>'
        '<DomainCreateResult Domain="a.com" Registered="true" ChargedAmount="5.00"/></CommandResponse></ApiResponse>')))
    await make("namecheap", api_user="u", api_key="k", client_ip="1.2.3.4", coupon="NCPROMO").register("a.com")
    assert nc.calls.last.request.url.params["PromotionCode"] == "NCPROMO"

    ali = respx.get(url__startswith="https://domain-intl.aliyuncs.com/").mock(side_effect=[
        httpx.Response(200, json={"TaskNo": "T1"}),
        httpx.Response(200, json={"Data": {"TaskDetail": [{"DomainName": "a.com", "TaskStatusCode": 2}]}})])
    res = await make("alibaba", access_key_id="a", access_key_secret="s", registrant_profile_id="1").register(
        "a.com", coupon="ALI9")
    assert res.status == "caught"
    p = ali.calls[0].request.url.params
    assert p["UseCoupon"] == "true" and p["CouponNo"] == "ALI9"


@respx.mock
@pytest.mark.asyncio
async def test_no_coupon_means_no_coupon_field():
    dd = respx.get("https://api.dynadot.com/api3.json").mock(return_value=httpx.Response(
        200, json={"RegisterResponse": {"ResponseCode": "0", "Status": "success"}}))
    res = await make("dynadot", api_key="k").register("a.com")
    assert "coupon" not in dd.calls.last.request.url.params and res.message == "registered"


@respx.mock
@pytest.mark.asyncio
async def test_refused_coupon_retries_at_normal_price_then_stops_sending_it():
    def reply(request):
        if "coupon" in request.url.params:
            return httpx.Response(200, json={"RegisterResponse": {"ResponseCode": "-1", "Error": "invalid coupon"}})
        return httpx.Response(200, json={"RegisterResponse": {"ResponseCode": "0", "Status": "success"}})
    route = respx.get("https://api.dynadot.com/api3.json").mock(side_effect=reply)
    reg = make("dynadot", api_key="k", coupon="OLD")
    res = await reg.register("a.com")
    assert res.status == "caught" and "coupon OLD refused" in res.message
    assert route.call_count == 2
    await reg.register("b.com")
    assert route.call_count == 3 and "coupon" not in route.calls.last.request.url.params


@respx.mock
@pytest.mark.asyncio
async def test_a_code_refused_for_one_extension_still_goes_with_the_others():
    def reply(request):
        p = request.url.params
        if "coupon" in p and p["domain"].endswith(".xyz"):
            return httpx.Response(200, json={"RegisterResponse": {"ResponseCode": "-1", "Error": "coupon not valid for this TLD"}})
        return httpx.Response(200, json={"RegisterResponse": {"ResponseCode": "0", "Status": "success"}})
    route = respx.get("https://api.dynadot.com/api3.json").mock(side_effect=reply)
    reg = make("dynadot", api_key="k", coupon="COM899")
    res = await reg.register("a.xyz")
    assert res.status == "caught" and "Dynadot refused coupon COM899" in res.no_coupon and "not valid for this TLD" in res.no_coupon
    res = await reg.register("b.xyz")  # left out this time, and you are still told
    assert route.call_count == 3 and "refused earlier" in res.message and "not valid for this TLD" in res.no_coupon
    res = await reg.register("a.com")
    assert route.calls.last.request.url.params["coupon"] == "COM899" and res.message == "with coupon COM899: registered" and not res.no_coupon
    reg.retry_coupons("c.xyz")  # you pressed Register
    await reg.register("c.xyz")
    assert route.call_count == 6 and route.calls[4].request.url.params["coupon"] == "COM899"


@respx.mock
@pytest.mark.asyncio
async def test_a_refused_code_is_tried_again_after_a_while(monkeypatch):
    route = respx.get("https://api.dynadot.com/api3.json").mock(return_value=httpx.Response(
        200, json={"RegisterResponse": {"ResponseCode": "-1", "Error": "coupon refused"}}))
    reg = make("dynadot", api_key="k", coupon="OLD", coupon_fallback=False)
    await reg.register("a.com")
    await reg.register("a.com")
    assert route.call_count == 1
    monkeypatch.setattr("dropcatch.registrars.base.COUPON_MEMORY", 0.0)
    await reg.register("a.com")
    assert route.call_count == 2


@respx.mock
@pytest.mark.asyncio
async def test_refused_coupon_without_fallback_buys_nothing():
    route = respx.get("https://api.dynadot.com/api3.json").mock(return_value=httpx.Response(
        200, json={"RegisterResponse": {"ResponseCode": "-1", "Error": "coupon expired"}}))
    reg = make("dynadot", api_key="k", coupon="OLD", coupon_fallback=False)
    res = await reg.register("a.com")
    assert res.status == "error" and res.error_code == "COUPON_REFUSED" and route.call_count == 1
    res = await reg.register("a.com")
    assert res.error_code == "COUPON_REFUSED" and route.call_count == 1  # not even sent again


@respx.mock
@pytest.mark.asyncio
async def test_run_coupon_overrides_account_default_and_unsupported_registrars_ignore_it():
    dd = respx.get("https://api.dynadot.com/api3.json").mock(return_value=httpx.Response(
        200, json={"RegisterResponse": {"ResponseCode": "0", "Status": "success"}}))
    await make("dynadot", api_key="k", coupon="DEFAULT").register("a.com", coupon="RUN")
    assert dd.calls.last.request.url.params["coupon"] == "RUN"
    assert REGISTRARS["porkbun"](contact=CONTACT, api_key="k", secret_key="s").coupon_for("X") == ""


@pytest.mark.asyncio
async def test_dryrun_registers_a_name_only_once():
    import asyncio
    from dropcatch.registrars.dryrun import DryRunRegistrar
    reg = DryRunRegistrar(win_rate=1.0, price=9.99)
    res = await asyncio.gather(*(reg.register("once-only-test.com") for _ in range(6)))
    assert sum(r.status == "caught" for r in res) == 1
    DryRunRegistrar.registered.pop("once-only-test.com", None)
