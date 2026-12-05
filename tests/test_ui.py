"""界面层测试：真正构建主窗口并走一遍录制→保存→编辑→绑定→设置流程。"""
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from mxmacro.engine import (BTN_LEFT, CH_LOGITECH, CH_SENDINPUT, EV_MOUSE_DOWN,  # noqa: E402
                            EV_MOUSE_MOVE, EV_MOUSE_UP, FLAG_ABSOLUTE, MxEvent)
from mxmacro.profiles import Paths, ProfileStore  # noqa: E402
from mxmacro.ui.main_window import MainWindow  # noqa: E402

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
    assert win.tabs.count() == 7
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_record_preview_and_save():
    win, eng, tmp = make_window()
    eng._rec = sample_events()
    win._fill_preview()
    assert win.table_rec.rowCount() == 46

    win.edit_macro_name.setText("spray_ak")
    win.save_macro()
    # 压缩：40 条移动里 1px 间隔的会被合并
    assert 0 < len(win.macro_events) < 46
    assert win.list_macros.count() == 1
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_editor_timeline_edit():
    win, eng, tmp = make_window()
    eng._rec = sample_events()
    win.edit_macro_name.setText("m1")
    win.save_macro()
    win.load_macro("m1")
    assert win.table_edit.rowCount() == len(win.macro_events)

    it = win.table_edit.item(3, 1)
    it.setText("250.0")
    # 第 4 步时间 = 第 3 步时间 + 250ms
    assert win.macro_events[3].t_us - win.macro_events[2].t_us == 250000

    win.table_edit.selectRow(2)
    win.spin_delay.setValue(120)
    win._insert_sleep()
    win._del_step()
    win._compress_events()
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_binding_save_and_reload():
    win, eng, tmp = make_window()
    win._new_binding()
    win.hk_box.set_value(0x05)
    win._apply_binding()
    assert len(win.trigger.bindings) == 1
    assert win.trigger.bindings[0].key == 0x05

    win.store.save(win.profile)
    again = win.store.load(win.profile.name)
    assert len(again.bindings) == 1
    win.close()
    shutil.rmtree(tmp, ignore_errors=True)


def test_settings_applied():
    win, eng, tmp = make_window()
    win.spin_poll.setValue(8)
    win.sld_mult_x.setValue(1.5)
    win._apply_engine_settings()
    assert win.profile.poll_ms == 8
    assert abs(win.profile.speed_mult_x - 1.5) < 1e-6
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
    win.table_win.setItem(0, 0, __import__("PySide6.QtWidgets", fromlist=["QTableWidgetItem"])
                          .QTableWidgetItem("cs2.exe"))
    win._save_window_rules()
    assert win.profile.window_rules[0]["process"] == "cs2.exe"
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


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"\n{len(fns)} 项全部通过")
