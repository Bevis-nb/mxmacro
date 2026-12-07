"""通用小部件：无边框标题栏、数值标签、日志视图、快捷键捕获框。"""
from __future__ import annotations

import datetime
import math
import os

from PySide6.QtCore import Qt, Signal, QPoint, QSize, QEvent
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPixmap, QMouseEvent, QPen
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QSizeGrip, QVBoxLayout, QWidget,
    QPlainTextEdit, QFrame, QAbstractSpinBox, QSpinBox, QToolButton,
)

from .theme import TITLE_BAR_QSS, palette_for, title_bar_qss_for
from ..engine import BTN_LEFT, BTN_MIDDLE, BTN_RIGHT, BTN_X1, BTN_X2


def navigation_icon(name, color):
    """Draw font-independent filled navigation icons at high DPI."""
    path = QPainterPath()
    path.setFillRule(Qt.OddEvenFill)
    if name == "home":
        path.moveTo(2, 10.5)
        path.lineTo(12, 2)
        path.lineTo(22, 10.5)
        path.lineTo(19.5, 10.5)
        path.lineTo(19.5, 21)
        path.lineTo(4.5, 21)
        path.lineTo(4.5, 10.5)
        path.closeSubpath()
        path.addRoundedRect(10, 14, 4, 7, 0.5, 0.5)
    elif name == "program":
        path.addRoundedRect(3.5, 2.5, 17, 19, 2.5, 2.5)
        for y in (7, 11, 15):
            path.addRoundedRect(7, y, 2, 2, 0.5, 0.5)
            path.addRoundedRect(10.5, y, 6.5, 2, 0.5, 0.5)
    elif name == "settings":
        # Twelve solid teeth around a circular centre, with a cut-out hub.
        for i in range(48):
            angle = 2 * math.pi * i / 48 - math.pi / 2
            radius = 10.5 if i % 4 in (1, 2) else 8.7
            x, y = 12 + radius * math.cos(angle), 12 + radius * math.sin(angle)
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        path.closeSubpath()
        path.addEllipse(8.5, 8.5, 7, 7)
    elif name == "about":
        path.addEllipse(2.5, 2.5, 19, 19)
        path.addEllipse(10.8, 6.5, 2.4, 2.4)
        path.addRoundedRect(10.8, 10.2, 2.4, 7.2, 0.8, 0.8)
    else:
        raise ValueError(f"unknown navigation icon: {name}")
    pixmap = QPixmap(48, 48)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.drawPath(path)
    painter.end()
    return QIcon(pixmap)


class NumericInput(QFrame):
    """Shared spin-box presentation with accessible, roomy step buttons."""
    focused = Signal()

    def __init__(self, spin, label, parent=None, *, frame_name="NumericInput", button_name="NumericStepButton"):
        super().__init__(parent)
        self.setObjectName(frame_name)
        self.setMinimumHeight(40)
        self._button_name = button_name
        layout = QHBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)

        self.spin = spin
        self.spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.spin.setAccessibleName(label)
        self.spin.installEventFilter(self)
        layout.addWidget(self.spin, 1)
        self.setFocusProxy(self.spin)

        steps = QVBoxLayout()
        steps.setContentsMargins(0, 0, 0, 0)
        steps.setSpacing(0)
        self.up_button = self._step_button(Qt.UpArrow, f"增加{label}")
        self.down_button = self._step_button(Qt.DownArrow, f"减少{label}")
        self.up_button.clicked.connect(self.spin.stepUp)
        self.down_button.clicked.connect(self.spin.stepDown)
        self.spin.valueChanged.connect(self.update_step_buttons)
        self.update_step_buttons()
        steps.addWidget(self.up_button, 1)
        steps.addWidget(self.down_button, 1)
        layout.addLayout(steps)

    def _step_button(self, arrow, label):
        button = QToolButton(self)
        button.setObjectName(self._button_name)
        button.setArrowType(arrow)
        button.setProperty("direction", "up" if arrow == Qt.UpArrow else "down")
        button.setAccessibleName(label)
        button.setToolTip(label)
        button.setFixedWidth(28)
        button.setMinimumHeight(18)
        button.setAutoRepeat(True)
        button.setFocusPolicy(Qt.StrongFocus)
        button.installEventFilter(self)
        return button

    def update_step_buttons(self, *_):
        enabled = self.spin.isEnabled()
        self.up_button.setEnabled(enabled and self.spin.value() < self.spin.maximum())
        self.down_button.setEnabled(enabled and self.spin.value() > self.spin.minimum())

    def eventFilter(self, watched, event):
        if event.type() == QEvent.FocusIn:
            self.setProperty("inputFocus", True)
            self.style().unpolish(self)
            self.style().polish(self)
            self.focused.emit()
        elif event.type() == QEvent.FocusOut:
            self.setProperty("inputFocus", False)
            self.style().unpolish(self)
            self.style().polish(self)
        elif watched is self.spin and event.type() == QEvent.EnabledChange:
            self.update_step_buttons()
        return super().eventFilter(watched, event)


