"""Centralized configuration for the YOUTH Voice Assistant."""

from __future__ import annotations

import os
import platform
import shutil
from pathlib import Path
from typing import Dict, List

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _resolve_path(raw: str) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = BASE_DIR / path
    return path


def _detect_app_target(env_var: str, candidates: List[str]) -> str:
    configured = os.getenv(env_var, "").strip()
    if configured:
        return configured

    for candidate in candidates:
        expanded = os.path.expandvars(os.path.expanduser(candidate))
        if os.path.isabs(expanded) and os.path.exists(expanded):
            return expanded
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    return ""


APP_NAME: str = os.getenv("APP_NAME", "YOUTH").strip() or "YOUTH"
SYSTEM_OS: str = platform.system()

# Speech recognition settings
SPEECH_LANGUAGE: str = os.getenv("SPEECH_LANGUAGE", "en-in").strip() or "en-in"
SPEECH_PAUSE_THRESHOLD: float = _env_float("SPEECH_PAUSE_THRESHOLD", 1.0)
SPEECH_PHRASE_TIME_LIMIT: float = _env_float("SPEECH_PHRASE_TIME_LIMIT", 12.0)
SPEECH_ENERGY_THRESHOLD: float = _env_float("SPEECH_ENERGY_THRESHOLD", 300.0)
SPEECH_DYNAMIC_ENERGY: bool = _env_bool("SPEECH_DYNAMIC_ENERGY", True)
_raw_mic_idx = os.getenv("MIC_DEVICE_INDEX", "").strip()
MIC_DEVICE_INDEX: int | None = int(_raw_mic_idx) if _raw_mic_idx.lstrip("-").isdigit() else None

# Text-to-speech settings
TTS_ENGINE: str = os.getenv("TTS_ENGINE", "auto").strip().lower() or "auto"
EDGE_TTS_VOICE_EN: str = os.getenv("EDGE_TTS_VOICE_EN", "en-IN-NeerjaNeural").strip() or "en-IN-NeerjaNeural"
EDGE_TTS_VOICE_HI: str = os.getenv("EDGE_TTS_VOICE_HI", "hi-IN-SwaraNeural").strip() or "hi-IN-SwaraNeural"
EDGE_TTS_VOICE_MR: str = os.getenv("EDGE_TTS_VOICE_MR", "mr-IN-AarohiNeural").strip() or "mr-IN-AarohiNeural"
EDGE_TTS_RATE: str = os.getenv("EDGE_TTS_RATE", "+0%").strip() or "+0%"
PIPER_VOICE: str = os.getenv("PIPER_VOICE", "en_GB-alba-medium").strip() or "en_GB-alba-medium"
PIPER_MODEL_DIR: Path = _resolve_path(os.getenv("PIPER_MODEL_DIR", "./models/tts"))
PIPER_LENGTH_SCALE: float = max(0.4, min(2.5, _env_float("PIPER_LENGTH_SCALE", 1.08)))
TTS_RATE: int = _env_int("TTS_RATE", 175)
TTS_VOLUME: float = max(0.0, min(1.0, _env_float("TTS_VOLUME", 1.0)))
TTS_VOICE: str = os.getenv("TTS_VOICE", "").strip()
TTS_VOICE_INDEX: int = _env_int("TTS_VOICE_INDEX", 0)

# Gemini AI settings
GEMINI_API_KEY: str = (
    os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
).strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
GEMINI_PROJECT_NUMBER: str = os.getenv("GEMINI_PROJECT_NUMBER", "").strip()

# Persistent personalization & conversation memory
USER_PROFILE_PATH: Path = _resolve_path(
    os.getenv("USER_PROFILE_PATH", "./data/user_profile.json")
)
SQLITE_DB_PATH: Path = _resolve_path(
    os.getenv("SQLITE_DB_PATH", "./data/youth_memory.db")
)
CONFIRM_SLEEP: bool = _env_bool("CONFIRM_SLEEP", False)

