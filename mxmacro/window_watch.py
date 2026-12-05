"""按前台窗口自动切换配置档案。

用途：不同游戏 / 程序用不同宏组合，切到该窗口即自动生效。
实现：轮询 GetForegroundWindow（默认 500ms，开销可以忽略），
      匹配进程名或窗口标题关键字。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os

from PySide6.QtCore import QObject, QTimer, Signal

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
psapi = ctypes.windll.psapi

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def foreground_info() -> tuple[str, str]:
    """返回 (进程名, 窗口标题)"""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    title = buf.value

    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc_name = ""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if h:
        try:
            size = wt.DWORD(260)
            pbuf = ctypes.create_unicode_buffer(260)
            if kernel32.QueryFullProcessImageNameW(h, 0, pbuf, ctypes.byref(size)):
                proc_name = os.path.basename(pbuf.value)
        finally:
            kernel32.CloseHandle(h)
    return proc_name, title


class WindowWatcher(QObject):
    profile_wanted = Signal(str)      # 建议切换到的档案名
    foreground_changed = Signal(str, str)

    def __init__(self, rules=None, parent=None):
        super().__init__(parent)
        self.rules = rules or []      # list[WindowRule]
        self.enabled = True
        self._last = ("", "")
        self._last_profile = ""
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._poll)

    def start(self):
        if not self._timer.isActive():
            self._timer.start()

    def stop(self):
        self._timer.stop()

    def set_rules(self, rules):
        self.rules = rules or []

    def _poll(self):
        if not self.enabled or not self.rules:
            return
        proc, title = foreground_info()
        if (proc, title) != self._last:
            self._last = (proc, title)
            self.foreground_changed.emit(proc, title)
        for r in self.rules:
            if not getattr(r, "enabled", True) or not r.profile:
                continue
            if r.process and r.process.lower() != proc.lower():
                continue
            if r.title_kw and r.title_kw.lower() not in title.lower():
                continue
            if r.profile != self._last_profile:
                self._last_profile = r.profile
                self.profile_wanted.emit(r.profile)
            return