class FlowDelayInput(NumericInput):
    def __init__(self, name, label, maximum, parent=None):
        spin = QSpinBox()
        spin.setObjectName(name)
        spin.setRange(0, maximum)
        spin.setMinimumWidth(max(72, spin.fontMetrics().horizontalAdvance(str(maximum)) + 22))
        super().__init__(spin, label, parent, frame_name="FlowDelayInput", button_name="FlowStepButton")


# ============================== 标题栏 =====================================
class TitleBar(QWidget):
    minimize_clicked = Signal()
    maximize_clicked = Signal()
    close_clicked = Signal()
    theme_clicked = Signal()

    def __init__(self, parent, title="MX Macro", subtitle=""):
        super().__init__(parent)
        self.setObjectName("TitleBar")
        self.setFixedHeight(42)
        self.setStyleSheet(TITLE_BAR_QSS)
        self._drag_pos: QPoint | None = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 8, 0)
        lay.setSpacing(8)

        self.logo = QLabel()
        self.logo.setPixmap(self._logo_pixmap())
        self.logo.setFixedSize(22, 22)
        self.logo.setScaledContents(True)
        lay.addWidget(self.logo)

        self.title = QLabel(title)
        self.title.setObjectName("TitleText")
        lay.addWidget(self.title)

        if subtitle:
            self.sub = QLabel(subtitle)
            self.sub.setObjectName("TitleVer")
            self.sub.setContentsMargins(2, 4, 0, 0)
            lay.addWidget(self.sub)

        lay.addStretch(1)

        self.btn_theme = self._win_btn("☾", "ThemeBtn")
        self.btn_theme.setToolTip("切换为深色主题")
        self.btn_theme.clicked.connect(self.theme_clicked.emit)
        self.btn_min = self._win_btn("—", "WinBtn")
        self.btn_max = self._win_btn("□", "WinBtn")
        self.btn_close = self._win_btn("✕", "WinClose")
        self.btn_min.clicked.connect(self.minimize_clicked.emit)
        self.btn_max.clicked.connect(self.maximize_clicked.emit)
        self.btn_close.clicked.connect(self.close_clicked.emit)
        for b in (self.btn_theme, self.btn_min, self.btn_max, self.btn_close):
            lay.addWidget(b)
        self.set_theme("light")

    def _win_btn(self, text, obj):
        b = QPushButton(text)
        b.setObjectName(obj)
        b.setCursor(Qt.PointingHandCursor)
        b.setFixedSize(QSize(34, 26))
        return b

    def set_theme(self, mode):
        dark = str(mode).casefold() == "dark"
        self.setStyleSheet(title_bar_qss_for("dark" if dark else "light"))
        self.btn_theme.setText("☀" if dark else "☾")
        self.btn_theme.setToolTip("切换为浅色主题" if dark else "切换为深色主题")

    @staticmethod
    def _logo_pixmap(size=44) -> QPixmap:
        pm = QPixmap(size, size)
        pm.fill(QColor(0, 0, 0, 0))
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor("#0EA5E9"))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(3, 6, size - 6, size - 14, 7, 7)
        p.setBrush(QColor("#0F172A"))
        p.drawRoundedRect(9, 11, size - 18, 4, 2, 2)
        p.end()
        return pm

    # 拖动窗口
    def mousePressEvent(self, e: QMouseEvent):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPosition().toPoint() - self.window().frameGeometry().topLeft()
            e.accept()

    def mouseMoveEvent(self, e: QMouseEvent):
        if self._drag_pos is not None and e.buttons() & Qt.LeftButton:
            self.window().move(e.globalPosition().toPoint() - self._drag_pos)
            e.accept()

    def mouseReleaseEvent(self, e):
        self._drag_pos = None

    def mouseDoubleClickEvent(self, e):
        self.maximize_clicked.emit()


