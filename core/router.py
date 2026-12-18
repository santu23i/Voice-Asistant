"""Thread-safe command router combining Gemini AI tools, safety gates, and offline fallback."""

from __future__ import annotations

import queue
import re
import threading
from typing import Optional, Tuple

from PyQt5.QtCore import QThread, pyqtSignal, pyqtSlot

import config
import skills
from .brain import GeminiBrain, GeminiUnavailableError
from .memory import get_memory_manager
from .states import AssistantState

_CONFIRM_WORDS = frozenset(
    {
        "yes",
        "confirm",
        "do it",
        "proceed",
        "haan",
        "ha",
        "हो",
        "yes confirm",
        "yes please",
    }
)


def _power_confirmation_prompt(action: str) -> str:
    label = {
        "shutdown": "shut down",
        "restart": "restart",
        "sleep": "put to sleep",
    }.get(action, action)
    return f"Are you sure you want to {label} the system? Say yes to confirm or no to cancel."


class CommandRouter(QThread):
    """Dispatches voice, text, and quick-action commands via Gemini AI or local rules."""

    state_changed = pyqtSignal(str)
    response_ready = pyqtSignal(str)
    status_message = pyqtSignal(str)
    sleep_requested = pyqtSignal()
    exit_requested = pyqtSignal()
    error_occurred = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._queue: queue.Queue[Optional[Tuple[str, str]]] = queue.Queue()
        self._stop_event = threading.Event()
        self._awaiting_screenshot_name = False
        self.pending_power_action: Optional[str] = None
        self._tool_power_action: Optional[str] = None
        self._memory = get_memory_manager()
        self._brain = GeminiBrain(
            memory=self._memory,
            status_callback=self.status_message.emit,
            power_request_callback=self._on_brain_power_request,
        )

    def _on_brain_power_request(self, action: str) -> None:
        self._tool_power_action = action

    @pyqtSlot(str, str)
    def submit_command(self, query: str, source: str = "text") -> None:
        """Queue a command for background execution without blocking the GUI."""
        cleaned = (query or "").strip()
        if cleaned and not self._stop_event.is_set():
            self._queue.put((cleaned, source))

    @pyqtSlot(str)
    def submit_voice_command(self, query: str) -> None:
        """Slot convenience wrapper for voice-recognized queries."""
        self.submit_command(query, source="voice")

    def stop(self) -> None:
        """Request graceful termination of the command worker."""
        self._stop_event.set()
        self._queue.put(None)

    def _extract_screenshot_name(self, query: str) -> Optional[str]:
        match = re.search(
            r"(?:take\s+a\s+)?screenshot(?:\s+(?:named|called|as))?\s+(.+)$",
            query.strip(),
            flags=re.IGNORECASE,
        )
        if match:
            candidate = match.group(1).strip()
            return candidate or None
        return None

    def _try_file_folder_fallback(self, query: str) -> Optional[str]:
        folder_match = re.match(
            r"^\s*create\s+(?:a\s+)?folder\s+(?:named\s+)?([^\s]+)(?:\s+(?:in|on|at)\s+(.+))?$",
            query.strip(),
            flags=re.IGNORECASE,
        )
        if folder_match:
            name = folder_match.group(1).strip()
            loc = (folder_match.group(2) or "desktop").strip()
            return skills.create_folder(folder_name=name, location=loc)

        file_match = re.match(
            r"^\s*create\s+(?:a\s+)?file\s+(?:named\s+)?([^\s]+)(?:\s+(?:in|on|at)\s+(.+))?$",
            query.strip(),
            flags=re.IGNORECASE,
        )
        if file_match:
            name = file_match.group(1).strip()
            loc = (file_match.group(2) or "desktop").strip()
            return skills.create_file(file_name=name, location=loc)
        return None

    def _fallback_route(self, query: str, source: str) -> str:
        """Deterministic rule-based skill router used offline or when Gemini is unavailable."""
        lowered = query.lower().strip()

        if "system info" in lowered or "system status" in lowered:
            return skills.get_system_info()

        if "time" in lowered:
            return skills.get_current_time()

        if "how to" in lowered:
            return skills.search_wikihow(query)

        if "open camera" in lowered or lowered == "camera":
            return skills.open_camera()

        if "ip address" in lowered:
            return skills.get_ip_address()

        if "wikipedia" in lowered:
            return skills.search_wikipedia(query)

        if lowered.startswith("play ") or " play " in lowered or lowered == "play":
            return skills.play_youtube(query)

        if "joke" in lowered:
            return skills.get_joke()

        if "news" in lowered:
            return skills.get_top_news()

        if "location" in lowered or "where am i" in lowered:
            return skills.get_location()

        if "screenshot" in lowered:
            inline_name = self._extract_screenshot_name(query)
            if inline_name is not None or source == "quick":
                return skills.take_screenshot(name=inline_name)
            self._awaiting_screenshot_name = True
            return "Sir, tell me the name for the screenshot file."

        file_reply = self._try_file_folder_fallback(query)
        if file_reply is not None:
            return file_reply

        web_reply = skills.open_website(query)
        if web_reply is not None:
            return web_reply

        app_reply = skills.open_application(query)
        if app_reply is not None:
            return app_reply

        if "hello youth" in lowered or "hey youth" in lowered:
            return "Yes sir, how can I help you?"
        if "youth" in lowered:
            return "Hello sir, I am listening."

        return "Sorry sir, I did not understand that."

    def _is_power_confirmed(self, query: str) -> bool:
        cleaned = re.sub(r"[^\w\s\u0900-\u097F]+", "", (query or "").lower()).strip()
        return cleaned in _CONFIRM_WORDS

    def _route(self, query: str, source: str) -> str:
        lowered = query.lower().strip()

        # 1. Resolve pending power confirmation before any other routing
        if self.pending_power_action is not None:
            action = self.pending_power_action
            self.pending_power_action = None
            if self._is_power_confirmed(query):
                return skills.run_power_action(action)
            return "Power action cancelled."

        if self._awaiting_screenshot_name:
            self._awaiting_screenshot_name = False
            if lowered in {"cancel", "never mind", "nevermind", "stop"}:
                return "Screenshot cancelled."
            chosen_name = None if lowered in {"default", "auto"} else query
            return skills.take_screenshot(name=chosen_name)

        # 2. Instant deterministic standby / exit control phrases
        if any(phrase in lowered for phrase in ("shut up", "now you can sleep", "go to sleep")):
            self.sleep_requested.emit()
            return "Okay sir, entering standby mode."

        if any(phrase in lowered for phrase in ("bye", "goodbye", "exit assistant", "quit assistant")):
            self.exit_requested.emit()
            return "Okay, bye sir..."

        # 3. Deterministic power safety gate for direct voice/text/quick power commands
        power_action = skills.parse_power_action(query)
        if power_action in {"shutdown", "restart"} or (
            power_action == "sleep" and config.CONFIRM_SLEEP
        ):
            self.pending_power_action = power_action
            return _power_confirmation_prompt(power_action)
        if power_action == "sleep":
            return skills.run_power_action("sleep")

        # 4. Instant deterministic execution for UI quick-action pills
        if source == "quick":
            return self._fallback_route(query, source)

        # 5. Primary AI reasoning & tool calling with automatic offline fallback
        self._tool_power_action = None
        try:
            reply = self._brain.ask(query)
            if self._tool_power_action is not None:
                self.pending_power_action = self._tool_power_action
                self._tool_power_action = None
                return _power_confirmation_prompt(self.pending_power_action)
            return reply
        except GeminiUnavailableError:
            if self._tool_power_action is not None:
                self.pending_power_action = self._tool_power_action
                self._tool_power_action = None
                return _power_confirmation_prompt(self.pending_power_action)
            reply = self._fallback_route(query, source)
            if reply != "Sorry sir, I did not understand that.":
                self._memory.append_turn(query, reply, max_turns=12)
            return reply

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                item = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue

            if item is None or self._stop_event.is_set():
                break

            query, source = item
            self.state_changed.emit(AssistantState.THINKING.value)
            try:
                reply = self._route(query, source)
                self.response_ready.emit(reply)
            except Exception as exc:
                self.error_occurred.emit(f"Command execution error: {exc}")
                self.response_ready.emit("Sorry sir, something went wrong executing that command.")
            finally:
                self.state_changed.emit(AssistantState.IDLE.value)
