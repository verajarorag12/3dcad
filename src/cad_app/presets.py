"""Built-in Fusion-style parametric CAD starter presets."""

from __future__ import annotations

from cad_app.model import (
    CadDocument,
    ChamferFeature,
    CircleEntity,
    EdgeReference,
    ExtrudeFeature,
    FaceReference,
    FilletFeature,
    HoleFeature,
    LoftFeature,
    MirrorFeature,
    OffsetPlaneFeature,
    ParameterDef,
    PatternFeature,
    PolygonEntity,
    RectEntity,
    RevolveFeature,
    ShellFeature,
    SketchFeature,
    SlotEntity,
)


def make_empty_document() -> CadDocument:
    """Create a blank parametric CAD document with starter parameters."""
    return CadDocument(
        name="Untitled Part",
        material_id="aluminum",
        parameters=[
            ParameterDef("width", "60", "mm", "Base width"),
            ParameterDef("depth", "40", "mm", "Base depth"),
            ParameterDef("height", "20", "mm", "Extrude height"),
        ],
    )


def make_bracket_preset() -> CadDocument:
    """Create a multi-feature parametric L-bracket with holes and fillets."""
    return CadDocument(
        name="Parametric L-Bracket",
        material_id="aluminum",
        parameters=[
            ParameterDef("base_w", "80", "mm", "Base plate width"),
            ParameterDef("base_d", "50", "mm", "Base plate depth"),
            ParameterDef("thick", "8", "mm", "Wall thickness"),
            ParameterDef("flange_h", "45", "mm", "Vertical flange height"),
            ParameterDef("hole_r", "5", "mm", "Mounting hole radius"),
            ParameterDef("fillet_r", "3", "mm", "Edge fillet radius"),
        ],
        features=[
            SketchFeature(
                id="sk_base",
                name="Sketch 1 (Base)",
                plane_kind="XY",
                entities=[
                    RectEntity(id="r_base", cx="0", cy="0", width="base_w", height="base_d"),
                    CircleEntity(id="c_hole_l", cx="-base_w/2 + 14", cy="0", radius="hole_r"),
                    CircleEntity(id="c_hole_r", cx="base_w/2 - 14", cy="0", radius="hole_r"),
                ],
            ),
            ExtrudeFeature(
                id="ex_base",
                name="Extrude 1 (Base Plate)",
                sketch_id="sk_base",
                distance="thick",
                operation="new_body",
                direction="positive",
            ),
            SketchFeature(
                id="sk_flange",
                name="Sketch 2 (Flange)",
                plane_kind="XY",
                offset="thick",
                entities=[
                    RectEntity(
                        id="r_flange",
                        cx="0",
                        cy="base_d/2 - thick/2",
                        width="base_w",
                        height="thick",
                    ),
                ],
            ),
            ExtrudeFeature(
                id="ex_flange",
                name="Extrude 2 (Flange)",
                sketch_id="sk_flange",
                distance="flange_h",
                operation="join",
                direction="positive",
            ),
            SketchFeature(
                id="sk_flange_cut",
                name="Sketch 3 (Flange Cutout)",
                plane_kind="FACE",
                face_ref=FaceReference(
                    face_index=10,
                    normal=(0.0, 1.0, 0.0),
                    center=(0.0, 25.0, 26.5),
                    area=4240.0,
                ),
                entities=[
                    CircleEntity(id="c_flange", cx="0", cy="-5", radius="hole_r * 1.6"),
                ],
            ),
            ExtrudeFeature(
                id="ex_cut",
                name="Extrude 3 (Cutout)",
                sketch_id="sk_flange_cut",
                distance="thick * 2",
                operation="cut",
                direction="negative",
            ),
            FilletFeature(
                id="fil_1",
                name="Fillet 1 (Top Edges)",
                mode="edges",
                edges=[
                    EdgeReference(edge_index=0, midpoint=(-40.0, 25.0, 30.5), length=45.0),
                    EdgeReference(edge_index=1, midpoint=(40.0, 25.0, 30.5), length=45.0),
                ],
                radius="fillet_r",
            ),
        ],
    )


