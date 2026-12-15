"""Command-line interface."""

from __future__ import annotations

import argparse
import asyncio
import csv
import logging
import sys
from datetime import datetime, timezone

from . import __version__
from .catcher import Catcher
from .config import load
from .db import Store
from .rdap import RdapClient
from .registrars import REGISTRARS


def _build(args):
    cfg = load(args.config)
    store = Store(args.db or cfg.database)
    return cfg, store


def _registrars(cfg):
    regs = []
    for name, opts in cfg.registrars.items():
        if name not in REGISTRARS:
            sys.exit(f"unknown registrar '{name}' (choose from {', '.join(REGISTRARS)})")
        regs.append(REGISTRARS[name](**opts))
    return regs


def _fmt_drop(dt: datetime | None) -> str:
    if not dt:
        return "-"
    delta = dt - datetime.now(timezone.utc)
    hours = delta.total_seconds() / 3600
    rel = f"in {hours:.1f}h" if abs(hours) < 48 else f"in {hours / 24:.1f}d"
    if hours < 0:
        rel = f"{-hours:.1f}h ago" if abs(hours) < 48 else f"{-hours / 24:.1f}d ago"
    return f"{dt:%Y-%m-%d %H:%M}Z ({rel})"


def cmd_add(args):
    _, store = _build(args)
    for d in args.domains:
        store.add(d, args.max_price, args.priority)
        print(f"watching {d}")


def cmd_import(args):
    """CSV with a 'domain' column (others optional: max_price, priority), or one domain per line."""
    _, store = _build(args)
    n = 0
    with open(args.file, newline="") as f:
        sample = f.read(2048)
        f.seek(0)
        if "domain" in sample.splitlines()[0].lower():
            for row in csv.DictReader(f):
                row = {k.lower().strip(): v for k, v in row.items()}
                d = (row.get("domain") or "").strip()
                if not d:
                    continue
                mp = row.get("max_price")
                store.add(d, float(mp) if mp else args.max_price, int(row.get("priority") or 0))
                n += 1
        else:
            for line in f:
                d = line.strip().split(",")[0]
                if d and "." in d:
                    store.add(d, args.max_price)
                    n += 1
    print(f"imported {n} domains")


def cmd_remove(args):
    _, store = _build(args)
    for d in args.domains:
        print(f"removed {d}" if store.remove(d) else f"{d} was not on the watchlist")


def cmd_list(args):
    _, store = _build(args)
    items = store.all(args.status)
    if not items:
        print("watchlist is empty")
        return
    print(f"{'DOMAIN':32} {'STAGE':15} {'STATUS':9} {'MAX$':>7}  ESTIMATED DROP")
    for it in items:
        mp = f"{it.max_price:.2f}" if it.max_price is not None else "-"
        print(f"{it.domain:32} {it.stage:15} {it.status:9} {mp:>7}  {_fmt_drop(it.estimated_drop)}")


def cmd_check(args):
    async def go():
        rdap = RdapClient()
        try:
            for d in args.domains:
                st = await rdap.lookup(d)
                print(f"{st.domain}\n  stage:    {st.stage.value}\n  statuses: {', '.join(st.statuses) or '-'}"
                      f"\n  expires:  {st.expires or '-'}\n  drop:     {_fmt_drop(st.estimated_drop)}"
                      f"\n  note:     {st.note}")
        finally:
            await rdap.aclose()
    asyncio.run(go())


def cmd_refresh(args):
    cfg, store = _build(args)

    async def go():
        rdap = RdapClient()
        try:
            await Catcher(store, rdap, _registrars(cfg), cfg.catch).refresh(args.domains or None)
        finally:
            await rdap.aclose()
    asyncio.run(go())
    cmd_list(argparse.Namespace(**{**vars(args), "status": None}))


def cmd_run(args):
    cfg, store = _build(args)
    regs = _registrars(cfg)
    print(f"DropCatch running with registrars: {', '.join(r.name for r in regs)} "
          f"(strategy={cfg.catch.strategy}). Ctrl-C to stop.")

    async def go():
        rdap = RdapClient()
        try:
            await Catcher(store, rdap, regs, cfg.catch).run_forever(args.tick)
        finally:
            await rdap.aclose()
    try:
        asyncio.run(go())
    except KeyboardInterrupt:
        print("stopped")


def cmd_snipe(args):
    """Catch one domain right now: poll until it is free, then register."""
    cfg, store = _build(args)
    store.add(args.domain, args.max_price)
    cfg.catch.window_minutes = args.minutes

    async def go():
        rdap = RdapClient()
        try:
            c = Catcher(store, rdap, _registrars(cfg), cfg.catch)
            item = store.get(args.domain)
            item.estimated_drop = datetime.now(timezone.utc)
            return await c.catch(item)
        finally:
            await rdap.aclose()
    ok = asyncio.run(go())
    print("CAUGHT" if ok else "not caught")
    sys.exit(0 if ok else 1)


def cmd_log(args):
    _, store = _build(args)
    for r in store.attempts(args.domain):
        print(f"{r['at']}  {r['registrar']:10} {'OK ' if r['ok'] else 'ERR'} {r['message']}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="dropcatch", description="Catch expiring domains as they drop.")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("-c", "--config", default="dropcatch.toml", help="config file (default: dropcatch.toml)")
    p.add_argument("--db", help="override database path")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("add", help="add domains to the watchlist")
    s.add_argument("domains", nargs="+")
    s.add_argument("--max-price", type=float)
    s.add_argument("--priority", type=int, default=0)
    s.set_defaults(fn=cmd_add)

    s = sub.add_parser("import", help="import a CSV / text list of domains (e.g. a pending-delete list)")
    s.add_argument("file")
    s.add_argument("--max-price", type=float)
    s.set_defaults(fn=cmd_import)

    s = sub.add_parser("remove", help="remove domains from the watchlist")
    s.add_argument("domains", nargs="+")
    s.set_defaults(fn=cmd_remove)

    s = sub.add_parser("list", help="show the watchlist")
    s.add_argument("--status", choices=["watching", "caught", "lost", "error"])
    s.set_defaults(fn=cmd_list)

    s = sub.add_parser("check", help="look up domains' lifecycle stage and drop date (no DB)")
    s.add_argument("domains", nargs="+")
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("refresh", help="re-read RDAP for watched domains")
    s.add_argument("domains", nargs="*")
    s.set_defaults(fn=cmd_refresh)

    s = sub.add_parser("run", help="run the catcher daemon")
    s.add_argument("--tick", type=float, default=30.0, help="seconds between scheduler ticks")
    s.set_defaults(fn=cmd_run)

    s = sub.add_parser("snipe", help="catch a single domain now")
    s.add_argument("domain")
    s.add_argument("--minutes", type=int, default=60, help="how long to keep trying")
    s.add_argument("--max-price", type=float)
    s.set_defaults(fn=cmd_snipe)

    s = sub.add_parser("log", help="show registration attempts for a domain")
    s.add_argument("domain")
    s.set_defaults(fn=cmd_log)

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    args.fn(args)


if __name__ == "__main__":
    main()
