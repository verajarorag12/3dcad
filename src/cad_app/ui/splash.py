"""Interactive 3D-shaded two-stage startup splash sequence for 3D CAD."""

from __future__ import annotations

import math

from PySide6.QtCore import QPoint, QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QHBoxLayout, QProgressBar, QPushButton, QWidget

from cad_app.ui.icons import get_app_logo_pixmap
from cad_app.ui.theme import ThemeMode


# ------------------------------------------------------------------ Pure-Python 3D Renderer for Splash


def _rot_vec(
    v: tuple[float, float, float], yaw: float, pitch: float
) -> tuple[float, float, float]:
    x, y, z = v
    cy, sy = math.cos(yaw), math.sin(yaw)
    x1 = x * cy - y * sy
    y1 = x * sy + y * cy
    cp, sp = math.cos(pitch), math.sin(pitch)
    y2 = y1 * cp - z * sp
    z2 = y1 * sp + z * cp
    return (x1, y2, z2)


def _sub3(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross3(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm3(v: tuple[float, float, float]) -> tuple[float, float, float]:
    d = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if d < 1e-8:
        return (0.0, 0.0, 1.0)
    return (v[0] / d, v[1] / d, v[2] / d)


def _dot3(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _box_mesh(
    hx: float,
    hy: float,
    hz: float,
    ox: float = 0.0,
    oy: float = 0.0,
    oz: float = 0.0,
    base_color: tuple[int, int, int] = (46, 56, 72),
    edge_color: tuple[int, int, int] | None = None,
) -> list[tuple[list[tuple[float, float, float]], tuple[int, int, int], tuple[int, int, int] | None]]:
    corners = [
        (ox - hx, oy - hy, oz - hz),
        (ox + hx, oy - hy, oz - hz),
        (ox + hx, oy + hy, oz - hz),
        (ox - hx, oy + hy, oz - hz),
        (ox - hx, oy - hy, oz + hz),
        (ox + hx, oy - hy, oz + hz),
        (ox + hx, oy + hy, oz + hz),
        (ox - hx, oy + hy, oz + hz),
    ]
    quad_indices = (
        (0, 3, 2, 1),  # bottom
        (4, 5, 6, 7),  # top
        (0, 1, 5, 4),  # front
        (2, 3, 7, 6),  # back
        (1, 2, 6, 5),  # right
        (3, 0, 4, 7),  # left
    )
    return [([corners[i] for i in q], base_color, edge_color) for q in quad_indices]


def _draw_3d_cad_assembly(
    p: QPainter,
    cx: float,
    cy: float,
    scale: float,
    yaw: float,
    pitch: float,
    draw_floor_grid: bool = True,
) -> None:
    """Render a real perspective, depth-sorted, lit 3D CAD stepped housing + glowing BRep rings."""
    # Optional 3D receding wireframe floor under the floating assembly
    if draw_floor_grid:
        p.save()
        grid_y = cy + scale * 1.18
        for i in range(-4, 5):
            alpha = max(14, 48 - abs(i) * 8)
            p.setPen(QPen(QColor(56, 189, 248, alpha), 1.0))
            p.drawLine(
                QPointF(cx + i * scale * 0.24, grid_y - scale * 0.26),
                QPointF(cx + i * scale * 0.44, grid_y + scale * 0.28),
            )
        for row in range(5):
            t = row / 4.0
            yy = (grid_y - scale * 0.24) + t * (scale * 0.50)
            half_w = scale * (0.95 + t * 0.78)
            p.setPen(QPen(QColor(56, 189, 248, int(18 + t * 28)), 1.0))
            p.drawLine(QPointF(cx - half_w, yy), QPointF(cx + half_w, yy))

        # Soft ambient contact shadow beneath floating 3D body
        shadow = QRadialGradient(cx, grid_y + scale * 0.02, scale * 0.92)
        shadow.setColorAt(0.0, QColor(0, 0, 0, 175))
        shadow.setColorAt(0.65, QColor(0, 0, 0, 70))
        shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(shadow)
        p.drawEllipse(QRectF(cx - scale * 0.92, grid_y - scale * 0.16, scale * 1.84, scale * 0.42))
        p.restore()

    # Build a disjoint chamfered 3D CAD assembly (dark titanium base, vertical lug, orange anodized core, cyan cap)
    quads = []
    quads.extend(_box_mesh(0.95, 0.72, 0.16, 0.0, 0.0, -0.28, (44, 54, 70), (148, 163, 184)))
    quads.extend(_box_mesh(0.24, 0.72, 0.42, -0.71, 0.0, 0.30, (58, 70, 90), (180, 196, 214)))
    quads.extend(_box_mesh(0.40, 0.40, 0.32, 0.24, 0.0, 0.20, (234, 98, 22), (253, 186, 116)))
    quads.extend(_box_mesh(0.20, 0.20, 0.18, 0.24, 0.0, 0.70, (6, 150, 215), (125, 211, 252)))

    cam_dist = 4.6
    key_light = _norm3((-0.55, 0.65, 0.72))
    rim_light = _norm3((0.75, -0.45, -0.35))

    rendered_faces: list[tuple[float, QPolygonF, QColor, QColor | None]] = []
    for verts, base_col, edge_col in quads:
        rot = [_rot_vec(v, yaw, pitch) for v in verts]
        e1 = _sub3(rot[1], rot[0])
        e2 = _sub3(rot[2], rot[0])
        n = _norm3(_cross3(e1, e2))

        depth_avg = sum(v[1] for v in rot) / 4.0
        center_avg = (
            sum(v[0] for v in rot) / 4.0,
            depth_avg,
            sum(v[2] for v in rot) / 4.0,
        )
        eye_vec = _norm3(_sub3((0.0, cam_dist, 0.0), center_avg))
        if _dot3(n, eye_vec) <= 0.0:
            continue

        diff = max(0.0, _dot3(n, key_light))
        rim = max(0.0, _dot3(n, rim_light))
        half_vec = _norm3((key_light[0] + eye_vec[0], key_light[1] + eye_vec[1], key_light[2] + eye_vec[2]))
        spec = pow(max(0.0, _dot3(n, half_vec)), 18.0)

        r = min(255, int(base_col[0] * (0.34 + 0.74 * diff) + spec * 175 + rim * 28))
        g = min(255, int(base_col[1] * (0.34 + 0.74 * diff) + spec * 155 + rim * 55))
        b = min(255, int(base_col[2] * (0.36 + 0.74 * diff) + spec * 135 + rim * 92))
        fill = QColor(r, g, b, 255)

        pts2d = []
        for vx, vy, vz in rot:
            persp = scale * (cam_dist / max(1.2, cam_dist - vy))
            pts2d.append(QPointF(cx + vx * persp, cy - vz * persp))

        edge_q = QColor(*edge_col, 175) if edge_col is not None else None
        rendered_faces.append((depth_avg, QPolygonF(pts2d), fill, edge_q))

    rendered_faces.sort(key=lambda item: item[0])

    # Subtle outer glowing BRep bounding wireframe cage behind & around solid
    cage_r = 1.18
    cage_pts = []
    for vx, vy, vz in (
        (-cage_r, -cage_r, -0.7), (cage_r, -cage_r, -0.7), (cage_r, cage_r, -0.7), (-cage_r, cage_r, -0.7),
        (-cage_r, -cage_r, 0.9), (cage_r, -cage_r, 0.9), (cage_r, cage_r, 0.9), (-cage_r, cage_r, 0.9),
    ):
        rx, ry, rz = _rot_vec((vx, vy, vz), yaw * 0.65, pitch)
        persp = scale * (cam_dist / max(1.2, cam_dist - ry))
        cage_pts.append(QPointF(cx + rx * persp, cy - rz * persp))

    p.save()
    p.setPen(QPen(QColor(56, 189, 248, 72), 1.0, Qt.PenStyle.DashLine))
    for i, j in ((0,1),(1,2),(2,3),(3,0),(4,5),(5,6),(6,7),(7,4),(0,4),(1,5),(2,6),(3,7)):
        p.drawLine(cage_pts[i], cage_pts[j])

    for _d, poly, fill, edge_q in rendered_faces:
        p.setPen(QPen(edge_q, 1.15) if edge_q else Qt.PenStyle.NoPen)
        p.setBrush(fill)
        p.drawPolygon(poly)

    # Crisp RGB 3D gizmo ring orbiting subtly
    ring_pts = []
    for k in range(37):
        ang = k * math.tau / 36.0
        rx, ry, rz = _rot_vec((1.35 * math.cos(ang), 1.35 * math.sin(ang), -0.34), yaw, pitch)
        persp = scale * (cam_dist / max(1.2, cam_dist - ry))
        ring_pts.append(QPointF(cx + rx * persp, cy - rz * persp))
    p.setPen(QPen(QColor(255, 122, 24, 95), 1.3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline(QPolygonF(ring_pts))
    p.restore()


def _draw_cnc_machined_bevel(p: QPainter, w: float, h: float, phase: float) -> None:
    """Draw a rich 3D anodized CNC metallic pocket + champagne specular bevel along the right."""
    p.save()
    # Dark recessed right pocket wedge kept clear of the left boot checklist
    pocket = QPolygonF([
        QPointF(w * 0.62, 0.0),
        QPointF(w, 0.0),
        QPointF(w, h),
        QPointF(w * 0.60, h),
        QPointF(w * 0.52, h * 0.68),
        QPointF(w * 0.74, h * 0.44),
    ])
    pocket_grad = QLinearGradient(w * 0.52, 0.0, w, h)
    pocket_grad.setColorAt(0.0, QColor(12, 16, 24, 235))
    pocket_grad.setColorAt(0.5, QColor(22, 28, 39, 242))
    pocket_grad.setColorAt(1.0, QColor(9, 12, 18, 248))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(pocket_grad)
    p.drawPolygon(pocket)

    # Secondary lower brushed metallic shelf with warm champagne bevel reflection
    shelf = QPolygonF([
        QPointF(0.0, h * 0.74),
        QPointF(w * 0.54, h * 0.76),
        QPointF(w * 0.61, h),
        QPointF(0.0, h),
    ])
    shelf_grad = QLinearGradient(0.0, h * 0.74, w * 0.61, h)
    shelf_grad.setColorAt(0.0, QColor(28, 34, 46, 115))
    shelf_grad.setColorAt(1.0, QColor(7, 9, 14, 210))
    p.setBrush(shelf_grad)
    p.drawPolygon(shelf)

    # Gleaming animated specular metallic chamfer edge (gold -> silver -> orange)
    shimmer = 0.5 + 0.4 * math.sin(phase)
    edge_grad = QLinearGradient(w * 0.52, 0.0, w * 0.76, h)
    edge_grad.setColorAt(0.0, QColor(226, 232, 240, 175))
    edge_grad.setColorAt(max(0.15, min(0.85, shimmer)), QColor(255, 198, 125, 245))
    edge_grad.setColorAt(1.0, QColor(234, 88, 12, 195))
    p.setPen(QPen(QBrush(edge_grad), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    bevel_pts = QPolygonF([
        QPointF(w * 0.62, 0.0),
        QPointF(w * 0.74, h * 0.44),
        QPointF(w * 0.52, h * 0.68),
        QPointF(w * 0.60, h),
    ])
    p.drawPolyline(bevel_pts)

    # Outer razor-crisp highlight rim
    p.setPen(QPen(QColor(255, 255, 255, 120), 1.0))
    p.drawPolyline(bevel_pts)
    p.restore()


# ------------------------------------------------------------------ Stage 1: Compact Centered 3D Splash Card


class SmallSplashCard(QWidget):
    """Stage 1: Compact dark 3D CNC splash card with live boot steps, theme + Demo account picker."""

    advance_requested = Signal()
    theme_chosen = Signal(str)
    account_chosen = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.SplashScreen
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setFixedSize(640, 380)
        self.setMouseTracking(True)
        self._progress_val = 8
        self._phase_angle = 0.45
        self._pitch_angle = -0.38
        self._hover_tilt_x = 0.0
        self._hover_tilt_y = 0.0
        self._drag_last: QPoint | None = None

        self._selected_theme: ThemeMode = "light"
        self._selected_account: str = "demo"
        self._steps = [
            "OpenCASCADE BRep Kernel",
            "OpenGL Studio Grid & ViewCube Shaders",
            "Parametric Timeline & 2D Sketcher",
            "Design, Mesh, Sheet Metal & Drawing Workspaces",
        ]
        self._completed_steps = 0

        self._bar = QProgressBar(self)
        self._bar.setRange(0, 100)
        self._bar.setValue(8)
        self._bar.setTextVisible(False)
        self._bar.setGeometry(26, 352, 588, 6)
        self._bar.setStyleSheet(
            "QProgressBar { background-color: #161B24; border: none; border-radius: 3px; }"
            "QProgressBar::chunk { background-color: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #FF7A18, stop:0.55 #F59E0B, stop:1 #0696D7); border-radius: 3px; }"
        )

        # Interactive footer row inside the splash card
        controls = QWidget(self)
        controls.setGeometry(26, 304, 588, 36)
        cl = QHBoxLayout(controls)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(6)

        self._btn_light = QPushButton("macOS Light", controls)
        self._btn_dark = QPushButton("Win11 Dark", controls)
        for btn, mode in ((self._btn_light, "light"), (self._btn_dark, "dark")):
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, m=mode: self._choose_theme(m))  # type: ignore[arg-type]
            cl.addWidget(btn)
        self._btn_light.setChecked(True)

        cl.addSpacing(6)
        self._btn_demo1 = QPushButton("Demo", controls)
        self._btn_demo2 = QPushButton("Demo 2", controls)
        for btn, acct in ((self._btn_demo1, "demo"), (self._btn_demo2, "demo2")):
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, a=acct: self._choose_account(a))
            cl.addWidget(btn)
        self._btn_demo1.setChecked(True)
        self._refresh_pill_styles()

        cl.addStretch(1)

        btn_next = QPushButton("Skip Intro →", controls)
        btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_next.setStyleSheet(
            "QPushButton { background-color: rgba(255,255,255,0.12); color: #F1F5F9; border: 1px solid #475569;"
            " border-radius: 5px; padding: 4px 13px; font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background-color: #FF7A18; border-color: #FF7A18; color: #FFFFFF; }"
        )
        btn_next.clicked.connect(self.advance_requested.emit)
        cl.addWidget(btn_next)

        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._tick_anim)
        self._anim_timer.start(30)

    def _choose_theme(self, mode: ThemeMode) -> None:
        self._selected_theme = mode
        self._btn_light.setChecked(mode == "light")
        self._btn_dark.setChecked(mode == "dark")
        self._refresh_pill_styles()
        self.theme_chosen.emit(mode)

    def _choose_account(self, account_key: str) -> None:
        self._selected_account = "demo2" if account_key == "demo2" else "demo"
        self._btn_demo1.setChecked(self._selected_account == "demo")
        self._btn_demo2.setChecked(self._selected_account == "demo2")
        self._refresh_pill_styles()
        self.account_chosen.emit(self._selected_account)

    def _refresh_pill_styles(self) -> None:
        theme_pills = (
            (self._btn_light, self._selected_theme == "light", "#0696D7", "#38BDF8"),
            (self._btn_dark, self._selected_theme == "dark", "#0696D7", "#38BDF8"),
            (self._btn_demo1, self._selected_account == "demo", "#16A34A", "#4ADE80"),
            (self._btn_demo2, self._selected_account == "demo2", "#2563EB", "#60A5FA"),
        )
        for btn, active, bg_col, bd_col in theme_pills:
            if active:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {bg_col}; color: #FFFFFF; border: 1px solid {bd_col};"
                    " border-radius: 5px; padding: 4px 10px; font-size: 11px; font-weight: 600; }}"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background-color: #141922; color: #94A3B8; border: 1px solid #2C3442;"
                    " border-radius: 5px; padding: 4px 10px; font-size: 11px; }"
                    "QPushButton:hover { color: #FFFFFF; border-color: #475569; }"
                )

    def _tick_anim(self) -> None:
        if self._drag_last is None:
            self._phase_angle = (self._phase_angle + 0.032) % math.tau
        self.update()

    def set_progress(self, value: int, completed_steps: int) -> None:
        self._progress_val = max(0, min(100, value))
        self._completed_steps = completed_steps
        self._bar.setValue(self._progress_val)
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_last = event.pos()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        nx = (event.position().x() / max(1, self.width()) - 0.5) * 2.0
        ny = (event.position().y() / max(1, self.height()) - 0.5) * 2.0
        self._hover_tilt_x = nx * 0.22
        self._hover_tilt_y = ny * 0.16
        if self._drag_last is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            delta = event.pos() - self._drag_last
            self._drag_last = event.pos()
            self._phase_angle = (self._phase_angle + delta.x() * 0.015) % math.tau
            self._pitch_angle = max(-1.1, min(0.3, self._pitch_angle + delta.y() * 0.01))
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_last = None
        super().mouseReleaseEvent(event)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._anim_timer.stop()
        super().closeEvent(event)

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())

        # Deep 3D metallic dark canvas + subtle ambient orange/cyan glow
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor("#05070B"))
        bg.setColorAt(0.55, QColor("#0D121B"))
        bg.setColorAt(1.0, QColor("#171E2B"))
        p.fillRect(self.rect(), bg)

        halo = QRadialGradient(w * 0.78, h * 0.44, w * 0.34)
        halo.setColorAt(0.0, QColor(255, 122, 24, 48))
        halo.setColorAt(0.55, QColor(6, 150, 215, 28))
        halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(self.rect(), halo)

        # CNC 3D Machined Pocket & Gold/Silver Bevel
        _draw_cnc_machined_bevel(p, w, h, self._phase_angle * 2.0)

        # Real Perspective Shaded 3D Stepped CAD Assembly on the right
        _draw_3d_cad_assembly(
            p,
            cx=w * 0.79,
            cy=h * 0.44,
            scale=68.0,
            yaw=self._phase_angle + self._hover_tilt_x,
            pitch=self._pitch_angle + self._hover_tilt_y,
            draw_floor_grid=True,
        )

        # Sculpted 3D Emblem with Ambient Floor Drop Glow + Bold Wordmark
        emblem_halo = QRadialGradient(57.0, 72.0, 48.0)
        emblem_halo.setColorAt(0.0, QColor(255, 122, 24, 95))
        emblem_halo.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(emblem_halo)
        p.drawEllipse(QPointF(57.0, 72.0), 48.0, 48.0)
        p.drawPixmap(30, 42, get_app_logo_pixmap(56))

        p.setPen(QColor(0, 0, 0, 150))
        p.setFont(QFont("Segoe UI", 26, QFont.Weight.DemiBold))
        p.drawText(QRectF(103, 42, 260, 56), Qt.AlignmentFlag.AlignVCenter, "3D CAD")
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(101, 40, 260, 56), Qt.AlignmentFlag.AlignVCenter, "3D CAD")

        p.setPen(QColor("#94A3B8"))
        p.setFont(QFont("Segoe UI", 9.5))
        p.drawText(
            QRectF(103, 92, 340, 20),
            Qt.AlignmentFlag.AlignVCenter,
            "Parametric CAD Studio • Drag 3D View to Orbit",
        )

        # Live checklist
        y0 = 142.0
        p.setFont(QFont("Segoe UI", 9.5))
        for idx, label in enumerate(self._steps):
            done = idx < self._completed_steps
            active = idx == self._completed_steps
            mark = "✓" if done else ("›" if active else "•")
            col = QColor("#4ADE80") if done else (QColor("#38BDF8") if active else QColor("#64748B"))
            p.setPen(col)
            p.drawText(QRectF(32, y0 + idx * 29, 20, 22), Qt.AlignmentFlag.AlignVCenter, mark)
            p.setPen(QColor("#F1F5F9") if (done or active) else QColor("#64748B"))
            p.drawText(QRectF(52, y0 + idx * 29, 320, 22), Qt.AlignmentFlag.AlignVCenter, label)

        # Subtle outer metallic card border
        p.setPen(QPen(QColor(148, 163, 184, 65), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0))


