"""A window without Windows' own title bar: the console draws its own buttons in its header.

The window stays an ordinary one for Windows (shadow, rounded corners, snapping, animations, resizing from the edges);
only the strip above the page is given to the page, by answering WM_NCCALCSIZE. The page asks for the rest: move,
minimise, maximise, close. If anything here fails, the normal title bar stays, coloured like the page (paint).
"""
from __future__ import annotations

import ctypes
import logging
import os
import re

log = logging.getLogger("dropcatch.frame")

WM_NCCALCSIZE, WM_NCDESTROY, WM_SYSCOMMAND, WM_CLOSE, WM_NCLBUTTONDOWN = 0x83, 0x82, 0x112, 0x10, 0xA1
WM_WINDOWPOSCHANGING, WM_WINDOWPOSCHANGED = 0x46, 0x47
WM_GRAB = 0x8000 + 0x3D7                       # our own message (WM_APP range): start moving or resizing
GWLP_WNDPROC = -4
SC = {"minimize": 0xF020, "maximize": 0xF030, "restore": 0xF120}
GRAB = {"move": 2, "top": 12}                  # HTCAPTION, HTTOP
_kept: dict[int, tuple] = {}                   # window -> (our procedure, the one before): must not be freed


def _dwm(hwnd: int, attribute: int, value: int) -> bool:
    v = ctypes.c_uint32(value)
    return ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), attribute, ctypes.byref(v), 4) == 0


def paint(hwnd: int, color: str) -> bool:
    """Give the frame (and the title bar, where it is still there) the page's background colour. Windows 11 takes any
    colour; Windows 10 only knows light and dark. True when the exact colour was accepted."""
    m = re.fullmatch(r"#([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})", color or "")
    if not m or os.name != "nt":
        return False
    r, g, b = (int(x, 16) for x in m.groups())
    dark = 299 * r + 587 * g + 114 * b < 128_000
    colorref = r | g << 8 | b << 16
    _dwm(hwnd, 20, int(dark))                  # DWMWA_USE_IMMERSIVE_DARK_MODE: its buttons too
    _dwm(hwnd, 36, 0xC8C0C0 if dark else 0x40302E)  # DWMWA_TEXT_COLOR
    _dwm(hwnd, 34, colorref)                   # DWMWA_BORDER_COLOR
    return _dwm(hwnd, 35, colorref)            # DWMWA_CAPTION_COLOR


def _user32():
    from ctypes import wintypes as w
    u = ctypes.WinDLL("user32", use_last_error=True)
    ptr = ctypes.c_ssize_t
    for name, res, args in (("SetWindowLongPtrW", ptr, (w.HWND, ctypes.c_int, ptr)),
                            ("CallWindowProcW", ptr, (ptr, w.HWND, w.UINT, w.WPARAM, w.LPARAM)),
                            ("PostMessageW", w.BOOL, (w.HWND, w.UINT, w.WPARAM, w.LPARAM)),
                            ("SetWindowPos", w.BOOL, (w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT)),
                            ("IsZoomed", w.BOOL, (w.HWND,)), ("IsIconic", w.BOOL, (w.HWND,)), ("GetDpiForWindow", w.UINT, (w.HWND,)),
                            ("GetSystemMetricsForDpi", ctypes.c_int, (ctypes.c_int, w.UINT)),
                            ("GetAsyncKeyState", w.SHORT, (ctypes.c_int,)), ("ReleaseCapture", w.BOOL, ()),
                            ("GetCursorPos", w.BOOL, (ctypes.POINTER(w.POINT),))):
        f = getattr(u, name)
        f.restype, f.argtypes = res, args
    return u


def remove_title_bar(hwnd: int) -> bool:
    """Let the page reach the top edge. True when it does (also when it already did)."""
    if os.name != "nt":
        return False
    if hwnd in _kept:
        return True
    from ctypes import wintypes as w
    u = _user32()
    proc_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    before, was_normal, hold = [0], [True], [False]

    class WindowPos(ctypes.Structure):
        _fields_ = [("hwnd", w.HWND), ("after", w.HWND), ("x", ctypes.c_int), ("y", ctypes.c_int), ("cx", ctypes.c_int),
                    ("cy", ctypes.c_int), ("flags", w.UINT)]

    def proc(h, msg, wp, lp):
        # Coming back from maximised or minimised, Windows gives the old size back; the window library (WinForms) then
        # "corrects" it by the height of a title bar that isn't there. That second change is refused.
        if msg == WM_WINDOWPOSCHANGED:
            normal = not (u.IsZoomed(h) or u.IsIconic(h))
            hold[0], was_normal[0] = normal and not was_normal[0], normal
            try:
                return u.CallWindowProcW(before[0], h, msg, wp, lp)
            finally:
                hold[0] = False
        if msg == WM_WINDOWPOSCHANGING and hold[0]:
            ctypes.cast(lp, ctypes.POINTER(WindowPos)).contents.flags |= 0x3  # SWP_NOSIZE | SWP_NOMOVE
        if msg == WM_NCCALCSIZE and wp:
            rect = ctypes.cast(lp, ctypes.POINTER(w.RECT)).contents  # the first of three: the window's own
            top = rect.top
            res = u.CallWindowProcW(before[0], h, msg, wp, lp)       # sides and bottom as usual
            if u.IsZoomed(h):  # a maximised window hangs over the screen by the width of its frame
                dpi = u.GetDpiForWindow(h)
                top += u.GetSystemMetricsForDpi(33, dpi) + u.GetSystemMetricsForDpi(92, dpi)
            rect.top = top
            return res
        if msg == WM_GRAB:
            if u.GetAsyncKeyState(1) < 0 or u.GetAsyncKeyState(2) < 0:  # still pressed? else it would stick to the mouse
                p = w.POINT()
                u.GetCursorPos(ctypes.byref(p))
                u.ReleaseCapture()
                u.PostMessageW(h, WM_NCLBUTTONDOWN, wp, ((p.y & 0xFFFF) << 16) | (p.x & 0xFFFF))
            return 0
        return u.CallWindowProcW(before[0], h, msg, wp, lp)

    ours = proc_type(proc)
    # set before[0] before the first message can arrive: ask for the present procedure, then replace it
    get = u.GetWindowLongPtrW
    get.restype, get.argtypes = ctypes.c_ssize_t, (w.HWND, ctypes.c_int)
    before[0] = get(hwnd, GWLP_WNDPROC)
    if not before[0] or not u.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, ctypes.cast(ours, ctypes.c_void_p).value):
        return False
    _kept[hwnd] = (ours, before[0])
    u.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x37)  # same place and size, but work out the frame again
    return True


def command(hwnd: int, what: str) -> bool:
    """What the page's buttons and header ask for. Returns whether the window is maximised."""
    if os.name != "nt" or hwnd not in _kept:
        return False
    u = _user32()
    zoomed = bool(u.IsZoomed(hwnd))
    if what == "toggle":
        what = "restore" if zoomed else "maximize"
    if what in SC:
        u.PostMessageW(hwnd, WM_SYSCOMMAND, SC[what], 0)
    elif what in GRAB and not (what == "top" and zoomed):
        u.PostMessageW(hwnd, WM_GRAB, GRAB[what], 0)
    elif what == "close":
        u.PostMessageW(hwnd, WM_CLOSE, 0, 0)  # as the usual button does: hides to the tray
    return zoomed
