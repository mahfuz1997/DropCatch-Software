"""One queue for each registrar account.

Registrars limit an account, not a window: with twenty names dropping at noon, twenty windows that each keep to one
request a second would send twenty. Everything that registers names asks its account's lane for a turn, and the lane
gives each free moment to the name that needs it most: the time since a name was last asked for, times how much it
matters now. A name that is due this minute gets most of the turns, and no name is left out.

Several accounts racing for the same names take turns as well (Racer.early): two that each allow a request a second ask
half a second apart. Asking at the same moment, the second request would be wasted and the name still wait a whole second.
An account rather waits a moment for a name that is due than spend its turn on one that needs it much less.
"""
from __future__ import annotations

import asyncio
import time
from collections import Counter
from typing import Callable

SENT, DROP, SKIP, WAIT = "sent", "drop", "skip", "wait"  # what a claim's send() did with its turn
FREE, YOURS = 40.0, 1000.0  # weights of a name that is free already, and of one you pressed Register for
NEARLY = 0.7  # how much of the need of a name whose turn comes soon another one must have to go before it


class Lane:
    @classmethod
    def of(cls, reg) -> "Lane":
        """The lane of a live account. Adapters are shared by the whole app, so the lane is too."""
        lane = reg.__dict__.get("_lane")
        if lane is None:
            lane = reg.__dict__["_lane"] = cls(reg)
        return lane

    @staticmethod
    def limited(reg) -> bool:
        return bool(getattr(reg, "min_gap", 0) or getattr(reg, "max_in_flight", None))

    def __init__(self, reg):
        self.reg = reg
        self.last = 0.0
        self.flying: Counter[str] = Counter()
        self._claims: dict[tuple, list] = {}   # (who, name) -> [weight, since, send, asked, early]
        self._load: float | None = None        # the weights of all claims together
        self._asked: dict[str, float] = {}     # name -> when it last had a turn
        self._timer: asyncio.TimerHandle | None = None

    def names(self) -> int:
        """How many names share this account right now."""
        now = time.monotonic()
        return len({d for _, d in self._claims} | set(self.flying) | {d for d, t in self._asked.items() if now - t < 5})

    def claim(self, who, domain: str, weight: float, send: Callable[[], str], asked: dict[str, float] | None = None,
              early: Callable[[], float] | None = None) -> None:
        """send() says what it did with its turn. For names that several accounts race for: `asked`, shared by them, is when
        each was last asked for, and early() in how many seconds this account's turn for it comes."""
        c, self._load = self._claims.get((who, domain)), None
        if c:
            c[0] = weight
        else:
            self._claims[who, domain] = [weight, time.monotonic(), send, self._asked if asked is None else asked, early]

    def every(self, who, domain: str, weight: float) -> float:
        """Seconds between the requests a name with this weight gets here, next to the names that wait now."""
        if self._load is None:
            self._load = sum(c[0] for c in self._claims.values())
        cap, own = getattr(self.reg, "max_in_flight", None), self._claims.get((who, domain))
        one = max(getattr(self.reg, "min_gap", 0.0) or 0.0, getattr(self.reg, "took", 0.0) / cap if cap else 0.0)
        return one * (1 + (self._load - (own[0] if own else 0.0)) / weight)

    def forget(self, who) -> None:
        for k in [k for k in self._claims if k[0] is who]:
            del self._claims[k]
        self._load = None

    def release(self, domain: str) -> None:
        """The request was answered."""
        self.flying[domain] -= 1
        if self.flying[domain] <= 0:
            del self.flying[domain]
        self.pump()

    def _full(self) -> bool:
        cap = getattr(self.reg, "max_in_flight", None)
        following = getattr(self.reg, "following", {})  # accepted orders being waited on don't hold a place
        return bool(cap) and sum(n for d, n in self.flying.items() if d not in following) >= cap

    def pump(self) -> None:
        """Give out the turns that are free now, and come back when the next one is."""
        passed: set[tuple] = set()
        while len(self._claims) > len(passed):
            now, gap = time.monotonic(), getattr(self.reg, "min_gap", 0.0) or 0.0
            if (wait := self.last + gap - now) > 0:
                return self._wake(wait)
            if self._full():
                return
            key, most, soon, bar = None, -1.0, None, 0.0
            for k, (weight, since, _, asked, early) in self._claims.items():
                if k in passed:
                    continue
                age, wait = now - asked.get(k[1], since - max(gap, 0.05)), early() if early else 0.0
                if wait > 0.001:  # another account has just asked for it
                    soon, bar = wait if soon is None else min(soon, wait), max(bar, NEARLY * weight * (age + wait))
                elif weight * age > most:
                    key, most = k, weight * age
            if key is None or most < bar:
                return self._wake(soon)
            _, _, send, asked, _ = self._claims[key]
            did = send()
            if did == WAIT:   # waiting for a place in your spending limits: it stays next
                return
            if did == SKIP:
                passed.add(key)
                continue
            self._claims.pop(key, None)  # it may have left for another account meanwhile
            self._load = None
            if did == SENT:
                self.last = self._asked[key[1]] = asked[key[1]] = now
                self.flying[key[1]] += 1
        if len(self._asked) > 5000:
            self._asked = {d: t for d, t in self._asked.items() if time.monotonic() - t < 600}

    def _wake(self, wait: float) -> None:
        loop = asyncio.get_running_loop()
        if self._timer is not None:
            if self._timer.when() <= loop.time() + wait:
                return
            self._timer.cancel()
        self._timer = loop.call_later(wait, self._again)

    def _again(self) -> None:
        self._timer = None
        self.pump()

    async def turn(self, domain: str, weight: float = FREE, wait: float = 25.0) -> bool:
        """Wait for a turn to send one request. Call release() after it; False when none came in time."""
        got, who = asyncio.get_running_loop().create_future(), object()

        def send() -> str:
            if got.done():
                return DROP
            got.set_result(True)
            return SENT
        self.claim(who, domain, weight, send)
        self.pump()
        try:
            return await asyncio.wait_for(asyncio.shield(got), wait)
        except asyncio.TimeoutError:
            return got.done()  # it may have come at the last moment
        except asyncio.CancelledError:
            if got.done():
                self.release(domain)
            raise
        finally:
            got.cancel()
            self.forget(who)
