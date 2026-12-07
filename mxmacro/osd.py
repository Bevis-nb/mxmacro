"""屏上提示（OSD）：切换档案 / 播放宏 / 触发动作时的轻量浮层。

要点：
  * 无边框 + 鼠标穿透 + 不抢焦点（WS_EX_TRANSPARENT | WS_EX_NOACTIVATE）
  * 复用同一个窗口实例，避免反复创建带来的闪烁
  * 默认出现在屏幕右下角，可配置位置
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve, QPoint
from PySide6.QtGui import QColor, QFont, QGuiApplication
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget, QGraphicsOpacityEffect


class Osd(QWidget):
    def __init__(self, parent=None):
        super().__init__(None)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
            Qt.Tool | Qt.WindowTransparentForInput
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel("")
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setStyleSheet(
            "background: rgba(15, 23, 42, 235);"
            "color: #E2E8F0; border: 1px solid #38BDF8;"
            "border-radius: 12px; padding: 14px 22px;"
            "font-size: 15px; font-weight: 700;"
        )
        lay.addWidget(self.label)

        self._effect = QGraphicsOpacityEffect(self.label)
        self.label.setGraphicsEffect(self._effect)
        self._anim = QPropertyAnimation(self._effect, b"opacity", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._fading_out = False
        self._anim.finished.connect(self._on_animation_finished)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)

        self.position = "bottom-right"
        self.duration_ms = 1400

    # ---------------- 显示 ----------------
    def show_text(self, text: str, duration_ms: int | None = None, color: str = "#38BDF8"):
        self.label.setText(text)
        self.label.setStyleSheet(
            "background: rgba(15, 23, 42, 235);"
            f"color: #E2E8F0; border: 1px solid {color};"
            "border-radius: 12px; padding: 14px 22px;"
            "font-size: 15px; font-weight: 700;"
        )
        self.adjustSize()
        self._place()
        self._anim.stop()
        self._fading_out = False
        self._effect.setOpacity(0.0)
        self.show()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._hide_timer.start(duration_ms or self.duration_ms)

    def _place(self):
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        w, h = self.width(), self.height()
        margin = 40
        pos = {
            "top-left": (geo.left() + margin, geo.top() + margin),
            "top-right": (geo.right() - w - margin, geo.top() + margin),
            "bottom-left": (geo.left() + margin, geo.bottom() - h - margin),
            "center": (geo.center().x() - w // 2, geo.center().y() - h // 2),
            "bottom-right": (geo.right() - w - margin, geo.bottom() - h - margin),
        }.get(self.position, (geo.left() + margin, geo.top() + margin))
        self.move(QPoint(*pos))

    def _fade_out(self):
        self._anim.stop()
        self._fading_out = True
        self._anim.setStartValue(self._effect.opacity())
        self._anim.setEndValue(0.0)
        self._anim.start()

    def _on_animation_finished(self):
        if self._fading_out:
            self._fading_out = False
            self.hide()
