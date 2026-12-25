"""Floating Autodesk Fusion 360 command dialog palette with live 3D ghost previews."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cad_app.kernel import MeasureResult
from cad_app.model import (
    APPEARANCES,
    CadDocument,
    ChamferFeature,
    CircleEntity,
    EdgeReference,
    ExtrudeFeature,
    FaceReference,
    FilletFeature,
    HoleFeature,
    LineSegmentEntity,
    LoftFeature,
    MirrorFeature,
    OffsetPlaneFeature,
    PatternFeature,
    PolygonEntity,
    RectEntity,
    RegularPolygonEntity,
    RevolveFeature,
    ShellFeature,
    SketchEntity,
    SketchFeature,
    SlotEntity,
    SweepFeature,
)
from cad_app.ui.icons import get_icon
from cad_app.ui.theme import ThemeMode, get_tokens


class CommandDialog(QFrame):
    """Sleek floating Fusion 360 command palette overlaid inside the 3D viewport."""

    preview_requested = Signal(str, dict)  # op_kind, params_dict
    cancelled = Signal()

    # Commit signals (feature_id | None, payload)
    extrude_applied = Signal(object, dict)
    revolve_applied = Signal(object, dict)
    hole_applied = Signal(object, dict)
    shell_applied = Signal(object, dict)
    sweep_applied = Signal(object, dict)
    loft_applied = Signal(object, dict)
    pattern_applied = Signal(object, dict)
    mirror_applied = Signal(object, dict)
    offset_plane_applied = Signal(object, dict)
    edge_op_applied = Signal(str, object, dict)  # "fillet"|"chamfer", feature_id|None, dict

    clear_edges_requested = Signal()
    clear_faces_requested = Signal()
    clear_measure_requested = Signal()
    material_selected = Signal(str)

    # Sketch palette signals
    sketch_offset_changed = Signal(str)
    sketch_look_at_requested = Signal()
    sketch_project_face_requested = Signal()
    sketch_add_quick_entity = Signal(object)
    sketch_entity_updated = Signal(int, object)
    sketch_entity_deleted = Signal(int)
    sketch_finished = Signal()
    sketch_cancelled = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("floatingCommandDialog")
        self.setMinimumWidth(272)
        self.setMaximumWidth(296)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(0, 0, 0, 42))
        self.setGraphicsEffect(shadow)

        self._theme_mode: ThemeMode = "light"
        self._current_mode: str = ""
        self._editing_feature_id: str | None = None
        self._edge_op_kind: str = "fillet"
        self._populating = False
        self._manually_moved = False
        self._drag_offset: QPoint | None = None

        self._selected_face: FaceReference | None = None
        self._selected_faces: list[FaceReference] = []
        self._selected_edges: list[EdgeReference] = []
        self._current_sketch: SketchFeature | None = None
        self._selected_entity_idx: int | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Draggable header bar
        self._hdr = QFrame()
        self._hdr.setObjectName("commandDialogHeader")
        self._hdr.setFixedHeight(34)
        hdr_lay = QHBoxLayout(self._hdr)
        hdr_lay.setContentsMargins(10, 4, 6, 4)
        hdr_lay.setSpacing(6)

        self._hdr_icon = QLabel()
        self._hdr_icon.setFixedSize(18, 18)
        self._hdr_title = QLabel("COMMAND")
        self._hdr_title.setStyleSheet("font-weight: 700; font-size: 11px; letter-spacing: 0.5px;")
        self._btn_close = QToolButton()
        self._btn_close.setObjectName("quickAccessBtn")
        self._btn_close.setText("×")
        self._btn_close.setFixedSize(22, 22)
        self._btn_close.setToolTip("Close / Cancel (Esc)")
        self._btn_close.clicked.connect(self._on_close_clicked)

        hdr_lay.addWidget(self._hdr_icon)
        hdr_lay.addWidget(self._hdr_title, 1)
        hdr_lay.addWidget(self._btn_close)
        root.addWidget(self._hdr)

        # Scrollable body so long forms never overflow short windows
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        root.addWidget(self._scroll, 1)

        self._stack = QStackedWidget()
        self._scroll.setWidget(self._stack)

        self._pages: dict[str, int] = {}
        self._build_extrude_page()
        self._build_revolve_page()
        self._build_hole_page()
        self._build_shell_page()
        self._build_sweep_page()
        self._build_loft_page()
        self._build_pattern_page()
        self._build_mirror_page()
        self._build_offset_plane_page()
        self._build_edge_op_page()
        self._build_measure_page()
        self._build_appearance_page()
        self._build_sketch_palette_page()

        self.hide()

    # ------------------------------------------------------------------ Dragging & Placement

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._hdr.geometry().contains(event.pos()):
            self._drag_offset = event.pos()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and self.parentWidget() is not None:
            pw = self.parentWidget()
            target = self.pos() + (event.pos() - self._drag_offset)
            x = max(8, min(pw.width() - self.width() - 8, target.x()))
            y = max(8, min(pw.height() - self.height() - 8, target.y()))
            self.move(x, y)
            self._manually_moved = True
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def reposition_in_parent(self, force: bool = False) -> None:
        """Anchor neatly on the right below the ViewCube without squeezing the 3D canvas."""
        pw = self.parentWidget()
        if pw is None or (self._manually_moved and not force):
            return
        page = self._stack.currentWidget()
        if page is not None and page.layout() is not None:
            page.layout().activate()
            page.adjustSize()
            page_h = page.sizeHint().height()
            self._stack.setMinimumHeight(page_h)
            self._stack.setMaximumHeight(page_h)
        else:
            page_h = 300
        max_h = max(240, pw.height() - 210)
        desired_h = min(page_h + 44, max_h)
        self.resize(292, max(180, desired_h))
        x = max(8, pw.width() - self.width() - 12)
        y = 148  # Below top-right ViewCube (134x134 at y=8 -> bottom 142)
        if y + self.height() > pw.height() - 62:
            y = max(10, pw.height() - self.height() - 62)
        self.move(x, y)

    def set_theme(self, mode: ThemeMode) -> None:
        self._theme_mode = mode
        if self._current_mode:
            icon_key = "sketch" if self._current_mode == "sketch_palette" else self._current_mode
            if self._current_mode == "edge_op":
                icon_key = self._edge_op_kind
            self._hdr_icon.setPixmap(get_icon(icon_key, color_mode=mode, size=18).pixmap(18, 18))

    def active_mode(self) -> str:
        return self._current_mode if self.isVisible() else ""

    def close_dialog(self) -> None:
        self._current_mode = ""
        self._manually_moved = False
        self.hide()

    def _on_close_clicked(self) -> None:
        if self._current_mode == "sketch_palette":
            self.sketch_cancelled.emit()
        else:
            self.cancelled.emit()

    # ------------------------------------------------------------------ Helpers

    def _add_page(self, key: str, build_fn) -> None:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(8)
        build_fn(layout)
        self._pages[key] = self._stack.addWidget(container)

    def _make_ok_cancel(self, ok_label: str, on_ok, on_cancel=None) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(on_cancel if on_cancel is not None else self.cancelled.emit)
        btn_ok = QPushButton(ok_label)
        btn_ok.setObjectName("primaryBtn")
        btn_ok.clicked.connect(on_ok)
        row.addWidget(btn_cancel, 1)
        row.addWidget(btn_ok, 1)
        return row

    def _show_page(self, key: str, title: str, icon_name: str) -> None:
        self._current_mode = key
        self._hdr_title.setText(title.upper())
        self._hdr_icon.setPixmap(
            get_icon(icon_name, color_mode=self._theme_mode, size=18).pixmap(18, 18)
        )
        self._stack.setCurrentIndex(self._pages[key])
        self.show()
        self.raise_()
        self.reposition_in_parent(force=not self._manually_moved)

    def _emit_preview(self, op_kind: str, payload: dict[str, object]) -> None:
        if not self._populating and self.isVisible():
            self.preview_requested.emit(op_kind, payload)

    def _populate_sketch_combo(
        self, combo: QComboBox, doc: CadDocument, selected_id: str | None = None
    ) -> None:
        combo.clear()
        sketches = [f for f in doc.features if isinstance(f, SketchFeature)]
        for sk in sketches:
            combo.addItem(f"{sk.name} ({sk.plane_kind})", sk.id)
        if selected_id:
            idx = combo.findData(selected_id)
            if idx >= 0:
                combo.setCurrentIndex(idx)
                return
        if combo.count() > 0:
            combo.setCurrentIndex(combo.count() - 1)

    def _populate_plane_feature_combo(
        self, combo: QComboBox, doc: CadDocument, selected_id: str | None = None
    ) -> None:
        combo.clear()
        planes = [f for f in doc.features if isinstance(f, OffsetPlaneFeature)]
        for pl in planes:
            combo.addItem(f"{pl.name} ({pl.offset})", pl.id)
        if selected_id:
            idx = combo.findData(selected_id)
            if idx >= 0:
                combo.setCurrentIndex(idx)

    # ------------------------------------------------------------------ Page Builders

    def _build_extrude_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            form = QFormLayout()
            form.setSpacing(6)
            self._ex_sketch = QComboBox()
            self._ex_extent = QComboBox()
            self._ex_extent.addItems(["distance", "through_all"])
            self._ex_dist = QLineEdit("20")
            self._ex_dir = QComboBox()
            self._ex_dir.addItems(["positive", "negative", "symmetric"])
            self._ex_taper = QLineEdit("0")
            self._ex_op = QComboBox()
            self._ex_op.addItems(["new_body", "join", "cut", "intersect"])

            form.addRow("Profile:", self._ex_sketch)
            form.addRow("Extent:", self._ex_extent)
            form.addRow("Distance:", self._ex_dist)
            form.addRow("Direction:", self._ex_dir)
            form.addRow("Taper (°):", self._ex_taper)
            form.addRow("Operation:", self._ex_op)
            layout.addLayout(form)
            layout.addLayout(self._make_ok_cancel("OK", self._submit_extrude))

            def sync_vis() -> None:
                is_dist = self._ex_extent.currentText() == "distance"
                self._ex_dist.setEnabled(is_dist)
                self._emit_extrude_preview()

            self._ex_sketch.currentIndexChanged.connect(lambda: self._emit_extrude_preview())
            self._ex_extent.currentTextChanged.connect(lambda _t: sync_vis())
            self._ex_dist.textChanged.connect(lambda _t: self._emit_extrude_preview())
            self._ex_dir.currentTextChanged.connect(lambda _t: self._emit_extrude_preview())
            self._ex_taper.textChanged.connect(lambda _t: self._emit_extrude_preview())
            self._ex_op.currentTextChanged.connect(lambda _t: self._emit_extrude_preview())

        self._add_page("extrude", build)

    def _build_revolve_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            form = QFormLayout()
            form.setSpacing(6)
            self._rev_sketch = QComboBox()
            self._rev_axis = QComboBox()
            self._rev_axis.addItems(["Y", "X"])
            self._rev_angle = QLineEdit("360")
            self._rev_op = QComboBox()
            self._rev_op.addItems(["new_body", "join", "cut", "intersect"])

            form.addRow("Profile:", self._rev_sketch)
            form.addRow("Axis:", self._rev_axis)
            form.addRow("Angle (°):", self._rev_angle)
            form.addRow("Operation:", self._rev_op)
            layout.addLayout(form)
            layout.addLayout(self._make_ok_cancel("OK", self._submit_revolve))

            self._rev_sketch.currentIndexChanged.connect(lambda: self._emit_revolve_preview())
            self._rev_axis.currentTextChanged.connect(lambda _t: self._emit_revolve_preview())
            self._rev_angle.textChanged.connect(lambda _t: self._emit_revolve_preview())
            self._rev_op.currentTextChanged.connect(lambda _t: self._emit_revolve_preview())

        self._add_page("revolve", build)

    def _build_hole_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            form = QFormLayout()
            form.setSpacing(6)
            self._hole_place_lbl = QLabel("Face / Plane")
            self._hole_place_lbl.setWordWrap(True)
            self._hole_plane_kind = QComboBox()
            self._hole_plane_kind.addItems(["FACE", "XY", "XZ", "YZ", "PLANE_FEATURE"])
            self._hole_plane_feat = QComboBox()
            self._hole_x = QLineEdit("0")
            self._hole_y = QLineEdit("0")
            self._hole_type = QComboBox()
            self._hole_type.addItems(["simple", "countersink", "counterbore"])
            self._hole_through = QCheckBox("Through All")
            self._hole_diam = QLineEdit("8")
            self._hole_depth = QLineEdit("15")
            self._hole_cs_diam = QLineEdit("14")
            self._hole_cs_ang = QLineEdit("82")
            self._hole_cb_diam = QLineEdit("14")
            self._hole_cb_depth = QLineEdit("4")

            form.addRow("Placement:", self._hole_place_lbl)
            form.addRow("Target:", self._hole_plane_kind)
            self._lbl_hole_pl_feat = QLabel("Offset Plane:")
            form.addRow(self._lbl_hole_pl_feat, self._hole_plane_feat)
            form.addRow("Center X:", self._hole_x)
            form.addRow("Center Y:", self._hole_y)
            form.addRow("Hole Type:", self._hole_type)
            form.addRow("", self._hole_through)
            form.addRow("Diameter:", self._hole_diam)
            form.addRow("Depth:", self._hole_depth)

            self._lbl_cs_d = QLabel("C-Sink Ø:")
            self._lbl_cs_a = QLabel("C-Sink (°):")
            self._lbl_cb_d = QLabel("C-Bore Ø:")
            self._lbl_cb_h = QLabel("C-Bore Depth:")
            form.addRow(self._lbl_cs_d, self._hole_cs_diam)
            form.addRow(self._lbl_cs_a, self._hole_cs_ang)
            form.addRow(self._lbl_cb_d, self._hole_cb_diam)
            form.addRow(self._lbl_cb_h, self._hole_cb_depth)
            layout.addLayout(form)
            layout.addLayout(self._make_ok_cancel("OK", self._submit_hole))

            def sync_hole_fields() -> None:
                ht = self._hole_type.currentText()
                is_cs = ht == "countersink"
                is_cb = ht == "counterbore"
                is_pf = self._hole_plane_kind.currentText() == "PLANE_FEATURE"
                for w in (self._lbl_hole_pl_feat, self._hole_plane_feat):
                    w.setVisible(is_pf)
                for w in (self._lbl_cs_d, self._hole_cs_diam, self._lbl_cs_a, self._hole_cs_ang):
                    w.setVisible(is_cs)
                for w in (self._lbl_cb_d, self._hole_cb_diam, self._lbl_cb_h, self._hole_cb_depth):
                    w.setVisible(is_cb)
                self._hole_depth.setEnabled(not self._hole_through.isChecked())
                self.reposition_in_parent()
                self._emit_hole_preview()

            self._hole_plane_kind.currentTextChanged.connect(lambda _t: sync_hole_fields())
            self._hole_plane_feat.currentIndexChanged.connect(lambda: self._emit_hole_preview())
            self._hole_type.currentTextChanged.connect(lambda _t: sync_hole_fields())
            self._hole_through.toggled.connect(lambda _c: sync_hole_fields())
            for le in (
                self._hole_x,
                self._hole_y,
                self._hole_diam,
                self._hole_depth,
                self._hole_cs_diam,
                self._hole_cs_ang,
                self._hole_cb_diam,
                self._hole_cb_depth,
            ):
                le.textChanged.connect(lambda _t: self._emit_hole_preview())

        self._add_page("hole", build)

    def _build_shell_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            hint = QLabel("Click faces on the 3D body to open/remove them, or leave empty for closed shell.")
            hint.setWordWrap(True)
            hint.setStyleSheet("color: #0696D7; font-size: 11px;")
            layout.addWidget(hint)

            self._shell_face_list = QListWidget()
            self._shell_face_list.setMaximumHeight(96)
            layout.addWidget(self._shell_face_list)

            btn_clr = QPushButton("Clear Open Faces")
            btn_clr.clicked.connect(self.clear_faces_requested)
            layout.addWidget(btn_clr)

            form = QFormLayout()
            self._shell_thick = QLineEdit("2.5")
            self._shell_dir = QComboBox()
            self._shell_dir.addItems(["inward", "outward"])
            form.addRow("Thickness:", self._shell_thick)
            form.addRow("Direction:", self._shell_dir)
            layout.addLayout(form)
            layout.addLayout(self._make_ok_cancel("OK", self._submit_shell))

            self._shell_thick.textChanged.connect(lambda _t: self._emit_shell_preview())
            self._shell_dir.currentTextChanged.connect(lambda _t: self._emit_shell_preview())

        self._add_page("shell", build)

    def _build_sweep_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            form = QFormLayout()
            form.setSpacing(6)
            self._sw_prof = QComboBox()
            self._sw_src = QComboBox()
            self._sw_src.addItems(["sketch", "edge"])
            self._sw_path_sk = QComboBox()
            self._sw_edges_lbl = QLabel("Select path edge(s) in 3D view")
            self._sw_edges_lbl.setWordWrap(True)
            self._sw_trans = QComboBox()
            self._sw_trans.addItems(["round", "right", "transformed"])
            self._sw_op = QComboBox()
            self._sw_op.addItems(["new_body", "join", "cut", "intersect"])

            form.addRow("Profile:", self._sw_prof)
            form.addRow("Path Source:", self._sw_src)
            self._lbl_sw_psk = QLabel("Path Sketch:")
            form.addRow(self._lbl_sw_psk, self._sw_path_sk)
            self._lbl_sw_ped = QLabel("Path Edges:")
            form.addRow(self._lbl_sw_ped, self._sw_edges_lbl)
            form.addRow("Transition:", self._sw_trans)
            form.addRow("Operation:", self._sw_op)
            layout.addLayout(form)
            layout.addLayout(self._make_ok_cancel("OK", self._submit_sweep))

            def sync_sw() -> None:
                is_sk = self._sw_src.currentText() == "sketch"
                self._lbl_sw_psk.setVisible(is_sk)
                self._sw_path_sk.setVisible(is_sk)
                self._lbl_sw_ped.setVisible(not is_sk)
                self._sw_edges_lbl.setVisible(not is_sk)
                self._emit_sweep_preview()

            self._sw_prof.currentIndexChanged.connect(lambda: self._emit_sweep_preview())
            self._sw_src.currentTextChanged.connect(lambda _t: sync_sw())
            self._sw_path_sk.currentIndexChanged.connect(lambda: self._emit_sweep_preview())
            self._sw_trans.currentTextChanged.connect(lambda _t: self._emit_sweep_preview())
            self._sw_op.currentTextChanged.connect(lambda _t: self._emit_sweep_preview())

        self._add_page("sweep", build)

    def _build_loft_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            lbl = QLabel("Check 2 or more sketch profiles in loft order:")
            lbl.setWordWrap(True)
            layout.addWidget(lbl)

            self._loft_list = QListWidget()
            self._loft_list.setMaximumHeight(130)
            self._loft_list.itemChanged.connect(lambda _i: self._emit_loft_preview())
            layout.addWidget(self._loft_list)

            form = QFormLayout()
            self._loft_ruled = QCheckBox("Ruled Surface")
            self._loft_op = QComboBox()
            self._loft_op.addItems(["new_body", "join", "cut", "intersect"])
            form.addRow("", self._loft_ruled)
            form.addRow("Operation:", self._loft_op)
            layout.addLayout(form)
            layout.addLayout(self._make_ok_cancel("OK", self._submit_loft))

            self._loft_ruled.toggled.connect(lambda _c: self._emit_loft_preview())
            self._loft_op.currentTextChanged.connect(lambda _t: self._emit_loft_preview())

        self._add_page("loft", build)

    def _build_pattern_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            form = QFormLayout()
            form.setSpacing(6)
            self._pat_type = QComboBox()
            self._pat_type.addItems(["rectangular", "circular"])
            self._pat_target_mode = QComboBox()
            self._pat_target_mode.addItems(["auto", "feature", "body"])
            self._pat_target_feat = QComboBox()

            form.addRow("Type:", self._pat_type)
            form.addRow("Target:", self._pat_target_mode)
            self._lbl_pat_tf = QLabel("Feature:")
            form.addRow(self._lbl_pat_tf, self._pat_target_feat)

            # Rectangular controls
            self._pat_d1 = QComboBox()
            self._pat_d1.addItems(["X", "Y", "Z"])
            self._pat_c1 = QLineEdit("3")
            self._pat_s1 = QLineEdit("25")
            self._pat_d2 = QComboBox()
            self._pat_d2.addItems(["Y", "X", "Z"])
            self._pat_c2 = QLineEdit("1")
            self._pat_s2 = QLineEdit("25")
            self._pat_rect_widgets: list[tuple[QLabel, QWidget]] = []
            for lbl_txt, w in (
                ("Dir 1 Axis:", self._pat_d1),
                ("Count 1:", self._pat_c1),
                ("Spacing 1:", self._pat_s1),
                ("Dir 2 Axis:", self._pat_d2),
                ("Count 2:", self._pat_c2),
                ("Spacing 2:", self._pat_s2),
            ):
                lbl = QLabel(lbl_txt)
                form.addRow(lbl, w)
                self._pat_rect_widgets.append((lbl, w))

            # Circular controls
            self._pat_axis = QComboBox()
            self._pat_axis.addItems(["Z", "X", "Y"])
            self._pat_cnt = QLineEdit("4")
            self._pat_ang = QLineEdit("360")
            self._pat_cx = QLineEdit("0")
            self._pat_cy = QLineEdit("0")
            self._pat_cz = QLineEdit("0")
            self._pat_circ_widgets: list[tuple[QLabel, QWidget]] = []
            for lbl_txt, w in (
                ("Axis:", self._pat_axis),
                ("Count:", self._pat_cnt),
                ("Angle (°):", self._pat_ang),
                ("Center X:", self._pat_cx),
                ("Center Y:", self._pat_cy),
                ("Center Z:", self._pat_cz),
            ):
                lbl = QLabel(lbl_txt)
                form.addRow(lbl, w)
                self._pat_circ_widgets.append((lbl, w))

            layout.addLayout(form)
            layout.addLayout(self._make_ok_cancel("OK", self._submit_pattern))

            def sync_pat() -> None:
                is_rect = self._pat_type.currentText() == "rectangular"
                is_feat = self._pat_target_mode.currentText() == "feature"
                self._lbl_pat_tf.setVisible(is_feat)
                self._pat_target_feat.setVisible(is_feat)
                for lbl, w in self._pat_rect_widgets:
                    lbl.setVisible(is_rect)
                    w.setVisible(is_rect)
                for lbl, w in self._pat_circ_widgets:
                    lbl.setVisible(not is_rect)
                    w.setVisible(not is_rect)
                self.reposition_in_parent()
                self._emit_pattern_preview()

            self._pat_type.currentTextChanged.connect(lambda _t: sync_pat())
            self._pat_target_mode.currentTextChanged.connect(lambda _t: sync_pat())
            self._pat_target_feat.currentIndexChanged.connect(lambda: self._emit_pattern_preview())
            for cb in (self._pat_d1, self._pat_d2, self._pat_axis):
                cb.currentTextChanged.connect(lambda _t: self._emit_pattern_preview())
            for le in (
                self._pat_c1,
                self._pat_s1,
                self._pat_c2,
                self._pat_s2,
                self._pat_cnt,
                self._pat_ang,
                self._pat_cx,
                self._pat_cy,
                self._pat_cz,
            ):
                le.textChanged.connect(lambda _t: self._emit_pattern_preview())

        self._add_page("pattern", build)

    def _build_mirror_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            form = QFormLayout()
            form.setSpacing(6)
            self._mir_target_mode = QComboBox()
            self._mir_target_mode.addItems(["body", "feature"])
            self._mir_target_feat = QComboBox()
            self._mir_plane = QComboBox()
            self._mir_plane.addItems(["YZ", "XZ", "XY", "FACE", "PLANE_FEATURE"])
            self._mir_plane_feat = QComboBox()
            self._mir_keep = QCheckBox("Keep Original")
            self._mir_keep.setChecked(True)

            form.addRow("Target:", self._mir_target_mode)
            self._lbl_mir_tf = QLabel("Feature:")
            form.addRow(self._lbl_mir_tf, self._mir_target_feat)
            form.addRow("Mirror Plane:", self._mir_plane)
            self._lbl_mir_pf = QLabel("Offset Plane:")
            form.addRow(self._lbl_mir_pf, self._mir_plane_feat)
            form.addRow("", self._mir_keep)
            layout.addLayout(form)
            layout.addLayout(self._make_ok_cancel("OK", self._submit_mirror))

            def sync_mir() -> None:
                is_feat = self._mir_target_mode.currentText() == "feature"
                is_pf = self._mir_plane.currentText() == "PLANE_FEATURE"
                self._lbl_mir_tf.setVisible(is_feat)
                self._mir_target_feat.setVisible(is_feat)
                self._lbl_mir_pf.setVisible(is_pf)
                self._mir_plane_feat.setVisible(is_pf)
                self._emit_mirror_preview()

            self._mir_target_mode.currentTextChanged.connect(lambda _t: sync_mir())
            self._mir_target_feat.currentIndexChanged.connect(lambda: self._emit_mirror_preview())
            self._mir_plane.currentTextChanged.connect(lambda _t: sync_mir())
            self._mir_plane_feat.currentIndexChanged.connect(lambda: self._emit_mirror_preview())
            self._mir_keep.toggled.connect(lambda _c: self._emit_mirror_preview())

        self._add_page("mirror", build)

    def _build_offset_plane_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            form = QFormLayout()
            form.setSpacing(6)
            self._op_base = QComboBox()
            self._op_base.addItems(["XY", "XZ", "YZ", "FACE", "PLANE_FEATURE"])
            self._op_base_feat = QComboBox()
            self._op_face_lbl = QLabel("No face selected")
            self._op_offset = QLineEdit("20")

            form.addRow("Base Plane:", self._op_base)
            self._lbl_op_bf = QLabel("Ref Plane:")
            form.addRow(self._lbl_op_bf, self._op_base_feat)
            self._lbl_op_fl = QLabel("Face:")
            form.addRow(self._lbl_op_fl, self._op_face_lbl)
            form.addRow("Offset (mm):", self._op_offset)
            layout.addLayout(form)
            layout.addLayout(self._make_ok_cancel("OK", self._submit_offset_plane))

            def sync_op() -> None:
                kind = self._op_base.currentText()
                self._lbl_op_bf.setVisible(kind == "PLANE_FEATURE")
                self._op_base_feat.setVisible(kind == "PLANE_FEATURE")
                self._lbl_op_fl.setVisible(kind == "FACE")
                self._op_face_lbl.setVisible(kind == "FACE")

            self._op_base.currentTextChanged.connect(lambda _t: sync_op())

        self._add_page("offset_plane", build)

    def _build_edge_op_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            form = QFormLayout()
            form.setSpacing(6)
            self._edge_mode = QComboBox()
            self._edge_mode.addItems(["edges", "all_edges"])
            self._edge_val_lbl = QLabel("Radius:")
            self._edge_val = QLineEdit("2")
            form.addRow("Selection:", self._edge_mode)
            form.addRow(self._edge_val_lbl, self._edge_val)
            layout.addLayout(form)

            hint = QLabel("Click edges in the 3D viewport to toggle selection.")
            hint.setWordWrap(True)
            hint.setStyleSheet("color: #0696D7; font-size: 11px;")
            layout.addWidget(hint)

            self._edge_list = QListWidget()
            self._edge_list.setMaximumHeight(110)
            layout.addWidget(self._edge_list)

            btn_clr = QPushButton("Clear Selected Edges")
            btn_clr.clicked.connect(self.clear_edges_requested)
            layout.addWidget(btn_clr)
            layout.addLayout(self._make_ok_cancel("OK", self._submit_edge_op))

            self._edge_mode.currentTextChanged.connect(lambda _t: self._emit_edge_preview())
            self._edge_val.textChanged.connect(lambda _t: self._emit_edge_preview())

        self._add_page("edge_op", build)

    def _build_measure_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            hint = QLabel("Click 1 or 2 faces/edges in the 3D viewport to inspect dimensions, distance, and angle.")
            hint.setWordWrap(True)
            hint.setStyleSheet("color: #0696D7; font-size: 11px;")
            layout.addWidget(hint)

            form = QFormLayout()
            form.setSpacing(5)
            self._meas_sel_a = QLabel("—")
            self._meas_sel_b = QLabel("—")
            self._meas_primary = QLabel("—")
            self._meas_primary.setStyleSheet("font-weight: 700; font-size: 13px; color: #0696D7;")
            self._meas_angle = QLabel("—")
            self._meas_extra = QLabel("")
            self._meas_extra.setWordWrap(True)

            form.addRow("Selection 1:", self._meas_sel_a)
            form.addRow("Selection 2:", self._meas_sel_b)
            form.addRow("Result:", self._meas_primary)
            form.addRow("Angle:", self._meas_angle)
            layout.addLayout(form)
            layout.addWidget(self._meas_extra)

            row = QHBoxLayout()
            btn_clr = QPushButton("Clear")
            btn_clr.clicked.connect(self.clear_measure_requested)
            btn_close = QPushButton("Close")
            btn_close.setObjectName("primaryBtn")
            btn_close.clicked.connect(self.cancelled)
            row.addWidget(btn_clr, 1)
            row.addWidget(btn_close, 1)
            layout.addLayout(row)

        self._add_page("measure", build)

    def _build_appearance_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            lbl = QLabel("Choose Physical Material / Viewport Appearance:")
            lbl.setWordWrap(True)
            layout.addWidget(lbl)

            self._mat_buttons: dict[str, QPushButton] = {}
            for mat_id, app in APPEARANCES.items():
                r, g, b = (int(c * 255) for c in app.rgb)
                btn = QPushButton(f"  {app.name}")
                btn.setCheckable(True)
                btn.setStyleSheet(
                    f"QPushButton {{ text-align: left; padding: 6px 10px;"
                    f" border-left: 12px solid rgb({r},{g},{b}); }}"
                )
                btn.clicked.connect(lambda _=False, mid=mat_id: self.material_selected.emit(mid))
                layout.addWidget(btn)
                self._mat_buttons[mat_id] = btn

            btn_close = QPushButton("Done")
            btn_close.setObjectName("primaryBtn")
            btn_close.clicked.connect(self.cancelled)
            layout.addWidget(btn_close)

        self._add_page("appearance", build)

    def _build_sketch_palette_page(self) -> None:
        def build(layout: QVBoxLayout) -> None:
            form = QFormLayout()
            form.setSpacing(5)
            self._sk_plane_lbl = QLabel("XY")
            self._sk_offset_edit = QLineEdit("0")
            self._sk_offset_edit.editingFinished.connect(
                lambda: self.sketch_offset_changed.emit(self._sk_offset_edit.text())
            )
            form.addRow("Plane:", self._sk_plane_lbl)
            form.addRow("Offset:", self._sk_offset_edit)
            layout.addLayout(form)

            quick_top = QHBoxLayout()
            quick_top.setSpacing(4)
            btn_look = QPushButton("Look At")
            btn_look.clicked.connect(self.sketch_look_at_requested)
            btn_proj = QPushButton("Project Face")
            btn_proj.clicked.connect(self.sketch_project_face_requested)
            quick_top.addWidget(btn_look)
            quick_top.addWidget(btn_proj)
            layout.addLayout(quick_top)

            quick_shapes = QHBoxLayout()
            quick_shapes.setSpacing(4)
            b_rect = QPushButton("+Rect")
            b_circ = QPushButton("+Circle")
            b_slot = QPushButton("+Slot")
            b_ngon = QPushButton("+Hex")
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
            b_ngon.clicked.connect(
                lambda: self.sketch_add_quick_entity.emit(
                    RegularPolygonEntity(cx="0", cy="0", radius="14", sides=6)
                )
            )
            for b in (b_rect, b_circ, b_slot, b_ngon):
                b.setStyleSheet("padding: 4px 4px; font-size: 11px;")
                quick_shapes.addWidget(b)
            layout.addLayout(quick_shapes)

            self._sk_ent_list = QListWidget()
            self._sk_ent_list.setFixedHeight(64)
            self._sk_ent_list.currentRowChanged.connect(self._on_sk_entity_row_changed)
            layout.addWidget(self._sk_ent_list)

            self._sk_ent_form = QWidget()
            ef = QFormLayout(self._sk_ent_form)
            ef.setContentsMargins(0, 1, 0, 1)
            ef.setSpacing(3)
            self._sk_cx = QLineEdit()
            self._sk_cy = QLineEdit()
            self._sk_p1 = QLineEdit()
            self._sk_p2 = QLineEdit()
            self._sk_p3 = QLineEdit()
            self._sk_sides = QSpinBox()
            self._sk_sides.setButtonSymbols(QSpinBox.ButtonSymbols.PlusMinus)
            self._sk_sides.setRange(3, 32)
            self._sk_role = QComboBox()
            self._sk_role.addItems(["auto", "add", "cutout", "construction"])

            self._sk_lbl_cx = QLabel("Center X:")
            self._sk_lbl_cy = QLabel("Center Y:")
            self._sk_lbl_p1 = QLabel("Width:")
            self._sk_lbl_p2 = QLabel("Height:")
            self._sk_lbl_p3 = QLabel("Angle (°):")
            self._sk_lbl_sides = QLabel("Sides:")
            ef.addRow(self._sk_lbl_cx, self._sk_cx)
            ef.addRow(self._sk_lbl_cy, self._sk_cy)
            ef.addRow(self._sk_lbl_p1, self._sk_p1)
            ef.addRow(self._sk_lbl_p2, self._sk_p2)
            ef.addRow(self._sk_lbl_p3, self._sk_p3)
            ef.addRow(self._sk_lbl_sides, self._sk_sides)
            ef.addRow("Role:", self._sk_role)
            layout.addWidget(self._sk_ent_form)

            ent_btns = QHBoxLayout()
            self._btn_sk_upd = QPushButton("Update")
            self._btn_sk_del = QPushButton("Delete")
            self._btn_sk_del.setObjectName("dangerBtn")
            self._btn_sk_upd.clicked.connect(self._apply_sk_entity_edits)
            self._btn_sk_del.clicked.connect(self._delete_sk_entity)
            ent_btns.addWidget(self._btn_sk_upd)
            ent_btns.addWidget(self._btn_sk_del)
            layout.addLayout(ent_btns)

            fin_row = QHBoxLayout()
            btn_cancel = QPushButton("Cancel")
            btn_cancel.clicked.connect(self.sketch_cancelled)
            btn_fin = QPushButton("Finish Sketch")
            btn_fin.setObjectName("finishSketchBtn")
            btn_fin.clicked.connect(self.sketch_finished)
            fin_row.addWidget(btn_cancel, 1)
            fin_row.addWidget(btn_fin, 2)
            layout.addLayout(fin_row)

        self._add_page("sketch_palette", build)

    # ------------------------------------------------------------------ Public Openers

    def open_extrude(
        self,
        doc: CadDocument,
        feature: ExtrudeFeature | None = None,
        has_existing_solid: bool = False,
    ) -> None:
        self._populating = True
        self._editing_feature_id = None if feature is None else feature.id
        self._populate_sketch_combo(self._ex_sketch, doc, None if feature is None else feature.sketch_id)
        if feature is not None:
            self._ex_extent.setCurrentText(feature.extent)
            self._ex_dist.setText(str(feature.distance))
            self._ex_dir.setCurrentText(feature.direction)
            self._ex_taper.setText(str(feature.taper_deg))
            self._ex_op.setCurrentText(feature.operation)
        else:
            self._ex_extent.setCurrentText("distance")
            self._ex_dist.setText("20")
            self._ex_dir.setCurrentText("positive")
            self._ex_taper.setText("0")
            self._ex_op.setCurrentText("join" if has_existing_solid else "new_body")
        self._ex_dist.setEnabled(self._ex_extent.currentText() == "distance")
        self._populating = False
        self._show_page("extrude", "Edit Extrude" if feature else "Extrude", "extrude")
        self._emit_extrude_preview()

    def open_revolve(
        self,
        doc: CadDocument,
        feature: RevolveFeature | None = None,
        has_existing_solid: bool = False,
    ) -> None:
        self._populating = True
        self._editing_feature_id = None if feature is None else feature.id
        self._populate_sketch_combo(self._rev_sketch, doc, None if feature is None else feature.sketch_id)
        if feature is not None:
            self._rev_axis.setCurrentText(feature.axis)
            self._rev_angle.setText(str(feature.angle_deg))
            self._rev_op.setCurrentText(feature.operation)
        else:
            self._rev_axis.setCurrentText("Y")
            self._rev_angle.setText("360")
            self._rev_op.setCurrentText("join" if has_existing_solid else "new_body")
        self._populating = False
        self._show_page("revolve", "Edit Revolve" if feature else "Revolve", "revolve")
        self._emit_revolve_preview()

    def open_hole(
        self,
        doc: CadDocument,
        selected_face: FaceReference | None,
        feature: HoleFeature | None = None,
    ) -> None:
        self._populating = True
        self._editing_feature_id = None if feature is None else feature.id
        self._selected_face = feature.face_ref if feature is not None else selected_face
        self._populate_plane_feature_combo(
            self._hole_plane_feat, doc, None if feature is None else feature.plane_feature_id
        )
        if feature is not None:
            self._hole_plane_kind.setCurrentText(feature.plane_kind)
            self._hole_x.setText(str(feature.x))
            self._hole_y.setText(str(feature.y))
            self._hole_type.setCurrentText(feature.hole_type)
            self._hole_through.setChecked(feature.through_all)
            self._hole_diam.setText(str(feature.diameter))
            self._hole_depth.setText(str(feature.depth))
            self._hole_cs_diam.setText(str(feature.csink_diameter))
            self._hole_cs_ang.setText(str(feature.csink_angle))
            self._hole_cb_diam.setText(str(feature.cbore_diameter))
            self._hole_cb_depth.setText(str(feature.cbore_depth))
        else:
            self._hole_plane_kind.setCurrentText("FACE" if selected_face is not None else "XY")
            self._hole_x.setText("0")
            self._hole_y.setText("0")
            self._hole_type.setCurrentText("simple")
            self._hole_through.setChecked(True)
            self._hole_diam.setText("8")
            self._hole_depth.setText("15")
            self._hole_cs_diam.setText("14")
            self._hole_cs_ang.setText("82")
            self._hole_cb_diam.setText("14")
            self._hole_cb_depth.setText("4")

        self._update_hole_place_label()
        ht = self._hole_type.currentText()
        is_cs = ht == "countersink"
        is_cb = ht == "counterbore"
        is_pf = self._hole_plane_kind.currentText() == "PLANE_FEATURE"
        for w in (self._lbl_hole_pl_feat, self._hole_plane_feat):
            w.setVisible(is_pf)
        for w in (self._lbl_cs_d, self._hole_cs_diam, self._lbl_cs_a, self._hole_cs_ang):
            w.setVisible(is_cs)
        for w in (self._lbl_cb_d, self._hole_cb_diam, self._lbl_cb_h, self._hole_cb_depth):
            w.setVisible(is_cb)
        self._hole_depth.setEnabled(not self._hole_through.isChecked())
        self._populating = False
        self._show_page("hole", "Edit Hole" if feature else "Hole", "hole")
        self._emit_hole_preview()

    def set_hole_face(self, face_ref: FaceReference | None) -> None:
        self._selected_face = face_ref
        if face_ref is not None:
            self._populating = True
            self._hole_plane_kind.setCurrentText("FACE")
            self._populating = False
        self._update_hole_place_label()
        if self._current_mode == "hole":
            self._emit_hole_preview()

    def _update_hole_place_label(self) -> None:
        if self._selected_face is not None:
            self._hole_place_lbl.setText(
                f"Planar Face #{self._selected_face.face_index} (Area {self._selected_face.area:.0f} mm²)"
            )
        else:
            self._hole_place_lbl.setText("Click a planar face in 3D view or pick XY/XZ/YZ")

    def open_shell(
        self,
        selected_faces: list[FaceReference],
        feature: ShellFeature | None = None,
    ) -> None:
        self._populating = True
        self._editing_feature_id = None if feature is None else feature.id
        self._selected_faces = list(feature.open_faces) if feature is not None else list(selected_faces)
        if feature is not None:
            self._shell_thick.setText(str(feature.thickness))
            self._shell_dir.setCurrentText(feature.direction)
        else:
            self._shell_thick.setText("2.5")
            self._shell_dir.setCurrentText("inward")
        self._refresh_shell_face_list()
        self._populating = False
        self._show_page("shell", "Edit Shell" if feature else "Shell", "shell")
        self._emit_shell_preview()

    def refresh_shell_faces(self, faces: list[FaceReference]) -> None:
        self._selected_faces = list(faces)
        self._refresh_shell_face_list()
        if self._current_mode == "shell":
            self._emit_shell_preview()

    def _refresh_shell_face_list(self) -> None:
        self._shell_face_list.clear()
        for f in self._selected_faces:
            self._shell_face_list.addItem(f"Face #{f.face_index} ({f.area:.0f} mm²)")

    def open_sweep(
        self,
        doc: CadDocument,
        selected_edges: list[EdgeReference],
        feature: SweepFeature | None = None,
        has_existing_solid: bool = False,
    ) -> None:
        self._populating = True
        self._editing_feature_id = None if feature is None else feature.id
        self._selected_edges = list(feature.path_edges) if feature is not None else list(selected_edges)
        self._populate_sketch_combo(
            self._sw_prof, doc, None if feature is None else feature.profile_sketch_id
        )
        self._populate_sketch_combo(
            self._sw_path_sk, doc, None if feature is None else feature.path_sketch_id
        )
        if feature is not None:
            self._sw_src.setCurrentText(feature.path_source)
            self._sw_trans.setCurrentText(feature.transition)
            self._sw_op.setCurrentText(feature.operation)
        else:
            self._sw_src.setCurrentText("sketch")
            self._sw_trans.setCurrentText("round")
            self._sw_op.setCurrentText("join" if has_existing_solid else "new_body")
            if self._sw_prof.count() >= 2 and self._sw_path_sk.count() >= 2:
                self._sw_prof.setCurrentIndex(max(0, self._sw_prof.count() - 2))
                self._sw_path_sk.setCurrentIndex(self._sw_path_sk.count() - 1)
        is_sk = self._sw_src.currentText() == "sketch"
        self._lbl_sw_psk.setVisible(is_sk)
        self._sw_path_sk.setVisible(is_sk)
        self._lbl_sw_ped.setVisible(not is_sk)
        self._sw_edges_lbl.setVisible(not is_sk)
        self._sw_edges_lbl.setText(
            f"{len(self._selected_edges)} edge(s) selected"
            if self._selected_edges
            else "Select path edge(s) in 3D view"
        )
        self._populating = False
        self._show_page("sweep", "Edit Sweep" if feature else "Sweep", "sweep")
        self._emit_sweep_preview()

    def open_loft(
        self,
        doc: CadDocument,
        feature: LoftFeature | None = None,
        has_existing_solid: bool = False,
    ) -> None:
        self._populating = True
        self._editing_feature_id = None if feature is None else feature.id
        self._loft_list.clear()
        sketches = [f for f in doc.features if isinstance(f, SketchFeature)]
        chosen_ids = list(feature.sketch_ids) if feature is not None else [s.id for s in sketches[-2:]]
        for sk in sketches:
            item = QListWidgetItem(f"{sk.name} ({sk.plane_kind})")
            item.setData(Qt.ItemDataRole.UserRole, sk.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if sk.id in chosen_ids else Qt.CheckState.Unchecked
            )
            self._loft_list.addItem(item)
        if feature is not None:
            self._loft_ruled.setChecked(feature.ruled)
            self._loft_op.setCurrentText(feature.operation)
        else:
            self._loft_ruled.setChecked(False)
            self._loft_op.setCurrentText("join" if has_existing_solid else "new_body")
        self._populating = False
        self._show_page("loft", "Edit Loft" if feature else "Loft", "loft")
        self._emit_loft_preview()

    def open_pattern(
        self,
        doc: CadDocument,
        default_type: str = "rectangular",
        feature: PatternFeature | None = None,
    ) -> None:
        self._populating = True
        self._editing_feature_id = None if feature is None else feature.id
        self._pat_target_feat.clear()
        for f in doc.features:
            if f.feature_type in ("extrude", "revolve", "hole", "sweep", "loft"):
                self._pat_target_feat.addItem(f.name, f.id)
        if self._pat_target_feat.count() > 0:
            self._pat_target_feat.setCurrentIndex(self._pat_target_feat.count() - 1)

        if feature is not None:
            self._pat_type.setCurrentText(feature.pattern_type)
            self._pat_target_mode.setCurrentText(feature.target_mode)
            if feature.target_feature_id:
                idx = self._pat_target_feat.findData(feature.target_feature_id)
                if idx >= 0:
                    self._pat_target_feat.setCurrentIndex(idx)
            self._pat_d1.setCurrentText(feature.dir1_axis)
            self._pat_c1.setText(str(feature.count1))
            self._pat_s1.setText(str(feature.spacing1))
            self._pat_d2.setCurrentText(feature.dir2_axis)
            self._pat_c2.setText(str(feature.count2))
            self._pat_s2.setText(str(feature.spacing2))
            self._pat_axis.setCurrentText(feature.axis)
            self._pat_cnt.setText(str(feature.count))
            self._pat_ang.setText(str(feature.total_angle))
            self._pat_cx.setText(str(feature.center[0]))
            self._pat_cy.setText(str(feature.center[1]))
            self._pat_cz.setText(str(feature.center[2]))
        else:
            self._pat_type.setCurrentText(default_type)
            self._pat_target_mode.setCurrentText("auto")
            self._pat_d1.setCurrentText("X")
            self._pat_c1.setText("3")
            self._pat_s1.setText("25")
            self._pat_d2.setCurrentText("Y")
            self._pat_c2.setText("1")
            self._pat_s2.setText("25")
            self._pat_axis.setCurrentText("Z")
            self._pat_cnt.setText("4")
            self._pat_ang.setText("360")
            self._pat_cx.setText("0")
            self._pat_cy.setText("0")
            self._pat_cz.setText("0")

        is_rect = self._pat_type.currentText() == "rectangular"
        is_feat = self._pat_target_mode.currentText() == "feature"
        self._lbl_pat_tf.setVisible(is_feat)
        self._pat_target_feat.setVisible(is_feat)
        for lbl, w in self._pat_rect_widgets:
            lbl.setVisible(is_rect)
            w.setVisible(is_rect)
        for lbl, w in self._pat_circ_widgets:
            lbl.setVisible(not is_rect)
            w.setVisible(not is_rect)
        self._populating = False
        self._show_page("pattern", "Edit Pattern" if feature else "Pattern", "pattern")
        self._emit_pattern_preview()

    def open_mirror(
        self,
        doc: CadDocument,
        selected_face: FaceReference | None = None,
        feature: MirrorFeature | None = None,
    ) -> None:
        self._populating = True
        self._editing_feature_id = None if feature is None else feature.id
        self._selected_face = feature.face_ref if feature is not None else selected_face
        self._mir_target_feat.clear()
        for f in doc.features:
            if f.feature_type in ("extrude", "revolve", "hole", "sweep", "loft"):
                self._mir_target_feat.addItem(f.name, f.id)
        if self._mir_target_feat.count() > 0:
            self._mir_target_feat.setCurrentIndex(self._mir_target_feat.count() - 1)
        self._populate_plane_feature_combo(
            self._mir_plane_feat, doc, None if feature is None else feature.plane_feature_id
        )

        if feature is not None:
            self._mir_target_mode.setCurrentText(feature.target_mode)
            if feature.target_feature_id:
                idx = self._mir_target_feat.findData(feature.target_feature_id)
                if idx >= 0:
                    self._mir_target_feat.setCurrentIndex(idx)
            self._mir_plane.setCurrentText(feature.mirror_plane)
            self._mir_keep.setChecked(feature.keep_original)
        else:
            self._mir_target_mode.setCurrentText("body")
            self._mir_plane.setCurrentText("YZ")
            self._mir_keep.setChecked(True)

        is_feat = self._mir_target_mode.currentText() == "feature"
        is_pf = self._mir_plane.currentText() == "PLANE_FEATURE"
        self._lbl_mir_tf.setVisible(is_feat)
        self._mir_target_feat.setVisible(is_feat)
        self._lbl_mir_pf.setVisible(is_pf)
        self._mir_plane_feat.setVisible(is_pf)
        self._populating = False
        self._show_page("mirror", "Edit Mirror" if feature else "Mirror", "mirror")
        self._emit_mirror_preview()

    def open_offset_plane(
        self,
        doc: CadDocument,
        default_base: str = "XY",
        selected_face: FaceReference | None = None,
        feature: OffsetPlaneFeature | None = None,
    ) -> None:
        self._populating = True
        self._editing_feature_id = None if feature is None else feature.id
        self._selected_face = feature.face_ref if feature is not None else selected_face
        self._populate_plane_feature_combo(
            self._op_base_feat, doc, None if feature is None else feature.base_plane_id
        )
        if feature is not None:
            self._op_base.setCurrentText(feature.base_plane)
            self._op_offset.setText(str(feature.offset))
        else:
            if selected_face is not None and default_base == "FACE":
                self._op_base.setCurrentText("FACE")
            else:
                self._op_base.setCurrentText(default_base or "XY")
            self._op_offset.setText("20")
        self._op_face_lbl.setText(
            f"Face #{self._selected_face.face_index}" if self._selected_face else "No face selected"
        )
        kind = self._op_base.currentText()
        self._lbl_op_bf.setVisible(kind == "PLANE_FEATURE")
        self._op_base_feat.setVisible(kind == "PLANE_FEATURE")
        self._lbl_op_fl.setVisible(kind == "FACE")
        self._op_face_lbl.setVisible(kind == "FACE")
        self._populating = False
        self._show_page(
            "offset_plane", "Edit Offset Plane" if feature else "Offset Plane", "offset_plane"
        )

    def open_edge_operation(
        self,
        kind: str,
        selected_edges: list[EdgeReference],
        feature: FilletFeature | ChamferFeature | None = None,
    ) -> None:
        self._populating = True
        self._edge_op_kind = kind
        self._editing_feature_id = None if feature is None else feature.id
        self._selected_edges = list(selected_edges)
        self._edge_val_lbl.setText("Radius:" if kind == "fillet" else "Distance:")
        if isinstance(feature, FilletFeature):
            self._edge_mode.setCurrentText(feature.mode)
            self._edge_val.setText(str(feature.radius))
        elif isinstance(feature, ChamferFeature):
            self._edge_mode.setCurrentText(feature.mode)
            self._edge_val.setText(str(feature.distance))
        else:
            self._edge_mode.setCurrentText("edges")
            self._edge_val.setText("2" if kind == "fillet" else "1.5")
        self.refresh_edge_selection(self._selected_edges)
        self._populating = False
        title = f"Edit {kind.capitalize()}" if feature else kind.capitalize()
        self._show_page("edge_op", title, kind)
        self._emit_edge_preview()

    def refresh_edge_selection(self, selected_edges: list[EdgeReference]) -> None:
        self._selected_edges = list(selected_edges)
        self._edge_list.clear()
        for edge in selected_edges:
            self._edge_list.addItem(f"Edge #{edge.edge_index} (L={edge.length:.2f} mm)")
        if self._current_mode == "sweep":
            self._sw_edges_lbl.setText(
                f"{len(selected_edges)} edge(s) selected"
                if selected_edges
                else "Select path edge(s) in 3D view"
            )
            self._emit_sweep_preview()
        elif self._current_mode == "edge_op":
            self._emit_edge_preview()

    def open_measure(
        self,
        sel_a_label: str = "—",
        sel_b_label: str = "—",
        result: MeasureResult | None = None,
    ) -> None:
        self.update_measure(sel_a_label, sel_b_label, result)
        self._show_page("measure", "Inspect / Measure", "measure")

    def update_measure(
        self,
        sel_a_label: str,
        sel_b_label: str,
        result: MeasureResult | None,
    ) -> None:
        self._meas_sel_a.setText(sel_a_label or "—")
        self._meas_sel_b.setText(sel_b_label or "—")
        if result is None or result.kind == "none":
            self._meas_primary.setText("Select 1 or 2 entities")
            self._meas_angle.setText("—")
            self._meas_extra.setText("")
            return
        self._meas_primary.setText(result.summary)
        self._meas_angle.setText(f"{result.angle_deg:.2f}°" if result.angle_deg is not None else "—")
        parts: list[str] = []
        if result.distance is not None:
            parts.append(f"Min Distance: {result.distance:.3f} mm")
        if result.area is not None:
            parts.append(f"Area: {result.area:.2f} mm²")
        if result.length is not None:
            parts.append(f"Length: {result.length:.2f} mm")
        if result.diameter is not None:
            parts.append(f"Diameter: Ø {result.diameter:.2f} mm")
        self._meas_extra.setText("\n".join(parts))

    def open_appearance(self, current_material_id: str) -> None:
        for mid, btn in self._mat_buttons.items():
            btn.setChecked(mid == current_material_id)
        self._show_page("appearance", "Physical Material", "appearance")

    def open_sketch_palette(self, feature: SketchFeature, select_idx: int | None = None) -> None:
        self._populating = True
        self._current_sketch = feature
        if feature.plane_kind == "FACE" and feature.face_ref:
            plane_txt = f"Face #{feature.face_ref.face_index}"
        elif feature.plane_kind == "PLANE_FEATURE" and feature.plane_feature_id:
            plane_txt = "Offset Plane"
        else:
            plane_txt = feature.plane_kind
        self._sk_plane_lbl.setText(plane_txt)
        self._sk_offset_edit.setText(str(feature.offset))
        self._refresh_sk_entities(feature, select_idx)
        self._populating = False
        self._show_page("sketch_palette", f"Sketch Palette: {feature.name}", "sketch")

    def select_sketch_entity_row(self, idx: int) -> None:
        if 0 <= idx < self._sk_ent_list.count():
            self._sk_ent_list.setCurrentRow(idx)

    # ------------------------------------------------------------------ Sketch Entity Helpers

    def _refresh_sk_entities(self, feature: SketchFeature, select_idx: int | None) -> None:
        self._sk_ent_list.clear()
        for idx, ent in enumerate(feature.entities):
            self._sk_ent_list.addItem(self._format_entity_label(idx, ent))
        if select_idx is not None and 0 <= select_idx < len(feature.entities):
            self._sk_ent_list.setCurrentRow(select_idx)
        elif feature.entities:
            self._sk_ent_list.setCurrentRow(len(feature.entities) - 1)
        else:
            self._on_sk_entity_row_changed(-1)

    def _format_entity_label(self, idx: int, ent: SketchEntity) -> str:
        tag = f" [{ent.role}]" if ent.role != "auto" else ""
        if isinstance(ent, RectEntity):
            return f"{idx + 1}. Rect {ent.width}×{ent.height} @ ({ent.cx},{ent.cy}){tag}"
        if isinstance(ent, CircleEntity):
            return f"{idx + 1}. Circle R={ent.radius} @ ({ent.cx},{ent.cy}){tag}"
        if isinstance(ent, SlotEntity):
            return f"{idx + 1}. Slot {ent.length}×{ent.width} @ ({ent.cx},{ent.cy}){tag}"
        if isinstance(ent, RegularPolygonEntity):
            return f"{idx + 1}. {ent.sides}-Gon R={ent.radius}{tag}"
        if isinstance(ent, LineSegmentEntity):
            return f"{idx + 1}. Line ({ent.x1},{ent.y1})→({ent.x2},{ent.y2}){tag}"
        if isinstance(ent, PolygonEntity):
            return f"{idx + 1}. Poly ({len(ent.points)} pts){tag}"
        return f"{idx + 1}. Entity"

    def _on_sk_entity_row_changed(self, row: int) -> None:
        self._selected_entity_idx = row if row >= 0 else None
        if (
            self._current_sketch is None
            or row < 0
            or row >= len(self._current_sketch.entities)
        ):
            self._sk_ent_form.setVisible(False)
            self._sk_ent_form.setEnabled(False)
            self._btn_sk_upd.setEnabled(False)
            self._btn_sk_del.setEnabled(False)
            if self._current_mode == "sketch_palette":
                self.reposition_in_parent()
            return

        ent = self._current_sketch.entities[row]
        self._sk_ent_form.setVisible(True)
        self._sk_ent_form.setEnabled(True)
        self._btn_sk_upd.setEnabled(True)
        self._btn_sk_del.setEnabled(True)
        self._sk_role.setCurrentText(ent.role)

        is_rect = isinstance(ent, RectEntity)
        is_circ = isinstance(ent, CircleEntity)
        is_slot = isinstance(ent, SlotEntity)
        is_ngon = isinstance(ent, RegularPolygonEntity)
        is_line = isinstance(ent, LineSegmentEntity)
        is_poly = isinstance(ent, PolygonEntity)

        self._sk_lbl_cx.setVisible(not is_poly)
        self._sk_cx.setVisible(not is_poly)
        self._sk_lbl_cy.setVisible(not is_poly)
        self._sk_cy.setVisible(not is_poly)
        self._sk_lbl_p1.setVisible(not is_poly)
        self._sk_p1.setVisible(not is_poly)
        self._sk_lbl_p2.setVisible(is_rect or is_slot or is_ngon or is_line or is_poly)
        self._sk_p2.setVisible(is_rect or is_slot or is_ngon or is_line or is_poly)
        self._sk_lbl_p3.setVisible(is_slot)
        self._sk_p3.setVisible(is_slot)
        self._sk_lbl_sides.setVisible(is_ngon)
        self._sk_sides.setVisible(is_ngon)

        if is_rect:
            self._sk_lbl_cx.setText("Center X:")
            self._sk_lbl_cy.setText("Center Y:")
            self._sk_cx.setText(str(ent.cx))
            self._sk_cy.setText(str(ent.cy))
            self._sk_lbl_p1.setText("Width:")
            self._sk_p1.setText(str(ent.width))
            self._sk_lbl_p2.setText("Height:")
            self._sk_p2.setText(str(ent.height))
        elif is_circ:
            self._sk_lbl_cx.setText("Center X:")
            self._sk_lbl_cy.setText("Center Y:")
            self._sk_cx.setText(str(ent.cx))
            self._sk_cy.setText(str(ent.cy))
            self._sk_lbl_p1.setText("Radius:")
            self._sk_p1.setText(str(ent.radius))
        elif is_slot:
            self._sk_lbl_cx.setText("Center X:")
            self._sk_lbl_cy.setText("Center Y:")
            self._sk_cx.setText(str(ent.cx))
            self._sk_cy.setText(str(ent.cy))
            self._sk_lbl_p1.setText("Length:")
            self._sk_p1.setText(str(ent.length))
            self._sk_lbl_p2.setText("Width:")
            self._sk_p2.setText(str(ent.width))
            self._sk_lbl_p3.setText("Angle (°):")
            self._sk_p3.setText(str(ent.angle_deg))
        elif is_ngon:
            self._sk_lbl_cx.setText("Center X:")
            self._sk_lbl_cy.setText("Center Y:")
            self._sk_cx.setText(str(ent.cx))
            self._sk_cy.setText(str(ent.cy))
            self._sk_lbl_p1.setText("Radius:")
            self._sk_p1.setText(str(ent.radius))
            self._sk_lbl_p2.setText("Rot (°):")
            self._sk_p2.setText(str(ent.rotation_deg))
            self._sk_sides.setValue(ent.sides)
        elif is_line:
            self._sk_lbl_cx.setText("X1:")
            self._sk_lbl_cy.setText("Y1:")
            self._sk_cx.setText(str(ent.x1))
            self._sk_cy.setText(str(ent.y1))
            self._sk_lbl_p1.setText("X2:")
            self._sk_p1.setText(str(ent.x2))
            self._sk_lbl_p2.setText("Y2:")
            self._sk_p2.setText(str(ent.y2))
        elif is_poly:
            self._sk_lbl_p2.setText("Corner R:")
            self._sk_p2.setText(str(ent.fillet_radius))

    def _apply_sk_entity_edits(self) -> None:
        if (
            self._current_sketch is None
            or self._selected_entity_idx is None
            or self._selected_entity_idx >= len(self._current_sketch.entities)
        ):
            return
        idx = self._selected_entity_idx
        ent = self._current_sketch.entities[idx]
        role = self._sk_role.currentText()
        if isinstance(ent, RectEntity):
            updated = RectEntity(
                id=ent.id,
                cx=self._sk_cx.text().strip() or "0",
                cy=self._sk_cy.text().strip() or "0",
                width=self._sk_p1.text().strip() or "10",
                height=self._sk_p2.text().strip() or "10",
                role=role,  # type: ignore[arg-type]
            )
        elif isinstance(ent, CircleEntity):
            updated = CircleEntity(
                id=ent.id,
                cx=self._sk_cx.text().strip() or "0",
                cy=self._sk_cy.text().strip() or "0",
                radius=self._sk_p1.text().strip() or "5",
                role=role,  # type: ignore[arg-type]
            )
        elif isinstance(ent, SlotEntity):
            updated = SlotEntity(
                id=ent.id,
                cx=self._sk_cx.text().strip() or "0",
                cy=self._sk_cy.text().strip() or "0",
                length=self._sk_p1.text().strip() or "30",
                width=self._sk_p2.text().strip() or "10",
                angle_deg=self._sk_p3.text().strip() or "0",
                slot_mode=ent.slot_mode,
                role=role,  # type: ignore[arg-type]
            )
        elif isinstance(ent, RegularPolygonEntity):
            updated = RegularPolygonEntity(
                id=ent.id,
                cx=self._sk_cx.text().strip() or "0",
                cy=self._sk_cy.text().strip() or "0",
                radius=self._sk_p1.text().strip() or "10",
                sides=self._sk_sides.value(),
                rotation_deg=self._sk_p2.text().strip() or "0",
                role=role,  # type: ignore[arg-type]
            )
        elif isinstance(ent, LineSegmentEntity):
            updated = LineSegmentEntity(
                id=ent.id,
                x1=self._sk_cx.text().strip() or "0",
                y1=self._sk_cy.text().strip() or "0",
                x2=self._sk_p1.text().strip() or "20",
                y2=self._sk_p2.text().strip() or "0",
                role=role,  # type: ignore[arg-type]
            )
        elif isinstance(ent, PolygonEntity):
            updated = PolygonEntity(
                id=ent.id,
                points=list(ent.points),
                closed=ent.closed,
                fillet_radius=self._sk_p2.text().strip() or "0",
                role=role,  # type: ignore[arg-type]
            )
        else:
            return
        self.sketch_entity_updated.emit(idx, updated)

    def _delete_sk_entity(self) -> None:
        if self._selected_entity_idx is not None:
            self.sketch_entity_deleted.emit(self._selected_entity_idx)

    # ------------------------------------------------------------------ Payloads & Previews

    def _extrude_payload(self) -> dict[str, object] | None:
        sid = self._ex_sketch.currentData()
        if not sid:
            return None
        return {
            "sketch_id": str(sid),
            "operation": self._ex_op.currentText(),
            "direction": self._ex_dir.currentText(),
            "extent": self._ex_extent.currentText(),
            "distance": self._ex_dist.text().strip() or "20",
            "taper_deg": self._ex_taper.text().strip() or "0",
        }

    def _emit_extrude_preview(self) -> None:
        payload = self._extrude_payload()
        if payload is not None:
            self._emit_preview("extrude", payload)

    def _submit_extrude(self) -> None:
        payload = self._extrude_payload()
        if payload is not None:
            self.extrude_applied.emit(self._editing_feature_id, payload)

    def _revolve_payload(self) -> dict[str, object] | None:
        sid = self._rev_sketch.currentData()
        if not sid:
            return None
        return {
            "sketch_id": str(sid),
            "axis": self._rev_axis.currentText(),
            "angle_deg": self._rev_angle.text().strip() or "360",
            "operation": self._rev_op.currentText(),
        }

    def _emit_revolve_preview(self) -> None:
        payload = self._revolve_payload()
        if payload is not None:
            self._emit_preview("revolve", payload)

    def _submit_revolve(self) -> None:
        payload = self._revolve_payload()
        if payload is not None:
            self.revolve_applied.emit(self._editing_feature_id, payload)

    def _hole_payload(self) -> dict[str, object]:
        pkind = self._hole_plane_kind.currentText()
        pf_id = self._hole_plane_feat.currentData() if pkind == "PLANE_FEATURE" else None
        return {
            "plane_kind": pkind,
            "face_ref": None if self._selected_face is None else self._selected_face.to_dict(),
            "plane_feature_id": str(pf_id) if pf_id else None,
            "x": self._hole_x.text().strip() or "0",
            "y": self._hole_y.text().strip() or "0",
            "hole_type": self._hole_type.currentText(),
            "diameter": self._hole_diam.text().strip() or "8",
            "depth": self._hole_depth.text().strip() or "15",
            "through_all": self._hole_through.isChecked(),
            "csink_diameter": self._hole_cs_diam.text().strip() or "14",
            "csink_angle": self._hole_cs_ang.text().strip() or "82",
            "cbore_diameter": self._hole_cb_diam.text().strip() or "14",
            "cbore_depth": self._hole_cb_depth.text().strip() or "4",
            "operation": "cut",
        }

    def _emit_hole_preview(self) -> None:
        self._emit_preview("hole", self._hole_payload())

    def _submit_hole(self) -> None:
        self.hole_applied.emit(self._editing_feature_id, self._hole_payload())

    def _shell_payload(self) -> dict[str, object]:
        return {
            "open_faces": [f.to_dict() for f in self._selected_faces],
            "thickness": self._shell_thick.text().strip() or "2.5",
            "direction": self._shell_dir.currentText(),
        }

    def _emit_shell_preview(self) -> None:
        self._emit_preview("shell", self._shell_payload())

    def _submit_shell(self) -> None:
        self.shell_applied.emit(self._editing_feature_id, self._shell_payload())

    def _sweep_payload(self) -> dict[str, object] | None:
        psid = self._sw_prof.currentData()
        if not psid:
            return None
        path_sid = self._sw_path_sk.currentData()
        return {
            "profile_sketch_id": str(psid),
            "path_source": self._sw_src.currentText(),
            "path_sketch_id": str(path_sid) if path_sid else "",
            "path_edges": [e.to_dict() for e in self._selected_edges],
            "transition": self._sw_trans.currentText(),
            "operation": self._sw_op.currentText(),
        }

    def _emit_sweep_preview(self) -> None:
        payload = self._sweep_payload()
        if payload is not None:
            self._emit_preview("sweep", payload)

    def _submit_sweep(self) -> None:
        payload = self._sweep_payload()
        if payload is not None:
            self.sweep_applied.emit(self._editing_feature_id, payload)

    def _loft_payload(self) -> dict[str, object]:
        sids = []
        for i in range(self._loft_list.count()):
            item = self._loft_list.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                sids.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return {
            "sketch_ids": sids,
            "ruled": self._loft_ruled.isChecked(),
            "operation": self._loft_op.currentText(),
        }

    def _emit_loft_preview(self) -> None:
        payload = self._loft_payload()
        if len(payload["sketch_ids"]) >= 2:  # type: ignore[arg-type]
            self._emit_preview("loft", payload)

    def _submit_loft(self) -> None:
        self.loft_applied.emit(self._editing_feature_id, self._loft_payload())

    def _pattern_payload(self) -> dict[str, object]:
        tmode = self._pat_target_mode.currentText()
        tfid = self._pat_target_feat.currentData() if tmode == "feature" else None
        return {
            "pattern_type": self._pat_type.currentText(),
            "target_mode": tmode,
            "target_feature_id": str(tfid) if tfid else None,
            "dir1_axis": self._pat_d1.currentText(),
            "count1": self._pat_c1.text().strip() or "3",
            "spacing1": self._pat_s1.text().strip() or "25",
            "dir2_axis": self._pat_d2.currentText(),
            "count2": self._pat_c2.text().strip() or "1",
            "spacing2": self._pat_s2.text().strip() or "25",
            "axis": self._pat_axis.currentText(),
            "count": self._pat_cnt.text().strip() or "4",
            "total_angle": self._pat_ang.text().strip() or "360",
            "center": [
                self._pat_cx.text().strip() or "0",
                self._pat_cy.text().strip() or "0",
                self._pat_cz.text().strip() or "0",
            ],
            "operation": "join",
        }

    def _emit_pattern_preview(self) -> None:
        self._emit_preview("pattern", self._pattern_payload())

    def _submit_pattern(self) -> None:
        self.pattern_applied.emit(self._editing_feature_id, self._pattern_payload())

    def _mirror_payload(self) -> dict[str, object]:
        tmode = self._mir_target_mode.currentText()
        tfid = self._mir_target_feat.currentData() if tmode == "feature" else None
        mp = self._mir_plane.currentText()
        pf_id = self._mir_plane_feat.currentData() if mp == "PLANE_FEATURE" else None
        return {
            "mirror_plane": mp,
            "face_ref": None if self._selected_face is None else self._selected_face.to_dict(),
            "plane_feature_id": str(pf_id) if pf_id else None,
            "keep_original": self._mir_keep.isChecked(),
            "target_mode": tmode,
            "target_feature_id": str(tfid) if tfid else None,
            "operation": "join",
        }

    def _emit_mirror_preview(self) -> None:
        self._emit_preview("mirror", self._mirror_payload())

    def _submit_mirror(self) -> None:
        self.mirror_applied.emit(self._editing_feature_id, self._mirror_payload())

    def _submit_offset_plane(self) -> None:
        base = self._op_base.currentText()
        bf_id = self._op_base_feat.currentData() if base == "PLANE_FEATURE" else None
        self.offset_plane_applied.emit(
            self._editing_feature_id,
            {
                "base_plane": base,
                "face_ref": None if self._selected_face is None else self._selected_face.to_dict(),
                "base_plane_id": str(bf_id) if bf_id else None,
                "offset": self._op_offset.text().strip() or "20",
            },
        )

    def _edge_op_payload(self) -> dict[str, object]:
        val = self._edge_val.text().strip() or ("2" if self._edge_op_kind == "fillet" else "1.5")
        key = "radius" if self._edge_op_kind == "fillet" else "distance"
        return {
            "mode": self._edge_mode.currentText(),
            "edges": [e.to_dict() for e in self._selected_edges],
            key: val,
            "value": val,
        }

    def _emit_edge_preview(self) -> None:
        self._emit_preview(self._edge_op_kind, self._edge_op_payload())

    def _submit_edge_op(self) -> None:
        self.edge_op_applied.emit(
            self._edge_op_kind, self._editing_feature_id, self._edge_op_payload()
        )
