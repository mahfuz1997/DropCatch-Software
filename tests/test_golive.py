"""What has to be right before real money is spent: orders are confirmed, never doubled, never overpaid."""

import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx
from conftest import FakeReg

from dropcatch.engine import Racer
from dropcatch.registrars import REGISTRARS
from dropcatch.registrars.base import CAUGHT, ERROR, RATE_LIMITED, TAKEN, TIMEOUT, RegisterResult, classify_failure, \
    contact_problems

CONTACT = {"first_name": "Jane", "last_name": "Doe", "email": "j@example.com", "phone": "+1.5555550100",
           "address1": "1 Main", "city": "Town", "state": "CA", "postal_code": "90000", "country": "US"}
ok = lambda **j: httpx.Response(200, json=j)  # noqa: E731


def make(key, **cfg):
    return REGISTRARS[key](contact=CONTACT, **cfg)


@pytest.mark.parametrize("msg,code,http,expected", [
    ("Monthly spend limit exceeded", "MONTHLY_SPEND_LIMIT_EXCEEDED", 400, ERROR),
    ("Your IP is not registered", "", 200, ERROR),
    ("Insufficient account funds", "119", 200, ERROR),
    ("Unauthorized", "", 401, ERROR),
    ("Service unavailable", "", 503, TIMEOUT),
    ("Bad gateway", "", 502, TIMEOUT),
    ("system_busy", "-1", 200, RATE_LIMITED),
    ("Domain already registered", "", 400, TAKEN),
    ("Purchase price does not match", "", 400, ERROR),
])
def test_only_real_answers_count_as_taken_or_rate_limited(msg, code, http, expected):
    assert classify_failure(msg, code, http) == expected


def test_contact_problems_are_named():
    assert contact_problems(CONTACT) == []
    bad = contact_problems({**CONTACT, "phone": "555-0100", "country": "USA", "city": ""})
    assert len(bad) == 3 and any("+1.5555550100" in b for b in bad)
    assert contact_problems({**CONTACT, "state": ""}) == ["state is empty (needed for US)"]
    assert contact_problems({**CONTACT, "country": "GB", "state": ""}) == []


# ------------------------------------------------------------------ orders that finish later

class SlowReg(FakeReg):
    """Accepts an order, then finishes it only after `looks` looks."""

    def __init__(self, looks, end=CAUGHT, **kw):
        super().__init__("slow", **kw)
        self.looks, self.end, self.orders = looks, end, 0

    async def _register(self, domain, years, coupon=""):
        self.orders += 1

        async def poll():
            self.looks -= 1
            return RegisterResult(self.end, "done") if self.looks < 0 else None
        return await self.follow(domain, poll)


@pytest.mark.asyncio
async def test_an_accepted_order_is_resumed_not_repeated(monkeypatch):
    monkeypatch.setattr("dropcatch.registrars.base.FOLLOW_FOR", 0)
    reg = SlowReg(2)
    assert [(await reg.register("a.com")).status for _ in range(3)] == [TIMEOUT, TIMEOUT, CAUGHT]
    assert reg.orders == 1


@pytest.mark.asyncio
async def test_a_failed_look_keeps_waiting():
    reg, n = FakeReg(), []

    async def poll():
        n.append(1)
        if len(n) == 1:
            raise httpx.ConnectError("blip")
        return RegisterResult(CAUGHT, "done")
    assert (await reg.follow("a.com", poll)).status == CAUGHT


@pytest.mark.asyncio
async def test_race_orders_once_and_an_open_order_does_not_block_other_names(db, monkeypatch):
    monkeypatch.setattr("dropcatch.registrars.base.SPEED", 0.05)
    reg = SlowReg(4)
    reg.max_in_flight = 1
    racer = Racer(db, "race", 1, ["a.com", "b.com"], [reg], 20, datetime.now(timezone.utc) + timedelta(seconds=3))
    assert set(await racer.run()) == {"a.com", "b.com"} and reg.orders == 2


def test_only_failed_attempts_skip_the_wait_for_the_disk(db):
    """On a slow disk that wait cost a race most of its requests. Money must still be on disk before going on."""
    seen = []
    db.conn.set_trace_callback(lambda q: seen.append(q.split("(")[0].strip()))
    level = lambda: db.conn.execute("PRAGMA synchronous").fetchone()[0]  # noqa: E731
    quick, full = "PRAGMA synchronous=NORMAL", "PRAGMA synchronous=FULL"
    db.log_attempt("race", 1, "a.com", "x", TAKEN)
    assert seen == [quick, "INSERT INTO attempts", full] and level() == 2
    seen.clear()
    db.log_attempt("race", 1, "a.com", "x", "caught")
    assert quick not in seen
    with pytest.raises(ZeroDivisionError), db.quick():
        1 / 0
    assert level() == 2


