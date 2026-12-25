"""How long each variant takes from the start of the program to the window, the page and its first paint."""
import json, os, random, re, statistics as st, subprocess, sys, tempfile, time
from datetime import datetime
from pathlib import Path
sys.path.insert(0, "."); ROUNDS = int(sys.argv[1]); VARIANTS = sys.argv[2].split(",")
def setup(db):
    from dropcatch.web.app import create_app
    from dropcatch import auth
    a = create_app(str(db), start_services=False); s = a.state.svc
    for k in ("boost", "brands", "closeouts", "droplists", "feed_godaddy", "geo", "namebio", "learning", "short", "words"): s.db.set_setting(k, {**(s.db.setting(k) or {}), "enabled": False})
    s.db.set_setting("updates", {"check": False, "auto": False})
    from fastapi.testclient import TestClient
    TestClient(a, headers={"x-requested-with": "dropcatch"}).post("/api/auth/setup", json={"username": "admin", "password": "correct horse"})
    r = random.Random(1); w = "river house car pet green blue tax home loan city smart cloud data fast gold sun moon star tree food shop travel law".split()
    names = sorted({r.choice(w) + r.choice(w) + (r.choice(w) if r.random() < .4 else "") + ".com" for _ in range(2000)})[:1200]
    rows = [{"domain": d, "score": 90 - i % 45, "grade": "B", "type": "keyword", "words": ["a", "b"], "verdict": "ok", "kind": "expiring", "source": "list", "status": "pending_delete", "drop_day": "2099-01-01"} for i, d in enumerate(names)]
    s.db.set_setting("droplists_state", {"ok": True, "ran_on": "2099-01-01", "total": 1200, "grades": {}, "days": {}, "sources": [], "rows": rows})
    s.db.close()
data = Path(tempfile.mkdtemp()); (data / "DropCatch").mkdir()
subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0,'exp'); sys.path.insert(0,'.'); sys.argv=['x','0','']; exec(open('exp/start.py').read().split('data = Path')[0]); setup(r'{data / 'DropCatch' / 'dropcatch.db'}')"], check=True)
LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),(\d{3}) \w+ dropcatch\.desktop(?:_old)?: (.*)$")
def once(variant):
    log = data / "log.txt"
    with open(log, "w") as f:
        t0 = time.time(); p = subprocess.Popen([sys.executable, "exp/variant.py"], env={**os.environ, "APPDATA": str(data), "VARIANT": variant, "PYTHONPATH": "."}, stdout=f, stderr=f)
        seen = None
        while time.time() - t0 < 60 and p.poll() is None:
            time.sleep(0.2); text = log.read_text(errors="replace")
            if "SEEN" in text: break
        p.kill(); p.wait()
    text = log.read_text(errors="replace"); out = {}
    for l in text.splitlines():
        if m := LINE.match(l):
            t = datetime.strptime(m[1], "%Y-%m-%d %H:%M:%S").timestamp() + int(m[2]) / 1000 - t0
            for k, w in (("starting", "starting:"), ("window", "coloured"), ("ready", "console ready"), ("loaded", "window loaded"), ("page", "part of the page")):
                if w in m[3]: out.setdefault(k, t)
        if l.startswith("SEEN"):
            r = json.loads(l[5:])
            if r and r.get("paint"): out["paint"] = r["start"] / 1000 + r["paint"] / 1000 - t0; out["text"] = r["text"]
            else: print(l)
    if "paint" not in out: print(variant, text[-1500:])
    time.sleep(1); return out
once(VARIANTS[0]); res = {v: [] for v in VARIANTS}  # the first one ever makes the browser's profile
for i in range(ROUNDS):
    for v in VARIANTS[i % len(VARIANTS):] + VARIANTS[:i % len(VARIANTS)]: res[v].append(once(v))
print("%-18s %s" % ("seconds after start", "  ".join("%9s" % k for k in ("starting", "window", "ready", "loaded", "page", "paint"))))
for v, rs in res.items():
    print("%-18s  %s   (letters on the page %s)" % (v, "  ".join("%9s" % ("%.2f" % st.median(x) if (x := [r[k] for r in rs if k in r]) else "-") for k in ("starting", "window", "ready", "loaded", "page", "paint")), {r.get("text") for r in rs}))
