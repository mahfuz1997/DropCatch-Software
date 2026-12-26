"""The top of the real window on Windows, in every theme: small, stretched and maximised. One-off test. top.py PROGRAM_DIR LOOK_JS themes.json [ids]"""
import base64, ctypes, io, json, os, subprocess, sys, tempfile, time, urllib.request
from ctypes import wintypes as w
from pathlib import Path
import numpy as np, psutil, websocket
from PIL import Image, ImageGrab

u = ctypes.WinDLL("user32"); u.SetProcessDPIAware()
for f in ("FindWindowW", "GetWindow", "GetTopWindow"): getattr(u, f).restype = w.HWND
class DEVMODE(ctypes.Structure):
    _fields_ = [("name", w.WCHAR * 32), ("v", w.WORD), ("dv", w.WORD), ("size", w.WORD), ("extra", w.WORD), ("fields", w.DWORD), ("u", ctypes.c_byte * 16), ("a", w.SHORT * 5), ("form", w.WCHAR * 32), ("logp", w.WORD),
                ("bits", w.DWORD), ("width", w.DWORD), ("height", w.DWORD), ("flags", w.DWORD), ("freq", w.DWORD), ("rest", w.DWORD * 8)]
def screen(width, height):
    d = DEVMODE(); d.size = ctypes.sizeof(DEVMODE); d.width, d.height, d.fields = width, height, 0x80000 | 0x100000
    return u.ChangeDisplaySettingsW(ctypes.byref(d), 0)
print("screen before", u.GetSystemMetrics(0), u.GetSystemMetrics(1), "change says", screen(1920, 1080), flush=True); time.sleep(2)
print("screen now", u.GetSystemMetrics(0), u.GetSystemMetrics(1), flush=True)

look, themes = Path(sys.argv[2]).read_text(encoding="utf-8").split("=", 1)[1].strip().rstrip(";"), json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
themes = [("original", True), *((t["id"], t["dark"]) for t in themes)]
if len(sys.argv) > 4: themes = [t for t in themes if t[0] in sys.argv[4].split(",")]
data = Path(tempfile.mkdtemp(prefix="dc-")).resolve()
subprocess.run([sys.executable, "packaging/windows/smoke_bulk.py", "quiet", str(data / "DropCatch" / "dropcatch.db")], check=True)
log = data / "out.txt"; out = open(log, "w", encoding="utf-8")
p = subprocess.Popen([sys.executable, "-c", "import webview; webview.settings['REMOTE_DEBUGGING_PORT'] = 9333; from dropcatch.desktop import main; main()"], env={**os.environ, "APPDATA": str(data)}, stdout=out, stderr=out)
text = ""
for _ in range(240):
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    if "part of the page" in text: break
    time.sleep(0.25)
time.sleep(3)
from importlib.metadata import version
title = next((l for l in (f"DropCatch {v}" for v in (os.environ.get("VER", ""), "0.20.1", "0.20.2")) if u.FindWindowW(None, l)), None)
H = w.HWND(u.FindWindowW(None, title) or 0); print("window", title, "part of the page" in text, flush=True)
if "part of the page" not in text: print(text[-2000:])
page = next(x for x in json.loads(urllib.request.urlopen("http://127.0.0.1:9333/json", timeout=10).read()) if x["type"] == "page" and "127.0.0.1" in x["url"])
ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=30, suppress_origin=True)
n = 0
def cdp(method, **params):
    global n
    n += 1; ws.send(json.dumps({"id": n, "method": method, "params": params}))
    while True:
        m = json.loads(ws.recv())
        if m.get("id") == n:
            if "error" in m: raise RuntimeError(m["error"])
            return m["result"]
