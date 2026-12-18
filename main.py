"""Clean entry point for the YOUTH Voice Assistant PyQt5 HUD application."""

from __future__ import annotations

import sys

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QSystemTrayIcon

import skills
from core import CommandRouter, TTSEngine, VoiceListenerThread
from ui import YouthHudWindow


def main() -> int:
    """Initialize the PyQt5 application, background threads, and HUD signal wiring."""
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(not QSystemTrayIcon.isSystemTrayAvailable())

    window = YouthHudWindow()
    tts = TTSEngine()
    listener = VoiceListenerThread()
    router = CommandRouter()

    # Audio & worker -> GUI signals (thread-safe queued connections)
    listener.state_changed.connect(window.on_listener_state_changed)
    listener.mic_level_changed.connect(window.on_mic_level_changed)
    listener.mic_ready.connect(window.on_mic_ready)
    listener.mic_unavailable.connect(window.on_mic_unavailable)
    listener.command_recognized.connect(window.on_voice_command_recognized)
    listener.command_recognized.connect(router.submit_voice_command)
    listener.status_message.connect(window.on_status_message)
    listener.error_occurred.connect(window.on_status_message)

    router.state_changed.connect(window.on_router_state_changed)
    router.response_ready.connect(window.on_assistant_response)
    router.response_ready.connect(tts.enqueue)
    router.status_message.connect(window.on_status_message)
    router.error_occurred.connect(window.on_status_message)
    router.sleep_requested.connect(lambda: _set_standby(listener, window, True))
    router.exit_requested.connect(window.minimize_to_tray)

    tts.speaking_active.connect(window.on_speaking_active)
    tts.speaking_active.connect(listener.set_tts_speaking)
    tts.speech_level_changed.connect(window.on_speech_level_changed)
    tts.status_message.connect(window.on_status_message)
    tts.error_occurred.connect(window.on_status_message)

    # GUI -> workers
    window.command_submitted.connect(router.submit_command)
    window.mic_toggle_requested.connect(listener.set_paused)
    window.mic_retry_requested.connect(listener.retry_mic)
    window.tts_mute_requested.connect(tts.set_muted)

    def _shutdown_workers() -> None:
        listener.stop()
        router.stop()
        tts.stop()
        listener.wait(1500)
        router.wait(1500)
        tts.wait(1500)

    window.quit_requested.connect(_shutdown_workers)
    app.aboutToQuit.connect(_shutdown_workers)

    window.show()
    tts.start()
    router.start()
    listener.start()

    greeting = skills.get_greeting()
    window.append_message("assistant", greeting)
    tts.enqueue(greeting)

    return app.exec_()


def _set_standby(listener: VoiceListenerThread, window: YouthHudWindow, paused: bool) -> None:
    listener.set_paused(paused)
    window.set_mic_paused(paused)


if __name__ == "__main__":
    sys.exit(main())
