"""Your names, read from your registrar accounts into the Portfolio. Only reads the accounts, and only when you ask."""
from __future__ import annotations

from .db import DB
from .money import is_real
from .quotes import usual_renewal


async def look(db: DB, pool, key: str) -> dict:
    """The names in one account, and which of them the Portfolio doesn't have yet."""
    reg = pool.get(key)
    if not reg.describe()["lists_names"]:
        raise ValueError(f"{reg.label} has no way to list your names here: paste them instead")
    if not is_real(reg):
        raise ValueError(f"{reg.label} is a test system: its names aren't real")
    try:
        rows = await reg.names()
    except Exception as e:  # noqa: BLE001 - shown as the registrar said it
        raise ValueError(f"{reg.label}: {e}" if isinstance(e, RuntimeError) else f"{reg.label} didn't answer ({type(e).__name__})") from e
    have = {r["domain"]: r for r in db.q("SELECT domain, status, registrar, expires FROM portfolio")}
    for r in rows:
        old = have.get(r["domain"])
        r["have"] = bool(old and old["status"] == "owned")
    return {"registrar": key, "label": reg.label, "rows": sorted(rows, key=lambda r: (r["have"], r["domain"])), "new": sum(not r["have"] for r in rows)}


def take(db: DB, key: str, rows: list[dict]) -> dict:
    """Put them in the Portfolio. A name already there only gets its registrar and expiry date."""
    added = updated = 0
    for r in rows:
        d = r["domain"]
        old = db.one("SELECT id, status FROM portfolio WHERE domain=?", (d,))
        if old and old["status"] == "owned":
            db.x("UPDATE portfolio SET registrar=?, expires=COALESCE(?, expires), registered_at=COALESCE(registered_at, ?) WHERE id=?",
                 (key, r.get("expires"), r.get("registered"), old["id"]))
            updated += 1
            continue
        score = db.one("SELECT score FROM domain_scores WHERE domain=?", (d,))
        db.x("INSERT INTO portfolio(domain, registrar, registered_at, expires, renewal, score, source, status) VALUES (?,?,?,?,?,?,'imported','owned') "
             "ON CONFLICT(domain) DO UPDATE SET registrar=excluded.registrar, registered_at=excluded.registered_at, expires=excluded.expires, status='owned', "
             "sold_price=NULL, sold_at=NULL, reminded=NULL", (d, key, r.get("registered"), r.get("expires"), usual_renewal(d), score["score"] if score else None))
        added += 1
    return {"added": added, "updated": updated}
