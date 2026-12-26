"""Desktop app, used by the Windows build.

DropCatch.exe opens DropCatch in its own window (drawn by Microsoft Edge WebView2,
part of Windows 10 and 11), with an icon in the system tray. Closing the window
keeps DropCatch running in the tray so drops and alerts keep working; the tray
menu reopens it, turns start-at-sign-in on or off, or quits. Starting it again
while it runs brings the window back. `--background` (or `--no-browser`) starts
it in the tray only, as at sign-in.

Where WebView2 is missing, it falls back to the tray plus the web browser; where
there is no desktop at all, to a plain console.

dropcatch-cli.exe: the `dropcatch` command, for use in a Command Prompt, e.g.
`dropcatch-cli reset-admin`. It uses the same database as the app.

Data lives in %APPDATA%\\DropCatch, or in a `data` folder next to the program
when a file named `portable.txt` sits beside it (the zip version).
"""
from __future__ import annotations

import gc
import http.client
import logging
import os
import re
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import __version__, frame

APP = "DropCatch"
FIRST_PORT = 3000
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
log = logging.getLogger("dropcatch.desktop")
LOG_MOST = 10_000_000  # bytes of log before a new file is begun, at the next start
BEGAN = time.time()


# The console keeps refreshing while its window is minimised or hidden in the tray: WebView2 would otherwise
# slow or pause the page's timers in the background.
BACKGROUND_FLAGS = ("--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                    "--disable-backgrounding-occluded-windows")


def keep_running_in_background() -> None:
    have = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "")
    add = [f for f in BACKGROUND_FLAGS if f not in have]
    if add:
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = " ".join([have, *add]).strip()


def since_start() -> float:
    """Seconds since you double-clicked: on Windows with what it takes to start Python."""
    began = BEGAN
    if os.name == "nt":
        import ctypes
        made, *others = [ctypes.c_uint64() for _ in range(4)]
        k = ctypes.WinDLL("kernel32")
        if k.GetProcessTimes(ctypes.c_void_p(-1), *map(ctypes.byref, (made, *others))):
            began = made.value / 1e7 - 11_644_473_600  # counted from the year 1601
    return time.time() - began


def app_dir() -> Path:
    return Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


def data_dir() -> Path:
    if (app_dir() / "portable.txt").exists():
        d = app_dir() / "data"
    elif os.name == "nt":
        d = Path(os.environ.get("APPDATA") or Path.home()) / APP
    else:
        d = Path.home() / ".dropcatch"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ours(port: int) -> bool | None:
    """True when a DropCatch console answers on this port, False when something else does, None when nobody does."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        c.request("GET", "/api/auth/state")
        r = c.getresponse()
        return r.status == 200 and b"setup_needed" in r.read(10_000)
    except http.client.HTTPException:
        return False
    except OSError:
        return None
    finally:
        c.close()


def page(url: str) -> str:
    """The console's address with the version in it. The window keeps a copy of pages between starts: up to 0.7.2 the
    console didn't forbid that, so after an update it could go on showing the old one for hours."""
    return f"{url}?v={__version__}"


def hold(port: int) -> socket.socket | None:
    """Takes the port for this copy, from now on. None when somebody has it."""
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port))
        return s
    except OSError:
        s.close()
        return None


def is_cli() -> bool:
    return "cli" in Path(sys.argv[0]).stem.lower()


# ---------------------------------------------------------------- start at sign-in (Windows)
def startup_command() -> str:
    return f'"{sys.executable}" --background'


def startup_enabled() -> bool:
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return bool(winreg.QueryValueEx(k, APP)[0])
    except OSError:
        return False


def set_startup(on: bool) -> None:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, APP, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(k, APP)
            except FileNotFoundError:
                pass


def message_box(text: str) -> None:
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, APP, 0x10)
    else:
        print(text, file=sys.stderr)


def could_not_start() -> None:
    if not os.environ.get("DROPCATCH_UPDATED"):  # after an update the old version comes back by itself, without a click
        message_box(f"DropCatch could not start.\n\nDetails are in {data_dir() / 'dropcatch.log'}")


def open_log():
    """The app's log. A long one is put aside first, as dropcatch.old.log."""
    f = data_dir() / "dropcatch.log"
    try:
        if f.stat().st_size > LOG_MOST:
            os.replace(f, f.with_name("dropcatch.old.log"))
    except OSError:
        pass  # none yet, or the copy that is already running has it open
    return open(f, "a", buffering=1, encoding="utf-8")  # noqa: SIM115


