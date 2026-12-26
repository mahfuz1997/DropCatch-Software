"""Command-line interface. `dropcatch serve` runs the web console; the rest work headless."""

from __future__ import annotations

import argparse
import csv
import asyncio
import getpass
import json
import logging
import os
import sys
from datetime import timedelta
from pathlib import Path

from . import __version__, auth
from .db import DB, mask
from .engine import Racer, RegistrarPool, utcnow
from .rdap import RdapClient
from .registrars import REGISTRARS


def cmd_serve(args):
    import uvicorn

    from .web.app import create_app

    if args.host not in ("127.0.0.1", "localhost"):
        print(f"WARNING: listening on {args.host}. Put HTTPS in front of it before using it over a network.")
    if not auth.has_admin(DB(args.db)):
        print("First run: open the console in your browser to create the admin account.")
    print(f"DropCatch console: http://{args.host}:{args.port}")
    uvicorn.run(create_app(args.db), host=args.host, port=args.port, log_level="info" if args.verbose else "warning")


def cmd_reset_admin(args):
    db = DB(args.db)
    user = args.username or input("Admin username [admin]: ").strip() or "admin"
    pw = getpass.getpass("New password (8+ characters): ")
    if pw != getpass.getpass("Repeat password: "):
        sys.exit("passwords do not match")
    try:
        auth.set_admin(db, user, pw)
    except ValueError as e:
        sys.exit(str(e))
    print(f"admin '{user}' set; all sessions were signed out")


def cmd_check(args):
    async def go():
        rdap = RdapClient()
        try:
            for d in args.domains:
                try:
                    st = await rdap.lookup_any(d)
                except Exception as e:  # noqa: BLE001
                    print(f"{d}\n  lookup failed: {e}")
                    continue
                print(f"{st.domain}\n  stage:      {st.stage.value}  (via {st.source})"
                      f"\n  statuses:   {', '.join(st.statuses) or '-'}\n  expires:    {st.expires or '-'}"
                      f"\n  drop:       {st.estimated_drop or '-'}\n  confidence: {st.confidence or '-'}"
                      f"\n  note:       {st.note}")
        finally:
            await rdap.aclose()
    asyncio.run(go())


def _read_domains(args) -> list[str]:
    out = list(args.domains or [])
    if getattr(args, "file", None):
        with open(args.file) as f:
            for line in f:
                for part in line.replace(",", " ").split():
                    if "." in part and part.lower() != "domain":
                        out.append(part)
    return out


def cmd_score(args):
    from .scoring.ready import use
    from .scoring.service import ScoreService, extract_domains

    db = DB(args.db)
    use(Path(args.db).resolve().parent)  # the ready-made word tables, if the app has put them there
    svc = ScoreService(db)
    names = list(args.domains or [])
    if args.file:
        with open(args.file, "rb") as f:
            names += extract_domains(f.read(), args.file)
    for path in args.sales or []:
        with open(path, encoding="utf-8", errors="replace") as f:
            res = svc.import_sales(f.read())
        print(f"imported {res['kind']} sales statistics: {res['rows']:,} rows", file=sys.stderr)
    if args.metrics:
        with open(args.metrics, encoding="utf-8", errors="replace") as f:
            print(f"imported numbers for {svc.import_metrics(f.read())} domain(s)", file=sys.stderr)
    if not names:
        if args.sales:
            return
        sys.exit("give domains or --file")
    if args.explain:
        for d in names:
            s = svc.score(d)
            print(f"{s.domain}  {s.score} {s.grade}  {s.type}  {s.verdict}")
            for r in s.factors:
                if r["pillar"] != "info" or r["note"]:
                    print(f"   {r['points']:+6.1f}  {r['name']}: {r['note']}")
        return
    res = svc.score_bulk(names, keep=args.top or None, min_score=args.min)
    print(f"scored {res['total']:,} names; {len(res['rows']):,} at {args.min:g}+", file=sys.stderr)
    out = csv.writer(sys.stdout)
    out.writerow(["domain", "score", "grade", "type", "words", "verdict"])
    for r in res["rows"]:
        out.writerow([r["domain"], r["score"], r["grade"], r["type"], " ".join(r["words"]), r["verdict"]])


