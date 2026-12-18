"""Thread-safe SQLite database for YOUTH user personalization and chat history."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Dict, List, Optional

import config


def _infer_category(key: str) -> str:
    lowered = key.lower()
    if lowered in {"name", "user_name", "my_name", "full_name"}:
        return "identity"
    if lowered in {"language", "preferred_language", "response_style", "tone", "os", "preferred_os"}:
        return "preference"
    if "favorite" in lowered or "fav_" in lowered:
        return "favorite"
    return "note"


def _normalize_key(key: str) -> str:
    cleaned = (key or "").strip().lower().replace(" ", "_")
    if cleaned in {"name", "my_name", "full_name"}:
        return "user_name"
    return cleaned


class YouthDatabase:
    """Thread-safe SQLite wrapper storing user_profile and conversation_history."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self._db_path = db_path or config.SQLITE_DB_PATH
        self._lock = threading.RLock()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            try:
                self._conn.execute("PRAGMA journal_mode=WAL;")
            except sqlite3.Error:
                pass
            with self._conn:
                self._conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS user_profile (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL,
                        category TEXT NOT NULL DEFAULT 'note',
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                    """
                )
                self._conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS conversation_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        role TEXT NOT NULL CHECK(role IN ('user', 'model')),
                        content TEXT NOT NULL,
                        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                    """
                )

    def save_user_info(self, key: str, value: str, category: str = "") -> str:
        """Insert or update a user profile attribute in SQLite."""
        norm_key = _normalize_key(key)
        clean_val = (value or "").strip()
        if not norm_key or not clean_val:
            return "Please provide both a key and a value to save."

        chosen_cat = (category or "").strip().lower() or _infer_category(norm_key)
        with self._lock:
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO user_profile (key, value, category, updated_at)
                    VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        category = excluded.category,
                        updated_at = CURRENT_TIMESTAMP;
                    """,
                    (norm_key, clean_val, chosen_cat),
                )
        return f"Saved to your profile: {norm_key.replace('_', ' ')} is {clean_val}."

    def get_user_info(self) -> Dict[str, Dict[str, str]]:
        """Return all stored user_profile rows keyed by normalized key."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT key, value, category, updated_at FROM user_profile ORDER BY category, key;"
            ).fetchall()
            return {
                row["key"]: {
                    "value": row["value"],
                    "category": row["category"],
                    "updated_at": str(row["updated_at"]),
                }
                for row in rows
            }

    def format_user_profile(self) -> str:
        """Format saved user profile entries as a concise string for Gemini prompts."""
        entries = self.get_user_info()
        if not entries:
            return "No personal details saved yet."
        parts = [
            f"{k.replace('_', ' ')}: {meta['value']}"
            for k, meta in entries.items()
            if meta.get("value")
        ]
        return " | ".join(parts) if parts else "No personal details saved yet."

    def delete_user_info(self, key: str) -> str:
        """Delete a stored preference or fact from user_profile by key."""
        norm_key = _normalize_key(key)
        if not norm_key:
            return "Please specify which saved detail key to delete."

        with self._lock:
            with self._conn:
                cursor = self._conn.execute(
                    "DELETE FROM user_profile WHERE key = ?;",
                    (norm_key,),
                )
                if cursor.rowcount == 0:
                    return f"No saved profile detail found for '{norm_key.replace('_', ' ')}'."
        return f"Removed '{norm_key.replace('_', ' ')}' from your saved profile."

    def append_turn(self, user_text: str, model_text: str) -> None:
        """Persist a completed user/assistant conversation turn in SQLite."""
        u_clean = (user_text or "").strip()
        m_clean = (model_text or "").strip()
        if not u_clean or not m_clean:
            return

        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO conversation_history (role, content) VALUES ('user', ?);",
                    (u_clean,),
                )
                self._conn.execute(
                    "INSERT INTO conversation_history (role, content) VALUES ('model', ?);",
                    (m_clean,),
                )

    def get_recent_history(self, max_turns: int = 12) -> List[Dict[str, str]]:
        """Retrieve the most recent max_turns exchanges in chronological order."""
        limit = max(1, int(max_turns) * 2)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT role, content
                FROM conversation_history
                ORDER BY id DESC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
        ordered = list(reversed(rows))
        return [{"role": row["role"], "text": row["content"]} for row in ordered]

    def count_profile_entries(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM user_profile;").fetchone()
            return int(row["cnt"]) if row else 0

    def count_history_entries(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM conversation_history;").fetchone()
            return int(row["cnt"]) if row else 0

    def close(self) -> None:
        """Close the SQLite connection cleanly."""
        with self._lock:
            self._conn.close()
