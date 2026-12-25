"""Application entry point for 3D CAD — hardware-accelerated parametric desktop CAD studio."""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QApplication

from cad_app.ui.icons import get_app_logo_icon
from cad_app.ui.main_window import MainWindow
from cad_app.ui.splash import run_startup_sequence
from cad_app.ui.theme import get_stylesheet


def main() -> int:
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseDesktopOpenGL, True)
    fmt = QSurfaceFormat()
    fmt.setDepthBufferSize(24)
    fmt.setStencilBufferSize(8)
    fmt.setSamples(8)
    fmt.setSwapInterval(1)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
    QSurfaceFormat.setDefaultFormat(fmt)

    app = QApplication(sys.argv)
    app.setApplicationName("3D CAD")
    app.setOrganizationName("3D CAD Studio")
    app.setStyle("Fusion")
    app.setWindowIcon(get_app_logo_icon(32))
    app.setStyleSheet(get_stylesheet("light"))

    win = MainWindow()
    if os.environ.get("CAD_NO_SPLASH") == "1":
        win.showMaximized()
    else:
        run_startup_sequence(win)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
