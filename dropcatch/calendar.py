"""What happens when: renewals of your names, drops you wait for, closeout price alerts and offers to come back to.

The same dates go into a calendar file (.ics) that Google Calendar, Outlook and Apple Calendar import. Every entry keeps
its own number, so importing the file again moves entries instead of adding them twice.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .clock import utcnow
from .db import DB, parse_dt
from .registrars import REGISTRARS

KINDS = {"renewal": "Renewals", "drop": "Drops", "closeout": "Closeouts", "offer": "Offers"}
PAST = 31  # days


def events(db: DB, kinds: list[str] | None = None) -> list[dict]:
    since, out = (utcnow() - timedelta(days=PAST)).isoformat(), []

    def add(kind, ref, at, domain, title, text="", whole_day=False):
        if at and at >= since and (not kinds or kind in kinds):
            out.append({"kind": kind, "id": f"{kind}-{ref}", "at": at, "day": at[:10], "domain": domain, "title": title, "text": text, "all_day": whole_day})

    for r in db.q("SELECT id, domain, registrar, expires, renewal FROM portfolio WHERE status='owned' AND expires IS NOT NULL"):
        add("renewal", r["id"], r["expires"], r["domain"], f"Renew {r['domain']}",
            " · ".join(x for x in (REGISTRARS[r["registrar"]].label if r["registrar"] in REGISTRARS else r["registrar"] or "", f"${r['renewal']:,.2f}" if r["renewal"] else "") if x), True)
    seen = set()
    for r in db.q("SELECT id, domain, start_at, end_at, expected_at, status, registrar FROM schedules WHERE status IN ('queued', 'armed', 'running', 'paused')"):
        at = parse_dt(r["expected_at"]) or parse_dt(r["start_at"]) + timedelta(minutes=5)
        seen.add(r["domain"])
        add("drop", f"s{r['id']}", at.isoformat(), r["domain"], f"{r['domain']} drops", "Paused" if r["status"] == "paused" else "DropCatch races for it")
    for r in db.q("SELECT id, domain, estimated_drop, mode, confidence FROM watches WHERE estimated_drop IS NOT NULL AND status IN "
                  "('pending_delete', 'redemption', 'expired', 'queued')"):
        if r["domain"] not in seen:
            seen.add(r["domain"])
            add("drop", f"w{r['id']}", r["estimated_drop"], r["domain"], f"{r['domain']} drops",
                ("Auto-register" if r["mode"] == "auto" else "You are told when it is free") + (", estimated" if r["confidence"] != "high" else ""))
    for r in db.q("SELECT id, domain, drop_at, service FROM backorders WHERE status='placed' AND drop_at IS NOT NULL"):
        if r["domain"] not in seen:
            seen.add(r["domain"])
            add("drop", f"b{r['id']}", r["drop_at"], r["domain"], f"{r['domain']} drops", f"Backordered at {r['service']}")
    for r in db.q("SELECT domain, source, target, due_at, link FROM closeout_alerts WHERE status IN ('waiting', 'set')"):
        add("closeout", f"{r['source']}-{r['domain']}", r["due_at"], r["domain"], f"{r['domain']} reaches ${r['target']:g}", r["link"] or "")
    for r in db.q("SELECT id, domain, who, remind_at FROM offers WHERE remind_at IS NOT NULL AND status IN ('open', 'answered', 'accepted', 'paid')"):
        add("offer", r["id"], r["remind_at"], r["domain"], f"Come back to {r['who'] or 'the buyer'} about {r['domain']}", "", True)
    return sorted(out, key=lambda e: e["at"])


def _text(s: str) -> str:
    return str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Lines of at most 75 bytes, as the format asks."""
    out, raw = [], line.encode()
    while len(raw) > 74:
        cut = 74
        while raw[cut] & 0xC0 == 0x80:  # not in the middle of a letter
            cut -= 1
        out.append(raw[:cut].decode())
        raw = b" " + raw[cut:]
    return "\r\n".join([*out, raw.decode()])


def ics(rows: list[dict]) -> str:
    stamp = utcnow().strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//DropCatch//Calendar//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH", "X-WR-CALNAME:DropCatch"]
    for e in rows:
        at: datetime = parse_dt(e["at"]).astimezone(timezone.utc)
        lines += ["BEGIN:VEVENT", f"UID:{e['id']}@dropcatch.local", f"DTSTAMP:{stamp}"]
        if e["all_day"]:
            lines += [f"DTSTART;VALUE=DATE:{at:%Y%m%d}", f"DTEND;VALUE=DATE:{at + timedelta(days=1):%Y%m%d}", "TRANSP:TRANSPARENT"]
        else:
            lines += [f"DTSTART:{at:%Y%m%dT%H%M%SZ}", f"DTEND:{at + timedelta(minutes=15):%Y%m%dT%H%M%SZ}"]
        lines += [f"SUMMARY:{_text(e['title'])}", f"DESCRIPTION:{_text(e['text'])}", f"CATEGORIES:{KINDS[e['kind']]}"]
        alarm = {"renewal": "-P7D", "drop": "-PT15M", "closeout": "-PT15M"}.get(e["kind"])
        if alarm:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_text(e['title'])}", f"TRIGGER:{alarm}", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(map(_fold, lines)) + "\r\n"
