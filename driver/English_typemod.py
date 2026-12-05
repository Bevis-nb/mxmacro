import time,os,sys,ctypes
# from ctypes import wintypes
import driver.wintypes  #  如果上面from ctypes import wintypes 找不到,就用这个代替

user32 = ctypes.windll.user32
def find_dll(dll_name):
    # 获取系统的 PATH 环境变量
    paths = os.environ.get("PATH", "").split(os.pathsep)

    # 在每个路径下查找是否有该 DLL
    for path in paths:
        potential_path = os.path.join(path, dll_name)
        if os.path.exists(potential_path):
            return os.path.abspath(potential_path)

    return None

def ClientToScreen(hwnd, x, y) -> tuple:
    point = ctypes.wintypes.POINT()
    point.x = x
    point.y = y
    is_ok: bool = user32.ClientToScreen(hwnd, ctypes.byref(point))
    if not is_ok:
        raise Exception('call ClientToScreen failed')
    return (point.x, point.y)
def Switch_Input_American():
    # 加载 user32.dll 和 kernel32.dll
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

    # 常量定义
    WM_INPUTLANGCHANGEREQUEST = 0x0050
    HWND_BROADCAST = 0xFFFF
    KLF_ACTIVATE = 0x00000001
    KL_INPUTLANGCHANGE = 0x0001  # 触发输入语言更改

    # 英语（美国）的 KLID
    KLID_ENGLISH_US = "00000409"

    # 定义函数原型
    user32.LoadKeyboardLayoutW.argtypes = [wintypes.LPCWSTR, wintypes.UINT]
    user32.LoadKeyboardLayoutW.restype = wintypes.HKL

    user32.ActivateKeyboardLayout.argtypes = [wintypes.HKL, wintypes.UINT]
    user32.ActivateKeyboardLayout.restype = wintypes.HKL

    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL

    kernel32.GetLastError.restype = wintypes.DWORD
    kernel32.GetLastError.argtypes = []

    # 步骤 1: 加载英语（美国）键盘布局
    hkl_english = user32.LoadKeyboardLayoutW(KLID_ENGLISH_US, KLF_ACTIVATE)
    if not hkl_english:
        error_code = kernel32.GetLastError()
        print(f"无法加载英语（美国）输入法，错误代码: {error_code}")
        return
    else:
        print(f"已加载英语（美国）输入法，HKL: {hkl_english:#010x}")

    # 步骤 2: 激活英语（美国）键盘布局
    activated_hkl = user32.ActivateKeyboardLayout(hkl_english, KL_INPUTLANGCHANGE)
    if not activated_hkl:
        error_code = kernel32.GetLastError()
        print(f"无法激活英语（美国）输入法，错误代码: {error_code}")
    else:
        print(f"已激活英语（美国）输入法，HKL: {activated_hkl:#010x}")

    # 步骤 3: 通过消息广播请求切换输入法
    result = user32.PostMessageW(HWND_BROADCAST, WM_INPUTLANGCHANGEREQUEST, 0, hkl_english)
    if not result:
        error_code = kernel32.GetLastError()
        print(f"无法通过消息广播切换到英语（美国）输入法，错误代码: {error_code}")
    else:
        print("已通过消息广播切换到英语（美国）输入法")

    # 可选步骤: 确认当前输入法
    user32.GetKeyboardLayout.restype = wintypes.HKL
    user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
    current_hkl = user32.GetKeyboardLayout(0)
    print(f"当前活动的键盘布局 HKL: {current_hkl:#010x}")

