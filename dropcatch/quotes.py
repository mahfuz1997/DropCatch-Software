"""What a name costs now, and what it costs to keep: asked at the registrar before you buy.

Some registrars name the renewal price in their answer. Where one doesn't, the usual renewal price of the extension
stands in, and is marked as such.
"""
from __future__ import annotations

from .db import DB
from .scoring.engine import context

HIGH_TIMES, HIGH_MORE = 2.0, 8.0  # a renewal at least twice the first year, and this many dollars more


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


async def quote(db: DB, reg, domain: str) -> dict:
    chk = await reg.check(domain)
    renewal, usual = chk.renewal, None
    if renewal is None:
        usual = renewal = usual_renewal(domain)
    price = chk.price
    guess = price is None
    if guess:
        r = db.one("SELECT cost FROM purchases WHERE registrar=? AND estimated=0 AND tld=? ORDER BY id DESC LIMIT 1", (reg.key, domain.partition(".")[2]))
        price = r["cost"] if r else None
    if chk.renewal is not None:
        seen = getattr(db, "_renewals", None)
        if seen is None:
            seen = db._renewals = {}
        seen[domain] = chk.renewal  # kept for the portfolio, should you buy it
    same = chk.currency == "USD" or usual is None  # the usual figure is in dollars
    return {"domain": domain, "registrar": reg.key, "label": reg.label, "available": chk.available, "price": price, "price_guess": guess and price is not None,
            "currency": chk.currency, "renewal": renewal, "renewal_usual": usual is not None, "premium": chk.premium, "message": chk.message,
            "warning": warning(price if same else None, renewal, chk.premium)}
