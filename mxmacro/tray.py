"""托盘常驻 + 全局热键（通过引擎的屏蔽表实现"宏键不穿透"）。"""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Qt
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def make_icon(text="M", color="#38BDF8", size=64) -> QIcon:
    """Draw one crisp MX Macro mark at common Windows / Qt icon sizes."""
    icon = QIcon()
    sizes = sorted({16, 20, 24, 32, 40, 48, 64, 128, 256, max(16, int(size))})
    accent = QColor(color)
    for side in sizes:
        pm = QPixmap(side, side)
        pm.fill(QColor(0, 0, 0, 0))
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.Antialiasing)
        gradient = QLinearGradient(0, 0, side, side)
        gradient.setColorAt(0, QColor("#6045D8"))
        gradient.setColorAt(1, QColor("#218BDB"))
        painter.setBrush(gradient)
        painter.setPen(Qt.NoPen)
        inset = max(1, round(side * 0.06))
        painter.drawRoundedRect(
            inset, inset, side - inset * 2, side - inset * 2,
            side * 0.23, side * 0.23,
        )

        font = QFont("Segoe UI")
        font.setPixelSize(max(8, round(side * 0.62)))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(pm.rect().adjusted(0, -round(side * 0.025), 0, 0), Qt.AlignCenter, text)

        dot = max(2, round(side * 0.11))
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        painter.drawEllipse(round(side * 0.69), round(side * 0.15), dot, dot)
        painter.end()
        icon.addPixmap(pm)
    return icon


class TrayController(QObject):
    show_window = Signal()
    toggle_engine = Signal()
    reload_engine = Signal()
    quit_app = Signal()
    profile_selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tray = QSystemTrayIcon(make_icon(), parent)
        self.tray.setToolTip("MX Macro · 鼠标宏引擎")
        self.menu = QMenu()

        self.act_show = QAction("显示主窗口", self.menu)
        self.act_show.triggered.connect(self.show_window.emit)
        self.menu.addAction(self.act_show)

        self.act_toggle = QAction("启用 / 暂停宏", self.menu)
        self.act_toggle.triggered.connect(self.toggle_engine.emit)
        self.menu.addAction(self.act_toggle)

        self.act_reload = QAction("重载引擎", self.menu)
        self.act_reload.triggered.connect(self.reload_engine.emit)
        self.menu.addAction(self.act_reload)

        self.profile_menu = self.menu.addMenu("切换到配置")
        self._profile_actions: list[QAction] = []

        self.menu.addSeparator()
        self.act_quit = QAction("退出", self.menu)
        self.act_quit.triggered.connect(self._quit)
        self.menu.addAction(self.act_quit)

        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._on_activated)

    def show(self):
        self.tray.show()

    def hide(self):
        self.tray.hide()

    def set_status(self, text: str):
        self.tray.setToolTip(f"MX Macro · {text}")

    def set_profiles(self, names: list[str], current: str):
        for a in self._profile_actions:
            self.profile_menu.removeAction(a)
        self._profile_actions.clear()
        for n in names:
            a = QAction(("✔ " if n == current else "   ") + n, self.profile_menu)
            a.triggered.connect(lambda _=False, name=n: self.profile_selected.emit(name))
            self.profile_menu.addAction(a)
            self._profile_actions.append(a)

    def notify(self, title: str, msg: str, ms=2500):
        try:
            self.tray.showMessage(title, msg, make_icon(), ms)
        except Exception:
            pass

    def _quit(self):
        """真正退出前先放开标志，让主窗口的 closeEvent 走正常关闭流程"""
        self.quit_app.emit()

    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.show_window.emit()
