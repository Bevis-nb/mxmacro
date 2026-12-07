"""界面层测试：真正构建主窗口并走一遍录制→保存→编辑→绑定→设置流程。"""
import datetime
import os
import shutil
import sys
import tempfile
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QApplication, QGroupBox, QHeaderView, QPlainTextEdit,
                               QScrollArea, QSpinBox, QDoubleSpinBox, QTabWidget, QDialog, QPushButton, QAbstractSpinBox,
                               QAbstractItemView, QMessageBox,
                               QTableWidgetItem)  # noqa: E402

from mxmacro.engine import (BTN_LEFT, BTN_RIGHT, BTN_X1, CH_LOGITECH, CH_SENDINPUT,
                            EV_MOUSE_DOWN, EV_MOUSE_MOVE, EV_MOUSE_UP, EV_SLEEP,
                            FLAG_ABSOLUTE, MxEvent)  # noqa: E402
from mxmacro.profiles import Paths, Profile, ProfileStore  # noqa: E402
from mxmacro.programs import DEFAULT_FLOW_STEPS  # noqa: E402
from mxmacro.trigger import ActionType, Gesture  # noqa: E402
from mxmacro.ui.main_window import MainWindow, ProcessPickerDialog  # noqa: E402
from mxmacro.ui.theme import qss_for, title_bar_qss_for  # noqa: E402
from mxmacro.ui.widgets import FlowDelayInput, NumericInput  # noqa: E402

from tests.fake_engine import FakeEngine  # noqa: E402

_app = QApplication.instance() or QApplication(sys.argv)


def make_window():
    tmp = tempfile.mkdtemp(prefix="mxm_test_")
    paths = Paths(tmp)
    store = ProfileStore(paths)
    eng = FakeEngine()
    win = MainWindow(eng, store, paths)
    return win, eng, tmp


def sample_events():
    evs, t = [], 0
    for i in range(40):
        e = MxEvent()
        e.type, e.flags = EV_MOUSE_MOVE, FLAG_ABSOLUTE
        e.a, e.b = 800 + i, 600 + (i % 3)
        t += 2000
        e.t_us = t
        evs.append(e)
    for _ in range(3):
        e = MxEvent(); e.type = EV_MOUSE_DOWN; e.a = BTN_LEFT
        t += 5000; e.t_us = t; evs.append(e)
        e = MxEvent(); e.type = EV_MOUSE_UP; e.a = BTN_LEFT
        t += 20000; e.t_us = t; evs.append(e)
    return evs


