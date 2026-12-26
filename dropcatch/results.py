"""What became of the names: how each registrar does, who won the names you lost and by how much, and whether your
auto-buy minimum is right.

Every name you raced for and didn't get is looked up again an hour later: the registry gives the second it was
registered and through whom. A sample of the names the daily lists kept but nobody bought for you is looked up three
weeks later: were they registered, and are they for sale? Only public registry records are read.
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import datetime, timedelta

from .clock import utcnow
from .catchers import who
from .choice import Choice
from .db import DB, now_iso, parse_dt
from .scoring import lexicon as L

log = logging.getLogger("dropcatch.results")

LATE, REFUSED, SLOW, BEATEN = "late", "refused", "slow", "beaten"
SLOW_AFTER = 2.0       # seconds; the registry's own times are whole seconds

BANDS = ((95, 101), (90, 95), (85, 90), (80, 85), (75, 80), (0, 75))
PER_BAND = 30          # names a run recorded from each score band
TOP_BAND = 200         # ... and from 80 up, where the choice of a minimum is made
AT_DROP = 600          # seconds around the expected moment that count as "caught at the drop"
SOON = timedelta(hours=1)
LATER = timedelta(days=21)
ENOUGH = 40            # names looked up before a band's rate means anything
FOR_SALE_NS = tuple(L.PARKING_NS) + ("afternic", "sedo", "dan.com", "hugedomains", "atom.com", "squadhelp",
                                     "brandbucket", "bodis", "parkingcrew", "above.com", "undeveloped", "efty")


def band_of(score) -> int:
    return next(i for i, (lo, hi) in enumerate(BANDS) if lo <= (score or 0) < hi)


def band_name(i: int) -> str:
    lo, hi = BANDS[i]
    return f"{lo}+" if i == 0 else f"under {hi}" if i == len(BANDS) - 1 else f"{lo}-{hi - 1}"


REAL = "day > ? AND registrar NOT IN ('dryrun', '-') AND error_code != 'LIMIT'"  # requests that really went out since that day


class Results:
    def __init__(self, db: DB, rdap, scores):
        self.db, self.rdap, self.scores = db, rdap, scores
        self.times = None  # set by the app: when each name should have dropped (droptimes.py)

    # ---------------------------------------------------------------- what to look up later
    def note_skipped(self, rows: list[dict]) -> int:
        """Remember some of the names on today's list that weren't bought, evenly across the score bands."""
        have = {r["domain"] for r in self.db.q("SELECT domain FROM outcomes UNION SELECT domain FROM portfolio")}
        took: dict[int, int] = defaultdict(int)
        now = utcnow()
        new = []
        for r in rows:
            b = band_of(r.get("score"))
            if r.get("left") or took[b] >= (TOP_BAND if BANDS[b][0] >= 80 else PER_BAND) or r["domain"] in have or r.get("status") not in ("available", "pending_delete"):
                continue
            took[b] += 1
            start = max(now, parse_dt(r["drop_day"])) if r.get("drop_day") else now
            final = (start + LATER).isoformat()
            look = (start + timedelta(days=1)).isoformat() if r.get("drop_day") else final  # the day after the drop, then in three weeks
            plan = self.times.moment(r["drop_day"], r["drop_order"]) if self.times and r.get("drop_day") and r.get("drop_order") else None
            new.append((r["domain"], now.isoformat(), r.get("score"), look, final, r.get("tlds"), plan.isoformat() if plan else None))
        if new:
            self.db.many("INSERT OR IGNORE INTO outcomes(domain, added_at, score, reason, check_at, final_at, tlds, expected_at) VALUES "
                         "(?,?,?,'skipped',?,?,?,?)", new)
            self.db.saved("outcomes")
        return len(new)

    def note_lost(self) -> int:
        """Names requested in the last month without success, once the requests have stopped."""
        now = utcnow()
        lost = self.db.q(f"SELECT domain, MIN(first) first, MAX(last) last, SUM(n) tries, SUM((status='caught') * n) won FROM requests WHERE {REAL} "
                         "GROUP BY domain HAVING won = 0 AND last < ?", ((now - timedelta(days=30)).date().isoformat(), (now - timedelta(minutes=20)).isoformat()))
        known = {r["domain"] for r in self.db.q("SELECT domain FROM outcomes WHERE reason='lost'")}
        new = [r for r in lost if r["domain"] not in known]
        score = {r["domain"]: r["score"] for r in self.db.among("SELECT domain, score FROM domain_scores WHERE domain IN", [r["domain"] for r in new])}
        if new:
            self.db.many("INSERT INTO outcomes(domain, added_at, score, reason, tries, check_at) VALUES (?,?,?,'lost',?,?) "
                         "ON CONFLICT(domain) DO UPDATE SET added_at=excluded.added_at, reason='lost', tries=excluded.tries, "
                         "check_at=excluded.check_at, checks=0, result=NULL",
                         [(r["domain"], r["first"], score.get(r["domain"]), r["tries"], max(now, parse_dt(r["last"]) + SOON).isoformat()) for r in new])
            self.db.saved("outcomes")
        return len(new)

    # ---------------------------------------------------------------- looking them up
    def _gap(self, domain: str, created: datetime) -> float | None:
        """Seconds from the moment someone registered the name to our first request for it: negative when we were
        already asking. None when the registry gives only a date."""
        if (created.hour, created.minute, created.second) == (0, 0, 0):
            return None
        sent = [parse_dt(r["at"]) - timedelta(milliseconds=r["ms"] or 0) for r in self.db.q(
            "SELECT at, ms FROM attempts WHERE domain=? AND registrar NOT IN ('dryrun', '-') "
            "AND COALESCE(error_code, '') != 'LIMIT' ORDER BY id LIMIT 1", (domain,))]
        return round((sent[0] - created).total_seconds(), 2) if sent else None

    def _why(self, domain: str, created: datetime, gap: float | None) -> tuple[str | None, float | None]:
        """Why a name got away, and how many seconds after the drop our next request was sent."""
        if gap is None:
            return None, None
        if gap > 1:  # within the second counts as in time: the registry doesn't say more
            return LATE, gap
        near = self.db.q("SELECT at, ms, status FROM attempts WHERE domain=? AND at BETWEEN ? AND ? AND registrar NOT IN "
                         "('dryrun', '-') AND COALESCE(error_code, '') != 'LIMIT' ORDER BY id",
                         (domain, (created - timedelta(seconds=3)).isoformat(), (created + timedelta(minutes=2)).isoformat()))
        sent = [((parse_dt(r["at"]) - timedelta(milliseconds=r["ms"] or 0) - created).total_seconds(), r["status"]) for r in near]
        after = [s for s, _ in sent if s >= 0]
        first = round(min(after), 2) if after else None
        close = [st for s, st in sent if -1 <= s <= 5]
        if close and sum(st in ("rate_limited", "error", "timeout") for st in close) * 2 > len(close):
            return REFUSED, first
        return (SLOW if first is None or first > SLOW_AFTER else BEATEN), first

    async def look(self, row: dict) -> None:
        now, checks = utcnow(), row["checks"] + 1
        new: dict = {"checked_at": now_iso(), "checks": checks, "check_at": None}
        try:
            st = await self.rdap.lookup_any(row["domain"])
        except Exception:  # noqa: BLE001 - tomorrow, then give up; never counted
            new["check_at"] = (now + timedelta(days=1)).isoformat() if checks < 5 else None
            return self._found(row["domain"], new)
        began = parse_dt(row["added_at"]) - timedelta(days=5)
        if self.db.one("SELECT 1 FROM portfolio WHERE domain=?", (row["domain"],)):
            new["result"] = "ours"
        elif st.stage.value == "available":
            new["result"] = "free"
        elif st.registered and st.registered >= began:
            ns = " ".join(st.nameservers or []).lower()
            new.update(result="taken", registered_at=st.registered.isoformat(), registrar=st.registrar or "",
                       for_sale=int(any(p in ns for p in FOR_SALE_NS)))
            if row["reason"] == "lost":
                new["gap"] = self._gap(row["domain"], st.registered)
                new["why"], new["next_ask"] = self._why(row["domain"], st.registered, new["gap"])
                plan = self.db.one("SELECT expected_at FROM schedules WHERE domain=? AND expected_at IS NOT NULL "
                                   "ORDER BY id DESC LIMIT 1", (row["domain"],))
                if plan and (st.registered.hour, st.registered.minute, st.registered.second) != (0, 0, 0):
                    new["expected_at"] = plan["expected_at"]
        elif st.registered:
            new["result"] = "kept"  # the owner renewed it after all
        if row["reason"] == "lost" and checks == 1:  # once more in three weeks: is it for sale?
            new["check_at"] = (now + LATER).isoformat()
        final = row.get("final_at") if row["reason"] == "skipped" else None
        if final and final > now.isoformat() and new.get("result") in ("free", "taken"):
            new["check_at"] = final
        self._found(row["domain"], new)

    def _found(self, domain: str, new: dict) -> None:
        with self.db.quick():
            self.db.x(f"UPDATE outcomes SET {', '.join(k + '=?' for k in new)} WHERE domain=?", (*new.values(), domain))
        self.db.saved("outcomes")

    async def run(self, limit: int = 60) -> int:
        await asyncio.to_thread(self.note_lost)
        rows = self.db.q("SELECT * FROM outcomes WHERE check_at IS NOT NULL AND check_at <= ? ORDER BY reason, check_at "
                         "LIMIT ?", (utcnow().isoformat(), limit))
        sem = asyncio.Semaphore(3)

        async def one(r):
            async with sem:
                await self.look(r)
        await asyncio.gather(*(one(r) for r in rows))
        return len(rows)

    async def loop(self) -> None:
        await asyncio.to_thread(Choice.of(self.db).refresh)  # so that the first race after a start doesn't have to
        while True:
            await asyncio.sleep(120)
            try:
                await asyncio.to_thread(Choice.of(self.db).refresh)
                await self.run()
            except Exception:  # noqa: BLE001
                log.exception("results loop failed")
            await asyncio.sleep(780)

    # ---------------------------------------------------------------- the report
    def registrars(self, days: int) -> list[dict]:
        since = (utcnow() - timedelta(days=days)).date().isoformat()
        return self.db.kept(f"registrars of {days} days", (self.db.last_request(), since), lambda: self._registrars(since))

    def _registrars(self, since: str) -> list[dict]:
        out = self.db.q(
            "SELECT registrar, SUM(n) requests, COUNT(DISTINCT domain) names, SUM((status='caught') * n) caught, "
            "SUM((status='taken') * n) taken, SUM((status='rate_limited') * n) rate_limited, SUM((status='error') * n) errors, "
            f"SUM((status='timeout') * n) timeouts, 1.0 * SUM(ms) / SUM(timed) ms FROM requests WHERE {REAL} GROUP BY registrar "
            "ORDER BY caught DESC, names DESC", (since,))
        why = defaultdict(list)
        for r in self.db.q(f"SELECT registrar, status, MAX(message) message, SUM(n) n FROM requests WHERE {REAL} "
                           "AND status IN ('error', 'rate_limited', 'timeout') GROUP BY registrar, status, error_code "
                           "ORDER BY n DESC", (since,)):
            if len(why[r["registrar"]]) < 3:
                why[r["registrar"]].append({"status": r["status"], "message": r["message"], "n": r["n"]})
        for r in out:
            r["ms"] = round(r["ms"]) if r["ms"] is not None else None
            r["why"] = why[r["registrar"]]
        return out

    def bands(self) -> list[dict]:
        out = [{"band": band_name(i), "from": lo, "checked": 0, "taken": 0, "for_sale": 0, "waiting": 0, "at_drop": 0, "timed": 0}
               for i, (lo, _) in enumerate(BANDS)]
        for r in self.db.q("SELECT score, result, for_sale, expected_at, registered_at FROM outcomes WHERE reason='skipped'"):
            b = out[band_of(r["score"])]
            if r["result"] is None:
                b["waiting"] += 1
            elif r["result"] in ("free", "taken"):
                b["checked"] += 1
                b["taken"] += r["result"] == "taken"
                b["for_sale"] += bool(r["for_sale"])
                late = self._after(r)
                b["timed"] += late is not None
                b["at_drop"] += late is not None and abs(late) <= AT_DROP
        for b in out:
            b["rate"] = round(100 * b["taken"] / b["checked"], 1) if b["checked"] else None
        return out

    @staticmethod
    def _after(r: dict) -> float | None:
        """Seconds from the expected drop to the registration, or None when either isn't known to the second."""
        if r["result"] != "taken" or not r["expected_at"] or not r["registered_at"]:
            return None
        got = parse_dt(r["registered_at"])
        return None if (got.hour, got.minute, got.second) == (0, 0, 0) else (got - parse_dt(r["expected_at"])).total_seconds()

    def followed(self, limit: int = 400) -> list[dict]:
        """Names nobody bought for you, best first, and what became of each."""
        rows = self.db.q("SELECT domain, score, result, registered_at, registrar, for_sale, expected_at, tlds, added_at, checked_at FROM "
                         "outcomes WHERE reason='skipped' AND result IN ('taken', 'free') ORDER BY score DESC, checked_at DESC LIMIT ?", (limit,))
        return [{**r, "after": self._after(r)} for r in rows]

    def use(self) -> list[dict]:
        """How often names were taken by others, by how many other extensions they were already registered in."""
        out = [{"label": t, "names": 0, "taken": 0} for t in ("In none", "In one", "In two or more")]
        for r in self.db.q("SELECT tlds, result FROM outcomes WHERE reason='skipped' AND score >= 65 AND tlds IS NOT NULL AND "
                           "result IN ('taken', 'free')"):
            b = out[min(2, r["tlds"])]
            b["names"] += 1
            b["taken"] += r["result"] == "taken"
        return out

    def advice(self, bands: list[dict], minimum: float) -> dict:
        """What the look-ups say about the auto-buy minimum. Says so when there is too little to go on."""
        have = [b for b in bands if b["checked"] >= ENOUGH]
        if len(have) < 2:
            return {"level": "wait", "text": f"Not enough results yet. DropCatch looks names up the day after they "
                    f"drop and needs {ENOUGH} in at least two score bands."}
        at = next((b for b in have if b["from"] <= minimum), have[-1])  # the band your minimum falls in, or the next one
        below = [b for b in have if b["from"] < at["from"]]
        if at["from"] < BANDS[band_of(minimum)][0]:  # nothing at your minimum to judge it by
            seen = "; ".join(f"{b['rate']:g}% of those scoring {b['band']}" for b in have)
            return {"level": "wait", "text": f"Too few names at your minimum of {minimum:g} have been looked up to judge it. "
                    f"So far others registered {seen}."}
        if not at["rate"]:
            return {"level": "ok", "text": f"Almost nobody registered the names scoring {at['band']} that you skipped, so "
                    "there is no reason to lower your minimum."}
        close = [b for b in below if b["rate"] >= 0.9 * at["rate"]]
        if close:
            b = close[0]
            return {"level": "lower", "minimum": b["from"], "text": f"Skipped names scoring {b['band']} were registered by "
                    f"others about as often as those scoring {at['band']} ({b['rate']:g}% against {at['rate']:g}%). "
                    f"A lower minimum would catch more names other buyers want."}
        return {"level": "ok", "text": f"Skipped names scoring {at['band']} were registered by others more often than lower "
                f"ones ({at['rate']:g}% against {below[0]['rate']:g}%), so your minimum of {minimum:g} makes sense." if below
                else f"Your minimum of {minimum:g} is at the bottom of what has been checked."}

    def losses(self, limit: int = 200) -> list[dict]:
        rows = self.db.q("SELECT domain, score, tries, result, registered_at, registrar, for_sale, gap, why, next_ask, expected_at, "
                         "added_at, checked_at "
                         "FROM outcomes WHERE reason='lost' ORDER BY added_at DESC LIMIT ?", (limit,))
        for r in rows:
            r["who"] = who(r["registrar"]) if r["result"] == "taken" else None
        return rows

    def winners(self, lost: list[dict]) -> list[dict]:
        """Who got the names you raced for, most first."""
        got: dict[str, dict] = {}
        for r in lost:
            if w := r.get("who"):
                got.setdefault(w["name"], {**w, "names": 0})["names"] += 1
        return sorted(got.values(), key=lambda w: -w["names"])[:8]

    def explain(self, domain: str) -> dict | None:
        """One lost name in plain words: what happened, second by second, and what would help next time."""
        r = self.db.one("SELECT * FROM outcomes WHERE domain=? AND reason='lost'", (domain,))
        if not r:
            return None
        sent = [a for a in self.db.lines_of(domain) if a["registrar"] not in ("dryrun", "-") and a["error_code"] != "LIMIT"]
        by: dict[str, dict] = {}
        for a in sent:
            x = by.setdefault(a["registrar"], {"registrar": a["registrar"], "sent": 0, "refused": 0, "ms": [], "message": ""})
            x["sent"] += 1
            x["refused"] += a["status"] in ("rate_limited", "error", "timeout")
            if a["ms"] is not None:
                x["ms"].append(a["ms"])
            if a["status"] in ("rate_limited", "error", "timeout"):
                x["message"] = a["message"] or ""
        accounts = [{**x, "ms": sorted(x["ms"])[len(x["ms"]) // 2] if x["ms"] else None} for x in by.values()]
        w = who(r["registrar"]) if r["result"] == "taken" else None
        text, steps = self._told(r, w, accounts)
        return {"domain": domain, "score": r["score"], "result": r["result"], "why": r["why"], "who": w, "registrar": r["registrar"],
                "registered_at": r["registered_at"], "for_sale": r["for_sale"], "tries": r["tries"], "gap": r["gap"], "next_ask": r["next_ask"],
                "first": sent[0]["at"] if sent else None, "last": sent[-1]["at"] if sent else None, "accounts": accounts, "text": text, "steps": steps}

    @staticmethod
    def _told(r: dict, w: dict | None, accounts: list[dict]) -> tuple[str, list[str]]:
        if r["result"] is None:
            return "The registry hasn't been asked yet. It is looked up about an hour after your last request.", []
        if r["result"] == "free":
            return "Nobody has it: it is still free, so you can register it now at the normal price.", ["Open Availability checker and register it."]
        if r["result"] == "kept":
            return "It never dropped: the owner renewed or restored it at the last moment.", []
        if r["result"] == "ours":
            return "It is yours after all.", []
        by, why, gap = f" by {w['name']}" if w else "", r["why"], r["gap"]
        steps: list[str] = []
        if why == LATE:
            text = f"It was registered{by} {gap:,.0f} seconds before your first request."
            steps.append("Start the window earlier, or put names on Auto-register while they are still in pending delete, so the window is planned for you.")
        elif why == REFUSED:
            bad = max(accounts, key=lambda a: a["refused"], default=None)
            text = f"It was registered{by} while your registrar was refusing your requests" + (f": \"{bad['message'][:160]}\"." if bad and bad["message"] else ".")
            steps.append("Open Registrar accounts and run the go-live check on that account.")
        elif why == SLOW:
            text = f"It was registered{by} between two of your requests" + (f". The next one went out {r['next_ask']:g} seconds after the drop." if r["next_ask"] is not None else ".")
            steps += ["Race fewer names on the same account at the same minute.", "Switch on racing the best names through several accounts (Settings, Automatic drop windows)."]
        elif why == BEATEN:
            text = f"Your requests were on time, and {w['name'] if w else 'someone else'} was faster by a fraction of a second."
            steps.append("Asking more often doesn't help here. What helps is a computer closer to the registrar, or a backorder.")
            slow = [a for a in accounts if (a["ms"] or 0) > 400]
            if slow:
                steps.append(f"{slow[0]['registrar']} took {slow[0]['ms']} ms to answer. Distance to your registrars, on this page, shows which account is nearest.")
        else:
            text = f"It was registered{by}. The registry only gives the date, so it can't be told how close it was."
        if w and w["kind"] == "service":
            steps.append(w["note"].replace("It ", f"{w['name']} ", 1) + ".")
        elif w and w["note"]:
            text += f" {w['note']}."
        if r["for_sale"]:
            text += " It is offered for sale now."
        return text, steps

    def accuracy(self, days: int = 90) -> dict:
        """How far the expected drop times were from the real ones, on names you lost and names you caught."""
        since = (utcnow() - timedelta(days=days)).isoformat()
        pairs = [(r["e"], r["r"]) for r in self.db.q(
            "SELECT expected_at e, registered_at r FROM outcomes WHERE expected_at IS NOT NULL AND reason='lost' AND result='taken' AND "
            "registered_at > ? UNION ALL SELECT s.expected_at, a.first FROM requests a JOIN schedules s ON s.id=a.ref_id WHERE "
            "a.kind='schedule' AND a.status='caught' AND a.registrar != 'dryrun' AND s.expected_at IS NOT NULL AND a.first > ?",
            (since, since))]
        off = [(parse_dt(r) - parse_dt(e)).total_seconds() for e, r in pairs]
        off = [o for o in off if abs(o) < 7200]  # hours apart: someone registered it long after it dropped
        far = sorted(abs(o) for o in off)
        return {"names": len(far), "median": round(far[len(far) // 2], 1) if far else None,
                "worst": round(far[-1], 1) if far else None, "lean": round(sorted(off)[len(off) // 2], 1) if off else None}

    def causes(self, lost: list[dict]) -> dict:
        """How many names were lost for each reason, and what would help most."""
        n = {k: sum(r["why"] == k for r in lost) for k in (LATE, REFUSED, SLOW, BEATEN)}
        total = sum(n.values())
        if total < 5:
            return {"counts": n, "text": ""}
        top = max(n, key=lambda k: n[k])
        text = {
            LATE: "Most got away before your first request. Start windows earlier, or watch names sooner.",
            REFUSED: "Most were lost while the registrar refused your requests. Check the account under Registrar accounts.",
            SLOW: "Most got away between two of your requests. Race fewer names per account, or use several accounts at once.",
            BEATEN: "Your requests were on time and someone faster won. A closer server or a backorder helps here; asking more often doesn't.",
        }[top]
        return {"counts": n, "top": top, "text": text}

    def report(self, days: int = 90) -> dict:
        bands = self.bands()
        minimum = float(self.scores.settings().get("min_score") or 95)
        lost = self.losses()
        gaps = [r["gap"] for r in lost if r["gap"] is not None]
        return {"days": days, "registrars": self.registrars(days), "best": Choice.of(self.db).table(), "losses": lost, "bands": bands, "followed": self.followed(), "use": self.use(), "minimum": minimum,
                "advice": self.advice(bands, minimum), "accuracy": self.accuracy(days), "causes": self.causes(lost), "winners": self.winners(lost),
                "late": sum(g > 0 for g in gaps), "in_time": sum(g <= 0 for g in gaps),
                "median_gap": sorted(gaps)[len(gaps) // 2] if gaps else None}
