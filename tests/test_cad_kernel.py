"""Tests for expression evaluation, parametric modeling kernel, timeline, measure, preview, and CAD I/O."""

from __future__ import annotations

import math
from pathlib import Path

import build123d as bd
import pytest

from cad_app.expressions import ExpressionError, evaluate_expression, resolve_parameter_table
from cad_app.formats import import_2d_sketch_entities, parse_stl
from cad_app.kernel import (
    evaluate_document,
    evaluate_preview_solid,
    export_document_3mf,
    export_document_brep,
    export_document_dxf,
    export_document_iges,
    export_document_obj,
    export_document_step,
    export_document_stl,
    measure_geometry,
    project_face_edges_to_sketch,
)
from cad_app.model import (
    APPEARANCES,
    CadDocument,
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
    ParameterDef,
    PatternFeature,
    PlasticFeature,
    PolygonEntity,
    PrimitiveFeature,
    RectEntity,
    RegularPolygonEntity,
    SheetMetalFeature,
    ShellFeature,
    SketchFeature,
    SlotEntity,
    SplitBodyFeature,
    StepImportFeature,
    SurfaceFeature,
    SweepFeature,
    UndoHistory,
    get_appearance,
)
from cad_app.presets import (
    PRESETS,
    make_bracket_preset,
    make_flange_hub_preset,
    make_lofted_duct_preset,
    make_motor_mount_preset,
)


def test_expression_evaluator_and_parameter_dependencies() -> None:
    resolved, errors = resolve_parameter_table(
        [
            ("w", "80"),
            ("half_w", "w / 2"),
            ("diag", "sqrt(3**2 + 4**2)"),
        ]
    )
    assert not errors
    assert resolved["w"] == pytest.approx(80.0)
    assert resolved["half_w"] == pytest.approx(40.0)
    assert resolved["diag"] == pytest.approx(5.0)

    with pytest.raises(ExpressionError):
        evaluate_expression("__import__('os').system('echo nope')")
    with pytest.raises(ExpressionError):
        evaluate_expression("1 / 0")


def test_presets_evaluate_and_update_parametrically() -> None:
    bracket = make_bracket_preset()
    res1 = evaluate_document(bracket)
    assert all(status == "ok" for status in res1.feature_statuses.values())
    assert res1.scene.stats is not None
    v1 = res1.scene.stats.volume

    # Increase base width parameter -> volume should increase deterministically
    bracket.parameters[0].expression = "110"
    res2 = evaluate_document(bracket)
    assert all(status == "ok" for status in res2.feature_statuses.values())
    assert res2.scene.stats is not None
    assert res2.scene.stats.volume > v1

    hub = make_flange_hub_preset()
    hub_res = evaluate_document(hub)
    assert all(status == "ok" for status in hub_res.feature_statuses.values())
    assert hub_res.scene.stats is not None
    assert hub_res.scene.stats.volume > 50_000

    duct = make_lofted_duct_preset()
    duct_res = evaluate_document(duct)
    assert all(status == "ok" for status in duct_res.feature_statuses.values())
    assert duct_res.scene.stats is not None
    v_duct = duct_res.scene.stats.volume
    assert v_duct > 10_000
    assert "pl_outlet" in duct_res.construction_planes
    assert "pl_outlet" in duct_res.construction_plane_previews
    duct.parameters[3].expression = "60"  # duct_h
    duct_res2 = evaluate_document(duct)
    assert all(status == "ok" for status in duct_res2.feature_statuses.values())
    assert duct_res2.scene.stats is not None
    assert duct_res2.scene.stats.volume > v_duct

    mount = make_motor_mount_preset()
    mount_res = evaluate_document(mount)
    assert all(status == "ok" for status in mount_res.feature_statuses.values())
    assert mount_res.scene.stats is not None
    assert mount_res.scene.stats.volume > 40_000
    mount.parameters[2].expression = "12"  # plate_t
    mount_res2 = evaluate_document(mount)
    assert all(status == "ok" for status in mount_res2.feature_statuses.values())
    assert mount_res2.scene.stats is not None
    assert mount_res2.scene.stats.volume > mount_res.scene.stats.volume

    assert "Empty Part" in PRESETS
    empty_res = evaluate_document(PRESETS["Empty Part"]())
    assert empty_res.solid is None


