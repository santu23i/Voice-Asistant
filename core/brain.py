"""Gemini AI reasoning brain with native function calling, memory, and safety checks."""

from __future__ import annotations

import datetime
import platform
import threading
from typing import Callable, List, Optional

import config
import skills
from .memory import (
    MemoryManager,
    delete_user_info,
    get_memory_manager,
    get_user_info,
    save_user_info,
)


class GeminiUnavailableError(RuntimeError):
    """Raised when Gemini cannot process a request so CommandRouter falls back locally."""


_POWER_LOCK = threading.local()


def _set_pending_power_hook(callback: Optional[Callable[[str], None]]) -> None:
    _POWER_LOCK.callback = callback


def _trigger_power_confirmation(action: str) -> None:
    cb = getattr(_POWER_LOCK, "callback", None)
    if cb is not None:
        cb(action)


# ---------------------------------------------------------------------------
# Typed tool wrappers exposed to Gemini automatic function calling
# ---------------------------------------------------------------------------


def get_current_time() -> str:
    """Get the current local time in hours and minutes."""
    return skills.get_current_time()


def get_system_info() -> str:
    """Get operating system details, CPU usage, memory usage, hostname, and IP address."""
    return skills.get_system_info()


def get_ip_address() -> str:
    """Get the local network IP address and hostname of this computer."""
    return skills.get_ip_address()


def get_location() -> str:
    """Estimate the user's current city and country using IP geolocation."""
    return skills.get_location()


def get_top_news(limit: int = 5) -> str:
    """Fetch top BBC news headlines via NewsAPI.

    Args:
        limit: Number of headlines to fetch (default 5).
    """
    return skills.get_top_news(limit=max(1, min(10, int(limit))))


def search_wikipedia(topic: str) -> str:
    """Look up a concise 2-sentence Wikipedia summary for a topic or person.

    Args:
        topic: Subject, person, or concept to look up on Wikipedia.
    """
    return skills.search_wikipedia(topic)


def search_wikihow(query: str) -> str:
    """Search WikiHow for practical step-by-step instructions on how to do something.

    Args:
        query: A 'how to' question or task description.
    """
    return skills.search_wikihow(query)


def play_youtube(topic: str) -> str:
    """Play a song, music track, or video on YouTube.

    Args:
        topic: Song title, artist, or video search query.
    """
    return skills.play_youtube(topic)


def search_google(query: str) -> str:
    """Search Google in the default web browser on Linux or Windows.

    Args:
        query: Search query text to look up on Google.
    """
    return skills.search_google(query)


def open_website(site_or_url: str) -> str:
    """Open a known website (youtube, github, gmail, chatgpt, gemini, whatsapp) or any domain/URL in the browser.

    Args:
        site_or_url: Website name (e.g. 'github', 'gmail', 'chatgpt') or full domain/URL (e.g. 'openai.com').
    """
    res = skills.open_website(site_or_url)
    return res or f"Could not resolve '{site_or_url}' as a valid website or URL."


def launch_application(app_name: str) -> str:
    """Open a desktop application on Linux or Windows (e.g. VS Code, Chrome, Firefox, terminal, notepad, mousepad, vlc, calculator, explorer).

    Args:
        app_name: Name of the application to open.
    """
    return skills.open_application(app_name) or f"Application '{app_name}' could not be launched."


def control_system_power(action: str) -> str:
    """Request system shutdown, restart, or sleep. Shutdown and restart ALWAYS require user confirmation first.

    Args:
        action: Exact power action: 'shutdown', 'restart', or 'sleep'.
    """
    norm = (action or "").strip().lower()
    alias_map = {
        "shutdown": "shutdown",
        "poweroff": "shutdown",
        "restart": "restart",
        "reboot": "restart",
        "sleep": "sleep",
        "suspend": "sleep",
    }
    resolved = alias_map.get(norm)
    if not resolved:
        return "Unsupported power action. Use 'shutdown', 'restart', or 'sleep'."

    if resolved in {"shutdown", "restart"} or (resolved == "sleep" and config.CONFIRM_SLEEP):
        _trigger_power_confirmation(resolved)
        verb = "shut down" if resolved == "shutdown" else ("restart" if resolved == "restart" else "put the system to sleep")
        return f"Confirmation required before executing {resolved}. Ask the user to say yes to confirm {verb} or no to cancel."

    return skills.run_power_action(resolved)


def create_folder(folder_name: str, location: str = "desktop") -> str:
    """Create a folder at a friendly location (desktop, documents, downloads, home, current) or explicit path.

    Args:
        folder_name: Name of the folder to create.
        location: Target directory ('desktop', 'documents', 'downloads', 'home', 'current', or explicit path).
    """
    return skills.create_folder(folder_name=folder_name, location=location)


def create_file(file_name: str, location: str = "desktop", content: str = "") -> str:
    """Create a file at a friendly location or explicit path with optional initial text content.

    Args:
        file_name: File name to create (e.g. 'notes.txt', 'hello.py').
        location: Target directory ('desktop', 'documents', 'downloads', 'home', 'current', or explicit path).
        content: Optional text or code to write into the file.
    """
    return skills.create_file(file_name=file_name, location=location, content=content)


