"""Right-click radial Marking Menu matching Autodesk Fusion's gesture wheel."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from cad_app.ui.icons import get_pixmap
from cad_app.ui.theme import ThemeMode, get_tokens


@dataclass
class MarkingAction:
    key: str
    label: str
    icon_name: str
    callback: Callable[[], None]


class RadialMarkingMenu(QWidget):
    """Floating 8-sector circular Fusion Marking Menu anchored on cursor."""

    closed = Signal()

    def __init__(self, theme: ThemeMode = "light", parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setFixedSize(296, 296)
        self._theme: ThemeMode = theme
        self._actions: list[MarkingAction] = []
        self._hover_idx: int = -1
        self._classic_callback: Callable[[], None] | None = None

    def set_theme(self, theme: ThemeMode) -> None:
        self._theme = theme
        self.update()

    def popup_at(
        self,
        global_pos: QPoint,
        actions: list[MarkingAction],
        classic_menu_cb: Callable[[], None] | None = None,
    ) -> None:
        self._actions = actions[:8]
        self._classic_callback = classic_menu_cb
        self._hover_idx = -1
        self.move(global_pos.x() - self.width() // 2, global_pos.y() - self.height() // 2)
        self.show()
        self.raise_()
        self.update()

    def _hit_sector(self, pos: QPointF) -> int:
        cx, cy = self.width() * 0.5, self.height() * 0.5
        dx, dy = pos.x() - cx, pos.y() - cy
        dist = math.hypot(dx, dy)
        if dist < 24.0:
            return -2  # center hub -> classic menu
        if dist > 142.0 or not self._actions:
            return -1
        ang = (math.degrees(math.atan2(-dy, dx)) + 360.0) % 360.0
        n = len(self._actions)
        step = 360.0 / n
        # Sector 0 centered at +90 deg (Top) going clockwise
        rel = (90.0 - ang + step * 0.5 + 360.0) % 360.0
        return int(rel // step) % n

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        idx = self._hit_sector(event.position())
        if idx != self._hover_idx:
            self._hover_idx = idx
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        idx = self._hit_sector(event.position())
        self.close()
        if idx == -2 and self._classic_callback is not None:
            self._classic_callback()
        elif 0 <= idx < len(self._actions):
            self._actions[idx].callback()
        self.closed.emit()

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            self.closed.emit()
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        t = get_tokens(self._theme)
        is_dark = self._theme == "dark"

        cx, cy = self.width() * 0.5, self.height() * 0.5
        n = max(1, len(self._actions))
        step = 360.0 / n
        r_in, r_out = 28.0, 134.0

        for idx, act in enumerate(self._actions):
            start_deg = 90.0 - idx * step + step * 0.5
            is_hov = idx == self._hover_idx
            ring = QPainterPath()
            outer_rect = QRectF(cx - r_out, cy - r_out, 2 * r_out, 2 * r_out)
            inner_rect = QRectF(cx - r_in, cy - r_in, 2 * r_in, 2 * r_in)
            ring.arcMoveTo(outer_rect, start_deg)
            ring.arcTo(outer_rect, start_deg, -step)
            ring.arcTo(inner_rect, start_deg - step, step)
            ring.closeSubpath()

            fill = QColor(t["accent"]) if is_hov else QColor(36, 42, 52, 232) if is_dark else QColor(250, 251, 253, 238)
            border = QColor("#FFFFFF") if is_hov else QColor(t["border_strong"])
            p.setPen(QPen(border, 1.2))
            p.setBrush(fill)
            p.drawPath(ring)

            mid_rad = math.radians(90.0 - idx * step)
            mx = cx + math.cos(mid_rad) * 84.0
            my = cy - math.sin(mid_rad) * 84.0
            pm = get_pixmap(act.icon_name, color_mode="dark" if (is_hov or is_dark) else "light", size=22)
            p.drawPixmap(int(mx - 11), int(my - 19), pm)

            p.setFont(QFont("Segoe UI", 8.5, QFont.Weight.DemiBold))
            p.setPen(QColor("#FFFFFF") if is_hov else QColor(t["text"]))
            p.drawText(QRectF(mx - 38, my + 4, 76, 18), Qt.AlignmentFlag.AlignCenter, act.label)

        # Center hub ("Menu")
        p.setPen(QPen(QColor(t["accent"]) if self._hover_idx == -2 else QColor(t["border_strong"]), 1.4))
        p.setBrush(QColor(t["selected_bg"]) if self._hover_idx == -2 else QColor(t["card_bg"]))
        p.drawEllipse(QPointF(cx, cy), r_in - 3.0, r_in - 3.0)
        p.setFont(QFont("Segoe UI", 8.5, QFont.Weight.Bold))
        p.setPen(QColor(t["text"]))
        p.drawText(QRectF(cx - 24, cy - 12, 48, 24), Qt.AlignmentFlag.AlignCenter, "Menu")
