"""Requests leave at the moment they are planned for, on Windows too.

Windows wakes a waiting program up only 64 times a second, so a request planned for a certain moment leaves up to 15 ms
after it. A program may ask for 1000 times a second. Windows 11 ignores that as soon as the window is minimised or in the
tray, and may run the program on slower cores then, unless it is told not to. All of this ends with the program, and it
changes nothing for others. Linux and macOS are punctual by themselves.
"""
from __future__ import annotations

import asyncio
import logging
import os
import statistics
import time

log = logging.getLogger("dropcatch.punctual")

SPEED, TIMER = 0x1, 0x4  # what Windows may cut down on: how fast the program runs, and how often it is woken up


def start() -> bool:
    """Call it in the thread that sends the requests. False where nothing is to be done, or Windows refused."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes as w

    class Throttling(ctypes.Structure):
        _fields_ = [("version", w.ULONG), ("control", w.ULONG), ("state", w.ULONG)]
    try:
        ok = ctypes.WinDLL("winmm").timeBeginPeriod(1) == 0
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = k.GetCurrentThread.restype = w.HANDLE
        k.SetThreadPriority.argtypes = (w.HANDLE, ctypes.c_int)
        k.SetThreadPriority(k.GetCurrentThread(), 2)  # before everything of normal priority: it mostly waits anyway
        k.SetProcessInformation.argtypes = (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
        for what in (SPEED | TIMER, SPEED):  # Windows 10 doesn't know the second one, and doesn't need it
            s = Throttling(1, what, 0)  # we decide about these, and want none of them
            if k.SetProcessInformation(k.GetCurrentProcess(), 4, ctypes.byref(s), ctypes.sizeof(s)):
                break
        return ok
    except (OSError, AttributeError) as e:  # an old Windows
        log.info("no finer clock: %s", e)
        return False


async def lateness(n: int = 100, every: float = 0.0207) -> list[float]:
    """How many milliseconds after its time each of `n` planned moments came."""
    out = []
    for _ in range(n):
        due = time.perf_counter() + every
        await asyncio.sleep(every)
        out.append((time.perf_counter() - due) * 1000)
    return out


async def compare() -> None:
    """python -m dropcatch.punctual"""
    for what in ("as Windows does it" if os.name == "nt" else "as it is", "in the app"):
        got = sorted(await lateness())
        print(f"{what:20s} a planned request leaves {statistics.median(got):5.2f} ms late, nine of ten within {got[89]:5.2f}, worst {got[-1]:5.2f}")
        start()


if __name__ == "__main__":
    asyncio.run(compare())
