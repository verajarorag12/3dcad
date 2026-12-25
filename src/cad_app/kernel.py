"""Parametric OpenCASCADE / build123d evaluation kernel, measure, preview, and exporters."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from pathlib import Path
from typing import Any

import build123d as bd
import numpy as np
from OCP.BRepExtrema import BRepExtrema_DistShapeShape

from cad_app.expressions import ExpressionError, evaluate_expression, resolve_parameter_table
from cad_app.formats import (
    compute_mesh_metrics,
    export_3mf,
    export_cad_brep,
    export_cad_iges,
    export_sketch_dxf,
    extract_mesh_crease_segments,
    import_cad_brep_shape,
    mesh_arrays_to_brep,
    normalize_mesh_arrays,
    parse_3mf,
    parse_obj,
    parse_stl,
    plane_cut_mesh_arrays,
    reduce_mesh_arrays,
    repair_mesh_arrays,
    smooth_mesh_arrays,
    transform_mesh_arrays,
)
from cad_app.model import (
    CadDocument,
    CadFeature,
    ChamferFeature,
    CircleEntity,
    CombineFeature,
    EdgeReference,
    ExtrudeFeature,
    FaceReference,
    FilletFeature,
    HoleFeature,
    LineSegmentEntity,
    LoftFeature,
    MeshImportFeature,
    MeshOpFeature,
    MirrorFeature,
    MoveCopyFeature,
    OffsetPlaneFeature,
    PatternFeature,
    PlasticFeature,
    PolygonEntity,
    PrimitiveFeature,
    RectEntity,
    RegularPolygonEntity,
    RevolveFeature,
    SheetMetalFeature,
    ShellFeature,
    SketchEntity,
    SketchFeature,
    SlotEntity,
    SplitBodyFeature,
    StepImportFeature,
    SurfaceFeature,
    SweepFeature,
    feature_from_dict,
)


class KernelError(RuntimeError):
    """Raised when a parametric feature fails to evaluate or build."""


@dataclass
class FaceMesh:
    """Tessellated B-Rep face with plane/picking metadata."""

    face_index: int
    vertices: np.ndarray  # (N, 3) float32
    normals: np.ndarray  # (N, 3) float32
    indices: np.ndarray  # (M, 3) uint32
    is_planar: bool
    center: tuple[float, float, float]
    normal: tuple[float, float, float]
    plane_origin: tuple[float, float, float] | None
    plane_x: tuple[float, float, float] | None
    plane_y: tuple[float, float, float] | None
    area: float


@dataclass
class EdgeMesh:
    """Discretized B-Rep edge polyline with picking/matching metadata."""

    edge_index: int
    points: np.ndarray  # (K, 3) float32
    midpoint: tuple[float, float, float]
    length: float
    direction: tuple[float, float, float]
    geom_type: str


@dataclass
class SketchPreview:
    """3D polyline representation of a 2D sketch on its resolved plane."""

    feature_id: str
    plane_origin: tuple[float, float, float]
    plane_x: tuple[float, float, float]
    plane_y: tuple[float, float, float]
    plane_z: tuple[float, float, float]
    polylines: list[tuple[np.ndarray, str]]  # (points (K,3) float32, role)
    bounds_radius: float


@dataclass
class ConstructionPlanePreview:
    """3D plane orientation and extent metadata for rendering an OffsetPlaneFeature."""

    feature_id: str
    name: str
    origin: tuple[float, float, float]
    x_dir: tuple[float, float, float]
    y_dir: tuple[float, float, float]
    z_dir: tuple[float, float, float]
    offset: float
    visible: bool = True
    size: float = 80.0


@dataclass
class MeasureResult:
    """Exact CAD geometric measurement for one or two selected faces/edges."""

    kind: str  # "face" | "edge" | "face_pair" | "edge_pair" | "face_edge" | "none"
    summary: str
    primary_value: float
    primary_unit: str
    area: float | None = None
    length: float | None = None
    radius: float | None = None
    diameter: float | None = None
    distance: float | None = None
    angle_deg: float | None = None
    point_a: tuple[float, float, float] | None = None
    point_b: tuple[float, float, float] | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class BodyStats:
    """Summary geometric metrics for the active solid body."""

    volume: float
    area: float
    bbox_min: tuple[float, float, float]
    bbox_max: tuple[float, float, float]
    face_count: int
    edge_count: int


@dataclass(frozen=True)
class MeshBodyInfo:
    """Summary metadata for a retained imported or tessellated mesh body."""

    name: str
    triangle_count: int
    vertex_count: int


@dataclass
class SceneMesh:
    """Tessellated scene output ready for OpenGL rendering and picking."""

    faces: list[FaceMesh] = field(default_factory=list)
    edges: list[EdgeMesh] = field(default_factory=list)
    stats: BodyStats | None = None
    mesh_bodies: list[MeshBodyInfo] = field(default_factory=list)


@dataclass
class EvaluationResult:
    """Complete parametric rebuild result for a CadDocument."""

    solid: bd.Part | bd.Solid | bd.Shape | None
    scene: SceneMesh
    feature_statuses: dict[str, str]  # ok | suppressed | rolled_back | error
    feature_errors: dict[str, str]
    parameter_values: dict[str, float]
    parameter_errors: dict[str, str]
    sketch_planes: dict[str, bd.Plane]
    sketch_previews: dict[str, SketchPreview]
    body_count: int
    construction_planes: dict[str, bd.Plane] = field(default_factory=dict)
    construction_plane_previews: dict[str, ConstructionPlanePreview] = field(default_factory=dict)
    sheet_flat_info: dict[str, Any] = field(default_factory=dict)
    mesh_triangle_count: int = 0


def _vec3(v: Any) -> tuple[float, float, float]:
    return (float(v.X), float(v.Y), float(v.Z))


def _axis_vec(axis_name: str) -> bd.Vector:
    if axis_name == "X":
        return bd.Vector(1.0, 0.0, 0.0)
    if axis_name == "Y":
        return bd.Vector(0.0, 1.0, 0.0)
    if axis_name == "Z":
        return bd.Vector(0.0, 0.0, 1.0)
    raise KernelError(f"Unsupported axis '{axis_name}'")


def _eval_int(
    expr: str | float | int,
    params: dict[str, float],
    min_value: int,
    label: str,
) -> int:
    val = evaluate_expression(expr, params)
    iv = int(round(val))
    if abs(val - iv) > 1e-4 or iv < min_value:
        raise KernelError(f"{label} must be an integer >= {min_value} (got {val})")
    return iv


def _resolve_origin_plane(kind: str) -> bd.Plane:
    if kind == "XY":
        return bd.Plane.XY
    if kind == "XZ":
        return bd.Plane.XZ
    if kind == "YZ":
        return bd.Plane.YZ
    raise KernelError(f"Unsupported origin plane '{kind}'")


def _resolve_face(
    solid: bd.Shape | None,
    ref: FaceReference | None,
    planar_only: bool = True,
) -> bd.Face:
    """Resolve a FaceReference against the rebuilt B-Rep solid."""
    if solid is None:
        raise KernelError("No solid body exists to resolve the referenced face")
    if ref is None:
        raise KernelError("Missing face reference")

    faces = list(solid.faces())
    candidates = [
        (idx, f)
        for idx, f in enumerate(faces)
        if not planar_only or f.geom_type == bd.GeomType.PLANE
    ]
    if not candidates:
        kind_desc = "planar faces" if planar_only else "faces"
        raise KernelError(f"Current solid has no {kind_desc}")

    ref_n = np.array(ref.normal, dtype=np.float64)
    ref_n_norm = float(np.linalg.norm(ref_n))
    if ref_n_norm > 1e-9:
        ref_n = ref_n / ref_n_norm
    ref_c = np.array(ref.center, dtype=np.float64)

    best_face: bd.Face | None = None
    best_score = float("inf")
    for idx, face in candidates:
        n = np.array(_vec3(face.normal_at()), dtype=np.float64)
        c = np.array(_vec3(face.center()), dtype=np.float64)
        dot = float(np.clip(np.dot(n, ref_n), -1.0, 1.0)) if ref_n_norm > 1e-9 else 1.0
        if planar_only and dot < 0.85:
            continue
        center_dist = float(np.linalg.norm(c - ref_c))
        area_diff = abs(float(face.area) - ref.area) * 0.01
        index_penalty = 0.0 if idx == ref.face_index else 0.05
        score = (1.0 - dot) * 100.0 + center_dist + area_diff + index_penalty
        if score < best_score:
            best_score = score
            best_face = face

    if best_face is None and 0 <= ref.face_index < len(faces):
        candidate = faces[ref.face_index]
        if not planar_only or candidate.geom_type == bd.GeomType.PLANE:
            best_face = candidate

    if best_face is None:
        raise KernelError("Referenced face could not be resolved after rebuild")
    return best_face


def _resolve_face_plane(solid: bd.Shape | None, ref: FaceReference | None) -> bd.Plane:
    face = _resolve_face(solid, ref, planar_only=True)
    return bd.Plane(face)


def _resolve_plane_target(
    plane_kind: str,
    solid: bd.Shape | None,
    face_ref: FaceReference | None = None,
    plane_feature_id: str | None = None,
    construction_planes: dict[str, bd.Plane] | None = None,
    offset_expr: str | float | int = "0",
    params: dict[str, float] | None = None,
) -> bd.Plane:
    """Resolve an origin, planar face, or OffsetPlaneFeature target plane with optional offset."""
    if plane_kind == "FACE":
        base = _resolve_face_plane(solid, face_ref)
    elif plane_kind == "PLANE_FEATURE":
        if not plane_feature_id or construction_planes is None or plane_feature_id not in construction_planes:
            raise KernelError("Referenced construction offset plane is missing or suppressed")
        base = construction_planes[plane_feature_id]
    else:
        base = _resolve_origin_plane(plane_kind)
    offset = evaluate_expression(offset_expr, params or {})
    return base.offset(offset) if abs(offset) > 1e-9 else base


def resolve_sketch_plane(
    feature: SketchFeature,
    solid: bd.Shape | None,
    params: dict[str, float],
    construction_planes: dict[str, bd.Plane] | None = None,
) -> bd.Plane:
    """Resolve the base Plane (plus optional offset) for a SketchFeature."""
    return _resolve_plane_target(
        plane_kind=feature.plane_kind,
        solid=solid,
        face_ref=feature.face_ref,
        plane_feature_id=feature.plane_feature_id,
        construction_planes=construction_planes,
        offset_expr=feature.offset,
        params=params,
    )


def _sample_wire_2d_points(wire: bd.Wire) -> list[tuple[float, float]]:
    """Sample a 2D wire cleanly, preserving sharp corners on straight edges and smoothing arcs."""
    ordered = _order_wire_edges(wire)
    pts: list[tuple[float, float]] = []
    for idx, edge in enumerate(ordered):
        if edge.geom_type == bd.GeomType.LINE:
            params = [0.0, 1.0]
        else:
            params = [i / 14.0 for i in range(15)]
        for p_idx, vec in enumerate(edge.positions(params)):
            if idx > 0 and p_idx == 0:
                continue
            pts.append((float(vec.X), float(vec.Y)))
    return pts


def _order_wire_edges(wire: bd.Wire) -> list[bd.Edge]:
    """Order edges of a wire continuously around the loop/chain."""
    raw = list(wire.edges())
    if len(raw) <= 1:
        return raw

    ordered: list[bd.Edge] = [raw[0]]
    remaining = raw[1:]
    cur_end = raw[0].position_at(1.0)

    while remaining:
        best_i = 0
        best_d = float("inf")
        reverse_needed = False
        for i, edge in enumerate(remaining):
            d_start = (edge.position_at(0.0) - cur_end).length
            d_end = (edge.position_at(1.0) - cur_end).length
            if d_start < best_d:
                best_d = d_start
                best_i = i
                reverse_needed = False
            if d_end < best_d:
                best_d = d_end
                best_i = i
                reverse_needed = True
        chosen = remaining.pop(best_i)
        if reverse_needed:
            chosen = chosen.reversed()
        ordered.append(chosen)
        cur_end = chosen.position_at(1.0)
    return ordered


def _entity_points_2d(
    entity: SketchEntity,
    params: dict[str, float],
) -> tuple[list[tuple[float, float]], str]:
    """Return 2D polyline points in sketch coordinates and role."""
    if isinstance(entity, RectEntity):
        cx = evaluate_expression(entity.cx, params)
        cy = evaluate_expression(entity.cy, params)
        w = evaluate_expression(entity.width, params)
        h = evaluate_expression(entity.height, params)
        if w <= 0 or h <= 0:
            raise KernelError(f"Rectangle '{entity.id}' width and height must be > 0")
        hw, hh = w / 2.0, h / 2.0
        pts = [
            (cx - hw, cy - hh),
            (cx + hw, cy - hh),
            (cx + hw, cy + hh),
            (cx - hw, cy + hh),
            (cx - hw, cy - hh),
        ]
        return pts, entity.role

    if isinstance(entity, CircleEntity):
        cx = evaluate_expression(entity.cx, params)
        cy = evaluate_expression(entity.cy, params)
        r = evaluate_expression(entity.radius, params)
        if r <= 0:
            raise KernelError(f"Circle '{entity.id}' radius must be > 0")
        steps = 48
        pts = [
            (
                cx + r * math.cos(2.0 * math.pi * i / steps),
                cy + r * math.sin(2.0 * math.pi * i / steps),
            )
            for i in range(steps + 1)
        ]
        return pts, entity.role

    if isinstance(entity, SlotEntity):
        cx = evaluate_expression(entity.cx, params)
        cy = evaluate_expression(entity.cy, params)
        length = evaluate_expression(entity.length, params)
        width = evaluate_expression(entity.width, params)
        ang = math.radians(evaluate_expression(entity.angle_deg, params))
        if width <= 0:
            raise KernelError(f"Slot '{entity.id}' width must be > 0")
        if entity.slot_mode == "center_to_center":
            if length < 0:
                raise KernelError(f"Slot '{entity.id}' center-to-center length must be >= 0")
            half_c = length * 0.5
        else:
            if length < width:
                raise KernelError(f"Slot '{entity.id}' overall length must be >= width")
            half_c = (length - width) * 0.5
        r = width * 0.5
        arc_steps = 18
        local_pts: list[tuple[float, float]] = []
        for i in range(arc_steps + 1):
            a = -0.5 * math.pi + math.pi * i / arc_steps
            local_pts.append((half_c + r * math.cos(a), r * math.sin(a)))
        for i in range(arc_steps + 1):
            a = 0.5 * math.pi + math.pi * i / arc_steps
            local_pts.append((-half_c + r * math.cos(a), r * math.sin(a)))
        local_pts.append(local_pts[0])
        ca, sa = math.cos(ang), math.sin(ang)
        pts = [(cx + lx * ca - ly * sa, cy + lx * sa + ly * ca) for lx, ly in local_pts]
        return pts, entity.role

    if isinstance(entity, RegularPolygonEntity):
        cx = evaluate_expression(entity.cx, params)
        cy = evaluate_expression(entity.cy, params)
        r = evaluate_expression(entity.radius, params)
        rot = math.radians(evaluate_expression(entity.rotation_deg, params))
        if r <= 0 or entity.sides < 3:
            raise KernelError(f"Polygon '{entity.id}' requires sides >= 3 and radius > 0")
        pts = [
            (
                cx + r * math.cos(rot + 2.0 * math.pi * i / entity.sides),
                cy + r * math.sin(rot + 2.0 * math.pi * i / entity.sides),
            )
            for i in range(entity.sides + 1)
        ]
        return pts, entity.role

    if isinstance(entity, PolygonEntity):
        min_pts = 3 if entity.closed else 2
        if len(entity.points) < min_pts:
            raise KernelError(f"Polygon '{entity.id}' needs at least {min_pts} vertices")
        pts = [
            (evaluate_expression(px, params), evaluate_expression(py, params))
            for px, py in entity.points
        ]
        fillet_r = evaluate_expression(entity.fillet_radius, params)
        if fillet_r < 0:
            raise KernelError(f"Polygon '{entity.id}' fillet_radius must be >= 0")
        if fillet_r > 1e-6 and len(pts) >= 3:
            with bd.BuildLine() as bl:
                bd.FilletPolyline(*pts, radius=fillet_r, close=entity.closed)
            return _sample_wire_2d_points(bl.wire()), entity.role
        if entity.closed and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) > 1e-6:
            pts.append(pts[0])
        return pts, entity.role

    if isinstance(entity, LineSegmentEntity):
        x1 = evaluate_expression(entity.x1, params)
        y1 = evaluate_expression(entity.y1, params)
        x2 = evaluate_expression(entity.x2, params)
        y2 = evaluate_expression(entity.y2, params)
        if math.hypot(x2 - x1, y2 - y1) <= 1e-7:
            raise KernelError(f"Line segment '{entity.id}' has zero length")
        return [(x1, y1), (x2, y2)], entity.role

    raise KernelError(f"Unsupported sketch entity type: {type(entity).__name__}")


def _build_entity_face(
    entity: SketchEntity,
    plane: bd.Plane,
    params: dict[str, float],
) -> bd.Face | None:
    """Build a 2D B-Rep face on `plane` for a closed non-construction sketch entity."""
    if entity.role == "construction":
        return None
    if isinstance(entity, LineSegmentEntity):
        return None
    if isinstance(entity, RectEntity):
        cx = evaluate_expression(entity.cx, params)
        cy = evaluate_expression(entity.cy, params)
        w = evaluate_expression(entity.width, params)
        h = evaluate_expression(entity.height, params)
        if w <= 0 or h <= 0:
            raise KernelError(f"Rectangle width and height must be positive (got {w}, {h})")
        with bd.BuildSketch(plane) as sk:
            with bd.Locations((cx, cy)):
                bd.Rectangle(w, h)
        return sk.sketch.face()
    if isinstance(entity, CircleEntity):
        cx = evaluate_expression(entity.cx, params)
        cy = evaluate_expression(entity.cy, params)
        r = evaluate_expression(entity.radius, params)
        if r <= 0:
            raise KernelError(f"Circle radius must be positive (got {r})")
        with bd.BuildSketch(plane) as sk:
            with bd.Locations((cx, cy)):
                bd.Circle(r)
        return sk.sketch.face()
    if isinstance(entity, SlotEntity):
        cx = evaluate_expression(entity.cx, params)
        cy = evaluate_expression(entity.cy, params)
        length = evaluate_expression(entity.length, params)
        width = evaluate_expression(entity.width, params)
        ang = evaluate_expression(entity.angle_deg, params)
        if width <= 0:
            raise KernelError(f"Slot width must be positive (got {width})")
        with bd.BuildSketch(plane) as sk:
            with bd.Locations((cx, cy)):
                if entity.slot_mode == "center_to_center":
                    if length <= 1e-6:
                        bd.Circle(width * 0.5)
                    else:
                        bd.SlotCenterToCenter(length, width, rotation=ang)
                else:
                    if length < width:
                        raise KernelError(
                            f"Slot overall length ({length}) must be >= width ({width})"
                        )
                    if abs(length - width) <= 1e-6:
                        bd.Circle(width * 0.5)
                    else:
                        bd.SlotOverall(length, width, rotation=ang)
        return sk.sketch.face()
    if isinstance(entity, RegularPolygonEntity):
        cx = evaluate_expression(entity.cx, params)
        cy = evaluate_expression(entity.cy, params)
        r = evaluate_expression(entity.radius, params)
        rot = evaluate_expression(entity.rotation_deg, params)
        if r <= 0 or entity.sides < 3:
            raise KernelError("Regular polygon requires sides >= 3 and radius > 0")
        with bd.BuildSketch(plane) as sk:
            with bd.Locations((cx, cy)):
                bd.RegularPolygon(r, entity.sides, rotation=rot)
        return sk.sketch.face()
    if isinstance(entity, PolygonEntity):
        if not entity.closed:
            return None
        pts_raw = [
            (evaluate_expression(px, params), evaluate_expression(py, params))
            for px, py in entity.points
        ]
        if len(pts_raw) < 3:
            raise KernelError("Closed polygon requires at least 3 vertices")
        fillet_r = evaluate_expression(entity.fillet_radius, params)
        with bd.BuildSketch(plane) as sk:
            with bd.BuildLine():
                if fillet_r > 1e-6:
                    bd.FilletPolyline(*pts_raw, radius=fillet_r, close=True)
                else:
                    pts_closed = list(pts_raw)
                    if (
                        math.hypot(
                            pts_closed[0][0] - pts_closed[-1][0],
                            pts_closed[0][1] - pts_closed[-1][1],
                        )
                        > 1e-6
                    ):
                        pts_closed.append(pts_closed[0])
                    bd.Polyline(*pts_closed)
            bd.make_face()
        faces = list(sk.sketch.faces())
        if not faces:
            raise KernelError("Polygon did not form a valid closed face")
        return faces[0]
    raise KernelError(f"Unsupported sketch entity: {type(entity).__name__}")


def _build_entity_wire(
    entity: SketchEntity,
    plane: bd.Plane,
    params: dict[str, float],
    face: bd.Face | None = None,
) -> bd.Wire | None:
    """Build a 3D Wire on `plane` for Sweep paths or chained LineSegments."""
    if face is not None:
        return face.outer_wire()
    if isinstance(entity, PolygonEntity):
        pts_2d = [
            (evaluate_expression(px, params), evaluate_expression(py, params))
            for px, py in entity.points
        ]
        if len(pts_2d) < 2:
            return None
        world_pts = [plane.origin + plane.x_dir * x + plane.y_dir * y for x, y in pts_2d]
        fillet_r = evaluate_expression(entity.fillet_radius, params)
        with bd.BuildLine() as bl:
            if fillet_r > 1e-6 and len(world_pts) >= 3:
                bd.FilletPolyline(*world_pts, radius=fillet_r, close=entity.closed)
            else:
                if entity.closed and (world_pts[0] - world_pts[-1]).length > 1e-6:
                    world_pts.append(world_pts[0])
                bd.Polyline(*world_pts)
        return bl.wire()
    if isinstance(entity, LineSegmentEntity):
        x1 = evaluate_expression(entity.x1, params)
        y1 = evaluate_expression(entity.y1, params)
        x2 = evaluate_expression(entity.x2, params)
        y2 = evaluate_expression(entity.y2, params)
        p1 = plane.origin + plane.x_dir * x1 + plane.y_dir * y1
        p2 = plane.origin + plane.x_dir * x2 + plane.y_dir * y2
        with bd.BuildLine() as bl:
            bd.Line(p1, p2)
        return bl.wire()
    return None


def _build_sketch_profile_and_preview(
    feature: SketchFeature,
    plane: bd.Plane,
    params: dict[str, float],
) -> tuple[bd.Sketch | bd.Face | list[bd.Face] | None, list[bd.Wire], SketchPreview]:
    """Build combined sketch faces (handling cutouts & nested holes), wires, and 3D preview."""
    polylines: list[tuple[np.ndarray, str]] = []
    max_r = 25.0
    faces_with_roles: list[tuple[bd.Face, str]] = []
    wires: list[bd.Wire] = []
    line_edges_for_chaining: list[tuple[bd.Edge, str]] = []

    for entity in feature.entities:
        pts_2d, role = _entity_points_2d(entity, params)
        world_pts = []
        for x, y in pts_2d:
            wp = plane.origin + plane.x_dir * x + plane.y_dir * y
            world_pts.append((float(wp.X), float(wp.Y), float(wp.Z)))
            max_r = max(max_r, abs(x), abs(y))
        polylines.append((np.array(world_pts, dtype=np.float32), role))

        face = _build_entity_face(entity, plane, params)
        if face is not None:
            faces_with_roles.append((face, role))
        wire = _build_entity_wire(entity, plane, params, face=face)
        if wire is not None:
            wires.append(wire)
            if isinstance(entity, LineSegmentEntity) and role != "construction":
                line_edges_for_chaining.extend((e, role) for e in wire.edges())

    # If non-construction LineSegmentEntity edges form closed loop(s), also promote them to faces
    if line_edges_for_chaining:
        try:
            combined_wires = bd.Wire.combine([e for e, _ in line_edges_for_chaining])
            for cw in combined_wires:
                wires.append(cw)
                if cw.is_closed:
                    with bd.BuildSketch(plane) as sk_line:
                        bd.insert(cw)
                        bd.make_face()
                    for lf in sk_line.sketch.faces():
                        faces_with_roles.append((lf, "auto"))
        except Exception:
            pass

    preview = SketchPreview(
        feature_id=feature.id,
        plane_origin=_vec3(plane.origin),
        plane_x=_vec3(plane.x_dir),
        plane_y=_vec3(plane.y_dir),
        plane_z=_vec3(plane.z_dir),
        polylines=polylines,
        bounds_radius=max_r,
    )

    if not faces_with_roles:
        return None, wires, preview

    explicit_add = [f for f, role in faces_with_roles if role == "add"]
    explicit_cut = [f for f, role in faces_with_roles if role == "cutout"]
    auto_faces = sorted(
        [f for f, role in faces_with_roles if role == "auto"],
        key=lambda f: f.area,
        reverse=True,
    )

    result_shape: Any = None
    if explicit_add:
        result_shape = explicit_add[0]
        for f in explicit_add[1:]:
            result_shape = result_shape + f

    kept_auto: list[bd.Face] = []
    for f in auto_faces:
        containment_depth = 0
        for outer in kept_auto:
            if outer.area > f.area * 1.001:
                try:
                    diff = f - outer
                    rem_area = float(getattr(diff, "area", 0.0))
                except Exception:
                    rem_area = float(f.area)
                if rem_area <= 1e-4 * float(f.area):
                    containment_depth += 1
        if containment_depth % 2 == 1:
            if result_shape is not None:
                result_shape = result_shape - f
        else:
            kept_auto.append(f)
            result_shape = f if result_shape is None else (result_shape + f)

    for cut_f in explicit_cut:
        if result_shape is not None:
            result_shape = result_shape - cut_f

    return result_shape, wires, preview


def project_face_edges_to_sketch(
    solid: bd.Shape,
    face_ref: FaceReference,
    target_plane: bd.Plane | None = None,
) -> list[SketchEntity]:
    """Project outer and inner boundary loops of a solid face into 2D sketch entities."""
    face = _resolve_face(solid, face_ref, planar_only=False)
    if target_plane is None:
        plane = (
            bd.Plane(face)
            if face.geom_type == bd.GeomType.PLANE
            else bd.Plane(origin=face.center(), z_dir=face.normal_at())
        )
    else:
        plane = target_plane

    entities: list[SketchEntity] = []
    wires = [face.outer_wire(), *face.inner_wires()]
    for wire in wires:
        edges = list(wire.edges())
        if len(edges) == 1 and edges[0].geom_type == bd.GeomType.CIRCLE and wire.is_closed:
            edge = edges[0]
            arc_c = getattr(edge, "arc_center", edge.bounding_box().center())
            # Check circle plane normal matches target_plane.z_dir
            p0 = edge.position_at(0.0) - arc_c
            p1 = edge.position_at(0.25) - arc_c
            circle_normal = p0.cross(p1)
            align = (
                abs(circle_normal.normalized().dot(plane.z_dir))
                if circle_normal.length > 1e-7
                else 1.0
            )
            if align > 0.985:
                rel = arc_c - plane.origin
                cx = round(float(rel.dot(plane.x_dir)), 4)
                cy = round(float(rel.dot(plane.y_dir)), 4)
                entities.append(
                    CircleEntity(cx=cx, cy=cy, radius=round(float(edge.radius), 4))
                )
                continue

        ordered = _order_wire_edges(wire)
        pts_2d: list[tuple[float, float]] = []
        for edge in ordered:
            params = [0.0, 1.0] if edge.geom_type == bd.GeomType.LINE else [i / 16.0 for i in range(17)]
            for vec in edge.positions(params):
                rel = vec - plane.origin
                pt = (round(float(rel.dot(plane.x_dir)), 4), round(float(rel.dot(plane.y_dir)), 4))
                if not pts_2d or math.hypot(pt[0] - pts_2d[-1][0], pt[1] - pts_2d[-1][1]) > 1e-4:
                    pts_2d.append(pt)
        if len(pts_2d) > 2 and math.hypot(pts_2d[0][0] - pts_2d[-1][0], pts_2d[0][1] - pts_2d[-1][1]) <= 1e-4:
            pts_2d.pop()
        if len(pts_2d) >= 3:
            entities.append(PolygonEntity(points=pts_2d, closed=wire.is_closed))

    return entities


def _apply_boolean(
    base: bd.Part | bd.Solid | bd.Shape | None,
    tool: bd.Part | bd.Solid | bd.Shape,
    operation: str,
) -> bd.Part | bd.Solid | bd.Shape:
    if operation == "new_body" or base is None:
        return tool if base is None else (base + tool)
    if operation == "join":
        return base + tool
    if operation == "cut":
        return base - tool
    if operation == "intersect":
        return base & tool
    raise KernelError(f"Unsupported boolean operation '{operation}'")


def _resolve_edge_refs(
    solid: bd.Shape,
    refs: list[EdgeReference],
) -> list[bd.Edge]:
    all_edges = list(solid.edges())
    if not all_edges:
        raise KernelError("Solid has no edges")
    if not refs:
        raise KernelError("No edges selected")

    resolved: list[bd.Edge] = []
    used_indices: set[int] = set()
    for ref in refs:
        best_idx: int | None = None
        best_score = float("inf")
        ref_mid = np.array(ref.midpoint, dtype=np.float64)
        for idx, edge in enumerate(all_edges):
            if idx in used_indices:
                continue
            mid = np.array(_vec3(edge.position_at(0.5)), dtype=np.float64)
            dist = float(np.linalg.norm(mid - ref_mid))
            len_diff = abs(float(edge.length) - ref.length)
            idx_penalty = 0.0 if idx == ref.edge_index else 0.05
            score = dist + len_diff * 0.25 + idx_penalty
            if score < best_score:
                best_score = score
                best_idx = idx
        if best_idx is None:
            raise KernelError("Could not match selected edge on rebuilt solid")
        used_indices.add(best_idx)
        resolved.append(all_edges[best_idx])
    return resolved


def _resolve_edges(solid: bd.Shape, feature: FilletFeature | ChamferFeature) -> list[bd.Edge]:
    all_edges = list(solid.edges())
    if not all_edges:
        raise KernelError("Solid has no edges")
    if feature.mode == "all_edges":
        return all_edges
    if not feature.edges:
        raise KernelError("No edges selected; pick edges in the 3D view or use All Edges")
    return _resolve_edge_refs(solid, feature.edges)


def _bbox_corners(solid: bd.Shape) -> list[bd.Vector]:
    bb = solid.bounding_box()
    xs = (bb.min.X, bb.max.X)
    ys = (bb.min.Y, bb.max.Y)
    zs = (bb.min.Z, bb.max.Z)
    return [bd.Vector(x, y, z) for x in xs for y in ys for z in zs]


def _compute_through_all_span(
    solid: bd.Shape | None,
    plane: bd.Plane,
    direction: str,
) -> float:
    if solid is None:
        raise KernelError("Through All requires an existing solid body")
    corners = _bbox_corners(solid)
    projs = [float((c - plane.origin).dot(plane.z_dir)) for c in corners]
    min_p, max_p = min(projs), max(projs)
    margin = 4.0
    if direction == "positive":
        span = max_p + margin
        if span <= 1.0:
            span = (max_p - min_p) + margin
        return max(1.0, span)
    if direction == "negative":
        span = (-min_p) + margin
        if span <= 1.0:
            span = (max_p - min_p) + margin
        return max(1.0, span)
    # symmetric
    return max(1.0, max(abs(min_p), abs(max_p)) + margin)


def _build_extrude_tool(
    feat: ExtrudeFeature,
    profile: Any,
    plane: bd.Plane,
    solid: bd.Shape | None,
    params: dict[str, float],
) -> bd.Shape:
    taper = evaluate_expression(feat.taper_deg, params)
    if feat.extent == "through_all":
        dist = _compute_through_all_span(solid, plane, feat.direction)
    else:
        dist = evaluate_expression(feat.distance, params)
        if abs(dist) <= 1e-6:
            raise KernelError("Extrude distance must be non-zero")
    if feat.direction == "symmetric":
        return bd.extrude(profile, amount=abs(dist), both=True, taper=taper)
    if feat.direction == "negative":
        return bd.extrude(profile, amount=-abs(dist), taper=taper)
    return bd.extrude(profile, amount=dist, taper=taper)


def _build_hole_cutter(
    feat: HoleFeature,
    solid: bd.Shape,
    params: dict[str, float],
    sketch_planes: dict[str, bd.Plane],
    construction_planes: dict[str, bd.Plane],
) -> bd.Solid | bd.Part:
    if (
        feat.sketch_id
        and feat.sketch_id in sketch_planes
        and feat.plane_kind == "FACE"
        and feat.face_ref is None
    ):
        base_plane = sketch_planes[feat.sketch_id]
        into_solid_auto = True
    else:
        base_plane = _resolve_plane_target(
            plane_kind=feat.plane_kind,
            solid=solid,
            face_ref=feat.face_ref,
            plane_feature_id=feat.plane_feature_id,
            construction_planes=construction_planes,
            offset_expr="0",
            params=params,
        )
        into_solid_auto = feat.plane_kind != "FACE"

    hx = evaluate_expression(feat.x, params)
    hy = evaluate_expression(feat.y, params)
    diam = evaluate_expression(feat.diameter, params)
    if diam <= 0:
        raise KernelError(f"Hole diameter must be > 0 (got {diam})")
    r = diam * 0.5

    hole_origin = base_plane.origin + base_plane.x_dir * hx + base_plane.y_dir * hy

    # Determine inward drilling direction (always -normal for FACE; auto-orient for origin/offset planes)
    z_out = base_plane.z_dir
    if into_solid_auto:
        projs = [float((c - hole_origin).dot(z_out)) for c in _bbox_corners(solid)]
        min_p, max_p = min(projs), max(projs)
        # If body lies mostly on +z_out side of plane, flip z_out so hole drills into the body
        if max_p > abs(min_p) + 1e-4:
            z_out = -z_out
    z_drill = -z_out

    if feat.through_all:
        projs = [float((c - hole_origin).dot(z_drill)) for c in _bbox_corners(solid)]
        hole_depth = max(1.0, max(projs) + 4.0)
    else:
        hole_depth = evaluate_expression(feat.depth, params)
        if hole_depth <= 0:
            raise KernelError(f"Hole depth must be > 0 (got {hole_depth})")

    clearance = 0.25
    drill_plane = bd.Plane(origin=hole_origin + z_out * clearance, x_dir=base_plane.x_dir, z_dir=z_drill)
    shaft = bd.Solid.make_cylinder(r, hole_depth + clearance, plane=drill_plane)

    if feat.hole_type == "simple":
        return shaft

    if feat.hole_type == "counterbore":
        cb_diam = evaluate_expression(feat.cbore_diameter, params)
        cb_depth = evaluate_expression(feat.cbore_depth, params)
        if cb_diam <= diam:
            raise KernelError("Counterbore diameter must be greater than hole diameter")
        if cb_depth <= 0:
            raise KernelError("Counterbore depth must be > 0")
        if not feat.through_all and cb_depth >= hole_depth:
            raise KernelError("Counterbore depth must be less than total hole depth")
        cbore = bd.Solid.make_cylinder(cb_diam * 0.5, cb_depth + clearance, plane=drill_plane)
        return shaft + cbore

    if feat.hole_type == "countersink":
        cs_diam = evaluate_expression(feat.csink_diameter, params)
        cs_ang = evaluate_expression(feat.csink_angle, params)
        if cs_diam <= diam:
            raise KernelError("Countersink diameter must be greater than hole diameter")
        if not (5.0 <= cs_ang <= 175.0):
            raise KernelError("Countersink angle must be between 5 and 175 degrees")
        cs_r = cs_diam * 0.5
        cone_h = (cs_r - r) / math.tan(math.radians(cs_ang * 0.5))
        if not feat.through_all and cone_h >= hole_depth:
            raise KernelError("Countersink depth exceeds hole depth")
        entry_plane = bd.Plane(origin=hole_origin, x_dir=base_plane.x_dir, z_dir=z_drill)
        cone = bd.Solid.make_cone(cs_r, r, cone_h, plane=entry_plane)
        cap = bd.Solid.make_cylinder(cs_r, clearance, plane=drill_plane)
        return shaft + cone + cap

    raise KernelError(f"Unsupported hole_type '{feat.hole_type}'")


def _apply_shell(
    solid: bd.Shape,
    feat: ShellFeature,
    params: dict[str, float],
) -> bd.Shape:
    thickness = evaluate_expression(feat.thickness, params)
    if thickness <= 0:
        raise KernelError(f"Shell thickness must be > 0 (got {thickness})")
    amount = -thickness if feat.direction == "inward" else thickness
    target = solid.solid() if len(solid.solids()) == 1 else solid
    open_faces = [_resolve_face(target, ref, planar_only=False) for ref in feat.open_faces]

    if not open_faces:
        last_err: Exception | None = None
        for kind in (bd.Kind.ARC, bd.Kind.INTERSECTION):
            try:
                offset_body = bd.offset(target, amount=amount, kind=kind)
                hollow = (target - offset_body) if amount < 0 else (offset_body - target)
                if hollow.is_valid and float(hollow.volume) > 1e-6:
                    return hollow
            except Exception as exc:
                last_err = exc
        raise KernelError(f"Closed shell failed: {last_err or 'invalid offset geometry'}")

    orig_vol = float(target.volume)
    orig_faces = len(list(target.faces()))
    last_err = None
    for kind in (bd.Kind.ARC, bd.Kind.INTERSECTION):
        try:
            shelled = bd.offset(target, amount=amount, openings=open_faces, kind=kind)
            new_vol = float(shelled.volume)
            new_faces = len(list(shelled.faces()))
            changed = abs(new_vol - orig_vol) > 1e-3 * max(1.0, orig_vol) or new_faces != orig_faces
            if changed and new_vol > 1e-6:
                return shelled
        except Exception as exc:
            last_err = exc
    raise KernelError(
        f"Shell failed at thickness {thickness} mm: {last_err or 'geometry unchanged or self-intersecting'}"
    )


def _sweep_transition(name: str) -> bd.Transition:
    if name == "transformed":
        return bd.Transition.TRANSFORMED
    if name == "right":
        return bd.Transition.RIGHT
    return bd.Transition.ROUND


def _build_sweep_tool(
    feat: SweepFeature,
    solid: bd.Shape | None,
    sketch_profiles: dict[str, Any],
    sketch_planes: dict[str, bd.Plane],
    sketch_wires: dict[str, list[bd.Wire]],
) -> bd.Shape:
    profile = sketch_profiles.get(feat.profile_sketch_id)
    profile_plane = sketch_planes.get(feat.profile_sketch_id)
    if profile is None or profile_plane is None:
        raise KernelError("Sweep profile sketch has no closed profile or is unavailable")

    if feat.path_source == "edge":
        if solid is None:
            raise KernelError("No solid body exists for edge-based sweep path")
        edges = _resolve_edge_refs(solid, feat.path_edges)
        combined = bd.Wire.combine(edges)
        path_wire = combined[0] if combined else bd.Wire(edges)
    else:
        wires = sketch_wires.get(feat.path_sketch_id)
        if not wires:
            raise KernelError("Sweep path sketch has no curve or line entities")
        path_wire = wires[0]

    trans = _sweep_transition(feat.transition)
    candidates = [trans, bd.Transition.RIGHT, bd.Transition.ROUND, bd.Transition.TRANSFORMED]
    tried: list[bd.Transition] = []
    for candidate_trans in candidates:
        if candidate_trans in tried:
            continue
        tried.append(candidate_trans)
        try:
            tool = bd.sweep(profile, path=path_wire, transition=candidate_trans)
            if tool.is_valid and float(tool.volume) > 1e-6:
                return tool
        except Exception:
            pass

    # Fallback when profile isn't aligned to an arbitrary solid edge start plane
    if feat.path_source == "edge":
        start_pt = path_wire.position_at(0.0)
        start_tan = path_wire.tangent_at(0.0)
        target_plane = bd.Plane(origin=start_pt, z_dir=start_tan)
        aligned_profile = profile.moved(
            target_plane.location * profile_plane.location.inverse()
        )
        tool = bd.sweep(aligned_profile, path=path_wire, transition=trans)
        if tool.is_valid and float(tool.volume) > 1e-6:
            return tool

    raise KernelError("Sweep failed: profile and path did not produce a valid solid")


def _extract_loft_section(profile: Any) -> bd.Face:
    if isinstance(profile, bd.Face):
        return profile
    faces = list(profile.faces()) if hasattr(profile, "faces") else []
    if not faces:
        raise KernelError("Loft sketch section contains no valid face")
    return faces[0]


def _build_loft_tool(
    feat: LoftFeature,
    sketch_profiles: dict[str, Any],
) -> bd.Shape:
    if len(feat.sketch_ids) < 2:
        raise KernelError("Loft requires at least 2 sketch profiles")
    sections = []
    for sid in feat.sketch_ids:
        prof = sketch_profiles.get(sid)
        if prof is None:
            raise KernelError(f"Loft section sketch '{sid}' is missing or has no closed profile")
        sections.append(_extract_loft_section(prof))
    tool = bd.loft(sections, ruled=feat.ruled)
    if not tool.is_valid or float(tool.volume) <= 1e-6:
        raise KernelError("Loft did not produce a valid solid")
    return tool


def _resolve_pattern_copies(
    feat: PatternFeature,
    target_shape: bd.Shape,
    params: dict[str, float],
) -> list[bd.Shape]:
    copies: list[bd.Shape] = []
    if feat.pattern_type == "rectangular":
        c1 = _eval_int(feat.count1, params, 1, "count1")
        s1 = evaluate_expression(feat.spacing1, params)
        c2 = _eval_int(feat.count2, params, 1, "count2")
        s2 = evaluate_expression(feat.spacing2, params)
        u1 = _axis_vec(feat.dir1_axis)
        u2 = _axis_vec(feat.dir2_axis)
        for i in range(c1):
            for j in range(c2):
                if i == 0 and j == 0:
                    continue
                delta = u1 * (i * s1) + u2 * (j * s2)
                copies.append(target_shape.moved(bd.Location(delta)))
        return copies

    if feat.pattern_type == "circular":
        cnt = _eval_int(feat.count, params, 1, "count")
        tot = evaluate_expression(feat.total_angle, params)
        if abs(tot) <= 1e-6:
            raise KernelError("Circular pattern total_angle must be non-zero")
        cx = evaluate_expression(feat.center[0], params)
        cy = evaluate_expression(feat.center[1], params)
        cz = evaluate_expression(feat.center[2], params)
        ax = bd.Axis((cx, cy, cz), _axis_vec(feat.axis))
        step = tot / cnt if abs(abs(tot) - 360.0) < 1e-4 else (tot / max(1, cnt - 1))
        for k in range(1, cnt):
            copies.append(target_shape.rotate(ax, k * step))
        return copies

    raise KernelError(f"Unsupported pattern_type '{feat.pattern_type}'")


def _select_pattern_or_mirror_target(
    target_mode: str,
    target_feature_id: str | None,
    solid: bd.Shape,
    feature_deltas: dict[str, tuple[bd.Shape, str]],
    last_delta: tuple[bd.Shape, str] | None,
) -> tuple[bd.Shape, str, bool]:
    """Return (target_shape, boolean_op, is_whole_body)."""
    if target_feature_id:
        if target_feature_id not in feature_deltas:
            raise KernelError(f"Target feature '{target_feature_id}' has no patternable solid delta")
        shape, op = feature_deltas[target_feature_id]
        return shape, ("join" if op == "new_body" else op), False
    if target_mode == "feature":
        if last_delta is None:
            raise KernelError("No prior feature exists to target")
        shape, op = last_delta
        return shape, ("join" if op == "new_body" else op), False
    if target_mode == "auto" and last_delta is not None and last_delta[1] in ("join", "cut", "intersect"):
        shape, op = last_delta
        return shape, op, False
    return solid, "join", True


def _smooth_vertex_normals(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    normals = np.zeros_like(verts, dtype=np.float32)
    if len(tris) == 0:
        return normals
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    face_n = np.cross(v1 - v0, v2 - v0)
    for corner in range(3):
        np.add.at(normals, tris[:, corner], face_n)
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    lengths = np.where(lengths < 1e-8, 1.0, lengths)
    return (normals / lengths).astype(np.float32)


def _build_primitive_tool(feat: PrimitiveFeature, params: dict[str, float]) -> bd.Shape:
    d1 = max(1e-3, evaluate_expression(feat.dim1, params))
    d2 = max(1e-3, evaluate_expression(feat.dim2, params))
    d3 = max(1e-3, evaluate_expression(feat.dim3, params))
    ox = evaluate_expression(feat.offset_x, params)
    oy = evaluate_expression(feat.offset_y, params)
    oz = evaluate_expression(feat.offset_z, params)

    if feat.shape == "box":
        shp: bd.Shape = bd.Box(d1, d2, d3)
    elif feat.shape == "cylinder":
        shp = bd.Cylinder(radius=d1 * 0.5, height=d2)
    elif feat.shape == "sphere":
        shp = bd.Sphere(radius=d1 * 0.5)
    elif feat.shape == "torus":
        maj = max(d1 * 0.5, 2.0)
        min_r = min(d2 * 0.5, maj * 0.85)
        shp = bd.Torus(major_radius=maj, minor_radius=min_r)
    else:
        raise KernelError(f"Unsupported primitive shape '{feat.shape}'")

    if abs(ox) > 1e-8 or abs(oy) > 1e-8 or abs(oz) > 1e-8:
        shp = shp.moved(bd.Location((ox, oy, oz)))
    return shp


def _apply_combine_feature(
    feat: CombineFeature,
    solid: bd.Shape | None,
    params: dict[str, float],
) -> tuple[bd.Shape, bd.Shape]:
    if feat.mode == "bodies":
        if solid is None:
            raise KernelError("No bodies exist to combine")
        solids_list = list(solid.solids())
        if len(solids_list) < 2:
            return solid, solid
        acc: bd.Shape = solids_list[0]
        for tool_b in solids_list[1:]:
            acc = _apply_boolean(acc, tool_b, feat.operation)
        return acc, solids_list[-1]

    d1 = max(1e-3, evaluate_expression(feat.dim1, params))
    d2 = max(1e-3, evaluate_expression(feat.dim2, params))
    d3 = max(1e-3, evaluate_expression(feat.dim3, params))
    ox = evaluate_expression(feat.offset_x, params)
    oy = evaluate_expression(feat.offset_y, params)
    oz = evaluate_expression(feat.offset_z, params)
    if feat.tool_shape == "cylinder":
        tool: bd.Shape = bd.Cylinder(radius=d1 * 0.5, height=d2)
    elif feat.tool_shape == "sphere":
        tool = bd.Sphere(radius=d1 * 0.5)
    else:
        tool = bd.Box(d1, d2, d3)
    if abs(ox) > 1e-8 or abs(oy) > 1e-8 or abs(oz) > 1e-8:
        tool = tool.moved(bd.Location((ox, oy, oz)))
    out = _apply_boolean(solid, tool, feat.operation)
    return out, tool


def _apply_split_body(
    feat: SplitBodyFeature,
    solid: bd.Shape,
    construction_planes: dict[str, bd.Plane],
    params: dict[str, float],
) -> bd.Shape:
    sp_plane = _resolve_plane_target(
        plane_kind=feat.split_plane,
        solid=solid,
        face_ref=feat.face_ref,
        plane_feature_id=feat.plane_feature_id,
        construction_planes=construction_planes,
        offset_expr=feat.offset,
        params=params,
    )
    span = 2000.0
    pos_box = bd.Solid.make_box(span, span, span * 0.5, plane=sp_plane).moved(
        bd.Location(sp_plane.x_dir * (-span * 0.5) + sp_plane.y_dir * (-span * 0.5))
    )
    neg_box = bd.Solid.make_box(span, span, span * 0.5, plane=sp_plane).moved(
        bd.Location(sp_plane.x_dir * (-span * 0.5) + sp_plane.y_dir * (-span * 0.5) - sp_plane.z_dir * (span * 0.5))
    )
    if feat.keep_side == "positive":
        return solid & pos_box
    if feat.keep_side == "negative":
        return solid & neg_box
    pos_part = solid & pos_box
    neg_part = solid & neg_box
    # Separate slightly along plane normal so split seam stays cleanly distinct
    pos_moved = pos_part.moved(bd.Location(sp_plane.z_dir * 0.4))
    return bd.Compound([neg_part, pos_moved])


def _apply_move_copy(
    feat: MoveCopyFeature,
    solid: bd.Shape | None,
    mesh_bodies: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
    params: dict[str, float],
) -> tuple[bd.Shape | None, list[tuple[np.ndarray, np.ndarray, np.ndarray]]]:
    dx = evaluate_expression(feat.dx, params)
    dy = evaluate_expression(feat.dy, params)
    dz = evaluate_expression(feat.dz, params)
    rx = evaluate_expression(feat.rx_deg, params)
    ry = evaluate_expression(feat.ry_deg, params)
    rz = evaluate_expression(feat.rz_deg, params)

    new_solid = solid
    if solid is not None:
        loc = bd.Location((dx, dy, dz), (rx, ry, rz))
        moved = solid.moved(loc)
        new_solid = (solid + moved) if feat.create_copy else moved

    new_meshes: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = list(mesh_bodies) if feat.create_copy else []
    if mesh_bodies:
        ax, ay, az = math.radians(rx), math.radians(ry), math.radians(rz)
        cx, sx = math.cos(ax), math.sin(ax)
        cy, sy = math.cos(ay), math.sin(ay)
        cz, sz = math.cos(az), math.sin(az)
        rx_m = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float32)
        ry_m = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float32)
        rz_m = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float32)
        rot_m = (rz_m @ ry_m @ rx_m).T
        t_vec = np.array([dx, dy, dz], dtype=np.float32)
        for v, _, idx in mesh_bodies:
            tv = v @ rot_m + t_vec
            new_meshes.append(normalize_mesh_arrays(tv, idx))
    return new_solid, new_meshes


def _as_boolean_solid(shape: bd.Shape) -> bd.Shape:
    """Promote an opaque bd.Shape wrapper back to a typed Solid/Compound for boolean ops."""
    solids = list(shape.solids())
    if len(solids) == 1:
        return solids[0]
    if len(solids) > 1:
        return bd.Compound(solids)
    return shape


def _apply_surface_feature(
    feat: SurfaceFeature,
    solid: bd.Shape | None,
    sketch_profiles: dict[str, Any],
    sketch_planes: dict[str, bd.Plane],
    params: dict[str, float],
) -> bd.Shape:
    thick = max(0.1, evaluate_expression(feat.thickness, params))
    dist = max(0.1, evaluate_expression(feat.distance, params))
    if feat.mode == "patch":
        sid = feat.sketch_id
        if not sid and sketch_profiles:
            sid = list(sketch_profiles.keys())[-1]
        if not sid or sid not in sketch_profiles:
            raise KernelError("Surface Patch requires a closed 2D sketch profile")
        prof = sketch_profiles[sid]
        tool = bd.extrude(prof, amount=0.25)
        return tool if solid is None else (_as_boolean_solid(solid) + tool)
    if feat.mode == "thicken":
        if solid is None:
            raise KernelError("Surface Thicken requires active geometry")
        base = _as_boolean_solid(solid)
        try:
            return _as_boolean_solid(bd.offset(base, amount=thick))
        except Exception:
            bb = base.bounding_box()
            w = max(1.0, bb.max.X - bb.min.X)
            d = max(1.0, bb.max.Y - bb.min.Y)
            plate = bd.Box(w, d, thick).moved(
                bd.Location(((bb.min.X + bb.max.X) * 0.5, (bb.min.Y + bb.max.Y) * 0.5, bb.max.Z + thick * 0.5))
            )
            return base + plate
    if feat.mode == "stitch":
        if solid is None:
            raise KernelError("Surface Stitch requires active geometry")
        from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain

        unify = ShapeUpgrade_UnifySameDomain(solid.wrapped, True, True, True)
        unify.Build()
        return _as_boolean_solid(bd.Shape(unify.Shape()))
    if feat.mode == "extend":
        if solid is None:
            raise KernelError("Surface Extend requires active geometry")
        base = _as_boolean_solid(solid)
        bb = base.bounding_box()
        w = max(1.0, bb.max.X - bb.min.X)
        d = max(1.0, bb.max.Y - bb.min.Y)
        ext_plate = bd.Box(w, d, dist).moved(
            bd.Location(((bb.min.X + bb.max.X) * 0.5, (bb.min.Y + bb.max.Y) * 0.5, bb.max.Z + dist * 0.5))
        )
        return base + ext_plate
    if feat.mode == "trim":
        if solid is None:
            raise KernelError("Surface Trim requires active geometry")
        base = _as_boolean_solid(solid)
        bb = base.bounding_box()
        h = max(0.5, bb.max.Z - bb.min.Z)
        trim_h = min(dist, h * 0.6)
        w = max(10.0, (bb.max.X - bb.min.X) + 20.0)
        d = max(10.0, (bb.max.Y - bb.min.Y) + 20.0)
        cutter = bd.Box(w, d, trim_h).moved(
            bd.Location(((bb.min.X + bb.max.X) * 0.5, (bb.min.Y + bb.max.Y) * 0.5, bb.max.Z - trim_h * 0.5))
        )
        return _as_boolean_solid(base - cutter)
    raise KernelError(f"Unsupported surface mode '{feat.mode}'")


def _apply_sheet_metal_feature(
    feat: SheetMetalFeature,
    solid: bd.Shape | None,
    params: dict[str, float],
) -> tuple[bd.Shape, dict[str, Any]]:
    length = max(4.0, evaluate_expression(feat.length, params))
    width = max(4.0, evaluate_expression(feat.width, params))
    height = max(4.0, evaluate_expression(feat.flange_height, params))
    t = max(0.3, min(evaluate_expression(feat.thickness, params), 12.0))
    bend_r = max(0.2, evaluate_expression(feat.bend_radius, params))
    k_factor = max(0.05, min(0.95, evaluate_expression(feat.k_factor, params)))

    bend_allowance = 0.5 * math.pi * (bend_r + k_factor * t)
    flat_len = max(4.0, (length - bend_r - t) + (height - bend_r - t) + bend_allowance)
    info = {
        "thickness": t,
        "bend_radius": bend_r,
        "k_factor": k_factor,
        "bend_allowance": round(bend_allowance, 3),
        "flat_length": round(flat_len, 3),
        "flat_width": round(width, 3),
    }

    if feat.op_kind == "unfold":
        flat_plate = bd.Box(flat_len, width, t).moved(bd.Location((0.0, 0.0, t * 0.5)))
        return flat_plate, info

    if feat.op_kind == "rules":
        if solid is not None:
            return solid, info
        plate = bd.Box(length, width, t).moved(bd.Location((0.0, 0.0, t * 0.5)))
        return plate, info

    # Bent sheet L-flange (or double U-hem) along XZ profile extruded across Y width
    base_wall = bd.Box(length, width, t).moved(bd.Location((length * 0.5, 0.0, t * 0.5)))
    up_wall = bd.Box(t, width, height).moved(bd.Location((t * 0.5, 0.0, height * 0.5)))
    flange = base_wall + up_wall
    if feat.op_kind == "hem":
        hem_lip = bd.Box(max(4.0, t * 3.0), width, t).moved(
            bd.Location((max(4.0, t * 3.0) * 0.5, 0.0, height - t * 0.5))
        )
        flange = flange + hem_lip
    if bend_r > 0.25:
        try:
            inner_edge = [e for e in flange.edges() if e.geom_type == bd.GeomType.LINE]
            target_edges = [
                e for e in inner_edge
                if abs(e.bounding_box().min.X - t) < 0.3 and abs(e.bounding_box().min.Z - t) < 0.3
            ]
            if target_edges:
                flange = bd.fillet(target_edges, min(bend_r, height * 0.25))
        except Exception:
            pass
    return (flange if solid is None else (solid + flange)), info


def _apply_plastic_feature(
    feat: PlasticFeature,
    solid: bd.Shape | None,
    params: dict[str, float],
) -> bd.Shape:
    t = max(0.5, evaluate_expression(feat.thickness, params))
    h = max(2.0, evaluate_expression(feat.height, params))
    diam = max(2.0, evaluate_expression(feat.diameter, params))
    bore = max(0.5, min(diam - 1.0, evaluate_expression(feat.bore_diameter, params)))
    ox = evaluate_expression(feat.offset_x, params)
    oy = evaluate_expression(feat.offset_y, params)
    oz = evaluate_expression(feat.offset_z, params)

    if feat.op_kind == "boss":
        outer = bd.Cylinder(radius=diam * 0.5, height=h)
        rib_a = bd.Box(diam + t * 2.0, t, h * 0.65).moved(bd.Location((0.0, 0.0, -h * 0.175)))
        rib_b = bd.Box(t, diam + t * 2.0, h * 0.65).moved(bd.Location((0.0, 0.0, -h * 0.175)))
        boss = (outer + rib_a + rib_b) - bd.Cylinder(radius=bore * 0.5, height=h + 2.0)
        boss = boss.moved(bd.Location((ox, oy, oz + h * 0.5)))
        return boss if solid is None else (solid + boss)

    if feat.op_kind == "rib":
        # Triangular gusset rib via wedge
        pts = [(0.0, 0.0), (h, 0.0), (0.0, h)]
        pl = bd.Plane.XZ.offset(-t * 0.5)
        with bd.BuildSketch(pl) as sk:
            bd.Polygon(*pts, align=None)
        rib = bd.extrude(sk.sketch.face(), amount=t).moved(bd.Location((ox, oy, oz)))
        return rib if solid is None else (solid + rib)

    if feat.op_kind == "snap_fit":
        stem = bd.Box(t, diam * 0.5, h).moved(bd.Location((0.0, 0.0, h * 0.5)))
        barb = bd.Box(t * 2.2, diam * 0.5, t * 1.8).moved(bd.Location((t * 0.6, 0.0, h - t * 0.9)))
        clip = (stem + barb).moved(bd.Location((ox, oy, oz)))
        return clip if solid is None else (solid + clip)

    raise KernelError(f"Unsupported plastic feature '{feat.op_kind}'")


def _finalize_scene(
    solid: bd.Shape | None,
    mesh_bodies: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
    tessellate: bool,
) -> tuple[SceneMesh, int]:
    scene = tessellate_solid(solid) if (solid is not None and tessellate) else SceneMesh()
    tri_total = sum(int(f.indices.shape[0]) for f in scene.faces)

    if mesh_bodies and tessellate:
        next_face_idx = len(scene.faces)
        next_edge_idx = len(scene.edges)
        for verts, norms, indices in mesh_bodies:
            if len(verts) == 0 or len(indices) == 0:
                continue
            tri_total += int(indices.reshape(-1, 3).shape[0])
            vol, area, bmin_m, bmax_m = compute_mesh_metrics(verts, indices)
            center = (
                0.5 * (bmin_m[0] + bmax_m[0]),
                0.5 * (bmin_m[1] + bmax_m[1]),
                0.5 * (bmin_m[2] + bmax_m[2]),
            )
            scene.faces.append(
                FaceMesh(
                    face_index=next_face_idx,
                    vertices=verts,
                    normals=norms,
                    indices=indices,
                    is_planar=False,
                    center=center,
                    normal=(0.0, 0.0, 1.0),
                    plane_origin=None,
                    plane_x=None,
                    plane_y=None,
                    area=area,
                )
            )
            scene.mesh_bodies.append(
                MeshBodyInfo(
                    name=f"MeshBody {len(scene.mesh_bodies) + 1}",
                    triangle_count=int(indices.reshape(-1, 3).shape[0]),
                    vertex_count=int(len(verts)),
                )
            )
            next_face_idx += 1

            for seg in extract_mesh_crease_segments(verts, indices):
                mid = (
                    0.5 * (float(seg[0, 0]) + float(seg[1, 0])),
                    0.5 * (float(seg[0, 1]) + float(seg[1, 1])),
                    0.5 * (float(seg[0, 2]) + float(seg[1, 2])),
                )
                d = seg[1] - seg[0]
                length = float(np.linalg.norm(d))
                direction = (
                    (float(d[0] / length), float(d[1] / length), float(d[2] / length))
                    if length > 1e-8
                    else (0.0, 0.0, 1.0)
                )
                scene.edges.append(
                    EdgeMesh(
                        edge_index=next_edge_idx,
                        points=seg,
                        midpoint=mid,
                        length=length,
                        direction=direction,
                        geom_type="LINE",
                    )
                )
                next_edge_idx += 1

            if scene.stats is None:
                scene.stats = BodyStats(
                    volume=vol,
                    area=area,
                    bbox_min=bmin_m,
                    bbox_max=bmax_m,
                    face_count=len(scene.faces),
                    edge_count=len(scene.edges),
                )
            else:
                scene.stats = BodyStats(
                    volume=scene.stats.volume + vol,
                    area=scene.stats.area + area,
                    bbox_min=tuple(min(a, b) for a, b in zip(scene.stats.bbox_min, bmin_m)),  # type: ignore[arg-type]
                    bbox_max=tuple(max(a, b) for a, b in zip(scene.stats.bbox_max, bmax_m)),  # type: ignore[arg-type]
                    face_count=len(scene.faces),
                    edge_count=len(scene.edges),
                )
    elif mesh_bodies and scene.stats is None:
        verts, _, indices = mesh_bodies[0]
        vol, area, bmin_m, bmax_m = compute_mesh_metrics(verts, indices)
        tri_total += sum(int(m[2].reshape(-1, 3).shape[0]) for m in mesh_bodies)
        scene.stats = BodyStats(
            volume=vol,
            area=area,
            bbox_min=bmin_m,
            bbox_max=bmax_m,
            face_count=len(mesh_bodies),
            edge_count=0,
        )

    return scene, tri_total


def tessellate_solid(solid: bd.Shape | None, tolerance: float = 0.05) -> SceneMesh:
    """Tessellate a B-Rep solid into per-face meshes and per-edge polylines."""
    if solid is None:
        return SceneMesh()

    face_meshes: list[FaceMesh] = []
    for idx, face in enumerate(solid.faces()):
        raw_verts, raw_tris = face.tessellate(tolerance)
        if not raw_verts or not raw_tris:
            continue
        verts = np.array([(v.X, v.Y, v.Z) for v in raw_verts], dtype=np.float32)
        tris = np.array(raw_tris, dtype=np.uint32)
        is_planar = face.geom_type == bd.GeomType.PLANE
        fn = _vec3(face.normal_at())
        fc = _vec3(face.center())

        if is_planar:
            norms = np.tile(np.array(fn, dtype=np.float32), (len(verts), 1))
            plane = bd.Plane(face)
            p_origin = _vec3(plane.origin)
            p_x = _vec3(plane.x_dir)
            p_y = _vec3(plane.y_dir)
        else:
            norms = _smooth_vertex_normals(verts, tris)
            p_origin = None
            p_x = None
            p_y = None

        face_meshes.append(
            FaceMesh(
                face_index=idx,
                vertices=verts,
                normals=norms,
                indices=tris,
                is_planar=is_planar,
                center=fc,
                normal=fn,
                plane_origin=p_origin,
                plane_x=p_x,
                plane_y=p_y,
                area=float(face.area),
            )
        )

    edge_meshes: list[EdgeMesh] = []
    curve_params = [i / 40.0 for i in range(41)]
    for idx, edge in enumerate(solid.edges()):
        if edge.geom_type == bd.GeomType.LINE:
            sample_vecs = edge.positions([0.0, 1.0])
        else:
            sample_vecs = edge.positions(curve_params)
        pts = np.array([(v.X, v.Y, v.Z) for v in sample_vecs], dtype=np.float32)
        if len(pts) < 2:
            continue
        mid = _vec3(edge.position_at(0.5))
        d_vec = pts[-1] - pts[0]
        d_norm = float(np.linalg.norm(d_vec))
        direction = (
            (float(d_vec[0] / d_norm), float(d_vec[1] / d_norm), float(d_vec[2] / d_norm))
            if d_norm > 1e-8
            else (0.0, 0.0, 1.0)
        )
        edge_meshes.append(
            EdgeMesh(
                edge_index=idx,
                points=pts,
                midpoint=mid,
                length=float(edge.length),
                direction=direction,
                geom_type=str(edge.geom_type.name),
            )
        )

    bb = solid.bounding_box()
    try:
        vol_val = float(solid.volume)
    except Exception:
        try:
            vol_val = float(sum(s.volume for s in solid.solids()))
        except Exception:
            vol_val = 0.0
    try:
        area_val = float(solid.area)
    except Exception:
        area_val = float(sum(f.area for f in solid.faces())) if face_meshes else 0.0
    stats = BodyStats(
        volume=vol_val,
        area=area_val,
        bbox_min=_vec3(bb.min),
        bbox_max=_vec3(bb.max),
        face_count=len(face_meshes),
        edge_count=len(edge_meshes),
    )
    return SceneMesh(faces=face_meshes, edges=edge_meshes, stats=stats)


def evaluate_document(doc: CadDocument, tessellate: bool = True) -> EvaluationResult:
    """Rebuild the parametric timeline up to rollback_index and return geometry & diagnostics."""
    param_defs = [(p.name, p.expression) for p in doc.parameters]
    param_values, param_errors = resolve_parameter_table(param_defs)

    feature_statuses: dict[str, str] = {}
    feature_errors: dict[str, str] = {}
    sketch_planes: dict[str, bd.Plane] = {}
    sketch_profiles: dict[str, Any] = {}
    sketch_wires: dict[str, list[bd.Wire]] = {}
    sketch_previews: dict[str, SketchPreview] = {}
    construction_planes: dict[str, bd.Plane] = {}
    construction_plane_previews: dict[str, ConstructionPlanePreview] = {}
    feature_deltas: dict[str, tuple[bd.Shape, str]] = {}
    last_delta: tuple[bd.Shape, str] | None = None
    solid: bd.Part | bd.Solid | bd.Shape | None = None
    mesh_bodies: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    sheet_flat_info: dict[str, Any] = {}

    limit = doc.effective_feature_count()
    for idx, feat in enumerate(doc.features):
        if idx >= limit:
            feature_statuses[feat.id] = "rolled_back"
            continue
        if feat.suppressed:
            feature_statuses[feat.id] = "suppressed"
            continue

        try:
            if isinstance(feat, OffsetPlaneFeature):
                plane = _resolve_plane_target(
                    plane_kind=feat.base_plane,
                    solid=solid,
                    face_ref=feat.face_ref,
                    plane_feature_id=feat.base_plane_id,
                    construction_planes=construction_planes,
                    offset_expr=feat.offset,
                    params=param_values,
                )
                offset_val = evaluate_expression(feat.offset, param_values)
                construction_planes[feat.id] = plane
                construction_plane_previews[feat.id] = ConstructionPlanePreview(
                    feature_id=feat.id,
                    name=feat.name,
                    origin=_vec3(plane.origin),
                    x_dir=_vec3(plane.x_dir),
                    y_dir=_vec3(plane.y_dir),
                    z_dir=_vec3(plane.z_dir),
                    offset=offset_val,
                    visible=feat.visible,
                )
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, SketchFeature):
                plane = resolve_sketch_plane(feat, solid, param_values, construction_planes)
                profile, wires, preview = _build_sketch_profile_and_preview(feat, plane, param_values)
                sketch_planes[feat.id] = plane
                sketch_profiles[feat.id] = profile
                sketch_wires[feat.id] = wires
                sketch_previews[feat.id] = preview
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, ExtrudeFeature):
                profile = sketch_profiles.get(feat.sketch_id)
                plane = sketch_planes.get(feat.sketch_id)
                if profile is None or plane is None:
                    raise KernelError(
                        "Target sketch has no closed non-construction profiles or is unavailable"
                    )
                tool = _build_extrude_tool(feat, profile, plane, solid, param_values)
                solid = _apply_boolean(solid, tool, feat.operation)
                last_delta = (tool, feat.operation)
                feature_deltas[feat.id] = last_delta
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, RevolveFeature):
                profile = sketch_profiles.get(feat.sketch_id)
                plane = sketch_planes.get(feat.sketch_id)
                if profile is None or plane is None:
                    raise KernelError("Target sketch has no closed profiles or is unavailable")
                angle = evaluate_expression(feat.angle_deg, param_values)
                if abs(angle) <= 1e-6:
                    raise KernelError("Revolve angle must be non-zero")
                rev_dir = plane.x_dir if feat.axis == "X" else plane.y_dir
                axis = bd.Axis(plane.origin, rev_dir)
                tool = bd.revolve(profile, axis=axis, revolution_arc=angle)
                solid = _apply_boolean(solid, tool, feat.operation)
                last_delta = (tool, feat.operation)
                feature_deltas[feat.id] = last_delta
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, HoleFeature):
                if solid is None:
                    raise KernelError("No solid body exists to drill a hole")
                cutter = _build_hole_cutter(
                    feat, solid, param_values, sketch_planes, construction_planes
                )
                old_vol = float(solid.volume)
                new_solid = solid - cutter
                if float(new_solid.volume) >= old_vol - 1e-5:
                    raise KernelError("Hole did not intersect the active solid body")
                solid = new_solid
                last_delta = (cutter, "cut")
                feature_deltas[feat.id] = last_delta
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, ShellFeature):
                if solid is None:
                    raise KernelError("No solid body exists to shell")
                solid = _apply_shell(solid, feat, param_values)
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, SweepFeature):
                tool = _build_sweep_tool(
                    feat, solid, sketch_profiles, sketch_planes, sketch_wires
                )
                solid = _apply_boolean(solid, tool, feat.operation)
                last_delta = (tool, feat.operation)
                feature_deltas[feat.id] = last_delta
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, LoftFeature):
                tool = _build_loft_tool(feat, sketch_profiles)
                solid = _apply_boolean(solid, tool, feat.operation)
                last_delta = (tool, feat.operation)
                feature_deltas[feat.id] = last_delta
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, PatternFeature):
                if solid is None:
                    raise KernelError("No solid body exists to pattern")
                target_shape, target_op, _ = _select_pattern_or_mirror_target(
                    feat.target_mode, feat.target_feature_id, solid, feature_deltas, last_delta
                )
                copies = _resolve_pattern_copies(feat, target_shape, param_values)
                for copy in copies:
                    solid = _apply_boolean(solid, copy, target_op)
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, MirrorFeature):
                if solid is None:
                    raise KernelError("No solid body exists to mirror")
                m_plane = _resolve_plane_target(
                    plane_kind=feat.mirror_plane,
                    solid=solid,
                    face_ref=feat.face_ref,
                    plane_feature_id=feat.plane_feature_id,
                    construction_planes=construction_planes,
                    offset_expr="0",
                    params=param_values,
                )
                target_shape, target_op, is_body = _select_pattern_or_mirror_target(
                    feat.target_mode, feat.target_feature_id, solid, feature_deltas, last_delta
                )
                mirrored = bd.mirror(target_shape, about=m_plane)
                if is_body:
                    solid = (solid + mirrored) if feat.keep_original else mirrored
                else:
                    if not feat.keep_original:
                        inv_op = "cut" if target_op in ("join", "new_body") else "join"
                        solid = _apply_boolean(solid, target_shape, inv_op)
                    solid = _apply_boolean(solid, mirrored, target_op)
                    last_delta = (mirrored, target_op)
                    feature_deltas[feat.id] = last_delta
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, StepImportFeature):
                cad_path = Path(feat.file_path)
                if not feat.file_path or not cad_path.exists():
                    raise KernelError(f"CAD file not found: '{feat.file_path}'")
                imported = import_cad_brep_shape(cad_path)
                if not imported.faces():
                    raise KernelError(f"CAD file '{cad_path.name}' contains no valid geometry")
                solid = _apply_boolean(solid, imported, feat.operation)
                last_delta = (imported, feat.operation)
                feature_deltas[feat.id] = last_delta
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, MeshImportFeature):
                mesh_path = Path(feat.file_path)
                if not feat.file_path or not mesh_path.exists():
                    raise KernelError(f"Mesh file not found: '{feat.file_path}'")
                fmt = mesh_path.suffix.lower().lstrip(".") if feat.file_format == "auto" else feat.file_format
                sc_val = evaluate_expression(feat.scale, param_values)
                if fmt == "stl":
                    verts, norms, idx = parse_stl(mesh_path, feat.source_units, sc_val)
                elif fmt == "obj":
                    verts, norms, idx = parse_obj(mesh_path, feat.source_units, sc_val)
                elif fmt == "3mf":
                    verts, norms, idx = parse_3mf(mesh_path, feat.source_units, sc_val)
                else:
                    raise KernelError(f"Unsupported mesh import format '.{fmt}'")
                verts = transform_mesh_arrays(verts, feat.center_on_origin, feat.place_on_ground)
                if feat.repair_on_load:
                    verts, norms, idx = repair_mesh_arrays(verts, idx)
                else:
                    verts, norms, idx = normalize_mesh_arrays(verts, idx)
                if feat.convert_to_solid:
                    converted = mesh_arrays_to_brep(verts, idx)
                    solid = converted if solid is None else (solid + converted)
                else:
                    mesh_bodies.append((verts, norms, idx))
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, PrimitiveFeature):
                tool = _build_primitive_tool(feat, param_values)
                solid = _apply_boolean(solid, tool, feat.operation)
                last_delta = (tool, feat.operation)
                feature_deltas[feat.id] = last_delta
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, CombineFeature):
                solid, delta_t = _apply_combine_feature(feat, solid, param_values)
                last_delta = (delta_t, feat.operation)
                feature_deltas[feat.id] = last_delta
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, SplitBodyFeature):
                if solid is None:
                    raise KernelError("No solid body exists to split")
                solid = _apply_split_body(feat, solid, construction_planes, param_values)
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, MoveCopyFeature):
                if solid is None and not mesh_bodies:
                    raise KernelError("No solid or mesh body exists to move")
                solid, mesh_bodies = _apply_move_copy(feat, solid, mesh_bodies, param_values)
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, SurfaceFeature):
                solid = _apply_surface_feature(feat, solid, sketch_profiles, sketch_planes, param_values)
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, MeshOpFeature):
                if feat.op_kind == "tessellate":
                    if solid is not None:
                        sc_tmp = tessellate_solid(solid)
                        all_v: list[np.ndarray] = []
                        all_i: list[np.ndarray] = []
                        v_off = 0
                        for fm in sc_tmp.faces:
                            all_v.append(fm.vertices)
                            all_i.append(fm.indices + v_off)
                            v_off += len(fm.vertices)
                        if all_v:
                            mesh_bodies = [normalize_mesh_arrays(np.vstack(all_v), np.vstack(all_i))]
                    elif not mesh_bodies:
                        raise KernelError("No solid or mesh body exists to tessellate")
                elif feat.op_kind == "convert_brep":
                    if not mesh_bodies:
                        raise KernelError("No triangle mesh body exists to convert to BRep")
                    v, _, idx = mesh_bodies[-1]
                    converted = mesh_arrays_to_brep(v, idx)
                    solid = converted if solid is None else (solid + converted)
                    mesh_bodies.pop()
                else:
                    # Ensure mesh_bodies has working triangles (auto-tessellating active BRep if needed)
                    if not mesh_bodies:
                        if solid is None:
                            raise KernelError("No mesh or solid geometry available")
                        sc_tmp = tessellate_solid(solid)
                        all_v = []
                        all_i = []
                        v_off = 0
                        for fm in sc_tmp.faces:
                            all_v.append(fm.vertices)
                            all_i.append(fm.indices + v_off)
                            v_off += len(fm.vertices)
                        mesh_bodies = [normalize_mesh_arrays(np.vstack(all_v), np.vstack(all_i))]
                        solid = None

                    v, _, idx = mesh_bodies[-1]
                    if feat.op_kind == "repair":
                        mesh_bodies[-1] = repair_mesh_arrays(v, idx)
                    elif feat.op_kind == "reduce":
                        ratio = evaluate_expression(feat.target_ratio, param_values)
                        mesh_bodies[-1] = reduce_mesh_arrays(v, idx, ratio)
                    elif feat.op_kind == "smooth":
                        iters = int(round(evaluate_expression(feat.smooth_iterations, param_values)))
                        mesh_bodies[-1] = smooth_mesh_arrays(v, idx, iterations=iters)
                    elif feat.op_kind == "plane_cut":
                        off = evaluate_expression(feat.cut_offset, param_values)
                        mesh_bodies[-1] = plane_cut_mesh_arrays(v, idx, axis=feat.cut_plane, offset=off)
                    else:
                        raise KernelError(f"Unsupported mesh operation '{feat.op_kind}'")
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, SheetMetalFeature):
                solid, sheet_flat_info = _apply_sheet_metal_feature(feat, solid, param_values)
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, PlasticFeature):
                solid = _apply_plastic_feature(feat, solid, param_values)
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, FilletFeature):
                if solid is None:
                    raise KernelError("No solid body exists to fillet")
                radius = evaluate_expression(feat.radius, param_values)
                if radius <= 0:
                    raise KernelError("Fillet radius must be > 0")
                edges = _resolve_edges(solid, feat)
                solid = bd.fillet(edges, radius)
                feature_statuses[feat.id] = "ok"

            elif isinstance(feat, ChamferFeature):
                if solid is None:
                    raise KernelError("No solid body exists to chamfer")
                dist = evaluate_expression(feat.distance, param_values)
                if dist <= 0:
                    raise KernelError("Chamfer distance must be > 0")
                edges = _resolve_edges(solid, feat)
                solid = bd.chamfer(edges, dist)
                feature_statuses[feat.id] = "ok"

            else:
                raise KernelError(f"Unsupported feature type: {type(feat).__name__}")

        except (ExpressionError, KernelError, Exception) as exc:
            feature_statuses[feat.id] = "error"
            feature_errors[feat.id] = str(exc)

    body_count = (len(list(solid.solids())) if solid is not None else 0) + len(mesh_bodies)
    scene, tri_count = _finalize_scene(solid, mesh_bodies, tessellate)

    return EvaluationResult(
        solid=solid,
        scene=scene,
        feature_statuses=feature_statuses,
        feature_errors=feature_errors,
        parameter_values=param_values,
        parameter_errors=param_errors,
        sketch_planes=sketch_planes,
        sketch_previews=sketch_previews,
        body_count=body_count,
        construction_planes=construction_planes,
        construction_plane_previews=construction_plane_previews,
        sheet_flat_info=sheet_flat_info,
        mesh_triangle_count=tri_count,
    )


def evaluate_preview_solid(
    doc: CadDocument,
    operation_kind: str,
    params_dict: dict[str, Any],
    tolerance: float = 0.12,
) -> SceneMesh:
    """Evaluate a lightweight live preview SceneMesh before committing an operation."""
    try:
        param_defs = [(p.name, p.expression) for p in doc.parameters]
        param_values, _ = resolve_parameter_table(param_defs)

        # Replay up to rollback_index keeping sketch profiles/planes/deltas for preview
        sketch_planes: dict[str, bd.Plane] = {}
        sketch_profiles: dict[str, Any] = {}
        sketch_wires: dict[str, list[bd.Wire]] = {}
        construction_planes: dict[str, bd.Plane] = {}
        feature_deltas: dict[str, tuple[bd.Shape, str]] = {}
        last_delta: tuple[bd.Shape, str] | None = None
        solid: bd.Part | bd.Solid | bd.Shape | None = None

        limit = doc.effective_feature_count()
        for feat in doc.features[:limit]:
            if feat.suppressed:
                continue
            if isinstance(feat, OffsetPlaneFeature):
                construction_planes[feat.id] = _resolve_plane_target(
                    feat.base_plane, solid, feat.face_ref, feat.base_plane_id,
                    construction_planes, feat.offset, param_values,
                )
            elif isinstance(feat, SketchFeature):
                plane = resolve_sketch_plane(feat, solid, param_values, construction_planes)
                profile, wires, _ = _build_sketch_profile_and_preview(feat, plane, param_values)
                sketch_planes[feat.id] = plane
                sketch_profiles[feat.id] = profile
                sketch_wires[feat.id] = wires
            elif isinstance(feat, ExtrudeFeature):
                prof = sketch_profiles.get(feat.sketch_id)
                pl = sketch_planes.get(feat.sketch_id)
                if prof is not None and pl is not None:
                    tool = _build_extrude_tool(feat, prof, pl, solid, param_values)
                    solid = _apply_boolean(solid, tool, feat.operation)
                    last_delta = (tool, feat.operation)
                    feature_deltas[feat.id] = last_delta
            elif isinstance(feat, RevolveFeature):
                prof = sketch_profiles.get(feat.sketch_id)
                pl = sketch_planes.get(feat.sketch_id)
                if prof is not None and pl is not None:
                    angle = evaluate_expression(feat.angle_deg, param_values)
                    rev_dir = pl.x_dir if feat.axis == "X" else pl.y_dir
                    tool = bd.revolve(prof, axis=bd.Axis(pl.origin, rev_dir), revolution_arc=angle)
                    solid = _apply_boolean(solid, tool, feat.operation)
                    last_delta = (tool, feat.operation)
                    feature_deltas[feat.id] = last_delta
            elif isinstance(feat, HoleFeature) and solid is not None:
                cutter = _build_hole_cutter(
                    feat, solid, param_values, sketch_planes, construction_planes
                )
                solid = solid - cutter
                last_delta = (cutter, "cut")
                feature_deltas[feat.id] = last_delta
            elif isinstance(feat, ShellFeature) and solid is not None:
                solid = _apply_shell(solid, feat, param_values)
            elif isinstance(feat, SweepFeature):
                tool = _build_sweep_tool(feat, solid, sketch_profiles, sketch_planes, sketch_wires)
                solid = _apply_boolean(solid, tool, feat.operation)
                last_delta = (tool, feat.operation)
                feature_deltas[feat.id] = last_delta
            elif isinstance(feat, LoftFeature):
                tool = _build_loft_tool(feat, sketch_profiles)
                solid = _apply_boolean(solid, tool, feat.operation)
                last_delta = (tool, feat.operation)
                feature_deltas[feat.id] = last_delta
            elif isinstance(feat, PatternFeature) and solid is not None:
                t_shape, t_op, _ = _select_pattern_or_mirror_target(
                    feat.target_mode, feat.target_feature_id, solid, feature_deltas, last_delta
                )
                for copy in _resolve_pattern_copies(feat, t_shape, param_values):
                    solid = _apply_boolean(solid, copy, t_op)
            elif isinstance(feat, MirrorFeature) and solid is not None:
                mp = _resolve_plane_target(
                    feat.mirror_plane, solid, feat.face_ref, feat.plane_feature_id,
                    construction_planes, "0", param_values,
                )
                t_shape, t_op, is_body = _select_pattern_or_mirror_target(
                    feat.target_mode, feat.target_feature_id, solid, feature_deltas, last_delta
                )
                mir = bd.mirror(t_shape, about=mp)
                if is_body:
                    solid = (solid + mir) if feat.keep_original else mir
                else:
                    if not feat.keep_original:
                        solid = _apply_boolean(solid, t_shape, "cut" if t_op in ("join", "new_body") else "join")
                    solid = _apply_boolean(solid, mir, t_op)
                    last_delta = (mir, t_op)
                    feature_deltas[feat.id] = last_delta
            elif isinstance(feat, StepImportFeature) and feat.file_path and Path(feat.file_path).exists():
                imp = import_cad_brep_shape(feat.file_path)
                solid = _apply_boolean(solid, imp, feat.operation)
                last_delta = (imp, feat.operation)
                feature_deltas[feat.id] = last_delta
            elif isinstance(feat, PrimitiveFeature):
                tool = _build_primitive_tool(feat, param_values)
                solid = _apply_boolean(solid, tool, feat.operation)
                last_delta = (tool, feat.operation)
                feature_deltas[feat.id] = last_delta
            elif isinstance(feat, CombineFeature):
                solid, dt = _apply_combine_feature(feat, solid, param_values)
                last_delta = (dt, feat.operation)
                feature_deltas[feat.id] = last_delta
            elif isinstance(feat, SplitBodyFeature) and solid is not None:
                solid = _apply_split_body(feat, solid, construction_planes, param_values)
            elif isinstance(feat, MoveCopyFeature) and solid is not None:
                solid, _ = _apply_move_copy(feat, solid, [], param_values)
            elif isinstance(feat, SurfaceFeature):
                solid = _apply_surface_feature(feat, solid, sketch_profiles, sketch_planes, param_values)
            elif isinstance(feat, SheetMetalFeature):
                solid, _ = _apply_sheet_metal_feature(feat, solid, param_values)
            elif isinstance(feat, PlasticFeature):
                solid = _apply_plastic_feature(feat, solid, param_values)
            elif isinstance(feat, FilletFeature) and solid is not None:
                rad = evaluate_expression(feat.radius, param_values)
                solid = bd.fillet(_resolve_edges(solid, feat), rad)
            elif isinstance(feat, ChamferFeature) and solid is not None:
                dist = evaluate_expression(feat.distance, param_values)
                solid = bd.chamfer(_resolve_edges(solid, feat), dist)

        kind = operation_kind.lower()
        preview_shape: bd.Shape | None = None

        if kind == "extrude":
            feat = feature_from_dict({"feature_type": "extrude", **params_dict})
            assert isinstance(feat, ExtrudeFeature)
            prof = sketch_profiles.get(feat.sketch_id)
            pl = sketch_planes.get(feat.sketch_id)
            if prof is None or pl is None:
                return SceneMesh()
            preview_shape = _build_extrude_tool(feat, prof, pl, solid, param_values)

        elif kind == "revolve":
            feat = feature_from_dict({"feature_type": "revolve", **params_dict})
            assert isinstance(feat, RevolveFeature)
            prof = sketch_profiles.get(feat.sketch_id)
            pl = sketch_planes.get(feat.sketch_id)
            if prof is None or pl is None:
                return SceneMesh()
            angle = evaluate_expression(feat.angle_deg, param_values)
            if abs(angle) <= 1e-6:
                return SceneMesh()
            rev_dir = pl.x_dir if feat.axis == "X" else pl.y_dir
            preview_shape = bd.revolve(prof, axis=bd.Axis(pl.origin, rev_dir), revolution_arc=angle)

        elif kind == "hole":
            if solid is None:
                return SceneMesh()
            feat = feature_from_dict({"feature_type": "hole", **params_dict})
            assert isinstance(feat, HoleFeature)
            preview_shape = _build_hole_cutter(
                feat, solid, param_values, sketch_planes, construction_planes
            )

        elif kind == "sweep":
            feat = feature_from_dict({"feature_type": "sweep", **params_dict})
            assert isinstance(feat, SweepFeature)
            preview_shape = _build_sweep_tool(
                feat, solid, sketch_profiles, sketch_planes, sketch_wires
            )

        elif kind == "loft":
            feat = feature_from_dict({"feature_type": "loft", **params_dict})
            assert isinstance(feat, LoftFeature)
            preview_shape = _build_loft_tool(feat, sketch_profiles)

        elif kind == "shell":
            if solid is None:
                return SceneMesh()
            feat = feature_from_dict({"feature_type": "shell", **params_dict})
            assert isinstance(feat, ShellFeature)
            preview_shape = _apply_shell(solid, feat, param_values)

        elif kind == "fillet":
            if solid is None:
                return SceneMesh()
            feat = feature_from_dict({"feature_type": "fillet", **params_dict})
            assert isinstance(feat, FilletFeature)
            rad = evaluate_expression(feat.radius, param_values)
            if rad <= 0:
                return SceneMesh()
            preview_shape = bd.fillet(_resolve_edges(solid, feat), rad)

        elif kind == "chamfer":
            if solid is None:
                return SceneMesh()
            feat = feature_from_dict({"feature_type": "chamfer", **params_dict})
            assert isinstance(feat, ChamferFeature)
            dist = evaluate_expression(feat.distance, param_values)
            if dist <= 0:
                return SceneMesh()
            preview_shape = bd.chamfer(_resolve_edges(solid, feat), dist)

        elif kind == "pattern":
            if solid is None:
                return SceneMesh()
            feat = feature_from_dict({"feature_type": "pattern", **params_dict})
            assert isinstance(feat, PatternFeature)
            t_shape, _, _ = _select_pattern_or_mirror_target(
                feat.target_mode, feat.target_feature_id, solid, feature_deltas, last_delta
            )
            copies = _resolve_pattern_copies(feat, t_shape, param_values)
            if not copies:
                return SceneMesh()
            acc: bd.Shape = copies[0]
            for c in copies[1:]:
                acc = acc + c
            preview_shape = acc

        elif kind == "mirror":
            if solid is None:
                return SceneMesh()
            feat = feature_from_dict({"feature_type": "mirror", **params_dict})
            assert isinstance(feat, MirrorFeature)
            mp = _resolve_plane_target(
                feat.mirror_plane, solid, feat.face_ref, feat.plane_feature_id,
                construction_planes, "0", param_values,
            )
            t_shape, _, _ = _select_pattern_or_mirror_target(
                feat.target_mode, feat.target_feature_id, solid, feature_deltas, last_delta
            )
            preview_shape = bd.mirror(t_shape, about=mp)

        elif kind == "primitive":
            feat = feature_from_dict({"feature_type": "primitive", **params_dict})
            assert isinstance(feat, PrimitiveFeature)
            preview_shape = _build_primitive_tool(feat, param_values)

        elif kind == "combine":
            feat = feature_from_dict({"feature_type": "combine", **params_dict})
            assert isinstance(feat, CombineFeature)
            if feat.mode == "tool_primitive":
                _, preview_shape = _apply_combine_feature(feat, solid, param_values)

        elif kind == "sheet_metal":
            feat = feature_from_dict({"feature_type": "sheet_metal", **params_dict})
            assert isinstance(feat, SheetMetalFeature)
            preview_shape, _ = _apply_sheet_metal_feature(feat, None, param_values)

        elif kind == "plastic_op":
            feat = feature_from_dict({"feature_type": "plastic_op", **params_dict})
            assert isinstance(feat, PlasticFeature)
            preview_shape = _apply_plastic_feature(feat, None, param_values)

        return tessellate_solid(preview_shape, tolerance=tolerance) if preview_shape is not None else SceneMesh()
    except Exception:
        return SceneMesh()


def _resolve_measure_item(
    solid: bd.Shape | None,
    scene: SceneMesh | None,
    selection: Any,
) -> tuple[str, Any, FaceMesh | EdgeMesh | None]:
    """Normalize a selection into (kind='face'|'edge', brep_shape_or_None, mesh_or_None)."""
    if isinstance(selection, bd.Face):
        return "face", selection, None
    if isinstance(selection, bd.Edge):
        return "edge", selection, None

    if isinstance(selection, FaceMesh):
        shape = _resolve_face(
            solid,
            FaceReference(selection.face_index, selection.normal, selection.center, selection.area),
            planar_only=False,
        ) if solid is not None else None
        return "face", shape, selection

    if isinstance(selection, EdgeMesh):
        shape = _resolve_edge_refs(
            solid,
            [EdgeReference(selection.edge_index, selection.midpoint, selection.length, selection.direction)],
        )[0] if solid is not None else None
        return "edge", shape, selection

    if isinstance(selection, FaceReference):
        shape = _resolve_face(solid, selection, planar_only=False) if solid is not None else None
        mesh = (
            scene.faces[selection.face_index]
            if scene is not None and 0 <= selection.face_index < len(scene.faces)
            else None
        )
        return "face", shape, mesh

    if isinstance(selection, EdgeReference):
        shape = _resolve_edge_refs(solid, [selection])[0] if solid is not None else None
        mesh = (
            scene.edges[selection.edge_index]
            if scene is not None and 0 <= selection.edge_index < len(scene.edges)
            else None
        )
        return "edge", shape, mesh

    if isinstance(selection, dict):
        if "face_index" in selection:
            return _resolve_measure_item(solid, scene, FaceReference.from_dict(selection))
        if "edge_index" in selection:
            return _resolve_measure_item(solid, scene, EdgeReference.from_dict(selection))

    if isinstance(selection, tuple) and len(selection) == 2:
        tag, idx = str(selection[0]), int(selection[1])
        if tag == "face":
            if solid is not None:
                faces = list(solid.faces())
                if 0 <= idx < len(faces):
                    return "face", faces[idx], scene.faces[idx] if scene and idx < len(scene.faces) else None
            if scene is not None and 0 <= idx < len(scene.faces):
                return "face", None, scene.faces[idx]
        if tag == "edge":
            if solid is not None:
                edges = list(solid.edges())
                if 0 <= idx < len(edges):
                    return "edge", edges[idx], scene.edges[idx] if scene and idx < len(scene.edges) else None
            if scene is not None and 0 <= idx < len(scene.edges):
                return "edge", None, scene.edges[idx]

    raise KernelError(f"Unsupported selection object for measurement: {selection!r}")


def _brep_min_distance(
    shape_a: bd.Shape,
    shape_b: bd.Shape,
) -> tuple[float, tuple[float, float, float], tuple[float, float, float]]:
    ext = BRepExtrema_DistShapeShape(shape_a.wrapped, shape_b.wrapped)
    ext.Perform()
    if ext.IsDone() and ext.NbSolution() >= 1:
        p1 = ext.PointOnShape1(1)
        p2 = ext.PointOnShape2(1)
        return (
            float(ext.Value()),
            (float(p1.X()), float(p1.Y()), float(p1.Z())),
            (float(p2.X()), float(p2.Y()), float(p2.Z())),
        )
    d = float(shape_a.distance_to(shape_b))
    c1 = _vec3(shape_a.center())
    c2 = _vec3(shape_b.center())
    return d, c1, c2


def _mesh_min_distance(
    pts_a: np.ndarray,
    pts_b: np.ndarray,
) -> tuple[float, tuple[float, float, float], tuple[float, float, float]]:
    diff = pts_a[:, None, :] - pts_b[None, :, :]
    dist_sq = np.sum(diff * diff, axis=2)
    flat_idx = int(np.argmin(dist_sq))
    ia, ib = divmod(flat_idx, pts_b.shape[0])
    d = float(math.sqrt(float(dist_sq[ia, ib])))
    pa = (float(pts_a[ia, 0]), float(pts_a[ia, 1]), float(pts_a[ia, 2]))
    pb = (float(pts_b[ib, 0]), float(pts_b[ib, 1]), float(pts_b[ib, 2]))
    return d, pa, pb


def measure_geometry(
    scene_or_solid: EvaluationResult | bd.Shape | SceneMesh | None,
    selection_a: Any,
    selection_b: Any = None,
) -> MeasureResult:
    """Compute exact CAD measurements for 1 or 2 selected faces/edges."""
    if scene_or_solid is None or selection_a is None:
        return MeasureResult(
            kind="none",
            summary="Select a face or edge to inspect measurements",
            primary_value=0.0,
            primary_unit="mm",
        )

    solid: bd.Shape | None = None
    scene: SceneMesh | None = None
    if isinstance(scene_or_solid, EvaluationResult):
        solid = scene_or_solid.solid
        scene = scene_or_solid.scene
    elif isinstance(scene_or_solid, SceneMesh):
        scene = scene_or_solid
    elif isinstance(scene_or_solid, bd.Shape):
        solid = scene_or_solid
    else:
        raise KernelError(f"Unsupported measure target: {type(scene_or_solid).__name__}")

    kind_a, shape_a, mesh_a = _resolve_measure_item(solid, scene, selection_a)

    # Single-selection inspection
    if selection_b is None:
        if kind_a == "face":
            area = float(shape_a.area) if shape_a is not None else float(mesh_a.area)  # type: ignore[union-attr]
            is_planar = (
                shape_a.geom_type == bd.GeomType.PLANE
                if shape_a is not None
                else bool(mesh_a.is_planar)  # type: ignore[union-attr]
            )
            center = _vec3(shape_a.center()) if shape_a is not None else mesh_a.center  # type: ignore[union-attr]
            normal = _vec3(shape_a.normal_at()) if shape_a is not None else mesh_a.normal  # type: ignore[union-attr]
            radius: float | None = None
            diameter: float | None = None
            if shape_a is not None and shape_a.geom_type in (bd.GeomType.CYLINDER, bd.GeomType.SPHERE):
                r_val = getattr(shape_a, "radius", None)
                if r_val is not None:
                    radius = float(r_val)
                    diameter = 2.0 * radius
            summary = f"Face Area: {area:.2f} mm²"
            if diameter is not None:
                summary += f"  |  Ø {diameter:.2f} mm (R {radius:.2f})"
            elif is_planar:
                summary += "  (Planar)"
            return MeasureResult(
                kind="face",
                summary=summary,
                primary_value=area,
                primary_unit="mm²",
                area=area,
                radius=radius,
                diameter=diameter,
                point_a=center,
                details={
                    "is_planar": is_planar,
                    "center": center,
                    "normal": normal,
                },
            )

        # Single edge
        length = float(shape_a.length) if shape_a is not None else float(mesh_a.length)  # type: ignore[union-attr]
        mid = _vec3(shape_a.position_at(0.5)) if shape_a is not None else mesh_a.midpoint  # type: ignore[union-attr]
        geom = str(shape_a.geom_type.name) if shape_a is not None else str(mesh_a.geom_type)  # type: ignore[union-attr]
        radius = None
        diameter = None
        if shape_a is not None and shape_a.geom_type == bd.GeomType.CIRCLE:
            radius = float(shape_a.radius)
            diameter = 2.0 * radius
        elif mesh_a is not None and isinstance(mesh_a, EdgeMesh) and "CIRCLE" in mesh_a.geom_type:
            pts = mesh_a.points.astype(np.float64)
            span = np.max(pts, axis=0) - np.min(pts, axis=0)
            est_d = float(np.max(span))
            if est_d > 1e-5:
                diameter = est_d
                radius = 0.5 * est_d

        summary = (
            f"Circle Ø {diameter:.2f} mm (R {radius:.2f} mm)  |  L = {length:.2f} mm"
            if diameter is not None and radius is not None
            else f"Edge Length: {length:.2f} mm ({geom})"
        )
        return MeasureResult(
            kind="edge",
            summary=summary,
            primary_value=diameter if diameter is not None else length,
            primary_unit="mm",
            length=length,
            radius=radius,
            diameter=diameter,
            point_a=mid,
            details={"geom_type": geom, "midpoint": mid},
        )

    # Two-selection inspection
    kind_b, shape_b, mesh_b = _resolve_measure_item(solid, scene, selection_b)
    if shape_a is not None and shape_b is not None:
        dist, pa, pb = _brep_min_distance(shape_a, shape_b)
    else:
        pts_a = (
            mesh_a.vertices.astype(np.float64)
            if isinstance(mesh_a, FaceMesh)
            else mesh_a.points.astype(np.float64)  # type: ignore[union-attr]
        )
        pts_b = (
            mesh_b.vertices.astype(np.float64)
            if isinstance(mesh_b, FaceMesh)
            else mesh_b.points.astype(np.float64)  # type: ignore[union-attr]
        )
        dist, pa, pb = _mesh_min_distance(pts_a, pts_b)

    angle_deg: float | None = None
    if kind_a == "face" and kind_b == "face":
        planar_a = (
            shape_a.geom_type == bd.GeomType.PLANE
            if shape_a is not None
            else bool(mesh_a.is_planar)  # type: ignore[union-attr]
        )
        planar_b = (
            shape_b.geom_type == bd.GeomType.PLANE
            if shape_b is not None
            else bool(mesh_b.is_planar)  # type: ignore[union-attr]
        )
        if planar_a and planar_b:
            na = np.array(
                _vec3(shape_a.normal_at()) if shape_a is not None else mesh_a.normal,  # type: ignore[union-attr]
                dtype=np.float64,
            )
            nb = np.array(
                _vec3(shape_b.normal_at()) if shape_b is not None else mesh_b.normal,  # type: ignore[union-attr]
                dtype=np.float64,
            )
            dot = float(np.clip(np.dot(na, nb), -1.0, 1.0))
            angle_deg = float(math.degrees(math.acos(dot)))
        pair_kind = "face_pair"
    elif kind_a == "edge" and kind_b == "edge":
        line_a = (
            shape_a.geom_type == bd.GeomType.LINE
            if shape_a is not None
            else (isinstance(mesh_a, EdgeMesh) and "LINE" in mesh_a.geom_type)
        )
        line_b = (
            shape_b.geom_type == bd.GeomType.LINE
            if shape_b is not None
            else (isinstance(mesh_b, EdgeMesh) and "LINE" in mesh_b.geom_type)
        )
        if line_a and line_b:
            da = np.array(
                _vec3(shape_a.tangent_at(0.5)) if shape_a is not None else mesh_a.direction,  # type: ignore[union-attr]
                dtype=np.float64,
            )
            db = np.array(
                _vec3(shape_b.tangent_at(0.5)) if shape_b is not None else mesh_b.direction,  # type: ignore[union-attr]
                dtype=np.float64,
            )
            da /= max(float(np.linalg.norm(da)), 1e-9)
            db /= max(float(np.linalg.norm(db)), 1e-9)
            dot = float(np.clip(abs(np.dot(da, db)), 0.0, 1.0))
            angle_deg = float(math.degrees(math.acos(dot)))
        pair_kind = "edge_pair"
    else:
        pair_kind = "face_edge"

    summary = f"Min Distance: {dist:.3f} mm"
    if angle_deg is not None:
        summary += f"  |  Angle: {angle_deg:.2f}°"

    return MeasureResult(
        kind=pair_kind,
        summary=summary,
        primary_value=dist,
        primary_unit="mm",
        distance=dist,
        angle_deg=angle_deg,
        point_a=pa,
        point_b=pb,
        details={"pair_kind": pair_kind},
    )


def export_document_step(doc: CadDocument, file_path: str | Path) -> Path:
    """Evaluate document and export the resulting solid to a STEP file."""
    result = evaluate_document(doc, tessellate=False)
    if result.solid is None:
        raise KernelError("Cannot export STEP: no BRep solid geometry exists (use Mesh Convert first if imported STL)")
    out = Path(file_path)
    ok = bd.export_step(result.solid, out, unit=bd.Unit.MM)
    if not ok or not out.exists():
        raise KernelError(f"STEP export failed for {out}")
    return out


def export_document_iges(doc: CadDocument, file_path: str | Path) -> Path:
    """Evaluate document and export the resulting BRep solid to an IGES file."""
    result = evaluate_document(doc, tessellate=False)
    if result.solid is None:
        raise KernelError("Cannot export IGES: no BRep solid geometry exists")
    return export_cad_iges(result.solid, file_path)


def export_document_brep(doc: CadDocument, file_path: str | Path) -> Path:
    """Evaluate document and export the resulting solid to OpenCASCADE BREP."""
    result = evaluate_document(doc, tessellate=False)
    if result.solid is None:
        raise KernelError("Cannot export BREP: no BRep solid geometry exists")
    return export_cad_brep(result.solid, file_path)


def export_document_stl(
    doc: CadDocument,
    file_path: str | Path,
    tolerance: float = 0.05,
    angular_tolerance: float = 0.1,
) -> Path:
    """Evaluate document and export solid or mesh geometry to a binary STL file."""
    result = evaluate_document(doc, tessellate=True)
    out = Path(file_path)
    if result.solid is not None:
        ok = bd.export_stl(
            result.solid,
            out,
            tolerance=tolerance,
            angular_tolerance=angular_tolerance,
        )
        if ok and out.exists():
            return out
    if not result.scene.faces:
        raise KernelError("Cannot export STL: no solid or mesh geometry exists")

    # Export SceneMesh triangles directly as binary STL
    import struct

    tri_chunks: list[tuple[np.ndarray, np.ndarray]] = []
    for fm in result.scene.faces:
        v = fm.vertices.astype(np.float32)
        idx = fm.indices.reshape(-1, 3)
        tris = v[idx]
        fn = np.cross((tris[:, 1] - tris[:, 0]).astype(np.float64), (tris[:, 2] - tris[:, 0]).astype(np.float64))
        lens = np.linalg.norm(fn, axis=1, keepdims=True)
        valid = lens[:, 0] > 1e-9
        fn[valid] /= lens[valid]
        tri_chunks.append((fn.astype(np.float32), tris.astype(np.float32)))

    normals_all = np.vstack([c[0] for c in tri_chunks])
    tris_all = np.vstack([c[1] for c in tri_chunks])
    header = b"3D CAD Studio Binary STL Export".ljust(80, b"\0")
    dtype = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
    buf = np.empty(len(tris_all), dtype=dtype)
    buf["n"] = normals_all
    buf["v"] = tris_all
    buf["attr"] = 0
    out.write_bytes(header + struct.pack("<I", len(tris_all)) + buf.tobytes())
    return out


def export_document_obj(
    doc: CadDocument,
    file_path: str | Path,
    tolerance: float = 0.05,
) -> Path:
    """Evaluate document and export the solid or mesh geometry to a Wavefront OBJ file."""
    result = evaluate_document(doc, tessellate=True)
    scene = tessellate_solid(result.solid, tolerance=tolerance) if result.solid is not None else result.scene
    if not scene.faces:
        raise KernelError("Cannot export OBJ: no solid or mesh geometry exists")

    lines: list[str] = [f"# 3D CAD Studio OBJ Export: {doc.name}"]
    v_offset = 1
    for face in scene.faces:
        lines.append(f"g face_{face.face_index}")
        for vx, vy, vz in face.vertices:
            lines.append(f"v {vx:.6f} {vy:.6f} {vz:.6f}")
        for nx, ny, nz in face.normals:
            lines.append(f"vn {nx:.6f} {ny:.6f} {nz:.6f}")
        for i0, i1, i2 in face.indices:
            a = int(i0) + v_offset
            b = int(i1) + v_offset
            c = int(i2) + v_offset
            lines.append(f"f {a}//{a} {b}//{b} {c}//{c}")
        v_offset += len(face.vertices)

    out = Path(file_path)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if not out.exists():
        raise KernelError(f"OBJ export failed for {out}")
    return out


def export_document_3mf(
    doc: CadDocument,
    file_path: str | Path,
    tolerance: float = 0.05,
) -> Path:
    """Evaluate document and export geometry to `.3mf` via `lib3mf`."""
    result = evaluate_document(doc, tessellate=True)
    scene = tessellate_solid(result.solid, tolerance=tolerance) if result.solid is not None else result.scene
    if not scene.faces:
        raise KernelError("Cannot export 3MF: no solid or mesh geometry exists")
    return export_3mf(((f.vertices, f.indices) for f in scene.faces), file_path, doc_name=doc.name)


def export_document_dxf(doc: CadDocument, file_path: str | Path) -> Path:
    """Export all active sketch loops (or sheet flat pattern outline) to AutoCAD DXF."""
    result = evaluate_document(doc, tessellate=True)
    polylines: list[np.ndarray] = []
    for sk_prev in result.sketch_previews.values():
        for pts, role in sk_prev.polylines:
            if role != "construction" and len(pts) >= 2:
                polylines.append(pts)
    if not polylines and result.sheet_flat_info:
        fl = float(result.sheet_flat_info.get("flat_length", 60.0))
        fw = float(result.sheet_flat_info.get("flat_width", 40.0))
        hw, hl = fw * 0.5, fl * 0.5
        polylines.append(np.array([[-hl, -hw, 0], [hl, -hw, 0], [hl, hw, 0], [-hl, hw, 0], [-hl, -hw, 0]], dtype=np.float32))
    if not polylines and result.scene.stats is not None:
        bmin = result.scene.stats.bbox_min
        bmax = result.scene.stats.bbox_max
        polylines.append(np.array([[bmin[0], bmin[1], 0], [bmax[0], bmin[1], 0], [bmax[0], bmax[1], 0], [bmin[0], bmax[1], 0], [bmin[0], bmin[1], 0]], dtype=np.float32))
    return export_sketch_dxf(polylines, file_path)
