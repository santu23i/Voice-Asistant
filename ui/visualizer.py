"""Custom QPainter audio-reactive Tactical Core visualizer for Option 2 HUD."""

from __future__ import annotations

import math
from typing import Tuple

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import (
    QColor,
    QConicalGradient,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)
from PyQt5.QtWidgets import QWidget

from core.states import AssistantState


def _lerp(a: float, b: float, factor: float) -> float:
    return a + (b - a) * factor


def _lerp_color(c1: QColor, c2: QColor, factor: float) -> QColor:
    return QColor(
        int(_lerp(c1.red(), c2.red(), factor)),
        int(_lerp(c1.green(), c2.green(), factor)),
        int(_lerp(c1.blue(), c2.blue(), factor)),
        int(_lerp(c1.alpha(), c2.alpha(), factor)),
    )


_STATE_PALETTES: dict[AssistantState, Tuple[QColor, QColor]] = {
    AssistantState.IDLE: (QColor(148, 163, 184, 185), QColor(56, 189, 248, 120)),
    AssistantState.LISTENING: (QColor(34, 211, 238, 255), QColor(6, 182, 212, 220)),
    AssistantState.THINKING: (QColor(56, 189, 248, 255), QColor(168, 85, 247, 245)),
    AssistantState.SPEAKING: (QColor(16, 185, 129, 255), QColor(168, 85, 247, 240)),
}