def test_sketch_cutouts_extrude_cut_fillet_and_rollback() -> None:
    doc = CadDocument(
        name="Plate",
        parameters=[ParameterDef("side", "40"), ParameterDef("hole_r", "5")],
        features=[
            SketchFeature(
                id="sk1",
                name="Sketch 1",
                plane_kind="XY",
                entities=[
                    RectEntity(id="r1", cx="0", cy="0", width="side", height="side"),
                    CircleEntity(id="c1", cx="0", cy="0", radius="hole_r"),
                    RegularPolygonEntity(
                        id="g1", cx="12", cy="12", radius="3", sides=6, role="construction"
                    ),
                ],
            ),
            ExtrudeFeature(
                id="ex1",
                name="Extrude 1",
                sketch_id="sk1",
                distance="10",
                operation="new_body",
                direction="positive",
            ),
            FilletFeature(
                id="f1",
                name="Fillet 1",
                mode="all_edges",
                radius="1.0",
            ),
        ],
    )

    full = evaluate_document(doc)
    assert full.feature_statuses == {"sk1": "ok", "ex1": "ok", "f1": "ok"}
    assert full.scene.stats is not None
    expected_unfilleted = (40.0 * 40.0 - math.pi * 25.0) * 10.0

    # Roll back before fillet -> exact unfilleted volume
    doc.rollback_index = 2
    rolled = evaluate_document(doc)
    assert rolled.feature_statuses["f1"] == "rolled_back"
    assert rolled.scene.stats is not None
    assert rolled.scene.stats.volume == pytest.approx(expected_unfilleted, rel=1e-4)

    # Suppress fillet and restore rollback
    doc.rollback_index = None
    doc.features[2].suppressed = True
    suppressed = evaluate_document(doc)
    assert suppressed.feature_statuses["f1"] == "suppressed"
    assert suppressed.scene.stats is not None
    assert suppressed.scene.stats.volume == pytest.approx(expected_unfilleted, rel=1e-4)


def test_slot_filleted_polygon_and_line_segments() -> None:
    # Slot overall & center-to-center, plus filleted polygon and closed LineSegmentEntity loop
    doc = CadDocument(
        name="SketchEntitiesTest",
        features=[
            SketchFeature(
                id="sk_slot",
                plane_kind="XY",
                entities=[
                    SlotEntity(
                        id="s1",
                        cx="0",
                        cy="0",
                        length="40",
                        width="12",
                        angle_deg="30",
                        slot_mode="overall",
                    ),
                ],
            ),
            ExtrudeFeature(id="ex_slot", sketch_id="sk_slot", distance="10", operation="new_body"),
            SketchFeature(
                id="sk_slot_c2c",
                plane_kind="XY",
                offset="20",
                entities=[
                    SlotEntity(
                        id="s2",
                        cx="0",
                        cy="0",
                        length="28",
                        width="12",
                        angle_deg="0",
                        slot_mode="center_to_center",
                    ),
                ],
            ),
            ExtrudeFeature(id="ex_slot_c2c", sketch_id="sk_slot_c2c", distance="10", operation="join"),
            SketchFeature(
                id="sk_fpoly",
                plane_kind="XY",
                offset="40",
                entities=[
                    PolygonEntity(
                        id="fp1",
                        points=[(-20, -15), (20, -15), (20, 15), (-20, 15)],
                        closed=True,
                        fillet_radius="5",
                    )
                ],
            ),
            ExtrudeFeature(id="ex_fpoly", sketch_id="sk_fpoly", distance="10", operation="join"),
            SketchFeature(
                id="sk_lines",
                plane_kind="XY",
                offset="60",
                entities=[
                    LineSegmentEntity(id="l1", x1="-10", y1="-5", x2="10", y2="-5"),
                    LineSegmentEntity(id="l2", x1="10", y1="-5", x2="10", y2="5"),
                    LineSegmentEntity(id="l3", x1="10", y1="5", x2="-10", y2="5"),
                    LineSegmentEntity(id="l4", x1="-10", y1="5", x2="-10", y2="-5"),
                ],
            ),
            ExtrudeFeature(id="ex_lines", sketch_id="sk_lines", distance="10", operation="join"),
        ],
    )
    res = evaluate_document(doc)
    assert all(s == "ok" for s in res.feature_statuses.values())
    assert res.scene.stats is not None

    slot_area = (40.0 - 12.0) * 12.0 + math.pi * 6.0 * 6.0
    fpoly_area = 40.0 * 30.0 - (4.0 - math.pi) * 25.0
    lines_area = 20.0 * 10.0
    expected_total = (2.0 * slot_area + fpoly_area + lines_area) * 10.0
    assert res.scene.stats.volume == pytest.approx(expected_total, rel=1e-4)