class KMLJ:
    keys = [
        "a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m",
        "n", "o", "p", "q", "r", "s", "t", "u", "v", "w", "x", "y", "z",
        "0", "1", "2", "3", "4", "5", "6", "7", "8", "9"
    ]
    shift_keys = {
        "!": "1",
        "@": "2",
        "#": "3",
        "$": "4",
        "%": "5",
        "^": "6",
        "&": "7",
        "*": "8",
        "(": "9",
        ")": "0"
    }

    vk_key_map = {
        'shift': 0x10,
        'ctrl': 0x11,
        'alt': 0x12,
        ':capslock': 0x14,
        'tab': 0x09,
        'enter': 0x0D,
        'esc': 0x1B,
        'space': 0x20,
        'backspace': 0x08,
    }
    gm = None
    def __init__(self, hwnd=0):
        """
        hwnd : 句柄
        """
        if not sys.maxsize > 2 ** 32:
            raise ValueError('KMLJ不支持32,请使用64位python!!!')
        self.hwnd = hwnd
        device_path = os.path.join(os.path.dirname(__file__),"km_lj.dll")
        if not device_path:
            raise ValueError(f"找不到 {device_path}")
        try:
            if KMLJ.gm is None:
                self.gm = ctypes.CDLL(device_path)
                self.gm.device_close()
                self.gmok = self.gm.device_open() == 1
                if not self.gmok:
                    raise ValueError('未安装ghub或者lgs驱动!!!')
                else:
                    print('初始化成功!')
            else:
                self.gm = KMLJ.gm
        except FileNotFoundError:
            raise ValueError('缺少文件!!!')
        self.init_mouse()
        self.init_keypress()
        self.now_x, self.now_y = self.GetCursorPos()
        self.key_delay = 0.01
        self.mouse_delay = 0.01
        self.all_up()

    def __del__(self):
        self.all_up()

    #抬起左键和右键
    def all_up(self):
        
        for key in self.keys:
            self.KeyUpChar(key)
        self.LeftUp()
        self.RightUp()

    def release(self):
        self.init_mouse()
        self.init_keypress()

    def init_mouse(self):
        self.LeftUp()
        self.RightUp()

    def init_keypress(self):
        for key in self.keys:
            self.KeyUpChar(key)

    # 设置间隔
    def set_delay(self, key_delay=0.01, mouse_delay=0.01):
        self.key_delay = key_delay
        self.mouse_delay = mouse_delay

    # 按下鼠标左键
    def LeftDown(self):
        self.gm.mouse_down(1)

    # 松开鼠标左键
    def LeftUp(self):
        self.gm.mouse_up(1)
    
    # 按下鼠标右键
    def RightDown(self):
        self.gm.mouse_down(3)

    # 松开鼠标右键
    def RightUp(self):
        self.gm.mouse_up(3)

    # 左键点击
    def LeftClick(self):
        self.LeftDown()
        time.sleep(self.mouse_delay)
        self.LeftUp()

    # 右键点击
    def RightClick(self):
        self.RightDown()
        time.sleep(self.mouse_delay)
        self.RightUp()

    # 按键按下
    def KeyDownChar(self, code: str):
        """
        只支持a-z，0-9
        :param 按键字符: 比如"a",或者"b"，单个字符
        :return:
        """
        if code.isupper():
            code = code.lower()
            self.press_capslock(True)
        else:
            self.press_capslock(False)
        if code in self.shift_keys:
            self.press_controller_down("shift")
            self.gm.key_down(self.shift_keys[code])


        self.gm.key_down(code)

    # 按键抬起
    def KeyUpChar(self, code: str):
        """
        只支持a-z，0-9
        :param 按键字符: 比如"a",或者"b"，单个字符
        :return:
        """
        if code.isupper():
            code = code.lower()
        self.gm.key_up(code)
        if code in self.shift_keys:                  # 弹起特殊操控键
            self.press_controller_up("shift")


    def KeyPressChar(self, code: str):
        """
        按下并抬起某个键
        只支持a-z，0-9
        :param 按键字符: 比如"a",或者"b"，单个字符
        :return:
        """
        self.KeyDownChar(code)
        time.sleep(self.key_delay)
        self.KeyUpChar(code)

    # 绝对移动
    def MoveTo(self, x: int, y: int):
        """
        绝对移动
        :param x: 横坐标
        :param y: 纵坐标
        :return:
        """
        self.now_x, self.now_y = self.GetCursorPos()
        if self.hwnd:
            x, y = ClientToScreen(self.hwnd, x, y)
        self.MoveR(x - self.now_x, y - self.now_y)

    def MoveR(self, x: int, y: int):
        """
        相对当前位置进行移动，可以是负数，表示相反方向
        :param x: 横坐标
        :param y: 纵坐标
        :return:
        """
        self.gm.moveR(int(x), int(y), False)
        self.now_x, self.now_y = self.now_x + x, self.now_y + y

    def KeyPressStr(self, key_str: str, delay: float = 0.01):
        """
        :param 字符串: 只支持a-z,0-9
        :param 字符串间隔: 默认0.01秒
        :return:
        """
        for i in key_str:
            self.KeyPressChar(i)
            time.sleep(delay)

    def slide(self, x1: int, y1: int, x2: int, y2: int, delay=1):
        """
        :param x1:横坐标
        :param y1: 纵坐标
        :param x2: 横坐标
        :param y2: 纵坐标
        :param 间隔: 单位秒
        :return:
        """
        self.MoveTo(x1, y1)
        time.sleep(0.01)
        self.LeftDown()
        time.sleep(0.01)
        self.MoveR(x2 - x1, y2 - y1)
        self.LeftUp()
        time.sleep(delay)

    @staticmethod
    def GetCursorPos():
        class POINT(ctypes.Structure):
            _fields_ = [
                ("x", ctypes.c_long),
                ("y", ctypes.c_long)
            ]

        point = POINT()
        user32.GetCursorPos(ctypes.byref(point))
        return point.x, point.y

    # 模拟按下 Caps Lock 键
    def press_capslock(self, open=True):
        if open:
            if not user32.GetKeyState(self.vk_key_map[":capslock"]) & 1:
                self.press_controller_key(":capslock")
        else:
            if user32.GetKeyState(self.vk_key_map[":capslock"]) & 1:
                self.press_controller_key(":capslock")

    def press_controller_key(self, key):
        self.press_controller_down(key)
        time.sleep(self.key_delay)
        self.press_controller_up(key)

    def press_controller_down(self, key):
        if not key in self.vk_key_map:
            raise ValueError("无效的按键")
        user32.keybd_event(self.vk_key_map[key], 0, 0, 0)

    def press_controller_up(self, key):
        if not key in self.vk_key_map:
            raise ValueError("无效的按键")
        # 模拟释放 Caps Lock
        user32.keybd_event(self.vk_key_map[key], 0, 2, 0)


if __name__ == '__main__':
    # Switch_Input_American()
    句柄 = 0  # 表示桌面窗口
    键鼠 = KMLJ(句柄)

    # 测试输入账号,事先把鼠标放到一个可以输入文本的位置在执行脚本
    # 键鼠.按键输出字符串("DaXiong@qq.com") # '.'无法输出,不支持，只支持字母a-z,数字0-9
    键鼠.MoveTo(200,100)
    键鼠.MoveTo(200,300)
