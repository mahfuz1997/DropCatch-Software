"""When exactly a name drops, so requests go out when they can win.

Verisign deletes a day's .com and .net names one after another from 12:00:00 UTC, in the order of the drop file that
NameBio publishes. Measured on three runs in December 2026 (139 names re-registered the second they were freed), the
pace was steady through a run, 23.6 to 24.9 milliseconds a name: a name's place in the file gives its moment to within a
minute or two of a run that lasts about 43. After each run the app looks up a sample of that day's names and learns
the pace anew. For other extensions it goes by the times at which names you raced for were taken.
"""
from __future__ import annotations

import asyncio
import gzip
import logging
import os
import re
import statistics
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .aside import politely
from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .namebio import DROP_ORDER_URL
from .shelf import Shelf

log = logging.getLogger("dropcatch.droptimes")

PACE = 0.0244            # seconds a name, until the app has measured a run itself
SANE = (0.012, 0.08)     # a measured pace outside this means the run didn't work as expected
HEAD = b"DOMAIN:EXPIRES_DATE"
SAMPLE, ENOUGH = 160, 8  # names looked up after a run, and how many must show the pace
OTHER_ENOUGH = 8         # other extensions: names seen taken before their times are used
RUN_HOUR = 12
QUICK = re.compile(r"[a-z]{3,7}\.(?:com|net)")  # short names are the ones someone takes at once


def is_order(raw: bytes) -> bool:
    return raw.lstrip(b"\xef\xbb\xbf").startswith(HEAD)