def test_project_face_edges_to_sketch() -> None:
    doc = CadDocument(
        name="ProjectSource",
        features=[
            SketchFeature(
                id="sk1",
                plane_kind="XY",
                entities=[
                    RectEntity(cx="0", cy="0", width="40", height="30"),
                    CircleEntity(cx="5", cy="0", radius="4"),
                ],
            ),
            ExtrudeFeature(id="ex1", sketch_id="sk1", distance="10", operation="new_body"),
        ],
    )
    res = evaluate_document(doc)
    assert res.solid is not None
    top_face_mesh = max([f for f in res.scene.faces if f.is_planar], key=lambda f: f.center[2])
    top_ref = FaceReference(
        face_index=top_face_mesh.face_index,
        normal=top_face_mesh.normal,
        center=top_face_mesh.center,
        area=top_face_mesh.area,
    )
    projected = project_face_edges_to_sketch(res.solid, top_ref)
    assert len(projected) == 2
    assert any(isinstance(e, PolygonEntity) and e.closed for e in projected)
    circles = [e for e in projected if isinstance(e, CircleEntity)]
    assert len(circles) == 1
    assert float(circles[0].radius) == pytest.approx(4.0, rel=1e-4)

    # Extrude projected entities on an offset plane to verify full round-trip modeling
    doc.features.extend(
        [
            OffsetPlaneFeature(id="pl_proj", base_plane="FACE", face_ref=top_ref, offset="5"),
            SketchFeature(
                id="sk_proj",
                plane_kind="PLANE_FEATURE",
                plane_feature_id="pl_proj",
                entities=projected,
            ),
            ExtrudeFeature(id="ex_proj", sketch_id="sk_proj", distance="10", operation="join"),
        ]
    )
    res2 = evaluate_document(doc)
    assert all(s == "ok" for s in res2.feature_statuses.values())
    assert res2.scene.stats is not None
    expected_single = (40.0 * 30.0 - math.pi * 16.0) * 10.0
    assert res2.scene.stats.volume == pytest.approx(2.0 * expected_single, rel=1e-4)


def test_offset_plane_loft_and_shell() -> None:
    doc = CadDocument(
        name="LoftShell",
        features=[
            SketchFeature(
                id="sk1",
                plane_kind="XY",
                entities=[CircleEntity(cx="0", cy="0", radius="25")],
            ),
            OffsetPlaneFeature(id="pl1", base_plane="XY", offset="40"),
            SketchFeature(
                id="sk2",
                plane_kind="PLANE_FEATURE",
                plane_feature_id="pl1",
                entities=[CircleEntity(cx="0", cy="0", radius="15")],
            ),
            LoftFeature(id="loft1", sketch_ids=["sk1", "sk2"], ruled=True, operation="new_body"),
        ],
    )
    res_solid = evaluate_document(doc)
    assert all(s == "ok" for s in res_solid.feature_statuses.values())
    assert res_solid.scene.stats is not None
    # Frustum volume: pi * h / 3 * (R^2 + R*r + r^2)
    expected_frustum = math.pi * 40.0 / 3.0 * (25.0**2 + 25.0 * 15.0 + 15.0**2)
    assert res_solid.scene.stats.volume == pytest.approx(expected_frustum, rel=1e-3)

    planar_faces = sorted(
        [f for f in res_solid.scene.faces if f.is_planar],
        key=lambda f: f.center[2],
    )
    open_refs = [
        FaceReference(f.face_index, f.normal, f.center, f.area)
        for f in (planar_faces[0], planar_faces[-1])
    ]
    doc.features.append(
        ShellFeature(id="sh1", open_faces=open_refs, thickness="2.5", direction="inward")
    )
    res_shell = evaluate_document(doc)
    assert res_shell.feature_statuses["sh1"] == "ok"
    assert res_shell.scene.stats is not None
    assert 1_000.0 < res_shell.scene.stats.volume < expected_frustum * 0.5

    # Closed shell (no open faces) on a simple box
    box_doc = CadDocument(
        name="ClosedShell",
        features=[
            SketchFeature(
                id="skb",
                plane_kind="XY",
                entities=[RectEntity(cx="0", cy="0", width="40", height="30")],
            ),
            ExtrudeFeature(id="exb", sketch_id="skb", distance="20", operation="new_body"),
            ShellFeature(id="shb", open_faces=[], thickness="2.0", direction="inward"),
        ],
    )
    res_closed = evaluate_document(box_doc)
    assert res_closed.feature_statuses["shb"] == "ok"
    assert res_closed.scene.stats is not None
    assert res_closed.scene.stats.volume == pytest.approx(
        40.0 * 30.0 * 20.0 - 36.0 * 26.0 * 16.0, rel=1e-3
    )


