import asyncio
from collections import Counter
from datetime import timedelta

import pytest
from conftest import FakePool, FakeReg, NullNotifier
from test_boost import boost, keys, limits, three  # noqa: F401

from dropcatch.choice import Book, Choice, pick_all
from dropcatch.clock import utcnow
from dropcatch.engine import Racer
from dropcatch.jobs import Scheduler
from dropcatch.registrars import REGISTRARS
from dropcatch.registrars.base import CAUGHT, ERROR, TAKEN
from dropcatch.results import Results  # noqa: F401 - keeps the import order the app uses


def due(sec, room=60):
    at = utcnow() + timedelta(seconds=sec)
    return {"from": at - timedelta(seconds=room), "at": at, "to": at + timedelta(seconds=room), "how": ""}


def assign(db, moments, tld="com"):
    c, out = Choice.of(db), []
    for i, m in enumerate(moments):
        span = Book.span(due(m)) if m is not None else None
        k = c.place(f"n{i}.{tld}", span)
        c.book.add(k, i, span)
        out.append(k)
    return out


def test_names_dropping_together_are_spread(three):  # noqa: F811
    got = Counter(assign(three, [100] * 9))  # Namecheap allows fewer requests, so it gets fewer names
    assert len(got) == 3 and got["godaddy"] >= got["porkbun"] >= got["namecheap"] >= 2


def test_names_far_apart_stay_with_your_first_account(three):  # noqa: F811
    assert set(assign(three, [0, 600, 1200, 1800])) == {"godaddy"}


def test_when_it_is_switched_off(three):  # noqa: F811
    boost(three, enabled=False, spread=False)
    assert set(assign(three, [100] * 6)) == {"godaddy"}


def test_accounts_it_must_not_use(three):  # noqa: F811
    assert set(assign(three, [100] * 6, "io")) == {"godaddy"}  # nobody showed they sell .io
    c = Choice.of(three)
    c.book = Book()
    c.failing = {"porkbun"}
    three.x("INSERT INTO purchases(domain, tld, at, registrar, cost) VALUES ('a.com', 'com', '2026-01-01', 'namecheap', 40)")
    assert set(assign(three, [100] * 6)) == {"godaddy"}  # one refuses everything, the other is much dearer


def test_a_much_better_account_keeps_more_names(three):  # noqa: F811
    for i in range(30):
        three.log_attempt("race", 1, f"g{i}.com", "godaddy", "caught" if i < 15 else "taken", ms=200)
        three.log_attempt("race", 1, f"p{i}.com", "porkbun", "taken", ms=200)
    got = Counter(assign(three, [100] * 6))
    assert got["godaddy"] > got["porkbun"] and got["namecheap"]


def test_a_fixed_account_is_never_changed(three):  # noqa: F811
    pool = FakePool([FakeReg(k) for k in ("godaddy", "porkbun", "namecheap")])
    Choice.of(three).book.add("porkbun", 1, Book.span(due(5)))
    assert keys(pick_all(three, pool, "porkbun", "a.com", 99, due(5))) == ["porkbun"]


async def windows(db, regs, n, secs=0.8):
    limits(db)
    s = Scheduler(db, FakePool(regs), NullNotifier())
    s.times = type("T", (), {"expect": staticmethod(lambda d, a, b: due(0.3, 5))})
    now = utcnow()
    for i in range(n):
        s.add(f"n{i}.com", now - timedelta(seconds=1), now + timedelta(seconds=secs), 20, "auto")
    s.tick()
    while len(Choice.of(db).book.names) < n and utcnow() < now + timedelta(seconds=secs):
        await asyncio.sleep(0.01)
    book = Counter(k for k, _ in Choice.of(db).book.names)  # at once: a window that is over is in it no more
    await asyncio.sleep(secs + 0.8)
    s.tick()
    return book


async def test_windows_that_open_together(three):  # noqa: F811
    regs = [FakeReg(k) for k in ("godaddy", "porkbun", "namecheap")]
    assert await windows(three, regs, 6, 2.5) == {"godaddy": 2, "porkbun": 2, "namecheap": 2}
    assert all(r.calls for r in regs) and not Choice.of(three).book.names
    used = three.q("SELECT domain, COUNT(DISTINCT registrar) n FROM attempts GROUP BY domain")
    assert len(used) == 6 and all(r["n"] == 1 for r in used)  # each name through one account only


async def test_a_window_leaves_an_account_that_refuses(three):  # noqa: F811
    regs = [FakeReg("godaddy", (ERROR,)), FakeReg("porkbun", (ERROR,)), FakeReg("namecheap", (TAKEN, TAKEN, CAUGHT))]
    await windows(three, regs, 1)
    assert regs[0].calls <= 5 and regs[1].calls <= 5 and regs[2].calls == 3
    assert three.one("SELECT status, caught_by FROM schedules") == {"status": "caught", "caught_by": "namecheap"}


async def test_no_change_while_an_order_may_be_open(db):
    a, b = FakeReg("a"), FakeReg("b")
    r = Racer(db, "race", 1, ["x.com"], [a], 20, utcnow() + timedelta(seconds=1))
    for where in (a.following, a._orders):
        where["x.com"] = 1
        assert not r.swap(a, b)
        where.clear()
    a._unsure.add("x.com")
    assert not r.swap(a, b)
    a._unsure.clear()
    assert r.swap(a, b) and r.registrars == [b]


@pytest.mark.parametrize("key", list(REGISTRARS))
def test_every_registrar_says_its_limit(key):
    assert REGISTRARS[key].min_gap >= 0
