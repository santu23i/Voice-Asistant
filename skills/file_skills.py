"""Cross-platform file and folder creation skills for Linux and Windows."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path


def _linux_xdg_dir(xdg_key: str, fallback: Path) -> Path:
    if os.name == "nt":
        return fallback
    user_dirs = Path.home() / ".config" / "user-dirs.dirs"
    if user_dirs.exists():
        try:
            text = user_dirs.read_text(encoding="utf-8", errors="ignore")
            match = re.search(rf'^{xdg_key}\s*=\s*"([^"]+)"', text, flags=re.MULTILINE)
            if match:
                raw = match.group(1).replace("$HOME", str(Path.home()))
                candidate = Path(os.path.expandvars(os.path.expanduser(raw)))
                return candidate
        except OSError:
            pass
    try:
        arg = xdg_key.replace("XDG_", "").replace("_DIR", "")
        out = subprocess.check_output(["xdg-user-dir", arg], text=True, stderr=subprocess.DEVNULL).strip()
        if out:
            return Path(out)
    except Exception:
        pass
    return fallback


def _resolve_friendly_dir(name: str) -> Path:
    home = Path.home()
    if name == "desktop":
        if os.name == "nt":
            standard = home / "Desktop"
            onedrive = home / "OneDrive" / "Desktop"
            return standard if standard.exists() or not onedrive.exists() else onedrive
        return _linux_xdg_dir("XDG_DESKTOP_DIR", home / "Desktop")
    if name in {"documents", "docs"}:
        return (
            home / "Documents"
            if os.name == "nt"
            else _linux_xdg_dir("XDG_DOCUMENTS_DIR", home / "Documents")
        )
    if name in {"downloads", "download"}:
        return (
            home / "Downloads"
            if os.name == "nt"
            else _linux_xdg_dir("XDG_DOWNLOAD_DIR", home / "Downloads")
        )
    if name == "home":
        return home
    return Path.cwd()


def resolve_location(location: str = "desktop") -> Path:
    """Resolve friendly location names or explicit paths across Linux and Windows."""
    raw = (location or "desktop").strip()
    lowered = raw.lower()
    if lowered in {"desktop", "documents", "docs", "downloads", "download", "home", "current", "cwd", ".", "workspace"}:
        return _resolve_friendly_dir(lowered)

    expanded = Path(os.path.expandvars(os.path.expanduser(raw)))
    if not expanded.is_absolute():
        expanded = Path.home() / expanded
    return expanded


def _resolve_target_path(item_name: str, location: str) -> Path:
    cleaned = (item_name or "").strip()
    if not cleaned:
        raise ValueError("Item name cannot be empty.")

    expanded_item = Path(os.path.expandvars(os.path.expanduser(cleaned)))
    if expanded_item.is_absolute():
        return expanded_item

    base_dir = resolve_location(location)
    return (base_dir / expanded_item).resolve()


def create_folder(folder_name: str, location: str = "desktop") -> str:
    """Create a directory at a friendly location (desktop, documents, downloads, home, current) or explicit path.

    Args:
        folder_name: Name of the folder (or nested relative path) to create.
        location: Target directory ('desktop', 'documents', 'downloads', 'home', 'current', or explicit path).
    """
    try:
        target = _resolve_target_path(folder_name, location)
        os.makedirs(target, exist_ok=True)
        return f"Folder created at {target}."
    except Exception as exc:
        return f"Could not create folder '{folder_name}': {exc}"


def create_file(file_name: str, location: str = "desktop", content: str = "") -> str:
    """Create a file at a friendly location or explicit path, optionally writing initial text content.

    Args:
        file_name: File name (e.g. 'notes.txt', 'app.py') to create.
        location: Target directory ('desktop', 'documents', 'downloads', 'home', 'current', or explicit path).
        content: Optional initial text or code content to write into the file.
    """
    try:
        target = _resolve_target_path(file_name, location)
        os.makedirs(target.parent, exist_ok=True)
        target.write_text(content or "", encoding="utf-8")
        return f"File created at {target}."
    except Exception as exc:
        return f"Could not create file '{file_name}': {exc}"
