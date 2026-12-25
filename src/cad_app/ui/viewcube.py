"""Interactive Autodesk Fusion 360 3D ViewCube overlay widget."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QMouseEvent,
    QPainter,
    QPen,
    QPolygonF,
    QTransform,
)
from PySide6.QtWidgets import QWidget

StudioTheme = Literal["light", "dark"]
TargetKey = tuple[int, int, int]


@dataclass(frozen=True)
class _CubeFaceSpec:
    label: str
    normal: tuple[float, float, float]
    u_axis: tuple[float, float, float]
    v_axis: tuple[float, float, float]


_CUBE_FACES: tuple[_CubeFaceSpec, ...] = (
    _CubeFaceSpec("FRONT", (0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    _CubeFaceSpec("BACK", (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    _CubeFaceSpec("RIGHT", (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    _CubeFaceSpec("LEFT", (-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    _CubeFaceSpec("TOP", (0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    _CubeFaceSpec("BOTTOM", (0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, -1.0, 0.0)),
)

_ZONE_BOUNDS: tuple[tuple[int, float, float], ...] = (
    (-1, -1.0, -0.56),
    (0, -0.56, 0.56),
    (1, 0.56, 1.0),
)


def compute_camera_basis(
    yaw_deg: float,
    pitch_deg: float,
    roll_deg: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return `(dir_to_cam, forward, right, up)` for Z-up turntable + optional roll."""
    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    dir_to_cam = np.array(
        [
            math.cos(pitch) * math.cos(yaw),
            math.cos(pitch) * math.sin(yaw),
            math.sin(pitch),
        ],
        dtype=np.float64,
    )
    forward = -dir_to_cam
    forward /= max(float(np.linalg.norm(forward)), 1e-9)

    world_up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    right = np.cross(forward, world_up)
    r_norm = float(np.linalg.norm(right))
    if r_norm < 1e-6:
        # Smoothly preserve horizontal right axis at exact ±90° pitch poles
        right = np.array([-math.sin(yaw), math.cos(yaw), 0.0], dtype=np.float64)
    else:
        right = right / r_norm

    up = np.cross(right, forward)
    up /= max(float(np.linalg.norm(up)), 1e-9)

    if abs(roll_deg) > 1e-6:
        roll = math.radians(roll_deg)
        c, s = math.cos(roll), math.sin(roll)
        r_rot = right * c + up * s
        u_rot = -right * s + up * c
        right, up = r_rot, u_rot

    return dir_to_cam, forward, right, up


def target_key_to_angles(key: TargetKey) -> tuple[float, float]:
    """Convert a ViewCube hot-zone key `(ix, iy, iz)` to `(yaw_deg, pitch_deg)`."""
    ix, iy, iz = key
    if ix == 0 and iy == 0:
        return (-90.0, 89.5 if iz > 0 else -89.5)
    length = math.sqrt(float(ix * ix + iy * iy + iz * iz))
    vx, vy, vz = ix / length, iy / length, iz / length
    yaw = math.degrees(math.atan2(vy, vx))
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, vz))))
    return (yaw, pitch)


