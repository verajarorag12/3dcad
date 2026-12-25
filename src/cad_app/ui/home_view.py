"""Home dashboard and Autodesk Fusion-accurate 'What do you want to create?' dialog for 3D CAD."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cad_app.presets import PRESETS
from cad_app.ui.icons import get_app_logo_pixmap, get_icon
from cad_app.ui.theme import ThemeMode, get_tokens


@dataclass(frozen=True)
class CreateTemplateSpec:
    """Descriptor for each of the 6 Autodesk Fusion creation document types."""

    key: str
    title: str
    description: str
    badge_color: str
    doc_kind: str  # "part" | "assembly" | "hybrid" | "drawing" | "electronics" | "library"
    illustration_kind: str


CREATE_TEMPLATES: tuple[CreateTemplateSpec, ...] = (
    CreateTemplateSpec(
        key="part_design",
        title="Part Design",
        description=(
            "Create sketches and bodies to model a single component to "
            "manufacture or use in an assembly."
        ),
        badge_color="#EA580C",
        doc_kind="part",
        illustration_kind="part",
    ),
    CreateTemplateSpec(
        key="assembly_design",
        title="Assembly Design",
        description=(
            "Create or insert parts and other assemblies as external "
            "components, then define relationships between them to create an assembly."
        ),
        badge_color="#EA580C",
        doc_kind="assembly",
        illustration_kind="assembly",
    ),
    CreateTemplateSpec(
        key="hybrid_design",
        title="Hybrid Design",
        description=(
            "Create and model internal components, insert external "
            "components, and define relationships between them."
        ),
        badge_color="#EA580C",
        doc_kind="hybrid",
        illustration_kind="hybrid",
    ),
    CreateTemplateSpec(
        key="drawing",
        title="Drawing",
        description=(
            "Create views and annotations to document the active design "
            "for manufacturing."
        ),
        badge_color="#F59E0B",
        doc_kind="drawing",
        illustration_kind="drawing",
    ),
    CreateTemplateSpec(
        key="electronics_design",
        title="Electronics Design",
        description=(
            "Create and manage schematics, 2D PCB, and 3D PCB documents."
        ),
        badge_color="#16A34A",
        doc_kind="electronics",
        illustration_kind="electronics",
    ),
    CreateTemplateSpec(
        key="electronics_library",
        title="Electronics Library",
        description=(
            "Create and manage components for your electronics designs."
        ),
        badge_color="#64748B",
        doc_kind="library",
        illustration_kind="library",
    ),
)

UNIT_SYSTEMS: tuple[str, ...] = (
    "millimeter (mm), gram (g)",
    "centimeter (cm), gram (g)",
    "meter (m), kilogram (kg)",
    "inch (in), ounce (oz)",
)


class _TemplateIllustration(QWidget):
    """Crisp isometric blue-slate line-art preview matching Fusion's creation & empty-state art."""

    def __init__(self, kind: str, theme: ThemeMode = "light", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._theme: ThemeMode = theme
        self.setMinimumHeight(88)

    def set_theme(self, theme: ThemeMode) -> None:
        self._theme = theme
        self.update()

    def _draw_iso_box(
        self,
        p: QPainter,
        cx: float,
        cy: float,
        dx: float,
        dy: float,
        h: float,
        top_fill: QColor,
        left_fill: QColor,
        right_fill: QColor,
        line_col: QColor,
    ) -> None:
        p0 = QPointF(cx, cy - h)
        p1 = QPointF(cx + dx, cy + dy - h)
        p2 = QPointF(cx, cy + 2 * dy - h)
        p3 = QPointF(cx - dx, cy + dy - h)
        b1 = QPointF(p1.x(), p1.y() + h)
        b2 = QPointF(p2.x(), p2.y() + h)
        b3 = QPointF(p3.x(), p3.y() + h)

        p.setPen(QPen(line_col, 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(top_fill)
        p.drawPolygon(QPolygonF([p0, p1, p2, p3]))
        p.setBrush(left_fill)
        p.drawPolygon(QPolygonF([p3, p2, b2, b3]))
        p.setBrush(right_fill)
        p.drawPolygon(QPolygonF([p2, p1, b1, b2]))

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        is_light = self._theme == "light"
        line = QColor("#647A92") if is_light else QColor("#94A3B8")
        top_c = QColor("#F5F8FC") if is_light else QColor("#3A4352")
        left_c = QColor("#E2EAF2") if is_light else QColor("#2D3542")
        right_c = QColor("#CBD7E4") if is_light else QColor("#242A35")
        accent_fill = QColor("#BBD0E4") if is_light else QColor("#3B5978")
        shadow_c = QColor(148, 163, 184, 52) if is_light else QColor(15, 23, 42, 95)

        cx = self.width() / 2.0
        cy = self.height() / 2.0 + 4.0

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(shadow_c)
        p.drawEllipse(QPointF(cx + 3.0, cy + 21.0), 26.0, 8.5)

        kind = self._kind
        if kind == "part":
            self._draw_iso_box(p, cx, cy - 10.0, 20.0, 11.0, 22.0, top_c, left_c, right_c, line)
        elif kind == "assembly":
            self._draw_iso_box(p, cx - 8.0, cy - 2.0, 14.0, 8.0, 14.0, top_c, left_c, right_c, line)
            self._draw_iso_box(p, cx + 8.0, cy + 7.0, 14.0, 8.0, 14.0, top_c, left_c, right_c, line)
            self._draw_iso_box(p, cx - 8.0, cy - 16.0, 14.0, 8.0, 14.0, top_c, left_c, right_c, line)
        elif kind == "hybrid":
            self._draw_iso_box(p, cx, cy - 14.0, 14.0, 8.0, 16.0, top_c, left_c, accent_fill, line)
            self._draw_iso_box(p, cx + 14.0, cy - 2.0, 13.0, 7.5, 14.0, top_c, accent_fill, right_c, line)
            self._draw_iso_box(p, cx - 14.0, cy + 2.0, 13.0, 7.5, 14.0, top_c, left_c, right_c, line)
        elif kind == "drawing":
            p.setPen(QPen(line, 1.25))
            p.setBrush(top_c)
            p.drawRect(QRectF(cx - 24, cy - 22, 16, 16))
            p.drawRect(QRectF(cx - 24, cy - 6, 16, 14))
            p.drawRect(QRectF(cx - 8, cy - 6, 16, 14))
            p.setBrush(left_c)
            p.drawRect(QRectF(cx + 12, cy - 22, 16, 11))
            p.drawLine(QPointF(cx - 24, cy + 14), QPointF(cx + 8, cy + 14))
        elif kind == "electronics":
            p.setPen(QPen(line, 1.25))
            p.setBrush(top_c)
            board = QPolygonF([
                QPointF(cx - 22, cy - 24),
                QPointF(cx - 2, cy - 24),
                QPointF(cx - 2, cy - 4),
                QPointF(cx + 22, cy - 4),
                QPointF(cx + 22, cy + 16),
                QPointF(cx - 22, cy + 16),
            ])
            p.drawPolygon(board)
            p.setBrush(accent_fill)
            p.drawRect(QRectF(cx - 14, cy - 2, 12, 12))
            for ox in (-18, -12, -6):
                p.drawEllipse(QPointF(cx + ox, cy - 16), 1.8, 1.8)
            for oy in (0, 6, 11):
                p.drawLine(QPointF(cx - 2, cy + oy), QPointF(cx + 16, cy + oy))
        elif kind == "library":
            p.setPen(QPen(line, 1.25))
            p.setBrush(left_c)
            p.drawRoundedRect(QRectF(cx - 14, cy - 22, 28, 38), 3, 3)
            p.setBrush(top_c)
            p.drawRoundedRect(QRectF(cx - 11, cy - 24, 28, 38), 3, 3)
            p.drawLine(QPointF(cx - 5, cy - 22), QPointF(cx - 5, cy + 14))
        elif kind == "cabinet":
            # Empty file drawer illustration like Fusion Recent empty state
            p.setPen(QPen(line, 1.3))
            p.setBrush(top_c)
            self._draw_iso_box(p, cx, cy - 6.0, 22.0, 12.0, 28.0, top_c, left_c, right_c, line)
            p.setBrush(accent_fill)
            p.drawPolygon(QPolygonF([QPointF(cx - 14, cy + 12), QPointF(cx, cy + 20), QPointF(cx + 10, cy + 14), QPointF(cx - 4, cy + 6)]))
        else:
            self._draw_iso_box(p, cx, cy - 8.0, 18.0, 10.0, 18.0, top_c, left_c, right_c, line)


class _CreateTemplateCard(QFrame):
    """Selectable Fusion card inside 'What do you want to create?'."""

    clicked = Signal(str)
    double_clicked = Signal(str)

    def __init__(self, spec: CreateTemplateSpec, theme: ThemeMode = "light", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.spec = spec
        self.setObjectName("createCard")
        self.setProperty("selected", "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(164, 152)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(0)

        top_area = QWidget(self)
        top_layout = QVBoxLayout(top_area)
        top_layout.setContentsMargins(8, 8, 8, 4)
        top_layout.setSpacing(2)

        self._art = _TemplateIllustration(spec.illustration_kind, theme=theme, parent=top_area)
        top_layout.addWidget(self._art, 1)

        badge_row = QHBoxLayout()
        badge_row.setContentsMargins(2, 0, 0, 2)
        badge = QLabel(top_area)
        badge.setFixedSize(12, 12)
        badge.setStyleSheet(
            f"background-color: {spec.badge_color}; border-radius: 3px; border: 1px solid rgba(0,0,0,0.14);"
        )
        badge_row.addWidget(badge)
        badge_row.addStretch(1)
        top_layout.addLayout(badge_row)

        footer = QFrame(self)
        footer.setObjectName("createCardFooter")
        footer.setFixedHeight(34)
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(10, 4, 10, 4)
        title_lbl = QLabel(spec.title, footer)
        title_lbl.setStyleSheet("font-size: 11.5px; font-weight: 500; background: transparent;")
        footer_layout.addWidget(title_lbl)

        layout.addWidget(top_area, 1)
        layout.addWidget(footer)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.spec.key)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit(self.spec.key)
        super().mouseDoubleClickEvent(event)


class CreateNewDialog(QDialog):
    """Exact Autodesk Fusion 'What do you want to create?' dialog with all 6 options."""

    def __init__(self, theme: ThemeMode = "light", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("createDialog")
        self.setWindowTitle("What do you want to create?")
        self.setModal(True)
        self.resize(840, 470)
        self._theme: ThemeMode = theme
        self._selected_key = CREATE_TEMPLATES[0].key
        self._cards: dict[str, _CreateTemplateCard] = {}

        tokens = get_tokens(theme)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QWidget(self)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 14, 16, 12)
        title_lbl = QLabel("What do you want to create?", header)
        title_lbl.setStyleSheet("font-size: 16px; font-weight: 500;")
        hl.addWidget(title_lbl)
        hl.addStretch(1)
        root.addWidget(header)

        sep1 = QFrame(self)
        sep1.setFrameShape(QFrame.Shape.HLine)
        sep1.setStyleSheet(f"background-color: {tokens['divider']}; max-height: 1px;")
        root.addWidget(sep1)

        body = QWidget(self)
        bl = QHBoxLayout(body)
        bl.setContentsMargins(20, 18, 20, 18)
        bl.setSpacing(22)

        grid_wrap = QWidget(body)
        grid = QGridLayout(grid_wrap)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        for idx, spec in enumerate(CREATE_TEMPLATES):
            card = _CreateTemplateCard(spec, theme=theme, parent=grid_wrap)
            card.clicked.connect(self._select_card)
            card.double_clicked.connect(self._accept_card)
            self._cards[spec.key] = card
            grid.addWidget(card, idx // 3, idx % 3)
        bl.addWidget(grid_wrap, 0)

        right_panel = QWidget(body)
        rl = QVBoxLayout(right_panel)
        rl.setContentsMargins(4, 2, 4, 2)
        rl.setSpacing(12)

        self._spec_title = QLabel(right_panel)
        self._spec_title.setStyleSheet("font-size: 13px; font-weight: 700;")
        rl.addWidget(self._spec_title)

        self._spec_desc = QLabel(right_panel)
        self._spec_desc.setWordWrap(True)
        self._spec_desc.setStyleSheet(f"font-size: 12px; color: {tokens['text_secondary']};")
        rl.addWidget(self._spec_desc)

        # Part Design subtype selector (Solid Part vs Sheet Metal)
        self._part_type_row = QWidget(right_panel)
        ptl = QHBoxLayout(self._part_type_row)
        ptl.setContentsMargins(0, 0, 0, 0)
        ptl.setSpacing(10)
        pt_lbl = QLabel("Type", self._part_type_row)
        pt_lbl.setFixedWidth(78)
        pt_lbl.setStyleSheet(f"font-size: 12px; color: {tokens['text_secondary']};")
        ptl.addWidget(pt_lbl)

        self._btn_type_solid = QToolButton(self._part_type_row)
        self._btn_type_solid.setIcon(get_icon("body", theme, 18))
        self._btn_type_solid.setToolTip("Solid Part Design")
        self._btn_type_solid.setCheckable(True)
        self._btn_type_solid.setChecked(True)
        self._btn_type_solid.setFixedSize(30, 30)

        self._btn_type_sheet = QToolButton(self._part_type_row)
        self._btn_type_sheet.setIcon(get_icon("flange", theme, 18))
        self._btn_type_sheet.setToolTip("Sheet Metal Part")
        self._btn_type_sheet.setCheckable(True)
        self._btn_type_sheet.setFixedSize(30, 30)

        part_grp = QButtonGroup(self._part_type_row)
        part_grp.setExclusive(True)
        part_grp.addButton(self._btn_type_solid)
        part_grp.addButton(self._btn_type_sheet)
        ptl.addWidget(self._btn_type_solid)
        ptl.addWidget(self._btn_type_sheet)
        ptl.addStretch(1)
        rl.addWidget(self._part_type_row)

        # Drawing subtype radios (Drawing vs Template)
        self._drawing_type_row = QWidget(right_panel)
        dtl = QHBoxLayout(self._drawing_type_row)
        dtl.setContentsMargins(0, 0, 0, 0)
        dtl.setSpacing(10)
        dt_lbl = QLabel("Type", self._drawing_type_row)
        dt_lbl.setFixedWidth(78)
        dt_lbl.setStyleSheet(f"font-size: 12px; color: {tokens['text_secondary']};")
        dtl.addWidget(dt_lbl)
        rad_col = QVBoxLayout()
        self._rad_drawing = QRadioButton("Drawing", self._drawing_type_row)
        self._rad_template = QRadioButton("Template", self._drawing_type_row)
        self._rad_drawing.setChecked(True)
        rad_col.addWidget(self._rad_drawing)
        rad_col.addWidget(self._rad_template)
        dtl.addLayout(rad_col)
        dtl.addStretch(1)
        rl.addWidget(self._drawing_type_row)

        # Unit System row (shown for Part / Assembly / Hybrid)
        self._unit_row = QWidget(right_panel)
        ul = QHBoxLayout(self._unit_row)
        ul.setContentsMargins(0, 0, 0, 0)
        ul.setSpacing(10)
        unit_lbl = QLabel("Unit System", self._unit_row)
        unit_lbl.setFixedWidth(78)
        unit_lbl.setStyleSheet(f"font-size: 12px; color: {tokens['text_secondary']};")
        self._unit_combo = QComboBox(self._unit_row)
        self._unit_combo.addItems(list(UNIT_SYSTEMS))
        ul.addWidget(unit_lbl)
        ul.addWidget(self._unit_combo, 1)
        rl.addWidget(self._unit_row)

        rl.addStretch(1)
        bl.addWidget(right_panel, 1)
        root.addWidget(body, 1)

        sep2 = QFrame(self)
        sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet(f"background-color: {tokens['divider']}; max-height: 1px;")
        root.addWidget(sep2)

        footer = QWidget(self)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(20, 12, 20, 14)
        hint_lbl = QLabel("Choose a design workspace and click Create New.", footer)
        hint_lbl.setStyleSheet(f"font-size: 11px; color: {tokens['text_muted']};")
        fl.addWidget(hint_lbl)
        fl.addStretch(1)

        cancel_btn = QPushButton("Cancel", footer)
        cancel_btn.setMinimumWidth(84)
        cancel_btn.clicked.connect(self.reject)
        fl.addWidget(cancel_btn)

        create_btn = QPushButton("Create New", footer)
        create_btn.setObjectName("primaryActionBtn")
        create_btn.setMinimumWidth(98)
        create_btn.setDefault(True)
        create_btn.clicked.connect(self.accept)
        fl.addWidget(create_btn)
        root.addWidget(footer)

        self._select_card(self._selected_key)

    def _select_card(self, key: str) -> None:
        self._selected_key = key
        spec = next((item for item in CREATE_TEMPLATES if item.key == key), CREATE_TEMPLATES[0])
        for card_key, card in self._cards.items():
            card.set_selected(card_key == spec.key)
        self._spec_title.setText(spec.title)
        self._spec_desc.setText(spec.description)

        self._part_type_row.setVisible(spec.doc_kind == "part")
        self._drawing_type_row.setVisible(spec.doc_kind == "drawing")
        self._unit_row.setVisible(spec.doc_kind in ("part", "assembly", "hybrid"))

    def _accept_card(self, key: str) -> None:
        self._select_card(key)
        self.accept()

    def selected_template(self) -> CreateTemplateSpec:
        return next((item for item in CREATE_TEMPLATES if item.key == self._selected_key), CREATE_TEMPLATES[0])

    def selected_unit_code(self) -> str:
        text = self._unit_combo.currentText()
        if "(cm)" in text:
            return "cm"
        if "(m)" in text:
            return "m"
        if "(in)" in text:
            return "in"
        return "mm"

    def selected_part_subtype(self) -> str:
        return "sheet_metal" if self._btn_type_sheet.isChecked() else "solid"

    def selected_drawing_is_template(self) -> bool:
        return self._rad_template.isChecked()


class _SampleCard(QFrame):
    activated = Signal(str)

    def __init__(self, preset_name: str, desc: str, icon_kind: str, theme: ThemeMode, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.preset_name = preset_name
        self.setObjectName("homeCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(210, 160)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(6)
        self._art = _TemplateIllustration(icon_kind, theme=theme, parent=self)
        lay.addWidget(self._art)
        t_lbl = QLabel(preset_name, self)
        t_lbl.setStyleSheet("font-size: 12.5px; font-weight: 700; background: transparent;")
        lay.addWidget(t_lbl)
        d_lbl = QLabel(desc, self)
        d_lbl.setWordWrap(True)
        d_lbl.setStyleSheet("font-size: 11px; color: #64748B; background: transparent;")
        lay.addWidget(d_lbl, 1)

    def set_theme(self, theme: ThemeMode) -> None:
        self._art.set_theme(theme)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit(self.preset_name)
        super().mousePressEvent(event)


class HomeDashboardWidget(QWidget):
    """Autodesk Fusion-faithful Home dashboard (default screen when launching 3D CAD)."""

    open_requested = Signal()
    import_step_requested = Signal()
    new_dialog_requested = Signal()
    quick_create_requested = Signal(str)  # template key ("part_design" | "assembly_design" | "drawing")
    preset_requested = Signal(str)  # preset name
    account_changed = Signal(str)  # "demo" | "demo2"

    def __init__(self, theme: ThemeMode = "light", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("homePage")
        self._theme: ThemeMode = theme
        self._sample_cards: list[_SampleCard] = []

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Left Navigation Sidebar (matches Fusion screenshot 1: Open..., New..., My Fusion/Designs, Projects, Samples)
        rail = QFrame(self)
        rail.setObjectName("homeNavRail")
        rail.setFixedWidth(212)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(14, 18, 14, 16)
        rl.setSpacing(8)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(8)
        logo_lbl = QLabel(rail)
        logo_lbl.setPixmap(get_app_logo_pixmap(26))
        brand_row.addWidget(logo_lbl)
        brand_title = QLabel("3D CAD", rail)
        brand_title.setStyleSheet("font-size: 20px; font-weight: 700;")
        brand_row.addWidget(brand_title)
        brand_row.addStretch(1)
        rl.addLayout(brand_row)

        self._hub_btn = QToolButton(rail)
        self._hub_btn.setObjectName("homeNavItem")
        self._hub_btn.setText("Demo  •  Local  ▾")
        self._hub_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._hub_btn.setToolTip("Switch active local account (Demo / Demo 2)")
        hub_menu = QMenu(self._hub_btn)
        hub_menu.addAction("Demo  (Local Workspace)", lambda: self.account_changed.emit("demo"))
        hub_menu.addAction("Demo 2  (Studio Pro)", lambda: self.account_changed.emit("demo2"))
        self._hub_btn.setMenu(hub_menu)
        rl.addWidget(self._hub_btn)

        self._btn_open_side = QPushButton("Open...", rail)
        self._btn_open_side.setObjectName("homeSidebarBtn")
        self._btn_open_side.clicked.connect(self.open_requested.emit)
        rl.addWidget(self._btn_open_side)

        self._btn_new_side = QPushButton("New...", rail)
        self._btn_new_side.setObjectName("homeSidebarBtn")
        self._btn_new_side.clicked.connect(self.new_dialog_requested.emit)
        rl.addWidget(self._btn_new_side)

        rl.addSpacing(8)
        self._nav_group = QButtonGroup(rail)
        self._nav_group.setExclusive(True)
        self._nav_my = QPushButton("My Designs", rail)
        self._nav_proj = QPushButton("Projects", rail)
        self._nav_samples = QPushButton("Samples", rail)
        for idx, btn in enumerate((self._nav_my, self._nav_proj, self._nav_samples)):
            btn.setObjectName("homeNavItem")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, p=idx: self._switch_section(p))
            self._nav_group.addButton(btn)
            rl.addWidget(btn)
        self._nav_my.setChecked(True)

        rl.addStretch(1)
        engine_lbl = QLabel("OpenCASCADE CAD Kernel\nDesktop Edition", rail)
        engine_lbl.setStyleSheet("font-size: 10.5px; color: #64748B;")
        rl.addWidget(engine_lbl)
        root.addWidget(rail)

        # Right Main Content Area
        main = QWidget(self)
        ml = QVBoxLayout(main)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(0)

        # Top Search Banner Strip
        banner = QFrame(main)
        banner.setFixedHeight(64)
        banner.setStyleSheet("background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #F3F5F8, stop:0.5 #FAFBFC, stop:1 #F1F4F8); border-bottom: 1px solid #E5E7EB;" if theme == "light" else "border-bottom: 1px solid #2E3440;")
        self._search_banner = banner
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(28, 12, 28, 12)
        bl.addStretch(1)
        self._search_edit = QLineEdit(banner)
        self._search_edit.setPlaceholderText("Search by design properties or file name")
        self._search_edit.setFixedWidth(440)
        self._search_edit.setMinimumHeight(30)
        self._search_edit.textChanged.connect(self._on_search_changed)
        bl.addWidget(self._search_edit)
        search_btn = QPushButton("Search", banner)
        search_btn.setObjectName("homeActionChip")
        search_btn.setMinimumHeight(30)
        search_btn.clicked.connect(lambda: self._switch_section(2 if self._search_edit.text().strip() else self._content_stack.currentIndex()))
        bl.addWidget(search_btn)
        bl.addStretch(1)
        ml.addWidget(banner)

        inner = QWidget(main)
        il = QVBoxLayout(inner)
        il.setContentsMargins(30, 18, 30, 18)
        il.setSpacing(14)

        # Start working section (exact Fusion buttons row!)
        sw_lbl = QLabel("Start working", inner)
        sw_lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
        il.addWidget(sw_lbl)

        sw_row = QHBoxLayout()
        sw_row.setSpacing(8)
        btn_new = QPushButton("+ New", inner)
        btn_new.setObjectName("primaryActionBtn")
        btn_new.clicked.connect(self.new_dialog_requested.emit)
        sw_row.addWidget(btn_new)

        self._btn_new_part = QPushButton("New Part Design", inner)
        self._btn_new_part.setObjectName("homeActionChip")
        self._btn_new_part.clicked.connect(lambda: self.quick_create_requested.emit("part_design"))
        sw_row.addWidget(self._btn_new_part)

        self._btn_new_asm = QPushButton("New Assembly", inner)
        self._btn_new_asm.setObjectName("homeActionChip")
        self._btn_new_asm.clicked.connect(lambda: self.quick_create_requested.emit("assembly_design"))
        sw_row.addWidget(self._btn_new_asm)

        self._btn_new_draw = QPushButton("New Drawing", inner)
        self._btn_new_draw.setObjectName("homeActionChip")
        self._btn_new_draw.clicked.connect(lambda: self.quick_create_requested.emit("drawing"))
        sw_row.addWidget(self._btn_new_draw)

        self._btn_open_top = QPushButton("Open", inner)
        self._btn_open_top.setObjectName("homeActionChip")
        self._btn_open_top.clicked.connect(self.open_requested.emit)
        sw_row.addWidget(self._btn_open_top)

        self._btn_upload = QPushButton("Import 3D (.stl/.obj/.step)", inner)
        self._btn_upload.setObjectName("homeActionChip")
        self._btn_upload.setToolTip("Import STL (binary/ASCII), OBJ, 3MF, STEP, IGES, or BREP")
        self._btn_upload.clicked.connect(self.import_step_requested.emit)
        sw_row.addWidget(self._btn_upload)
        sw_row.addStretch(1)
        il.addLayout(sw_row)

        # Ways to explore quick links
        exp_lbl = QLabel("Ways to explore", inner)
        exp_lbl.setStyleSheet("font-size: 14px; font-weight: 600; margin-top: 4px;")
        il.addWidget(exp_lbl)

        exp_row = QHBoxLayout()
        exp_row.setSpacing(22)
        for title, sub, fn in (
            ("Parametric L-Bracket", "Start with an editable sketch + holes bracket sample.", lambda: self.preset_requested.emit("Parametric L-Bracket")),
            ("Revolved Flanged Hub", "Open a revolved cylindrical hub with bolt circle.", lambda: self.preset_requested.emit("Revolved Flanged Hub")),
            ("Multi-Section Loft", "Inspect lofted duct transitions across offset planes.", lambda: self.preset_requested.emit("Lofted Duct / Nozzle")),
            ("Browse All Samples", "Explore ready-to-edit 3D CAD starter models.", lambda: (self._nav_samples.setChecked(True), self._switch_section(2))),
        ):
            col = QVBoxLayout()
            col.setSpacing(2)
            lnk = QPushButton(title, inner)
            lnk.setFlat(True)
            lnk.setCursor(Qt.CursorShape.PointingHandCursor)
            lnk.setStyleSheet("text-align: left; color: #0696D7; font-size: 12px; font-weight: 600; border: none; padding: 0px;")
            lnk.clicked.connect(fn)
            col.addWidget(lnk)
            sub_l = QLabel(sub, inner)
            sub_l.setWordWrap(True)
            sub_l.setStyleSheet("font-size: 11px; color: #64748B;")
            col.addWidget(sub_l)
            exp_row.addLayout(col, 1)
        il.addLayout(exp_row)

        # Section stack: 0 = Recent (Empty or active user designs), 1 = Projects, 2 = Samples
        self._content_stack = QStackedWidget(inner)

        # Page 0: Recent / My Designs
        recent_page = QWidget(self._content_stack)
        rec_l = QVBoxLayout(recent_page)
        rec_l.setContentsMargins(0, 6, 0, 0)
        rec_l.setSpacing(10)
        rec_hdr = QHBoxLayout()
        rec_hdr.addWidget(QLabel("Recent", recent_page))
        rec_hdr.addStretch(1)
        self._recent_filter = QLineEdit(recent_page)
        self._recent_filter.setPlaceholderText("Search for recent files")
        self._recent_filter.setFixedWidth(260)
        rec_hdr.addWidget(self._recent_filter)
        rec_l.addLayout(rec_hdr)

        self._recent_list_host = QWidget(recent_page)
        self._recent_list_layout = QVBoxLayout(self._recent_list_host)
        self._recent_list_layout.setContentsMargins(0, 8, 0, 8)
        self._recent_list_layout.setSpacing(6)
        rec_l.addWidget(self._recent_list_host, 1)
        self._content_stack.addWidget(recent_page)

        # Page 1: Projects
        proj_page = QWidget(self._content_stack)
        pl = QVBoxLayout(proj_page)
        pl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pl.addWidget(_TemplateIllustration("cabinet", theme=theme, parent=proj_page))
        p_lbl = QLabel("Local Projects Workspace\nSave any .fcad.json design or open existing files from disk.", proj_page)
        p_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        p_lbl.setStyleSheet("font-size: 12px; color: #64748B;")
        pl.addWidget(p_lbl)
        self._content_stack.addWidget(proj_page)

        # Page 2: Samples
        samples_page = QWidget(self._content_stack)
        spl = QVBoxLayout(samples_page)
        spl.setContentsMargins(0, 6, 0, 0)
        spl.addWidget(QLabel("Parametric Samples (Click to Open)", samples_page))
        scroll = QScrollArea(samples_page)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        s_inner = QWidget(scroll)
        s_grid = QGridLayout(s_inner)
        s_grid.setContentsMargins(0, 6, 6, 6)
        s_grid.setHorizontalSpacing(14)
        s_grid.setVerticalSpacing(14)

        sample_meta = (
            ("Parametric L-Bracket", "Base flange, vertical wall, through holes, and edge fillets.", "part"),
            ("Revolved Flanged Hub", "Stepped cylindrical hub with bolt circle pattern and chamfer.", "assembly"),
            ("Lofted Duct / Nozzle", "Multi-plane parametric transition duct from square to round.", "hybrid"),
            ("Motor Mount Plate", "NEMA-style mounting plate with center bore and corner slots.", "part"),
        )
        for idx, (pname, pdesc, pkind) in enumerate(sample_meta):
            if pname in PRESETS:
                card = _SampleCard(pname, pdesc, pkind, theme=theme, parent=s_inner)
                card.activated.connect(self.preset_requested.emit)
                self._sample_cards.append(card)
                s_grid.addWidget(card, idx // 2, idx % 2)
        scroll.setWidget(s_inner)
        spl.addWidget(scroll, 1)
        self._content_stack.addWidget(samples_page)

        il.addWidget(self._content_stack, 1)
        ml.addWidget(inner, 1)
        root.addWidget(main, 1)

        self.set_recent_items([])
        self.set_theme(theme)

    def _switch_section(self, idx: int) -> None:
        self._content_stack.setCurrentIndex(idx)

    def _on_search_changed(self, text: str) -> None:
        q = text.strip().lower()
        for card in self._sample_cards:
            card.setVisible(not q or q in card.preset_name.lower())

    def set_recent_items(self, items: list[tuple[str, str, Callable[[], None]]]) -> None:
        while self._recent_list_layout.count():
            it = self._recent_list_layout.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if not items:
            empty_box = QWidget(self._recent_list_host)
            el = QVBoxLayout(empty_box)
            el.setAlignment(Qt.AlignmentFlag.AlignCenter)
            el.setSpacing(6)
            art = _TemplateIllustration("cabinet", theme=self._theme, parent=empty_box)
            art.setFixedSize(140, 100)
            el.addWidget(art, 0, Qt.AlignmentFlag.AlignCenter)
            t1 = QLabel("There is nothing here yet.", empty_box)
            t1.setAlignment(Qt.AlignmentFlag.AlignCenter)
            t1.setStyleSheet("font-size: 13px; font-weight: 600;")
            el.addWidget(t1)
            t2 = QLabel("To get started, create or open a document.", empty_box)
            t2.setAlignment(Qt.AlignmentFlag.AlignCenter)
            t2.setStyleSheet("font-size: 11.5px; color: #64748B;")
            el.addWidget(t2)
            samples_btn = QPushButton("Open Samples", empty_box)
            samples_btn.setObjectName("primaryActionBtn")
            samples_btn.clicked.connect(lambda: (self._nav_samples.setChecked(True), self._switch_section(2)))
            el.addWidget(samples_btn, 0, Qt.AlignmentFlag.AlignCenter)
            self._recent_list_layout.addStretch(1)
            self._recent_list_layout.addWidget(empty_box)
            self._recent_list_layout.addStretch(1)
            return

        for title, subtitle, cb in items:
            row = QFrame(self._recent_list_host)
            row.setObjectName("homeCard")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 8, 12, 8)
            rl.addWidget(QLabel(f"<b>{title}</b>  <span style='color:#64748B;'>{subtitle}</span>", row), 1)
            open_btn = QPushButton("Open", row)
            open_btn.setObjectName("homeActionChip")
            open_btn.clicked.connect(cb)
            rl.addWidget(open_btn)
            self._recent_list_layout.addWidget(row)
        self._recent_list_layout.addStretch(1)

    def set_account(self, account_key: str) -> None:
        if account_key == "demo2":
            self._hub_btn.setText("Demo 2  •  Studio Pro  ▾")
        else:
            self._hub_btn.setText("Demo  •  Local  ▾")

    def set_theme(self, theme: ThemeMode) -> None:
        self._theme = theme
        is_light = theme == "light"
        self._search_banner.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #F3F5F8, stop:0.5 #FAFBFC, stop:1 #F1F4F8); border-bottom: 1px solid #DCDFE5;"
            if is_light
            else "background: #20242B; border-bottom: 1px solid #363C48;"
        )
        self._btn_open_side.setIcon(get_icon("open", theme, 16))
        self._btn_new_side.setIcon(get_icon("new", theme, 16))
        self._btn_new_part.setIcon(get_icon("body", theme, 15))
        self._btn_new_asm.setIcon(get_icon("assembly", theme, 15))
        self._btn_new_draw.setIcon(get_icon("drawing", theme, 15))
        self._btn_open_top.setIcon(get_icon("open", theme, 15))
        self._btn_upload.setIcon(get_icon("step", theme, 15))
        for card in self._sample_cards:
            card.set_theme(theme)
