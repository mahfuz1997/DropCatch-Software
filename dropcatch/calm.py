"""No pauses in a race. Python now and then looks through everything it holds to free memory, and the whole app stands
still while it does: 50 ms with little loaded, several times that with long lists on a slow PC. A request due in that
moment goes out late. So the full look happens at quiet times only, and what it has already seen is set aside, which
keeps the small ones in between too short to notice."""

from __future__ import annotations

import asyncio
import gc
import logging
import time
from datetime import timedelta

from .clock import utcnow
from .db import parse_dt

log = logging.getLogger(__name__)
EVERY = 300        # seconds between full looks, at least
FIRST = 45         # the lists and word tables are loaded by then
AHEAD = 120        # seconds before a planned window that count as busy
ROUNDS = 10        # small looks since the last full one that make another worthwhile (Python's own number)
AT_MOST = 500      # Python looks by itself after this many, however busy it is, so that memory can't run out
NEAR = 600         # a list run that starts by itself waits when a race is this close
LATEST = 2 * 3600  # and starts anyway after this long


class Calm:
    def __init__(self, db, racing):
        self.db, self.racing = db, racing
        self.last = None

    def busy(self, ahead: float = AHEAD) -> bool:
        if self.racing():
            return True
        now = utcnow()
        return any(parse_dt(r["start_at"]) - timedelta(seconds=ahead) <= now < parse_dt(r["end_at"]) for r in
                   self.db.q("SELECT start_at, end_at FROM schedules WHERE status IN ('queued','armed','running')"))

    def tidy(self) -> float:
        """The full look. Returns how long the app stood still, in seconds."""
        t = time.perf_counter()
        gc.unfreeze()  # or what was set aside and is no longer used would stay for good
        gc.collect()
        gc.freeze()
        self.last = time.monotonic()
        return time.perf_counter() - t

    def due(self) -> bool:
        if self.last is None:
            return True
        return time.monotonic() - self.last >= EVERY and gc.get_count()[2] >= ROUNDS

    async def loop(self) -> None:
        before = gc.get_threshold()
        gc.set_threshold(before[0], before[1], AT_MOST)
        try:
            await asyncio.sleep(FIRST)
            while True:
                try:
                    if self.due() and not self.busy():
                        log.debug("memory looked through in %.0f ms", self.tidy() * 1000)
                except Exception:  # noqa: BLE001 - tried again at the next turn
                    log.exception("could not look through the memory")
                await asyncio.sleep(15)
        finally:
            gc.set_threshold(*before)
            gc.unfreeze()


class Hold:
    """Whether work that starts by itself should wait, because a race is on or close. Never longer than LATEST: windows
    that follow each other all day must not keep a list away. What you start yourself never asks."""

    def __init__(self, calm: Calm):
        self.calm = calm
        self.since: float | None = None
        self.asked = 0.0

    def __call__(self) -> bool:
        now = time.monotonic()
        if self.since is None or now - self.asked > LATEST:  # that was another run
            self.since = now
        self.asked = now
        if self.calm.busy(NEAR) and now - self.since < LATEST:
            return True
        self.since = None
        return False
