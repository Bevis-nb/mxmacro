"""Macro-program helpers shared by the editor, storage and tests.

The flow editor deliberately compiles to the engine's existing MxEvent format,
so flow macros use the same native playback/channel path as recorded macros.
"""
from __future__ import annotations

import re

from .engine import (
    BTN_LEFT, BTN_MIDDLE, BTN_RIGHT, BTN_X1, BTN_X2,
    EV_KEY_DOWN, EV_KEY_UP, EV_MOUSE_DOWN, EV_MOUSE_MOVE, EV_MOUSE_UP,
    EV_MOUSE_WHEEL, EV_SLEEP, FLAG_RANDOM_DELAY, MxEvent,
)
from .keys import name_to_vk


PROGRAM_MODES = {
    "script": "脚本模式",
    "record": "录制模式",
    "flow": "脚本流程",
}

MAX_FLOW_DELAY_MS = 600_000

DEFAULT_SCRIPT_SOURCE = """# MX Macro 脚本 API 示例
# 左键按下与抬起，然后按住右键 100 毫秒
down left
up left
down right
sleep 100
up right
"""

DEFAULT_FLOW_STEPS = [
    {"action": "mouse_down", "target": "左键", "delay_ms": 0},
    {"action": "mouse_up", "target": "左键", "delay_ms": 0},
    {"action": "mouse_down", "target": "右键", "delay_ms": 0},
    {"action": "delay", "target": "", "delay_ms": 100},
    {"action": "mouse_up", "target": "右键", "delay_ms": 0},
]

FLOW_ACTIONS = [
    ("鼠标按下", "mouse_down"),
    ("鼠标抬起", "mouse_up"),
    ("鼠标点击", "mouse_click"),
    ("键盘按下", "key_down"),
    ("键盘抬起", "key_up"),
    ("键盘点击", "key_press"),
    ("相对移动", "move"),
    ("滚轮", "wheel"),
    ("延迟", "delay"),
]

BUTTON_ALIASES = {
    "left": BTN_LEFT, "l": BTN_LEFT, "左": BTN_LEFT, "左键": BTN_LEFT,
    "鼠标左键": BTN_LEFT, "鼠标左键按钮": BTN_LEFT,
    "right": BTN_RIGHT, "r": BTN_RIGHT, "右": BTN_RIGHT, "右键": BTN_RIGHT,
    "鼠标右键": BTN_RIGHT,
    "middle": BTN_MIDDLE, "mid": BTN_MIDDLE, "m": BTN_MIDDLE,
    "中": BTN_MIDDLE, "中键": BTN_MIDDLE, "鼠标中键": BTN_MIDDLE,
    "x1": BTN_X1, "侧键1": BTN_X1, "鼠标侧键1": BTN_X1,
    "x2": BTN_X2, "侧键2": BTN_X2, "鼠标侧键2": BTN_X2,
}


def _event(event_type: int, a: int = 0, b: int = 0, flags: int = 0) -> MxEvent:
    event = MxEvent()
    event.type = event_type
    event.flags = flags
    event.a = int(a)
    event.b = int(b)
    # Flow steps are ordered operations. Explicit delay rows are EV_SLEEP steps,
    # so ordinary event timestamps stay at zero and cannot double the wait.
    event.t_us = 0
    return event


def _target_button(target: str, row: int) -> int:
    mask = BUTTON_ALIASES.get(target.strip().lower())
    if mask is None:
        raise ValueError(f"第 {row} 步：未知鼠标按键「{target}」")
    return mask


def _target_vk(target: str, row: int) -> int:
    text = target.strip()
    mouse_names = {"左键", "右键", "中键", "侧键1", "侧键2", "鼠标左键", "鼠标右键",
                   "鼠标中键", "鼠标侧键1", "鼠标侧键2", "左", "右", "中", "x1", "x2"}
    if text.casefold() in mouse_names:
        raise ValueError(
            f"第 {row} 步：「{target}」是鼠标按键；请选择鼠标操作，"
            "或将目标改为键盘按键（例如 Q、Left）。"
        )
    aliases = {
        "ctrl": "Ctrl", "control": "Ctrl", "shift": "Shift", "alt": "Alt",
        "esc": "Esc", "escape": "Esc", "enter": "Enter", "space": "Space",
        "tab": "Tab", "backspace": "Backspace", "delete": "Delete",
        "left": "Left", "right": "Right", "up": "Up", "down": "Down",
    }
    vk = name_to_vk(aliases.get(text.lower(), text))
    if vk is None:
        vk = name_to_vk(text.upper())
    if vk is None and len(text) == 1 and text.isascii():
        vk = ord(text.upper())
    if vk is None:
        try:
            vk = int(text, 0)
        except ValueError:
            pass
    if vk is None or not 0 < vk <= 0xFFFF:
        raise ValueError(f"第 {row} 步：未知键盘按键「{target}」")
    return int(vk)


