from datetime import datetime, timedelta, timezone

import pytest

from dropcatch.catcher import Catcher
from dropcatch.config import CatchSettings
from dropcatch.db import Store
from dropcatch.lifecycle import DomainState, Stage
from dropcatch.registrars.base import Registrar, RegisterResult


class FakeRdap:
    def __init__(self, stages):
        self.stages = list(stages)

    async def lookup(self, d):
        return DomainState(d, self.stages.pop(0) if len(self.stages) > 1 else self.stages[0])

    async def is_available(self, d):
        return (await self.lookup(d)).stage is Stage.AVAILABLE


class FakeReg(Registrar):
    def __init__(self, name, wins, price=10.0):
        self.name, self.wins, self.price, self.calls = name, wins, price, 0

    async def check(self, d):
        return False, self.price

    async def register(self, d, years=1):
        self.calls += 1
        return RegisterResult(self.wins, "ok" if self.wins else "taken", self.price)


def fast():
    return CatchSettings(poll_interval=0, window_minutes=1)


@pytest.mark.asyncio
async def test_catches_when_domain_drops(tmp_path):
    store = Store(tmp_path / "t.db")
    store.add("prize.com")
    rdap = FakeRdap([Stage.PENDING_DELETE, Stage.PENDING_DELETE, Stage.AVAILABLE])
    loser, winner = FakeReg("a", False), FakeReg("b", True)
    c = Catcher(store, rdap, [loser, winner], fast())
    item = store.get("prize.com")
    item.estimated_drop = datetime.now(timezone.utc)
    assert await c.catch(item)
    assert store.get("prize.com").status == "caught"
    assert store.get("prize.com").caught_by == "b"
    assert len(store.attempts("prize.com")) == 2


@pytest.mark.asyncio
async def test_max_price_respected(tmp_path):
    store = Store(tmp_path / "t.db")
    store.add("pricey.com", max_price=5)
    reg = FakeReg("a", True, price=50)
    c = Catcher(store, FakeRdap([Stage.AVAILABLE, Stage.ACTIVE]), [reg], fast())
    assert not await c.catch(store.get("pricey.com"))
    assert reg.calls == 0
    assert store.get("pricey.com").status == "lost"


@pytest.mark.asyncio
async def test_due_window(tmp_path):
    store = Store(tmp_path / "t.db")
    now = datetime.now(timezone.utc)
    for d, dt in [("soon.com", now + timedelta(minutes=5)), ("later.com", now + timedelta(days=2))]:
        store.add(d)
        store.update_state(d, "pending_delete", dt, "")
    c = Catcher(store, FakeRdap([Stage.UNKNOWN]), [FakeReg("a", True)], CatchSettings(lead_minutes=10))
    assert [i.domain for i in c.due()] == ["soon.com"]
