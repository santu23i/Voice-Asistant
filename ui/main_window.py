"""Option 2: J.A.R.V.I.S. Tactical Core Dual-Pane PyQt5 HUD Main Window."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Optional

from PyQt5.QtCore import QPoint, QTimer, Qt, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QColor, QIcon, QPainter, QPixmap, QRadialGradient
from PyQt5.QtWidgets import (
    QAction,
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

import config
from core.states import AssistantState
from .visualizer import TacticalCoreVisualizer

_EXPANDED_WIDTH = 760
_COLLAPSED_WIDTH = 410
_WINDOW_HEIGHT = 480


def _create_tray_icon() -> QIcon:
    """Render a crisp glowing orb tray icon programmatically without external assets."""
    size = 64
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)

    grad = QRadialGradient(32, 32, 28)
    grad.setColorAt(0.0, QColor(255, 255, 255, 240))
    grad.setColorAt(0.35, QColor(34, 211, 238, 245))
    grad.setColorAt(0.72, QColor(18, 18, 24, 235))
    grad.setColorAt(1.0, QColor(34, 211, 238, 180))

    painter.setPen(Qt.NoPen)
    painter.setBrush(grad)
    painter.drawEllipse(4, 4, 56, 56)
    painter.end()
    return QIcon(pixmap)


class YouthHudWindow(QWidget):
    """Frameless translucent dual-pane HUD window with tray persistence."""

    command_submitted = pyqtSignal(str, str)
    mic_toggle_requested = pyqtSignal(bool)
    mic_retry_requested = pyqtSignal()
    tts_mute_requested = pyqtSignal(bool)
    quit_requested = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._drag_offset: Optional[QPoint] = None
        self._drawer_open = True
        self._mic_paused = False
        self._mic_available = True
        self._mic_unavailable_reason = ""
        self._tts_muted = False
        self._is_speaking = False
        self._is_thinking = False
        self._worker_state = AssistantState.IDLE
        self._effective_state = AssistantState.IDLE
        self._tray_notified = False
        self._force_quit = False
        self._last_system_msg = ""

        self.setWindowTitle(f"{config.APP_NAME} Voice Assistant")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(_EXPANDED_WIDTH, _WINDOW_HEIGHT)

        self._build_ui()
        self._load_stylesheet()
        self._setup_tray()
        self._apply_effective_state()

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._refresh_clock)
        self._clock_timer.start(30000)
        self._refresh_clock()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        self._hud_card = QFrame(self)
        self._hud_card.setObjectName("hudCard")
        outer.addWidget(self._hud_card)

        card_layout = QVBoxLayout(self._hud_card)
        card_layout.setContentsMargins(16, 12, 16, 14)
        card_layout.setSpacing(12)

        # Header Bar
        header = QFrame(self._hud_card)
        header.setObjectName("headerBar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(2, 0, 2, 10)
        header_layout.setSpacing(8)

        self._status_dot = QLabel("●", header)
        self._status_dot.setStyleSheet("color: #22d3ee; font-size: 12px;")
        header_layout.addWidget(self._status_dot)

        brand = QLabel(f"{config.APP_NAME.upper()} // HUD OS", header)
        brand.setObjectName("brandTitle")
        header_layout.addWidget(brand)

        self._state_badge = QLabel("IDLE", header)
        self._state_badge.setObjectName("stateBadge")
        header_layout.addWidget(self._state_badge)

        header_layout.addStretch(1)

        self._tts_btn = QPushButton("Audio: ON", header)
        self._tts_btn.setObjectName("headerBtn")
        self._tts_btn.setCursor(Qt.PointingHandCursor)
        self._tts_btn.clicked.connect(self._on_toggle_tts)
        header_layout.addWidget(self._tts_btn)

        self._drawer_btn = QPushButton("Drawer ▾", header)
        self._drawer_btn.setObjectName("drawerToggleBtn")
        self._drawer_btn.setCursor(Qt.PointingHandCursor)
        self._drawer_btn.clicked.connect(self._on_toggle_drawer)
        header_layout.addWidget(self._drawer_btn)

        min_btn = QPushButton("—", header)
        min_btn.setObjectName("headerBtn")
        min_btn.setFixedSize(28, 26)
        min_btn.setToolTip("Minimize to System Tray")
        min_btn.setCursor(Qt.PointingHandCursor)
        min_btn.clicked.connect(self.minimize_to_tray)
        header_layout.addWidget(min_btn)

        close_btn = QPushButton("✕", header)
        close_btn.setObjectName("closeBtn")
        close_btn.setFixedSize(28, 26)
        close_btn.setToolTip("Hide to System Tray")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self.minimize_to_tray)
        header_layout.addWidget(close_btn)

        card_layout.addWidget(header)

        # Dual-Pane Middle Area
        body_layout = QHBoxLayout()
        body_layout.setSpacing(12)

        # Left Core Pane
        self._core_pane = QFrame(self._hud_card)
        self._core_pane.setObjectName("corePane")
        core_layout = QVBoxLayout(self._core_pane)
        core_layout.setContentsMargins(14, 12, 14, 12)
        core_layout.setSpacing(8)

        telemetry_row = QHBoxLayout()
        self._date_label = QLabel("", self._core_pane)
        self._date_label.setObjectName("telemetryText")
        telemetry_row.addWidget(self._date_label)
        telemetry_row.addStretch(1)
        self._rms_label = QLabel("RMS 0.00", self._core_pane)
        self._rms_label.setObjectName("rmsLabel")
        telemetry_row.addWidget(self._rms_label)
        core_layout.addLayout(telemetry_row)

        self._visualizer = TacticalCoreVisualizer(self._core_pane)
        self._visualizer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        core_layout.addWidget(self._visualizer, 1)

        self._state_caption = QLabel("Initializing neural voice interface...", self._core_pane)
        self._state_caption.setObjectName("stateCaption")
        self._state_caption.setAlignment(Qt.AlignCenter)
        core_layout.addWidget(self._state_caption)

        # Quick-action 2x2 grid shown cleanly when idle/ready
        self._quick_actions_widget = QWidget(self._core_pane)
        quick_grid = QGridLayout(self._quick_actions_widget)
        quick_grid.setContentsMargins(0, 2, 0, 0)
        quick_grid.setSpacing(7)

        quick_specs = [
            ("Top News", "top news", 0, 0),
            ("Screenshot", "take a screenshot", 0, 1),
            ("System Info", "system info", 1, 0),
            ("Open Camera", "open camera", 1, 1),
        ]
        self._quick_buttons: list[QPushButton] = []
        for label, command, row, col in quick_specs:
            btn = QPushButton(label, self._quick_actions_widget)
            btn.setObjectName("quickPill")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, cmd=command: self._on_quick_action(cmd))
            quick_grid.addWidget(btn, row, col)
            self._quick_buttons.append(btn)

        core_layout.addWidget(self._quick_actions_widget)
        body_layout.addWidget(self._core_pane, 1)

        # Right Collapsible Transcript Drawer
        self._transcript_pane = QFrame(self._hud_card)
        self._transcript_pane.setObjectName("transcriptPane")
        transcript_layout = QVBoxLayout(self._transcript_pane)
        transcript_layout.setContentsMargins(12, 12, 12, 12)
        transcript_layout.setSpacing(8)

        comms_row = QHBoxLayout()
        comms_title = QLabel("COMMS LOG", self._transcript_pane)
        comms_title.setObjectName("commsHeader")
        comms_row.addWidget(comms_title)
        comms_row.addStretch(1)
        self._online_label = QLabel("ONLINE", self._transcript_pane)
        self._online_label.setObjectName("onlineIndicator")
        comms_row.addWidget(self._online_label)
        transcript_layout.addLayout(comms_row)

        self._chat_scroll = QScrollArea(self._transcript_pane)
        self._chat_scroll.setObjectName("chatScroll")
        self._chat_scroll.setWidgetResizable(True)
        self._chat_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self._chat_container = QWidget()
        self._chat_container.setObjectName("chatContainer")
        self._chat_layout = QVBoxLayout(self._chat_container)
        self._chat_layout.setContentsMargins(2, 2, 4, 2)
        self._chat_layout.setSpacing(8)
        self._chat_layout.addStretch(1)

        self._chat_scroll.setWidget(self._chat_container)
        transcript_layout.addWidget(self._chat_scroll, 1)
        body_layout.addWidget(self._transcript_pane, 1)

        card_layout.addLayout(body_layout, 1)

        # Bottom Command Bar
        input_bar = QFrame(self._hud_card)
        input_bar.setObjectName("inputBar")
        input_layout = QHBoxLayout(input_bar)
        input_layout.setContentsMargins(8, 6, 8, 6)
        input_layout.setSpacing(8)

        self._mic_btn = QPushButton("Mic: ON", input_bar)
        self._mic_btn.setObjectName("micBtn")
        self._mic_btn.setProperty("muted", "false")
        self._mic_btn.setCursor(Qt.PointingHandCursor)
        self._mic_btn.clicked.connect(self._on_toggle_mic)
        input_layout.addWidget(self._mic_btn)

        self._command_input = QLineEdit(input_bar)
        self._command_input.setObjectName("commandInput")
        self._command_input.setPlaceholderText("Enter voice or text directive...")
        self._command_input.returnPressed.connect(self._on_submit_text)
        input_layout.addWidget(self._command_input, 1)

        exec_btn = QPushButton("EXEC", input_bar)
        exec_btn.setObjectName("execBtn")
        exec_btn.setCursor(Qt.PointingHandCursor)
        exec_btn.clicked.connect(self._on_submit_text)
        input_layout.addWidget(exec_btn)

        card_layout.addWidget(input_bar)

    def _load_stylesheet(self) -> None:
        qss_path = Path(__file__).resolve().with_name("styles.qss")
        if qss_path.exists():
            self.setStyleSheet(qss_path.read_text(encoding="utf-8"))

    def _setup_tray(self) -> None:
        self._tray_icon = QSystemTrayIcon(_create_tray_icon(), self)
        self._tray_icon.setToolTip(f"{config.APP_NAME} Voice Assistant")

        tray_menu = QMenu(self)
        toggle_action = QAction("Show / Hide HUD", self)
        toggle_action.triggered.connect(self._toggle_window_visibility)
        tray_menu.addAction(toggle_action)

        self._tray_mic_action = QAction("Pause Voice Listening", self)
        self._tray_mic_action.triggered.connect(self._on_toggle_mic)
        tray_menu.addAction(self._tray_mic_action)

        tray_menu.addSeparator()
        quit_action = QAction(f"Quit {config.APP_NAME}", self)
        quit_action.triggered.connect(self._on_quit_clicked)
        tray_menu.addAction(quit_action)

        self._tray_icon.setContextMenu(tray_menu)
        self._tray_icon.activated.connect(self._on_tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._tray_icon.show()

    def _refresh_clock(self) -> None:
        self._date_label.setText(datetime.datetime.now().strftime("%a %d %b · %H:%M").upper())

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self._toggle_window_visibility()

    def _toggle_window_visibility(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.showNormal()
            self.raise_()
            self.activateWindow()

    def minimize_to_tray(self) -> None:
        """Hide window to the system tray while keeping background listening active."""
        if QSystemTrayIcon.isSystemTrayAvailable() and self._tray_icon.isVisible():
            self.hide()
            if not self._tray_notified:
                self._tray_notified = True
                self._tray_icon.showMessage(
                    config.APP_NAME,
                    "Minimized to system tray. Background listening remains active.",
                    QSystemTrayIcon.Information,
                    2500,
                )
        else:
            self.showMinimized()

    def _on_quit_clicked(self) -> None:
        self._force_quit = True
        self._tray_icon.hide()
        self.quit_requested.emit()
        QApplication.quit()

    def closeEvent(self, event) -> None:
        if not self._force_quit and QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore()
            self.minimize_to_tray()
            return
        self._force_quit = True
        self.quit_requested.emit()
        super().closeEvent(event)

    def _on_toggle_drawer(self) -> None:
        self._drawer_open = not self._drawer_open
        self._transcript_pane.setVisible(self._drawer_open)
        self._drawer_btn.setText("Drawer ▾" if self._drawer_open else "Drawer ▸")
        target_w = _EXPANDED_WIDTH if self._drawer_open else _COLLAPSED_WIDTH
        self.setFixedSize(target_w, _WINDOW_HEIGHT)

    def _on_toggle_mic(self) -> None:
        if not self._mic_available:
            self._state_caption.setText("Retrying microphone initialization...")
            self.mic_retry_requested.emit()
            return
        self.set_mic_paused(not self._mic_paused)
        self.mic_toggle_requested.emit(self._mic_paused)

    def _on_toggle_tts(self) -> None:
        self._tts_muted = not self._tts_muted
        self._tts_btn.setText("Audio: OFF" if self._tts_muted else "Audio: ON")
        self.tts_mute_requested.emit(self._tts_muted)

    def _on_submit_text(self) -> None:
        text = self._command_input.text().strip()
        if not text:
            return
        self._command_input.clear()
        self.append_message("user", text)
        self.command_submitted.emit(text, "text")

    def _on_quick_action(self, command: str) -> None:
        self.append_message("user", command)
        self.command_submitted.emit(command, "quick")

    @pyqtSlot(bool)
    def set_mic_paused(self, paused: bool) -> None:
        """Synchronize microphone pause state in HUD controls."""
        self._mic_paused = paused
        if self._mic_available:
            self._mic_btn.setText("Mic: OFF" if paused else "Mic: ON")
            self._mic_btn.setProperty("muted", "true" if paused else "false")
            self._mic_btn.style().unpolish(self._mic_btn)
            self._mic_btn.style().polish(self._mic_btn)
            self._tray_mic_action.setText(
                "Resume Voice Listening" if paused else "Pause Voice Listening"
            )
            self._online_label.setText("STANDBY" if paused else "ONLINE")
            self._online_label.setStyleSheet(
                "color: #94a3b8;" if paused else "color: #34d399;"
            )
        self._apply_effective_state()

    @pyqtSlot(str)
    def on_mic_ready(self, backend_name: str) -> None:
        """Restore active mic controls once an audio capture backend initializes."""
        self._mic_available = True
        self._mic_unavailable_reason = ""
        self._mic_paused = False
        self._mic_btn.setEnabled(True)
        self._mic_btn.setToolTip(f"Microphone active via {backend_name} (click to mute)")
        self._tray_mic_action.setEnabled(True)
        self.set_mic_paused(False)

    @pyqtSlot(str)
    def on_mic_unavailable(self, reason: str) -> None:
        """Switch mic controls into retryable text-only mode when mic hardware/deps are absent."""
        self._mic_available = False
        self._mic_unavailable_reason = reason
        self._mic_paused = True
        self._mic_btn.setText("Mic: N/A")
        self._mic_btn.setEnabled(True)
        self._mic_btn.setToolTip(f"{reason}\nClick to retry microphone.")
        self._mic_btn.setProperty("muted", "true")
        self._mic_btn.style().unpolish(self._mic_btn)
        self._mic_btn.style().polish(self._mic_btn)
        self._tray_mic_action.setEnabled(False)
        self._online_label.setText("TEXT ONLY")
        self._online_label.setStyleSheet("color: #fbbf24;")
        self._apply_effective_state()

    @pyqtSlot(str)
    def on_listener_state_changed(self, state_name: str) -> None:
        try:
            self._worker_state = AssistantState(state_name)
        except ValueError:
            self._worker_state = AssistantState.IDLE
        self._apply_effective_state()

    @pyqtSlot(str)
    def on_router_state_changed(self, state_name: str) -> None:
        self._is_thinking = state_name == AssistantState.THINKING.value
        self._apply_effective_state()

    @pyqtSlot(bool)
    def on_speaking_active(self, active: bool) -> None:
        self._is_speaking = active
        self._apply_effective_state()

    @pyqtSlot(float)
    def on_mic_level_changed(self, level: float) -> None:
        if self._effective_state == AssistantState.LISTENING:
            self._visualizer.set_audio_level(level)
            self._rms_label.setText(f"RMS {level:.2f}")

    @pyqtSlot(float)
    def on_speech_level_changed(self, level: float) -> None:
        if self._effective_state == AssistantState.SPEAKING:
            self._visualizer.set_audio_level(level)
            self._rms_label.setText(f"TTS {level:.2f}")

    @pyqtSlot(str)
    def on_voice_command_recognized(self, text: str) -> None:
        self.append_message("user", text)

    @pyqtSlot(str)
    def on_assistant_response(self, text: str) -> None:
        self.append_message("assistant", text)

    @pyqtSlot(str)
    def on_status_message(self, text: str) -> None:
        cleaned = (text or "").strip()
        if not cleaned:
            return
        self._state_caption.setText(cleaned)
        if cleaned.startswith("Did not catch that"):
            return
        if cleaned != self._last_system_msg:
            self._last_system_msg = cleaned
            self.append_message("system", cleaned)

    def _apply_effective_state(self) -> None:
        if self._is_speaking:
            state = AssistantState.SPEAKING
        elif self._is_thinking:
            state = AssistantState.THINKING
        elif self._mic_paused:
            state = AssistantState.IDLE
        else:
            state = self._worker_state

        self._effective_state = state
        self._visualizer.set_state(state)

        badge_text = state.value.upper()
        self._state_badge.setText(badge_text)
        self._state_badge.setProperty("state", state.value)
        self._state_badge.style().unpolish(self._state_badge)
        self._state_badge.style().polish(self._state_badge)

        dot_colors = {
            AssistantState.IDLE: "#94a3b8",
            AssistantState.LISTENING: "#22d3ee",
            AssistantState.THINKING: "#a855f7",
            AssistantState.SPEAKING: "#10b981",
        }
        self._status_dot.setStyleSheet(f"color: {dot_colors[state]}; font-size: 12px;")

        captions = {
            AssistantState.IDLE: (
                "Mic unavailable — click 'Mic: N/A' to retry or type below"
                if not self._mic_available
                else "Standby mode — click a quick action or type below"
            ),
            AssistantState.LISTENING: "Listening for voice command...",
            AssistantState.THINKING: "Processing directive...",
            AssistantState.SPEAKING: "Speaking response...",
        }
        self._state_caption.setText(captions[state])

        if state in (AssistantState.IDLE, AssistantState.THINKING):
            self._visualizer.set_audio_level(0.0)
            self._rms_label.setText("RMS 0.00")

        is_idle_or_ready = state in (AssistantState.IDLE, AssistantState.LISTENING)
        for btn in self._quick_buttons:
            btn.setEnabled(is_idle_or_ready)

    def append_message(self, role: str, text: str) -> None:
        """Append a styled user, assistant, or system message bubble to the transcript."""
        cleaned = (text or "").strip()
        if not cleaned:
            return

        row = QWidget(self._chat_container)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)

        bubble = QLabel(cleaned, row)
        bubble.setWordWrap(True)
        bubble.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bubble.setMaximumWidth(275)

        if role == "user":
            bubble.setObjectName("userBubble")
            row_layout.addStretch(1)
            row_layout.addWidget(bubble)
        elif role == "assistant":
            bubble.setObjectName("assistantBubble")
            row_layout.addWidget(bubble)
            row_layout.addStretch(1)
        else:
            bubble.setObjectName("systemBubble")
            bubble.setAlignment(Qt.AlignCenter)
            row_layout.addWidget(bubble)

        insert_index = max(0, self._chat_layout.count() - 1)
        self._chat_layout.insertWidget(insert_index, row)
        QTimer.singleShot(20, self._scroll_to_bottom)

    def _scroll_to_bottom(self) -> None:
        bar = self._chat_scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    # Drag-to-move frameless HUD support
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPos() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            self.move(event.globalPos() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)
