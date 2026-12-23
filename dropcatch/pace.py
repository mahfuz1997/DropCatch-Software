"""The fastest pace each registrar account accepts, learned from its own answers.

Every account starts at the pace written in its adapter. After a busy window the answers are counted: refusals for asking
too often slow the account down, a busy stretch without any lets it go a little faster again. Where the registrar publishes
a limit the app never goes over it, as some suspend accounts for that. Only where none is published does it feel its way
further, in small steps.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from .clock import utcnow
from .db import DB, now_iso, parse_dt

log = logging.getLogger("dropcatch.pace")

SLOWER, FASTER = 1.25, 0.9
BUSY = 60          # requests sent at full pace before a clean record means anything
REFUSED = 0.02     # share of requests refused for asking too often from which the pace is too fast
FLOOR, CEIL = 0.25, 5.0   # seconds between requests
FIRST = 0.25       # where an account without a pace starts once it is refused
QUIET = timedelta(minutes=5)


def published(reg) -> bool:
    return "not published" not in (reg.rate_note or "").lower()


def next_gap(gap: float, base: float, known: bool, busy: int, limited: int, sent: int) -> float:
    """The new pause between two requests, from what one stretch of racing showed."""
    if limited >= 2 and limited / max(1, sent) > REFUSED:
        return round(min(CEIL, max(gap * SLOWER, FIRST)), 3)
    if limited == 0 and busy >= BUSY and gap > 0:
        low = base if known else max(FLOOR, base / 4) if base else 0.0
        return round(max(low, gap * FASTER), 3)
    return gap


class Pace:
    def __init__(self, db: DB, pool, busy=lambda: False):
        self.db, self.pool, self.busy = db, pool, busy
        pool.pace = self

    def on(self) -> bool:
        return bool(self.db.setting("pace").get("learn", True))

    def _state(self) -> dict:
        return self.db.setting("pace_state") or {}

    def apply(self, reg) -> None:
        """Called for every account the app opens."""
        base = reg.__dict__.setdefault("_base_gap", getattr(reg, "min_gap", 0.0) or 0.0)
        got = (self._state().get("gaps") or {}).get(reg.key)
        reg.min_gap = got["gap"] if self.on() and got and got.get("base") == base else base

    def study(self) -> list[dict]:
        """Look at what was sent since the last time. Returns what changed."""
        st = self._state()
        since = st.get("seen") or 0
        rows = self.db.q("SELECT id, at, ms, registrar, status, error_code FROM attempts WHERE id > ? AND kind IN ('schedule', 'race') AND "
                         "registrar NOT IN ('dryrun', '-') AND COALESCE(error_code, '') != 'LIMIT' ORDER BY id", (since,))
        if not rows or utcnow() - parse_dt(rows[-1]["at"]) < QUIET:
            return []  # nothing new, or still going
        by: dict[str, list[dict]] = {}
        for r in rows:
            by.setdefault(r["registrar"], []).append(r)
        gaps, changed = dict(st.get("gaps") or {}), []
        for key, got in by.items():
            try:
                reg = self.pool.get(key)
            except (KeyError, ValueError):
                continue
            base, gap = reg.__dict__.get("_base_gap", reg.min_gap or 0.0), reg.min_gap or 0.0
            sent = sorted(parse_dt(r["at"]) - timedelta(milliseconds=r["ms"] or 0) for r in got)
            full = sum((b - a).total_seconds() <= gap * 1.5 + 0.05 for a, b in zip(sent, sent[1:]))
            limited = sum(r["status"] == "rate_limited" for r in got)
            new = next_gap(gap, base, published(reg), full, limited, len(got))
            if new != gap:
                changed.append({"registrar": key, "from": gap, "to": new, "sent": len(got), "refused": limited, "at": now_iso()})
                gaps[key] = {"gap": new, "base": base, "at": now_iso(), "sent": len(got), "refused": limited}
        self.db.set_setting("pace_state", {"seen": rows[-1]["id"], "gaps": gaps, "log": (changed + (st.get("log") or []))[:40]})
        for c in changed:
            self.apply(self.pool.get(c["registrar"]))
            log.info("pace of %s: %.3f s to %.3f s", c["registrar"], c["from"], c["to"])
        return changed

    def reset(self) -> None:
        self.db.set_setting("pace_state", {**self._state(), "gaps": {}, "log": []})
        self.refresh()

    def refresh(self) -> None:
        for _, reg in list(self.pool._cache.values()):
            self.apply(reg)

    def report(self) -> dict:
        rows, st = [], self._state()
        for a in self.db.accounts(enabled_only=True):
            if a["registrar"] == "dryrun":
                continue
            try:
                reg = self.pool.get(a["registrar"])
            except (KeyError, ValueError):
                continue
            base, got = reg.__dict__.get("_base_gap", 0.0), (st.get("gaps") or {}).get(reg.key) or {}
            rows.append({"registrar": reg.key, "label": reg.label, "gap": reg.min_gap or 0.0, "base": base, "published": published(reg),
                         "at": got.get("at"), "sent": got.get("sent"), "refused": got.get("refused")})
        return {"on": self.on(), "rows": rows, "log": st.get("log") or []}

    async def loop(self) -> None:
        while True:
            await asyncio.sleep(300)
            try:
                if self.on() and not self.busy():
                    self.study()
            except Exception:  # noqa: BLE001
                log.exception("pace study failed")
