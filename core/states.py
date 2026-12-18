"""Assistant state definitions shared across workers and UI."""

from __future__ import annotations

from enum import Enum


class AssistantState(str, Enum):
    """High-level lifecycle states for the HUD visualizer and audio pipeline."""

    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