@pytest.mark.asyncio
async def test_every_name_gets_its_turn_with_one_request_at_a_time(db):
    seen = []

    class One(FakeReg):
        max_in_flight = 1

        async def _register(self, domain, years, coupon=""):
            seen.append(domain)
            await asyncio.sleep(0.03)
            return RegisterResult(TAKEN, "")
    names = ["a.com", "b.com", "c.com"]
    await Racer(db, "race", 1, names, [One()], 20, datetime.now(timezone.utc) + timedelta(seconds=1.2)).run()
    assert len(seen) >= 6 and max(seen.count(n) for n in names) - min(seen.count(n) for n in names) <= 1


@pytest.mark.asyncio
async def test_race_stays_inside_a_published_limit(db):
    at = []

    class Timed(FakeReg):
        min_gap = 0.2

        async def _register(self, domain, years, coupon=""):
            at.append(asyncio.get_running_loop().time())
            return RegisterResult(TAKEN, "")
    await Racer(db, "race", 1, ["a.com"], [Timed()], 20, datetime.now(timezone.utc) + timedelta(seconds=0.9)).run()
    # A busy machine may fit in fewer; going faster than the limit is what must never happen.
    assert 2 <= len(at) <= 5 and all(b - a > 0.15 for a, b in zip(at, at[1:])), at


@respx.mock
@pytest.mark.asyncio
async def test_a_lost_answer_that_did_buy_is_found():
    api = respx.get("https://api.dynadot.com/api3.json")
    reg = make("dynadot", api_key="k")
    api.mock(side_effect=httpx.ReadTimeout("slow"))
    assert (await reg.register("a.com")).status == TIMEOUT
    api.mock(side_effect=lambda q: ok(DomainInfoResponse={"ResponseCode": 0, "Status": "success"})
             if q.url.params["command"] == "domain_info"
             else ok(RegisterResponse={"ResponseCode": -1, "Status": "not_available"}))
    assert (await reg.register("a.com")).status == CAUGHT
    assert (await reg.register("other.com")).status == TAKEN


# ------------------------------------------------------------------ GoDaddy agreements

GD3 = "https://api.godaddy.com/v3/domains"
QUOTE = {"available": True, "quoteToken": "q", "price": {"value": 1199, "currencyCode": "USD"}, "requiredAgreements": [
    {"agreementType": "DNRA", "title": "Registration Agreement", "url": "https://x/dnra"},
    {"agreementType": "TLD", "title": "TLD Terms", "url": "https://x/tld"}]}


@respx.mock
@pytest.mark.asyncio
async def test_godaddy_accepts_exactly_the_agreements_it_was_given_and_says_so():
    respx.post(f"{GD3}/registration-quotes").mock(return_value=ok(**QUOTE))
    buy = respx.post(f"{GD3}/registrations").mock(return_value=httpx.Response(202, json={
        "status": "CONFIRMED", "registrationId": "r1"}))  # no operationId: the registration itself is polled
    respx.get(f"{GD3}/registrations/r1").mock(return_value=ok(status="COMPLETED"))
    r = await make("godaddy", pat="t").register("a.com")
    assert r.status == CAUGHT and r.price == 11.99 and "Registration Agreement, TLD Terms" in r.message
    assert json.loads(buy.calls.last.request.content)["consent"]["agreementTypes"] == ["DNRA", "TLD"]


@respx.mock
@pytest.mark.asyncio
async def test_godaddy_buys_nothing_when_auto_accept_is_off():
    respx.post(f"{GD3}/registration-quotes").mock(return_value=ok(**QUOTE))
    buy = respx.post(f"{GD3}/registrations")
    reg = make("godaddy", pat="t", accept_agreements=False)
    r = await reg.register("a.com")
    assert r.status == ERROR and r.error_code == "AGREEMENTS" and "https://x/dnra" in r.message and not buy.called
    assert "fail" in [n.level for n in await reg.ready()]


