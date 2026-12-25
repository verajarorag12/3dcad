"""Autodesk Fusion 360 Light (default) and Dark studio themes and color tokens."""

from __future__ import annotations

from typing import Literal

ThemeMode = Literal["light", "dark"]

LIGHT_TOKENS: dict[str, str] = {
    "mode": "light",
    "window_bg": "#FFFFFF",
    "chrome_bg": "#E6E7EB",
    "ribbon_bg": "#F6F7F9",
    "card_bg": "#FFFFFF",
    "input_bg": "#FFFFFF",
    "hover_bg": "#E8ECF2",
    "pressed_bg": "#DCE2EA",
    "selected_bg": "#E6F4FC",
    "selected_text": "#0B4F71",
    "border": "#DCDFE5",
    "border_strong": "#C4C9D2",
    "divider": "#E5E7EB",
    "text": "#23272F",
    "text_secondary": "#59606D",
    "text_muted": "#8A92A0",
    "accent": "#0696D7",
    "accent_hover": "#057CB3",
    "accent_soft": "#E6F4FC",
    "sketch_green": "#16A34A",
    "sketch_green_hover": "#15803D",
    "sketch_green_soft": "#DCFCE7",
    "danger": "#DC2626",
    "danger_bg": "#FEE2E2",
    "timeline_bg": "#ECEEF1",
    "chip_bg": "#FFFFFF",
    "chip_selected_bg": "#E6F4FC",
    "chip_error_bg": "#FEF2F2",
    "chip_rolled_bg": "#E5E7EB",
    "nav_bg": "rgba(255, 255, 255, 242)",
    "browser_bg": "rgba(255, 255, 255, 232)",
    "param_ok": "#0284C7",
}

DARK_TOKENS: dict[str, str] = {
    "mode": "dark",
    "window_bg": "#1B1E24",
    "chrome_bg": "#23272E",
    "ribbon_bg": "#262B33",
    "card_bg": "#20242B",
    "input_bg": "#171A1F",
    "hover_bg": "#323844",
    "pressed_bg": "#1D2128",
    "selected_bg": "#0C4A6E",
    "selected_text": "#F0F9FF",
    "border": "#363C48",
    "border_strong": "#4A5262",
    "divider": "#2F3540",
    "text": "#E2E8F0",
    "text_secondary": "#94A3B8",
    "text_muted": "#64748B",
    "accent": "#0696D7",
    "accent_hover": "#38BDF8",
    "accent_soft": "#0C4A6E",
    "sketch_green": "#22C55E",
    "sketch_green_hover": "#16A34A",
    "sketch_green_soft": "#14532D",
    "danger": "#EF4444",
    "danger_bg": "#451A1E",
    "timeline_bg": "#1A1D22",
    "chip_bg": "#262B34",
    "chip_selected_bg": "#1E3A5F",
    "chip_error_bg": "#3B1D22",
    "chip_rolled_bg": "#1B1E23",
    "nav_bg": "rgba(35, 39, 46, 235)",
    "browser_bg": "rgba(32, 36, 43, 240)",
    "param_ok": "#38BDF8",
}


def get_tokens(mode: ThemeMode = "light") -> dict[str, str]:
    """Return color tokens for the requested studio theme."""
    return DARK_TOKENS if mode == "dark" else LIGHT_TOKENS