def test_hole_types_simple_counterbore_countersink() -> None:
    base_features = [
        SketchFeature(
            id="sk_box",
            plane_kind="XY",
            entities=[RectEntity(cx="0", cy="0", width="80", height="40")],
        ),
        ExtrudeFeature(id="ex_box", sketch_id="sk_box", distance="20", operation="new_body"),
    ]
    box_vol = 80.0 * 40.0 * 20.0
    top_face = FaceReference(face_index=5, normal=(0.0, 0.0, 1.0), center=(0.0, 0.0, 20.0), area=3200.0)

    # 1. Simple blind hole (d=8, depth=12)
    doc = CadDocument(
        name="Holes",
        features=[
            *base_features,
            HoleFeature(
                id="h_simple",
                plane_kind="FACE",
                face_ref=top_face,
                x="-24",
                y="0",
                hole_type="simple",
                diameter="8",
                depth="12",
                through_all=False,
            ),
        ],
    )
    r1 = evaluate_document(doc)
    assert r1.feature_statuses["h_simple"] == "ok"
    simple_cut = math.pi * 4.0**2 * 12.0
    assert r1.scene.stats is not None
    assert r1.scene.stats.volume == pytest.approx(box_vol - simple_cut, rel=1e-3)

    # 2. Counterbore through-all hole (d=6, cbore_d=12, cbore_h=4)
    doc.features.append(
        HoleFeature(
            id="h_cbore",
            plane_kind="FACE",
            face_ref=top_face,
            x="0",
            y="0",
            hole_type="counterbore",
            diameter="6",
            cbore_diameter="12",
            cbore_depth="4",
            through_all=True,
        )
    )
    r2 = evaluate_document(doc)
    assert r2.feature_statuses["h_cbore"] == "ok"
    cbore_cut = math.pi * 6.0**2 * 4.0 + math.pi * 3.0**2 * 16.0
    assert r2.scene.stats is not None
    assert r2.scene.stats.volume == pytest.approx(box_vol - simple_cut - cbore_cut, rel=1e-3)

    # 3. Countersink through-all hole (d=6, csink_d=12, csink_angle=90 -> cone_h=3)
    doc.features.append(
        HoleFeature(
            id="h_csink",
            plane_kind="FACE",
            face_ref=top_face,
            x="24",
            y="0",
            hole_type="countersink",
            diameter="6",
            csink_diameter="12",
            csink_angle="90",
            through_all=True,
        )
    )
    r3 = evaluate_document(doc)
    assert r3.feature_statuses["h_csink"] == "ok"
    cone_h = (6.0 - 3.0) / math.tan(math.radians(45.0))
    frustum_cut = (math.pi * cone_h / 3.0) * (6.0**2 + 6.0 * 3.0 + 3.0**2)
    csink_cut = frustum_cut + math.pi * 3.0**2 * (20.0 - cone_h)
    assert r3.scene.stats is not None
    assert r3.scene.stats.volume == pytest.approx(
        box_vol - simple_cut - cbore_cut - csink_cut, rel=1e-3
    )


def test_sweep_sketch_and_edge_paths() -> None:
    # Sketch-path sweep: circle radius 4 swept along L-path of length 20 + 20 = 40
    doc = CadDocument(
        name="SweepTest",
        features=[
            SketchFeature(
                id="sk_prof",
                plane_kind="XY",
                entities=[CircleEntity(cx="0", cy="0", radius="4")],
            ),
            SketchFeature(
                id="sk_path",
                plane_kind="XZ",
                entities=[
                    PolygonEntity(
                        points=[(0, 0), (0, 20), (20, 20)],
                        closed=False,
                        fillet_radius="0",
                    )
                ],
            ),
            SweepFeature(
                id="sw1",
                profile_sketch_id="sk_prof",
                path_source="sketch",
                path_sketch_id="sk_path",
                operation="new_body",
                transition="right",
            ),
        ],
    )
    res = evaluate_document(doc)
    assert res.feature_statuses["sw1"] == "ok"
    assert res.scene.stats is not None
    assert res.scene.stats.volume == pytest.approx(math.pi * 16.0 * 40.0, rel=1e-2)

    # Edge-path sweep along a box edge of length 30
    edge_doc = CadDocument(
        name="EdgeSweep",
        features=[
            SketchFeature(
                id="sk_b",
                plane_kind="XY",
                entities=[RectEntity(cx="15", cy="10", width="30", height="20")],
            ),
            ExtrudeFeature(id="ex_b", sketch_id="sk_b", distance="10", operation="new_body"),
        ],
    )
    base_res = evaluate_document(edge_doc)
    edge_30 = next(e for e in base_res.scene.edges if abs(e.length - 30.0) < 0.05)
    edge_doc.features.extend(
        [
            SketchFeature(
                id="sk_tube",
                plane_kind="XY",
                entities=[CircleEntity(cx="0", cy="0", radius="2")],
            ),
            SweepFeature(
                id="sw_edge",
                profile_sketch_id="sk_tube",
                path_source="edge",
                path_edges=[
                    EdgeReference(
                        edge_index=edge_30.edge_index,
                        midpoint=edge_30.midpoint,
                        length=edge_30.length,
                        direction=edge_30.direction,
                    )
                ],
                operation="new_body",
            ),
        ]
    )
    res_e = evaluate_document(edge_doc)
    assert res_e.feature_statuses["sw_edge"] == "ok"
    assert res_e.scene.stats is not None
    assert res_e.scene.stats.volume > 30.0 * 20.0 * 10.0


