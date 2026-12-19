"""The floating LUX orb: always-on-top, draggable, animated per state.

States: idle (slow breath), listening (expanding rings), thinking
(orbiting arc), speaking (pulsing core). Painting is plain QPainter with a
30 fps timer that slows right down when idle, so background CPU stays low.
"""
from __future__ import annotations

import math
import time
from enum import Enum

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QMenu, QWidget


class OrbState(Enum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"


STATE_COLOURS = {
    OrbState.IDLE: QColor(170, 190, 255),       # soft periwinkle
    OrbState.LISTENING: QColor(120, 230, 200),  # mint
    OrbState.THINKING: QColor(200, 170, 255),   # violet
    OrbState.SPEAKING: QColor(255, 210, 140),   # warm amber
}


class OrbWidget(QWidget):
    clicked = Signal()
    double_clicked = Signal()
    moved = Signal(int, int)
    listen_requested = Signal()
    settings_requested = Signal()
    quit_requested = Signal()

    SIZE = 96

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = OrbState.IDLE
        self._phase = 0.0
        self._last_tick = time.monotonic()
        self._drag_offset: QPoint | None = None
        self._press_pos: QPoint | None = None
        self._dragged = False

        self.setFixedSize(self.SIZE, self.SIZE)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("LUX — click to open, double-click to talk, drag to move")

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(80)  # idle cadence; faster while active

    # ------------------------------------------------------------------
    def set_state(self, state: OrbState) -> None:
        self.state = state
        self._timer.setInterval(80 if state is OrbState.IDLE else 33)
        self.update()

    def place_default(self, saved: list | None) -> None:
        screen = QGuiApplication.primaryScreen().availableGeometry()
        if saved and len(saved) == 2:
            x, y = int(saved[0]), int(saved[1])
            x = max(screen.left(), min(x, screen.right() - self.SIZE))
            y = max(screen.top(), min(y, screen.bottom() - self.SIZE))
            self.move(x, y)
        else:
            # Near the right edge, vertically centred.
            self.move(screen.right() - self.SIZE - 24,
                      screen.center().y() - self.SIZE // 2)

    def _tick(self) -> None:
        now = time.monotonic()
        self._phase += now - self._last_tick
        self._last_tick = now
        self.update()

    # ------------------------------------------------------------------
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre = self.SIZE / 2
        colour = STATE_COLOURS[self.state]
        t = self._phase

        # Outer glow
        glow = QRadialGradient(centre, centre, centre)
        glow_colour = QColor(colour)
        glow_colour.setAlpha(70 if self.state is OrbState.IDLE else 110)
        glow.setColorAt(0.55, glow_colour)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(glow)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(0, 0, self.SIZE, self.SIZE)

        # Listening: expanding rings
        if self.state is OrbState.LISTENING:
            for i in range(3):
                progress = ((t * 0.9) + i / 3) % 1.0
                radius = 20 + progress * 24
                ring = QColor(colour)
                ring.setAlpha(int(160 * (1 - progress)))
                painter.setPen(QPen(ring, 1.6))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(
                    int(centre - radius), int(centre - radius),
                    int(radius * 2), int(radius * 2),
                )

        # Core sphere (breathes when idle, pulses when speaking)
        if self.state is OrbState.IDLE:
            core_radius = 21 + math.sin(t * 1.6) * 1.6
        elif self.state is OrbState.SPEAKING:
            core_radius = 21 + abs(math.sin(t * 7.0)) * 4.5
        elif self.state is OrbState.LISTENING:
            core_radius = 22 + math.sin(t * 5.0) * 2.0
        else:
            core_radius = 21.5

        core = QRadialGradient(centre - 7, centre - 8, core_radius * 1.9)
        core.setColorAt(0.0, QColor(255, 255, 255))
        core.setColorAt(0.18, colour.lighter(150))
        core.setColorAt(0.52, colour)
        core.setColorAt(0.85, colour.darker(190))
        core.setColorAt(1.0, QColor(5, 7, 15))
        painter.setBrush(core)
        painter.setPen(QPen(QColor(255, 255, 255, 90), 1))
        painter.drawEllipse(
            int(centre - core_radius), int(centre - core_radius),
            int(core_radius * 2), int(core_radius * 2),
        )

        # Thinking: orbiting arc
        if self.state is OrbState.THINKING:
            arc_radius = core_radius + 8
            painter.setPen(QPen(colour, 2.4, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            start = int((-t * 240) % 360) * 16
            painter.drawArc(
                int(centre - arc_radius), int(centre - arc_radius),
                int(arc_radius * 2), int(arc_radius * 2), start, 110 * 16,
            )

        # Specular highlight
        highlight = QRadialGradient(centre - 8, centre - 10, 12)
        highlight.setColorAt(0.0, QColor(255, 255, 255, 200))
        highlight.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(highlight)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(int(centre - 20), int(centre - 22), 24, 24)
        painter.end()

    # ------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._drag_offset = self._press_pos - self.frameGeometry().topLeft()
            self._dragged = False

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is None:
            return
        pos = event.globalPosition().toPoint()
        if self._press_pos and (pos - self._press_pos).manhattanLength() > 6:
            self._dragged = True
        if self._dragged:
            self.move(pos - self._drag_offset)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._dragged:
            self.moved.emit(self.x(), self.y())
        else:
            self.clicked.emit()
        self._drag_offset = None
        self._press_pos = None

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit()

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #101014; color: #eee; border: 1px solid #2a2a33; }"
            "QMenu::item:selected { background: #23232e; }"
        )
        menu.addAction("Open LUX", self.clicked.emit)
        menu.addAction("Talk to LUX", self.listen_requested.emit)
        menu.addAction("Settings", self.settings_requested.emit)
        menu.addSeparator()
        menu.addAction("Quit LUX", self.quit_requested.emit)
        menu.exec(event.globalPos())
