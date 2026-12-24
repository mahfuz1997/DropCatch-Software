"""The way from the first start to the first safe purchase, and how far you are. Only reads what is set up already."""
from __future__ import annotations

from .db import DB
from .registrars import REGISTRARS
from .registrars.base import contact_problems


def steps(db: DB, notifier) -> dict:
    accounts = [a for a in db.accounts(enabled_only=True) if a["registrar"] != "dryrun"]
    cls = [REGISTRARS[a["registrar"]] for a in accounts if a["registrar"] in REGISTRARS]
    contact, spend = db.setting("contact"), db.setting("spending")
    check = {r["key"]: r["level"] for r in (db.setting("precheck_state") or {}).get("rows") or [] if r.get("kind") == "account"}
    proven = db.one("SELECT COUNT(*) n FROM purchases")["n"]
    lists = db.setting("droplists_state", rows=False) or {}
    auto = db.one("SELECT COUNT(*) n FROM watches WHERE mode='auto'")["n"] + db.one("SELECT COUNT(*) n FROM schedules")["n"]
    rows = [
        ("lists", "Get today's drop lists", "Press Run now once. After that they come every day.", bool(lists.get("ok")), "drops", True),
        ("account", "Add a registrar account", "Names are bought through your own account at a registrar.", bool(accounts), "accounts", True),
        ("contact", "Fill in your contact details", "Some registrars put them on every name you register.", not contact_problems(contact), "settings",
         any(c.needs_contact for c in cls)),
        ("ready", "Check the account", "Tries the keys, the contact and the balance. Buys nothing.", any(v == "ok" for v in check.values()), "accounts", True),
        ("limits", "Set spending limits", "What the app may spend by itself in a day and a month.", bool(spend["limits"] and (spend["max_day"] or spend["names_day"])),
         "settings", True),
        ("alerts", "Get alerts", "By email or Telegram, so you hear about a catch when you are away.", notifier.configured(), "settings", True),
        ("trial", "Buy one cheap name", "The only full proof that an account works. The price is shown first.", proven > 0, "accounts", True),
        ("plan", "Plan your first catch", "Put a name from the Day plan on Auto-register.", auto > 0, "plan", True),
    ]
    out = [{"key": k, "title": t, "text": x, "done": d, "page": p} for k, t, x, d, p, need in rows if need]
    return {"steps": out, "done": sum(s["done"] for s in out), "total": len(out), "hidden": bool((db.setting("guide_state") or {}).get("hidden"))}
