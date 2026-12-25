"""Fusion Match Accuracy & Laptop GPU Hardware Telemetry dialog."""

from __future__ import annotations

from pathlib import Path
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cad_app.accuracy import FusionAccuracyReport
from cad_app.ui.theme import ThemeMode, get_tokens


class ParityGpuDialog(QDialog):
    """Displays live Fusion Match Accuracy %, per-subsystem breakdown, and RTX 5050 GPU diagnostics."""

    def __init__(
        self,
        report: FusionAccuracyReport,
        theme: ThemeMode = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("3D CAD — Fusion Match Accuracy & GPU Hardware Report")
        self.resize(780, 560)
        self._report = report
        t = get_tokens(theme)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        # Score Banner
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background-color: {t['chrome_bg']}; border: 1px solid {t['border']}; border-radius: 8px; }}"
        )
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(6)

        top = QHBoxLayout()
        title = QLabel(f"Fusion Match Accuracy Rate:  {report.overall_percent:.1f}%")
        title.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {t['text']}; border: none;")
        top.addWidget(title)
        top.addStretch(1)
        counts = QLabel(
            f"Matched: {report.matched_count}   •   Partial: {report.partial_count}   •   Missing: {report.missing_count}"
        )
        counts.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {t['text_secondary']}; border: none;")
        top.addWidget(counts)
        cl.addLayout(top)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(int(round(report.overall_percent)))
        bar.setTextVisible(False)
        bar.setFixedHeight(8)
        cl.addWidget(bar)

        gpu = report.gpu_info
        rtx_tag = "Active (NVIDIA RTX)" if gpu.get("is_nvidia_rtx") else "Integrated / Fallback GL"
        gpu_lbl = QLabel(
            f"OpenGL Renderer: {gpu.get('renderer', 'Unknown')}   |   Status: {rtx_tag}   |   "
            f"VBOs: {'Enabled' if gpu.get('vbo_active') else 'Off'}   |   "
            f"Shaders: {'GLSL Active' if gpu.get('shader_active') else 'Fallback'}   |   "
            f"MSAA: {gpu.get('samples', 0)}×"
        )
        gpu_lbl.setWordWrap(True)
        gpu_lbl.setStyleSheet(f"font-size: 11px; color: {t['text_secondary']}; border: none;")
        cl.addWidget(gpu_lbl)
        lay.addWidget(card)

        # Breakdown Table
        tbl = QTableWidget(len(report.items), 4)
        tbl.setHorizontalHeaderLabels(["Subsystem", "Capability", "Status", "Notes / Fusion Equivalent"])
        tbl.verticalHeader().setVisible(False)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        for row_i, item in enumerate(report.items):
            tbl.setItem(row_i, 0, QTableWidgetItem(item.subsystem))
            tbl.setItem(row_i, 1, QTableWidgetItem(item.name))
            st_item = QTableWidgetItem(item.status.upper())
            tbl.setItem(row_i, 2, st_item)
            tbl.setItem(row_i, 3, QTableWidgetItem(f"{item.detail} ({item.fusion_ref})" if item.fusion_ref else item.detail))
        tbl.resizeColumnsToContents()
        tbl.setColumnWidth(1, 270)
        tbl.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(tbl, 1)

        # Action Row with explicit consent-gated GPU & Add-In tools
        btns = QHBoxLayout()
        btn_gpu = QPushButton("Pin App to High-Performance NVIDIA GPU...")
        btn_gpu.setToolTip("Requires your confirmation before updating Windows Graphics Preference (UserGpuPreferences)")
        btn_gpu.clicked.connect(self._request_gpu_pin)
        btns.addWidget(btn_gpu)

        btn_addin = QPushButton("Fusion Live Add-In Inspector Guide...")
        btn_addin.clicked.connect(self._show_addin_guide)
        btns.addWidget(btn_addin)

        btns.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        btns.addWidget(btn_close)
        lay.addLayout(btns)

    def _request_gpu_pin(self) -> None:
        if sys.platform != "win32":
            QMessageBox.information(self, "GPU Preference", "Windows UserGpuPreferences applies on Windows only.")
            return
        exe_path = Path(sys.executable)
        base_exe = Path(getattr(sys, "_base_executable", sys.executable))
        candidates: list[Path] = []
        for p in (
            exe_path,
            exe_path.with_name("pythonw.exe"),
            base_exe,
            base_exe.with_name("pythonw.exe"),
            Path(__file__).resolve().parents[3] / "3D CAD.exe",
        ):
            resolved = p.resolve() if p.exists() else p
            if resolved not in candidates:
                candidates.append(resolved)
        target_lines = "\n".join(f"• {c}" for c in candidates)
        msg = (
            "Write 'GpuPreference=2;' (High Performance NVIDIA GPU) to:\n"
            "HKCU\\Software\\Microsoft\\DirectX\\UserGpuPreferences\n\n"
            f"Targets:\n{target_lines}\n\n"
            "Proceed and restart 3D CAD afterwards?"
        )
        if QMessageBox.question(self, "Permission Required — Bind RTX 5050", msg) != QMessageBox.StandardButton.Yes:
            return
        try:
            import winreg

            key_path = r"Software\Microsoft\DirectX\UserGpuPreferences"
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                for target in candidates:
                    s = str(target)
                    if len(s) >= 2 and s[1] == ":":
                        s = s[0].upper() + s[1:]
                    winreg.SetValueEx(key, s, 0, winreg.REG_SZ, "GpuPreference=2;")
            QMessageBox.information(
                self,
                "NVIDIA GPU Preference Saved",
                "High Performance GPU preference saved (including base Python runtime).\nRestart 3D CAD to verify RTX 5050 OpenGL binding.",
            )
        except Exception as exc:
            QMessageBox.warning(self, "GPU Preference Failed", str(exc))

    def _show_addin_guide(self) -> None:
        addin_dir = Path(__file__).resolve().parents[3] / "tools" / "fusion_addin_inspector"
        QMessageBox.information(
            self,
            "Autodesk Fusion Live Add-In Inspector",
            "Read-only Autodesk Fusion inspection add-in files are located at:\n"
            f"{addin_dir}\n\n"
            "To inspect your live Autodesk Fusion instance (with your permission):\n"
            "1. Open Autodesk Fusion (Utilities -> Add-Ins -> Scripts and Add-Ins -> '+' Add-Ins).\n"
            f"2. Select '{addin_dir}' and click Run.\n"
            "3. It writes a read-only JSON command/workspace catalog to build/fusion_live_snapshot.json.",
        )
