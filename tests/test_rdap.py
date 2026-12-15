import httpx
import pytest
import respx

from dropcatch.lifecycle import Stage
from dropcatch.rdap import RdapClient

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
async def test_pending_delete_parsed():
    respx.get(URL + "dropping.com").mock(return_value=httpx.Response(200, json={
        "status": ["pending delete", "server hold"],
        "events": [
            {"eventAction": "expiration", "eventDate": "2026-09-01T00:00:00Z"},
            {"eventAction": "last changed", "eventDate": "2026-12-14T08:00:00Z"},
        ],
    }))
    c = RdapClient()
    st = await c.lookup("dropping.com")
    assert st.stage is Stage.PENDING_DELETE
    assert st.estimated_drop.isoformat() == "2026-12-19T19:00:00+00:00"
    await c.aclose()
