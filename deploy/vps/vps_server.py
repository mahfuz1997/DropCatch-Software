"""DropCatch server mode for a VPS: the unchanged DropCatch app, wrapped with what a public server needs.

The desktop app is not modified in any way. This launcher runs the same app and adds, from the outside:
- no first-run page on the internet: the admin is created on the server's command line (the installer does it),
  so a stranger who finds the site first cannot claim it;
- slowed-down password guessing: 5 wrong logins from one address in 15 minutes, or 30 from all, means a wait;
- HTTPS-aware cookies (marked Secure behind the HTTPS proxy) and security headers;
- /healthz for Docker, systemd and uptime monitors;
- `backup`: a consistent copy of the database while the app keeps running.

Usage:  python vps_server.py serve            (settings from DROPCATCH_DB, DROPCATCH_HOST, DROPCATCH_PORT)
        python vps_server.py backup FOLDER --keep 14
        python vps_server.py admin            (create or reset the admin login)
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone

MAX_FAILS, MAX_FAILS_ALL, WINDOW = 5, 30, 15 * 60
SECURITY_HEADERS = [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"same-origin")]
SETUP_BLOCKED = ("On this server the admin account is created on the command line, not in the browser: "
                 "docker compose exec dropcatch python /app/vps_server.py admin")


class Throttle:
    def __init__(self):
        self.fails: dict[str, list[float]] = {}

    def _recent(self, key: str, now: float) -> list[float]:
        got = [t for t in self.fails.get(key, []) if now - t < WINDOW]
        if got:
            self.fails[key] = got
        else:
            self.fails.pop(key, None)
        return got

    def wait(self, ip: str, now: float) -> int:
        for key, limit in ((ip, MAX_FAILS), ("*", MAX_FAILS_ALL)):
            got = self._recent(key, now)
            if len(got) >= limit:
                return max(1, int(WINDOW - (now - got[-limit])))
        return 0

    def fail(self, ip: str, now: float) -> None:
        for key in (ip, "*"):
            self.fails.setdefault(key, []).append(now)

    def ok(self, ip: str) -> None:
        self.fails.pop(ip, None)


class VpsGuard:
    """ASGI wrapper around the DropCatch app; everything not listed here passes through untouched."""

    def __init__(self, app, db_path: str):
        self.app, self.db_path, self.throttle = app, db_path, Throttle()

    async def _json(self, send, status: int, body: dict, headers=()):
        data = json.dumps(body).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(data)).encode()),
                                (b"cache-control", b"no-store"), *SECURITY_HEADERS, *headers]})
        await send({"type": "http.response.body", "body": data})

    def _db_ok(self) -> bool:
        try:
            con = sqlite3.connect(self.db_path, timeout=5)
            con.execute("SELECT 1").fetchone()
            con.close()
            return True
        except sqlite3.Error:
            return False

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)  # lifespan: the app's own background services
        path, method = scope["path"], scope["method"]
        https = scope.get("scheme") == "https"
        ip = (scope.get("client") or ("?", 0))[0]
        if path == "/healthz":
            ok = self._db_ok()
            return await self._json(send, 200 if ok else 503, {"ok": ok})
        if path == "/api/auth/setup" and method == "POST":
            return await self._json(send, 403, {"detail": SETUP_BLOCKED})
        login = path == "/api/auth/login" and method == "POST"
        if login:
            wait = self.throttle.wait(ip, time.time())
            if wait:
                return await self._json(send, 429, {"detail": f"too many wrong attempts: try again in "
                                                              f"{max(1, round(wait / 60))} min"},
                                        [(b"retry-after", str(wait).encode())])

        async def wrapped(msg):
            if msg["type"] == "http.response.start":
                status = msg["status"]
                if login:
                    if status == 401:
                        self.throttle.fail(ip, time.time())
                    elif status == 200:
                        self.throttle.ok(ip)
                headers = []
                for k, v in msg.get("headers", []):
                    if https and k.lower() == b"set-cookie" and b"secure" not in v.lower():
                        v = v + b"; Secure"  # never sent over plain HTTP
                    headers.append((k, v))
                have = {k.lower() for k, _ in headers}
                headers += [h for h in SECURITY_HEADERS if h[0] not in have]
                if path.startswith("/api/") and b"cache-control" not in have:
                    headers.append((b"cache-control", b"no-store"))
                msg = {**msg, "headers": headers}
            await send(msg)

        return await self.app(scope, receive, wrapped)


def build(db_path: str):
    from dropcatch.web.app import create_app
    return VpsGuard(create_app(db_path), db_path)


def cmd_serve(args):
    import uvicorn
    from dropcatch import auth
    from dropcatch.db import DB
    if not auth.has_admin(DB(args.db)):
        print("No admin account yet: create it with  python /app/vps_server.py admin  (the installer does this)",
              flush=True)
    print(f"DropCatch server mode on {args.host}:{args.port}, database {args.db}", flush=True)
    uvicorn.run(build(args.db), host=args.host, port=args.port, proxy_headers=True,
                forwarded_allow_ips=os.environ.get("DROPCATCH_TRUSTED_PROXIES", "127.0.0.1"), log_level="warning")


def cmd_admin(args):
    from dropcatch.cli import main
    main(["--db", args.db, "reset-admin"] + (["--username", args.username] if args.username else []))


def cmd_backup(args):
    os.makedirs(args.folder, exist_ok=True)
    out = os.path.join(args.folder, f"dropcatch-backup-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.db")
    for f in os.listdir(args.folder):  # copies made before this were readable by everyone on the server
        if f.startswith("dropcatch-backup-") and f.endswith(".db"):
            os.chmod(os.path.join(args.folder, f), 0o600)
    os.close(os.open(out, os.O_CREAT | os.O_WRONLY, 0o600))  # holds registrar keys, so private from the start
    src, dst = sqlite3.connect(args.db), sqlite3.connect(out)
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    if args.keep:
        old = sorted(f for f in os.listdir(args.folder) if f.startswith("dropcatch-backup-") and f.endswith(".db"))
        for f in old[:-args.keep]:
            os.remove(os.path.join(args.folder, f))
    print(out)


def main(argv=None):
    p = argparse.ArgumentParser(prog="vps_server.py", description="DropCatch server mode for a VPS")
    p.add_argument("--db", default=os.environ.get("DROPCATCH_DB", "dropcatch.db"))
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run DropCatch (behind the HTTPS proxy)")
    s.add_argument("--host", default=os.environ.get("DROPCATCH_HOST", "127.0.0.1"))
    s.add_argument("--port", type=int, default=int(os.environ.get("DROPCATCH_PORT", "3000")))
    s.set_defaults(fn=cmd_serve)
    s = sub.add_parser("admin", help="create or reset the admin login")
    s.add_argument("--username")
    s.set_defaults(fn=cmd_admin)
    s = sub.add_parser("backup", help="copy the database safely while the app runs")
    s.add_argument("folder")
    s.add_argument("--keep", type=int, help="keep only the newest N backups in the folder")
    s.set_defaults(fn=cmd_backup)
    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
