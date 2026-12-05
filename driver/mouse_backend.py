
# -*- coding: utf-8 -*-
"""
鼠标驱动后端统一封装

支持两种硬件级鼠标驱动：

1. 罗技鼠标驱动 (G HUB / LGS)  ——  driver/English_typemod.py 中的 KMLJ (km_lj.dll)
2. 易键鼠硬件盒子驱动          ——  driver/mouse.py / driver/keyword.py (msdk64.dll)

两者对外暴露同一套接口，界面里用下拉框切换即可，
SmoothMouse 等调用方无需关心底层用的是哪一家。
"""

import ctypes
import configparser
import os
import threading
from ctypes import c_int, c_void_p


# ===================== 驱动选项 =====================
MOUSE_DRIVER_LOGITECH = "logitech"
MOUSE_DRIVER_YJS = "yijianshu"

# 界面下拉框显示名 -> 内部标识
MOUSE_DRIVER_OPTIONS = {
    "罗技鼠标驱动 (G HUB)": MOUSE_DRIVER_LOGITECH,
    "易键鼠 (msdk)": MOUSE_DRIVER_YJS,
}

MOUSE_DRIVER_LABELS = {v: k for k, v in MOUSE_DRIVER_OPTIONS.items()}

DEFAULT_MOUSE_DRIVER = MOUSE_DRIVER_LOGITECH

# 配置文件名（driver 目录下）
_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "aim_assist_config.ini")


# ===================== 配置读写 =====================
def load_mouse_driver_setting():
    """从 ini 读取上次选择的鼠标驱动，失败时回退到默认值"""
    try:
        cfg = configparser.ConfigParser()
        if os.path.exists(_CONFIG_FILE):
            cfg.read(_CONFIG_FILE, encoding="utf-8")
            if cfg.has_option("settings", "mouse_driver"):
                name = cfg.get("settings", "mouse_driver").strip()
                if name in MOUSE_DRIVER_OPTIONS.values():
                    return name
    except Exception as e:
        print(f"⚠️ 读取鼠标驱动配置失败: {e}")
    return DEFAULT_MOUSE_DRIVER


def save_mouse_driver_setting(driver_name):
    """把选择的鼠标驱动写入 ini，下次启动自动生效"""
    try:
        cfg = configparser.ConfigParser()
        if os.path.exists(_CONFIG_FILE):
            cfg.read(_CONFIG_FILE, encoding="utf-8")
        if not cfg.has_section("settings"):
            cfg.add_section("settings")
        cfg.set("settings", "mouse_driver", driver_name)
        with open(_CONFIG_FILE, "w", encoding="utf-8") as f:
            cfg.write(f)
    except Exception as e:
        print(f"⚠️ 保存鼠标驱动配置失败: {e}")


# ===================== 工具函数 =====================
def _get_cursor_pos():
    """读取系统当前鼠标坐标（与 KMLJ.GetCursorPos 一致）"""
    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    pt = POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


# ===================== 罗技后端 =====================
class LogitechMouseDriver:
    """罗技鼠标驱动（km_lj.dll，KMLJ 封装）"""

    driver_name = MOUSE_DRIVER_LOGITECH
    driver_label = MOUSE_DRIVER_LABELS[MOUSE_DRIVER_LOGITECH]

    def __init__(self, hwnd=0):
        # 延迟导入，避免未安装 LGS/GHUB 时影响另一路驱动
        from driver.English_typemod import KMLJ

        self._km = KMLJ(hwnd)
        self._lock = threading.Lock()

    # ---- 移动 ----
    def MoveR(self, x, y):
        with self._lock:
            self._km.MoveR(int(x), int(y))

    def MoveTo(self, x, y):
        with self._lock:
            self._km.MoveTo(int(x), int(y))

    # ---- 按键 ----
    def LeftDown(self):
        self._km.LeftDown()

    def LeftUp(self):
        self._km.LeftUp()

    def LeftClick(self):
        self._km.LeftClick()

    def RightDown(self):
        self._km.RightDown()

    def RightUp(self):
        self._km.RightUp()

    def RightClick(self):
        self._km.RightClick()

    # ---- 状态 ----
    def GetCursorPos(self):
        return self._km.GetCursorPos()

    def release(self):
        try:
            self._km.all_up()
        except Exception:
            pass

    def close(self):
        self.release()

    # ---- 键盘（与易键鼠后端保持同一套接口）----
    def KeyDownChar(self, code):
        return self._km.KeyDownChar(code)

    def KeyUpChar(self, code):
        return self._km.KeyUpChar(code)

    def KeyPressChar(self, code):
        return self._km.KeyPressChar(code)


