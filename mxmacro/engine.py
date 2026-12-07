"""mxengine 的 ctypes 绑定。

设计原则：
  * 热路径（钩子 / 定时 / 注入）全在 DLL 里，本模块只做参数转发与结构化。
  * 所有结构体与 C 头文件 `native/mxengine.h` 严格对应（见 `#pragma pack(8)`）。
  * 缺少 DLL 或非 Windows 平台时抛出 `EngineUnavailable`，调用方好降级提示。
"""
from __future__ import annotations

import ctypes
import os
import platform
import sys
from ctypes import (
    c_char_p, c_double, c_int, c_int32, c_int64, c_uint32, c_uint64, c_void_p,
    POINTER, Structure, CFUNCTYPE,
)

# ============================== 常量 =======================================
MX_OK = 0
MX_ERR_GENERIC = -1
MX_ERR_PARAM = -2
MX_ERR_STATE = -3
MX_ERR_NOT_FOUND = -4
MX_ERR_DRIVER = -5
MX_ERR_BUSY = -6
MX_ERR_NO_HOOK = -7

ERROR_TEXT = {
    MX_ERR_GENERIC: "引擎内部错误",
    MX_ERR_PARAM: "参数错误",
    MX_ERR_STATE: "引擎状态不正确（未初始化或已在运行）",
    MX_ERR_NOT_FOUND: "文件或设备未找到",
    MX_ERR_DRIVER: "驱动通道不可用",
    MX_ERR_BUSY: "上一次任务尚未结束",
    MX_ERR_NO_HOOK: "安装输入钩子失败（请以管理员身份运行）",
}

CH_AUTO = 0
CH_LOGITECH = 1
CH_YJS = 2
CH_SENDINPUT = 3

CHANNEL_NAMES = {
    CH_AUTO: "自动",
    CH_LOGITECH: "罗技驱动",
    CH_YJS: "易键鼠",
    CH_SENDINPUT: "系统 API",
}

EV_MOUSE_MOVE = 1
EV_MOUSE_DOWN = 2
EV_MOUSE_UP = 3
EV_MOUSE_WHEEL = 4
EV_KEY_DOWN = 5
EV_KEY_UP = 6
EV_SLEEP = 7
EV_TEXT = 8

EVENT_NAMES = {
    EV_MOUSE_MOVE: "鼠标移动",
    EV_MOUSE_DOWN: "鼠标按下",
    EV_MOUSE_UP: "鼠标抬起",
    EV_MOUSE_WHEEL: "滚轮",
    EV_KEY_DOWN: "按键按下",
    EV_KEY_UP: "按键抬起",
    EV_SLEEP: "延时",
}

FLAG_ABSOLUTE = 0x0001
FLAG_RANDOM_DELAY = 0x0002  # EV_SLEEP uses a/b as the random microsecond bounds

# Keep AddDllDirectory handles alive for the process lifetime. Windows removes a
# directory from the DLL search path when its handle is garbage-collected.
_DLL_SEARCH_HANDLES = []

BTN_LEFT = 0x01
BTN_RIGHT = 0x02
BTN_MIDDLE = 0x04
BTN_X1 = 0x08
BTN_X2 = 0x10

BTN_NAMES = {
    BTN_LEFT: "左键",
    BTN_RIGHT: "右键",
    BTN_MIDDLE: "中键",
    BTN_X1: "侧键1",
    BTN_X2: "侧键2",
}


class EngineUnavailable(RuntimeError):
    pass


class EngineError(RuntimeError):
    def __init__(self, code, where=""):
        self.code = code
        self.where = where
        super().__init__(f"{where} 失败：{ERROR_TEXT.get(code, f'错误码 {code}')}")


