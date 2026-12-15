"""Desktop launcher, used by the Windows build.

DropCatch.exe (no window): starts the console on this computer only (127.0.0.1),
puts an icon in the system tray and opens the console in the browser. Clicking the
icon opens the console; its menu can turn start-at-sign-in on or off, or quit.
If DropCatch is already running, starting it again just opens the browser.
`--no-browser` starts it without opening the browser (used at sign-in).

dropcatch-cli.exe: the `dropcatch` command, for use in a Command Prompt, e.g.
`dropcatch-cli reset-admin`. It uses the same database as the tray app.

Data lives in %APPDATA%\\DropCatch, or in a `data` folder next to the program
when a file named `portable.txt` sits beside it (the zip version).
"""
from __future__ import annotations

import logging
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from . import __version__

APP = "DropCatch"
FIRST_PORT = 3000
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
log = logging.getLogger("dropcatch.desktop")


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


def ours(port: int) -> bool:
    """True when a DropCatch console already answers on this port."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/auth/state", timeout=1) as r:
            return r.status == 200 and b"setup_needed" in r.read()
    except Exception:  # noqa: BLE001
        return False


def free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def is_cli() -> bool:
    return "cli" in Path(sys.argv[0]).stem.lower()


# ---------------------------------------------------------------- start at sign-in (Windows)
def startup_command() -> str:
    return f'"{sys.executable}" --no-browser'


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


# ---------------------------------------------------------------- main
def main() -> None:
    db = str(data_dir() / "dropcatch.db")
    args = sys.argv[1:]
    quiet = args == ["--no-browser"]
    if is_cli() or (args and not quiet):
        from .cli import main as cli
        cli(args if "--db" in args else ["--db", db, *args])
        return

    windowless = sys.stdout is None  # the frozen tray build has no console
    if windowless:
        logf = open(data_dir() / "dropcatch.log", "a", buffering=1, encoding="utf-8")  # noqa: SIM115
        sys.stdout = sys.stderr = logf
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        stream=sys.stderr, force=True)

    port_file = data_dir() / "port.txt"
    text = port_file.read_text().strip() if port_file.exists() else ""
    last = int(text) if text.isdigit() else FIRST_PORT
    if ours(last):
        if not quiet:
            webbrowser.open(f"http://127.0.0.1:{last}/")
        return
    port = next(p for p in [last, *range(FIRST_PORT, FIRST_PORT + 50)] if free(p))
    port_file.write_text(str(port))
    url = f"http://127.0.0.1:{port}/"
    log.info("DropCatch %s starting: %s (data %s)", __version__, url, db)

    import uvicorn

    from .web.app import create_app
    server = uvicorn.Server(uvicorn.Config(create_app(db), host="127.0.0.1", port=port,
                                          log_level="warning", log_config=None))
    thread = threading.Thread(target=server.run, name="console", daemon=True)
    thread.start()

    def ready() -> bool:
        for _ in range(150):
            if ours(port):
                return True
            if not thread.is_alive():
                return False
            time.sleep(0.2)
        return False

    def open_console(*_):
        webbrowser.open(url)

    tray = None
    try:
        tray = make_tray(url, open_console, lambda: setattr(server, "should_exit", True))
    except Exception as e:  # noqa: BLE001  no tray available (no desktop, or not Windows)
        log.info("no system tray (%s); running without one", e)

    if tray is None:
        if not windowless:
            print(f"DropCatch {__version__}\nConsole:  {url}\nData:     {db}\n\n"
                  "Keep this running: scheduled windows, auto-register and price alerts only run\n"
                  "while DropCatch is running. Press Ctrl+C to stop it.", flush=True)
        if ready() and not quiet:
            open_console()
        try:
            while thread.is_alive():
                thread.join(0.5)
        except KeyboardInterrupt:
            server.should_exit = True
            thread.join(10)
        return

    def setup(icon) -> None:
        icon.visible = True
        if not ready():
            message_box(f"DropCatch could not start its console.\n\nDetails are in {data_dir() / 'dropcatch.log'}")
            icon.stop()
            return
        if not quiet:
            open_console()
        flag = data_dir() / "tray-hint-shown"
        if not flag.exists():
            try:
                icon.notify("DropCatch keeps running here, by the clock, so your drops and alerts keep "
                            "working. Click the icon to open the console; right-click it to quit.", APP)
                flag.write_text("1")
            except Exception:  # noqa: BLE001
                pass

    tray.run(setup=setup)
    server.should_exit = True
    thread.join(10)


def make_tray(url: str, open_console, stop_server):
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
        stop_server()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Open console", open_console, default=True),
        pystray.MenuItem(url, None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Start when I sign in", toggle_startup, checked=lambda _i: startup_enabled(),
                         visible=os.name == "nt"),
        pystray.MenuItem("Open data folder", open_data),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(f"Quit DropCatch {__version__}", quit_app),
    )
    return pystray.Icon(APP, image, f"DropCatch: running at {url}", menu)


if __name__ == "__main__":
    main()
