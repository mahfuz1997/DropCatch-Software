"""Follow the day's .com and .net deletions while they run.

A name's place in the drop file and the usual pace tell its moment to within half a minute early in the run and three
minutes at its end: each day has a pace of its own (2.5% between three days in December 2026), and it drifts by up to
20 seconds along the way. So while names you race for are near, the app asks the registry every ten seconds about one
name that should be deleted just now. Gone already, or still there? Each answer narrows down how early or late the run
is today, and the windows of your names move with it. The registry writes its lookup data anew every 15 seconds and
shows it 7 seconds later (measured in December 2026), so an answer tells how things stood 7 to 22 seconds ago. It says
so itself for names that are still there, and for the others the same rhythm is counted on.

After a run it checks itself: names that dropped while it was following are looked up, and when each was really taken is
compared with what the app thought 15 seconds before. When more than one in twenty fell outside, the windows get wider,
and narrower when they needn't be so wide.
 These are ordinary lookups, a few hundred on a busy day and none
when you race for nothing, and they stop as soon as the registry says it had enough.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import statistics
import time
from bisect import bisect_right
from datetime import datetime, timedelta, timezone

from .clock import utcnow
from .db import now_iso, parse_dt
from .lifecycle import Stage
from .droptimes import QUICK
from .rdap import RateLimited

log = logging.getLogger("dropcatch.follow")

EVERY = 10.0        # seconds between two questions
MOST = 300          # questions a day
BEFORE, AFTER = 300, 45  # follow from this long before a name of yours should drop until this long after
REACH = 150         # seconds the run can be early or late
SPREAD = 0.03       # how much of the time since the start it may be off before anything is known
DRIFT = 0.6         # and how fast it wanders off again (square seconds a second)
AHEAD = 0.4         # the same for a moment still to come: with it, about 95% of 137 names on four real days fell inside
FRESH, SHOWN = 15.0, 7.0  # seconds between two states of the lookup data, and from one until it is shown
STALE = 90          # an answer about a state older than this says nothing about now
ROUGH = 4.0         # seconds: names aren't deleted exactly in the order of the file
ODD = 0.04          # answers that don't fit: a name renewed at the last moment, an old answer
STEP = 25           # one name of so many is kept: about two for each second
OLD = 60            # seconds after which the last answer no longer says enough
LEAST = 10.0        # a window is never made narrower than this, on either side
CHECKED, BACK = 120, 15.0  # names looked up after a run, and how long before the drop the app's idea of it counts
AT_ONCE = 60        # seconds: names taken later than this after the told moment were free for a while, which says nothing
RUNS, NEEDED = 5, 40  # the width goes by this many runs, and at least so many names
INSIDE = 0.95       # share of names that should drop inside their window
SCALE = (0.8, 2.0)  # how far the width may move from what was measured in December 2026
STOP = 1800         # seconds of silence after the registry said it had enough


def _below(x: float) -> float:
    """The share of a normal distribution below x."""
    return 0.5 * (1 + math.erf(x / 1.41421356))


class Late:
    """How many seconds the run is behind the plan (or ahead of it, below zero): a chance for each whole second."""

    def __init__(self, passed: float):
        sd = 4 + SPREAD * max(0.0, passed)
        self.p = [math.exp(-0.5 * (s / sd) ** 2) for s in range(-REACH, REACH + 1)]
        self._even()

    def _even(self) -> None:
        total = sum(self.p) or 1.0
        self.p = [x / total for x in self.p]

    def wait(self, seconds: float) -> None:
        """Time went by: it may have drifted."""
        var = min(DRIFT * seconds, 400.0)
        n = max(1, math.ceil(var / 0.6))  # small steps to the next second, and as many as that takes
        k, p = var / n / 2, self.p
        for _ in range(n):
            p = [(1 - 2 * k) * x + k * (p[max(0, i - 1)] + p[min(len(p) - 1, i + 1)]) for i, x in enumerate(p)]
        self.p = p

    def gone(self, late: float, yes: bool) -> None:
        """A name planned `late` seconds ago is deleted (or isn't yet)."""
        for i, x in enumerate(self.p):
            y = ODD + (1 - 2 * ODD) * _below((late - (i - REACH)) / ROUGH)
            self.p[i] = x * (y if yes else 1 - y)
        self._even()

    def told(self) -> tuple[float, float]:
        """(seconds late, how sure: the standard deviation)."""
        mean = sum((i - REACH) * x for i, x in enumerate(self.p))
        return mean, math.sqrt(max(0.0, sum((i - REACH - mean) ** 2 * x for i, x in enumerate(self.p))))


class Follower:
    def __init__(self, db, times, rdap):
        self.db, self.times, self.rdap = db, times, rdap
        self.late: Late | None = None
        self.day, self.asked, self.version = "", 0, 0  # version: counts the answers, for those who follow along
        self.at = -1e9          # when the last answer came
        self.quiet = 0.0
        self.names: list[str] = []
        self._of: tuple = ()
        self.scale = self.learned()  # how much wider or narrower the windows are than usual
        self._tried = -1e9
        self._state: datetime | None = None  # the newest state of the lookup data an answer spoke of

    def on(self) -> bool:
        return self.times.on() and bool(self.db.setting("droptimes").get("live", True))

    def soon(self) -> list[tuple[str, datetime]]:
        """The names raced for in today's run, with their planned moments."""
        day = utcnow().date().isoformat()
        rows = self.db.q("SELECT DISTINCT p.domain, p.place FROM drop_places p JOIN schedules s ON s.domain=p.domain "
                         "WHERE p.day=? AND s.status IN ('queued','armed','running')", (day,))
        return [(r["domain"], self.times.moment(day, r["place"])) for r in rows]

    def due(self) -> bool:
        """Is one of them near?"""
        now, late = utcnow(), self.told()[0] if self.told() else 0.0
        return any(at + timedelta(seconds=late - BEFORE) <= now <= at + timedelta(seconds=late + AFTER) for _, at in self.soon())

    def told(self, day: str | None = None) -> tuple[float, float] | None:
        """(seconds late, how sure), or None when the run isn't followed right now."""
        if self.late is None or time.monotonic() - self.at > OLD or day and day != self.day:
            return None
        return self.late.told()

    def room(self, sure: float, ahead: float) -> float:
        """Seconds to either side of the told moment: more for one that is further off, as the run drifts until then."""
        return max(LEAST, self.scale * 3 * math.sqrt(sure ** 2 + AHEAD * max(0.0, ahead)))

    def _read(self, day: str) -> list[str]:
        return [n for n, d, p in self.times._lines() if d == day and p % STEP == 0]

    async def prepare(self) -> bool:
        """The names that can be asked about today."""
        day, file = utcnow().date().isoformat(), self.times.file
        if not file or not file.exists():
            return False
        state = (day, file.stat().st_mtime)
        if state != self._of:
            self.names, self._of = await asyncio.to_thread(self._read, day), state
        if day != self.day:
            self.day, self.asked, self.late = day, 0, None
        return bool(self.names)

    def as_of(self, now: datetime) -> datetime:
        """The moment that answers given now speak of."""
        if self._state is None:
            return now - timedelta(seconds=SHOWN + FRESH / 2)
        return self._state + timedelta(seconds=FRESH * math.floor(((now - self._state).total_seconds() - SHOWN) / FRESH))

    async def ask(self) -> bool | None:
        """One question. True or False: that name is deleted or not. None: the answer says nothing."""
        start = datetime.fromisoformat(self.day).replace(hour=self.times.moment(self.day, 0).hour, tzinfo=timezone.utc)
        passed = (self.as_of(utcnow()) - start).total_seconds()
        now = time.monotonic()
        if self.late is None:
            self.late = Late(passed)
        elif self.at > 0:
            self.late.wait(now - self.at)
        self.at = max(self.at, now - OLD - 1) if self.at < now - OLD else self.at
        pace = self.times.pace()[0]
        n = round((passed - self.late.told()[0]) / pace / STEP) - 1  # its place in self.names
        if not 0 <= n < len(self.names):
            return None
        plan, self.asked = (n + 1) * STEP * pace, self.asked + 1
        try:
            st = await self.rdap.lookup(self.names[n])
        except RateLimited:
            self.quiet = time.monotonic() + STOP
            log.info("the registry had enough questions: the run is no longer followed")
            return None
        except Exception:  # noqa: BLE001 - one answer less
            return None
        if at := parse_dt(next((e.get("eventDate") for e in (st.raw or {}).get("events", []) if "last update" in str(e.get("eventAction"))), None)):
            if self.names[n].endswith(".com"):  # .net may be written at other moments
                self._state = at
        if st.stage is Stage.AVAILABLE:
            yes, passed = True, (self.as_of(utcnow()) - start).total_seconds()
        elif st.stage is Stage.PENDING_DELETE:
            state = at or self.as_of(utcnow())
            if (utcnow() - state).total_seconds() > STALE:
                return None
            yes, passed = False, (state - start).total_seconds()
        elif st.registered and st.registered >= start:
            yes, passed = True, (st.registered - start).total_seconds()  # someone was at once there: it was free by then
        else:
            return None
        self.late.gone(passed - plan, yes)
        self.at, self.version = time.monotonic(), self.version + 1
        with self.db.quick():
            self.db.x("INSERT INTO run_told(day, after, late, sure, pace) VALUES (?,?,?,?,?)",
                      (self.day, round((utcnow() - start).total_seconds(), 1), *(round(v, 2) for v in self.late.told()), pace))
        return yes

    # ---------------------------------------------------------------- was it right?
    def learned(self) -> float:
        """How much wider than usual the windows must be, going by the last runs."""
        off = sorted(x for r in self.db.q("SELECT off FROM run_checks WHERE names > 0 ORDER BY day DESC LIMIT ?", (RUNS,)) for x in json.loads(r["off"]))
        return round(min(SCALE[1], max(SCALE[0], off[min(len(off) - 1, int(INSIDE * len(off)))])), 2) if len(off) >= NEEDED else 1.0

    def unchecked(self) -> str | None:
        """The last day that was followed, once its run is over, when it hasn't been checked."""
        r = self.db.one("SELECT day FROM run_told WHERE day NOT IN (SELECT day FROM run_checks) ORDER BY day DESC LIMIT 1")
        now = utcnow()
        return r["day"] if r and (r["day"] < now.date().isoformat() or now.hour >= 14) else None

    @staticmethod
    def _then(told: list[dict], after: float) -> dict | None:
        """What the app thought at that moment, or None when it wasn't following."""
        n = bisect_right(told, after, key=lambda r: r["after"]) - 1
        return told[n] if n >= 0 and after - told[n]["after"] <= OLD else None

    def _some(self, day: str, told: list[dict]) -> list[tuple[str, int]]:
        """Short names, the kind that is taken at once, that dropped while the app was following."""
        got = [(n, p) for n, d, p in self.times._lines() if d == day and QUICK.fullmatch(n)
               and (t := self._then(told, p * told[0]["pace"])) and self._then(told, p * t["pace"] + t["late"] - BACK)]
        return [got[i * len(got) // CHECKED] for i in range(CHECKED)] if len(got) > CHECKED else got

    async def check(self, day: str) -> dict | None:
        """Compare what the app thought during a run with when names were really taken. None: the registry didn't answer."""
        told = self.db.q("SELECT * FROM run_told WHERE day=? ORDER BY after", (day,))
        names = await asyncio.to_thread(self._some, day, told) if self.times.file and self.times.file.exists() else []
        start = self.times.moment(day, 0)
        seen, sem, answered, full = [], asyncio.Semaphore(3), 0, False

        async def one(name: str, place: int) -> None:
            nonlocal answered, full
            async with sem:
                if full:
                    return
                try:
                    st = await self.rdap.lookup(name)
                except RateLimited:
                    full = True
                    return
                except Exception:  # noqa: BLE001 - one name less
                    return
            answered += 1
            if st.registered and st.registered >= start:
                real = (st.registered - start).total_seconds()
                if t := self._then(told, real - BACK):
                    e, wide = real - place * t["pace"] - t["late"], max(LEAST, 3 * math.sqrt(t["sure"] ** 2 + AHEAD * BACK))
                    if -REACH <= e <= AT_ONCE:
                        seen.append((e, wide))
        await asyncio.gather(*(one(n, p) for n, p in names))
        if names and answered < len(names) / 2:
            return None
        was = self.scale
        row = {"day": day, "names": len(seen), "inside": sum(abs(e) <= max(LEAST, was * w) for e, w in seen),
               "median": round(statistics.median(abs(e) for e, _ in seen), 1) if seen else None,
               "width": round(2 * statistics.median(max(LEAST, was * w) for _, w in seen)) if seen else None}
        self.db.x("INSERT OR REPLACE INTO run_checks(day, names, inside, median, width, off, at) VALUES (?,?,?,?,?,?,?)",
                  (*row.values(), json.dumps([round(abs(e) / w, 3) for e, w in seen]), now_iso()))
        self.db.x("DELETE FROM run_told WHERE day < ?", ((utcnow() - timedelta(days=14)).date().isoformat(),))
        self.scale = self.learned()
        return row

    def state(self) -> dict:
        return {"checks": self.db.q("SELECT day, names, inside, median, width FROM run_checks WHERE names > 0 ORDER BY day DESC LIMIT 7"), "scale": self.scale}

    async def loop(self) -> None:
        while True:
            pause = 15.0
            try:
                if self.on() and time.monotonic() > self.quiet and self.due() and await self.prepare() and self.asked < MOST:
                    await self.ask()
                    pause = EVERY
                elif self.on() and time.monotonic() > max(self.quiet, self._tried + 3600) and (day := self.unchecked()):
                    self._tried = time.monotonic()
                    await self.check(day)
            except Exception:  # noqa: BLE001 - the windows then go by the plan
                log.exception("the run couldn't be followed")
            await asyncio.sleep(pause)
