"""Open the real app window on Windows and use it with the mouse: the page has to reach the top edge, and moving,
resizing, maximising, minimising and closing have to work and give the size back. Saves pictures next to the given name.

    python packaging/windows/check_window.py window.png
"""
import ctypes
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes as w
from pathlib import Path

from PIL import ImageGrab

u = ctypes.WinDLL("user32")
u.FindWindowW.restype = w.HWND
u.GetForegroundWindow.restype = w.HWND
bad = []


def ok(what, passed, note=""):
    print("PASS" if passed else "FAIL", what, note, flush=True)
    if not passed:
        bad.append(what)


def rect(h):
    r = w.RECT()
    u.GetWindowRect(w.HWND(h), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def client(h):
    r, p = w.RECT(), w.POINT(0, 0)
    u.GetClientRect(w.HWND(h), ctypes.byref(r))
    u.ClientToScreen(w.HWND(h), ctypes.byref(p))
    return p.x, p.y, p.x + r.right, p.y + r.bottom


def mouse(flag):
    u.mouse_event(flag, 0, 0, 0, 0)
    time.sleep(0.12)


def pull(x, y, dx, dy):
    u.SetCursorPos(x, y); time.sleep(0.3); mouse(2)
    for i in range(1, 21):
        u.SetCursorPos(x + dx * i // 20, y + dy * i // 20); time.sleep(0.05)
    time.sleep(0.2); mouse(4); time.sleep(0.8)


def click(x, y):
    u.SetCursorPos(x, y); time.sleep(0.3); mouse(2); mouse(4); time.sleep(1.5)


def main() -> int:
    out = Path(sys.argv[1])
    u.SetProcessDPIAware()
    log = open(out.with_suffix(".log"), "w+", encoding="utf-8")
    data = tempfile.mkdtemp()
    subprocess.run([sys.executable, Path(__file__).with_name("smoke_bulk.py"), "quiet", Path(data, "DropCatch", "dropcatch.db")], check=True)
    app = subprocess.Popen([sys.executable, "-m", "dropcatch.desktop"], env={**os.environ, "APPDATA": data}, stdout=log, stderr=log)
    snap = lambda tag, box=None: ImageGrab.grab(box).convert("RGB").save(out.with_stem(f"{out.stem}-{tag}"))
    try:
        for _ in range(180):
            text = Path(log.name).read_text(encoding="utf-8")
            if "part of the page" in text:
                break
            time.sleep(0.5)
        time.sleep(4)
        h = u.FindWindowW(None, f"DropCatch {__import__('dropcatch').__version__}")
        print("Windows build", sys.getwindowsversion().build, "dpi", u.GetDpiForWindow(w.HWND(h or 0)), "screen", u.GetSystemMetrics(0), u.GetSystemMetrics(1))
        ok("the page took over the title bar", bool(h) and "part of the page" in text)
        if bad:
            return 1
        H = w.HWND(h)
        u.SetWindowPos(H, w.HWND(-1), 40, 60, 960, 640, 0x40)  # in front, at a known place that fits a small screen
        time.sleep(1.5)
        r, c = rect(h), client(h)
        snap("1", r)
        ok("the page starts at the top edge", c[1] - r[1] <= 1, f"window {r} page {c}")

        pull(r[0] + 480, r[1] + 12, 60, 30)
        n = rect(h)
        ok("dragging the header moves the window", abs(n[0] - r[0] - 60) < 12 and abs(n[1] - r[1] - 30) < 12, f"{r} -> {n}")
        ok("moving keeps the size", (n[2] - n[0], n[3] - n[1]) == (r[2] - r[0], r[3] - r[1]))

        u.SetWindowPos(H, w.HWND(-1), 40, 60, 960, 660, 0x40); time.sleep(1); r = rect(h)
        pull(r[0] + 480, r[1] + 1, 0, -30)
        n = rect(h)
        ok("the top edge resizes", abs(r[1] - n[1] - 30) < 12 and n[3] == r[3], f"{r} -> {n}")
        u.SetWindowPos(H, w.HWND(-1), 40, 60, 960, 640, 0x40); time.sleep(1); r = rect(h)

        c = client(h)
        x = lambda i: c[2] - 24 - 20 - 40 * i - 3  # close, maximise, minimise from the right
        click(x(1), c[1] + 40)
        full, m = client(h), w.RECT()
        u.SystemParametersInfoW(48, 0, ctypes.byref(m), 0)  # the screen without the taskbar
        snap("2")
        ok("maximise fills the screen, not more", bool(u.IsZoomed(H)) and full == (m.left, m.top, m.right, m.bottom), f"{full} of {(m.left, m.top, m.right, m.bottom)}")
        margin = 40 if full[2] - full[0] >= 1280 else 24
        click(full[2] - margin - 20 - 40 - 3, full[1] + 40)
        ok("restore gives the size back", not u.IsZoomed(H) and rect(h) == r, f"{r} -> {rect(h)}")

        click(x(2), c[1] + 40)
        ok("minimise", bool(u.IsIconic(H)))
        u.ShowWindow(H, 9); time.sleep(1.5)
        ok("and back at the same size", rect(h) == r and client(h) == c, f"{r} -> {rect(h)}, page {client(h)}")

        u.SetCursorPos(c[0] + 480, c[1] + 12); time.sleep(0.2)
        for _ in range(2):
            u.mouse_event(2, 0, 0, 0, 0); u.mouse_event(4, 0, 0, 0, 0); time.sleep(0.08)
        time.sleep(1.5)
        ok("double click maximises", bool(u.IsZoomed(H)))
        u.ShowWindow(H, 9); time.sleep(1.2)
        ok("restored again", rect(h) == r, f"{r} -> {rect(h)}")
        snap("3", rect(h))
        click(x(0), c[1] + 40)
        ok("close hides it, the app keeps running", not u.IsWindowVisible(H) and app.poll() is None)
        return bool(bad)
    finally:
        app.kill()
        log.seek(0)
        print(log.read()[-3000:])


if __name__ == "__main__":
    sys.exit(main())
