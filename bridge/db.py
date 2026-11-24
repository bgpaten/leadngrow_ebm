"""SQLite persistence: campaigns (JSON documents) + an append-only event log."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS campaigns (
  id TEXT PRIMARY KEY,
  data TEXT NOT NULL,
  updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sources (
  id TEXT PRIMARY KEY,
  data TEXT NOT NULL,
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  type TEXT NOT NULL,
  data TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = str(path)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        if str(path) != ":memory:":
            self._conn.execute("PRAGMA journal_mode=WAL")  # readers keep working while big batches are written
            self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(SCHEMA)
        self._lock = threading.Lock()

    # campaigns ---------------------------------------------------------
    def save_campaign(self, c: dict[str, Any]) -> None:
        c["updatedAt"] = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO campaigns(id, data, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
                (c["id"], json.dumps(c, ensure_ascii=False), c["updatedAt"]),
            )

    def get_campaign(self, cid: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT data FROM campaigns WHERE id=?", (cid,)).fetchone()
        return json.loads(row[0]) if row else None

    def list_campaigns(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT data FROM campaigns ORDER BY json_extract(data,'$.createdAt')").fetchall()
        return [json.loads(r[0]) for r in rows]

    # data sources (API endpoints + uploaded files) ----------------------
    def save_source(self, src: dict[str, Any]) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO sources(id, data, created_at) VALUES(?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                (src["id"], json.dumps(src, ensure_ascii=False), src.get("createdAt", time.time())),
            )

    def get_source(self, sid: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT data FROM sources WHERE id=?", (sid,)).fetchone()
        return json.loads(row[0]) if row else None

    def list_sources(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT data FROM sources ORDER BY created_at").fetchall()
        return [json.loads(r[0]) for r in rows]

    def delete_source(self, sid: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM sources WHERE id=?", (sid,))

    # settings (trigger rules, intel cache, dedupe keys) -----------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT data FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        with self._lock, self._conn:
            self._conn.execute("INSERT INTO settings(key, data) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET data=excluded.data",
                               (key, json.dumps(value, ensure_ascii=False)))

    # events ------------------------------------------------------------
    def log_event(self, ev: dict[str, Any]) -> None:
        with self._lock, self._conn:
            self._conn.execute("INSERT INTO events(ts, type, data) VALUES(?,?,?)",
                               (time.time(), ev.get("type", "?"), json.dumps(ev, ensure_ascii=False)))

    def recent_events(self, limit: int = 60) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT data FROM events ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
        return [json.loads(r[0]) for r in reversed(rows)]

    def close(self) -> None:
        # Take the lock: closing while another thread is inside an execute() on this connection crashes the process
        # (access violation) instead of raising. Afterwards late callers get a normal sqlite3.ProgrammingError.
        with self._lock:
            self._conn.close()
