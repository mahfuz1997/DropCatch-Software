"""The day's plan: the best names dropping in the next run, and what to do about each one.

It only suggests. Racing a name yourself costs nothing when you lose; a backorder at a drop-catching service costs
nothing either until it is caught, but the service charges more. So a name others will certainly want gets a backorder
as well, and names you keep losing yourself are left to the services.
"""
from __future__ import annotations

import asyncio
import logging
from bisect import bisect_left, bisect_right
from datetime import datetime, timedelta, timezone

from . import history
from .avoid import Avoid
from .choice import AUTO, Book, Choice
from .clock import utcnow
from .db import DB, parse_dt
from .engine import FIRST
from .money import Spending
from .registrars import REGISTRARS
from .results import SLOW_AFTER
from .rivals import MANY, Rivals, Use, taken

log = logging.getLogger("dropcatch.plan")

LOOK_FROM = 75    # names scoring less aren't worth reading about
SHOW = 60
RUN_OVER = 14     # UTC hour at which the day's .com run is certainly over
TRIED = 10        # names raced before your own record says anything
WANTED = 0.5      # share of such names someone registers after the drop, from which others are surely after it
CROWD = 90        # seconds: names dropping this close together want the same requests
ANSWER = 0.4      # seconds an account usually takes to answer
MORNING = 7       # UTC hour from which the message may go out
DAYS = 90


