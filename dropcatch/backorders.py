"""Backorders: names you asked a drop-catching service to get for you.

The big services hold hundreds of registrar connections, so for the names everybody wants they usually win. This
module picks the best names about to drop, opens the service's page for each, keeps track of what you ordered, and after
the drop asks the registry who got it. At Dynadot an order can be placed from here, through its API.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone

from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .money import Spending
from .names import clean

log = logging.getLogger("dropcatch.backorders")

# Links open the service's page for the name; `who` recognises its registrars in the registry record. GoDaddy isn't
# here: it stopped selling backorders in August 2024.
SERVICES = {
    "dropcatch": {"label": "DropCatch.com", "link": "https://www.dropcatch.com/domain/{d}", "who": r"dropcatch|namebright"},
    "snapnames": {"label": "SnapNames", "link": "https://www.snapnames.com/domain/{d}.action", "who": r"snapnames"},
    "namejet": {"label": "NameJet", "link": "https://www.namejet.com/Pages/Auctions/BackorderDetails.aspx?domainname={d}",
                "who": r"namejet"},
    "dynadot": {"label": "Dynadot", "link": "https://www.dynadot.com/market/backorder/{d}", "who": r"dynadot"},
}
OPEN = ("placed", "caught")
STATUSES = ("placed", "caught", "won", "lost", "free", "cancelled")
MIN_SCORE = 75


class Backorders:
    def __init__(self, db: DB, pool, rdap, notifier):
        self.db, self.pool, self.rdap, self.notifier = db, pool, rdap, notifier

    # ---------------------------------------------------------------- what is worth ordering
    def candidates(self, min_score: float = MIN_SCORE, limit: int = 200) -> list[dict]:
        """The best names of the daily lists and your watches that are about to be deleted, not ordered anywhere yet."""
        today = utcnow().date().isoformat()
        got: dict[str, dict] = {}
        for r in (self.db.setting("droplists_state") or {}).get("rows") or []:
            day = r.get("drop_day") or (r.get("drop") or "")[:10]
            if r.get("kind") == "expiring" and r.get("status") == "pending_delete" and (r.get("score") or 0) >= min_score \
                    and (not day or day >= today):
                got[r["domain"]] = {"domain": r["domain"], "score": r["score"], "drop": r.get("drop") or r.get("drop_day"),
                                    "from": "daily list"}
        for w in self.db.q("SELECT domain, score, estimated_drop FROM watches WHERE status='pending_delete'"):
            got[w["domain"]] = {"domain": w["domain"], "score": w["score"], "drop": w["estimated_drop"], "from": "watched"}
        for r in self.db.q("SELECT DISTINCT domain FROM backorders WHERE status != 'cancelled'"):
            got.pop(r["domain"], None)
        return sorted(got.values(), key=lambda r: (-(r["score"] or 0), r["domain"]))[:limit]

    # ---------------------------------------------------------------- your orders
    def rows(self) -> list[dict]:
        rows = self.db.q("SELECT * FROM backorders ORDER BY status IN ('placed','caught') DESC, drop_at IS NULL, drop_at DESC, id DESC")
        for r in rows:
            r["link"] = SERVICES[r["service"]]["link"].format(d=r["domain"]) if r["service"] in SERVICES else ""
        return rows

    def _drops(self, names: list[str]) -> dict[str, str]:
        """When these names should drop, as far as your watches and the daily list know."""
        got: dict[str, str] = {}
        for r in (self.db.setting("droplists_state") or {}).get("rows") or []:
            if r["domain"] in names and (r.get("drop") or r.get("drop_day")):
                got.setdefault(r["domain"], r.get("drop") or f"{r['drop_day']}T18:00:00+00:00")
        got.update((r["domain"], r["estimated_drop"]) for r in self.db.among("SELECT domain, estimated_drop FROM watches WHERE estimated_drop != '' AND domain IN", names))
        return got

    def add(self, names: list[str], service: str, via: str = "you", price: float | None = None, drops: dict | None = None) -> int:
        """Keep track of an order. Placing it is up to you, or to place()."""
        if service not in SERVICES:
            raise ValueError("unknown backorder service")
        n, names = 0, clean(names)[0]
        drops = self._drops(names) if drops is None else drops
        for d in names:
            drop = drops.get(d)
            score = self.db.one("SELECT score FROM domain_scores WHERE domain=?", (d,)) \
                or self.db.one("SELECT score FROM watches WHERE domain=?", (d,))
            self.db.x("INSERT INTO backorders(domain, service, status, via, score, placed_at, drop_at, check_at, price) "
                      "VALUES (?,?,'placed',?,?,?,?,?,?) ON CONFLICT(domain, service) DO UPDATE SET status='placed', "
                      "via=excluded.via, placed_at=excluded.placed_at, drop_at=excluded.drop_at, check_at=excluded.check_at, "
                      "price=excluded.price, registrar=NULL, note=NULL",
                      (d, service, via, score["score"] if score else None, now_iso(), drop, self._next_check(drop), price))
            n += 1
        Spending.of(self.db).fresh()
        return n

    @staticmethod
    def _next_check(drop: str | None) -> str:
        now, at = utcnow(), parse_dt(drop)
        return (max(at + timedelta(hours=2), now + timedelta(minutes=10)) if at else now + timedelta(hours=1)).isoformat()

    def edit(self, bid: int, status: str | None = None, price=None, note: str | None = None) -> None:
        r = self.db.one("SELECT * FROM backorders WHERE id=?", (bid,))
        if not r:
            raise KeyError(bid)
        new: dict = {}
        if price not in (None, ""):
            new["price"] = float(price)
            if not 0 <= new["price"] < 1e9:
                raise ValueError("the price must be a number")
        if note is not None:
            new["note"] = str(note)[:500]
        if status:
            if status not in STATUSES:
                raise ValueError("unknown status")
            new.update(status=status, check_at=self._next_check(r["drop_at"]) if status == "placed" else None)
        self.db.update("backorders", bid, **new)
        Spending.of(self.db).fresh()
        if status == "won" and r["status"] != "won":
            Spending.of(self.db).record(r["domain"], r["service"], new.get("price", r["price"]), "backorder")

    # ---------------------------------------------------------------- Dynadot's API
    def api_ready(self) -> bool:
        a = self.db.account("dynadot")
        return bool(a and a["enabled"] and a["config"].get("api_key"))

    async def place(self, names: list[str]) -> list[dict]:
        """Order at Dynadot. It charges you when it catches the name (more people wanting it means an auction)."""
        spending = Spending.of(self.db)
        if spending.config()["stopped"]:
            raise ValueError("all buying is stopped: resume it to place backorders")
        if not self.api_ready():
            raise ValueError("add your Dynadot account first")
        reg, out, names = self.pool.get("dynadot"), [], clean(names)[0]
        drops = await asyncio.to_thread(self._drops, names)
        for d in names:
            if held := spending.why_not_order(d, drops.get(d)):
                out.append({"domain": d, "ok": False, "message": held})
                continue
            ok, why = await reg.backorder(d)
            if ok:
                self.add([d], "dynadot", via="api", drops=drops)
            out.append({"domain": d, "ok": ok, "message": why})
        return out

    async def cancel(self, bid: int) -> dict:
        r = self.db.one("SELECT * FROM backorders WHERE id=?", (bid,))
        if not r:
            raise KeyError(bid)
        if r["service"] == "dynadot" and r["via"] == "api" and r["status"] == "placed":
            ok, why = await self.pool.get("dynadot").cancel_backorder(r["domain"])
            if not ok:
                return {"ok": False, "message": why}
        self.edit(bid, "cancelled")
        return {"ok": True, "message": ""}

    async def sync(self) -> dict:
        """Add the orders you placed on Dynadot's own site."""
        if not self.api_ready():
            raise ValueError("add your Dynadot account first")
        got = await self.pool.get("dynadot").backorders()
        have = {r["domain"]: r for r in self.db.q("SELECT * FROM backorders WHERE service='dynadot'")}
        new = [g for g in got if g["domain"] not in have or have[g["domain"]]["status"] == "cancelled"]
        drops = await asyncio.to_thread(self._drops, [g["domain"] for g in new])
        for g in new:
            self.add([g["domain"]], "dynadot", via="api", drops=drops)
            if g["cutoff"]:
                self.db.x("UPDATE backorders SET drop_at=COALESCE(drop_at, ?) WHERE domain=? AND service='dynadot'",
                          (g["cutoff"], g["domain"]))
        return {"found": len(got), "added": len(new)}

    # ---------------------------------------------------------------- after the drop: who got it?
    async def look(self, domain: str) -> str | None:
        """Ask the registry once for a name, and settle every open order for it. Returns the new status, if any."""
        rows = self.db.q("SELECT * FROM backorders WHERE domain=? AND status='placed'", (domain,))
        if not rows:
            return None
        now = utcnow()
        later = lambda **kw: self.db.x("UPDATE backorders SET check_at=?, checked_at=? WHERE domain=? AND status='placed'",  # noqa: E731
                                       ((now + timedelta(**kw)).isoformat(), now_iso(), domain))
        try:
            st = await self.rdap.lookup_any(domain)
        except Exception:  # noqa: BLE001 - says nothing about the name
            later(hours=3)
            return None
        placed = min(parse_dt(r["placed_at"]) for r in rows)
        stage = st.stage.value
        if stage == "available":
            self._settle(rows, "free", "")
            await self.notifier.send("backorder", f"{domain} is still free", f"No service caught {domain}. It can be "
                                     "registered now at the normal price.")
            return "free"
        if st.registered and st.registered > placed - timedelta(days=3) and stage == "active":
            who = st.registrar or "another registrar"
            hit = [r for r in rows if re.search(SERVICES[r["service"]]["who"], who, re.I)]
            self._settle(hit, "caught", who)
            self._settle([r for r in rows if r not in hit], "lost", who)
            if hit:
                name = SERVICES[hit[0]["service"]]["label"]
                await self.notifier.send("backorder", f"{name} caught {domain}", f"{domain} is now registered at {who}. "
                                         "If others ordered it too it goes to an auction: open your account there to see "
                                         "whether it is yours, then mark it Won or Lost in DropCatch.")
            return "caught" if hit else "lost"
        if st.estimated_drop and stage in ("grace", "redemption", "pending_delete"):
            self.db.x("UPDATE backorders SET drop_at=? WHERE domain=? AND status='placed'",
                      (st.estimated_drop.isoformat(), domain))
            at = max(st.estimated_drop + timedelta(hours=2), now + timedelta(hours=3))
            later(seconds=max(0, (at - now).total_seconds()))
        else:
            later(days=1)
        return None

    def _settle(self, rows: list[dict], status: str, who: str) -> None:
        for r in rows:
            self.db.update("backorders", r["id"], status=status, registrar=who, check_at=None, checked_at=now_iso())

    async def loop(self) -> None:
        while True:
            try:
                for r in self.db.q("SELECT DISTINCT domain FROM backorders WHERE status='placed' AND check_at <= ? LIMIT 30",
                                   (utcnow().isoformat(),)):
                    await self.look(r["domain"])
                    await asyncio.sleep(1)
            except Exception:  # noqa: BLE001
                log.exception("backorder loop failed")
            await asyncio.sleep(300)


def dynadot_orders(d: dict) -> list[dict]:
    """Dynadot's list of backorders, as [{domain, cutoff}]."""
    data = d.get("data") if isinstance(d.get("data"), dict) else d
    out = []
    for r in data.get("backorder_request_list") or []:
        if not isinstance(r, dict) or not r.get("domain_name"):
            continue
        ms = r.get("cut_off_time")
        at = datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat() if isinstance(ms, (int, float)) and ms > 0 else None
        out.append({"domain": str(r["domain_name"]).lower(), "cutoff": at, "status": r.get("backorder_request_status")})
    return out
