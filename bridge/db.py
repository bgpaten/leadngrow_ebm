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
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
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
        self._conn.close()