def test_window_builds():
    win, _, tmp = make_window()
    assert win.tabs.count() == 4
    assert [win.tabs.tabText(i) for i in range(4)] == ["首页", "宏编程", "设置", "关于"]
    assert win.mouse_diagram is not None
    assert not win.windowIcon().isNull()
    assert not QApplication.instance().windowIcon().isNull()
    assert not win.program_editor_dialog.windowIcon().isNull()
    assert win.testAttribute(Qt.WA_TranslucentBackground)
    assert win.centralWidget().layout().getContentsMargins() == (0, 0, 0, 0)
    style = qss_for("light")
    shell_rule = style.split("QWidget#AppShell {", 1)[1].split("}", 1)[0]
    workspace_rule = style.split("QWidget#Workspace {", 1)[1].split("}", 1)[0]
    status_rule = style.split("QWidget#StatusBar {", 1)[1].split("}", 1)[0]
    title_rule = title_bar_qss_for("light").split("QWidget#TitleBar {", 1)[1].split("}", 1)[0]
    assert "qlineargradient" not in shell_rule
    assert "background: transparent" in shell_rule
    assert "border-radius: 22px" in workspace_rule
    assert "border-bottom-left-radius: 22px" in status_rule
    assert "border-top-left-radius: 22px" in title_rule
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_settings_are_one_scrolling_page_with_four_sections():
    win, _, tmp = make_window()
    settings_page = win.tabs.widget(2)
    assert settings_page.findChild(QScrollArea) is not None
    titles = {box.title() for box in settings_page.findChildren(QGroupBox)}
    assert "🖱 使用的驱动" in titles
    assert "🎯 X / Y 轴移动速度" in titles
    assert "⚡ 性能" in titles
    assert "📝 日志" in titles
    assert not settings_page.findChild(QTabWidget)
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_program_detail_exposes_press_release_click_and_window_scope():
    win, _, tmp = make_window()
    labels = [win.detail_gesture.itemText(i) for i in range(win.detail_gesture.count())]
    assert labels == ["按下", "抬起", "点击"]
    assert win.detail_scope.itemText(0) == "所有窗口"
    assert win.detail_scope.itemText(1) == "指定窗口"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_home_mouse_diagram_tracks_unbound_physical_buttons():
    win, _, tmp = make_window()
    win.trigger.set_enabled(False)
    down = MxEvent(); down.type = EV_MOUSE_DOWN; down.a = BTN_RIGHT
    up = MxEvent(); up.type = EV_MOUSE_UP; up.a = BTN_RIGHT
    win.trigger._handle(down, now=1.0)
    assert win.mouse_diagram.is_pressed(BTN_RIGHT)
    assert "右键" in win.home_mouse_status.text()
    win.trigger._handle(up, now=1.1)
    assert not win.mouse_diagram.is_pressed(BTN_RIGHT)
    assert win.home_mouse_status.text() == "等待物理鼠标输入"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_flow_program_example_binds_to_mouse_side_button_1():
    win, eng, tmp = make_window()
    win.create_program("click_chain", "flow")
    win._set_flow_steps(DEFAULT_FLOW_STEPS)
    win.spin_loops.setValue(2)
    win.spin_speed.setValue(1.25)
    assert win.save_macro()
    win.spin_loops.setValue(1)
    win.spin_speed.setValue(1.0)
    win.load_macro("click_chain")
    assert win.spin_loops.value() == 2
    assert abs(win.spin_speed.value() - 1.25) < 1e-6
    program = win.store.load_program(win.profile.name, "click_chain")
    assert program["mode"] == "flow"
    assert [(event.type, event.a) for event in program["events"]] == [
        (EV_MOUSE_DOWN, BTN_LEFT), (EV_MOUSE_UP, BTN_LEFT),
        (EV_MOUSE_DOWN, BTN_RIGHT), (EV_SLEEP, 100000),
        (EV_MOUSE_UP, BTN_RIGHT),
    ]
    binding = next(b for b in win.trigger.bindings if b.macro == "click_chain")
    assert binding.key == -BTN_X1
    assert binding.action == ActionType.PLAY_MACRO
    assert binding.enabled

    win.btn_toggle_program.click()
    win.load_macro("click_chain")
    assert not next(b for b in win.trigger.bindings if b.macro == "click_chain").enabled
    win.btn_toggle_program.click()

    win.trigger._handle(MxEvent.from_dict({"type": EV_MOUSE_DOWN, "a": BTN_X1}), now=2.0)
    win.trigger._handle(MxEvent.from_dict({"type": EV_MOUSE_UP, "a": BTN_X1}), now=2.05)
    assert any(name == "play" for name, _, _ in eng.calls)
    assert [(event.type, event.a) for event in eng._macro] == [
        (EV_MOUSE_DOWN, BTN_LEFT), (EV_MOUSE_UP, BTN_LEFT),
        (EV_MOUSE_DOWN, BTN_RIGHT), (EV_SLEEP, 100000),
        (EV_MOUSE_UP, BTN_RIGHT),
    ]
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_new_program_mode_is_decided_when_editor_is_saved():
    win, _, tmp = make_window()
    win._prepare_program_editor("save_as_flow")
    assert win.current_macro == ""
    assert not any(b.macro == "save_as_flow" or b.param == "save_as_flow"
                   for b in win.trigger.bindings)

    win.macro_mode_tabs.setCurrentIndex(2)
    assert win.table_flow.rowCount() == 0
    assert win.save_macro()
    program = win.store.load_program(win.profile.name, "save_as_flow")
    assert program["mode"] == "flow" and program["flow_steps"] == []
    assert win.current_macro == "save_as_flow"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_editor_save_button_reports_invalid_row_then_saves_corrected_flow():
    win, _, tmp = make_window()
    win._prepare_program_editor("瞬狙", "flow")
    win.hk_program.set_value(-BTN_RIGHT)
    win._on_program_hotkey_changed(-BTN_RIGHT)
    assert "右键" in win.lbl_program_summary.text() and "保存后绑定" in win.lbl_program_summary.text()
    win.combo_program_gesture.setCurrentIndex(win.combo_program_gesture.findData(Gesture.RELEASE))
    win._set_flow_steps([
        {"action": "key_press", "target": "左键", "delay_ms": 0},
        {"action": "key_press", "target": "Q", "delay_ms": 0},
        {"action": "delay", "delay_min_ms": 100, "delay_max_ms": 500},
        {"action": "key_press", "target": "Q", "delay_ms": 0},
    ])
    win.program_editor_dialog.show()
    QApplication.processEvents()
    with patch("mxmacro.ui.main_window.QMessageBox.warning") as warning:
        win.btn_program_save.click()
    assert warning.called
    args = warning.call_args.args
    assert args[0] is win.program_editor_dialog
    assert "第 1 步" in args[2] and "鼠标操作" in args[2]
    assert win.table_flow.currentRow() == 0
    assert win.program_editor_dialog.isVisible()
    assert win.store.load_program(win.profile.name, "瞬狙") is None

    # Correct only the action; the original target must not be discarded.
    action = win.table_flow.cellWidget(0, 1)
    target = win.table_flow.cellWidget(0, 2)
    assert target.currentText() == "左键"
    assert target.findText("左键") == -1  # not offered as a keyboard key
    action.setCurrentIndex(action.findData("mouse_click"))
    assert target.currentText() == "左键" and target.findText("左键") >= 0
    win.btn_program_save.click()
    assert not win.program_editor_dialog.isVisible()
    assert win.program_editor_dialog.result() == QDialog.Accepted
    program = win.store.load_program(win.profile.name, "瞬狙")
    assert program["mode"] == "flow"
    assert program["flow_steps"][0]["action"] == "mouse_click"
    assert (program["events"][0].type, program["events"][0].a) == (EV_MOUSE_DOWN, BTN_LEFT)
    assert win._program_binding("瞬狙").gesture == Gesture.RELEASE
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_editor_removes_play_stop_buttons_and_reports_unexpected_save_error():
    win, _, tmp = make_window()
    assert not hasattr(win, "btn_program_play")
    assert not hasattr(win, "btn_program_stop")
    assert not hasattr(win, "btn_script_run")
    assert not hasattr(win, "btn_script_stop")
    win._prepare_program_editor("save_failure", "flow")
    win.program_editor_dialog.show()
    QApplication.processEvents()
    with patch.object(win, "save_macro", side_effect=RuntimeError("disk error")), \
            patch("mxmacro.ui.main_window.QMessageBox.warning") as warning:
        win.btn_program_save.click()
    assert warning.called and "disk error" in warning.call_args.args[2]
    assert win.program_editor_dialog.isVisible()
    win.program_editor_dialog.reject()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_flow_target_choices_follow_action_without_losing_custom_values():
    win, _, tmp = make_window()
    win._set_flow_steps([{"action": "key_press", "target": "Q", "delay_ms": 0}])
    action = win.table_flow.cellWidget(0, 1)
    target = win.table_flow.cellWidget(0, 2)
    assert target.findText("Q") >= 0 and target.findText("左键") == -1
    action.setCurrentIndex(action.findData("mouse_click"))
    assert target.currentText() == "Q"  # preserve for explicit correction
    assert target.findText("左键") >= 0 and target.findText("Q") == -1
    target.setCurrentText("右键")
    assert win._flow_steps_from_table()[0]["target"] == "右键"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_macro_page_removes_duplicate_trigger_rules_view():
    win, _, tmp = make_window()
    assert not hasattr(win, "macro_detail_tabs")
    assert not hasattr(win, "btn_show_advanced_rules")
    assert win.detail_hotkey is not None
    assert win.detail_gesture is not None
    assert win.detail_scope is not None
    assert not hasattr(win, "detail_swallow")
    assert not hasattr(win, "chk_program_swallow")
    assert [win.nav_buttons[i].toolTip() for i in range(4)] == ["首页", "宏编程", "设置", "关于"]
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_program_editor_pauses_running_jobs_and_restores_trigger_state():
    win, eng, tmp = make_window()
    eng.calls.clear()
    assert win._pause_other_programs_for_editor()
    assert not win.trigger.enabled
    operations = {call[0] for call in eng.calls}
    assert {"stop_play", "rapidfire_stop", "release_all"} <= operations
    win._resume_program_triggers_after_editor()
    assert win.trigger.enabled
    assert win.btn_resume.text() == "暂停宏"

    win.trigger.set_enabled(False)
    assert win._pause_other_programs_for_editor()
    win._resume_program_triggers_after_editor()
    assert not win.trigger.enabled
    assert win.btn_resume.text() == "恢复宏"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_script_program_persists_editable_source_and_trigger():
    win, _, tmp = make_window()
    win.create_program("script_one", "script")
    source = "down left\nup left\nsleep 100\n"
    win.edit_program_script.setPlainText(source)
    assert win.save_macro()
    program = win.store.load_program(win.profile.name, "script_one")
    assert program["mode"] == "script"
    assert program["source"] == source
    binding = next(b for b in win.trigger.bindings if b.param == "script_one")
    assert binding.key == -BTN_X1
    assert binding.action == ActionType.RUN_SCRIPT
    assert not binding.swallow
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_script_editor_wraps_and_persists_long_lines_without_truncation():
    win, _, tmp = make_window()
    win._prepare_program_editor("long_script")
    source = "# " + ("long_token_" * 100) + "\nkey z\n"
    win.edit_program_script.setPlainText(source)
    assert win.edit_program_script.lineWrapMode() == QPlainTextEdit.LineWrapMode.WidgetWidth
    assert win.edit_program_script.toPlainText() == source
    assert win.save_macro()
    assert win.store.load_program(win.profile.name, "long_script")["source"] == source
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_script_can_retry_when_profile_write_fails_after_program_was_saved():
    win, _, tmp = make_window()
    win._prepare_program_editor("retry_script")
    source = "key z\n"
    win.edit_program_script.setPlainText(source)
    save_profile = win.store.save
    attempts = 0

    def fail_first_profile_write(profile):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError("profile directory is read-only")
        return save_profile(profile)

    win.store.save = fail_first_profile_write
    with patch("mxmacro.ui.main_window.QMessageBox") as message_box:
        assert not win.save_macro()
    assert message_box.warning.called
    assert win.store.load_program(win.profile.name, "retry_script")["source"] == source
    assert win.current_macro == "retry_script"

    win.store.save = save_profile
    assert win.save_macro()
    assert win.store.load_program(win.profile.name, "retry_script")["source"] == source
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_flow_key_target_list_contains_every_letter():
    win, _, tmp = make_window()
    win._add_flow_step({"action": "key_press", "target": "A", "delay_ms": 0})
    row = win.table_flow.rowCount() - 1
    target_box = win.table_flow.cellWidget(row, 2)
    assert win.table_flow.rowHeight(row) >= 40
    assert all(win.table_flow.cellWidget(row, column).minimumHeight() >= 32
               for column in (1, 2, 3))
    assert all(target_box.findText(letter) >= 0 for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    target_box.setCurrentText("Z")
    assert win._flow_steps_from_table()[row]["target"] == "Z"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_flow_columns_fit_content_and_long_parameter_does_not_resize_dialog():
    win, _, tmp = make_window()
    table = win.table_flow
    header = table.horizontalHeader()
    assert all(
        header.sectionResizeMode(column) == QHeaderView.Interactive
        for column in range(4)
    )
    assert not header.stretchLastSection()

    win._add_flow_step({"action": "move", "target": "10,-5", "delay_ms": 0})
    short_width = table.columnWidth(2)
    other_widths = {column: table.columnWidth(column) for column in (0, 1, 3)}
    dialog_size = win.program_editor_dialog.size()

    long_target = "1234567890" * 150
    win._add_flow_step({"action": "move", "target": long_target, "delay_ms": 0})
    QApplication.processEvents()
    long_box = table.cellWidget(1, 2)
    assert table.columnWidth(2) > short_width
    assert table.columnWidth(2) >= (
        long_box.lineEdit().fontMetrics().horizontalAdvance(long_target) + 52
    )
    assert {column: table.columnWidth(column) for column in (0, 1, 3)} == other_widths
    assert win.program_editor_dialog.size() == dialog_size

    long_box.setCurrentText("10,-5")
    QApplication.processEvents()
    assert table.columnWidth(2) == short_width
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_flow_columns_use_available_space_and_expand_for_text():
    win, _, tmp = make_window()
    win.program_editor_dialog.show()
    QApplication.processEvents()
    table = win.table_flow
    win._set_flow_steps([{"action": "mouse_click", "target": "右键", "delay_ms": 0}])
    QApplication.processEvents()
    assert sum(table.columnWidth(i) for i in range(4)) >= table.viewport().width() - 2
    action = table.cellWidget(0, 1)
    assert table.columnWidth(1) >= max(action.fontMetrics().horizontalAdvance(action.itemText(i))
                                       for i in range(action.count())) + 52
    assert table.columnWidth(3) >= 220
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_process_picker_search_refresh_and_empty_selection():
    dialog = ProcessPickerDialog(process_provider=lambda: ["game.exe", "other.exe"])
    assert not dialog.confirm.isEnabled()
    dialog.search.setText("GAME")
    assert not dialog.list.item(0).isHidden()
    assert dialog.list.item(1).isHidden()
    dialog.list.setCurrentRow(0)
    assert dialog.selected_process() == "game.exe"
    assert dialog.confirm.isEnabled()
    dialog.search.setText("other")
    assert not dialog.confirm.isEnabled()
    dialog.refresh()
    assert dialog.list.count() == 2
    dialog.close()


def test_process_picker_error_is_visible():
    def fail():
        raise OSError("access denied")
    dialog = ProcessPickerDialog(process_provider=fail)
    assert "access denied" in dialog.status.text()
    assert not dialog.confirm.isEnabled()
    dialog.close()


def test_select_process_cancel_and_save_scope():
    win, _, tmp = make_window()
    win.create_program("select_process", "script")
    win.detail_hotkey.set_value(-BTN_X1)
    win.detail_scope.setCurrentIndex(1)
    win.detail_window_process.setText("old.exe")
    win.detail_window_title.setText("Old title")
    with patch("mxmacro.ui.main_window.ProcessPickerDialog") as picker:
        picker.return_value.exec.return_value = QDialog.Rejected
        win._select_program_process()
        assert win.detail_window_process.text() == "old.exe"
        assert win.detail_window_title.text() == "Old title"
        picker.return_value.exec.return_value = QDialog.Accepted
        picker.return_value.selected_process.return_value = "game.exe"
        win._select_program_process()
    assert win.detail_window_process.text() == "game.exe"
    assert win.detail_window_title.text() == ""
    assert win._program_detail_dirty
    assert win._save_program_detail()
    binding = next(b for b in win.trigger.bindings if b.param == "select_process")
    assert (binding.window_process, binding.window_title) == ("game.exe", "")
    win.detail_scope.setCurrentIndex(0)
    assert not win.btn_select_program_window.isEnabled()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_flow_delay_range_is_editable_and_legacy_delay_stays_fixed():
    win, _, tmp = make_window()
    win._add_flow_step({
        "action": "delay", "delay_min_ms": 20, "delay_max_ms": 45,
    })
    row = 0
    delay_min, delay_max = win._flow_delay_boxes(row)
    assert isinstance(delay_min, QSpinBox)
    assert isinstance(delay_max, QSpinBox)
    assert (delay_min.value(), delay_max.value()) == (20, 45)
    assert delay_max.minimum() == 20
    assert delay_min.maximum() == 600000

    delay_min.setValue(60)
    assert delay_max.value() == 60
    delay_max.setValue(80)
    assert delay_max.minimum() == 60
    assert win._flow_steps_from_table()[row]["delay_min_ms"] == 60
    assert win._flow_steps_from_table()[row]["delay_max_ms"] == 80

    win._add_flow_step({"action": "delay", "delay_ms": 100})
    fixed_min, fixed_max = win._flow_delay_boxes(1)
    assert (fixed_min.value(), fixed_max.value()) == (100, 100)
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_flow_delay_controls_fit_rows_and_step_and_scroll():
    win, _, tmp = make_window()
    win.macro_mode_tabs.setCurrentIndex(2)
    win._set_flow_steps([
        {"action": "delay", "delay_min_ms": 2, "delay_max_ms": 4}
        for _ in range(9)
    ])
    win.program_editor_dialog.resize(1000, 600)
    win.program_editor_dialog.show()
    QApplication.processEvents()
    table = win.table_flow
    min_box, max_box = win._flow_delay_boxes(0)
    minimum, maximum = min_box.parentWidget(), max_box.parentWidget()
    assert isinstance(minimum, FlowDelayInput) and isinstance(maximum, FlowDelayInput)
    assert min_box.buttonSymbols() == QAbstractSpinBox.NoButtons
    assert table.rowHeight(0) >= 54
    cell = table.cellWidget(0, 3)
    for widget in (minimum, maximum):
        assert widget.height() >= 40
        assert widget.geometry().top() >= 0
        assert widget.geometry().bottom() < cell.height()
        assert widget.up_button.height() >= 18
        assert widget.down_button.height() >= 18
        assert widget.down_button.geometry().bottom() < widget.height()
    QTest.mouseClick(minimum.up_button, Qt.LeftButton)
    assert min_box.value() == 3
    QTest.mouseClick(maximum.down_button, Qt.LeftButton)
    assert max_box.value() == 3
    QTest.mouseClick(maximum.down_button, Qt.LeftButton)
    assert max_box.value() == 3  # constrained by the minimum
    max_box.setValue(600000)
    assert win._flow_steps_from_table()[0]["delay_max_ms"] == 600000

    # Focusing a partly visible final row scrolls the entire row into view.
    last_min, _ = win._flow_delay_boxes(8)
    last_min.parentWidget().focused.emit()
    QApplication.processEvents()
    rect = table.visualItemRect(table.item(8, 0))
    assert rect.top() >= 0 and rect.bottom() < table.viewport().height()
    for theme in ("light", "dark"):
        style = qss_for(theme)
        assert "QFrame#FlowDelayInput" in style
        assert "QToolButton#FlowStepButton" in style
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_program_detail_saves_press_gesture_enabled_state_and_window_scope():
    win, _, tmp = make_window()
    win.create_program("press_scope", "script")
    win.detail_hotkey.set_value(-BTN_X1)
    win.detail_gesture.setCurrentIndex(win.detail_gesture.findData(Gesture.PRESS))
    win.btn_toggle_program.click()
    win.detail_scope.setCurrentIndex(1)
    win.detail_window_process.setText("game.exe")
    assert win._save_program_detail()

    binding = next(b for b in win.trigger.bindings if b.param == "press_scope")
    assert binding.key == -BTN_X1
    assert binding.gesture.value == "press"
    assert not binding.enabled
    assert binding.window_process == "game.exe"
    assert binding.window_title == ""
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_program_toggle_updates_trigger_list_and_persists_without_losing_edits():
    win, eng, tmp = make_window()
    win.create_program("toggle_flow", "flow")
    win._add_flow_step()
    assert win.save_macro()
    assert isinstance(win.btn_toggle_program, QPushButton)
    assert not hasattr(win, "chk_program_enabled")
    assert not any("启用" in b.text() or "停用" in b.text()
                   for b in win.program_editor_dialog.findChildren(QPushButton))
    assert win.btn_toggle_program.text() == "停用程序"
    assert win.lbl_program_enabled.text() == "已启用"
    assert win.list_macros.currentItem().text().startswith("🟢")

    # An unrelated unsaved scope edit must not be discarded or saved by the toggle.
    win.detail_scope.setCurrentIndex(1)
    win.detail_window_process.setText("game.exe")
    assert win._program_detail_dirty
    win.btn_toggle_program.click()
    assert not win._program_binding("toggle_flow").enabled
    assert win.btn_toggle_program.text() == "启用程序"
    assert win.lbl_program_enabled.text() == "已停用"
    assert win.list_macros.currentItem().text().startswith("🔴")
    assert win.detail_window_process.text() == "game.exe"
    assert win._program_detail_dirty
    stored = win.store.load(win.profile.name)
    assert not next(b for b in stored.bindings if b.get("macro") == "toggle_flow")["enabled"]

    eng.calls.clear()
    win.trigger._handle(MxEvent.from_dict({"type": EV_MOUSE_DOWN, "a": BTN_X1}), now=2.0)
    win.trigger._handle(MxEvent.from_dict({"type": EV_MOUSE_UP, "a": BTN_X1}), now=2.05)
    assert not any(name == "play" for name, _, _ in eng.calls)

    assert win._save_program_detail()
    assert not win._program_binding("toggle_flow").enabled
    # Saving the editor later must not restore a stale enabled state or scope.
    assert win.save_macro()
    assert not win._program_binding("toggle_flow").enabled
    assert win._program_binding("toggle_flow").window_process == "game.exe"
    win.trigger.set_active_window("game.exe", "Game")
    win.btn_toggle_program.click()
    assert win._program_binding("toggle_flow").enabled
    assert win.list_macros.currentItem().text().startswith("🟢")
    win.trigger._handle(MxEvent.from_dict({"type": EV_MOUSE_DOWN, "a": BTN_X1}), now=4.0)
    win.trigger._handle(MxEvent.from_dict({"type": EV_MOUSE_UP, "a": BTN_X1}), now=4.05)
    assert any(name == "play" for name, _, _ in eng.calls)
    win._load_profile_into_ui()
    win.load_macro("toggle_flow")
    assert win._program_binding("toggle_flow").enabled
    assert win.btn_toggle_program.text() == "停用程序"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_editor_preserves_disabled_state_after_changes_and_rename():
    win, _, tmp = make_window()
    win.create_program("disabled_script", "script")
    win.btn_toggle_program.click()
    assert not win._program_binding("disabled_script").enabled
    assert win.list_macros.currentItem().text().startswith("🔴")

    # The editor changes the hotkey and gesture, but cannot re-enable it.
    win.load_macro("disabled_script")
    win.hk_program.set_value(-BTN_RIGHT)
    win._on_program_hotkey_changed(-BTN_RIGHT)
    win.combo_program_gesture.setCurrentIndex(win.combo_program_gesture.findData(Gesture.PRESS))
    win.edit_program_script.setPlainText("click left\n")
    assert win.save_macro()
    binding = win._program_binding("disabled_script")
    assert (binding.key, binding.gesture, binding.enabled) == (-BTN_RIGHT, Gesture.PRESS, False)
    win.load_macro("disabled_script")
    assert not win._program_binding("disabled_script").enabled
    assert win.lbl_program_enabled.text() == "已停用"

    win.edit_macro_name.setText("renamed_disabled")
    assert win.save_macro()
    assert not win._program_binding("renamed_disabled").enabled
    assert win.list_macros.currentItem().text().startswith("🔴")

    # New programs still use the default enabled state, independently of the old one.
    win.create_program("new_enabled", "script")
    assert win._program_binding("new_enabled").enabled
    assert win.list_macros.currentItem().text().startswith("🟢")
    assert not win._program_binding("renamed_disabled").enabled
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_toggle_requires_binding_and_failed_save_rolls_back():
    win, _, tmp = make_window()
    win.create_program("toggle_failure", "flow")
    with patch.object(win.store, "save", side_effect=OSError("disk full")), \
            patch("mxmacro.ui.main_window.QMessageBox.warning") as warning:
        win.btn_toggle_program.click()
        assert warning.called
    assert win._program_binding("toggle_failure").enabled
    assert win.list_macros.currentItem().text().startswith("🟢")
    assert win.btn_toggle_program.text() == "停用程序"
    assert next(b for b in win.profile.bindings if b.get("macro") == "toggle_failure")["enabled"]
    win.detail_hotkey.set_value(0)
    assert win._save_program_detail()
    assert not win.btn_toggle_program.isEnabled()
    assert "绑定热键" in win.lbl_program_enabled.text()
    assert win.list_macros.currentItem().text().startswith("🔴")
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_program_rename_moves_storage_and_trigger():
    win, _, tmp = make_window()
    win.create_program("old_name", "script")
    win.edit_program_script.setPlainText("click left\n")
    assert win.save_macro()

    win.edit_macro_name.setText("new_name")
    assert win.save_macro()
    assert win.store.load_program(win.profile.name, "old_name") is None
    program = win.store.load_program(win.profile.name, "new_name")
    assert program["source"] == "click left\n"
    assert win.store.list_macros(win.profile.name) == ["new_name"]
    binding = next(b for b in win.trigger.bindings if b.param == "new_name")
    assert binding.action == ActionType.RUN_SCRIPT
    assert not any(b.param == "old_name" for b in win.trigger.bindings)
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_record_preview_and_save():
    win, eng, tmp = make_window()
    win.create_program("spray_ak", "record")
    eng._rec = sample_events()
    win._fill_preview()
    win.macro_events = list(win.recorded_events)
    win._fill_editor_table()
    assert win.table_rec.rowCount() == 46

    win.chk_merge.setChecked(True)
    win.save_macro()
    # 压缩：40 条移动里 1px 间隔的会被合并
    assert 0 < len(win.macro_events) < 46
    assert win.list_macros.count() == 1
    stored = win.store.load_program(win.profile.name, "spray_ak")
    assert stored["mode"] == "record"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_program_actions_share_a_row_and_numeric_controls_are_unified():
    win, _, tmp = make_window()
    assert win.btn_toggle_program.parentWidget() is win.btn_edit_selected_program.parentWidget()
    assert not win.program_trigger_group.isAncestorOf(win.btn_toggle_program)
    assert "传递" in win.detail_hotkey.toolTip()
    for spin in (win.spin_yjs_port, win.spin_speed, win.spin_loops, win.spin_delay,
                 win.spin_poll, win.spin_rd_min, win.spin_rd_max):
        control = spin.parentWidget()
        assert isinstance(control, NumericInput)
        assert spin.buttonSymbols() == QAbstractSpinBox.NoButtons
        assert control.minimumHeight() >= 40
    assert win.spin_delay.suffix() == " ms"
    assert win.spin_speed.suffix() == " ×"
    control = win.spin_delay.parentWidget()
    old = win.spin_delay.value()
    QTest.mouseClick(control.up_button, Qt.LeftButton)
    assert win.spin_delay.value() == old + 1
    QTest.mouseClick(control.down_button, Qt.LeftButton)
    assert win.spin_delay.value() == old
    win.spin_rd_min.setValue(10)
    assert win.spin_rd_max.minimum() == 10
    assert not win.spin_rd_max.parentWidget().down_button.isEnabled()
    for mode in ("light", "dark"):
        assert "QFrame#NumericInput" in qss_for(mode)
        assert "QToolButton#NumericStepButton" in qss_for(mode)
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_flow_widget_multiselect_delete_and_group_move():
    win, _, tmp = make_window()
    win.macro_mode_tabs.setCurrentIndex(2)
    win._set_flow_steps([{"action": "key_press", "target": key, "delay_ms": 0}
                         for key in "ABCDE"])
    win.program_editor_dialog.show()
    QApplication.processEvents()
    assert win.table_flow.selectionMode() == QAbstractItemView.ExtendedSelection
    first = win.table_flow.cellWidget(0, 2).lineEdit()
    third = win.table_flow.cellWidget(2, 2).lineEdit()
    QTest.mouseClick(first, Qt.LeftButton)
    QTest.mouseClick(third, Qt.LeftButton, Qt.ControlModifier)
    selected = win._selected_table_rows(win.table_flow)
    assert selected == [0, 2], f"widget clicks selected {selected}, expected [0, 2]"
    QTest.mouseClick(third, Qt.LeftButton, Qt.ControlModifier)
    assert win._selected_table_rows(win.table_flow) == [0]
    QTest.mouseClick(third, Qt.LeftButton, Qt.ControlModifier)
    assert win._selected_table_rows(win.table_flow) == [0, 2]
    win._select_table_rows(win.table_flow, [0])
    QTest.mouseClick(third, Qt.LeftButton, Qt.ShiftModifier)
    assert win._selected_table_rows(win.table_flow) == [0, 1, 2]
    win._select_table_rows(win.table_flow, [0, 2])
    win._delete_flow_step()
    targets = [step["target"] for step in win._flow_steps_from_table()]
    assert targets == ["B", "D", "E"], f"after delete: {targets}"
    selected = win._selected_table_rows(win.table_flow)
    assert selected == [0], f"after delete selected {selected}"
    win._select_table_rows(win.table_flow, [0, 2])
    win._move_flow_step(1)
    targets = [step["target"] for step in win._flow_steps_from_table()]
    assert targets == ["D", "B", "E"], f"after move: {targets}"
    selected = win._selected_table_rows(win.table_flow)
    assert selected == [1, 2], f"after move selected {selected}"
    win.program_editor_dialog.reject()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_timeline_and_window_rules_delete_selected_rows():
    win, eng, tmp = make_window()
    win.macro_events = [MxEvent.from_dict({"type": EV_MOUSE_DOWN, "a": mask, "t_us": t})
                        for mask, t in zip((1, 2, 4, 8), (1000, 2000, 3000, 4000))]
    win._fill_editor_table()
    assert win.table_edit.selectionMode() == QAbstractItemView.ExtendedSelection
    assert win.table_rec.selectionMode() == QAbstractItemView.ExtendedSelection
    win._select_table_rows(win.table_edit, [0, 2])
    win._del_step()
    assert [event.t_us for event in win.macro_events] == [2000, 4000]
    assert [event.t_us for event in win.recorded_events] == [2000, 4000]
    assert len(eng._macro) == 2
    win._select_table_rows(win.table_edit, [0])
    win._move_step(1)
    assert [event.a for event in win.macro_events] == [8, 2]
    assert [event.t_us for event in win.macro_events] == [2000, 4000]

    win.table_win.setRowCount(0)
    for name in ("a.exe", "b.exe", "c.exe", "d.exe"):
        win._add_window_rule()
        win.table_win.item(win.table_win.rowCount() - 1, 0).setText(name)
    win._select_table_rows(win.table_win, [0, 2])
    win._del_window_rule()
    assert [win.table_win.item(i, 0).text() for i in range(win.table_win.rowCount())] == ["b.exe", "d.exe"]
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_batch_delete_programs_confirms_and_cleans_selected_bindings():
    win, _, tmp = make_window()
    for name in ("batch_a", "batch_b", "batch_c"):
        win.create_program(name, "script")
    assert win.list_macros.selectionMode() == QAbstractItemView.ExtendedSelection
    win.list_macros.clearSelection()
    by_name = {str(win.list_macros.item(i).data(Qt.UserRole)): win.list_macros.item(i)
               for i in range(win.list_macros.count())}
    by_name["batch_a"].setSelected(True)
    by_name["batch_c"].setSelected(True)
    with patch("mxmacro.ui.main_window.QMessageBox.question", return_value=QMessageBox.No):
        win._delete_macro()
    assert len(win.store.list_macros(win.profile.name)) == 3
    with patch("mxmacro.ui.main_window.QMessageBox.question", return_value=QMessageBox.Yes) as confirm:
        win._delete_macro()
    assert "batch_a" in confirm.call_args.args[2] and "batch_c" in confirm.call_args.args[2]
    assert win.store.list_macros(win.profile.name) == ["batch_b"]
    assert not any(b.param in ("batch_a", "batch_c") for b in win.trigger.bindings)
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_editor_timeline_edit():
    win, eng, tmp = make_window()
    win.create_program("m1", "record")
    eng._rec = sample_events()
    win._fill_preview()
    win.macro_events = list(win.recorded_events)
    win._fill_editor_table()
    win.save_macro()
    win.load_macro("m1")
    assert win.table_edit.rowCount() == len(win.macro_events)

    spins = win.table_edit.cellWidget(3, 3).findChildren(QDoubleSpinBox)
    spins[0].setValue(250.0)
    assert win._timeline_apply()
    # 第 4 步时间 = 第 3 步时间 + 250ms
    assert win.macro_events[3].t_us - win.macro_events[2].t_us == 250000

    win.table_edit.selectRow(2)
    win.spin_delay.setValue(120)
    win._insert_sleep()
    win._del_step()
    win._compress_events()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_program_trigger_settings_survive_profile_reload():
    win, _, tmp = make_window()
    win.create_program("saved_trigger", "script")
    win.detail_hotkey.set_value(-BTN_X1)
    win.detail_gesture.setCurrentIndex(win.detail_gesture.findData(Gesture.PRESS))
    win.detail_scope.setCurrentIndex(1)
    win.detail_window_process.setText("game.exe")
    assert win._save_program_detail()

    win._load_profile_into_ui()
    win.load_macro("saved_trigger")
    assert win.detail_hotkey.value == -BTN_X1
    assert win.detail_gesture.currentData() == Gesture.PRESS
    assert win.detail_scope.currentData() is True
    assert win.detail_window_process.text() == "game.exe"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_settings_applied():
    win, eng, tmp = make_window()
    win.spin_poll.setValue(8)
    win.sld_mult_x.setValue(1.5)
    win._apply_engine_settings()
    assert win.profile.poll_ms == 8
    assert abs(win.profile.speed_mult_x - 1.5) < 1e-6
    assert win.perf_text.text() == "轮询间隔 8 ms"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_settings_persist_profile_and_global_engine_options():
    win, eng, tmp = make_window()
    win.spin_poll.setValue(9)
    win.sld_mult_x.setValue(1.4)
    win.sld_mult_y.setValue(1.8)
    win.spin_rd_min.setValue(120)
    win.spin_rd_max.setValue(240)
    win.spin_yjs_port.setValue(12)
    win.chk_block_self.setChecked(False)
    win.chk_prio.setChecked(False)
    win.close()

    profile = win.store.load("default")
    settings = win.store.load_settings()
    assert profile.poll_ms == 9
    assert abs(profile.speed_mult_x - 1.4) < 1e-6
    assert abs(profile.speed_mult_y - 1.8) < 1e-6
    assert profile.random_delay_min_us == 120
    assert profile.random_delay_max_us == 240
    assert settings["yjs_port"] == 12
    assert settings["block_injected"] is False
    assert settings["timer_priority"] is False
    assert eng.get_config().yjs_port == 12
    assert eng.get_config().block_injected == 0
    assert eng.get_config().timer_priority == 0
    shutil.rmtree(tmp, ignore_errors=True)


def test_theme_toggle_persists_light_dark_choice():
    win, _, tmp = make_window()
    assert win.theme_mode == "light"
    assert win.log_view._theme == "light"
    assert win.mouse_diagram._theme == "light"
    win._toggle_theme()
    assert win.theme_mode == "dark"
    assert win.log_view._theme == "dark"
    assert win.mouse_diagram._theme == "dark"
    assert win.store.load_settings()["theme"] == "dark"
    win._toggle_theme()
    assert win.theme_mode == "light"
    assert win.log_view._theme == "light"
    assert win.mouse_diagram._theme == "light"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_settings_loads_legacy_string_booleans_and_clamps_port():
    tmp = tempfile.mkdtemp(prefix="mxm_test_")
    paths = Paths(tmp)
    store = ProfileStore(paths)
    store.save_settings({
        "profile": "default", "block_injected": "false",
        "timer_priority": "0", "yjs_port": 500,
    })
    eng = FakeEngine()
    win = MainWindow(eng, store, paths)
    assert not win.chk_block_self.isChecked()
    assert not win.chk_prio.isChecked()
    assert win.spin_yjs_port.value() == 126
    assert eng.get_config().block_injected == 0
    assert eng.get_config().timer_priority == 0
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_performance_metrics_format_us_and_ms_without_poll_placeholder_reset():
    win, eng, tmp = make_window()
    stats = eng.get_stats()
    stats["inject_avg_us"] = 1500
    stats["inject_max_us"] = 750
    eng.get_stats = lambda: stats
    win._refresh_status()
    assert win.perf_inject_avg.text() == "1.50 ms"
    assert win.perf_inject_max.text() == "750.0 µs"
    win.perf_text.setText("轮询间隔 4 ms")
    win._refresh_recording()
    assert win.perf_text.text() == "轮询间隔 4 ms"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_driver_simulation_uses_selected_channel_and_restores_cursor():
    win, eng, tmp = make_window()
    positions = iter([(100, 100), (120, 100), (100, 100)])
    win._cursor_position = lambda: next(positions)
    index = win.combo_channel.findData(CH_SENDINPUT)
    win.combo_channel.setCurrentIndex(index)

    win.btn_test_move.click()
    assert not win.btn_test_move.isEnabled()
    QTest.qWait(400)

    assert ("move_r", (20, 0), {}) in eng.calls
    assert ("move_to", (100, 100), {}) in eng.calls
    assert "驱动测试通过" in win.log_view.toPlainText()
    assert win.btn_test_move.isEnabled()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_driver_simulation_uses_selected_hardware_channel():
    win, eng, tmp = make_window()
    selected_channels = []
    positions = iter([(100, 100), (120, 100), (100, 100)])
    win._cursor_position = lambda: next(positions)
    eng.set_channel = lambda channel: selected_channels.append(channel) or channel
    eng.channel_available = lambda channel: True
    index = win.combo_channel.findData(CH_LOGITECH)
    win.combo_channel.setCurrentIndex(index)

    win.btn_test_move.click()
    QTest.qWait(400)

    assert selected_channels[-1] == CH_LOGITECH
    assert ("move_r", (20, 0), {}) in eng.calls
    assert "罗技驱动" in win.log_view.toPlainText()
    assert "驱动测试通过" in win.log_view.toPlainText()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_driver_simulation_does_not_report_fallback_as_success():
    win, eng, tmp = make_window()
    index = win.combo_channel.findData(CH_LOGITECH)
    win.combo_channel.setCurrentIndex(index)

    win.btn_test_move.click()

    assert not any(name == "move_r" for name, _, _ in eng.calls)
    assert "未移动鼠标" in win.log_view.toPlainText()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_window_rules():
    win, eng, tmp = make_window()
    win._add_window_rule()
    win.table_win.setItem(0, 0, QTableWidgetItem("cs2.exe"))
    win._save_window_rules()
    assert win.profile.window_rules[0]["process"] == "cs2.exe"
    assert win.profile.window_rules[0]["profile"] == "default"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_empty_window_rule_is_ignored_instead_of_matching_every_window():
    win, _, tmp = make_window()
    win._add_window_rule()
    flags = win.table_win.item(0, 3).flags()
    assert flags & Qt.ItemIsUserCheckable
    win._save_window_rules()
    assert win.profile.window_rules == []
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_cancelled_window_rule_edits_are_not_committed_on_profile_switch():
    win, _, tmp = make_window()
    win._add_window_rule()
    win.table_win.item(0, 0).setText("game.exe")
    win.store.save(Profile(name="Other"))
    win._switch_profile("Other")
    assert win.store.load("default").window_rules == []
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_profile_switch():
    win, eng, tmp = make_window()
    from mxmacro.profiles import Profile
    win.store.save(Profile(name="FPS"))
    win._switch_profile("FPS")
    assert win.profile.name == "FPS"
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_log_and_status():
    win, eng, tmp = make_window()
    win.log("hello", 3)
    assert "hello" in win.log_view.toPlainText()
    win._refresh_status()
    assert "引擎" in win.lbl_engine.text()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_log_filter_and_daily_file_output():
    win, _, tmp = make_window()
    win.log("info entry", 1)
    win.log("error entry", 0)
    log_file = os.path.join(win.log_directory, f"mxmacro-{datetime.date.today():%Y-%m-%d}.log")
    with open(log_file, "r", encoding="utf-8") as stream:
        contents = stream.read()
    assert "info entry" in contents and "error entry" in contents

    win.combo_log_level.setCurrentIndex(win.combo_log_level.findData(0))
    visible = win.log_view.toPlainText()
    assert "error entry" in visible and "info entry" not in visible
    win.log_view.clear()
    assert win.log_view.toPlainText() == ""
    with open(log_file, "r", encoding="utf-8") as stream:
        assert stream.read() == ""
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"\n{len(fns)} 项全部通过")