def test_pattern_mirror_and_extrude_through_all() -> None:
    # Rectangular pattern (2x2) + Circular pattern + Mirror + Extrude through_all
    doc = CadDocument(
        name="PatternMirror",
        parameters=[ParameterDef("thick", "12")],
        features=[
            SketchFeature(
                id="sk_plate",
                plane_kind="XY",
                entities=[RectEntity(cx="0", cy="0", width="100", height="80")],
            ),
            ExtrudeFeature(id="ex_plate", sketch_id="sk_plate", distance="thick", operation="new_body"),
            HoleFeature(
                id="h_corner",
                plane_kind="XY",
                x="-30",
                y="-20",
                hole_type="simple",
                diameter="8",
                through_all=True,
            ),
            PatternFeature(
                id="pat_rect",
                pattern_type="rectangular",
                target_mode="feature",
                dir1_axis="X",
                count1="2",
                spacing1="60",
                dir2_axis="Y",
                count2="2",
                spacing2="40",
            ),
            SketchFeature(
                id="sk_through",
                plane_kind="XY",
                offset="thick",
                entities=[CircleEntity(cx="0", cy="0", radius="10")],
            ),
            ExtrudeFeature(
                id="ex_through",
                sketch_id="sk_through",
                operation="cut",
                direction="negative",
                extent="through_all",
            ),
        ],
    )
    res = evaluate_document(doc)
    assert all(s == "ok" for s in res.feature_statuses.values())
    assert res.scene.stats is not None
    expected = (100.0 * 80.0 - 4.0 * math.pi * 16.0 - math.pi * 100.0) * 12.0
    assert res.scene.stats.volume == pytest.approx(expected, rel=1e-4)

    # Partial circular pattern (3 copies over 180 deg) on a boss
    circ_doc = CadDocument(
        name="CircMirror",
        features=[
            SketchFeature(
                id="sk_boss",
                plane_kind="XY",
                entities=[CircleEntity(cx="20", cy="0", radius="4")],
            ),
            ExtrudeFeature(id="ex_boss", sketch_id="sk_boss", distance="10", operation="new_body"),
            PatternFeature(
                id="pat_circ",
                pattern_type="circular",
                target_mode="body",
                axis="Z",
                count="3",
                total_angle="180",
            ),
            MirrorFeature(
                id="mir_xz",
                mirror_plane="XZ",
                keep_original=True,
                target_mode="body",
            ),
        ],
    )
    res_c = evaluate_document(circ_doc)
    assert all(s == "ok" for s in res_c.feature_statuses.values())
    assert res_c.scene.stats is not None
    # Copies at 0, 90, 180 -> mirrored across XZ adds copy at 270 (0 and 180 overlap self -> 4 unique bosses!)
    assert res_c.scene.stats.volume == pytest.approx(4.0 * math.pi * 16.0 * 10.0, rel=1e-3)


