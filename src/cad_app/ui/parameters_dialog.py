"""Fusion-style Parameters (fx) table dialog with live expression evaluation."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from cad_app.expressions import resolve_parameter_table
from cad_app.model import ParameterDef
from cad_app.ui.theme import ThemeMode, get_tokens


class ParametersDialog(QDialog):
    """Modal table editor for user-defined parametric expressions."""

    def __init__(
        self,
        parameters: list[ParameterDef],
        parent=None,
        theme_mode: ThemeMode = "light",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Parameters (fx)")
        self.resize(720, 440)
        self._tokens = get_tokens(theme_mode)

        self._params = [
            ParameterDef(p.name, p.expression, p.unit, p.comment) for p in parameters
        ]
        self._populating = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        title = QLabel("User Parameters")
        title.setStyleSheet("font-size: 14px; font-weight: 700;")
        layout.addWidget(title)

        info = QLabel(
            "Define named parameters (e.g. width = 80, wall = width / 10) "
            "and reference them in sketch dimensions, extrudes, holes, shells, and fillets."
        )
        info.setWordWrap(True)
        info.setStyleSheet(f"color: {self._tokens['text_secondary']}; margin-bottom: 4px;")
        layout.addWidget(info)

        self._table = QTableWidget(0, 5)
        self._table.setAlternatingRowColors(True)
        self._table.setHorizontalHeaderLabels(
            ["Name", "Expression", "Value", "Unit", "Comment"]
        )
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(2, 112)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self._table.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self._table, 1)

        footer = QHBoxLayout()
        add_btn = QPushButton("+ Add Parameter")
        del_btn = QPushButton("Delete Selected")
        del_btn.setObjectName("dangerBtn")
        add_btn.clicked.connect(self._add_row)
        del_btn.clicked.connect(self._delete_selected)
        footer.addWidget(add_btn)
        footer.addWidget(del_btn)
        footer.addStretch(1)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton("OK")
        ok_btn.setObjectName("primaryBtn")
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self.accept)
        footer.addWidget(cancel_btn)
        footer.addWidget(ok_btn)
        layout.addLayout(footer)

        self._populate()

    def _populate(self) -> None:
        self._populating = True
        self._table.setRowCount(len(self._params))
        for row, p in enumerate(self._params):
            self._table.setItem(row, 0, QTableWidgetItem(p.name))
            self._table.setItem(row, 1, QTableWidgetItem(p.expression))
            val_item = QTableWidgetItem("...")
            val_item.setFlags(val_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self._table.setItem(row, 2, val_item)
            self._table.setItem(row, 3, QTableWidgetItem(p.unit))
            self._table.setItem(row, 4, QTableWidgetItem(p.comment))
        self._populating = False
        self._recalculate_preview()

    def _on_item_changed(self, _item: QTableWidgetItem) -> None:
        if self._populating:
            return
        self._sync_from_table()
        self._recalculate_preview()

    def _sync_from_table(self) -> None:
        updated: list[ParameterDef] = []
        for row in range(self._table.rowCount()):
            name = (
                self._table.item(row, 0).text() if self._table.item(row, 0) else ""
            ).strip()
            expr = (
                self._table.item(row, 1).text() if self._table.item(row, 1) else ""
            ).strip()
            unit = (
                self._table.item(row, 3).text() if self._table.item(row, 3) else "mm"
            ).strip()
            comment = (
                self._table.item(row, 4).text() if self._table.item(row, 4) else ""
            ).strip()
            updated.append(
                ParameterDef(
                    name=name, expression=expr, unit=unit or "mm", comment=comment
                )
            )
        self._params = updated

    def _recalculate_preview(self) -> None:
        self._populating = True
        values, errors = resolve_parameter_table(
            [(p.name, p.expression) for p in self._params]
        )
        ok_color = QColor(self._tokens["param_ok"])
        err_color = QColor(self._tokens["danger"])
        for row, p in enumerate(self._params):
            val_item = self._table.item(row, 2)
            if val_item is None:
                continue
            if p.name in errors:
                val_item.setText(f"ERR: {errors[p.name]}")
                val_item.setForeground(err_color)
            elif p.name in values:
                val_item.setText(f"{values[p.name]:.3f} {p.unit}")
                val_item.setForeground(ok_color)
        self._populating = False

    def _add_row(self) -> None:
        existing = {p.name for p in self._params}
        idx = 1
        while f"p{idx}" in existing:
            idx += 1
        self._params.append(ParameterDef(f"p{idx}", "10", "mm", ""))
        self._populate()

    def _delete_selected(self) -> None:
        rows = sorted(
            {idx.row() for idx in self._table.selectedIndexes()}, reverse=True
        )
        for r in rows:
            if 0 <= r < len(self._params):
                self._params.pop(r)
        self._populate()

    def result_parameters(self) -> list[ParameterDef]:
        self._sync_from_table()
        return [p for p in self._params if p.name]