def pace_of(seen: list[tuple[int, float]]) -> tuple[float, int] | None:
    """(seconds a name, how many names agree) from (place, seconds after 12:00 it was registered).

    Nobody can register a name before it is freed, so the fastest ones show the pace; names taken later say nothing."""
    ratios = sorted(s / p for p, s in seen if p > 20_000 and s > 0)
    ratios = [r for r in ratios if SANE[0] <= r <= SANE[1]]
    if len(ratios) < ENOUGH:
        return None
    first = ratios[len(ratios) // 20]
    same = [r for r in ratios if first * 0.98 <= r <= first * 1.05]
    return (statistics.median(same), len(same)) if len(same) >= ENOUGH else None


class DropTimes:
    def __init__(self, db: DB, rdap):
        self.db, self.rdap = db, rdap
        self.file = None if db.path == ":memory:" else Path(db.path).resolve().parent / "drop-order.txt.gz"
        self.busy = lambda: False  # set by the app: the daily list is about to bring the same file
        self.live = None  # set by the app: how early or late today's run is (follow.py)
        self._scanned: tuple = ()
        self._tried = 0.0
        self._other: dict[str, tuple[float, list[int]]] = {}

    def on(self) -> bool:
        return bool(self.db.setting("droptimes").get("focus"))

    # ---------------------------------------------------------------- the drop file
    def keep(self, raw: bytes) -> None:
        """Keep the newest drop file beside the database: names you add later are found in it too."""
        if not self.file or not is_order(raw):
            return
        tmp = self.file.with_suffix(".tmp")
        with gzip.open(tmp, "wb", compresslevel=4) as f:
            f.write(raw)
        os.replace(tmp, self.file)

    def _lines(self):
        """(name, day, place in that day's run) for the whole file."""
        count: dict[str, int] = {}
        with gzip.open(self.file, "rt", encoding="utf-8-sig", errors="replace") as f:
            next(f, None)
            for line in politely(f, 1000):
                name, _, day = line.strip().rpartition(":")
                if name:
                    count[day] = count.get(day, 0) + 1
                    yield name.lower(), day, count[day]

    def _find(self, want: set[str]) -> list[tuple[str, str, int]]:
        return [x for x in self._lines() if x[0] in want]

    def wanted(self) -> set[str]:
        """The .com and .net names about to be raced for whose place isn't known."""
        today = utcnow().date().isoformat()
        rows = self.db.q(
            "SELECT domain FROM (SELECT domain FROM watches WHERE status='pending_delete' UNION SELECT domain FROM schedules "
            "WHERE status IN ('queued','armed','running','paused')) WHERE (domain LIKE '%.com' OR domain LIKE '%.net') "
            "AND domain NOT IN (SELECT domain FROM drop_places WHERE day >= ?)", (today,))
        return {r["domain"] for r in rows}

    async def fetch(self) -> None:
        """Download the drop file again if it is a day old and no other part of the app is about to."""
        if not self.file:
            return
        old = not self.file.exists() or time.time() - self.file.stat().st_mtime > 20 * 3600
        if old and not self.busy() and (not self._tried or time.monotonic() - self._tried > 3600):
            self._tried = time.monotonic()
            try:
                async with Shelf.of(self.db).file(DROP_ORDER_URL) as path:
                    await asyncio.to_thread(lambda: self.keep(path.read_bytes()))
            except Exception as e:  # noqa: BLE001 - the windows then run at full speed all the way
                log.warning("the drop order couldn't be downloaded: %s", e)

    async def place(self) -> int:
        """Find the places of the names you want. Reads the file only when either has changed."""
        want = self.wanted()
        if not want or not self.file:
            return 0
        await self.fetch()
        if not self.file.exists():
            return 0
        state = (self.file.stat().st_mtime, frozenset(want))
        if state == self._scanned:
            return 0
        found = await asyncio.to_thread(self._find, want)
        self._scanned = state
        self.db.many("INSERT INTO drop_places(domain, day, place) VALUES (?,?,?) ON CONFLICT(domain) DO UPDATE SET day=excluded.day, place=excluded.place", found)
        self.db.x("DELETE FROM drop_places WHERE day < ?", ((utcnow() - timedelta(days=30)).date().isoformat(),))
        return len(found)

    # ---------------------------------------------------------------- exact moments from the drop lists
    def note(self, at: dict[str, str], keep: set[str]) -> int:
        """Remember when names of other extensions drop: those on your list and those you race for."""
        mine = {r["domain"] for r in self.db.q("SELECT domain FROM watches UNION SELECT domain FROM schedules WHERE status IN "
                                               "('queued','armed','running','paused')")}
        rows = [(d, t) for d, t in at.items() if d in keep or d in mine]
        self.db.many("INSERT INTO drop_moments(domain, at) VALUES (?,?) ON CONFLICT(domain) DO UPDATE SET at=excluded.at", rows)
        with self.db.quick():
            self.db.x("DELETE FROM drop_moments WHERE at < ?", ((utcnow() - timedelta(days=30)).isoformat(),))
        return len(rows)

    def exact(self, domain: str) -> datetime | None:
        r = self.db.one("SELECT at FROM drop_moments WHERE domain=?", (domain,))
        at = parse_dt(r["at"]) if r else None
        return at if at and at > utcnow() - timedelta(hours=12) else None

    # ---------------------------------------------------------------- learning
    def pace(self) -> tuple[float, int]:
        """(seconds a name, on how many runs that rests)."""
        got = [r["pace"] for r in self.db.q("SELECT pace FROM drop_pace WHERE pace IS NOT NULL ORDER BY day DESC LIMIT 7")]
        return (statistics.median(got), len(got)) if got else (PACE, 0)

    def due(self) -> str | None:
        """The day whose run can be learned from: the last one that is over and hasn't been."""
        now = utcnow()
        if not self.on() or not self.file or not self.file.exists():
            return None
        day = (now - timedelta(days=0 if now.hour >= RUN_HOUR + 2 else 1)).date().isoformat()
        return None if self.db.one("SELECT 1 FROM drop_pace WHERE day=?", (day,)) else day

    def _sample(self, day: str) -> list[tuple[str, int]]:
        rows = [(n, p) for n, d, p in self._lines() if d == day and p > 20_000 and QUICK.fullmatch(n)]
        return [rows[i * len(rows) // SAMPLE] for i in range(SAMPLE)] if len(rows) > SAMPLE else rows

    async def learn(self, day: str) -> tuple[float, int] | None:
        names = await asyncio.to_thread(self._sample, day)
        start = datetime.fromisoformat(day).replace(hour=RUN_HOUR, tzinfo=timezone.utc)
        seen, sem, answered = [], asyncio.Semaphore(3), 0

        async def one(name, place):
            nonlocal answered
            async with sem:
                try:
                    st = await self.rdap.lookup_any(name)
                except Exception:  # noqa: BLE001 - one name less
                    return
                answered += 1
                if st.registered and st.registered.date() == start.date():
                    seen.append((place, (st.registered - start).total_seconds()))
        await asyncio.gather(*(one(n, p) for n, p in names))
        if names and answered < len(names) / 2:
            return None  # the registry wasn't answering: again later
        got = pace_of(seen)
        self.db.x("INSERT OR REPLACE INTO drop_pace(day, pace, names, at) VALUES (?,?,?,?)",
                  (day, got[0] if got else None, got[1] if got else len(seen), now_iso()))
        return got

    def _times(self, tld: str) -> list[int]:
        """Seconds of the day at which names with this extension were taken while you were racing for them."""
        at, rows = self._other.get(tld, (0.0, []))
        if not at or time.monotonic() - at > 600:
            rows = []
            for r in self.db.q("SELECT registered_at FROM outcomes WHERE reason='lost' AND result='taken' AND gap BETWEEN -7200 "
                               "AND 7200 AND domain LIKE ? ORDER BY added_at DESC LIMIT 60", (f"%.{tld}",)):
                t = parse_dt(r["registered_at"])
                rows.append(t.hour * 3600 + t.minute * 60 + t.second)
            rows.sort()
            self._other[tld] = (time.monotonic(), rows)
        return rows

    # ---------------------------------------------------------------- the answer
    def moment(self, day: str, place: int) -> datetime:
        """When number `place` of a day's .com/.net run is deleted."""
        return datetime.fromisoformat(day).replace(hour=RUN_HOUR, tzinfo=timezone.utc) + timedelta(seconds=place * self.pace()[0])

    def expect(self, domain: str, start: datetime, end: datetime) -> dict | None:
        """When a name should drop inside a window: {"from", "at", "to", "how"}, or None when it can't be told."""
        if not self.on():
            return None
        tld = domain.rpartition(".")[2]
        if tld in ("com", "net"):
            r = self.db.one("SELECT day, place FROM drop_places WHERE domain=?", (domain,))
            if not r:
                return None
            pace, runs = self.pace()
            after = r["place"] * pace
            at = datetime.fromisoformat(r["day"]).replace(hour=RUN_HOUR, tzinfo=timezone.utc) + timedelta(seconds=after)
            room = timedelta(seconds=25 + 0.06 * after)
            how = f"number {r['place']:,} in that day's run" + (f", pace measured on {runs} run{'s' * (runs > 1)}" if runs else "")
            if self.live and (told := self.live.told(r["day"])):
                at += timedelta(seconds=told[0])
                room = min(room, timedelta(seconds=self.live.room(told[1], (at - utcnow()).total_seconds())))
                how += f"; today's run is {abs(told[0]):.0f} seconds {'late' if told[0] > 0 else 'early'}, seen as it goes"
        elif (exact := self.exact(domain)) and start <= exact <= end:
            # the list gives the minute
            return {"from": exact - timedelta(seconds=30), "at": exact + timedelta(seconds=30), "to": exact + timedelta(seconds=180),
                    "how": "by PendingDelete.net's list, to the minute"}
        else:
            times = self._times(tld)
            if len(times) < OTHER_ENOUGH:
                return None
            low, mid, high = (times[round(q * (len(times) - 1))] for q in (0.1, 0.5, 0.9))
            if high - low > 3 * 3600:
                return None  # taken at all hours: no pattern
            day = start.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            at = day + timedelta(seconds=mid)
            room = timedelta(seconds=120 + max(high - mid, mid - low))
            how = f"when {len(times)} .{tld} names you raced for were taken"
        if at + room <= start or at - room >= end:
            return None  # the window is for something else: don't slow it down
        return {"from": at - room, "at": at, "to": at + room, "how": how}

    def state(self) -> dict:
        pace, runs = self.pace()
        last = self.db.one("SELECT day, pace, names FROM drop_pace ORDER BY day DESC LIMIT 1")
        return {"pace_ms": round(pace * 1000, 2), "runs": runs, "last": last}

    async def loop(self) -> None:
        tried = 0.0
        while True:
            try:
                if self.on():
                    await self.place()
                    day = self.due()
                    if day and (not tried or time.monotonic() - tried > 3600):
                        tried = time.monotonic()
                        await self.learn(day)
            except Exception:  # noqa: BLE001
                log.exception("drop times loop failed")
            await asyncio.sleep(60)
