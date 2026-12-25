"""Main application window delivering Autodesk Fusion 360 ribbon, browser, viewport, floating commands, and timeline."""

from __future__ import annotations

from pathlib import Path
import time
from typing import Any

from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QDragEnterEvent, QDropEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cad_app.accuracy import compute_fusion_accuracy
from cad_app.formats import import_2d_sketch_entities
from cad_app.kernel import (
    EvaluationResult,
    KernelError,
    MeasureResult,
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
    ChamferFeature,
    CombineFeature,
    EdgeReference,
    ExtrudeFeature,
    FaceReference,
    FilletFeature,
    HoleFeature,
    LoftFeature,
    MeshImportFeature,
    MeshOpFeature,
    MirrorFeature,
    MoveCopyFeature,
    OffsetPlaneFeature,
    PatternFeature,
    PlasticFeature,
    PrimitiveFeature,
    RevolveFeature,
    SheetMetalFeature,
    ShellFeature,
    SketchEntity,
    SketchFeature,
    SplitBodyFeature,
    StepImportFeature,
    SurfaceFeature,
    SweepFeature,
    UndoHistory,
    get_appearance,
)
from cad_app.model import CircleEntity, PolygonEntity, RectEntity
from cad_app.presets import PRESETS, make_bracket_preset
from cad_app.ui.browser_panel import BrowserPanel
from cad_app.ui.command_dialog import CommandDialog
from cad_app.ui.command_search import CommandEntry, CommandSearchDialog
from cad_app.ui.feature_dialogs import (
    CombineDialog,
    Import3DDialog,
    MeshOpDialog,
    MoveCopyDialog,
    PlasticOpDialog,
    PrimitiveDialog,
    SheetMetalDialog,
    SplitBodyDialog,
    SurfaceOpDialog,
)
from cad_app.ui.icons import get_app_logo_icon, get_app_logo_pixmap, get_icon
from cad_app.ui.inspector_panel import InspectorPanel
from cad_app.ui.marking_menu import MarkingAction, RadialMarkingMenu
from cad_app.ui.parameters_dialog import ParametersDialog
from cad_app.ui.parity_dialog import ParityGpuDialog
from cad_app.ui.specialized_views import (
    DrawingWorkspaceWidget,
    ElectronicsLibraryWidget,
    ElectronicsWorkspaceWidget,
)
from cad_app.ui.theme import ThemeMode, get_stylesheet, get_tokens
from cad_app.ui.timeline import TimelineBar
from cad_app.ui.viewport import CadViewport


from dataclasses import dataclass
from uuid import uuid4

from cad_app.ui.home_view import CREATE_TEMPLATES, CreateNewDialog, HomeDashboardWidget


@dataclass
class _DocSession:
    session_id: str
    title: str
    doc: CadDocument
    history: UndoHistory
    kind: str = "part"  # "part" | "assembly" | "hybrid" | "drawing" | "electronics" | "library"
    file_path: str | None = None
    selected_feature_id: str | None = None
    custom_widget: QWidget | None = None


