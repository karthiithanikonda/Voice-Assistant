"""Everything the assistant remembers, kept in one SQLite file on this computer."""

import base64
import ctypes
import json
import os
import sqlite3
import sys
import threading
from datetime import datetime
from pathlib import Path

DEFAULTS = {
    "enabled": True,  # off: no circle, no microphone and no commands, until it is switched on again
    "assistant_name": "Nova",
    "user_name": "",
    "city": "Hyderabad",
    "language": "en-IN",
    "speak": True,
    "voice_rate": 1.0,
    "hands_free": False,  # start listening when the assistant starts
    "name_only": False,  # answer only to the assistant's name
    "bar_mode": "always",  # always, away: page not in view, closed: tab closed, off: never
    "theme": "dark",
    "ai_model": "gemini-3.8-flash",
    "ai_key": "",
    "start_with_windows": False,
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY, text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, text TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reminders (id INTEGER PRIMARY KEY, text TEXT NOT NULL, due TEXT NOT NULL, kind TEXT NOT NULL, fired INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, role TEXT NOT NULL, text TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS moves (id INTEGER PRIMARY KEY, folder TEXT NOT NULL, items TEXT NOT NULL, dirs TEXT NOT NULL, undone INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL);
"""


def data_dir() -> Path:
    base = os.getenv("NOVA_DATA") or Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local/share") / "NovaAssistant"
    path = Path(base)
    path.mkdir(parents=True, exist_ok=True)
    return path


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(function: str, raw: bytes) -> bytes:
    """Let Windows lock or unlock a secret, so that only this Windows user can read it."""
    source = _Blob(len(raw), ctypes.create_string_buffer(raw, len(raw)))
    result = _Blob()
    if not getattr(ctypes.windll.crypt32, function)(
        ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)
    ):
        raise OSError(f"{function} failed")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        ctypes.windll.kernel32.LocalFree(result.data)


def lock_secret(text: str) -> str:
    if not text:
        return ""
    raw = text.encode()
    if sys.platform == "win32":
        return "win:" + base64.b64encode(_dpapi("CryptProtectData", raw)).decode()
    return "raw:" + base64.b64encode(raw).decode()


def unlock_secret(saved: str) -> str:
    if not saved:
        return ""
    kind, _, body = saved.partition(":")
    raw = base64.b64decode(body)
    try:
        return (_dpapi("CryptUnprotectData", raw) if kind == "win" else raw).decode()
    except OSError:
        return ""  # copied from another computer or user


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path | str):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock, self._db:
            self._db.executescript(SCHEMA)

    def run(self, sql: str, *values) -> int:
        """Change something. Returns the new row's id, or how many rows changed."""
        with self._lock, self._db:
            cursor = self._db.execute(sql, values)
            return cursor.lastrowid if sql.lstrip().upper().startswith("INSERT") else cursor.rowcount

    def rows(self, sql: str, *values) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, values).fetchall()]

    # Settings
    def get(self, key: str):
        rows = self.rows("SELECT value FROM settings WHERE key = ?", key)
        return json.loads(rows[0]["value"]) if rows else DEFAULTS.get(key)

    def set(self, key: str, value) -> None:
        self.run("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", key, json.dumps(value))

    def public_settings(self) -> dict:
        settings = {key: self.get(key) for key in DEFAULTS if key != "ai_key"}
        return settings | {"ai_ready": bool(self.get("ai_key"))}

    # Conversation
    def remember(self, role: str, text: str) -> None:
        self.run("INSERT INTO history (role, text, created) VALUES (?, ?, ?)", role, text, now())
        self.run("DELETE FROM history WHERE id <= (SELECT MAX(id) FROM history) - 400")

    def recent(self, count: int) -> list[dict]:
        return self.rows("SELECT role, text, created FROM history ORDER BY id DESC LIMIT ?", count)[::-1]
