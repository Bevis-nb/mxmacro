"""宏编辑器用到的键名映射与事件格式化。"""
from __future__ import annotations

from .engine import (
    BTN_NAMES, EV_KEY_DOWN, EV_KEY_UP, EV_MOUSE_DOWN, EV_MOUSE_MOVE,
    EV_MOUSE_UP, EV_MOUSE_WHEEL, EV_SLEEP, EVENT_NAMES, FLAG_ABSOLUTE,
)

# ------------------------------------------------------------------ 虚拟键码
LETTER_KEYS = tuple(chr(code) for code in range(ord("A"), ord("Z") + 1))

VK_NAMES: dict[int, str] = {
    0x01: "鼠标左键", 0x02: "鼠标右键", 0x04: "鼠标中键",
    0x05: "鼠标侧键1", 0x06: "鼠标侧键2",
    0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x10: "Shift",
    0x11: "Ctrl", 0x12: "Alt", 0x13: "Pause", 0x14: "CapsLock",
    0x1B: "Esc", 0x20: "Space", 0x21: "PageUp", 0x22: "PageDown",
    0x23: "End", 0x24: "Home", 0x25: "Left", 0x26: "Up", 0x27: "Right",
    0x28: "Down", 0x2C: "PrintScreen", 0x2D: "Insert", 0x2E: "Delete",
    0x5B: "Win", 0x5C: "Win(R)", 0x5D: "Menu",
    0x90: "NumLock", 0x91: "ScrollLock",
    0xA0: "LShift", 0xA1: "RShift", 0xA2: "LCtrl", 0xA3: "RCtrl",
    0xA4: "LAlt", 0xA5: "RAlt",
    0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/",
    0xC0: "`", 0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
}
for _i in range(1, 25):
    VK_NAMES[0x6F + _i] = f"F{_i}"
for _i in range(10):
    VK_NAMES[0x30 + _i] = str(_i)
for _letter in LETTER_KEYS:
    VK_NAMES[ord(_letter)] = _letter
for _i in range(10):
    VK_NAMES[0x60 + _i] = f"小键盘{_i}"
VK_NAMES.update({0x6A: "小键盘*", 0x6B: "小键盘+", 0x6D: "小键盘-",
                 0x6E: "小键盘.", 0x6F: "小键盘/"})

NAME_TO_VK = {v: k for k, v in VK_NAMES.items()}


def vk_name(vk: int) -> str:
    return VK_NAMES.get(vk, f"VK_{vk:02X}")


def name_to_vk(name: str) -> int | None:
    key = name.strip()
    vk = NAME_TO_VK.get(key)
    if vk is not None:
        return vk
    # Accept either case for ASCII letters; their virtual-key codes are the
    # same, and users naturally type lower-case names into scripts and flows.
    if len(key) == 1 and key.isascii() and key.isalpha():
        return ord(key.upper())
    return None


def btn_name(mask: int) -> str:
    if mask in BTN_NAMES:
        return BTN_NAMES[mask]
    parts = [n for b, n in BTN_NAMES.items() if mask & b]
    return "+".join(parts) if parts else f"0x{mask:X}"


# ------------------------------------------------------------------ 事件描述
def describe(ev) -> str:
    """把一条 MxEvent 变成人可读的一行（宏编辑器列表用）"""
    t = ev.type
    if t == EV_MOUSE_MOVE:
        if ev.flags & FLAG_ABSOLUTE:
            return f"鼠标移动到 ({ev.a}, {ev.b})"
        return f"鼠标相对移动 ({ev.a:+d}, {ev.b:+d})"
    if t == EV_MOUSE_DOWN:
        return f"{btn_name(ev.a)} 按下"
    if t == EV_MOUSE_UP:
        return f"{btn_name(ev.a)} 抬起"
    if t == EV_MOUSE_WHEEL:
        direction = "上" if ev.a > 0 else "下"
        return f"滚轮向{direction} {abs(ev.a) // 120 or 1} 格"
    if t == EV_KEY_DOWN:
        return f"{vk_name(ev.a)} 按下"
    if t == EV_KEY_UP:
        return f"{vk_name(ev.a)} 抬起"
    if t == EV_SLEEP:
        return f"延时 {ev.a / 1000:.1f} ms"
    return f"{EVENT_NAMES.get(t, t)} a={ev.a} b={ev.b}"


def is_redundant_move(prev, cur, min_delta=1) -> bool:
    """连续鼠标移动合并用：位移过小可丢弃"""
    if prev is None or cur is None:
        return False
    if prev.type != EV_MOUSE_MOVE or cur.type != EV_MOUSE_MOVE:
        return False
    return abs(cur.a - prev.a) < min_delta and abs(cur.b - prev.b) < min_delta
