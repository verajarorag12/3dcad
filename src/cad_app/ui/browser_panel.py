"""Left Browser tree panel mirroring Fusion 360's Document / Settings / Origin / Construction / Bodies / Sketches tree."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cad_app.kernel import EvaluationResult
from cad_app.model import (
    CadDocument,
    OffsetPlaneFeature,
    SketchFeature,
    get_appearance,
)
from cad_app.ui.icons import get_icon
from cad_app.ui.theme import ThemeMode, get_tokens


class BrowserPanel(QWidget):
    """Collapsible hierarchical browser tree matching Autodesk Fusion 360."""

    sketch_edit_requested = Signal(str)  # feature_id
    sketch_on_origin_requested = Signal(str)  # "XY" | "XZ" | "YZ"
    sketch_on_plane_feature_requested = Signal(str)  # offset_plane feature_id
    offset_plane_requested = Signal(str)  # base plane kind or ""
    feature_edit_requested = Signal(str)  # feature_id
    feature_delete_requested = Signal(str)  # feature_id
    sketch_visibility_toggled = Signal(str)  # feature_id
    plane_visibility_toggled = Signal(str)  # feature_id
    visibility_changed = Signal(bool, bool, bool)  # body, sketches, origin
    construction_visibility_changed = Signal(bool)
    feature_selected = Signal(str)  # feature_id
    appearance_requested = Signal()
    parameters_requested = Signal()
    extrude_sketch_requested = Signal(str)  # sketch_id
    collapse_toggled = Signal(bool)  # True = collapsed
    named_view_requested = Signal(str)  # "TOP" | "FRONT" | "RIGHT" | "HOME"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("floatingBrowser")
        self.setMinimumWidth(210)
        self.setMaximumWidth(258)

        self._theme_mode: ThemeMode = "light"
        self._collapsed = False
        self._body_visible = True
        self._sketches_visible = True
        self._origin_visible = False
        self._construction_visible = True
        self._last_doc: CadDocument | None = None
        self._last_result: EvaluationResult | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Floating card header strip matching Autodesk Fusion ("<<  BROWSER")
        header_bar = QWidget()
        header_layout = QHBoxLayout(header_bar)
        header_layout.setContentsMargins(6, 4, 6, 4)
        header_layout.setSpacing(6)

        self._btn_collapse = QToolButton()
        self._btn_collapse.setObjectName("quickAccessBtn")
        self._btn_collapse.setText("«")
        self._btn_collapse.setToolTip("Collapse / Expand Browser")
        self._btn_collapse.setFixedSize(22, 22)
        self._btn_collapse.clicked.connect(self._toggle_collapse)
        header_layout.addWidget(self._btn_collapse)

        self._header = QLabel("BROWSER")
        self._header.setObjectName("panelHeader")
        header_layout.addWidget(self._header, 1)

        self._header_bar = header_bar
        layout.addWidget(header_bar)

        self._tree = QTreeWidget()
        self._tree.setColumnCount(2)
        self._tree.setHeaderHidden(True)
        self._tree.setIndentation(14)
        self._tree.setIconSize(QSize(16, 16))
        self._tree.setRootIsDecorated(True)
        self._tree.setUniformRowHeights(True)
        header = self._tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self._tree.setColumnWidth(1, 26)
        self._tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        self._tree.itemClicked.connect(self._on_item_clicked)
        self._tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self._tree.customContextMenuRequested.connect(self._open_context_menu)
        layout.addWidget(self._tree, 1)

        self._apply_chrome_style()

    def _apply_chrome_style(self) -> None:
        t = get_tokens(self._theme_mode)
        self.setStyleSheet(
            f"QWidget#floatingBrowser {{ background-color: {t['browser_bg']};"
            f" border: 1px solid {t['border']}; border-radius: 7px; }}"
        )
        self._header_bar.setStyleSheet(
            f"background-color: transparent; border-bottom: 1px solid {t['divider']};"
        )
        self._header.setStyleSheet(
            f"border: none; background: transparent; color: {t['text_secondary']};"
            " font-size: 10.5px; font-weight: 700; letter-spacing: 0.7px;"
        )
        self._tree.setStyleSheet(
            "QTreeWidget { background-color: transparent; border: none; padding: 3px 4px; }"
            "QTreeWidget::viewport { background-color: transparent; }"
        )

    def set_theme(self, mode: ThemeMode) -> None:
        self._theme_mode = mode
        self._apply_chrome_style()
        if self._last_doc is not None and self._last_result is not None:
            self.refresh(self._last_doc, self._last_result)

    def _toggle_collapse(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = collapsed
        self._tree.setVisible(not collapsed)
        self._header.setVisible(not collapsed)
        if collapsed:
            self._btn_collapse.setText("»")
            self.setMinimumWidth(34)
            self.setMaximumWidth(34)
        else:
            self._btn_collapse.setText("«")
            self.setMinimumWidth(210)
            self.setMaximumWidth(258)
        self.collapse_toggled.emit(collapsed)

    def is_collapsed(self) -> bool:
        return self._collapsed

    def _eye_icon(self, visible: bool):
        return get_icon("eye_on" if visible else "eye_off", color_mode=self._theme_mode, size=16)

    def _cmd_icon(self, name: str):
        return get_icon(name, color_mode=self._theme_mode, size=16)

    def refresh(self, doc: CadDocument, result: EvaluationResult) -> None:
        self._last_doc = doc
        self._last_result = result
        self._tree.clear()

        doc_item = QTreeWidgetItem([doc.name, ""])
        doc_item.setIcon(0, self._cmd_icon("body"))
        doc_item.setData(0, Qt.ItemDataRole.UserRole, ("doc", doc.name))
        self._tree.addTopLevelItem(doc_item)

        # Document Settings
        app = get_appearance(doc.material_id)
        settings_root = QTreeWidgetItem(["Document Settings", ""])
        settings_root.setIcon(0, self._cmd_icon("parameters"))
        settings_root.setData(0, Qt.ItemDataRole.UserRole, ("settings", ""))
        doc_item.addChild(settings_root)

        units_item = QTreeWidgetItem([f"Units: {doc.units}, g", ""])
        units_item.setData(0, Qt.ItemDataRole.UserRole, ("parameters", ""))
        units_item.setToolTip(0, "Double-click to open Parameters (fx)")
        settings_root.addChild(units_item)

        mode_item = QTreeWidgetItem([doc.design_mode, ""])
        mode_item.setIcon(0, self._cmd_icon("body"))
        mode_item.setData(0, Qt.ItemDataRole.UserRole, ("settings", ""))
        settings_root.addChild(mode_item)

        mat_item = QTreeWidgetItem([f"Material: {app.name}", ""])
        mat_item.setIcon(0, self._cmd_icon("appearance"))
        mat_item.setData(0, Qt.ItemDataRole.UserRole, ("appearance", ""))
        mat_item.setToolTip(0, "Double-click to change physical appearance")
        settings_root.addChild(mat_item)

        # Named Views node (double-click to orient viewport)
        views_root = QTreeWidgetItem(["Named Views", ""])
        views_root.setIcon(0, self._cmd_icon("look_at"))
        views_root.setData(0, Qt.ItemDataRole.UserRole, ("views_root", ""))
        doc_item.addChild(views_root)
        for v_label, v_key in (("TOP", "TOP"), ("FRONT", "FRONT"), ("RIGHT", "RIGHT"), ("Home", "HOME")):
            v_item = QTreeWidgetItem([v_label, ""])
            v_item.setData(0, Qt.ItemDataRole.UserRole, ("named_view", v_key))
            v_item.setToolTip(0, f"Double-click to orient camera to {v_label}")
            views_root.addChild(v_item)

        # Origin node with eye icon + XY/XZ/YZ planes
        origin_root = QTreeWidgetItem(["Origin", ""])
        origin_root.setIcon(0, self._cmd_icon("origin"))
        origin_root.setIcon(1, self._eye_icon(self._origin_visible))
        origin_root.setData(0, Qt.ItemDataRole.UserRole, ("vis", "origin"))
        origin_root.setToolTip(1, "Toggle Origin planes visibility")
        doc_item.addChild(origin_root)

        for plane_name in ("XY", "XZ", "YZ"):
            p_item = QTreeWidgetItem([f"{plane_name} Plane", ""])
            p_item.setIcon(0, self._cmd_icon("plane"))
            p_item.setData(0, Qt.ItemDataRole.UserRole, ("origin_plane", plane_name))
            p_item.setToolTip(0, f"Double-click to sketch on {plane_name} Plane")
            origin_root.addChild(p_item)

        # Construction Planes node
        offset_planes = [f for f in doc.features if isinstance(f, OffsetPlaneFeature)]
        const_root = QTreeWidgetItem([f"Construction ({len(offset_planes)})", ""])
        const_root.setIcon(0, self._cmd_icon("offset_plane"))
        const_root.setIcon(1, self._eye_icon(self._construction_visible))
        const_root.setData(0, Qt.ItemDataRole.UserRole, ("vis", "construction"))
        doc_item.addChild(const_root)

        for pl in offset_planes:
            st = result.feature_statuses.get(pl.id, "ok")
            suffix = "" if st == "ok" else f" [{st}]"
            pl_item = QTreeWidgetItem([f"{pl.name}{suffix}", ""])
            pl_item.setIcon(0, self._cmd_icon("offset_plane"))
            pl_item.setIcon(1, self._eye_icon(pl.visible))
            pl_item.setData(0, Qt.ItemDataRole.UserRole, ("offset_plane", pl.id))
            pl_item.setToolTip(0, f"Offset: {pl.offset} — Double-click to edit, right-click to sketch")
            const_root.addChild(pl_item)

        # Bodies & Mesh Bodies node
        mesh_bodies = list(getattr(result.scene, "mesh_bodies", []) or [])
        total_bodies = result.body_count
        bodies_root = QTreeWidgetItem([f"Bodies ({total_bodies})", ""])
        bodies_root.setIcon(0, self._cmd_icon("body"))
        bodies_root.setIcon(1, self._eye_icon(self._body_visible))
        bodies_root.setData(0, Qt.ItemDataRole.UserRole, ("vis", "body"))
        doc_item.addChild(bodies_root)
        if result.scene.stats is not None and total_bodies > len(mesh_bodies):
            st = result.scene.stats
            body_item = QTreeWidgetItem([f"Body 1 ({st.volume:.0f} mm³)", ""])
            body_item.setIcon(0, self._cmd_icon("body"))
            body_item.setData(0, Qt.ItemDataRole.UserRole, ("body_item", "Body 1"))
            body_item.setToolTip(
                0,
                f"Material: {app.name} | Faces: {st.face_count} | Edges: {st.edge_count} | Area: {st.area:.1f} mm²",
            )
            bodies_root.addChild(body_item)
        for mb in mesh_bodies:
            mb_tris = int(getattr(mb, "triangle_count", 0))
            mb_label = getattr(mb, "name", "MeshBody")
            mb_item = QTreeWidgetItem([f"{mb_label} ({mb_tris:,} tris)", ""])
            mb_item.setIcon(0, self._cmd_icon("insert_mesh"))
            mb_item.setData(0, Qt.ItemDataRole.UserRole, ("body_item", mb_label))
            mb_item.setToolTip(0, f"Mesh Body: {mb_label} | Triangles: {mb_tris:,}")
            bodies_root.addChild(mb_item)

        # Sketches node
        sketches = [f for f in doc.features if isinstance(f, SketchFeature)]
        sketches_root = QTreeWidgetItem([f"Sketches ({len(sketches)})", ""])
        sketches_root.setIcon(0, self._cmd_icon("sketch"))
        sketches_root.setIcon(1, self._eye_icon(self._sketches_visible))
        sketches_root.setData(0, Qt.ItemDataRole.UserRole, ("vis", "sketches"))
        doc_item.addChild(sketches_root)

        for sk in sketches:
            status = result.feature_statuses.get(sk.id, "ok")
            suffix = "" if status == "ok" else f" [{status}]"
            sk_item = QTreeWidgetItem([f"{sk.name}{suffix}", ""])
            sk_item.setIcon(0, self._cmd_icon("sketch"))
            sk_item.setIcon(1, self._eye_icon(sk.visible))
            sk_item.setData(0, Qt.ItemDataRole.UserRole, ("sketch", sk.id))
            sk_item.setToolTip(0, f"Plane: {sk.plane_kind} — Double-click to edit sketch")
            sketches_root.addChild(sk_item)

        doc_item.setExpanded(True)
        origin_root.setExpanded(True)
        const_root.setExpanded(bool(offset_planes))
        bodies_root.setExpanded(True)
        sketches_root.setExpanded(True)
        settings_root.setExpanded(False)

    def _on_item_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(payload, tuple) or len(payload) != 2:
            return
        kind, value = payload
        if column == 1:
            if kind == "vis":
                if value == "body":
                    self._body_visible = not self._body_visible
                elif value == "sketches":
                    self._sketches_visible = not self._sketches_visible
                elif value == "origin":
                    self._origin_visible = not self._origin_visible
                elif value == "construction":
                    self._construction_visible = not self._construction_visible
                    self.construction_visibility_changed.emit(self._construction_visible)
                self.visibility_changed.emit(
                    self._body_visible, self._sketches_visible, self._origin_visible
                )
                if self._last_doc and self._last_result:
                    self.refresh(self._last_doc, self._last_result)
                return
            if kind == "sketch":
                self.sketch_visibility_toggled.emit(str(value))
                return
            if kind == "offset_plane":
                self.plane_visibility_toggled.emit(str(value))
                return

        if kind in ("sketch", "offset_plane"):
            self.feature_selected.emit(str(value))

    def _on_item_double_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        if column == 1:
            return
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(payload, tuple) or len(payload) != 2:
            return
        kind, value = payload
        if kind == "sketch":
            self.sketch_edit_requested.emit(str(value))
        elif kind == "origin_plane":
            self.sketch_on_origin_requested.emit(str(value))
        elif kind == "offset_plane":
            self.feature_edit_requested.emit(str(value))
        elif kind == "appearance":
            self.appearance_requested.emit()
        elif kind == "parameters":
            self.parameters_requested.emit()
        elif kind == "named_view":
            self.named_view_requested.emit(str(value))

    def _open_context_menu(self, pos) -> None:
        item = self._tree.itemAt(pos)
        if item is None:
            return
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(payload, tuple) or len(payload) != 2:
            return
        kind, value = payload
        menu = QMenu(self)

        if kind == "origin_plane":
            act_sk = menu.addAction(self._cmd_icon("sketch"), f"Create Sketch on {value}")
            act_pl = menu.addAction(self._cmd_icon("offset_plane"), f"Offset Plane from {value}...")
            chosen = menu.exec(self._tree.viewport().mapToGlobal(pos))
            if chosen == act_sk:
                self.sketch_on_origin_requested.emit(str(value))
            elif chosen == act_pl:
                self.offset_plane_requested.emit(str(value))
        elif kind == "offset_plane":
            fid = str(value)
            act_sk = menu.addAction(self._cmd_icon("sketch"), "Create Sketch on Plane")
            act_ed = menu.addAction(self._cmd_icon("offset_plane"), "Edit Offset Plane")
            act_vis = menu.addAction(self._cmd_icon("eye_on"), "Toggle Visibility")
            menu.addSeparator()
            act_del = menu.addAction(self._cmd_icon("delete"), "Delete Plane")
            chosen = menu.exec(self._tree.viewport().mapToGlobal(pos))
            if chosen == act_sk:
                self.sketch_on_plane_feature_requested.emit(fid)
            elif chosen == act_ed:
                self.feature_edit_requested.emit(fid)
            elif chosen == act_vis:
                self.plane_visibility_toggled.emit(fid)
            elif chosen == act_del:
                self.feature_delete_requested.emit(fid)
        elif kind == "sketch":
            fid = str(value)
            act_ed = menu.addAction(self._cmd_icon("sketch"), "Edit Sketch")
            act_ex = menu.addAction(self._cmd_icon("extrude"), "Extrude Sketch...")
            act_vis = menu.addAction(self._cmd_icon("eye_on"), "Toggle Visibility")
            menu.addSeparator()
            act_del = menu.addAction(self._cmd_icon("delete"), "Delete Sketch")
            chosen = menu.exec(self._tree.viewport().mapToGlobal(pos))
            if chosen == act_ed:
                self.sketch_edit_requested.emit(fid)
            elif chosen == act_ex:
                self.extrude_sketch_requested.emit(fid)
            elif chosen == act_vis:
                self.sketch_visibility_toggled.emit(fid)
            elif chosen == act_del:
                self.feature_delete_requested.emit(fid)
        elif kind in ("body_item", "appearance"):
            act_app = menu.addAction(self._cmd_icon("appearance"), "Physical Material / Appearance...")
            act_fx = menu.addAction(self._cmd_icon("parameters"), "Parameters (fx)...")
            chosen = menu.exec(self._tree.viewport().mapToGlobal(pos))
            if chosen == act_app:
                self.appearance_requested.emit()
            elif chosen == act_fx:
                self.parameters_requested.emit()
