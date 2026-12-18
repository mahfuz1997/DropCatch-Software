import asyncio

from dropcatch import tldcount
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.rdap import RdapError


class FlakyRdap:
    """.info and .ai share one server that rate-limits the first two asks of each name; everything else is free."""
    def __init__(self):
        self.asks, self.busy, self.peak = {}, {}, {}

    async def server_for(self, name):
        t = name.rsplit(".", 1)[-1]
        return "https://shared/" if t in ("info", "ai") else f"https://{t}/"

    async def lookup(self, name):
        srv = await self.server_for(name)
        self.busy[srv] = self.busy.get(srv, 0) + 1
        self.peak[srv] = max(self.peak.get(srv, 0), self.busy[srv])
        try:
            await asyncio.sleep(0.01)
            self.asks[name] = self.asks.get(name, 0) + 1
            if srv == "https://shared/" and self.asks[name] <= 2:
                raise RdapError("rate limited by RDAP server")
            return DomainState(name, Stage.ACTIVE if name.startswith("taken") else Stage.AVAILABLE)
        finally:
            self.busy[srv] -= 1


def test_rate_limited_registries_are_asked_again(monkeypatch):
    monkeypatch.setattr(tldcount, "RETRY_WAITS", (0.01, 0.01, 0.01))
    rd = FlakyRdap()
    rows = [{"domain": f"taken{i}.com"} for i in range(6)]
    asyncio.run(tldcount.count_rows(rd, rows, 6))
    others = len(tldcount.L.CHECK_TLDS) - 1
    assert all(r["tld_checked"] == others and r["tlds"] == others for r in rows)  # nothing lost to the rate limit
    assert rd.asks["taken0.info"] == 3
    assert max(rd.peak.values()) <= tldcount.PER_SERVER


def test_a_registry_that_keeps_refusing_is_left_out(monkeypatch):
    monkeypatch.setattr(tldcount, "RETRY_WAITS", (0.01,))
    r = asyncio.run(tldcount.count_tlds(FlakyRdap(), "taken.com"))
    assert r["tld_checked"] == len(tldcount.L.CHECK_TLDS) - 3  # .info and .ai unknown: not free, not taken
    assert "info" not in r["tld_list"] and "net" in r["tld_list"]
