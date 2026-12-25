"""The desktop app in the order a variant asks for, and when its first screen was painted."""
import json, os, sys, threading, time
T0 = time.time()
v = os.environ["VARIANT"].split("+")
if "switch" in v: sys.setswitchinterval(0.0005)
if v[0] == "old":
    from dropcatch import desktop_old as desktop
else:
    from dropcatch import desktop
if "late" in v:
    import webview
    from dropcatch.desktop import Console
    held, start, real = [], threading.Thread.start, webview.start
    threading.Thread.start = lambda t: held.append(t) if t.name == "console" and not held else start(t)
    def go(f, **k): start(held[0]); return real(f, **k)
    webview.start = go
def look():
    while "webview" not in sys.modules or not getattr(sys.modules["webview"], "windows", None): time.sleep(0.05)
    w = sys.modules["webview"].windows[0]
    for _ in range(60):
        time.sleep(0.5)
        try:
            r = w.evaluate_js("""(() => { const p = performance.getEntriesByName('first-contentful-paint')[0], n = performance.getEntriesByType('navigation')[0];
              return JSON.stringify({url: location.href, start: performance.timeOrigin, paint: p && p.startTime, load: n.loadEventEnd, text: document.body.innerText.length, rows: document.querySelectorAll('main *').length}) })()""")
            r = json.loads(r) if isinstance(r, str) else r
        except Exception as e: r = {"error": repr(e)}
        if r and r.get("paint") and "127.0.0.1" in r.get("url", "") and r.get("load"): break
    print("SEEN", json.dumps(r), flush=True)
threading.Thread(target=look, daemon=True).start()
sys.argv = ["DropCatch.exe"]
desktop.main()