# ============================== 结构体 =====================================
class MxEvent(Structure):
    _pack_ = 8
    _fields_ = [
        ("type", c_uint32),
        ("flags", c_uint32),
        ("a", c_int32),
        ("b", c_int32),
        ("t_us", c_int64),
        ("reserved", c_uint32),
    ]

    def __repr__(self):
        name = EVENT_NAMES.get(self.type, str(self.type))
        return f"<MxEvent {name} a={self.a} b={self.b} t={self.t_us}us>"

    def to_dict(self):
        return {
            "type": self.type, "flags": self.flags,
            "a": self.a, "b": self.b, "t_us": self.t_us,
        }

    @staticmethod
    def from_dict(d):
        e = MxEvent()
        e.type = int(d.get("type", 0))
        e.flags = int(d.get("flags", 0))
        e.a = int(d.get("a", 0))
        e.b = int(d.get("b", 0))
        e.t_us = int(d.get("t_us", 0))
        e.reserved = 0
        return e


class MxStats(Structure):
    _pack_ = 8
    _fields_ = [
        ("events_in", c_uint64),
        ("events_dropped", c_uint64),
        ("macro_played", c_uint64),
        ("inject_count", c_uint64),
        ("inject_avg_us", c_double),
        ("inject_max_us", c_double),
        ("timer_jitter_avg_us", c_double),
        ("timer_jitter_max_us", c_double),
        ("queue_avg_us", c_double),
        ("channel_active", c_int32),
        ("hook_ok", c_int32),
        ("queue_used", c_uint32),
        ("queue_cap", c_uint32),
    ]

    def to_dict(self):
        return {f: getattr(self, f) for f, _ in self._fields_}


class MxConfig(Structure):
    _pack_ = 8
    _fields_ = [
        ("channel", c_int32),
        ("hook_enabled", c_int32),
        ("block_injected", c_int32),
        ("timer_priority", c_int32),
        ("random_delay_min_us", c_int32),
        ("random_delay_max_us", c_int32),
        ("poll_hz", c_int32),
        ("yjs_port", c_int32),
        ("logitech_dll", ctypes.c_char * 260),
        ("yjs_dll", ctypes.c_char * 260),
    ]


LOGFN = CFUNCTYPE(None, c_int, c_char_p)


