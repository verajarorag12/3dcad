"""Dedicated Fusion-style workspaces for Drawing, Electronics Design, and Electronics Library tabs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cad_app.kernel import EvaluationResult
from cad_app.ui.icons import get_icon
from cad_app.ui.theme import ThemeMode, get_tokens


# --------------------------------------------------------------------------- 2D Drawing Sheet


class _DrawingSheetCanvas(QWidget):
    """ISO A3 engineering drawing sheet rendering orthographic + isometric projections."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme: ThemeMode = "light"
        self._title = "Untitled"
        self._units = "mm"
        self._is_template = False
        self._show_parts_list = True
        self._notes: list[str] = ["UNLESS OTHERWISE SPECIFIED: ALL DIMENSIONS IN MM", "GENERAL TOLERANCE: +/- 0.1"]
        self._dim_override: list[str] = []
        self._result: EvaluationResult | None = None
        self.setMinimumSize(640, 420)

    def set_theme(self, theme: ThemeMode) -> None:
        self._theme = theme
        self.update()

    def set_source(
        self,
        title: str,
        units: str,
        result: EvaluationResult | None,
        is_template: bool = False,
    ) -> None:
        self._title = title
        self._units = units
        self._result = result
        self._is_template = is_template
        self.update()

    def add_note(self, text: str) -> None:
        if text.strip():
            self._notes.append(text.strip())
            self.update()

    def add_custom_dimension(self, label: str) -> None:
        if label.strip():
            self._dim_override.append(label.strip())
            self.update()

    def toggle_parts_list(self) -> None:
        self._show_parts_list = not self._show_parts_list
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        is_light = self._theme == "light"
        desk_bg = QColor("#E5E7EB" if is_light else "#181B20")
        p.fillRect(self.rect(), desk_bg)

        # Centered A3 landscape paper ratio (1.414 : 1)
        pad = 26
        avail_w = max(200, self.width() - pad * 2)
        avail_h = max(160, self.height() - pad * 2)
        if avail_w / avail_h > 1.414:
            sh = avail_h
            sw = int(sh * 1.414)
        else:
            sw = avail_w
            sh = int(sw / 1.414)
        sx = (self.width() - sw) // 2
        sy = (self.height() - sh) // 2
        sheet = QRectF(sx, sy, sw, sh)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 28))
        p.drawRect(sheet.translated(4, 5))
        p.setPen(QPen(QColor("#94A3B8"), 1.0))
        p.setBrush(QColor("#FFFFFF"))
        p.drawRect(sheet)

        # ISO border frame
        m = 16.0
        inner = sheet.adjusted(m, m, -m, -m)
        ink = QColor("#1E293B")
        dim_col = QColor("#0369A1")
        hidden_col = QColor("#64748B")
        p.setPen(QPen(ink, 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(inner)

        # Title block (bottom-right)
        tb_w, tb_h = min(260.0, inner.width() * 0.36), 66.0
        tb = QRectF(inner.right() - tb_w, inner.bottom() - tb_h, tb_w, tb_h)
        p.setPen(QPen(ink, 1.2))
        p.drawRect(tb)
        p.drawLine(QPointF(tb.left(), tb.top() + 22), QPointF(tb.right(), tb.top() + 22))
        p.drawLine(QPointF(tb.left(), tb.top() + 44), QPointF(tb.right(), tb.top() + 44))
        p.drawLine(QPointF(tb.left() + tb_w * 0.52, tb.top() + 22), QPointF(tb.left() + tb_w * 0.52, tb.bottom()))

        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(QRectF(tb.left() + 8, tb.top() + 2, tb.width() - 12, 20), Qt.AlignmentFlag.AlignVCenter, f"3D CAD  |  {self._title}")
        p.setFont(QFont("Segoe UI", 7.5))
        p.drawText(QRectF(tb.left() + 8, tb.top() + 23, tb_w * 0.48, 20), Qt.AlignmentFlag.AlignVCenter, f"UNITS: {self._units}")
        p.drawText(QRectF(tb.left() + tb_w * 0.55, tb.top() + 23, tb_w * 0.42, 20), Qt.AlignmentFlag.AlignVCenter, "SCALE: 1:1")
        p.drawText(QRectF(tb.left() + 8, tb.top() + 45, tb_w * 0.48, 20), Qt.AlignmentFlag.AlignVCenter, "PROJECTION: 1ST/3RD")
        p.drawText(QRectF(tb.left() + tb_w * 0.55, tb.top() + 45, tb_w * 0.42, 20), Qt.AlignmentFlag.AlignVCenter, "SHEET 1 OF 1")

        # Parts list table (top-right)
        if self._show_parts_list:
            pl = QRectF(inner.right() - tb_w, inner.top(), tb_w, 54.0)
            p.drawRect(pl)
            p.drawLine(QPointF(pl.left(), pl.top() + 18), QPointF(pl.right(), pl.top() + 18))
            p.drawLine(QPointF(pl.left(), pl.top() + 36), QPointF(pl.right(), pl.top() + 36))
            p.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
            p.drawText(QRectF(pl.left() + 6, pl.top(), pl.width() - 12, 18), Qt.AlignmentFlag.AlignVCenter, "PARTS LIST  (ITEM | PART | QTY)")
            p.setFont(QFont("Segoe UI", 7))
            p.drawText(QRectF(pl.left() + 6, pl.top() + 18, pl.width() - 12, 18), Qt.AlignmentFlag.AlignVCenter, f"1   |  {self._title}  |  1")
            vol_s = "Empty Template" if (self._is_template or self._result is None or self._result.scene.stats is None) else f"Vol: {self._result.scene.stats.volume:,.0f} mm³"
            p.drawText(QRectF(pl.left() + 6, pl.top() + 36, pl.width() - 12, 18), Qt.AlignmentFlag.AlignVCenter, vol_s)

        # Notes at bottom-left
        p.setFont(QFont("Segoe UI", 7))
        for idx, note in enumerate(self._notes[-4:]):
            p.drawText(
                QPointF(inner.left() + 10, inner.bottom() - 46 + idx * 12),
                f"{idx + 1}. {note}",
            )

        if self._is_template or self._result is None or not self._result.scene.edges:
            p.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
            p.setPen(hidden_col)
            p.drawText(
                inner,
                Qt.AlignmentFlag.AlignCenter,
                "ISO Drawing Sheet Ready — click 'Base View' or open a 3D Part tab to project orthographic views.",
            )
            return

        # Project real 3D edges into Top (XY), Front (XZ), Right (YZ), and Isometric boxes!
        st = self._result.scene.stats
        if st is None:
            return
        bmin = st.bbox_min
        bmax = st.bbox_max
        dx = max(1e-3, bmax[0] - bmin[0])
        dy = max(1e-3, bmax[1] - bmin[1])
        dz = max(1e-3, bmax[2] - bmin[2])
        cx = (bmin[0] + bmax[0]) * 0.5
        cy = (bmin[1] + bmax[1]) * 0.5
        cz = (bmin[2] + bmax[2]) * 0.5
        scale = min((inner.width() * 0.25) / max(dx, dy, dz), (inner.height() * 0.24) / max(dx, dy, dz))

        views = [
            ("TOP VIEW", QPointF(inner.left() + inner.width() * 0.27, inner.top() + inner.height() * 0.27), lambda x, y, z: ((x - cx), -(y - cy))),
            ("FRONT VIEW", QPointF(inner.left() + inner.width() * 0.27, inner.top() + inner.height() * 0.62), lambda x, y, z: ((x - cx), -(z - cz))),
            ("RIGHT VIEW", QPointF(inner.left() + inner.width() * 0.60, inner.top() + inner.height() * 0.62), lambda x, y, z: ((y - cy), -(z - cz))),
            ("ISOMETRIC", QPointF(inner.left() + inner.width() * 0.66, inner.top() + inner.height() * 0.29), lambda x, y, z: ((x - cx) * 0.78 - (y - cy) * 0.58, -((z - cz) * 0.85 - (x - cx) * 0.28 - (y - cy) * 0.28))),
        ]

        edges = self._result.scene.edges
        for label, center, proj in views:
            p.setPen(QPen(ink, 1.15))
            for edge in edges:
                pts = edge.points
                if len(pts) < 2:
                    continue
                poly = QPolygonF()
                for pt in pts:
                    px, py = proj(pt[0], pt[1], pt[2])
                    poly.append(QPointF(center.x() + px * scale, center.y() + py * scale))
                p.drawPolyline(poly)
            p.setPen(QPen(hidden_col, 1.0))
            p.setFont(QFont("Segoe UI", 7.5, QFont.Weight.Bold))
            p.drawText(QRectF(center.x() - 70, center.y() + max(dx, dy, dz) * scale * 0.62 + 6, 140, 16), Qt.AlignmentFlag.AlignCenter, label)

        # Crisp dimensions under Front & Top views
        p.setPen(QPen(dim_col, 1.0))
        p.setFont(QFont("Segoe UI", 7.5, QFont.Weight.Bold))
        front_c = views[1][1]
        half_w = dx * scale * 0.5
        y_dim = front_c.y() + dz * scale * 0.5 + 14.0
        p.drawLine(QPointF(front_c.x() - half_w, y_dim), QPointF(front_c.x() + half_w, y_dim))
        p.drawText(QRectF(front_c.x() - 40, y_dim + 2, 80, 14), Qt.AlignmentFlag.AlignCenter, f"{dx:.1f} {self._units}")
        for idx, dtxt in enumerate(self._dim_override[:4]):
            p.drawText(QPointF(inner.left() + 18, inner.top() + 24 + idx * 14), f"DIM: {dtxt}")


class DrawingWorkspaceWidget(QWidget):
    """Autodesk Fusion-inspired 2D Manufacturing Drawing tab workspace."""

    def __init__(
        self,
        title: str,
        units: str,
        is_template: bool,
        get_source_result: Callable[[], tuple[str, EvaluationResult | None]],
        theme: ThemeMode = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._theme: ThemeMode = theme
        self._get_source_result = get_source_result
        self._units = units
        self._title = title
        self._is_template = is_template

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Drawing Ribbon Strip
        ribbon = QFrame(self)
        ribbon.setObjectName("ribbonBar")
        rl = QHBoxLayout(ribbon)
        rl.setContentsMargins(10, 6, 10, 6)
        rl.setSpacing(6)

        ws_btn = QToolButton(ribbon)
        ws_btn.setObjectName("workspaceBtn")
        ws_btn.setText("DRAWING ▾")
        ws_btn.setFixedSize(98, 48)
        rl.addWidget(ws_btn)

        self._buttons: list[tuple[QToolButton, str]] = []
        actions = [
            ("Base View", "drawing", "Project active 3D model onto drawing sheet", self.refresh_from_source),
            ("Add Dim", "measure", "Add engineering dimension annotation", self._add_dimension),
            ("Add Note", "comments", "Add sheet manufacturing note", self._add_note),
            ("Parts List", "pattern", "Toggle Parts List BOM table", lambda: self._sheet.toggle_parts_list()),
            ("Export SVG", "step", "Save 2D Drawing sheet as image/PNG", self._export_png),
        ]
        for label, icon_name, tip, slot in actions:
            btn = QToolButton(ribbon)
            btn.setObjectName("ribbonBtn")
            btn.setText(label)
            btn.setToolTip(tip)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            btn.setIconSize(QSize(20, 20))
            btn.setFixedHeight(48)
            btn.setMinimumWidth(64)
            btn.clicked.connect(slot)
            self._buttons.append((btn, icon_name))
            rl.addWidget(btn)
        rl.addStretch(1)
        root.addWidget(ribbon)

        self._sheet = _DrawingSheetCanvas(self)
        root.addWidget(self._sheet, 1)
        self.set_theme(theme)
        self.refresh_from_source()

    def refresh_from_source(self) -> None:
        src_name, res = self._get_source_result()
        self._sheet.set_source(src_name or self._title, self._units, res, is_template=self._is_template)

    def _add_dimension(self) -> None:
        txt, ok = QInputDialog.getText(self, "Add Dimension Callout", "Dimension label (e.g. Ø12.0 THRU):")
        if ok and txt.strip():
            self._sheet.add_custom_dimension(txt)

    def _add_note(self) -> None:
        txt, ok = QInputDialog.getText(self, "Add Sheet Note", "Manufacturing note:")
        if ok and txt.strip():
            self._sheet.add_note(txt)

    def _export_png(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Drawing Sheet", f"{self._title}.png", "PNG Image (*.png)")
        if path:
            self._sheet.grab().save(path)

    def set_theme(self, theme: ThemeMode) -> None:
        self._theme = theme
        self._sheet.set_theme(theme)
        for btn, icon_name in self._buttons:
            btn.setIcon(get_icon(icon_name, theme, 20))


# --------------------------------------------------------------------------- Electronics Design


@dataclass
class _SchPart:
    kind: str  # "IC", "R", "C", "HDR"
    ref: str
    x: float
    y: float


class _SchematicCanvas(QWidget):
    """Interactive 2D electronics schematic & net grid editor."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme: ThemeMode = "light"
        self._parts: list[_SchPart] = [
            _SchPart("IC", "U1\nMCU", 260, 190),
            _SchPart("R", "R1\n10k", 130, 140),
            _SchPart("C", "C1\n100nF", 130, 240),
            _SchPart("HDR", "J1\nPWR", 420, 190),
        ]
        self._nets: list[tuple[QPointF, QPointF]] = [
            (QPointF(165, 140), QPointF(220, 170)),
            (QPointF(165, 240), QPointF(220, 210)),
            (QPointF(300, 190), QPointF(395, 190)),
        ]
        self._active_tool = "IC"
        self._wire_start: QPointF | None = None
        self.setMinimumSize(500, 360)

    def set_tool(self, tool: str) -> None:
        self._active_tool = tool
        self._wire_start = None

    def set_theme(self, theme: ThemeMode) -> None:
        self._theme = theme
        self.update()

    def clear_all(self) -> None:
        self._parts.clear()
        self._nets.clear()
        self.update()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pt = QPointF(round(event.position().x() / 20.0) * 20.0, round(event.position().y() / 20.0) * 20.0)
        if self._active_tool == "WIRE":
            if self._wire_start is None:
                self._wire_start = pt
            else:
                self._nets.append((self._wire_start, pt))
                self._wire_start = None
        else:
            idx = sum(1 for item in self._parts if item.kind == self._active_tool) + 1
            prefix = {"IC": f"U{idx}\nIC", "R": f"R{idx}\n10k", "C": f"C{idx}\n100n", "HDR": f"J{idx}\nIO"}.get(self._active_tool, f"X{idx}")
            self._parts.append(_SchPart(self._active_tool, prefix, pt.x(), pt.y()))
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        is_light = self._theme == "light"
        bg = QColor("#FFFFFF" if is_light else "#16191F")
        grid = QColor("#EAECEF" if is_light else "#252B36")
        p.fillRect(self.rect(), bg)

        p.setPen(QPen(grid, 1.0))
        for x in range(0, self.width(), 20):
            p.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), 20):
            p.drawLine(0, y, self.width(), y)

        # Nets (green Fusion schematic wires)
        p.setPen(QPen(QColor("#16A34A"), 2.0))
        for a, b in self._nets:
            p.drawLine(a, QPointF(b.x(), a.y()))
            p.drawLine(QPointF(b.x(), a.y()), b)

        # Parts
        comp_col = QColor("#0369A1" if is_light else "#38BDF8")
        fill_col = QColor("#F0F9FF" if is_light else "#1E293B")
        text_col = QColor("#1E293B" if is_light else "#E2E8F0")
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        for part in self._parts:
            rect = QRectF(part.x - 32, part.y - 22, 64, 44)
            p.setPen(QPen(comp_col, 1.6))
            p.setBrush(fill_col)
            p.drawRoundedRect(rect, 4, 4)
            p.setPen(text_col)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, part.ref)


class ElectronicsWorkspaceWidget(QWidget):
    """Autodesk Fusion Electronics Design workspace matching 'New Electronics Design' flow."""

    def __init__(self, title: str, theme: ThemeMode = "light", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme: ThemeMode = theme
        self._title = title
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Top COMMON / UTILITIES Ribbon
        ribbon = QFrame(self)
        ribbon.setObjectName("ribbonBar")
        rl = QHBoxLayout(ribbon)
        rl.setContentsMargins(10, 6, 10, 6)
        rl.setSpacing(6)

        self._buttons: list[tuple[QToolButton, str]] = []
        for label, icon_name, tip, slot in (
            ("New Schematic", "pcb", "Open Schematic Editor Sheet", self._open_schematic),
            ("Add IC", "box", "Click canvas to place an IC package", lambda: self._set_sch_tool("IC")),
            ("Resistor", "fillet", "Click canvas to place a Resistor", lambda: self._set_sch_tool("R")),
            ("Pin Header", "pattern", "Click canvas to place Header", lambda: self._set_sch_tool("HDR")),
            ("Route Net", "polyline", "Click two points to route electrical net", lambda: self._set_sch_tool("WIRE")),
            ("Export PNG", "step", "Export schematic sheet image", self._export_png),
        ):
            btn = QToolButton(ribbon)
            btn.setObjectName("ribbonBtn")
            btn.setText(label)
            btn.setToolTip(tip)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            btn.setIconSize(QSize(20, 20))
            btn.setFixedHeight(48)
            btn.setMinimumWidth(68)
            btn.clicked.connect(slot)
            self._buttons.append((btn, icon_name))
            rl.addWidget(btn)
        rl.addStretch(1)
        root.addWidget(ribbon)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        tree = QTreeWidget(splitter)
        tree.setHeaderHidden(True)
        tree.setFixedWidth(210)
        doc_node = QTreeWidgetItem([f"{title} (Unsaved)"])
        doc_node.addChild(QTreeWidgetItem(["Schematic Sheets (1)"]))
        doc_node.addChild(QTreeWidgetItem(["2D PCB Layout"]))
        doc_node.addChild(QTreeWidgetItem(["3D PCB Board"]))
        tree.addTopLevelItem(doc_node)
        tree.expandAll()
        splitter.addWidget(tree)

        self._stack = QStackedWidget(splitter)
        # Page 0: Empty Fusion "New Electronics Design — Start with a schematic" hero
        hero = QWidget(self._stack)
        hl = QVBoxLayout(hero)
        hl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.setSpacing(12)
        h_title = QLabel("New Electronics Design", hero)
        h_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h_title.setStyleSheet("font-size: 20px; font-weight: 700;")
        hl.addWidget(h_title)

        h_sub = QLabel("Start with a schematic", hero)
        h_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h_sub.setStyleSheet("font-size: 13px; color: #64748B;")
        hl.addWidget(h_sub)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_new_sch = QPushButton("New Schematic", hero)
        btn_new_sch.setObjectName("primaryActionBtn")
        btn_new_sch.clicked.connect(self._open_schematic)
        btn_row.addWidget(btn_new_sch)

        btn_imp = QPushButton("Clear / Reset Sheet", hero)
        btn_imp.setObjectName("homeActionChip")
        btn_imp.clicked.connect(lambda: (self._canvas.clear_all(), self._open_schematic()))
        btn_row.addWidget(btn_imp)
        hl.addLayout(btn_row)
        self._stack.addWidget(hero)

        # Page 1: Interactive Schematic Canvas
        self._canvas = _SchematicCanvas(self._stack)
        self._stack.addWidget(self._canvas)
        splitter.addWidget(self._stack)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)
        self.set_theme(theme)

    def _open_schematic(self) -> None:
        self._stack.setCurrentIndex(1)

    def _set_sch_tool(self, tool: str) -> None:
        self._open_schematic()
        self._canvas.set_tool(tool)

    def _export_png(self) -> None:
        self._open_schematic()
        path, _ = QFileDialog.getSaveFileName(self, "Export Schematic", f"{self._title}.png", "PNG Image (*.png)")
        if path:
            self._canvas.grab().save(path)

    def set_theme(self, theme: ThemeMode) -> None:
        self._theme = theme
        self._canvas.set_theme(theme)
        for btn, icon_name in self._buttons:
            btn.setIcon(get_icon(icon_name, theme, 20))


# --------------------------------------------------------------------------- Electronics Library


class _FootprintPreview(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme: ThemeMode = "light"
        self._comp_name = "ATmega328P-AU (TQFP-32)"
        self._pads = 32

    def set_component(self, name: str, pads: int) -> None:
        self._comp_name = name
        self._pads = pads
        self.update()

    def set_theme(self, theme: ThemeMode) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        is_light = self._theme == "light"
        p.fillRect(self.rect(), QColor("#FFFFFF" if is_light else "#16191F"))
        cx, cy = self.width() / 2.0, self.height() / 2.0
        p.setPen(QPen(QColor("#64748B"), 1.3))
        p.setBrush(QColor("#E2E8F0" if is_light else "#2D3542"))
        p.drawRect(QRectF(cx - 56, cy - 56, 112, 112))
        p.setPen(QPen(QColor("#DC2626"), 1.0))
        p.setBrush(QColor("#F87171"))
        per_side = max(1, self._pads // 4)
        for i in range(per_side):
            off = -42 + i * (84 / max(1, per_side - 1)) if per_side > 1 else 0
            p.drawRect(QRectF(cx + off - 4, cy - 74, 8, 14))
            p.drawRect(QRectF(cx + off - 4, cy + 60, 8, 14))
            p.drawRect(QRectF(cx - 74, cy + off - 4, 14, 8))
            p.drawRect(QRectF(cx + 60, cy + off - 4, 14, 8))
        p.setPen(QColor("#1E293B" if is_light else "#E2E8F0"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        p.drawText(QRectF(20, 16, self.width() - 40, 28), Qt.AlignmentFlag.AlignLeft, self._comp_name)


class ElectronicsLibraryWidget(QWidget):
    """Autodesk Fusion Electronics Library workspace managing components, footprints, and symbols."""

    def __init__(self, title: str, theme: ThemeMode = "light", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme: ThemeMode = theme
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        ribbon = QFrame(self)
        ribbon.setObjectName("ribbonBar")
        rl = QHBoxLayout(ribbon)
        rl.setContentsMargins(10, 6, 10, 6)
        rl.setSpacing(6)
        self._btn_add = QToolButton(ribbon)
        self._btn_add.setObjectName("ribbonBtn")
        self._btn_add.setText("New Part")
        self._btn_add.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self._btn_add.setIconSize(QSize(20, 20))
        self._btn_add.setFixedHeight(48)
        self._btn_add.clicked.connect(self._add_component)
        rl.addWidget(self._btn_add)
        rl.addStretch(1)
        root.addWidget(ribbon)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._tree = QTreeWidget(splitter)
        self._tree.setHeaderLabel(f"{title} — Components")
        self._tree.setFixedWidth(260)
        for name, pads in (
            ("ATmega328P-AU (TQFP-32)", 32),
            ("STM32F411 (QFN-48)", 48),
            ("0805 SMD Resistor (2-Pad)", 8),
            ("2x5 SWD Debug Header", 16),
        ):
            it = QTreeWidgetItem([name])
            it.setData(0, Qt.ItemDataRole.UserRole, pads)
            self._tree.addTopLevelItem(it)
        self._tree.itemClicked.connect(self._on_pick)
        splitter.addWidget(self._tree)

        self._preview = _FootprintPreview(splitter)
        splitter.addWidget(self._preview)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)
        self.set_theme(theme)

    def _on_pick(self, item: QTreeWidgetItem) -> None:
        pads = int(item.data(0, Qt.ItemDataRole.UserRole) or 16)
        self._preview.set_component(item.text(0), pads)

    def _add_component(self) -> None:
        name, ok = QInputDialog.getText(self, "New Library Component", "Component & Package Name:")
        if ok and name.strip():
            it = QTreeWidgetItem([name.strip()])
            it.setData(0, Qt.ItemDataRole.UserRole, 16)
            self._tree.addTopLevelItem(it)
            self._preview.set_component(name.strip(), 16)

    def set_theme(self, theme: ThemeMode) -> None:
        self._theme = theme
        self._preview.set_theme(theme)
        self._btn_add.setIcon(get_icon("library", theme, 20))
