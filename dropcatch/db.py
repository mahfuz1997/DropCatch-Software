"""SQLite-backed watchlist."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS watch (
    domain          TEXT PRIMARY KEY,
    stage           TEXT NOT NULL DEFAULT 'unknown',
    estimated_drop  TEXT,
    max_price       REAL,
    priority        INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'watching',  -- watching|caught|lost|error
    caught_by       TEXT,
    note            TEXT,
    updated_at      TEXT
);
CREATE TABLE IF NOT EXISTS attempt_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    domain    TEXT NOT NULL,
    registrar TEXT NOT NULL,
    ok        INTEGER NOT NULL,
    message   TEXT,
    at        TEXT NOT NULL
);
"""


@dataclass
class WatchItem:
    domain: str
    stage: str
    estimated_drop: datetime | None
    max_price: float | None
    priority: int
    status: str
    caught_by: str | None
    note: str | None


def _row(r: sqlite3.Row) -> WatchItem:
    return WatchItem(
        domain=r["domain"],
        stage=r["stage"],
        estimated_drop=datetime.fromisoformat(r["estimated_drop"]) if r["estimated_drop"] else None,
        max_price=r["max_price"],
        priority=r["priority"],
        status=r["status"],
        caught_by=r["caught_by"],
        note=r["note"],
    )


class Store:
    def __init__(self, path: str | Path = "dropcatch.db"):
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def add(self, domain: str, max_price: float | None = None, priority: int = 0) -> None:
        self.conn.execute(
            "INSERT INTO watch(domain, max_price, priority, updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(domain) DO UPDATE SET max_price=excluded.max_price, priority=excluded.priority",
            (domain.lower().strip(), max_price, priority, datetime.now(timezone.utc).isoformat()),
        )
        self.conn.commit()

    def remove(self, domain: str) -> bool:
        cur = self.conn.execute("DELETE FROM watch WHERE domain=?", (domain.lower(),))
        self.conn.commit()
        return cur.rowcount > 0

    def update_state(self, domain: str, stage: str, estimated_drop: datetime | None, note: str) -> None:
        self.conn.execute(
            "UPDATE watch SET stage=?, estimated_drop=?, note=?, updated_at=? WHERE domain=?",
            (stage, estimated_drop.isoformat() if estimated_drop else None, note,
             datetime.now(timezone.utc).isoformat(), domain),
        )
        self.conn.commit()

    def set_status(self, domain: str, status: str, caught_by: str | None = None) -> None:
        self.conn.execute(
            "UPDATE watch SET status=?, caught_by=?, updated_at=? WHERE domain=?",
            (status, caught_by, datetime.now(timezone.utc).isoformat(), domain),
        )
        self.conn.commit()

    def log_attempt(self, domain: str, registrar: str, ok: bool, message: str) -> None:
        self.conn.execute(
            "INSERT INTO attempt_log(domain, registrar, ok, message, at) VALUES (?,?,?,?,?)",
            (domain, registrar, int(ok), message, datetime.now(timezone.utc).isoformat()),
        )
        self.conn.commit()

    def get(self, domain: str) -> WatchItem | None:
        r = self.conn.execute("SELECT * FROM watch WHERE domain=?", (domain.lower(),)).fetchone()
        return _row(r) if r else None

    def all(self, status: str | None = None) -> list[WatchItem]:
        q = "SELECT * FROM watch"
        args: tuple = ()
        if status:
            q += " WHERE status=?"
            args = (status,)
        q += " ORDER BY estimated_drop IS NULL, estimated_drop, priority DESC"
        return [_row(r) for r in self.conn.execute(q, args)]

    def attempts(self, domain: str) -> list[sqlite3.Row]:
        return list(self.conn.execute(
            "SELECT * FROM attempt_log WHERE domain=? ORDER BY id", (domain,)))
