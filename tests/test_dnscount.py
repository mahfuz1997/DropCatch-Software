import asyncio

import httpx
import respx

from dropcatch import dnscount

CF = "https://cloudflare-dns.com/dns-query"


def fake_dns(taken: set[str], wildcard_tlds: set[str] = frozenset(), broken: set[str] = frozenset()):
    def answer(request):
        name = request.url.params["name"]
        tld = name.rsplit(".", 1)[-1]
        if tld in broken:
            return httpx.Response(200, json={"Status": 2})  # SERVFAIL: no clear answer
        exists = name in taken or tld in wildcard_tlds
        return httpx.Response(200, json={"Status": 0 if exists else 3})
    return answer


def run(coro):
    return asyncio.run(coro)


@respx.mock
def test_counts_the_top_extensions_a_name_is_registered_in():
    respx.get(CF).mock(side_effect=fake_dns({"heatcave.net", "heatcave.de", "heatcave.io"}, {"tk"}, {"cn"}))
    respx.get("https://dns.google/resolve").mock(return_value=httpx.Response(200, json={"Status": 2}))

    async def go():
        async with httpx.AsyncClient() as c:
            rows = [{"domain": "heatcave.com"}, {"domain": "pubfleet.com"}]
            await dnscount.count_rows(c, rows, 10)
            return rows
    rows = run(go())
    h, p = rows
    assert h["dns_list"] == ["net", "io", "de"] and h["dns_tlds"] == 3
    assert p["dns_tlds"] == 0 and p["dns_list"] == []
    assert h["dns_of"] == 49  # the top 50 without its own .com
    assert h["dns_checked"] == 48  # .cn gave no clear answer: left out, not counted as free or taken


@respx.mock
def test_an_extension_that_answers_every_name_is_left_out():
    respx.get(CF).mock(side_effect=fake_dns({"heatcave.net"}, wildcard_tlds={"ws", "co"}))

    async def go():
        async with httpx.AsyncClient() as c:
            ct = dnscount.DnsCounter(c, ("com", "net", "co", "ws"))
            return await ct.count("heatcave.com"), ct.wildcard
    res, wild = run(go())
    assert wild == {"co", "ws"}
    assert res["dns_list"] == ["net"] and res["dns_checked"] == 1


@respx.mock
def test_no_dns_means_no_count_not_a_wrong_one():
    respx.get(CF).mock(side_effect=httpx.ConnectError("blocked"))
    respx.get("https://dns.google/resolve").mock(side_effect=httpx.ConnectError("blocked"))

    async def go():
        async with httpx.AsyncClient() as c:
            rows = [{"domain": "heatcave.com"}]
            await dnscount.count_rows(c, rows, 10)
            return rows
    assert "dns_tlds" not in run(go())[0]