def make_flange_hub_preset() -> CadDocument:
    """Create a revolved + bolted coupling hub preset demonstrating Revolve, Cut, and Chamfer."""
    return CadDocument(
        name="Revolved Flanged Hub",
        material_id="brass",
        parameters=[
            ParameterDef("bore_r", "12", "mm", "Inner bore radius"),
            ParameterDef("hub_r", "22", "mm", "Hub outer radius"),
            ParameterDef("flange_r", "42", "mm", "Flange outer radius"),
            ParameterDef("flange_t", "8", "mm", "Flange thickness"),
            ParameterDef("hub_h", "28", "mm", "Total hub height"),
            ParameterDef("bolt_r", "3.5", "mm", "Bolt hole radius"),
        ],
        features=[
            SketchFeature(
                id="sk_profile",
                name="Sketch 1 (Cross Section)",
                plane_kind="XZ",
                entities=[
                    PolygonEntity(
                        id="poly_hub",
                        points=[
                            ("bore_r", "0"),
                            ("flange_r", "0"),
                            ("flange_r", "flange_t"),
                            ("hub_r", "flange_t"),
                            ("hub_r", "hub_h"),
                            ("bore_r", "hub_h"),
                        ],
                    )
                ],
            ),
            RevolveFeature(
                id="rev_hub",
                name="Revolve 1 (Hub Body)",
                sketch_id="sk_profile",
                axis="Y",
                angle_deg="360",
                operation="new_body",
            ),
            SketchFeature(
                id="sk_bolts",
                name="Sketch 2 (Bolt Pattern)",
                plane_kind="XY",
                offset="flange_t",
                entities=[
                    CircleEntity(id="b1", cx="32", cy="0", radius="bolt_r"),
                    CircleEntity(id="b2", cx="-32", cy="0", radius="bolt_r"),
                    CircleEntity(id="b3", cx="0", cy="32", radius="bolt_r"),
                    CircleEntity(id="b4", cx="0", cy="-32", radius="bolt_r"),
                ],
            ),
            ExtrudeFeature(
                id="ex_bolts",
                name="Extrude 1 (Bolt Holes)",
                sketch_id="sk_bolts",
                distance="flange_t + 2",
                operation="cut",
                direction="negative",
            ),
            ChamferFeature(
                id="ch_1",
                name="Chamfer 1 (Hub Lip)",
                mode="edges",
                edges=[
                    EdgeReference(edge_index=3, midpoint=(-22.0, 0.0, 28.0), length=138.23),
                ],
                distance="1.5",
            ),
        ],
    )


