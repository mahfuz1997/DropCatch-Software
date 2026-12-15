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
    body = {"status": ["pending delete", "server hold"], "events": [
        {"eventAction": "expiration", "eventDate": "2026-09-01T00:00:00Z"},
        {"eventAction": "last changed", "eventDate": "2026-12-14T08:00:00Z"}]}
    respx.get(URL + "dropping.com").mock(return_value=httpx.Response(200, json=body))
    c = RdapClient()
    st = await c.lookup("dropping.com")
    assert st.stage is Stage.PENDING_DELETE
    assert st.estimated_drop.isoformat() == "2026-12-19T19:00:00+00:00"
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
    text = """Domain Name: EXAMPLE.IO
Registry Expiry Date: 2026-10-01T00:00:00Z
Updated Date: 2026-12-10T10:00:00Z
Domain Status: pendingDelete https://icann.org/epp#pendingDelete
"""
    st = whois.parse("example.io", text)
    assert st.stage is Stage.PENDING_DELETE
    assert st.estimated_drop.date().isoformat() == "2026-12-15"
