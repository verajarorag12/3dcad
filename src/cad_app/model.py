"""Serializable parametric CAD document model, materials, features, and undo stack."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Literal, Union
import uuid


def new_id(prefix: str) -> str:
    """Generate a compact stable identifier for entities and features."""
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


ExprValue = Union[str, float, int]
PlaneKind = Literal["XY", "XZ", "YZ", "FACE", "PLANE_FEATURE"]
AxisName = Literal["X", "Y", "Z"]
SketchRole = Literal["auto", "add", "cutout", "construction"]
ExtrudeOp = Literal["new_body", "join", "cut", "intersect"]
ExtrudeDir = Literal["positive", "negative", "symmetric"]
ExtrudeExtent = Literal["distance", "through_all"]
RevolveAxis = Literal["X", "Y"]
SlotMode = Literal["overall", "center_to_center"]
HoleType = Literal["simple", "countersink", "counterbore"]
ShellDirection = Literal["inward", "outward"]
SweepTransition = Literal["transformed", "round", "right"]
PatternType = Literal["rectangular", "circular"]
MaterialId = Literal[
    "aluminum",
    "steel",
    "brass",
    "anodized_blue",
    "abs_white",
    "graphite",
]


@dataclass(frozen=True)
class AppearanceDef:
    """Physical material appearance preset for OpenGL viewport shading."""

    id: str
    name: str
    rgb: tuple[float, float, float]
    specular: tuple[float, float, float] = (0.35, 0.35, 0.35)
    shininess: float = 64.0
    metallic: float = 0.75
    density_g_cm3: float = 2.7


APPEARANCES: dict[str, AppearanceDef] = {
    "aluminum": AppearanceDef(
        id="aluminum",
        name="Aluminum - Satin",
        rgb=(0.76, 0.79, 0.83),
        specular=(0.48, 0.50, 0.54),
        shininess=64.0,
        metallic=0.85,
        density_g_cm3=2.70,
    ),
    "steel": AppearanceDef(
        id="steel",
        name="Steel - Brushed",
        rgb=(0.56, 0.60, 0.65),
        specular=(0.55, 0.57, 0.60),
        shininess=80.0,
        metallic=0.90,
        density_g_cm3=7.85,
    ),
    "brass": AppearanceDef(
        id="brass",
        name="Brass - Machined",
        rgb=(0.83, 0.68, 0.33),
        specular=(0.65, 0.55, 0.28),
        shininess=88.0,
        metallic=0.92,
        density_g_cm3=8.50,
    ),
    "anodized_blue": AppearanceDef(
        id="anodized_blue",
        name="Anodized Blue",
        rgb=(0.17, 0.51, 0.82),
        specular=(0.40, 0.58, 0.78),
        shininess=72.0,
        metallic=0.75,
        density_g_cm3=2.70,
    ),
    "abs_white": AppearanceDef(
        id="abs_white",
        name="ABS Plastic - White",
        rgb=(0.91, 0.92, 0.94),
        specular=(0.24, 0.24, 0.24),
        shininess=28.0,
        metallic=0.05,
        density_g_cm3=1.05,
    ),
    "graphite": AppearanceDef(
        id="graphite",
        name="Dark Graphite",
        rgb=(0.24, 0.27, 0.31),
        specular=(0.30, 0.32, 0.35),
        shininess=42.0,
        metallic=0.45,
        density_g_cm3=1.80,
    ),
}


def get_appearance(material_id: str) -> AppearanceDef:
    """Look up a physical appearance definition, defaulting to Satin Aluminum."""
    return APPEARANCES.get(material_id, APPEARANCES["aluminum"])


@dataclass
class ParameterDef:
    """Named user parameter whose expression feeds sketch and feature values."""

    name: str
    expression: str
    unit: str = "mm"
    comment: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> ParameterDef:
        return cls(
            name=str(data["name"]),
            expression=str(data["expression"]),
            unit=str(data.get("unit", "mm")),
            comment=str(data.get("comment", "")),
        )


@dataclass
class FaceReference:
    """Topological reference to a solid face using index + geometric signature."""

    face_index: int
    normal: tuple[float, float, float]
    center: tuple[float, float, float]
    area: float

    def to_dict(self) -> dict[str, object]:
        return {
            "face_index": self.face_index,
            "normal": list(self.normal),
            "center": list(self.center),
            "area": self.area,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> FaceReference:
        n = data["normal"]  # type: ignore[index]
        c = data["center"]  # type: ignore[index]
        return cls(
            face_index=int(data["face_index"]),  # type: ignore[arg-type]
            normal=(float(n[0]), float(n[1]), float(n[2])),
            center=(float(c[0]), float(c[1]), float(c[2])),
            area=float(data.get("area", 0.0)),  # type: ignore[arg-type]
        )


@dataclass
class EdgeReference:
    """Topological reference to a B-Rep edge using index + geometric midpoint/length."""

    edge_index: int
    midpoint: tuple[float, float, float]
    length: float
    direction: tuple[float, float, float] = (0.0, 0.0, 1.0)

    def to_dict(self) -> dict[str, object]:
        return {
            "edge_index": self.edge_index,
            "midpoint": list(self.midpoint),
            "length": self.length,
            "direction": list(self.direction),
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> EdgeReference:
        m = data["midpoint"]  # type: ignore[index]
        d = data.get("direction", [0.0, 0.0, 1.0])
        return cls(
            edge_index=int(data["edge_index"]),  # type: ignore[arg-type]
            midpoint=(float(m[0]), float(m[1]), float(m[2])),
            length=float(data.get("length", 0.0)),  # type: ignore[arg-type]
            direction=(float(d[0]), float(d[1]), float(d[2])),  # type: ignore[index]
        )


@dataclass
class RectEntity:
    """2D parametric rectangle centered at (cx, cy)."""

    id: str = field(default_factory=lambda: new_id("rect"))
    cx: ExprValue = "0"
    cy: ExprValue = "0"
    width: ExprValue = "40"
    height: ExprValue = "30"
    role: SketchRole = "auto"

    @property
    def kind(self) -> str:
        return "rect"

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "rect",
            "id": self.id,
            "cx": self.cx,
            "cy": self.cy,
            "width": self.width,
            "height": self.height,
            "role": self.role,
        }


@dataclass
class CircleEntity:
    """2D parametric circle centered at (cx, cy)."""

    id: str = field(default_factory=lambda: new_id("circ"))
    cx: ExprValue = "0"
    cy: ExprValue = "0"
    radius: ExprValue = "10"
    role: SketchRole = "auto"

    @property
    def kind(self) -> str:
        return "circle"

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "circle",
            "id": self.id,
            "cx": self.cx,
            "cy": self.cy,
            "radius": self.radius,
            "role": self.role,
        }


@dataclass
class SlotEntity:
    """2D parametric stadium slot (overall or center-to-center) centered at (cx, cy)."""

    id: str = field(default_factory=lambda: new_id("slot"))
    cx: ExprValue = "0"
    cy: ExprValue = "0"
    length: ExprValue = "30"
    width: ExprValue = "10"
    angle_deg: ExprValue = "0"
    slot_mode: SlotMode = "overall"
    role: SketchRole = "auto"

    @property
    def kind(self) -> str:
        return "slot"

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "slot",
            "id": self.id,
            "cx": self.cx,
            "cy": self.cy,
            "length": self.length,
            "width": self.width,
            "angle_deg": self.angle_deg,
            "slot_mode": self.slot_mode,
            "role": self.role,
        }


@dataclass
class PolygonEntity:
    """2D open or closed polyline/polygon with optional corner fillet radius."""

    id: str = field(default_factory=lambda: new_id("poly"))
    points: list[tuple[ExprValue, ExprValue]] = field(default_factory=list)
    closed: bool = True
    fillet_radius: ExprValue = "0"
    role: SketchRole = "auto"

    @property
    def kind(self) -> str:
        return "polygon"

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "polygon",
            "id": self.id,
            "points": [[px, py] for px, py in self.points],
            "closed": self.closed,
            "fillet_radius": self.fillet_radius,
            "role": self.role,
        }


@dataclass
class RegularPolygonEntity:
    """2D regular N-sided polygon centered at (cx, cy)."""

    id: str = field(default_factory=lambda: new_id("ngon"))
    cx: ExprValue = "0"
    cy: ExprValue = "0"
    radius: ExprValue = "12"
    sides: int = 6
    rotation_deg: ExprValue = "0"
    role: SketchRole = "auto"

    @property
    def kind(self) -> str:
        return "ngon"

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "ngon",
            "id": self.id,
            "cx": self.cx,
            "cy": self.cy,
            "radius": self.radius,
            "sides": self.sides,
            "rotation_deg": self.rotation_deg,
            "role": self.role,
        }


@dataclass
class LineSegmentEntity:
    """2D parametric line segment from (x1, y1) to (x2, y2)."""

    id: str = field(default_factory=lambda: new_id("line"))
    x1: ExprValue = "0"
    y1: ExprValue = "0"
    x2: ExprValue = "20"
    y2: ExprValue = "0"
    role: SketchRole = "auto"

    @property
    def kind(self) -> str:
        return "line"

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "line",
            "id": self.id,
            "x1": self.x1,
            "y1": self.y1,
            "x2": self.x2,
            "y2": self.y2,
            "role": self.role,
        }


LineSegment = LineSegmentEntity

SketchEntity = Union[
    RectEntity,
    CircleEntity,
    SlotEntity,
    PolygonEntity,
    RegularPolygonEntity,
    LineSegmentEntity,
]


def sketch_entity_from_dict(data: dict[str, object]) -> SketchEntity:
    kind = str(data["kind"])
    role = str(data.get("role", "auto"))
    if kind == "rect":
        return RectEntity(
            id=str(data.get("id", new_id("rect"))),
            cx=data.get("cx", "0"),  # type: ignore[arg-type]
            cy=data.get("cy", "0"),  # type: ignore[arg-type]
            width=data.get("width", "40"),  # type: ignore[arg-type]
            height=data.get("height", "30"),  # type: ignore[arg-type]
            role=role,  # type: ignore[arg-type]
        )
    if kind == "circle":
        return CircleEntity(
            id=str(data.get("id", new_id("circ"))),
            cx=data.get("cx", "0"),  # type: ignore[arg-type]
            cy=data.get("cy", "0"),  # type: ignore[arg-type]
            radius=data.get("radius", "10"),  # type: ignore[arg-type]
            role=role,  # type: ignore[arg-type]
        )
    if kind == "slot":
        return SlotEntity(
            id=str(data.get("id", new_id("slot"))),
            cx=data.get("cx", "0"),  # type: ignore[arg-type]
            cy=data.get("cy", "0"),  # type: ignore[arg-type]
            length=data.get("length", "30"),  # type: ignore[arg-type]
            width=data.get("width", "10"),  # type: ignore[arg-type]
            angle_deg=data.get("angle_deg", "0"),  # type: ignore[arg-type]
            slot_mode=str(data.get("slot_mode", "overall")),  # type: ignore[arg-type]
            role=role,  # type: ignore[arg-type]
        )
    if kind == "polygon":
        raw_pts = data.get("points", [])
        pts: list[tuple[ExprValue, ExprValue]] = [
            (pt[0], pt[1])  # type: ignore[index]
            for pt in raw_pts  # type: ignore[union-attr]
        ]
        return PolygonEntity(
            id=str(data.get("id", new_id("poly"))),
            points=pts,
            closed=bool(data.get("closed", True)),
            fillet_radius=data.get("fillet_radius", "0"),  # type: ignore[arg-type]
            role=role,  # type: ignore[arg-type]
        )
    if kind == "ngon":
        return RegularPolygonEntity(
            id=str(data.get("id", new_id("ngon"))),
            cx=data.get("cx", "0"),  # type: ignore[arg-type]
            cy=data.get("cy", "0"),  # type: ignore[arg-type]
            radius=data.get("radius", "12"),  # type: ignore[arg-type]
            sides=int(data.get("sides", 6)),  # type: ignore[arg-type]
            rotation_deg=data.get("rotation_deg", "0"),  # type: ignore[arg-type]
            role=role,  # type: ignore[arg-type]
        )
    if kind in ("line", "line_segment"):
        return LineSegmentEntity(
            id=str(data.get("id", new_id("line"))),
            x1=data.get("x1", "0"),  # type: ignore[arg-type]
            y1=data.get("y1", "0"),  # type: ignore[arg-type]
            x2=data.get("x2", "20"),  # type: ignore[arg-type]
            y2=data.get("y2", "0"),  # type: ignore[arg-type]
            role=role,  # type: ignore[arg-type]
        )
    raise ValueError(f"Unknown sketch entity kind: {kind}")


@dataclass
class OffsetPlaneFeature:
    """Construction plane offset from an origin plane, planar face, or existing offset plane."""

    id: str = field(default_factory=lambda: new_id("plane"))
    name: str = "Offset Plane"
    base_plane: PlaneKind = "XY"
    face_ref: FaceReference | None = None
    base_plane_id: str | None = None
    offset: ExprValue = "20"
    visible: bool = True
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "offset_plane"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "offset_plane",
            "id": self.id,
            "name": self.name,
            "base_plane": self.base_plane,
            "face_ref": None if self.face_ref is None else self.face_ref.to_dict(),
            "base_plane_id": self.base_plane_id,
            "offset": self.offset,
            "visible": self.visible,
            "suppressed": self.suppressed,
        }


@dataclass
class SketchFeature:
    """2D parametric sketch placed on an origin plane, construction plane, or planar face."""

    id: str = field(default_factory=lambda: new_id("sketch"))
    name: str = "Sketch"
    plane_kind: PlaneKind = "XY"
    face_ref: FaceReference | None = None
    plane_feature_id: str | None = None
    offset: ExprValue = "0"
    entities: list[SketchEntity] = field(default_factory=list)
    visible: bool = True
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "sketch"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "sketch",
            "id": self.id,
            "name": self.name,
            "plane_kind": self.plane_kind,
            "face_ref": None if self.face_ref is None else self.face_ref.to_dict(),
            "plane_feature_id": self.plane_feature_id,
            "offset": self.offset,
            "entities": [e.to_dict() for e in self.entities],
            "visible": self.visible,
            "suppressed": self.suppressed,
        }


@dataclass
class ExtrudeFeature:
    """Extrude a sketch profile by a distance or through-all with join, cut, intersect, or new body."""

    id: str = field(default_factory=lambda: new_id("extrude"))
    name: str = "Extrude"
    sketch_id: str = ""
    distance: ExprValue = "20"
    operation: ExtrudeOp = "new_body"
    direction: ExtrudeDir = "positive"
    taper_deg: ExprValue = "0"
    extent: ExtrudeExtent = "distance"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "extrude"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "extrude",
            "id": self.id,
            "name": self.name,
            "sketch_id": self.sketch_id,
            "distance": self.distance,
            "operation": self.operation,
            "direction": self.direction,
            "taper_deg": self.taper_deg,
            "extent": self.extent,
            "suppressed": self.suppressed,
        }


@dataclass
class RevolveFeature:
    """Revolve a sketch profile around its local X or Y axis."""

    id: str = field(default_factory=lambda: new_id("revolve"))
    name: str = "Revolve"
    sketch_id: str = ""
    axis: RevolveAxis = "Y"
    angle_deg: ExprValue = "360"
    operation: ExtrudeOp = "new_body"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "revolve"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "revolve",
            "id": self.id,
            "name": self.name,
            "sketch_id": self.sketch_id,
            "axis": self.axis,
            "angle_deg": self.angle_deg,
            "operation": self.operation,
            "suppressed": self.suppressed,
        }


@dataclass
class HoleFeature:
    """Drilled hole (simple, countersink, or counterbore) placed on a planar face or plane."""

    id: str = field(default_factory=lambda: new_id("hole"))
    name: str = "Hole"
    plane_kind: PlaneKind = "FACE"
    face_ref: FaceReference | None = None
    plane_feature_id: str | None = None
    sketch_id: str | None = None
    x: ExprValue = "0"
    y: ExprValue = "0"
    hole_type: HoleType = "simple"
    diameter: ExprValue = "8"
    depth: ExprValue = "15"
    through_all: bool = False
    csink_diameter: ExprValue = "14"
    csink_angle: ExprValue = "82"
    cbore_diameter: ExprValue = "14"
    cbore_depth: ExprValue = "4"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "hole"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "hole",
            "id": self.id,
            "name": self.name,
            "plane_kind": self.plane_kind,
            "face_ref": None if self.face_ref is None else self.face_ref.to_dict(),
            "plane_feature_id": self.plane_feature_id,
            "sketch_id": self.sketch_id,
            "x": self.x,
            "y": self.y,
            "hole_type": self.hole_type,
            "diameter": self.diameter,
            "depth": self.depth,
            "through_all": self.through_all,
            "csink_diameter": self.csink_diameter,
            "csink_angle": self.csink_angle,
            "cbore_diameter": self.cbore_diameter,
            "cbore_depth": self.cbore_depth,
            "suppressed": self.suppressed,
        }


@dataclass
class ShellFeature:
    """Hollow out the active solid body with uniform wall thickness and optional open faces."""

    id: str = field(default_factory=lambda: new_id("shell"))
    name: str = "Shell"
    open_faces: list[FaceReference] = field(default_factory=list)
    thickness: ExprValue = "2.5"
    direction: ShellDirection = "inward"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "shell"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "shell",
            "id": self.id,
            "name": self.name,
            "open_faces": [face.to_dict() for face in self.open_faces],
            "thickness": self.thickness,
            "direction": self.direction,
            "suppressed": self.suppressed,
        }


@dataclass
class SweepFeature:
    """Sweep a 2D sketch profile along a sketch wire or B-Rep edge path."""

    id: str = field(default_factory=lambda: new_id("sweep"))
    name: str = "Sweep"
    profile_sketch_id: str = ""
    path_source: Literal["sketch", "edge"] = "sketch"
    path_sketch_id: str = ""
    path_edges: list[EdgeReference] = field(default_factory=list)
    operation: ExtrudeOp = "new_body"
    transition: SweepTransition = "round"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "sweep"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "sweep",
            "id": self.id,
            "name": self.name,
            "profile_sketch_id": self.profile_sketch_id,
            "path_source": self.path_source,
            "path_sketch_id": self.path_sketch_id,
            "path_edges": [edge.to_dict() for edge in self.path_edges],
            "operation": self.operation,
            "transition": self.transition,
            "suppressed": self.suppressed,
        }


@dataclass
class LoftFeature:
    """Loft smoothly or with ruled faces between two or more sketch profiles."""

    id: str = field(default_factory=lambda: new_id("loft"))
    name: str = "Loft"
    sketch_ids: list[str] = field(default_factory=list)
    ruled: bool = False
    operation: ExtrudeOp = "new_body"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "loft"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "loft",
            "id": self.id,
            "name": self.name,
            "sketch_ids": list(self.sketch_ids),
            "ruled": self.ruled,
            "operation": self.operation,
            "suppressed": self.suppressed,
        }


@dataclass
class PatternFeature:
    """Rectangular or circular pattern of a body or recent additive/subtractive feature."""

    id: str = field(default_factory=lambda: new_id("pattern"))
    name: str = "Pattern"
    pattern_type: PatternType = "rectangular"
    target_mode: Literal["auto", "body", "feature"] = "auto"
    target_feature_id: str | None = None
    dir1_axis: AxisName = "X"
    count1: ExprValue = "3"
    spacing1: ExprValue = "25"
    dir2_axis: AxisName = "Y"
    count2: ExprValue = "1"
    spacing2: ExprValue = "25"
    axis: AxisName = "Z"
    count: ExprValue = "4"
    total_angle: ExprValue = "360"
    center: tuple[ExprValue, ExprValue, ExprValue] = ("0", "0", "0")
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "pattern"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "pattern",
            "id": self.id,
            "name": self.name,
            "pattern_type": self.pattern_type,
            "target_mode": self.target_mode,
            "target_feature_id": self.target_feature_id,
            "dir1_axis": self.dir1_axis,
            "count1": self.count1,
            "spacing1": self.spacing1,
            "dir2_axis": self.dir2_axis,
            "count2": self.count2,
            "spacing2": self.spacing2,
            "axis": self.axis,
            "count": self.count,
            "total_angle": self.total_angle,
            "center": list(self.center),
            "suppressed": self.suppressed,
        }


@dataclass
class MirrorFeature:
    """Mirror the solid body or recent feature across a plane."""

    id: str = field(default_factory=lambda: new_id("mirror"))
    name: str = "Mirror"
    mirror_plane: PlaneKind = "YZ"
    face_ref: FaceReference | None = None
    plane_feature_id: str | None = None
    keep_original: bool = True
    target_mode: Literal["body", "feature"] = "body"
    target_feature_id: str | None = None
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "mirror"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "mirror",
            "id": self.id,
            "name": self.name,
            "mirror_plane": self.mirror_plane,
            "face_ref": None if self.face_ref is None else self.face_ref.to_dict(),
            "plane_feature_id": self.plane_feature_id,
            "keep_original": self.keep_original,
            "target_mode": self.target_mode,
            "target_feature_id": self.target_feature_id,
            "suppressed": self.suppressed,
        }


@dataclass
class StepImportFeature:
    """Import a B-Rep solid body from an external STEP/IGES/BREP file."""

    id: str = field(default_factory=lambda: new_id("step"))
    name: str = "CAD Import"
    file_path: str = ""
    operation: ExtrudeOp = "new_body"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "step_import"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "step_import",
            "id": self.id,
            "name": self.name,
            "file_path": self.file_path,
            "operation": self.operation,
            "suppressed": self.suppressed,
        }


@dataclass
class MeshImportFeature:
    """Import a triangle mesh body from STL (binary/ASCII), OBJ, or 3MF."""

    id: str = field(default_factory=lambda: new_id("mesh"))
    name: str = "Mesh Import"
    file_path: str = ""
    file_format: Literal["auto", "stl", "obj", "3mf"] = "auto"
    source_units: Literal["mm", "cm", "m", "in", "ft"] = "mm"
    scale: ExprValue = "1"
    center_on_origin: bool = True
    place_on_ground: bool = True
    repair_on_load: bool = True
    convert_to_solid: bool = False
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "mesh_import"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "mesh_import",
            "id": self.id,
            "name": self.name,
            "file_path": self.file_path,
            "file_format": self.file_format,
            "source_units": self.source_units,
            "scale": self.scale,
            "center_on_origin": self.center_on_origin,
            "place_on_ground": self.place_on_ground,
            "repair_on_load": self.repair_on_load,
            "convert_to_solid": self.convert_to_solid,
            "suppressed": self.suppressed,
        }


@dataclass
class PrimitiveFeature:
    """Direct 3D solid primitive (Box, Cylinder, Sphere, or Torus)."""

    id: str = field(default_factory=lambda: new_id("prim"))
    name: str = "Primitive"
    shape: Literal["box", "cylinder", "sphere", "torus"] = "box"
    operation: ExtrudeOp = "new_body"
    dim1: ExprValue = "40"
    dim2: ExprValue = "30"
    dim3: ExprValue = "20"
    offset_x: ExprValue = "0"
    offset_y: ExprValue = "0"
    offset_z: ExprValue = "0"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "primitive"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "primitive",
            "id": self.id,
            "name": self.name,
            "shape": self.shape,
            "operation": self.operation,
            "dim1": self.dim1,
            "dim2": self.dim2,
            "dim3": self.dim3,
            "offset_x": self.offset_x,
            "offset_y": self.offset_y,
            "offset_z": self.offset_z,
            "suppressed": self.suppressed,
        }


@dataclass
class CombineFeature:
    """Boolean Combine (Join, Cut, Intersect) with a tool body or separate multi-solids."""

    id: str = field(default_factory=lambda: new_id("comb"))
    name: str = "Combine"
    mode: Literal["tool_primitive", "bodies"] = "tool_primitive"
    operation: Literal["join", "cut", "intersect"] = "cut"
    tool_shape: Literal["box", "cylinder", "sphere"] = "box"
    dim1: ExprValue = "25"
    dim2: ExprValue = "25"
    dim3: ExprValue = "30"
    offset_x: ExprValue = "0"
    offset_y: ExprValue = "0"
    offset_z: ExprValue = "0"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "combine"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "combine",
            "id": self.id,
            "name": self.name,
            "mode": self.mode,
            "operation": self.operation,
            "tool_shape": self.tool_shape,
            "dim1": self.dim1,
            "dim2": self.dim2,
            "dim3": self.dim3,
            "offset_x": self.offset_x,
            "offset_y": self.offset_y,
            "offset_z": self.offset_z,
            "suppressed": self.suppressed,
        }


@dataclass
class SplitBodyFeature:
    """Split active solid body across a reference plane or offset plane."""

    id: str = field(default_factory=lambda: new_id("split"))
    name: str = "Split Body"
    split_plane: PlaneKind = "XY"
    face_ref: FaceReference | None = None
    plane_feature_id: str | None = None
    offset: ExprValue = "10"
    keep_side: Literal["positive", "negative", "both"] = "both"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "split_body"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "split_body",
            "id": self.id,
            "name": self.name,
            "split_plane": self.split_plane,
            "face_ref": None if self.face_ref is None else self.face_ref.to_dict(),
            "plane_feature_id": self.plane_feature_id,
            "offset": self.offset,
            "keep_side": self.keep_side,
            "suppressed": self.suppressed,
        }


@dataclass
class MoveCopyFeature:
    """Rigid 3D translation + Euler rotation (with optional copy) of active bodies."""

    id: str = field(default_factory=lambda: new_id("move"))
    name: str = "Move / Copy"
    dx: ExprValue = "0"
    dy: ExprValue = "0"
    dz: ExprValue = "0"
    rx_deg: ExprValue = "0"
    ry_deg: ExprValue = "0"
    rz_deg: ExprValue = "0"
    create_copy: bool = False
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "move_copy"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "move_copy",
            "id": self.id,
            "name": self.name,
            "dx": self.dx,
            "dy": self.dy,
            "dz": self.dz,
            "rx_deg": self.rx_deg,
            "ry_deg": self.ry_deg,
            "rz_deg": self.rz_deg,
            "create_copy": self.create_copy,
            "suppressed": self.suppressed,
        }


@dataclass
class SurfaceFeature:
    """Surface modeling operation: Patch, Thicken, Stitch, Trim, or Extend."""

    id: str = field(default_factory=lambda: new_id("surf"))
    name: str = "Surface"
    mode: Literal["patch", "thicken", "stitch", "trim", "extend"] = "thicken"
    sketch_id: str | None = None
    thickness: ExprValue = "2.5"
    distance: ExprValue = "12"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "surface_op"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "surface_op",
            "id": self.id,
            "name": self.name,
            "mode": self.mode,
            "sketch_id": self.sketch_id,
            "thickness": self.thickness,
            "distance": self.distance,
            "suppressed": self.suppressed,
        }


@dataclass
class MeshOpFeature:
    """ParaMesh operation: Tessellate, Repair, Reduce, Smooth, Plane Cut, or Convert to BRep."""

    id: str = field(default_factory=lambda: new_id("meshop"))
    name: str = "Mesh Operation"
    op_kind: Literal["tessellate", "repair", "reduce", "smooth", "plane_cut", "convert_brep"] = "repair"
    target_ratio: ExprValue = "0.5"
    smooth_iterations: ExprValue = "2"
    cut_plane: AxisName = "Z"
    cut_offset: ExprValue = "10"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "mesh_op"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "mesh_op",
            "id": self.id,
            "name": self.name,
            "op_kind": self.op_kind,
            "target_ratio": self.target_ratio,
            "smooth_iterations": self.smooth_iterations,
            "cut_plane": self.cut_plane,
            "cut_offset": self.cut_offset,
            "suppressed": self.suppressed,
        }


@dataclass
class SheetMetalFeature:
    """Sheet metal gauge rule, bent L-flange, hem, or flat pattern unfold."""

    id: str = field(default_factory=lambda: new_id("sheet"))
    name: str = "Sheet Metal"
    op_kind: Literal["flange", "hem", "rules", "unfold"] = "flange"
    length: ExprValue = "60"
    width: ExprValue = "40"
    flange_height: ExprValue = "25"
    thickness: ExprValue = "2"
    bend_radius: ExprValue = "2"
    k_factor: ExprValue = "0.44"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "sheet_metal"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "sheet_metal",
            "id": self.id,
            "name": self.name,
            "op_kind": self.op_kind,
            "length": self.length,
            "width": self.width,
            "flange_height": self.flange_height,
            "thickness": self.thickness,
            "bend_radius": self.bend_radius,
            "k_factor": self.k_factor,
            "suppressed": self.suppressed,
        }


@dataclass
class PlasticFeature:
    """Plastic design features: Rib, Mounting Boss, or Snap Fit."""

    id: str = field(default_factory=lambda: new_id("plastic"))
    name: str = "Plastic Feature"
    op_kind: Literal["rib", "boss", "snap_fit"] = "boss"
    thickness: ExprValue = "2.5"
    height: ExprValue = "16"
    diameter: ExprValue = "12"
    bore_diameter: ExprValue = "4.5"
    offset_x: ExprValue = "0"
    offset_y: ExprValue = "0"
    offset_z: ExprValue = "0"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "plastic_op"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "plastic_op",
            "id": self.id,
            "name": self.name,
            "op_kind": self.op_kind,
            "thickness": self.thickness,
            "height": self.height,
            "diameter": self.diameter,
            "bore_diameter": self.bore_diameter,
            "offset_x": self.offset_x,
            "offset_y": self.offset_y,
            "offset_z": self.offset_z,
            "suppressed": self.suppressed,
        }


@dataclass
class FilletFeature:
    """Round selected B-Rep edges (or all solid edges) with a radius."""

    id: str = field(default_factory=lambda: new_id("fillet"))
    name: str = "Fillet"
    mode: Literal["edges", "all_edges"] = "edges"
    edges: list[EdgeReference] = field(default_factory=list)
    radius: ExprValue = "2"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "fillet"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "fillet",
            "id": self.id,
            "name": self.name,
            "mode": self.mode,
            "edges": [edge.to_dict() for edge in self.edges],
            "radius": self.radius,
            "suppressed": self.suppressed,
        }


@dataclass
class ChamferFeature:
    """Bevel selected B-Rep edges (or all solid edges) by a distance."""

    id: str = field(default_factory=lambda: new_id("chamfer"))
    name: str = "Chamfer"
    mode: Literal["edges", "all_edges"] = "edges"
    edges: list[EdgeReference] = field(default_factory=list)
    distance: ExprValue = "1.5"
    suppressed: bool = False

    @property
    def feature_type(self) -> str:
        return "chamfer"

    def to_dict(self) -> dict[str, object]:
        return {
            "feature_type": "chamfer",
            "id": self.id,
            "name": self.name,
            "mode": self.mode,
            "edges": [edge.to_dict() for edge in self.edges],
            "distance": self.distance,
            "suppressed": self.suppressed,
        }


CadFeature = Union[
    OffsetPlaneFeature,
    SketchFeature,
    ExtrudeFeature,
    RevolveFeature,
    HoleFeature,
    ShellFeature,
    SweepFeature,
    LoftFeature,
    PatternFeature,
    MirrorFeature,
    StepImportFeature,
    MeshImportFeature,
    PrimitiveFeature,
    CombineFeature,
    SplitBodyFeature,
    MoveCopyFeature,
    SurfaceFeature,
    MeshOpFeature,
    SheetMetalFeature,
    PlasticFeature,
    FilletFeature,
    ChamferFeature,
]


def feature_from_dict(data: dict[str, object]) -> CadFeature:
    ftype = str(data["feature_type"])
    if ftype == "offset_plane":
        face_raw = data.get("face_ref")
        return OffsetPlaneFeature(
            id=str(data.get("id", new_id("plane"))),
            name=str(data.get("name", "Offset Plane")),
            base_plane=str(data.get("base_plane", "XY")),  # type: ignore[arg-type]
            face_ref=(
                None
                if face_raw is None
                else FaceReference.from_dict(face_raw)  # type: ignore[arg-type]
            ),
            base_plane_id=(
                None if data.get("base_plane_id") is None else str(data["base_plane_id"])
            ),
            offset=data.get("offset", "20"),  # type: ignore[arg-type]
            visible=bool(data.get("visible", True)),
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "sketch":
        face_raw = data.get("face_ref")
        return SketchFeature(
            id=str(data.get("id", new_id("sketch"))),
            name=str(data.get("name", "Sketch")),
            plane_kind=str(data.get("plane_kind", "XY")),  # type: ignore[arg-type]
            face_ref=(
                None
                if face_raw is None
                else FaceReference.from_dict(face_raw)  # type: ignore[arg-type]
            ),
            plane_feature_id=(
                None
                if data.get("plane_feature_id") is None
                else str(data["plane_feature_id"])
            ),
            offset=data.get("offset", "0"),  # type: ignore[arg-type]
            entities=[
                sketch_entity_from_dict(item)  # type: ignore[arg-type]
                for item in data.get("entities", [])  # type: ignore[union-attr]
            ],
            visible=bool(data.get("visible", True)),
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "extrude":
        return ExtrudeFeature(
            id=str(data.get("id", new_id("extrude"))),
            name=str(data.get("name", "Extrude")),
            sketch_id=str(data.get("sketch_id", "")),
            distance=data.get("distance", "20"),  # type: ignore[arg-type]
            operation=str(data.get("operation", "new_body")),  # type: ignore[arg-type]
            direction=str(data.get("direction", "positive")),  # type: ignore[arg-type]
            taper_deg=data.get("taper_deg", "0"),  # type: ignore[arg-type]
            extent=str(data.get("extent", "distance")),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "revolve":
        return RevolveFeature(
            id=str(data.get("id", new_id("revolve"))),
            name=str(data.get("name", "Revolve")),
            sketch_id=str(data.get("sketch_id", "")),
            axis=str(data.get("axis", "Y")),  # type: ignore[arg-type]
            angle_deg=data.get("angle_deg", "360"),  # type: ignore[arg-type]
            operation=str(data.get("operation", "new_body")),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "hole":
        face_raw = data.get("face_ref")
        return HoleFeature(
            id=str(data.get("id", new_id("hole"))),
            name=str(data.get("name", "Hole")),
            plane_kind=str(data.get("plane_kind", "FACE")),  # type: ignore[arg-type]
            face_ref=(
                None
                if face_raw is None
                else FaceReference.from_dict(face_raw)  # type: ignore[arg-type]
            ),
            plane_feature_id=(
                None
                if data.get("plane_feature_id") is None
                else str(data["plane_feature_id"])
            ),
            sketch_id=(
                None if data.get("sketch_id") is None else str(data["sketch_id"])
            ),
            x=data.get("x", "0"),  # type: ignore[arg-type]
            y=data.get("y", "0"),  # type: ignore[arg-type]
            hole_type=str(data.get("hole_type", "simple")),  # type: ignore[arg-type]
            diameter=data.get("diameter", "8"),  # type: ignore[arg-type]
            depth=data.get("depth", "15"),  # type: ignore[arg-type]
            through_all=bool(data.get("through_all", False)),
            csink_diameter=data.get("csink_diameter", "14"),  # type: ignore[arg-type]
            csink_angle=data.get("csink_angle", "82"),  # type: ignore[arg-type]
            cbore_diameter=data.get("cbore_diameter", "14"),  # type: ignore[arg-type]
            cbore_depth=data.get("cbore_depth", "4"),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "shell":
        raw_faces = data.get("open_faces", [])
        return ShellFeature(
            id=str(data.get("id", new_id("shell"))),
            name=str(data.get("name", "Shell")),
            open_faces=[
                FaceReference.from_dict(item)  # type: ignore[arg-type]
                for item in raw_faces  # type: ignore[union-attr]
            ],
            thickness=data.get("thickness", "2.5"),  # type: ignore[arg-type]
            direction=str(data.get("direction", "inward")),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "sweep":
        return SweepFeature(
            id=str(data.get("id", new_id("sweep"))),
            name=str(data.get("name", "Sweep")),
            profile_sketch_id=str(
                data.get("profile_sketch_id", data.get("sketch_id", ""))
            ),
            path_source=str(data.get("path_source", "sketch")),  # type: ignore[arg-type]
            path_sketch_id=str(data.get("path_sketch_id", "")),
            path_edges=[
                EdgeReference.from_dict(item)  # type: ignore[arg-type]
                for item in data.get("path_edges", [])  # type: ignore[union-attr]
            ],
            operation=str(data.get("operation", "new_body")),  # type: ignore[arg-type]
            transition=str(data.get("transition", "round")),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "loft":
        return LoftFeature(
            id=str(data.get("id", new_id("loft"))),
            name=str(data.get("name", "Loft")),
            sketch_ids=[
                str(sid) for sid in data.get("sketch_ids", [])  # type: ignore[union-attr]
            ],
            ruled=bool(data.get("ruled", False)),
            operation=str(data.get("operation", "new_body")),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "pattern":
        raw_center = data.get("center", ["0", "0", "0"])
        c_list = list(raw_center)  # type: ignore[arg-type]
        return PatternFeature(
            id=str(data.get("id", new_id("pattern"))),
            name=str(data.get("name", "Pattern")),
            pattern_type=str(data.get("pattern_type", "rectangular")),  # type: ignore[arg-type]
            target_mode=str(data.get("target_mode", "auto")),  # type: ignore[arg-type]
            target_feature_id=(
                None
                if data.get("target_feature_id") is None
                else str(data["target_feature_id"])
            ),
            dir1_axis=str(data.get("dir1_axis", "X")),  # type: ignore[arg-type]
            count1=data.get("count1", "3"),  # type: ignore[arg-type]
            spacing1=data.get("spacing1", "25"),  # type: ignore[arg-type]
            dir2_axis=str(data.get("dir2_axis", "Y")),  # type: ignore[arg-type]
            count2=data.get("count2", "1"),  # type: ignore[arg-type]
            spacing2=data.get("spacing2", "25"),  # type: ignore[arg-type]
            axis=str(data.get("axis", "Z")),  # type: ignore[arg-type]
            count=data.get("count", "4"),  # type: ignore[arg-type]
            total_angle=data.get("total_angle", "360"),  # type: ignore[arg-type]
            center=(c_list[0], c_list[1], c_list[2]),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "mirror":
        face_raw = data.get("face_ref")
        return MirrorFeature(
            id=str(data.get("id", new_id("mirror"))),
            name=str(data.get("name", "Mirror")),
            mirror_plane=str(data.get("mirror_plane", "YZ")),  # type: ignore[arg-type]
            face_ref=(
                None
                if face_raw is None
                else FaceReference.from_dict(face_raw)  # type: ignore[arg-type]
            ),
            plane_feature_id=(
                None
                if data.get("plane_feature_id") is None
                else str(data["plane_feature_id"])
            ),
            keep_original=bool(data.get("keep_original", True)),
            target_mode=str(data.get("target_mode", "body")),  # type: ignore[arg-type]
            target_feature_id=(
                None
                if data.get("target_feature_id") is None
                else str(data["target_feature_id"])
            ),
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "step_import":
        return StepImportFeature(
            id=str(data.get("id", new_id("step"))),
            name=str(data.get("name", "CAD Import")),
            file_path=str(data.get("file_path", "")),
            operation=str(data.get("operation", "new_body")),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "mesh_import":
        return MeshImportFeature(
            id=str(data.get("id", new_id("mesh"))),
            name=str(data.get("name", "Mesh Import")),
            file_path=str(data.get("file_path", "")),
            file_format=str(data.get("file_format", "auto")),  # type: ignore[arg-type]
            source_units=str(data.get("source_units", "mm")),  # type: ignore[arg-type]
            scale=data.get("scale", "1"),  # type: ignore[arg-type]
            center_on_origin=bool(data.get("center_on_origin", True)),
            place_on_ground=bool(data.get("place_on_ground", True)),
            repair_on_load=bool(data.get("repair_on_load", True)),
            convert_to_solid=bool(data.get("convert_to_solid", False)),
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "primitive":
        return PrimitiveFeature(
            id=str(data.get("id", new_id("prim"))),
            name=str(data.get("name", "Primitive")),
            shape=str(data.get("shape", "box")),  # type: ignore[arg-type]
            operation=str(data.get("operation", "new_body")),  # type: ignore[arg-type]
            dim1=data.get("dim1", "40"),  # type: ignore[arg-type]
            dim2=data.get("dim2", "30"),  # type: ignore[arg-type]
            dim3=data.get("dim3", "20"),  # type: ignore[arg-type]
            offset_x=data.get("offset_x", "0"),  # type: ignore[arg-type]
            offset_y=data.get("offset_y", "0"),  # type: ignore[arg-type]
            offset_z=data.get("offset_z", "0"),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "combine":
        return CombineFeature(
            id=str(data.get("id", new_id("comb"))),
            name=str(data.get("name", "Combine")),
            mode=str(data.get("mode", "tool_primitive")),  # type: ignore[arg-type]
            operation=str(data.get("operation", "cut")),  # type: ignore[arg-type]
            tool_shape=str(data.get("tool_shape", "box")),  # type: ignore[arg-type]
            dim1=data.get("dim1", "25"),  # type: ignore[arg-type]
            dim2=data.get("dim2", "25"),  # type: ignore[arg-type]
            dim3=data.get("dim3", "30"),  # type: ignore[arg-type]
            offset_x=data.get("offset_x", "0"),  # type: ignore[arg-type]
            offset_y=data.get("offset_y", "0"),  # type: ignore[arg-type]
            offset_z=data.get("offset_z", "0"),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "split_body":
        face_raw = data.get("face_ref")
        return SplitBodyFeature(
            id=str(data.get("id", new_id("split"))),
            name=str(data.get("name", "Split Body")),
            split_plane=str(data.get("split_plane", "XY")),  # type: ignore[arg-type]
            face_ref=(
                None if face_raw is None else FaceReference.from_dict(face_raw)  # type: ignore[arg-type]
            ),
            plane_feature_id=(
                None if data.get("plane_feature_id") is None else str(data["plane_feature_id"])
            ),
            offset=data.get("offset", "10"),  # type: ignore[arg-type]
            keep_side=str(data.get("keep_side", "both")),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "move_copy":
        return MoveCopyFeature(
            id=str(data.get("id", new_id("move"))),
            name=str(data.get("name", "Move / Copy")),
            dx=data.get("dx", "0"),  # type: ignore[arg-type]
            dy=data.get("dy", "0"),  # type: ignore[arg-type]
            dz=data.get("dz", "0"),  # type: ignore[arg-type]
            rx_deg=data.get("rx_deg", "0"),  # type: ignore[arg-type]
            ry_deg=data.get("ry_deg", "0"),  # type: ignore[arg-type]
            rz_deg=data.get("rz_deg", "0"),  # type: ignore[arg-type]
            create_copy=bool(data.get("create_copy", False)),
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "surface_op":
        return SurfaceFeature(
            id=str(data.get("id", new_id("surf"))),
            name=str(data.get("name", "Surface")),
            mode=str(data.get("mode", "thicken")),  # type: ignore[arg-type]
            sketch_id=None if data.get("sketch_id") is None else str(data["sketch_id"]),
            thickness=data.get("thickness", "2.5"),  # type: ignore[arg-type]
            distance=data.get("distance", "12"),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "mesh_op":
        return MeshOpFeature(
            id=str(data.get("id", new_id("meshop"))),
            name=str(data.get("name", "Mesh Operation")),
            op_kind=str(data.get("op_kind", "repair")),  # type: ignore[arg-type]
            target_ratio=data.get("target_ratio", "0.5"),  # type: ignore[arg-type]
            smooth_iterations=data.get("smooth_iterations", "2"),  # type: ignore[arg-type]
            cut_plane=str(data.get("cut_plane", "Z")),  # type: ignore[arg-type]
            cut_offset=data.get("cut_offset", "10"),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "sheet_metal":
        return SheetMetalFeature(
            id=str(data.get("id", new_id("sheet"))),
            name=str(data.get("name", "Sheet Metal")),
            op_kind=str(data.get("op_kind", "flange")),  # type: ignore[arg-type]
            length=data.get("length", "60"),  # type: ignore[arg-type]
            width=data.get("width", "40"),  # type: ignore[arg-type]
            flange_height=data.get("flange_height", "25"),  # type: ignore[arg-type]
            thickness=data.get("thickness", "2"),  # type: ignore[arg-type]
            bend_radius=data.get("bend_radius", "2"),  # type: ignore[arg-type]
            k_factor=data.get("k_factor", "0.44"),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "plastic_op":
        return PlasticFeature(
            id=str(data.get("id", new_id("plastic"))),
            name=str(data.get("name", "Plastic Feature")),
            op_kind=str(data.get("op_kind", "boss")),  # type: ignore[arg-type]
            thickness=data.get("thickness", "2.5"),  # type: ignore[arg-type]
            height=data.get("height", "16"),  # type: ignore[arg-type]
            diameter=data.get("diameter", "12"),  # type: ignore[arg-type]
            bore_diameter=data.get("bore_diameter", "4.5"),  # type: ignore[arg-type]
            offset_x=data.get("offset_x", "0"),  # type: ignore[arg-type]
            offset_y=data.get("offset_y", "0"),  # type: ignore[arg-type]
            offset_z=data.get("offset_z", "0"),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "fillet":
        return FilletFeature(
            id=str(data.get("id", new_id("fillet"))),
            name=str(data.get("name", "Fillet")),
            mode=str(data.get("mode", "edges")),  # type: ignore[arg-type]
            edges=[
                EdgeReference.from_dict(item)  # type: ignore[arg-type]
                for item in data.get("edges", [])  # type: ignore[union-attr]
            ],
            radius=data.get("radius", "2"),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    if ftype == "chamfer":
        return ChamferFeature(
            id=str(data.get("id", new_id("chamfer"))),
            name=str(data.get("name", "Chamfer")),
            mode=str(data.get("mode", "edges")),  # type: ignore[arg-type]
            edges=[
                EdgeReference.from_dict(item)  # type: ignore[arg-type]
                for item in data.get("edges", [])  # type: ignore[union-attr]
            ],
            distance=data.get("distance", "1.5"),  # type: ignore[arg-type]
            suppressed=bool(data.get("suppressed", False)),
        )
    raise ValueError(f"Unknown feature_type: {ftype}")


@dataclass
class CadDocument:
    """Root parametric CAD document storing parameters, appearance, timeline features, and rollback."""

    name: str = "Untitled"
    units: str = "mm"
    design_mode: str = "Part Design"
    material_id: str = "aluminum"
    parameters: list[ParameterDef] = field(default_factory=list)
    features: list[CadFeature] = field(default_factory=list)
    rollback_index: int | None = None

    def clone(self) -> CadDocument:
        return deepcopy(self)

    def effective_feature_count(self) -> int:
        if self.rollback_index is None:
            return len(self.features)
        return max(0, min(self.rollback_index, len(self.features)))

    def find_feature(self, feature_id: str) -> CadFeature | None:
        return next((f for f in self.features if f.id == feature_id), None)

    def next_feature_name(self, base: str) -> str:
        existing = {f.name for f in self.features}
        idx = 1
        while f"{base} {idx}" in existing:
            idx += 1
        return f"{base} {idx}"

    def to_dict(self) -> dict[str, object]:
        return {
            "format": "fusion-cad-studio/v1",
            "name": self.name,
            "units": self.units,
            "design_mode": self.design_mode,
            "material_id": self.material_id,
            "parameters": [p.to_dict() for p in self.parameters],
            "features": [f.to_dict() for f in self.features],
            "rollback_index": self.rollback_index,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> CadDocument:
        raw_rollback = data.get("rollback_index")
        return cls(
            name=str(data.get("name", "Untitled Part")),
            units=str(data.get("units", "mm")),
            design_mode=str(data.get("design_mode", "Part Design")),
            material_id=str(data.get("material_id", "aluminum")),
            parameters=[
                ParameterDef.from_dict(item)  # type: ignore[arg-type]
                for item in data.get("parameters", [])  # type: ignore[union-attr]
            ],
            features=[
                feature_from_dict(item)  # type: ignore[arg-type]
                for item in data.get("features", [])  # type: ignore[union-attr]
            ],
            rollback_index=None if raw_rollback is None else int(raw_rollback),  # type: ignore[arg-type]
        )

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> CadDocument:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(data)


class UndoHistory:
    """Snapshot-based undo/redo manager for parametric CAD documents."""

    def __init__(self, initial: CadDocument, max_depth: int = 80) -> None:
        self._stack: list[dict[str, object]] = [initial.to_dict()]
        self._cursor = 0
        self._max_depth = max_depth

    def push(self, doc: CadDocument) -> None:
        snapshot = doc.to_dict()
        if snapshot == self._stack[self._cursor]:
            return
        self._stack = self._stack[: self._cursor + 1]
        self._stack.append(snapshot)
        if len(self._stack) > self._max_depth:
            self._stack.pop(0)
        self._cursor = len(self._stack) - 1

    @property
    def can_undo(self) -> bool:
        return self._cursor > 0

    @property
    def can_redo(self) -> bool:
        return self._cursor + 1 < len(self._stack)

    def undo(self) -> CadDocument | None:
        if not self.can_undo:
            return None
        self._cursor -= 1
        return CadDocument.from_dict(deepcopy(self._stack[self._cursor]))

    def redo(self) -> CadDocument | None:
        if not self.can_redo:
            return None
        self._cursor += 1
        return CadDocument.from_dict(deepcopy(self._stack[self._cursor]))
