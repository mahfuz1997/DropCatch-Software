from datetime import datetime, timedelta, timezone
import httpx
import pytest
import respx

from dropcatch import whois
from dropcatch.lifecycle import Stage
from dropcatch.rdap import RdapClient, RdapError

URL = "https://rdap.verisign.com/com/v1/domain/"


@respx.mock
@pytest.mark.asyncio
async def test_404_means_available():
    respx.get(URL + "free-name.com").mock(return_value=httpx.Response(404))
    c = RdapClient()
    assert (await c.lookup("free-name.com")).stage is Stage.AVAILABLE
    await c.aclose()


@respx.mock
@pytest.mark.asyncio
async def test_pending_delete_parsed_and_raw_kept():
    changed = (datetime.now(timezone.utc) - timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
    body = {"status": ["pending delete", "server hold"], "events": [
        {"eventAction": "expiration", "eventDate": "2026-09-01T00:00:00Z"},
        {"eventAction": "last changed", "eventDate": changed.isoformat()}]}
    respx.get(URL + "dropping.com").mock(return_value=httpx.Response(200, json=body))
    c = RdapClient()
    st = await c.lookup("dropping.com")
    assert st.stage is Stage.PENDING_DELETE
    assert st.estimated_drop == changed.replace(hour=12) + timedelta(days=6)  # 5 days pending, run the next
    assert st.raw == body
    await c.aclose()


@respx.mock
@pytest.mark.asyncio
async def test_server_error_falls_back_to_whois(monkeypatch):
    respx.get(URL + "x.com").mock(return_value=httpx.Response(503))

    async def fake_whois(domain):
        return whois.parse(domain, "No match for \"X.COM\".")
    monkeypatch.setattr(whois, "lookup", fake_whois)
    c = RdapClient()
    st = await c.lookup_any("x.com")
    assert st.stage is Stage.AVAILABLE and st.source == "whois"
    await c.aclose()


@respx.mock
@pytest.mark.asyncio
async def test_both_failing_raises_never_available(monkeypatch):
    respx.get(URL + "x.com").mock(return_value=httpx.Response(500))

    async def broken(domain):
        raise whois.WhoisError("port 43 blocked")
    monkeypatch.setattr(whois, "lookup", broken)
    c = RdapClient()
    with pytest.raises(RdapError):
        await c.lookup_any("x.com")
    await c.aclose()


def test_whois_parse_statuses():
    upd = datetime.now(timezone.utc) - timedelta(days=1)  # entered pendingDelete yesterday: drops in 4 days
    text = f"""Domain Name: EXAMPLE.IO
Registry Expiry Date: 2026-10-01T00:00:00Z
Updated Date: {upd:%Y-%m-%dT%H:%M:%SZ}
Domain Status: pendingDelete https://icann.org/epp#pendingDelete
"""
    st = whois.parse("example.io", text)
    assert st.stage is Stage.PENDING_DELETE
    assert st.estimated_drop.date() == (upd + timedelta(days=5)).date()


@respx.mock
@pytest.mark.asyncio
async def test_registry_record_fields():
    body = {
        "status": ["client transfer prohibited"],
        "events": [{"eventAction": "registration", "eventDate": "1997-09-15T04:00:00Z"},
                   {"eventAction": "expiration", "eventDate": "2028-09-14T04:00:00Z"}],
        "nameservers": [{"ldhName": "NS1.EXAMPLE.NET"}, {"ldhName": "ns2.example.net"}],
        "secureDNS": {"delegationSigned": True},
        "entities": [{"roles": ["registrant"], "vcardArray": ["vcard", [["fn", {}, "text", "Example Holdings LLC"]]]},
                     {"roles": ["registrar"], "handle": "292",
                      "publicIds": [{"type": "IANA Registrar ID", "identifier": "292"}],
                      "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "Example Registrar Inc."]]]}],
    }
    respx.get(URL + "rec.com").mock(return_value=httpx.Response(200, json=body))
    c = RdapClient()
    st = await c.lookup("rec.com")
    assert st.registered.isoformat() == "1997-09-15T04:00:00+00:00"
    assert st.registrar == "Example Registrar Inc." and st.registrar_iana_id == "292"
    assert st.nameservers == ["ns1.example.net", "ns2.example.net"]
    assert st.dnssec is True and st.registrant_org == "Example Holdings LLC"
    assert st.server == "https://rdap.verisign.com/com/v1"
    assert st.timeline()[0]["start"].startswith("1997-09-15")
    await c.aclose()


def test_whois_record_fields():
    text = """Domain Name: REC.COM
Creation Date: 2001-02-03T04:05:06Z
Registry Expiry Date: 2030-02-03T04:05:06Z
Registrar: Example Registrar, LLC
Registrar IANA ID: 1234
Domain Status: ok https://icann.org/epp#ok
Name Server: NS1.EXAMPLE.NET
Name Server: NS2.EXAMPLE.NET
DNSSEC: signedDelegation
"""
    st = whois.parse("rec.com", text)
    assert st.stage is Stage.ACTIVE
    assert st.registered.year == 2001
    assert st.registrar == "Example Registrar, LLC" and st.registrar_iana_id == "1234"
    assert st.nameservers == ["ns1.example.net", "ns2.example.net"]
    assert st.dnssec is True


@respx.mock
@pytest.mark.asyncio
async def test_a_dropped_connection_is_asked_once_more():
    route = respx.get(URL + "held.com").mock(side_effect=[
        httpx.RemoteProtocolError("Server disconnected without sending a response."),
        httpx.Response(200, json={"status": ["active"], "events": []})])
    c = RdapClient()
    assert (await c.lookup("held.com")).stage is Stage.ACTIVE and route.call_count == 2
    respx.get(URL + "down.com").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(httpx.ConnectError):  # twice in a row: the caller sees the failure, never "available"
        await c.lookup("down.com")
    await c.aclose()


@respx.mock
async def test_many_lookups_at_once_read_the_registry_list_once():
    import asyncio

    from dropcatch.rdap import IANA_BOOTSTRAP

    async def slow(request):
        await asyncio.sleep(0.02)
        return httpx.Response(200, json={"services": [[["zzz"], ["https://rdap.zzz/"]]]})
    got = respx.get(IANA_BOOTSTRAP).mock(side_effect=slow)
    c = RdapClient()
    assert set(await asyncio.gather(*(c.server_for(f"n{i}.zzz") for i in range(50)))) == {"https://rdap.zzz/"}
    assert got.call_count == 1
    await c.aclose()