class TacticalCoreVisualizer(QWidget):
    """Arc-reactor / tactical gyroscope orb reacting dynamically to audio RMS & state."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(210, 200)
        self._state = AssistantState.IDLE
        self._target_level = 0.0
        self._smooth_level = 0.0
        self._phase = 0.0

        self._primary_color = QColor(_STATE_PALETTES[AssistantState.IDLE][0])
        self._secondary_color = QColor(_STATE_PALETTES[AssistantState.IDLE][1])

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)  # ~60 FPS

    def set_state(self, state: AssistantState | str) -> None:
        """Transition smoothly to a new AssistantState."""
        try:
            self._state = state if isinstance(state, AssistantState) else AssistantState(state)
        except ValueError:
            self._state = AssistantState.IDLE

    def set_audio_level(self, level: float) -> None:
        """Update normalized audio RMS/amplitude [0.0, 1.0]."""
        self._target_level = max(0.0, min(1.0, float(level)))

    def _tick(self) -> None:
        self._smooth_level = _lerp(self._smooth_level, self._target_level, 0.24)
        target_p, target_s = _STATE_PALETTES[self._state]
        self._primary_color = _lerp_color(self._primary_color, target_p, 0.14)
        self._secondary_color = _lerp_color(self._secondary_color, target_s, 0.14)

        speed = {
            AssistantState.IDLE: 0.022,
            AssistantState.LISTENING: 0.045,
            AssistantState.THINKING: 0.095,
            AssistantState.SPEAKING: 0.072,
        }[self._state]
        self._phase += speed
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())
        cx = w / 2.0
        cy = h / 2.0
        radius = min(w, h) * 0.42
        lvl = self._smooth_level

        if self._state == AssistantState.IDLE:
            breath = 0.5 + 0.5 * math.sin(self._phase * 1.4)
            effective_lvl = 0.08 + 0.08 * breath
        elif self._state == AssistantState.THINKING:
            effective_lvl = 0.28 + 0.12 * math.sin(self._phase * 2.0)
        else:
            effective_lvl = max(0.10, lvl)

        self._draw_ambient_glow(painter, cx, cy, radius, effective_lvl)
        self._draw_outer_ticks(painter, cx, cy, radius, effective_lvl)
        self._draw_gyroscope_arcs(painter, cx, cy, radius, effective_lvl)
        self._draw_reactive_waveform_ring(painter, cx, cy, radius, effective_lvl)
        self._draw_reactor_core(painter, cx, cy, radius, effective_lvl)

    def _draw_ambient_glow(
        self, painter: QPainter, cx: float, cy: float, radius: float, lvl: float
    ) -> None:
        glow_r = radius * (1.12 + 0.22 * lvl)
        grad = QRadialGradient(cx, cy, glow_r)
        c_center = QColor(self._primary_color)
        c_center.setAlpha(int(65 + 75 * lvl) if self._state != AssistantState.IDLE else 36)
        c_mid = QColor(self._secondary_color)
        c_mid.setAlpha(28 if self._state != AssistantState.IDLE else 12)
        grad.setColorAt(0.0, c_center)
        grad.setColorAt(0.55, c_mid)
        grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(grad)
        painter.drawEllipse(QPointF(cx, cy), glow_r, glow_r)

    def _draw_outer_ticks(
        self, painter: QPainter, cx: float, cy: float, radius: float, lvl: float
    ) -> None:
        tick_count = 36
        base_r = radius * (0.86 + 0.08 * lvl)
        rot = self._phase * (1.2 if self._state == AssistantState.THINKING else 0.3)

        for i in range(tick_count):
            angle = (i / tick_count) * math.tau + rot
            is_major = i % 3 == 0
            tick_len = (10.0 if is_major else 5.0) + (6.0 * lvl if is_major else 2.5 * lvl)
            x1 = cx + math.cos(angle) * base_r
            y1 = cy + math.sin(angle) * base_r
            x2 = cx + math.cos(angle) * (base_r + tick_len)
            y2 = cy + math.sin(angle) * (base_r + tick_len)

            if is_major:
                color = QColor(self._primary_color)
                color.setAlpha(210 if self._state != AssistantState.IDLE else 95)
            else:
                color = QColor(148, 163, 184, 90 if self._state != AssistantState.IDLE else 45)

            painter.setPen(QPen(color, 1.8 if is_major else 1.1, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    def _draw_gyroscope_arcs(
        self, painter: QPainter, cx: float, cy: float, radius: float, lvl: float
    ) -> None:
        outer_r = radius * (0.72 + 0.06 * lvl)
        inner_r = radius * (0.56 + 0.05 * lvl)
        outer_rect = QRectF(cx - outer_r, cy - outer_r, outer_r * 2.0, outer_r * 2.0)
        inner_rect = QRectF(cx - inner_r, cy - inner_r, inner_r * 2.0, inner_r * 2.0)

        if self._state == AssistantState.THINKING:
            conical = QConicalGradient(cx, cy, -math.degrees(self._phase * 2.4))
            conical.setColorAt(0.0, self._primary_color)
            conical.setColorAt(0.5, self._secondary_color)
            conical.setColorAt(1.0, QColor(0, 0, 0, 0))
            pen_outer = QPen(conical, 3.6, Qt.SolidLine, Qt.RoundCap)
            painter.setPen(pen_outer)
            start_deg = int(math.degrees(self._phase * 2.4) * 16)
            painter.drawArc(outer_rect, start_deg, 250 * 16)
        else:
            pen_outer = QPen(self._primary_color, 2.8, Qt.SolidLine, Qt.RoundCap)
            painter.setPen(pen_outer)
            deg_1 = int(math.degrees(self._phase * 1.4) * 16)
            painter.drawArc(outer_rect, deg_1, 145 * 16)
            painter.drawArc(outer_rect, deg_1 + 185 * 16, 110 * 16)

        pen_inner = QPen(self._secondary_color, 2.3, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen_inner)
        deg_2 = int(math.degrees(-self._phase * 1.9) * 16)
        painter.drawArc(inner_rect, deg_2, 165 * 16)
        painter.drawArc(inner_rect, deg_2 + 210 * 16, 95 * 16)

    def _draw_reactive_waveform_ring(
        self, painter: QPainter, cx: float, cy: float, radius: float, lvl: float
    ) -> None:
        ring_r = radius * (0.43 + 0.08 * lvl)
        points = 56
        amp_scale = {
            AssistantState.IDLE: 2.0,
            AssistantState.LISTENING: 12.5 * lvl,
            AssistantState.THINKING: 4.5,
            AssistantState.SPEAKING: 15.0 * lvl,
        }[self._state]

        prev_pt: QPointF | None = None
        first_pt: QPointF | None = None

        grad = QLinearGradient(cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r)
        grad.setColorAt(0.0, self._primary_color)
        grad.setColorAt(1.0, self._secondary_color)
        painter.setPen(QPen(grad, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

        for i in range(points):
            a = (i / points) * math.tau
            harmonic = (
                math.sin(a * 6.0 + self._phase * 3.8)
                + 0.55 * math.cos(a * 4.0 - self._phase * 2.7)
            )
            r = ring_r + harmonic * amp_scale * 0.65
            pt = QPointF(cx + math.cos(a) * r, cy + math.sin(a) * r)
            if first_pt is None:
                first_pt = pt
            if prev_pt is not None:
                painter.drawLine(prev_pt, pt)
            prev_pt = pt

        if prev_pt is not None and first_pt is not None:
            painter.drawLine(prev_pt, first_pt)

    def _draw_reactor_core(
        self, painter: QPainter, cx: float, cy: float, radius: float, lvl: float
    ) -> None:
        core_r = radius * (0.24 + 0.11 * lvl)
        grad = QRadialGradient(cx, cy, core_r)
        grad.setColorAt(0.0, QColor(255, 255, 255, 235 if self._state != AssistantState.IDLE else 130))
        grad.setColorAt(0.45, self._primary_color)
        c_edge = QColor(self._secondary_color)
        c_edge.setAlpha(40)
        grad.setColorAt(1.0, c_edge)

        painter.setPen(Qt.NoPen)
        painter.setBrush(grad)
        painter.drawEllipse(QPointF(cx, cy), core_r, core_r)
