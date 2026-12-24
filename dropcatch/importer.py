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
    mine = {r["domain"] for r in db.q("SELECT domain FROM portfolio WHERE status='owned'")}
    score = {r["domain"]: r["score"] for r in db.among("SELECT domain, score FROM domain_scores WHERE domain IN", [r["domain"] for r in rows])}
    old, new = [r for r in rows if r["domain"] in mine], [r for r in rows if r["domain"] not in mine]
    db.many("UPDATE portfolio SET registrar=?, expires=COALESCE(?, expires), registered_at=COALESCE(registered_at, ?) WHERE domain=?",
            [(key, r.get("expires"), r.get("registered"), r["domain"]) for r in old], safe=True)
    db.many("INSERT INTO portfolio(domain, registrar, registered_at, expires, renewal, score, source, status) VALUES (?,?,?,?,?,?,'imported','owned') "
            "ON CONFLICT(domain) DO UPDATE SET registrar=excluded.registrar, registered_at=excluded.registered_at, expires=excluded.expires, status='owned', "
            "sold_price=NULL, sold_at=NULL, reminded=NULL",
            [(d := r["domain"], key, r.get("registered"), r.get("expires"), usual_renewal(d), score.get(d)) for r in new], safe=True)
    return {"added": len(new), "updated": len(old)}
