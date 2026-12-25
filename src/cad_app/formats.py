"""Universal 3D/2D CAD & Mesh translators (STL, OBJ, 3MF, STEP, IGES, BREP, DXF, SVG) and mesh processing."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Iterable

import build123d as bd
import ezdxf
import lib3mf
import numpy as np
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeSolid,
    BRepBuilderAPI_Sewing,
)
from OCP.BRepTools import BRepTools
from OCP.gp import gp_Pnt
from OCP.IGESControl import IGESControl_Reader, IGESControl_Writer
from OCP.IFSelect import IFSelect_RetDone
from OCP.TopoDS import TopoDS, TopoDS_Shell
import svgelements

from cad_app.model import CircleEntity, LineSegmentEntity, PolygonEntity, SketchEntity


_UNIT_TO_MM: dict[str, float] = {
    "mm": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "in": 25.4,
    "inch": 25.4,
    "ft": 304.8,
}


def unit_scale_to_mm(unit: str) -> float:
    """Convert unit identifier into millimeter multiplier."""
    return _UNIT_TO_MM.get(unit.strip().lower(), 1.0)


def normalize_mesh_arrays(
    verts: np.ndarray, indices: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return contiguous float32 `(verts, normals, indices)` with recomputed smooth normals."""
    v = np.asarray(verts, dtype=np.float32)
    idx = np.asarray(indices, dtype=np.uint32).reshape(-1, 3)
    if len(v) == 0 or len(idx) == 0:
        return np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.uint32)

    p0 = v[idx[:, 0]].astype(np.float64)
    p1 = v[idx[:, 1]].astype(np.float64)
    p2 = v[idx[:, 2]].astype(np.float64)
    cross = np.cross(p1 - p0, p2 - p0)

    norms = np.zeros((len(v), 3), dtype=np.float64)
    np.add.at(norms, idx[:, 0], cross)
    np.add.at(norms, idx[:, 1], cross)
    np.add.at(norms, idx[:, 2], cross)

    lens = np.linalg.norm(norms, axis=1, keepdims=True)
    safe = lens > 1e-9
    norms[safe[:, 0]] /= lens[safe[:, 0]]
    norms[~safe[:, 0]] = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    return np.ascontiguousarray(v, dtype=np.float32), np.ascontiguousarray(norms, dtype=np.float32), np.ascontiguousarray(idx, dtype=np.uint32)


def transform_mesh_arrays(
    verts: np.ndarray,
    center_on_origin: bool = False,
    place_on_ground: bool = False,
) -> np.ndarray:
    """Optionally center XY at origin and shift minimum Z onto the XY floor."""
    v = np.array(verts, dtype=np.float32, copy=True)
    if len(v) == 0:
        return v
    bmin = np.min(v, axis=0)
    bmax = np.max(v, axis=0)
    if center_on_origin:
        v[:, 0] -= 0.5 * (bmin[0] + bmax[0])
        v[:, 1] -= 0.5 * (bmin[1] + bmax[1])
        if not place_on_ground:
            v[:, 2] -= 0.5 * (bmin[2] + bmax[2])
    if place_on_ground:
        v[:, 2] -= bmin[2]
    return v


def compute_mesh_metrics(verts: np.ndarray, indices: np.ndarray) -> tuple[float, float, tuple[float, float, float], tuple[float, float, float]]:
    """Return `(abs_signed_volume, surface_area, bbox_min, bbox_max)` for triangle soup."""
    if len(verts) == 0 or len(indices) == 0:
        z = (0.0, 0.0, 0.0)
        return 0.0, 0.0, z, z
    v = verts.astype(np.float64)
    idx = indices.reshape(-1, 3)
    p0 = v[idx[:, 0]]
    p1 = v[idx[:, 1]]
    p2 = v[idx[:, 2]]
    cross = np.cross(p1 - p0, p2 - p0)
    area = float(0.5 * np.sum(np.linalg.norm(cross, axis=1)))
    vol = float(abs(np.sum(np.einsum("ij,ij->i", p0, np.cross(p1, p2))) / 6.0))
    bmin = np.min(v, axis=0)
    bmax = np.max(v, axis=0)
    return (
        vol,
        area,
        (float(bmin[0]), float(bmin[1]), float(bmin[2])),
        (float(bmax[0]), float(bmax[1]), float(bmax[2])),
    )