class _BottomNavBar(QFrame):
    """Floating centered bottom navigation pill matching Fusion 360's canvas toolbar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("bottomNavBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(14)
        shadow.setOffset(0, 2)
        shadow.setColor(QColor(0, 0, 0, 36))
        self.setGraphicsEffect(shadow)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 3, 8, 3)
        lay.setSpacing(3)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(False)

        self.btn_orbit = self._make_btn("Orbit", checkable=True, tip="Orbit camera (left-drag)")
        self.btn_look = self._make_btn("Look At", checkable=False, tip="Look at selected face or sketch plane")
        self.btn_pan = self._make_btn("Pan", checkable=True, tip="Pan camera (left-drag)")
        self.btn_zoom = self._make_btn("Zoom", checkable=True, tip="Zoom camera (left-drag)")
        self.btn_fit = self._make_btn("Fit", checkable=False, tip="Fit model to viewport")

        self.btn_display = self._make_btn("Display", checkable=False, tip="Visual display style")
        self.btn_display.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.display_menu = QMenu(self.btn_display)
        self.btn_display.setMenu(self.display_menu)

        self.btn_material = self._make_btn("Material", checkable=False, tip="Physical material appearance")
        self.btn_material.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.material_menu = QMenu(self.btn_material)
        self.btn_material.setMenu(self.material_menu)

        self.btn_grid = self._make_btn("Grid", checkable=True, tip="Toggle reference ground grid")
        self.btn_grid.setChecked(True)

        for w in (self.btn_orbit, self.btn_look, self.btn_pan, self.btn_zoom, self.btn_fit):
            lay.addWidget(w)

        sep = QFrame()
        sep.setObjectName("ribbonDivider")
        sep.setFixedHeight(18)
        lay.addWidget(sep)

        for w in (self.btn_display, self.btn_material, self.btn_grid):
            lay.addWidget(w)

        self.adjustSize()

    def _make_btn(self, text: str, checkable: bool, tip: str) -> QToolButton:
        btn = QToolButton(self)
        btn.setObjectName("navBtn")
        btn.setText("")
        btn.setToolTip(f"{text} — {tip}" if text else tip)
        btn.setCheckable(checkable)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        btn.setFixedSize(28, 28)
        btn.setIconSize(QSize(17, 17))
        return btn

    def refresh_icons(self, mode: ThemeMode) -> None:
        self.btn_orbit.setIcon(get_icon("orbit", color_mode=mode, size=16))
        self.btn_look.setIcon(get_icon("look_at", color_mode=mode, size=16))
        self.btn_pan.setIcon(get_icon("pan", color_mode=mode, size=16))
        self.btn_zoom.setIcon(get_icon("zoom", color_mode=mode, size=16))
        self.btn_fit.setIcon(get_icon("fit", color_mode=mode, size=16))
        self.btn_display.setIcon(get_icon("display_style", color_mode=mode, size=16))
        self.btn_material.setIcon(get_icon("appearance", color_mode=mode, size=16))
        self.btn_grid.setIcon(get_icon("snap", color_mode=mode, size=16))
        self.adjustSize()


class MainWindow(QMainWindow):
    """Autodesk Fusion 360 styled Parametric CAD Studio main window."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("3D CAD — Home")
        self.setWindowIcon(get_app_logo_icon(32))
        self.resize(1380, 860)

        self._theme_mode: ThemeMode = "light"
        initial_doc = PRESETS["Empty Part"]()
        initial_doc.name = "Untitled"
        initial_doc.design_mode = "Part Design"
        self._sessions: list[_DocSession] = []
        self._active_session_id: str = ""
        self._active_account: str = "demo"
        self._home_active: bool = True

        self._doc = initial_doc
        self._history = UndoHistory(initial_doc)
        self._current_file_path: str | None = None
        self._last_result: EvaluationResult | None = None
        self._design_notes: list[str] = []
        self._notifications: list[str] = [
            "OpenCASCADE geometry kernel ready (local offline mode)",
            "Choose + New on Home or click New Part Design to start modeling",
        ]

        self._selected_face: FaceReference | None = None
        self._selected_faces: list[FaceReference] = []
        self._selected_edges: list[EdgeReference] = []
        self._selected_feature_id: str | None = None
        self._measure_items: list[dict[str, Any]] = []

        # Active sketch session backup (allows clean cancel)
        self._editing_sketch_id: str | None = None
        self._sketch_pre_edit_snapshot: dict[str, object] | None = None

        self._ribbon_icon_buttons: list[tuple[QToolButton, str, int]] = []
        self._quick_icon_buttons: list[tuple[QToolButton, str]] = []
        self._last_command_kind: str | None = None

        self._build_ui()
        self._wire_signals()
        self.setAcceptDrops(True)
        self._marking_menu = RadialMarkingMenu(self._theme_mode, self)
        self._sc_search = QShortcut(QKeySequence("S"), self)
        self._sc_search.activated.connect(lambda: self._open_command_search(from_shortcut=True))
        self._sc_import = QShortcut(QKeySequence("Ctrl+I"), self)
        self._sc_import.activated.connect(self._import_step)
        self._refresh_doc_tabs()
        self._update_workspace_tabs_visibility()
        self._apply_theme("light")
        self._rebuild(fit_camera=True)
        self._set_home_active(True)
        QTimer.singleShot(350, self._update_parity_status_chip)

    # ------------------------------------------------------------------ UI Assembly

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._build_quick_access_bar(outer)

        self._main_stack = QStackedWidget()
        outer.addWidget(self._main_stack, 1)

        # Page 0: Active 3D CAD Workspace
        workspace_page = QWidget()
        ws_layout = QVBoxLayout(workspace_page)
        ws_layout.setContentsMargins(0, 0, 0, 0)
        ws_layout.setSpacing(0)

        self._build_tabbed_ribbon(ws_layout)

        # Workspace splitter: full-width 3D Viewport + optional right Properties drawer
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setChildrenCollapsible(False)

        self._viewport = CadViewport()
        self._inspector = InspectorPanel()
        self._inspector.setVisible(False)

        self._splitter.addWidget(self._viewport)
        self._splitter.addWidget(self._inspector)
        self._splitter.setStretchFactor(0, 1)
        self._splitter.setStretchFactor(1, 0)
        ws_layout.addWidget(self._splitter, 1)

        # Floating overlays inside 3D viewport (translucent Browser + CommandDialog + Plane Bar + Comments + BottomNavBar)
        self._browser = BrowserPanel(self._viewport)
        self._command_dialog = CommandDialog(self._viewport)
        self._bottom_nav = _BottomNavBar(self._viewport)
        self._comments_pill = self._build_comments_pill(self._viewport)
        self._plane_chooser_bar = self._build_plane_chooser_bar(self._viewport)
        self._plane_chooser_bar.setVisible(False)
        self._populate_nav_menus()
        self._viewport.installEventFilter(self)

        # Bottom Parametric Timeline
        self._timeline = TimelineBar()
        ws_layout.addWidget(self._timeline)
        self._workspace_page = workspace_page
        self._main_stack.addWidget(workspace_page)

        # Page 1: Fusion-style Home Dashboard (Default Launch Screen)
        self._home_view = HomeDashboardWidget(theme=self._theme_mode)
        self._main_stack.addWidget(self._home_view)

        # Status bar
        self._status = QStatusBar()
        self.setStatusBar(self._status)
        self._lbl_status_left = QLabel("Ready")
        self._lbl_status_coords = QLabel("")
        self._lbl_status_perf = QLabel("")
        self._btn_parity_status = QToolButton()
        self._btn_parity_status.setObjectName("quickAccessBtn")
        self._btn_parity_status.setText("Fusion Match: --% | GPU")
        self._btn_parity_status.setToolTip("Click for live Fusion Match Accuracy & GPU Hardware Diagnostics")
        self._btn_parity_status.clicked.connect(self._open_parity_gpu_dialog)
        self._status.addWidget(self._lbl_status_left, 1)
        self._status.addPermanentWidget(self._lbl_status_coords)
        self._status.addPermanentWidget(self._lbl_status_perf)
        self._status.addPermanentWidget(self._btn_parity_status)

    def _build_plane_chooser_bar(self, parent: QWidget) -> QFrame:
        bar = QFrame(parent)
        bar.setObjectName("planeChooserBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(10, 5, 8, 5)
        lay.setSpacing(6)
        lbl = QLabel("Pick sketch plane in 3D or click:", bar)
        lbl.setStyleSheet("font-size: 11px; font-weight: 600; background: transparent;")
        lay.addWidget(lbl)
        for p in ("XY", "XZ", "YZ"):
            b = QPushButton(f"{p} Plane", bar)
            b.setObjectName("homeActionChip")
            b.clicked.connect(lambda _=False, plane=p: self._create_sketch_on_origin(plane))
            lay.addWidget(b)
        cancel_b = QPushButton("Cancel", bar)
        cancel_b.setObjectName("homeActionChip")
        cancel_b.clicked.connect(self._cancel_plane_pick)
        lay.addWidget(cancel_b)
        bar.adjustSize()
        return bar

    def _build_comments_pill(self, parent: QWidget) -> QFrame:
        pill = QFrame(parent)
        pill.setObjectName("commentsPill")
        lay = QHBoxLayout(pill)
        lay.setContentsMargins(8, 3, 6, 3)
        lay.setSpacing(6)
        self._btn_comments_icon = QToolButton(pill)
        self._btn_comments_icon.setObjectName("quickAccessBtn")
        self._btn_comments_icon.setFixedSize(18, 18)
        self._btn_comments_icon.setIconSize(QSize(14, 14))
        lay.addWidget(self._btn_comments_icon)
        lbl = QLabel("COMMENTS", pill)
        lbl.setStyleSheet("font-size: 10px; font-weight: 700; letter-spacing: 0.5px; background: transparent;")
        lay.addWidget(lbl)
        add_btn = QToolButton(pill)
        add_btn.setObjectName("quickAccessBtn")
        add_btn.setText("+")
        add_btn.setFixedSize(18, 18)
        add_btn.setToolTip("Add design note or inspect feature details")
        add_btn.clicked.connect(self._open_design_note)
        lay.addWidget(add_btn)
        pill.adjustSize()
        return pill

    def _make_quick_btn(
        self,
        text: str,
        icon_name: str,
        tip: str = "",
        slot=None,
        checkable: bool = False,
        shortcut: QKeySequence | QKeySequence.StandardKey | None = None,
    ) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("quickAccessBtn")
        btn.setText(text)
        btn.setToolTip(tip or text)
        btn.setCheckable(checkable)
        btn.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon if text else Qt.ToolButtonStyle.ToolButtonIconOnly
        )
        btn.setIconSize(QSize(16, 16))
        if shortcut is not None:
            btn.setShortcut(shortcut)
        if slot is not None:
            btn.clicked.connect(slot)
        self._quick_icon_buttons.append((btn, icon_name))
        return btn

    def _build_quick_access_bar(self, parent_layout: QVBoxLayout) -> None:
        bar = QFrame()
        bar.setObjectName("topUtilityBar")
        bar.setFixedHeight(36)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(10, 3, 10, 0)
        lay.setSpacing(4)

        # 3D CAD Emblem + Brand
        brand_logo = QLabel()
        brand_logo.setPixmap(get_app_logo_pixmap(20))
        brand_logo.setFixedSize(20, 20)
        lay.addWidget(brand_logo)

        self._lbl_brand = QLabel("3D CAD")
        self._lbl_brand.setStyleSheet("font-weight: 700; font-size: 12px; padding: 0 4px;")
        lay.addWidget(self._lbl_brand)

        self._btn_home = self._make_quick_btn(
            "", "home", "Home Dashboard (Browse templates & presets)", self._toggle_home_view, checkable=True
        )
        lay.addWidget(self._btn_home)

        self._btn_data_panel = self._make_quick_btn(
            "", "data_panel", "Show / Hide Floating Browser", self._toggle_browser_visibility, checkable=True
        )
        self._btn_data_panel.setChecked(True)
        lay.addWidget(self._btn_data_panel)

        self._btn_file_menu = self._make_quick_btn("File ▾", "file_doc", "File, Templates & CAD Export")
        self._btn_file_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        file_menu = QMenu(self._btn_file_menu)
        file_menu.addAction("New Design...", self._open_create_new_dialog, QKeySequence.StandardKey.New)
        file_menu.addAction("Open Project (.fcad.json)...", self._open_project, QKeySequence.StandardKey.Open)
        file_menu.addAction("Save Project...", self._save_project, QKeySequence.StandardKey.Save)
        ex_sub = file_menu.addMenu("Examples")
        for name in PRESETS:
            ex_sub.addAction(name, lambda n=name: self._load_preset(n))
        file_menu.addSeparator()
        file_menu.addAction("Import 3D (.stl/.obj/.3mf/.step/.iges/.brep)... [Ctrl+I]", self._import_step)
        file_menu.addAction("Import 2D Sketch (.dxf/.svg)...", self._import_2d_sketch)
        file_menu.addSeparator()
        file_menu.addAction("Export STL Mesh (.stl)...", self._export_stl)
        file_menu.addAction("Export 3MF Package (.3mf)...", self._export_3mf)
        file_menu.addAction("Export OBJ Mesh (.obj)...", self._export_obj)
        file_menu.addAction("Export STEP Solid (.step)...", self._export_step)
        file_menu.addAction("Export IGES Solid (.iges)...", self._export_iges)
        file_menu.addAction("Export BREP Solid (.brep)...", self._export_brep)
        file_menu.addAction("Export 2D DXF (.dxf)...", self._export_dxf)
        file_menu.addSeparator()
        file_menu.addAction("Command Toolbox (S)...", self._open_command_search)
        file_menu.addAction("Fusion Match Accuracy & GPU Report...", self._open_parity_gpu_dialog)
        self._btn_file_menu.setMenu(file_menu)
        lay.addWidget(self._btn_file_menu)

        lay.addWidget(
            self._make_quick_btn("", "save", "Save Project", self._save_project)
        )

        self._btn_undo = self._make_quick_btn(
            "", "undo", "Undo (Ctrl+Z)", self._undo, shortcut=QKeySequence.StandardKey.Undo
        )
        self._btn_redo = self._make_quick_btn(
            "", "redo", "Redo (Ctrl+Y)", self._redo, shortcut=QKeySequence.StandardKey.Redo
        )
        lay.addWidget(self._btn_undo)
        lay.addWidget(self._btn_redo)

        sep1 = QFrame()
        sep1.setObjectName("ribbonDivider")
        sep1.setFixedHeight(18)
        lay.addWidget(sep1)

        # Multi-document Fusion tab strip + '+' Create New button
        self._doc_tabs_host = QWidget()
        self._doc_tabs_layout = QHBoxLayout(self._doc_tabs_host)
        self._doc_tabs_layout.setContentsMargins(4, 2, 4, 0)
        self._doc_tabs_layout.setSpacing(4)
        lay.addWidget(self._doc_tabs_host)

        self._btn_add_doc = QToolButton()
        self._btn_add_doc.setObjectName("docAddBtn")
        self._btn_add_doc.setText("+")
        self._btn_add_doc.setToolTip("New Design (What do you want to create?)")
        self._btn_add_doc.setFixedSize(24, 24)
        self._btn_add_doc.clicked.connect(self._open_create_new_dialog)
        lay.addWidget(self._btn_add_doc)

        lay.addStretch(1)

        self._lbl_doc_badge = QLabel("Home")
        self._lbl_doc_badge.setStyleSheet("font-weight: 600; font-size: 11px; padding: 0 6px;")
        self._lbl_doc_badge.setVisible(False)
        lay.addWidget(self._lbl_doc_badge)

        # Compact Light/Dark theme pill button + Fusion-style top-right utility icon bar
        self._btn_theme = QToolButton()
        self._btn_theme.setObjectName("themeToggleBtn")
        self._btn_theme.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._btn_theme.setIconSize(QSize(14, 14))
        self._btn_theme.setFixedHeight(24)
        self._btn_theme.setToolTip("Switch between macOS Light and Windows 11 Dark Studio")
        self._btn_theme.clicked.connect(self._toggle_theme)
        lay.addWidget(self._btn_theme)

        self._btn_properties = self._make_quick_btn(
            "", "parameters", "Show / Hide Right Properties Drawer", self._toggle_properties_drawer, checkable=True
        )
        self._btn_properties.setFixedSize(26, 26)
        lay.addWidget(self._btn_properties)

        self._btn_status_clock = self._make_quick_btn(
            "", "status_clock", "Kernel & Job Status", None
        )
        self._btn_status_clock.setFixedSize(26, 26)
        self._btn_status_clock.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        status_menu = QMenu(self._btn_status_clock)
        status_menu.addAction("Working Offline — Local OpenCASCADE Engine")
        status_menu.addSeparator()
        status_menu.addAction("Recompute Active Model", lambda: self._rebuild(fit_camera=False))
        self._btn_status_clock.setMenu(status_menu)
        lay.addWidget(self._btn_status_clock)

        self._btn_notifications = self._make_quick_btn(
            "", "notifications", "Notifications", None
        )
        self._btn_notifications.setFixedSize(26, 26)
        self._btn_notifications.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._notif_menu = QMenu(self._btn_notifications)
        self._btn_notifications.setMenu(self._notif_menu)
        self._notif_menu.aboutToShow.connect(self._populate_notifications_menu)
        lay.addWidget(self._btn_notifications)

        self._btn_help = self._make_quick_btn(
            "", "help_circle", "Keyboard Shortcuts & Quick Help", self._show_shortcuts_help
        )
        self._btn_help.setFixedSize(26, 26)
        lay.addWidget(self._btn_help)

        self._btn_account = QToolButton()
        self._btn_account.setText("D1")
        self._btn_account.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self._btn_account.setFixedSize(26, 26)
        self._btn_account.setToolTip("Account: Demo — Click to switch Demo / Demo 2")
        self._btn_account.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        acct_menu = QMenu(self._btn_account)
        acct_grp = QActionGroup(self)
        acct_grp.setExclusive(True)
        self._act_demo1 = acct_menu.addAction("Demo  (Local Workspace)", lambda: self._switch_account("demo"))
        self._act_demo1.setCheckable(True)
        self._act_demo1.setChecked(True)
        self._act_demo2 = acct_menu.addAction("Demo 2  (Studio Pro)", lambda: self._switch_account("demo2"))
        self._act_demo2.setCheckable(True)
        acct_grp.addAction(self._act_demo1)
        acct_grp.addAction(self._act_demo2)
        acct_menu.addSeparator()
        acct_menu.addAction("Toggle Light / Dark Studio", self._toggle_theme)
        self._btn_account.setMenu(acct_menu)
        self._btn_account.setStyleSheet(
            "QToolButton { background-color: #16A34A; color: #FFFFFF; font-size: 10px;"
            " font-weight: 700; border: none; border-radius: 13px; padding: 0px; margin: 0px; }"
            "QToolButton::menu-indicator { image: none; width: 0px; }"
            "QToolButton:hover { background-color: #15803D; }"
        )
        lay.addWidget(self._btn_account)

        parent_layout.addWidget(bar)

    def _make_ribbon_btn(
        self,
        label: str,
        icon_name: str,
        tip: str,
        slot=None,
        checkable: bool = False,
        checked: bool = False,
        obj_name: str = "ribbonBtn",
        text_under: bool = False,
    ) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName(obj_name)
        btn.setText(label)
        btn.setToolTip(f"{label} — {tip}")
        btn.setCheckable(checkable)
        btn.setChecked(checked)
        if text_under:
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            icon_px = 20
            btn.setIconSize(QSize(icon_px, icon_px))
            btn.setMinimumWidth(52)
            btn.setFixedHeight(46)
        else:
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            icon_px = 30
            btn.setIconSize(QSize(icon_px, icon_px))
            btn.setFixedSize(36, 38)
        if slot is not None:
            btn.clicked.connect(slot)
        self._ribbon_icon_buttons.append((btn, icon_name, icon_px))
        return btn

    def _make_ribbon_group(
        self, title: str, widgets: list[QWidget], menu: QMenu | None = None
    ) -> QWidget:
        grp = QWidget()
        v = QVBoxLayout(grp)
        v.setContentsMargins(6, 2, 6, 1)
        v.setSpacing(1)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(3)
        row.addStretch(1)
        for w in widgets:
            row.addWidget(w)
        row.addStretch(1)
        v.addLayout(row)
        if menu is not None:
            btn = QToolButton(grp)
            btn.setObjectName("ribbonGroupBtn")
            btn.setText(title)
            btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            btn.setMenu(menu)
            v.addWidget(btn, 0, Qt.AlignmentFlag.AlignCenter)
        else:
            lbl = QLabel(title)
            lbl.setObjectName("ribbonGroupLabel")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(lbl)
        return grp

    def _build_menu(self, entries: list[tuple[str, str, Any]]) -> QMenu:
        menu = QMenu(self)
        for label, icon_name, cb in entries:
            if label == "---":
                menu.addSeparator()
            else:
                menu.addAction(get_icon(icon_name, self._theme_mode, 16), label, cb)
        return menu

    def _build_tabbed_ribbon(self, parent_layout: QVBoxLayout) -> None:
        ribbon = QFrame()
        ribbon.setObjectName("ribbonBar")
        outer_row = QHBoxLayout(ribbon)
        outer_row.setContentsMargins(10, 4, 8, 4)
        outer_row.setSpacing(10)

        # Tall Fusion left workspace switcher button ('DESIGN ▾')
        self._btn_workspace = QToolButton()
        self._btn_workspace.setObjectName("workspaceBtn")
        self._btn_workspace.setText("DESIGN ▾")
        self._btn_workspace.setFixedSize(78, 56)
        self._btn_workspace.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        ws_menu = QMenu(self._btn_workspace)
        ws_menu.addAction("Solid Modeling", lambda: self._switch_ribbon_tab(0))
        ws_menu.addAction("Surface Modeling", lambda: self._switch_ribbon_tab(2))
        ws_menu.addAction("Mesh (ParaMesh)", lambda: self._switch_ribbon_tab(3))
        ws_menu.addAction("Sheet Metal", lambda: self._switch_ribbon_tab(4))
        ws_menu.addAction("Plastic", lambda: self._switch_ribbon_tab(5))
        ws_menu.addAction("Assembly", lambda: self._switch_ribbon_tab(6))
        ws_menu.addSeparator()
        ws_menu.addAction("2D Drawing from Model...", self._create_drawing_from_active)
        ws_menu.addAction("New Design...", self._open_create_new_dialog)
        self._btn_workspace.setMenu(ws_menu)
        outer_row.addWidget(self._btn_workspace)

        rv = QVBoxLayout()
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(0)

        # Tab strip (all Fusion persistent tabs + contextual green SKETCH)
        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(2, 0, 2, 0)
        tab_row.setSpacing(4)

        def _make_tab(text: str, idx: int, is_sketch: bool = False) -> QToolButton:
            tb = QToolButton()
            tb.setObjectName("ribbonTabSketchBtn" if is_sketch else "ribbonTabBtn")
            tb.setText(text)
            tb.setCheckable(True)
            tb.clicked.connect(lambda _=False, i=idx: self._switch_ribbon_tab(i))
            return tb

        self._tab_solid = _make_tab("SOLID", 0)
        self._tab_solid.setChecked(True)
        self._tab_surface = _make_tab("SURFACE", 2)
        self._tab_mesh = _make_tab("MESH", 3)
        self._tab_sheet = _make_tab("SHEET METAL", 4)
        self._tab_plastic = _make_tab("PLASTIC", 5)
        self._tab_assembly = _make_tab("ASSEMBLY", 6)
        self._tab_manage = _make_tab("MANAGE", 7)
        self._tab_utilities = _make_tab("UTILITIES", 8)
        self._tab_mbd = _make_tab("MODEL-BASED DEFINITION", 9)
        self._tab_automation = _make_tab("AUTOMATION", 10)
        self._tab_sketch = _make_tab("SKETCH", 1, is_sketch=True)
        self._tab_sketch.setVisible(False)

        self._all_ribbon_tabs: dict[int, QToolButton] = {
            0: self._tab_solid,
            1: self._tab_sketch,
            2: self._tab_surface,
            3: self._tab_mesh,
            4: self._tab_sheet,
            5: self._tab_plastic,
            6: self._tab_assembly,
            7: self._tab_manage,
            8: self._tab_utilities,
            9: self._tab_mbd,
            10: self._tab_automation,
        }

        for idx in (0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 1):
            tab_row.addWidget(self._all_ribbon_tabs[idx])
        tab_row.addStretch(1)

        self._btn_top_finish_sketch = QPushButton("✓ Finish Sketch")
        self._btn_top_finish_sketch.setObjectName("finishSketchBtn")
        self._btn_top_finish_sketch.setFixedHeight(24)
        self._btn_top_finish_sketch.setVisible(False)
        self._btn_top_finish_sketch.clicked.connect(self._finish_sketch)
        tab_row.addWidget(self._btn_top_finish_sketch)

        rv.addLayout(tab_row)

        # Ribbon content stack (indices 0..10 match _all_ribbon_tabs keys)
        self._ribbon_stack = QStackedWidget()
        self._ribbon_stack.setFixedHeight(66)
        rv.addWidget(self._ribbon_stack)

        # Shared dropdown menus used across SOLID/SURFACE/MESH/ASSEMBLY groups
        create_full_menu = self._build_menu([
            ("Create Sketch", "sketch", self._start_create_sketch),
            ("---", "", None),
            ("Extrude", "extrude", lambda: self._open_extrude_dialog(None)),
            ("Revolve", "revolve", lambda: self._open_revolve_dialog(None)),
            ("Sweep", "sweep", lambda: self._open_sweep_dialog(None)),
            ("Loft", "loft", lambda: self._open_loft_dialog(None)),
            ("---", "", None),
            ("Hole", "hole", lambda: self._open_hole_dialog(None)),
            ("Rectangular / Circular Pattern", "pattern", lambda: self._open_pattern_dialog(None)),
            ("Mirror", "mirror", lambda: self._open_mirror_dialog(None)),
            ("---", "", None),
            ("Primitive (Box / Cyl / Sphere / Torus)...", "box", lambda: self._open_primitive_dialog("box")),
            ("Quick Box Primitive (40×30×24)", "box", self._create_primitive_box),
            ("Quick Cylinder Primitive (Ø30×30)", "cylinder", self._create_primitive_cylinder),
            ("Sheet Metal Flange...", "flange", lambda: self._open_sheet_metal_dialog("flange")),
            ("Import 2D Sketch (.dxf / .svg)...", "sketch", self._import_2d_sketch),
        ])
        modify_full_menu = self._build_menu([
            ("Fillet", "fillet", lambda: self._open_edge_op_dialog("fillet", None)),
            ("Chamfer", "chamfer", lambda: self._open_edge_op_dialog("chamfer", None)),
            ("Shell", "shell", lambda: self._open_shell_dialog(None)),
            ("Combine (Join / Cut / Intersect)...", "combine", lambda: self._open_combine_dialog("cut")),
            ("Split Body...", "split_body", self._open_split_body_dialog),
            ("Move / Copy Bodies...", "move", self._open_move_copy_dialog),
            ("---", "", None),
            ("Appearance / Material", "appearance", self._open_appearance_dialog),
            ("Change Parameters (fx)", "parameters", self._open_parameters_dialog),
        ])
        construct_menu = self._build_menu([
            ("Offset Plane from XY", "offset_plane", lambda: self._open_offset_plane_dialog("XY", None)),
            ("Offset Plane from XZ", "offset_plane", lambda: self._open_offset_plane_dialog("XZ", None)),
            ("Offset Plane from YZ", "offset_plane", lambda: self._open_offset_plane_dialog("YZ", None)),
        ])
        inspect_menu = self._build_menu([
            ("Measure", "measure", self._open_measure_dialog),
            ("Section Analysis (Clip Plane)", "section_analysis", lambda: self._set_visual_style("section_analysis")),
            ("Zebra Reflection Analysis", "zebra_analysis", lambda: self._set_visual_style("zebra")),
            ("Draft Angle Analysis", "draft_analysis", lambda: self._set_visual_style("draft")),
            ("Curvature Map Analysis", "curvature_comb", lambda: self._set_visual_style("curvature")),
            ("---", "", None),
            ("Physical Appearance", "appearance", self._open_appearance_dialog),
            ("Shaded with Edges", "display_style", lambda: self._set_visual_style("shaded_edges")),
            ("Wireframe", "display_style", lambda: self._set_visual_style("wireframe")),
            ("---", "", None),
            ("Fusion Parity & GPU Diagnostics...", "configure_1", self._open_parity_gpu_dialog),
        ])
        insert_menu = self._build_menu([
            ("Import 3D (.stl / .obj / .3mf / .step / .iges / .brep)...", "import_step", self._import_step),
            ("Import 2D Sketch (.dxf / .svg)...", "sketch", self._import_2d_sketch),
            ("---", "", None),
            ("Insert Parametric L-Bracket", "body", lambda: self._load_preset("Parametric L-Bracket")),
            ("Insert Revolved Hub", "revolve", lambda: self._load_preset("Revolved Flanged Hub")),
            ("Insert Motor Plate", "pattern", lambda: self._load_preset("Motor Mount Plate")),
        ])
        export_menu = self._build_menu([
            ("Export STL (.stl)...", "mesh_export", self._export_stl),
            ("Export 3MF (.3mf)...", "mesh_export", self._export_3mf),
            ("Export Wavefront OBJ (.obj)...", "mesh_export", self._export_obj),
            ("---", "", None),
            ("Export STEP (.step)...", "insert_derive", self._export_step),
            ("Export IGES (.iges)...", "insert_derive", self._export_iges),
            ("Export OpenCASCADE BREP (.brep)...", "insert_derive", self._export_brep),
            ("Export Active Sketch DXF (.dxf)...", "sketch", self._export_dxf),
        ])
        select_menu = self._build_menu([
            ("Default Selection Mode", "select", lambda: self._set_select_mode("default")),
            ("Pick Edges Mode", "fillet", lambda: self._set_select_mode("pick_edges")),
            ("Clear Selection", "cancel", self._clear_all_selections),
            ("Fit View to Model", "fit", lambda: self._viewport.fit_scene()),
        ])

        def _add_trailing_panels(
            row_layout: QHBoxLayout,
            include_assemble: bool = True,
            include_export: bool = False,
        ) -> None:
            row_layout.addWidget(self._make_ribbon_divider())
            row_layout.addWidget(self._make_ribbon_group("CONFIGURE ▾", [
                self._make_ribbon_btn("Parameters", "configure_1", "Configure Parametric Expressions (fx)", self._open_parameters_dialog),
                self._make_ribbon_btn("Parity & GPU", "configure_2", "Fusion Match Accuracy & RTX GPU Report", self._open_parity_gpu_dialog),
                self._make_ribbon_btn("Recompute", "configure_3", "Update Configured Geometry", lambda: self._rebuild(fit_camera=False)),
            ]))
            row_layout.addWidget(self._make_ribbon_divider())
            row_layout.addWidget(self._make_ribbon_group("CONSTRUCT ▾", [
                self._make_ribbon_btn("Offset Plane", "construct_planes", "Construct Offset Plane", lambda: self._open_offset_plane_dialog("XY", None)),
            ], menu=construct_menu))
            row_layout.addWidget(self._make_ribbon_divider())
            row_layout.addWidget(self._make_ribbon_group("INSPECT ▾", [
                self._make_ribbon_btn("Measure", "measure", "Measure Distance, Angle, Area", self._open_measure_dialog),
                self._make_ribbon_btn("Section Analysis", "section_analysis", "GLSL Section Clip Plane Analysis", lambda: self._set_visual_style("section_analysis")),
            ], menu=inspect_menu))
            row_layout.addWidget(self._make_ribbon_divider())
            row_layout.addWidget(self._make_ribbon_group("INSERT ▾", [
                self._make_ribbon_btn("Import 3D", "import_step", "Import STL, OBJ, 3MF, STEP, IGES, BREP (Ctrl+I)", self._import_step),
                self._make_ribbon_btn("Appearance", "insert_canvas", "Assign Physical Surface Material", self._open_appearance_dialog),
                self._make_ribbon_btn("Insert Mesh", "insert_mesh", "Import Triangle Mesh (.stl / .obj / .3mf)", self._import_step),
            ], menu=insert_menu))
            if include_assemble:
                row_layout.addWidget(self._make_ribbon_divider())
                row_layout.addWidget(self._make_ribbon_group("ASSEMBLE ▾", [
                    self._make_ribbon_btn("New Component", "assembly", "Add Assembly / Sample Part", lambda: self._load_preset("Revolved Flanged Hub")),
                ], menu=insert_menu))
            row_layout.addWidget(self._make_ribbon_divider())
            row_layout.addWidget(self._make_ribbon_group("SELECT ▾", [
                self._make_ribbon_btn("Select", "select", "Selection Filters & Fit View", lambda: self._set_select_mode("default")),
            ], menu=select_menu))
            if include_export:
                row_layout.addWidget(self._make_ribbon_divider())
                row_layout.addWidget(self._make_ribbon_group("EXPORT ▾", [
                    self._make_ribbon_btn("Export Mesh", "mesh_export", "Export Mesh (.stl / .obj / .3mf / .step)", self._export_stl),
                ], menu=export_menu))

        # ---- Page 0: SOLID ----
        solid_page = QWidget()
        sl = QHBoxLayout(solid_page)
        sl.setContentsMargins(2, 0, 2, 0)
        sl.setSpacing(2)
        sl.addWidget(self._make_ribbon_group("CREATE ▾", [
            self._make_ribbon_btn("Create Sketch", "sketch", "Create 2D Sketch on Plane or Face", self._start_create_sketch),
            self._make_ribbon_btn("Extrude", "extrude", "Extrude Sketch Profile (E)", lambda: self._open_extrude_dialog(None)),
            self._make_ribbon_btn("Revolve", "revolve", "Revolve Profile Around Axis", lambda: self._open_revolve_dialog(None)),
            self._make_ribbon_btn("Hole", "hole", "Create Simple / Countersink / Counterbore Hole", lambda: self._open_hole_dialog(None)),
            self._make_ribbon_btn("Pattern", "pattern", "Rectangular or Circular Pattern", lambda: self._open_pattern_dialog(None)),
            self._make_ribbon_btn("Primitive", "create_form", "Create Box / Cylinder / Sphere / Torus Primitive", lambda: self._open_primitive_dialog("box")),
        ], menu=create_full_menu))
        sl.addWidget(self._make_ribbon_divider())
        sl.addWidget(self._make_ribbon_group("MODIFY ▾", [
            self._make_ribbon_btn("Press Pull", "press_pull", "Press Pull / Offset Solid Extrude", lambda: self._open_extrude_dialog(None)),
            self._make_ribbon_btn("Fillet", "fillet", "Round Selected Edges", lambda: self._open_edge_op_dialog("fillet", None)),
            self._make_ribbon_btn("Chamfer", "chamfer", "Bevel Selected Edges", lambda: self._open_edge_op_dialog("chamfer", None)),
            self._make_ribbon_btn("Combine", "combine", "Boolean Join / Cut / Intersect Bodies", lambda: self._open_combine_dialog("cut")),
            self._make_ribbon_btn("Shell", "shell", "Hollow Body with Wall Thickness", lambda: self._open_shell_dialog(None)),
            self._make_ribbon_btn("Split Body", "split_body", "Split Solid Across Origin / Offset Plane", self._open_split_body_dialog),
            self._make_ribbon_btn("Move / Copy", "move", "Move / Rotate / Copy Solid or Mesh Body", self._open_move_copy_dialog),
            self._make_ribbon_btn("Parameters", "rules_table", "Manage Parameters & Expressions", self._open_parameters_dialog),
        ], menu=modify_full_menu))
        _add_trailing_panels(sl)
        sl.addStretch(1)
        self._ribbon_stack.addWidget(solid_page)

        # ---- Page 1: Contextual SKETCH workspace ----
        sketch_page = QWidget()
        kl = QHBoxLayout(sketch_page)
        kl.setContentsMargins(2, 0, 2, 0)
        kl.setSpacing(2)

        self._sketch_tool_group = QButtonGroup(self)
        self._sketch_tool_group.setExclusive(True)
        self._sketch_tool_buttons: dict[str, QToolButton] = {}
        sk_create_widgets: list[QWidget] = []
        for tool_id, label, icon_name, tip in (
            ("select", "Select", "select", "Select sketch entity"),
            ("rect_2pt", "2-Pt Rect", "rect_2pt", "2-Point Rectangle"),
            ("rect_center", "Center Rect", "rect_center", "Center Rectangle"),
            ("circle", "Circle", "circle", "Center Diameter Circle"),
            ("slot", "Slot", "slot", "Center-to-Center Slot"),
            ("ngon", "Polygon", "ngon", "Circumscribed Polygon"),
            ("polyline", "Line", "polyline", "Line / Polyline (double-click or Enter to close)"),
        ):
            btn = self._make_ribbon_btn(
                label,
                icon_name,
                tip,
                slot=lambda _=False, t=tool_id: self._set_sketch_tool(t),
                checkable=True,
                checked=(tool_id == "rect_2pt"),
                text_under=True,
            )
            self._sketch_tool_group.addButton(btn)
            self._sketch_tool_buttons[tool_id] = btn
            sk_create_widgets.append(btn)

        self._spin_sides = QSpinBox()
        self._spin_sides.setButtonSymbols(QSpinBox.ButtonSymbols.PlusMinus)
        self._spin_sides.setRange(3, 24)
        self._spin_sides.setValue(6)
        self._spin_sides.setToolTip("Polygon sides")
        self._spin_sides.setFixedWidth(64)
        sk_create_widgets.append(self._spin_sides)

        btn_proj = self._make_ribbon_btn(
            "Project", "project_face", "Project Solid Face Edges into Sketch", self._project_face_into_sketch, text_under=True
        )
        sk_create_widgets.append(btn_proj)
        kl.addWidget(self._make_ribbon_group("SKETCH CREATE", sk_create_widgets))
        kl.addWidget(self._make_ribbon_divider())

        self._btn_snap = self._make_ribbon_btn(
            "Snap", "snap", "Toggle Sketch Grid Snap", self._update_snap_settings, checkable=True, checked=True, text_under=True
        )
        self._spin_snap = QDoubleSpinBox()
        self._spin_snap.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.PlusMinus)
        self._spin_snap.setRange(0.5, 50.0)
        self._spin_snap.setValue(5.0)
        self._spin_snap.setSuffix(" mm")
        self._spin_snap.setFixedWidth(92)
        self._spin_snap.valueChanged.connect(self._update_snap_settings)

        btn_look = self._make_ribbon_btn(
            "Look At", "look_at", "Align Camera to Sketch Plane", lambda: self._viewport.look_at_sketch_plane(), text_under=True
        )
        kl.addWidget(self._make_ribbon_group("OPTIONS", [self._btn_snap, self._spin_snap, btn_look]))
        kl.addWidget(self._make_ribbon_divider())

        btn_fin = self._make_ribbon_btn(
            "Finish", "finish_sketch", "Finish Sketch", self._finish_sketch, obj_name="finishSketchBtn", text_under=True
        )
        btn_fin.setMinimumWidth(68)
        btn_can = self._make_ribbon_btn(
            "Cancel", "cancel", "Cancel Sketch Edits", self._cancel_sketch, text_under=True
        )
        kl.addWidget(self._make_ribbon_group("FINISH", [btn_fin, btn_can]))
        kl.addStretch(1)
        self._ribbon_stack.addWidget(sketch_page)

        # ---- Page 2: SURFACE ----
        surface_page = QWidget()
        sf = QHBoxLayout(surface_page)
        sf.setContentsMargins(2, 0, 2, 0)
        sf.setSpacing(2)
        sf.addWidget(self._make_ribbon_group("CREATE ▾", [
            self._make_ribbon_btn("Create Sketch", "sketch", "Create 2D Profile Sketch", self._start_create_sketch),
            self._make_ribbon_btn("Surface Extrude", "surf_extrude", "Extrude Surface Profile", lambda: self._open_extrude_dialog(None)),
            self._make_ribbon_btn("Surface Revolve", "surf_revolve", "Revolve Open Surface", lambda: self._open_revolve_dialog(None)),
            self._make_ribbon_btn("Surface Sweep", "surf_sweep", "Sweep Surface Along Path", lambda: self._open_sweep_dialog(None)),
            self._make_ribbon_btn("Surface Loft", "surf_loft", "Loft Between Surface Profiles", lambda: self._open_loft_dialog(None)),
            self._make_ribbon_btn("Patch Surface", "create_form", "Fill / Patch Active Sketch Loop", lambda: self._open_surface_dialog("patch")),
        ], menu=create_full_menu))
        sf.addWidget(self._make_ribbon_divider())
        sf.addWidget(self._make_ribbon_group("MODIFY ▾", [
            self._make_ribbon_btn("Stitch", "surf_stitch", "Stitch / Sew Surface Faces into Solid", lambda: self._open_surface_dialog("stitch")),
            self._make_ribbon_btn("Patch", "surf_unstitch", "Patch Open Boundary", lambda: self._open_surface_dialog("patch")),
            self._make_ribbon_btn("Trim", "surf_trim", "Trim Surface Across Offset / Cut", lambda: self._open_surface_dialog("trim")),
            self._make_ribbon_btn("Thicken", "surf_extend", "Thicken Surface / Offset Shell Wall", lambda: self._open_surface_dialog("thicken")),
            self._make_ribbon_btn("Extend", "rules_table", "Extend Surface Profile Along Normal", lambda: self._open_surface_dialog("extend")),
        ], menu=modify_full_menu))
        _add_trailing_panels(sf)
        sf.addStretch(1)
        self._ribbon_stack.addWidget(surface_page)

        # ---- Page 3: MESH (ParaMesh) ----
        mesh_page = QWidget()
        mh = QHBoxLayout(mesh_page)
        mh.setContentsMargins(2, 0, 2, 0)
        mh.setSpacing(2)
        mesh_create_menu = self._build_menu([
            ("Import Mesh (.stl / .obj / .3mf)...", "mesh_insert", self._import_step),
            ("Tessellate BRep -> Triangle Mesh...", "mesh_tessellate", lambda: self._open_mesh_op_dialog("tessellate")),
            ("Create Box Primitive", "box", lambda: self._open_primitive_dialog("box")),
            ("Create Sphere Primitive", "cylinder", lambda: self._open_primitive_dialog("sphere")),
        ])
        mh.addWidget(self._make_ribbon_group("CREATE ▾", [
            self._make_ribbon_btn("Insert Mesh", "mesh_insert", "Import STL, OBJ, or 3MF Triangle Mesh", self._import_step),
            self._make_ribbon_btn("Tessellate", "mesh_tessellate", "Tessellate BRep Solid into Editable Mesh", lambda: self._open_mesh_op_dialog("tessellate")),
            self._make_ribbon_btn("Mesh Section", "mesh_section", "GLSL Section Plane Cut View", lambda: self._set_visual_style("section_analysis")),
        ], menu=mesh_create_menu))
        mh.addWidget(self._make_ribbon_divider())
        mh.addWidget(self._make_ribbon_group("PREPARE ▾", [
            self._make_ribbon_btn("Repair Mesh", "mesh_repair", "Fix Winding, Degenerate Tris & Recompute Normals", lambda: self._open_mesh_op_dialog("repair")),
            self._make_ribbon_btn("Face Groups", "mesh_face_groups", "Shaded Face Groups & Edges", lambda: self._set_visual_style("shaded_edges")),
            self._make_ribbon_btn("Primitive", "mesh_direct_edit", "Create Parametric Mesh/Solid Source", lambda: self._open_primitive_dialog("sphere")),
        ]))
        mh.addWidget(self._make_ribbon_divider())
        mh.addWidget(self._make_ribbon_group("MODIFY ▾", [
            self._make_ribbon_btn("Combine Mesh", "mesh_combine", "Combine / Boolean Bodies", lambda: self._open_combine_dialog("join")),
            self._make_ribbon_btn("Reduce", "mesh_reduce", "Decimate & Reduce Mesh Triangle Count", lambda: self._open_mesh_op_dialog("reduce")),
            self._make_ribbon_btn("Smooth", "mesh_tessellate", "LaplacianTaubin Mesh Smoothing", lambda: self._open_mesh_op_dialog("smooth")),
            self._make_ribbon_btn("Convert Mesh", "body", "Convert Triangle Mesh into OpenCASCADE BRep Solid", lambda: self._open_mesh_op_dialog("convert_brep")),
            self._make_ribbon_btn("Shell / Hollow", "mesh_repair", "Hollow Wall Thickness", lambda: self._open_shell_dialog(None)),
            self._make_ribbon_btn("Move / Copy", "move", "Translate / Rotate Mesh or BRep Body", self._open_move_copy_dialog),
            self._make_ribbon_btn("Plane Cut", "mesh_plane_cut", "Slice Triangle Mesh with Plane", lambda: self._open_mesh_op_dialog("plane_cut")),
        ]))
        _add_trailing_panels(mh, include_assemble=True, include_export=True)
        mh.addStretch(1)
        self._ribbon_stack.addWidget(mesh_page)

        # ---- Page 4: SHEET METAL ----
        sheet_page = QWidget()
        sm = QHBoxLayout(sheet_page)
        sm.setContentsMargins(2, 0, 2, 0)
        sm.setSpacing(2)
        sm.addWidget(self._make_ribbon_group("CREATE ▾", [
            self._make_ribbon_btn("Create Sketch", "sketch", "Sketch Sheet Metal Profile", self._start_create_sketch),
            self._make_ribbon_btn("Flange", "sheet_flange", "Create Parametric L-Flange / Sheet Part", lambda: self._open_sheet_metal_dialog("flange")),
            self._make_ribbon_btn("Hem", "sheet_flange", "Create Rolled Sheet Metal Hem", lambda: self._open_sheet_metal_dialog("hem")),
            self._make_ribbon_btn("L-Bracket Preset", "shell", "Load L-Bracket Sheet Metal Starter", lambda: self._load_preset("Parametric L-Bracket")),
        ]))
        sm.addWidget(self._make_ribbon_divider())
        sm.addWidget(self._make_ribbon_group("MODIFY ▾", [
            self._make_ribbon_btn("Unfold", "configure_1", "Compute K-Factor Flat Pattern & Dimensions", lambda: self._open_sheet_metal_dialog("unfold")),
            self._make_ribbon_btn("2D Drawing", "sheet_refold", "Inspect Orthographic Sheet Drawing", self._create_drawing_from_active),
            self._make_ribbon_btn("Bend Fillet", "sheet_corner", "Add Bend Radius Fillet", lambda: self._open_edge_op_dialog("fillet", None)),
            self._make_ribbon_btn("Chamfer", "chamfer", "Corner Relief Chamfer", lambda: self._open_edge_op_dialog("chamfer", None)),
            self._make_ribbon_btn("Sheet Metal Rules", "rules_table", "Configure Gauge Thickness & K-Factor", lambda: self._open_sheet_metal_dialog("rules")),
        ], menu=modify_full_menu))
        _add_trailing_panels(sm)
        sm.addStretch(1)
        self._ribbon_stack.addWidget(sheet_page)

        # ---- Page 5: PLASTIC ----
        plastic_page = QWidget()
        pl = QHBoxLayout(plastic_page)
        pl.setContentsMargins(2, 0, 2, 0)
        pl.setSpacing(2)
        pl.addWidget(self._make_ribbon_group("CREATE ▾", [
            self._make_ribbon_btn("Create Sketch", "sketch", "Sketch Rib / Boss Profile", self._start_create_sketch),
            self._make_ribbon_btn("Extrude", "extrude", "Extrude Boss or Cut", lambda: self._open_extrude_dialog(None)),
            self._make_ribbon_btn("Revolve", "revolve", "Revolve Molded Feature", lambda: self._open_revolve_dialog(None)),
            self._make_ribbon_btn("Boss", "plastic_boss", "Create Real Mounting Boss + Radial Gussets", lambda: self._open_plastic_dialog("boss")),
            self._make_ribbon_btn("Snap Fit", "plastic_snap", "Create Cantilever Snap-Fit Latch", lambda: self._open_plastic_dialog("snap_fit")),
            self._make_ribbon_btn("Rib", "plastic_rib", "Create Structural Stiffening Rib", lambda: self._open_plastic_dialog("rib")),
            self._make_ribbon_btn("Enclosure Form", "create_form", "Create Plastic Enclosure Primitive", lambda: self._open_primitive_dialog("box")),
        ], menu=create_full_menu))
        pl.addWidget(self._make_ribbon_divider())
        pl.addWidget(self._make_ribbon_group("MODIFY ▾", [
            self._make_ribbon_btn("Press Pull", "press_pull", "Offset Plastic Wall", lambda: self._open_extrude_dialog(None)),
            self._make_ribbon_btn("Fillet", "fillet", "Round Molded Edges", lambda: self._open_edge_op_dialog("fillet", None)),
            self._make_ribbon_btn("Chamfer", "chamfer", "Bevel Molded Edges", lambda: self._open_edge_op_dialog("chamfer", None)),
            self._make_ribbon_btn("Combine", "combine", "Combine / Cut Molded Body", lambda: self._open_combine_dialog("join")),
            self._make_ribbon_btn("Shell", "shell", "Hollow Molded Shell Wall", lambda: self._open_shell_dialog(None)),
            self._make_ribbon_btn("Move / Copy", "move", "Move / Rotate Molded Feature", self._open_move_copy_dialog),
            self._make_ribbon_btn("Plastic Rules", "rules_table", "Assign ABS White Finish & Parameters", lambda: self._set_material("abs_white")),
        ], menu=modify_full_menu))
        _add_trailing_panels(pl)
        pl.addStretch(1)
        self._ribbon_stack.addWidget(plastic_page)

        # ---- Page 6: ASSEMBLY ----
        asm_page = QWidget()
        al = QHBoxLayout(asm_page)
        al.setContentsMargins(2, 0, 2, 0)
        al.setSpacing(2)
        al.addWidget(self._make_ribbon_group("INSERT ▾", [
            self._make_ribbon_btn("Import 3D", "import_step", "Import STL, OBJ, 3MF, STEP, IGES Component", self._import_step),
            self._make_ribbon_btn("Sample Hub", "revolve", "Load Flanged Hub Component", lambda: self._load_preset("Revolved Flanged Hub")),
            self._make_ribbon_btn("Motor Plate", "pattern", "Load Motor Mount Plate", lambda: self._load_preset("Motor Mount Plate")),
        ], menu=insert_menu))
        al.addWidget(self._make_ribbon_divider())
        al.addWidget(self._make_ribbon_group("CREATE ▾", [
            self._make_ribbon_btn("Sketch", "sketch", "Create Component Sketch", self._start_create_sketch),
            self._make_ribbon_btn("Extrude", "extrude", "Extrude Component Feature", lambda: self._open_extrude_dialog(None)),
            self._make_ribbon_btn("Primitive", "create_form", "Add Component Box/Cylinder/Sphere", lambda: self._open_primitive_dialog("box")),
        ], menu=create_full_menu))
        al.addWidget(self._make_ribbon_divider())
        al.addWidget(self._make_ribbon_group("RELATIONSHIPS ▾", [
            self._make_ribbon_btn("Move / Copy", "move", "Position & Copy Assembly Bodies", self._open_move_copy_dialog),
            self._make_ribbon_btn("Pattern", "pattern", "Component Array Pattern", lambda: self._open_pattern_dialog(None)),
            self._make_ribbon_btn("Mirror", "mirror", "Mirror Component", lambda: self._open_mirror_dialog(None)),
        ]))
        _add_trailing_panels(al, include_assemble=False, include_export=True)
        al.addStretch(1)
        self._ribbon_stack.addWidget(asm_page)

        # ---- Page 7: MANAGE ----
        manage_page = QWidget()
        mg = QHBoxLayout(manage_page)
        mg.setContentsMargins(2, 0, 2, 0)
        mg.setSpacing(2)
        manage_menu = self._build_menu([
            ("Bill of Materials / Parameters (fx)", "bom_table", self._open_parameters_dialog),
            ("Assign Physical Appearance", "appearance", self._open_appearance_dialog),
            ("Generate 2D Drawing...", "drawing", self._create_drawing_from_active),
            ("Fusion Parity & GPU Report...", "configure_1", self._open_parity_gpu_dialog),
            ("---", "", None),
            ("Export STL (.stl)", "mesh_export", self._export_stl),
            ("Export 3MF (.3mf)", "mesh_export", self._export_3mf),
            ("Export OBJ (.obj)", "mesh_export", self._export_obj),
            ("Export STEP (.step)", "insert_derive", self._export_step),
            ("Export IGES (.iges)", "insert_derive", self._export_iges),
            ("Export BREP (.brep)", "insert_derive", self._export_brep),
            ("Export Sketch DXF (.dxf)", "sketch", self._export_dxf),
        ])
        mg.addWidget(self._make_ribbon_group("BOM & EXPORT ▾", [
            self._make_ribbon_btn("Parameters / BOM", "bom_table", "Manage Parameters, Materials & Drawing BOM", self._open_parameters_dialog),
            self._make_ribbon_btn("Export 3MF / STL", "mesh_export", "Export 3MF or STL", self._export_stl),
        ], menu=manage_menu))
        mg.addStretch(1)
        self._ribbon_stack.addWidget(manage_page)

        # ---- Page 8: UTILITIES ----
        util_page = QWidget()
        ut = QHBoxLayout(util_page)
        ut.setContentsMargins(2, 0, 2, 0)
        ut.setSpacing(2)
        ut.addWidget(self._make_ribbon_group("MAKE ▾", [
            self._make_ribbon_btn("3D Print / Export STL", "make_print", "Export STL Mesh for 3D Printing", self._export_stl),
            self._make_ribbon_btn("Export 3MF", "mesh_export", "Export Colored/Compact 3MF", self._export_3mf),
        ]))
        ut.addWidget(self._make_ribbon_divider())
        ut.addWidget(self._make_ribbon_group("ADD-INS & PARITY ▾", [
            self._make_ribbon_btn("Fusion Accuracy & GPU", "addins_console", "Inspect Fusion Match Accuracy % & RTX GPU Status", self._open_parity_gpu_dialog),
            self._make_ribbon_btn("Command Search (S)", "configure_1", "Open Fusion Command Search Toolbox", self._open_command_search),
        ]))
        ut.addWidget(self._make_ribbon_divider())
        ut.addWidget(self._make_ribbon_group("UTILITY ▾", [
            self._make_ribbon_btn("Toggle Theme / Lights", "utility_lights", "Toggle macOS Light / Win11 Dark", self._toggle_theme),
            self._make_ribbon_btn("Parameters Table", "rules_table", "Edit Parametric Expressions", self._open_parameters_dialog),
        ]))
        ut.addWidget(self._make_ribbon_divider())
        ut.addWidget(self._make_ribbon_group("INSPECT ▾", [
            self._make_ribbon_btn("Measure", "measure", "Inspect Part Dimensions", self._open_measure_dialog),
            self._make_ribbon_btn("Zebra Analysis", "zebra_analysis", "GLSL Zebra Reflection Stripes Shader", lambda: self._set_visual_style("zebra")),
            self._make_ribbon_btn("Curvature", "curvature_comb", "GLSL Curvature Heat Shader", lambda: self._set_visual_style("curvature")),
            self._make_ribbon_btn("Draft Angle", "draft_analysis", "GLSL Mold Draft Angle Analysis Shader", lambda: self._set_visual_style("draft")),
            self._make_ribbon_btn("Section Analysis", "section_analysis", "GLSL Cross-Section Clip Plane Shader", lambda: self._set_visual_style("section_analysis")),
            self._make_ribbon_btn("Shaded Edges", "accessibility_analysis", "Return to Normal Shaded + Edges View", lambda: self._set_visual_style("shaded_edges")),
            self._make_ribbon_btn("Properties Drawer", "sustainability_co2", "Show / Hide Right Properties Drawer", lambda: self._set_properties_visible(not self._inspector.isVisible())),
        ], menu=inspect_menu))
        ut.addWidget(self._make_ribbon_divider())
        ut.addWidget(self._make_ribbon_group("SELECT ▾", [
            self._make_ribbon_btn("Select", "select", "Selection Filters", lambda: self._set_select_mode("default")),
        ], menu=select_menu))
        ut.addStretch(1)
        self._ribbon_stack.addWidget(util_page)

        # ---- Page 9: MODEL-BASED DEFINITION ----
        mbd_page = QWidget()
        mbd = QHBoxLayout(mbd_page)
        mbd.setContentsMargins(2, 0, 2, 0)
        mbd.setSpacing(2)
        mbd_menu = self._build_menu([
            ("Measure 3D Dimension", "measure", self._open_measure_dialog),
            ("Attach Design Note", "comments", self._open_design_note),
            ("Create 2D Drawing...", "drawing", self._create_drawing_from_active),
            ("---", "", None),
            ("Hidden Edges Style", "display_style", lambda: self._set_visual_style("hidden_edges")),
            ("Shaded with Edges Style", "body", lambda: self._set_visual_style("shaded_edges")),
        ])
        mbd.addWidget(self._make_ribbon_group("SELECT ▾", [
            self._make_ribbon_btn("Select / MBD", "select", "Select & Annotate 3D Model Dimensions", lambda: self._set_select_mode("default")),
        ], menu=mbd_menu))
        mbd.addStretch(1)
        self._ribbon_stack.addWidget(mbd_page)

        # ---- Page 10: AUTOMATION ----
        auto_page = QWidget()
        au = QHBoxLayout(auto_page)
        au.setContentsMargins(2, 0, 2, 0)
        au.setSpacing(2)
        auto_menu = self._build_menu([
            ("Generate Parametric L-Bracket", "body", lambda: self._load_preset("Parametric L-Bracket")),
            ("Generate Revolved Flanged Hub", "revolve", lambda: self._load_preset("Revolved Flanged Hub")),
            ("Generate Lofted Duct / Nozzle", "loft", lambda: self._load_preset("Lofted Duct / Nozzle")),
            ("Generate Motor Mount Plate", "pattern", lambda: self._load_preset("Motor Mount Plate")),
            ("---", "", None),
            ("Recompute Full Timeline", "redo", lambda: self._rebuild(fit_camera=True)),
        ])
        au.addWidget(self._make_ribbon_group("ADD-INS ▾", [
            self._make_ribbon_btn("Automation Presets & Scripts", "addins_console", "Run Parametric Starter Presets", lambda: self._load_preset("Parametric L-Bracket")),
        ], menu=auto_menu))
        au.addWidget(self._make_ribbon_divider())
        au.addWidget(self._make_ribbon_group("SYSTEM MODELER ▾", [
            self._make_ribbon_btn("System Parameters (fx)", "system_modeler", "Edit Parameter Table & Expressions", self._open_parameters_dialog),
        ]))
        au.addStretch(1)
        self._ribbon_stack.addWidget(auto_page)

        outer_row.addLayout(rv, 1)
        parent_layout.addWidget(ribbon)

    def _make_ribbon_divider(self) -> QFrame:
        d = QFrame()
        d.setObjectName("ribbonDivider")
        d.setFixedHeight(44)
        return d

    def _update_workspace_tabs_visibility(self) -> None:
        is_asm = self._doc.design_mode == "Assembly Design"
        part_tabs = {0, 2, 3, 4, 5, 7, 8, 9, 10}
        asm_tabs = {6, 7, 8, 10}
        visible_set = asm_tabs if is_asm else part_tabs
        for idx, btn in self._all_ribbon_tabs.items():
            if idx == 1:  # contextual SKETCH controlled separately
                continue
            btn.setVisible(idx in visible_set)
        if self._editing_sketch_id is None:
            default_idx = 6 if is_asm else 0
            if self._ribbon_stack.currentIndex() not in visible_set:
                self._switch_ribbon_tab(default_idx)

    def _switch_ribbon_tab(self, index: int) -> None:
        if index == 1 and self._editing_sketch_id is None:
            index = 6 if self._doc.design_mode == "Assembly Design" else 0
        for tab_idx, btn in self._all_ribbon_tabs.items():
            btn.setChecked(tab_idx == index)
        self._ribbon_stack.setCurrentIndex(index)

    def _populate_nav_menus(self) -> None:
        self._display_style_actions: dict[str, QAction] = {}
        disp_group = QActionGroup(self)
        disp_group.setExclusive(True)
        for style_id, label in (
            ("shaded_edges", "Shaded with Visible Edges"),
            ("shaded", "Shaded"),
            ("wireframe", "Wireframe"),
            ("hidden_edges", "Shaded with Hidden Edges"),
            ("section_analysis", "Section Analysis (Clip Plane)"),
            ("zebra", "Zebra Reflection Analysis"),
            ("draft", "Draft Angle Analysis"),
            ("curvature", "Gaussian Curvature Map"),
        ):
            act = self._bottom_nav.display_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(style_id == "shaded_edges")
            act.triggered.connect(lambda _=False, s=style_id: self._set_visual_style(s))
            disp_group.addAction(act)
            self._display_style_actions[style_id] = act

        self._material_actions: dict[str, QAction] = {}
        mat_group = QActionGroup(self)
        mat_group.setExclusive(True)
        for mat_id, app in APPEARANCES.items():
            act = self._bottom_nav.material_menu.addAction(app.name)
            act.setCheckable(True)
            act.setChecked(mat_id == self._doc.material_id)
            act.triggered.connect(lambda _=False, mid=mat_id: self._set_material(mid))
            mat_group.addAction(act)
            self._material_actions[mat_id] = act

    # ------------------------------------------------------------------ Signals & Events

    def _wire_signals(self) -> None:
        self._spin_sides.valueChanged.connect(self._viewport.set_ngon_sides)

        # Viewport signals
        self._viewport.face_picked.connect(self._on_face_picked)
        self._viewport.edge_toggled.connect(self._on_edge_toggled)
        self._viewport.origin_plane_picked.connect(self._on_origin_plane_picked)
        self._viewport.construction_plane_picked.connect(self._on_construction_plane_picked)
        self._viewport.measure_item_picked.connect(self._on_measure_item_picked)
        self._viewport.sketch_entity_created.connect(self._on_sketch_entity_created)
        self._viewport.sketch_entity_selected.connect(self._on_viewport_sketch_entity_selected)
        self._viewport.cursor_coords_changed.connect(self._lbl_status_coords.setText)
        self._viewport.hover_info_changed.connect(self._lbl_status_left.setText)
        self._viewport.context_menu_requested.connect(self._on_viewport_context_menu)

        # Floating bottom nav bar
        self._bottom_nav.btn_orbit.clicked.connect(lambda: self._toggle_nav_tool("orbit"))
        self._bottom_nav.btn_pan.clicked.connect(lambda: self._toggle_nav_tool("pan"))
        self._bottom_nav.btn_zoom.clicked.connect(lambda: self._toggle_nav_tool("zoom"))
        self._bottom_nav.btn_look.clicked.connect(self._look_at_selection)
        self._bottom_nav.btn_fit.clicked.connect(self._viewport.fit_scene)
        self._bottom_nav.btn_grid.toggled.connect(self._viewport.set_grid_visible)

        # Browser signals
        self._browser.collapse_toggled.connect(lambda _c: self._position_viewport_overlays())
        self._browser.named_view_requested.connect(self._on_named_view_requested)
        self._browser.sketch_edit_requested.connect(self._enter_sketch_editor)
        self._browser.sketch_on_origin_requested.connect(self._create_sketch_on_origin)
        self._browser.sketch_on_plane_feature_requested.connect(self._create_sketch_on_plane_feature)
        self._browser.offset_plane_requested.connect(
            lambda base: self._open_offset_plane_dialog(base or "XY", None)
        )
        self._browser.feature_edit_requested.connect(self._on_feature_edit)
        self._browser.feature_delete_requested.connect(self._delete_feature)
        self._browser.sketch_visibility_toggled.connect(self._toggle_feature_visibility)
        self._browser.plane_visibility_toggled.connect(self._toggle_feature_visibility)
        self._browser.visibility_changed.connect(self._viewport.set_visibility)
        self._browser.construction_visibility_changed.connect(self._set_construction_visibility)
        self._browser.feature_selected.connect(self._on_feature_clicked)
        self._browser.appearance_requested.connect(self._open_appearance_dialog)
        self._browser.parameters_requested.connect(self._open_parameters_dialog)
        self._browser.extrude_sketch_requested.connect(self._extrude_specific_sketch)

        # Timeline signals
        self._timeline.feature_clicked.connect(self._on_feature_clicked)
        self._timeline.feature_edit_requested.connect(self._on_feature_edit)
        self._timeline.feature_suppress_toggled.connect(self._toggle_suppress_feature)
        self._timeline.feature_delete_requested.connect(self._delete_feature)
        self._timeline.rollback_changed.connect(self._on_rollback_changed)
        self._timeline.settings_requested.connect(self._open_parameters_dialog)

        # Home Dashboard signals
        self._home_view.open_requested.connect(self._open_project)
        self._home_view.import_step_requested.connect(self._import_step)
        self._home_view.new_dialog_requested.connect(self._open_create_new_dialog)
        self._home_view.quick_create_requested.connect(
            lambda key: self._create_session_from_template(key)
        )
        self._home_view.preset_requested.connect(self._load_preset)
        self._home_view.account_changed.connect(self._switch_account)

        # Floating CommandDialog signals
        self._command_dialog.preview_requested.connect(self._on_preview_requested)
        self._command_dialog.cancelled.connect(self._cancel_operation)
        self._command_dialog.extrude_applied.connect(self._apply_extrude)
        self._command_dialog.revolve_applied.connect(self._apply_revolve)
        self._command_dialog.hole_applied.connect(self._apply_hole)
        self._command_dialog.shell_applied.connect(self._apply_shell)
        self._command_dialog.sweep_applied.connect(self._apply_sweep)
        self._command_dialog.loft_applied.connect(self._apply_loft)
        self._command_dialog.pattern_applied.connect(self._apply_pattern)
        self._command_dialog.mirror_applied.connect(self._apply_mirror)
        self._command_dialog.offset_plane_applied.connect(self._apply_offset_plane)
        self._command_dialog.edge_op_applied.connect(self._apply_edge_op)
        self._command_dialog.clear_edges_requested.connect(self._clear_edges)
        self._command_dialog.clear_faces_requested.connect(self._clear_shell_faces)
        self._command_dialog.clear_measure_requested.connect(self._clear_measure)
        self._command_dialog.material_selected.connect(self._set_material)

        self._command_dialog.sketch_offset_changed.connect(self._on_sketch_offset_changed)
        self._command_dialog.sketch_look_at_requested.connect(self._viewport.look_at_sketch_plane)
        self._command_dialog.sketch_project_face_requested.connect(self._project_face_into_sketch)
        self._command_dialog.sketch_add_quick_entity.connect(self._on_sketch_entity_created)
        self._command_dialog.sketch_entity_updated.connect(self._on_sketch_entity_updated)
        self._command_dialog.sketch_entity_deleted.connect(self._on_sketch_entity_deleted)
        self._command_dialog.sketch_finished.connect(self._finish_sketch)
        self._command_dialog.sketch_cancelled.connect(self._cancel_sketch)

        # Collapsible Inspector drawer signals
        self._inspector.collapse_requested.connect(lambda: self._set_properties_visible(False))
        self._inspector.sketch_on_selected_face.connect(self._create_sketch_on_selected_face)
        self._inspector.start_extrude_requested.connect(lambda: self._open_extrude_dialog(None))
        self._inspector.start_fillet_requested.connect(lambda: self._open_edge_op_dialog("fillet", None))
        self._inspector.start_chamfer_requested.connect(lambda: self._open_edge_op_dialog("chamfer", None))
        self._inspector.start_hole_requested.connect(lambda: self._open_hole_dialog(None))
        self._inspector.start_shell_requested.connect(lambda: self._open_shell_dialog(None))
        self._inspector.start_measure_requested.connect(self._open_measure_dialog)
        self._inspector.open_parameters_requested.connect(self._open_parameters_dialog)

        self._inspector.sketch_offset_changed.connect(self._on_sketch_offset_changed)
        self._inspector.sketch_look_at_requested.connect(self._viewport.look_at_sketch_plane)
        self._inspector.sketch_add_quick_entity.connect(self._on_sketch_entity_created)
        self._inspector.sketch_entity_updated.connect(self._on_sketch_entity_updated)
        self._inspector.sketch_entity_deleted.connect(self._on_sketch_entity_deleted)
        self._inspector.sketch_finished.connect(self._finish_sketch)
        self._inspector.sketch_cancelled.connect(self._cancel_sketch)

        self._inspector.extrude_applied.connect(self._apply_extrude)
        self._inspector.revolve_applied.connect(self._apply_revolve)
        self._inspector.fillet_chamfer_applied.connect(self._apply_edge_op)
        self._inspector.operation_cancelled.connect(self._cancel_operation)
        self._inspector.clear_edges_requested.connect(self._clear_edges)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._viewport and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self._position_viewport_overlays()
        return super().eventFilter(watched, event)

    def _position_viewport_overlays(self) -> None:
        vp = self._viewport

        # Floating translucent Browser card over top-left of canvas
        if self._browser.isVisible():
            if self._browser.is_collapsed():
                self._browser.setGeometry(12, 12, 34, 34)
            else:
                bw = 248
                max_h = max(180, vp.height() - 96)
                bh = min(350, max_h)
                self._browser.setGeometry(12, 12, bw, bh)
            self._browser.raise_()

        # Bottom-left floating COMMENTS pill
        self._comments_pill.adjustSize()
        self._comments_pill.move(12, max(12, vp.height() - self._comments_pill.height() - 12))
        self._comments_pill.raise_()

        # Bottom-center compact icon-only Navigation Bar
        self._bottom_nav.adjustSize()
        nx = max(8, (vp.width() - self._bottom_nav.width()) // 2)
        ny = max(8, vp.height() - self._bottom_nav.height() - 10)
        self._bottom_nav.move(nx, ny)
        self._bottom_nav.raise_()

        if self._plane_chooser_bar.isVisible():
            self._plane_chooser_bar.adjustSize()
            px = max(12, (vp.width() - self._plane_chooser_bar.width()) // 2)
            self._plane_chooser_bar.move(px, 14)
            self._plane_chooser_bar.raise_()

        if self._command_dialog.isVisible():
            self._command_dialog.reposition_in_parent()
            self._command_dialog.raise_()

    # ------------------------------------------------------------------ Theme & Studio Settings

    def _toggle_theme(self) -> None:
        self._apply_theme("dark" if self._theme_mode == "light" else "light")

    def _apply_theme(self, mode: ThemeMode) -> None:
        self._theme_mode = mode
        css = get_stylesheet(mode)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(css)
        else:
            self.setStyleSheet(css)

        self._viewport.set_studio_theme(mode)
        self._browser.set_theme(mode)
        self._timeline.set_theme(mode)
        self._inspector.set_theme(mode)
        self._command_dialog.set_theme(mode)
        self._home_view.set_theme(mode)
        self._bottom_nav.refresh_icons(mode)
        self._btn_comments_icon.setIcon(get_icon("comments", color_mode=mode, size=14))
        for sess in self._sessions:
            if sess.custom_widget is not None and hasattr(sess.custom_widget, "set_theme"):
                sess.custom_widget.set_theme(mode)  # type: ignore[attr-defined]

        for btn, icon_name in self._quick_icon_buttons:
            btn.setIcon(get_icon(icon_name, color_mode=mode, size=16))
        for btn, icon_name, icon_px in self._ribbon_icon_buttons:
            btn.setIcon(get_icon(icon_name, color_mode=mode, size=icon_px))

        self._btn_theme.setText("Light" if mode == "dark" else "Dark")
        self._btn_theme.setIcon(get_icon("theme" if mode == "dark" else "moon", color_mode=mode, size=14))
        t = get_tokens(mode)
        self._btn_theme.setStyleSheet(
            f"QToolButton#themeToggleBtn {{ background-color: {t['card_bg']}; border: 1px solid {t['border_strong']};"
            f" border-radius: 12px; padding: 2px 9px; font-size: 11px; font-weight: 600; color: {t['text']}; }}"
            f"QToolButton#themeToggleBtn:hover {{ border-color: {t['accent']}; background-color: {t['hover_bg']}; }}"
        )
        self._lbl_doc_badge.setStyleSheet(
            f"color: {t['text_secondary']}; font-weight: 600; font-size: 11px; padding: 0 6px;"
        )
        if hasattr(self, "_marking_menu"):
            self._marking_menu.set_theme(mode)
        self._refresh_doc_tabs()
        self._position_viewport_overlays()
        self._update_parity_status_chip()

    def _toggle_properties_drawer(self) -> None:
        self._set_properties_visible(self._btn_properties.isChecked())

    def _set_properties_visible(self, visible: bool) -> None:
        self._inspector.setVisible(visible)
        self._btn_properties.setChecked(visible)

    def _toggle_nav_tool(self, tool: str) -> None:
        btn_map = {
            "orbit": self._bottom_nav.btn_orbit,
            "pan": self._bottom_nav.btn_pan,
            "zoom": self._bottom_nav.btn_zoom,
        }
        clicked_btn = btn_map[tool]
        active = tool if clicked_btn.isChecked() else "default"
        for k, b in btn_map.items():
            b.setChecked(k == active)
        self._viewport.set_nav_tool(active)  # type: ignore[arg-type]

    def _look_at_selection(self) -> None:
        if self._editing_sketch_id is not None:
            self._viewport.look_at_sketch_plane()
        elif self._selected_face is not None:
            self._viewport.look_at_normal(self._selected_face.normal)
        else:
            self._viewport.set_view_iso()

    def _set_visual_style(self, style: str) -> None:
        self._viewport.set_visual_style(style)  # type: ignore[arg-type]
        for sid, act in self._display_style_actions.items():
            act.setChecked(sid == style)
        self._lbl_status_left.setText(f"Display Style: {style.replace('_', ' ').title()}")

    def _set_material(self, material_id: str) -> None:
        if material_id not in APPEARANCES:
            return
        self._doc.material_id = material_id
        self._viewport.set_material_preset(material_id)
        for mid, act in self._material_actions.items():
            act.setChecked(mid == material_id)
        if self._command_dialog.active_mode() == "appearance":
            self._command_dialog.open_appearance(material_id)
        self._commit_document_change()
        self._lbl_status_left.setText(f"Material set to {get_appearance(material_id).name}")

    def _set_construction_visibility(self, visible: bool) -> None:
        for feat in self._doc.features:
            if isinstance(feat, OffsetPlaneFeature):
                feat.visible = visible
        self._rebuild()

    def _toggle_feature_visibility(self, feature_id: str) -> None:
        feat = self._doc.find_feature(feature_id)
        if isinstance(feat, (SketchFeature, OffsetPlaneFeature)):
            feat.visible = not feat.visible
            self._rebuild()

    # ------------------------------------------------------------------ Rebuild & Sync

    def _rebuild(self, fit_camera: bool = False) -> None:
        t0 = time.perf_counter()
        result = evaluate_document(self._doc, tessellate=True)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self._last_result = result

        self._viewport.set_material_preset(self._doc.material_id)
        for mid, act in self._material_actions.items():
            act.setChecked(mid == self._doc.material_id)

        self._viewport.set_scene(
            result.scene,
            result.sketch_previews,
            fit_camera=fit_camera,
            construction_planes=result.construction_plane_previews,
        )
        self._browser.refresh(self._doc, result)
        self._timeline.refresh(self._doc, result, self._selected_feature_id)

        can_hist = self._editing_sketch_id is None
        self._btn_undo.setEnabled(self._history.can_undo and can_hist)
        self._btn_redo.setEnabled(self._history.can_redo and can_hist)

        if self._editing_sketch_id is not None:
            feat = self._doc.find_feature(self._editing_sketch_id)
            if isinstance(feat, SketchFeature):
                self._inspector.show_sketch(feat)
                self._command_dialog.open_sketch_palette(feat)
        else:
            self._inspector.show_idle(
                result, self._selected_face, self._selected_edges, self._doc.material_id
            )

        app = get_appearance(self._doc.material_id)
        self._lbl_doc_badge.setText(f"{self._doc.name}  •  {app.name}")

        mesh_bodies = list(getattr(result.scene, "mesh_bodies", []) or [])
        if result.scene.stats is not None:
            st = result.scene.stats
            dx = st.bbox_max[0] - st.bbox_min[0]
            dy = st.bbox_max[1] - st.bbox_min[1]
            dz = st.bbox_max[2] - st.bbox_min[2]
            vol_txt = f"{dx:.0f}×{dy:.0f}×{dz:.0f} mm  |  Vol: {st.volume:,.0f} mm³"
        elif mesh_bodies:
            tris = sum(int(getattr(mb, "triangle_count", 0)) for mb in mesh_bodies)
            vol_txt = f"Mesh: {len(mesh_bodies)} body  |  {tris:,} tris"
        else:
            vol_txt = "No Solid"

        err_count = len(result.feature_errors) + len(result.parameter_errors)
        err_txt = f"  |  ⚠ {err_count} issue(s)" if err_count else ""
        self._lbl_status_perf.setText(f"{vol_txt}{err_txt}  |  {elapsed_ms:.0f} ms")
        self._position_viewport_overlays()
        self._update_parity_status_chip()

    def _commit_document_change(self, push_history: bool = True) -> None:
        if push_history:
            self._history.push(self._doc)
        self._rebuild()

    # ------------------------------------------------------------------ Document / History

    def _active_session(self) -> _DocSession | None:
        if not self._sessions:
            return None
        for s in self._sessions:
            if s.session_id == self._active_session_id:
                return s
        return self._sessions[0]

    def _sync_active_session_state(self) -> None:
        sess = self._active_session()
        if sess is None:
            return
        sess.doc = self._doc
        sess.history = self._history
        sess.file_path = self._current_file_path
        sess.selected_feature_id = self._selected_feature_id
        sess.title = self._doc.name or "Untitled"

    def _refresh_doc_tabs(self) -> None:
        while self._doc_tabs_layout.count():
            item = self._doc_tabs_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        for sess in self._sessions:
            is_active = (not self._home_active) and (sess.session_id == self._active_session_id)
            tab_frame = QFrame(self._doc_tabs_host)
            tab_frame.setObjectName("docTabWidget")
            tab_frame.setProperty("active", "true" if is_active else "false")
            tab_frame.setFixedHeight(28)

            tl = QHBoxLayout(tab_frame)
            tl.setContentsMargins(8, 0, 4, 0)
            tl.setSpacing(4)

            btn = QToolButton(tab_frame)
            btn.setObjectName("docTabBtn")
            btn.setProperty("active", "true" if is_active else "false")
            btn.setText(sess.title)
            btn.setToolTip(f"Switch to {sess.title}")
            btn.clicked.connect(lambda _=False, sid=sess.session_id: self._switch_to_session(sid))
            tl.addWidget(btn)

            close_btn = QToolButton(tab_frame)
            close_btn.setObjectName("docTabCloseBtn")
            close_btn.setText("×")
            close_btn.setFixedSize(16, 16)
            close_btn.setToolTip(f"Close {sess.title}")
            close_btn.clicked.connect(lambda _=False, sid=sess.session_id: self._close_session(sid))
            tl.addWidget(close_btn)

            self._doc_tabs_layout.addWidget(tab_frame)

    def _switch_account(self, account_key: str) -> None:
        self._active_account = "demo2" if account_key == "demo2" else "demo"
        is_d2 = self._active_account == "demo2"
        self._act_demo1.setChecked(not is_d2)
        self._act_demo2.setChecked(is_d2)
        self._btn_account.setText("D2" if is_d2 else "D1")
        bg = "#0696D7" if is_d2 else "#16A34A"
        hov = "#057CB3" if is_d2 else "#15803D"
        self._btn_account.setStyleSheet(
            f"QToolButton {{ background-color: {bg}; color: #FFFFFF; font-size: 10px;"
            f" font-weight: 700; border: none; border-radius: 13px; padding: 0px; margin: 0px; }}"
            f"QToolButton::menu-indicator {{ image: none; width: 0px; }}"
            f"QToolButton:hover {{ background-color: {hov}; }}"
        )
        self._btn_account.setToolTip(
            f"Account: {'Demo 2 (Studio Pro)' if is_d2 else 'Demo (Local Workspace)'} — Click to switch"
        )
        self._home_view.set_account(self._active_account)
        label = "Demo 2" if is_d2 else "Demo"
        self._notifications.append(f"Switched active account to {label}")
        self._lbl_status_left.setText(f"Active account: {label}")

    def _populate_notifications_menu(self) -> None:
        self._notif_menu.clear()
        if not self._notifications:
            self._notif_menu.addAction("No new notifications")
            return
        for msg in self._notifications[-6:]:
            self._notif_menu.addAction(msg)
        self._notif_menu.addSeparator()
        self._notif_menu.addAction("Dismiss all", self._notifications.clear)

    def _show_shortcuts_help(self) -> None:
        QMessageBox.information(
            self,
            "3D CAD — Shortcuts & Guide",
            "• Home -> + New: Create Part Design, Assembly, Hybrid, Drawing, Electronics\n"
            "• Sketch -> Click XY/XZ/YZ plane: Draw & type dimensions directly (Tab / Enter)\n"
            "• Extrude / Revolve / Hole / Fillet / Shell: Live 3D ghost preview\n"
            "• Right-drag / Middle-drag: Orbit • Shift+Middle / Middle: Pan • Scroll: Zoom\n"
            "• Top-right Sun/Moon pill: Switch macOS Light & Windows 11 Dark Studio",
        )

    def _toggle_home_view(self) -> None:
        self._set_home_active(not self._home_active)

    def _set_home_active(self, active: bool) -> None:
        self._home_active = active
        self._btn_home.setChecked(active)
        if active:
            recent: list[tuple[str, str, Any]] = []
            for s in self._sessions:
                sub = f"{s.doc.design_mode} • {s.doc.units}"
                recent.append((s.title, sub, lambda sid=s.session_id: self._switch_to_session(sid)))
            self._home_view.set_recent_items(recent)
            self._main_stack.setCurrentIndex(1)
            self._lbl_doc_badge.setText("Home")
            self.setWindowTitle("3D CAD — Home")
        else:
            if not self._sessions:
                self._create_session_from_template("part_design", units="mm")
                return
            sess = self._active_session()
            assert sess is not None
            if sess.custom_widget is not None:
                idx = self._main_stack.indexOf(sess.custom_widget)
                if idx < 0:
                    idx = self._main_stack.addWidget(sess.custom_widget)
                self._main_stack.setCurrentIndex(idx)
                self._lbl_doc_badge.setText(f"{sess.title}  •  {sess.doc.design_mode}")
            else:
                self._main_stack.setCurrentIndex(0)
                app = get_appearance(self._doc.material_id)
                self._lbl_doc_badge.setText(f"{sess.title}  •  {app.name}")
            self.setWindowTitle(f"3D CAD — {sess.title}")
        self._refresh_doc_tabs()

    def _toggle_browser_visibility(self) -> None:
        visible = self._btn_data_panel.isChecked()
        self._browser.setVisible(visible)
        if visible:
            self._browser.set_collapsed(False)
            self._position_viewport_overlays()

    def _next_untitled_name(self, prefix: str = "Untitled") -> str:
        existing = {s.title for s in self._sessions}
        if prefix not in existing:
            return prefix
        n = 1
        while f"{prefix}({n})" in existing:
            n += 1
        return f"{prefix}({n})"

    def _open_create_new_dialog(self) -> None:
        dlg = CreateNewDialog(theme=self._theme_mode, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            spec = dlg.selected_template()
            units = dlg.selected_unit_code()
            self._create_session_from_template(
                spec.key,
                units=units,
                part_subtype=dlg.selected_part_subtype(),
                drawing_is_template=dlg.selected_drawing_is_template(),
            )

    def _get_source_for_drawing(self) -> tuple[str, EvaluationResult | None]:
        for s in self._sessions:
            if s.kind in ("part", "assembly", "hybrid") and s.doc.features:
                return s.title, evaluate_document(s.doc, tessellate=True)
        sample = make_bracket_preset()
        return sample.name, evaluate_document(sample, tessellate=True)

    def _create_drawing_from_active(self) -> None:
        self._create_session_from_template("drawing", units=self._doc.units)

    def _create_session_from_template(
        self,
        template_key: str,
        units: str = "mm",
        part_subtype: str = "solid",
        drawing_is_template: bool = False,
    ) -> None:
        spec = next((item for item in CREATE_TEMPLATES if item.key == template_key), CREATE_TEMPLATES[0])
        if self._editing_sketch_id is not None:
            self._cancel_sketch()
        self._sync_active_session_state()

        title = self._next_untitled_name("Untitled")
        doc = PRESETS["Empty Part"]()
        doc.name = title
        doc.units = units
        doc.design_mode = spec.title

        custom_widget: QWidget | None = None
        if spec.doc_kind == "drawing":
            custom_widget = DrawingWorkspaceWidget(
                title=title,
                units=units,
                is_template=drawing_is_template,
                get_source_result=self._get_source_for_drawing,
                theme=self._theme_mode,
            )
            self._main_stack.addWidget(custom_widget)
        elif spec.doc_kind == "electronics":
            custom_widget = ElectronicsWorkspaceWidget(title=title, theme=self._theme_mode)
            self._main_stack.addWidget(custom_widget)
        elif spec.doc_kind == "library":
            custom_widget = ElectronicsLibraryWidget(title=title, theme=self._theme_mode)
            self._main_stack.addWidget(custom_widget)

        sess = _DocSession(
            session_id=uuid4().hex[:8],
            title=title,
            doc=doc,
            history=UndoHistory(doc),
            kind=spec.doc_kind,
            custom_widget=custom_widget,
        )
        self._sessions.append(sess)
        self._activate_session(sess, fit_camera=True)

        if spec.doc_kind == "part" and part_subtype == "sheet_metal":
            self._switch_ribbon_tab(4)  # SHEET METAL
        elif spec.doc_kind == "assembly":
            self._switch_ribbon_tab(6)  # ASSEMBLY
        elif spec.doc_kind in ("part", "hybrid"):
            self._switch_ribbon_tab(0)  # SOLID

        self._lbl_status_left.setText(f"Created {spec.title} ({units})")

    def _switch_to_session(self, session_id: str) -> None:
        if not self._home_active and session_id == self._active_session_id:
            return
        if self._editing_sketch_id is not None:
            self._cancel_sketch()
        self._sync_active_session_state()
        target = next((s for s in self._sessions if s.session_id == session_id), None)
        if target is None:
            return
        self._activate_session(target, fit_camera=True)

    def _activate_session(self, sess: _DocSession, fit_camera: bool = True) -> None:
        self._active_session_id = sess.session_id
        self._doc = sess.doc
        self._history = sess.history
        self._current_file_path = sess.file_path
        self._selected_feature_id = sess.selected_feature_id

        self._plane_chooser_bar.setVisible(False)
        self._command_dialog.close_dialog()
        self._viewport.clear_preview_mesh()
        self._viewport.set_measure_overlay(None)
        self._viewport.set_pick_mode("default")
        self._selected_face = None
        self._selected_faces.clear()
        self._selected_edges.clear()
        self._measure_items.clear()
        self._viewport.set_selected_face(None)
        self._viewport.set_selected_edges(set())

        self._update_workspace_tabs_visibility()
        self._set_home_active(False)
        if sess.custom_widget is None:
            self._rebuild(fit_camera=fit_camera)
        else:
            self._lbl_doc_badge.setText(f"{sess.title}  •  {sess.doc.design_mode}")
            if hasattr(sess.custom_widget, "refresh_from_source"):
                sess.custom_widget.refresh_from_source()  # type: ignore[attr-defined]

    def _close_session(self, session_id: str) -> None:
        idx = next((i for i, s in enumerate(self._sessions) if s.session_id == session_id), -1)
        if idx < 0:
            return
        was_active = session_id == self._active_session_id
        removed = self._sessions.pop(idx)
        if removed.custom_widget is not None:
            self._main_stack.removeWidget(removed.custom_widget)
            removed.custom_widget.deleteLater()
        if not self._sessions:
            self._active_session_id = ""
            self._set_home_active(True)
            return
        if was_active:
            next_sess = self._sessions[min(idx, len(self._sessions) - 1)]
            self._activate_session(next_sess, fit_camera=True)
        else:
            self._refresh_doc_tabs()

    def _open_design_note(self) -> None:
        note, ok = QInputDialog.getText(
            self,
            "Comments",
            f"Comments for '{self._doc.name}' ({len(self._design_notes)} existing):",
        )
        if ok and note.strip():
            self._design_notes.append(f"{self._doc.name}: {note.strip()}")
            self._lbl_status_left.setText(f"Comment added ({len(self._design_notes)}): {note.strip()}")

    def _on_named_view_requested(self, view_key: str) -> None:
        key = view_key.upper()
        if key == "TOP":
            self._viewport.set_view_top()
        elif key == "FRONT":
            self._viewport.set_view_front()
        elif key == "RIGHT":
            self._viewport.set_view_right()
        else:
            self._viewport.set_view_iso()

    def _set_select_mode(self, mode: str) -> None:
        self._viewport.set_pick_mode(mode)  # type: ignore[arg-type]
        self._lbl_status_left.setText(f"Selection mode: {mode.replace('_', ' ')}")

    def _clear_all_selections(self) -> None:
        self._selected_face = None
        self._selected_faces.clear()
        self._selected_edges.clear()
        self._viewport.set_selected_face(None)
        self._viewport.set_selected_edges(set())
        self._viewport.set_pick_mode("default")
        self._lbl_status_left.setText("Cleared selections")

    def _create_primitive_box(self) -> None:
        if self._editing_sketch_id is not None:
            self._finish_sketch()
        sk = SketchFeature(
            name=self._doc.next_feature_name("Box Sketch"),
            plane_kind="XY",
            entities=[RectEntity(cx="0", cy="0", width="40", height="30")],
        )
        op = "join" if self._has_existing_solid() else "new_body"
        ext = ExtrudeFeature(
            name=self._doc.next_feature_name("Box"),
            sketch_id=sk.id,
            distance="24",
            operation=op,
        )
        self._insert_feature(sk)
        self._insert_feature(ext)
        self._commit_document_change(push_history=True)
        self._viewport.fit_scene()
        self._lbl_status_left.setText("Created Parametric Box (40×30×24 mm)")

    def _create_primitive_cylinder(self) -> None:
        if self._editing_sketch_id is not None:
            self._finish_sketch()
        sk = SketchFeature(
            name=self._doc.next_feature_name("Cylinder Sketch"),
            plane_kind="XY",
            entities=[CircleEntity(cx="0", cy="0", radius="15")],
        )
        op = "join" if self._has_existing_solid() else "new_body"
        ext = ExtrudeFeature(
            name=self._doc.next_feature_name("Cylinder"),
            sketch_id=sk.id,
            distance="30",
            operation=op,
        )
        self._insert_feature(sk)
        self._insert_feature(ext)
        self._commit_document_change(push_history=True)
        self._viewport.fit_scene()
        self._lbl_status_left.setText("Created Parametric Cylinder (Ø30×30 mm)")

    def _create_sheet_flange(self) -> None:
        if self._editing_sketch_id is not None:
            self._finish_sketch()
        sk = SketchFeature(
            name=self._doc.next_feature_name("Flange Sketch"),
            plane_kind="XY",
            entities=[RectEntity(cx="0", cy="0", width="80", height="50")],
        )
        ext = ExtrudeFeature(
            name=self._doc.next_feature_name("Base Flange"),
            sketch_id=sk.id,
            distance="2.5",
            operation="join" if self._has_existing_solid() else "new_body",
        )
        self._insert_feature(sk)
        self._insert_feature(ext)
        self._commit_document_change(push_history=True)
        self._viewport.fit_scene()
        self._lbl_status_left.setText("Created 2.5 mm Sheet Metal Base Flange")

    def _inspect_mesh_tessellation(self) -> None:
        if self._last_result is None or not self._last_result.scene.faces:
            self._create_primitive_box()
        assert self._last_result is not None
        tri_count = sum(len(f.triangles) for f in self._last_result.scene.faces)
        vert_count = sum(len(f.vertices) for f in self._last_result.scene.faces)
        self._set_visual_style("shaded_edges")
        QMessageBox.information(
            self,
            "Mesh Tessellation Summary",
            f"Active Body Triangle Mesh:\n• Triangles: {tri_count:,}\n• Vertices: {vert_count:,}\n• Faces: {len(self._last_result.scene.faces)}\n\nUse 'Export STL' or 'Export OBJ' in MESH to save the mesh.",
        )

    def _load_preset(self, name: str) -> None:
        if self._editing_sketch_id is not None:
            self._cancel_sketch()
        sess = self._active_session()
        if sess is None or sess.custom_widget is not None:
            self._create_session_from_template("part_design")
        self._plane_chooser_bar.setVisible(False)
        self._command_dialog.close_dialog()
        self._viewport.clear_preview_mesh()
        self._viewport.set_measure_overlay(None)
        self._viewport.set_pick_mode("default")

        self._doc = PRESETS[name]()
        self._history = UndoHistory(self._doc)
        self._current_file_path = None
        self._selected_face = None
        self._selected_faces.clear()
        self._selected_edges.clear()
        self._measure_items.clear()
        self._viewport.set_selected_face(None)
        self._viewport.set_selected_edges(set())
        self._selected_feature_id = None

        self._sync_active_session_state()
        self._update_workspace_tabs_visibility()
        self._set_home_active(False)
        self.setWindowTitle(f"3D CAD — {self._doc.name}")
        self._lbl_status_left.setText(f"Loaded '{self._doc.name}'")
        self._rebuild(fit_camera=True)

    def _open_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Parametric CAD Project", "", "Fusion CAD Project (*.fcad.json *.json)"
        )
        if not path:
            return
        try:
            doc = CadDocument.load(path)
        except Exception as exc:
            QMessageBox.critical(self, "Open Failed", str(exc))
            return
        if self._editing_sketch_id is not None:
            self._cancel_sketch()
        sess = self._active_session()
        if sess is None or sess.custom_widget is not None:
            self._create_session_from_template("part_design")
        self._command_dialog.close_dialog()
        self._viewport.clear_preview_mesh()
        self._doc = doc
        self._history = UndoHistory(self._doc)
        self._current_file_path = path
        self._selected_face = None
        self._selected_faces.clear()
        self._selected_edges.clear()
        self._measure_items.clear()
        self._selected_feature_id = None
        self._sync_active_session_state()
        self._set_home_active(False)
        self.setWindowTitle(f"3D CAD — {self._doc.name}")
        self._lbl_status_left.setText(f"Opened {path}")
        self._rebuild(fit_camera=True)

    def _save_project(self) -> None:
        path = self._current_file_path
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "Save Parametric CAD Project",
                f"{self._doc.name.lower().replace(' ', '_')}.fcad.json",
                "Fusion CAD Project (*.fcad.json)",
            )
            if not path:
                return
        self._doc.save(path)
        self._current_file_path = path
        self._sync_active_session_state()
        self._refresh_doc_tabs()
        self._lbl_status_left.setText(f"Saved project to {path}")

    def _undo(self) -> None:
        prev = self._history.undo()
        if prev is not None:
            self._command_dialog.close_dialog()
            self._viewport.clear_preview_mesh()
            self._doc = prev
            self._selected_face = None
            self._selected_faces.clear()
            self._selected_edges.clear()
            self._lbl_status_left.setText("Undid last change")
            self._rebuild()

    def _redo(self) -> None:
        nxt = self._history.redo()
        if nxt is not None:
            self._command_dialog.close_dialog()
            self._viewport.clear_preview_mesh()
            self._doc = nxt
            self._selected_face = None
            self._selected_faces.clear()
            self._selected_edges.clear()
            self._lbl_status_left.setText("Redid change")
            self._rebuild()

    # ------------------------------------------------------------------ Sketch Workflow

    def _start_create_sketch(self) -> None:
        if self._editing_sketch_id is not None:
            return
        self._command_dialog.close_dialog()
        self._viewport.clear_preview_mesh()
        if self._selected_face is not None:
            self._create_sketch_on_selected_face()
            return
        self._browser._origin_visible = True
        self._viewport.set_visibility(
            self._browser._body_visible, self._browser._sketches_visible, True
        )
        self._viewport.set_pick_mode("pick_plane")
        self._plane_chooser_bar.setVisible(True)
        self._position_viewport_overlays()
        self._lbl_status_left.setText(
            "Select an Origin Plane (XY / XZ / YZ), Construction Plane, or planar face to start sketching."
        )

    def _cancel_plane_pick(self) -> None:
        self._plane_chooser_bar.setVisible(False)
        self._viewport.set_pick_mode("default")
        self._lbl_status_left.setText("Sketch plane selection cancelled")

    def _on_origin_plane_picked(self, plane_kind: str) -> None:
        self._plane_chooser_bar.setVisible(False)
        self._create_sketch_on_origin(plane_kind)

    def _on_construction_plane_picked(self, plane_feature_id: str) -> None:
        self._plane_chooser_bar.setVisible(False)
        self._create_sketch_on_plane_feature(plane_feature_id)

    def _create_sketch_on_origin(self, plane_kind: str) -> None:
        sk = SketchFeature(
            name=self._doc.next_feature_name("Sketch"),
            plane_kind=plane_kind,  # type: ignore[arg-type]
        )
        self._begin_new_sketch(sk)

    def _create_sketch_on_plane_feature(self, plane_feature_id: str) -> None:
        sk = SketchFeature(
            name=self._doc.next_feature_name("Sketch"),
            plane_kind="PLANE_FEATURE",
            plane_feature_id=plane_feature_id,
        )
        self._begin_new_sketch(sk)

    def _create_sketch_on_selected_face(self) -> None:
        if self._selected_face is None:
            return
        sk = SketchFeature(
            name=self._doc.next_feature_name("Sketch"),
            plane_kind="FACE",
            face_ref=self._selected_face,
        )
        self._begin_new_sketch(sk)

    def _begin_new_sketch(self, sk: SketchFeature) -> None:
        self._plane_chooser_bar.setVisible(False)
        self._sketch_pre_edit_snapshot = self._doc.to_dict()
        insert_at = self._doc.effective_feature_count()
        self._doc.features.insert(insert_at, sk)
        if self._doc.rollback_index is not None:
            self._doc.rollback_index = insert_at + 1
        self._selected_feature_id = sk.id
        self._enter_sketch_editor(sk.id, keep_snapshot=True)

    def _enter_sketch_editor(self, feature_id: str, keep_snapshot: bool = False) -> None:
        feat = self._doc.find_feature(feature_id)
        if not isinstance(feat, SketchFeature):
            return
        if not keep_snapshot:
            self._sketch_pre_edit_snapshot = self._doc.to_dict()
        self._editing_sketch_id = feat.id
        self._viewport.clear_preview_mesh()
        self._rebuild()

        if self._last_result is None or feat.id not in self._last_result.sketch_planes:
            QMessageBox.warning(
                self,
                "Sketch Plane Error",
                self._last_result.feature_errors.get(feat.id, "Could not resolve sketch plane")
                if self._last_result
                else "Rebuild failed",
            )
            self._cancel_sketch()
            return

        plane = self._last_result.sketch_planes[feat.id]
        self._tab_sketch.setVisible(True)
        self._btn_top_finish_sketch.setVisible(True)
        self._switch_ribbon_tab(1)

        self._viewport.enter_sketch_mode(
            feat.id,
            (float(plane.origin.X), float(plane.origin.Y), float(plane.origin.Z)),
            (float(plane.x_dir.X), float(plane.x_dir.Y), float(plane.x_dir.Z)),
            (float(plane.y_dir.X), float(plane.y_dir.Y), float(plane.y_dir.Z)),
            (float(plane.z_dir.X), float(plane.z_dir.Y), float(plane.z_dir.Z)),
            align_camera=True,
        )
        self._command_dialog.open_sketch_palette(feat)
        self._inspector.show_sketch(feat)
        self._lbl_status_left.setText(
            f"Editing {feat.name} — Click to sketch, type exact dimensions + Tab/Enter, or use Sketch Palette."
        )

    def _set_sketch_tool(self, tool_id: str) -> None:
        if tool_id in self._sketch_tool_buttons:
            self._sketch_tool_buttons[tool_id].setChecked(True)
        self._viewport.set_sketch_tool(tool_id)  # type: ignore[arg-type]

    def _update_snap_settings(self) -> None:
        self._viewport.set_sketch_snap(self._btn_snap.isChecked(), self._spin_snap.value())

    def _on_sketch_offset_changed(self, text: str) -> None:
        if self._editing_sketch_id is None:
            return
        feat = self._doc.find_feature(self._editing_sketch_id)
        if isinstance(feat, SketchFeature):
            feat.offset = text.strip() or "0"
            self._rebuild()
            if self._last_result and feat.id in self._last_result.sketch_planes:
                plane = self._last_result.sketch_planes[feat.id]
                self._viewport.enter_sketch_mode(
                    feat.id,
                    (float(plane.origin.X), float(plane.origin.Y), float(plane.origin.Z)),
                    (float(plane.x_dir.X), float(plane.x_dir.Y), float(plane.x_dir.Z)),
                    (float(plane.y_dir.X), float(plane.y_dir.Y), float(plane.y_dir.Z)),
                    (float(plane.z_dir.X), float(plane.z_dir.Y), float(plane.z_dir.Z)),
                    align_camera=False,
                )

    def _project_face_into_sketch(self) -> None:
        if self._editing_sketch_id is None or self._last_result is None or self._last_result.solid is None:
            self._lbl_status_left.setText("No active solid body to project face edges from.")
            return
        feat = self._doc.find_feature(self._editing_sketch_id)
        if not isinstance(feat, SketchFeature):
            return
        face_ref = self._selected_face or feat.face_ref
        if face_ref is None and self._last_result.scene.faces:
            first = self._last_result.scene.faces[0]
            face_ref = FaceReference(first.face_index, first.normal, first.center, first.area)
        if face_ref is None:
            self._lbl_status_left.setText("Select a solid face first to project its boundary edges.")
            return
        plane = self._last_result.sketch_planes.get(feat.id)
        projected = project_face_edges_to_sketch(
            self._last_result.solid, face_ref, target_plane=plane
        )
        if not projected:
            self._lbl_status_left.setText("No edges projected from selected face.")
            return
        feat.entities.extend(projected)
        self._rebuild()
        self._command_dialog.open_sketch_palette(feat, len(feat.entities) - 1)
        self._inspector.show_sketch(feat, len(feat.entities) - 1)
        self._lbl_status_left.setText(f"Projected {len(projected)} loop(s) into {feat.name}")

    def _on_viewport_sketch_entity_selected(self, entity_key: str) -> None:
        if self._editing_sketch_id is None:
            return
        feat = self._doc.find_feature(self._editing_sketch_id)
        if not isinstance(feat, SketchFeature):
            return
        idx: int | None = None
        for i, ent in enumerate(feat.entities):
            if ent.id == entity_key:
                idx = i
                break
        if idx is None:
            try:
                idx = int(entity_key)
            except ValueError:
                return
        self._command_dialog.select_sketch_entity_row(idx)
        self._inspector.select_sketch_entity_row(idx)

    def _on_sketch_entity_created(self, entity: SketchEntity) -> None:
        if self._editing_sketch_id is None:
            return
        feat = self._doc.find_feature(self._editing_sketch_id)
        if isinstance(feat, SketchFeature):
            feat.entities.append(entity)
            self._rebuild()
            self._command_dialog.open_sketch_palette(feat, len(feat.entities) - 1)
            self._inspector.show_sketch(feat, len(feat.entities) - 1)

    def _on_sketch_entity_updated(self, index: int, entity: SketchEntity) -> None:
        if self._editing_sketch_id is None:
            return
        feat = self._doc.find_feature(self._editing_sketch_id)
        if isinstance(feat, SketchFeature) and 0 <= index < len(feat.entities):
            feat.entities[index] = entity
            self._rebuild()
            self._command_dialog.open_sketch_palette(feat, index)
            self._inspector.show_sketch(feat, index)

    def _on_sketch_entity_deleted(self, index: int) -> None:
        if self._editing_sketch_id is None:
            return
        feat = self._doc.find_feature(self._editing_sketch_id)
        if isinstance(feat, SketchFeature) and 0 <= index < len(feat.entities):
            feat.entities.pop(index)
            self._rebuild()
            self._command_dialog.open_sketch_palette(feat)
            self._inspector.show_sketch(feat)

    def _finish_sketch(self) -> None:
        self._editing_sketch_id = None
        self._sketch_pre_edit_snapshot = None
        self._tab_sketch.setVisible(False)
        self._btn_top_finish_sketch.setVisible(False)
        self._switch_ribbon_tab(0)
        self._command_dialog.close_dialog()
        self._viewport.exit_sketch_mode()
        self._lbl_status_left.setText("Sketch finished — choose Extrude, Revolve, Sweep, or Loft.")
        self._commit_document_change(push_history=True)

    def _cancel_sketch(self) -> None:
        if self._sketch_pre_edit_snapshot is not None:
            self._doc = CadDocument.from_dict(self._sketch_pre_edit_snapshot)
        self._editing_sketch_id = None
        self._sketch_pre_edit_snapshot = None
        self._tab_sketch.setVisible(False)
        self._btn_top_finish_sketch.setVisible(False)
        self._switch_ribbon_tab(0)
        self._command_dialog.close_dialog()
        self._viewport.exit_sketch_mode()
        self._lbl_status_left.setText("Sketch cancelled")
        self._rebuild()

    # ------------------------------------------------------------------ Selection & Measure

    def _on_face_picked(self, face_ref: Any) -> None:
        if self._viewport._pick_mode == "pick_plane" and isinstance(face_ref, FaceReference):
            self._selected_face = face_ref
            self._create_sketch_on_selected_face()
            return

        mode = self._command_dialog.active_mode()
        if mode == "shell" and isinstance(face_ref, FaceReference):
            existing = next(
                (i for i, f in enumerate(self._selected_faces) if f.face_index == face_ref.face_index),
                None,
            )
            if existing is not None:
                self._selected_faces.pop(existing)
            else:
                self._selected_faces.append(face_ref)
            self._command_dialog.refresh_shell_faces(self._selected_faces)
            self._viewport.set_selected_face(face_ref.face_index)
            return

        self._selected_face = face_ref if isinstance(face_ref, FaceReference) else None
        if self._selected_face is not None:
            self._selected_edges.clear()
            self._viewport.set_selected_edges(set())

        if mode == "hole" and isinstance(face_ref, FaceReference) and self._last_result:
            # Check if planar
            fm = (
                self._last_result.scene.faces[face_ref.face_index]
                if 0 <= face_ref.face_index < len(self._last_result.scene.faces)
                else None
            )
            if fm is None or fm.is_planar:
                self._command_dialog.set_hole_face(face_ref)

        if self._last_result and self._editing_sketch_id is None:
            self._inspector.show_idle(
                self._last_result, self._selected_face, self._selected_edges, self._doc.material_id
            )

    def _on_edge_toggled(self, edge_ref: EdgeReference) -> None:
        existing = next(
            (i for i, e in enumerate(self._selected_edges) if e.edge_index == edge_ref.edge_index),
            None,
        )
        if existing is not None:
            self._selected_edges.pop(existing)
        else:
            self._selected_edges.append(edge_ref)
        self._selected_face = None
        self._viewport.set_selected_face(None)
        self._viewport.set_selected_edges({e.edge_index for e in self._selected_edges})
        self._command_dialog.refresh_edge_selection(self._selected_edges)
        if self._viewport._pick_mode == "pick_edges":
            self._inspector.refresh_edge_selection(self._selected_edges)
        elif self._last_result and self._editing_sketch_id is None:
            self._inspector.show_idle(
                self._last_result, self._selected_face, self._selected_edges, self._doc.material_id
            )

    def _clear_edges(self) -> None:
        self._selected_edges.clear()
        self._viewport.set_selected_edges(set())
        self._command_dialog.refresh_edge_selection(self._selected_edges)
        self._inspector.refresh_edge_selection(self._selected_edges)

    def _clear_shell_faces(self) -> None:
        self._selected_faces.clear()
        self._viewport.set_selected_face(None)
        self._command_dialog.refresh_shell_faces(self._selected_faces)

    def _on_measure_item_picked(self, payload: dict[str, Any]) -> None:
        if len(self._measure_items) >= 2:
            self._measure_items.clear()
        self._measure_items.append(payload)
        self._update_measure_state()

    def _clear_measure(self) -> None:
        self._measure_items.clear()
        self._viewport.set_measure_overlay(None)
        self._command_dialog.update_measure("—", "—", None)

    def _update_measure_state(self) -> None:
        if self._last_result is None or not self._measure_items:
            self._viewport.set_measure_overlay(None)
            self._command_dialog.update_measure("—", "—", None)
            return

        def _fmt(item: dict[str, Any]) -> str:
            ref = item["ref"]
            if item["kind"] == "face":
                return f"Face #{ref.face_index}"
            return f"Edge #{ref.edge_index}"

        item_a = self._measure_items[0]
        item_b = self._measure_items[1] if len(self._measure_items) > 1 else None
        try:
            m_res: MeasureResult = measure_geometry(
                self._last_result,
                item_a["ref"],
                None if item_b is None else item_b["ref"],
            )
        except Exception as exc:
            self._lbl_status_left.setText(f"Measure failed: {exc}")
            return

        self._viewport.set_measure_overlay(m_res)
        self._command_dialog.update_measure(
            _fmt(item_a),
            _fmt(item_b) if item_b else "—",
            m_res,
        )
        self._lbl_status_left.setText(f"Measure: {m_res.summary}")

    # ------------------------------------------------------------------ Context / Marking Menu

    def _on_viewport_context_menu(self, local_pos: QPoint, hit_info: dict[str, Any]) -> None:
        kind = str(hit_info.get("kind", "empty"))
        if kind == "sketch":
            self._show_classic_context_menu(local_pos, hit_info)
            return

        if kind == "origin_plane" and hit_info.get("origin_plane"):
            op = str(hit_info["origin_plane"])
            sketch_cb = lambda p=op: self._create_sketch_on_origin(p)
        elif kind == "construction_plane" and hit_info.get("plane_feature_id"):
            pfid = str(hit_info["plane_feature_id"])
            sketch_cb = lambda pid=pfid: self._create_sketch_on_plane_feature(pid)
        else:
            sketch_cb = self._start_create_sketch

        top_action = (
            MarkingAction("repeat", f"Repeat", self._last_command_kind, self._repeat_last_command)
            if self._last_command_kind
            else MarkingAction("primitive", "Primitive", "box", lambda: self._open_primitive_dialog("box"))
        )
        actions = [
            top_action,  # North
            MarkingAction("extrude", "Press Pull", "press_pull", lambda: self._open_extrude_dialog(None)),  # NE
            MarkingAction("fillet", "Fillet", "fillet", lambda: self._open_edge_op_dialog("fillet", None)),  # East
            MarkingAction("hole", "Hole", "hole", lambda: self._open_hole_dialog(None)),  # SE
            MarkingAction("sketch", "Sketch", "sketch", sketch_cb),  # South
            MarkingAction("move", "Move / Copy", "move", self._open_move_copy_dialog),  # SW
            MarkingAction("undo", "Undo", "undo", self._undo),  # West
            MarkingAction("measure", "Measure", "measure", self._open_measure_dialog),  # NW
        ]
        self._marking_menu.popup_at(
            self._viewport.mapToGlobal(local_pos),
            actions,
            classic_menu_cb=lambda lp=local_pos, hi=hit_info: self._show_classic_context_menu(lp, hi),
        )

    def _show_classic_context_menu(self, local_pos: QPoint, hit_info: dict[str, Any]) -> None:
        menu = QMenu(self)
        kind = str(hit_info.get("kind", "empty"))

        if kind == "sketch":
            for tool_id, label in (
                ("rect_2pt", "2-Point Rectangle"),
                ("rect_center", "Center Rectangle"),
                ("circle", "Circle"),
                ("slot", "Slot"),
                ("ngon", "Polygon"),
                ("polyline", "Line / Polyline"),
            ):
                menu.addAction(
                    get_icon(tool_id, color_mode=self._theme_mode, size=16),
                    label,
                    lambda t=tool_id: self._set_sketch_tool(t),
                )
            menu.addSeparator()
            menu.addAction(
                get_icon("project_face", color_mode=self._theme_mode, size=16),
                "Project Face Edges",
                self._project_face_into_sketch,
            )
            menu.addAction(
                get_icon("look_at", color_mode=self._theme_mode, size=16),
                "Look At Sketch Plane",
                self._viewport.look_at_sketch_plane,
            )
            menu.addSeparator()
            menu.addAction(
                get_icon("finish_sketch", color_mode=self._theme_mode, size=16),
                "Finish Sketch",
                self._finish_sketch,
            )
            menu.exec(self._viewport.mapToGlobal(local_pos))
            return

        if self._last_command_kind:
            menu.addAction(
                get_icon(self._last_command_kind, color_mode=self._theme_mode, size=16),
                f"Repeat {self._last_command_kind.replace('_', ' ').title()}",
                self._repeat_last_command,
            )
            menu.addSeparator()

        if kind == "origin_plane" and hit_info.get("origin_plane"):
            op = str(hit_info["origin_plane"])
            menu.addAction(
                get_icon("sketch", color_mode=self._theme_mode, size=16),
                f"Create Sketch on {op} Plane",
                lambda p=op: self._create_sketch_on_origin(p),
            )
            menu.addAction(
                get_icon("offset_plane", color_mode=self._theme_mode, size=16),
                f"Offset Plane from {op}...",
                lambda p=op: self._open_offset_plane_dialog(p, None),
            )
        elif kind == "construction_plane" and hit_info.get("plane_feature_id"):
            pfid = str(hit_info["plane_feature_id"])
            menu.addAction(
                get_icon("sketch", color_mode=self._theme_mode, size=16),
                "Create Sketch on Offset Plane",
                lambda pid=pfid: self._create_sketch_on_plane_feature(pid),
            )
        else:
            menu.addAction(
                get_icon("sketch", color_mode=self._theme_mode, size=16),
                "Create Sketch",
                self._start_create_sketch,
            )

        menu.addAction(
            get_icon("extrude", color_mode=self._theme_mode, size=16),
            "Extrude...",
            lambda: self._open_extrude_dialog(None),
        )
        menu.addAction(
            get_icon("fillet", color_mode=self._theme_mode, size=16),
            "Fillet...",
            lambda: self._open_edge_op_dialog("fillet", None),
        )
        menu.addAction(
            get_icon("chamfer", color_mode=self._theme_mode, size=16),
            "Chamfer...",
            lambda: self._open_edge_op_dialog("chamfer", None),
        )
        menu.addAction(
            get_icon("hole", color_mode=self._theme_mode, size=16),
            "Hole...",
            lambda: self._open_hole_dialog(None),
        )
        menu.addAction(
            get_icon("shell", color_mode=self._theme_mode, size=16),
            "Shell...",
            lambda: self._open_shell_dialog(None),
        )
        menu.addAction(
            get_icon("combine", color_mode=self._theme_mode, size=16),
            "Combine...",
            lambda: self._open_combine_dialog("cut"),
        )
        menu.addAction(
            get_icon("move", color_mode=self._theme_mode, size=16),
            "Move / Copy...",
            self._open_move_copy_dialog,
        )
        if kind == "face":
            menu.addAction(
                get_icon("offset_plane", color_mode=self._theme_mode, size=16),
                "Offset Plane from Face...",
                lambda: self._open_offset_plane_dialog("FACE", None),
            )
        menu.addSeparator()
        menu.addAction(
            get_icon("measure", color_mode=self._theme_mode, size=16),
            "Measure",
            self._open_measure_dialog,
        )
        menu.addAction(
            get_icon("fit", color_mode=self._theme_mode, size=16),
            "Fit View",
            self._viewport.fit_scene,
        )
        if kind == "edge":
            menu.addAction("Clear Edge Selection", self._clear_edges)

        menu.exec(self._viewport.mapToGlobal(local_pos))

    def _repeat_last_command(self) -> None:
        k = self._last_command_kind
        if k == "extrude":
            self._open_extrude_dialog(None)
        elif k == "revolve":
            self._open_revolve_dialog(None)
        elif k == "hole":
            self._open_hole_dialog(None)
        elif k == "shell":
            self._open_shell_dialog(None)
        elif k == "sweep":
            self._open_sweep_dialog(None)
        elif k == "loft":
            self._open_loft_dialog(None)
        elif k == "pattern":
            self._open_pattern_dialog(None)
        elif k == "mirror":
            self._open_mirror_dialog(None)
        elif k == "offset_plane":
            self._open_offset_plane_dialog("XY", None)
        elif k in ("fillet", "chamfer"):
            self._open_edge_op_dialog(k, None)

    # ------------------------------------------------------------------ Feature Dialog Openers & Previews

    def _prepare_operation_open(self) -> None:
        if self._editing_sketch_id is not None:
            self._finish_sketch()
        self._viewport.set_measure_overlay(None)
        self._viewport.clear_preview_mesh()

    def _has_existing_solid(self) -> bool:
        return bool(self._last_result and self._last_result.solid is not None)

    def _extrude_specific_sketch(self, sketch_id: str) -> None:
        self._open_extrude_dialog(None)
        idx = self._command_dialog._ex_sketch.findData(sketch_id)
        if idx >= 0:
            self._command_dialog._ex_sketch.setCurrentIndex(idx)

    def _prompt_starter_for_empty(self, action_name: str, need_sketch_only: bool = False) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle(f"{action_name} — Start Geometry")
        box.setText(
            f"{action_name} needs {'a 2D Sketch profile' if need_sketch_only else 'an existing 3D solid body'}."
        )
        btn_sketch = box.addButton("Sketch on XY Plane", QMessageBox.ButtonRole.AcceptRole)
        btn_box = None if need_sketch_only else box.addButton("Create Starter Box", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked == btn_sketch:
            self._create_sketch_on_origin("XY")
            return False
        if btn_box is not None and clicked == btn_box:
            self._create_primitive_box()
            return True
        return False

    def _open_extrude_dialog(self, feature: ExtrudeFeature | None) -> None:
        self._prepare_operation_open()
        if not any(isinstance(f, SketchFeature) for f in self._doc.features):
            self._prompt_starter_for_empty("Extrude", need_sketch_only=True)
            return
        self._last_command_kind = "extrude"
        self._viewport.set_pick_mode("default")
        self._command_dialog.open_extrude(
            self._doc, feature, has_existing_solid=self._has_existing_solid()
        )
        self._inspector.show_extrude(
            self._doc, feature, has_existing_solid=self._has_existing_solid()
        )
        self._lbl_status_left.setText("Extrude — adjust parameters to preview live in 3D")

    def _open_revolve_dialog(self, feature: RevolveFeature | None) -> None:
        self._prepare_operation_open()
        if not any(isinstance(f, SketchFeature) for f in self._doc.features):
            self._prompt_starter_for_empty("Revolve", need_sketch_only=True)
            return
        self._last_command_kind = "revolve"
        self._viewport.set_pick_mode("default")
        self._command_dialog.open_revolve(
            self._doc, feature, has_existing_solid=self._has_existing_solid()
        )
        self._inspector.show_revolve(
            self._doc, feature, has_existing_solid=self._has_existing_solid()
        )
        self._lbl_status_left.setText("Revolve — adjust angle/axis to preview live in 3D")

    def _open_hole_dialog(self, feature: HoleFeature | None) -> None:
        self._prepare_operation_open()
        if not self._has_existing_solid() and feature is None:
            if not self._prompt_starter_for_empty("Hole"):
                return
        self._last_command_kind = "hole"
        self._viewport.set_pick_mode("default")
        self._command_dialog.open_hole(self._doc, self._selected_face, feature)
        self._lbl_status_left.setText("Hole — click a planar face and adjust diameter/type")

    def _open_shell_dialog(self, feature: ShellFeature | None) -> None:
        self._prepare_operation_open()
        if not self._has_existing_solid() and feature is None:
            if not self._prompt_starter_for_empty("Shell"):
                return
        self._last_command_kind = "shell"
        self._viewport.set_pick_mode("default")
        if feature is not None:
            self._selected_faces = list(feature.open_faces)
        elif self._selected_face is not None and not self._selected_faces:
            self._selected_faces = [self._selected_face]
        self._command_dialog.open_shell(self._selected_faces, feature)
        self._lbl_status_left.setText("Shell — click faces to remove and enter wall thickness")

    def _open_sweep_dialog(self, feature: SweepFeature | None) -> None:
        self._prepare_operation_open()
        if not any(isinstance(f, SketchFeature) for f in self._doc.features):
            self._prompt_starter_for_empty("Sweep", need_sketch_only=True)
            return
        self._last_command_kind = "sweep"
        self._viewport.set_pick_mode("default")
        self._command_dialog.open_sweep(
            self._doc,
            self._selected_edges,
            feature,
            has_existing_solid=self._has_existing_solid(),
        )
        self._lbl_status_left.setText("Sweep — select profile sketch and path sketch or edges")

    def _open_loft_dialog(self, feature: LoftFeature | None) -> None:
        self._prepare_operation_open()
        sketches = [f for f in self._doc.features if isinstance(f, SketchFeature)]
        if len(sketches) < 2 and feature is None:
            QMessageBox.information(
                self, "Need 2+ Sketches", "Loft requires at least two 2D sketches on separate planes."
            )
            return
        self._last_command_kind = "loft"
        self._viewport.set_pick_mode("default")
        self._command_dialog.open_loft(
            self._doc, feature, has_existing_solid=self._has_existing_solid()
        )
        self._lbl_status_left.setText("Loft — check 2 or more profiles in order")

    def _open_pattern_dialog(self, feature: PatternFeature | None) -> None:
        self._prepare_operation_open()
        if not self._has_existing_solid() and feature is None:
            if not self._prompt_starter_for_empty("Pattern"):
                return
        self._last_command_kind = "pattern"
        self._viewport.set_pick_mode("default")
        self._command_dialog.open_pattern(self._doc, "rectangular", feature)
        self._lbl_status_left.setText("Pattern — configure rectangular or circular copies")

    def _open_mirror_dialog(self, feature: MirrorFeature | None) -> None:
        self._prepare_operation_open()
        if not self._has_existing_solid() and feature is None:
            if not self._prompt_starter_for_empty("Mirror"):
                return
        self._last_command_kind = "mirror"
        self._viewport.set_pick_mode("default")
        self._command_dialog.open_mirror(self._doc, self._selected_face, feature)
        self._lbl_status_left.setText("Mirror — choose mirror plane and target")

    def _open_offset_plane_dialog(
        self, default_base: str = "XY", feature: OffsetPlaneFeature | None = None
    ) -> None:
        self._prepare_operation_open()
        self._last_command_kind = "offset_plane"
        self._viewport.set_pick_mode("default")
        self._command_dialog.open_offset_plane(
            self._doc, default_base, self._selected_face, feature
        )
        self._lbl_status_left.setText("Offset Plane — set base plane and offset distance")

    def _open_edge_op_dialog(
        self, kind: str, feature: FilletFeature | ChamferFeature | None
    ) -> None:
        self._prepare_operation_open()
        if not self._has_existing_solid() and feature is None:
            if not self._prompt_starter_for_empty(kind.capitalize()):
                return
        self._last_command_kind = kind
        if feature is not None:
            self._selected_edges = list(feature.edges)
            self._viewport.set_selected_edges({e.edge_index for e in self._selected_edges})
        self._viewport.set_pick_mode("pick_edges")
        self._command_dialog.open_edge_operation(kind, self._selected_edges, feature)
        self._inspector.show_edge_operation(kind, self._selected_edges, feature)
        self._lbl_status_left.setText(f"{kind.capitalize()} — click edges in 3D view and enter value")

    def _open_measure_dialog(self) -> None:
        self._prepare_operation_open()
        self._measure_items.clear()
        self._viewport.set_pick_mode("measure")
        self._command_dialog.open_measure("—", "—", None)
        self._lbl_status_left.setText("Measure — click 1 or 2 faces/edges in the 3D viewport")

    def _open_appearance_dialog(self) -> None:
        self._prepare_operation_open()
        self._viewport.set_pick_mode("default")
        self._command_dialog.open_appearance(self._doc.material_id)
        self._lbl_status_left.setText("Appearance — select a physical material preset")

    def _on_preview_requested(self, op_kind: str, params: dict[str, Any]) -> None:
        mesh = evaluate_preview_solid(self._doc, op_kind, params)
        op_mode = str(params.get("operation", "new_body"))
        if op_kind in ("hole", "shell"):
            op_mode = "cut"
        self._viewport.set_preview_mesh(mesh if mesh.faces else None, op_mode)

    # ------------------------------------------------------------------ Feature Commits

    def _insert_feature(self, feat: Any) -> None:
        insert_at = self._doc.effective_feature_count()
        self._doc.features.insert(insert_at, feat)
        if self._doc.rollback_index is not None:
            self._doc.rollback_index = insert_at + 1
        self._selected_feature_id = feat.id

    def _finish_command(self, status_msg: str) -> None:
        self._command_dialog.close_dialog()
        self._viewport.clear_preview_mesh()
        self._viewport.set_pick_mode("default")
        self._lbl_status_left.setText(status_msg)
        self._commit_document_change()

    def _apply_extrude(self, feature_id: object, payload: dict[str, Any]) -> None:
        extent = str(payload.get("extent", "distance"))
        if isinstance(feature_id, str):
            feat = self._doc.find_feature(feature_id)
            if isinstance(feat, ExtrudeFeature):
                feat.sketch_id = str(payload["sketch_id"])
                feat.operation = payload["operation"]  # type: ignore[assignment]
                feat.direction = payload["direction"]  # type: ignore[assignment]
                feat.extent = extent  # type: ignore[assignment]
                feat.distance = payload["distance"]
                feat.taper_deg = payload["taper_deg"]
        else:
            feat = ExtrudeFeature(
                name=self._doc.next_feature_name("Extrude"),
                sketch_id=str(payload["sketch_id"]),
                operation=payload["operation"],  # type: ignore[arg-type]
                direction=payload["direction"],  # type: ignore[arg-type]
                extent=extent,  # type: ignore[arg-type]
                distance=payload["distance"],
                taper_deg=payload["taper_deg"],
            )
            self._insert_feature(feat)
        self._finish_command("Extrude applied")

    def _apply_revolve(self, feature_id: object, payload: dict[str, Any]) -> None:
        if isinstance(feature_id, str):
            feat = self._doc.find_feature(feature_id)
            if isinstance(feat, RevolveFeature):
                feat.sketch_id = str(payload["sketch_id"])
                feat.axis = payload["axis"]  # type: ignore[assignment]
                feat.angle_deg = payload["angle_deg"]
                feat.operation = payload["operation"]  # type: ignore[assignment]
        else:
            feat = RevolveFeature(
                name=self._doc.next_feature_name("Revolve"),
                sketch_id=str(payload["sketch_id"]),
                axis=payload["axis"],  # type: ignore[arg-type]
                angle_deg=payload["angle_deg"],
                operation=payload["operation"],  # type: ignore[arg-type]
            )
            self._insert_feature(feat)
        self._finish_command("Revolve applied")

    def _apply_hole(self, feature_id: object, payload: dict[str, Any]) -> None:
        face_raw = payload.get("face_ref")
        face_ref = FaceReference.from_dict(face_raw) if isinstance(face_raw, dict) else None
        pkind = str(payload.get("plane_kind", "FACE"))
        if pkind == "FACE" and face_ref is None:
            QMessageBox.warning(
                self, "Select Face", "Click a planar face in the 3D view or switch Target to XY/XZ/YZ."
            )
            return
        if isinstance(feature_id, str):
            feat = self._doc.find_feature(feature_id)
            if isinstance(feat, HoleFeature):
                feat.plane_kind = pkind  # type: ignore[assignment]
                feat.face_ref = face_ref
                feat.plane_feature_id = payload.get("plane_feature_id")
                feat.x = payload["x"]
                feat.y = payload["y"]
                feat.hole_type = payload["hole_type"]  # type: ignore[assignment]
                feat.diameter = payload["diameter"]
                feat.depth = payload["depth"]
                feat.through_all = bool(payload["through_all"])
                feat.csink_diameter = payload["csink_diameter"]
                feat.csink_angle = payload["csink_angle"]
                feat.cbore_diameter = payload["cbore_diameter"]
                feat.cbore_depth = payload["cbore_depth"]
        else:
            feat = HoleFeature(
                name=self._doc.next_feature_name("Hole"),
                plane_kind=pkind,  # type: ignore[arg-type]
                face_ref=face_ref,
                plane_feature_id=payload.get("plane_feature_id"),
                x=payload["x"],
                y=payload["y"],
                hole_type=payload["hole_type"],  # type: ignore[arg-type]
                diameter=payload["diameter"],
                depth=payload["depth"],
                through_all=bool(payload["through_all"]),
                csink_diameter=payload["csink_diameter"],
                csink_angle=payload["csink_angle"],
                cbore_diameter=payload["cbore_diameter"],
                cbore_depth=payload["cbore_depth"],
            )
            self._insert_feature(feat)
        self._finish_command("Hole applied")

    def _apply_shell(self, feature_id: object, payload: dict[str, Any]) -> None:
        faces = [
            FaceReference.from_dict(f)
            for f in payload.get("open_faces", [])
            if isinstance(f, dict)
        ]
        if isinstance(feature_id, str):
            feat = self._doc.find_feature(feature_id)
            if isinstance(feat, ShellFeature):
                feat.open_faces = faces
                feat.thickness = payload["thickness"]
                feat.direction = payload["direction"]  # type: ignore[assignment]
        else:
            feat = ShellFeature(
                name=self._doc.next_feature_name("Shell"),
                open_faces=faces,
                thickness=payload["thickness"],
                direction=payload["direction"],  # type: ignore[arg-type]
            )
            self._insert_feature(feat)
        self._selected_faces.clear()
        self._viewport.set_selected_face(None)
        self._finish_command("Shell applied")

    def _apply_sweep(self, feature_id: object, payload: dict[str, Any]) -> None:
        edges = [
            EdgeReference.from_dict(e)
            for e in payload.get("path_edges", [])
            if isinstance(e, dict)
        ]
        if isinstance(feature_id, str):
            feat = self._doc.find_feature(feature_id)
            if isinstance(feat, SweepFeature):
                feat.profile_sketch_id = str(payload["profile_sketch_id"])
                feat.path_source = payload["path_source"]  # type: ignore[assignment]
                feat.path_sketch_id = str(payload.get("path_sketch_id", ""))
                feat.path_edges = edges
                feat.transition = payload["transition"]  # type: ignore[assignment]
                feat.operation = payload["operation"]  # type: ignore[assignment]
        else:
            feat = SweepFeature(
                name=self._doc.next_feature_name("Sweep"),
                profile_sketch_id=str(payload["profile_sketch_id"]),
                path_source=payload["path_source"],  # type: ignore[arg-type]
                path_sketch_id=str(payload.get("path_sketch_id", "")),
                path_edges=edges,
                transition=payload["transition"],  # type: ignore[arg-type]
                operation=payload["operation"],  # type: ignore[arg-type]
            )
            self._insert_feature(feat)
        self._finish_command("Sweep applied")

    def _apply_loft(self, feature_id: object, payload: dict[str, Any]) -> None:
        sids = [str(s) for s in payload.get("sketch_ids", [])]
        if len(sids) < 2:
            QMessageBox.warning(self, "Loft Profiles", "Select at least 2 sketch profiles for Loft.")
            return
        if isinstance(feature_id, str):
            feat = self._doc.find_feature(feature_id)
            if isinstance(feat, LoftFeature):
                feat.sketch_ids = sids
                feat.ruled = bool(payload.get("ruled", False))
                feat.operation = payload["operation"]  # type: ignore[assignment]
        else:
            feat = LoftFeature(
                name=self._doc.next_feature_name("Loft"),
                sketch_ids=sids,
                ruled=bool(payload.get("ruled", False)),
                operation=payload["operation"],  # type: ignore[arg-type]
            )
            self._insert_feature(feat)
        self._finish_command("Loft applied")

    def _apply_pattern(self, feature_id: object, payload: dict[str, Any]) -> None:
        center = tuple(payload.get("center", ["0", "0", "0"]))
        if isinstance(feature_id, str):
            feat = self._doc.find_feature(feature_id)
            if isinstance(feat, PatternFeature):
                feat.pattern_type = payload["pattern_type"]  # type: ignore[assignment]
                feat.target_mode = payload["target_mode"]  # type: ignore[assignment]
                feat.target_feature_id = payload.get("target_feature_id")
                feat.dir1_axis = payload["dir1_axis"]  # type: ignore[assignment]
                feat.count1 = payload["count1"]
                feat.spacing1 = payload["spacing1"]
                feat.dir2_axis = payload["dir2_axis"]  # type: ignore[assignment]
                feat.count2 = payload["count2"]
                feat.spacing2 = payload["spacing2"]
                feat.axis = payload["axis"]  # type: ignore[assignment]
                feat.count = payload["count"]
                feat.total_angle = payload["total_angle"]
                feat.center = center  # type: ignore[assignment]
        else:
            feat = PatternFeature(
                name=self._doc.next_feature_name("Pattern"),
                pattern_type=payload["pattern_type"],  # type: ignore[arg-type]
                target_mode=payload["target_mode"],  # type: ignore[arg-type]
                target_feature_id=payload.get("target_feature_id"),
                dir1_axis=payload["dir1_axis"],  # type: ignore[arg-type]
                count1=payload["count1"],
                spacing1=payload["spacing1"],
                dir2_axis=payload["dir2_axis"],  # type: ignore[arg-type]
                count2=payload["count2"],
                spacing2=payload["spacing2"],
                axis=payload["axis"],  # type: ignore[arg-type]
                count=payload["count"],
                total_angle=payload["total_angle"],
                center=center,  # type: ignore[arg-type]
            )
            self._insert_feature(feat)
        self._finish_command("Pattern applied")

    def _apply_mirror(self, feature_id: object, payload: dict[str, Any]) -> None:
        face_raw = payload.get("face_ref")
        face_ref = FaceReference.from_dict(face_raw) if isinstance(face_raw, dict) else None
        if isinstance(feature_id, str):
            feat = self._doc.find_feature(feature_id)
            if isinstance(feat, MirrorFeature):
                feat.mirror_plane = payload["mirror_plane"]  # type: ignore[assignment]
                feat.face_ref = face_ref
                feat.plane_feature_id = payload.get("plane_feature_id")
                feat.keep_original = bool(payload.get("keep_original", True))
                feat.target_mode = payload["target_mode"]  # type: ignore[assignment]
                feat.target_feature_id = payload.get("target_feature_id")
        else:
            feat = MirrorFeature(
                name=self._doc.next_feature_name("Mirror"),
                mirror_plane=payload["mirror_plane"],  # type: ignore[arg-type]
                face_ref=face_ref,
                plane_feature_id=payload.get("plane_feature_id"),
                keep_original=bool(payload.get("keep_original", True)),
                target_mode=payload["target_mode"],  # type: ignore[arg-type]
                target_feature_id=payload.get("target_feature_id"),
            )
            self._insert_feature(feat)
        self._finish_command("Mirror applied")

    def _apply_offset_plane(self, feature_id: object, payload: dict[str, Any]) -> None:
        face_raw = payload.get("face_ref")
        face_ref = FaceReference.from_dict(face_raw) if isinstance(face_raw, dict) else None
        if isinstance(feature_id, str):
            feat = self._doc.find_feature(feature_id)
            if isinstance(feat, OffsetPlaneFeature):
                feat.base_plane = payload["base_plane"]  # type: ignore[assignment]
                feat.face_ref = face_ref
                feat.base_plane_id = payload.get("base_plane_id")
                feat.offset = payload["offset"]
        else:
            feat = OffsetPlaneFeature(
                name=self._doc.next_feature_name("Offset Plane"),
                base_plane=payload["base_plane"],  # type: ignore[arg-type]
                face_ref=face_ref,
                base_plane_id=payload.get("base_plane_id"),
                offset=payload["offset"],
            )
            self._insert_feature(feat)
        self._finish_command("Offset plane created")

    def _apply_edge_op(self, kind: str, feature_id: object, payload: dict[str, Any]) -> None:
        mode = str(payload["mode"])
        val = payload.get("value") or payload.get("radius") or payload.get("distance") or "2"
        if mode == "edges" and not self._selected_edges:
            QMessageBox.warning(
                self,
                "No Edges Selected",
                "Click at least one edge in the 3D view, or switch mode to 'all_edges'.",
            )
            return

        if isinstance(feature_id, str):
            feat = self._doc.find_feature(feature_id)
            if isinstance(feat, FilletFeature):
                feat.mode = mode  # type: ignore[assignment]
                feat.edges = list(self._selected_edges)
                feat.radius = val
            elif isinstance(feat, ChamferFeature):
                feat.mode = mode  # type: ignore[assignment]
                feat.edges = list(self._selected_edges)
                feat.distance = val
        else:
            if kind == "fillet":
                feat = FilletFeature(
                    name=self._doc.next_feature_name("Fillet"),
                    mode=mode,  # type: ignore[arg-type]
                    edges=list(self._selected_edges),
                    radius=val,
                )
            else:
                feat = ChamferFeature(
                    name=self._doc.next_feature_name("Chamfer"),
                    mode=mode,  # type: ignore[arg-type]
                    edges=list(self._selected_edges),
                    distance=val,
                )
            self._insert_feature(feat)

        self._selected_edges.clear()
        self._viewport.set_selected_edges(set())
        self._finish_command(f"{kind.capitalize()} applied")

    def _cancel_operation(self) -> None:
        self._command_dialog.close_dialog()
        self._viewport.clear_preview_mesh()
        self._viewport.set_measure_overlay(None)
        self._viewport.set_pick_mode("default")
        self._measure_items.clear()
        self._lbl_status_left.setText("Ready")
        if self._last_result:
            self._inspector.show_idle(
                self._last_result, self._selected_face, self._selected_edges, self._doc.material_id
            )

    # ------------------------------------------------------------------ Timeline & Parameters

    def _on_feature_clicked(self, feature_id: str) -> None:
        self._selected_feature_id = feature_id
        if self._last_result is not None:
            self._timeline.refresh(self._doc, self._last_result, self._selected_feature_id)
        feat = self._doc.find_feature(feature_id)
        if feat is not None:
            st = (
                self._last_result.feature_statuses.get(feat.id, "ok")
                if self._last_result
                else "ok"
            )
            self._lbl_status_left.setText(
                f"Selected {feat.name} [{st}] — Double-click to edit"
            )

    def _on_feature_edit(self, feature_id: str) -> None:
        self._selected_feature_id = feature_id
        feat = self._doc.find_feature(feature_id)
        if isinstance(feat, SketchFeature):
            self._enter_sketch_editor(feat.id)
        elif isinstance(feat, ExtrudeFeature):
            self._open_extrude_dialog(feat)
        elif isinstance(feat, RevolveFeature):
            self._open_revolve_dialog(feat)
        elif isinstance(feat, HoleFeature):
            self._open_hole_dialog(feat)
        elif isinstance(feat, ShellFeature):
            self._open_shell_dialog(feat)
        elif isinstance(feat, SweepFeature):
            self._open_sweep_dialog(feat)
        elif isinstance(feat, LoftFeature):
            self._open_loft_dialog(feat)
        elif isinstance(feat, PatternFeature):
            self._open_pattern_dialog(feat)
        elif isinstance(feat, MirrorFeature):
            self._open_mirror_dialog(feat)
        elif isinstance(feat, OffsetPlaneFeature):
            self._open_offset_plane_dialog(feat.base_plane, feat)
        elif isinstance(feat, FilletFeature):
            self._open_edge_op_dialog("fillet", feat)
        elif isinstance(feat, ChamferFeature):
            self._open_edge_op_dialog("chamfer", feat)

    def _toggle_suppress_feature(self, feature_id: str) -> None:
        feat = self._doc.find_feature(feature_id)
        if feat is not None:
            feat.suppressed = not feat.suppressed
            self._commit_document_change()

    def _delete_feature(self, feature_id: str) -> None:
        self._doc.features = [f for f in self._doc.features if f.id != feature_id]
        if self._selected_feature_id == feature_id:
            self._selected_feature_id = None
        if self._doc.rollback_index is not None and self._doc.rollback_index > len(self._doc.features):
            self._doc.rollback_index = None
        self._commit_document_change()

    def _on_rollback_changed(self, target: object) -> None:
        if isinstance(target, tuple) and len(target) == 2 and target[0] == "after":
            fid = str(target[1])
            idx = next((i for i, f in enumerate(self._doc.features) if f.id == fid), None)
            self._doc.rollback_index = None if idx is None else idx + 1
        elif target is None:
            self._doc.rollback_index = None
        elif isinstance(target, int):
            self._doc.rollback_index = target
        self._commit_document_change()

    def _open_parameters_dialog(self) -> None:
        dlg = ParametersDialog(self._doc.parameters, self, theme_mode=self._theme_mode)
        if dlg.exec() == ParametersDialog.DialogCode.Accepted:
            self._doc.parameters = dlg.result_parameters()
            self._commit_document_change()

    # ------------------------------------------------------------------ Universal Import / Export & Drag-Drop

    def _ensure_design_workspace(self) -> None:
        sess = self._active_session()
        if sess is None or sess.custom_widget is not None:
            self._create_session_from_template("part_design", units="mm")
        elif self._home_active:
            self._set_home_active(False)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # type: ignore[override]
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                p = url.toLocalFile().lower()
                if p.endswith((
                    ".stl", ".obj", ".3mf", ".step", ".stp",
                    ".iges", ".igs", ".brep", ".dxf", ".svg", ".cad.json",
                )):
                    event.acceptProposedAction()
                    return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # type: ignore[override]
        if event.mimeData().hasUrls():
            handled = False
            for url in event.mimeData().urls():
                local = url.toLocalFile()
                if not local:
                    continue
                low = local.lower()
                if low.endswith(".cad.json"):
                    self._open_project_path(local)
                    handled = True
                elif low.endswith((
                    ".stl", ".obj", ".3mf", ".step", ".stp",
                    ".iges", ".igs", ".brep", ".dxf", ".svg",
                )):
                    self._import_3d_file(local, show_options=False)
                    handled = True
            if handled:
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def _open_project_path(self, path: str) -> None:
        try:
            doc = CadDocument.from_json(Path(path).read_text(encoding="utf-8"))
        except Exception as exc:
            QMessageBox.critical(self, "Open Project Failed", str(exc))
            return
        self._ensure_design_workspace()
        self._doc = doc
        self._history = UndoHistory(self._doc)
        self._current_file_path = path
        self._rebuild(fit_camera=True)
        self._lbl_status_left.setText(f"Opened project: {Path(path).name}")

    def _import_step_file(self, path: str, operation: str | None = None) -> None:
        self._ensure_design_workspace()
        op = operation or ("join" if self._has_existing_solid() else "new_body")
        ext = Path(path).suffix.lower()
        tag = "IGES" if ext in (".iges", ".igs") else ("BREP" if ext == ".brep" else "STEP")
        feat = StepImportFeature(
            name=self._doc.next_feature_name(f"{tag} Import"),
            file_path=path,
            operation=op,  # type: ignore[arg-type]
        )
        self._insert_feature(feat)
        self._history.push(self._doc)
        self._rebuild(fit_camera=True)
        self._lbl_status_left.setText(f"Imported {tag}: {Path(path).name}")

    def _import_3d_file(self, path: str, show_options: bool = True) -> None:
        ext = Path(path).suffix.lower()
        if ext in (".dxf", ".svg"):
            self._import_2d_sketch_file(path)
            return
        if ext in (".step", ".stp", ".iges", ".igs", ".brep"):
            self._import_step_file(path)
            return
        if ext in (".stl", ".obj", ".3mf"):
            self._ensure_design_workspace()
            unit = "mm"
            scale = "1.0"
            center_xy = True
            ground_z = True
            repair = True
            convert_to_brep = False
            if show_options:
                dlg = Import3DDialog(path, self)
                if dlg.exec() != QDialog.DialogCode.Accepted:
                    return
                unit = dlg.cmb_units.currentText()
                scale = dlg.ed_scale.text().strip() or "1.0"
                center_xy = dlg.chk_center.isChecked()
                ground_z = dlg.chk_ground.isChecked()
                repair = dlg.chk_repair.isChecked()
                convert_to_brep = dlg.chk_convert.isChecked()
            fmt_label = ext.lstrip(".").upper()
            feat = MeshImportFeature(
                name=self._doc.next_feature_name(f"{fmt_label} Mesh"),
                file_path=path,
                file_format=ext.lstrip(".") if ext in (".stl", ".obj", ".3mf") else "stl",  # type: ignore[arg-type]
                source_units=unit,  # type: ignore[arg-type]
                scale=scale,
                center_on_origin=center_xy,
                place_on_ground=ground_z,
                repair_on_load=repair,
                convert_to_solid=convert_to_brep,
            )
            self._insert_feature(feat)
            self._history.push(self._doc)
            self._rebuild(fit_camera=True)
            self._lbl_status_left.setText(f"Imported {fmt_label}: {Path(path).name}")
            return
        QMessageBox.warning(self, "Unsupported Format", f"Unsupported 3D file extension: {ext}")

    def _import_step(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import 3D CAD / Mesh Model",
            "",
            "All 3D CAD & Mesh (*.stl *.obj *.3mf *.step *.stp *.iges *.igs *.brep);;"
            "STL Mesh (*.stl);;"
            "Wavefront OBJ (*.obj);;"
            "3MF Additive (*.3mf);;"
            "STEP / IGES / BREP (*.step *.stp *.iges *.igs *.brep);;"
            "2D Sketches (*.dxf *.svg)",
        )
        if not path:
            return
        self._import_3d_file(path, show_options=True)

    def _import_2d_sketch(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import 2D Sketch Vector", "", "2D Vector (*.dxf *.svg)"
        )
        if not path:
            return
        self._import_2d_sketch_file(path)

    def _import_2d_sketch_file(self, path: str) -> None:
        self._ensure_design_workspace()
        try:
            entities = import_2d_sketch_entities(path)
        except Exception as exc:
            QMessageBox.critical(self, "2D Sketch Import Failed", str(exc))
            return
        sk = SketchFeature(
            name=self._doc.next_feature_name(f"{Path(path).stem[:14]} Sketch"),
            plane_kind="XY",
            entities=entities,
        )
        self._insert_feature(sk)
        self._commit_document_change(push_history=True)
        self._viewport.fit_scene()
        self._lbl_status_left.setText(f"Imported {len(entities)} sketch curves from {Path(path).name}")

    def _export_step(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export STEP File",
            f"{self._doc.name.lower().replace(' ', '_')}.step",
            "STEP CAD (*.step *.stp)",
        )
        if not path:
            return
        try:
            out = export_document_step(self._doc, path)
            self._lbl_status_left.setText(f"Exported STEP: {out}")
            QMessageBox.information(self, "STEP Export Complete", f"Saved STEP model to:\n{out}")
        except KernelError as exc:
            QMessageBox.critical(self, "STEP Export Failed", str(exc))

    def _export_stl(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export STL Mesh",
            f"{self._doc.name.lower().replace(' ', '_')}.stl",
            "STL Mesh (*.stl)",
        )
        if not path:
            return
        try:
            out = export_document_stl(self._doc, path)
            self._lbl_status_left.setText(f"Exported STL: {out}")
            QMessageBox.information(self, "STL Export Complete", f"Saved STL mesh to:\n{out}")
        except KernelError as exc:
            QMessageBox.critical(self, "STL Export Failed", str(exc))

    def _export_obj(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export OBJ Mesh",
            f"{self._doc.name.lower().replace(' ', '_')}.obj",
            "Wavefront OBJ (*.obj)",
        )
        if not path:
            return
        try:
            out = export_document_obj(self._doc, path)
            self._lbl_status_left.setText(f"Exported OBJ: {out}")
            QMessageBox.information(self, "OBJ Export Complete", f"Saved OBJ mesh to:\n{out}")
        except KernelError as exc:
            QMessageBox.critical(self, "OBJ Export Failed", str(exc))

    def _export_3mf(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export 3MF Mesh",
            f"{self._doc.name.lower().replace(' ', '_')}.3mf",
            "3MF Package (*.3mf)",
        )
        if not path:
            return
        try:
            out = export_document_3mf(self._doc, path)
            self._lbl_status_left.setText(f"Exported 3MF: {out}")
            QMessageBox.information(self, "3MF Export Complete", f"Saved 3MF package to:\n{out}")
        except KernelError as exc:
            QMessageBox.critical(self, "3MF Export Failed", str(exc))

    def _export_iges(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export IGES File",
            f"{self._doc.name.lower().replace(' ', '_')}.iges",
            "IGES CAD (*.iges *.igs)",
        )
        if not path:
            return
        try:
            out = export_document_iges(self._doc, path)
            self._lbl_status_left.setText(f"Exported IGES: {out}")
            QMessageBox.information(self, "IGES Export Complete", f"Saved IGES model to:\n{out}")
        except KernelError as exc:
            QMessageBox.critical(self, "IGES Export Failed", str(exc))

    def _export_brep(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export OpenCASCADE BREP",
            f"{self._doc.name.lower().replace(' ', '_')}.brep",
            "BREP Solid (*.brep)",
        )
        if not path:
            return
        try:
            out = export_document_brep(self._doc, path)
            self._lbl_status_left.setText(f"Exported BREP: {out}")
            QMessageBox.information(self, "BREP Export Complete", f"Saved BREP solid to:\n{out}")
        except KernelError as exc:
            QMessageBox.critical(self, "BREP Export Failed", str(exc))

    def _export_dxf(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Active Sketch to DXF",
            f"{self._doc.name.lower().replace(' ', '_')}.dxf",
            "AutoCAD DXF (*.dxf)",
        )
        if not path:
            return
        try:
            out = export_document_dxf(self._doc, path)
            self._lbl_status_left.setText(f"Exported DXF: {out}")
            QMessageBox.information(self, "DXF Export Complete", f"Saved DXF sketch to:\n{out}")
        except KernelError as exc:
            QMessageBox.critical(self, "DXF Export Failed", str(exc))

    # ------------------------------------------------------------------ Solid, Surface, Mesh, Sheet & Plastic Dialogs

    def _open_primitive_dialog(self, default_shape: str = "box") -> None:
        self._ensure_design_workspace()
        dlg = PrimitiveDialog(default_shape=default_shape, parent=self)
        if not self._has_existing_solid():
            dlg.cmb_op.setCurrentText("new_body")
        else:
            dlg.cmb_op.setCurrentText("join")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        shape = dlg.cmb_shape.currentText()
        feat = PrimitiveFeature(
            name=self._doc.next_feature_name(shape.capitalize()),
            shape=shape,  # type: ignore[arg-type]
            operation=dlg.cmb_op.currentText(),  # type: ignore[arg-type]
            dim1=dlg.ed_d1.text().strip() or "40",
            dim2=dlg.ed_d2.text().strip() or "30",
            dim3=dlg.ed_d3.text().strip() or "24",
            offset_x=dlg.ed_ox.text().strip() or "0",
            offset_y=dlg.ed_oy.text().strip() or "0",
            offset_z=dlg.ed_oz.text().strip() or "0",
        )
        self._insert_feature(feat)
        self._commit_document_change(push_history=True)
        self._viewport.fit_scene()
        self._lbl_status_left.setText(f"Created {shape.capitalize()} primitive")

    def _open_combine_dialog(self, default_op: str = "cut") -> None:
        self._ensure_design_workspace()
        dlg = CombineDialog(default_op=default_op, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        feat = CombineFeature(
            name=self._doc.next_feature_name("Combine"),
            mode=dlg.cmb_mode.currentText(),  # type: ignore[arg-type]
            operation=dlg.cmb_op.currentText(),  # type: ignore[arg-type]
            tool_shape=dlg.cmb_tool.currentText(),  # type: ignore[arg-type]
            dim1=dlg.ed_d1.text().strip() or "24",
            dim2=dlg.ed_d2.text().strip() or "24",
            dim3=dlg.ed_d3.text().strip() or "30",
            offset_x=dlg.ed_ox.text().strip() or "0",
            offset_y=dlg.ed_oy.text().strip() or "0",
            offset_z=dlg.ed_oz.text().strip() or "10",
        )
        self._insert_feature(feat)
        self._commit_document_change(push_history=True)
        self._lbl_status_left.setText(f"Applied Combine ({feat.operation})")

    def _open_split_body_dialog(self) -> None:
        self._ensure_design_workspace()
        dlg = SplitBodyDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        feat = SplitBodyFeature(
            name=self._doc.next_feature_name("Split Body"),
            split_plane=dlg.cmb_plane.currentText(),  # type: ignore[arg-type]
            offset=dlg.ed_off.text().strip() or "10",
            keep_side=dlg.cmb_keep.currentText(),  # type: ignore[arg-type]
        )
        self._insert_feature(feat)
        self._commit_document_change(push_history=True)
        self._lbl_status_left.setText(f"Split body along {feat.split_plane} @ {feat.offset}")

    def _open_move_copy_dialog(self) -> None:
        self._ensure_design_workspace()
        dlg = MoveCopyDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        feat = MoveCopyFeature(
            name=self._doc.next_feature_name("Copy" if dlg.chk_copy.isChecked() else "Move"),
            dx=dlg.ed_dx.text().strip() or "0",
            dy=dlg.ed_dy.text().strip() or "0",
            dz=dlg.ed_dz.text().strip() or "0",
            rx_deg=dlg.ed_rx.text().strip() or "0",
            ry_deg=dlg.ed_ry.text().strip() or "0",
            rz_deg=dlg.ed_rz.text().strip() or "0",
            create_copy=dlg.chk_copy.isChecked(),
        )
        self._insert_feature(feat)
        self._commit_document_change(push_history=True)
        self._viewport.fit_scene()
        self._lbl_status_left.setText("Applied Move / Copy transform")

    def _open_surface_dialog(self, default_mode: str = "thicken") -> None:
        self._ensure_design_workspace()
        dlg = SurfaceOpDialog(default_mode=default_mode, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        mode = dlg.cmb_mode.currentText()
        sk_id = None
        for f in reversed(self._doc.features):
            if isinstance(f, SketchFeature):
                sk_id = f.id
                break
        feat = SurfaceFeature(
            name=self._doc.next_feature_name(f"Surface {mode.capitalize()}"),
            mode=mode,  # type: ignore[arg-type]
            sketch_id=sk_id,
            thickness=dlg.ed_thick.text().strip() or "2.5",
            distance=dlg.ed_dist.text().strip() or "12",
        )
        self._insert_feature(feat)
        self._commit_document_change(push_history=True)
        self._viewport.fit_scene()
        self._lbl_status_left.setText(f"Applied Surface {mode}")

    def _open_mesh_op_dialog(self, default_op: str = "repair") -> None:
        self._ensure_design_workspace()
        dlg = MeshOpDialog(default_op=default_op, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        op = dlg.cmb_op.currentText()
        feat = MeshOpFeature(
            name=self._doc.next_feature_name(f"Mesh {op.replace('_', ' ').title()}"),
            op_kind=op,  # type: ignore[arg-type]
            target_ratio=dlg.ed_ratio.text().strip() or "0.5",
            smooth_iterations=dlg.ed_iters.text().strip() or "2",
            cut_plane=dlg.cmb_axis.currentText(),  # type: ignore[arg-type]
            cut_offset=dlg.ed_cut.text().strip() or "10",
        )
        self._insert_feature(feat)
        self._commit_document_change(push_history=True)
        self._viewport.fit_scene()
        self._lbl_status_left.setText(f"Executed ParaMesh: {op}")

    def _open_sheet_metal_dialog(self, default_op: str = "flange") -> None:
        self._ensure_design_workspace()
        dlg = SheetMetalDialog(default_op=default_op, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        op = dlg.cmb_op.currentText()
        feat = SheetMetalFeature(
            name=self._doc.next_feature_name(f"Sheet {op.capitalize()}"),
            op_kind=op,  # type: ignore[arg-type]
            length=dlg.ed_len.text().strip() or "60",
            width=dlg.ed_wid.text().strip() or "40",
            flange_height=dlg.ed_ht.text().strip() or "25",
            thickness=dlg.ed_thk.text().strip() or "2.0",
            bend_radius=dlg.ed_rad.text().strip() or "2.0",
            k_factor=dlg.ed_k.text().strip() or "0.44",
        )
        self._insert_feature(feat)
        self._commit_document_change(push_history=True)
        self._viewport.fit_scene()
        msg = f"Applied Sheet Metal ({op})"
        if op == "unfold" and self._last_result is not None and self._last_result.sheet_flat_info:
            info = self._last_result.sheet_flat_info
            msg = (
                f"Flat Pattern ({info.get('thickness', 2.0):.2f} mm, K={info.get('k_factor', 0.44):.2f}): "
                f"{info.get('flat_length', 0.0):.2f} × {info.get('flat_width', 0.0):.2f} mm "
                f"(BA: {info.get('bend_allowance', 0.0):.2f} mm)"
            )
            QMessageBox.information(self, "Flat Pattern Unfold", msg)
        self._lbl_status_left.setText(msg)

    def _open_plastic_dialog(self, default_op: str = "boss") -> None:
        self._ensure_design_workspace()
        dlg = PlasticOpDialog(default_op=default_op, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        op = dlg.cmb_op.currentText()
        feat = PlasticFeature(
            name=self._doc.next_feature_name(op.replace("_", " ").title()),
            op_kind=op,  # type: ignore[arg-type]
            thickness=dlg.ed_thk.text().strip() or "2.5",
            height=dlg.ed_ht.text().strip() or "16",
            diameter=dlg.ed_diam.text().strip() or "12",
            bore_diameter=dlg.ed_bore.text().strip() or "4.5",
            offset_x=dlg.ed_ox.text().strip() or "0",
            offset_y=dlg.ed_oy.text().strip() or "0",
            offset_z=dlg.ed_oz.text().strip() or "0",
        )
        self._insert_feature(feat)
        self._commit_document_change(push_history=True)
        self._viewport.fit_scene()
        self._lbl_status_left.setText(f"Created Plastic {op.replace('_', ' ')}")

    # ------------------------------------------------------------------ S-Key Command Search & Fusion Accuracy

    def _build_search_commands(self) -> list[CommandEntry]:
        return [
            CommandEntry("Import 3D (.stl / .obj / .3mf / .step / .iges / .brep)", "File", "import_step", self._import_step),
            CommandEntry("Import 2D Sketch (.dxf / .svg)", "File", "sketch", self._import_2d_sketch),
            CommandEntry("Export STL Mesh (.stl)", "Export", "mesh_export", self._export_stl),
            CommandEntry("Export 3MF Mesh (.3mf)", "Export", "mesh_export", self._export_3mf),
            CommandEntry("Export OBJ Mesh (.obj)", "Export", "mesh_export", self._export_obj),
            CommandEntry("Export STEP (.step)", "Export", "insert_derive", self._export_step),
            CommandEntry("Export IGES (.iges)", "Export", "insert_derive", self._export_iges),
            CommandEntry("Export BREP (.brep)", "Export", "insert_derive", self._export_brep),
            CommandEntry("Export Sketch DXF (.dxf)", "Export", "sketch", self._export_dxf),
            CommandEntry("Create Sketch", "Solid", "sketch", self._start_create_sketch),
            CommandEntry("Extrude / Press Pull (E)", "Solid", "extrude", lambda: self._open_extrude_dialog(None)),
            CommandEntry("Revolve", "Solid", "revolve", lambda: self._open_revolve_dialog(None)),
            CommandEntry("Primitive (Box / Cylinder / Sphere / Torus)", "Solid", "box", lambda: self._open_primitive_dialog("box")),
            CommandEntry("Fillet", "Modify", "fillet", lambda: self._open_edge_op_dialog("fillet", None)),
            CommandEntry("Chamfer", "Modify", "chamfer", lambda: self._open_edge_op_dialog("chamfer", None)),
            CommandEntry("Combine (Join / Cut / Intersect)", "Modify", "combine", lambda: self._open_combine_dialog("cut")),
            CommandEntry("Split Body", "Modify", "split_body", self._open_split_body_dialog),
            CommandEntry("Move / Copy Bodies", "Modify", "move", self._open_move_copy_dialog),
            CommandEntry("Shell / Hollow", "Modify", "shell", lambda: self._open_shell_dialog(None)),
            CommandEntry("Hole (Simple / CSK / CBore)", "Solid", "hole", lambda: self._open_hole_dialog(None)),
            CommandEntry("Sweep / Loft / Pattern / Mirror", "Solid", "loft", lambda: self._open_loft_dialog(None)),
            CommandEntry("Surface Patch / Thicken / Stitch / Trim", "Surface", "surf_extrude", lambda: self._open_surface_dialog("thicken")),
            CommandEntry("Mesh Tessellate BRep -> Triangles", "Mesh", "mesh_tessellate", lambda: self._open_mesh_op_dialog("tessellate")),
            CommandEntry("Mesh Repair (Weld & Winding)", "Mesh", "mesh_repair", lambda: self._open_mesh_op_dialog("repair")),
            CommandEntry("Mesh Reduce / Decimate", "Mesh", "mesh_reduce", lambda: self._open_mesh_op_dialog("reduce")),
            CommandEntry("Mesh Smooth (Laplacian)", "Mesh", "mesh_tessellate", lambda: self._open_mesh_op_dialog("smooth")),
            CommandEntry("Mesh Plane Cut", "Mesh", "mesh_plane_cut", lambda: self._open_mesh_op_dialog("plane_cut")),
            CommandEntry("Convert Mesh -> BRep Solid", "Mesh", "body", lambda: self._open_mesh_op_dialog("convert_brep")),
            CommandEntry("Sheet Metal Flange / Hem / Unfold", "Sheet Metal", "sheet_flange", lambda: self._open_sheet_metal_dialog("flange")),
            CommandEntry("Plastic Boss / Rib / Snap Fit", "Plastic", "plastic_boss", lambda: self._open_plastic_dialog("boss")),
            CommandEntry("Section Analysis (Clip Plane Shader)", "Inspect", "section_analysis", lambda: self._set_visual_style("section_analysis")),
            CommandEntry("Zebra Reflection Analysis Shader", "Inspect", "zebra_analysis", lambda: self._set_visual_style("zebra")),
            CommandEntry("Draft Angle Analysis Shader", "Inspect", "draft_analysis", lambda: self._set_visual_style("draft")),
            CommandEntry("Curvature Map Analysis Shader", "Inspect", "curvature_comb", lambda: self._set_visual_style("curvature")),
            CommandEntry("Shaded with Visible Edges", "View", "display_style", lambda: self._set_visual_style("shaded_edges")),
            CommandEntry("Measure Distance / Angle", "Inspect", "measure", self._open_measure_dialog),
            CommandEntry("Fusion Match Accuracy & RTX GPU Report", "Diagnostics", "configure_1", self._open_parity_gpu_dialog),
            CommandEntry("Change Parameters (fx)", "Manage", "parameters", self._open_parameters_dialog),
            CommandEntry("Toggle Light / Dark Studio Theme", "View", "theme", self._toggle_theme),
        ]

    def _open_command_search(self, from_shortcut: bool = False) -> None:
        if from_shortcut:
            fw = QApplication.focusWidget()
            if isinstance(fw, (QLineEdit, QAbstractSpinBox)):
                return
        dlg = CommandSearchDialog(self._build_search_commands(), theme=self._theme_mode, parent=self)
        dlg.move(
            self.geometry().center().x() - dlg.width() // 2,
            self.geometry().center().y() - dlg.height() // 2,
        )
        dlg.exec()

    def _update_parity_status_chip(self) -> None:
        if not hasattr(self, "_btn_parity_status"):
            return
        gpu = self._viewport.gpu_info()
        report = compute_fusion_accuracy(
            viewport_gpu_info=gpu,
            has_marking_menu=True,
            has_command_search=True,
        )
        gpu_name = "RTX 5050 OpenGL" if gpu.get("is_nvidia_rtx") else str(gpu.get("renderer") or "OpenGL")
        if len(gpu_name) > 22:
            gpu_name = gpu_name[:20] + "…"
        self._btn_parity_status.setText(f"Fusion Match: {report.overall_percent:.1f}%  |  {gpu_name}")
        self._btn_parity_status.setToolTip(
            f"Fusion Parity: {report.overall_percent:.1f}% ({report.matched_count}/{report.total_count} matched)\n"
            f"GPU Renderer: {gpu.get('renderer', 'Initializing')}\n"
            f"VBOs: {gpu.get('vbo_active')} | GLSL: {gpu.get('shader_active')} | MSAA: {gpu.get('samples', 0)}x"
        )

    def _open_parity_gpu_dialog(self) -> None:
        report = compute_fusion_accuracy(
            viewport_gpu_info=self._viewport.gpu_info(),
            has_marking_menu=True,
            has_command_search=True,
        )
        dlg = ParityGpuDialog(report, theme=self._theme_mode, parent=self)
        dlg.exec()
        self._update_parity_status_chip()