def make_lofted_duct_preset() -> CadDocument:
    """Create a hollow lofted intake duct with Offset Plane, Loft, Shell, Collar, and Bolt Pattern."""
    return CadDocument(
        name="Lofted Duct / Nozzle",
        material_id="anodized_blue",
        parameters=[
            ParameterDef("base_w", "58", "mm", "Inlet width"),
            ParameterDef("base_h", "38", "mm", "Inlet height"),
            ParameterDef("base_r", "7", "mm", "Inlet corner fillet"),
            ParameterDef("duct_h", "46", "mm", "Transition height"),
            ParameterDef("nozzle_r", "14", "mm", "Outlet nozzle radius"),
            ParameterDef("wall_t", "2.5", "mm", "Shell wall thickness"),
            ParameterDef("collar_t", "5", "mm", "Base mounting flange thickness"),
        ],
        features=[
            SketchFeature(
                id="sk_inlet",
                name="Sketch 1 (Inlet)",
                plane_kind="XY",
                entities=[
                    PolygonEntity(
                        id="p_inlet",
                        points=[
                            ("-base_w/2", "-base_h/2"),
                            ("base_w/2", "-base_h/2"),
                            ("base_w/2", "base_h/2"),
                            ("-base_w/2", "base_h/2"),
                        ],
                        closed=True,
                        fillet_radius="base_r",
                    )
                ],
            ),
            OffsetPlaneFeature(
                id="pl_outlet",
                name="Offset Plane 1 (Outlet)",
                base_plane="XY",
                offset="duct_h",
            ),
            SketchFeature(
                id="sk_outlet",
                name="Sketch 2 (Outlet)",
                plane_kind="PLANE_FEATURE",
                plane_feature_id="pl_outlet",
                entities=[CircleEntity(id="c_out", cx="0", cy="0", radius="nozzle_r")],
            ),
            LoftFeature(
                id="loft_duct",
                name="Loft 1 (Duct Body)",
                sketch_ids=["sk_inlet", "sk_outlet"],
                ruled=False,
                operation="new_body",
            ),
            ShellFeature(
                id="shell_duct",
                name="Shell 1 (Hollow Passage)",
                open_faces=[
                    FaceReference(face_index=9, normal=(0.0, 0.0, -1.0), center=(0.0, 0.0, 0.0), area=2161.9),
                    FaceReference(face_index=10, normal=(0.0, 0.0, 1.0), center=(0.0, 0.0, 46.0), area=615.8),
                ],
                thickness="wall_t",
                direction="inward",
            ),
            SketchFeature(
                id="sk_collar",
                name="Sketch 3 (Mounting Flange)",
                plane_kind="XY",
                entities=[
                    PolygonEntity(
                        id="p_collar_out",
                        points=[
                            ("-(base_w + 18)/2", "-(base_h + 18)/2"),
                            ("(base_w + 18)/2", "-(base_h + 18)/2"),
                            ("(base_w + 18)/2", "(base_h + 18)/2"),
                            ("-(base_w + 18)/2", "(base_h + 18)/2"),
                        ],
                        closed=True,
                        fillet_radius="base_r + 3",
                        role="add",
                    ),
                    PolygonEntity(
                        id="p_collar_in",
                        points=[
                            ("-(base_w - wall_t*2)/2", "-(base_h - wall_t*2)/2"),
                            ("(base_w - wall_t*2)/2", "-(base_h - wall_t*2)/2"),
                            ("(base_w - wall_t*2)/2", "(base_h - wall_t*2)/2"),
                            ("-(base_w - wall_t*2)/2", "(base_h - wall_t*2)/2"),
                        ],
                        closed=True,
                        fillet_radius="max(1.5, base_r - wall_t)",
                        role="cutout",
                    ),
                ],
            ),
            ExtrudeFeature(
                id="ex_collar",
                name="Extrude 1 (Flange Collar)",
                sketch_id="sk_collar",
                distance="collar_t",
                operation="join",
            ),
            HoleFeature(
                id="hole_flange",
                name="Hole 1 (Flange Bolt)",
                plane_kind="FACE",
                face_ref=FaceReference(
                    face_index=0, normal=(0.0, 0.0, 1.0), center=(0.0, 0.0, 5.0), area=1900.0
                ),
                x="-(base_w + 8)/2",
                y="-(base_h + 8)/2",
                hole_type="simple",
                diameter="4.2",
                through_all=True,
            ),
            PatternFeature(
                id="pat_flange_holes",
                name="Pattern 1 (Flange Bolts)",
                pattern_type="rectangular",
                target_mode="feature",
                dir1_axis="X",
                count1="2",
                spacing1="base_w + 8",
                dir2_axis="Y",
                count2="2",
                spacing2="base_h + 8",
            ),
        ],
    )