def _pair(target: str, row: int) -> tuple[int, int]:
    parts = [part.strip() for part in re.split(r"[,\s]+", target.strip()) if part.strip()]
    if len(parts) != 2:
        raise ValueError(f"第 {row} 步：移动参数请写成 dx,dy，例如 10,-5")
    try:
        return int(float(parts[0])), int(float(parts[1]))
    except ValueError as exc:
        raise ValueError(f"第 {row} 步：移动参数必须是数字") from exc


def flow_delay_bounds_ms(step: dict, row: int | None = None) -> tuple[int, int]:
    """Read a flow delay range, accepting legacy ``delay_ms`` as fixed delay."""
    legacy = step.get("delay_ms", 0)
    raw_min = step.get("delay_min_ms", legacy)
    raw_max = step.get("delay_max_ms", legacy if "delay_ms" in step else raw_min)
    prefix = f"第 {row} 步：" if row is not None else ""
    try:
        minimum = max(0, int(round(float(raw_min or 0))))
        maximum = max(0, int(round(float(raw_max or 0))))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{prefix}延迟必须是毫秒数字") from exc
    if maximum < minimum:
        raise ValueError(f"{prefix}延迟范围的最大值不能小于最小值")
    if maximum > MAX_FLOW_DELAY_MS:
        raise ValueError(f"{prefix}延迟不能超过 {MAX_FLOW_DELAY_MS} 毫秒")
    return minimum, maximum


def flow_delay_expected_us(step: dict) -> int:
    """Return the midpoint duration for display/statistics, in microseconds."""
    minimum, maximum = flow_delay_bounds_ms(step)
    return (minimum + maximum) * 500


def _sleep_event(minimum_ms: int, maximum_ms: int) -> MxEvent:
    if minimum_ms == maximum_ms:
        return _event(EV_SLEEP, minimum_ms * 1000)
    return _event(
        EV_SLEEP, minimum_ms * 1000, maximum_ms * 1000, FLAG_RANDOM_DELAY
    )


def compile_flow_steps(steps: list[dict]) -> list[MxEvent]:
    """Compile top-to-bottom flow rows into engine events.

    Supported row shape: ``{"action": "mouse_down", "target": "左键",
    "delay_min_ms": 10, "delay_max_ms": 30}``. A delay range on an operation
    inserts a random wait immediately before it; a ``delay`` row is itself a
    random wait. Legacy ``delay_ms`` rows remain fixed delays.
    """
    out: list[MxEvent] = []
    for index, step in enumerate(steps, start=1):
        action = str(step.get("action", "")).strip().lower()
        target = str(step.get("target", "")).strip()
        delay_min_ms, delay_max_ms = flow_delay_bounds_ms(step, index)

        if action in ("delay", "sleep"):
            if delay_max_ms:
                out.append(_sleep_event(delay_min_ms, delay_max_ms))
            continue
        if delay_max_ms:
            out.append(_sleep_event(delay_min_ms, delay_max_ms))

        if action in ("mouse_down", "mouse_up", "mouse_click"):
            mask = _target_button(target, index)
            if action in ("mouse_down", "mouse_click"):
                out.append(_event(EV_MOUSE_DOWN, mask))
            if action in ("mouse_up", "mouse_click"):
                out.append(_event(EV_MOUSE_UP, mask))
        elif action in ("key_down", "key_up", "key_press"):
            vk = _target_vk(target, index)
            if action in ("key_down", "key_press"):
                out.append(_event(EV_KEY_DOWN, vk))
            if action in ("key_up", "key_press"):
                out.append(_event(EV_KEY_UP, vk))
        elif action == "move":
            dx, dy = _pair(target, index)
            out.append(_event(EV_MOUSE_MOVE, dx, dy))
        elif action == "wheel":
            try:
                amount = int(float(target))
            except ValueError as exc:
                raise ValueError(f"第 {index} 步：滚轮参数必须是整数") from exc
            out.append(_event(EV_MOUSE_WHEEL, amount))
        else:
            raise ValueError(f"第 {index} 步：不支持的操作「{action or '空'}」")
    return out
