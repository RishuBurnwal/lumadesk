"""SQLite storage: WAL, single writer lock, settings cache, audit log."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from .config import SETTINGS_SPEC, db_path, default_settings, prepare_data_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    can_control   INTEGER NOT NULL DEFAULT 1,
    can_shell     INTEGER NOT NULL DEFAULT 0,
    created_at    REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    jti           TEXT PRIMARY KEY,
    username      TEXT NOT NULL,
    created_at    REAL NOT NULL,
    last_activity REAL NOT NULL,
    expires_at    REAL NOT NULL,
    approved      INTEGER NOT NULL DEFAULT 0,
    ip            TEXT,
    controller    INTEGER NOT NULL DEFAULT 0,
    display_name  TEXT NOT NULL DEFAULT 'client'
);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    ts     REAL NOT NULL,
    event  TEXT NOT NULL,
    actor  TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT ''
);
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._cache: dict[str, object] = {}
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)
            self._migrate()
            self._conn.commit()
        self._seed_settings()
        self._load_cache()

    # --- settings ---------------------------------------------------------
    def _migrate(self) -> None:
        """Additive migrations for databases created by an older version."""
        columns = {row[1] for row in self._conn.execute("PRAGMA table_info(sessions)")}
        if "display_name" not in columns:
            self._conn.execute(
                "ALTER TABLE sessions ADD COLUMN display_name TEXT NOT NULL DEFAULT 'client'"
            )

    def _seed_settings(self) -> None:
        defaults = default_settings()
        with self._lock:
            for key, value in defaults.items():
                self._conn.execute(
                    "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                    (key, SETTINGS_SPEC[key].dump(value)),
                )
            self._conn.commit()

    def _load_cache(self) -> None:
        rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
        cache: dict[str, object] = {}
        for row in rows:
            spec = SETTINGS_SPEC.get(row["key"])
            if spec is not None:
                try:
                    cache[row["key"]] = spec.parse(row["value"])
                except (ValueError, TypeError):
                    cache[row["key"]] = spec.default
        for key, spec in SETTINGS_SPEC.items():
            cache.setdefault(key, spec.default)
        self._cache = cache

    def settings(self) -> dict[str, object]:
        """Cached settings snapshot (invalidated on every set)."""
        return dict(self._cache)

    def get_setting(self, key: str) -> object:
        if key not in SETTINGS_SPEC:
            raise KeyError(key)
        return self._cache.get(key, SETTINGS_SPEC[key].default)

    def set_setting(self, key: str, value: object) -> object:
        spec = SETTINGS_SPEC[key]  # KeyError for unknown keys
        clean = spec.coerce(value)
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, spec.dump(clean)),
            )
            self._conn.commit()
        self._cache[key] = clean  # invalidate/refresh the cache
        return clean

    def update_settings(self, values: dict[str, object]) -> dict[str, object]:
        """Validate every value first, then write atomically. All-or-nothing."""
        cleaned: dict[str, object] = {}
        for key, value in values.items():
            if key not in SETTINGS_SPEC:
                raise KeyError(key)
            cleaned[key] = SETTINGS_SPEC[key].coerce(value)
        with self._lock:
            for key, value in cleaned.items():
                self._conn.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, SETTINGS_SPEC[key].dump(value)),
                )
            self._conn.commit()
        self._cache.update(cleaned)
        return cleaned

    # --- audit ------------------------------------------------------------
    def audit(self, event: str, actor: str = "host", detail: str = "") -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO audit_log(ts, event, actor, detail) VALUES (?, ?, ?, ?)",
                (time.time(), event, actor, detail),
            )
            self._conn.commit()

    def prune_audit(self, retention_days: int) -> int:
        """Delete audit rows older than the retention window (D21); returns rows removed."""
        cutoff = time.time() - retention_days * 86400
        with self._lock:
            cur = self._conn.execute("DELETE FROM audit_log WHERE ts < ?", (cutoff,))
            self._conn.commit()
            return cur.rowcount

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def open_db(data_dir: Path | str | None = None) -> Database:
    d = prepare_data_dir(data_dir)
    return Database(db_path(d))