# ============================== 主类 =======================================
class MxEngine:
    """DLL 单例封装。线程安全：DLL 内部已处理，Python 侧仅做转发。"""

    def __init__(self, dll_dir: str | None = None, auto_init: bool = True):
        self._dll = self._load(dll_dir)
        self._bind()
        self._log_lines: list[str] = []
        self._log_cb = None
        self._on_log = None
        self._started = False
        if auto_init:
            self.start()

    # ---------- 加载 ----------
    @staticmethod
    def _load(dll_dir: str | None):
        if sys.platform != "win32":
            raise EngineUnavailable("mxengine 仅支持 Windows")
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if dll_dir is None:
            dll_dir = os.path.join(project_root, "native", "prebuilt")
        dll_dir = os.path.abspath(dll_dir)
        driver_dir = os.path.join(project_root, "driver")
        bits = 64 if sys.maxsize > 2 ** 32 else 32
        name = f"mxengine{bits}.dll"
        path = os.path.join(dll_dir, name)
        if not os.path.exists(path):
            raise EngineUnavailable(f"找不到引擎: {path}")

        # C++ 通道会通过 LoadLibraryW 再加载 km_lj.dll / msdk*.dll。
        # 将两个目录都加入 Windows 搜索路径，兼容驱动 DLL 的附属依赖。
        search_dirs = [dll_dir]
        if os.path.isdir(driver_dir):
            search_dirs.append(driver_dir)
        if hasattr(os, "add_dll_directory"):
            for directory in search_dirs:
                try:
                    _DLL_SEARCH_HANDLES.append(os.add_dll_directory(directory))
                except OSError:
                    pass
        old_dirs = os.environ.get("PATH", "").split(os.pathsep)
        norm_old = {os.path.normcase(os.path.abspath(p)) for p in old_dirs if p}
        new_dirs = [p for p in search_dirs if os.path.normcase(p) not in norm_old]
        os.environ["PATH"] = os.pathsep.join(new_dirs + [p for p in old_dirs if p])
        try:
            return ctypes.WinDLL(path)
        except OSError as e:
            raise EngineUnavailable(f"加载 {name} 失败: {e}") from e

    def _bind(self):
        d = self._dll
        sig = {
            "mx_version": (c_char_p, []),
            "mx_init": (c_int, []),
            "mx_shutdown": (c_int, []),
            "mx_is_running": (c_int, []),
            "mx_get_config": (c_int, [POINTER(MxConfig)]),
            "mx_set_config": (c_int, [POINTER(MxConfig)]),
            "mx_set_channel": (c_int, [c_int]),
            "mx_channel_state": (c_int, [c_int]),
            "mx_calibrate": (c_int, []),
            "mx_hook_start": (c_int, []),
            "mx_hook_stop": (c_int, []),
            "mx_hook_clear": (c_int, []),
            "mx_block_key": (c_int, [c_int, c_int]),
            "mx_block_mouse": (c_int, [c_int, c_int]),
            "mx_block_clear": (c_int, []),
            "mx_block_suspend": (c_int, [c_int]),
            "mx_rec_start": (c_int, []),
            "mx_rec_stop": (c_int, []),
            "mx_rec_get_count": (c_int, []),
            "mx_rec_get": (c_int, [c_int, POINTER(MxEvent)]),
            "mx_rec_save": (c_int, [c_char_p, c_int]),
            "mx_rec_load": (c_int, [c_char_p]),
            "mx_macro_load": (c_int, [c_char_p]),
            "mx_macro_set_steps": (c_int, [POINTER(MxEvent), c_int]),
            "mx_macro_count": (c_int, []),
            "mx_macro_get": (c_int, [c_int, POINTER(MxEvent)]),
            "mx_macro_save": (c_int, [c_char_p]),
            "mx_play_start": (c_int, [c_int, c_double]),
            "mx_play_stop": (c_int, []),
            "mx_play_pause": (c_int, [c_int]),
            "mx_play_state": (c_int, []),
            "mx_play_index": (c_int, []),
            "mx_move_r": (c_int, [c_int, c_int]),
            "mx_move_to": (c_int, [c_int, c_int]),
            "mx_btn_down": (c_int, [c_int]),
            "mx_btn_up": (c_int, [c_int]),
            "mx_click": (c_int, [c_int, c_int]),
            "mx_wheel": (c_int, [c_int]),
            "mx_key_down": (c_int, [c_int]),
            "mx_key_up": (c_int, [c_int]),
            "mx_key_press": (c_int, [c_int, c_int]),
            "mx_release_all": (c_int, []),
            "mx_rapidfire_start": (c_int, [c_int, c_int, c_int, c_int]),
            "mx_rapidfire_stop": (c_int, []),
            "mx_set_speed": (c_int, [c_double, c_double]),
            "mx_get_stats": (c_int, [POINTER(MxStats)]),
            "mx_reset_stats": (c_int, []),
            "mx_poll_event": (c_int, [POINTER(MxEvent)]),
            "mx_poll_dropped": (c_int, []),
            "mx_set_log_callback": (c_int, [LOGFN]),
        }
        for name, (res, args) in sig.items():
            fn = getattr(d, name, None)
            if fn is None:
                raise EngineUnavailable(f"DLL 缺少导出函数: {name}")
            fn.restype = res
            fn.argtypes = args

    # ---------- 日志 ----------
    def set_logger(self, fn):
        """fn(level:int, msg:str)"""
        self._on_log = fn

        def _cb(level, msg):
            text = msg.decode("utf-8", "replace") if msg else ""
            self._log_lines.append(text)
            if len(self._log_lines) > 2000:
                del self._log_lines[:500]
            if self._on_log:
                try:
                    self._on_log(level, text)
                except Exception:
                    pass

        self._log_cb = LOGFN(_cb)   # 保持引用，避免被 GC
        self._dll.mx_set_log_callback(self._log_cb)

    # ---------- 检查 ----------
    def _check(self, code, where):
        if code < 0:
            raise EngineError(code, where)
        return code

    # ---------- 生命周期 ----------
    @property
    def version(self):
        return self._dll.mx_version().decode()

    def start(self):
        if self._started:
            return
        self._check(self._dll.mx_init(), "mx_init")
        self._started = True
        try:
            self._configure_bundled_driver_paths()
        except Exception as exc:  # 驱动路径配置失败不应阻止 SendInput 降级使用
            self._log_lines.append(f"[driver] bundled DLL 路径配置失败：{exc}")

    def _configure_bundled_driver_paths(self):
        """把仓库自带的驱动 DLL 绝对路径交给 C++，避免依赖启动工作目录。"""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        driver_dir = os.path.join(root, "driver")
        cfg = self.get_config()
        changed = False
        bundled = (
            ("logitech_dll", "km_lj.dll"),
            ("yjs_dll", f"msdk{64 if sys.maxsize > 2 ** 32 else 32}.dll"),
        )
        for field, filename in bundled:
            path = os.path.join(driver_dir, filename)
            if not os.path.isfile(path):
                continue
            encoded = os.path.abspath(path).encode("utf-8")
            # MxConfig 中是 MAX_PATH 长度的 UTF-8 缓冲区，保留一个 NUL 结尾位。
            if len(encoded) >= 260:
                continue
            if getattr(cfg, field) != encoded:
                setattr(cfg, field, encoded)
                changed = True
        if changed:
            self.set_config(cfg)

    def stop(self):
        if not self._started:
            return
        try:
            self._dll.mx_play_stop()
            self._dll.mx_rapidfire_stop()
            self._dll.mx_shutdown()
        finally:
            self._started = False

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()

    # ---------- 配置 / 通道 ----------
    def get_config(self) -> MxConfig:
        cfg = MxConfig()
        self._check(self._dll.mx_get_config(ctypes.byref(cfg)), "mx_get_config")
        return cfg

    def set_config(self, cfg: MxConfig):
        return self._check(self._dll.mx_set_config(ctypes.byref(cfg)), "mx_set_config")

    def set_channel(self, channel: int) -> int:
        """返回实际生效的通道（自动模式下可能回退）"""
        return self._check(self._dll.mx_set_channel(channel), "mx_set_channel")

    def channel_available(self, channel: int) -> bool:
        return self._dll.mx_channel_state(channel) == 1

    def calibrate(self):
        return self._check(self._dll.mx_calibrate(), "mx_calibrate")

    @property
    def active_channel(self) -> int:
        return self.get_stats().get("channel_active", CH_SENDINPUT)

    # ---------- 钩子 ----------
    def hook_start(self):
        return self._check(self._dll.mx_hook_start(), "mx_hook_start")

    def hook_stop(self):
        return self._check(self._dll.mx_hook_stop(), "mx_hook_stop")

    def hook_clear(self):
        return self._check(self._dll.mx_hook_clear(), "mx_hook_clear")

    # ---------- 屏蔽 ----------
    def block_key(self, vk: int, on=True):
        return self._dll.mx_block_key(int(vk), int(on))

    def block_mouse(self, mask: int, on=True):
        return self._dll.mx_block_mouse(int(mask), int(on))

    def block_clear(self):
        return self._dll.mx_block_clear()

    def block_suspend(self, suspend=True):
        return self._dll.mx_block_suspend(int(suspend))

    # ---------- 录制 ----------
    def rec_start(self):
        return self._check(self._dll.mx_rec_start(), "mx_rec_start")

    def rec_stop(self) -> int:
        return self._dll.mx_rec_stop()

    def rec_count(self) -> int:
        return self._dll.mx_rec_get_count()

    def rec_events(self, limit: int | None = None) -> list[MxEvent]:
        n = self.rec_count()
        if limit:
            n = min(n, limit)
        out = []
        ev = MxEvent()
        for i in range(n):
            if self._dll.mx_rec_get(i, ctypes.byref(ev)):
                out.append(MxEvent.from_dict(ev.to_dict()))
        return out

    def rec_save(self, path: str, trim_gaps=True):
        return self._check(self._dll.mx_rec_save(path.encode("utf-8"), int(trim_gaps)), "mx_rec_save")

    def rec_load(self, path: str) -> int:
        return self._check(self._dll.mx_rec_load(path.encode("utf-8")), "mx_rec_load")

    # ---------- 宏 ----------
    def macro_load(self, path: str) -> int:
        return self._check(self._dll.mx_macro_load(path.encode("utf-8")), "mx_macro_load")

    def macro_set(self, events: list[MxEvent]) -> int:
        n = len(events)
        if n == 0:
            return 0
        arr = (MxEvent * n)(*events)
        return self._check(self._dll.mx_macro_set_steps(arr, n), "mx_macro_set_steps")

    def macro_count(self) -> int:
        return self._dll.mx_macro_count()

    def macro_events(self) -> list[MxEvent]:
        n = self.macro_count()
        out, ev = [], MxEvent()
        for i in range(n):
            if self._dll.mx_macro_get(i, ctypes.byref(ev)):
                out.append(MxEvent.from_dict(ev.to_dict()))
        return out

    def macro_save(self, path: str):
        return self._check(self._dll.mx_macro_save(path.encode("utf-8")), "mx_macro_save")

    # ---------- 播放 ----------
    def play(self, loops=1, speed=1.0):
        return self._check(self._dll.mx_play_start(int(loops), float(speed)), "mx_play_start")

    def stop_play(self):
        return self._check(self._dll.mx_play_stop(), "mx_play_stop")

    def pause(self, paused=True):
        return self._check(self._dll.mx_play_pause(int(paused)), "mx_play_pause")

    @property
    def play_state(self) -> int:
        return self._dll.mx_play_state()

    @property
    def play_index(self) -> int:
        return self._dll.mx_play_index()

    # ---------- 注入 ----------
    def move_r(self, dx, dy):
        return self._check(self._dll.mx_move_r(int(dx), int(dy)), "mx_move_r")

    def move_to(self, x, y):
        return self._check(self._dll.mx_move_to(int(x), int(y)), "mx_move_to")

    def btn_down(self, mask):
        return self._check(self._dll.mx_btn_down(int(mask)), "mx_btn_down")

    def btn_up(self, mask):
        return self._check(self._dll.mx_btn_up(int(mask)), "mx_btn_up")

    def click(self, mask=BTN_LEFT, count=1):
        return self._check(self._dll.mx_click(int(mask), int(count)), "mx_click")

    def wheel(self, delta):
        return self._check(self._dll.mx_wheel(int(delta)), "mx_wheel")

    def key_down(self, vk):
        return self._check(self._dll.mx_key_down(int(vk)), "mx_key_down")

    def key_up(self, vk):
        return self._check(self._dll.mx_key_up(int(vk)), "mx_key_up")

    def key_press(self, vk, count=1):
        return self._check(self._dll.mx_key_press(int(vk), int(count)), "mx_key_press")

    def release_all(self):
        return self._dll.mx_release_all()

    # ---------- 连发 / 速度 ----------
    def rapidfire_start(self, vk=0, btn=0, period_us=50000, jitter_us=0):
        return self._check(
            self._dll.mx_rapidfire_start(int(vk), int(btn), int(period_us), int(jitter_us)),
            "mx_rapidfire_start",
        )

    def rapidfire_stop(self):
        return self._dll.mx_rapidfire_stop()

    def set_speed(self, x_mult=1.0, y_mult=1.0):
        return self._check(self._dll.mx_set_speed(float(x_mult), float(y_mult)), "mx_set_speed")

    # ---------- 统计 / 事件 ----------
    def get_stats(self) -> dict:
        st = MxStats()
        self._check(self._dll.mx_get_stats(ctypes.byref(st)), "mx_get_stats")
        return st.to_dict()

    def reset_stats(self):
        return self._dll.mx_reset_stats()

    def poll_event(self):
        ev = MxEvent()
        if self._dll.mx_poll_event(ctypes.byref(ev)):
            return ev
        return None

    def poll_events(self, max_count=256):
        out = []
        for _ in range(max_count):
            ev = self.poll_event()
            if ev is None:
                break
            out.append(ev)
        return out

    def poll_dropped(self) -> int:
        return self._dll.mx_poll_dropped()