@respx.mock
@pytest.mark.asyncio
async def test_godaddy_v1_never_orders_without_the_agreements():
    respx.get("https://api.godaddy.com/v1/domains/agreements").mock(return_value=httpx.Response(500, json={}))
    buy = respx.post("https://api.godaddy.com/v1/domains/purchase")
    cfg = dict(api_key="k", api_secret="s", client_ip="1.2.3.4")
    assert (await make("godaddy", **cfg).register("a.com")).status == TIMEOUT
    respx.get("https://api.godaddy.com/v1/domains/agreements").mock(
        return_value=httpx.Response(200, json=[{"agreementKey": "DNRA", "title": "T"}]))
    assert (await make("godaddy", **cfg, accept_agreements=False).register("a.com")).error_code == "AGREEMENTS"
    assert not buy.called


@respx.mock
@pytest.mark.asyncio
async def test_godaddy_v1_asks_for_the_agreements_before_the_race_and_again_when_they_changed():
    ask = respx.get("https://api.godaddy.com/v1/domains/agreements").mock(
        return_value=httpx.Response(200, json=[{"agreementKey": "DNRA", "title": "T"}]))
    buy = respx.post("https://api.godaddy.com/v1/domains/purchase").mock(
        return_value=httpx.Response(422, json={"code": "UNAVAILABLE_DOMAIN", "message": "domain not available"}))
    reg = make("godaddy", api_key="k", api_secret="s", client_ip="1.2.3.4")
    await reg.prepare("a.com")
    assert ask.call_count == 1 and not buy.called  # asking is free, and nothing is ordered by it
    for _ in range(3):
        assert (await reg.register("a.com")).status == TAKEN
    assert ask.call_count == 1 and buy.call_count == 3
    assert json.loads(buy.calls.last.request.content)["consent"]["agreementKeys"] == ["DNRA"]
    await reg.prepare("b.net")
    assert ask.call_count == 2  # another extension has its own
    buy.mock(return_value=httpx.Response(422, json={"code": "INVALID_BODY", "message": "consent.agreementKeys: missing HNDS"}))
    await reg.register("a.com")
    ask.mock(return_value=httpx.Response(200, json=[{"agreementKey": "DNRA", "title": "T"}, {"agreementKey": "HNDS", "title": "H"}]))
    await reg.register("a.com")
    assert ask.call_count == 3
    assert json.loads(buy.calls.last.request.content)["consent"]["agreementKeys"] == ["DNRA", "HNDS"]


@respx.mock
@pytest.mark.asyncio
async def test_porkbuns_price_is_asked_before_the_race_and_not_in_it():
    base = "https://api.porkbun.com/api/json/v3/domain"
    ask = respx.post(url__startswith=f"{base}/checkDomain/").mock(return_value=httpx.Response(200, json={
        "status": "SUCCESS", "response": {"avail": "no", "price": "11.08", "minDuration": 1}}))
    buy = respx.post(f"{base}/create/a.com").mock(return_value=httpx.Response(400, json={"status": "ERROR", "message": "domain not available"}))
    reg = make("porkbun", api_key="k", secret_key="s")
    await reg.prepare("a.com")
    await reg.prepare("other.com")  # the same extension: the same price
    assert ask.call_count == 1 and not buy.called
    await reg.register("a.com")
    assert ask.call_count == 1 and json.loads(buy.calls.last.request.content)["cost"] == 1108


@respx.mock
@pytest.mark.asyncio
async def test_a_registrar_that_does_not_answer_beforehand_is_no_problem():
    respx.post(url__startswith="https://api.porkbun.com/").mock(side_effect=httpx.ConnectTimeout("slow"))
    await make("porkbun", api_key="k", secret_key="s").prepare("a.com")
    await make("dynadot", api_key="k").prepare("a.com")  # most have nothing to ask


# ------------------------------------------------------------------ one check per registrar fix

@respx.mock
@pytest.mark.asyncio
async def test_porkbun_asks_the_price_once_and_quotes_the_minimum_term():
    P = "https://api.porkbun.com/api/json/v3/domain"
    chk = respx.post(url__startswith=f"{P}/checkDomain/").mock(return_value=ok(
        status="SUCCESS", response={"avail": "yes", "price": "70.00", "minDuration": 2, "premium": "no"}))
    buy = respx.post(url__startswith=f"{P}/create/").mock(return_value=ok(status="ERROR", message="not available"))
    reg = make("porkbun", api_key="k", secret_key="s")
    for _ in range(3):
        assert (await reg.register("a.ai")).status == TAKEN
    assert chk.call_count == 1 and json.loads(buy.calls.last.request.content)["cost"] == 14000
    assert buy.calls[0].request.headers["Idempotency-Key"] != buy.calls[1].request.headers["Idempotency-Key"]
    buy.mock(return_value=httpx.Response(400, json={"status": "ERROR", "message": "cost does not match the price"}))
    assert (await reg.register("a.ai")).status == ERROR
    await reg.register("a.ai")
    assert chk.call_count == 2  # the price is asked again after a mismatch