# ---------------------------------------------------------------- one copy at a time
def ask_running_copy(what: bytes = b"show") -> bool:
    """Ask a DropCatch that is already running, or just starting, to bring its window forward. b"here": only whether it is there."""
    f = data_dir() / "control.txt"
    text = f.read_text().strip() if f.exists() else ""
    if not text.isdigit():
        return False
    if s := hold(int(text)):  # nobody listens there: asking an empty port takes Windows two seconds
        s.close()
        return False
    try:
        with socket.create_connection(("127.0.0.1", int(text)), timeout=2) as c:
            c.sendall(what + b"\n")
            return c.recv(16).startswith(b"ok")
    except OSError:
        return False


class Control:
    """Where a second copy finds this one, from its first moment on."""

    def __init__(self) -> None:
        self._lock, self._show, self._asked = threading.Lock(), None, False
        self._srv = socket.socket()
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(4)
        (data_dir() / "control.txt").write_text(str(self._srv.getsockname()[1]))
        threading.Thread(target=self._loop, name="control", daemon=True).start()

    def on_show(self, show) -> None:
        """The window is there now. show(): bring it forward, at once if that was asked for meanwhile."""
        with self._lock:
            self._show, asked = show, self._asked
        if asked:
            show()

    def _loop(self) -> None:
        while True:
            try:
                conn, _ = self._srv.accept()
                with conn:
                    conn.settimeout(2)
                    what = conn.recv(16)
                    if what.startswith((b"show", b"here")):
                        conn.sendall(b"ok\n")
                if what.startswith(b"show"):
                    with self._lock:
                        show, self._asked = self._show, True
                    if show:
                        show()
            except Exception:  # noqa: BLE001 - the next one is answered all the same
                log.exception("could not show the window")
                time.sleep(0.1)


def running_copy(port: int, background: bool) -> bool:
    """Whether the one who has this port is a DropCatch. Its window comes forward, unless you asked for the background."""
    for _ in range(20):  # one that starts at this very moment can't be asked yet
        if ask_running_copy(b"here" if background else b"show"):
            return True
        if (there := ours(port)) is not None:
            if there and not background:
                webbrowser.open(page(f"http://127.0.0.1:{port}/"))
            return there
        time.sleep(0.1)
    return False


