"""Connections stay open between requests, also when many are used at once."""
import asyncio
from contextlib import asynccontextmanager

import pytest

from dropcatch import dnscount
from dropcatch.rdap import RdapClient
from dropcatch.registrars import REGISTRARS


@asynccontextmanager
async def server():
    """Answers every request on a connection that stays open, and counts the connections."""
    opened = []

    async def serve(reader, writer):
        opened.append(1)
        try:
            while await reader.readuntil(b"\r\n\r\n"):
                await asyncio.sleep(0.05)  # as far away as a real one, so that all of them are in use
                writer.write(b"HTTP/1.1 200 OK\r\ncontent-length: 2\r\n\r\n{}")
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    s = await asyncio.start_server(serve, "127.0.0.1", 0, backlog=200)
    try:
        yield f"http://127.0.0.1:{s.sockets[0].getsockname()[1]}/", opened
    finally:
        s.close()


async def ask(client, url, n=400, at_once=48):
    sem = asyncio.Semaphore(at_once)

    async def one():
        async with sem:
            assert (await client.get(url)).status_code == 200

    await asyncio.gather(*(one() for _ in range(n)))


@pytest.mark.asyncio
async def test_the_checks_of_a_daily_list_reuse_their_connections():
    async with server() as (url, opened):
        rdap = RdapClient()
        try:
            await ask(rdap._client, url)
        finally:
            await rdap.aclose()
        assert len(opened) <= 48  # it was one for nearly every question


@pytest.mark.asyncio
async def test_ten_names_racing_through_one_account_reuse_their_connections():
    async with server() as (url, opened):
        reg = REGISTRARS["porkbun"](contact={}, api_key="k", secret_key="s")
        try:
            await ask(reg.client, url, at_once=40)
        finally:
            await reg.aclose()
        assert len(opened) <= 40


@pytest.mark.asyncio
async def test_extension_counts_use_a_few_connections_and_close_them(monkeypatch):
    monkeypatch.setattr(dnscount, "SILENT", 0.3)
    async with server() as (url, opened):
        rdap = RdapClient()
        lines = dnscount.asker(rdap)
        try:
            await ask(lines, url)
            assert len(opened) <= 48 and len(lines.free) == len(opened)
            await asyncio.sleep(0.5)
            assert not lines.free  # nobody asked anything for a while
            await ask(lines, url, n=3, at_once=1)
            assert len(lines.free) == 1  # the same one again
        finally:
            await rdap.aclose()
        assert not lines.free


def test_a_client_given_to_the_look_up_is_used_for_everything():
    class Fake:
        _client = object()
    assert dnscount.asker(Fake()) is Fake._client and dnscount.asker(object()) is None
