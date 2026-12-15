"""Desktop launcher, used by the Windows build (DropCatch.exe).

Double-click: starts the console on this computer only (127.0.0.1) and opens it in
the browser. If DropCatch is already running, it just opens the browser again.
With arguments it behaves like the `dropcatch` command, e.g. `DropCatch.exe reset-admin`,
except `--no-browser`, which starts the console without opening the browser (used at sign-in).

Data lives in %APPDATA%\\DropCatch, or in a `data` folder next to the program
when a file named `portable.txt` sits beside it (the zip version).
"""
from __future__ import annotations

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


def main() -> None:
    db = str(data_dir() / "dropcatch.db")
    quiet = sys.argv[1:] == ["--no-browser"]
    if len(sys.argv) > 1 and not quiet:
        from .cli import main as cli
        args = sys.argv[1:]
        cli(args if "--db" in args else ["--db", db, *args])
        return

    port_file = data_dir() / "port.txt"
    last = int(port_file.read_text()) if port_file.exists() and port_file.read_text().strip().isdigit() else FIRST_PORT
    if ours(last):
        if not quiet:
            webbrowser.open(f"http://127.0.0.1:{last}/")
        return
    port = next(p for p in [last, *range(FIRST_PORT, FIRST_PORT + 50)] if free(p))
    port_file.write_text(str(port))
    url = f"http://127.0.0.1:{port}/"

    print(f"DropCatch {__version__}", flush=True)
    print(f"Console:  {url}")
    print(f"Data:     {db}")
    print()
    print("Keep this window open: scheduled windows, auto-register and price alerts")
    print("only run while DropCatch is running. Close this window to stop it.", flush=True)

    def open_when_ready() -> None:
        for _ in range(100):
            if ours(port):
                webbrowser.open(url)
                return
            time.sleep(0.2)

    if not quiet:
        threading.Thread(target=open_when_ready, daemon=True).start()
    import uvicorn

    from .web.app import create_app
    uvicorn.run(create_app(db), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
