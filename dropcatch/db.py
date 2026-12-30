"""SQLite storage. Every job (races, scheduled windows, registry watches, price
checks) lives here, so a restart picks up exactly where it left off.

One connection writes, a little at a time. Background threads read through connections of their own, so a long report
or a list being saved never holds up the requests of a race."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
import zlib
from asyncio import _get_running_loop
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import vault
from .clock import utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS setting_rows (               -- the long lists inside a setting, in pieces (DB.set_setting)
    key TEXT NOT NULL, part TEXT NOT NULL, n INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY(key, part, n));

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
-- The same lines added up by day, run, name, account and answer (DB.fold).
CREATE TABLE IF NOT EXISTS request_totals (
    day TEXT NOT NULL, kind TEXT NOT NULL, ref_id INTEGER NOT NULL, domain TEXT NOT NULL, registrar TEXT NOT NULL,
    status TEXT NOT NULL, error_code TEXT NOT NULL, n INTEGER NOT NULL, ms INTEGER, timed INTEGER NOT NULL, message TEXT NOT NULL,
    first TEXT NOT NULL, last TEXT NOT NULL, PRIMARY KEY(day, kind, ref_id, domain, registrar, status, error_code)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS request_totals_ref ON request_totals(kind, ref_id);
CREATE TABLE IF NOT EXISTS old_requests (               -- lines over three months old, a run at a time, packed (DB.pack)
    kind TEXT NOT NULL, ref_id INTEGER NOT NULL, upto INTEGER NOT NULL, lines BLOB NOT NULL, PRIMARY KEY(kind, ref_id, upto));
CREATE TABLE IF NOT EXISTS request_fold (upto INTEGER NOT NULL);  -- the last line that is in the totals
INSERT INTO request_fold SELECT 0 WHERE NOT EXISTS (SELECT 1 FROM request_fold);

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
-- What the app thought while it followed a run (follow.py), and how that compares with when names were taken.
CREATE TABLE IF NOT EXISTS run_told (day TEXT NOT NULL, after REAL NOT NULL, late REAL, sure REAL, pace REAL);
CREATE INDEX IF NOT EXISTS run_told_day ON run_told(day);
CREATE TABLE IF NOT EXISTS run_checks (day TEXT PRIMARY KEY, names INTEGER, inside INTEGER, median REAL, width REAL, off TEXT, at TEXT);
-- People who asked about names you own (offers.py).
CREATE TABLE IF NOT EXISTS offers (
    id INTEGER PRIMARY KEY, domain TEXT NOT NULL, at TEXT NOT NULL, who TEXT, contact TEXT, amount REAL, reply REAL,
    status TEXT NOT NULL DEFAULT 'open',          -- open|answered|accepted|declined|gone
    notes TEXT);
CREATE INDEX IF NOT EXISTS offers_domain ON offers(domain);
CREATE TABLE IF NOT EXISTS score_days (day TEXT NOT NULL, kind TEXT NOT NULL, low REAL, scores TEXT NOT NULL, top TEXT NOT NULL,
    at TEXT, PRIMARY KEY(day, kind));  -- how many names had each score (minimum.py)
CREATE TABLE IF NOT EXISTS buyers (domain TEXT PRIMARY KEY, rows TEXT NOT NULL, at TEXT);  -- websites on the same name (buyers.py)
CREATE TABLE IF NOT EXISTS sites (domain TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT, moved TEXT, at TEXT NOT NULL);  -- front pages opened for Live Twins (livetwins.py)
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
CREATE TABLE IF NOT EXISTS auction_bids (               -- names with bids in GoDaddy's last list, for the momentum (feeds.py)
    domain TEXT PRIMARY KEY, bids REAL NOT NULL, first TEXT NOT NULL) WITHOUT ROWID;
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
CREATE TABLE IF NOT EXISTS seen (                        -- what the registry last said when you asked about a name (known.py)
    domain TEXT PRIMARY KEY, status TEXT NOT NULL, at TEXT NOT NULL, drop_at TEXT);
CREATE TABLE IF NOT EXISTS past_use (domain TEXT PRIMARY KEY, data TEXT NOT NULL, at TEXT NOT NULL);  -- Wayback Machine (pastuse.py)
CREATE TABLE IF NOT EXISTS comps (                       -- sales you imported (comps.py)
    domain TEXT NOT NULL, price REAL NOT NULL, sold_at TEXT, venue TEXT, words TEXT NOT NULL, PRIMARY KEY(domain, price));
CREATE TABLE IF NOT EXISTS reports (                    -- a day's sales from one source: pasted, found by you, or read at NameHot (salesreport.py)
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, source TEXT NOT NULL DEFAULT '', at TEXT NOT NULL, UNIQUE(day, source));
CREATE TABLE IF NOT EXISTS report_sales (               -- est, low, high: what the app said before it knew the price; 0 for nothing
    report INTEGER NOT NULL, domain TEXT NOT NULL, price REAL NOT NULL, auction INTEGER NOT NULL DEFAULT 0,
    est REAL, low REAL, high REAL, words TEXT NOT NULL, PRIMARY KEY(report, domain)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS ledger (id INTEGER PRIMARY KEY, domain TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL, amount REAL NOT NULL);
CREATE TABLE IF NOT EXISTS decisions (                  -- what the app did by itself, and why (DB.decide)
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, domain TEXT NOT NULL, do TEXT NOT NULL, why TEXT NOT NULL, score REAL,
    registrar TEXT, n INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS decisions_domain ON decisions(domain, id);
CREATE INDEX IF NOT EXISTS decisions_at ON decisions(at);
CREATE TABLE IF NOT EXISTS practice (                   -- names practice mode would have bought (practice.py)
    domain TEXT PRIMARY KEY, at TEXT NOT NULL, how TEXT NOT NULL, registrar TEXT, price REAL, renewal REAL, score REAL,
    outcome TEXT, checked_at TEXT, by_whom TEXT);      -- outcome: free|stayed|taken
CREATE TABLE IF NOT EXISTS rejected (domain TEXT PRIMARY KEY, at TEXT NOT NULL);  -- names you never want to see again
CREATE TABLE IF NOT EXISTS saved_filters (              -- finder.py
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, rules TEXT NOT NULL, notify INTEGER NOT NULL DEFAULT 1, created_at TEXT);
CREATE TABLE IF NOT EXISTS filter_hits (filter_id INTEGER NOT NULL, domain TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(filter_id, domain));
CREATE TABLE IF NOT EXISTS offer_events (               -- what happened with each buyer (offers.py)
    id INTEGER PRIMARY KEY, offer_id INTEGER NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL, text TEXT, amount REAL);
CREATE INDEX IF NOT EXISTS offer_events_offer ON offer_events(offer_id, id);
CREATE TABLE IF NOT EXISTS held_alerts (id INTEGER PRIMARY KEY, at TEXT NOT NULL, event TEXT, subject TEXT, body TEXT);  -- quiet hours
-- Place + service finder: places and service words (built-in ones are added on first use; yours are custom=1).
CREATE TABLE IF NOT EXISTS geo_places (
    name TEXT PRIMARY KEY, kind TEXT NOT NULL, cc TEXT NOT NULL DEFAULT '', pop INTEGER NOT NULL DEFAULT 0,
    region TEXT NOT NULL DEFAULT '', common INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1,
    custom INTEGER NOT NULL DEFAULT 0);
DROP INDEX IF EXISTS geo_places_cc;  -- until 0.15: it made filling the table write three times as much
CREATE TABLE IF NOT EXISTS geo_services (
    word TEXT PRIMARY KEY, category TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
    custom INTEGER NOT NULL DEFAULT 0);
"""