def take_screenshot(filename: str = "") -> str:
    """Capture a desktop screenshot and save it in the screenshots folder.

    Args:
        filename: Optional file name without extension; leave empty for an automatic timestamp name.
    """
    return skills.take_screenshot(name=filename or None, delay=1)


def open_camera() -> str:
    """Open the live webcam preview window."""
    return skills.open_camera()


def get_joke() -> str:
    """Tell a random programming joke."""
    return skills.get_joke()


_ALL_TOOLS: List[Callable] = [
    get_current_time,
    get_system_info,
    get_ip_address,
    get_location,
    get_top_news,
    search_wikipedia,
    search_wikihow,
    play_youtube,
    search_google,
    open_website,
    launch_application,
    control_system_power,
    create_folder,
    create_file,
    take_screenshot,
    open_camera,
    get_joke,
    save_user_info,
    get_user_info,
    delete_user_info,
]


class GeminiBrain:
    """Orchestrates Gemini reasoning, automatic tool calling, and SQLite memory context."""

    def __init__(
        self,
        memory: Optional[MemoryManager] = None,
        status_callback: Optional[Callable[[str], None]] = None,
        power_request_callback: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._memory = memory or get_memory_manager()
        self._status_callback = status_callback
        self._power_request_callback = power_request_callback
        self._client = None
        self._use_vertex: Optional[bool] = None
        self._active_model: Optional[str] = None
        self._last_status_warning = ""

    def is_configured(self) -> bool:
        """Return True if a real GEMINI_API_KEY is present in configuration."""
        key = config.GEMINI_API_KEY
        return bool(key and key != "PASTE_YOUR_NEW_GEMINI_API_KEY_HERE")

    def _notify_once(self, message: str) -> None:
        if message and message != self._last_status_warning:
            self._last_status_warning = message
            if self._status_callback is not None:
                self._status_callback(message)

    def _build_client(self, use_vertex: bool):
        from google import genai

        if use_vertex:
            return genai.Client(vertexai=True, api_key=config.GEMINI_API_KEY)
        return genai.Client(api_key=config.GEMINI_API_KEY)

    def _build_system_instruction(self) -> str:
        now = datetime.datetime.now().strftime("%A, %d %B %Y, %H:%M")
        profile_summary = self._memory.recall_profile()
        recent_turns = self._memory.get_recent_history(max_turns=6)
        recent_lines = [
            f"{'User' if t['role'] == 'user' else config.APP_NAME}: {t['text']}"
            for t in recent_turns[-6:]
        ]
        recent_context = " | ".join(recent_lines) if recent_lines else "None yet."

        return (
            f"You are {config.APP_NAME}, a smart, polite desktop voice assistant running on "
            f"{platform.system()} ({platform.release()}). Current local date and time: {now}.\n"
            f"Saved user profile (SQLite): {profile_summary}\n"
            f"Recent conversation summary: {recent_context}\n"
            "Guidelines:\n"
            "- Speak naturally in concise, clear sentences suited for voice text-to-speech.\n"
            "- Language rules: If the user speaks or writes in Hindi, respond in clean natural Hindi using Devanagari script (not Romanized Hinglish). "
            "If the user speaks or writes in Marathi, respond in clean natural Marathi using Devanagari script (not Romanized Marathi). "
            "If the user speaks in English or mixed Indian English, respond in natural conversational English.\n"
            "- Never use markdown formatting, asterisks, hashtags, bullet symbols, code backticks, raw URLs, or emojis.\n"
            "- Use tools for desktop actions, Google searches, websites, opening apps, creating files/folders, "
            "system info, web lookups, news, media, screenshots, camera, and user profile management.\n"
            "- When the user shares personal info, preferences, favorite apps, or asks you to remember or forget something, "
            "call save_user_info, get_user_info, or delete_user_info immediately.\n"
            "- Only call control_system_power if the user explicitly asks to shut down, restart, or sleep."
        )

    def _classify_error_message(self, exc: Exception) -> str:
        text = str(exc)
        lowered = text.lower()
        proj_note = (
            f" for Cloud Project {config.GEMINI_PROJECT_NUMBER}"
            if config.GEMINI_PROJECT_NUMBER
            else ""
        )
        if any(tok in lowered for tok in ("service_disabled", "has not been used in project", "api has not been used")):
            return (
                f"Generative Language API appears disabled{proj_note}. "
                "Enable it or verify your key in .env; using offline rule-based fallback."
            )
        if any(tok in lowered for tok in ("401", "403", "api_key_invalid", "permission_denied", "unauthorized")):
            return (
                f"Gemini API rejected credentials{proj_note} "
                "(check GEMINI_API_KEY in .env). Falling back to offline rules."
            )
        if any(tok in lowered for tok in ("connect", "timeout", "dns", "name resolution", "network", "unreachable")):
            return "Gemini unreachable (offline/network error). Using local fallback."
        return f"Gemini unavailable ({text[:120]}). Using local fallback."

    def _invoke_model(self, client, model_name: str, contents, gen_config) -> str:
        _set_pending_power_hook(self._power_request_callback)
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=gen_config,
            )
            return (getattr(response, "text", None) or "").strip()
        finally:
            _set_pending_power_hook(None)

    @staticmethod
    def _is_model_not_found(exc: Exception) -> bool:
        lowered = str(exc).lower()
        return "404" in lowered or "not_found" in lowered or "no longer available" in lowered

    @staticmethod
    def _is_auth_or_endpoint_error(exc: Exception) -> bool:
        lowered = str(exc).lower()
        return any(
            tok in lowered
            for tok in (
                "401",
                "403",
                "access_token_type_unsupported",
                "api_key_invalid",
                "permission_denied",
                "unauthorized",
            )
        )

    def _discover_fallback_models(self, client, failed_model: str) -> List[str]:
        """Collect live generateContent Gemini models from the account plus known Flash aliases."""
        preferred_static = [
            "gemini-3.5-flash-lite",
            "gemini-3.8-flash",
            "gemini-flash-latest",
            "gemini-3-flash-preview",
            "gemini-3.7-flash",
            "gemini-3.6-flash",
            "gemini-2.5-flash-lite",
        ]
        excluded_tokens = (
            "embedding",
            "imagen",
            "veo",
            "tts",
            "audio",
            "robotics",
            "computer-use",
            "aqa",
            "learnlm",
        )
        discovered: List[str] = []
        try:
            for item in client.models.list():
                raw_name = getattr(item, "name", "") or ""
                name = raw_name.removeprefix("models/").strip()
                lowered = name.lower()
                if "gemini" not in lowered or name == failed_model:
                    continue
                if any(tok in lowered for tok in excluded_tokens):
                    continue
                actions = getattr(item, "supported_actions", None) or []
                if actions and not any("generatecontent" in str(a).lower() for a in actions):
                    continue
                discovered.append(name)
        except Exception:
            pass

        discovered.sort(reverse=True)
        discovered.sort(
            key=lambda n: (
                0 if "flash" in n.lower() else 1,
                1 if any(old in n.lower() for old in ("1.0", "1.5", "2.0")) else 0,
            )
        )

        ordered: List[str] = []
        for candidate in [*preferred_static, *discovered]:
            if candidate and candidate != failed_model and candidate not in ordered:
                ordered.append(candidate)
        return ordered

    def ask(self, query: str) -> str:
        """Send a user query with SQLite history and tool calling to Gemini."""
        if not self.is_configured():
            self._notify_once(
                "GEMINI_API_KEY is not configured in .env. Using offline command fallback."
            )
            raise GeminiUnavailableError("GEMINI_API_KEY not configured.")

        try:
            from google import genai  # noqa: F401
            from google.genai import types
        except ImportError as exc:
            self._notify_once(
                f"google-genai SDK is not installed ({exc}). Run pip install google-genai."
            )
            raise GeminiUnavailableError(str(exc)) from exc

        history = self._memory.get_recent_history(max_turns=12)
        contents = [
            types.Content(
                role=item["role"],
                parts=[types.Part.from_text(text=item["text"])],
            )
            for item in history
        ]
        contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=query)],
            )
        )

        gen_config = types.GenerateContentConfig(
            system_instruction=self._build_system_instruction(),
            tools=_ALL_TOOLS,
            temperature=0.4,
        )

        if self._use_vertex is not None:
            modes = [self._use_vertex]
        elif config.GEMINI_API_KEY.startswith("AQ."):
            modes = [False, True]
        else:
            modes = [False]

        target_model = self._active_model or config.GEMINI_MODEL
        last_exc: Optional[Exception] = None
        for use_vertex in modes:
            try:
                if self._client is None or self._use_vertex != use_vertex:
                    self._client = self._build_client(use_vertex)
                    self._use_vertex = use_vertex
                try:
                    reply = self._invoke_model(self._client, target_model, contents, gen_config)
                except Exception as model_exc:
                    if not self._is_model_not_found(model_exc):
                        raise
                    reply = ""
                    recovered_model = ""
                    fallback_exc: Optional[Exception] = model_exc
                    for candidate in self._discover_fallback_models(self._client, target_model):
                        try:
                            reply = self._invoke_model(self._client, candidate, contents, gen_config)
                            recovered_model = candidate
                            break
                        except Exception as cand_exc:
                            fallback_exc = cand_exc
                            if self._is_auth_or_endpoint_error(cand_exc):
                                raise
                            if not self._is_model_not_found(cand_exc):
                                raise
                    if not recovered_model:
                        raise fallback_exc  # type: ignore[misc]
                    self._active_model = recovered_model
                    self._notify_once(
                        f"Model '{target_model}' unavailable; switched automatically to '{recovered_model}'."
                    )

                if not reply:
                    reply = "Done."
                self._memory.append_turn(query, reply, max_turns=12)
                self._last_status_warning = ""
                return reply
            except Exception as exc:
                last_exc = exc
                if not self._is_auth_or_endpoint_error(exc):
                    break

        assert last_exc is not None
        self._client = None
        self._use_vertex = None
        self._notify_once(self._classify_error_message(last_exc))
        raise GeminiUnavailableError(str(last_exc)) from last_exc