def js(code):
    r = cdp("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
    if "exceptionDetails" in r: raise RuntimeError(str(r["exceptionDetails"])[:500])
    return r["result"].get("value")
print("page", js("navigator.userAgent"), js("[innerWidth, innerHeight, devicePixelRatio].join()"), flush=True)
who = "{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'dropcatch'},body:JSON.stringify({username:'admin',password:'correct horse'})}"
if os.environ.get("STATE") == "run":  # names being raced and practice mode on, so all the buttons are there
    cdp("Page.enable"); cdp("Page.addScriptToEvaluateOnNewDocument", source="const f = window.fetch; window.fetch = async (...a) => { const r = await f(...a); if (!r.ok || r.status !== 200 || !String(a[0]?.url ?? a[0]).includes('/api/summary')) return r; const j = await r.clone().json(); j.active_runs = 2; j.practice = true; const h = new Headers(r.headers); h.delete('content-length'); h.delete('content-encoding'); return new Response(JSON.stringify(j), { status: 200, headers: h }); };")
js(f"(async()=>{{for (const x of ['setup','login']) await fetch('/api/auth/'+x,{who})}})()")
def rect(h, client=False):
    r = w.RECT()
    if not client: u.GetWindowRect(h, ctypes.byref(r)); return r.left, r.top, r.right, r.bottom
    q = w.POINT(0, 0); u.GetClientRect(h, ctypes.byref(r)); u.ClientToScreen(h, ctypes.byref(q)); return q.x, q.y, q.x + r.right, q.y + r.bottom
def ready():
    for _ in range(100):
        if js("document.documentElement.classList.contains('frameless') && !!document.querySelector('.t-today') && document.fonts.status === 'loaded' && (document.getElementById('look') ? !!document.getElementById('look').sheet : true)"): return
        time.sleep(0.05)
    print("  page did not get ready", js("document.body.innerText.slice(0,200)"))
def children():
    out = []
    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(h, _):
        c = ctypes.create_unicode_buffer(64); u.GetClassNameW(w.HWND(h), c, 64); out.append((c.value[:30], rect(w.HWND(h)))); return True
    u.EnumChildWindows(H, each, 0); return out
CALM = "(()=>{const s=document.createElement('style');s.id='calm';s.textContent='*,*::before,*::after{animation:none!important;transition:none!important}';document.head.append(s)})()"
bad, steps, SMALL = {}, {}, []
def pictures():
    for k in range(0, len(SMALL), 20):
        im = Image.new("RGB", (4 * 482, 5 * 272), "gray")
        for i, (_, x) in enumerate(SMALL[k:k + 20]): im.paste(x, (i % 4 * 482, i // 4 * 272))
        b = io.BytesIO(); im.save(b, "WEBP", quality=62, method=6); t = base64.b64encode(b.getvalue()).decode(); print(f"SHEET {k // 20}", " ".join(i for i, _ in SMALL[k:k + 20]))
        for a in range(0, len(t), 900): print(f"PIC sheet{k // 20} {a // 900:03} {t[a:a + 900]}", flush=True)
me = psutil.Process(p.pid)
def cpu():
    t = 0
    for x in [me, *me.children(recursive=True)]:
        try: c = x.cpu_times(); t += c.user + c.system
        except psutil.NoSuchProcess: pass
    return t * 1000
def speed():
    """What each look costs in the real window, against Original in between: processor time of the app and its window together."""
    import statistics as st
    cdp("Page.enable"); cdp("Page.addScriptToEvaluateOnNewDocument", source="{const f=()=>document.querySelector('.t-hero')?.checkVisibility()?window.FIRST=performance.now():requestAnimationFrame(f);requestAnimationFrame(f)}")
    u.ShowWindow(H, 3); time.sleep(1); O, T = [], {}; plan = []
    for i, t in enumerate(themes[1:]):
        if i % 6 == 0: plan.append(themes[0])
        plan.append(t)
    plan.append(themes[0]); js("location.reload()"); time.sleep(3)
    def rest(sec=2.5): c = cpu(); a = time.time(); time.sleep(sec); return (cpu() - c) / (time.time() - a)
    for id_, dark in plan:
        js("localStorage.setItem('dropcatch-ui', " + json.dumps(json.dumps({"state": {"theme": "dark", "look": id_, "lookDark": dark}, "version": 2})) + ")"); js("location.reload()"); time.sleep(0.6); ready(); time.sleep(1.3)
        r = {"start": js("Math.round(window.FIRST)"), "rest": rest()}
        c = cpu(); r["page"] = js("(async()=>{const o=[];for(const x of ['/watch','/settings','/','/watch','/settings','/']){const t=performance.now();history.pushState(0,'',x);await new Promise(k=>requestAnimationFrame(()=>requestAnimationFrame(k)));o.push(performance.now()-t);await new Promise(k=>setTimeout(k,300))}return o.sort((a,b)=>a-b)[3]})()"); r["pageCpu"] = (cpu() - c) / 6
        (O.append(r) if id_ == "original" else T.setdefault(id_, r)); print(f"  {id_:16}", {k: round(v) for k, v in r.items()}, flush=True)
    for k in ("start", "rest", "page", "pageCpu"):
        o, t = sorted(x[k] for x in O), sorted((x[k], i) for i, x in T.items())
        print(f"SPEED {k:8} original {o[0]:.0f}..{st.median(o):.0f}..{o[-1]:.0f} | themes {t[0][0]:.0f}..{st.median(x for x, _ in t):.0f}..{t[-1][0]:.0f} | highest:", ", ".join(f"{i} {x:.0f}" for x, i in t[:-8:-1]), flush=True)
    for id_ in ("ticket", "squiggle", "avocado"):  # and what the clock's own layer saves
        js("localStorage.setItem('dropcatch-ui', " + json.dumps(json.dumps({"state": {"theme": "dark", "look": id_, "lookDark": dict(themes)[id_]}, "version": 2})) + ")"); js("location.reload()"); time.sleep(0.6); ready(); time.sleep(1.3); a = rest(4)
        js("(()=>{const s=document.createElement('style');s.textContent='.t-clock{will-change:auto!important}';document.head.append(s)})()"); time.sleep(0.8); print(f"SPEED {id_}: at rest {a:.0f} ms a second, without the clock's layer {rest(4):.0f}", flush=True)
def state(name, id_, told={}):
    c, win = rect(H, True), rect(H); inner = js("[innerWidth, innerHeight, scrollX, scrollY, document.body.scrollTop, document.documentElement.scrollTop, devicePixelRatio]")
    if name not in told: told[name] = 1; print(f"  {name}: window {win}, page area {c}, page thinks {inner}", *children(), sep="\n     ", flush=True)
    if (c[2] - c[0], c[3] - c[1]) != (round(inner[0] * inner[6]), round(inner[1] * inner[6])): print(f"  {id_} {name}: page area {c} is not what the page thinks: {inner}", flush=True)
    r = js(f"({look})()"); top = 170; k = (js("document.querySelector('.t-head').dataset.fit"), js("!!document.querySelector('.t-tools')?.textContent.match(/^2/)")); steps.setdefault(name, {}).setdefault(k, []).append(id_)
    if name == "maximised": SMALL.append((id_, ImageGrab.grab((0, 0, 1920, 1080)).convert("RGB").resize((480, 270), Image.LANCZOS)))
    shot = np.asarray(Image.open(io.BytesIO(base64.b64decode(cdp("Page.captureScreenshot", format="png", clip={"x": 0, "y": 0, "width": inner[0], "height": top, "scale": 1})["data"]))).convert("L"), dtype=np.int16)
    seen = np.asarray(ImageGrab.grab((c[0], c[1], c[2], c[1] + top)).convert("L"), dtype=np.int16); W = min(shot.shape[1], seen.shape[1])
    best = min(range(-16, 17), key=lambda k: np.abs(shot[max(0, k):top + min(0, k), :W] - seen[max(0, -k):top - max(0, k), :W]).mean())
    diff = np.abs(shot[:, :W] - seen[:, :W]).mean()
    if best or diff > 4: r["bad"].append(f"the screen shows it {best} px moved (difference {diff:.1f})")
    if c[1] < 0 or (win[1] < 0 and c[1] != 0): r["bad"].append(f"window {win} page area {c}")
    if r["bad"]: bad.setdefault(name, []).append(id_); print(f"  {id_:16} {name:9} menu {r['nav']}: " + " | ".join(r["bad"])[:700], flush=True)
    return seen
t0 = time.time()
if os.environ.get("STATE") == "speed": speed(); themes = []
for i, (id_, dark) in enumerate(themes):
    u.ShowWindow(H, 9); u.SetWindowPos(H, w.HWND(-1), 60, 20, 1320, 860, 0x40)
    js("localStorage.setItem('dropcatch-ui', " + json.dumps(json.dumps({"state": {"theme": "dark", "look": id_, "lookDark": dark}, "version": 2})) + ")"); js("location.reload()"); time.sleep(0.5); ready(); js(CALM); time.sleep(0.35)
    state("small", id_)
    u.SetWindowPos(H, w.HWND(-1), 20, 10, 1720, 1000, 0x40); time.sleep(0.45); state("stretched", id_)
    u.ShowWindow(H, 3); time.sleep(0.6); state("maximised", id_)
print("steps given way (what, how many themes):", {n: {" ".join(map(str, k)): len(v) for k, v in d.items()} for n, d in steps.items()})
print(f"{len(themes)} themes in {time.time() - t0:.0f} s"); print("with something wrong:", {k: len(v) for k, v in bad.items()}); print({k: " ".join(v) for k, v in bad.items()})
pictures()
for x in [me, *me.children(recursive=True)]:
    try: x.kill()
    except psutil.NoSuchProcess: pass