def extract_mesh_crease_segments(
    verts: np.ndarray,
    indices: np.ndarray,
    crease_deg: float = 34.0,
    max_segments: int = 8000,
) -> list[np.ndarray]:
    """Extract sharp feature edges & boundary edges as 2-point polylines for edge rendering."""
    if len(verts) == 0 or len(indices) == 0:
        return []
    v = verts.astype(np.float64)
    idx = indices.reshape(-1, 3)
    p0 = v[idx[:, 0]]
    p1 = v[idx[:, 1]]
    p2 = v[idx[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    fn_len = np.linalg.norm(fn, axis=1, keepdims=True)
    valid = fn_len[:, 0] > 1e-9
    fn[valid] /= fn_len[valid]

    # Map geometric quantized edge endpoints so unwelded STL facets still detect shared creases
    q = np.round(v * 1000.0).astype(np.int64)
    edge_map: dict[tuple[tuple[int, int, int], tuple[int, int, int]], list[tuple[int, int, int]]] = {}
    for fi, (a, b, c) in enumerate(idx):
        for u, w in ((int(a), int(b)), (int(b), int(c)), (int(c), int(a))):
            qa = (int(q[u, 0]), int(q[u, 1]), int(q[u, 2]))
            qb = (int(q[w, 0]), int(q[w, 1]), int(q[w, 2]))
            key = (qa, qb) if qa <= qb else (qb, qa)
            edge_map.setdefault(key, []).append((fi, u, w))

    cos_thresh = math.cos(math.radians(crease_deg))
    segments: list[np.ndarray] = []
    for entries in edge_map.values():
        if len(entries) == 1:
            _, u, w = entries[0]
            segments.append(np.array([verts[u], verts[w]], dtype=np.float32))
        elif len(entries) == 2:
            f0, u, w = entries[0]
            f1 = entries[1][0]
            if float(np.dot(fn[f0], fn[f1])) < cos_thresh:
                segments.append(np.array([verts[u], verts[w]], dtype=np.float32))
        if len(segments) >= max_segments:
            break
    return segments


# ------------------------------------------------------------------ Mesh Import / Export (.stl, .obj, .3mf)


def parse_stl(
    file_path: str | Path,
    source_units: str = "mm",
    extra_scale: float = 1.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Parse binary or ASCII `.stl` into `(vertices, normals, indices)` scaled to mm."""
    p = Path(file_path)
    raw = p.read_bytes()
    if len(raw) < 15:
        raise ValueError(f"STL file '{p.name}' is empty or truncated")

    scale = unit_scale_to_mm(source_units) * float(extra_scale)

    # Check exact binary STL byte length match (80-byte header + uint32 count + N * 50 bytes)
    is_binary = False
    if len(raw) >= 84:
        tri_count = int(np.frombuffer(raw[80:84], dtype="<u4")[0])
        if 84 + tri_count * 50 == len(raw):
            is_binary = True
        elif not raw[:5].lstrip().lower().startswith(b"solid"):
            if (len(raw) - 84) // 50 == tri_count and tri_count > 0:
                is_binary = True

    if is_binary:
        tri_count = int(np.frombuffer(raw[80:84], dtype="<u4")[0])
        if tri_count == 0:
            raise ValueError(f"Binary STL '{p.name}' contains 0 triangles")
        dtype = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
        rec = np.frombuffer(raw, dtype=dtype, count=tri_count, offset=84)
        tris = rec["v"].astype(np.float32) * scale  # (T, 3, 3)
        verts = tris.reshape(-1, 3)
        idx = np.arange(len(verts), dtype=np.uint32).reshape(-1, 3)
        # Preserve sharp flat normals per triangle unless welded later by repair
        fn = np.cross(
            (tris[:, 1] - tris[:, 0]).astype(np.float64),
            (tris[:, 2] - tris[:, 0]).astype(np.float64),
        )
        lens = np.linalg.norm(fn, axis=1, keepdims=True)
        valid = lens[:, 0] > 1e-9
        fn[valid] /= lens[valid]
        fn[~valid] = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        norms = np.repeat(fn.astype(np.float32), 3, axis=0)
        return np.ascontiguousarray(verts), np.ascontiguousarray(norms), np.ascontiguousarray(idx)

    # ASCII STL parser
    text = raw.decode("utf-8", errors="ignore")
    tri_verts: list[tuple[float, float, float]] = []
    for line in text.splitlines():
        s = line.strip()
        if s.lower().startswith("vertex "):
            parts = s.split()
            if len(parts) >= 4:
                tri_verts.append(
                    (float(parts[1]) * scale, float(parts[2]) * scale, float(parts[3]) * scale)
                )
    usable = (len(tri_verts) // 3) * 3
    if usable < 3:
        raise ValueError(f"ASCII STL '{p.name}' contains no valid triangles")
    verts = np.array(tri_verts[:usable], dtype=np.float32)
    idx = np.arange(usable, dtype=np.uint32).reshape(-1, 3)
    tris = verts.reshape(-1, 3, 3)
    fn = np.cross(
        (tris[:, 1] - tris[:, 0]).astype(np.float64),
        (tris[:, 2] - tris[:, 0]).astype(np.float64),
    )
    lens = np.linalg.norm(fn, axis=1, keepdims=True)
    valid = lens[:, 0] > 1e-9
    fn[valid] /= lens[valid]
    fn[~valid] = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    norms = np.repeat(fn.astype(np.float32), 3, axis=0)
    return np.ascontiguousarray(verts), np.ascontiguousarray(norms), np.ascontiguousarray(idx)


def parse_obj(
    file_path: str | Path,
    source_units: str = "mm",
    extra_scale: float = 1.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Parse Wavefront `.obj` polygon mesh into normalized triangle arrays."""
    p = Path(file_path)
    text = p.read_text(encoding="utf-8", errors="ignore")
    scale = unit_scale_to_mm(source_units) * float(extra_scale)

    raw_verts: list[tuple[float, float, float]] = []
    tris: list[tuple[int, int, int]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split()
        tag = parts[0]
        if tag == "v" and len(parts) >= 4:
            raw_verts.append((float(parts[1]) * scale, float(parts[2]) * scale, float(parts[3]) * scale))
        elif tag == "f" and len(parts) >= 4:
            f_idx: list[int] = []
            for tok in parts[1:]:
                vi = int(tok.split("/")[0])
                if vi < 0:
                    vi = len(raw_verts) + vi
                else:
                    vi = vi - 1
                if 0 <= vi < len(raw_verts):
                    f_idx.append(vi)
            for k in range(1, len(f_idx) - 1):
                tris.append((f_idx[0], f_idx[k], f_idx[k + 1]))

    if not raw_verts or not tris:
        raise ValueError(f"OBJ file '{p.name}' contains no valid faces")
    return normalize_mesh_arrays(
        np.array(raw_verts, dtype=np.float32),
        np.array(tris, dtype=np.uint32),
    )


def parse_3mf(
    file_path: str | Path,
    source_units: str = "mm",
    extra_scale: float = 1.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Parse `.3mf` 3D Manufacturing Format mesh using `lib3mf`."""
    p = Path(file_path)
    wrapper = lib3mf.Wrapper()
    model = wrapper.CreateModel()
    reader = model.QueryReader("3mf")
    reader.ReadFromFile(str(p))

    scale = unit_scale_to_mm(source_units) * float(extra_scale)
    all_verts: list[tuple[float, float, float]] = []
    all_tris: list[tuple[int, int, int]] = []

    it = model.GetMeshObjects()
    while it.MoveNext():
        mesh_obj = it.GetCurrentMeshObject()
        v_offset = len(all_verts)
        for v in mesh_obj.GetVertices():
            all_verts.append((
                float(v.Coordinates[0]) * scale,
                float(v.Coordinates[1]) * scale,
                float(v.Coordinates[2]) * scale,
            ))
        for t in mesh_obj.GetTriangleIndices():
            all_tris.append((
                int(t.Indices[0]) + v_offset,
                int(t.Indices[1]) + v_offset,
                int(t.Indices[2]) + v_offset,
            ))

    if not all_verts or not all_tris:
        raise ValueError(f"3MF file '{p.name}' contains no mesh objects")
    return normalize_mesh_arrays(
        np.array(all_verts, dtype=np.float32),
        np.array(all_tris, dtype=np.uint32),
    )


def export_3mf(
    meshes: Iterable[tuple[np.ndarray, np.ndarray]],
    out_path: str | Path,
    doc_name: str = "3D CAD",
) -> Path:
    """Export one or more `(vertices, indices)` meshes to a `.3mf` package via `lib3mf`."""
    wrapper = lib3mf.Wrapper()
    model = wrapper.CreateModel()
    model.SetUnit(lib3mf.ModelUnit.MilliMeter)

    count = 0
    for idx_m, (verts, indices) in enumerate(meshes):
        if len(verts) == 0 or len(indices) == 0:
            continue
        mesh_obj = model.AddMeshObject()
        mesh_obj.SetName(f"{doc_name}_{idx_m + 1}")
        pos_list = [lib3mf.Position((float(v[0]), float(v[1]), float(v[2]))) for v in verts]
        tri_list = [lib3mf.Triangle((int(t[0]), int(t[1]), int(t[2]))) for t in indices.reshape(-1, 3)]
        mesh_obj.SetGeometry(pos_list, tri_list)
        model.AddBuildItem(mesh_obj, wrapper.GetIdentityTransform())
        count += 1

    if count == 0:
        raise ValueError("Cannot export 3MF: no geometry available")
    out = Path(out_path)
    writer = model.QueryWriter("3mf")
    writer.WriteToFile(str(out))
    return out


# ------------------------------------------------------------------ Mesh Processing Kernels (ParaMesh)


def repair_mesh_arrays(verts: np.ndarray, indices: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Weld coincident vertices, remove degenerate triangles, fix winding, and recompute normals."""
    v = np.asarray(verts, dtype=np.float64)
    idx = np.asarray(indices, dtype=np.int64).reshape(-1, 3)
    if len(v) == 0 or len(idx) == 0:
        return normalize_mesh_arrays(v, idx)

    # Spatial quantization welding (1e-4 mm tolerance)
    quant = np.round(v * 10000.0).astype(np.int64)
    _, unique_first, inv = np.unique(quant, axis=0, return_index=True, return_inverse=True)
    welded_v = v[unique_first]
    remapped = inv[idx]

    # Drop degenerate triangles (repeated vertex index or near-zero area)
    distinct = (remapped[:, 0] != remapped[:, 1]) & (remapped[:, 1] != remapped[:, 2]) & (remapped[:, 2] != remapped[:, 0])
    remapped = remapped[distinct]
    p0 = welded_v[remapped[:, 0]]
    p1 = welded_v[remapped[:, 1]]
    p2 = welded_v[remapped[:, 2]]
    areas = 0.5 * np.linalg.norm(np.cross(p1 - p0, p2 - p0), axis=1)
    remapped = remapped[areas > 1e-8]

    # Ensure positive outward signed volume when closed/manifold
    if len(remapped) > 0:
        p0 = welded_v[remapped[:, 0]]
        p1 = welded_v[remapped[:, 1]]
        p2 = welded_v[remapped[:, 2]]
        signed_vol = float(np.sum(np.einsum("ij,ij->i", p0, np.cross(p1, p2))) / 6.0)
        if signed_vol < 0.0:
            remapped = remapped[:, [0, 2, 1]]

    return normalize_mesh_arrays(welded_v.astype(np.float32), remapped.astype(np.uint32))


def reduce_mesh_arrays(
    verts: np.ndarray,
    indices: np.ndarray,
    target_ratio: float = 0.5,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vertex-clustering decimation targeting approximately `target_ratio` of original triangle count."""
    v = np.asarray(verts, dtype=np.float64)
    idx = np.asarray(indices, dtype=np.int64).reshape(-1, 3)
    if len(v) < 12 or len(idx) < 8:
        return normalize_mesh_arrays(v, idx)
    ratio = max(0.08, min(0.95, float(target_ratio)))
    bmin = np.min(v, axis=0)
    span = np.maximum(np.max(v, axis=0) - bmin, 1e-4)
    max_span = float(np.max(span))
    # Estimate clustering voxel size from triangle target density
    target_tris = max(4, int(round(len(idx) * ratio)))
    grid_n = max(3, int(round(math.sqrt(target_tris * 0.55))))
    cell_size = max_span / float(grid_n)

    keys = np.floor((v - bmin) / cell_size).astype(np.int64)
    _, _, inv = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    n_clusters = int(np.max(inv)) + 1
    new_v = np.zeros((n_clusters, 3), dtype=np.float64)
    counts = np.zeros(n_clusters, dtype=np.float64)
    np.add.at(new_v, inv, v)
    np.add.at(counts, inv, 1.0)
    new_v /= np.maximum(counts[:, None], 1.0)

    new_idx = inv[idx]
    valid = (new_idx[:, 0] != new_idx[:, 1]) & (new_idx[:, 1] != new_idx[:, 2]) & (new_idx[:, 2] != new_idx[:, 0])
    new_idx = new_idx[valid]
    if len(new_idx) == 0:
        return normalize_mesh_arrays(verts, indices)
    return normalize_mesh_arrays(new_v.astype(np.float32), new_idx.astype(np.uint32))


def smooth_mesh_arrays(
    verts: np.ndarray,
    indices: np.ndarray,
    iterations: int = 2,
    lam: float = 0.35,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Weld shared vertices then apply gentle Laplacian fairing preserving overall dimensions."""
    w_v, _, w_idx = repair_mesh_arrays(verts, indices)
    v = w_v.astype(np.float64)
    idx = w_idx.astype(np.int64).reshape(-1, 3)
    if len(v) == 0 or len(idx) == 0:
        return w_v, np.zeros_like(w_v), w_idx

    neighbors: list[set[int]] = [set() for _ in range(len(v))]
    for a, b, c in idx:
        ia, ib, ic = int(a), int(b), int(c)
        neighbors[ia].update((ib, ic))
        neighbors[ib].update((ia, ic))
        neighbors[ic].update((ia, ib))

    steps = max(1, min(12, int(iterations)))
    for _ in range(steps):
        nxt = v.copy()
        for i, nbrs in enumerate(neighbors):
            if not nbrs:
                continue
            avg = np.mean(v[list(nbrs)], axis=0)
            nxt[i] = v[i] + lam * (avg - v[i])
        v = nxt
    return normalize_mesh_arrays(v.astype(np.float32), idx.astype(np.uint32))


def plane_cut_mesh_arrays(
    verts: np.ndarray,
    indices: np.ndarray,
    axis: str = "Z",
    offset: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Clip triangles across plane `axis == offset`, keeping `<= offset` half cleanly."""
    v, _, idx = repair_mesh_arrays(verts, indices)
    if len(v) == 0 or len(idx) == 0:
        return v, np.zeros_like(v), idx

    ax_i = {"X": 0, "Y": 1, "Z": 2}.get(axis.upper(), 2)
    out_verts: list[tuple[float, float, float]] = []
    out_tris: list[tuple[int, int, int]] = []
    cap_segments: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []

    def _add_pt(pt: np.ndarray) -> int:
        out_verts.append((float(pt[0]), float(pt[1]), float(pt[2])))
        return len(out_verts) - 1

    def _interp(p_a: np.ndarray, p_b: np.ndarray, da: float, db: float) -> np.ndarray:
        t = da / (da - db) if abs(da - db) > 1e-12 else 0.5
        return p_a + t * (p_b - p_a)

    for a, b, c in idx.reshape(-1, 3):
        pts = [v[int(a)].astype(np.float64), v[int(b)].astype(np.float64), v[int(c)].astype(np.float64)]
        d = [float(p[ax_i] - offset) for p in pts]
        inside = [di <= 1e-6 for di in d]
        n_in = sum(1 for flag in inside if flag)
        if n_in == 0:
            continue
        if n_in == 3:
            ia = _add_pt(pts[0])
            ib = _add_pt(pts[1])
            ic = _add_pt(pts[2])
            out_tris.append((ia, ib, ic))
            continue

        # Reorder cyclically so single vertex (inside if n_in==1, outside if n_in==2) comes first
        target_flag = (n_in == 1)
        rot = next(k for k in range(3) if inside[k] == target_flag)
        p0, p1, p2 = pts[rot], pts[(rot + 1) % 3], pts[(rot + 2) % 3]
        d0, d1, d2 = d[rot], d[(rot + 1) % 3], d[(rot + 2) % 3]
        q01 = _interp(p0, p1, d0, d1)
        q02 = _interp(p0, p2, d0, d2)

        if n_in == 1:
            out_tris.append((_add_pt(p0), _add_pt(q01), _add_pt(q02)))
            cap_segments.append((tuple(q01), tuple(q02)))  # type: ignore[arg-type]
        else:
            iq01 = _add_pt(q01)
            iq02 = _add_pt(q02)
            ip1 = _add_pt(p1)
            ip2 = _add_pt(p2)
            out_tris.append((iq01, ip1, ip2))
            out_tris.append((iq01, ip2, iq02))
            cap_segments.append((tuple(q02), tuple(q01)))  # type: ignore[arg-type]

    # Simple centroid fan cap closing planar cut loop
    if cap_segments:
        cap_pts = np.array([p for seg in cap_segments for p in seg], dtype=np.float64)
        cent = np.mean(cap_pts, axis=0)
        ic = _add_pt(cent)
        for sa, sb in cap_segments:
            out_tris.append((ic, _add_pt(np.array(sb)), _add_pt(np.array(sa))))

    if not out_tris:
        return normalize_mesh_arrays(np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.uint32))
    return normalize_mesh_arrays(
        np.array(out_verts, dtype=np.float32),
        np.array(out_tris, dtype=np.uint32),
    )


def mesh_arrays_to_brep(verts: np.ndarray, indices: np.ndarray, max_triangles: int = 5000) -> bd.Shape:
    """Sew a clean triangle mesh into an OpenCASCADE BRep solid (decimating gently if huge)."""
    v, _, idx = repair_mesh_arrays(verts, indices)
    if len(idx) == 0:
        raise ValueError("Cannot convert empty mesh to BRep")
    if len(idx) > max_triangles:
        ratio = max(0.05, float(max_triangles) / float(len(idx)))
        v, _, idx = reduce_mesh_arrays(v, idx, target_ratio=ratio)

    sewing = BRepBuilderAPI_Sewing(1e-3)
    for a, b, c in idx.reshape(-1, 3):
        pa = gp_Pnt(float(v[a, 0]), float(v[a, 1]), float(v[a, 2]))
        pb = gp_Pnt(float(v[b, 0]), float(v[b, 1]), float(v[b, 2]))
        pc = gp_Pnt(float(v[c, 0]), float(v[c, 1]), float(v[c, 2]))
        poly = BRepBuilderAPI_MakePolygon(pa, pb, pc, True)
        if not poly.IsDone():
            continue
        face = BRepBuilderAPI_MakeFace(poly.Wire(), True)
        if face.IsDone():
            sewing.Add(face.Face())

    sewing.Perform()
    sewn = sewing.SewedShape()
    if sewn.ShapeType().name == "TopAbs_SHELL":
        maker = BRepBuilderAPI_MakeSolid(TopoDS.Shell(sewn))
        if maker.IsDone():
            return bd.Solid(maker.Solid())
    return bd.Shape(sewn)


# ------------------------------------------------------------------ BRep CAD Formats (.step, .iges, .brep)


def _wrap_occ_shape(occ_shape: Any) -> bd.Shape:
    """Wrap an OpenCASCADE TopoDS_Shape into Solid/Compound, sewing IGES surface shells if needed."""
    wrapped = bd.Shape(occ_shape)
    solids = list(wrapped.solids())
    if solids:
        return solids[0] if len(solids) == 1 else bd.Compound(solids)
    # Sew open IGES/BREP faces into a closed shell -> solid when watertight
    faces = list(wrapped.faces())
    if faces:
        sewing = BRepBuilderAPI_Sewing(1e-2)
        for fc in faces:
            sewing.Add(fc.wrapped)
        sewing.Perform()
        sewn = sewing.SewedShape()
        if sewn.ShapeType().name == "TopAbs_SHELL":
            maker = BRepBuilderAPI_MakeSolid(TopoDS.Shell(sewn))
            if maker.IsDone():
                sol = bd.Solid(maker.Solid())
                if abs(float(sol.volume)) > 1e-6:
                    return sol
        sewn_wrapped = bd.Shape(sewn)
        sewn_solids = list(sewn_wrapped.solids())
        if sewn_solids:
            return sewn_solids[0] if len(sewn_solids) == 1 else bd.Compound(sewn_solids)
        return sewn_wrapped
    return wrapped


def import_cad_brep_shape(file_path: str | Path) -> bd.Shape:
    """Import external BRep solid/shell geometry from STEP, IGES, or OpenCASCADE BREP."""
    p = Path(file_path)
    ext = p.suffix.lower()
    if ext in (".step", ".stp"):
        return bd.import_step(p)
    if ext in (".iges", ".igs"):
        reader = IGESControl_Reader()
        if reader.ReadFile(str(p)) != IFSelect_RetDone:
            raise RuntimeError(f"Failed reading IGES file '{p.name}'")
        reader.TransferRoots()
        return _wrap_occ_shape(reader.OneShape())
    if ext == ".brep":
        from OCP.BRep import BRep_Builder
        from OCP.TopoDS import TopoDS_Shape

        occ_shape = TopoDS_Shape()
        ok = BRepTools.Read_s(occ_shape, str(p), BRep_Builder())
        if not ok:
            raise RuntimeError(f"Failed reading BREP file '{p.name}'")
        return _wrap_occ_shape(occ_shape)
    raise ValueError(f"Unsupported BRep file format '{ext}'")


def export_cad_iges(shape: bd.Shape, out_path: str | Path) -> Path:
    """Write an OpenCASCADE solid/shape cleanly to `.iges`/`.igs`."""
    out = Path(out_path)
    writer = IGESControl_Writer()
    writer.AddShape(shape.wrapped)
    writer.ComputeModel()
    if not writer.Write(str(out)):
        raise RuntimeError(f"IGES export failed for '{out}'")
    return out


def export_cad_brep(shape: bd.Shape, out_path: str | Path) -> Path:
    """Write an OpenCASCADE solid/shape cleanly to native `.brep`."""
    out = Path(out_path)
    if not BRepTools.Write_s(shape.wrapped, str(out)):
        raise RuntimeError(f"BREP export failed for '{out}'")
    return out


# ------------------------------------------------------------------ 2D Sketch Translators (.dxf, .svg)


def _dedup_poly_points(raw_pts: list[tuple[float, float]], closed_hint: bool = False) -> tuple[list[tuple[float, float]], bool]:
    """Deduplicate consecutive vertices and trailing duplicate closing point for closed CAD wires."""
    pts: list[tuple[float, float]] = []
    for x, y in raw_pts:
        xy = (round(float(x), 4), round(float(y), 4))
        if not pts or math.hypot(xy[0] - pts[-1][0], xy[1] - pts[-1][1]) > 1e-4:
            pts.append(xy)
    is_closed = bool(closed_hint)
    if len(pts) >= 3 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-3:
        is_closed = True
        pts.pop()
    return pts, is_closed


def _poly_area_2d(pts: list[tuple[float, float]]) -> float:
    if len(pts) < 3:
        return 0.0
    s = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return 0.5 * abs(s)


def import_2d_sketch_entities(file_path: str | Path, max_entities: int = 200) -> list[SketchEntity]:
    """Import 2D profiles (`LINE`, `CIRCLE`, `LWPOLYLINE`, `SVG Path`) into SketchEntity items."""
    p = Path(file_path)
    ext = p.suffix.lower()
    out: list[SketchEntity] = []

    if ext == ".dxf":
        doc = ezdxf.readfile(str(p))
        msp = doc.modelspace()
        for ent in msp:
            dxftype = ent.dxftype()
            if dxftype == "CIRCLE":
                c = ent.dxf.center
                out.append(CircleEntity(cx=round(float(c.x), 4), cy=round(float(c.y), 4), radius=round(float(ent.dxf.radius), 4)))
            elif dxftype == "LINE":
                s = ent.dxf.start
                e = ent.dxf.end
                out.append(LineSegmentEntity(x1=round(float(s.x), 4), y1=round(float(s.y), 4), x2=round(float(e.x), 4), y2=round(float(e.y), 4)))
            elif dxftype in ("LWPOLYLINE", "POLYLINE"):
                raw = [(float(pt[0]), float(pt[1])) for pt in ent.get_points("xy")] if dxftype == "LWPOLYLINE" else [(float(v.dxf.location.x), float(v.dxf.location.y)) for v in ent.vertices]
                closed_hint = bool(getattr(ent, "closed", False) or getattr(ent, "is_closed", False))
                pts, is_closed = _dedup_poly_points(raw, closed_hint)
                if len(pts) >= 2 and (not is_closed or _poly_area_2d(pts) > 1e-3):
                    out.append(PolygonEntity(points=pts, closed=is_closed))
            if len(out) >= max_entities:
                break
        if not out:
            raise ValueError(f"DXF '{p.name}' contains no supported 2D sketch entities")
        return out

    if ext == ".svg":
        svg = svgelements.SVG.parse(str(p))
        for elem in svg.elements():
            if isinstance(elem, svgelements.Circle):
                out.append(CircleEntity(cx=round(float(elem.cx), 4), cy=round(-float(elem.cy), 4), radius=round(float(elem.rx), 4)))
            elif isinstance(elem, svgelements.Path) and len(elem) > 0:
                for sub in elem.as_subpaths():
                    sub_path = svgelements.Path(sub)
                    if len(sub_path) == 0:
                        continue
                    raw: list[tuple[float, float]] = []
                    for k in range(25):
                        pt = sub_path.point(k / 24.0)
                        if pt is not None:
                            raw.append((float(pt.x), -float(pt.y)))
                    pts, closed = _dedup_poly_points(raw, False)
                    if len(pts) >= 2 and (not closed or _poly_area_2d(pts) > 1e-3):
                        out.append(PolygonEntity(points=pts, closed=closed))
            if len(out) >= max_entities:
                break
        if not out:
            raise ValueError(f"SVG '{p.name}' contains no supported vector curves")
        return out

    raise ValueError(f"Unsupported 2D sketch import format '{ext}'")


def export_sketch_dxf(polylines: Iterable[np.ndarray], out_path: str | Path) -> Path:
    """Export 3D/2D XY polylines into an AutoCAD DXF (`R2010`) file."""
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    count = 0
    for pts in polylines:
        arr = np.asarray(pts, dtype=np.float64)
        if len(arr) < 2:
            continue
        raw = [(float(row[0]), float(row[1])) for row in arr]
        xy, closed = _dedup_poly_points(raw, False)
        if len(xy) < 2:
            continue
        msp.add_lwpolyline(xy, close=closed)
        count += 1
    if count == 0:
        raise ValueError("Cannot export DXF: no sketch geometry present")
    out = Path(out_path)
    doc.saveas(str(out))
    return out
