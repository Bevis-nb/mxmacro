"""通用小部件：无边框标题栏、数值标签、日志视图、快捷键捕获框。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QPoint, QSize
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPixmap, QMouseEvent, QPen
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QSizeGrip, QVBoxLayout, QWidget,
    QPlainTextEdit, QFrame,
)

from .theme import ACCENT, BORDER, TEXT, TEXT_DIM, TITLE_BAR_QSS
from ..engine import BTN_LEFT, BTN_MIDDLE, BTN_RIGHT, BTN_X1, BTN_X2


# ============================== 标题栏 =====================================
class TitleBar(QWidget):
    minimize_clicked = Signal()
    maximize_clicked = Signal()
    close_clicked = Signal()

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

        self.btn_min = self._win_btn("—", "WinBtn")
        self.btn_max = self._win_btn("□", "WinBtn")
        self.btn_close = self._win_btn("✕", "WinClose")
        self.btn_min.clicked.connect(self.minimize_clicked.emit)
        self.btn_max.clicked.connect(self.maximize_clicked.emit)
        self.btn_close.clicked.connect(self.close_clicked.emit)
        for b in (self.btn_min, self.btn_max, self.btn_close):
            lay.addWidget(b)

    def _win_btn(self, text, obj):
        b = QPushButton(text)
        b.setObjectName(obj)
        b.setCursor(Qt.PointingHandCursor)
        b.setFixedSize(QSize(34, 26))
        return b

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
        self.title.setStyleSheet(f"color:{TEXT_DIM}; font-weight:600;")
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
    COLORS = {0: "#F87171", 1: "#94A3B8", 2: "#F59E0B", 3: "#34D399"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMaximumBlockCount(2000)
        self.setStyleSheet(
            "background:#080F1C; border:1px solid #1E3A5F; border-radius:8px;"
            "font-family: Consolas, 'Cascadia Mono', monospace; font-size: 11px;"
            "color:#94A3B8; padding:6px;"
        )

    def append_log(self, level: int, msg: str):
        import datetime
        ts = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        color = self.COLORS.get(level, "#94A3B8")
        safe = (msg.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        self.appendHtml(
            f'<span style="color:#4A5A70">{ts}</span> '
            f'<span style="color:{color}">{safe}</span>'
        )


# ============================== 键位捕获 ===================================
class HotkeyBox(QWidget):
    """点一下按任意键/鼠标键，把 VK 或鼠标掩码填进来"""
    captured = Signal(int)      # 正数=VK，负数=鼠标掩码

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.display = QLabel("点击后按键…")
        self.display.setObjectName("Badge")
        self.display.setAlignment(Qt.AlignCenter)
        self.display.setMinimumWidth(140)
        lay.addWidget(self.display, 1)
        self.btn = QPushButton("捕获")
        self.btn.setFixedWidth(52)
        lay.addWidget(self.btn)

        self._capturing = False
        self.value = 0
        self.btn.clicked.connect(self._start_capture)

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

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pressed: set[int] = set()
        self.setMinimumSize(260, 350)
        self.setToolTip("亮起的区域表示当前物理按下的鼠标按键")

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
        if mask in self._pressed:
            painter.setPen(QPen(QColor("#38BDF8"), 5))
            painter.setBrush(QColor(14, 165, 233, 210))
            painter.drawPath(path)
            painter.setPen(QPen(QColor("#BAE6FD"), 1.4))
            painter.setBrush(QColor("#0EA5E9"))
            painter.drawPath(path)
            text_color = QColor("#F8FAFC")
        else:
            painter.setPen(QPen(QColor("#29496F"), 1.2))
            painter.setBrush(QColor("#17263D"))
            painter.drawPath(path)
            text_color = QColor("#A9BCD2")
        painter.setPen(text_color)
        painter.setFont(QFont("Microsoft YaHei UI", 9, QFont.DemiBold))
        painter.drawText(path.boundingRect(), Qt.AlignCenter, label)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.fillRect(self.rect(), QColor("#0F172A"))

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
        painter.setPen(QPen(QColor("#31547D"), 2.2))
        painter.setBrush(QColor("#101B2D"))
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
        painter.setPen(QPen(QColor("#0B1220" if BTN_MIDDLE in self._pressed else "#7088A5"), 1.5))
        painter.setBrush(QColor("#DBEAFE" if BTN_MIDDLE in self._pressed else "#2D4361"))
        painter.drawRoundedRect(143, 69, 14, 43, 6, 6)
        painter.setPen(QPen(QColor("#7890AA"), 1))
        painter.drawLine(150, 117, 150, 135)
        painter.setPen(QColor("#A9BCD2"))
        painter.setFont(QFont("Microsoft YaHei UI", 8, QFont.DemiBold))
        painter.drawText(116, 155, 68, 18, Qt.AlignCenter, "中键 / 滚轮")

        side1 = QPainterPath()
        side1.addRoundedRect(48, 167, 40, 25, 8, 8)
        side2 = QPainterPath()
        side2.addRoundedRect(50, 201, 40, 25, 8, 8)
        self._paint_button(painter, side1, BTN_X1, "侧键1")
        self._paint_button(painter, side2, BTN_X2, "侧键2")

        painter.setPen(QColor("#647A94"))
        painter.setFont(QFont("Microsoft YaHei UI", 9))
        painter.drawText(85, 412, 130, 18, Qt.AlignCenter, "物理按键实时状态")
        painter.end()
