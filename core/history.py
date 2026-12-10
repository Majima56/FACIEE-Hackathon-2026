"""Bounded SQLite event history shared by acquisition and vision workers.

The store records admitted sensor events, link transitions and notable AI
observations so a restart no longer erases what happened. It never stores
RFID identifiers: the state layer already reduces a scan to "card scanned".
Writes never propagate failures into acquisition; history is best-effort.
"""

import logging
import math
import os
import sqlite3
import stat
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

MAX_KIND = 32
MAX_KEY = 32
MAX_VALUE = 80
MAX_DETAIL = 200
DEFAULT_ROWS = 10000
PRUNE_INTERVAL = 256
MAX_LIMIT = 500
# Replayed gateway recovery records are cache fills, not fresh observations.
REPLAY_MAX_AGE = 60

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    key TEXT,
    value TEXT,
    detail TEXT
)
"""


def default_path():
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "hearth" / "history.db"


def _bounded(value, limit):
    if value is None:
        return None
    return str(value).strip()[:limit] or None


class HistoryStore:
    """Append-only, size-capped event log. One process, one connection."""

    def __init__(self, path, *, max_rows=DEFAULT_ROWS, prune_interval=PRUNE_INTERVAL,
                 wall_clock=None):
        if type(max_rows) is not int or max_rows < 1:
            raise ValueError("max_rows must be a positive integer")
        if type(prune_interval) is not int or prune_interval < 1:
            raise ValueError("prune_interval must be a positive integer")
        self.path = Path(path).expanduser()
        self.max_rows = max_rows
        self._prune_interval = prune_interval
        self._wall_clock = wall_clock or (
            lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        parent = self.path.parent.stat()
        if parent.st_uid != os.getuid() or stat.S_IMODE(parent.st_mode) & 0o077:
            raise ValueError("History directory must be private and owned by this account (0700)")
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            info = self.path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
                raise ValueError("History file must be a private regular file (0600)")
        else:
            os.close(fd)
        for suffix in ("-wal", "-shm"):
            try:
                info = Path(str(self.path) + suffix).lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
                raise ValueError("History sidecars must be private regular files")
        self._lock = Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.execute(SCHEMA)
        self._db.commit()
        self._writes = 0
        self._last_periodic = {}
        self._restrict_permissions()
        self._prune()

    def record_live(self, **fields):
        """Record periodic telemetry at most once per 60 seconds per kind, plus error edges."""
        kind = fields.get("kind")
        if kind in ("gas", "dht"):
            now = time.monotonic()
            error = fields.get("value") == "read error"
            prior = self._last_periodic.get(kind)
            if prior and now - prior[0] < 60 and error == prior[1]:
                return False
            if self.record(**fields):
                self._last_periodic[kind] = (now, error)
                return True
            return False
        return self.record(**fields)

    def _restrict_permissions(self):
        for suffix in ("", "-wal", "-shm"):
            try:
                os.chmod(f"{self.path}{suffix}", 0o600)
            except OSError:
                pass

    def record(self, *, kind, key=None, value=None, detail=None, age_seconds=None):
        """Store one event; returns True only when a row was written.

        Events recovered with a receipt age beyond REPLAY_MAX_AGE are skipped:
        they refresh the dashboard cache but are not new observations.
        """
        if age_seconds is not None:
            if (type(age_seconds) not in (int, float) or not math.isfinite(age_seconds)
                    or age_seconds < 0):
                return False
            if age_seconds > REPLAY_MAX_AGE:
                return False
        row_kind = _bounded(kind, MAX_KIND)
        if row_kind is None:
            return False
        try:
            with self._lock:
                self._db.execute(
                    "INSERT INTO events (recorded_at, kind, key, value, detail)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (self._wall_clock(), row_kind,
                     _bounded(key, MAX_KEY), _bounded(value, MAX_VALUE),
                     _bounded(detail, MAX_DETAIL)))
                self._writes += 1
                if self._writes % self._prune_interval == 0:
                    self._prune_locked()
                self._db.commit()
            return True
        except sqlite3.Error:
            logging.warning("Event history write failed; continuing without it")
            return False

    def _prune(self):
        try:
            with self._lock:
                self._prune_locked()
                self._db.commit()
        except sqlite3.Error:
            logging.warning("Event history prune failed; continuing with existing rows")

    def _prune_locked(self):
        self._db.execute(
            "DELETE FROM events WHERE id <= (SELECT COALESCE(MAX(id), 0) FROM events) - ?",
            (self.max_rows,))

    def recent(self, limit=50, *, kind=None, before=None):
        """Newest-first rows, optionally filtered by kind and exclusive upper id."""
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            raise ValueError("limit must be an integer") from None
        limit = max(1, min(limit, MAX_LIMIT))
        clauses, params = [], []
        if kind:
            clauses.append("kind = ?")
            params.append(str(kind)[:MAX_KIND])
        if before is not None:
            if type(before) is not int or not 1 <= before <= 2**63 - 1:
                raise ValueError("before must be a positive row id")
            clauses.append("id < ?")
            params.append(before)
        query = "SELECT id, recorded_at, kind, key, value, detail FROM events"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._db.execute(query, params).fetchall()
        names = ("id", "recorded_at", "kind", "key", "value", "detail")
        return [dict(zip(names, row)) for row in rows]

    def close(self):
        try:
            with self._lock:
                self._db.close()
        except sqlite3.Error:
            pass