# ------------------------------------------------------------------ Stage 2: Fullscreen 3D Studio Splash


class FullscreenSplashOverlay(QWidget):
    """Stage 2: Interactive fullscreen 3D studio splash with solid lit rotating CAD assembly & Enter CTA."""

    enter_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.SplashScreen
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setMouseTracking(True)
        self._angle = 0.55
        self._pitch = -0.35
        self._pct = 0
        self._account_label = "Demo"
        self._btn_enter = QPushButton("Enter 3D CAD Studio →", self)
        self._btn_enter.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_enter.setStyleSheet(
            "QPushButton { background-color: #FF7A18; color: #FFFFFF; border: 1px solid #FDBA74;"
            " border-radius: 7px; padding: 9px 22px; font-size: 13px; font-weight: 700; }"
            "QPushButton:hover { background-color: #EA580C; border-color: #FFFFFF; }"
        )
        self._btn_enter.clicked.connect(self.enter_requested.emit)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(28)

    def set_account_label(self, label: str) -> None:
        self._account_label = label or "Demo"
        self.update()

    def _tick(self) -> None:
        self._angle = (self._angle + 0.032) % math.tau
        self._pct = min(100, self._pct + 2)
        self.update()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._btn_enter.adjustSize()
        self._btn_enter.move(
            (self.width() - self._btn_enter.width()) // 2,
            int(self.height() * 0.76),
        )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        nx = (event.position().x() / max(1, self.width()) - 0.5) * 2.0
        ny = (event.position().y() / max(1, self.height()) - 0.5) * 2.0
        self._pitch = -0.35 + ny * 0.22
        self._angle += nx * 0.015

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._timer.stop()
        super().closeEvent(event)

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())

        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0.0, QColor("#020408"))
        bg.setColorAt(0.55, QColor("#070B12"))
        bg.setColorAt(1.0, QColor("#0B1019"))
        p.fillRect(self.rect(), bg)

        cx, cy = w / 2.0, h * 0.42
        glow = QRadialGradient(cx, cy, min(w, h) * 0.42)
        glow.setColorAt(0.0, QColor(6, 150, 215, 52))
        glow.setColorAt(0.55, QColor(255, 122, 24, 24))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(self.rect(), glow)

        # Large real 3D solid-shaded CAD sculpture floating cleanly above wordmark
        _draw_3d_cad_assembly(
            p,
            cx=cx,
            cy=cy - 48.0,
            scale=min(w, h) * 0.145,
            yaw=self._angle,
            pitch=self._pitch,
            draw_floor_grid=True,
        )

        # Sculpted 3D orange emblem + crisp shadowed wordmark
        p.drawPixmap(int(cx - 190), int(cy + 114), get_app_logo_pixmap(76))
        p.setFont(QFont("Segoe UI", 34, QFont.Weight.Bold))
        p.setPen(QColor(0, 0, 0, 180))
        p.drawText(QRectF(cx - 94, cy + 112, 340, 80), Qt.AlignmentFlag.AlignVCenter, "3D CAD")
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(cx - 96, cy + 110, 340, 80), Qt.AlignmentFlag.AlignVCenter, "3D CAD")

        p.setPen(QColor("#94A3B8"))
        p.setFont(QFont("Segoe UI", 11))
        p.drawText(
            QRectF(0, cy + 202, w, 26),
            Qt.AlignmentFlag.AlignCenter,
            f"Signing in to {self._account_label} Workspace  •  Click button below or wait to open...",
        )

        # Bottom subtle loading pill
        bar_w = min(460.0, w * 0.44)
        bx = cx - bar_w / 2.0
        by = h - 64.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1E293B"))
        p.drawRoundedRect(QRectF(bx, by, bar_w, 5.0), 2.5, 2.5)
        bar_grad = QLinearGradient(bx, by, bx + bar_w, by)
        bar_grad.setColorAt(0.0, QColor("#FF7A18"))
        bar_grad.setColorAt(1.0, QColor("#0696D7"))
        p.setBrush(bar_grad)
        p.drawRoundedRect(QRectF(bx, by, bar_w * (self._pct / 100.0), 5.0), 2.5, 2.5)


