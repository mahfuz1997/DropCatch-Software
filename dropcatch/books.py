"""Your names from Atom's portfolio file (the "names" CSV of its portfolio books), read into the Portfolio.

The file is read on this computer and sent nowhere. Empty cells and zeros never replace something you already have.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timezone

from .db import DB
from .money import Spending
from .names import normalize
from .quotes import usual_renewal
from .registrars import REGISTRARS

STATUS = {"": "owned", "held": "owned", "owned": "owned", "active": "owned", "listed": "owned", "leased": "owned",
          "sold": "sold", "expired": "gone", "dropped": "gone", "deleted": "gone", "let go": "gone", "gone": "gone"}
MONEY = ("purchase price", "purchase fees", "renewals paid", "other costs", "yearly renewal", "list price", "sale price", "selling fees", "lease received")
DATES = ("acquired", "expiry", "sold")
MOST = 20_000
plain = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731


def _key(name: str) -> str:
    """The registrar as the app knows it, else the name as written in the file."""
    want = plain(name)
    return next((k for k, r in REGISTRARS.items() if want and want in (plain(k), plain(r.label), re.sub(r"com$", "", plain(r.label)))), name.strip()[:80])


def _money(s: str) -> float | None:
    s = re.sub(r"[$,\s]|USD", "", s)
    if not s:
        return None
    v = float(s)
    if not 0 <= v < 1e9:
        raise ValueError(s)
    return v


def _date(s: str) -> str | None:
    s = s.strip()
    return datetime.strptime(s[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc).isoformat() if s else None


def read(text: str) -> dict:
    """{"rows": what each line says in the Portfolio's own terms, "bad": lines left out and why, "lease": lease income, which has no place here}."""
    text = text.lstrip("\ufeff")
    head = text.partition("\n")[0]
    table = csv.reader(io.StringIO(text, newline=""), delimiter=max(",;\t", key=head.count))
    try:
        cols = [c.strip().lower() for c in next(table, [])]
        if "domain" not in cols or not {"status", "purchase price", "acquired", "list price"} & set(cols):
            raise ValueError("this isn't Atom's portfolio file: its first line should start with Domain, Status, Bucket, Registrar, Acquired, Purchase price")
        lines = [dict(zip(cols, (c.strip() for c in line))) for line in table if any(c.strip() for c in line)]
    except csv.Error as e:
        raise ValueError(f"the file can't be read as CSV: {e}") from e
    if len(lines) > MOST:
        raise ValueError(f"the file has more than {MOST:,} names")
    rows, bad, lease = {}, [], 0.0
    for x in lines:
        name = x.get("domain", "")
        d, st = normalize(name), STATUS.get(x.get("status", "").lower())
        try:
            if not d:
                raise ValueError("not a domain name")
            if d in rows:
                raise ValueError("in the file twice")
            if not st:
                raise ValueError(f"unknown status {x['status'][:30]}")
            v = {}
            for kind, keys, how in (("amount", MONEY, _money), ("date", DATES, _date)):
                for k in keys:
                    try:
                        v[k] = how(x.get(k, ""))
                    except ValueError:
                        raise ValueError(f"{k}: {x[k][:20]} is not {'an amount' if kind == 'amount' else 'a date like 2026-12-24'}") from None
        except ValueError as e:
            bad.append({"domain": name[:80], "why": str(e)})
            continue
        lease += v["lease received"] or 0
        paid = [v[k] for k in ("purchase price", "purchase fees", "other costs") if v[k] is not None]
        bucket, tags = x.get("bucket", ""), x.get("tags", "")
        notes = "\n".join(filter(None, [x.get("notes", ""), tags and f"Tags: {tags}", bucket if bucket.lower() != "default" else ""]))
        rows[d] = {"domain": d, "status": st, "registrar": _key(x["registrar"]) if x.get("registrar") else None, "registered_at": v["acquired"], "expires": v["expiry"],
                   "cost": round(sum(paid), 2) if paid else None, "renewals": v["renewals paid"], "renewal": v["yearly renewal"], "asking": v["list price"],
                   "sold_price": round((v["sale price"] or 0) - (v["selling fees"] or 0), 2) if st == "sold" and v["sale price"] else None,  # after fees, as the Portfolio keeps it
                   "sold_at": v["sold"] if st == "sold" else None, "notes": notes[:2000] or None}
    return {"rows": list(rows.values()), "bad": bad, "lease": round(lease, 2)}


FIELDS = ("status", "registrar", "registered_at", "expires", "cost", "renewals", "renewal", "asking", "sold_price", "sold_at", "notes")


def _news(row: dict, old: dict) -> dict:
    """What the file would change in a name you already have."""
    day = lambda k, v: (v or "")[:10] if k in ("registered_at", "expires", "sold_at") else v  # noqa: E731
    return {k: row[k] for k in FIELDS if row[k] and day(k, row[k]) != day(k, old[k])}


def look(db: DB, text: str) -> dict:
    """Every name of the file with what adding it would do. Changes nothing."""
    got = read(text)
    have = {r["domain"]: r for r in db.q("SELECT * FROM portfolio")}
    for r in got["rows"]:
        old = have.get(r["domain"])
        r["have"] = old["status"] if old else None
        r["changes"] = sorted(_news(r, old)) if old else []
        r["older"] = bool(old and old["status"] != "owned" and r["status"] == "owned")  # sold here since: the file is behind
    got["new"] = sum(not r["have"] for r in got["rows"])
    return got


def take(db: DB, scores, text: str, names: list[str]) -> dict:
    """Put the chosen names in the Portfolio, all or none of them."""
    want = set(names)
    rows = [r for r in read(text)["rows"] if r["domain"] in want]
    have = {r["domain"]: r for r in db.q("SELECT * FROM portfolio")}
    new = [r for r in rows if r["domain"] not in have]
    known = {r["domain"]: r["score"] for r in db.among("SELECT domain, score FROM domain_scores WHERE domain IN", [r["domain"] for r in new])}
    if rest := [r["domain"] for r in new if r["domain"] not in known]:
        known.update({r["domain"]: r["score"] for r in scores.score_bulk(rest, keep=None)["rows"]})
    now, todo, updated = datetime.now(timezone.utc).isoformat(), [], 0
    for r in new:
        r = {**r, "renewals": r["renewals"] or 0, "renewal": r["renewal"] or usual_renewal(r["domain"]), "score": known.get(r["domain"]), "source": "atom",
             "asking_since": now if r["asking"] else None}
        todo.append((f"INSERT INTO portfolio({', '.join(r)}) VALUES ({','.join('?' * len(r))})", tuple(r.values())))
    for r in rows:
        if (old := have.get(r["domain"])) and (c := _news(r, old)):
            updated += 1
            if "cost" in c:
                c["estimated"] = 0
                todo.append(("UPDATE purchases SET cost=?, estimated=0 WHERE id=(SELECT MAX(id) FROM purchases WHERE domain=?)", (c["cost"], r["domain"])))
            if "asking" in c:  # the clock of the price plan starts again (advice.py)
                c.update(asking_since=now, cuts=0)
                if (old["floor"] or 0) > c["asking"]:
                    c["floor"] = None
            if "expires" in c:
                c["reminded"] = None
            if c.get("status") == "owned":
                c.update(sold_price=None, sold_at=None)
            todo.append((f"UPDATE portfolio SET {', '.join(f'{k}=?' for k in c)} WHERE domain=?", (*c.values(), r["domain"])))
    with db.together():
        for sql, args in todo:
            db.x(sql, args)
    Spending.of(db).fresh()
    return {"added": len(new), "updated": updated, "same": len(rows) - len(new) - updated}