# ============================== 数值滑条 ===================================
class LabeledSlider(QWidget):
    """一行：标题 + 滑条 + 数值，滑块支持 1/10 缩放（便于 0.1 精度）"""
    valueChanged = Signal(float)

    def __init__(self, title, minimum, maximum, value, scale=1.0,
                 suffix="", decimals=1, parent=None):
        super().__init__(parent)
        self.scale = scale
        self.decimals = decimals
        self.suffix = suffix

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.title = QLabel(title)
        self.title.setMinimumWidth(84)
        self.title.setObjectName("Hint")
        lay.addWidget(self.title)

        from PySide6.QtWidgets import QSlider
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(int(minimum * scale), int(maximum * scale))
        self.slider.setValue(int(value * scale))
        self.slider.valueChanged.connect(self._on_change)
        lay.addWidget(self.slider, 1)

        self.value_label = QLabel(self._fmt(value))
        self.value_label.setObjectName("BigValue")
        self.value_label.setMinimumWidth(58)
        self.value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(self.value_label)

    def _fmt(self, v):
        return f"{v:.{self.decimals}f}{self.suffix}"

    def _on_change(self, raw):
        v = raw / self.scale
        self.value_label.setText(self._fmt(v))
        self.valueChanged.emit(v)

    def value(self):
        return self.slider.value() / self.scale

    def setValue(self, v):
        self.slider.setValue(int(v * self.scale))


