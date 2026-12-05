"""测试用的假引擎：接口与 MxEngine 一致，但不碰真实鼠标键盘。

这样 UI / 触发器 / 脚本逻辑可以在没有 Windows 输入权限的环境里跑测试。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mxmacro.engine import BTN_LEFT, CH_SENDINPUT, MxConfig  # noqa: E402,F401


class FakeEngine:
    version = "fake-1.0"
    active_channel = CH_SENDINPUT
    play_state = 0
    play_index = -1

    def __init__(self):
        self._macro = []
        self._rec = []
        self.calls = []
        self._cfg = MxConfig()
        self._cfg.channel = 0
        self._cfg.logitech_dll = b"km_lj.dll"
        self._cfg.yjs_dll = b"msdk64.dll"

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def fn(*a, **k):
            self.calls.append((name, a, k))
            return 0
        return fn

    # ---- 需要真实行为的几个 ----
    def set_logger(self, fn):
        self._logger = fn

    def get_config(self):
        return self._cfg

    def set_config(self, c):
        self._cfg = c

    def set_channel(self, ch):
        return CH_SENDINPUT

    def channel_available(self, ch):
        return ch == CH_SENDINPUT

    def calibrate(self):
        return 0

    def start(self):
        pass

    def stop(self):
        pass

    def hook_start(self):
        return 0

    def hook_stop(self):
        return 0

    def rec_start(self):
        self._rec = []
        return 0

    def rec_stop(self):
        return len(self._rec)

    def rec_count(self):
        return len(self._rec)

    def rec_events(self, limit=None):
        return list(self._rec)

    def macro_set(self, evs):
        self._macro = list(evs)
        return len(evs)

    def macro_count(self):
        return len(self._macro)

    def macro_events(self):
        return list(self._macro)

    def macro_save(self, path):
        with open(path, "wb") as f:
            f.write(b"MXM1")
        return 0

    def macro_load(self, path):
        return 0

    def get_stats(self):
        return {"events_in": 0, "events_dropped": 0, "macro_played": 0,
                "inject_count": 0, "inject_avg_us": 0.0, "inject_max_us": 0.0,
                "timer_jitter_avg_us": 0.0, "timer_jitter_max_us": 0.0,
                "queue_avg_us": 0.0, "channel_active": CH_SENDINPUT,
                "hook_ok": 1, "queue_used": 0, "queue_cap": 8192}

    def poll_event(self):
        return None

    def poll_events(self, n=256):
        return []

    def poll_dropped(self):
        return 0
