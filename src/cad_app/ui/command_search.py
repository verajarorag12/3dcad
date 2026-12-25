"""S-key Fusion Command Search Toolbox for quick keyboard access across all workspaces."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cad_app.ui.icons import get_icon
from cad_app.ui.theme import ThemeMode, get_tokens


@dataclass(frozen=True)
class CommandEntry:
    title: str
    category: str
    icon_name: str
    callback: Callable[[], None]


class CommandSearchDialog(QDialog):
    """Floating Fusion `S` shortcut command search palette."""

    def __init__(
        self,
        commands: list[CommandEntry],
        theme: ThemeMode = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("3D CAD Command Toolbox (S)")
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setFixedSize(410, 420)
        self._commands = commands
        self._theme: ThemeMode = theme

        t = get_tokens(theme)
        self.setStyleSheet(
            f"QDialog {{ background-color: {t['card_bg']}; border: 2px solid {t['accent']}; border-radius: 10px; }}"
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        hdr = QLabel("TOOLBOX  •  Type to search any command (Enter to run)")
        hdr.setStyleSheet(f"color: {t['text_secondary']}; font-size: 10.5px; font-weight: 700; letter-spacing: 0.4px;")
        lay.addWidget(hdr)

        self._search = QLineEdit()
        self._search.setPlaceholderText("e.g., STL, Combine, Surface Thicken, Repair, Section, Zebra, Draft...")
        self._search.textChanged.connect(self._filter_list)
        self._search.returnPressed.connect(self._run_selected)
        lay.addWidget(self._search)

        self._list = QListWidget()
        self._list.itemActivated.connect(lambda _it: self._run_selected())
        lay.addWidget(self._list, 1)

        self._filter_list("")
        self._search.setFocus()

    def _filter_list(self, text: str) -> None:
        q = text.strip().lower()
        self._list.clear()
        for idx, cmd in enumerate(self._commands):
            if q and q not in cmd.title.lower() and q not in cmd.category.lower():
                continue
            item = QListWidgetItem(get_icon(cmd.icon_name, self._theme, 20), f"{cmd.title}   [{cmd.category}]")
            item.setData(Qt.ItemDataRole.UserRole, idx)
            self._list.addItem(item)
        if self._list.count() > 0:
            self._list.setCurrentRow(0)

    def _run_selected(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        idx = int(item.data(Qt.ItemDataRole.UserRole))
        self.accept()
        if 0 <= idx < len(self._commands):
            self._commands[idx].callback()