# ============================== 日志 =======================================
class LogView(QPlainTextEdit):
    LEVEL_NAMES = {0: "错误", 1: "信息", 2: "警告", 3: "成功"}
    LEVEL_COLORS = {
        "light": {0: "#B42318", 1: "#475467", 2: "#B54708", 3: "#067647"},
        "dark": {0: "#F87171", 1: "#CBD5E1", 2: "#F59E0B", 3: "#34D399"},
    }
    MAX_ENTRIES = 2000

    def __init__(self, parent=None, log_directory=None):
        super().__init__(parent)
        self.setObjectName("LogView")
        self.setReadOnly(True)
        self.setMaximumBlockCount(self.MAX_ENTRIES)
        self._entries: list[tuple[datetime.datetime, int, str]] = []
        self._filter_level: int | None = None
        self._log_directory = ""
        self._theme = "light"
        self._level_colors = self.LEVEL_COLORS[self._theme]
        self._timestamp_color = "#667085"
        self.set_theme(self._theme)
        if log_directory:
            self.set_log_directory(log_directory)

    @property
    def log_directory(self):
        return self._log_directory

    def set_log_directory(self, path):
        raw_path = str(path or "").strip()
        if not raw_path:
            raise ValueError("日志目录不能为空")
        path = os.path.abspath(os.path.expanduser(raw_path))
        os.makedirs(path, exist_ok=True)
        if not os.path.isdir(path):
            raise OSError(f"日志路径不是目录：{path}")
        self._log_directory = path

    def set_theme(self, mode="light"):
        self._theme = "dark" if str(mode).casefold() == "dark" else "light"
        colors = palette_for(self._theme)
        self._level_colors = self.LEVEL_COLORS[self._theme]
        self._timestamp_color = "#94A3B8" if self._theme == "dark" else "#667085"
        self.setStyleSheet(
            "QPlainTextEdit#LogView {"
            f"background:{colors['BG_ALT']}; border:1px solid {colors['BORDER']}; "
            f"border-radius:10px; color:{colors['TEXT']}; padding:8px; "
            "font-family: Consolas, 'Cascadia Mono', monospace; font-size:11px;"
            "}"
        )
        self._rebuild_view()

    def _rebuild_view(self):
        super().clear()
        for entry in self._entries:
            if self._filter_level is None or entry[1] == self._filter_level:
                self._render_entry(*entry)

    def set_filter_level(self, level=None):
        self._filter_level = None if level is None else int(level)
        self._rebuild_view()

    def _current_log_file(self):
        if not self._log_directory:
            return ""
        return os.path.join(self._log_directory, f"mxmacro-{datetime.date.today():%Y-%m-%d}.log")

    def _write_entry(self, timestamp, level, message):
        path = self._current_log_file()
        if not path:
            return
        try:
            timestamp_text = timestamp.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            with open(path, "a", encoding="utf-8") as stream:
                stream.write(
                    f"{timestamp_text} [{self.LEVEL_NAMES.get(level, '信息')}] {message}\n"
                )
        except OSError:
            # Logging must never prevent an input action or destabilize the UI.
            pass

    def _render_entry(self, timestamp, level, message):
        color = self._level_colors.get(level, self._level_colors[1])
        safe = (message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                .replace("\n", "<br>"))
        ts = timestamp.strftime("%H:%M:%S.%f")[:-3]
        self.appendHtml(
            f'<span style="color:{self._timestamp_color}">{ts}</span> '
            f'<span style="color:{color}">{safe}</span>'
        )

    def append_log(self, level: int, msg: str):
        try:
            level = int(level)
        except (TypeError, ValueError, OverflowError):
            level = 1
        message = str(msg)
        timestamp = datetime.datetime.now()
        entry = (timestamp, level, message)
        self._entries.append(entry)
        if len(self._entries) > self.MAX_ENTRIES:
            del self._entries[:len(self._entries) - self.MAX_ENTRIES]
        self._write_entry(timestamp, level, message)
        if self._filter_level is None or self._filter_level == level:
            self._render_entry(*entry)

    def clear(self):
        self._entries.clear()
        super().clear()
        path = self._current_log_file()
        if path:
            try:
                with open(path, "w", encoding="utf-8"):
                    pass
            except OSError:
                pass