class Planner:
    def __init__(self, db: DB, scores, notifier, advisor=None, times=None, trademarks=None, busy=lambda: False):
        self.db, self.scores, self.notifier = db, scores, notifier
        self.avoid = Avoid(db)
        self.advisor, self.times, self.trademarks, self.busy = advisor, times, trademarks, busy

    def record(self) -> dict[str, tuple[int, int]]:
        """extension -> (names caught, names raced) by you in the last three months; "" for all."""
        since = (utcnow() - timedelta(days=DAYS)).date().isoformat()
        return self.db.kept("names raced for", (self.db.last_request(), since), lambda: self._record(since))

    def _record(self, since: str) -> dict[str, tuple[int, int]]:
        out: dict[str, tuple[int, int]] = {"": (0, 0)}
        for r in self.db.q(
                "SELECT substr(domain, instr(domain, '.') + 1) tld, COUNT(DISTINCT domain) n, COUNT(DISTINCT CASE WHEN "
                "status='caught' THEN domain END) won FROM requests WHERE day > ? AND kind IN ('schedule', 'race') AND "
                "registrar NOT IN ('dryrun', '-') AND error_code != 'LIMIT' GROUP BY tld",
                (since,)):
            out[r["tld"]] = (r["won"], r["n"])
            out[""] = (out[""][0] + r["won"], out[""][1] + r["n"])
        return out

    def names(self) -> tuple[str | None, list[dict]]:
        """(the next day with drops, its names, best first)."""
        now = utcnow()
        first = (now + timedelta(days=now.hour >= RUN_OVER)).date().isoformat()
        got: dict[str, dict] = {}
        use = Use(self.db)
        for r in (self.db.setting("droplists_state") or {}).get("rows") or []:
            day = r.get("drop_day") or (r.get("drop") or "")[:10]
            if r.get("status") == "pending_delete" and day >= first and use.total(r) >= LOOK_FROM:
                got[r["domain"]] = {"domain": r["domain"], "score": r["score"], "day": day, "place": r.get("drop_order"), "tlds": r.get("tlds"), "all_list": taken(r),
                                    "drop_at": r.get("drop_at")}
        for w in self.db.q("SELECT domain, score, estimated_drop, mode, registrar, top FROM watches WHERE status='pending_delete'"):
            day = (w["estimated_drop"] or "")[:10]
            r = got.get(w["domain"])
            if r is None and day >= first:
                r = got[w["domain"]] = {"domain": w["domain"], "score": w["score"], "day": day, "place": None}
            if r:
                r["watched"] = w["mode"]
                r["account"], r["first"] = w["registrar"], bool(w["top"])
        for p in self.db.q("SELECT domain, place, day FROM drop_places WHERE day >= ?", (first,)):
            if p["domain"] in got:
                got[p["domain"]].update(place=p["place"], day=p["day"])
        day = min((r["day"] for r in got.values()), default=None)
        for r in got.values():
            if r.get("all_list") is None and (t := use.taken(r["domain"])) is not None:
                r["all_list"], r["tlds"] = t, len(t)
            r["total"] = use.total(r)
        rows = sorted((r for r in got.values() if r["day"] == day), key=lambda r: (-r["total"], r["domain"]))
        return day, rows[:SHOW] + [r for r in rows[SHOW:] if r.get("watched") == "auto"]  # all you race for

    def _advise(self, r: dict, minimum: float, record: dict, rates: dict) -> tuple[str, str]:
        """(race|both|backorder|skip, why)"""
        tm = self.trademarks.known(r["domain"]) if self.trademarks else None
        if tm and tm["level"] == "conflict":
            return "skip", "a registered trademark: a complaint could take it away"
        if held := self.avoid.why_not(r["domain"]):
            return "skip", held
        if r["total"] < minimum and r.get("watched") != "auto":
            return "skip", f"under your minimum of {minimum:g}"
        tld = r["domain"].partition(".")[2]
        took, seen = rates.get(history.segment(r["domain"]), (0, 0))
        if (p := r.get("rivals")) is not None:
            wanted, how = p >= MANY, f"about {p:.0%} of names like it are taken by others at the drop"
        elif seen >= 30:
            wanted, how = took / seen >= WANTED, f"{took / seen:.0%} of names like this were registered soon after they dropped"
        else:
            wanted, how = tld == "com" and (r["score"] or 0) >= 90, "a .com scoring this high is wanted by others too"
        won, tried = record.get(tld, (0, 0))
        mine = f"you caught {won} of the {tried} .{tld} names you raced for" if tried >= TRIED else ""
        if not wanted:
            return "race", mine or (f"only {how}, so your own accounts have a fair chance" if r.get("rivals") is not None else
                                    "few others are likely to want it, so your own accounts have a fair chance")
        if mine and won / tried < 0.03:
            return "backorder", f"{mine}, and {how}"
        return "both", f"{how}. Whoever is first gets it, so only one of the two is charged" + (f"; {mine}" if mine else "")

    def report(self) -> dict:
        day, rows = self.names()
        minimum = float(self.scores.settings().get("min_score") or 95)
        record, rates = self.record(), history.catch_rates(self.db) if rows else {}
        rivals = Rivals.of(self.db)
        orders = {r["domain"] for r in self.db.q("SELECT domain FROM backorders WHERE status IN ('placed', 'caught')")}
        pace = self.times.pace()[0] if self.times else 0.0244
        for r in rows:
            tld = r["domain"].partition(".")[2]
            r["at"] = (datetime.fromisoformat(r["day"]).replace(hour=12, tzinfo=timezone.utc)
                       + timedelta(seconds=r["place"] * pace)).isoformat() if r["place"] and tld in ("com", "net") else r.pop("drop_at", None)
            r["rivals"] = rivals.chance(r["domain"], r["score"], r.get("tlds"))
            r["do"], r["why"] = self._advise(r, minimum, record, rates)
            r["ordered"] = r["domain"] in orders
            r["racing"] = r.get("watched") == "auto"
            p = self.advisor.price(r["domain"]) if self.advisor else None
            r["price"] = p["price"] if p else None
        crowds = self._crowds(rows)
        won, tried = record[""]
        return {"day": day, "rows": rows, "minimum": minimum, "crowds": crowds, "record": {"caught": won, "tried": tried},
                "room": self._room(day), "sent": (self.db.setting("plan_state") or {}).get("sent")}

    def _crowds(self, rows: list[dict]) -> list[dict]:
        """How many names want the same account within the same minute or two, and the moments at which that leaves some
        of them waiting: [{"account", "at", "names": [{"domain", "every"}]}]."""
        choice, due, book = Choice.of(self.db), [], Book()
        for r in rows:
            span = (parse_dt(r["at"]).timestamp(), 60.0) if r["at"] else None
            key = r.get("account") if r.get("account") not in (None, AUTO) else choice.place(r["domain"], span, book)
            r["chosen"], r["account"], r["crowd"] = r.get("account") or AUTO, key, 0
            if r["racing"] or r["do"] in ("race", "both"):
                book.add(key, r["domain"], span)
            if r["at"] and (r["racing"] or r["do"] in ("race", "both")) and key in REGISTRARS and key != "dryrun" \
                    and (REGISTRARS[key].min_gap or REGISTRARS[key].max_in_flight):
                due.append((key, parse_dt(r["at"]), r))
        times: dict[str, list[float]] = {}
        for key, at, _ in due:
            times.setdefault(key, []).append(at.timestamp())
        for t in times.values():
            t.sort()
        for key, at, r in due:
            t, x = times[key], at.timestamp()
            r["crowd"] = bisect_right(t, x + CROWD) - bisect_left(t, x - CROWD) - 1
        out: list[dict] = []
        for key in dict.fromkeys(k for k, _, _ in due):
            cls, group = REGISTRARS[key], []
            one = max(cls.min_gap or 0.0, ANSWER / cls.max_in_flight if cls.max_in_flight else 0.0)
            for at, r in [*sorted(((t, r) for k, t, r in due if k == key), key=lambda x: x[0]), (None, None)]:
                if group and (at is None or (at - group[0][0]).total_seconds() > CROWD):
                    if len(group) > 1 and one * len(group) >= SLOW_AFTER:
                        w = {x["domain"]: ((x["score"] or 70) / 70) ** 2 * (FIRST if x.get("first") else 1) for _, x in group}
                        out.append({"account": key, "at": group[0][0].isoformat(), "names": [
                            {"domain": x["domain"], "every": round(one * sum(w.values()) / w[x["domain"]], 1)} for _, x in group]})
                    group = []
                if r:
                    group.append((at, r))
        return sorted(out, key=lambda c: c["at"])

    def _room(self, day: str | None) -> dict | None:
        """What your limits leave for that day."""
        s = Spending.of(self.db)
        cfg, tot = s.config(), s.totals()
        if cfg["stopped"]:
            return {"stopped": True}
        if not cfg["limits"] or not day:
            return None
        today = day == utcnow().date().isoformat()
        due = [p for d, p in tot["orders"].values() if d == day]
        return {"names": max(0, int(cfg["names_day"]) - len(due) - (tot["day_names"] if today else 0)) if cfg["names_day"] else None,
                "money": round(max(0, cfg["max_day"] - sum(due) - (tot["day"] if today else 0)), 2) if cfg["max_day"] else None}

    # ---------------------------------------------------------------- the morning message
    def text(self, rep: dict) -> tuple[str, str] | None:
        good = [r for r in rep["rows"] if r["do"] != "skip"]
        if not good:
            return None
        words = {"race": "race it yourself", "both": "race it and backorder it", "backorder": "backorder it"}
        lines = []
        for r in good[:15]:
            done = " and ".join(w for w, on in (("racing", r["racing"]), ("backordered", r["ordered"])) if on)
            when = f", about {r['at'][11:16]} UTC" if r["at"] else ""
            lines.append(f"{r['score']} {r['domain']}{when}: " + (f"already {done}" if done else words[r["do"]]))
        if len(good) > 15:
            lines.append(f"and {len(good) - 15} more under Day plan.")
        room = rep["room"] or {}
        if room.get("stopped"):
            lines += ["", "All buying is stopped, so nothing will be bought."]
        elif room.get("names") is not None:
            lines += ["", f"Your limits leave room for {room['names']} {'name' if room['names'] == 1 else 'names'} that day."]
        lines += ["", "Nothing is bought unless you set it up: open Day plan in DropCatch."]
        n = len(good)
        return f"{n} good {'name drops' if n == 1 else 'names drop'} on {datetime.fromisoformat(rep['day']):%d %b}", "\n".join(lines)

    async def morning(self) -> bool:
        """Once a day, when the day's list is in."""
        now = utcnow()
        day = now.date().isoformat()
        if not MORNING <= now.hour < 12 or self.busy() or (self.db.setting("plan_state") or {}).get("sent") == day \
                or not self.db.setting("notify").get("plan", True):
            return False
        rep = await asyncio.to_thread(self.report)
        if rep["day"] != day or not (msg := self.text(rep)):
            return False  # nothing for today yet: the list may still come
        self.db.set_setting("plan_state", {"sent": day})
        await self.notifier.send("plan", *msg)
        return True

    async def loop(self) -> None:
        await asyncio.sleep(60)
        while True:
            try:
                await self.morning()
            except Exception:  # noqa: BLE001
                log.exception("day plan failed")
            await asyncio.sleep(300)