def build_stylesheet(tokens: dict[str, str]) -> str:
    """Build a complete Qt stylesheet matching Autodesk Fusion 360 light or dark mode."""
    t = tokens
    return f"""
QMainWindow, QDialog {{
    background-color: {t["window_bg"]};
    color: {t["text"]};
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 12px;
}}

QWidget {{
    color: {t["text"]};
    font-family: "Segoe UI", "Inter", sans-serif;
}}

QFrame#quickAccessBar, QFrame#topUtilityBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["chrome_bg"]}, stop:1 {t["ribbon_bg"]});
    border-bottom: 1px solid {t["border_strong"]};
}}

QFrame#ribbonBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["ribbon_bg"]}, stop:1 {t["chrome_bg"]});
    border-bottom: 1px solid {t["border_strong"]};
}}

QFrame#ribbonDivider {{
    background-color: {t["border_strong"]};
    max-width: 1px;
    min-width: 1px;
}}

QLabel#ribbonGroupLabel {{
    color: {t["text_muted"]};
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 0.8px;
}}

QToolButton, QPushButton {{
    background-color: {t["card_bg"]};
    border: 1px solid {t["border"]};
    border-radius: 4px;
    padding: 4px 10px;
    color: {t["text"]};
    font-weight: 500;
}}

QToolButton:hover, QPushButton:hover {{
    background-color: {t["hover_bg"]};
    border-color: {t["accent"]};
}}

QToolButton:pressed, QPushButton:pressed {{
    background-color: {t["pressed_bg"]};
}}

QToolButton:checked, QPushButton:checked {{
    background-color: {t["selected_bg"]};
    border-color: {t["accent"]};
    color: {t["selected_text"]};
}}

QToolButton:disabled, QPushButton:disabled {{
    color: {t["text_muted"]};
    opacity: 0.6;
}}

QToolButton#quickAccessBtn {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 3px 6px;
    font-size: 11px;
}}

QToolButton#quickAccessBtn:hover {{
    background-color: {t["hover_bg"]};
    border-color: {t["border"]};
}}

QToolButton#ribbonBtn {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 2px;
    font-size: 10px;
    font-weight: 500;
}}

QToolButton#ribbonBtn:hover {{
    background-color: {t["hover_bg"]};
    border-color: {t["border"]};
}}

QToolButton#ribbonBtn:checked {{
    background-color: {t["selected_bg"]};
    border-color: {t["accent"]};
    color: {t["selected_text"]};
    font-weight: 600;
}}

QToolButton#ribbonTabBtn {{
    background-color: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0px;
    padding: 5px 12px;
    font-size: 11px;
    font-weight: 700;
    color: {t["text_secondary"]};
}}

QToolButton#ribbonTabBtn:hover {{
    color: {t["text"]};
    background-color: {t["hover_bg"]};
}}

QToolButton#ribbonTabBtn:checked {{
    color: {t["accent"]};
    border-bottom: 2px solid {t["accent"]};
    background-color: transparent;
}}

QToolButton#ribbonTabSketchBtn {{
    background-color: {t["sketch_green_soft"]};
    border: none;
    border-bottom: 2px solid {t["sketch_green"]};
    border-radius: 3px 3px 0px 0px;
    padding: 5px 12px;
    font-size: 11px;
    font-weight: 700;
    color: #15803D;
}}

QToolButton#ribbonTabSketchBtn:checked {{
    background-color: {t["sketch_green_soft"]};
    border-bottom: 2px solid {t["sketch_green"]};
    color: #15803D;
}}

QPushButton#primaryBtn, QToolButton#primaryBtn {{
    background-color: {t["accent"]};
    border: 1px solid {t["accent"]};
    color: #FFFFFF;
    font-weight: 600;
}}

QPushButton#primaryBtn:hover, QToolButton#primaryBtn:hover {{
    background-color: {t["accent_hover"]};
    border-color: {t["accent_hover"]};
}}

QPushButton#finishSketchBtn, QToolButton#finishSketchBtn {{
    background-color: {t["sketch_green"]};
    border: 1px solid {t["sketch_green"]};
    border-radius: 5px;
    color: #FFFFFF;
    font-weight: 700;
    padding: 5px 12px;
}}

QPushButton#finishSketchBtn:hover, QToolButton#finishSketchBtn:hover {{
    background-color: {t["sketch_green_hover"]};
    border-color: {t["sketch_green_hover"]};
}}

QPushButton#dangerBtn {{
    background-color: {t["danger_bg"]};
    border: 1px solid {t["danger"]};
    color: {t["danger"]};
    font-weight: 600;
}}

QPushButton#dangerBtn:hover {{
    background-color: {t["danger"]};
    color: #FFFFFF;
}}

QLabel#panelHeader {{
    background-color: {t["chrome_bg"]};
    color: {t["text_secondary"]};
    font-weight: 700;
    font-size: 10px;
    letter-spacing: 0.7px;
    text-transform: uppercase;
    padding: 6px 10px;
    border-bottom: 1px solid {t["border"]};
}}

QFrame#sidePanel {{
    background-color: {t["chrome_bg"]};
    border-right: 1px solid {t["border"]};
    border-left: 1px solid {t["border"]};
}}

QFrame#floatingCommandDialog {{
    background-color: {t["card_bg"]};
    border: 1px solid {t["border_strong"]};
    border-radius: 8px;
}}

QFrame#commandDialogHeader {{
    background-color: {t["chrome_bg"]};
    border-bottom: 1px solid {t["border"]};
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
}}

QFrame#bottomNavBar {{
    background-color: {t["nav_bg"]};
    border: 1px solid {t["border_strong"]};
    border-radius: 18px;
}}

QToolButton#navBtn {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 13px;
    padding: 3px 8px;
    font-size: 11px;
}}

QToolButton#navBtn:hover {{
    background-color: {t["hover_bg"]};
    border-color: {t["border"]};
}}

QToolButton#navBtn:checked {{
    background-color: {t["selected_bg"]};
    border-color: {t["accent"]};
    color: {t["selected_text"]};
}}

QTreeWidget, QListWidget, QTableWidget, QTableView {{
    background-color: {t["card_bg"]};
    border: 1px solid {t["border"]};
    border-radius: 4px;
    alternate-background-color: {t["chrome_bg"]};
    gridline-color: {t["divider"]};
    outline: none;
}}

QTreeWidget::item, QListWidget::item {{
    padding: 4px 6px;
    border-radius: 3px;
}}

QTreeWidget::item:selected, QListWidget::item:selected {{
    background-color: {t["selected_bg"]};
    color: {t["selected_text"]};
}}

QTreeWidget::item:hover, QListWidget::item:hover {{
    background-color: {t["hover_bg"]};
}}

QLineEdit, QComboBox {{
    background-color: {t["input_bg"]};
    border: 1px solid {t["border"]};
    border-radius: 4px;
    padding: 4px 7px;
    color: {t["text"]};
    selection-background-color: {t["accent"]};
    selection-color: #FFFFFF;
}}

QSpinBox, QDoubleSpinBox {{
    background-color: {t["input_bg"]};
    border: 1px solid {t["border"]};
    border-radius: 4px;
    padding: 3px 18px 3px 6px;
    color: {t["text"]};
    selection-background-color: {t["accent"]};
    selection-color: #FFFFFF;
}}

QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 16px;
    border-left: 1px solid {t["border"]};
    border-bottom: 1px solid {t["border"]};
    background-color: {t["chrome_bg"]};
    border-top-right-radius: 3px;
}}

QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 16px;
    border-left: 1px solid {t["border"]};
    background-color: {t["chrome_bg"]};
    border-bottom-right-radius: 3px;
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {t["accent"]};
}}

QComboBox::drop-down {{
    border: none;
    width: 18px;
}}

QGroupBox {{
    background-color: {t["card_bg"]};
    border: 1px solid {t["border"]};
    border-radius: 6px;
    margin-top: 10px;
    padding: 10px 8px 8px 8px;
    font-weight: 600;
    color: {t["text_secondary"]};
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 4px;
}}

QFrame#timelineBar {{
    background-color: {t["timeline_bg"]};
    border-top: 1px solid {t["border"]};
}}

QStatusBar {{
    background-color: {t["chrome_bg"]};
    border-top: 1px solid {t["border"]};
    color: {t["text_secondary"]};
    font-size: 11px;
}}

QHeaderView {{
    background-color: {t["chrome_bg"]};
    border: none;
}}

QHeaderView::section, QTableCornerButton::section {{
    background-color: {t["chrome_bg"]};
    color: {t["text"]};
    border: none;
    border-right: 1px solid {t["border"]};
    border-bottom: 1px solid {t["border"]};
    padding: 5px 8px;
    font-weight: 600;
}}

QToolButton#stepperBtn, QPushButton#stepperBtn {{
    background-color: {t["card_bg"]};
    border: 1px solid {t["border"]};
    border-radius: 4px;
    padding: 0px 2px;
    font-size: 11px;
    font-weight: 700;
    color: {t["text"]};
}}

QToolButton#stepperBtn:hover, QPushButton#stepperBtn:hover {{
    background-color: {t["hover_bg"]};
    border-color: {t["accent"]};
    color: {t["text"]};
}}

QSplitter::handle {{
    background-color: {t["border"]};
    width: 1px;
    height: 1px;
}}

QScrollBar:vertical, QScrollBar:horizontal {{
    background: {t["chrome_bg"]};
    width: 9px;
    height: 9px;
}}

QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background: {t["border_strong"]};
    border-radius: 4px;
    min-height: 20px;
    min-width: 20px;
}}

QScrollBar::add-line, QScrollBar::sub-line {{
    height: 0px;
    width: 0px;
}}

QMenu {{
    background-color: {t["card_bg"]};
    border: 1px solid {t["border_strong"]};
    border-radius: 6px;
    padding: 4px;
}}

QMenu::item {{
    padding: 6px 20px 6px 12px;
    border-radius: 4px;
    color: {t["text"]};
}}

QMenu::item:selected {{
    background-color: {t["accent"]};
    color: #FFFFFF;
}}

QMenu::separator {{
    height: 1px;
    background: {t["divider"]};
    margin: 4px 6px;
}}

QFrame#topUtilityBar {{
    background-color: {t["chrome_bg"]};
    border-bottom: 1px solid {t["border"]};
}}

QFrame#ribbonBar {{
    background-color: {t["ribbon_bg"]};
    border-bottom: 1px solid {t["border"]};
}}

QFrame#docTabWidget {{
    background-color: transparent;
    border: 1px solid transparent;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
}}

QFrame#docTabWidget[active="true"] {{
    background-color: {t["ribbon_bg"]};
    border: 1px solid {t["border"]};
    border-bottom: 1px solid {t["ribbon_bg"]};
}}

QFrame#docTabWidget[active="false"]:hover {{
    background-color: {t["hover_bg"]};
}}

QToolButton#docTabBtn {{
    background: transparent;
    border: none;
    color: {t["text_secondary"]};
    font-size: 11px;
    font-weight: 500;
    padding: 2px 6px;
}}

QToolButton#docTabBtn[active="true"] {{
    color: {t["text"]};
    font-weight: 600;
}}

QToolButton#docTabCloseBtn, QToolButton#docAddBtn {{
    background: transparent;
    border: none;
    border-radius: 4px;
    color: {t["text_secondary"]};
    font-size: 12px;
    padding: 1px 4px;
}}

QToolButton#docTabCloseBtn:hover, QToolButton#docAddBtn:hover {{
    background-color: {t["hover_bg"]};
    color: {t["text"]};
}}

QToolButton#workspaceBtn {{
    background-color: {t["card_bg"]};
    border: 1px solid {t["border_strong"]};
    border-radius: 6px;
    padding: 6px 10px;
    color: {t["text"]};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.4px;
}}

QToolButton#workspaceBtn:hover {{
    background-color: {t["hover_bg"]};
    border-color: {t["accent"]};
}}

QToolButton#ribbonTabBtn {{
    background: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    color: {t["text_secondary"]};
    font-size: 11px;
    font-weight: 600;
    padding: 4px 10px 3px 10px;
    letter-spacing: 0.3px;
}}

QToolButton#ribbonTabBtn:hover {{
    color: {t["text"]};
    background-color: {t["hover_bg"]};
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
}}

QToolButton#ribbonTabBtn:checked {{
    color: {t["text"]};
    font-weight: 700;
    border-bottom: 2px solid {t["text"]};
}}

QToolButton#ribbonTabBtn[sketch="true"] {{
    color: {t["sketch_green"]};
}}

QToolButton#ribbonTabBtn[sketch="true"]:checked {{
    color: {t["sketch_green"]};
    border-bottom: 2px solid {t["sketch_green"]};
}}

QFrame#floatingBrowser {{
    background-color: {t["browser_bg"]};
    border: 1px solid {t["border"]};
    border-radius: 8px;
}}

QFrame#commentsPill {{
    background-color: {t["nav_bg"]};
    border: 1px solid {t["border"]};
    border-radius: 6px;
}}

QWidget#homePage {{
    background-color: {t["window_bg"]};
}}

QFrame#homeNavRail {{
    background-color: {t["ribbon_bg"]};
    border-right: 1px solid {t["border"]};
}}

QPushButton#homeSidebarBtn {{
    background-color: {t["card_bg"]};
    border: 1px solid {t["border"]};
    border-radius: 6px;
    padding: 7px 12px;
    text-align: left;
    color: {t["text"]};
    font-weight: 600;
}}

QPushButton#homeSidebarBtn:hover {{
    background-color: {t["hover_bg"]};
    border-color: {t["border_strong"]};
}}

QPushButton#primaryActionBtn {{
    background-color: {t["accent"]};
    border: 1px solid {t["accent"]};
    border-radius: 6px;
    color: #FFFFFF;
    font-weight: 600;
    padding: 7px 16px;
}}

QPushButton#primaryActionBtn:hover {{
    background-color: {t["accent_hover"]};
}}

QFrame#homeCard {{
    background-color: {t["card_bg"]};
    border: 1px solid {t["border"]};
    border-radius: 8px;
}}

QFrame#homeCard:hover {{
    border-color: {t["accent"]};
    background-color: {t["selected_bg"]};
}}

QDialog#createDialog {{
    background-color: {t["card_bg"]};
}}

QFrame#createCard {{
    background-color: {t["card_bg"]};
    border: 1px solid {t["border"]};
    border-radius: 6px;
}}

QFrame#createCard:hover {{
    border-color: {t["border_strong"]};
}}

QFrame#createCard[selected="true"] {{
    background-color: {t["selected_bg"]};
    border: 2px solid {t["accent"]};
}}

QFrame#createCardFooter {{
    background-color: {t["chrome_bg"]};
    border-top: 1px solid {t["divider"]};
    border-bottom-left-radius: 5px;
    border-bottom-right-radius: 5px;
}}

QFrame#createCard[selected="true"] QFrame#createCardFooter {{
    background-color: {t["accent_soft"]};
    border-top: 1px solid {t["accent"]};
}}

QToolButton#ribbonGroupBtn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    color: {t["text_muted"]};
    font-size: 9.5px;
    font-weight: 700;
    letter-spacing: 0.4px;
    padding: 1px 6px;
}}

QToolButton#ribbonGroupBtn:hover {{
    background-color: {t["hover_bg"]};
    color: {t["text"]};
    border-color: {t["border"]};
}}

QFrame#planeChooserBar {{
    background-color: {t["nav_bg"]};
    border: 1px solid {t["accent"]};
    border-radius: 8px;
}}

QPushButton#homeNavItem {{
    background: transparent;
    border: none;
    border-radius: 5px;
    text-align: left;
    padding: 7px 10px;
    color: {t["text_secondary"]};
    font-size: 12px;
    font-weight: 500;
}}

QPushButton#homeNavItem:hover {{
    background-color: {t["hover_bg"]};
    color: {t["text"]};
}}

QPushButton#homeNavItem:checked {{
    background-color: {t["selected_bg"]};
    color: {t["text"]};
    font-weight: 700;
}}

QPushButton#homeActionChip {{
    background-color: {t["card_bg"]};
    border: 1px solid {t["border"]};
    border-radius: 5px;
    padding: 6px 12px;
    color: {t["text"]};
    font-size: 12px;
    font-weight: 500;
}}

QPushButton#homeActionChip:hover {{
    background-color: {t["hover_bg"]};
    border-color: {t["border_strong"]};
}}
"""


LIGHT_STYLESHEET = build_stylesheet(LIGHT_TOKENS)
DARK_STYLESHEET = build_stylesheet(DARK_TOKENS)
APP_STYLESHEET = LIGHT_STYLESHEET


def get_stylesheet(mode: ThemeMode = "light") -> str:
    """Return the Qt stylesheet for light (default) or dark Fusion studio mode."""
    return DARK_STYLESHEET if mode == "dark" else LIGHT_STYLESHEET