@respx.mock
@pytest.mark.asyncio
async def test_porkbun_rehearsal_never_orders_for_real():
    buy = respx.post(url__startswith="https://api.porkbun.com/api/json/v3/domain/create/").mock(return_value=ok(
        status="SUCCESS", dryRun=True, wouldSucceed=False, balance=300, cost=1108, sufficientFunds=False))
    notes = await make("porkbun", api_key="k", secret_key="s").ready()
    sent = json.loads(buy.calls.last.request.content)
    assert sent["dryRun"] is True and sent["cost"] == 0
    assert any(n.level == "fail" and "prepaid credit" in n.text for n in notes)


@respx.mock
@pytest.mark.asyncio
async def test_enom_order_asks_for_nameservers():
    X = "<interface-response><RRPCode>{}</RRPCode><IsRealTimeTLD>True</IsRealTimeTLD></interface-response>"
    api = respx.get("https://reseller.enom.com/interface.asp").mock(return_value=httpx.Response(200, text=X.format(200)))
    reg = make("enom", uid="u", api_token="t")
    assert (await reg.register("a.com")).status == CAUGHT
    assert api.calls.last.request.url.params["UseDNS"] == "default"
    api.mock(return_value=httpx.Response(200, text=X.format(521)))
    assert (await reg.register("a.com")).status == RATE_LIMITED


@respx.mock
@pytest.mark.asyncio
async def test_gandi_waits_for_the_name_and_rehearses_without_buying():
    G = "https://api.gandi.net/v5/domain/domains"
    buy = respx.post(G).mock(return_value=httpx.Response(202, json={"message": "accepted"}))
    mine = respx.get(f"{G}/a.com").mock(side_effect=[httpx.Response(404), httpx.Response(200, json={"fqdn": "a.com"})])
    reg = make("gandi", token="t")
    assert (await reg.register("a.com")).status == CAUGHT and mine.call_count == 2
    assert json.loads(buy.calls.last.request.content)["owner"]["state"] == "US-CA"
    buy.mock(return_value=ok(status="success"))
    assert "fail" not in [n.level for n in await reg.ready()]
    assert buy.calls.last.request.headers["Dry-Run"] == "1"


@respx.mock
@pytest.mark.asyncio
async def test_openprovider_logs_in_again_and_waits_for_active():
    O = "https://api.openprovider.eu/v1beta"
    login = respx.post(f"{O}/auth/login").mock(return_value=ok(code=0, data={"token": "T"}))
    buy = respx.post(f"{O}/domains").mock(side_effect=[
        httpx.Response(401, json={"code": 196, "desc": "Authentication failed"}), ok(code=0, data={"id": 7, "status": "REQ"})])
    respx.get(f"{O}/domains/7").mock(return_value=ok(code=0, data={"status": "ACT"}))
    r = await make("openprovider", username="u", password="p", handle="H").register("a.com")
    assert r.status == CAUGHT and login.call_count == 2
    assert json.loads(buy.calls.last.request.content)["ns_group"] == "dns-openprovider"


@respx.mock
@pytest.mark.asyncio
async def test_alibaba_premium_is_text():
    respx.get(url__startswith="https://domain-intl.aliyuncs.com/").mock(return_value=ok(Avail="1", Premium="false"))
    c = await make("alibaba", access_key_id="a", access_key_secret="s", registrant_profile_id="1").check("a.com")
    assert c.available is True and c.premium is False


@respx.mock
@pytest.mark.asyncio
async def test_namecheap_405_is_its_rate_limit():
    respx.get("https://api.namecheap.com/xml.response").mock(return_value=httpx.Response(405, text="<html>nope"))
    assert (await make("namecheap", api_user="u", api_key="k", client_ip="1.2.3.4").register("a.com")).status == RATE_LIMITED


@respx.mock
@pytest.mark.asyncio
async def test_namecom_survives_null_details_and_uses_an_idempotency_key():
    buy = respx.post("https://api.name.com/core/v1/domains").mock(
        return_value=httpx.Response(402, json={"message": "Payment Required", "details": None}))
    reg = make("namecom", username="u", api_token="t")
    r = await reg.register("a.com")
    assert r.status == ERROR and r.message == "Payment Required" and buy.calls.last.request.headers["X-Idempotency-Key"]