def cmd_watch(args):
    from .jobs import Scheduler, Watcher
    from .notify import Notifier

    db = DB(args.db)
    pool = RegistrarPool(db)
    n = Notifier(db)
    from .names import clean
    names, bad = clean(_read_domains(args))
    for b in bad:
        print(f"skipped (not a domain name): {b}", file=sys.stderr)
    try:
        added = Watcher(db, pool, n, None, Scheduler(db, pool, n)).add(
            names, args.every, args.registrar, args.mode, not args.no_window, args.max_price,
            min_score=args.min_score)
    except (KeyError, ValueError) as e:
        sys.exit(str(e))
    print(f"watching {added} domain(s); run `dropcatch serve` to keep them checked")


def cmd_daily(args):
    from .feeds import FeedService
    from .scoring.ready import use
    from .scoring.service import ScoreService
    from .shelf import download

    db = DB(args.db)
    use(Path(args.db).resolve().parent)
    feed = FeedService(db, ScoreService(db), None, None)
    cfg = feed.config()
    if args.min is not None:
        cfg["min_score"] = args.min
    if args.top is not None:
        cfg["top"] = args.top
    path = args.file
    if not path:
        import tempfile
        fd, path = tempfile.mkstemp(prefix="dropcatch-godaddy-", suffix=".zip")
        os.close(fd)
        print("downloading GoDaddy's expired-auction list...", file=sys.stderr)
        asyncio.run(download(feed.url, path))
    try:
        res = feed._score(path, cfg)
    finally:
        if not args.file:
            os.remove(path)
    print(f"scored {res['total']:,} names; {len(res['rows'])} at {cfg['min_score']}+", file=sys.stderr)
    out = csv.writer(sys.stdout)
    out.writerow(["domain", "score", "grade", "type", "auction", "price", "bids", "ends", "value", "link"])
    for r in res["rows"]:
        out.writerow([r["domain"], r["score"], r["grade"], r["type"], r.get("auction"), r.get("price"), r.get("bids"),
                      r.get("ends"), r.get("value"), r.get("link")])


def cmd_list(args):
    db = DB(args.db)
    rows = db.q("SELECT * FROM watches ORDER BY estimated_drop IS NULL, estimated_drop")
    if not rows:
        print("no watched domains")
    for r in rows:
        print(f"{r['domain']:32} {r['status']:15} drop≈{(r['estimated_drop'] or '-')[:16]:16} "
              f"{r['confidence'] or '':9} {r['registrar']}")
    sched = db.q("SELECT * FROM schedules WHERE status NOT IN ('caught','missed') ORDER BY start_at")
    if sched:
        print("\nscheduled windows:")
        for s in sched:
            print(f"  #{s['id']:<4} {s['domain']:30} {s['status']:8} {s['start_at'][:19]} → {s['end_at'][11:19]} "
                  f"{s['registrar']} @{s['interval_ms']}ms")


def cmd_race(args):
    db = DB(args.db)
    pool = RegistrarPool(db)
    from .names import clean
    domains, bad = clean(_read_domains(args))
    if bad:
        sys.exit(f"not a domain name: {', '.join(bad[:5])}")
    keys = args.registrar or [a["registrar"] for a in db.accounts(enabled_only=True)] or ["dryrun"]

    async def go():
        try:
            regs = [pool.get(k) for k in keys]
        except (KeyError, ValueError) as e:
            sys.exit(str(e))

        def show(domain, reg, res):
            print(f"{utcnow():%H:%M:%S.%f}"[:12], f"{domain:28} {reg.key:12} {res.status:13} "
                  f"{res.error_code or ''} {res.message[:60]}")

        rid = db.x("INSERT INTO races(domains, registrars, interval_ms, max_seconds, status, started_at) "
                   "VALUES (?,?,?,?, 'running', ?)",
                   (json.dumps(domains), json.dumps(keys), args.interval, args.seconds, utcnow().isoformat()))
        racer = Racer(db, "race", rid, domains, regs, args.interval, utcnow() + timedelta(seconds=args.seconds),
                      on_result=show, coupon=args.coupon)
        try:
            caught = await racer.run()
        finally:
            await pool.aclose()
        db.update("races", rid, status="caught" if caught else "finished", ended_at=utcnow().isoformat())
        return caught

    print(f"racing {len(domains)} domain(s) on {', '.join(keys)} every {args.interval} ms for {args.seconds}s")
    try:
        caught = asyncio.run(go())
    except KeyboardInterrupt:
        print("stopped")
        sys.exit(1)
    for d, r in caught.items():
        print(f"CAUGHT {d} via {r}")
    sys.exit(0 if caught else 1)


