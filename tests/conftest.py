import pytest

from dropcatch.db import DB
from dropcatch.registrars.base import CAUGHT, TAKEN, CheckResult, Registrar, RegisterResult


@pytest.fixture
def db(tmp_path):
    return DB(tmp_path / "t.db")


class FakeReg(Registrar):
    """Scripted registrar: `outcomes` is consumed one per register() call; the last one repeats."""
    key = "fake"
    label = "Fake"
    fields = []

    def __init__(self, key="fake", outcomes=(TAKEN,), price=10.0, delay=0.0):
        super().__init__()
        self.key = key
        self.outcomes = list(outcomes)
        self.price = price
        self.delay = delay
        self.calls = 0

    async def _check(self, domain):
        return CheckResult(True, self.price)

    async def _register(self, domain, years, coupon=""):
        import asyncio
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        status = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        return RegisterResult(status, "ok" if status == CAUGHT else status, status.upper(), 200)


class FakePool:
    def __init__(self, regs):
        self.regs = {r.key: r for r in regs}

    def get(self, key):
        if key not in self.regs:
            raise KeyError(key)
        return self.regs[key]


class NullNotifier:
    def __init__(self):
        self.sent = []
        self.buttons = None

    async def send(self, event, subject, body, force=False, buttons=None):
        self.sent.append((event, subject))
        self.buttons = buttons


@pytest.fixture(autouse=True)
def _no_download_waits(monkeypatch):
    """Downloads retry temporary refusals after a wait; tests don't wait."""
    monkeypatch.setattr("dropcatch.feeds.RETRY_WAITS", (0, 0, 0))


@pytest.fixture(autouse=True)
def _short_order_waits(monkeypatch):
    """Accepted orders are followed for up to 90 seconds; in tests, a fraction of one."""
    monkeypatch.setattr("dropcatch.registrars.base.SPEED", 0.002)


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem):
    """`async def` tests run in an event loop of their own."""
    import asyncio
    import inspect
    if inspect.iscoroutinefunction(pyfuncitem.obj):
        args = {a: pyfuncitem.funcargs[a] for a in pyfuncitem._fixtureinfo.argnames}
        asyncio.run(pyfuncitem.obj(**args))
        return True
