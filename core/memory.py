"""Persistent user profile and conversation memory backed by SQLite."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Dict, List, Optional

import config
from .database import YouthDatabase


class MemoryManager:
    """Thread-safe memory facade backed by data/youth_memory.db."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        profile_path: Optional[Path] = None,
    ) -> None:
        if db_path is not None:
            resolved_db = db_path
        elif profile_path is not None:
            resolved_db = (
                profile_path
                if profile_path.suffix == ".db"
                else profile_path.with_suffix(".db")
            )
        else:
            resolved_db = config.SQLITE_DB_PATH

        self._db = YouthDatabase(db_path=resolved_db)
        self._legacy_json_path = profile_path if (profile_path and profile_path.suffix == ".json") else config.USER_PROFILE_PATH
        self._migrate_legacy_json_if_needed()

    def _migrate_legacy_json_if_needed(self) -> None:
        """One-time migration from legacy user_profile.json into SQLite if DB is empty."""
        if not self._legacy_json_path.exists():
            return
        if self._db.count_profile_entries() > 0 or self._db.count_history_entries() > 0:
            return
        try:
            raw = json.loads(self._legacy_json_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return
            if raw.get("user_name"):
                self._db.save_user_info("user_name", str(raw["user_name"]), category="identity")
            for k, v in (raw.get("preferences") or {}).items():
                if v:
                    self._db.save_user_info(str(k), str(v), category="preference")
            apps = [str(a) for a in (raw.get("favorite_apps") or []) if str(a).strip()]
            if apps:
                self._db.save_user_info("favorite_apps", ", ".join(apps), category="favorite")
            for k, v in (raw.get("facts") or {}).items():
                if v:
                    self._db.save_user_info(str(k), str(v))
            hist = raw.get("history") or []
            i = 0
            while i + 1 < len(hist):
                u_msg = hist[i]
                m_msg = hist[i + 1]
                if (
                    isinstance(u_msg, dict)
                    and isinstance(m_msg, dict)
                    and u_msg.get("role") == "user"
                    and m_msg.get("role") == "model"
                ):
                    self._db.append_turn(str(u_msg.get("text", "")), str(m_msg.get("text", "")))
                    i += 2
                else:
                    i += 1
        except Exception:
            pass

    def remember_fact(self, key: str, value: str, category: str = "") -> str:
        """Store or update a user preference, identity field, or fact in SQLite."""
        return self._db.save_user_info(key, value, category=category)

    def recall_profile(self) -> str:
        """Return a concise summary of stored user profile fields."""
        return self._db.format_user_profile()

    def delete_fact(self, key: str) -> str:
        """Delete a stored user profile entry by key."""
        return self._db.delete_user_info(key)

    def get_recent_history(self, max_turns: int = 12) -> List[Dict[str, str]]:
        """Return recent user/model exchange pairs from SQLite."""
        return self._db.get_recent_history(max_turns=max_turns)

    def append_turn(self, user_text: str, model_text: str, max_turns: int = 12) -> None:
        """Persist a completed conversation turn in SQLite."""
        self._db.append_turn(user_text, model_text)

    def close(self) -> None:
        self._db.close()


_MEMORY_SINGLETON: Optional[MemoryManager] = None
_SINGLETON_LOCK = threading.Lock()


def get_memory_manager() -> MemoryManager:
    """Return the process-wide thread-safe MemoryManager singleton."""
    global _MEMORY_SINGLETON
    with _SINGLETON_LOCK:
        if _MEMORY_SINGLETON is None:
            _MEMORY_SINGLETON = MemoryManager()
        return _MEMORY_SINGLETON


def save_user_info(key: str, value: str) -> str:
    """Save or update a personal user fact, name, preferred language, favorite app, or preference in SQLite.

    Args:
        key: Field name such as 'user_name', 'preferred_language', 'favorite_app', 'favorite_folder', or 'note'.
        value: Value to remember persistently across restarts.
    """
    return get_memory_manager().remember_fact(key, value)


def get_user_info() -> str:
    """Retrieve all saved personal user preferences, identity details, and notes from SQLite."""
    return get_memory_manager().recall_profile()


def delete_user_info(key: str) -> str:
    """Remove a saved personal preference or note from the user profile database.

    Args:
        key: Field name to delete (for example: 'favorite_app', 'city', or 'note').
    """
    return get_memory_manager().delete_fact(key)


# Backward-compatible aliases
def remember_user_fact(key: str, value: str) -> str:
    """Save a personal fact, name, favorite app, or preference about the user to persistent memory."""
    return save_user_info(key, value)


def recall_user_profile() -> str:
    """Retrieve the user's saved name, preferences, favorite apps, and remembered facts."""
    return get_user_info()