# Made once the columns added later are there. "requests" is every request ever sent: the totals, and the lines not in them
# yet (NOT INDEXED: found by their number, or a question about one name would go through all its old lines).
AFTER = """
CREATE INDEX IF NOT EXISTS attempts_domain ON attempts(domain, at);
CREATE INDEX IF NOT EXISTS schedules_status ON schedules(status, start_at);
"""
REQUESTS = """CREATE VIEW requests AS
    SELECT day, kind, ref_id, domain, registrar, status, error_code, n, ms, timed, message, first, last FROM request_totals
    UNION ALL SELECT substr(at, 1, 10), kind, COALESCE(ref_id, 0), domain, registrar, status, COALESCE(error_code, ''), 1, ms, ms IS NOT NULL,
    COALESCE(message, ''), at, at FROM attempts NOT INDEXED WHERE id > (SELECT upto FROM request_fold)"""
FOLD = """INSERT INTO request_totals(day, kind, ref_id, domain, registrar, status, error_code, n, ms, timed, message, first, last)
    VALUES (:day, :kind, :ref_id, :domain, :registrar, :status, :error_code, :n, :ms, :timed, :message, :first, :last)
    ON CONFLICT(day, kind, ref_id, domain, registrar, status, error_code) DO UPDATE SET n=n + excluded.n,
    ms=CASE WHEN ms IS NULL THEN excluded.ms ELSE ms + COALESCE(excluded.ms, 0) END, timed=timed + excluded.timed,
    message=MAX(message, excluded.message), first=MIN(first, excluded.first), last=MAX(last, excluded.last)"""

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
               "update": True, "backorder": True, "plan": True, "precheck": True, "weekly": True, "offer": True, "filter": True, "report": True},
    "quiet": {"enabled": False, "from": 23, "to": 7},  # this PC's own time; urgent alerts still come through
    "practice": {"on": False},      # automatic buying only writes down what it would have done (practice.py)
    "precheck": {"enabled": True},  # half an hour before the drop (precheck.py)
    "pace": {"learn": True},        # each account's fastest accepted pace (pace.py)
    "blocklist": {"enabled": True, "block": True},
    "taste": {"enabled": True},
    "buyers": {"auto": True},
    "window": {"lead_minutes": 5, "after_minutes": 60, "interval_ms": 500},
    "droptimes": {"focus": True, "live": True, "fast_ms": 200},  # ask fastest around the moment a name should drop
    "boost": {"enabled": False, "min_score": 95, "accounts": 3,  # the best names through several accounts at once
              "switch": True,   # another account takes over when one keeps refusing in the middle of a race
              "spread": True},  # names dropping together go to different accounts
    # What the app may buy by itself. usual_price stands in where a registrar doesn't report what it charged.
    "spending": {"stopped": False, "limits": True, "names_day": 10, "max_day": 200, "max_renewal": 0, "need_price": False, "max_month": 1000,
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
    "claude_key": {},                       # hash of the key in the file for the Claude app (claude.py)
    "selling": {"email": "", "title": "", "about": "", "priced": False},
    "updates": {"check": True, "auto": False},
    "update_state": {},
    "scoring": {"gate": True, "min_score": 95, "count_bonus": True},  # auto-buy only the very best; review the rest
    "learning": {"enabled": True},  # the scoring corrects its own weights a little each day
    "learned": {"weights": {}},     # parameter -> multiplier learned so far
    "report_sources": {},           # where sales reports come from -> may the app learn from them (salesreport.py)
    "report_reminder": {"on": True, "time": "19:00"},  # when a report comes out, on this PC's own clock; it covers the day before
    "report_reminder_state": {"sent": "", "skipped": []},
    "price_lessons": {"weights": {}, "log": []},  # what the reports taught the price estimates
    "namehot": {"enabled": True},  # NameHot's new sales, read every day (namehot.py)
    "namehot_state": {},
    "droplists": {},
    "droplists_state": {},
    "sales_files": {},
    "namebio": {"enabled": True},  # daily download of NameBio's free sales statistics
    "namebio_state": {},
    "feed_godaddy": {},
    "feed_godaddy_state": {},
}

