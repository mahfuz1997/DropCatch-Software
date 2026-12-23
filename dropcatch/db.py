"""SQLite storage. Every job (races, scheduled windows, registry watches, price
checks) lives here, so a restart picks up exactly where it left off."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .clock import utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, pw_hash TEXT NOT NULL, created_at TEXT);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS accounts (
    registrar TEXT PRIMARY KEY, config TEXT NOT NULL DEFAULT '{}',
    enabled INTEGER NOT NULL DEFAULT 1, position INTEGER NOT NULL DEFAULT 0);

CREATE TABLE IF NOT EXISTS races (
    id INTEGER PRIMARY KEY, domains TEXT NOT NULL, registrars TEXT NOT NULL,
    interval_ms INTEGER NOT NULL, max_seconds INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'running', started_at TEXT, ended_at TEXT);

CREATE TABLE IF NOT EXISTS schedules (
    id INTEGER PRIMARY KEY, domain TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT NOT NULL,
    interval_ms INTEGER NOT NULL, registrar TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',      -- queued|armed|running|caught|missed|paused
    caught_by TEXT, last_response TEXT, created_at TEXT, source TEXT DEFAULT 'manual');

CREATE TABLE IF NOT EXISTS watches (
    id INTEGER PRIMARY KEY, domain TEXT UNIQUE NOT NULL, every_min INTEGER NOT NULL DEFAULT 15,
    registrar TEXT NOT NULL, mode TEXT NOT NULL DEFAULT 'auto',   -- auto|notify
    auto_window INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'queued', checks INTEGER NOT NULL DEFAULT 0,
    last_checked TEXT, next_check TEXT, source TEXT, rejections INTEGER NOT NULL DEFAULT 0,
    estimated_drop TEXT, confidence TEXT, note TEXT, available_since TEXT, notified INTEGER DEFAULT 0,
    max_price REAL);

CREATE TABLE IF NOT EXISTS price_watches (
    id INTEGER PRIMARY KEY, domain TEXT NOT NULL, source TEXT NOT NULL, every_min INTEGER NOT NULL DEFAULT 60,
    threshold_pct REAL NOT NULL DEFAULT 10, direction TEXT NOT NULL DEFAULT 'both',  -- both|up|down
    status TEXT NOT NULL DEFAULT 'queued', price REAL, prev_price REAL, currency TEXT,
    last_checked TEXT, next_check TEXT, error TEXT, UNIQUE(domain, source));
CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY, watch_id INTEGER NOT NULL, at TEXT NOT NULL, price REAL);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY, watch_id INTEGER NOT NULL, at TEXT NOT NULL, domain TEXT, source TEXT,
    price REAL, prev_price REAL, change_pct REAL);

CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, ref_id INTEGER, at TEXT NOT NULL, domain TEXT NOT NULL,
    registrar TEXT NOT NULL, status TEXT NOT NULL, error_code TEXT, http_status INTEGER, message TEXT);
CREATE INDEX IF NOT EXISTS attempts_ref ON attempts(kind, ref_id, id);

-- Every purchase the app made (never edited away: the spending limits count them) and the names you own.
CREATE TABLE IF NOT EXISTS purchases (
    id INTEGER PRIMARY KEY, domain TEXT NOT NULL, tld TEXT, at TEXT NOT NULL, registrar TEXT NOT NULL,
    cost REAL NOT NULL DEFAULT 0, estimated INTEGER NOT NULL DEFAULT 0, source TEXT);
CREATE INDEX IF NOT EXISTS purchases_at ON purchases(at);
CREATE TABLE IF NOT EXISTS portfolio (
    id INTEGER PRIMARY KEY, domain TEXT UNIQUE NOT NULL, registrar TEXT, registered_at TEXT, expires TEXT,
    cost REAL, estimated INTEGER NOT NULL DEFAULT 0, renewal REAL, renewals REAL NOT NULL DEFAULT 0, asking REAL,
    status TEXT NOT NULL DEFAULT 'owned',        -- owned|sold|gone
    sold_price REAL, sold_at TEXT, score INTEGER, source TEXT, notes TEXT,
    checked_at TEXT, registry TEXT, reminded INTEGER);
-- Names you lost or skipped, looked up again later (results.py).
CREATE TABLE IF NOT EXISTS outcomes (
    domain TEXT PRIMARY KEY, added_at TEXT NOT NULL, score INTEGER, reason TEXT NOT NULL,   -- lost|skipped
    tries INTEGER NOT NULL DEFAULT 0, check_at TEXT, checked_at TEXT, checks INTEGER NOT NULL DEFAULT 0,
    result TEXT,                                  -- taken|free|kept|ours
    registered_at TEXT, registrar TEXT, for_sale INTEGER, gap REAL);
CREATE INDEX IF NOT EXISTS outcomes_due ON outcomes(check_at);

-- Names ordered from a drop-catching service (backorders.py) and what the trademark register said (trademark.py).
CREATE TABLE IF NOT EXISTS backorders (
    id INTEGER PRIMARY KEY, domain TEXT NOT NULL, service TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'placed',
    via TEXT, score INTEGER, price REAL, placed_at TEXT, drop_at TEXT, check_at TEXT, checked_at TEXT,
    registrar TEXT, note TEXT, UNIQUE(domain, service));
-- Where .com and .net names stand in their day's deletion run, and how fast each run went (droptimes.py).
CREATE TABLE IF NOT EXISTS drop_places (domain TEXT PRIMARY KEY, day TEXT NOT NULL, place INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS drop_pace (day TEXT PRIMARY KEY, pace REAL, names INTEGER, at TEXT);
-- People who asked about names you own (offers.py).
CREATE TABLE IF NOT EXISTS offers (
    id INTEGER PRIMARY KEY, domain TEXT NOT NULL, at TEXT NOT NULL, who TEXT, contact TEXT, amount REAL, reply REAL,
    status TEXT NOT NULL DEFAULT 'open',          -- open|answered|accepted|declined|gone
    notes TEXT);
CREATE INDEX IF NOT EXISTS offers_domain ON offers(domain);
CREATE TABLE IF NOT EXISTS score_days (day TEXT NOT NULL, kind TEXT NOT NULL, low REAL, scores TEXT NOT NULL, top TEXT NOT NULL,
    at TEXT, PRIMARY KEY(day, kind));  -- how many names had each score (minimum.py)
CREATE TABLE IF NOT EXISTS buyers (domain TEXT PRIMARY KEY, rows TEXT NOT NULL, at TEXT);  -- websites on the same name (buyers.py)
CREATE TABLE IF NOT EXISTS tld_use (domain TEXT PRIMARY KEY, taken TEXT NOT NULL, at TEXT);  -- extensions a name is taken in (rivals.py)
CREATE TABLE IF NOT EXISTS closeout_alerts (domain TEXT NOT NULL, source TEXT NOT NULL, target REAL NOT NULL, due_at TEXT NOT NULL,
    ends TEXT NOT NULL, link TEXT, score INTEGER, status TEXT NOT NULL, added_at TEXT, PRIMARY KEY(domain, source));  -- pricedrops.py
CREATE TABLE IF NOT EXISTS trademarks (domain TEXT PRIMARY KEY, checked_at TEXT NOT NULL, level TEXT NOT NULL, marks TEXT);

CREATE TABLE IF NOT EXISTS lookups (
    id INTEGER PRIMARY KEY, domain TEXT NOT NULL, at TEXT NOT NULL, stage TEXT, expires TEXT,
    estimated_drop TEXT, confidence TEXT, source TEXT);

-- Domain scoring: your weights for each parameter, scored names, and numbers imported from other tools.
CREATE TABLE IF NOT EXISTS score_factors (
    id TEXT PRIMARY KEY, weight REAL NOT NULL DEFAULT 1, enabled INTEGER NOT NULL DEFAULT 1);
-- Daily learning (learning.py): names followed and what became of them, and every change it made.
CREATE TABLE IF NOT EXISTS learn_names (
    domain TEXT NOT NULL, day TEXT NOT NULL, source TEXT NOT NULL,   -- drops|bids
    score INTEGER, state TEXT NOT NULL DEFAULT 'waiting',            -- waiting|caught|free|kept
    PRIMARY KEY (domain, day, source));
CREATE INDEX IF NOT EXISTS learn_names_day ON learn_names(source, day);
CREATE TABLE IF NOT EXISTS learn_log (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, at TEXT NOT NULL, what TEXT NOT NULL,   -- changed|same|undone|reset
    moved TEXT NOT NULL, before TEXT NOT NULL, result TEXT NOT NULL, undone INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS domain_scores (
    domain TEXT PRIMARY KEY, score INTEGER NOT NULL, grade TEXT, type TEXT, words TEXT, verdict TEXT,
    breakdown TEXT, lookup TEXT, scored_at TEXT);
CREATE INDEX IF NOT EXISTS domain_scores_score ON domain_scores(score);
CREATE TABLE IF NOT EXISTS domain_metrics (domain TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT);
-- Sales statistics you import (e.g. NameBio keyword / extension stats). Never shipped with the app.
CREATE TABLE IF NOT EXISTS sales_keywords (
    keyword TEXT NOT NULL, position TEXT NOT NULL, n REAL NOT NULL, avg REAL NOT NULL, mx REAL, sd REAL,
    PRIMARY KEY(keyword, position));
CREATE TABLE IF NOT EXISTS sales_tlds (
    tld TEXT PRIMARY KEY, n_1y REAL, avg_1y REAL, n_all REAL, retail_avg REAL, wholesale_avg REAL, data TEXT);
CREATE TABLE IF NOT EXISTS drop_moments (domain TEXT PRIMARY KEY, at TEXT NOT NULL);  -- exact drop times from lists (droptimes.py)
CREATE TABLE IF NOT EXISTS shortlist (domain TEXT PRIMARY KEY, added_at TEXT NOT NULL, note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS past_use (domain TEXT PRIMARY KEY, data TEXT NOT NULL, at TEXT NOT NULL);  -- Wayback Machine (pastuse.py)
CREATE TABLE IF NOT EXISTS comps (                       -- sales you imported (comps.py)
    domain TEXT NOT NULL, price REAL NOT NULL, sold_at TEXT, venue TEXT, words TEXT NOT NULL, PRIMARY KEY(domain, price));
CREATE TABLE IF NOT EXISTS ledger (id INTEGER PRIMARY KEY, domain TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL, amount REAL NOT NULL);
CREATE TABLE IF NOT EXISTS held_alerts (id INTEGER PRIMARY KEY, at TEXT NOT NULL, event TEXT, subject TEXT, body TEXT);  -- quiet hours
-- Place + service finder: places and service words (built-in ones are added on first use; yours are custom=1).
CREATE TABLE IF NOT EXISTS geo_places (
    name TEXT PRIMARY KEY, kind TEXT NOT NULL, cc TEXT NOT NULL DEFAULT '', pop INTEGER NOT NULL DEFAULT 0,
    region TEXT NOT NULL DEFAULT '', common INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1,
    custom INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS geo_places_cc ON geo_places(cc, pop);
CREATE TABLE IF NOT EXISTS geo_services (
    word TEXT PRIMARY KEY, category TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
    custom INTEGER NOT NULL DEFAULT 0);
"""