# ============================== 键位捕获 ===================================
class HotkeyBox(QWidget):
    """点一下按任意键/鼠标键，把 VK 或鼠标掩码填进来"""
    captured = Signal(int)      # 正数=VK，负数=鼠标掩码

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.display = QLabel("点击后按键…")
        self.display.setObjectName("Badge")
        self.display.setAlignment(Qt.AlignCenter)
        self.display.setMinimumWidth(140)
        lay.addWidget(self.display, 1)
        self.btn = QPushButton("捕获")
        self.btn.setAccessibleName("捕获触发热键")
        self.btn.installEventFilter(self)
        self._update_capture_width()
        lay.addWidget(self.btn)

        self._capturing = False
        self.value = 0
        self.btn.clicked.connect(self._start_capture)

    def _update_capture_width(self):
        # Include both states and the stylesheet's horizontal padding. The
        # font-dependent floor also works with larger system fonts / DPI.
        metrics = self.btn.fontMetrics()
        width = max(72, max(metrics.horizontalAdvance(text) for text in ("捕获", "按…")) + 36)
        if self.btn.minimumWidth() != width:
            self.btn.setMinimumWidth(width)

    def changeEvent(self, event):
        super().changeEvent(event)
        if hasattr(self, "btn") and event.type() in (QEvent.FontChange, QEvent.ApplicationFontChange, QEvent.StyleChange):
            self._update_capture_width()

    def eventFilter(self, watched, event):
        if watched is self.btn and event.type() in (QEvent.FontChange, QEvent.ApplicationFontChange, QEvent.StyleChange):
            self._update_capture_width()
        return super().eventFilter(watched, event)

    def _start_capture(self):
        self._capturing = True
        self.btn.setText("按…")
        self.display.setText("请按键 / 鼠标键")
        self.setFocus(Qt.OtherFocusReason)

    def keyPressEvent(self, e):
        if not self._capturing:
            return super().keyPressEvent(e)
        vk = e.nativeVirtualKey() if hasattr(e, "nativeVirtualKey") else 0
        if not vk:
            vk = e.key()
        self._finish(int(vk), self._vk_text(int(vk)))
        e.accept()

    def mousePressEvent(self, e):
        if not self._capturing:
            return super().mousePressEvent(e)
        from ..engine import BTN_LEFT, BTN_MIDDLE, BTN_RIGHT, BTN_X1, BTN_X2
        from ..keys import btn_name
        mask = {Qt.LeftButton: BTN_LEFT, Qt.RightButton: BTN_RIGHT,
                Qt.MiddleButton: BTN_MIDDLE}.get(e.button(), BTN_LEFT)
        if e.button() == Qt.BackButton:
            mask = BTN_X1
        elif e.button() == Qt.ForwardButton:
            mask = BTN_X2
        self._finish(-mask, btn_name(mask))
        e.accept()

    def _vk_text(self, vk):
        from ..keys import vk_name
        return vk_name(vk)

    def _finish(self, value, text):
        self._capturing = False
        self.value = value
        self.btn.setText("捕获")
        self.display.setText(text)
        self.captured.emit(value)

    def set_value(self, value: int, text: str | None = None):
        self.value = value
        if text is None:
            if value < 0:
                from ..engine import BTN_NAMES
                text = BTN_NAMES.get(-value, f"鼠标 0x{-value:X}")
            else:
                from ..keys import vk_name
                text = vk_name(value)
        self.display.setText(text or "未设置")


# ============================== 状态灯 =====================================
class StatusDot(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(10, 10)
        self._color = "#475569"

    def set_color(self, color):
        self._color = color
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(self._color))
        p.setPen(Qt.NoPen)
        p.drawEllipse(1, 1, 8, 8)


