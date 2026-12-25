"""Interactive 3D OpenGL CAD viewport with Fusion 360 Studio lighting, ViewCube, ghost previews, and sketcher."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Literal

from OpenGL import GL
from OpenGL.GL import shaders as gl_shaders
import numpy as np
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QSurfaceFormat,
    QWheelEvent,
)
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QWidget

from cad_app.kernel import EdgeMesh, FaceMesh, SceneMesh, SketchPreview
from cad_app.model import (
    APPEARANCES,
    CircleEntity,
    EdgeReference,
    FaceReference,
    PolygonEntity,
    RectEntity,
    RegularPolygonEntity,
    SlotEntity,
)
from cad_app.ui.viewcube import StudioTheme, ViewCubeWidget, compute_camera_basis

SketchTool = Literal["select", "rect_2pt", "rect_center", "circle", "slot", "ngon", "polyline"]
PickMode = Literal["default", "pick_plane", "pick_edges", "sketch", "measure"]
VisualStyle = Literal[
    "shaded_edges",
    "shaded",
    "wireframe",
    "hidden_edges",
    "section_analysis",
    "zebra",
    "draft",
    "curvature",
]
NavTool = Literal["default", "orbit", "pan", "zoom"]

MATERIAL_APPEARANCES: dict[str, tuple[tuple[float, float, float], float]] = {
    "Aluminum": (APPEARANCES["aluminum"].rgb, APPEARANCES["aluminum"].shininess),
    "Steel": (APPEARANCES["steel"].rgb, APPEARANCES["steel"].shininess),
    "Brass": (APPEARANCES["brass"].rgb, APPEARANCES["brass"].shininess),
    "Anodized Blue": (APPEARANCES["anodized_blue"].rgb, APPEARANCES["anodized_blue"].shininess),
    "ABS White": (APPEARANCES["abs_white"].rgb, APPEARANCES["abs_white"].shininess),
    "Dark Graphite": (APPEARANCES["graphite"].rgb, APPEARANCES["graphite"].shininess),
}


@dataclass
class _ConstructionPlaneRender:
    feature_id: str
    name: str
    origin: np.ndarray
    x_dir: np.ndarray
    y_dir: np.ndarray
    z_dir: np.ndarray
    half_size: float
    visible: bool = True


def _perspective_matrix(fov_deg: float, aspect: float, near: float, far: float) -> np.ndarray:
    f = 1.0 / math.tan(math.radians(fov_deg) / 2.0)
    m = np.zeros((4, 4), dtype=np.float64)
    m[0, 0] = f / max(aspect, 1e-6)
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = (2.0 * far * near) / (near - far)
    m[3, 2] = -1.0
    return m


def _look_at_matrix(eye: np.ndarray, target: np.ndarray, up: np.ndarray) -> np.ndarray:
    f = target - eye
    f_norm = float(np.linalg.norm(f))
    f = f / (f_norm if f_norm > 1e-9 else 1.0)
    s = np.cross(f, up)
    s_norm = float(np.linalg.norm(s))
    if s_norm < 1e-9:
        fallback = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        s = np.cross(f, fallback)
        s_norm = float(np.linalg.norm(s))
    s = s / (s_norm if s_norm > 1e-9 else 1.0)
    u = np.cross(s, f)

    m = np.eye(4, dtype=np.float64)
    m[0, :3] = s
    m[1, :3] = u
    m[2, :3] = -f
    m[0, 3] = -float(np.dot(s, eye))
    m[1, 3] = -float(np.dot(u, eye))
    m[2, 3] = float(np.dot(f, eye))
    return m


def _ray_triangle_intersect_batch(
    ray_origin: np.ndarray,
    ray_dir: np.ndarray,
    v0: np.ndarray,
    v1: np.ndarray,
    v2: np.ndarray,
) -> float | None:
    """Vectorized Moller-Trumbore intersection returning nearest positive t or None."""
    if len(v0) == 0:
        return None
    eps = 1e-7
    e1 = v1 - v0
    e2 = v2 - v0
    h = np.cross(ray_dir[None, :], e2)
    a = np.einsum("ij,ij->i", e1, h)
    valid = np.abs(a) > eps
    if not np.any(valid):
        return None

    inv_a = np.zeros_like(a)
    inv_a[valid] = 1.0 / a[valid]
    s = ray_origin[None, :] - v0
    u = inv_a * np.einsum("ij,ij->i", s, h)
    valid &= (u >= 0.0) & (u <= 1.0)
    if not np.any(valid):
        return None

    q = np.cross(s, e1)
    v = inv_a * np.einsum("ij,j->i", q, ray_dir)
    valid &= (v >= 0.0) & ((u + v) <= 1.0)
    if not np.any(valid):
        return None

    t = inv_a * np.einsum("ij,ij->i", e2, q)
    valid &= t > 1e-4
    if not np.any(valid):
        return None
    return float(np.min(t[valid]))


def _point_to_segment_dist_sq_2d(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    dx = bx - ax
    dy = by - ay
    denom = dx * dx + dy * dy
    if denom < 1e-9:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom))
    proj_x = ax + t * dx
    proj_y = ay + t * dy
    return (px - proj_x) ** 2 + (py - proj_y) ** 2


def _shortest_angle_delta(start_deg: float, target_deg: float) -> float:
    return ((target_deg - start_deg + 180.0) % 360.0) - 180.0


def _slot_outline_2d(
    ax: float,
    ay: float,
    bx: float,
    by: float,
    width: float,
    arc_steps: int = 16,
) -> list[tuple[float, float]]:
    dx = bx - ax
    dy = by - ay
    c_dist = math.hypot(dx, dy)
    r = max(0.1, width * 0.5)
    ang = math.atan2(dy, dx) if c_dist > 1e-6 else 0.0
    pts: list[tuple[float, float]] = []
    # Arc around end 2: [ang - pi/2 .. ang + pi/2]
    for i in range(arc_steps + 1):
        theta = (ang - math.pi * 0.5) + math.pi * (i / arc_steps)
        pts.append((bx + r * math.cos(theta), by + r * math.sin(theta)))
    # Arc around end 1: [ang + pi/2 .. ang + 3*pi/2]
    for i in range(arc_steps + 1):
        theta = (ang + math.pi * 0.5) + math.pi * (i / arc_steps)
        pts.append((ax + r * math.cos(theta), ay + r * math.sin(theta)))
    if pts:
        pts.append(pts[0])
    return pts


class _ViewportHudOverlay(QWidget):
    """Transparent 2D vector HUD overlay for live sketch dimensions, snap markers, plane tags, and measure pills."""

    def __init__(self, viewport: CadViewport) -> None:
        super().__init__(viewport)
        self._vp = viewport
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        try:
            proj, view = self._vp._matrices()
            self._vp._paint_hud_overlays(painter, proj @ view)
        finally:
            painter.end()


class CadViewport(QOpenGLWidget):
    """Hardware-accelerated 3D CAD viewport with Fusion 360 ViewCube, styles, ghost preview, and 2D sketcher."""

    face_picked = Signal(object)  # FaceReference | None
    edge_toggled = Signal(object)  # EdgeReference
    origin_plane_picked = Signal(str)  # "XY" | "XZ" | "YZ"
    construction_plane_picked = Signal(str)  # feature_id
    measure_item_picked = Signal(object)  # dict(kind, ref, point, ...)
    sketch_entity_created = Signal(object)  # SketchEntity
    sketch_entity_selected = Signal(str)  # entity_id or index string
    cursor_coords_changed = Signal(str)
    hover_info_changed = Signal(str)
    context_menu_requested = Signal(QPoint, object)  # widget-local QPoint, hit_info dict
    camera_changed = Signal(float, float)  # yaw_deg, pitch_deg
    studio_theme_changed = Signal(str)  # "light" | "dark"

    def __init__(self, parent: QWidget | None = None) -> None:
        fmt = QSurfaceFormat()
        fmt.setDepthBufferSize(24)
        fmt.setSamples(4)
        fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
        super().__init__(parent)
        self.setFormat(fmt)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        # Camera spherical orbit state (Z-up Fusion style: Front-Right-Top isometric)
        self._target = np.array([0.0, 0.0, 12.0], dtype=np.float64)
        self._distance = 175.0
        self._yaw_deg = -45.0
        self._pitch_deg = 30.0
        self._roll_deg = 0.0
        self._fov_deg = 38.0
        self._pre_sketch_camera: tuple[float, float, float] | None = None

        # Smooth camera animation state
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._step_camera_animation)
        self._anim_step = 0
        self._anim_total_steps = 9
        self._anim_start_angles = (self._yaw_deg, self._pitch_deg, self._roll_deg)
        self._anim_target_angles = (self._yaw_deg, self._pitch_deg, self._roll_deg)

        # Fusion Studio visual settings
        self._studio_theme: StudioTheme = "light"
        self._visual_style: VisualStyle = "shaded_edges"
        self._material_rgb: tuple[float, float, float] = APPEARANCES["aluminum"].rgb
        self._material_specular: tuple[float, float, float] = APPEARANCES["aluminum"].specular
        self._material_shininess: float = APPEARANCES["aluminum"].shininess
        self._material_metallic: float = APPEARANCES["aluminum"].metallic
        self._show_grid = True
        self._nav_tool: NavTool = "default"
        self._section_enabled = False
        self._section_axis = "Z"
        self._section_offset = 10.0

        # GPU VBO & GLSL shader state
        self._gl_shader_prog: int | None = None
        self._gl_vendor: str = "Unknown"
        self._gl_renderer: str = "Unknown"
        self._gl_version: str = "Unknown"
        self._vbo_dirty: bool = True
        self._face_vbos: list[tuple[int, int, int, int, int]] = []  # (face_idx, vbo_v, vbo_n, ebo_i, idx_count)
        self._edge_vbos: list[tuple[int, int, int]] = []  # (edge_idx, vbo_pts, count)
        self._batched_edge_vbo: int = 0
        self._batched_edge_vert_count: int = 0

        # Scene data
        self._scene = SceneMesh()
        self._sketch_previews: dict[str, SketchPreview] = {}
        self._preview_scene: SceneMesh | None = None
        self._preview_operation: str = "new_body"
        self._construction_planes: list[_ConstructionPlaneRender] = []
        self._measure_overlay: dict[str, Any] | None = None

        self._show_origin_planes = False
        self._show_sketches = True
        self._show_body = True

        # Selection & hover state
        self._pick_mode: PickMode = "default"
        self._hover_face_idx: int | None = None
        self._selected_face_idx: int | None = None
        self._hover_edge_idx: int | None = None
        self._selected_edge_indices: set[int] = set()
        self._hover_origin_plane: str | None = None
        self._hover_construction_plane_id: str | None = None

        # Active sketch overlay state
        self._active_sketch_id: str | None = None
        self._sketch_origin = np.zeros(3, dtype=np.float64)
        self._sketch_x = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        self._sketch_y = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        self._sketch_z = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        self._sketch_tool: SketchTool = "rect_2pt"
        self._sketch_snap = True
        self._snap_step = 5.0
        self._ngon_sides = 6
        self._slot_width = 12.0
        self._selected_sketch_entity_id: str | None = None

        # In-progress sketch drawing & direct numeric input state
        self._cursor_sketch_2d: tuple[float, float] | None = None
        self._active_snap_kind: str | None = None  # "origin" | "vertex" | "grid" | None
        self._drag_start_2d: tuple[float, float] | None = None
        self._poly_points_2d: list[tuple[float, float]] = []
        self._dim_inputs: list[str] = ["", ""]
        self._dim_focus: int = 0

        # Mouse navigation tracking
        self._last_mouse_pos = QPoint()
        self._press_pos = QPoint()
        self._nav_mode: str | None = None
        self._active_mouse_button: Qt.MouseButton | None = None

        # Embedded 2D HUD Overlay & 3D ViewCube
        self._hud_overlay = _ViewportHudOverlay(self)
        self._viewcube = ViewCubeWidget(self)
        self._viewcube.set_theme(self._studio_theme)
        self._viewcube.set_home_view(-45.0, 30.0)
        self._viewcube.set_orientation(self._yaw_deg, self._pitch_deg, self._roll_deg)
        self._viewcube.view_requested.connect(self._on_viewcube_view_requested)
        self._viewcube.roll_requested.connect(self._on_viewcube_roll_requested)
        self._viewcube.orbit_dragged.connect(self._on_viewcube_orbit_drag)

    def update(self) -> None:  # type: ignore[override]
        super().update()
        if hasattr(self, "_hud_overlay"):
            self._hud_overlay.update()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._hud_overlay.setGeometry(self.rect())
        self._hud_overlay.raise_()
        self._viewcube.move(max(8, self.width() - self._viewcube.width() - 10), 8)
        self._viewcube.raise_()

    # ------------------------------------------------------------------ Public API

    def set_studio_theme(self, theme: StudioTheme) -> None:
        self._studio_theme = "dark" if theme == "dark" else "light"
        self._viewcube.set_theme(self._studio_theme)
        self.studio_theme_changed.emit(self._studio_theme)
        self.update()

    def studio_theme(self) -> StudioTheme:
        return self._studio_theme

    def set_visual_style(self, style: VisualStyle) -> None:
        valid_styles = (
            "shaded_edges",
            "shaded",
            "wireframe",
            "hidden_edges",
            "section_analysis",
            "zebra",
            "draft",
            "curvature",
        )
        if style in valid_styles:
            self._visual_style = style
            self._section_enabled = (style == "section_analysis")
            if self._section_enabled and self._scene.stats is not None:
                z0, z1 = self._scene.stats.bbox_min[2], self._scene.stats.bbox_max[2]
                self._section_offset = 0.5 * (z0 + z1)
            self.update()

    def visual_style(self) -> VisualStyle:
        return self._visual_style

    def set_section_plane(self, enabled: bool, axis: str = "Z", offset: float = 0.0) -> None:
        self._section_enabled = bool(enabled)
        self._section_axis = axis.upper() if axis.upper() in ("X", "Y", "Z") else "Z"
        self._section_offset = float(offset)
        self.update()

    def gpu_info(self) -> dict[str, Any]:
        """Return live OpenGL device, shader, and VBO telemetry."""
        renderer = str(self._gl_renderer)
        low = renderer.lower()
        return {
            "vendor": str(self._gl_vendor),
            "renderer": renderer,
            "version": str(self._gl_version),
            "is_nvidia_rtx": ("nvidia" in low or "rtx" in low or "geforce" in low),
            "vbo_active": bool(self._face_vbos or not self._scene.faces),
            "shader_active": self._gl_shader_prog is not None,
            "triangles": sum(int(f.indices.shape[0]) for f in self._scene.faces),
            "edges": len(self._scene.edges),
            "samples": int(self.format().samples()),
        }

    def set_material_appearance(
        self,
        rgb_tuple: Any,
        shininess: float = 48.0,
        specular: tuple[float, float, float] | None = None,
    ) -> None:
        if hasattr(rgb_tuple, "rgb"):
            app_def = rgb_tuple
            r, g, b = float(app_def.rgb[0]), float(app_def.rgb[1]), float(app_def.rgb[2])
            shininess = float(getattr(app_def, "shininess", shininess))
            specular = getattr(app_def, "specular", specular)
            self._material_metallic = float(getattr(app_def, "metallic", 0.75))
        else:
            r, g, b = float(rgb_tuple[0]), float(rgb_tuple[1]), float(rgb_tuple[2])
            self._material_metallic = 0.65
        if max(r, g, b) > 1.0:
            r, g, b = r / 255.0, g / 255.0, b / 255.0
        self._material_rgb = (
            max(0.0, min(1.0, r)),
            max(0.0, min(1.0, g)),
            max(0.0, min(1.0, b)),
        )
        if specular is not None:
            self._material_specular = (
                max(0.0, min(1.0, float(specular[0]))),
                max(0.0, min(1.0, float(specular[1]))),
                max(0.0, min(1.0, float(specular[2]))),
            )
        else:
            self._material_specular = (0.34, 0.36, 0.40)
        self._material_shininess = max(4.0, min(128.0, float(shininess)))
        self.update()

    def set_material_preset(self, name: str) -> None:
        key = name.strip()
        low = key.lower().replace(" ", "_")
        if low in APPEARANCES:
            self.set_material_appearance(APPEARANCES[low])
            return
        if key in MATERIAL_APPEARANCES:
            rgb, shine = MATERIAL_APPEARANCES[key]
            self.set_material_appearance(rgb, shine)
            return
        for app_def in APPEARANCES.values():
            if app_def.name.lower() == key.lower():
                self.set_material_appearance(app_def)
                return

    def set_nav_tool(self, tool: NavTool) -> None:
        self._nav_tool = tool
        if tool == "orbit":
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        elif tool == "pan":
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        elif tool == "zoom":
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor if self._pick_mode == "sketch" else Qt.CursorShape.ArrowCursor)

    def set_grid_visible(self, visible: bool) -> None:
        self._show_grid = bool(visible)
        self.update()

    def set_preview_mesh(self, scene_mesh: SceneMesh | None, operation: str = "new_body") -> None:
        self._preview_scene = scene_mesh
        self._preview_operation = operation or "new_body"
        self.update()

    def clear_preview_mesh(self) -> None:
        self._preview_scene = None
        self.update()

    def set_construction_planes(self, planes: dict[str, Any] | list[Any] | None) -> None:
        items = list(planes.values()) if isinstance(planes, dict) else list(planes or [])
        parsed: list[_ConstructionPlaneRender] = []
        for item in items:
            spec = self._extract_plane_spec(item)
            if spec is not None:
                parsed.append(spec)
        self._construction_planes = parsed
        self.update()

    def _extract_plane_spec(self, item: Any) -> _ConstructionPlaneRender | None:
        if isinstance(item, dict):
            fid = str(item.get("feature_id") or item.get("id") or "")
            name = str(item.get("name") or fid or "Plane")
            origin = item.get("origin") or item.get("plane_origin")
            x_dir = item.get("x_dir") or item.get("plane_x")
            y_dir = item.get("y_dir") or item.get("plane_y")
            z_dir = item.get("z_dir") or item.get("plane_z")
            size = float(item.get("size", 80.0))
            visible = bool(item.get("visible", True))
        else:
            fid = str(getattr(item, "feature_id", getattr(item, "id", "")))
            name = str(getattr(item, "name", fid or "Plane"))
            origin = getattr(item, "origin", getattr(item, "plane_origin", None))
            x_dir = getattr(item, "x_dir", getattr(item, "plane_x", None))
            y_dir = getattr(item, "y_dir", getattr(item, "plane_y", None))
            z_dir = getattr(item, "z_dir", getattr(item, "plane_z", None))
            size = float(getattr(item, "size", 80.0))
            visible = bool(getattr(item, "visible", True))

        if origin is None or x_dir is None or y_dir is None or z_dir is None:
            return None
        return _ConstructionPlaneRender(
            feature_id=fid,
            name=name,
            origin=np.array(origin, dtype=np.float64),
            x_dir=np.array(x_dir, dtype=np.float64),
            y_dir=np.array(y_dir, dtype=np.float64),
            z_dir=np.array(z_dir, dtype=np.float64),
            half_size=max(18.0, size * 0.5),
            visible=visible,
        )

    def set_measure_overlay(
        self,
        data: Any = None,
        *,
        p1: tuple[float, float, float] | None = None,
        p2: tuple[float, float, float] | None = None,
        distance: float | None = None,
        angle_deg: float | None = None,
        label: str | None = None,
    ) -> None:
        if isinstance(data, dict):
            self._measure_overlay = dict(data)
        elif data is not None and hasattr(data, "summary") and hasattr(data, "point_a"):
            pa = getattr(data, "point_a", None)
            pb = getattr(data, "point_b", None)
            dist = getattr(data, "distance", None)
            ang = getattr(data, "angle_deg", None)
            summary = str(getattr(data, "summary", ""))
            if pa is None and pb is None:
                self._measure_overlay = None
            else:
                self._measure_overlay = {
                    "p1": tuple(float(c) for c in pa) if pa is not None else None,
                    "p2": tuple(float(c) for c in pb) if pb is not None else None,
                    "distance": dist,
                    "angle_deg": ang,
                    "label": summary if pb is None else None,
                }
        elif p1 is not None and p2 is not None:
            d = float(distance) if distance is not None else float(np.linalg.norm(np.array(p2) - np.array(p1)))
            self._measure_overlay = {
                "p1": tuple(float(c) for c in p1),
                "p2": tuple(float(c) for c in p2),
                "distance": d,
                "angle_deg": angle_deg,
                "label": label,
            }
        elif p1 is not None:
            self._measure_overlay = {
                "p1": tuple(float(c) for c in p1),
                "p2": None,
                "distance": distance,
                "angle_deg": angle_deg,
                "label": label,
            }
        else:
            self._measure_overlay = None
        self.update()

    def set_scene(
        self,
        scene: SceneMesh,
        sketch_previews: dict[str, SketchPreview],
        fit_camera: bool = False,
        construction_planes: dict[str, Any] | list[Any] | None = None,
    ) -> None:
        self._scene = scene
        self._vbo_dirty = True
        self._sketch_previews = sketch_previews
        if construction_planes is not None:
            self.set_construction_planes(construction_planes)
        self._hover_face_idx = None
        self._hover_edge_idx = None
        if self._selected_face_idx is not None and self._selected_face_idx >= len(scene.faces):
            self._selected_face_idx = None
        if fit_camera:
            self.set_view_iso()
            self.fit_scene()
        self.update()

    def set_pick_mode(self, mode: PickMode) -> None:
        self._pick_mode = mode
        if mode != "sketch":
            self._drag_start_2d = None
            self._poly_points_2d.clear()
            self._clear_dim_inputs()
            self.set_nav_tool(self._nav_tool)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)
        self.update()

    def set_selected_edges(self, edge_indices: set[int]) -> None:
        self._selected_edge_indices = set(edge_indices)
        self.update()

    def set_selected_face(self, face_index: int | None) -> None:
        self._selected_face_idx = face_index
        self.update()

    def set_visibility(self, body: bool, sketches: bool, origin: bool) -> None:
        self._show_body = body
        self._show_sketches = sketches
        self._show_origin_planes = origin
        self.update()

    def enter_sketch_mode(
        self,
        feature_id: str,
        origin: tuple[float, float, float],
        x_dir: tuple[float, float, float],
        y_dir: tuple[float, float, float],
        z_dir: tuple[float, float, float],
        align_camera: bool = True,
    ) -> None:
        if self._active_sketch_id is None and align_camera:
            self._pre_sketch_camera = (self._yaw_deg, self._pitch_deg, self._roll_deg)
        self._active_sketch_id = feature_id
        self._sketch_origin = np.array(origin, dtype=np.float64)
        self._sketch_x = np.array(x_dir, dtype=np.float64)
        self._sketch_y = np.array(y_dir, dtype=np.float64)
        self._sketch_z = np.array(z_dir, dtype=np.float64)
        self._pick_mode = "sketch"
        self._drag_start_2d = None
        self._poly_points_2d.clear()
        self._clear_dim_inputs()
        self.setCursor(Qt.CursorShape.CrossCursor)
        if align_camera:
            self.look_at_sketch_plane()
        self.update()

    def exit_sketch_mode(self, restore_view: bool = True) -> None:
        self._active_sketch_id = None
        self._drag_start_2d = None
        self._poly_points_2d.clear()
        self._cursor_sketch_2d = None
        self._active_snap_kind = None
        self._clear_dim_inputs()
        self._pick_mode = "default"
        self.set_nav_tool(self._nav_tool)
        if restore_view and self._pre_sketch_camera is not None:
            yaw, pitch, roll = self._pre_sketch_camera
            self._pre_sketch_camera = None
            self._snap_camera_angles(yaw, pitch, roll)
        else:
            self._pre_sketch_camera = None
        self.update()

    def set_sketch_tool(self, tool: SketchTool) -> None:
        self._sketch_tool = tool
        self._drag_start_2d = None
        self._poly_points_2d.clear()
        self._clear_dim_inputs()
        self.update()

    def set_sketch_snap(self, enabled: bool, step: float = 5.0) -> None:
        self._sketch_snap = enabled
        self._snap_step = max(0.25, float(step))
        self.update()

    def set_ngon_sides(self, sides: int) -> None:
        self._ngon_sides = max(3, min(24, int(sides)))

    def set_slot_width(self, width: float) -> None:
        self._slot_width = max(0.5, float(width))
        self.update()

    def look_at_sketch_plane(self) -> None:
        self._target = self._sketch_origin.copy()
        self._align_camera_to_frame(self._sketch_x, self._sketch_y, self._sketch_z)
        self._distance = max(self._distance, 120.0)
        self.update()

    def look_at_normal(self, normal: tuple[float, float, float]) -> None:
        n = np.array(normal, dtype=np.float64)
        norm = float(np.linalg.norm(n))
        if norm < 1e-6:
            return
        n /= norm
        xy_len = math.hypot(n[0], n[1])
        if xy_len < 1e-4:
            self._snap_camera_angles(-90.0, 89.5 if n[2] >= 0 else -89.5, 0.0)
        else:
            yaw = math.degrees(math.atan2(n[1], n[0]))
            pitch = max(-89.5, min(89.5, math.degrees(math.atan2(n[2], xy_len))))
            self._snap_camera_angles(yaw, pitch, 0.0)

    def _align_camera_to_frame(
        self,
        x_dir: np.ndarray,
        y_dir: np.ndarray,
        z_dir: np.ndarray,
    ) -> None:
        n = z_dir / max(float(np.linalg.norm(z_dir)), 1e-9)
        xy_len = math.hypot(n[0], n[1])
        if xy_len < 1e-4:
            yaw = -90.0
            pitch = 89.5 if n[2] >= 0 else -89.5
        else:
            yaw = math.degrees(math.atan2(n[1], n[0]))
            pitch = max(-89.5, min(89.5, math.degrees(math.atan2(n[2], xy_len))))
        _, _, r0, u0 = compute_camera_basis(yaw, pitch, 0.0)
        # Solve roll so camera screen-right aligns with x_dir and screen-up aligns with y_dir
        cos_r = float(np.dot(x_dir, r0))
        sin_r = float(np.dot(x_dir, u0))
        roll = math.degrees(math.atan2(sin_r, cos_r))
        if abs(roll) < 0.25:
            roll = 0.0
        self._snap_camera_angles(yaw, pitch, roll)

    def set_camera_view(
        self,
        yaw_deg: float,
        pitch_deg: float,
        roll_deg: float = 0.0,
        animate: bool = False,
    ) -> None:
        if animate:
            self.animate_to_view(yaw_deg, pitch_deg, reset_roll=(abs(roll_deg) < 1e-6), target_roll=roll_deg)
        else:
            self._snap_camera_angles(yaw_deg, pitch_deg, roll_deg)

    def set_view_iso(self) -> None:
        self._snap_camera_angles(-45.0, 30.0, 0.0)

    def set_view_top(self) -> None:
        self._snap_camera_angles(-90.0, 89.5, 0.0)

    def set_view_bottom(self) -> None:
        self._snap_camera_angles(-90.0, -89.5, 0.0)

    def set_view_front(self) -> None:
        self._snap_camera_angles(-90.0, 0.0, 0.0)

    def set_view_back(self) -> None:
        self._snap_camera_angles(90.0, 0.0, 0.0)

    def set_view_right(self) -> None:
        self._snap_camera_angles(0.0, 0.0, 0.0)

    def set_view_left(self) -> None:
        self._snap_camera_angles(180.0, 0.0, 0.0)

    def zoom_in(self) -> None:
        self._distance = max(8.0, self._distance * 0.84)
        self.update()

    def zoom_out(self) -> None:
        self._distance = min(4000.0, self._distance * 1.18)
        self.update()

    def fit_scene(self) -> None:
        stats = self._scene.stats
        if stats is None:
            self._target = np.array([0.0, 0.0, 0.0], dtype=np.float64)
            self._distance = 160.0
        else:
            bmin = np.array(stats.bbox_min, dtype=np.float64)
            bmax = np.array(stats.bbox_max, dtype=np.float64)
            self._target = (bmin + bmax) * 0.5
            diag = float(np.linalg.norm(bmax - bmin))
            self._distance = max(45.0, diag * 1.85)
        self.update()

    # ------------------------------------------------------------------ Camera & ViewCube Sync

    def _snap_camera_angles(self, yaw_deg: float, pitch_deg: float, roll_deg: float = 0.0) -> None:
        self._anim_timer.stop()
        self._yaw_deg = float(yaw_deg)
        self._pitch_deg = max(-89.5, min(89.5, float(pitch_deg)))
        self._roll_deg = float(roll_deg) % 360.0
        if self._roll_deg > 180.0:
            self._roll_deg -= 360.0
        self._viewcube.set_orientation(self._yaw_deg, self._pitch_deg, self._roll_deg)
        self.camera_changed.emit(self._yaw_deg, self._pitch_deg)
        self.update()

    def animate_to_view(
        self,
        yaw_deg: float,
        pitch_deg: float,
        reset_roll: bool = True,
        target_roll: float = 0.0,
    ) -> None:
        self._anim_timer.stop()
        t_pitch = max(-89.5, min(89.5, float(pitch_deg)))
        t_roll = 0.0 if reset_roll else float(target_roll)
        self._anim_start_angles = (self._yaw_deg, self._pitch_deg, self._roll_deg)
        self._anim_target_angles = (float(yaw_deg), t_pitch, t_roll)
        self._anim_step = 0
        self._anim_timer.start()

    def _step_camera_animation(self) -> None:
        self._anim_step += 1
        t = min(1.0, self._anim_step / float(self._anim_total_steps))
        ease = 1.0 - (1.0 - t) ** 3
        sy, sp, sr = self._anim_start_angles
        ty, tp, tr = self._anim_target_angles
        dy = _shortest_angle_delta(sy, ty)
        dr = _shortest_angle_delta(sr, tr)
        self._yaw_deg = sy + dy * ease
        self._pitch_deg = sp + (tp - sp) * ease
        self._roll_deg = sr + dr * ease
        self._viewcube.set_orientation(self._yaw_deg, self._pitch_deg, self._roll_deg)
        self.camera_changed.emit(self._yaw_deg, self._pitch_deg)
        self.update()
        if t >= 1.0:
            self._anim_timer.stop()

    def _on_viewcube_view_requested(self, yaw_deg: float, pitch_deg: float) -> None:
        self.animate_to_view(yaw_deg, pitch_deg, reset_roll=True)

    def _on_viewcube_roll_requested(self, delta_deg: float) -> None:
        if abs(self._pitch_deg) > 75.0:
            self.animate_to_view(self._yaw_deg + delta_deg, self._pitch_deg, reset_roll=False, target_roll=self._roll_deg)
        else:
            self.animate_to_view(self._yaw_deg, self._pitch_deg, reset_roll=False, target_roll=self._roll_deg + delta_deg)

    def _on_viewcube_orbit_drag(self, dx: float, dy: float) -> None:
        self._anim_timer.stop()
        self._yaw_deg -= dx * 0.55
        self._pitch_deg = max(-89.5, min(89.5, self._pitch_deg + dy * 0.55))
        self._viewcube.set_orientation(self._yaw_deg, self._pitch_deg, self._roll_deg)
        self.camera_changed.emit(self._yaw_deg, self._pitch_deg)
        self.update()

    # ------------------------------------------------------------------ Camera Math

    def _camera_vectors(self) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        dir_to_cam, forward, right, up = compute_camera_basis(
            self._yaw_deg, self._pitch_deg, self._roll_deg
        )
        eye = self._target + dir_to_cam * self._distance
        return eye, forward, right, up

    def _matrices(self) -> tuple[np.ndarray, np.ndarray]:
        aspect = max(1, self.width()) / max(1, self.height())
        near = max(0.2, self._distance * 0.01)
        far = max(2000.0, self._distance * 25.0)
        proj = _perspective_matrix(self._fov_deg, aspect, near, far)
        eye, _, _, up = self._camera_vectors()
        view = _look_at_matrix(eye, self._target, up)
        return proj, view

    def _screen_ray(self, pos: QPointF) -> tuple[np.ndarray, np.ndarray]:
        w = max(1.0, float(self.width()))
        h = max(1.0, float(self.height()))
        ndc_x = (2.0 * pos.x() / w) - 1.0
        ndc_y = 1.0 - (2.0 * pos.y() / h)

        proj, view = self._matrices()
        inv_vp = np.linalg.inv(proj @ view)
        p_near = inv_vp @ np.array([ndc_x, ndc_y, -1.0, 1.0], dtype=np.float64)
        p_far = inv_vp @ np.array([ndc_x, ndc_y, 1.0, 1.0], dtype=np.float64)
        p_near = p_near[:3] / p_near[3]
        p_far = p_far[:3] / p_far[3]
        direction = p_far - p_near
        direction /= max(float(np.linalg.norm(direction)), 1e-9)
        return p_near, direction

    def _project_point(self, world_pt: np.ndarray, mvp: np.ndarray) -> tuple[float, float, float] | None:
        clip = mvp @ np.array([world_pt[0], world_pt[1], world_pt[2], 1.0], dtype=np.float64)
        if abs(clip[3]) < 1e-9:
            return None
        ndc = clip[:3] / clip[3]
        if ndc[2] < -1.0 or ndc[2] > 1.0:
            return None
        sx = (ndc[0] * 0.5 + 0.5) * self.width()
        sy = (1.0 - (ndc[1] * 0.5 + 0.5)) * self.height()
        return (float(sx), float(sy), float(ndc[2]))

    # ------------------------------------------------------------------ OpenGL Rendering

    def _apply_gl_render_state(self) -> None:
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glDepthFunc(GL.GL_LESS)
        GL.glDepthMask(GL.GL_TRUE)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFuncSeparate(
            GL.GL_SRC_ALPHA,
            GL.GL_ONE_MINUS_SRC_ALPHA,
            GL.GL_ZERO,
            GL.GL_ONE,
        )
        GL.glEnable(GL.GL_LINE_SMOOTH)
        GL.glHint(GL.GL_LINE_SMOOTH_HINT, GL.GL_NICEST)
        GL.glEnable(GL.GL_NORMALIZE)
        GL.glEnable(GL.GL_COLOR_MATERIAL)
        GL.glColorMaterial(GL.GL_FRONT_AND_BACK, GL.GL_AMBIENT_AND_DIFFUSE)
        GL.glLightModeli(GL.GL_LIGHT_MODEL_TWO_SIDE, GL.GL_TRUE)
        GL.glLightModelfv(GL.GL_LIGHT_MODEL_AMBIENT, (0.16, 0.17, 0.19, 1.0))

        GL.glEnable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_LIGHT0)
        GL.glEnable(GL.GL_LIGHT1)

        GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, (0.22, 0.23, 0.25, 1.0))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, (0.64, 0.66, 0.70, 1.0))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_SPECULAR, (0.28, 0.30, 0.34, 1.0))
        GL.glLightfv(GL.GL_LIGHT1, GL.GL_AMBIENT, (0.0, 0.0, 0.0, 1.0))
        GL.glLightfv(GL.GL_LIGHT1, GL.GL_DIFFUSE, (0.28, 0.32, 0.38, 1.0))
        GL.glLightfv(GL.GL_LIGHT1, GL.GL_SPECULAR, (0.08, 0.10, 0.12, 1.0))

    def _compile_shaders(self) -> None:
        vsrc = """
        #version 120
        varying vec3 vNormalEye;
        varying vec3 vWorldNormal;
        varying vec3 vViewPos;
        varying vec3 vWorldPos;
        void main() {
            vWorldPos = gl_Vertex.xyz;
            vWorldNormal = normalize(gl_Normal);
            vec4 viewPos = gl_ModelViewMatrix * gl_Vertex;
            vViewPos = viewPos.xyz;
            vNormalEye = normalize(gl_NormalMatrix * gl_Normal);
            gl_ClipVertex = viewPos;
            gl_Position = gl_ModelViewProjectionMatrix * gl_Vertex;
        }
        """
        fsrc = """
        #version 120
        varying vec3 vNormalEye;
        varying vec3 vWorldNormal;
        varying vec3 vViewPos;
        varying vec3 vWorldPos;
        uniform vec3 uBaseColor;
        uniform vec3 uSpecColor;
        uniform float uShininess;
        uniform float uMetallic;
        uniform int uMode;
        void main() {
            vec3 N = normalize(gl_FrontFacing ? vNormalEye : -vNormalEye);
            vec3 V = normalize(-vViewPos);
            if (uMode == 1) {
                // Zebra Stripes reflection analysis
                vec3 R = reflect(-V, N);
                float band = sin((R.y * 14.0 + R.x * 8.0) * 3.14159265);
                float stripe = smoothstep(-0.12, 0.12, band);
                vec3 col = mix(vec3(0.08, 0.10, 0.13), vec3(0.96, 0.98, 1.0), stripe);
                float ndv = clamp(abs(dot(N, V)), 0.0, 1.0);
                col *= 0.72 + 0.28 * ndv;
                gl_FragColor = vec4(col, 1.0);
                return;
            }
            if (uMode == 2) {
                // Draft Angle analysis relative to +Z pull direction
                float nz = clamp(vWorldNormal.z, -1.0, 1.0);
                float abs_nz = abs(nz);
                vec3 draftCol;
                if (nz < -0.04) {
                    draftCol = mix(vec3(0.88, 0.24, 0.22), vec3(0.45, 0.25, 0.85), clamp(-nz, 0.0, 1.0));
                } else if (abs_nz < 0.04) {
                    draftCol = vec3(0.95, 0.74, 0.14); // near-vertical 0 deg draft warning
                } else {
                    draftCol = mix(vec3(0.18, 0.78, 0.42), vec3(0.06, 0.62, 0.88), abs_nz);
                }
                float ndl = 0.55 + 0.45 * abs(dot(N, normalize(vec3(0.4, 0.6, 0.7))));
                gl_FragColor = vec4(draftCol * ndl, 1.0);
                return;
            }
            if (uMode == 3) {
                // Curvature & slope intensity heat shader
                float slope = 1.0 - clamp(abs(vWorldNormal.z), 0.0, 1.0);
                float fres = pow(1.0 - clamp(abs(dot(N, V)), 0.0, 1.0), 1.4);
                float heat = clamp(slope * 0.65 + fres * 0.55, 0.0, 1.0);
                vec3 cold = vec3(0.08, 0.58, 0.90);
                vec3 mid = vec3(0.16, 0.82, 0.48);
                vec3 hot = vec3(0.96, 0.36, 0.14);
                vec3 col = heat < 0.5 ? mix(cold, mid, heat * 2.0) : mix(mid, hot, (heat - 0.5) * 2.0);
                gl_FragColor = vec4(col, 1.0);
                return;
            }
            // Mode 0: Heavy Studio PBR-Lite Three-Point CAD Shading
            vec3 L1 = normalize(vec3(0.42, 0.68, 0.60));
            vec3 L2 = normalize(vec3(-0.72, -0.18, 0.42));
            vec3 H1 = normalize(L1 + V);
            vec3 H2 = normalize(L2 + V);
            float d1 = max(dot(N, L1), 0.0);
            float d2 = max(dot(N, L2), 0.0);
            float specPow = max(8.0, uShininess);
            float s1 = pow(max(dot(N, H1), 0.0), specPow);
            float s2 = pow(max(dot(N, H2), 0.0), specPow * 0.7) * 0.45;
            float fresnel = pow(1.0 - max(dot(N, V), 0.0), 3.0);
            vec3 ambient = uBaseColor * (0.28 + 0.10 * clamp(vWorldNormal.z * 0.5 + 0.5, 0.0, 1.0));
            vec3 diff = uBaseColor * (d1 * 0.62 + d2 * 0.28);
            vec3 spec = mix(uSpecColor, uBaseColor, uMetallic * 0.65) * (s1 * 0.85 + s2);
            vec3 rim = mix(vec3(0.85, 0.92, 1.0), uBaseColor, 0.4) * fresnel * (0.14 + 0.14 * uMetallic);
            vec3 color = clamp(ambient + diff + spec + rim, 0.0, 1.0);
            gl_FragColor = vec4(color, 1.0);
        }
        """
        try:
            vs = gl_shaders.compileShader(vsrc, GL.GL_VERTEX_SHADER)
            fs = gl_shaders.compileShader(fsrc, GL.GL_FRAGMENT_SHADER)
            self._gl_shader_prog = int(gl_shaders.compileProgram(vs, fs))
        except Exception:
            self._gl_shader_prog = None

    def _free_gpu_vbos(self) -> None:
        bufs: list[int] = []
        for _fi, vv, vn, ei, _cnt in self._face_vbos:
            bufs.extend((vv, vn, ei))
        for _ei, ve, _cnt in self._edge_vbos:
            bufs.append(ve)
        if self._batched_edge_vbo:
            bufs.append(self._batched_edge_vbo)
        if bufs:
            try:
                GL.glDeleteBuffers(len(bufs), bufs)
            except Exception:
                pass
        self._face_vbos.clear()
        self._edge_vbos.clear()
        self._batched_edge_vbo = 0
        self._batched_edge_vert_count = 0

    def _sync_gpu_vbos(self) -> None:
        if not self._vbo_dirty:
            return
        self._free_gpu_vbos()
        self._vbo_dirty = False
        try:
            for face in self._scene.faces:
                if face.vertices.size == 0 or face.indices.size == 0:
                    continue
                v_arr = np.ascontiguousarray(face.vertices, dtype=np.float32)
                n_arr = np.ascontiguousarray(face.normals, dtype=np.float32)
                i_arr = np.ascontiguousarray(face.indices, dtype=np.uint32)
                vv, vn, ei = GL.glGenBuffers(3)
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, int(vv))
                GL.glBufferData(GL.GL_ARRAY_BUFFER, v_arr.nbytes, v_arr, GL.GL_STATIC_DRAW)
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, int(vn))
                GL.glBufferData(GL.GL_ARRAY_BUFFER, n_arr.nbytes, n_arr, GL.GL_STATIC_DRAW)
                GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, int(ei))
                GL.glBufferData(GL.GL_ELEMENT_ARRAY_BUFFER, i_arr.nbytes, i_arr, GL.GL_STATIC_DRAW)
                self._face_vbos.append((face.face_index, int(vv), int(vn), int(ei), int(i_arr.size)))

            seg_chunks: list[np.ndarray] = []
            for edge in self._scene.edges:
                pts = np.ascontiguousarray(edge.points, dtype=np.float32)
                if len(pts) < 2:
                    continue
                ve = int(GL.glGenBuffers(1))
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, ve)
                GL.glBufferData(GL.GL_ARRAY_BUFFER, pts.nbytes, pts, GL.GL_STATIC_DRAW)
                self._edge_vbos.append((edge.edge_index, ve, len(pts)))
                # Pair segments into flat GL_LINES buffer for 1-call GPU rendering
                if len(pts) == 2:
                    seg_chunks.append(pts)
                else:
                    pairs = np.empty((2 * (len(pts) - 1), 3), dtype=np.float32)
                    pairs[0::2] = pts[:-1]
                    pairs[1::2] = pts[1:]
                    seg_chunks.append(pairs)

            if seg_chunks:
                all_segs = np.ascontiguousarray(np.vstack(seg_chunks), dtype=np.float32)
                bve = int(GL.glGenBuffers(1))
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, bve)
                GL.glBufferData(GL.GL_ARRAY_BUFFER, all_segs.nbytes, all_segs, GL.GL_STATIC_DRAW)
                self._batched_edge_vbo = bve
                self._batched_edge_vert_count = len(all_segs)
        except Exception:
            self._free_gpu_vbos()
        finally:
            try:
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, 0)
            except Exception:
                pass

    def initializeGL(self) -> None:
        self._apply_gl_render_state()
        try:
            v = GL.glGetString(GL.GL_VENDOR)
            r = GL.glGetString(GL.GL_RENDERER)
            ver = GL.glGetString(GL.GL_VERSION)
            self._gl_vendor = v.decode("utf-8", errors="ignore") if isinstance(v, bytes) else str(v or "Unknown")
            self._gl_renderer = r.decode("utf-8", errors="ignore") if isinstance(r, bytes) else str(r or "Unknown")
            self._gl_version = ver.decode("utf-8", errors="ignore") if isinstance(ver, bytes) else str(ver or "Unknown")
        except Exception:
            pass
        self._compile_shaders()

    def paintGL(self) -> None:
        proj, view = self._matrices()

        self._apply_gl_render_state()
        self._sync_gpu_vbos()
        if self._studio_theme == "light":
            GL.glClearColor(1.0, 1.0, 1.0, 1.0)
        else:
            GL.glClearColor(0.10, 0.12, 0.15, 1.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        self._draw_studio_background()

        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadMatrixd(proj.T)
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadMatrixd(view.T)

        # Balanced key + fill studio lights aligned with camera
        eye, _, right, up = self._camera_vectors()
        key_dir = (eye - self._target) + right * self._distance * 0.45 + up * self._distance * 0.65
        fill_dir = (self._target - eye) - right * self._distance * 0.60 + up * self._distance * 0.15
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_POSITION, (float(key_dir[0]), float(key_dir[1]), float(key_dir[2]), 0.0))
        GL.glLightfv(GL.GL_LIGHT1, GL.GL_POSITION, (float(fill_dir[0]), float(fill_dir[1]), float(fill_dir[2]), 0.0))
        sr, sg, sb = self._material_specular
        GL.glMaterialfv(GL.GL_FRONT_AND_BACK, GL.GL_SPECULAR, (sr, sg, sb, 1.0))
        GL.glMaterialf(GL.GL_FRONT_AND_BACK, GL.GL_SHININESS, self._material_shininess)

        if self._show_grid:
            self._draw_ground_grid()
        if self._show_body and self._scene.stats is not None:
            self._draw_ground_shadow()
        if self._show_origin_planes or self._pick_mode == "pick_plane":
            self._draw_origin_planes()
        if self._construction_planes:
            self._draw_construction_planes()
        if self._show_body:
            if self._section_enabled:
                eq = {
                    "Z": (0.0, 0.0, -1.0, float(self._section_offset)),
                    "X": (-1.0, 0.0, 0.0, float(self._section_offset)),
                    "Y": (0.0, -1.0, 0.0, float(self._section_offset)),
                }.get(self._section_axis, (0.0, 0.0, -1.0, float(self._section_offset)))
                GL.glEnable(GL.GL_CLIP_PLANE0)
                GL.glClipPlane(GL.GL_CLIP_PLANE0, eq)
            self._draw_body_with_style()
            if self._section_enabled:
                GL.glDisable(GL.GL_CLIP_PLANE0)
                self._draw_section_plane_quad()
        if self._preview_scene is not None:
            self._draw_preview_mesh()
        if self._show_sketches:
            self._draw_sketch_previews()
        if self._pick_mode == "sketch" and self._active_sketch_id is not None:
            self._draw_active_sketch_overlay()
        if self._measure_overlay is not None:
            self._draw_measure_overlay_3d()

    def _draw_studio_background(self) -> None:
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_BLEND)
        GL.glDepthMask(GL.GL_FALSE)

        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadIdentity()
        GL.glOrtho(-1.0, 1.0, -1.0, 1.0, -1.0, 1.0)
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()

        if self._studio_theme == "light":
            # Crisp Fusion / macOS Light Studio canvas (#FFFFFF -> #FAFBFD)
            top = (1.0, 1.0, 1.0, 1.0)
            bot = (0.980, 0.984, 0.992, 1.0)
        else:
            # Windows 11 Fluent Dark Studio gradient (#1F242D -> #13161C)
            top = (0.122, 0.141, 0.176, 1.0)
            bot = (0.075, 0.086, 0.110, 1.0)

        GL.glBegin(GL.GL_QUADS)
        GL.glColor4f(*bot)
        GL.glVertex2f(-1.0, -1.0)
        GL.glVertex2f(1.0, -1.0)
        GL.glColor4f(*top)
        GL.glVertex2f(1.0, 1.0)
        GL.glVertex2f(-1.0, 1.0)
        GL.glEnd()

        GL.glDepthMask(GL.GL_TRUE)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_BLEND)

    def _draw_ground_grid(self) -> None:
        GL.glDisable(GL.GL_LIGHTING)
        is_light = self._studio_theme == "light"
        extent = 120
        if self._scene.stats is not None:
            bmin = np.array(self._scene.stats.bbox_min, dtype=np.float64)
            bmax = np.array(self._scene.stats.bbox_max, dtype=np.float64)
            max_span = max(float(np.max(np.abs(bmin[:2]))), float(np.max(np.abs(bmax[:2]))))
            extent = max(120, int(math.ceil((max_span + 40.0) / 50.0)) * 50)
        step = 10 if extent <= 250 else 25

        GL.glLineWidth(1.0)
        GL.glBegin(GL.GL_LINES)
        for i in range(-extent, extent + 1, step):
            if i == 0:
                continue
            is_major = (i % 50) == 0
            if is_light:
                # Fine Fusion white-canvas grid (#D1D5DC major, #EBEEF2 minor)
                if is_major:
                    GL.glColor4f(0.76, 0.79, 0.84, 0.85)
                else:
                    GL.glColor4f(0.89, 0.91, 0.94, 0.72)
            else:
                if is_major:
                    GL.glColor4f(0.42, 0.48, 0.58, 0.44)
                else:
                    GL.glColor4f(0.30, 0.35, 0.45, 0.22)
            GL.glVertex3f(float(i), float(-extent), 0.0)
            GL.glVertex3f(float(i), float(extent), 0.0)
            GL.glVertex3f(float(-extent), float(i), 0.0)
            GL.glVertex3f(float(extent), float(i), 0.0)
        GL.glEnd()

        # Subtle full-span X (red) and Y (blue/green) ground axes + small origin ring
        GL.glLineWidth(1.25)
        GL.glBegin(GL.GL_LINES)
        if is_light:
            GL.glColor4f(0.84, 0.28, 0.28, 0.58)
        else:
            GL.glColor4f(0.88, 0.36, 0.36, 0.65)
        GL.glVertex3f(float(-extent), 0.0, 0.0)
        GL.glVertex3f(float(extent), 0.0, 0.0)
        if is_light:
            GL.glColor4f(0.24, 0.40, 0.86, 0.58)
        else:
            GL.glColor4f(0.32, 0.62, 0.96, 0.65)
        GL.glVertex3f(0.0, float(-extent), 0.0)
        GL.glVertex3f(0.0, float(extent), 0.0)
        GL.glEnd()

        # Crisp short +X / +Y / +Z origin triad stubs and small center ring
        GL.glLineWidth(1.8)
        GL.glBegin(GL.GL_LINES)
        GL.glColor4f(0.84, 0.24, 0.24, 0.85)
        GL.glVertex3f(0.0, 0.0, 0.0)
        GL.glVertex3f(22.0, 0.0, 0.0)
        GL.glColor4f(0.18, 0.68, 0.34, 0.85)
        GL.glVertex3f(0.0, 0.0, 0.0)
        GL.glVertex3f(0.0, 22.0, 0.0)
        GL.glColor4f(0.06, 0.52, 0.88, 0.85)
        GL.glVertex3f(0.0, 0.0, 0.0)
        GL.glVertex3f(0.0, 0.0, 22.0)
        GL.glEnd()

        GL.glLineWidth(1.3)
        GL.glBegin(GL.GL_LINE_LOOP)
        GL.glColor4f(0.32, 0.46, 0.72, 0.68) if is_light else GL.glColor4f(0.56, 0.72, 0.92, 0.72)
        for seg in range(18):
            ang = 2.0 * math.pi * seg / 18.0
            GL.glVertex3f(2.2 * math.cos(ang), 2.2 * math.sin(ang), 0.02)
        GL.glEnd()

        # Subtle Fusion bounded grid perimeter border
        GL.glLineWidth(1.0)
        GL.glBegin(GL.GL_LINE_LOOP)
        if is_light:
            GL.glColor4f(0.56, 0.60, 0.68, 0.70)
        else:
            GL.glColor4f(0.45, 0.50, 0.60, 0.50)
        GL.glVertex3f(float(-extent), float(-extent), 0.0)
        GL.glVertex3f(float(extent), float(-extent), 0.0)
        GL.glVertex3f(float(extent), float(extent), 0.0)
        GL.glVertex3f(float(-extent), float(extent), 0.0)
        GL.glEnd()

    def _origin_plane_quads(self) -> list[tuple[str, list[tuple[float, float, float]], tuple[float, float, float]]]:
        s = 54.0 if self._pick_mode == "pick_plane" else 30.0
        return [
            ("XY", [(-s, -s, 0.0), (s, -s, 0.0), (s, s, 0.0), (-s, s, 0.0)], (0.06, 0.58, 0.88)),
            ("XZ", [(-s, 0.0, -s), (s, 0.0, -s), (s, 0.0, s), (-s, 0.0, s)], (0.16, 0.72, 0.38)),
            ("YZ", [(0.0, -s, -s), (0.0, s, -s), (0.0, s, s), (0.0, -s, s)], (0.88, 0.32, 0.28)),
        ]

    def _draw_origin_planes(self) -> None:
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDepthMask(GL.GL_FALSE)
        base_alpha = 0.18 if self._pick_mode == "pick_plane" else 0.08
        for name, quad, color in self._origin_plane_quads():
            is_hov = self._hover_origin_plane == name
            alpha = 0.34 if is_hov else base_alpha
            GL.glColor4f(color[0], color[1], color[2], alpha)
            GL.glBegin(GL.GL_QUADS)
            for vx, vy, vz in quad:
                GL.glVertex3f(vx, vy, vz)
            GL.glEnd()
            GL.glLineWidth(1.8 if is_hov else 1.0)
            GL.glColor4f(color[0], color[1], color[2], min(1.0, alpha + 0.45))
            GL.glBegin(GL.GL_LINE_LOOP)
            for vx, vy, vz in quad:
                GL.glVertex3f(vx, vy, vz)
            GL.glEnd()
        GL.glDepthMask(GL.GL_TRUE)

    def _construction_plane_quad(self, p: _ConstructionPlaneRender) -> list[np.ndarray]:
        s = p.half_size
        return [
            p.origin - p.x_dir * s - p.y_dir * s,
            p.origin + p.x_dir * s - p.y_dir * s,
            p.origin + p.x_dir * s + p.y_dir * s,
            p.origin - p.x_dir * s + p.y_dir * s,
        ]

    def _draw_construction_planes(self) -> None:
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDepthMask(GL.GL_FALSE)
        for plane in self._construction_planes:
            if not plane.visible and self._pick_mode != "pick_plane":
                continue
            quad = self._construction_plane_quad(plane)
            is_hov = self._hover_construction_plane_id == plane.feature_id
            alpha = 0.32 if is_hov else (0.20 if self._pick_mode == "pick_plane" else 0.13)
            GL.glColor4f(0.94, 0.62, 0.12, alpha)
            GL.glBegin(GL.GL_QUADS)
            for pt in quad:
                GL.glVertex3f(float(pt[0]), float(pt[1]), float(pt[2]))
            GL.glEnd()

            GL.glLineWidth(2.0 if is_hov else 1.3)
            GL.glColor4f(0.85, 0.48, 0.05, 0.90 if is_hov else 0.72)
            GL.glBegin(GL.GL_LINE_LOOP)
            for pt in quad:
                GL.glVertex3f(float(pt[0]), float(pt[1]), float(pt[2]))
            GL.glEnd()

            # Subtle diagonal cross-tick in center of construction plane
            GL.glLineWidth(1.0)
            GL.glColor4f(0.85, 0.48, 0.05, 0.42)
            GL.glBegin(GL.GL_LINES)
            for d in (plane.x_dir * 6.0, plane.y_dir * 6.0):
                a = plane.origin - d
                b = plane.origin + d
                GL.glVertex3f(float(a[0]), float(a[1]), float(a[2]))
                GL.glVertex3f(float(b[0]), float(b[1]), float(b[2]))
            GL.glEnd()
        GL.glDepthMask(GL.GL_TRUE)

    def _draw_ground_shadow(self) -> None:
        stats = self._scene.stats
        if stats is None:
            return
        bmin, bmax = stats.bbox_min, stats.bbox_max
        cx = 0.5 * (bmin[0] + bmax[0])
        cy = 0.5 * (bmin[1] + bmax[1])
        rx = max(8.0, 0.65 * (bmax[0] - bmin[0]))
        ry = max(8.0, 0.65 * (bmax[1] - bmin[1]))
        z_floor = min(0.02, float(bmin[2]) - 0.06)
        alpha = 0.14 if self._studio_theme == "light" else 0.28

        GL.glDisable(GL.GL_LIGHTING)
        GL.glDepthMask(GL.GL_FALSE)
        GL.glBegin(GL.GL_TRIANGLE_FAN)
        GL.glColor4f(0.02, 0.04, 0.08, alpha)
        GL.glVertex3f(float(cx), float(cy), float(z_floor))
        GL.glColor4f(0.02, 0.04, 0.08, 0.0)
        for i in range(29):
            ang = i * math.tau / 28.0
            GL.glVertex3f(float(cx + rx * math.cos(ang)), float(cy + ry * math.sin(ang)), float(z_floor))
        GL.glEnd()
        GL.glDepthMask(GL.GL_TRUE)

    def _draw_section_plane_quad(self) -> None:
        stats = self._scene.stats
        span = 60.0
        cx = cy = cz = 0.0
        if stats is not None:
            bmin, bmax = stats.bbox_min, stats.bbox_max
            span = max(35.0, max(bmax[0] - bmin[0], bmax[1] - bmin[1], bmax[2] - bmin[2]) * 0.72)
            cx = 0.5 * (bmin[0] + bmax[0])
            cy = 0.5 * (bmin[1] + bmax[1])
            cz = 0.5 * (bmin[2] + bmax[2])
        off = float(self._section_offset)
        if self._section_axis == "X":
            quad = [(off, cy - span, cz - span), (off, cy + span, cz - span), (off, cy + span, cz + span), (off, cy - span, cz + span)]
        elif self._section_axis == "Y":
            quad = [(cx - span, off, cz - span), (cx + span, off, cz - span), (cx + span, off, cz + span), (cx - span, off, cz + span)]
        else:
            quad = [(cx - span, cy - span, off), (cx + span, cy - span, off), (cx + span, cy + span, off), (cx - span, cy + span, off)]

        GL.glDisable(GL.GL_LIGHTING)
        GL.glDepthMask(GL.GL_FALSE)
        GL.glColor4f(0.04, 0.62, 0.90, 0.16)
        GL.glBegin(GL.GL_QUADS)
        for qx, qy, qz in quad:
            GL.glVertex3f(float(qx), float(qy), float(qz))
        GL.glEnd()
        GL.glLineWidth(1.8)
        GL.glColor4f(0.02, 0.62, 0.90, 0.88)
        GL.glBegin(GL.GL_LINE_LOOP)
        for qx, qy, qz in quad:
            GL.glVertex3f(float(qx), float(qy), float(qz))
        GL.glEnd()
        GL.glDepthMask(GL.GL_TRUE)

    def _draw_body_with_style(self) -> None:
        style = self._visual_style
        if style == "shaded":
            self._draw_faces(shader_mode=0)
            self._draw_edges(selected_only=True)
            return
        if style == "wireframe":
            self._draw_edges(wireframe_mode=True)
            return
        if style == "hidden_edges":
            self._draw_faces(shader_mode=0)
            self._draw_edges()
            self._draw_hidden_edges()
            return
        if style == "zebra":
            self._draw_faces(shader_mode=1)
            self._draw_edges(selected_only=True)
            return
        if style == "draft":
            self._draw_faces(shader_mode=2)
            self._draw_edges()
            return
        if style == "curvature":
            self._draw_faces(shader_mode=3)
            self._draw_edges(selected_only=True)
            return
        # "shaded_edges" or "section_analysis"
        self._draw_faces(shader_mode=0)
        self._draw_edges()

    def _draw_faces(self, shader_mode: int = 0) -> None:
        if not self._scene.faces:
            return
        GL.glEnable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glPolygonOffset(1.5, 2.0)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)

        prog = self._gl_shader_prog
        if prog is not None:
            GL.glUseProgram(prog)
            u_base = GL.glGetUniformLocation(prog, "uBaseColor")
            u_spec = GL.glGetUniformLocation(prog, "uSpecColor")
            u_shine = GL.glGetUniformLocation(prog, "uShininess")
            u_met = GL.glGetUniformLocation(prog, "uMetallic")
            u_mode = GL.glGetUniformLocation(prog, "uMode")
            GL.glUniform3f(u_spec, *self._material_specular)
            GL.glUniform1f(u_shine, self._material_shininess)
            GL.glUniform1f(u_met, self._material_metallic)
            GL.glUniform1i(u_mode, int(shader_mode))

        mr, mg, mb = self._material_rgb
        if self._face_vbos:
            for face_idx, vv, vn, ei, cnt in self._face_vbos:
                if face_idx == self._selected_face_idx:
                    col = (0.06, 0.59, 0.85)
                elif face_idx == self._hover_face_idx:
                    col = (0.24, 0.72, 0.94)
                else:
                    col = (mr, mg, mb)
                if prog is not None:
                    GL.glUniform3f(u_base, *col)
                else:
                    GL.glColor4f(col[0], col[1], col[2], 1.0)
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vv)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, None)
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vn)
                GL.glNormalPointer(GL.GL_FLOAT, 0, None)
                GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, ei)
                GL.glDrawElements(GL.GL_TRIANGLES, cnt, GL.GL_UNSIGNED_INT, None)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, 0)
        else:
            for face in self._scene.faces:
                if face.face_index == self._selected_face_idx:
                    col = (0.06, 0.59, 0.85)
                elif face.face_index == self._hover_face_idx:
                    col = (0.24, 0.72, 0.94)
                else:
                    col = (mr, mg, mb)
                if prog is not None:
                    GL.glUniform3f(u_base, *col)
                else:
                    GL.glColor4f(col[0], col[1], col[2], 1.0)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, face.vertices)
                GL.glNormalPointer(GL.GL_FLOAT, 0, face.normals)
                GL.glDrawElements(GL.GL_TRIANGLES, face.indices.size, GL.GL_UNSIGNED_INT, face.indices)

        if prog is not None:
            GL.glUseProgram(0)
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)

    def _draw_edges(self, selected_only: bool = False, wireframe_mode: bool = False) -> None:
        if not self._scene.edges:
            return
        GL.glDisable(GL.GL_LIGHTING)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDepthFunc(GL.GL_LEQUAL)
        default_col = (0.145, 0.165, 0.196, 0.94) if self._studio_theme == "light" else (0.10, 0.12, 0.16, 0.94)
        if wireframe_mode:
            default_col = (0.15, 0.18, 0.23, 0.96) if self._studio_theme == "light" else (0.78, 0.84, 0.92, 0.92)

        if not selected_only and self._batched_edge_vbo and self._batched_edge_vert_count > 0:
            GL.glLineWidth(1.45 if wireframe_mode else 1.30)
            GL.glColor4f(*default_col)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._batched_edge_vbo)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, None)
            GL.glDrawArrays(GL.GL_LINES, 0, self._batched_edge_vert_count)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            # Overlay hovered/selected edges crisply on top
            for edge in self._scene.edges:
                is_sel = edge.edge_index in self._selected_edge_indices
                is_hov = edge.edge_index == self._hover_edge_idx
                if not (is_sel or is_hov):
                    continue
                GL.glLineWidth(3.2 if is_sel else 2.8)
                GL.glColor4f(*(0.98, 0.54, 0.10, 1.0) if is_sel else (0.02, 0.62, 0.94, 1.0))
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, edge.points)
                GL.glDrawArrays(GL.GL_LINE_STRIP, 0, len(edge.points))
        else:
            for edge in self._scene.edges:
                is_sel = edge.edge_index in self._selected_edge_indices
                is_hov = edge.edge_index == self._hover_edge_idx
                if selected_only and not (is_sel or is_hov):
                    continue
                if is_sel:
                    GL.glLineWidth(3.2)
                    GL.glColor4f(0.98, 0.54, 0.10, 1.0)
                elif is_hov:
                    GL.glLineWidth(2.8)
                    GL.glColor4f(0.02, 0.62, 0.94, 1.0)
                else:
                    GL.glLineWidth(1.5 if wireframe_mode else 1.35)
                    GL.glColor4f(*default_col)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, edge.points)
                GL.glDrawArrays(GL.GL_LINE_STRIP, 0, len(edge.points))
        GL.glDepthFunc(GL.GL_LESS)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)

    def _draw_hidden_edges(self) -> None:
        if not self._scene.edges:
            return
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDepthMask(GL.GL_FALSE)
        GL.glDepthFunc(GL.GL_GREATER)
        GL.glEnable(GL.GL_LINE_STIPPLE)
        GL.glLineStipple(2, 0xAAAA)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)

        col = (0.20, 0.24, 0.30, 0.34) if self._studio_theme == "light" else (0.68, 0.74, 0.84, 0.34)
        GL.glLineWidth(1.1)
        GL.glColor4f(*col)
        for edge in self._scene.edges:
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, edge.points)
            GL.glDrawArrays(GL.GL_LINE_STRIP, 0, len(edge.points))

        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisable(GL.GL_LINE_STIPPLE)
        GL.glDepthFunc(GL.GL_LESS)
        GL.glDepthMask(GL.GL_TRUE)

    def _draw_preview_mesh(self) -> None:
        scene = self._preview_scene
        if scene is None:
            return
        op = self._preview_operation.lower()
        if op in ("join", "new_body", "add"):
            face_rgba = (0.14, 0.78, 0.40, 0.42)
            edge_rgba = (0.05, 0.56, 0.24, 0.92)
        elif op in ("cut", "hole", "shell"):
            face_rgba = (0.92, 0.22, 0.22, 0.44)
            edge_rgba = (0.78, 0.12, 0.12, 0.92)
        elif op == "intersect":
            face_rgba = (0.04, 0.58, 0.92, 0.44)
            edge_rgba = (0.02, 0.42, 0.78, 0.92)
        else:
            face_rgba = (0.95, 0.62, 0.14, 0.42)
            edge_rgba = (0.80, 0.45, 0.04, 0.90)

        GL.glDepthMask(GL.GL_FALSE)
        if scene.faces:
            GL.glEnable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(-1.0, -1.0)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
            GL.glColor4f(*face_rgba)
            for face in scene.faces:
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, face.vertices)
                GL.glNormalPointer(GL.GL_FLOAT, 0, face.normals)
                GL.glDrawElements(GL.GL_TRIANGLES, face.indices.size, GL.GL_UNSIGNED_INT, face.indices)
            GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)

        if scene.edges:
            GL.glDisable(GL.GL_LIGHTING)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glLineWidth(1.6)
            GL.glColor4f(*edge_rgba)
            for edge in scene.edges:
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, edge.points)
                GL.glDrawArrays(GL.GL_LINE_STRIP, 0, len(edge.points))
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDepthMask(GL.GL_TRUE)

    def _draw_sketch_previews(self) -> None:
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDepthFunc(GL.GL_LEQUAL)
        for fid, preview in self._sketch_previews.items():
            is_active = fid == self._active_sketch_id
            GL.glLineWidth(2.3 if is_active else 1.5)
            z_bias = np.array(preview.plane_z, dtype=np.float32) * 0.04
            for pts, role in preview.polylines:
                if len(pts) < 2:
                    continue
                if role == "construction":
                    GL.glColor4f(0.92, 0.56, 0.10, 0.92)
                elif role == "cutout":
                    GL.glColor4f(0.88, 0.24, 0.24, 0.95)
                elif is_active:
                    GL.glColor4f(0.02, 0.58, 0.88, 1.0) if self._studio_theme == "light" else GL.glColor4f(0.22, 0.84, 1.0, 1.0)
                else:
                    GL.glColor4f(0.10, 0.48, 0.78, 0.78) if self._studio_theme == "light" else GL.glColor4f(0.30, 0.65, 0.92, 0.72)
                GL.glBegin(GL.GL_LINE_STRIP)
                for p in pts:
                    GL.glVertex3f(float(p[0] + z_bias[0]), float(p[1] + z_bias[1]), float(p[2] + z_bias[2]))
                GL.glEnd()
        GL.glDepthFunc(GL.GL_LESS)

    def _sketch_to_world(self, u: float, v: float, bias: float = 0.06) -> np.ndarray:
        return self._sketch_origin + self._sketch_x * u + self._sketch_y * v + self._sketch_z * bias

    def _draw_active_sketch_overlay(self) -> None:
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDepthFunc(GL.GL_LEQUAL)
        grid_extent = 75
        step = max(5, int(round(self._snap_step))) if self._snap_step >= 1 else 5
        GL.glLineWidth(1.0)
        GL.glBegin(GL.GL_LINES)
        for g in range(-grid_extent, grid_extent + 1, step):
            if g == 0:
                GL.glColor4f(0.04, 0.56, 0.88, 0.45)
            else:
                GL.glColor4f(0.18, 0.55, 0.86, 0.16 if self._studio_theme == "light" else 0.12)
            p1 = self._sketch_to_world(float(g), float(-grid_extent), bias=0.02)
            p2 = self._sketch_to_world(float(g), float(grid_extent), bias=0.02)
            GL.glVertex3f(float(p1[0]), float(p1[1]), float(p1[2]))
            GL.glVertex3f(float(p2[0]), float(p2[1]), float(p2[2]))
            p3 = self._sketch_to_world(float(-grid_extent), float(g), bias=0.02)
            p4 = self._sketch_to_world(float(grid_extent), float(g), bias=0.02)
            GL.glVertex3f(float(p3[0]), float(p3[1]), float(p3[2]))
            GL.glVertex3f(float(p4[0]), float(p4[1]), float(p4[2]))
        GL.glEnd()

        # Draw rubberband preview when drawing (visible above & through solid faces)
        preview_pts = self._build_live_preview_2d()
        if len(preview_pts) >= 2:
            GL.glLineWidth(2.6)
            GL.glColor4f(0.95, 0.58, 0.08, 1.0) if self._studio_theme == "light" else GL.glColor4f(0.98, 0.80, 0.24, 1.0)
            GL.glBegin(GL.GL_LINE_STRIP)
            for u, v in preview_pts:
                wp = self._sketch_to_world(u, v)
                GL.glVertex3f(float(wp[0]), float(wp[1]), float(wp[2]))
            GL.glEnd()

            # Translucent X-ray pass so sketch shapes under a body face stay visible
            GL.glDepthMask(GL.GL_FALSE)
            GL.glDepthFunc(GL.GL_GREATER)
            GL.glLineWidth(2.0)
            GL.glColor4f(0.95, 0.58, 0.08, 0.55) if self._studio_theme == "light" else GL.glColor4f(0.98, 0.80, 0.24, 0.55)
            GL.glBegin(GL.GL_LINE_STRIP)
            for u, v in preview_pts:
                wp = self._sketch_to_world(u, v)
                GL.glVertex3f(float(wp[0]), float(wp[1]), float(wp[2]))
            GL.glEnd()
            GL.glDepthFunc(GL.GL_LEQUAL)
            GL.glDepthMask(GL.GL_TRUE)

        # Centerline / radius guide for center-based tools
        if self._drag_start_2d is not None and self._sketch_tool in ("rect_center", "circle", "slot", "ngon"):
            p_end = self._effective_end_point_2d()
            if p_end is not None:
                GL.glEnable(GL.GL_LINE_STIPPLE)
                GL.glLineStipple(2, 0xCCCC)
                GL.glLineWidth(1.2)
                GL.glColor4f(0.06, 0.58, 0.88, 0.85)
                wa = self._sketch_to_world(*self._drag_start_2d)
                wb = self._sketch_to_world(*p_end)
                GL.glBegin(GL.GL_LINES)
                GL.glVertex3f(float(wa[0]), float(wa[1]), float(wa[2]))
                GL.glVertex3f(float(wb[0]), float(wb[1]), float(wb[2]))
                GL.glEnd()
                GL.glDisable(GL.GL_LINE_STIPPLE)

        # Draw cursor dot on sketch plane
        if self._cursor_sketch_2d is not None:
            wp = self._sketch_to_world(*self._cursor_sketch_2d)
            GL.glPointSize(6.5)
            GL.glBegin(GL.GL_POINTS)
            GL.glColor4f(0.06, 0.58, 0.88, 1.0)
            GL.glVertex3f(float(wp[0]), float(wp[1]), float(wp[2]))
            GL.glEnd()
        GL.glDepthFunc(GL.GL_LESS)

    def _draw_measure_overlay_3d(self) -> None:
        ov = self._measure_overlay
        if not ov or ov.get("p1") is None:
            return
        p1 = np.array(ov["p1"], dtype=np.float64)
        p2_raw = ov.get("p2")

        GL.glDisable(GL.GL_LIGHTING)
        GL.glDisable(GL.GL_DEPTH_TEST)
        if p2_raw is not None:
            p2 = np.array(p2_raw, dtype=np.float64)
            GL.glLineWidth(2.6)
            GL.glColor4f(0.96, 0.58, 0.08, 0.98)
            GL.glBegin(GL.GL_LINES)
            GL.glVertex3f(float(p1[0]), float(p1[1]), float(p1[2]))
            GL.glVertex3f(float(p2[0]), float(p2[1]), float(p2[2]))
            GL.glEnd()

            GL.glPointSize(9.0)
            GL.glBegin(GL.GL_POINTS)
            GL.glColor4f(0.06, 0.59, 0.85, 1.0)
            GL.glVertex3f(float(p1[0]), float(p1[1]), float(p1[2]))
            GL.glVertex3f(float(p2[0]), float(p2[1]), float(p2[2]))
            GL.glEnd()
        else:
            GL.glPointSize(9.0)
            GL.glBegin(GL.GL_POINTS)
            GL.glColor4f(0.96, 0.58, 0.08, 1.0)
            GL.glVertex3f(float(p1[0]), float(p1[1]), float(p1[2]))
            GL.glEnd()
        GL.glEnable(GL.GL_DEPTH_TEST)

    # ------------------------------------------------------------------ 2D HUD Overlays (QPainter)

    def _paint_hud_overlays(self, painter: QPainter, mvp: np.ndarray) -> None:
        # 0. Subtle Fusion grid coordinate numbers along -extent edge (outside sketch mode)
        if self._show_grid and self._pick_mode != "sketch":
            extent = 120
            if self._scene.stats is not None:
                bmin = np.array(self._scene.stats.bbox_min, dtype=np.float64)
                bmax = np.array(self._scene.stats.bbox_max, dtype=np.float64)
                max_span = max(float(np.max(np.abs(bmin[:2]))), float(np.max(np.abs(bmax[:2]))))
                extent = max(120, int(math.ceil((max_span + 40.0) / 50.0)) * 50)
            painter.save()
            painter.setFont(QFont("Segoe UI", 7))
            tick_col = QColor("#64748B") if self._studio_theme == "light" else QColor("#94A3B8")
            painter.setPen(tick_col)
            for v in range(-extent, extent + 1, 50):
                p_x = self._project_point(np.array([float(v), float(-extent - 7), 0.0]), mvp)
                if p_x is not None and 20.0 < p_x[0] < self.width() - 20.0 and 20.0 < p_x[1] < self.height() - 20.0:
                    painter.drawText(QRectF(p_x[0] - 18, p_x[1] - 8, 36, 16), Qt.AlignmentFlag.AlignCenter, str(abs(v)))
                p_y = self._project_point(np.array([float(extent + 7), float(v), 0.0]), mvp)
                if p_y is not None and 20.0 < p_y[0] < self.width() - 20.0 and 20.0 < p_y[1] < self.height() - 20.0:
                    painter.drawText(QRectF(p_y[0] - 18, p_y[1] - 8, 36, 16), Qt.AlignmentFlag.AlignCenter, str(abs(v)))
            painter.restore()

        # 1. Construction plane name tags when hovered or picking
        for plane in self._construction_planes:
            if not plane.visible and self._pick_mode != "pick_plane":
                continue
            if self._hover_construction_plane_id == plane.feature_id or self._pick_mode == "pick_plane":
                corner = plane.origin + plane.x_dir * plane.half_size + plane.y_dir * plane.half_size
                proj = self._project_point(corner, mvp)
                if proj is not None:
                    self._draw_badge(
                        painter,
                        proj[0] - 24.0,
                        proj[1] - 10.0,
                        plane.name,
                        accent=QColor("#D97706"),
                    )

        # 2. Measure distance/angle or single-feature HUD pill
        if self._measure_overlay is not None and self._measure_overlay.get("p1") is not None:
            p1 = np.array(self._measure_overlay["p1"], dtype=np.float64)
            p2_raw = self._measure_overlay.get("p2")
            lbl = self._measure_overlay.get("label")
            if p2_raw is not None:
                p2 = np.array(p2_raw, dtype=np.float64)
                mid = (p1 + p2) * 0.5
                proj = self._project_point(mid, mvp)
                if proj is not None:
                    dist_val = self._measure_overlay.get("distance")
                    dist = float(dist_val) if dist_val is not None else float(np.linalg.norm(p2 - p1))
                    ang = self._measure_overlay.get("angle_deg")
                    txt = str(lbl) if lbl else f"{dist:.2f} mm"
                    if ang is not None and not lbl:
                        txt = f"{txt}  |  ∠ {float(ang):.1f}°"
                    self._draw_badge(painter, proj[0], proj[1] - 18.0, txt, accent=QColor("#EA580C"))
            elif lbl:
                proj = self._project_point(p1, mvp)
                if proj is not None:
                    self._draw_badge(painter, proj[0], proj[1] - 20.0, str(lbl), accent=QColor("#0696D7"))

        # 3. Sketcher snap markers & live dimension HUD
        if self._pick_mode == "sketch" and self._active_sketch_id is not None:
            self._paint_sketch_hud(painter, mvp)

    def _paint_sketch_hud(self, painter: QPainter, mvp: np.ndarray) -> None:
        # Origin ring (0, 0)
        orig_proj = self._project_point(self._sketch_to_world(0.0, 0.0), mvp)
        if orig_proj is not None:
            painter.save()
            painter.setPen(QPen(QColor("#0696D7"), 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(orig_proj[0], orig_proj[1]), 5.5, 5.5)
            painter.restore()

        # Snap ring/square at cursor
        if self._cursor_sketch_2d is not None:
            cur_proj = self._project_point(self._sketch_to_world(*self._cursor_sketch_2d), mvp)
            if cur_proj is not None:
                cx, cy = cur_proj[0], cur_proj[1]
                painter.save()
                if self._active_snap_kind == "origin":
                    painter.setPen(QPen(QColor("#0696D7"), 2.0))
                    painter.setBrush(QColor(6, 150, 215, 45))
                    painter.drawEllipse(QPointF(cx, cy), 8.0, 8.0)
                elif self._active_snap_kind == "vertex":
                    painter.setPen(QPen(QColor("#16A34A"), 2.0))
                    painter.setBrush(QColor(22, 163, 74, 45))
                    painter.drawRect(QRectF(cx - 5.5, cy - 5.5, 11.0, 11.0))
                elif self._active_snap_kind == "grid":
                    painter.setPen(QPen(QColor("#0696D7"), 1.6))
                    painter.drawEllipse(QPointF(cx, cy), 4.5, 4.5)
                painter.restore()

        # Live dimension pills
        has_active_poly = self._sketch_tool == "polyline" and len(self._poly_points_2d) >= 1
        has_active_drag = self._drag_start_2d is not None
        if not (has_active_drag or has_active_poly):
            return

        fields = self._live_dimension_fields()
        if not fields:
            return

        # Position primary HUD pill near midpoint or cursor
        anchor_2d = self._dimension_anchor_2d()
        if anchor_2d is None:
            return
        anchor_proj = self._project_point(self._sketch_to_world(*anchor_2d), mvp)
        if anchor_proj is None:
            return

        self._draw_dimension_hud_pill(
            painter,
            anchor_proj[0] + 16.0,
            anchor_proj[1] - 26.0,
            fields,
        )

    def _draw_badge(
        self,
        painter: QPainter,
        x: float,
        y: float,
        text: str,
        accent: QColor | None = None,
    ) -> None:
        is_light = self._studio_theme == "light"
        bg = QColor(255, 255, 255, 238) if is_light else QColor(28, 33, 41, 238)
        fg = QColor("#1E293B") if is_light else QColor("#F1F5F9")
        border = accent if accent is not None else QColor("#0696D7")

        font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = QFontMetricsF(font)
        tw = fm.horizontalAdvance(text) + 16.0
        th = fm.height() + 8.0
        px = max(8.0, min(self.width() - tw - 8.0, x - tw * 0.5))
        py = max(8.0, min(self.height() - th - 8.0, y - th * 0.5))

        painter.save()
        painter.setPen(QPen(border, 1.3))
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(px, py, tw, th), 5.0, 5.0)
        painter.setPen(fg)
        painter.drawText(QRectF(px, py, tw, th), Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    def _draw_dimension_hud_pill(
        self,
        painter: QPainter,
        x: float,
        y: float,
        fields: list[tuple[str, str, bool]],
    ) -> None:
        """Render interactive multi-field dimension HUD `(label, value_text, is_focused)`."""
        is_light = self._studio_theme == "light"
        bg = QColor(255, 255, 255, 242) if is_light else QColor(24, 29, 36, 242)
        fg = QColor("#1E293B") if is_light else QColor("#F8FAFC")
        muted = QColor("#64748B") if is_light else QColor("#94A3B8")
        border = QColor("#CBD5E1") if is_light else QColor("#475569")
        focus_col = QColor("#0696D7")

        font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = QFontMetricsF(font)

        box_rects: list[tuple[str, str, bool, float]] = []
        total_w = 10.0
        for lbl, val, is_foc in fields:
            txt = f"{lbl} {val}"
            w = fm.horizontalAdvance(txt) + 14.0
            box_rects.append((lbl, val, is_foc, w))
            total_w += w + 6.0
        total_h = fm.height() + 12.0

        px = max(8.0, min(self.width() - total_w - 8.0, x))
        py = max(8.0, min(self.height() - total_h - 8.0, y))

        painter.save()
        painter.setPen(QPen(border, 1.1))
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(px, py, total_w, total_h), 6.0, 6.0)

        cur_x = px + 6.0
        for lbl, val, is_foc, w in box_rects:
            r = QRectF(cur_x, py + 3.0, w, total_h - 6.0)
            if is_foc:
                painter.setPen(QPen(focus_col, 1.5))
                painter.setBrush(QColor(6, 150, 215, 28))
                painter.drawRoundedRect(r, 4.0, 4.0)
            lbl_w = fm.horizontalAdvance(lbl + " ")
            painter.setPen(muted)
            painter.drawText(QRectF(cur_x + 6.0, py + 3.0, lbl_w, total_h - 6.0), Qt.AlignmentFlag.AlignVCenter, lbl)
            painter.setPen(focus_col if is_foc else fg)
            painter.drawText(
                QRectF(cur_x + 6.0 + lbl_w, py + 3.0, w - lbl_w - 8.0, total_h - 6.0),
                Qt.AlignmentFlag.AlignVCenter,
                val,
            )
            cur_x += w + 6.0
        painter.restore()

    # ------------------------------------------------------------------ Sketch Live Geometry & Numeric Input

    def _clear_dim_inputs(self) -> None:
        self._dim_inputs = ["", ""]
        self._dim_focus = 0

    def _has_dim_input(self) -> bool:
        return bool(self._dim_inputs[0].strip() or self._dim_inputs[1].strip())

    def _parse_dim(self, idx: int) -> float | None:
        raw = self._dim_inputs[idx].strip()
        if not raw or raw in ("-", ".", "-."):
            return None
        try:
            return float(raw)
        except ValueError:
            return None

    def _effective_end_point_2d(self) -> tuple[float, float] | None:
        cur = self._cursor_sketch_2d
        if self._sketch_tool == "polyline" and self._poly_points_2d:
            sx, sy = self._poly_points_2d[-1]
            cx, cy = cur if cur is not None else (sx + 20.0, sy)
            ang_deg = self._parse_dim(1)
            dist = self._parse_dim(0)
            if dist is not None and abs(dist) > 1e-4:
                ang = math.radians(ang_deg) if ang_deg is not None else math.atan2(cy - sy, cx - sx)
                return (round(sx + abs(dist) * math.cos(ang), 3), round(sy + abs(dist) * math.sin(ang), 3))
            if ang_deg is not None:
                ang = math.radians(ang_deg)
                r = max(1.0, math.hypot(cx - sx, cy - sy))
                return (round(sx + r * math.cos(ang), 3), round(sy + r * math.sin(ang), 3))
            return cur

        if self._drag_start_2d is None:
            return cur
        ax, ay = self._drag_start_2d
        cx, cy = cur if cur is not None else (ax + 20.0, ay + 20.0)
        sx = 1.0 if cx >= ax else -1.0
        sy = 1.0 if cy >= ay else -1.0
        d0 = self._parse_dim(0)
        d1 = self._parse_dim(1)

        if self._sketch_tool == "rect_2pt":
            w = abs(d0) if d0 is not None and abs(d0) > 1e-4 else abs(cx - ax)
            h = abs(d1) if d1 is not None and abs(d1) > 1e-4 else abs(cy - ay)
            return (round(ax + sx * w, 3), round(ay + sy * h, 3))
        if self._sketch_tool == "rect_center":
            w = abs(d0) if d0 is not None and abs(d0) > 1e-4 else abs(cx - ax) * 2.0
            h = abs(d1) if d1 is not None and abs(d1) > 1e-4 else abs(cy - ay) * 2.0
            return (round(ax + sx * w * 0.5, 3), round(ay + sy * h * 0.5, 3))
        if self._sketch_tool == "circle":
            if d0 is not None and abs(d0) > 1e-4:
                ang = math.atan2(cy - ay, cx - ax) if math.hypot(cx - ax, cy - ay) > 1e-4 else 0.0
                r = abs(d0) * 0.5
                return (round(ax + r * math.cos(ang), 3), round(ay + r * math.sin(ang), 3))
            return (cx, cy)
        if self._sketch_tool == "ngon":
            if d0 is not None and abs(d0) > 1e-4:
                ang = math.atan2(cy - ay, cx - ax) if math.hypot(cx - ax, cy - ay) > 1e-4 else 0.0
                r = abs(d0)
                return (round(ax + r * math.cos(ang), 3), round(ay + r * math.sin(ang), 3))
            return (cx, cy)
        if self._sketch_tool == "slot":
            ang = math.atan2(cy - ay, cx - ax) if math.hypot(cx - ax, cy - ay) > 1e-4 else 0.0
            sw = self._effective_slot_width()
            if d0 is not None and abs(d0) > 1e-4:
                c2c = max(0.2, abs(d0) - sw)
            else:
                c2c = math.hypot(cx - ax, cy - ay)
            return (round(ax + c2c * math.cos(ang), 3), round(ay + c2c * math.sin(ang), 3))
        return (cx, cy)

    def _effective_slot_width(self) -> float:
        d1 = self._parse_dim(1)
        if d1 is not None and d1 > 0.2:
            return d1
        return self._slot_width

    def _live_dimension_fields(self) -> list[tuple[str, str, bool]]:
        typing_active = self._has_dim_input()
        if self._sketch_tool == "polyline" and self._poly_points_2d:
            sx, sy = self._poly_points_2d[-1]
            end = self._effective_end_point_2d()
            if end is None:
                return []
            dx, dy = end[0] - sx, end[1] - sy
            dist = math.hypot(dx, dy)
            ang = math.degrees(math.atan2(dy, dx)) if dist > 1e-4 else 0.0
            v0 = self._dim_inputs[0] + "|" if (typing_active and self._dim_focus == 0) else (self._dim_inputs[0] or f"{dist:.1f}")
            v1 = self._dim_inputs[1] + "|" if (typing_active and self._dim_focus == 1) else (self._dim_inputs[1] or f"{ang:.1f}°")
            return [("L:", f"{v0} mm" if not typing_active or self._dim_focus != 0 else v0, typing_active and self._dim_focus == 0), ("∠:", v1, typing_active and self._dim_focus == 1)]

        if self._drag_start_2d is None:
            return []
        ax, ay = self._drag_start_2d
        end = self._effective_end_point_2d()
        if end is None:
            return []
        bx, by = end

        if self._sketch_tool in ("rect_2pt", "rect_center"):
            w = abs(bx - ax) * (2.0 if self._sketch_tool == "rect_center" else 1.0)
            h = abs(by - ay) * (2.0 if self._sketch_tool == "rect_center" else 1.0)
            v0 = (self._dim_inputs[0] + "|") if (typing_active and self._dim_focus == 0) else (self._dim_inputs[0] or f"{w:.1f}")
            v1 = (self._dim_inputs[1] + "|") if (typing_active and self._dim_focus == 1) else (self._dim_inputs[1] or f"{h:.1f}")
            return [
                ("W:", f"{v0} mm" if not (typing_active and self._dim_focus == 0) else v0, typing_active and self._dim_focus == 0),
                ("H:", f"{v1} mm" if not (typing_active and self._dim_focus == 1) else v1, typing_active and self._dim_focus == 1),
            ]
        if self._sketch_tool == "circle":
            diam = 2.0 * math.hypot(bx - ax, by - ay)
            v0 = (self._dim_inputs[0] + "|") if typing_active else f"{diam:.1f} mm"
            return [("Ø:", v0, True if typing_active else False)]
        if self._sketch_tool == "ngon":
            r = math.hypot(bx - ax, by - ay)
            v0 = (self._dim_inputs[0] + "|") if typing_active else f"{r:.1f} mm"
            return [(f"{self._ngon_sides}-gon R:", v0, True if typing_active else False)]
        if self._sketch_tool == "slot":
            c2c = math.hypot(bx - ax, by - ay)
            sw = self._effective_slot_width()
            overall_len = c2c + sw
            v0 = (self._dim_inputs[0] + "|") if (typing_active and self._dim_focus == 0) else (self._dim_inputs[0] or f"{overall_len:.1f}")
            v1 = (self._dim_inputs[1] + "|") if (typing_active and self._dim_focus == 1) else (self._dim_inputs[1] or f"{sw:.1f}")
            return [
                ("L:", f"{v0} mm" if not (typing_active and self._dim_focus == 0) else v0, typing_active and self._dim_focus == 0),
                ("W:", f"{v1} mm" if not (typing_active and self._dim_focus == 1) else v1, typing_active and self._dim_focus == 1),
            ]
        return []

    def _dimension_anchor_2d(self) -> tuple[float, float] | None:
        end = self._effective_end_point_2d()
        if self._sketch_tool == "polyline" and self._poly_points_2d and end is not None:
            sx, sy = self._poly_points_2d[-1]
            return ((sx + end[0]) * 0.5, (sy + end[1]) * 0.5)
        if self._drag_start_2d is not None and end is not None:
            return end
        return self._cursor_sketch_2d

    def _build_live_preview_2d(self) -> list[tuple[float, float]]:
        end = self._effective_end_point_2d()
        if end is None:
            return []
        if self._sketch_tool == "polyline" and self._poly_points_2d:
            return [*self._poly_points_2d, end]
        if self._drag_start_2d is None:
            return []
        ax, ay = self._drag_start_2d
        bx, by = end
        if self._sketch_tool == "rect_2pt":
            return [(ax, ay), (bx, ay), (bx, by), (ax, by), (ax, ay)]
        if self._sketch_tool == "rect_center":
            dx = abs(bx - ax)
            dy = abs(by - ay)
            return [
                (ax - dx, ay - dy),
                (ax + dx, ay - dy),
                (ax + dx, ay + dy),
                (ax - dx, ay + dy),
                (ax - dx, ay - dy),
            ]
        if self._sketch_tool == "circle":
            r = math.hypot(bx - ax, by - ay)
            if r < 1e-4:
                return []
            return [
                (ax + r * math.cos(2 * math.pi * i / 40), ay + r * math.sin(2 * math.pi * i / 40))
                for i in range(41)
            ]
        if self._sketch_tool == "slot":
            return _slot_outline_2d(ax, ay, bx, by, self._effective_slot_width())
        if self._sketch_tool == "ngon":
            r = math.hypot(bx - ax, by - ay)
            if r < 1e-4:
                return []
            rot = math.atan2(by - ay, bx - ax)
            return [
                (
                    ax + r * math.cos(rot + 2 * math.pi * i / self._ngon_sides),
                    ay + r * math.sin(rot + 2 * math.pi * i / self._ngon_sides),
                )
                for i in range(self._ngon_sides + 1)
            ]
        return []

    # ------------------------------------------------------------------ Picking

    def _sketch_snap_targets(self) -> list[tuple[float, float]]:
        pts: list[tuple[float, float]] = []
        if self._active_sketch_id is None:
            return pts
        preview = self._sketch_previews.get(self._active_sketch_id)
        if preview is None:
            return pts
        for arr, _role in preview.polylines:
            if len(arr) == 0:
                continue
            pts_arr = arr.astype(np.float64) - self._sketch_origin
            us = pts_arr @ self._sketch_x
            vs = pts_arr @ self._sketch_y
            # Vertices (for sparse shapes) + bounding-box center
            if len(us) <= 12:
                for u, v in zip(us, vs):
                    pts.append((float(u), float(v)))
            pts.append((float(0.5 * (np.min(us) + np.max(us))), float(0.5 * (np.min(vs) + np.max(vs)))))
        return pts

    def _ray_to_sketch_2d(self, pos: QPointF) -> tuple[float, float] | None:
        ro, rd = self._screen_ray(pos)
        denom = float(np.dot(rd, self._sketch_z))
        if abs(denom) < 1e-6:
            return None
        t = float(np.dot(self._sketch_origin - ro, self._sketch_z) / denom)
        if t < 0.0:
            return None
        hit = ro + rd * t
        delta = hit - self._sketch_origin
        u = float(np.dot(delta, self._sketch_x))
        v = float(np.dot(delta, self._sketch_y))
        self._active_snap_kind = None
        if self._sketch_snap:
            step = self._snap_step
            snap_r = max(1.2, step * 0.42)
            if math.hypot(u, v) <= snap_r:
                self._active_snap_kind = "origin"
                return (0.0, 0.0)
            best_pt: tuple[float, float] | None = None
            best_d = snap_r
            for su, sv in self._sketch_snap_targets():
                d = math.hypot(u - su, v - sv)
                if d <= best_d:
                    best_d = d
                    best_pt = (su, sv)
            if best_pt is not None:
                self._active_snap_kind = "vertex"
                return (round(best_pt[0], 3), round(best_pt[1], 3))
            u = round(u / step) * step
            v = round(v / step) * step
            self._active_snap_kind = "grid"
        return (round(u, 3), round(v, 3))

    def _pick_origin_plane(self, pos: QPointF) -> str | None:
        ro, rd = self._screen_ray(pos)
        best_name: str | None = None
        best_t = float("inf")
        for name, quad, _ in self._origin_plane_quads():
            v0 = np.array([quad[0], quad[0]], dtype=np.float64)
            v1 = np.array([quad[1], quad[2]], dtype=np.float64)
            v2 = np.array([quad[2], quad[3]], dtype=np.float64)
            t = _ray_triangle_intersect_batch(ro, rd, v0, v1, v2)
            if t is not None and t < best_t:
                best_t = t
                best_name = name
        return best_name

    def _pick_construction_plane(self, pos: QPointF) -> _ConstructionPlaneRender | None:
        if not self._construction_planes:
            return None
        ro, rd = self._screen_ray(pos)
        best_plane: _ConstructionPlaneRender | None = None
        best_t = float("inf")
        for plane in self._construction_planes:
            if not plane.visible and self._pick_mode != "pick_plane":
                continue
            quad = self._construction_plane_quad(plane)
            v0 = np.array([quad[0], quad[0]], dtype=np.float64)
            v1 = np.array([quad[1], quad[2]], dtype=np.float64)
            v2 = np.array([quad[2], quad[3]], dtype=np.float64)
            t = _ray_triangle_intersect_batch(ro, rd, v0, v1, v2)
            if t is not None and t < best_t:
                best_t = t
                best_plane = plane
        return best_plane

    def _pick_face_with_hit(self, pos: QPointF) -> tuple[FaceMesh | None, tuple[float, float, float] | None]:
        ro, rd = self._screen_ray(pos)
        best_face: FaceMesh | None = None
        best_t = float("inf")
        for face in self._scene.faces:
            verts = face.vertices.astype(np.float64)
            tris = face.indices
            t = _ray_triangle_intersect_batch(
                ro, rd, verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
            )
            if t is not None and t < best_t:
                best_t = t
                best_face = face
        if best_face is None:
            return None, None
        hit = ro + rd * best_t
        return best_face, (float(hit[0]), float(hit[1]), float(hit[2]))

    def _pick_face(self, pos: QPointF) -> FaceMesh | None:
        face, _ = self._pick_face_with_hit(pos)
        return face

    def _pick_edge(self, pos: QPointF, max_px: float = 10.0) -> EdgeMesh | None:
        if not self._scene.edges:
            return None
        proj, view = self._matrices()
        mvp = proj @ view
        px = float(pos.x())
        py = float(pos.y())
        max_sq = max_px * max_px
        best_edge: EdgeMesh | None = None
        best_score = float("inf")

        for edge in self._scene.edges:
            pts_2d: list[tuple[float, float, float] | None] = [
                self._project_point(p.astype(np.float64), mvp) for p in edge.points
            ]
            for i in range(len(pts_2d) - 1):
                a = pts_2d[i]
                b = pts_2d[i + 1]
                if a is None or b is None:
                    continue
                d_sq = _point_to_segment_dist_sq_2d(px, py, a[0], a[1], b[0], b[1])
                if d_sq <= max_sq:
                    depth = (a[2] + b[2]) * 0.5
                    score = d_sq + depth * 4.0
                    if score < best_score:
                        best_score = score
                        best_edge = edge
        return best_edge

    # ------------------------------------------------------------------ Mouse & Keyboard

    def event(self, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab)
            and self._pick_mode == "sketch"
            and (self._drag_start_2d is not None or bool(self._poly_points_2d))
        ):
            self.keyPressEvent(event)
            return True
        return super().event(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus()
        self._last_mouse_pos = event.pos()
        self._press_pos = event.pos()
        self._active_mouse_button = event.button()

        is_alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        is_shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)

        # Navigation override tools on left drag
        if event.button() == Qt.MouseButton.LeftButton and self._nav_tool in ("orbit", "pan", "zoom"):
            self._nav_mode = self._nav_tool
            return

        # Orbit / Pan navigation (Middle button, Right button, or Alt+Left)
        if event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton) or (
            event.button() == Qt.MouseButton.LeftButton and is_alt
        ):
            self._nav_mode = "pan" if is_shift else "orbit"
            return

        if event.button() == Qt.MouseButton.LeftButton and self._pick_mode == "sketch":
            self._handle_sketch_click(event.position())
            return

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        delta = event.pos() - self._last_mouse_pos
        self._last_mouse_pos = event.pos()

        if self._nav_mode == "orbit":
            self._anim_timer.stop()
            self._yaw_deg -= delta.x() * 0.45
            self._pitch_deg = max(-89.5, min(89.5, self._pitch_deg + delta.y() * 0.45))
            self._viewcube.set_orientation(self._yaw_deg, self._pitch_deg, self._roll_deg)
            self.camera_changed.emit(self._yaw_deg, self._pitch_deg)
            self.update()
            return
        if self._nav_mode == "pan":
            _, _, right, up = self._camera_vectors()
            scale = self._distance * 0.0016
            self._target = self._target - right * (delta.x() * scale) + up * (delta.y() * scale)
            self.update()
            return
        if self._nav_mode == "zoom":
            factor = 1.0 + delta.y() * 0.008
            self._distance = max(8.0, min(4000.0, self._distance * max(0.5, min(1.5, factor))))
            self.update()
            return

        pos = event.position()
        if self._pick_mode == "sketch":
            pt2 = self._ray_to_sketch_2d(pos)
            self._cursor_sketch_2d = pt2
            if pt2 is not None:
                snap_tag = f" [{self._active_snap_kind}]" if self._active_snap_kind else ""
                self.cursor_coords_changed.emit(f"Sketch XY: ({pt2[0]:.2f}, {pt2[1]:.2f}) mm{snap_tag}")
            self.update()
            return

        if self._pick_mode == "pick_plane":
            c_plane = self._pick_construction_plane(pos)
            if c_plane is not None:
                self._hover_construction_plane_id = c_plane.feature_id
                self._hover_face_idx = None
                self._hover_origin_plane = None
                self.hover_info_changed.emit(f"Construction Plane '{c_plane.name}' (click to sketch)")
                self.update()
                return
            self._hover_construction_plane_id = None
            face = self._pick_face(pos)
            if face is not None and face.is_planar:
                self._hover_face_idx = face.face_index
                self._hover_origin_plane = None
                self.hover_info_changed.emit(f"Planar Face #{face.face_index} (click to sketch)")
            else:
                self._hover_face_idx = None
                origin_p = self._pick_origin_plane(pos)
                self._hover_origin_plane = origin_p
                self.hover_info_changed.emit(
                    f"Origin Plane {origin_p} (click to sketch)" if origin_p else "Select a plane or planar face"
                )
            self.update()
            return

        if self._pick_mode == "pick_edges":
            edge = self._pick_edge(pos)
            self._hover_edge_idx = None if edge is None else edge.edge_index
            self._hover_face_idx = None
            self.hover_info_changed.emit(
                f"Edge #{edge.edge_index} ({edge.geom_type}, L={edge.length:.2f} mm)"
                if edge
                else "Click edges to toggle selection"
            )
            self.update()
            return

        # Default & Measure mode: hover edges, faces, or construction planes
        self._hover_construction_plane_id = None
        edge = self._pick_edge(pos, max_px=7.0)
        if edge is not None:
            self._hover_edge_idx = edge.edge_index
            self._hover_face_idx = None
            self.hover_info_changed.emit(
                f"Edge #{edge.edge_index} | {edge.geom_type} | L={edge.length:.2f} mm"
            )
        else:
            self._hover_edge_idx = None
            face = self._pick_face(pos)
            self._hover_face_idx = None if face is None else face.face_index
            if face is not None:
                kind = "Planar" if face.is_planar else "Curved"
                self.hover_info_changed.emit(
                    f"Face #{face.face_index} | {kind} | Area={face.area:.1f} mm²"
                )
            else:
                c_plane = self._pick_construction_plane(pos)
                if c_plane is not None:
                    self._hover_construction_plane_id = c_plane.feature_id
                    self.hover_info_changed.emit(f"Construction Plane '{c_plane.name}'")
                elif self._pick_mode == "measure":
                    self.hover_info_changed.emit("Measure: Click two faces or edges to inspect distance & angle")
                else:
                    self.hover_info_changed.emit("Ready — Drag Right/Middle mouse to orbit, Scroll to zoom")
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        was_nav = self._nav_mode
        self._nav_mode = None
        self._active_mouse_button = None

        delta_px = math.hypot(
            event.pos().x() - self._press_pos.x(),
            event.pos().y() - self._press_pos.y(),
        )

        # Right-click context/marking menu when drag < 4px
        if event.button() == Qt.MouseButton.RightButton and delta_px < 4.0:
            self._emit_context_menu(event.pos(), event.position())
            return

        if was_nav is not None and delta_px >= 4.0:
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if delta_px > 5.0:
            return
        if self._pick_mode == "sketch":
            return

        pos = event.position()
        if self._pick_mode == "pick_plane":
            c_plane = self._pick_construction_plane(pos)
            if c_plane is not None:
                self.construction_plane_picked.emit(c_plane.feature_id)
                return
            face = self._pick_face(pos)
            if face is not None and face.is_planar:
                self._selected_face_idx = face.face_index
                self.face_picked.emit(
                    FaceReference(
                        face_index=face.face_index,
                        normal=face.normal,
                        center=face.center,
                        area=face.area,
                    )
                )
                return
            origin_p = self._pick_origin_plane(pos)
            if origin_p is not None:
                self.origin_plane_picked.emit(origin_p)
            return

        if self._pick_mode == "pick_edges":
            edge = self._pick_edge(pos)
            if edge is not None:
                self.edge_toggled.emit(
                    EdgeReference(
                        edge_index=edge.edge_index,
                        midpoint=edge.midpoint,
                        length=edge.length,
                        direction=edge.direction,
                    )
                )
            return

        if self._pick_mode == "measure":
            edge = self._pick_edge(pos, max_px=8.0)
            if edge is not None:
                ref = EdgeReference(
                    edge_index=edge.edge_index,
                    midpoint=edge.midpoint,
                    length=edge.length,
                    direction=edge.direction,
                )
                self.measure_item_picked.emit(
                    {"kind": "edge", "ref": ref, "point": edge.midpoint, "direction": edge.direction}
                )
                return
            face, hit_pt = self._pick_face_with_hit(pos)
            if face is not None:
                ref_f = FaceReference(
                    face_index=face.face_index,
                    normal=face.normal,
                    center=face.center,
                    area=face.area,
                )
                self._selected_face_idx = face.face_index
                self.measure_item_picked.emit(
                    {
                        "kind": "face",
                        "ref": ref_f,
                        "point": hit_pt or face.center,
                        "center": face.center,
                        "normal": face.normal,
                    }
                )
                self.update()
            return

        # Default click: select edge or face
        edge = self._pick_edge(pos, max_px=7.0)
        if edge is not None:
            self.edge_toggled.emit(
                EdgeReference(
                    edge_index=edge.edge_index,
                    midpoint=edge.midpoint,
                    length=edge.length,
                    direction=edge.direction,
                )
            )
            return
        face = self._pick_face(pos)
        if face is not None:
            self._selected_face_idx = face.face_index
            self.face_picked.emit(
                FaceReference(
                    face_index=face.face_index,
                    normal=face.normal,
                    center=face.center,
                    area=face.area,
                )
            )
        else:
            self._selected_face_idx = None
            self.face_picked.emit(None)
        self.update()

    def _emit_context_menu(self, local_pos: QPoint, posf: QPointF) -> None:
        hit_info: dict[str, Any] = {
            "kind": "empty",
            "face_ref": None,
            "edge_ref": None,
            "origin_plane": None,
            "plane_feature_id": None,
            "world_pos": None,
            "global_pos": self.mapToGlobal(local_pos),
        }

        if self._pick_mode == "sketch":
            hit_info["kind"] = "sketch"
            self.context_menu_requested.emit(local_pos, hit_info)
            return

        edge = self._pick_edge(posf, max_px=7.0)
        if edge is not None:
            e_ref = EdgeReference(
                edge_index=edge.edge_index,
                midpoint=edge.midpoint,
                length=edge.length,
                direction=edge.direction,
            )
            if edge.edge_index not in self._selected_edge_indices:
                self.edge_toggled.emit(e_ref)
            hit_info["kind"] = "edge"
            hit_info["edge_ref"] = e_ref
            hit_info["world_pos"] = edge.midpoint
            self.context_menu_requested.emit(local_pos, hit_info)
            return

        face, hit_pt = self._pick_face_with_hit(posf)
        if face is not None:
            f_ref = FaceReference(
                face_index=face.face_index,
                normal=face.normal,
                center=face.center,
                area=face.area,
            )
            if self._selected_face_idx != face.face_index:
                self._selected_face_idx = face.face_index
                self.face_picked.emit(f_ref)
            hit_info["kind"] = "face"
            hit_info["face_ref"] = f_ref
            hit_info["world_pos"] = hit_pt or face.center
            self.context_menu_requested.emit(local_pos, hit_info)
            return

        c_plane = self._pick_construction_plane(posf)
        if c_plane is not None:
            hit_info["kind"] = "construction_plane"
            hit_info["plane_feature_id"] = c_plane.feature_id
            self.context_menu_requested.emit(local_pos, hit_info)
            return

        origin_p = self._pick_origin_plane(posf)
        if origin_p is not None:
            hit_info["kind"] = "origin_plane"
            hit_info["origin_plane"] = origin_p
        self.context_menu_requested.emit(local_pos, hit_info)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if (
            self._pick_mode == "sketch"
            and self._sketch_tool == "polyline"
            and len(self._poly_points_2d) >= 3
        ):
            self._commit_polyline()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        factor = 0.88 if delta > 0 else 1.13
        self._distance = max(8.0, min(4000.0, self._distance * factor))
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if self._pick_mode == "sketch":
            key = event.key()
            has_shape_anchor = self._drag_start_2d is not None or bool(self._poly_points_2d)

            if key == Qt.Key.Key_Escape:
                if self._has_dim_input():
                    self._clear_dim_inputs()
                else:
                    self._drag_start_2d = None
                    self._poly_points_2d.clear()
                self.update()
                return

            if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab) and has_shape_anchor:
                max_fields = 2 if self._sketch_tool in ("rect_2pt", "rect_center", "slot", "polyline") else 1
                self._dim_focus = (self._dim_focus + 1) % max_fields
                self.update()
                return

            if key == Qt.Key.Key_Backspace and has_shape_anchor and self._has_dim_input():
                cur = self._dim_inputs[self._dim_focus]
                self._dim_inputs[self._dim_focus] = cur[:-1]
                self.update()
                return

            txt = event.text()
            if has_shape_anchor and txt and txt in "0123456789.-":
                cur = self._dim_inputs[self._dim_focus]
                if txt == "." and "." in cur:
                    return
                if txt == "-" and (cur or self._sketch_tool != "polyline"):
                    return
                self._dim_inputs[self._dim_focus] = cur + txt
                self.update()
                return

            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if self._sketch_tool == "polyline":
                    if self._has_dim_input() and self._poly_points_2d:
                        end = self._effective_end_point_2d()
                        if end is not None:
                            self._poly_points_2d.append(end)
                            self._clear_dim_inputs()
                            self.update()
                            return
                    if len(self._poly_points_2d) >= 3:
                        self._commit_polyline()
                        return
                elif self._drag_start_2d is not None and self._has_dim_input():
                    end = self._effective_end_point_2d()
                    if end is not None:
                        self._commit_drag_shape(self._drag_start_2d, end)
                        return
        super().keyPressEvent(event)

    def _commit_polyline(self) -> None:
        pts: list[tuple[str | float, str | float]] = [
            (round(p[0], 3), round(p[1], 3)) for p in self._poly_points_2d
        ]
        self._poly_points_2d.clear()
        self._clear_dim_inputs()
        if len(pts) >= 3:
            self.sketch_entity_created.emit(PolygonEntity(points=pts))
        self.update()

    def _handle_sketch_click(self, pos: QPointF) -> None:
        pt2 = self._ray_to_sketch_2d(pos)
        if pt2 is None:
            return

        if self._sketch_tool == "select":
            self._select_nearest_sketch_entity(pt2)
            return

        if self._sketch_tool == "polyline":
            if self._has_dim_input() and self._poly_points_2d:
                pt2 = self._effective_end_point_2d() or pt2
            if len(self._poly_points_2d) >= 3:
                start = self._poly_points_2d[0]
                if math.hypot(pt2[0] - start[0], pt2[1] - start[1]) <= max(1.5, self._snap_step * 0.7):
                    self._commit_polyline()
                    return
            self._poly_points_2d.append(pt2)
            self._clear_dim_inputs()
            self.update()
            return

        if self._drag_start_2d is None:
            self._drag_start_2d = pt2
            self._clear_dim_inputs()
            self.update()
            return

        end = self._effective_end_point_2d() if self._has_dim_input() else pt2
        if end is None:
            end = pt2
        self._commit_drag_shape(self._drag_start_2d, end)

    def _commit_drag_shape(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
    ) -> None:
        ax, ay = start
        bx, by = end
        self._drag_start_2d = None

        if self._sketch_tool == "rect_2pt":
            w = abs(bx - ax)
            h = abs(by - ay)
            if w > 0.2 and h > 0.2:
                self.sketch_entity_created.emit(
                    RectEntity(
                        cx=round((ax + bx) * 0.5, 3),
                        cy=round((ay + by) * 0.5, 3),
                        width=round(w, 3),
                        height=round(h, 3),
                    )
                )
        elif self._sketch_tool == "rect_center":
            w = abs(bx - ax) * 2.0
            h = abs(by - ay) * 2.0
            if w > 0.2 and h > 0.2:
                self.sketch_entity_created.emit(
                    RectEntity(
                        cx=round(ax, 3),
                        cy=round(ay, 3),
                        width=round(w, 3),
                        height=round(h, 3),
                    )
                )
        elif self._sketch_tool == "circle":
            r = math.hypot(bx - ax, by - ay)
            if r > 0.2:
                self.sketch_entity_created.emit(
                    CircleEntity(cx=round(ax, 3), cy=round(ay, 3), radius=round(r, 3))
                )
        elif self._sketch_tool == "slot":
            c2c = math.hypot(bx - ax, by - ay)
            sw = self._effective_slot_width()
            if c2c > 0.2 and sw > 0.2:
                ang_deg = math.degrees(math.atan2(by - ay, bx - ax))
                cx = round((ax + bx) * 0.5, 3)
                cy = round((ay + by) * 0.5, 3)
                self.sketch_entity_created.emit(
                    SlotEntity(
                        cx=cx,
                        cy=cy,
                        length=round(c2c + sw, 3),
                        width=round(sw, 3),
                        angle_deg=round(ang_deg, 2),
                        slot_mode="overall",
                    )
                )
        elif self._sketch_tool == "ngon":
            r = math.hypot(bx - ax, by - ay)
            if r > 0.2:
                rot_deg = math.degrees(math.atan2(by - ay, bx - ax))
                self.sketch_entity_created.emit(
                    RegularPolygonEntity(
                        cx=round(ax, 3),
                        cy=round(ay, 3),
                        radius=round(r, 3),
                        sides=self._ngon_sides,
                        rotation_deg=round(rot_deg, 2),
                    )
                )
        self._clear_dim_inputs()
        self.update()

    def _select_nearest_sketch_entity(self, pt2: tuple[float, float]) -> None:
        if self._active_sketch_id is None:
            return
        preview = self._sketch_previews.get(self._active_sketch_id)
        if preview is None:
            return
        best_idx: int | None = None
        best_dist = float("inf")
        px, py = pt2
        for idx, (pts_3d, _) in enumerate(preview.polylines):
            if len(pts_3d) < 2:
                continue
            pts_2d = []
            for p in pts_3d:
                d = p.astype(np.float64) - self._sketch_origin
                pts_2d.append((float(np.dot(d, self._sketch_x)), float(np.dot(d, self._sketch_y))))
            for i in range(len(pts_2d) - 1):
                d_sq = _point_to_segment_dist_sq_2d(
                    px, py, pts_2d[i][0], pts_2d[i][1], pts_2d[i + 1][0], pts_2d[i + 1][1]
                )
                if d_sq < best_dist:
                    best_dist = d_sq
                    best_idx = idx
        if best_idx is not None and best_dist <= 36.0:
            entity_ids = getattr(preview, "entity_ids", None)
            if entity_ids and best_idx < len(entity_ids):
                self.sketch_entity_selected.emit(str(entity_ids[best_idx]))
            else:
                self.sketch_entity_selected.emit(str(best_idx))