DEFAULT_SETTINGS: dict[str, Any] = {
    "schedule_enabled": True,
    "watch_enabled": True,
    "price_enabled": True,
    "smtp": {"host": "", "port": 587, "username": "", "password": "", "from": "", "to": "", "starttls": True},
    "telegram": {"bot_token": "", "chat_id": "", "enabled": True, "buttons": False},
    "contact": {},
    "sedo": {"partner_id": "", "sign_key": "", "username": "", "password": ""},
    "godaddy_auctions": {"api_key": ""},
    "notify": {"caught": True, "available": True, "price_change": True, "lost": True, "daily_list": True, "renewal": True,
               "update": True, "backorder": True, "plan": True, "precheck": True, "weekly": True, "offer": True},
    "quiet": {"enabled": False, "from": 23, "to": 7},  # this PC's own time; urgent alerts still come through
    "precheck": {"enabled": True},  # half an hour before the drop (precheck.py)
    "pace": {"learn": True},        # each account's fastest accepted pace (pace.py)
    "blocklist": {"enabled": True, "block": True},
    "taste": {"enabled": True},
    "window": {"lead_minutes": 5, "after_minutes": 60, "interval_ms": 500},
    "droptimes": {"focus": True, "fast_ms": 200},  # ask fastest around the moment a name should drop
    "boost": {"enabled": False, "min_score": 95, "accounts": 3,  # the best names through several accounts at once
              "spread": True},  # names dropping together go to different accounts
    # What the app may buy by itself. usual_price stands in where a registrar doesn't report what it charged.
    "spending": {"stopped": False, "limits": True, "names_day": 10, "max_day": 200, "max_month": 1000,
                 "usual_price": 12, "backorders": True, "backorder_price": 20},
    "portfolio_started": False,
    "plan_state": {},
    "speed_state": {},
    "backup": {"enabled": True, "keep": 14, "folder": ""},
    "backup_state": {},
    "trademarks": {"client_id": "", "client_secret": "", "block": True},
    "avoid": {"topics": ["adult", "swear"], "words": []},  # what the app never buys by itself (avoid.py)
    "server": {"url": "", "link_key": ""},  # the DropCatch on your server that this one runs
    "link_key": {},                         # on the server: hash of the key that lets another copy run it
    "selling": {"email": ""},
    "updates": {"check": True, "auto": False},
    "update_state": {},
    "scoring": {"gate": True, "min_score": 95, "count_bonus": True},  # auto-buy only the very best; review the rest
    "learning": {"enabled": True},  # the scoring corrects its own weights a little each day
    "learned": {"weights": {}},     # parameter -> multiplier learned so far
    "droplists": {},
    "droplists_state": {},
    "sales_files": {},
    "namebio": {"enabled": True},  # daily download of NameBio's free sales statistics
    "namebio_state": {},
    "feed_godaddy": {},
    "feed_godaddy_state": {},
    "feed_godaddy_bids": {},  # names that had bids in the last file: [bids, first seen] for momentum
}