SECRET_KEYS = {"secret", "tfa", "reg_password", "password", "pat", "api_key", "secret_key", "api_secret", "api_token", "token", "sign_key",
               "secret_access_key", "access_key_secret", "session_token", "bot_token", "app_key", "client_secret", "link_key", "proxy_url"}


def now_iso() -> str:
    return utcnow().isoformat(timespec="milliseconds")


LONG_LIST, PIECE = 100, 50  # a list longer than this is stored apart, so many rows to a piece


def _apart(value) -> tuple[Any, dict[str, list]]:
    """(the value without its long lists of rows, where each one belongs -> its rows). They sit in "rows", or one level down."""
    if not isinstance(value, dict):
        return value, {}
    long = lambda v: isinstance(v, list) and len(v) > LONG_LIST  # noqa: E731
    cut = {"": value["rows"]} if long(value.get("rows")) else {}
    cut.update((k, v["rows"]) for k, v in value.items() if k and isinstance(v, dict) and long(v.get("rows")))
    if not cut:
        return value, {}
    rest = {k: {x: y for x, y in v.items() if x != "rows"} if k in cut else v for k, v in value.items() if k != "rows" or "" not in cut}
    return rest, cut


def _rows(c: sqlite3.Connection, sql: str, args, plain: bool) -> list:
    if not plain:
        return [dict(r) for r in c.execute(sql, args)]
    cur = c.cursor()
    cur.row_factory = None
    return cur.execute(sql, args).fetchall()


def parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


APART = "\0apart"  # marks a setting whose long lists are in setting_rows
LOG = 4000  # rows written before the log is worth emptying: about 20 MB
SIZE = "octet_length" if sqlite3.sqlite_version_info >= (3, 43) else "length"  # known without reading the text
LINE = ("id", "at", "domain", "registrar", "status", "error_code", "http_status", "message", "ms")  # a request line as it is packed


class DB:
    def __init__(self, path: str | Path = "dropcatch.db"):
        self.path = str(path)
        new = not Path(self.path).exists()
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA wal_autocheckpoint=20000")  # checkpoint() does it sooner, where nobody waits for it
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.executescript(AFTER)
        have = self.conn.execute("SELECT sql FROM sqlite_master WHERE type='view' AND name='requests'").fetchone()
        if not have or have[0] != REQUESTS:  # only when it changed, and in one step: another program may have this file open
            self.conn.executescript(f"BEGIN IMMEDIATE; DROP VIEW IF EXISTS requests; {REQUESTS}; COMMIT;")
        self.lock = threading.RLock()
        self._quick = False
        self._readers: deque[sqlite3.Connection] | None = None if self.path == ":memory:" else deque()  # not in use now
        self._emptied = self.conn.total_changes
        self._folding = threading.Lock()
        self._looked: dict[str, tuple] = {}
        self.stamps: dict[str, int] = {}  # setting, or some other data -> times it was saved since the start: a cheap "did it change"
        self._kept: dict[str, tuple] = {}
        self._seal_keys()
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
                     ("portfolio", "listed", "TEXT"), ("offers", "remind_at", "TEXT"), ("offers", "answered_at", "TEXT"), ("offers", "reminded", "TEXT"),
                     ("purchases", "confirmed", "TEXT"), ("purchases", "confirmed_at", "TEXT"), ("purchases", "looks", "INTEGER"),
                     ("offers", "agreed", "REAL"), ("offers", "moved_at", "TEXT"),
                     ("watches", "top", "INTEGER"),  # goes first when names drop together (plan.py)
                     # what NameHot says of a sale: where it was, seen|reported|confirmed, and by whom. twin: also in 1 your reports or finds, 2 files you imported
                     ("report_sales", "venue", "TEXT NOT NULL DEFAULT ''"), ("report_sales", "level", "TEXT NOT NULL DEFAULT ''"),
                     ("report_sales", "reporter", "TEXT NOT NULL DEFAULT ''"), ("report_sales", "twin", "INTEGER NOT NULL DEFAULT 0")]

    def _migrate(self) -> None:
        for table, col, decl in self.ADDED_COLUMNS:
            have = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            if col not in have:
                try:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
                except sqlite3.OperationalError as e:
                    if "duplicate column" not in str(e):  # another program opened it at the same moment, and has added it
                        raise
        # 0.6.3: the auto-buy minimum went from 62 to 95. Move databases still on the old default, once.
        done = self.conn.execute("SELECT 1 FROM settings WHERE key='migrated_min95'").fetchone()
        if not done:
            row = self.conn.execute("SELECT value FROM settings WHERE key='scoring'").fetchone()
            if row:
                val = json.loads(row[0])
                if isinstance(val, dict) and val.get("min_score") == 62:
                    val["min_score"] = 95
                    self.conn.execute("UPDATE settings SET value=? WHERE key='scoring'", (json.dumps(val),))
            self.conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES ('migrated_min95', 'true')")

    # ---- generic helpers ----
    def q(self, sql: str, args: tuple | list = (), plain: bool = False) -> list:
        """The rows as dicts. plain=True: as tuples, which takes half the time, for a long table that is only walked through."""
        # A background thread reads through its own connection: it sees everything saved so far, waits for nobody and
        # nobody waits for it. Not in the middle of its own writing, and not on the thread that runs the races.
        if self._readers is None or _get_running_loop() is not None or self.lock._is_owned() or sql.lstrip()[:6].upper() != "SELECT":
            with self.lock:
                return _rows(self.conn, sql, args, plain)
        c = self._reader()
        try:
            return _rows(c, sql, args, plain)
        finally:
            self._readers.append(c)

    def _reader(self) -> sqlite3.Connection:
        try:
            return self._readers.pop()
        except IndexError:
            c = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA query_only=1")
            return c

    def close(self) -> None:
        while self._readers:
            self._readers.pop().close()
        self.conn.close()

    def among(self, sql: str, names) -> list[dict]:
        """Rows of the names in a long list. sql ends in "IN"."""
        names, out = list(names), []
        for i in range(0, len(names), 500):
            part = names[i:i + 500]
            out += self.q(f"{sql} ({','.join('?' * len(part))})", part)
        return out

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
            on = on and not self._quick and not self.conn.in_transaction  # the outermost one decides
            if on:
                self.conn.execute("PRAGMA synchronous=NORMAL")
                self._quick = True
            try:
                yield
            finally:
                if on:
                    self._quick = False
                    self.conn.execute("PRAGMA synchronous=FULL")

    @contextmanager
    def together(self):
        """The writes in here are one: a single trip to the disk, and all of them or none. Keep it short."""
        with self.lock:
            if self.conn.in_transaction:  # part of a larger one
                yield
                return
            self.conn.execute("BEGIN")
            try:
                yield
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            self.conn.execute("COMMIT")

    def many(self, sql: str, rows: list, size: int = 400, safe: bool = False) -> int:
        """Write a long list in pieces, each a single transaction. In between everybody else gets a turn, so that a race
        never waits for a list. safe=True is for what you typed or pasted: it is on the disk when this returns.

        Each piece writes every page of the table it touched. Rows in the order of the table's key touch a page only once;
        in any other order a long list writes the whole table many times over."""
        rest = _get_running_loop() is None
        for i in range(0, len(rows), size):
            with self.quick(not safe or i + size < len(rows)), self.together():  # the last trip to the disk covers them all
                self.conn.executemany(sql, rows[i:i + size])
            if rest and self.conn.total_changes - self._emptied > LOG:
                self.checkpoint()  # nobody waits for this one
            elif rest and i + size < len(rows):
                time.sleep(0.001)  # without it the next piece takes the lock again before anyone who waits for it
        return len(rows)

    def refill(self, table: str, columns: str, rows: list) -> None:
        """Replace everything in a table. The new rows go into a second one, in pieces, and then take its place at once."""
        new = f"{table}_new"
        with self.lock:
            made = self.conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()[0]
            self.conn.execute(f"DROP TABLE IF EXISTS {new}")
            self.conn.execute(re.sub(rf'^CREATE TABLE\s+"?{table}"?', f"CREATE TABLE {new}", made, count=1))
        self.many(f"INSERT OR REPLACE INTO {new}({columns}) VALUES ({', '.join('?' * len(columns.split(',')))})", rows)
        with self.quick(), self.together():
            self.conn.execute(f"DROP TABLE {table}")
            self.conn.execute(f"ALTER TABLE {new} RENAME TO {table}")

    def checkpoint(self) -> bool:
        """Move what the log holds into the database file, through another connection. Left to SQLite, a write would do it,
        and everybody who writes would wait up to 0.1 s for it. Call it from a background thread."""
        done = self.conn.total_changes
        if self._readers is None or done == self._emptied:
            return False
        c = self._reader()
        try:
            c.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchall()
        finally:
            self._readers.append(c)
        self._emptied = done
        return True

    def update(self, table: str, row_id: int, **fields) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE {table} SET {cols} WHERE id=?", [*fields.values(), row_id])

    # ---- what was worked out before ----
    def saved(self, what: str) -> None:
        """Raises its stamp. Call it after the write, never before: whoever sees the new number has to find the new data."""
        self.stamps[what] = self.stamps.get(what, 0) + 1

    def kept(self, name: str, key, work: Callable):
        """What work() said last time, while the key is still the same. The key holds what the answer depends on, and is read
        before the answer is worked out. Don't change what you get."""
        had = self._kept.get(name)
        if had is None or had[0] != key:
            had = self._kept[name] = (key, work())
        return had[1]

    def last_request(self) -> int:
        """Another number after each request line, for kept(). Lines are only added, pack() changes no sum and never deletes
        the newest one, so no number comes twice."""
        return self.one("SELECT MAX(id) n FROM attempts")["n"] or 0

    # ---- settings ----
    def look(self, key: str):
        """A short setting that is asked for name after name: read again only when it was saved. Don't change what you get."""
        stamp, kept = self.stamps.get(key, 0), self._looked.get(key)
        if kept is None or kept[0] != stamp:
            kept = self._looked[key] = (stamp, self.setting(key))
        return kept[1]

    def setting(self, key: str, rows: bool = True):
        """What is stored under a key. rows=False leaves out the long lists: a look at a list's state costs nothing then."""
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        default = DEFAULT_SETTINGS.get(key)
        if not row:
            return json.loads(json.dumps(default))
        val = json.loads(row["value"])
        if isinstance(val, dict):
            if val.pop(APART, None) and rows:
                val = self._joined(key)
            elif not rows:  # stored in one piece by an older version, or too short to cut
                val = _apart(val)[0]
            val = vault.unseal_all(val)
            if isinstance(default, dict):
                return {**default, **val}
        return val

    def _joined(self, key: str) -> dict:
        """A setting with its long lists back in place. Asked in one go, so nobody can change it in between."""
        val, lists = {}, {}
        for r in self.q("SELECT '' part, -1 n, value data FROM settings WHERE key=? UNION ALL "
                        "SELECT part, n, data FROM setting_rows WHERE key=? ORDER BY part, n", (key, key)):
            if r["n"] < 0:
                val = json.loads(r["data"])
            else:
                lists.setdefault(r["part"], []).extend(json.loads(r["data"]))
        val.pop(APART, None)
        for part, got in lists.items():
            (val.setdefault(part, {}) if part else val)["rows"] = got
        return val

    def set_setting(self, key: str, value) -> None:
        if isinstance(value, dict) and not SECRET_KEYS.isdisjoint(value):
            value = vault.seal_all(value, SECRET_KEYS)
        save = "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value"
        value, lists = _apart(value)
        if not lists and not (isinstance(value, dict) and ("rows" in value or any(isinstance(v, dict) and "rows" in v for v in value.values()))):
            self.x(save, (key, json.dumps(value)))
            return self.saved(key)
        # A list of names. Python makes one text of 800 KB without letting anyone else run, so it is made in pieces, and
        # only the pieces that differ are written.
        new = {(part, i // PIECE): json.dumps(rows[i:i + PIECE]) for part, rows in lists.items() for i in range(0, len(rows), PIECE)}
        text = json.dumps({**value, APART: 1} if lists else value)
        with self.quick(), self.together():
            old = {(r["part"], r["n"]): r["data"] for r in self.q("SELECT part, n, data FROM setting_rows WHERE key=?", (key,))}
            self.x(save, (key, text))
            self.conn.executemany("INSERT INTO setting_rows(key, part, n, data) VALUES (?,?,?,?) ON CONFLICT(key, part, n) DO UPDATE SET data=excluded.data",
                                  [(key, *k, v) for k, v in new.items() if old.get(k) != v])
            self.conn.executemany("DELETE FROM setting_rows WHERE key=? AND part=? AND n=?", [(key, *k) for k in old.keys() - new.keys()])
        self.saved(key)

    def all_settings(self) -> dict:
        return {k: self.setting(k, rows=False) for k in DEFAULT_SETTINGS}

    # ---- accounts ----
    def accounts(self, enabled_only: bool = False) -> list[dict]:
        sql = "SELECT * FROM accounts" + (" WHERE enabled=1" if enabled_only else "") + " ORDER BY position, registrar"
        rows = self.q(sql)
        for r in rows:
            r["config"] = self._config(r)
        return rows

    @staticmethod
    def _config(r: dict) -> dict:
        return vault.unseal_all(json.loads(r["config"]))

    def _seal_keys(self) -> None:
        """Keys saved before the app encrypted them. The old text is wiped from the file, not only replaced."""
        if not vault.available():
            return
        n = 0
        for table, col, key in (("accounts", "config", "registrar"), ("settings", "value", "key")):
            for r in self.conn.execute(f"SELECT {key} k, {col} v FROM {table}").fetchall():
                if table == "settings" and len(r["v"]) > 20_000:
                    continue  # a list, never a key
                val = json.loads(r["v"])
                if isinstance(val, dict) and (new := vault.seal_all(val, SECRET_KEYS)) != val:
                    self.conn.execute(f"UPDATE {table} SET {col}=? WHERE {key}=?", (json.dumps(new), r["k"]))
                    n += 1
        if n:
            self.conn.execute("VACUUM")
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def lost_keys(self) -> list[str]:
        """Accounts and settings with a key that was encrypted on another PC."""
        out = [r["registrar"] for r in self.q("SELECT registrar, config FROM accounts") if vault.lost(json.loads(r["config"]))]
        for r in self.q(f"SELECT key, value FROM settings WHERE {SIZE}(value) < 20000 AND value LIKE '%' || ? || '%'", (vault.MARK,)):
            if isinstance(v := json.loads(r["value"]), dict) and vault.lost(v):
                out.append(r["key"])
        return out

    def account(self, registrar: str) -> dict | None:
        r = self.one("SELECT * FROM accounts WHERE registrar=?", (registrar,))
        if r:
            r["config"] = self._config(r)
        return r

    def save_account(self, registrar: str, config: dict, enabled: bool = True) -> None:
        pos = self.one("SELECT COALESCE(MAX(position), -1) + 1 AS p FROM accounts")["p"]
        self.x("INSERT INTO accounts(registrar, config, enabled, position) VALUES (?,?,?,?) "
               "ON CONFLICT(registrar) DO UPDATE SET config=excluded.config, enabled=excluded.enabled",
               (registrar, json.dumps(vault.seal_all(config, SECRET_KEYS)), int(enabled), pos))

    def reorder_accounts(self, keys: list[str]) -> None:
        for i, k in enumerate(keys):
            self.x("UPDATE accounts SET position=? WHERE registrar=?", (i, k))

    # ---- what the app decided by itself ----
    def decide(self, domain: str, do: str, why: str, score: float | None = None, registrar: str = "") -> None:
        """One line for the decision log. The same decision again only moves its line up and counts."""
        with self.lock, self.quick():
            last = self.one("SELECT id, do, why FROM decisions WHERE domain=? ORDER BY id DESC LIMIT 1", (domain,))
            if last and last["do"] == do and last["why"] == why[:500]:
                self.x("UPDATE decisions SET at=?, n=n+1 WHERE id=?", (now_iso(), last["id"]))
            else:
                self.x("INSERT INTO decisions(at, domain, do, why, score, registrar) VALUES (?,?,?,?,?,?)",
                       (now_iso(), domain, do, why[:500], score, registrar))

    # ---- attempts ----
    def log_attempt(self, kind: str, ref_id: int | None, domain: str, registrar: str, status: str,
                    error_code: str = "", http_status: int | None = None, message: str = "", ms: int | None = None) -> None:
        with self.quick(status != "caught"):
            self.x("INSERT INTO attempts(kind, ref_id, at, domain, registrar, status, error_code, http_status, message, ms) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (kind, ref_id, now_iso(), domain, registrar, status, error_code, http_status, message[:500], ms))

    def fold(self, piece: int = 10_000) -> int:
        """Add the new request lines to the totals, so that no page has to count a million lines. Counted on a reading
        connection; only the few sums are written. Call it from a background thread."""
        with self._folding:
            last, end = self.one("SELECT upto FROM request_fold")["upto"], self.one("SELECT COALESCE(MAX(id), 0) n FROM attempts")["n"]
            for a in range(last, end, piece):
                to = min(a + piece, end)
                sums = self.q("SELECT substr(at, 1, 10) day, kind, COALESCE(ref_id, 0) ref_id, domain, registrar, status, COALESCE(error_code, '') error_code, "
                              "COUNT(*) n, SUM(ms) ms, COUNT(ms) timed, MAX(COALESCE(message, '')) message, MIN(at) first, MAX(at) last FROM attempts "
                              "WHERE id > ? AND id <= ? GROUP BY 1, 2, 3, 4, 5, 6, 7", (a, to))
                with self.quick(), self.together():
                    self.conn.executemany(FOLD, sums)
                    self.conn.execute("UPDATE request_fold SET upto=?", (to,))
                if _get_running_loop() is None:
                    time.sleep(0.001)
            return max(0, end - last)

    def runs_stats(self, kind: str, runs: list[int]) -> dict[int, dict]:
        """How the requests of these races or windows were answered: run -> numbers."""
        got: dict[int, dict[str, int]] = {i: {} for i in runs}
        for i in range(0, len(runs), 500):
            part = runs[i:i + 500]
            for r in self.q(f"SELECT ref_id, status, SUM(n) n FROM requests WHERE kind=? AND ref_id IN ({','.join('?' * len(part))}) "
                            "GROUP BY ref_id, status", (kind, *part)):
                got[r["ref_id"]][r["status"]] = r["n"]
        return {k: _stats(s) for k, s in got.items()}

    def attempt_stats(self, kind: str, ref_id: int) -> dict:
        return self.runs_stats(kind, [ref_id])[ref_id]

    def pack(self, kind: str, ref_id: int, upto: int) -> int:
        """Put the lines of one run, up to a line, into one compressed piece: a tenth of the room, and still there to look
        at (attempts, lines_of). They are only deleted once that piece is stored. The lines of catches stay as well, and so
        does the newest line of all: SQLite would give its number to the next request, and fold() has counted that one."""
        last = self.one("SELECT COALESCE(MAX(upto), 0) n FROM old_requests WHERE kind=? AND ref_id=?", (kind, ref_id))["n"]
        z, out, n = zlib.compressobj(), [], 0
        while rows := self.q(f"SELECT {', '.join(LINE)} FROM attempts WHERE kind=? AND ref_id=? AND id > ? AND id <= ? ORDER BY id LIMIT 200",
                             (kind, ref_id, last, upto)):
            last, n = rows[-1]["id"], n + len(rows)
            out.append(z.compress(json.dumps([[r[k] for k in LINE] for r in rows]).encode() + b"\n"))
        if n:
            self.x("INSERT INTO old_requests(kind, ref_id, upto, lines) VALUES (?,?,?,?)", (kind, ref_id, last, b"".join([*out, z.flush()])))
        self.many("DELETE FROM attempts WHERE id=?", [(r["id"],) for r in self.q(
            "SELECT id FROM attempts WHERE kind=? AND ref_id=? AND id <= ? AND status != 'caught' AND id < (SELECT MAX(id) FROM attempts)",
            (kind, ref_id, last))], 100)
        return n

    def _packed(self, kind: str, ref_id: int) -> list[dict]:
        got = self.q("SELECT lines FROM old_requests WHERE kind=? AND ref_id=? ORDER BY upto", (kind, ref_id))
        return [{**dict(zip(LINE, x)), "kind": kind, "ref_id": ref_id} for r in got for part in zlib.decompress(r["lines"]).splitlines()
                for x in json.loads(part)]

    def lines_of(self, domain: str) -> list[dict]:
        """Every request for a name, oldest first."""
        old = {r["id"]: r for run in self.q("SELECT DISTINCT t.kind, t.ref_id FROM request_totals t JOIN old_requests o ON o.kind=t.kind AND "
                                            "o.ref_id=t.ref_id WHERE t.domain=?", (domain,)) for r in self._packed(**run) if r["domain"] == domain}
        return [*old.values(), *(r for r in self.q("SELECT * FROM attempts WHERE domain=? ORDER BY id", (domain,)) if r["id"] not in old)]

    def shrink(self) -> bool:
        """Give the room of deleted rows back to the disk, when that is worth it. Everything waits a second or two for it."""
        free, pages, size = (next(iter(self.one(f"PRAGMA {k}").values())) for k in ("freelist_count", "page_count", "page_size"))
        if free * size < 50e6 or free * 4 < pages:
            return False
        with self.lock:
            self.conn.execute("VACUUM")
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return True

    def attempts(self, kind: str, ref_id: int, limit: int = 500, status: str | None = None,
                 oldest_first: bool = False) -> list[dict]:
        """Attempts for one run, each with `n`: its 1-based number within that run."""
        if old := self._packed(kind, ref_id):
            rows = old + self.q("SELECT * FROM attempts WHERE kind=? AND ref_id=? AND id > ? ORDER BY id", (kind, ref_id, old[-1]["id"]))
            rows = [{**r, "n": i} for i, r in enumerate(rows, 1) if not status or r["status"] == status]
            return (rows if oldest_first else rows[::-1])[:limit]
        sql = ("SELECT * FROM (SELECT *, ROW_NUMBER() OVER (ORDER BY id) AS n FROM attempts "
               "WHERE kind=? AND ref_id=?)")
        args: list = [kind, ref_id]
        if status:
            sql += " WHERE status=?"
            args.append(status)
        order = "ASC" if oldest_first else "DESC"
        return self.q(sql + f" ORDER BY id {order} LIMIT ?", [*args, limit])


def _stats(s: dict[str, int]) -> dict:
    return {"sent": sum(s.values()), "catches": s.get("caught", 0), "taken": s.get("taken", 0),
            "rate_limited": s.get("rate_limited", 0), "errors": s.get("error", 0),
            "timeouts": s.get("timeout", 0)}


def mask(config: dict) -> dict:
    """Hide secrets before sending a config to the browser."""
    return {k: ("••••••••" if k in SECRET_KEYS and v else v) for k, v in config.items()}


def unmask(new: dict, old: dict) -> dict:
    """Keep stored secrets when the browser sends back the mask."""
    return {k: (old.get(k, "") if v == "••••••••" else v) for k, v in new.items()}