# ===================== 易键鼠后端 =====================
class YijianshuMouseDriver:
    """易键鼠硬件盒子驱动（msdk64.dll，driver/mouse.py）"""

    driver_name = MOUSE_DRIVER_YJS
    driver_label = MOUSE_DRIVER_LABELS[MOUSE_DRIVER_YJS]

    def __init__(self, port=1):
        # driver/mouse.py（鼠标）与 driver/common.py（DLL 与句柄）
        import driver.mouse as ms_mouse
        from driver.common import device_dll

        self._mouse = ms_mouse
        self._dll = device_dll
        self._prepare_prototypes()
        self._lock = threading.Lock()

        # M_Open(n)：n 是端口号，插入一个盒子时始终为 1
        self._handle = self._dll.M_Open(c_int(int(port)))
        if not self._handle:
            raise RuntimeError(
                "未检测到易键鼠设备，请检查盒子是否插好 / 驱动是否安装"
            )
        self._closed = False
        self.mouse_delay = 0.01
        self.now_x, self.now_y = self.GetCursorPos()

    def _prepare_prototypes(self):
        d = self._dll
        d.M_Open.argtypes = [c_int]
        d.M_Open.restype = c_void_p
        d.M_Close.argtypes = [c_void_p]
        d.M_Close.restype = c_int

    # ---- 移动 ----
    def MoveR(self, x, y):
        if self._closed:
            return
        with self._lock:
            self._mouse.m_move_r(self._handle, int(x), int(y))
            self.now_x += int(x)
            self.now_y += int(y)

    def MoveTo(self, x, y):
        # msdk 的绝对移动依赖盒子上报坐标，这里用系统坐标算相对位移，最稳
        cur_x, cur_y = self.GetCursorPos()
        self.MoveR(int(x) - cur_x, int(y) - cur_y)

    # ---- 按键 ----
    def LeftDown(self):
        if not self._closed:
            self._mouse.m_left_down(self._handle)

    def LeftUp(self):
        if not self._closed:
            self._mouse.m_left_up(self._handle)

    def LeftClick(self):
        if not self._closed:
            self._mouse.m_left_click(self._handle, 1)

    def RightDown(self):
        if not self._closed:
            self._mouse.m_right_down(self._handle)

    def RightUp(self):
        if not self._closed:
            self._mouse.m_right_up(self._handle)

    def RightClick(self):
        if not self._closed:
            self._mouse.m_right_click(self._handle, 1)

    # ---- 状态 ----
    def GetCursorPos(self):
        return _get_cursor_pos()

    def release(self):
        if self._closed:
            return
        try:
            self._mouse.m_release_all_mouse(self._handle)
        except Exception:
            pass

    def close(self):
        self.release()
        if self._closed:
            return
        self._closed = True
        try:
            self._dll.M_Close(self._handle)
        except Exception:
            pass

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


class YijianshuKeyboard:
    """易键鼠键盘（driver/keyword.py），供需要下发按键时使用"""

    def __init__(self, handle):
        import driver.keyword as ms_key
        self._key = ms_key
        self._handle = handle

    def KeyDown(self, hid_key_code):
        return self._key.m_key_down(self._handle, int(hid_key_code))

    def KeyUp(self, hid_key_code):
        return self._key.m_key_up(self._handle, int(hid_key_code))

    def KeyPress(self, hid_key_code, nbr=1):
        return self._key.m_key_press(self._handle, int(hid_key_code), int(nbr))

    def release_all(self):
        try:
            return self._key.m_release_all_key(self._handle)
        except Exception:
            return None


# ===================== 工厂 =====================
def create_mouse_driver(driver_name=DEFAULT_MOUSE_DRIVER, hwnd=0):
    """按名称创建鼠标驱动实例（失败抛异常，由调用方提示）"""
    if driver_name == MOUSE_DRIVER_YJS:
        return YijianshuMouseDriver()
    return LogitechMouseDriver(hwnd)