def test_live_preview_and_measure_geometry() -> None:
    doc = CadDocument(
        name="MeasureBox",
        features=[
            SketchFeature(
                id="sk1",
                plane_kind="XY",
                entities=[
                    RectEntity(cx="0", cy="0", width="40", height="30"),
                    CircleEntity(cx="0", cy="0", radius="6"),
                ],
            ),
            ExtrudeFeature(id="ex1", sketch_id="sk1", distance="20", operation="new_body"),
        ],
    )
    res = evaluate_document(doc)
    assert res.solid is not None

    # Live preview: valid extrude & hole vs invalid expression
    prev_ex = evaluate_preview_solid(
        doc,
        "extrude",
        {"sketch_id": "sk1", "distance": "10", "operation": "join", "direction": "positive"},
    )
    assert prev_ex.stats is not None
    assert prev_ex.stats.volume == pytest.approx((40.0 * 30.0 - math.pi * 36.0) * 10.0, rel=1e-3)

    top_f = max([f for f in res.scene.faces if f.is_planar], key=lambda f: f.center[2])
    bot_f = min([f for f in res.scene.faces if f.is_planar], key=lambda f: f.center[2])
    side_f = max([f for f in res.scene.faces if f.is_planar], key=lambda f: f.center[0])
    top_ref = FaceReference(top_f.face_index, top_f.normal, top_f.center, top_f.area)
    bot_ref = FaceReference(bot_f.face_index, bot_f.normal, bot_f.center, bot_f.area)
    side_ref = FaceReference(side_f.face_index, side_f.normal, side_f.center, side_f.area)

    prev_hole = evaluate_preview_solid(
        doc,
        "hole",
        {"plane_kind": "FACE", "face_ref": top_ref.to_dict(), "diameter": "10", "depth": "10"},
    )
    assert prev_hole.stats is not None and len(prev_hole.faces) > 0

    prev_bad = evaluate_preview_solid(doc, "extrude", {"sketch_id": "sk1", "distance": "bad +"})
    assert prev_bad.stats is None and len(prev_bad.faces) == 0

    # Measure single face (area)
    m_face = measure_geometry(res, top_ref)
    assert m_face.area == pytest.approx(40.0 * 30.0 - math.pi * 36.0, rel=1e-4)

    # Measure cylindrical hole face (radius & diameter)
    cyl_face = next(f for f in res.scene.faces if not f.is_planar)
    m_cyl = measure_geometry(res, cyl_face)
    assert m_cyl.radius == pytest.approx(6.0, rel=1e-4)
    assert m_cyl.diameter == pytest.approx(12.0, rel=1e-4)

    # Measure circular edge
    circ_edge = next(e for e in res.scene.edges if "CIRCLE" in e.geom_type)
    m_edge = measure_geometry(res, circ_edge)
    assert m_edge.radius == pytest.approx(6.0, rel=1e-4)
    assert m_edge.diameter == pytest.approx(12.0, rel=1e-4)
    assert m_edge.length == pytest.approx(2.0 * math.pi * 6.0, rel=1e-4)

    # Measure parallel faces (distance 20, angle 180)
    m_par = measure_geometry(res, top_ref, bot_ref)
    assert m_par.distance == pytest.approx(20.0, rel=1e-4)
    assert m_par.angle_deg == pytest.approx(180.0, abs=1e-3)
    assert m_par.point_a is not None and m_par.point_b is not None

    # Measure perpendicular faces (distance 0, angle 90)
    m_perp = measure_geometry(res, top_ref, side_ref)
    assert m_perp.distance == pytest.approx(0.0, abs=1e-4)
    assert m_perp.angle_deg == pytest.approx(90.0, abs=1e-3)

    # Measure via SceneMesh fallback (no B-Rep solid passed)
    m_mesh = measure_geometry(res.scene, top_ref, bot_ref)
    assert m_mesh.distance == pytest.approx(20.0, abs=0.5)
    assert m_mesh.angle_deg == pytest.approx(180.0, abs=1e-2)


def test_document_json_roundtrip_and_undo_history(tmp_path: Path) -> None:
    doc = make_motor_mount_preset()
    assert doc.material_id in APPEARANCES
    assert get_appearance("nonexistent").id == "aluminum"

    history = UndoHistory(doc)
    doc.name = "Edited Mount"
    doc.material_id = "brass"
    doc.parameters[0].expression = "110"
    history.push(doc)

    assert history.can_undo
    reverted = history.undo()
    assert reverted is not None
    assert reverted.name == "Motor Mount Plate"
    assert reverted.material_id == "steel"
    assert reverted.parameters[0].expression == "96"

    redone = history.redo()
    assert redone is not None
    assert redone.name == "Edited Mount"
    assert redone.material_id == "brass"
    assert redone.parameters[0].expression == "110"

    proj_file = tmp_path / "part.fcad.json"
    redone.save(proj_file)
    loaded = CadDocument.load(proj_file)
    assert loaded.to_dict() == redone.to_dict()


def test_step_import_export_stl_and_obj(tmp_path: Path) -> None:
    doc = make_bracket_preset()
    step_path = tmp_path / "bracket.step"
    stl_path = tmp_path / "bracket.stl"
    obj_path = tmp_path / "bracket.obj"

    export_document_step(doc, step_path)
    export_document_stl(doc, stl_path)
    export_document_obj(doc, obj_path)

    assert step_path.exists()
    assert step_path.stat().st_size > 1000
    assert "ISO-10303-21;" in step_path.read_text(encoding="utf-8", errors="ignore")

    reimported = bd.import_step(step_path)
    assert reimported.volume == pytest.approx(57730.1373, rel=1e-3)

    assert stl_path.exists()
    assert stl_path.stat().st_size > 500
    obj_text = obj_path.read_text(encoding="utf-8")
    assert "v " in obj_text and "vn " in obj_text and "f " in obj_text

    # StepImportFeature + HoleFeature modification
    imp_doc = CadDocument(
        name="ImportedModify",
        features=[
            StepImportFeature(id="imp1", file_path=str(step_path), operation="new_body"),
            HoleFeature(
                id="h1",
                plane_kind="XY",
                x="0",
                y="0",
                hole_type="simple",
                diameter="6",
                through_all=True,
            ),
        ],
    )
    imp_res = evaluate_document(imp_doc)
    assert all(s == "ok" for s in imp_res.feature_statuses.values())
    assert imp_res.scene.stats is not None
    assert imp_res.scene.stats.volume < 57730.0
    # Verify JSON round-trip preserves StepImportFeature
    imp_round = CadDocument.from_dict(imp_doc.to_dict())
    assert imp_round.to_dict() == imp_doc.to_dict()