def cmd_account(args):
    db = DB(args.db)
    if args.action == "list":
        for a in db.accounts():
            print(f"{a['registrar']:14} {'on ' if a['enabled'] else 'off'} {mask(a['config'])}")
        if not db.accounts():
            print("no accounts. Registrars:", ", ".join(REGISTRARS))
        return
    cls = REGISTRARS.get(args.registrar)
    if not cls:
        sys.exit(f"unknown registrar; choose from {', '.join(REGISTRARS)}")
    if args.action == "remove":
        db.x("DELETE FROM accounts WHERE registrar=?", (args.registrar,))
        print("removed")
        return
    cfg = (db.account(args.registrar) or {}).get("config", {})
    for kv in args.values:
        k, _, v = kv.partition("=")
        cfg[k] = {"true": True, "false": False}.get(v.lower(), v)
    try:
        cls(contact=db.setting("contact"), **dict(cfg))
    except (ValueError, TypeError) as e:
        print("fields:", ", ".join(f"{f.name}{'' if f.required else ' (optional)'}" for f in cls.fields))
        sys.exit(str(e))
    db.save_account(args.registrar, cfg)
    print(f"{cls.label} saved")


def main(argv=None):
    p = argparse.ArgumentParser(prog="dropcatch", description="Catch expiring domains the moment they drop.")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--db", default="dropcatch.db", help="database file (default: dropcatch.db)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="run the web console and all background services")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=3000)
    s.set_defaults(fn=cmd_serve)

    s = sub.add_parser("reset-admin", help="set or reset the console's admin login")
    s.add_argument("--username")
    s.set_defaults(fn=cmd_reset_admin)

    s = sub.add_parser("check", help="registry lookup: stage, drop estimate, confidence")
    s.add_argument("domains", nargs="+")
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("watch", help="add domains to Auto-register")
    s.add_argument("domains", nargs="*")
    s.add_argument("-f", "--file", help="text/CSV file of domains (e.g. a pending-delete list)")
    s.add_argument("--registrar", default="dryrun")
    s.add_argument("--every", type=int, default=15, help="minutes between registry checks")
    s.add_argument("--mode", choices=["auto", "notify"], default="auto")
    s.add_argument("--max-price", type=float)
    s.add_argument("--no-window", action="store_true", help="don't auto-schedule a window at the predicted drop")
    s.add_argument("--min-score", type=float, help="auto-register only if the name scores at least this")
    s.set_defaults(fn=cmd_watch)

    s = sub.add_parser("score", help="score domains 0-100 like a domain investor (offline); CSV to stdout")
    s.add_argument("domains", nargs="*")
    s.add_argument("-f", "--file", help="drop list: text, CSV or zip")
    s.add_argument("--min", type=int, default=0, help="only print names scoring at least this")
    s.add_argument("--top", type=int, help="only the best N")
    s.add_argument("--metrics", help="CSV of numbers from other tools (backlinks, search volume, CPC...)")
    s.add_argument("--explain", action="store_true", help="show every parameter that counted")
    s.add_argument("--sales", action="append", help="import a keyword or extension sales-stats CSV (e.g. NameBio's); "
                   "kept in the database for later runs. Repeatable")
    s.set_defaults(fn=cmd_score)

    s = sub.add_parser("daily", help="download today's GoDaddy expired-auction list, score it, print the best (CSV)")
    s.add_argument("--min", type=int, help="keep names scoring at least this (default: your daily-list setting, 75)")
    s.add_argument("--top", type=int, help="keep at most this many (default: your daily-list setting, 100)")
    s.add_argument("--file", help="use a list you already downloaded (all_expiring_auctions.json.zip)")
    s.set_defaults(fn=cmd_daily)

    s = sub.add_parser("list", help="show watched domains and upcoming windows")
    s.set_defaults(fn=cmd_list)

    s = sub.add_parser("race", help="race a list right now from the terminal")
    s.add_argument("domains", nargs="*")
    s.add_argument("--coupon", help="coupon/promo code for this race (overrides each account's default)")
    s.add_argument("-f", "--file")
    s.add_argument("-r", "--registrar", action="append", help="repeatable; default: every enabled account")
    s.add_argument("--interval", type=int, default=500, help="milliseconds between ticks")
    s.add_argument("--seconds", type=int, default=300, help="stop after this long")
    s.set_defaults(fn=cmd_race)

    s = sub.add_parser("account", help="manage registrar accounts without the browser")
    s.add_argument("action", choices=["list", "set", "remove"])
    s.add_argument("registrar", nargs="?")
    s.add_argument("values", nargs="*", help="key=value pairs, e.g. api_key=XXX")
    s.set_defaults(fn=cmd_account)

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    args.fn(args)


if __name__ == "__main__":
    main()