@respx.mock
@pytest.mark.asyncio
async def test_namesilo_drop_command_and_its_fallback(monkeypatch):
    N = "https://www.namesilo.com/apibatch"
    monkeypatch.setattr("dropcatch.registrars.namesilo.in_drop_window", lambda: True)
    drop = respx.get(f"{N}/registerDomainDrop").mock(return_value=ok(reply={"code": 300, "detail": "success", "order_amount": 7.77}))
    plain = respx.get(f"{N}/registerDomain").mock(return_value=ok(reply={"code": 300, "detail": "success"}))
    reg = make("namesilo", api_key="k")
    r = await reg.register("a.com")
    assert r.status == CAUGHT and r.price == 7.77 and not plain.called
    await reg.register("a.org")  # the drop command only knows .com and .net
    assert drop.call_count == 1 and plain.call_count == 1
    drop.mock(return_value=ok(reply={"code": 210, "detail": "The registerDomainDrop API operation can only be used between 11:45am UTC and 13:15pm UTC."}))
    assert (await reg.register("b.com")).status == CAUGHT and plain.call_count == 2


@respx.mock
@pytest.mark.asyncio
async def test_namesilo_reads_a_list_of_available_names():
    respx.get("https://www.namesilo.com/apibatch/checkRegisterAvailability").mock(return_value=ok(reply={
        "code": 300, "available": [{"domain": "a.com", "price": 9.99, "premium": 0, "duration": 1}]}))
    c = await make("namesilo", api_key="k").check("a.com")
    assert c.available is True and c.price == 9.99 and not c.premium


@respx.mock
@pytest.mark.asyncio
async def test_dynadot_signed_v2_when_the_secret_is_there():
    from dropcatch.registrars.dynadot import v2_signature
    buy = respx.post("https://api.dynadot.com/restful/v2/domains/a.com/register").mock(return_value=ok(code=200, message="Success"))
    assert (await make("dynadot", api_key="k", api_secret="s").register("a.com")).status == CAUGHT
    q = buy.calls.last.request
    assert q.headers["X-Signature"] == v2_signature("k", "s", "/restful/v2/domains/a.com/register", q.content.decode())
    buy.mock(return_value=ok(code=400, message="Bad Request", error={"description": "Domain is not available"}))
    assert (await make("dynadot", api_key="k", api_secret="s").register("a.com")).status == TAKEN


@pytest.mark.asyncio
async def test_epp_logs_in_again_on_a_connection_the_server_closed():
    from dropcatch.registrars.epp import frame
    reg = make("epp", host="h", client_id="c", password="p", registrant="R")
    logins = []

    class Pipe:
        def __init__(self, answers):
            self.answers = answers

        def is_closing(self):
            return False

        def write(self, data):
            pass

        async def drain(self):
            pass

        def close(self):
            pass

    async def connect():
        if reg._writer:
            return
        logins.append(1)
        reg._reader = asyncio.StreamReader()
        if len(logins) > 1:
            reg._reader.feed_data(frame('<epp><result code="1000"><msg>ok</msg></result></epp>'))
        reg._reader.feed_eof()
        reg._writer = Pipe(None)
    reg._connect = connect
    await connect()
    assert (await reg.register("a.com")).status == CAUGHT and len(logins) == 2


def test_every_secret_field_is_masked():
    from dropcatch.db import SECRET_KEYS
    assert {f.name for c in REGISTRARS.values() for f in c.fields if f.secret} <= SECRET_KEYS


@pytest.mark.asyncio
@respx.mock
async def test_empty_answers_are_never_a_catch():
    respx.route().mock(return_value=httpx.Response(200, json={}))
    for key, cls in REGISTRARS.items():
        if key in ("epp", "dryrun"):
            continue
        cfg = {f.name: "1.1.1.1" if "ip" in f.name else "1" for f in cls.fields if f.kind != "bool"}
        r = await make(key, **cfg).register("a.com")
        assert r.status != CAUGHT, (key, r)


@pytest.mark.asyncio
@respx.mock
async def test_no_go_live_check_ever_raises_or_buys():
    """Every adapter, against a server that answers nonsense."""
    respx.route().mock(return_value=httpx.Response(200, json={}))
    for key, cls in REGISTRARS.items():
        if key == "epp":
            continue
        cfg = {f.name: "1.1.1.1" if "ip" in f.name else "1" for f in cls.fields if f.kind != "bool"}
        notes = await make(key, **cfg).ready()
        assert notes and all(n.level in ("ok", "warn", "fail") and n.text for n in notes), key
        assert any(n.level == "fail" for n in notes) or key == "dryrun", key
