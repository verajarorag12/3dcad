"""Tactile Fusion-styled parameter dialogs for Import 3D, Solid, Surface, Mesh, Sheet Metal & Plastic tools."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)


def _apply_header(dlg: QDialog, title: str, subtitle: str) -> QVBoxLayout:
    dlg.setWindowTitle(f"3D CAD — {title}")
    dlg.setMinimumWidth(360)
    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(10)
    lbl = QLabel(f"<b>{title}</b><br><span style='font-size:11px; color:#64748B;'>{subtitle}</span>")
    lbl.setWordWrap(True)
    lay.addWidget(lbl)
    return lay


def _add_buttons(dlg: QDialog, lay: QVBoxLayout, ok_text: str = "OK") -> None:
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, dlg)
    ok_btn = box.button(QDialogButtonBox.StandardButton.Ok)
    if ok_btn is not None:
        ok_btn.setText(ok_text)
        ok_btn.setObjectName("primaryBtn")
    box.accepted.connect(dlg.accept)
    box.rejected.connect(dlg.reject)
    lay.addWidget(box)


class Import3DDialog(QDialog):
    """Import configuration dialog supporting STL, OBJ, 3MF, STEP, IGES, and BREP."""

    def __init__(self, file_path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._file_path = file_path
        ext = Path(file_path).suffix.lower()
        self._is_mesh = ext in (".stl", ".obj", ".3mf")

        lay = _apply_header(
            self,
            f"Import {'Mesh' if self._is_mesh else 'CAD BRep'} ({ext.upper()})",
            Path(file_path).name,
        )
        form = QFormLayout()
        form.setSpacing(8)

        self.cmb_units = QComboBox()
        self.cmb_units.addItems(["mm", "cm", "m", "in", "ft"])
        form.addRow("Source Units:", self.cmb_units)

        self.ed_scale = QLineEdit("1.0")
        form.addRow("Scale Factor:", self.ed_scale)

        self.chk_center = QCheckBox("Center X/Y on origin")
        self.chk_center.setChecked(self._is_mesh)
        self.chk_ground = QCheckBox("Place bottom face on Z = 0 floor")
        self.chk_ground.setChecked(self._is_mesh)
        self.chk_repair = QCheckBox("Auto-repair & weld mesh normals")
        self.chk_repair.setChecked(True)
        self.chk_convert = QCheckBox("Convert mesh into editable BRep solid")
        self.chk_convert.setChecked(False)

        self.chk_center.setEnabled(self._is_mesh)
        self.chk_ground.setEnabled(self._is_mesh)
        self.chk_repair.setEnabled(self._is_mesh)
        self.chk_convert.setEnabled(self._is_mesh)

        form.addRow("", self.chk_center)
        form.addRow("", self.chk_ground)
        form.addRow("", self.chk_repair)
        form.addRow("", self.chk_convert)
        lay.addLayout(form)
        _add_buttons(self, lay, "Import")


class PrimitiveDialog(QDialog):
    def __init__(self, default_shape: str = "box", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = _apply_header(self, "Create 3D Primitive", "Box, Cylinder, Sphere, or Torus BRep body")
        form = QFormLayout()
        self.cmb_shape = QComboBox()
        self.cmb_shape.addItems(["box", "cylinder", "sphere", "torus"])
        idx = self.cmb_shape.findText(default_shape)
        if idx >= 0:
            self.cmb_shape.setCurrentIndex(idx)
        self.cmb_op = QComboBox()
        self.cmb_op.addItems(["new_body", "join", "cut", "intersect"])
        self.ed_d1 = QLineEdit("40")
        self.ed_d2 = QLineEdit("30")
        self.ed_d3 = QLineEdit("24")
        self.ed_ox = QLineEdit("0")
        self.ed_oy = QLineEdit("0")
        self.ed_oz = QLineEdit("0")
        form.addRow("Shape:", self.cmb_shape)
        form.addRow("Operation:", self.cmb_op)
        form.addRow("Dim 1 (W / Ø / Major Ø):", self.ed_d1)
        form.addRow("Dim 2 (D / H / Minor Ø):", self.ed_d2)
        form.addRow("Dim 3 (Height):", self.ed_d3)
        form.addRow("Offset X:", self.ed_ox)
        form.addRow("Offset Y:", self.ed_oy)
        form.addRow("Offset Z:", self.ed_oz)
        lay.addLayout(form)
        _add_buttons(self, lay, "Create")


class CombineDialog(QDialog):
    def __init__(self, default_op: str = "cut", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = _apply_header(self, "Combine Booleans", "Join, Cut, or Intersect tool volume or multi-solids")
        form = QFormLayout()
        self.cmb_mode = QComboBox()
        self.cmb_mode.addItems(["tool_primitive", "bodies"])
        self.cmb_op = QComboBox()
        self.cmb_op.addItems(["cut", "join", "intersect"])
        i = self.cmb_op.findText(default_op)
        if i >= 0:
            self.cmb_op.setCurrentIndex(i)
        self.cmb_tool = QComboBox()
        self.cmb_tool.addItems(["box", "cylinder", "sphere"])
        self.ed_d1 = QLineEdit("24")
        self.ed_d2 = QLineEdit("24")
        self.ed_d3 = QLineEdit("30")
        self.ed_ox = QLineEdit("0")
        self.ed_oy = QLineEdit("0")
        self.ed_oz = QLineEdit("10")
        form.addRow("Mode:", self.cmb_mode)
        form.addRow("Operation:", self.cmb_op)
        form.addRow("Tool Shape:", self.cmb_tool)
        form.addRow("Tool Width / Ø:", self.ed_d1)
        form.addRow("Tool Depth / Height:", self.ed_d2)
        form.addRow("Tool Height:", self.ed_d3)
        form.addRow("Offset X / Y / Z:", self.ed_ox)
        form.addRow("Offset Y:", self.ed_oy)
        form.addRow("Offset Z:", self.ed_oz)
        lay.addLayout(form)
        _add_buttons(self, lay, "Apply Combine")


class SplitBodyDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = _apply_header(self, "Split Body", "Split active BRep solid across a plane")
        form = QFormLayout()
        self.cmb_plane = QComboBox()
        self.cmb_plane.addItems(["XY", "XZ", "YZ"])
        self.ed_off = QLineEdit("10")
        self.cmb_keep = QComboBox()
        self.cmb_keep.addItems(["both", "positive", "negative"])
        form.addRow("Splitting Plane:", self.cmb_plane)
        form.addRow("Plane Offset (mm):", self.ed_off)
        form.addRow("Keep Half:", self.cmb_keep)
        lay.addLayout(form)
        _add_buttons(self, lay, "Split")


class MoveCopyDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = _apply_header(self, "Move / Copy Bodies", "Translate & rotate BRep solids or imported meshes")
        form = QFormLayout()
        self.ed_dx = QLineEdit("10")
        self.ed_dy = QLineEdit("0")
        self.ed_dz = QLineEdit("0")
        self.ed_rx = QLineEdit("0")
        self.ed_ry = QLineEdit("0")
        self.ed_rz = QLineEdit("0")
        self.chk_copy = QCheckBox("Create Copy")
        form.addRow("Move X (mm):", self.ed_dx)
        form.addRow("Move Y (mm):", self.ed_dy)
        form.addRow("Move Z (mm):", self.ed_dz)
        form.addRow("Rotate X (°):", self.ed_rx)
        form.addRow("Rotate Y (°):", self.ed_ry)
        form.addRow("Rotate Z (°):", self.ed_rz)
        form.addRow("", self.chk_copy)
        lay.addLayout(form)
        _add_buttons(self, lay, "Apply Transform")


class SurfaceOpDialog(QDialog):
    def __init__(self, default_mode: str = "thicken", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = _apply_header(self, "Surface Operation", "Patch, Thicken, Stitch, Extend, or Trim geometry")
        form = QFormLayout()
        self.cmb_mode = QComboBox()
        self.cmb_mode.addItems(["thicken", "patch", "stitch", "extend", "trim"])
        i = self.cmb_mode.findText(default_mode)
        if i >= 0:
            self.cmb_mode.setCurrentIndex(i)
        self.ed_thick = QLineEdit("2.5")
        self.ed_dist = QLineEdit("12")
        form.addRow("Operation:", self.cmb_mode)
        form.addRow("Thickness (mm):", self.ed_thick)
        form.addRow("Extend / Trim Dist (mm):", self.ed_dist)
        lay.addLayout(form)
        _add_buttons(self, lay, "Apply Surface Op")


class MeshOpDialog(QDialog):
    def __init__(self, default_op: str = "repair", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = _apply_header(self, "ParaMesh Tool", "Tessellate, Repair, Reduce, Smooth, Plane Cut, or Convert -> BRep")
        form = QFormLayout()
        self.cmb_op = QComboBox()
        self.cmb_op.addItems(["repair", "reduce", "smooth", "plane_cut", "tessellate", "convert_brep"])
        i = self.cmb_op.findText(default_op)
        if i >= 0:
            self.cmb_op.setCurrentIndex(i)
        self.ed_ratio = QLineEdit("0.5")
        self.ed_iters = QLineEdit("2")
        self.cmb_axis = QComboBox()
        self.cmb_axis.addItems(["Z", "X", "Y"])
        self.ed_cut = QLineEdit("10")
        form.addRow("Mesh Action:", self.cmb_op)
        form.addRow("Reduce Target Ratio (0.1-0.95):", self.ed_ratio)
        form.addRow("Smooth Iterations:", self.ed_iters)
        form.addRow("Cut Plane Axis:", self.cmb_axis)
        form.addRow("Cut Offset (mm):", self.ed_cut)
        lay.addLayout(form)
        _add_buttons(self, lay, "Run Mesh Tool")


class SheetMetalDialog(QDialog):
    def __init__(self, default_op: str = "flange", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = _apply_header(self, "Sheet Metal", "L-Flange, Hem, K-Factor Rules & Flat Pattern Unfold")
        form = QFormLayout()
        self.cmb_op = QComboBox()
        self.cmb_op.addItems(["flange", "hem", "rules", "unfold"])
        i = self.cmb_op.findText(default_op)
        if i >= 0:
            self.cmb_op.setCurrentIndex(i)
        self.ed_len = QLineEdit("60")
        self.ed_wid = QLineEdit("40")
        self.ed_ht = QLineEdit("25")
        self.ed_thk = QLineEdit("2.0")
        self.ed_rad = QLineEdit("2.0")
        self.ed_k = QLineEdit("0.44")
        form.addRow("Action:", self.cmb_op)
        form.addRow("Base Length (mm):", self.ed_len)
        form.addRow("Sheet Width (mm):", self.ed_wid)
        form.addRow("Flange Height (mm):", self.ed_ht)
        form.addRow("Gauge Thickness (mm):", self.ed_thk)
        form.addRow("Bend Radius (mm):", self.ed_rad)
        form.addRow("K-Factor:", self.ed_k)
        lay.addLayout(form)
        _add_buttons(self, lay, "Apply Sheet Metal")


class PlasticOpDialog(QDialog):
    def __init__(self, default_op: str = "boss", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = _apply_header(self, "Plastic Design Feature", "Mounting Boss with ribs, Stiffening Rib, or Snap Fit")
        form = QFormLayout()
        self.cmb_op = QComboBox()
        self.cmb_op.addItems(["boss", "rib", "snap_fit"])
        i = self.cmb_op.findText(default_op)
        if i >= 0:
            self.cmb_op.setCurrentIndex(i)
        self.ed_thk = QLineEdit("2.5")
        self.ed_ht = QLineEdit("16")
        self.ed_diam = QLineEdit("12")
        self.ed_bore = QLineEdit("4.5")
        self.ed_ox = QLineEdit("0")
        self.ed_oy = QLineEdit("0")
        self.ed_oz = QLineEdit("0")
        form.addRow("Feature Type:", self.cmb_op)
        form.addRow("Wall Thickness (mm):", self.ed_thk)
        form.addRow("Height (mm):", self.ed_ht)
        form.addRow("Boss Outer Ø / Clip Width:", self.ed_diam)
        form.addRow("Screw Bore Ø (mm):", self.ed_bore)
        form.addRow("Offset X:", self.ed_ox)
        form.addRow("Offset Y:", self.ed_oy)
        form.addRow("Offset Z:", self.ed_oz)
        lay.addLayout(form)
        _add_buttons(self, lay, "Create Plastic Feature")
