"""Where names stand now: yours, free, taken, or still to drop.

A list says what the registry answered when the list was made. Since then DropCatch may have bought a name, or seen someone
else take it. Every list is shown with what is known by now, so a name you just registered isn't offered as free elsewhere.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

from .clock import utcnow
from .db import DB, now_iso, parse_dt
from .lifecycle import DomainState

DAYS = 14  # what was seen longer ago says nothing about today's lists
STAGE_STATUS = {"available": "available", "active": "taken", "grace": "expired", "redemption": "redemption",
                "pending_delete": "pending_delete", "unknown": "unknown"}  # what a registry's answer (lifecycle.py) makes of a list's row
WATCHED = {"lost": "taken", "taken": "taken", "available": "available", "registering": "available", "needs_attention": "available",
           "secured": "available",  # by the simulator: a name you really bought is in your Portfolio
           "pending_delete": "pending_delete", "redemption": "redemption", "expired": "expired"}  # state of a watch -> of the name
UNSURE = (None, "", "not checked", "unknown")
FOR_SALE = ("for sale", "auction")  # someone sells it: what the registry says about such a name is no news
SOLD_AS = {"auction": "auction", "closeout": "for sale"}  # the kind of a name, on lists that hold only names for sale
DROPPING = ("expired", "redemption", "pending_delete")

News = dict[str, tuple[str, str]]


def remember(db: DB, *said: tuple[str, str | None, str | None]) -> None:
    """(name, state, when it drops): what the registry has just said. From now on every list goes by it."""
    at = now_iso()
    db.many("INSERT INTO seen(domain, status, at, drop_at) VALUES (?,?,?,?) ON CONFLICT(domain) DO UPDATE SET status=excluded.status, at=excluded.at, "
            "drop_at=excluded.drop_at", [(d, s, at, drop if s in DROPPING else None) for d, s, drop in said if s not in UNSURE])


def heard(db: DB, st: DomainState) -> str | None:
    """The same for the answer of one lookup. Returns the state its name is in, None where the registry didn't know."""
    s = STAGE_STATUS.get(st.stage.value)
    remember(db, (st.domain, s, st.estimated_drop.isoformat() if st.estimated_drop else None))
    return None if s in UNSURE else s


def news(db: DB) -> News:
    """What is known from a watch, a lookup or a purchase: name -> (state, when). The names you own are without a time: that
    counts more than anything a list says."""
    since, out, bought = (utcnow() - timedelta(days=DAYS)).isoformat(), {}, set()
    for d, status, at in db.q("SELECT domain, status, last_checked FROM watches WHERE last_checked > ?", (since,), plain=True):
        if status in WATCHED:
            out[d] = (WATCHED[status], at)
        if status == "secured":
            bought.add(d)
    for sql in ("SELECT domain, 'taken', MAX(at) FROM purchases WHERE at > ? GROUP BY domain",  # really bought: also when it left your Portfolio since
                "SELECT domain, status, at FROM seen WHERE at > ?"):
        for d, status, at in db.q(sql, (since,), plain=True):
            if d not in out or at > out[d][1]:
                out[d] = (status, at)
    for d, status in db.q("SELECT domain, status FROM portfolio", plain=True):
        if status == "owned":
            out[d] = ("secured", "")
        elif d in bought:  # sold or let go since: the watch that bought it says nothing about it now
            out.pop(d, None)
    return out


def asked(since: str | None) -> Callable[[dict], str]:
    """When the registry was asked about a row of a list that was finished at `since`. A name nobody asked about yet goes by
    what was seen up to a day before that."""
    since = since or ""
    before = (parse_dt(since) - timedelta(days=1)).isoformat() if since else ""
    return lambda r: r.get("checked") or (before if r.get("status") in UNSURE else since)


def now(status: str | None, at: str, x: tuple[str, str] | None) -> str | None:
    """The state to show: the list's own one, seen `at`, or the news about the name where that is newer."""
    if not x or (x[0] != "secured" and status in FOR_SALE):
        return status
    return x[0] if not x[1] or x[1] > at else status


def over(row: dict) -> bool:
    """The sale of this name has ended, so its list says nothing about it any more."""
    try:
        at = parse_dt(str(row["ends"]).replace("Z", "+00:00")) if row.get("ends") else None
    except ValueError:
        return False
    return bool(at) and at < utcnow()


def state(name: str, row: dict, seen: News) -> str | None:
    """Where one name stands, by its row on a list ({} for none) and what was seen since. None: nobody looked."""
    listed = None if over(row) else row.get("status") or SOLD_AS.get(row.get("kind"))
    x = now(listed, row.get("checked") or "", seen.get(name))
    return None if x in UNSURE else x


def onto(rows: list[dict], seen: News, since: str | None = None) -> list[dict]:
    """The rows of a list with the state their names are in now. The rows you give stay as they are."""
    if not seen:
        return rows
    out, when = [], asked(since)
    for r in rows:
        if (x := seen.get(r["domain"])) and (state := now(r.get("status"), when(r), x)) != r.get("status"):
            r = {**r, "status": state, **({"checked": x[1]} if x[1] else {})}
        out.append(r)
    return out
