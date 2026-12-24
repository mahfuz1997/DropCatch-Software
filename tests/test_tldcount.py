import asyncio
import time

import httpx

from dropcatch import tldcount
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.rdap import RateLimited


class Rdap:
    """Like the real ones: .info and .ai share a server, and it answers so many questions in a while and refuses the rest."""
    left, since, refusals, says = 5, 0.0, 0, None

    def __init__(self):
        self.busy, self.peak = {}, {}

    @staticmethod
    def shared(name):
        return name.rsplit(".", 1)[-1] in ("info", "ai")

    async def server_for(self, name):
        return "https://shared/" if self.shared(name) else f"https://{name.rsplit('.', 1)[-1]}/"

    async def lookup(self, name):
        srv = await self.server_for(name)
        self.busy[srv] = self.busy.get(srv, 0) + 1
        self.peak[srv] = max(self.peak.get(srv, 0), self.busy[srv])
        try:
            await asyncio.sleep(0.001)
            if self.shared(name):
                now = asyncio.get_running_loop().time()
                if now - self.since > 0.03:
                    self.left, self.since = 5, now
                self.left -= 1
                if self.left < 0:
                    self.refusals += 1
                    raise RateLimited(self.says)
            return DomainState(name, Stage.ACTIVE if name.startswith("taken") else Stage.AVAILABLE)
        finally:
            self.busy[srv] -= 1


def test_a_registry_that_refuses_is_left_alone_for_a_moment(monkeypatch):
    monkeypatch.setattr(tldcount, "RETRY_WAITS", (0.01, 0.02, 0.04, 0.08))
    rd = Rdap()
    rows = [{"domain": f"taken{i}.com"} for i in range(20)]
    asyncio.run(tldcount.count_rows(rd, rows, 20))
    others = len(tldcount.L.CHECK_TLDS) - 1
    assert all(r["tld_checked"] == others and r["tlds"] == others for r in rows)  # nothing lost to the rate limit
    assert 0 < rd.refusals < 60  # 21 here, for 40 answers. When every lookup tried again by itself it was 125, and 8 names had gaps
    assert max(rd.peak.values()) <= tldcount.PER_SERVER


def test_a_registry_may_say_how_long_to_wait():
    for says, pause, shut in (("7", 7, False), (None, 2, False), ("soon", 2, False), ("60", 60, False), ("86400", tldcount.GIVEN_UP, True)):
        door = tldcount.Door()
        door.refuse(RateLimited(says).wait)
        assert door.shut is shut and pause - 0.5 < door.until - time.monotonic() <= pause
        door.refuse(RateLimited("86400").wait)  # the lookup beside it: still one pause
        assert door.shut is shut
    door.until = 0  # the time is over: it may answer again
    assert not door.shut


async def test_name_servers_are_asked_first_where_the_registry_allows_few_questions(monkeypatch):
    asked = []

    class Free(Rdap):
        async def lookup(self, name):
            asked.append(name)
            return DomainState(name, Stage.AVAILABLE)

    async def name_servers(client, rows, limit):
        await asyncio.sleep(0.01)
        for r in rows:
            r.update(dns_tlds=2, dns_list=["io", "net"], dns_checked=3, dns_of=49, dns_answered=["ai", "io", "net"])
    monkeypatch.setattr("dropcatch.dnscount.count_rows", name_servers)
    rows = [{"domain": "abc.com"}]
    await tldcount.count_rows(Free(), rows, 1)
    assert not {"abc.ai", "abc.io"} & set(asked)
    assert {"abc.info", "abc.net"} <= set(asked)  # no answer for .info, and .net's registry answers as often as you like
    assert rows[0]["tld_list"] == ["io"] and rows[0]["all_list"] == ["io"]  # the registry is right about .net
    assert rows[0]["tld_checked"] == rows[0]["tld_of"] == len(tldcount.L.CHECK_TLDS) - 1


async def test_a_long_list_does_not_wait_for_ever(monkeypatch):
    monkeypatch.setattr(tldcount, "PATIENCE", 0.3)

    class Slow(Rdap):
        async def lookup(self, name):
            await asyncio.sleep(0.02 if self.shared(name) else 0)
            return DomainState(name, Stage.ACTIVE)
    rows = [{"domain": f"taken{i}.com"} for i in range(100)]
    t = time.monotonic()
    await tldcount.count_rows(Slow(), rows, 100)
    assert time.monotonic() - t < 1.5  # 200 questions, two at once: 2 s and more
    every = len(tldcount.L.CHECK_TLDS) - 1
    got = [r["tld_checked"] for r in rows]
    assert got[0] == got[1] == every and got[-1] == every - 2  # the best names first; the others know all but these two
    assert got == sorted(got, reverse=True)