def test_universal_3d_and_2d_format_roundtrips(tmp_path: Path) -> None:
    doc = make_bracket_preset()
    stl_bin = tmp_path / "part_bin.stl"
    stl_asc = tmp_path / "part_asc.stl"
    obj_path = tmp_path / "part.obj"
    mf3_path = tmp_path / "part.3mf"
    iges_path = tmp_path / "part.iges"
    brep_path = tmp_path / "part.brep"
    dxf_path = tmp_path / "sketch.dxf"
    svg_path = tmp_path / "shape.svg"

    export_document_stl(doc, stl_bin)
    export_document_obj(doc, obj_path)
    export_document_3mf(doc, mf3_path)
    export_document_iges(doc, iges_path)
    export_document_brep(doc, brep_path)
    export_document_dxf(doc, dxf_path)

    # Synthetic ASCII STL cube facet pair + SVG path
    stl_asc.write_text(
        "solid tri\n"
        "  facet normal 0 0 1\n"
        "    outer loop\n"
        "      vertex 0 0 0\n"
        "      vertex 10 0 0\n"
        "      vertex 10 10 0\n"
        "    endloop\n"
        "  endfacet\n"
        "  facet normal 0 0 1\n"
        "    outer loop\n"
        "      vertex 0 0 0\n"
        "      vertex 10 10 0\n"
        "      vertex 0 10 0\n"
        "    endloop\n"
        "  endfacet\n"
        "endsolid tri\n",
        encoding="utf-8",
    )
    svg_path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">'
        '<circle cx="25" cy="25" r="10"/>'
        '<path d="M 0 0 L 20 0 L 20 20 L 0 20 Z"/>'
        "</svg>",
        encoding="utf-8",
    )

    assert mf3_path.exists() and mf3_path.stat().st_size > 200
    assert iges_path.exists() and iges_path.stat().st_size > 200
    assert brep_path.exists() and brep_path.stat().st_size > 200
    assert dxf_path.exists() and dxf_path.stat().st_size > 200

    # Binary STL parse & MeshImportFeature
    v_bin, n_bin, idx_bin = parse_stl(stl_bin)
    assert len(idx_bin) > 10 and len(v_bin) == len(n_bin)
    v_asc, _, idx_asc = parse_stl(stl_asc, source_units="cm")
    assert len(idx_asc) == 2 and float(v_asc[:, 0].max()) == pytest.approx(100.0)

    for fmt, p in (("stl", stl_bin), ("obj", obj_path), ("3mf", mf3_path)):
        mdoc = CadDocument(
            name=f"Import_{fmt}",
            features=[MeshImportFeature(id="mi", file_path=str(p), file_format=fmt, repair_on_load=True)],
        )
        mres = evaluate_document(mdoc)
        assert mres.feature_statuses["mi"] == "ok"
        assert len(mres.scene.mesh_bodies) >= 1
        assert mres.scene.mesh_bodies[0].triangle_count > 10

    # IGES + BREP via StepImportFeature
    for p in (iges_path, brep_path):
        bdoc = CadDocument(name="BRepImp", features=[StepImportFeature(id="bi", file_path=str(p))])
        bres = evaluate_document(bdoc)
        assert bres.feature_statuses["bi"] == "ok"
        assert bres.scene.stats is not None
        assert bres.scene.stats.volume > 50000.0

    # DXF + SVG 2D sketch import & extrude
    for p in (dxf_path, svg_path):
        ents = import_2d_sketch_entities(p)
        assert len(ents) >= 1
        sdoc = CadDocument(
            name="VecImp",
            features=[
                SketchFeature(id="skv", plane_kind="XY", entities=ents),
                ExtrudeFeature(id="exv", sketch_id="skv", distance="8", operation="new_body"),
            ],
        )
        sres = evaluate_document(sdoc)
        assert sres.feature_statuses["exv"] == "ok"
        assert sres.scene.stats is not None and sres.scene.stats.volume > 100.0


