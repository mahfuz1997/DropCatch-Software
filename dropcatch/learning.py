"""Daily learning: the scoring checks itself against what really happened and corrects its weights, a little each day.

Every day the app
1. notes a sample of the .com and .net names in that day's deletion run, with their scores (the best ones and a random
   part of the rest);
2. a day later asks the registry which of them somebody registered within 24 hours;
3. takes a sample of GoDaddy's expired auctions that end soon: which had bids?
4. works out which parameters were trusted too much or too little, and moves their weights a small step
   (scoring/learn.py). The change is kept only if it ranks the newest days better, days it did not learn from, in the
   drops and in the auctions alike. Names from the sales reports you paste join in as a third group, from sources you
   allowed it to learn from (salesreport.py).

All of it is counting on this computer; no AI service is asked anything. Weights you set yourself are never touched, nor
are the trademark, adult and other risk warnings. Every change is listed and can be undone.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import feeds
from .clock import utcnow
from .db import DB, now_iso
from .lifecycle import Stage
from .scoring import FACTORS, learn
from .scoring.bulk import POOL, workers
from .scoring.factors import RULES, default_weight
from .shelf import Shelf

log = logging.getLogger("dropcatch.learning")

DAYS = 5            # days of drops and of auctions needed before the first change
WINDOW = 14         # days looked back on
KEEP_DAYS = 45
DRAW, BEST, REST = 5000, 400, 800   # names scored from a run; of those, how many of the best and of the others are followed
BIDS, NO_BIDS = 500, 1000           # auctions noted each day
ENDS_SOON = 36 * 3600
RUN_HOUR = 12
GIVE_UP = 20        # days after which an unanswered lookup no longer matters
AUCTION_HOUR = 14   # UTC: most of the day's auctions are near their end
HOLD_DAYS = 7       # after an undo, how long before it tries again


def _day(d: datetime) -> str:
    return d.date().isoformat()


class Learning:
    def __init__(self, db: DB, scores, rdap, times, busy=lambda: False, url: str = feeds.GODADDY_URL):
        self.db, self.scores, self.rdap, self.times, self.busy, self.url = db, scores, rdap, times, busy, url
        self.doing = ""      # what it is busy with, for the page
        self.sold = None     # (day) -> [(name, day)] sold since then, from the sales reports it may learn from (salesreport.py)
        self.lock = asyncio.Lock()
        self._failed: dict[str, float] = {}
        old = self._learned()
        if old.get("rules", 1) != RULES:  # an update improved the rules: what was learned corrected the old ones
            self.db.set_setting("learned", {"weights": {}, "rules": RULES})
            if old["weights"]:
                self.db.x("UPDATE learn_log SET undone=1 WHERE what='changed'")
                self._note("update", old["weights"], {})

    # ---------------------------------------------------------------- settings
    def on(self) -> bool:
        return bool(self.db.setting("learning").get("enabled"))

    def enable(self, on: bool) -> None:
        self.db.set_setting("learning", {**self.db.setting("learning"), "enabled": bool(on)})

    def _learned(self) -> dict:
        return self.db.setting("learned")

    def _wait(self, what: str, minutes: int = 60) -> bool:
        """Has this step failed within the last hour?"""
        t = self._failed.get(what)
        return t is not None and time.monotonic() - t < minutes * 60

    def _add(self, rows: list[tuple]) -> None:
        self.db.many("INSERT OR IGNORE INTO learn_names(domain, day, source, score, state) VALUES (?,?,?,?,?)", rows)

    # ---------------------------------------------------------------- 1. names of today's run
    def _draw(self, day: str) -> list[tuple[str, int]]:
        names = [n for n, d, _ in self.times._lines() if d == day]
        if len(names) < 1000:
            return []
        part = random.sample(names, min(DRAW, len(names)))
        rows = self.scores.score_bulk(part, save=False, keep=None)["rows"]  # best first
        best, rest = rows[:BEST], rows[BEST:]
        return [(r["domain"], r["score"]) for r in best + random.sample(rest, min(REST, len(rest)))]

    async def sample(self) -> int:
        day = _day(utcnow())
        if self.db.one("SELECT 1 FROM learn_names WHERE source='drops' AND day=? LIMIT 1", (day,)) or self._wait("sample"):
            return 0
        self._failed["sample"] = time.monotonic()
        await self.times.fetch()
        if not self.times.file or not self.times.file.exists():
            return 0
        self.doing = "choosing names from today's drops"
        rows = await asyncio.to_thread(self._draw, day)
        await asyncio.to_thread(self._add, [(d, day, "drops", s, "waiting") for d, s in rows])
        return len(rows)

    # ---------------------------------------------------------------- 2. what became of them
    async def outcomes(self) -> int:
        now = utcnow()
        over = _day(now - timedelta(hours=RUN_HOUR + 24))  # runs on this day or before were at least 24 hours ago
        rows = self.db.q("SELECT domain, day FROM learn_names WHERE source='drops' AND state='waiting' AND day<=? ORDER BY day DESC",
                         (over,))
        if not rows or self._wait("outcomes", 30):
            return 0
        self.doing = "asking the registry which names were caught"
        sem, done, failed = asyncio.Semaphore(4), 0, 0

        async def one(r):
            nonlocal done, failed
            async with sem:
                while self.busy():  # a race comes first
                    await asyncio.sleep(5)
                if failed > 40 and failed > done:
                    return
                try:
                    st = await self.rdap.lookup(r["domain"])
                except Exception:  # noqa: BLE001 - asked again in half an hour
                    failed += 1
                    return
            run = datetime.fromisoformat(r["day"]).replace(hour=RUN_HOUR, tzinfo=timezone.utc)
            state = "free"
            if st.registered:
                state = "kept" if st.registered < run else "caught" if st.registered <= run + timedelta(hours=24) else "free"
            elif st.stage is Stage.UNKNOWN:
                failed += 1
                return
            elif st.stage is not Stage.AVAILABLE:
                state = "kept"  # not deleted after all
            with self.db.quick(True):
                self.db.x("UPDATE learn_names SET state=? WHERE domain=? AND day=? AND source='drops'", (state, r["domain"], r["day"]))
            done += 1
        await asyncio.gather(*(one(r) for r in rows))
        if failed:
            self._failed["outcomes"] = time.monotonic()
        with self.db.quick():
            self.db.x("DELETE FROM learn_names WHERE state='waiting' AND day<?", (_day(now - timedelta(days=GIVE_UP)),))
            self.db.x("DELETE FROM learn_names WHERE day<?", (_day(now - timedelta(days=KEEP_DAYS)),))
        return done

    # ---------------------------------------------------------------- 3. auctions
    def _auctions(self, path: str) -> list[tuple[str, str]]:
        """A fair draw of the .com and .net auctions about to end: (name, caught or free), where caught means it has bids."""
        now, rng = utcnow().timestamp(), random.Random()
        got: dict[str, list] = {"caught": [], "free": []}
        seen: Counter = Counter()
        size = {"caught": BIDS, "free": NO_BIDS}
        for r in feeds.read_records(path):
            if r.get("auctionType") != "Bid" or not r["domainName"].endswith((".com", ".net")):
                continue
            try:
                left = datetime.fromisoformat(str(r.get("auctionEndTime")).replace("Z", "+00:00")).timestamp() - now
            except ValueError:
                continue
            if not 0 < left <= ENDS_SOON:
                continue
            k = "caught" if feeds._num(r.get("numberOfBids")) > 0 else "free"
            seen[k] += 1
            if len(got[k]) < size[k]:
                got[k].append(r["domainName"])
            else:
                at = rng.randrange(seen[k])
                if at < size[k]:
                    got[k][at] = r["domainName"]
        return [(d, k) for k, v in got.items() for d in v]

    async def auctions(self) -> int:
        now = utcnow()
        if (now.hour < AUCTION_HOUR or self._wait("auctions")
                or self.db.one("SELECT 1 FROM learn_names WHERE source='bids' AND day=? LIMIT 1", (_day(now),))):
            return 0
        self._failed["auctions"] = time.monotonic()
        self.doing = "reading today's auction bids"
        async with Shelf.of(self.db).file(self.url) as path:
            found = await asyncio.to_thread(self._auctions, str(path))
        if sum(k == "caught" for _, k in found) < 30:
            return 0  # not a normal day's file
        score = {r["domain"]: r["score"] for r in (await asyncio.to_thread(
            lambda: self.scores.score_bulk([d for d, _ in found], save=False, keep=None)))["rows"]}
        await asyncio.to_thread(self._add, [(d, _day(now), "bids", score[d], k) for d, k in found if d in score])
        return len(found)

    # ---------------------------------------------------------------- 4. the lesson
    def days(self, source: str) -> list[str]:
        """Finished days: every name but a few has its answer."""
        since = _day(utcnow() - timedelta(days=WINDOW + 2))
        return [r["day"] for r in self.db.q(
            "SELECT day FROM learn_names WHERE source=? AND day>=? GROUP BY day "
            "HAVING SUM(state='waiting') <= COUNT(*) * 0.1 ORDER BY day", (source, since))][-WINDOW:]

    def ready(self) -> bool:
        return all(len(self.days(s)) >= DAYS for s in ("drops", "bids"))

    def _rows(self) -> tuple[list, list]:
        """(names to learn from, names to prove it on): the newest third of each source's days is only for the proof."""
        old, new = [], []
        for src in ("drops", "bids"):
            days = self.days(src)
            cut = days[-max(1, len(days) // 3)]
            for r in self.db.q("SELECT domain, day, state FROM learn_names WHERE source=? AND state IN ('caught','free') AND day>=? "
                               "ORDER BY day, domain", (src, days[0])):
                (new if r["day"] >= cut else old).append((r["domain"], int(r["state"] == "caught"), src))
        self._add_sold(old, new)
        return old, new

    def _add_sold(self, old: list, new: list) -> None:
        """Names that were sold, against dropped names nobody wanted, once there are enough days with a sales report."""
        sold = self.sold(_day(utcnow() - timedelta(days=WINDOW + 2))) if self.sold else []
        days = sorted({day for _, day in sold})
        if len(days) < DAYS:
            return
        cut = days[-max(1, len(days) // 3)]
        for rows, names in ((old, {d for d, day in sold if day < cut}), (new, {d for d, day in sold if day >= cut})):
            free = sorted({d for d, caught, src in rows if src == "drops" and not caught} - names)
            rows += [(d, 1, "sales") for d in sorted(names)]
            rows += [(d, 0, "sales") for d in random.Random(1).sample(free, min(len(free), 2 * len(names)))]

    def _study(self, *args) -> dict:
        if workers() == 1:
            return learn.study(*args)
        pool = POOL.open(workers())  # in a worker process of low priority: the window and the races don't feel it
        broken = True
        try:
            res = pool.submit(learn.study, *args).result()
            broken = False
            return res
        finally:
            POOL.done(pool, broken)

    async def study(self) -> dict | None:
        """One lesson a day, once there are enough days and something new to learn from."""
        today = _day(utcnow())
        if not self.ready() or self._wait("study"):
            return None
        newest = max(self.days("drops")[-1], self.days("bids")[-1])
        learned = self._learned()
        if (self.db.one("SELECT 1 FROM learn_log WHERE day=? AND what IN ('changed','same')", (today,))
                or learned.get("until", "") > today or learned.get("newest", "") >= newest):
            return None
        self._failed["study"] = time.monotonic()
        self.doing = "working out what to change"
        own, enabled = self.scores.own_weights()
        old, new = self._rows()
        res = await asyncio.to_thread(self._study, old, new, own, enabled, learned["weights"], self.scores.sales(), default_weight)
        self._failed.pop("study", None)
        if not self.on():
            return None  # switched off meanwhile
        before = learned["weights"]
        self.db.set_setting("learned", {**learned, "weights": res["weights"], "newest": newest})
        self._note("changed" if res["kept"] else "same", before, res["weights"], res)
        return res

    def _note(self, what: str, before: dict, after: dict, res: dict | None = None) -> None:
        moved = {i: [before.get(i, 1.0), after.get(i, 1.0)] for i in before.keys() | after.keys() if before.get(i, 1.0) != after.get(i, 1.0)}
        res = {k: v for k, v in (res or {}).items() if k != "weights"}
        self.db.x("INSERT INTO learn_log(day, at, what, moved, before, result) VALUES (?,?,?,?,?,?)",
                  (_day(utcnow()), now_iso(), what, json.dumps(moved), json.dumps(before), json.dumps(res)))

    # ---------------------------------------------------------------- what you can do
    def undo(self) -> bool:
        """Take back the last change, and leave the weights alone for a week."""
        r = self.db.one("SELECT id, before FROM learn_log WHERE what='changed' AND undone=0 ORDER BY id DESC LIMIT 1")
        if not r:
            return False
        now, back = self._learned(), json.loads(r["before"])
        self.db.x("UPDATE learn_log SET undone=1 WHERE id=?", (r["id"],))
        self.db.set_setting("learned", {**now, "weights": back, "until": _day(utcnow() + timedelta(days=HOLD_DAYS))})
        self._note("undone", now["weights"], back)
        return True

    def forget(self) -> None:
        """Back to the weights the app came with. The names already followed are kept, so it can learn again."""
        now = self._learned()
        self.db.x("UPDATE learn_log SET undone=1 WHERE what='changed'")
        self.db.set_setting("learned", {"weights": {}, "until": _day(utcnow() + timedelta(days=1)), "newest": "", "rules": RULES})
        self._note("reset", now["weights"], {})

    def state(self) -> dict:
        name = {f.id: f.name for f in FACTORS}
        learned = self._learned()
        own, _ = self.scores.own_weights()
        logs = []
        for r in self.db.q("SELECT id, day, at, what, moved, result, undone FROM learn_log ORDER BY id DESC LIMIT 60"):
            moved = sorted(json.loads(r["moved"]).items(), key=lambda kv: -abs(kv[1][1] - kv[1][0]))
            logs.append({**r, "undone": bool(r["undone"]), "result": json.loads(r["result"]),
                         "moved": [{"id": i, "name": name.get(i, i), "from": a, "to": b} for i, (a, b) in moved]})
        days = self.db.q("SELECT day, source, COUNT(*) names, SUM(state='waiting') waiting, SUM(state='caught') caught, "
                         "SUM(state='free') free, SUM(score>=70 AND state='caught') top_caught, "
                         "SUM(score>=70 AND state IN ('caught','free')) top FROM learn_names GROUP BY day, source ORDER BY day DESC, source DESC")
        return {"enabled": self.on(), "doing": self.doing, "need": DAYS,
                "have": {s: min(DAYS, len(self.days(s))) for s in ("drops", "bids")},
                "until": learned.get("until") if learned.get("until", "") > _day(utcnow()) else None,
                "weights": sorted(({"id": i, "name": name.get(i, i), "times": m} for i, m in learned["weights"].items()
                                   if i in name and i not in own), key=lambda x: -abs(x["times"] - 1)),
                "can_undo": any(x["what"] == "changed" and not x["undone"] for x in logs), "log": logs, "days": days[:60]}

    # ---------------------------------------------------------------- the clock
    async def tick(self) -> None:
        if self.lock.locked():
            return
        async with self.lock:
            for step in (self.sample, self.outcomes, self.auctions, self.study):
                if not self.on() or self.busy():
                    return
                try:
                    await step()
                except Exception as e:  # noqa: BLE001 - the other steps don't depend on it; tried again in an hour
                    log.warning("daily learning, %s: %s: %s", step.__name__, type(e).__name__, e)
                    self._failed[step.__name__] = time.monotonic()
                finally:
                    self.doing = ""

    async def loop(self) -> None:
        await asyncio.sleep(120)  # let the app start first
        while True:
            await self.tick()
            await asyncio.sleep(300)
