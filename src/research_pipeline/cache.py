"""Small SQLite-backed response cache with TTL (thread-safe)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path


def make_key(endpoint: str, payload: dict) -> str:
    blob = json.dumps([endpoint, payload], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


class Cache:
    def __init__(self, path: str | Path = ".cache/exa.sqlite", ttl_seconds: int = 24 * 3600):
        self.ttl = ttl_seconds
        self._lock = threading.Lock()
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, ts REAL, v TEXT)")
        self._db.commit()

    def get(self, key: str):
        with self._lock:
            row = self._db.execute("SELECT ts, v FROM cache WHERE k=?", (key,)).fetchone()
        if not row:
            return None
        ts, v = row
        if self.ttl and time.time() - ts > self.ttl:
            return None
        return json.loads(v)

    def set(self, key: str, value) -> None:
        with self._lock:
            self._db.execute("REPLACE INTO cache VALUES (?,?,?)", (key, time.time(), json.dumps(value)))
            self._db.commit()

    def clear(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM cache")
            self._db.commit()
