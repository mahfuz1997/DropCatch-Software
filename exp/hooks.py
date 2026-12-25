"""What the window library's look at every request costs the page, with the program idle and busy."""
import json, os, sys, tempfile, threading, time
sys.path.insert(0, ".")
os.environ["APPDATA"] = tempfile.mkdtemp()
import webview
from dropcatch import desktop
from dropcatch.web import app
make = app.create_app; app.create_app = lambda db: make(db, start_services=False)
c = desktop.Console(os.path.join(os.environ["APPDATA"], "x.db"), desktop.hold(0)); assert c.ready()
got, done = [], threading.Event()
def report(x): got.append(json.loads(x)); done.set()
JS = """(async () => { const r = []; for (let i = 0; i < 300; i++) { const t = performance.now(); await (await fetch('/api/auth/state')).text(); r.push(performance.now() - t); }
 r.sort((a, b) => a - b); window.pywebview.api.report(JSON.stringify([r[150], r[270], r[297]].map((x) => +x.toFixed(2)))); })()"""
stop = threading.Event()
def busy():
    while not stop.is_set(): sum(i * i for i in range(20000))
def ask(w, what):
    done.clear(); w.run_js(JS); ok = done.wait(60); print("%-44s median %6.2f  nine of ten %6.2f  slowest %6.2f ms" % (what, *(got[-1] if ok else (-1, -1, -1))), flush=True)
def unhook(w):
    from System import Func, Type
    from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceContext as Kind
    b = w.native.browser
    def off():
        core = b.webview.CoreWebView2
        core.RemoveWebResourceRequestedFilter("*", Kind.All)
        core.WebResourceResponseReceived -= b.on_web_resource_response
    w.native.Invoke(Func[Type](off))
def go():
    time.sleep(3); w.events.loaded.wait(20)
    for turn in ("as it is", "without the hooks"):
        if turn != "as it is":
            try: unhook(w); print("unhooked")
            except Exception as e: print("could not unhook", repr(e))
        ask(w, f"{turn}, idle"); ask(w, f"{turn}, idle again")
        for si in (0.005, 0.0005):
            sys.setswitchinterval(si); stop.clear(); ts = [threading.Thread(target=busy, daemon=True) for _ in range(2)]
            for t in ts: t.start()
            ask(w, f"{turn}, two busy threads, turns of {si*1000:g} ms"); stop.set()
            for t in ts: t.join()
    os._exit(0)
w = webview.create_window("x", f"http://127.0.0.1:{c.port}/"); w.expose(report)
webview.start(go, gui="edgechromium", private_mode=False, storage_path=os.path.join(os.environ["APPDATA"], "wv"))
