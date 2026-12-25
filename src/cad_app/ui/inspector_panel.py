"""Contextual Properties / Inspector drawer (collapsible so the 3D canvas stays expansive)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cad_app.kernel import EvaluationResult
from cad_app.model import (
    CadDocument,
    ChamferFeature,
    CircleEntity,
    EdgeReference,
    ExtrudeFeature,
    FaceReference,
    FilletFeature,
    LineSegmentEntity,
    PolygonEntity,
    RectEntity,
    RegularPolygonEntity,
    RevolveFeature,
    SketchEntity,
    SketchFeature,
    SlotEntity,
    get_appearance,
)
from cad_app.ui.theme import ThemeMode, get_tokens


class InspectorPanel(QWidget):
    """Collapsible side properties panel for Body summary, Sketch editing, and quick operations."""

    sketch_on_selected_face = Signal()
    start_extrude_requested = Signal()
    start_fillet_requested = Signal()
    start_chamfer_requested = Signal()
    start_hole_requested = Signal()
    start_shell_requested = Signal()
    start_measure_requested = Signal()
    open_parameters_requested = Signal()
    collapse_requested = Signal()

    # Sketch editor signals
    sketch_offset_changed = Signal(str)
    sketch_look_at_requested = Signal()
    sketch_add_quick_entity = Signal(object)  # SketchEntity
    sketch_entity_updated = Signal(int, object)  # index, SketchEntity
    sketch_entity_deleted = Signal(int)
    sketch_finished = Signal()
    sketch_cancelled = Signal()

    # Operation commit signals (feature_id | None if creating new, dict of fields)
    extrude_applied = Signal(object, dict)
    revolve_applied = Signal(object, dict)
    fillet_chamfer_applied = Signal(str, object, dict)  # "fillet"|"chamfer", feature_id|None, dict
    operation_cancelled = Signal()
    clear_edges_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidePanel")
        self.setMinimumWidth(240)
        self.setMaximumWidth(300)

        self._theme_mode: ThemeMode = "light"
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        hdr_bar = QWidget()
        hdr_lay = QHBoxLayout(hdr_bar)
        hdr_lay.setContentsMargins(0, 0, 4, 0)
        hdr_lay.setSpacing(0)
        self._header = QLabel("Properties")
        self._header.setObjectName("panelHeader")
        hdr_lay.addWidget(self._header, 1)
        self._btn_hide = QToolButton()
        self._btn_hide.setObjectName("quickAccessBtn")
        self._btn_hide.setText("×")
        self._btn_hide.setToolTip("Hide Properties Drawer")
        self._btn_hide.setFixedSize(22, 22)
        self._btn_hide.clicked.connect(self.collapse_requested)
        hdr_lay.addWidget(self._btn_hide)
        self._hdr_bar = hdr_bar
        root.addWidget(hdr_bar)

        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        self._editing_feature_id: str | None = None
        self._fillet_or_chamfer_kind = "fillet"
        self._current_sketch: SketchFeature | None = None
        self._selected_entity_idx: int | None = None

        self._build_idle_page()
        self._build_sketch_page()
        self._build_extrude_page()
        self._build_revolve_page()
        self._build_edge_op_page()
        self._apply_theme_styles()

    def set_theme(self, mode: ThemeMode) -> None:
        self._theme_mode = mode
        self._apply_theme_styles()

    def _apply_theme_styles(self) -> None:
        t = get_tokens(self._theme_mode)
        self._hdr_bar.setStyleSheet(
            f"background-color: {t['chrome_bg']}; border-bottom: 1px solid {t['border']};"
        )
        self._header.setStyleSheet("border: none;")
        self._lbl_selection.setStyleSheet(f"color: {t['text_secondary']};")
        self._lbl_errors.setStyleSheet(f"color: {t['danger']};")
        self._lbl_edge_hint.setStyleSheet(f"color: {t['accent']};")

    # ------------------------------------------------------------------ Pages

    def _build_idle_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        body_group = QGroupBox("Active Solid Body")
        body_form = QFormLayout(body_group)
        self._lbl_material = QLabel("Aluminum - Satin")
        self._lbl_volume = QLabel("—")
        self._lbl_area = QLabel("—")
        self._lbl_dims = QLabel("—")
        self._lbl_topo = QLabel("—")
        body_form.addRow("Material:", self._lbl_material)
        body_form.addRow("Volume:", self._lbl_volume)
        body_form.addRow("Surface Area:", self._lbl_area)
        body_form.addRow("Dimensions:", self._lbl_dims)
        body_form.addRow("Topology:", self._lbl_topo)
        layout.addWidget(body_group)

        sel_group = QGroupBox("Selection && Quick Actions")
        sel_layout = QVBoxLayout(sel_group)
        self._lbl_selection = QLabel("Click a face or edge in the 3D viewport.")
        self._lbl_selection.setWordWrap(True)
        sel_layout.addWidget(self._lbl_selection)

        self._btn_sketch_face = QPushButton("Sketch on Selected Face")
        self._btn_sketch_face.setEnabled(False)
        self._btn_sketch_face.clicked.connect(self.sketch_on_selected_face)
        sel_layout.addWidget(self._btn_sketch_face)

        row_mod = QHBoxLayout()
        self._btn_quick_fillet = QPushButton("Fillet...")
        self._btn_quick_chamfer = QPushButton("Chamfer...")
        self._btn_quick_fillet.clicked.connect(self.start_fillet_requested)
        self._btn_quick_chamfer.clicked.connect(self.start_chamfer_requested)
        row_mod.addWidget(self._btn_quick_fillet)
        row_mod.addWidget(self._btn_quick_chamfer)
        sel_layout.addLayout(row_mod)

        row_adv = QHBoxLayout()
        btn_hole = QPushButton("Hole...")
        btn_shell = QPushButton("Shell...")
        btn_hole.clicked.connect(self.start_hole_requested)
        btn_shell.clicked.connect(self.start_shell_requested)
        row_adv.addWidget(btn_hole)
        row_adv.addWidget(btn_shell)
        sel_layout.addLayout(row_adv)

        self._btn_quick_extrude = QPushButton("Extrude Sketch...")
        self._btn_quick_extrude.clicked.connect(self.start_extrude_requested)
        sel_layout.addWidget(self._btn_quick_extrude)

        self._btn_params = QPushButton("Parameters (fx)...")
        self._btn_params.clicked.connect(self.open_parameters_requested)
        sel_layout.addWidget(self._btn_params)

        layout.addWidget(sel_group)

        self._lbl_errors = QLabel("")
        self._lbl_errors.setWordWrap(True)
        layout.addWidget(self._lbl_errors)
        layout.addStretch(1)

        self._stack.addWidget(page)

    def _build_sketch_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        plane_group = QGroupBox("Sketch Plane")
        plane_form = QFormLayout(plane_group)
        self._lbl_sketch_plane = QLabel("XY")
        self._edit_sketch_offset = QLineEdit("0")
        self._edit_sketch_offset.editingFinished.connect(
            lambda: self.sketch_offset_changed.emit(self._edit_sketch_offset.text())
        )
        btn_look = QPushButton("Look At Sketch Plane")
        btn_look.clicked.connect(self.sketch_look_at_requested)
        plane_form.addRow("Plane:", self._lbl_sketch_plane)
        plane_form.addRow("Offset (mm):", self._edit_sketch_offset)
        plane_form.addRow(btn_look)
        layout.addWidget(plane_group)

        quick_row = QHBoxLayout()
        b_rect = QPushButton("+ Rect")
        b_circ = QPushButton("+ Circle")
        b_slot = QPushButton("+ Slot")
        b_poly = QPushButton("+ 6-Gon")
        b_rect.clicked.connect(
            lambda: self.sketch_add_quick_entity.emit(
                RectEntity(cx="0", cy="0", width="40", height="30")
            )
        )
        b_circ.clicked.connect(
            lambda: self.sketch_add_quick_entity.emit(
                CircleEntity(cx="0", cy="0", radius="10")
            )
        )
        b_slot.clicked.connect(
            lambda: self.sketch_add_quick_entity.emit(
                SlotEntity(cx="0", cy="0", length="30", width="10")
            )
        )
        b_poly.clicked.connect(
            lambda: self.sketch_add_quick_entity.emit(
                RegularPolygonEntity(cx="0", cy="0", radius="14", sides=6)
            )
        )
        for b in (b_rect, b_circ, b_slot, b_poly):
            b.setStyleSheet("padding: 4px 4px; font-size: 11px;")
            quick_row.addWidget(b)
        layout.addLayout(quick_row)

        ent_group = QGroupBox("Sketch Profiles && Entities")
        ent_layout = QVBoxLayout(ent_group)
        self._entity_list = QListWidget()
        self._entity_list.setMaximumHeight(120)
        self._entity_list.currentRowChanged.connect(self._on_entity_row_changed)
        ent_layout.addWidget(self._entity_list)

        self._entity_form_box = QWidget()
        ef = QFormLayout(self._entity_form_box)
        ef.setContentsMargins(0, 4, 0, 0)
        self._ent_cx = QLineEdit()
        self._ent_cy = QLineEdit()
        self._ent_p1 = QLineEdit()
        self._ent_p2 = QLineEdit()
        self._ent_sides = QSpinBox()
        self._ent_sides.setRange(3, 32)
        self._ent_role = QComboBox()
        self._ent_role.addItems(["auto", "add", "cutout", "construction"])

        self._lbl_cx = QLabel("Center X:")
        self._lbl_cy = QLabel("Center Y:")
        self._lbl_p1 = QLabel("Width:")
        self._lbl_p2 = QLabel("Height:")
        self._lbl_sides = QLabel("Sides:")
        ef.addRow(self._lbl_cx, self._ent_cx)
        ef.addRow(self._lbl_cy, self._ent_cy)
        ef.addRow(self._lbl_p1, self._ent_p1)
        ef.addRow(self._lbl_p2, self._ent_p2)
        ef.addRow(self._lbl_sides, self._ent_sides)
        ef.addRow("Profile Role:", self._ent_role)
        ent_layout.addWidget(self._entity_form_box)

        ent_btns = QHBoxLayout()
        self._btn_ent_apply = QPushButton("Update Dimensions")
        self._btn_ent_del = QPushButton("Delete")
        self._btn_ent_del.setObjectName("dangerBtn")
        self._btn_ent_apply.clicked.connect(self._apply_entity_edits)
        self._btn_ent_del.clicked.connect(self._delete_selected_entity)
        ent_btns.addWidget(self._btn_ent_apply)
        ent_btns.addWidget(self._btn_ent_del)
        ent_layout.addLayout(ent_btns)
        layout.addWidget(ent_group)

        finish_row = QHBoxLayout()
        btn_finish = QPushButton("Finish Sketch")
        btn_finish.setObjectName("finishSketchBtn")
        btn_cancel = QPushButton("Cancel")
        btn_finish.clicked.connect(self.sketch_finished)
        btn_cancel.clicked.connect(self.sketch_cancelled)
        finish_row.addWidget(btn_finish)
        finish_row.addWidget(btn_cancel)
        layout.addLayout(finish_row)
        layout.addStretch(1)

        self._stack.addWidget(page)

    def _build_extrude_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        grp = QGroupBox("Extrude Parameters")
        form = QFormLayout(grp)
        self._ex_sketch = QComboBox()
        self._ex_op = QComboBox()
        self._ex_op.addItems(["new_body", "join", "cut", "intersect"])
        self._ex_dir = QComboBox()
        self._ex_dir.addItems(["positive", "negative", "symmetric"])
        self._ex_extent = QComboBox()
        self._ex_extent.addItems(["distance", "through_all"])
        self._ex_dist = QLineEdit("20")
        self._ex_taper = QLineEdit("0")

        form.addRow("Profile Sketch:", self._ex_sketch)
        form.addRow("Operation:", self._ex_op)
        form.addRow("Direction:", self._ex_dir)
        form.addRow("Extent:", self._ex_extent)
        form.addRow("Distance (expr):", self._ex_dist)
        form.addRow("Taper (deg):", self._ex_taper)
        layout.addWidget(grp)

        btns = QHBoxLayout()
        ok_btn = QPushButton("Apply Extrude")
        ok_btn.setObjectName("primaryBtn")
        cancel_btn = QPushButton("Cancel")
        ok_btn.clicked.connect(self._submit_extrude)
        cancel_btn.clicked.connect(self.operation_cancelled)
        btns.addWidget(ok_btn)
        btns.addWidget(cancel_btn)
        layout.addLayout(btns)
        layout.addStretch(1)

        self._stack.addWidget(page)

    def _build_revolve_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        grp = QGroupBox("Revolve Parameters")
        form = QFormLayout(grp)
        self._rev_sketch = QComboBox()
        self._rev_axis = QComboBox()
        self._rev_axis.addItems(["Y", "X"])
        self._rev_angle = QLineEdit("360")
        self._rev_op = QComboBox()
        self._rev_op.addItems(["new_body", "join", "cut", "intersect"])

        form.addRow("Profile Sketch:", self._rev_sketch)
        form.addRow("Sketch Axis:", self._rev_axis)
        form.addRow("Angle (deg):", self._rev_angle)
        form.addRow("Operation:", self._rev_op)
        layout.addWidget(grp)

        btns = QHBoxLayout()
        ok_btn = QPushButton("Apply Revolve")
        ok_btn.setObjectName("primaryBtn")
        cancel_btn = QPushButton("Cancel")
        ok_btn.clicked.connect(self._submit_revolve)
        cancel_btn.clicked.connect(self.operation_cancelled)
        btns.addWidget(ok_btn)
        btns.addWidget(cancel_btn)
        layout.addLayout(btns)
        layout.addStretch(1)

        self._stack.addWidget(page)

    def _build_edge_op_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        grp = QGroupBox("Edge Modification")
        form = QFormLayout(grp)
        self._edge_mode = QComboBox()
        self._edge_mode.addItems(["edges", "all_edges"])
        self._edge_radius_lbl = QLabel("Radius (expr):")
        self._edge_radius = QLineEdit("2")
        form.addRow("Selection Mode:", self._edge_mode)
        form.addRow(self._edge_radius_lbl, self._edge_radius)
        layout.addWidget(grp)

        self._lbl_edge_hint = QLabel("Click edges directly in the 3D viewport to toggle them.")
        self._lbl_edge_hint.setWordWrap(True)
        layout.addWidget(self._lbl_edge_hint)

        self._edge_list = QListWidget()
        self._edge_list.setMaximumHeight(160)
        layout.addWidget(self._edge_list)

        clear_btn = QPushButton("Clear Edge Selection")
        clear_btn.clicked.connect(self.clear_edges_requested)
        layout.addWidget(clear_btn)

        btns = QHBoxLayout()
        self._btn_edge_ok = QPushButton("Apply")
        self._btn_edge_ok.setObjectName("primaryBtn")
        cancel_btn = QPushButton("Cancel")
        self._btn_edge_ok.clicked.connect(self._submit_edge_op)
        cancel_btn.clicked.connect(self.operation_cancelled)
        btns.addWidget(self._btn_edge_ok)
        btns.addWidget(cancel_btn)
        layout.addLayout(btns)
        layout.addStretch(1)

        self._stack.addWidget(page)

    # ------------------------------------------------------------------ Public Mode Switches

    def show_idle(
        self,
        result: EvaluationResult,
        selected_face: FaceReference | None,
        selected_edges: list[EdgeReference],
        material_id: str = "aluminum",
    ) -> None:
        self._header.setText("Properties")
        self._stack.setCurrentIndex(0)
        self._lbl_material.setText(get_appearance(material_id).name)

        st = result.scene.stats
        if st is None:
            self._lbl_volume.setText("No solid body")
            self._lbl_area.setText("—")
            self._lbl_dims.setText("—")
            self._lbl_topo.setText("—")
        else:
            dx = st.bbox_max[0] - st.bbox_min[0]
            dy = st.bbox_max[1] - st.bbox_min[1]
            dz = st.bbox_max[2] - st.bbox_min[2]
            self._lbl_volume.setText(f"{st.volume:,.2f} mm³")
            self._lbl_area.setText(f"{st.area:,.2f} mm²")
            self._lbl_dims.setText(f"{dx:.1f} × {dy:.1f} × {dz:.1f} mm")
            self._lbl_topo.setText(f"{st.face_count} faces, {st.edge_count} edges")

        if selected_face is not None:
            self._lbl_selection.setText(
                f"Selected Planar Face #{selected_face.face_index} (Area {selected_face.area:.1f} mm²)"
            )
            self._btn_sketch_face.setEnabled(True)
        elif selected_edges:
            self._lbl_selection.setText(
                f"Selected {len(selected_edges)} edge(s): "
                + ", ".join(f"#{e.edge_index}" for e in selected_edges[:6])
            )
            self._btn_sketch_face.setEnabled(False)
        else:
            self._lbl_selection.setText(
                "Click a face or edge in the 3D view, or right-click for Fusion commands."
            )
            self._btn_sketch_face.setEnabled(False)

        if result.feature_errors:
            msgs = [f"• {fid}: {msg}" for fid, msg in result.feature_errors.items()]
            self._lbl_errors.setText("Rebuild Issues:\n" + "\n".join(msgs))
        elif result.parameter_errors:
            msgs = [f"• {k}: {v}" for k, v in result.parameter_errors.items()]
            self._lbl_errors.setText("Parameter Issues:\n" + "\n".join(msgs))
        else:
            self._lbl_errors.setText("")

    def show_sketch(self, feature: SketchFeature, select_idx: int | None = None) -> None:
        self._current_sketch = feature
        self._header.setText(f"Sketch: {feature.name}")
        self._stack.setCurrentIndex(1)
        if feature.plane_kind == "FACE" and feature.face_ref:
            plane_txt = f"Face #{feature.face_ref.face_index}"
        elif feature.plane_kind == "PLANE_FEATURE":
            plane_txt = "Offset Plane"
        else:
            plane_txt = feature.plane_kind
        self._lbl_sketch_plane.setText(plane_txt)
        self._edit_sketch_offset.setText(str(feature.offset))
        self._refresh_sketch_entities(feature, select_idx)

    def _refresh_sketch_entities(self, feature: SketchFeature, select_idx: int | None) -> None:
        self._entity_list.clear()
        for idx, ent in enumerate(feature.entities):
            self._entity_list.addItem(QListWidgetItem(self._format_entity_label(idx, ent)))
        if select_idx is not None and 0 <= select_idx < len(feature.entities):
            self._entity_list.setCurrentRow(select_idx)
        elif feature.entities:
            self._entity_list.setCurrentRow(len(feature.entities) - 1)
        else:
            self._on_entity_row_changed(-1)

    def _format_entity_label(self, idx: int, ent: SketchEntity) -> str:
        tag = f"[{ent.role}]" if ent.role != "auto" else ""
        if isinstance(ent, RectEntity):
            return f"{idx + 1}. Rect ({ent.width} × {ent.height}) @ ({ent.cx}, {ent.cy}) {tag}"
        if isinstance(ent, CircleEntity):
            return f"{idx + 1}. Circle (R={ent.radius}) @ ({ent.cx}, {ent.cy}) {tag}"
        if isinstance(ent, SlotEntity):
            return f"{idx + 1}. Slot ({ent.length} × {ent.width}) @ ({ent.cx}, {ent.cy}) {tag}"
        if isinstance(ent, RegularPolygonEntity):
            return f"{idx + 1}. {ent.sides}-Gon (R={ent.radius}) @ ({ent.cx}, {ent.cy}) {tag}"
        if isinstance(ent, LineSegmentEntity):
            return f"{idx + 1}. Line ({ent.x1},{ent.y1}) → ({ent.x2},{ent.y2}) {tag}"
        if isinstance(ent, PolygonEntity):
            return f"{idx + 1}. Polyline ({len(ent.points)} pts) {tag}"
        return f"{idx + 1}. Entity"

    def select_sketch_entity_row(self, idx: int) -> None:
        if 0 <= idx < self._entity_list.count():
            self._entity_list.setCurrentRow(idx)

    def _on_entity_row_changed(self, row: int) -> None:
        self._selected_entity_idx = row if row >= 0 else None
        if self._current_sketch is None or row < 0 or row >= len(self._current_sketch.entities):
            self._entity_form_box.setEnabled(False)
            self._btn_ent_apply.setEnabled(False)
            self._btn_ent_del.setEnabled(False)
            return

        ent = self._current_sketch.entities[row]
        self._entity_form_box.setEnabled(True)
        self._btn_ent_del.setEnabled(True)
        self._ent_role.setCurrentText(ent.role)

        is_rect = isinstance(ent, RectEntity)
        is_circ = isinstance(ent, CircleEntity)
        is_slot = isinstance(ent, SlotEntity)
        is_ngon = isinstance(ent, RegularPolygonEntity)
        is_line = isinstance(ent, LineSegmentEntity)
        is_poly = isinstance(ent, PolygonEntity)

        self._lbl_cx.setVisible(not is_poly)
        self._ent_cx.setVisible(not is_poly)
        self._lbl_cy.setVisible(not is_poly)
        self._ent_cy.setVisible(not is_poly)
        self._lbl_p1.setVisible(not is_poly)
        self._ent_p1.setVisible(not is_poly)
        self._lbl_p2.setVisible(is_rect or is_slot or is_ngon or is_line or is_poly)
        self._ent_p2.setVisible(is_rect or is_slot or is_ngon or is_line or is_poly)
        self._lbl_sides.setVisible(is_ngon)
        self._ent_sides.setVisible(is_ngon)
        self._btn_ent_apply.setEnabled(True)

        if is_rect:
            self._lbl_cx.setText("Center X:")
            self._lbl_cy.setText("Center Y:")
            self._ent_cx.setText(str(ent.cx))
            self._ent_cy.setText(str(ent.cy))
            self._lbl_p1.setText("Width:")
            self._ent_p1.setText(str(ent.width))
            self._lbl_p2.setText("Height:")
            self._ent_p2.setText(str(ent.height))
        elif is_circ:
            self._lbl_cx.setText("Center X:")
            self._lbl_cy.setText("Center Y:")
            self._ent_cx.setText(str(ent.cx))
            self._ent_cy.setText(str(ent.cy))
            self._lbl_p1.setText("Radius:")
            self._ent_p1.setText(str(ent.radius))
        elif is_slot:
            self._lbl_cx.setText("Center X:")
            self._lbl_cy.setText("Center Y:")
            self._ent_cx.setText(str(ent.cx))
            self._ent_cy.setText(str(ent.cy))
            self._lbl_p1.setText("Length:")
            self._ent_p1.setText(str(ent.length))
            self._lbl_p2.setText("Width:")
            self._ent_p2.setText(str(ent.width))
        elif is_ngon:
            self._lbl_cx.setText("Center X:")
            self._lbl_cy.setText("Center Y:")
            self._ent_cx.setText(str(ent.cx))
            self._ent_cy.setText(str(ent.cy))
            self._lbl_p1.setText("Radius:")
            self._ent_p1.setText(str(ent.radius))
            self._lbl_p2.setText("Rotation (deg):")
            self._ent_p2.setText(str(ent.rotation_deg))
            self._ent_sides.setValue(ent.sides)
        elif is_line:
            self._lbl_cx.setText("X1:")
            self._lbl_cy.setText("Y1:")
            self._ent_cx.setText(str(ent.x1))
            self._ent_cy.setText(str(ent.y1))
            self._lbl_p1.setText("X2:")
            self._ent_p1.setText(str(ent.x2))
            self._lbl_p2.setText("Y2:")
            self._ent_p2.setText(str(ent.y2))
        elif is_poly:
            self._lbl_p2.setText("Corner Fillet:")
            self._ent_p2.setText(str(ent.fillet_radius))

    def _apply_entity_edits(self) -> None:
        if (
            self._current_sketch is None
            or self._selected_entity_idx is None
            or self._selected_entity_idx >= len(self._current_sketch.entities)
        ):
            return
        idx = self._selected_entity_idx
        ent = self._current_sketch.entities[idx]
        role = self._ent_role.currentText()
        if isinstance(ent, RectEntity):
            updated = RectEntity(
                id=ent.id,
                cx=self._ent_cx.text().strip() or "0",
                cy=self._ent_cy.text().strip() or "0",
                width=self._ent_p1.text().strip() or "10",
                height=self._ent_p2.text().strip() or "10",
                role=role,  # type: ignore[arg-type]
            )
        elif isinstance(ent, CircleEntity):
            updated = CircleEntity(
                id=ent.id,
                cx=self._ent_cx.text().strip() or "0",
                cy=self._ent_cy.text().strip() or "0",
                radius=self._ent_p1.text().strip() or "5",
                role=role,  # type: ignore[arg-type]
            )
        elif isinstance(ent, SlotEntity):
            updated = SlotEntity(
                id=ent.id,
                cx=self._ent_cx.text().strip() or "0",
                cy=self._ent_cy.text().strip() or "0",
                length=self._ent_p1.text().strip() or "30",
                width=self._ent_p2.text().strip() or "10",
                angle_deg=ent.angle_deg,
                slot_mode=ent.slot_mode,
                role=role,  # type: ignore[arg-type]
            )
        elif isinstance(ent, RegularPolygonEntity):
            updated = RegularPolygonEntity(
                id=ent.id,
                cx=self._ent_cx.text().strip() or "0",
                cy=self._ent_cy.text().strip() or "0",
                radius=self._ent_p1.text().strip() or "10",
                sides=self._ent_sides.value(),
                rotation_deg=self._ent_p2.text().strip() or "0",
                role=role,  # type: ignore[arg-type]
            )
        elif isinstance(ent, LineSegmentEntity):
            updated = LineSegmentEntity(
                id=ent.id,
                x1=self._ent_cx.text().strip() or "0",
                y1=self._ent_cy.text().strip() or "0",
                x2=self._ent_p1.text().strip() or "20",
                y2=self._ent_p2.text().strip() or "0",
                role=role,  # type: ignore[arg-type]
            )
        elif isinstance(ent, PolygonEntity):
            updated = PolygonEntity(
                id=ent.id,
                points=list(ent.points),
                closed=ent.closed,
                fillet_radius=self._ent_p2.text().strip() or "0",
                role=role,  # type: ignore[arg-type]
            )
        else:
            return
        self.sketch_entity_updated.emit(idx, updated)

    def _delete_selected_entity(self) -> None:
        if self._selected_entity_idx is not None:
            self.sketch_entity_deleted.emit(self._selected_entity_idx)

    def show_extrude(
        self,
        doc: CadDocument,
        feature: ExtrudeFeature | None = None,
        has_existing_solid: bool = False,
    ) -> None:
        self._editing_feature_id = None if feature is None else feature.id
        self._header.setText("Edit Extrude" if feature else "Extrude")
        self._stack.setCurrentIndex(2)
        self._populate_sketch_combo(
            self._ex_sketch, doc, None if feature is None else feature.sketch_id
        )
        if feature is not None:
            self._ex_op.setCurrentText(feature.operation)
            self._ex_dir.setCurrentText(feature.direction)
            self._ex_extent.setCurrentText(feature.extent)
            self._ex_dist.setText(str(feature.distance))
            self._ex_taper.setText(str(feature.taper_deg))
        else:
            self._ex_op.setCurrentText("join" if has_existing_solid else "new_body")
            self._ex_dir.setCurrentText("positive")
            self._ex_extent.setCurrentText("distance")
            self._ex_dist.setText("20")
            self._ex_taper.setText("0")

    def show_revolve(
        self,
        doc: CadDocument,
        feature: RevolveFeature | None = None,
        has_existing_solid: bool = False,
    ) -> None:
        self._editing_feature_id = None if feature is None else feature.id
        self._header.setText("Edit Revolve" if feature else "Revolve")
        self._stack.setCurrentIndex(3)
        self._populate_sketch_combo(
            self._rev_sketch, doc, None if feature is None else feature.sketch_id
        )
        if feature is not None:
            self._rev_axis.setCurrentText(feature.axis)
            self._rev_angle.setText(str(feature.angle_deg))
            self._rev_op.setCurrentText(feature.operation)
        else:
            self._rev_axis.setCurrentText("Y")
            self._rev_angle.setText("360")
            self._rev_op.setCurrentText("join" if has_existing_solid else "new_body")

    def show_edge_operation(
        self,
        kind: str,
        selected_edges: list[EdgeReference],
        feature: FilletFeature | ChamferFeature | None = None,
    ) -> None:
        self._fillet_or_chamfer_kind = kind
        self._editing_feature_id = None if feature is None else feature.id
        title = kind.capitalize()
        self._header.setText(f"Edit {title}" if feature else title)
        self._btn_edge_ok.setText(f"Apply {title}")
        self._edge_radius_lbl.setText(
            "Radius (expr):" if kind == "fillet" else "Distance (expr):"
        )
        self._stack.setCurrentIndex(4)

        if isinstance(feature, FilletFeature):
            self._edge_mode.setCurrentText(feature.mode)
            self._edge_radius.setText(str(feature.radius))
        elif isinstance(feature, ChamferFeature):
            self._edge_mode.setCurrentText(feature.mode)
            self._edge_radius.setText(str(feature.distance))
        else:
            self._edge_mode.setCurrentText("edges")
            self._edge_radius.setText("2" if kind == "fillet" else "1.5")

        self.refresh_edge_selection(selected_edges)

    def refresh_edge_selection(self, selected_edges: list[EdgeReference]) -> None:
        self._edge_list.clear()
        for edge in selected_edges:
            self._edge_list.addItem(
                f"Edge #{edge.edge_index}  (L={edge.length:.2f} mm)"
            )

    def _populate_sketch_combo(
        self,
        combo: QComboBox,
        doc: CadDocument,
        selected_id: str | None,
    ) -> None:
        combo.clear()
        sketches = [f for f in doc.features if isinstance(f, SketchFeature)]
        for sk in sketches:
            combo.addItem(f"{sk.name} ({sk.plane_kind})", sk.id)
        if selected_id is not None:
            idx = combo.findData(selected_id)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        elif combo.count() > 0:
            combo.setCurrentIndex(combo.count() - 1)

    def _submit_extrude(self) -> None:
        sketch_id = self._ex_sketch.currentData()
        if not sketch_id:
            return
        self.extrude_applied.emit(
            self._editing_feature_id,
            {
                "sketch_id": str(sketch_id),
                "operation": self._ex_op.currentText(),
                "direction": self._ex_dir.currentText(),
                "extent": self._ex_extent.currentText(),
                "distance": self._ex_dist.text().strip() or "20",
                "taper_deg": self._ex_taper.text().strip() or "0",
            },
        )

    def _submit_revolve(self) -> None:
        sketch_id = self._rev_sketch.currentData()
        if not sketch_id:
            return
        self.revolve_applied.emit(
            self._editing_feature_id,
            {
                "sketch_id": str(sketch_id),
                "axis": self._rev_axis.currentText(),
                "angle_deg": self._rev_angle.text().strip() or "360",
                "operation": self._rev_op.currentText(),
            },
        )

    def _submit_edge_op(self) -> None:
        self.fillet_chamfer_applied.emit(
            self._fillet_or_chamfer_kind,
            self._editing_feature_id,
            {
                "mode": self._edge_mode.currentText(),
                "value": self._edge_radius.text().strip() or "2",
            },
        )