def test_a_registry_that_keeps_refusing_is_left_out(monkeypatch):
    monkeypatch.setattr(tldcount, "RETRY_WAITS", (0.01,))
    rd = Rdap()
    rd.left, rd.since = 0, 1e12  # it never answers

    async def twice():
        first = await tldcount.count_tlds(rd, "taken.com")
        asked = rd.refusals
        for i in range(5):
            await tldcount.count_tlds(rd, f"taken{i}.com")
        assert rd.refusals == asked  # and it isn't asked again for a while
        next(d for d in tldcount._doors.values() if d.refused).until = 0
        rd.since = 0
        return first, await tldcount.count_tlds(rd, "taken9.com")
    r, later = asyncio.run(twice())
    shared = sum(rd.shared(t) for t in tldcount.L.CHECK_TLDS)
    assert r["tld_checked"] == len(tldcount.L.CHECK_TLDS) - 1 - shared  # unknown: not free, not taken
    assert "info" not in r["tld_list"] and "net" in r["tld_list"]
    assert "info" in later["tld_list"]


async def test_a_registry_that_cannot_be_reached_is_not_tried_for_every_name():
    tried = []

    class Down(Rdap):
        down = True

        async def lookup(self, name):
            if name.endswith(".co") and self.down:
                tried.append(name)
                raise httpx.ConnectTimeout("no route")
            return DomainState(name, Stage.ACTIVE)
    rd, rows = Down(), [{"domain": f"taken{i}.com"} for i in range(40)]
    await tldcount.count_rows(rd, rows, 40)
    assert tldcount.MISSES <= len(tried) < tldcount.MISSES + tldcount.PER_SERVER
    assert all("co" not in r["tld_answered"] and "net" in r["tld_list"] for r in rows)  # not known, and the others don't suffer
    rd.down = False
    next(d for d in tldcount._doors.values() if d.missed >= tldcount.MISSES).until = 0  # a minute later
    assert "co" in (await tldcount.count_tlds(rd, "taken.com"))["tld_list"]


def test_bonus_for_major_extensions_is_shown_beside_the_score_not_in_it():
    from dropcatch.droplists import _bonus_note
    from dropcatch.scoring.engine import score_domain
    assert tldcount.bonus([]) == 0
    assert tldcount.bonus(["net"]) == 5 and tldcount.bonus(["ai"]) == 6 and tldcount.bonus(["de"]) == 4 and tldcount.bonus(["xyz"]) == 0
    assert tldcount.bonus(["ai", "io", "net", "org", "app"]) == 12  # never more
    assert "+12 bonus: also taken in .ai, .io" in _bonus_note({"tld_bonus": 12, "tld_list": ["ai", "io", "net", "org", "app"]})
    assert _bonus_note({"tld_bonus": 0, "tld_list": []}) == ""
    # the score itself does not change with the extensions found
    assert score_domain("pubfleet.com").score == score_domain("pubfleet.com", metrics={"taken_list": ["ai", "io"]}).score


def test_one_count_for_the_tlds_column_registry_first_then_dns():
    r = {"domain": "krbf.com", "tld_list": ["org"], "tld_answered": ["net", "org", "io", "ai", "co", "info"],
         "dns_list": ["org", "xyz", "de", "net"], "dns_answered": ["net", "org", "xyz", "de", "us", "uk"]}
    tldcount.merge(r)
    # .net: the registry said free, so DNS's "taken" does not count; .xyz and .de come from DNS
    assert r["all_list"] == ["org", "xyz", "de"] and r["tlds"] == 3
    assert r["all_checked"] == 10  # net org io ai co info at the registries, xyz de us uk over DNS
    assert r["all_of"] == 49
    plain = {"domain": "x.com", "tld_list": [], "tld_answered": ["net"]}
    tldcount.merge(plain)
    assert plain["tlds"] == 0 and plain["all_of"] == len(tldcount.L.CHECK_TLDS) - 1