# News API settings
NEWS_API_KEY: str = os.getenv("NEWS_API_KEY", "").strip()
NEWS_API_URL: str = (
    os.getenv("NEWS_API_URL", "https://newsapi.org/v2/top-headlines").strip()
    or "https://newsapi.org/v2/top-headlines"
)
NEWS_SOURCE: str = os.getenv("NEWS_SOURCE", "bbc-news").strip() or "bbc-news"
NEWS_LIMIT: int = max(1, _env_int("NEWS_LIMIT", 5))

# Geolocation API settings
GEOLOCATION_URL: str = (
    os.getenv("GEOLOCATION_URL", "https://geolocation-db.com/json").strip()
    or "https://geolocation-db.com/json"
)
GEOLOCATION_FALLBACK_URL: str = (
    os.getenv("GEOLOCATION_FALLBACK_URL", "https://ipapi.co/json/").strip()
    or "https://ipapi.co/json/"
)

# Screenshot settings
SCREENSHOT_DIR: Path = _resolve_path(os.getenv("SCREENSHOT_DIR", "./screenshots"))
SCREENSHOT_DELAY_SECONDS: int = max(0, _env_int("SCREENSHOT_DELAY_SECONDS", 3))

# Supported websites
WEBSITES: Dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "wikipedia": "https://www.wikipedia.com",
    "google": "https://www.google.com",
    "gemini": "https://gemini.google.com/app",
    "whatsapp": "https://web.whatsapp.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "chatgpt": "https://chatgpt.com",
}

_TERMINAL_CANDIDATES: List[str] = [
    "gnome-terminal",
    "qterminal",
    "x-terminal-emulator",
    "konsole",
    "xfce4-terminal",
    "xterm",
    r"C:\WINDOWS\system32\cmd.exe",
]

_NOTEPAD_CANDIDATES: List[str] = [
    "mousepad",
    "gedit",
    "xed",
    "kate",
    "notepad.exe",
    "notepad",
]

_EXPLORER_CANDIDATES: List[str] = [
    "thunar",
    "nautilus",
    "dolphin",
    "pcmanfm",
    "explorer.exe",
    "explorer",
]

# Cross-platform desktop application targets
_APP_CANDIDATES: Dict[str, tuple[str, List[str]]] = {
    "code": (
        "APP_CODE_PATH",
        [
            "code",
            r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe",
            "/usr/bin/code",
            "/snap/bin/code",
        ],
    ),
    "chrome": (
        "APP_CHROME_PATH",
        [
            "google-chrome",
            "chromium",
            "chromium-browser",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            "chrome.exe",
        ],
    ),
    "firefox": (
        "APP_FIREFOX_PATH",
        [
            "firefox",
            r"C:\Program Files\Mozilla Firefox\firefox.exe",
            r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe",
        ],
    ),
    "command": ("APP_TERMINAL_PATH", _TERMINAL_CANDIDATES),
    "terminal": ("APP_TERMINAL_PATH", _TERMINAL_CANDIDATES),
    "powershell": (
        "APP_POWERSHELL_PATH",
        [
            "pwsh",
            "powershell",
            "powershell.exe",
        ],
    ),
    "calculator": (
        "APP_CALCULATOR_PATH",
        [
            "gnome-calculator",
            "kcalc",
            "galculator",
            "xcalc",
            "calc.exe",
            "calc",
        ],
    ),
    "notepad": ("APP_NOTEPAD_PATH", _NOTEPAD_CANDIDATES),
    "mousepad": ("APP_NOTEPAD_PATH", _NOTEPAD_CANDIDATES),
    "vlc": (
        "APP_VLC_PATH",
        [
            "vlc",
            r"C:\Program Files\VideoLAN\VLC\vlc.exe",
            r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
        ],
    ),
    "explorer": ("APP_EXPLORER_PATH", _EXPLORER_CANDIDATES),
    "files": ("APP_EXPLORER_PATH", _EXPLORER_CANDIDATES),
}


def get_app_targets() -> Dict[str, str]:
    """Return resolved executable paths for configured desktop applications."""
    return {
        app_name: _detect_app_target(env_var, candidates)
        for app_name, (env_var, candidates) in _APP_CANDIDATES.items()
    }
