"""The check before the drop: half an hour before the day's .com run, everything a purchase depends on is tried once.

Keys, contact details and balances at every registrar, the stop button, the spending limits, the PC's clock and the names
planned for the day. Read-only: nothing is ordered. You hear about it only when something would stop a purchase.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from .choice import AUTO
from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .money import Spending, is_real

log = logging.getLogger("dropcatch.precheck")

AT = (11, 30)       # UTC: the .com run starts at 12:00
LATEST = 12         # the app was opened later than that: the run has begun
ORDER = {"fail": 0, "warn": 1, "ok": 2}


class PreCheck:
    def __init__(self, db: DB, pool, notifier, clock):
        self.db, self.pool, self.notifier, self.clock = db, pool, notifier, clock
        self.running = False

    def state(self) -> dict:
        return {**(self.db.setting("precheck_state") or {}), "running": self.running, "on": bool(self.db.setting("precheck")["enabled"])}

    def planned(self) -> list[dict]:
        """Names the app will try to buy by itself in the next 24 hours."""
        now = utcnow()
        soon = (now + timedelta(hours=24)).isoformat()
        got = {r["domain"]: r for r in self.db.q("SELECT domain, registrar, start_at at, 'window' how FROM schedules WHERE status IN "
                                                 "('queued', 'armed', 'running') AND start_at < ? AND end_at > ?", (soon, now.isoformat()))}
        for r in self.db.q("SELECT domain, registrar, estimated_drop at, 'watch' how FROM watches WHERE mode='auto' AND status IN "
                           "('pending_delete', 'available', 'registering') AND (estimated_drop IS NULL OR estimated_drop < ?)", (soon,)):
            got.setdefault(r["domain"], r)
        return sorted(got.values(), key=lambda r: r["at"] or "")

    async def _account(self, a: dict, used: bool) -> dict:
        label = a["registrar"]
        try:
            reg = self.pool.get(a["registrar"])
            label = reg.label
            notes = [{"level": n.level, "text": n.text} for n in await reg.ready()]
        except (KeyError, ValueError) as e:
            notes = [{"level": "fail", "text": str(e.args[0] if e.args else e)}]
        bad = [n for n in notes if n["level"] == "fail"]
        return {"key": a["registrar"], "title": label, "kind": "account", "level": "fail" if bad and used else "warn" if bad else "ok",
                "text": "; ".join(n["text"] for n in bad) if bad else "Keys, contact and balance are fine", "notes": notes}

    def _own(self, names: list[dict], real: list[dict]) -> list[dict]:
        """What this app's own settings say."""
        out, s = [], Spending.of(self.db)
        cfg, tot = s.config(), s.totals()
        add = lambda key, level, title, text: out.append({"key": key, "level": level, "title": title, "text": text, "kind": "app"})  # noqa: E731
        if cfg["stopped"]:
            add("stopped", "fail" if names else "warn", "All buying is stopped", "Nothing will be bought until you press Resume")
        if not self.db.setting("schedule_enabled") and any(n["how"] == "window" for n in names):
            add("windows", "fail", "Scheduled windows are switched off", "The planned windows won't start")
        if not self.db.setting("watch_enabled") and any(n["how"] == "watch" for n in names):
            add("watches", "fail", "Auto-register is switched off", "Names on Auto-register won't be bought")
        if cfg["limits"] and not cfg["stopped"]:
            left_n = cfg["names_day"] - tot["day_names"] - tot["ordered_day"] if cfg["names_day"] else None
            left_d = cfg["max_day"] - tot["day"] - tot["ordered_day_cost"] if cfg["max_day"] else None
            left_m = cfg["max_month"] - tot["month"] - tot["ordered_month_cost"] if cfg["max_month"] else None
            money = min((x for x in (left_d, left_m) if x is not None), default=None)
            price = float(cfg["usual_price"] or 0)
            if left_n is not None and left_n <= 0:
                add("limits", "fail" if names else "warn", "Today's name limit is used up", f"You allow {cfg['names_day']:g} names a day")
            elif money is not None and money < price:
                add("limits", "fail" if names else "warn", "The spending limit is used up", f"${max(0, money):,.2f} is left, a name costs about ${price:,.0f}")
            else:
                room = [f"{left_n:g} names" if left_n is not None else "", f"${money:,.0f}" if money is not None else ""]
                few = left_n is not None and len(names) > left_n
                add("limits", "warn" if few else "ok", "Spending limits", "Room for " + " and ".join(x for x in room if x) + " today"
                    + (f", but {len(names)} names are planned" if few else "") if any(room) else "No daily or monthly limit is set")
        elif not cfg["limits"]:
            add("limits", "warn", "Spending limits are off", "The app may buy any number of names")
        if names and not real:
            sim = all(n["registrar"] == "dryrun" for n in names)
            add("accounts", "warn" if sim else "fail", "No real registrar account", "The planned names only go to the simulator" if sim
                else "Add an account under Registrar accounts")
        c = self.clock.status()
        if c["ok"] is False:
            add("clock", "warn", "The time couldn't be checked", "No time server answered, so this PC's own clock is used")
        elif c.get("wrong"):
            add("clock", "ok", "Clock corrected", f"This PC's clock is {abs(c['offset']):.1f} seconds off. DropCatch corrects for it")
        if not self.notifier.configured():
            add("alerts", "warn", "No alerts", "Set up email or Telegram, or you only hear about a catch in the app")
        return out

    async def run(self, tell: bool = False) -> dict:
        if self.running:
            return self.state()
        self.running = True
        try:
            names = self.planned()
            accounts = [a for a in self.db.accounts(enabled_only=True) if a["registrar"] != "dryrun"]
            used = {n["registrar"] for n in names}
            rows = list(await asyncio.gather(*(self._account(a, bool(names) and (AUTO in used or a["registrar"] in used)) for a in accounts)))
            real = [a for a in accounts if self._real(a["registrar"])]
            if AUTO in used and any(r["level"] == "ok" for r in rows):  # another account takes over
                for r in rows:
                    if r["level"] == "fail" and r["key"] not in used:
                        r["level"] = "warn"
            have = {a["registrar"] for a in accounts}
            for key in sorted(used - have - {AUTO, "dryrun"}):
                rows.append({"key": key, "level": "fail", "title": key, "kind": "account", "text": "This account is switched off or gone, but names are planned on it"})
            rows = sorted(self._own(names, real) + rows, key=lambda r: ORDER[r["level"]])
            st = {"at": now_iso(), "rows": rows, "names": len(names), "first": names[0]["at"] if names else None,
                  "level": rows[0]["level"] if rows else "ok", "days": (self.db.setting("precheck_state") or {}).get("days")}
            self.db.set_setting("precheck_state", st)
        finally:
            self.running = False
        bad = [r for r in rows if r["level"] == "fail"]
        if tell and bad:
            await self.notifier.send("precheck", *self.text(bad, len(names)))
        return self.state()

    def _real(self, key: str) -> bool:
        try:
            return is_real(self.pool.get(key))
        except (KeyError, ValueError):
            return False

    @staticmethod
    def text(bad: list[dict], names: int) -> tuple[str, str]:
        n = len(bad)
        return (f"{n} {'thing' if n == 1 else 'things'} to fix before the drop",
                "\n".join([f"{names} {'name is' if names == 1 else 'names are'} planned for the next 24 hours.", "",
                           *(f"{r['title']}: {r['text']}." for r in bad), "", "Open Day plan in DropCatch to see the whole check."]))

    def due(self, now: datetime | None = None) -> bool:
        now = now or utcnow()
        if not self.db.setting("precheck")["enabled"] or self.running:
            return False
        at = now.replace(hour=AT[0], minute=AT[1], second=0, microsecond=0)
        last = parse_dt((self.db.setting("precheck_state") or {}).get("at"))
        return at <= now < now.replace(hour=LATEST, minute=30, second=0, microsecond=0).astimezone(timezone.utc) and (last is None or last < at) \
            and bool(self.planned())

    async def loop(self) -> None:
        await asyncio.sleep(30)
        while True:
            try:
                if self.due():
                    await self.run(tell=True)
            except Exception:  # noqa: BLE001
                log.exception("check before the drop failed")
            await asyncio.sleep(60)
