"""What a name costs now, and what it costs to keep: asked at the registrar before you buy.

Some registrars name the renewal price in their answer. Where one doesn't, the usual renewal price of the extension
stands in, and is marked as such.
"""
from __future__ import annotations

import asyncio
import time

from . import known
from .db import DB
from .lanes import Lane
from .money import is_real
from .registrars.base import CheckResult
from .scoring.engine import context

HIGH_TIMES, HIGH_MORE = 2.0, 8.0  # a renewal at least twice the first year, and this many dollars more
SAME = ("com", "net")  # these cost the same whatever the name
LOOK, TURN, ANSWER = 0.5, 45.0, 12.0  # weight of a mere question in an account's queue (lanes.py), and the seconds to wait for its turn and its answer


def usual_renewal(domain: str) -> float | None:
    try:
        return round(float(context(domain).tld_info["renew"]), 2)
    except (KeyError, TypeError, ValueError):
        return None


def warning(price: float | None, renewal: float | None, premium: bool = False) -> str | None:
    if premium:
        return "A premium name: the registry sets its own price, often every year again"
    if price and renewal and renewal >= HIGH_TIMES * price and renewal - price >= HIGH_MORE:
        return f"Each further year costs {renewal / price:.0f} times the first one"
    return None


def too_dear(domain: str, account: str, renewal: float | None, premium: bool, most: float) -> str | None:
    """Why keeping this name would cost more a year than you want to pay, or None. Where the registrar doesn't say, the
    usual price of the extension stands in; a premium name has a price of its own, so nothing can stand in for that."""
    if renewal is None and premium:
        return f"a premium name, and {account} doesn't say what it costs a year"
    if renewal is not None and renewal > most:
        return f"renewal at {account} is ${renewal:,.2f} a year, over your limit of ${most:,.2f}"
    if renewal is None and (year := usual_renewal(domain)) and year > most:
        return f".{domain.partition('.')[2]} names usually renew at ${year:,.2f} a year, over your limit of ${most:,.2f}"
    return None


def _kept(db: DB, what: str) -> dict:
    """What was seen since the app was started."""
    got = getattr(db, what, None)
    if got is None:
        got = {}
        setattr(db, what, got)
    return got


async def quote(db: DB, reg, domain: str, rdap) -> dict:
    """What one name costs, and whether it is free: asked at the account."""
    return await _said(db, reg, domain, rdap, await reg.check(domain))


async def one_of_many(db: DB, reg, domain: str, rdap, ask) -> dict:
    """The same for one of the names you ticked. Many questions at once would use up what the account may ask in a minute,
    which a race may need. One question does for every .com or .net (`ask`, which keeps the answer): the registry says
    whether the name is free. The others wait for their turn in the account's queue, where every order goes first. While
    names race through the account it isn't asked at all: then the last price there stands in, marked as such."""
    asked, chk = _kept(db, "_looked"), None
    if getattr(reg, "racing", 0):
        pass
    elif domain.partition(".")[2] in SAME:
        try:
            q = await asyncio.wait_for(ask(reg, domain), TURN)
            chk = CheckResult(None, q.price, renewal=q.renewal)
        except asyncio.TimeoutError:
            pass
    elif time.monotonic() - asked.get(reg.key, -1e9) >= getattr(reg, "check_gap", 0.0) and await (lane := Lane.of(reg)).turn(domain, LOOK, TURN):
        asked[reg.key] = time.monotonic()
        try:
            chk = await asyncio.wait_for(reg.check(domain), ANSWER)
        except asyncio.TimeoutError:
            pass
        finally:
            lane.release(domain)
    return await _said(db, reg, domain, rdap, chk or CheckResult(None))


async def registry(db: DB, rdap, domain: str) -> str | None:
    """Where the name stands, as the registry says. Kept for every list (known.py). None: no answer in time."""
    try:
        return known.heard(db, await asyncio.wait_for(rdap.lookup_any(domain), ANSWER))
    except Exception:  # noqa: BLE001 - no answer says nothing about the name
        return None


async def _said(db: DB, reg, domain: str, rdap, chk: CheckResult) -> dict:
    state = "available" if chk.available else None
    if not chk.available or not is_real(reg):  # the account doesn't say or says no, or it is the simulator, which calls every name free
        state = await registry(db, rdap, domain)
        if chk.available is None or not is_real(reg):
            chk.available = None if state is None else state == "available"
    return {**price(db, reg, domain, chk), "state": state}


def price(db: DB, reg, domain: str, chk: CheckResult) -> dict:
    """An account's answer in words for the screen, with what is known where it leaves something out."""
    tld = domain.partition(".")[2]
    costs = _kept(db, "_costs")  # (account, extension) -> what an ordinary name cost there last
    if chk.price is not None and not chk.premium:
        costs[reg.key, tld] = chk.price
    renewal, usual = chk.renewal, None
    if renewal is None:
        usual = renewal = usual_renewal(domain)
    cost = chk.price
    if cost is None and not chk.premium:
        r = db.one("SELECT cost FROM purchases WHERE registrar=? AND estimated=0 AND tld=? ORDER BY id DESC LIMIT 1", (reg.key, tld))
        cost = costs.get((reg.key, tld), r["cost"] if r else None)
    if chk.renewal is not None:
        _kept(db, "_renewals")[domain] = chk.renewal  # kept for the portfolio, should you buy it
    same = chk.currency == "USD" or usual is None  # the usual figure is in dollars
    return {"domain": domain, "registrar": reg.key, "label": reg.label, "available": chk.available, "price": cost, "price_guess": chk.price is None and cost is not None,
            "currency": chk.currency, "renewal": renewal, "renewal_usual": usual is not None, "premium": chk.premium, "message": chk.message,
            "warning": warning(cost if same else None, renewal, chk.premium)}