def test_primitives_combine_split_and_move_copy() -> None:
    doc = CadDocument(
        name="SolidOps",
        features=[
            PrimitiveFeature(id="p_box", shape="box", operation="new_body", dim1="40", dim2="40", dim3="20"),
            PrimitiveFeature(id="p_sph", shape="sphere", operation="join", dim1="18", offset_z="10"),
            PrimitiveFeature(id="p_tor", shape="torus", operation="join", dim1="26", dim2="6", offset_z="10"),
            CombineFeature(
                id="comb_cut",
                mode="tool_primitive",
                operation="cut",
                tool_shape="cylinder",
                dim1="10",
                dim2="50",
                offset_z="-5",
            ),
            SplitBodyFeature(id="split1", split_plane="XY", offset="10", keep_side="positive"),
            MoveCopyFeature(id="mov1", dx="15", dy="-5", dz="5", rz_deg="30", create_copy=True),
        ],
    )
    res = evaluate_document(doc)
    for fid in ("p_box", "p_sph", "p_tor", "comb_cut", "split1", "mov1"):
        assert res.feature_statuses[fid] == "ok", res.feature_errors
    assert res.scene.stats is not None
    assert res.scene.stats.volume > 1000.0
    assert CadDocument.from_dict(doc.to_dict()).to_dict() == doc.to_dict()


def test_surface_mesh_ops_sheet_metal_and_plastic() -> None:
    # 1. SurfaceFeature (patch / thicken / stitch / trim / extend)
    surf_doc = CadDocument(
        name="Surfaces",
        features=[
            SketchFeature(id="sks", plane_kind="XY", entities=[RectEntity(cx="0", cy="0", width="40", height="30")]),
            SurfaceFeature(id="sf_patch", mode="patch", sketch_id="sks"),
            SurfaceFeature(id="sf_thk", mode="thicken", sketch_id="sks", thickness="3"),
            SurfaceFeature(id="sf_stitch", mode="stitch"),
            SurfaceFeature(id="sf_ext", mode="extend", distance="6"),
            SurfaceFeature(id="sf_trim", mode="trim", distance="8"),
        ],
    )
    sres = evaluate_document(surf_doc)
    for fid in ("sf_patch", "sf_thk", "sf_stitch", "sf_ext", "sf_trim"):
        assert sres.feature_statuses[fid] == "ok", sres.feature_errors
    assert sres.scene.stats is not None and sres.scene.stats.area > 100.0

    # 2. MeshOpFeature pipeline (tessellate -> repair -> smooth -> reduce -> plane_cut -> convert_brep)
    mesh_doc = CadDocument(
        name="ParaMesh",
        features=[
            PrimitiveFeature(id="mb", shape="box", operation="new_body", dim1="30", dim2="30", dim3="30"),
            MeshOpFeature(id="m_tes", op_kind="tessellate"),
            MeshOpFeature(id="m_rep", op_kind="repair"),
            MeshOpFeature(id="m_smo", op_kind="smooth", smooth_iterations="2"),
            MeshOpFeature(id="m_red", op_kind="reduce", target_ratio="0.6"),
            MeshOpFeature(id="m_cut", op_kind="plane_cut", cut_plane="Z", cut_offset="15"),
            MeshOpFeature(id="m_brep", op_kind="convert_brep"),
        ],
    )
    mres = evaluate_document(mesh_doc)
    for fid in ("m_tes", "m_rep", "m_smo", "m_red", "m_cut", "m_brep"):
        assert mres.feature_statuses[fid] == "ok", mres.feature_errors

    # 3. SheetMetalFeature & PlasticFeature
    sp_doc = CadDocument(
        name="SheetPlastic",
        features=[
            SheetMetalFeature(id="sm_flg", op_kind="flange", length="60", width="40", flange_height="20", thickness="2"),
            SheetMetalFeature(id="sm_unf", op_kind="unfold", length="60", width="40", flange_height="20", thickness="2", k_factor="0.44"),
            PlasticFeature(id="pl_boss", op_kind="boss", height="14", diameter="10", bore_diameter="4"),
            PlasticFeature(id="pl_rib", op_kind="rib", thickness="2.5", height="10", offset_x="18"),
            PlasticFeature(id="pl_snap", op_kind="snap_fit", thickness="2.0", height="12", offset_x="-18"),
        ],
    )
    spres = evaluate_document(sp_doc)
    for fid in ("sm_flg", "sm_unf", "pl_boss", "pl_rib", "pl_snap"):
        assert spres.feature_statuses[fid] == "ok", spres.feature_errors
    assert "flat_length" in spres.sheet_flat_info and float(spres.sheet_flat_info["flat_length"]) > 60.0
    assert CadDocument.from_dict(sp_doc.to_dict()).to_dict() == sp_doc.to_dict()
    assert CadDocument.from_dict(surf_doc.to_dict()).to_dict() == surf_doc.to_dict()
    assert CadDocument.from_dict(mesh_doc.to_dict()).to_dict() == mesh_doc.to_dict()