# ---------------------------------------------------------------- the app itself
class Console:
    """The app and its web server. They get ready in a thread of their own, while the main one opens the window."""

    def __init__(self, db: str, place: socket.socket) -> None:
        self.db, self.place, self.port = db, place, place.getsockname()[1]
        self.server = self.updates = self.quit = None
        self.stopping = False
        self.thread = threading.Thread(target=self._run, name="console", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        gc.disable()  # it would walk everything that is loaded now again and again
        try:
            import uvicorn

            from .web.app import create_app
            app = create_app(self.db)
            self.updates = app.state.svc.updates
            self.updates.quit = self.quit
            self.server = uvicorn.Server(uvicorn.Config(app, log_level="warning", log_config=None))
            gc.enable()
            if not self.stopping:
                self.server.run(sockets=[self.place])
        except Exception:  # noqa: BLE001 - ready() says so
            log.exception("DropCatch could not start")
        finally:
            gc.enable()
            self.place.close()

    def on_quit(self, quit_app) -> None:
        """How an update closes this copy."""
        self.quit = quit_app
        if self.updates is not None:
            self.updates.quit = quit_app

    def ready(self) -> bool:
        """Waits until the console answers. False: it could not start, or was told to stop meanwhile."""
        end = time.monotonic() + 170  # an update waits ten seconds longer before it puts the old version back
        while time.monotonic() < end and not self.stopping:
            if self.server is not None and self.server.started and ours(self.port):
                from .updates import started as update_worked
                update_worked()
                log.info("console ready %.2f s after the start", since_start())
                return True
            if not self.thread.is_alive():
                return False
            time.sleep(0.01)
        return False

    def stop(self) -> None:
        self.stopping = True
        if self.server is not None:
            self.server.should_exit = True


# ---------------------------------------------------------------- main
def main() -> None:
    if sys.argv[1:2] == ["--apply-update"] and len(sys.argv) == 3:  # started by the old version: see updates.py
        from .updates import apply
        sys.exit(apply(sys.argv[2]))
    db = str(data_dir() / "dropcatch.db")
    args = sys.argv[1:]
    background = args in (["--background"], ["--no-browser"])
    if is_cli() or (args and not background):
        from .cli import main as cli
        cli(args if "--db" in args else ["--db", db, *args])
        return

    windowless = sys.stdout is None or getattr(sys, "frozen", False)  # the app has no console, also when an update started it
    if windowless:
        sys.stdout = sys.stderr = open_log()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        stream=sys.stderr, force=True)

    port_file = data_dir() / "port.txt"
    text = port_file.read_text().strip() if port_file.exists() else ""
    last = int(text) if text.isdigit() else FIRST_PORT
    place = hold(last)
    if place is None:
        if running_copy(last, background):
            return
        place = next(s for p in range(FIRST_PORT, FIRST_PORT + 50) if (s := hold(p)))
    control, port = Control(), place.getsockname()[1]
    port_file.write_text(str(port))
    url = f"http://127.0.0.1:{port}/"
    log.info("DropCatch %s starting: %s (data %s)", __version__, url, db)
    console = Console(db, place)

    def finish() -> None:
        console.stop()
        console.thread.join(10)

    if has_app_window():
        run_window(url, background, console, control)
        return finish()

    # ---- fallbacks: tray + browser, or a plain console
    open_console = lambda *_: webbrowser.open(page(url))  # noqa: E731
    tray = None
    try:
        tray = make_tray(url, open_console, console.stop, "Open console")
    except Exception as e:  # noqa: BLE001  no tray available (no desktop, or not Windows)
        log.info("no system tray (%s); running without one", e)

    def quit_for_update() -> None:
        console.stop()
        if tray is not None:
            tray.stop()
    console.on_quit(quit_for_update)

    if tray is None:
        if not windowless:
            print(f"DropCatch {__version__}\nConsole:  {url}\nData:     {db}\n\n"
                  "Keep this running: scheduled windows, auto-register and price alerts only run\n"
                  "while DropCatch is running. Press Ctrl+C to stop it.", flush=True)
        if console.ready():
            control.on_show(open_console)
            if not background:
                open_console()
        try:
            while console.thread.is_alive():
                console.thread.join(0.5)
        except KeyboardInterrupt:
            pass
        return finish()

    def setup(icon) -> None:
        icon.visible = True
        if not console.ready():
            if not console.stopping:
                could_not_start()
            icon.stop()
            return
        control.on_show(open_console)
        if not background:
            open_console()
        tray_hint(icon)

    tray.run(setup=setup)
    finish()


def has_app_window() -> bool:
    """True when DropCatch can open its own window (Windows with WebView2)."""
    if os.name != "nt":
        return False
    try:
        from webview.platforms import winforms
        ok = bool(winforms.is_chromium)
    except Exception as e:  # noqa: BLE001
        log.warning("no app window: %s", e)
        return False
    if not ok:
        log.warning("Microsoft Edge WebView2 is not installed; using the web browser instead")
        flag = data_dir() / "webview2-hint-shown"
        if not flag.exists():
            flag.write_text("1")
            message_box("DropCatch opens in its own window using Microsoft Edge WebView2, which isn't "
                        "installed on this PC. Until it is, DropCatch will open in your web browser.\n\n"
                        "Get it free from Microsoft: search for \"WebView2 Runtime\".")
    return ok


LOADING = """<!doctype html><meta charset="utf-8"><body style="margin:0;height:100vh;display:grid;
place-items:center;background:%s;font:15px system-ui,sans-serif;color:#8b93a3">Starting DropCatch…</body>"""


BASE = "#0b0a12"  # --bg of the dark theme in frontend/src


def last_color() -> str:
    """The background the page had last time: the empty window has it from the start, whatever theme you use."""
    try:
        text = (data_dir() / "color.txt").read_text().strip()
    except OSError:
        return BASE
    return text if re.fullmatch(r"#[0-9a-fA-F]{6}", text) else BASE


def requests_past_python() -> None:
    """The window library shows every request of the page to Python, twice, in case a program wants to change it. Nobody
    here does, and while the app works in the background each look waits its turn: a page then took ten times as long."""
    from webview.platforms.edgechromium import CoreWebView2WebResourceContext, EdgeChrome
    was = EdgeChrome.on_webview_ready

    def on_webview_ready(self, sender, args):
        was(self, sender, args)
        try:
            core = sender.CoreWebView2
            core.RemoveWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All)
            core.WebResourceResponseReceived -= self.on_web_resource_response
            log.info("page requests go straight to the console")
        except Exception as e:  # noqa: BLE001 - it works either way
            log.info("page requests go through the window library: %s: %s", type(e).__name__, e)
    EdgeChrome.on_webview_ready = on_webview_ready


