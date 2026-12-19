"""Persistent memory: conversation history + remembered facts (SQLite)."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from .config import app_data_dir


class Memory:
    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or (app_data_dir() / "lux.db")
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    text TEXT NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    # ---- conversation ----------------------------------------------------
    def add_message(self, role: str, content: str) -> None:
        if not content.strip():
            return
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO messages (ts, role, content) VALUES (?, ?, ?)",
                (time.time(), role, content),
            )

    def recent_messages(self, limit: int = 20) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT role, content FROM messages ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    def clear_history(self) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM messages")

    # ---- remembered facts --------------------------------------------------
    def remember(self, text: str) -> bool:
        text = text.strip().rstrip(".")
        if not text:
            return False
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO facts (ts, text) VALUES (?, ?)",
                (time.time(), text),
            )
            return cur.rowcount > 0

    def facts(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT text FROM facts ORDER BY id"
            ).fetchall()
        return [r["text"] for r in rows]

    def forget(self, text: str) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "DELETE FROM facts WHERE lower(text) LIKE ?",
                (f"%{text.strip().lower()}%",),
            )
            return cur.rowcount

    def forget_all(self) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM facts")

    # ---- preferences -------------------------------------------------------
    def set_preference(self, key: str, value: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO preferences (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_preference(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM preferences WHERE key = ?", (key,)
            ).fetchone()
        return row["value"] if row else default

    def close(self) -> None:
        with self._lock:
            self._conn.close()