def make_motor_mount_preset() -> CadDocument:
    """Create a NEMA-style Motor Mount Plate using Slot, Mirror, Counterbore/Countersink Hole, Pattern, and Fillet."""
    return CadDocument(
        name="Motor Mount Plate",
        material_id="steel",
        parameters=[
            ParameterDef("plate_w", "96", "mm", "Main plate width"),
            ParameterDef("plate_d", "68", "mm", "Main plate depth"),
            ParameterDef("plate_t", "8", "mm", "Plate thickness"),
            ParameterDef("bore_r", "14", "mm", "Central motor bore radius"),
            ParameterDef("bolt_r", "23", "mm", "Bolt circle radius"),
            ParameterDef("bolt_d", "4.5", "mm", "Bolt hole diameter"),
            ParameterDef("cbore_d", "8.5", "mm", "Counterbore diameter"),
            ParameterDef("cbore_h", "3.2", "mm", "Counterbore depth"),
            ParameterDef("slot_len", "22", "mm", "Adjustment slot length"),
            ParameterDef("slot_w", "7", "mm", "Adjustment slot width"),
            ParameterDef("fillet_r", "5", "mm", "Outer corner fillet radius"),
        ],
        features=[
            SketchFeature(
                id="sk_plate",
                name="Sketch 1 (Base Plate)",
                plane_kind="XY",
                entities=[
                    RectEntity(id="r_main", cx="0", cy="0", width="plate_w", height="plate_d"),
                    CircleEntity(id="c_bore", cx="0", cy="0", radius="bore_r"),
                    SlotEntity(
                        id="sl_left",
                        cx="-plate_w/2 + 13",
                        cy="0",
                        length="slot_len",
                        width="slot_w",
                        angle_deg="90",
                    ),
                    SlotEntity(
                        id="sl_right",
                        cx="plate_w/2 - 13",
                        cy="0",
                        length="slot_len",
                        width="slot_w",
                        angle_deg="90",
                    ),
                ],
            ),
            ExtrudeFeature(
                id="ex_plate",
                name="Extrude 1 (Plate Body)",
                sketch_id="sk_plate",
                distance="plate_t",
                operation="new_body",
            ),
            SketchFeature(
                id="sk_ear",
                name="Sketch 2 (Side Tab)",
                plane_kind="XY",
                entities=[
                    RectEntity(id="r_ear", cx="plate_w/2 + 8", cy="0", width="18", height="28"),
                ],
            ),
            ExtrudeFeature(
                id="ex_ear",
                name="Extrude 2 (Mount Tab)",
                sketch_id="sk_ear",
                distance="plate_t",
                operation="join",
            ),
            MirrorFeature(
                id="mir_ear",
                name="Mirror 1 (Opposite Tab)",
                mirror_plane="YZ",
                keep_original=True,
                target_mode="feature",
            ),
            HoleFeature(
                id="hole_bolt",
                name="Hole 1 (NEMA Bolt)",
                plane_kind="FACE",
                face_ref=FaceReference(
                    face_index=0, normal=(0.0, 0.0, 1.0), center=(0.0, 0.0, 8.0), area=6000.0
                ),
                x="bolt_r",
                y="0",
                hole_type="counterbore",
                diameter="bolt_d",
                cbore_diameter="cbore_d",
                cbore_depth="cbore_h",
                through_all=True,
            ),
            PatternFeature(
                id="pat_bolts",
                name="Pattern 1 (4-Bolt Circle)",
                pattern_type="circular",
                target_mode="feature",
                axis="Z",
                count="4",
                total_angle="360",
            ),
            HoleFeature(
                id="hole_tab",
                name="Hole 2 (Tab Anchor)",
                plane_kind="FACE",
                face_ref=FaceReference(
                    face_index=0, normal=(0.0, 0.0, 1.0), center=(0.0, 0.0, 8.0), area=6000.0
                ),
                x="plate_w/2 + 9",
                y="0",
                hole_type="countersink",
                diameter="5",
                csink_diameter="9.5",
                csink_angle="90",
                through_all=True,
            ),
            MirrorFeature(
                id="mir_tab_hole",
                name="Mirror 2 (Tab Hole)",
                mirror_plane="YZ",
                keep_original=True,
                target_mode="feature",
            ),
            FilletFeature(
                id="fil_corners",
                name="Fillet 1 (Outer Corners)",
                mode="edges",
                edges=[
                    EdgeReference(edge_index=0, midpoint=(-48.0, -34.0, 4.0), length=8.0),
                    EdgeReference(edge_index=1, midpoint=(48.0, -34.0, 4.0), length=8.0),
                    EdgeReference(edge_index=2, midpoint=(-48.0, 34.0, 4.0), length=8.0),
                    EdgeReference(edge_index=3, midpoint=(48.0, 34.0, 4.0), length=8.0),
                    EdgeReference(edge_index=4, midpoint=(-65.0, -14.0, 4.0), length=8.0),
                    EdgeReference(edge_index=5, midpoint=(-65.0, 14.0, 4.0), length=8.0),
                    EdgeReference(edge_index=6, midpoint=(65.0, -14.0, 4.0), length=8.0),
                    EdgeReference(edge_index=7, midpoint=(65.0, 14.0, 4.0), length=8.0),
                ],
                radius="fillet_r",
            ),
        ],
    )


PRESETS = {
    "Parametric L-Bracket": make_bracket_preset,
    "Revolved Flanged Hub": make_flange_hub_preset,
    "Lofted Duct / Nozzle": make_lofted_duct_preset,
    "Motor Mount Plate": make_motor_mount_preset,
    "Empty Part": make_empty_document,
}