def run_window(url: str, background: bool, console: Console, control: Control) -> None:
    import webview
    try:
        requests_past_python()
    except (ImportError, AttributeError) as e:
        log.info("page requests go through the window library: %s: %s", type(e).__name__, e)

    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    state = {"quitting": False, "tray": None, "color": last_color()}
    window = webview.create_window(f"DropCatch {__version__}", html=LOADING % state["color"], width=1320, height=860,
                                   min_size=(960, 640), hidden=background, background_color=state["color"])

    def titlebar(color, own=True):
        """The page calls this when it opens and when you switch between light and dark. True: Windows' title bar is
        gone, so the page has to show its own buttons. False: it is still there, in the page's colour if possible."""
        try:
            hwnd = window.native.Handle.ToInt64()
            painted = frame.paint(hwnd, str(color))
            gone = bool(own) and frame.remove_title_bar(hwnd)
            log.info("title bar %s: %s", color, "part of the page" if gone else "coloured" if painted else "as Windows draws it")
            if own and color != state["color"]:
                state["color"] = color
                (data_dir() / "color.txt").write_text(str(color))
            return gone
        except Exception as e:  # noqa: BLE001 - only looks
            log.info("title bar left as it is: %s: %s", type(e).__name__, e)
            return False

    def frame_command(what):
        try:
            return frame.command(window.native.Handle.ToInt64(), str(what))
        except Exception as e:  # noqa: BLE001
            log.info("window %s: %s: %s", what, type(e).__name__, e)
            return False

    window.expose(titlebar, frame_command)

    def show(*_):
        window.show()
        window.restore()

    def quit_app():
        state["quitting"] = True
        console.stop()
        window.destroy()

    console.on_quit(quit_app)

    def on_closing():
        if state["quitting"] or state["tray"] is None:
            console.stop()
            return True
        window.hide()
        tray_hint(state["tray"])
        return False

    def on_shown():
        log.info("window open %.2f s after the start", since_start())
        titlebar(state["color"], own=False)  # until the page is there with its own buttons

    window.events.closing += on_closing
    window.events.shown += on_shown
    window.events.loaded += lambda: log.info("window loaded (%s) %.2f s after the start", webview.renderer, since_start())

    def started():
        """In a thread of its own, while the window opens."""
        if not console.ready():
            if not console.stopping:  # you closed the window at once
                could_not_start()
                quit_app()
            return
        window.load_url(page(url))
        control.on_show(show)
        try:
            tray = make_tray(url, show, quit_app, "Open DropCatch")
            if not console.stopping:
                tray.run_detached()
                state["tray"] = tray
        except Exception as e:  # noqa: BLE001
            log.warning("no system tray (%s); closing the window will quit", e)

    store = data_dir() / "webview"
    store.mkdir(exist_ok=True)
    keep_running_in_background()
    webview.start(started, gui="edgechromium", private_mode=False, storage_path=str(store))
    if state["tray"] is not None:
        state["tray"].stop()


def tray_hint(icon) -> None:
    flag = data_dir() / "tray-hint-shown"
    if flag.exists():
        return
    try:
        icon.notify("DropCatch is still running here, by the clock, so your drops and alerts keep "
                    "working. Click the icon to open it; right-click it to quit.", APP)
        flag.write_text("1")
    except Exception:  # noqa: BLE001
        pass


def make_tray(url: str, open_app, stop, open_label: str):
    import pystray
    from PIL import Image

    image = Image.open(Path(__file__).parent / "web" / "static" / "favicon.ico")

    def toggle_startup(icon, _item):
        try:
            set_startup(not startup_enabled())
        except Exception as e:  # noqa: BLE001
            message_box(f"Could not change the sign-in setting: {e}")

    def open_data(*_):
        if os.name == "nt":
            os.startfile(data_dir())  # noqa: S606
        else:
            webbrowser.open(data_dir().as_uri())

    def quit_app(icon, _item):
        stop()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem(open_label, lambda *_: open_app(), default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Start when I sign in", toggle_startup, checked=lambda _i: startup_enabled(),
                         visible=os.name == "nt"),
        pystray.MenuItem("Open data folder", open_data),
        pystray.MenuItem("Open in web browser", lambda *_: webbrowser.open(page(url))),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(f"Quit DropCatch {__version__}", quit_app),
    )
    return pystray.Icon(APP, image, "DropCatch", menu)


if __name__ == "__main__":
    main()
