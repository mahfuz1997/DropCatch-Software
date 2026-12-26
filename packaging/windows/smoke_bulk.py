"""Build check: score a made-up list of N names through a running DropCatch.exe.

    python smoke_bulk.py quiet <database>     make a database that has the daily downloads switched off
    python smoke_bulk.py make  <file> <n>     write a CSV of n distinct names
    python smoke_bulk.py post  <port> <n>     score n names through the app's API (zip upload)
"""
import base64
import io
import json
import os
import random
import sys
import time
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone

WORDS = ("solar pet care smart home blue star law car shop green cloud data trip fit bank fresh gold "
         "line mark net point quick rock safe sky snow sun team tech true view wave wise zone").split()


def names(n: int) -> list[str]:
    rnd, out = random.Random(1), set()
    tlds = ["com"] * 6 + ["net", "org", "io", "info", "xyz"]
    while len(out) < n:
        out.add(f"{rnd.choice(WORDS)}{rnd.choice(WORDS)}{rnd.randint(0, 99999)}.{rnd.choice(tlds)}")
    return sorted(out)


def call(port: int, path: str, body: dict, opener) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "X-Requested-With": "dropcatch"})
    with opener.open(req, timeout=900) as r:
        return json.loads(r.read())


def quiet(path: str) -> None:
    """This checks the program. A first day would ask the sites with the lists, and the registries, thousands of things."""
    from dropcatch.db import DB
    from dropcatch.web.app import create_app
    os.makedirs(os.path.dirname(path), exist_ok=True)
    create_app(path, start_services=False)  # first: a new database gets its lists here
    db = DB(path)
    for key in ("droplists", "namebio", "namehot", "blocklist", "learning"):
        db.set_setting(key, {**(db.setting(key) or {}), "enabled": False})
    db.set_setting("updates", {**db.setting("updates"), "check": False})
    db.set_setting("droptimes", {**db.setting("droptimes"), "focus": False})
    db.set_setting("catchers_state", {"day": (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()})  # it has yesterday's already


if __name__ == "__main__":
    if sys.argv[1] == "quiet":
        sys.exit(quiet(sys.argv[2]))
    cmd, where, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
    if cmd == "make":
        with open(where, "w") as f:
            f.write("domain\n" + "\n".join(names(n)))
        sys.exit(0)
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    call(int(where), "/api/auth/setup", {"username": "admin", "password": "correct horse"}, opener)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("drops.csv", "domain\n" + "\n".join(names(n)))
    t = time.time()
    res = call(int(where), "/api/score", {"b64": base64.b64encode(buf.getvalue()).decode(),
                                         "filename": "drops.zip", "limit": 5000}, opener)
    print(f"scored {res['total']:,} names in {time.time() - t:.1f}s; grades {res['grades']}")
    if res["total"] != n or len(res["rows"]) != 5000:
        sys.exit("wrong result")
