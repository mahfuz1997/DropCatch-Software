"""What your names cost and brought in, by month and year, with a list of sales for the tax return.

Every figure is what you or the registrar entered. Nothing here is tax advice.
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict

from .clock import utcnow
from .db import DB


def build(db: DB, year: int | None = None) -> dict:
    own = db.q("SELECT * FROM portfolio")
    bought = db.q("SELECT domain, at, cost, estimated, registrar FROM purchases")
    seen = {r["domain"] for r in bought}
    bought += [{"domain": r["domain"], "at": r["registered_at"], "cost": r["cost"], "estimated": r["estimated"], "registrar": r["registrar"]}
               for r in own if r["cost"] and r["domain"] not in seen]
    renewed = db.q("SELECT domain, at, amount FROM ledger WHERE kind='renewal'")
    dated = defaultdict(float)
    for r in renewed:
        dated[r["domain"]] += r["amount"]
    undated = sum(max(0.0, (r["renewals"] or 0) - dated[r["domain"]]) for r in own)
    months: dict[str, dict] = {}
    m = lambda at: months.setdefault((at or "")[:7] or "unknown", {"names": 0, "bought": 0.0, "renewals": 0.0, "sold": 0, "revenue": 0.0})  # noqa: E731
    for r in bought:
        x = m(r["at"])
        x["names"] += 1
        x["bought"] += r["cost"] or 0
    for r in renewed:
        m(r["at"])["renewals"] += r["amount"]
    if undated > 0.005:
        m(None)["renewals"] += undated
    sales = []
    for r in own:
        if r["status"] == "sold":
            x = m(r["sold_at"])
            x["sold"] += 1
            x["revenue"] += r["sold_price"] or 0
            paid = (r["cost"] or 0) + (r["renewals"] or 0)
            sales.append({"domain": r["domain"], "bought_at": (r["registered_at"] or "")[:10], "sold_at": (r["sold_at"] or "")[:10], "cost": round(r["cost"] or 0, 2),
                          "renewals": round(r["renewals"] or 0, 2), "price": r["sold_price"] or 0, "profit": round((r["sold_price"] or 0) - paid, 2)})
    rows = [{"month": k, **{a: round(b, 2) for a, b in v.items()}, "net": round(v["revenue"] - v["bought"] - v["renewals"], 2)} for k, v in sorted(months.items(), key=lambda x: x[0] if x[0] != "unknown" else "", reverse=True)]
    years: dict[str, dict] = {}
    for r in rows:
        y = years.setdefault(r["month"][:4] if r["month"] != "unknown" else "unknown", {"names": 0, "bought": 0, "renewals": 0, "sold": 0, "revenue": 0, "net": 0})
        for k in y:
            y[k] = round(y[k] + r[k], 2)
    pick = str(year) if year else None
    return {"months": [r for r in rows if not pick or r["month"][:4] == pick], "years": [{"year": k, **v} for k, v in years.items()],
            "sales": sorted((s for s in sales if not pick or s["sold_at"][:4] == pick), key=lambda s: s["sold_at"], reverse=True),
            "estimated": sum(bool(r["estimated"]) for r in bought), "this": str(utcnow().year)}


def to_csv(rep: dict, what: str) -> str:
    rows = rep["sales"] if what == "sales" else rep["months"]
    keys = ["domain", "bought_at", "sold_at", "cost", "renewals", "price", "profit"] if what == "sales" else \
        ["month", "names", "bought", "renewals", "sold", "revenue", "net"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, keys, extrasaction="ignore", lineterminator="\r\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()