SECRET_KEYS = {"secret", "tfa", "reg_password", "password", "pat", "api_key", "secret_key", "api_secret", "api_token", "token", "sign_key",
               "secret_access_key", "access_key_secret", "session_token", "bot_token", "app_key", "client_secret", "link_key"}


def now_iso() -> str:
    return utcnow().isoformat(timespec="milliseconds")


def parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


class DB:
    def __init__(self, path: str | Path = "dropcatch.db"):
        self.path = str(path)
        new = not Path(self.path).exists()
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.lock = threading.RLock()
        if new and self.path != ":memory:":
            try:
                os.chmod(self.path, 0o600)  # holds registrar keys
            except OSError:
                pass

    # Columns added after a release: older databases get them on open.
    ADDED_COLUMNS = [("races", "coupon", "TEXT"), ("schedules", "coupon", "TEXT"), ("watches", "coupon", "TEXT"),
                     ("watches", "min_score", "REAL"), ("watches", "score", "INTEGER"),
                     ("sales_keywords", "mx", "REAL"), ("sales_keywords", "sd", "REAL"), ("sales_tlds", "data", "TEXT"),
                     ("attempts", "ms", "INTEGER"), ("portfolio", "floor", "REAL"),
                     ("schedules", "expected_at", "TEXT"), ("outcomes", "expected_at", "TEXT"), ("outcomes", "next_ask", "REAL"),
                     ("outcomes", "why", "TEXT"), ("outcomes", "tlds", "INTEGER"), ("outcomes", "final_at", "TEXT"),
                     ("portfolio", "asking_since", "TEXT"), ("portfolio", "cuts", "INTEGER"), ("portfolio", "sale_page", "TEXT"),
                     ("portfolio", "listed", "TEXT"), ("offers", "remind_at", "TEXT"), ("offers", "answered_at", "TEXT"), ("offers", "reminded", "TEXT")]

    def _migrate(self) -> None:
        for table, col, decl in self.ADDED_COLUMNS:
            have = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            if col not in have:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        # 0.6.3: the auto-buy minimum went from 62 to 95. Move databases still on the old default, once.
        done = self.conn.execute("SELECT 1 FROM settings WHERE key='migrated_min95'").fetchone()
        if not done:
            row = self.conn.execute("SELECT value FROM settings WHERE key='scoring'").fetchone()
            if row:
                val = json.loads(row[0])
                if isinstance(val, dict) and val.get("min_score") == 62:
                    val["min_score"] = 95
                    self.conn.execute("UPDATE settings SET value=? WHERE key='scoring'", (json.dumps(val),))
            self.conn.execute("INSERT INTO settings(key, value) VALUES ('migrated_min95', 'true')")

    # ---- generic helpers ----
    def q(self, sql: str, args: tuple | list = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args)]

    def one(self, sql: str, args: tuple | list = ()) -> dict | None:
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def x(self, sql: str, args: tuple | list = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, args)
            return cur.lastrowid or cur.rowcount

    @contextmanager
    def quick(self, on: bool = True):
        """Writes in here don't wait for the disk. A race writes a line per request, and each wait would hold up every
        other request. Only a power cut can lose the last few lines; nothing about money belongs in here."""
        with self.lock:
            if on:
                self.conn.execute("PRAGMA synchronous=NORMAL")
            try:
                yield
            finally:
                self.conn.execute("PRAGMA synchronous=FULL")

    def update(self, table: str, row_id: int, **fields) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE {table} SET {cols} WHERE id=?", [*fields.values(), row_id])

    # ---- settings ----
    def setting(self, key: str):
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        default = DEFAULT_SETTINGS.get(key)
        if not row:
            return json.loads(json.dumps(default))
        val = json.loads(row["value"])
        if isinstance(default, dict) and isinstance(val, dict):
            return {**default, **val}
        return val

    def set_setting(self, key: str, value) -> None:
        self.x("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, json.dumps(value)))

    def all_settings(self) -> dict:
        return {k: self.setting(k) for k in DEFAULT_SETTINGS}

    # ---- accounts ----
    def accounts(self, enabled_only: bool = False) -> list[dict]:
        sql = "SELECT * FROM accounts" + (" WHERE enabled=1" if enabled_only else "") + " ORDER BY position, registrar"
        rows = self.q(sql)
        for r in rows:
            r["config"] = json.loads(r["config"])
        return rows

    def account(self, registrar: str) -> dict | None:
        r = self.one("SELECT * FROM accounts WHERE registrar=?", (registrar,))
        if r:
            r["config"] = json.loads(r["config"])
        return r

    def save_account(self, registrar: str, config: dict, enabled: bool = True) -> None:
        pos = self.one("SELECT COALESCE(MAX(position), -1) + 1 AS p FROM accounts")["p"]
        self.x("INSERT INTO accounts(registrar, config, enabled, position) VALUES (?,?,?,?) "
               "ON CONFLICT(registrar) DO UPDATE SET config=excluded.config, enabled=excluded.enabled",
               (registrar, json.dumps(config), int(enabled), pos))

    def reorder_accounts(self, keys: list[str]) -> None:
        for i, k in enumerate(keys):
            self.x("UPDATE accounts SET position=? WHERE registrar=?", (i, k))

    # ---- attempts ----
    def log_attempt(self, kind: str, ref_id: int | None, domain: str, registrar: str, status: str,
                    error_code: str = "", http_status: int | None = None, message: str = "", ms: int | None = None) -> None:
        with self.quick(status != "caught"):
            self.x("INSERT INTO attempts(kind, ref_id, at, domain, registrar, status, error_code, http_status, message, ms) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (kind, ref_id, now_iso(), domain, registrar, status, error_code, http_status, message[:500], ms))

    def attempt_stats(self, kind: str, ref_id: int) -> dict:
        rows = self.q("SELECT status, COUNT(*) AS n FROM attempts WHERE kind=? AND ref_id=? GROUP BY status",
                      (kind, ref_id))
        s = {r["status"]: r["n"] for r in rows}
        return {"sent": sum(s.values()), "catches": s.get("caught", 0), "taken": s.get("taken", 0),
                "rate_limited": s.get("rate_limited", 0), "errors": s.get("error", 0),
                "timeouts": s.get("timeout", 0)}

    def attempts(self, kind: str, ref_id: int, limit: int = 500, status: str | None = None,
                 oldest_first: bool = False) -> list[dict]:
        """Attempts for one run, each with `n`: its 1-based number within that run."""
        sql = ("SELECT * FROM (SELECT *, ROW_NUMBER() OVER (ORDER BY id) AS n FROM attempts "
               "WHERE kind=? AND ref_id=?)")
        args: list = [kind, ref_id]
        if status:
            sql += " WHERE status=?"
            args.append(status)
        order = "ASC" if oldest_first else "DESC"
        return self.q(sql + f" ORDER BY id {order} LIMIT ?", [*args, limit])


def mask(config: dict) -> dict:
    """Hide secrets before sending a config to the browser."""
    return {k: ("••••••••" if k in SECRET_KEYS and v else v) for k, v in config.items()}


def unmask(new: dict, old: dict) -> dict:
    """Keep stored secrets when the browser sends back the mask."""
    return {k: (old.get(k, "") if v == "••••••••" else v) for k, v in new.items()}