def test_record_timeline_flow_controls_edit_save_reload_and_validate():
    from mxmacro.engine import EV_KEY_DOWN, EV_KEY_UP, FLAG_RANDOM_DELAY
    win, eng, tmp = make_window()
    win.create_program('timeline_flow', 'record')
    original = [MxEvent.from_dict({'type': EV_MOUSE_MOVE, 'flags': FLAG_ABSOLUTE,
                                   'a': 121, 'b': 456, 't_us': 12345}),
                MxEvent.from_dict({'type': EV_MOUSE_DOWN, 'a': BTN_LEFT, 't_us': 54321})]
    win.macro_events = original
    win.recorded_events = list(original)
    win._fill_editor_table()
    assert win.save_macro()
    win.load_macro('timeline_flow')
    assert [e.to_dict() for e in win.macro_events] == [e.to_dict() for e in original]
    assert win.table_edit.cellWidget(0, 1).currentData() == 'absolute_move'
    assert win.table_edit.cellWidget(0, 2).currentText() == '121,456'
    action = win.table_edit.cellWidget(1, 1)
    action.setCurrentIndex(action.findData('key_press'))
    win.table_edit.cellWidget(1, 2).setEditText('Q')
    spins = win.table_edit.cellWidget(1, 3).findChildren(QDoubleSpinBox)
    spins[0].setValue(10)
    spins[1].setValue(30)
    assert win.save_macro()
    win.load_macro('timeline_flow')
    events = win.macro_events
    assert events[0].to_dict() == original[0].to_dict()
    assert (events[1].type, events[1].a, events[1].b, events[1].flags) == (EV_SLEEP, 10000, 30000, FLAG_RANDOM_DELAY)
    assert [(e.type, e.a) for e in events[2:]] == [(EV_KEY_DOWN, ord('Q')), (EV_KEY_UP, ord('Q'))]
    action = win.table_edit.cellWidget(2, 1)
    action.setCurrentIndex(action.findData('key_down'))
    win.table_edit.cellWidget(2, 2).setEditText('左键')
    with patch.object(QMessageBox, 'warning') as warning:
        assert not win.save_macro()
    assert '第 3 步' in warning.call_args.args[2]
    assert win.store.load_program(win.profile.name, 'timeline_flow')['events'][2].a == ord('Q')
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_record_timeline_embedded_controls_support_multiselect():
    win, _, tmp = make_window()
    win.macro_events = [MxEvent.from_dict({'type': EV_MOUSE_DOWN, 'a': 1, 't_us': i * 1000})
                        for i in range(1, 4)]
    win._fill_editor_table()
    win.macro_mode_tabs.setCurrentIndex(1)
    win.record_detail_tabs.setCurrentIndex(1)
    win.program_editor_dialog.show()
    QApplication.processEvents()
    first = win.table_edit.cellWidget(0, 2).lineEdit()
    third = win.table_edit.cellWidget(2, 2).lineEdit()
    QTest.mouseClick(first, Qt.LeftButton)
    QTest.mouseClick(third, Qt.LeftButton, Qt.ControlModifier)
    assert win._selected_table_rows(win.table_edit) == [0, 2]
    win._del_step()
    assert len(win.macro_events) == 1 and win.macro_events[0].t_us == 2000
    win.program_editor_dialog.reject()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_capture_buttons_fit_both_labels_at_large_font_size():
    from PySide6.QtGui import QFont
    win, _, tmp = make_window()
    win.program_editor_dialog.resize(704, 520)
    win.program_editor_dialog.show()
    QApplication.processEvents()
    for box in (win.hk_program, win.detail_hotkey):
        font = QFont(box.btn.font())
        font.setPointSize(20)
        box.btn.setFont(font)
        QApplication.processEvents()
        metrics = box.btn.fontMetrics()
        assert box.btn.minimumWidth() >= max(metrics.horizontalAdvance("捕获"),
                                             metrics.horizontalAdvance("按…")) + 30, f"minimum={box.btn.minimumWidth()}, text={metrics.horizontalAdvance('捕获')}"
        assert box.btn.maximumWidth() > box.btn.minimumWidth(), f"max={box.btn.maximumWidth()} min={box.btn.minimumWidth()}"
        box._start_capture()
        assert box.btn.text() == "按…"
        if box is win.hk_program:
            win.program_editor_dialog.activateWindow()
            box.setFocus()
            QApplication.processEvents()
            QTest.keyClick(box, Qt.Key_A)
        else:
            # The details page is behind the modal editor; test its finish state
            # without sending a key to an obscured, inactive top-level window.
            box._finish(ord("A"), "A")
        assert box.value == ord("A") and box.btn.text() == "捕获", f"value={box.value} text={box.btn.text()}"
    assert win.combo_program_gesture.minimumWidth() >= 88
    assert win.combo_program_gesture.width() >= win.combo_program_gesture.fontMetrics().horizontalAdvance("点击") + 30, f"combo width={win.combo_program_gesture.width()}"
    win.program_editor_dialog.reject()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_filled_navigation_icons_follow_page_and_theme():
    from PySide6.QtGui import QColor
    from mxmacro.ui.theme import palette_for
    win, _, tmp = make_window()
    buttons = win.nav_buttons
    assert [b.accessibleName() for b in buttons] == ["首页", "宏编程", "设置", "关于"]
    assert [b.property("navIcon") for b in buttons] == ["home", "program", "settings", "about"]
    assert all(b.text() == "" and not b.icon().isNull() for b in buttons)

    def opaque_color(button):
        image = button.icon().pixmap(24, 24).toImage()
        for y in range(image.height()):
            for x in range(image.width()):
                color = image.pixelColor(x, y)
                if color.alpha() == 255:
                    return color.name()
        raise AssertionError("icon has no solid pixels")

    assert buttons[0].isChecked()
    assert opaque_color(buttons[0]) == QColor("white").name()
    assert opaque_color(buttons[1]) == QColor(palette_for("light")["TEXT"]).name()
    buttons[2].click()
    assert win.tabs.currentIndex() == 2 and buttons[2].isChecked()
    assert opaque_color(buttons[2]) == QColor("white").name()
    win._toggle_theme()
    assert opaque_color(buttons[2]) == QColor("white").name()
    assert opaque_color(buttons[1]) == QColor(palette_for("dark")["TEXT"]).name()
    win._toggle_theme()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_new_flow_starts_empty_and_existing_flow_is_preserved():
    win, _, tmp = make_window()
    win._prepare_program_editor("existing_flow", "flow")
    assert win.table_flow.rowCount() == 0
    assert not hasattr(win, "flow_summary")
    win._add_flow_step()
    win.table_flow.cellWidget(0, 2).setEditText("右键")
    expected = win._flow_steps_from_table()
    # Switching editing modes must not reset the user's draft.
    win.macro_mode_tabs.setCurrentIndex(0)
    win.macro_mode_tabs.setCurrentIndex(2)
    assert win._flow_steps_from_table() == expected
    assert win.save_macro()
    win._prepare_program_editor("new_flow", "flow")
    assert win.table_flow.rowCount() == 0
    win._restore_program_after_editor_cancel("existing_flow")
    assert win._flow_steps_from_table() == expected
    win._prepare_program_editor("discarded", "flow")
    win._add_flow_step()
    win._restore_program_after_editor_cancel("")
    assert win.table_flow.rowCount() == 0
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_script_hotkey_runs_saved_source_and_repeated_taps():
    win, eng, tmp = make_window()
    win.create_program('hotkey_script', 'script')
    win.edit_program_script.setPlainText('down left\nup left\nkey q\n')
    assert win.save_macro()
    binding = win._program_binding('hotkey_script')
    assert binding.enabled and binding.action == ActionType.RUN_SCRIPT
    eng.calls.clear()
    for i in range(3):
        win.trigger._handle(MxEvent.from_dict({'type': EV_MOUSE_DOWN, 'a': BTN_X1}), now=10 + i * .1)
        win.trigger._handle(MxEvent.from_dict({'type': EV_MOUSE_UP, 'a': BTN_X1}), now=10.04 + i * .1)
        assert win._script_runner is not None
        win._script_runner.join(timeout=3)
        assert not win._script_runner.is_alive()
    assert [c[0] for c in eng.calls if c[0] in ('btn_down', 'btn_up', 'key_press')] == [
        'btn_down', 'btn_up', 'key_press'] * 3
    assert [c[1] for c in eng.calls if c[0] == 'key_press'] == [(ord('Q'), 1)] * 3
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_script_errors_are_not_reported_as_success():
    win, eng, tmp = make_window()
    win.create_program('bad_script', 'script')
    win.edit_program_script.setPlainText('unknown_command 1')
    assert win.save_macro()
    fired = []
    win.trigger.action_fired.connect(lambda kind, desc: fired.append((kind, desc)))
    win.trigger._handle(MxEvent.from_dict({'type': EV_MOUSE_DOWN, 'a': BTN_X1}), now=20.0)
    win.trigger._handle(MxEvent.from_dict({'type': EV_MOUSE_UP, 'a': BTN_X1}), now=20.05)
    win._script_runner.join(timeout=3)
    QApplication.processEvents()
    assert '脚本运行失败' in win.status_text.text()
    win._refresh_status()
    assert '脚本运行失败' in win.status_text.text()
    assert 'unknown_command' in win.status_text.toolTip()
    assert 'unknown_command' in win.log_view.toPlainText()
    # An empty script cannot start and the trigger reports an error instead.
    win.edit_program_script.setPlainText('')
    assert win.save_macro()
    win.trigger._handle(MxEvent.from_dict({'type': EV_MOUSE_DOWN, 'a': BTN_X1}), now=21.0)
    win.trigger._handle(MxEvent.from_dict({'type': EV_MOUSE_UP, 'a': BTN_X1}), now=21.05)
    assert fired[-1][0] == 'error'
    assert '触发失败' in win.status_text.text()
    assert '内容为空' in win.log_view.toPlainText()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_event_filter_tolerates_destroyed_tables():
    from PySide6.QtCore import QEvent
    from shiboken6 import delete
    win, _, tmp = make_window()
    delete(win.table_flow)
    # A surviving viewport can still receive destruction / resize events.
    win.eventFilter(win.table_edit.viewport(), QEvent(QEvent.User))
    delete(win.table_edit)
    assert win.eventFilter(win, QEvent(QEvent.User)) is False
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_osd_repeated_fades_and_interrupted_fade_do_not_warn_or_hide_new_message():
    import warnings
    from mxmacro.osd import Osd
    osd = Osd()
    with warnings.catch_warnings():
        warnings.simplefilter('error', RuntimeWarning)
        osd.show_text('first', duration_ms=10000)
        osd._fade_out()
        osd.show_text('second', duration_ms=10000)
        osd._anim.stop()
        osd._anim.finished.emit()
        assert osd.isVisible() and osd.label.text() == 'second'
        osd._fade_out()
        osd._anim.stop()
        osd._anim.finished.emit()
        assert not osd.isVisible()
        osd.show_text('third', duration_ms=10000)
        osd._fade_out()
    osd.close()


def test_close_stops_running_script_before_engine_cleanup():
    win, eng, tmp = make_window()
    assert win._start_script_source('sleep 10000\nclick left', 'slow')
    runner = win._script_runner
    eng.calls.clear()
    win.close()
    assert not runner.is_alive()
    assert not any(call[0] == 'click' for call in eng.calls)
    assert any(call[0] == 'release_all' for call in eng.calls)
    shutil.rmtree(tmp, ignore_errors=True)