class ViewCubeWidget(QWidget):
    """Interactive 3D perspective ViewCube synced live with the viewport camera."""

    view_requested = Signal(float, float)  # yaw_deg, pitch_deg
    roll_requested = Signal(float)  # delta_roll_deg (-90.0 or +90.0)
    orbit_dragged = Signal(float, float)  # dx, dy

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(134, 134)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._yaw_deg = -45.0
        self._pitch_deg = 30.0
        self._roll_deg = 0.0
        self._home_yaw = -45.0
        self._home_pitch = 30.0
        self._theme: StudioTheme = "light"

        self._hovered_widget = False
        self._hover_target: TargetKey | None = None
        self._hover_button: str | None = None  # "home" | "roll_ccw" | "roll_cw"

        self._press_pos = QPoint()
        self._last_pos = QPoint()
        self._dragging_orbit = False

        # Hit regions refreshed on paint
        self._hit_zones: list[tuple[QPolygonF, TargetKey, str]] = []
        self._home_rect = QRectF(8.0, 8.0, 24.0, 24.0)
        self._roll_ccw_rect = QRectF(82.0, 6.0, 22.0, 22.0)
        self._roll_cw_rect = QRectF(106.0, 6.0, 22.0, 22.0)

    # ------------------------------------------------------------------ Public API

    def set_orientation(self, yaw_deg: float, pitch_deg: float, roll_deg: float = 0.0) -> None:
        self._yaw_deg = float(yaw_deg)
        self._pitch_deg = float(pitch_deg)
        self._roll_deg = float(roll_deg)
        self.update()

    def set_theme(self, theme: StudioTheme) -> None:
        self._theme = theme
        self.update()

    def set_home_view(self, yaw_deg: float, pitch_deg: float) -> None:
        self._home_yaw = float(yaw_deg)
        self._home_pitch = float(pitch_deg)

    # ------------------------------------------------------------------ Projection

    def _project_cube_point(
        self,
        pt3: np.ndarray,
        dir_to_cam: np.ndarray,
        right: np.ndarray,
        up: np.ndarray,
        center: QPointF,
        radius: float,
        cam_dist: float = 5.0,
    ) -> QPointF:
        cx = float(np.dot(pt3, right))
        cy = float(np.dot(pt3, up))
        cz = float(np.dot(pt3, dir_to_cam))
        scale = radius * cam_dist / max(0.5, cam_dist - cz)
        return QPointF(center.x() + cx * scale, center.y() - cy * scale)

    def _zone_tooltip(self, key: TargetKey) -> str:
        ix, iy, iz = key
        parts: list[str] = []
        if iz > 0:
            parts.append("Top")
        elif iz < 0:
            parts.append("Bottom")
        if iy < 0:
            parts.append("Front")
        elif iy > 0:
            parts.append("Back")
        if ix > 0:
            parts.append("Right")
        elif ix < 0:
            parts.append("Left")
        return " - ".join(parts) if parts else "View"

    # ------------------------------------------------------------------ Painting

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        is_light = self._theme == "light"
        face_hi = QColor("#FFFFFF") if is_light else QColor("#414B5C")
        face_lo = QColor("#DCE3EC") if is_light else QColor("#242A34")
        border_col = QColor("#8A96A8") if is_light else QColor("#5B6678")
        text_col = QColor("#2D323A") if is_light else QColor("#E2E8F0")
        hover_fill = QColor(6, 150, 215, 92) if is_light else QColor(56, 189, 248, 105)
        hover_border = QColor("#0696D7") if is_light else QColor("#38BDF8")

        dir_to_cam, _, right, up = compute_camera_basis(
            self._yaw_deg, self._pitch_deg, self._roll_deg
        )
        cube_center = QPointF(68.0, 62.0)
        cube_radius = 22.0
        cam_dist = 5.0
        light_dir = (dir_to_cam * 0.72 + up * 0.55 - right * 0.38)
        light_dir /= max(float(np.linalg.norm(light_dir)), 1e-9)

        # Gather visible faces sorted back-to-front
        visible_faces: list[tuple[float, _CubeFaceSpec]] = []
        eye_pos = dir_to_cam * cam_dist
        for spec in _CUBE_FACES:
            n = np.array(spec.normal, dtype=np.float64)
            if float(np.dot(n, eye_pos - n)) > 0.0:
                depth = float(np.dot(n, dir_to_cam))
                visible_faces.append((depth, spec))
        visible_faces.sort(key=lambda item: item[0])

        hit_zones_front_to_back: list[tuple[QPolygonF, TargetKey, str]] = []
        tex_w, tex_h = 100.0, 100.0
        src_quad = QPolygonF(
            [
                QPointF(0.0, 0.0),
                QPointF(tex_w, 0.0),
                QPointF(tex_w, tex_h),
                QPointF(0.0, tex_h),
            ]
        )
        label_font = QFont("Segoe UI", 18, QFont.Weight.Bold)

        for _depth, spec in visible_faces:
            n = np.array(spec.normal, dtype=np.float64)
            u = np.array(spec.u_axis, dtype=np.float64)
            v = np.array(spec.v_axis, dtype=np.float64)

            p_tl = self._project_cube_point(n - u + v, dir_to_cam, right, up, cube_center, cube_radius, cam_dist)
            p_tr = self._project_cube_point(n + u + v, dir_to_cam, right, up, cube_center, cube_radius, cam_dist)
            p_br = self._project_cube_point(n + u - v, dir_to_cam, right, up, cube_center, cube_radius, cam_dist)
            p_bl = self._project_cube_point(n - u - v, dir_to_cam, right, up, cube_center, cube_radius, cam_dist)
            face_poly = QPolygonF([p_tl, p_tr, p_br, p_bl])

            # Shade face from camera-aligned directional light
            shade = max(0.0, min(1.0, 0.5 + 0.5 * float(np.dot(n, light_dir))))
            base_col = QColor(
                int(face_lo.red() + (face_hi.red() - face_lo.red()) * shade),
                int(face_lo.green() + (face_hi.green() - face_lo.green()) * shade),
                int(face_lo.blue() + (face_hi.blue() - face_lo.blue()) * shade),
                245,
            )

            painter.setPen(QPen(border_col, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(base_col)
            painter.drawPolygon(face_poly)

            # Perspective-warped face label
            xf = QTransform.quadToQuad(src_quad, face_poly)
            if xf is not None:
                painter.save()
                painter.setTransform(xf, combine=True)
                painter.setFont(label_font)
                painter.setPen(text_col)
                painter.drawText(QRectF(0.0, 0.0, tex_w, tex_h), Qt.AlignmentFlag.AlignCenter, spec.label)
                painter.restore()

            # Build 3x3 sub-zones for hover highlight and front-to-back hit testing
            face_zones: list[tuple[QPolygonF, TargetKey, str]] = []
            for col_idx, u0, u1 in _ZONE_BOUNDS:
                for row_idx, v0, v1 in _ZONE_BOUNDS:
                    z_poly = QPolygonF(
                        [
                            self._project_cube_point(n + u * u0 + v * v1, dir_to_cam, right, up, cube_center, cube_radius, cam_dist),
                            self._project_cube_point(n + u * u1 + v * v1, dir_to_cam, right, up, cube_center, cube_radius, cam_dist),
                            self._project_cube_point(n + u * u1 + v * v0, dir_to_cam, right, up, cube_center, cube_radius, cam_dist),
                            self._project_cube_point(n + u * u0 + v * v0, dir_to_cam, right, up, cube_center, cube_radius, cam_dist),
                        ]
                    )
                    target_vec = n + u * col_idx + v * row_idx
                    key: TargetKey = (
                        int(round(float(target_vec[0]))),
                        int(round(float(target_vec[1]))),
                        int(round(float(target_vec[2]))),
                    )
                    face_zones.append((z_poly, key, self._zone_tooltip(key)))

                    if self._hover_target == key:
                        painter.save()
                        painter.setPen(QPen(hover_border, 1.3))
                        painter.setBrush(hover_fill)
                        painter.drawPolygon(z_poly)
                        painter.restore()

            # Subtle inner face frame
            inner_poly = QPolygonF(
                [
                    self._project_cube_point(n - u * 0.56 + v * 0.56, dir_to_cam, right, up, cube_center, cube_radius, cam_dist),
                    self._project_cube_point(n + u * 0.56 + v * 0.56, dir_to_cam, right, up, cube_center, cube_radius, cam_dist),
                    self._project_cube_point(n + u * 0.56 - v * 0.56, dir_to_cam, right, up, cube_center, cube_radius, cam_dist),
                    self._project_cube_point(n - u * 0.56 - v * 0.56, dir_to_cam, right, up, cube_center, cube_radius, cam_dist),
                ]
            )
            painter.save()
            sub_border = QColor(border_col)
            sub_border.setAlpha(68)
            painter.setPen(QPen(sub_border, 0.8))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(inner_poly)
            painter.restore()

            hit_zones_front_to_back = face_zones + hit_zones_front_to_back

        self._hit_zones = hit_zones_front_to_back

        # Draw crisp RGB X/Y/Z axis triad anchored cleanly at bottom-left of the ViewCube
        self._draw_axis_triad(painter, dir_to_cam, right, up, is_light)

        # Draw Home button (top-left) and Roll arrows (< / > top-right)
        self._draw_overlay_controls(painter, is_light)

    def _draw_axis_triad(
        self,
        painter: QPainter,
        dir_to_cam: np.ndarray,
        right: np.ndarray,
        up: np.ndarray,
        is_light: bool,
    ) -> None:
        origin = QPointF(26.0, 96.0)
        axis_len = 16.5
        axes = [
            ("X", np.array([1.0, 0.0, 0.0], dtype=np.float64), QColor("#DC2626" if is_light else "#F87171")),
            ("Y", np.array([0.0, 1.0, 0.0], dtype=np.float64), QColor("#16A34A" if is_light else "#4ADE80")),
            ("Z", np.array([0.0, 0.0, 1.0], dtype=np.float64), QColor("#0284C7" if is_light else "#38BDF8")),
        ]
        # Draw back-to-front by camera depth so nearer axis paints on top
        axes.sort(key=lambda item: float(np.dot(item[1], dir_to_cam)))

        painter.save()
        triad_font = QFont("Segoe UI", 7, QFont.Weight.Bold)
        painter.setFont(triad_font)
        for label, vec, color in axes:
            dx = float(np.dot(vec, right))
            dy = float(np.dot(vec, up))
            end = QPointF(origin.x() + dx * axis_len, origin.y() - dy * axis_len)
            painter.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(origin, end)
            lbl_pt = QPointF(origin.x() + dx * (axis_len + 6.5), origin.y() - dy * (axis_len + 6.5))
            painter.drawText(QRectF(lbl_pt.x() - 6.0, lbl_pt.y() - 6.0, 12.0, 12.0), Qt.AlignmentFlag.AlignCenter, label)

        painter.setPen(QPen(QColor("#94A3B8" if is_light else "#475569"), 1.0))
        painter.setBrush(QColor("#FFFFFF" if is_light else "#1E293B"))
        painter.drawEllipse(origin, 2.3, 2.3)
        painter.restore()

    def _draw_overlay_controls(self, painter: QPainter, is_light: bool) -> None:
        pill_bg = QColor(255, 255, 255, 200) if is_light else QColor(35, 41, 51, 200)
        pill_hover = QColor(6, 150, 215, 45) if is_light else QColor(56, 189, 248, 55)
        pill_border = QColor("#CBD5E1") if is_light else QColor("#475569")
        active_border = QColor("#0696D7") if is_light else QColor("#38BDF8")
        icon_col = QColor("#334155") if is_light else QColor("#E2E8F0")

        # Home icon (borderless like Fusion until hovered)
        is_home_hover = self._hover_button == "home"
        painter.save()
        if is_home_hover:
            painter.setPen(QPen(active_border, 1.1))
            painter.setBrush(pill_hover)
            painter.drawRoundedRect(self._home_rect, 5.0, 5.0)

        hx, hy = self._home_rect.center().x(), self._home_rect.center().y()
        painter.setPen(QPen(active_border if is_home_hover else icon_col, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        roof = QPolygonF([QPointF(hx - 6.0, hy - 0.5), QPointF(hx, hy - 5.8), QPointF(hx + 6.0, hy - 0.5)])
        painter.drawPolyline(roof)
        house = QPolygonF([QPointF(hx - 4.2, hy + 0.5), QPointF(hx - 4.2, hy + 5.5), QPointF(hx + 4.2, hy + 5.5), QPointF(hx + 4.2, hy + 0.5)])
        painter.drawPolyline(house)
        painter.restore()

        # Roll CCW (<) and Roll CW (>) buttons appear cleanly on ViewCube hover
        if self._hovered_widget:
            for key, rect, sign in (("roll_ccw", self._roll_ccw_rect, -1.0), ("roll_cw", self._roll_cw_rect, 1.0)):
                hov = self._hover_button == key
                painter.save()
                painter.setPen(QPen(active_border if hov else pill_border, 1.1))
                painter.setBrush(pill_hover if hov else pill_bg)
                painter.drawRoundedRect(rect, 5.0, 5.0)

                cx, cy = rect.center().x(), rect.center().y()
                painter.setPen(QPen(active_border if hov else icon_col, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                chevron = QPolygonF(
                    [
                        QPointF(cx - sign * 2.2, cy - 4.0),
                        QPointF(cx + sign * 2.4, cy),
                        QPointF(cx - sign * 2.2, cy + 4.0),
                    ]
                )
                painter.drawPolyline(chevron)
                painter.restore()

    # ------------------------------------------------------------------ Mouse Events

    def _hit_test(self, pos: QPointF) -> tuple[str | None, TargetKey | None, str]:
        if self._home_rect.contains(pos):
            return ("home", None, "Home View (Isometric)")
        if self._roll_ccw_rect.contains(pos):
            return ("roll_ccw", None, "Roll Counter-Clockwise 90°")
        if self._roll_cw_rect.contains(pos):
            return ("roll_cw", None, "Roll Clockwise 90°")
        for poly, key, tip in self._hit_zones:
            if poly.containsPoint(pos, Qt.FillRule.OddEvenFill):
                return (None, key, tip)
        return (None, None, "")

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hovered_widget = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hovered_widget = False
        self._hover_target = None
        self._hover_button = None
        self.setToolTip("")
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.pos()
            self._last_pos = event.pos()
            self._dragging_orbit = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.pos() - self._last_pos
            self._last_pos = event.pos()
            if (event.pos() - self._press_pos).manhattanLength() >= 4:
                btn, _, _ = self._hit_test(QPointF(self._press_pos))
                if btn is None:
                    self._dragging_orbit = True
                    self.orbit_dragged.emit(float(delta.x()), float(delta.y()))
                    event.accept()
                    return

        btn, key, tip = self._hit_test(event.position())
        changed = (btn != self._hover_button) or (key != self._hover_target)
        self._hover_button = btn
        self._hover_target = key
        if tip:
            self.setToolTip(tip)
        else:
            self.setToolTip("")
        if changed:
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return

        if self._dragging_orbit:
            self._dragging_orbit = False
            event.accept()
            return

        if (event.pos() - self._press_pos).manhattanLength() < 4:
            btn, key, _ = self._hit_test(event.position())
            if btn == "home":
                self.view_requested.emit(self._home_yaw, self._home_pitch)
            elif btn == "roll_ccw":
                self.roll_requested.emit(-90.0)
            elif btn == "roll_cw":
                self.roll_requested.emit(90.0)
            elif key is not None:
                yaw, pitch = target_key_to_angles(key)
                self.view_requested.emit(yaw, pitch)
        event.accept()
