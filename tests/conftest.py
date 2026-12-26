import gc

import pytest

from dropcatch.db import DB
from dropcatch.registrars.base import CAUGHT, TAKEN, CheckResult, Registrar, RegisterResult
from dropcatch.scoring import ready


def pytest_collection_finish():
    gc.collect()
    gc.freeze()  # the word lists stay for good: looking through them again takes up to a second on a slow machine


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call():
    """Python's memory clean-up stops everything while it runs. Between tests it can't upset one that measures time."""
    gc.disable()
    try:
        return (yield)
    finally:
        gc.enable()
        if gc.get_count()[0] > 50_000:
            gc.collect()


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
def _no_word_tables_of_another_test(monkeypatch):
    """An app that is started puts a file with the word tables into its folder and reads from it from then on."""
    monkeypatch.setenv(ready.PLACE, "")
    yield
    ready._contents.cache_clear()


@pytest.fixture(autouse=True)
def _answers_in_place_of_registrars(monkeypatch):
    """Tests answer the ordinary web client. The direct connection has its own (test_ready.py)."""
    monkeypatch.setattr("dropcatch.ready.DIRECT", False)


@pytest.fixture(autouse=True)
def _no_download_waits(monkeypatch):
    """Downloads retry temporary refusals after a wait; tests don't wait."""
    monkeypatch.setattr("dropcatch.shelf.RETRY_WAITS", (0, 0, 0))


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
