"""Single admin account. Passwords are hashed with scrypt; sessions are random tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import timedelta

from .db import DB, now_iso, parse_dt
from .engine import utcnow

SESSION_DAYS = 14


def hash_password(pw: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${base64.b64encode(salt).decode()}${base64.b64encode(h).decode()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
        return hmac.compare_digest(hash_password(pw, base64.b64decode(salt)), stored)
    except ValueError:
        return False


def has_admin(db: DB) -> bool:
    return db.one("SELECT 1 AS x FROM users LIMIT 1") is not None


def set_admin(db: DB, username: str, password: str) -> None:
    if len(password) < 8:
        raise ValueError("password must be at least 8 characters")
    db.x("DELETE FROM users")
    db.x("DELETE FROM sessions")
    db.x("INSERT INTO users(username, pw_hash, created_at) VALUES (?,?,?)",
         (username.strip(), hash_password(password), now_iso()))


def login(db: DB, username: str, password: str) -> str | None:
    u = db.one("SELECT * FROM users WHERE username=?", (username.strip(),))
    if not u or not verify_password(password, u["pw_hash"]):
        return None
    token = secrets.token_urlsafe(32)
    db.x("INSERT INTO sessions(token, user_id, expires_at) VALUES (?,?,?)",
         (token, u["id"], (utcnow() + timedelta(days=SESSION_DAYS)).isoformat()))
    return token


def session_user(db: DB, token: str | None) -> dict | None:
    if not token:
        return None
    s = db.one("SELECT * FROM sessions WHERE token=?", (token,))
    if not s or parse_dt(s["expires_at"]) < utcnow():
        return None
    return db.one("SELECT id, username FROM users WHERE id=?", (s["user_id"],))


def logout(db: DB, token: str | None) -> None:
    if token:
        db.x("DELETE FROM sessions WHERE token=?", (token,))
