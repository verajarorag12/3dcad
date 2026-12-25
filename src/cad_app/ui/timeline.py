"""Bottom parametric history timeline bar mirroring Autodesk Fusion 360."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPolygonF
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QToolButton,
    QWidget,
)

from cad_app.kernel import EvaluationResult
from cad_app.model import CadDocument, CadFeature
from cad_app.ui.icons import get_icon
from cad_app.ui.theme import ThemeMode, get_tokens

_FEATURE_ICON_NAMES: dict[str, str] = {
    "sketch": "sketch",
    "extrude": "extrude",
    "revolve": "revolve",
    "hole": "hole",
    "shell": "shell",
    "sweep": "sweep",
    "loft": "loft",
    "pattern": "pattern",
    "mirror": "mirror",
    "offset_plane": "offset_plane",
    "step_import": "step",
    "fillet": "fillet",
    "chamfer": "chamfer",
    "mesh_import": "mesh_insert",
    "primitive": "box",
    "combine": "combine",
    "split_body": "split_body",
    "move_copy": "move",
    "surface_op": "surf_extrude",
    "mesh_op": "mesh_tessellate",
    "sheet_metal": "sheet_flange",
    "plastic_op": "plastic_boss",
}


class _TimelineChip(QToolButton):
    """Compact Fusion-style timeline tile supporting click, double-click, and context menu."""

    double_clicked = Signal()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class _RollbackHandle(QToolButton):
    """T-shaped vertical Fusion rollback marker handle."""

    def __init__(self, theme: ThemeMode, tip: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme: ThemeMode = theme
        self.setFixedSize(14, 34)
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self.setToolTip(tip)

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        col = QColor("#374151") if self._theme == "light" else QColor("#94A3B8")
        cap = QPolygonF([
            QPointF(2.5, 2.5),
            QPointF(11.5, 2.5),
            QPointF(11.5, 5.5),
            QPointF(8.3, 8.2),
            QPointF(8.3, 31.5),
            QPointF(5.7, 31.5),
            QPointF(5.7, 8.2),
            QPointF(2.5, 5.5),
        ])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawPolygon(cap)


class TimelineBar(QFrame):
    """Horizontal parametric feature timeline with rollback scrubbing, icons, and status indicators."""

    feature_clicked = Signal(str)  # feature_id
    feature_edit_requested = Signal(str)  # feature_id
    feature_suppress_toggled = Signal(str)  # feature_id
    feature_delete_requested = Signal(str)  # feature_id
    rollback_changed = Signal(object)  # int | None | ("after", feature_id)
    settings_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("timelineBar")
        self.setFixedHeight(46)

        self._theme_mode: ThemeMode = "light"
        self._doc_len = 0
        self._rollback_idx: int | None = None
        self._selected_id: str | None = None
        self._last_doc: CadDocument | None = None
        self._last_result: EvaluationResult | None = None

        root = QHBoxLayout(self)
        root.setContentsMargins(8, 3, 8, 3)
        root.setSpacing(4)

        # Playback / rollback stepping controls (compact flat Fusion chrome)
        self._btn_start = QToolButton()
        self._btn_start.setText("|<")
        self._btn_prev = QToolButton()
        self._btn_prev.setText("<")
        self._btn_next = QToolButton()
        self._btn_next.setText(">")
        self._btn_end = QToolButton()
        self._btn_end.setText(">|")
        for btn, tip in (
            (self._btn_start, "Roll back before all features"),
            (self._btn_prev, "Step back one feature"),
            (self._btn_next, "Step forward one feature"),
            (self._btn_end, "Roll forward to end"),
        ):
            btn.setObjectName("stepperBtn")
            btn.setFixedSize(24, 24)
            btn.setToolTip(tip)
            root.addWidget(btn)

        self._btn_start.clicked.connect(lambda: self.rollback_changed.emit(0))
        self._btn_prev.clicked.connect(self._step_prev)
        self._btn_next.clicked.connect(self._step_next)
        self._btn_end.clicked.connect(lambda: self.rollback_changed.emit(None))

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(self._scroll, 1)

        self._strip = QWidget()
        self._strip_layout = QHBoxLayout(self._strip)
        self._strip_layout.setContentsMargins(4, 2, 4, 2)
        self._strip_layout.setSpacing(5)
        self._scroll.setWidget(self._strip)

        self._lbl_count = QLabel("")
        self._lbl_count.setMinimumWidth(46)
        self._lbl_count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(self._lbl_count)

        self._btn_settings = QToolButton()
        self._btn_settings.setObjectName("quickAccessBtn")
        self._btn_settings.setFixedSize(26, 26)
        self._btn_settings.setIconSize(QSize(15, 15))
        self._btn_settings.setToolTip("Timeline & Design Parameters Settings")
        self._btn_settings.clicked.connect(self.settings_requested.emit)
        root.addWidget(self._btn_settings)

        self._apply_chrome_style()

    def _apply_chrome_style(self) -> None:
        t = get_tokens(self._theme_mode)
        self._scroll.setStyleSheet(
            f"QScrollArea {{ border: none; background: {t['timeline_bg']}; }}"
        )
        self._scroll.viewport().setStyleSheet(f"background: {t['timeline_bg']};")
        self._strip.setStyleSheet(f"background: {t['timeline_bg']};")
        self._lbl_count.setStyleSheet(
            f"color: {t['text_secondary']}; font-size: 10.5px; font-weight: 600; padding-right: 2px;"
        )
        self._btn_settings.setIcon(get_icon("gear", color_mode=self._theme_mode, size=16))

    def set_theme(self, mode: ThemeMode) -> None:
        self._theme_mode = mode
        self._apply_chrome_style()
        if self._last_doc is not None and self._last_result is not None:
            self.refresh(self._last_doc, self._last_result, self._selected_id)

    def _step_prev(self) -> None:
        current = self._doc_len if self._rollback_idx is None else self._rollback_idx
        self.rollback_changed.emit(max(0, current - 1))

    def _step_next(self) -> None:
        if self._rollback_idx is None:
            return
        nxt = self._rollback_idx + 1
        self.rollback_changed.emit(None if nxt >= self._doc_len else nxt)

    def refresh(
        self,
        doc: CadDocument,
        result: EvaluationResult,
        selected_feature_id: str | None = None,
    ) -> None:
        self._last_doc = doc
        self._last_result = result
        self._doc_len = len(doc.features)
        self._rollback_idx = doc.rollback_index
        self._selected_id = selected_feature_id

        # Hide and detach widgets before deleteLater to prevent ghost overlap during preset switches
        while self._strip_layout.count():
            item = self._strip_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        effective = doc.effective_feature_count()
        self._lbl_count.setText(
            f"{effective}/{self._doc_len}" if self._doc_len else "Empty"
        )

        if effective == 0:
            self._strip_layout.addWidget(self._make_rollback_marker(0))

        for idx, feat in enumerate(doc.features):
            chip = self._make_feature_chip(idx, feat, result)
            self._strip_layout.addWidget(chip)
            if idx + 1 == effective and (
                doc.rollback_index is not None or idx == len(doc.features) - 1
            ):
                self._strip_layout.addWidget(self._make_rollback_marker(idx + 1))

        self._strip_layout.addStretch(1)

    def _make_rollback_marker(self, position: int) -> QToolButton:
        marker = _RollbackHandle(
            self._theme_mode,
            f"History Rollback Marker (at step {position}) — click to roll to end",
        )
        marker.clicked.connect(lambda: self.rollback_changed.emit(None))
        return marker

    def _make_feature_chip(
        self, idx: int, feat: CadFeature, result: EvaluationResult
    ) -> _TimelineChip:
        t = get_tokens(self._theme_mode)
        icon_name = _FEATURE_ICON_NAMES.get(feat.feature_type, "body")
        status = result.feature_statuses.get(feat.id, "ok")
        error = result.feature_errors.get(feat.id, "")
        selected = feat.id == self._selected_id

        chip = _TimelineChip()
        chip.setIcon(get_icon(icon_name, color_mode=self._theme_mode, size=20))
        chip.setIconSize(QSize(20, 20))
        chip.setFixedSize(38, 36)
        chip.setCheckable(True)
        chip.setChecked(selected)

        bg = t["chip_selected_bg"] if selected else t["chip_bg"]
        border = t["accent"] if selected else t["border"]
        indicator = "#22C55E"  # green ok status bar

        if status == "error":
            border = t["danger"]
            bg = t["chip_error_bg"]
            indicator = t["danger"]
            chip.setToolTip(f"{feat.name} — ERROR: {error}\nDouble-click to fix")
        elif status == "suppressed":
            bg = t["chip_rolled_bg"]
            indicator = t["text_muted"]
            chip.setToolTip(f"{feat.name} (Suppressed)\nRight-click to unsuppress")
        elif status == "rolled_back":
            bg = t["chip_rolled_bg"]
            indicator = t["text_muted"]
            chip.setToolTip(f"{feat.name} (Rolled back)\nClick >| to roll forward")
        else:
            chip.setToolTip(
                f"{idx + 1}. {feat.name}\nClick to select • Double-click to edit • Right-click for options"
            )

        chip.setStyleSheet(
            f"QToolButton {{ background-color: {bg}; border: 1.5px solid {border};"
            f" border-bottom: 3px solid {indicator}; border-radius: 5px; padding: 2px; }}"
            f"QToolButton:hover {{ border-color: {t['accent']}; background-color: {t['hover_bg']}; }}"
        )
        chip.clicked.connect(lambda _=False, fid=feat.id: self.feature_clicked.emit(fid))
        chip.double_clicked.connect(
            lambda fid=feat.id: self.feature_edit_requested.emit(fid)
        )
        chip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        chip.customContextMenuRequested.connect(
            lambda pos, b=chip, f=feat: self._open_context_menu(b, pos, f)
        )
        return chip

    def _open_context_menu(self, widget: QToolButton, pos, feat: CadFeature) -> None:
        menu = QMenu(self)
        edit_act = menu.addAction(
            get_icon(_FEATURE_ICON_NAMES.get(feat.feature_type, "body"), color_mode=self._theme_mode, size=16),
            "Edit Sketch" if feat.feature_type == "sketch" else f"Edit {feat.name}",
        )
        suppress_act = menu.addAction(
            "Unsuppress Feature" if feat.suppressed else "Suppress Feature"
        )
        roll_here_act = menu.addAction("Roll History Here")
        roll_end_act = menu.addAction("Roll History to End")
        menu.addSeparator()
        del_act = menu.addAction(
            get_icon("delete", color_mode=self._theme_mode, size=16),
            "Delete Feature",
        )

        chosen = menu.exec(widget.mapToGlobal(pos))
        if chosen == edit_act:
            self.feature_edit_requested.emit(feat.id)
        elif chosen == suppress_act:
            self.feature_suppress_toggled.emit(feat.id)
        elif chosen == roll_here_act:
            self.rollback_changed.emit(("after", feat.id))
        elif chosen == roll_end_act:
            self.rollback_changed.emit(None)
        elif chosen == del_act:
            self.feature_delete_requested.emit(feat.id)
