"""GUI and OpenGL viewport integration tests for Autodesk Fusion CAD Studio."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from cad_app.accuracy import compute_fusion_accuracy
from cad_app.kernel import export_document_step, export_document_stl
from cad_app.model import CircleEntity, FaceReference, RectEntity, SlotEntity
from cad_app.presets import PRESETS, make_bracket_preset
from cad_app.ui.command_search import CommandSearchDialog
from cad_app.ui.home_view import CreateNewDialog
from cad_app.ui.icons import available_icon_names, get_pixmap
from cad_app.ui.main_window import MainWindow
from cad_app.ui.marking_menu import MarkingAction, RadialMarkingMenu
from cad_app.ui.parameters_dialog import ParametersDialog
from cad_app.ui.splash import FullscreenSplashOverlay, SmallSplashCard, run_startup_sequence


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_fusion_light_ui_layout_presets_and_opengl_render(qapp: QApplication) -> None:
    win = MainWindow()
    win.show()
    qapp.processEvents()

    # Splash screen widgets instantiate cleanly, render 3D scenes & set progress/theme/account
    sc = SmallSplashCard()
    fc = FullscreenSplashOverlay()
    sc.set_progress(80, 2)
    sc._choose_theme("dark")
    sc._choose_account("demo2")
    assert sc._selected_theme == "dark"
    assert sc._selected_account == "demo2"
    fc.set_account_label("Demo 2")
    sc.grab()
    fc.grab()
    sc.close()
    fc.close()

    # Launches cleanly on Home with 0 phantom tabs in macOS Light theme
    assert win.windowTitle() == "3D CAD — Home"
    assert not win.windowIcon().isNull()
    assert win._theme_mode == "light"
    assert win._main_stack.currentIndex() == 1
    assert len(win._sessions) == 0

    # Account switcher: Demo (D1) <-> Demo 2 (D2)
    assert win._btn_account.text() == "D1"
    win._switch_account("demo2")
    assert win._btn_account.text() == "D2"
    assert "Demo 2" in win._home_view._hub_btn.text()
    win._switch_account("demo")
    assert win._btn_account.text() == "D1"

    # Real GUI click regression: '+ New' -> modal CreateNewDialog -> 'Create New' creates tab!
    new_btn = next(b for b in win._home_view.findChildren(QPushButton) if b.text() == "+ New")
    def _accept_modal() -> None:
        dlg = qapp.activeModalWidget()
        assert dlg is not None
        create_btn = next(b for b in dlg.findChildren(QPushButton) if b.text() == "Create New")
        QTest.mouseClick(create_btn, Qt.MouseButton.LeftButton)
    QTimer.singleShot(80, _accept_modal)
    QTest.mouseClick(new_btn, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert len(win._sessions) == 1
    assert not win._home_active
    assert win._main_stack.currentIndex() == 0
    assert win._viewport.studio_theme() == "light"
    assert win._viewport.width() >= win.width() * 0.90
    assert win._browser.parentWidget() is win._viewport
    assert win._browser.isVisible()
    assert win._viewport._viewcube.isVisible()
    assert win._bottom_nav.isVisible()
    assert win._comments_pill.isVisible()
    for tab_idx in (0, 2, 3, 4, 5, 7, 8, 9, 10):
        assert win._all_ribbon_tabs[tab_idx].isVisible()
        win._switch_ribbon_tab(tab_idx)
        assert win._ribbon_stack.currentIndex() == tab_idx
    win._switch_ribbon_tab(0)

    # Sketch plane chooser pill appears cleanly on empty part and 1-click Box creates solid
    win._start_create_sketch()
    qapp.processEvents()
    assert win._plane_chooser_bar.isVisible()
    win._cancel_plane_pick()
    win._create_primitive_box()
    qapp.processEvents()
    assert win._last_result is not None
    assert win._last_result.scene.stats is not None
    assert win._last_result.scene.stats.volume > 1000.0

    # Verify non-empty OpenGL framebuffer in Light studio
    if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
        frame = win._viewport.grabFramebuffer()
        assert frame.width() > 100
        assert frame.height() > 100

    # Verify every preset evaluates cleanly with zero errors & clean timeline chips
    for preset_name in PRESETS:
        win._load_preset(preset_name)
        qapp.processEvents()
        assert win._last_result is not None
        if preset_name != "Empty Part":
            assert win._last_result.scene.stats is not None
            assert win._last_result.scene.stats.face_count > 0
            assert win._last_result.scene.stats.volume > 0
            assert all(
                st == "ok" for st in win._last_result.feature_statuses.values()
            ), f"{preset_name}: {win._last_result.feature_errors}"

        # Confirm timeline layout contains only current preset's widgets + T-shaped rollback marker
        visible_chips = [
            win._timeline._strip_layout.itemAt(i).widget()
            for i in range(win._timeline._strip_layout.count())
            if win._timeline._strip_layout.itemAt(i).widget() is not None
        ]
        expected_max = len(win._doc.features) + 1
        assert len(visible_chips) == expected_max

    # Test CreateNewDialog & all 6 document modes (Assembly, Hybrid, Drawing, Electronics, Library)
    dlg = CreateNewDialog(theme=win._theme_mode, parent=win)
    for key, title in (
        ("part_design", "Part Design"),
        ("assembly_design", "Assembly Design"),
        ("hybrid_design", "Hybrid Design"),
        ("drawing", "Drawing"),
        ("electronics_design", "Electronics Design"),
        ("electronics_library", "Electronics Library"),
    ):
        dlg._select_card(key)
        assert dlg.selected_template().title == title
    dlg.close()

    win._create_session_from_template("assembly_design", units="cm")
    qapp.processEvents()
    assert win._doc.design_mode == "Assembly Design"
    assert win._doc.units == "cm"
    assert win._tab_assembly.isVisible()

    win._create_session_from_template("drawing")
    qapp.processEvents()
    assert win._active_session().custom_widget is not None

    win._create_session_from_template("electronics_design")
    qapp.processEvents()
    assert win._active_session().custom_widget is not None

    win._create_session_from_template("electronics_library")
    qapp.processEvents()
    assert win._active_session().custom_widget is not None

    while len(win._sessions) > 1:
        win._close_session(win._active_session_id)
    qapp.processEvents()
    assert len(win._sessions) == 1
    win._close_session(win._active_session_id)
    qapp.processEvents()
    assert len(win._sessions) == 0
    assert win._home_active
    win._set_home_active(False)
    qapp.processEvents()

    # Test Browser collapse/expand
    win._browser.set_collapsed(True)
    qapp.processEvents()
    assert win._browser.is_collapsed()
    assert win._browser.width() <= 36
    win._browser.set_collapsed(False)
    qapp.processEvents()
    assert not win._browser.is_collapsed()

    # Verify every registered vector icon renders cleanly in both light & dark themes
    for icon_name in available_icon_names():
        for mode in ("light", "dark"):
            pm = get_pixmap(icon_name, color_mode=mode, size=30)
            assert not pm.isNull()
            assert pm.width() == 60

    win.close()
    qapp.processEvents()


def test_sketch_slot_extrude_through_all_hole_and_shell_flows(qapp: QApplication) -> None:
    win = MainWindow()
    win.show()
    win._load_preset("Empty Part")
    qapp.processEvents()

    # Create sketch on XY, verify contextual green SKETCH tab & floating Sketch Palette
    win._create_sketch_on_origin("XY")
    qapp.processEvents()
    assert win._editing_sketch_id is not None
    assert win._tab_sketch.isVisible()
    assert win._command_dialog.isVisible()
    assert win._command_dialog.active_mode() == "sketch_palette"

    win._set_sketch_tool("slot")
    assert win._viewport._sketch_tool == "slot"

    sk1_id = win._editing_sketch_id
    win._on_sketch_entity_created(RectEntity(cx="0", cy="0", width="80", height="60"))
    win._on_sketch_entity_created(SlotEntity(cx="0", cy="0", length="28", width="10"))
    win._finish_sketch()
    qapp.processEvents()
    assert win._editing_sketch_id is None
    assert not win._tab_sketch.isVisible()

    # Open Extrude CommandDialog -> verify live ghost preview -> apply Extrude
    win._open_extrude_dialog(None)
    qapp.processEvents()
    assert win._command_dialog.active_mode() == "extrude"
    assert win._viewport._preview_scene is not None
    assert len(win._viewport._preview_scene.faces) > 0

    win._command_dialog._ex_dist.setText("24")
    win._command_dialog._submit_extrude()
    qapp.processEvents()
    assert win._last_result is not None
    assert win._last_result.scene.stats is not None
    vol_after_extrude = win._last_result.scene.stats.volume
    assert vol_after_extrude > 50000.0
    assert win._viewport._preview_scene is None

    # Find top planar face for Hole & Through-All Cut & Shell
    top_face = next(
        f for f in win._last_result.scene.faces if f.is_planar and f.normal[2] > 0.9
    )
    top_ref = FaceReference(top_face.face_index, top_face.normal, top_face.center, top_face.area)
    win._selected_face = top_ref

    # Drill Counterbore Through-All Hole via CommandDialog
    win._open_hole_dialog(None)
    qapp.processEvents()
    assert win._command_dialog.active_mode() == "hole"
    win._command_dialog._hole_type.setCurrentText("counterbore")
    win._command_dialog._hole_x.setText("22")
    win._command_dialog._hole_y.setText("15")
    win._command_dialog._hole_diam.setText("6")
    win._command_dialog._hole_cb_diam.setText("11")
    win._command_dialog._hole_cb_depth.setText("4")
    win._command_dialog._hole_through.setChecked(True)
    qapp.processEvents()
    assert win._viewport._preview_scene is not None
    win._command_dialog._submit_hole()
    qapp.processEvents()
    vol_after_hole = win._last_result.scene.stats.volume  # type: ignore[union-attr]
    assert vol_after_hole < vol_after_extrude

    # Extrude Through All Cut from top face
    win._selected_face = top_ref
    win._create_sketch_on_selected_face()
    sk2_id = win._editing_sketch_id
    assert sk2_id is not None
    win._on_sketch_entity_created(CircleEntity(cx="-22", cy="-15", radius="5"))
    win._finish_sketch()
    win._open_extrude_dialog(None)
    win._command_dialog._ex_extent.setCurrentText("through_all")
    win._command_dialog._ex_op.setCurrentText("cut")
    win._command_dialog._ex_dir.setCurrentText("negative")
    win._command_dialog._submit_extrude()
    qapp.processEvents()
    vol_after_through_all = win._last_result.scene.stats.volume  # type: ignore[union-attr]
    assert vol_after_through_all < vol_after_hole

    # Shell removing top planar face
    top_face2 = next(
        f for f in win._last_result.scene.faces if f.is_planar and f.normal[2] > 0.9
    )
    win._selected_faces = [
        FaceReference(top_face2.face_index, top_face2.normal, top_face2.center, top_face2.area)
    ]
    win._open_shell_dialog(None)
    win._command_dialog._shell_thick.setText("2.5")
    qapp.processEvents()
    assert win._viewport._preview_scene is not None
    win._command_dialog._submit_shell()
    qapp.processEvents()
    assert all(st == "ok" for st in win._last_result.feature_statuses.values())
    assert win._last_result.scene.stats.volume < vol_after_through_all  # type: ignore[union-attr]

    # Undo & redo verification
    feat_count = len(win._doc.features)
    win._undo()
    assert len(win._doc.features) == feat_count - 1
    win._redo()
    assert len(win._doc.features) == feat_count

    win.close()
    qapp.processEvents()


def test_offset_plane_loft_pattern_and_mirror_flows(qapp: QApplication) -> None:
    win = MainWindow()
    win.show()
    win._load_preset("Empty Part")
    qapp.processEvents()

    # Sketch 1 on XY
    win._create_sketch_on_origin("XY")
    win._on_sketch_entity_created(RectEntity(cx="0", cy="0", width="30", height="24"))
    win._finish_sketch()

    # Offset Plane +35 mm above XY
    win._open_offset_plane_dialog("XY", None)
    win._command_dialog._op_offset.setText("35")
    win._command_dialog._submit_offset_plane()
    qapp.processEvents()
    plane_feat_id = win._doc.features[-1].id
    assert plane_feat_id in win._last_result.construction_plane_previews  # type: ignore[union-attr]

    # Sketch 2 on Offset Plane
    win._create_sketch_on_plane_feature(plane_feat_id)
    win._on_sketch_entity_created(CircleEntity(cx="0", cy="0", radius="10"))
    win._finish_sketch()

    # Loft between Sketch 1 & Sketch 2
    win._open_loft_dialog(None)
    for i in range(win._command_dialog._loft_list.count()):
        win._command_dialog._loft_list.item(i).setCheckState(Qt.CheckState.Checked)
    qapp.processEvents()
    assert win._viewport._preview_scene is not None
    win._command_dialog._submit_loft()
    qapp.processEvents()
    assert win._last_result.scene.stats is not None  # type: ignore[union-attr]
    loft_vol = win._last_result.scene.stats.volume  # type: ignore[union-attr]
    assert loft_vol > 5000.0

    # Rectangular Pattern (2 along X spaced 50 mm)
    win._open_pattern_dialog(None)
    win._command_dialog._pat_type.setCurrentText("rectangular")
    win._command_dialog._pat_target_mode.setCurrentText("body")
    win._command_dialog._pat_c1.setText("2")
    win._command_dialog._pat_s1.setText("50")
    qapp.processEvents()
    win._command_dialog._submit_pattern()
    qapp.processEvents()
    pat_vol = win._last_result.scene.stats.volume  # type: ignore[union-attr]
    assert pat_vol > loft_vol * 1.8

    # Mirror across XZ keeping original
    win._open_mirror_dialog(None)
    win._command_dialog._mir_plane.setCurrentText("XZ")
    win._command_dialog._mir_target_mode.setCurrentText("body")
    win._command_dialog._mir_keep.setChecked(True)
    win._command_dialog._submit_mirror()
    qapp.processEvents()
    assert all(st == "ok" for st in win._last_result.feature_statuses.values())  # type: ignore[union-attr]

    win.close()
    qapp.processEvents()


def test_measure_visual_styles_themes_step_import_and_parameters(
    qapp: QApplication, tmp_path: Path
) -> None:
    win = MainWindow()
    win.show()
    win._load_preset("Motor Mount Plate")
    qapp.processEvents()

    # Measure between two planar faces
    win._open_measure_dialog()
    faces = [f for f in win._last_result.scene.faces if f.is_planar]  # type: ignore[union-attr]
    assert len(faces) >= 2
    ref_a = FaceReference(faces[0].face_index, faces[0].normal, faces[0].center, faces[0].area)
    ref_b = FaceReference(faces[1].face_index, faces[1].normal, faces[1].center, faces[1].area)
    win._on_measure_item_picked({"kind": "face", "ref": ref_a, "point": faces[0].center})
    win._on_measure_item_picked({"kind": "face", "ref": ref_b, "point": faces[1].center})
    qapp.processEvents()
    assert win._viewport._measure_overlay is not None
    assert "Distance" in win._command_dialog._meas_primary.text()
    win._cancel_operation()

    # Visual styles + material switching + Light/Dark studio theme switch
    for style in ("shaded", "wireframe", "hidden_edges", "shaded_edges"):
        win._set_visual_style(style)
        assert win._viewport.visual_style() == style
    win._set_material("brass")
    assert win._doc.material_id == "brass"

    win._toggle_theme()
    qapp.processEvents()
    assert win._theme_mode == "dark"
    assert win._viewport.studio_theme() == "dark"
    if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
        dark_frame = win._viewport.grabFramebuffer()
        assert dark_frame.width() > 100

    win._toggle_theme()
    qapp.processEvents()
    assert win._theme_mode == "light"

    # ParametersDialog
    dlg = ParametersDialog(win._doc.parameters, win, theme_mode=win._theme_mode)
    params = dlg.result_parameters()
    assert len(params) == len(win._doc.parameters)

    # Timeline rollback & suppress
    win._on_rollback_changed(2)
    assert win._doc.effective_feature_count() == 2
    win._on_rollback_changed(None)
    assert win._doc.effective_feature_count() == len(win._doc.features)

    # STEP import via MainWindow helper
    step_path = tmp_path / "bracket.step"
    export_document_step(make_bracket_preset(), step_path)
    win._load_preset("Empty Part")
    win._import_step_file(str(step_path))
    qapp.processEvents()
    assert win._last_result is not None
    assert win._last_result.scene.stats is not None
    assert win._last_result.scene.stats.volume > 1000.0

    win.close()
    qapp.processEvents()


def test_vbo_shaders_stl_import_marking_menu_search_and_parity(qapp: QApplication, tmp_path: Path) -> None:
    win = MainWindow()
    win.show()
    qapp.processEvents()

    # Import binary STL directly from Home screen -> must transition to 3D viewport & show mesh body
    stl_path = tmp_path / "sample.stl"
    export_document_stl(make_bracket_preset(), stl_path)
    win._import_3d_file(str(stl_path), show_options=False)
    qapp.processEvents()
    assert not win._home_active
    assert win._last_result is not None
    assert len(win._last_result.scene.mesh_bodies) >= 1
    assert win._last_result.scene.mesh_bodies[0].triangle_count > 10

    # Test analysis shaders (section_analysis, zebra, draft, curvature) and GPU telemetry
    win._load_preset("Parametric L-Bracket")
    qapp.processEvents()
    for style in ("section_analysis", "zebra", "draft", "curvature", "shaded_edges"):
        win._set_visual_style(style)
        qapp.processEvents()
        assert win._viewport.visual_style() == style
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            frame = win._viewport.grabFramebuffer()
            assert frame.width() > 100

    gpu = win._viewport.gpu_info()
    assert "vbo_active" in gpu and "shader_active" in gpu

    # Command Search Toolbox (`S`)
    search_dlg = CommandSearchDialog(win._build_search_commands(), win._theme_mode, win)
    search_dlg._filter_list("zebra")
    assert search_dlg._list.count() >= 1
    search_dlg._filter_list("stl")
    assert search_dlg._list.count() >= 1
    search_dlg.close()

    # Radial Marking Menu popup + sector hit test
    mm = RadialMarkingMenu(win._theme_mode, win)
    mm.popup_at(
        win.geometry().center(),
        [
            MarkingAction("sketch", "Sketch", "sketch", lambda: None),
            MarkingAction("extrude", "Extrude", "extrude", lambda: None),
            MarkingAction("fillet", "Fillet", "fillet", lambda: None),
            MarkingAction("primitive", "Primitive", "box", lambda: None),
        ],
    )
    qapp.processEvents()
    assert mm.isVisible()
    mm.close()

    # Fusion Accuracy parity engine
    report = compute_fusion_accuracy(
        viewport_gpu_info=gpu,
        has_marking_menu=True,
        has_command_search=True,
    )
    assert report.overall_percent > 80.0
    assert report.matched_count > 30

    # Two-stage interactive splash sequence cleanly finishes and reveals MainWindow without closing app
    win_splash = MainWindow()
    run_startup_sequence(win_splash, stage1_ms=60, stage2_ms=60)
    QTest.qWait(260)
    assert win_splash.isVisible()
    assert getattr(win_splash, "_active_splash_refs", None) is None
    win_splash.close()

    win.close()
    qapp.processEvents()
