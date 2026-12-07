"""应用入口：装配引擎 / 存储 / 主窗口 / 托盘 / 窗口监听 / OSD。"""
from __future__ import annotations

import ctypes
import sys
import traceback

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox

from .engine import EngineUnavailable, MxEngine
from .osd import Osd
from .profiles import Paths, ProfileStore, WindowRule
from .ui.main_window import MainWindow
from .ui.theme import qss_for
from .tray import make_icon
from .window_watch import WindowWatcher, foreground_info


def _set_windows_taskbar_app_id():
    """Keep MX Macro grouped under its own icon instead of python.exe on Windows."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            ctypes.c_wchar_p("Bevis.MXMacro")
        )
    except Exception:
        pass


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> bool:
    """以管理员身份重启自己（全局低级钩子在某些系统上需要管理员）"""
    try:
        params = " ".join(f'"{a}"' for a in sys.argv)
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
        return r > 32
    except Exception:
        return False


class AppContext:
    """把窗口 / 托盘 / OSD / 窗口监听串起来，避免在 MainWindow 里堆全局依赖。"""

    def __init__(self, engine, store, paths):
        self.engine = engine
        self.store = store
        self.paths = paths

        self.win = MainWindow(engine, store, paths)
        self.osd = Osd()
        self.win.osd = self.osd

        from .tray import TrayController
        self.tray = TrayController()
        self.tray.show_window.connect(self._show_window)
        self.tray.toggle_engine.connect(self.win._toggle_pause)
        self.tray.reload_engine.connect(self.win._load_profile_into_ui)
        self.tray.quit_app.connect(self._quit)
        self.tray.profile_selected.connect(self.switch_profile)
        self.tray.show()

        self.watcher = WindowWatcher()
        self.watcher.set_rules([WindowRule.from_dict(r) for r in self.win.profile.window_rules])
        self.win.window_rules_changed.connect(self.watcher.set_rules)
        self.watcher.profile_wanted.connect(self.switch_profile)
        self.watcher.foreground_changed.connect(self._on_foreground)
        self._on_foreground(*foreground_info())
        self.watcher.start()

        # 主窗口切档案时同步托盘菜单 / 窗口规则 / OSD 提示
        self._orig_switch = self.win._switch_profile
        self.win._switch_profile = self._switch_from_ui
        self.win.trigger.set_profile_hook(self.switch_profile)
        self.win.tray = self.tray

        self._sync_all()

    # ---------------- 动作 ----------------
    def _quit(self):
        self.win._really_quit = True
        if not self.win.close():
            self.win._really_quit = False
            return
        QApplication.quit()

    def _show_window(self):
        self.win.showNormal()
        self.win.raise_()
        self.win.activateWindow()

    def _switch_from_ui(self, name: str):
        if name == self.win.profile.name:
            return
        self._orig_switch(name)
        self._sync_all()
        if self.win.chk_osd.isChecked():
            self.osd.show_text(f"配置档案已切换\n{name}", color="#34D399")

    def switch_profile(self, name: str):
        """外部触发（托盘 / 窗口规则）"""
        if not name or name == self.win.profile.name:
            return
        if name not in self.store.list_profiles():
            return
        self._switch_from_ui(name)

    def _on_foreground(self, proc: str, title: str):
        self.win.trigger.set_active_window(proc, title)
        self.tray.set_status(f"{self.win.profile.name} · {proc or '桌面'}")

    def _sync_all(self):
        self.tray.set_profiles(self.store.list_profiles(), self.win.profile.name)
        self.watcher.set_rules([WindowRule.from_dict(r) for r in self.win.profile.window_rules])
        self.tray.set_status(self.win.profile.name)


def main():
    _set_windows_taskbar_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName("MX Macro")
    app.setOrganizationName("MXMacro")
    app.setWindowIcon(make_icon())
    app.setQuitOnLastWindowClosed(False)     # 关窗后留在托盘

    paths = Paths()
    store = ProfileStore(paths)
    saved_settings = store.load_settings()
    theme = saved_settings.get("theme", "light") if isinstance(saved_settings, dict) else "light"
    theme = str(theme).casefold()
    theme = theme if theme in {"light", "dark"} else "light"
    app.setStyleSheet(qss_for(theme))
    app.setFont(QFont("Microsoft YaHei UI", 9))

    # ---------- 引擎 ----------
    try:
        engine = MxEngine()
    except EngineUnavailable as e:
        QMessageBox.critical(
            None, "引擎加载失败",
            f"{e}\n\n请确认 native/prebuilt/mxengine64.dll 存在，"
            "并在 Windows x64 上以管理员身份运行。",
        )
        return 1
    except Exception as e:      # noqa: BLE001
        QMessageBox.critical(None, "引擎初始化异常", f"{e}\n\n{traceback.format_exc()}")
        return 1

    ctx = AppContext(engine, store, paths)
    ctx.win.show()

    if not is_admin():
        QTimer.singleShot(1500, lambda: _admin_hint(ctx))

    code = app.exec()
    try:
        engine.stop()
    except Exception:
        pass
    return code


def _admin_hint(ctx: AppContext):
    st = ctx.engine.get_stats()
    if st.get("hook_ok"):
        return
    r = QMessageBox.question(
        ctx.win, "建议以管理员身份运行",
        "低级输入钩子没有安装成功。\n\n"
        "部分系统 / 安全软件会限制非管理员进程安装全局钩子。\n"
        "是否以管理员身份重启？",
        QMessageBox.Yes | QMessageBox.No,
    )
    if r == QMessageBox.Yes and relaunch_as_admin():
        ctx.win.close()
        QApplication.quit()
