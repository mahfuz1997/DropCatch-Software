"""People who asked about your names: who, how much, and what you answered. Kept in your own database only.

What someone really offered says more about a name than any average, so the suggested price and the renewal advice
(advice.py) read this list.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .names import normalize

STATES = ("open", "answered", "accepted", "declined", "gone")
log = logging.getLogger("dropcatch.offers")
ANSWER_IN, FOLLOW_IN = 2, 5  # days: an offer left unanswered, and an answer that got no reply
RECENT = 3 * 365  # days an offer still says something about the price
FIELDS = {"who": str, "contact": str, "notes": str, "amount": float, "reply": float, "at": "date", "remind_at": "date", "status": "status"}


class Offers:
    def __init__(self, db: DB):
        self.db = db

    def _clean(self, body: dict) -> dict:
        out: dict = {}
        for k, kind in FIELDS.items():
            if k not in body:
                continue
            v = body[k]
            if kind == "status":
                if v not in STATES:
                    raise ValueError("unknown status")
                out[k] = v
            elif kind == "date":
                try:
                    out[k] = parse_dt(str(v)).isoformat() if v else None if k == "remind_at" else now_iso()
                except (AttributeError, ValueError) as e:
                    raise ValueError("enter the date as YYYY-MM-DD") from e
            elif v in (None, ""):
                out[k] = None
            elif kind is float:
                out[k] = float(v)
                if not 0 < out[k] < 1e9:
                    raise ValueError("the amount must be more than 0")
            else:
                out[k] = str(v).strip()[:2000]
        return out

    def add(self, body: dict) -> int:
        d = normalize(str(body.get("domain") or ""))
        if not d:
            raise ValueError("enter the domain name they asked about")
        f = {"at": now_iso(), "status": "open", **self._clean(body)}
        return self.db.x(f"INSERT INTO offers(domain, {', '.join(f)}) VALUES (?{', ?' * len(f)})", (d, *f.values()))

    def edit(self, oid: int, body: dict) -> None:
        if not self.db.one("SELECT 1 FROM offers WHERE id=?", (oid,)):
            raise KeyError(oid)
        if new := self._clean(body):
            if new.get("status") == "answered":
                new.setdefault("answered_at", now_iso())
            if "remind_at" in new or "status" in new:
                new["reminded"] = None
            self.db.update("offers", oid, **new)

    def rows(self) -> list[dict]:
        rows = self.db.q("SELECT o.*, p.asking, p.floor, p.score, p.status owned FROM offers o LEFT JOIN portfolio p ON p.domain=o.domain "
                         "ORDER BY o.status='open' DESC, o.at DESC, o.id DESC")
        for r in rows:
            r["due"] = self.due(r)
        return rows

    @staticmethod
    def due(r: dict) -> str | None:
        """What this offer waits for from you, or None."""
        now, set_ = utcnow(), parse_dt(r.get("remind_at"))
        if r["status"] not in ("open", "answered"):
            return None
        if set_:
            return "The day you set to come back to it" if set_ <= now else None
        if r["status"] == "open" and (at := parse_dt(r["at"])) and (now - at).days >= ANSWER_IN:
            return f"Not answered for {(now - at).days} days"
        if r["status"] == "answered" and (at := parse_dt(r.get("answered_at"))) and (now - at).days >= FOLLOW_IN:
            return f"No reply to your answer for {(now - at).days} days: a short reminder often helps"
        return None

    def drafts(self, oid: int, suggest: dict | None = None) -> list[dict]:
        """Ready-made answers for this offer, most fitting first. You send them yourself."""
        r = next((x for x in self.rows() if x["id"] == oid), None)
        if not r:
            raise KeyError(oid)
        d, hello, amount = r["domain"], f"Hello{' ' + r['who'].split()[0] if r['who'] else ''},", r["amount"]
        ask = r["asking"] or (suggest or {}).get("price")
        least = r["floor"] or (suggest or {}).get("low")
        usd = lambda v: f"${v:,.0f}"  # noqa: E731
        end = "\n\nPayment can go through an escrow service, so your money is only released once the name is in your account.\n\nBest regards"
        out = []
        add = lambda kind, title, text, price=None: out.append({"kind": kind, "title": title, "price": price, "subject": f"Re: {d}", "text": f"{hello}\n\n{text}{end if kind in ('accept', 'counter', 'price') else chr(10) * 2 + 'Best regards'}"})  # noqa: E731
        if r["status"] == "answered":
            add("follow", "Follow up", f"I wanted to check whether you are still interested in {d}."
                + (f" My price of {usd(r['reply'])} still stands." if r["reply"] else "") + " If your plans changed, a short note is enough.")
        if amount and least and amount >= least:
            add("accept", f"Accept {usd(amount)}", f"Thank you for your offer. I accept {usd(amount)} for {d}. Tell me which name to put on the invoice, and I will prepare the sale.", amount)
        if amount and ask and amount < ask:
            meet = max(least or 0, (amount + ask) / 2) if amount >= ask * .25 else ask
            step = 10 ** max(1, len(str(int(meet))) - 2)
            meet = round(meet / step) * step or meet
            add("counter", f"Counter with {usd(meet)}", f"Thank you for your offer of {usd(amount)} for {d}. I can't let it go for that, but I would accept {usd(meet)}. "
                f"This price is good for the next 14 days.", meet)
        if not amount:
            if ask:
                add("price", f"Give your price, {usd(ask)}", f"Thank you for your interest in {d}. The name is for sale at {usd(ask)}. If you want it, I can prepare the sale today.", ask)
            add("ask", "Ask for their offer", f"Thank you for your interest in {d}. The name is for sale. What budget do you have in mind?")
        add("decline", "Decline politely", f"Thank you for your interest in {d}. The offer is too far from what I have in mind, so I will keep the name for now. "
            "You are welcome to come back if your budget changes.")
        return out

    async def remind(self, notifier) -> int:
        """Tell you once about each offer that waits."""
        rows = [r for r in self.rows() if r["due"] and not r["reminded"]]
        if rows:
            n = len(rows)
            await notifier.send("offer", f"{n} {'offer waits' if n == 1 else 'offers wait'} for you", "\n".join(
                f"{r['domain']}" + (f", ${r['amount']:,.0f}" if r["amount"] else "") + (f" from {r['who']}" if r["who"] else "") + f": {r['due'][0].lower()}{r['due'][1:]}."
                for r in rows) + "\n\nOpen Offers in DropCatch for ready-made replies.")
            for r in rows:
                self.db.update("offers", r["id"], reminded=now_iso())
        return len(rows)

    async def loop(self, notifier) -> None:
        await asyncio.sleep(100)
        while True:
            try:
                await self.remind(notifier)
            except Exception:  # noqa: BLE001
                log.exception("offer reminders failed")
            await asyncio.sleep(3600)

    def by_name(self) -> dict[str, dict]:
        """name -> {"offer": the best recent one or None, "asked": how many people asked}"""
        since = (utcnow() - timedelta(days=RECENT)).isoformat()
        return {r["domain"]: {"offer": r["best"], "asked": r["n"], "last_asked": r["last"]} for r in self.db.q(
            "SELECT domain, MAX(amount) best, COUNT(*) n, MAX(at) last FROM offers WHERE at > ? GROUP BY domain", (since,))}

    def summary(self) -> dict:
        r = self.db.one("SELECT COUNT(*) n, SUM(status='open') open, MAX(amount) best FROM offers")
        return {"total": r["n"], "open": r["open"] or 0, "best": r["best"]}
