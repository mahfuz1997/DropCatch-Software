"""Registrar keys and passwords, encrypted with Windows' own data protection before they reach the database.

Windows ties the encryption to your Windows account: another account or another PC can't read them, so after restoring a
backup elsewhere the keys have to be entered again. On other systems there is no such service, and the database file is
readable by you alone, as before.
"""
from __future__ import annotations

import base64
import logging
import sys

log = logging.getLogger("dropcatch.vault")

MARK = "dpapi:"
_plain: dict[str, str] = {}  # encrypted -> plain, so a race doesn't ask Windows for every request


def _win(data: bytes, decrypt: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    lib = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    fn = lib.CryptUnprotectData if decrypt else lib.CryptProtectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):  # 1: never show a window
        raise OSError(ctypes.get_last_error(), "Windows data protection refused")
    try:
        return ctypes.string_at(dst.data, dst.size)
    finally:
        kernel.LocalFree(ctypes.cast(dst.data, ctypes.c_void_p))


crypt = _win if sys.platform == "win32" else None  # tests put their own here


def available() -> bool:
    return crypt is not None


def seal(v):
    """What to store for a secret."""
    if not crypt or not isinstance(v, str) or not v or v.startswith(MARK):
        return v
    try:
        out = MARK + base64.b64encode(crypt(v.encode(), False)).decode()
        if crypt(base64.b64decode(out[len(MARK):]), True) != v.encode():
            raise ValueError("it doesn't read back")
    except Exception as e:  # noqa: BLE001 - a key that can't be encrypted is still needed
        log.warning("a key is stored without encryption: %s", e)
        return v
    _plain[out] = v
    return out


def unseal(v):
    """The secret itself; "" when it was encrypted on another PC or by another Windows account."""
    if not isinstance(v, str) or not v.startswith(MARK):
        return v
    if v not in _plain:
        try:
            _plain[v] = crypt(base64.b64decode(v[len(MARK):]), True).decode() if crypt else ""
        except Exception as e:  # noqa: BLE001
            log.warning("a stored key can't be read on this PC: %s", e)
            _plain[v] = ""
    return _plain[v]


def seal_all(d: dict, keys: set[str]) -> dict:
    return {k: seal(v) if k in keys else v for k, v in d.items()}


def unseal_all(d: dict) -> dict:
    return {k: unseal(v) for k, v in d.items()} if any(isinstance(v, str) and v.startswith(MARK) for v in d.values()) else d


def lost(d: dict) -> bool:
    """Holds a key that this PC can't read."""
    return any(isinstance(v, str) and v.startswith(MARK) and not unseal(v) for v in d.values())