def run_startup_sequence(win, stage1_ms: int = 2400, stage2_ms: int = 1600) -> None:
    """Interactive two-stage 3D launch: SmallSplashCard -> FullscreenSplash -> maximized MainWindow."""
    card = SmallSplashCard()
    full = FullscreenSplashOverlay()
    state = {"stage": 1, "done": False}
    # Retain strong references on MainWindow so Python GC never collects splashes before app.exec() finishes.
    win._active_splash_refs = (card, full, state)

    def _on_theme(mode: str) -> None:
        if hasattr(win, "_apply_theme"):
            win._apply_theme(mode)

    def _on_account(acct: str) -> None:
        if hasattr(win, "_switch_account"):
            win._switch_account(acct)
        full.set_account_label("Demo 2" if acct == "demo2" else "Demo")

    card.theme_chosen.connect(_on_theme)
    card.account_chosen.connect(_on_account)

    def _finish() -> None:
        if state["done"]:
            return
        state["done"] = True
        win.showMaximized()
        win.raise_()
        win.activateWindow()
        card.hide()
        card.close()
        full.hide()
        full.close()
        win._active_splash_refs = None

    def _go_stage2() -> None:
        if state["stage"] >= 2 or state["done"]:
            return
        state["stage"] = 2
        full.showFullScreen()
        full.raise_()
        card.hide()
        QTimer.singleShot(stage2_ms, _finish)

    card.advance_requested.connect(_go_stage2)
    full.enter_requested.connect(_finish)
    win._active_splash_callbacks = (_on_theme, _on_account, _go_stage2, _finish)

    card.show()
    card.raise_()
    card.activateWindow()

    QTimer.singleShot(int(stage1_ms * 0.18), lambda: card.set_progress(28, 1) if state["stage"] == 1 else None)
    QTimer.singleShot(int(stage1_ms * 0.40), lambda: card.set_progress(58, 2) if state["stage"] == 1 else None)
    QTimer.singleShot(int(stage1_ms * 0.62), lambda: card.set_progress(86, 3) if state["stage"] == 1 else None)
    QTimer.singleShot(int(stage1_ms * 0.82), lambda: card.set_progress(100, 4) if state["stage"] == 1 else None)
    QTimer.singleShot(stage1_ms, _go_stage2)
