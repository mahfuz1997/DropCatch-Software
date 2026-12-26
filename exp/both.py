"""The published program and the new build on one machine, in turns: how long a start takes, and a million names. both.py OLD_DIR NEW_DIR"""
import base64, http.cookiejar, io, json, os, re, statistics as st, subprocess, sys, tempfile, time, urllib.request, zipfile
from datetime import datetime
from pathlib import Path
import psutil
sys.path.insert(0, "packaging/windows"); from smoke_bulk import names
PROG = {"0.20.0": Path(sys.argv[1]), "new": Path(sys.argv[2])}; HOME = "http://127.0.0.1:3000"
DATA = {k: Path(tempfile.mkdtemp(prefix="dc-")).resolve() for k in PROG}
LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),(\d{3}) \w+ dropcatch\.desktop: (.*)$")
for k, d in DATA.items():
    subprocess.run([sys.executable, "packaging/windows/smoke_bulk.py", "quiet", str(d / "DropCatch" / "dropcatch.db")], check=True)
    (PROG[k] / "portable.txt").unlink(missing_ok=True)
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def ask(path, body=None, timeout=900):
    r = urllib.request.Request(HOME + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json", "X-Requested-With": "dropcatch"})
    with opener.open(r, timeout=timeout) as x: return json.loads(x.read())
def start(k):
    log = DATA[k] / "DropCatch" / "dropcatch.log"; before = log.stat().st_size if log.exists() else 0; t0 = time.time()
    p = subprocess.Popen([str(PROG[k] / "DropCatch.exe")], env={**os.environ, "APPDATA": str(DATA[k])}); out = {}
    while time.time() - t0 < 60 and "page" not in out:
        time.sleep(0.05); text = log.read_bytes()[before:].decode("utf-8", "replace") if log.exists() else ""
        for l in text.splitlines():
            if m := LINE.match(l):
                t = datetime.strptime(m[1], "%Y-%m-%d %H:%M:%S").timestamp() + int(m[2]) / 1000 - t0
                for name, w in (("window", "coloured"), ("loaded", "window loaded"), ("page", "part of the page")):
                    if w in m[3]: out.setdefault(name, t)
    if "page" not in out: print(k, "did not open:", text[-1500:])
    return p, out
def stop(p):
    me = psutil.Process(p.pid); all_ = [me, *me.children(recursive=True)]
    for x in all_:
        try: x.kill()
        except psutil.NoSuchProcess: pass
    psutil.wait_procs(all_, 10); time.sleep(1.5)
for k in PROG: p, o = start(k); time.sleep(6); stop(p); print(k, "first start ever:", {a: round(b, 2) for a, b in o.items()}, flush=True)
seen = {k: [] for k in PROG}
for i in range(5):
    for k in (list(PROG) if i % 2 else list(PROG)[::-1]): p, o = start(k); seen[k].append(o); time.sleep(0.5); stop(p)
for k, rows in seen.items(): print(f"{k:8} start to window {st.median(r['window'] for r in rows):.2f} s, to the page on the screen {st.median(r['page'] for r in rows):.2f} s   (page: {sorted(round(r['page'], 2) for r in rows)})", flush=True)
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z: z.writestr("drops.csv", "domain\n" + "\n".join(names(1_000_000)))
up = {"b64": base64.b64encode(buf.getvalue()).decode(), "filename": "drops.zip", "limit": 5000}; first, who, took = True, {"username": "admin", "password": "correct horse"}, {k: [] for k in PROG}
day = {"b64": base64.b64encode(("domain\n" + "\n".join(names(100_000))).encode()).decode(), "filename": "day.csv", "limit": 5000}
for i, k in enumerate(["0.20.0", "new", "new", "0.20.0"]):
    p, _ = start(k); time.sleep(5); ask("/api/auth/setup", who) if i < 2 else ask("/api/auth/login", who)
    t = time.time(); r = ask("/api/score", up); s = time.time() - t; me = psutil.Process(p.pid); kids = [x for x in me.children(recursive=True) if x.name() == "DropCatch.exe"]
    cpu = [sum(x.cpu_times()[:2]) for x in (me, *kids)]; took[k].append(s)
    print(f"{k:8} {r['total']:,} names in {s:.1f} s; grades {r['grades']}; processor time: main {cpu[0]:.0f} s, {len(kids)} workers {sum(cpu[1:]):.0f} s; memory {me.memory_info().rss / 1e6:.0f} + {sum(x.memory_info().rss for x in kids) / 1e6:.0f} MB; first row {r['rows'][0]['domain'] if isinstance(r['rows'][0], dict) else r['rows'][0]}", flush=True)
    time.sleep(20); print(f"{k:8} memory 20 s later {me.memory_info().rss / 1e6:.0f} MB", flush=True); stop(p)
    p, _ = start(k); time.sleep(5); ask("/api/auth/login", who); quick = []
    for _ in range(3): t = time.time(); ask("/api/score", day); quick.append(round(time.time() - t, 1))
    print(f"{k:8} 100,000 names just after a start: {quick[0]} s, again: {quick[1:]} s", flush=True)
    stop(p)