class MouseDiagram(QWidget):
    """Top-view mouse illustration with live physical-button highlighting."""

    BUTTONS = (
        (BTN_LEFT, "左键"), (BTN_RIGHT, "右键"), (BTN_MIDDLE, "中键"),
        (BTN_X1, "侧键1"), (BTN_X2, "侧键2"),
    )
    PALETTES = {
        "light": {
            "canvas": "#F8FAFD", "body": "#E9EFF7", "outline": "#A8B6C9",
            "button": "#D8E2EE", "button_outline": "#9BAAC0", "button_text": "#53647B",
            "active": "#6849DB", "active_ring": "#C9BFFF", "active_text": "#FFFFFF",
            "wheel": "#BBC8D8", "wheel_line": "#687A91", "footer": "#78859A",
        },
        "dark": {
            "canvas": "#182231", "body": "#101B2D", "outline": "#31547D",
            "button": "#17263D", "button_outline": "#29496F", "button_text": "#A9BCD2",
            "active": "#0EA5E9", "active_ring": "#38BDF8", "active_text": "#F8FAFC",
            "wheel": "#2D4361", "wheel_line": "#7088A5", "footer": "#647A94",
        },
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pressed: set[int] = set()
        self._theme = "light"
        self._colors = self.PALETTES[self._theme]
        self.setMinimumSize(260, 350)
        self.setToolTip("亮起区域表示当前物理按下的鼠标按键")

    def set_theme(self, mode="light"):
        self._theme = "dark" if str(mode).casefold() == "dark" else "light"
        self._colors = self.PALETTES[self._theme]
        self.update()

    def set_button_state(self, mask: int, pressed: bool):
        if pressed:
            self._pressed.add(int(mask))
        else:
            self._pressed.discard(int(mask))
        self.update()

    def is_pressed(self, mask: int) -> bool:
        return int(mask) in self._pressed

    def pressed_buttons(self) -> set[int]:
        return set(self._pressed)

    def _paint_button(self, painter, path, mask, label):
        colors = self._colors
        if mask in self._pressed:
            painter.setPen(QPen(QColor(colors["active_ring"]), 5))
            painter.setBrush(QColor(colors["active"]))
            painter.drawPath(path)
            painter.setPen(QPen(QColor(colors["active_ring"]), 1.4))
            painter.setBrush(QColor(colors["active"]))
            painter.drawPath(path)
            text_color = QColor(colors["active_text"])
        else:
            painter.setPen(QPen(QColor(colors["button_outline"]), 1.2))
            painter.setBrush(QColor(colors["button"]))
            painter.drawPath(path)
            text_color = QColor(colors["button_text"])
        painter.setPen(text_color)
        painter.setFont(QFont("Microsoft YaHei UI", 9, QFont.DemiBold))
        painter.drawText(path.boundingRect(), Qt.AlignCenter, label)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        colors = self._colors
        painter.fillRect(self.rect(), QColor(colors["canvas"]))

        sx = max(0.1, min((self.width() - 22) / 300.0, (self.height() - 22) / 430.0))
        painter.translate((self.width() - 300 * sx) / 2, (self.height() - 430 * sx) / 2)
        painter.scale(sx, sx)

        body = QPainterPath()
        body.moveTo(150, 24)
        body.cubicTo(82, 24, 48, 72, 49, 147)
        body.lineTo(57, 296)
        body.cubicTo(60, 350, 98, 378, 150, 382)
        body.cubicTo(202, 378, 240, 350, 243, 296)
        body.lineTo(251, 147)
        body.cubicTo(252, 72, 218, 24, 150, 24)
        body.closeSubpath()
        painter.setPen(QPen(QColor(colors["outline"]), 2.2))
        painter.setBrush(QColor(colors["body"]))
        painter.drawPath(body)

        left = QPainterPath()
        left.moveTo(145, 40)
        left.cubicTo(116, 39, 91, 42, 77, 55)
        left.cubicTo(66, 66, 64, 90, 67, 115)
        left.lineTo(70, 136)
        left.lineTo(145, 136)
        left.closeSubpath()
        right = QPainterPath()
        right.moveTo(155, 40)
        right.cubicTo(184, 39, 209, 42, 223, 55)
        right.cubicTo(234, 66, 236, 90, 233, 115)
        right.lineTo(230, 136)
        right.lineTo(155, 136)
        right.closeSubpath()
        self._paint_button(painter, left, BTN_LEFT, "左键")
        self._paint_button(painter, right, BTN_RIGHT, "右键")

        wheel_region = QPainterPath()
        wheel_region.addRoundedRect(137, 61, 26, 67, 10, 10)
        self._paint_button(painter, wheel_region, BTN_MIDDLE, "")
        wheel_pressed = BTN_MIDDLE in self._pressed
        painter.setPen(QPen(QColor(colors["active_text"] if wheel_pressed else colors["wheel_line"]), 1.5))
        painter.setBrush(QColor(colors["active"] if wheel_pressed else colors["wheel"]))
        painter.drawRoundedRect(143, 69, 14, 43, 6, 6)
        painter.setPen(QPen(QColor(colors["wheel_line"]), 1))
        painter.drawLine(150, 117, 150, 135)
        painter.setPen(QColor(colors["button_text"]))
        painter.setFont(QFont("Microsoft YaHei UI", 8, QFont.DemiBold))
        painter.drawText(116, 155, 68, 18, Qt.AlignCenter, "中键 / 滚轮")

        side1 = QPainterPath()
        side1.addRoundedRect(48, 167, 40, 25, 8, 8)
        side2 = QPainterPath()
        side2.addRoundedRect(50, 201, 40, 25, 8, 8)
        self._paint_button(painter, side1, BTN_X1, "侧键1")
        self._paint_button(painter, side2, BTN_X2, "侧键2")

        painter.setPen(QColor(colors["footer"]))
        painter.setFont(QFont("Microsoft YaHei UI", 9))
        painter.drawText(85, 412, 130, 18, Qt.AlignCenter, "物理按键实时状态")
        painter.end()
