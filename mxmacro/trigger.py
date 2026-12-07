"""宏触发器：把物理按键 / 侧键 / 窗口状态映射到宏动作。

工作方式
--------
引擎的键盘/鼠标钩子已经把所有物理事件推进 `mx_poll_event` 队列，
这里用一个 QTimer（默认 4ms）批量排空队列，做状态机判定：

  * 单击 / 双击 / 长按      （按下-抬起的时间差）
  * 按住持续触发（turbo）   （按住期间按 period_ms 反复播放）
  * 切换式（toggle）        （按一次开、再按一次关）
  * 双击-长按、三连击       （进阶组合）

每个动作可绑定：播放某个宏 / 切换配置文件 / 启动连发 / 发送组合键 /
开关总开关 / 运行脚本函数。全部在 Python 侧判定，热路径仍是 C++ 钩子，
延迟 = 钩子(≈0.1ms) + 轮询周期(默认 4ms)，可调到 1ms。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum

from PySide6.QtCore import QObject, QTimer, Qt, Signal

from .engine import (
    BTN_LEFT, BTN_RIGHT, BTN_MIDDLE, BTN_X1, BTN_X2,
    EV_KEY_DOWN, EV_KEY_UP, EV_MOUSE_DOWN, EV_MOUSE_UP,
)


class Gesture(str, Enum):
    TAP = "tap"                # 点击（按下后松开）
    PRESS = "press"            # 按下瞬间
    RELEASE = "key_release"    # 松开瞬间
    DOUBLE_TAP = "double"      # 双击
    TRIPLE_TAP = "triple"      # 三连击
    HOLD = "hold"              # 长按（超过 hold_ms 才算）
    HOLD_START = "hold_start"  # 刚开始按住
    HOLD_RELEASE = "release"   # 长按后松开
    TURBO = "turbo"            # 按住期间循环
    TOGGLE_ON = "toggle_on"
    TOGGLE_OFF = "toggle_off"


class ActionType(str, Enum):
    PLAY_MACRO = "play_macro"       # 播放宏（loop 次）
    TOGGLE_MACRO = "toggle_macro"   # 开关式播放（无限循环）
    RAPID_FIRE = "rapid_fire"       # 连发
    SEND_KEYS = "send_keys"         # 发送组合键，如 "ctrl+shift+a"
    SWITCH_PROFILE = "switch_profile"
    ENGINE_TOGGLE = "engine_toggle" # 总开关
    RUN_SCRIPT = "run_script"       # 调用脚本函数
    TELL_USER = "tell_user"         # 仅提示


# 触发器可绑定的"按键"标识：键盘用 VK，鼠标用负数的位掩码表示
MOUSE_BINDINGS = {
    "鼠标左键": -BTN_LEFT,
    "鼠标右键": -BTN_RIGHT,
    "鼠标中键": -BTN_MIDDLE,
    "鼠标侧键1": -BTN_X1,
    "鼠标侧键2": -BTN_X2,
}


def is_mouse_binding(key: int) -> bool:
    return key < 0


def as_gesture(v) -> "Gesture":
    if isinstance(v, Gesture):
        return v
    try:
        return Gesture(str(v))
    except ValueError:
        return Gesture.TAP


def as_action(v) -> "ActionType":
    if isinstance(v, ActionType):
        return v
    try:
        return ActionType(str(v))
    except ValueError:
        return ActionType.PLAY_MACRO


@dataclass
class Binding:
    """一条触发规则"""
    key: int                       # VK 或负数鼠标掩码
    gesture: Gesture = Gesture.TAP
    action: ActionType = ActionType.PLAY_MACRO
    macro: str = ""                # 宏文件名（不含扩展名）
    loops: int = 1
    speed: float = 1.0
    param: str = ""                # send_keys 的按键串 / 配置文件名 / 脚本函数名
    swallow: bool = False          # 旧配置兼容字段；物理按键始终透传
    hold_ms: int = 350             # 长按判定阈值
    turbo_ms: int = 40             # 按住循环间隔
    enabled: bool = True
    window_process: str = ""       # 仅在该进程前台时生效；空值表示不限
    window_title: str = ""         # 标题关键字，可选

    def __post_init__(self):
        # PySide 的 combo.currentData() 可能返回普通 str，这里统一归一化
        self.gesture = as_gesture(self.gesture)
        self.action = as_action(self.action)
        self.key = int(self.key)
        # `swallow` remains in the saved schema for backward compatibility,
        # but original physical input is no longer blocked by program rules.
        self.swallow = False

    def to_dict(self):
        return {
            "key": self.key, "gesture": as_gesture(self.gesture).value,
            "action": as_action(self.action).value, "macro": self.macro,
            "loops": self.loops, "speed": self.speed, "param": self.param,
            "swallow": self.swallow, "hold_ms": self.hold_ms,
            "turbo_ms": self.turbo_ms, "enabled": self.enabled,
            "window_process": self.window_process, "window_title": self.window_title,
        }

    @staticmethod
    def from_dict(d) -> "Binding":
        return Binding(
            key=int(d.get("key", 0)),
            gesture=as_gesture(d.get("gesture", "tap")),
            action=as_action(d.get("action", "play_macro")),
            macro=d.get("macro", ""),
            loops=int(d.get("loops", 1)),
            speed=float(d.get("speed", 1.0)),
            param=d.get("param", ""),
            swallow=bool(d.get("swallow", False)),
            hold_ms=int(d.get("hold_ms", 350)),
            turbo_ms=int(d.get("turbo_ms", 40)),
            enabled=bool(d.get("enabled", True)),
            window_process=str(d.get("window_process", "") or ""),
            window_title=str(d.get("window_title", "") or ""),
        )


@dataclass
class _KeyState:
    down_at: float = 0.0
    last_tap_at: float = 0.0
    tap_count: int = 0
    hold_fired: bool = False
    turbo_fired: bool = False
    toggle_state: bool = False
    is_down: bool = False


class TriggerManager(QObject):
    """把引擎事件流翻译成宏动作"""

    action_fired = Signal(str, str)     # (动作名, 描述)
    state_changed = Signal(str, bool)   # (按键名, 是否按下) —— 给 OSD / 界面高亮
    poll_stats = Signal(float)          # 每轮轮询耗时 ms

    def __init__(self, engine, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.bindings: list[Binding] = []
        self.states: dict[int, _KeyState] = {}
        self.enabled = True
        self.poll_ms = 4
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._poll)
        self._turbo_map: dict[int, float] = {}   # key -> 下次触发时间
        self._pending_hold: dict[int, float] = {}  # key -> 按下时刻（等长按判定）
        self.double_ms = 600        # 连击判定窗口
        self._blocked_keys: set[int] = set()
        self._blocked_btns: set[int] = set()
        self._suppressed_until_release: set[int] = set()
        self.active_process = ""
        self.active_title = ""
        self._script_hook = None      # 由主窗口注入：fn(name) -> bool
        self._macro_hook = None       # 由主窗口注入：fn(name, loops, speed) -> bool
        self._profile_hook = None     # 由主窗口注入：fn(name)
        self._last_poll_us = 0.0

    # ---------------------------------------------------------------- 生命周期
    def start(self):
        if not self._timer.isActive():
            self._timer.start(self.poll_ms)
            self._sync_blocking()

    def stop(self):
        self._timer.stop()

    def set_poll_ms(self, ms: int):
        self.poll_ms = max(1, int(ms))
        if self._timer.isActive():
            self._timer.start(self.poll_ms)

    def set_enabled(self, enabled: bool):
        enabled = bool(enabled)
        if not enabled:
            self._suppressed_until_release.update(
                key for key, state in self.states.items() if state.is_down
            )
        self.enabled = enabled
        # Never carry a half-finished hold/tap across a pause boundary.
        self.states.clear()
        self._pending_hold.clear()
        self._turbo_map.clear()
        self._sync_blocking()

    def set_script_hook(self, fn):
        self._script_hook = fn

    def set_macro_hook(self, fn):
        self._macro_hook = fn

    def set_profile_hook(self, fn):
        self._profile_hook = fn

    def set_active_window(self, process: str, title: str):
        process, title = str(process or ""), str(title or "")
        if (process, title) == (self.active_process, self.active_title):
            return
        old_process = self.active_process.casefold()
        old_scope = tuple(self._window_matches(binding) for binding in self.bindings)
        self.active_process, self.active_title = process, title
        new_scope = tuple(self._window_matches(binding) for binding in self.bindings)
        # Never complete a gesture across processes; a title change only resets
        # state if it actually changes which title-scoped rules are eligible.
        if old_process != process.casefold() or old_scope != new_scope:
            self.states.clear()
            self._pending_hold.clear()
            self._turbo_map.clear()
        self._sync_blocking()

    def _window_matches(self, binding: Binding) -> bool:
        process = (binding.window_process or "").strip().casefold()
        title = (binding.window_title or "").strip().casefold()
        active_process = self.active_process.strip().casefold()
        active_title = self.active_title.casefold()
        if process and process != active_process:
            return False
        if title and title not in active_title:
            return False
        return True

    # ---------------------------------------------------------------- 绑定管理
    def set_bindings(self, bindings: list[Binding]):
        # Keep disabled rows as part of the editable rule set; dispatch and
        # input blocking below explicitly ignore them.
        self.bindings = list(bindings)
        self.states.clear()
        self._turbo_map.clear()
        self._sync_blocking()

    def add_binding(self, b: Binding):
        self.bindings.append(b)
        self._sync_blocking()

    def remove_binding(self, index: int):
        if 0 <= index < len(self.bindings):
            del self.bindings[index]
            self._sync_blocking()

    def _sync_blocking(self):
        """物理按键始终透传；清除旧版本配置可能留下的屏蔽位。"""
        self.clear_blocking()

    def clear_blocking(self):
        try:
            self.engine.block_clear()
        except Exception:
            pass
        self._blocked_keys.clear()
        self._blocked_btns.clear()

    # ---------------------------------------------------------------- 轮询主循环
    def _poll(self):
        t0 = time.perf_counter()
        now = time.monotonic()
        events = self.engine.poll_events(256)
        if events:
            for ev in events:
                self._handle(ev, now)
        if self.enabled:
            # 没有新事件时也要推进时间轴：按住不动也得能触发长按 / 连发
            self._advance(now)
            self._run_turbo(now)
        dt = (time.perf_counter() - t0) * 1000.0
        if dt > 0.5:
            self.poll_stats.emit(dt)

    def _key_of(self, ev):
        """事件 -> 绑定用的 key（鼠标换算成负数掩码）"""
        from .engine import EV_KEY_DOWN, EV_KEY_UP, EV_MOUSE_DOWN, EV_MOUSE_UP
        if ev.type in (EV_KEY_DOWN, EV_KEY_UP):
            return ev.a
        if ev.type in (EV_MOUSE_DOWN, EV_MOUSE_UP):
            return -ev.a
        return None

    def _handle(self, ev, now: float):
        # Physical mouse state is a device-wide view, not a binding view. Emit it
        # even when a button has no rule or macro triggers are paused, so the
        # home-page mouse diagram remains a truthful live indicator.
        if ev.type in (EV_MOUSE_DOWN, EV_MOUSE_UP):
            pressed = ev.type == EV_MOUSE_DOWN
            for mask in (BTN_LEFT, BTN_RIGHT, BTN_MIDDLE, BTN_X1, BTN_X2):
                if ev.a & mask:
                    self.state_changed.emit(str(-mask), pressed)
        key = self._key_of(ev)
        pressed = ev.type in (EV_KEY_DOWN, EV_MOUSE_DOWN)
        if not self.enabled:
            if key is not None:
                if pressed:
                    self._suppressed_until_release.add(key)
                else:
                    self._suppressed_until_release.discard(key)
            return
        if key in self._suppressed_until_release:
            if not pressed:
                self._suppressed_until_release.discard(key)
            return
        # 先推进时间：长按 / 连击窗口到点就触发，与"当前这条事件绑没绑"无关
        self._advance(now)
        if key is None:
            return
        rules = [b for b in self.bindings
                 if b.enabled and b.key == key and self._window_matches(b)]
        if not rules:
            return

        st = self.states.setdefault(key, _KeyState())
        pressed = ev.type in (EV_KEY_DOWN, EV_MOUSE_DOWN)

        # 引擎自注入的抬起不应算作物理抬起
        if pressed:
            if st.is_down:
                return
            st.is_down = True
            st.down_at = now
            st.hold_fired = False
            if key >= 0:  # mouse state was emitted for every physical event above
                self.state_changed.emit(str(key), True)
            self._fire(rules, Gesture.PRESS, now)
            self._fire(rules, Gesture.HOLD_START, now)
            for b in rules:
                if b.gesture == Gesture.TURBO:
                    self._turbo_map[key] = now + b.turbo_ms / 1000.0
            self._pending_hold[key] = now
        else:
            if not st.is_down:
                return
            st.is_down = False
            held_ms = (now - st.down_at) * 1000.0
            if key >= 0:  # mouse state was emitted for every physical event above
                self.state_changed.emit(str(key), False)
            self._fire(rules, Gesture.RELEASE, now)

            # 长按结束
            self._pending_hold.pop(key, None)
            if st.hold_fired:
                self._fire(rules, Gesture.HOLD_RELEASE, now)
                self._turbo_map.pop(key, None)
                return

            # A plain click binding fires on every click. Only reserve the
            # second/third click for multi-click gestures when such a rule is
            # actually configured for this key and foreground window.
            if not any(b.gesture in (Gesture.DOUBLE_TAP, Gesture.TRIPLE_TAP) for b in rules):
                st.tap_count = 0
                self._fire(rules, Gesture.TAP, now)
            else:
                if now - st.last_tap_at <= self.double_ms / 1000.0:
                    st.tap_count += 1
                else:
                    st.tap_count = 1
                st.last_tap_at = now
                if st.tap_count >= 3:
                    self._fire(rules, Gesture.TRIPLE_TAP, now)
                    st.tap_count = 0
                elif st.tap_count == 2:
                    self._fire(rules, Gesture.DOUBLE_TAP, now)
                else:
                    self._fire(rules, Gesture.TAP, now)
            self._turbo_map.pop(key, None)

        # 长按判定（按下期间）
        if st.is_down:
            for b in rules:
                if b.gesture == Gesture.HOLD and not st.hold_fired:
                    if (now - st.down_at) * 1000.0 >= b.hold_ms:
                        st.hold_fired = True
                        self._exec(b, now)

    def _advance(self, now: float):
        """推进时间：把到期但还没触发的手势补上（长按 / 双击窗口）"""
        # ---- 长按 ----
        for key, down_at in list(self._pending_hold.items()):
            st = self.states.get(key)
            if st is None or not st.is_down:
                self._pending_hold.pop(key, None)
                continue
            for b in self.bindings:
                if (not b.enabled or b.key != key or b.gesture != Gesture.HOLD
                        or not self._window_matches(b)):
                    continue
                if not st.hold_fired and (now - down_at) * 1000.0 >= b.hold_ms:
                    st.hold_fired = True
                    self._exec(b, now)
                    self._pending_hold.pop(key, None)
                    break

        # ---- 双击窗口超时：超过 double_ms 没有第二次按下，就清掉连击计数 ----
        for key, st in list(self.states.items()):
            if st.is_down or st.tap_count <= 0:
                continue
            if (now - st.last_tap_at) * 1000.0 >= self.double_ms:
                st.tap_count = 0

    def _run_turbo(self, now: float):
        if not self._turbo_map:
            return
        due = [k for k, t in self._turbo_map.items() if now >= t]
        for key in due:
            for b in self.bindings:
                if (b.enabled and b.key == key and b.gesture == Gesture.TURBO
                        and self._window_matches(b)):
                    self._exec(b, now)
                    self._turbo_map[key] = now + b.turbo_ms / 1000.0
                    break

    def _fire(self, rules, gesture: Gesture, now: float):
        for b in rules:
            if b.gesture == gesture:
                self._exec(b, now)

    # ---------------------------------------------------------------- 动作执行
    def _exec(self, b: Binding, now: float):
        try:
            if b.action == ActionType.PLAY_MACRO:
                if self._macro_hook and b.macro:
                    ok = self._macro_hook(b.macro, b.loops, b.speed)
                    if not ok:
                        raise RuntimeError(f"找不到可播放的宏：{b.macro}")
                else:
                    self.engine.play(loops=b.loops, speed=b.speed)
                self.action_fired.emit("play_macro", f"播放宏 {b.macro or '(内置)'}")
            elif b.action == ActionType.TOGGLE_MACRO:
                st = self.states.setdefault(b.key, _KeyState())
                if st.toggle_state:
                    self.engine.stop_play()
                    st.toggle_state = False
                    self.action_fired.emit("toggle_macro", "停止宏")
                else:
                    if self._macro_hook and b.macro:
                        ok = self._macro_hook(b.macro, 0, b.speed)
                        if not ok:
                            raise RuntimeError(f"找不到可播放的宏：{b.macro}")
                    else:
                        self.engine.play(loops=0, speed=b.speed)
                    st.toggle_state = True
                    self.action_fired.emit("toggle_macro", "循环播放宏")
            elif b.action == ActionType.RAPID_FIRE:
                self.engine.rapidfire_start(
                    vk=b.param if b.param.isdigit() else 0,
                    btn=0,
                    period_us=b.turbo_ms * 1000,
                )
                self.action_fired.emit("rapid_fire", "启动连发")
            elif b.action == ActionType.SEND_KEYS:
                self._send_keys(b.param)
                self.action_fired.emit("send_keys", b.param)
            elif b.action == ActionType.SWITCH_PROFILE:
                if self._profile_hook:
                    self._profile_hook(b.param)
                self.action_fired.emit("switch_profile", b.param)
            elif b.action == ActionType.RUN_SCRIPT:
                ok = self._script_hook(b.param) if self._script_hook else False
                if not ok:
                    raise RuntimeError(f"脚本 {b.param or '（未指定）'} 无法启动，请查看日志")
                self.action_fired.emit("run_script", f"运行脚本 {b.param}")
            elif b.action == ActionType.ENGINE_TOGGLE:
                self.set_enabled(not self.enabled)
                self.action_fired.emit("engine_toggle",
                                       "启用" if self.enabled else "暂停")
            else:
                self.action_fired.emit("tell_user", b.param)
        except Exception as e:      # 宏动作绝不能把主循环打崩
            self.action_fired.emit("error", str(e))

    def _send_keys(self, spec: str):
        """发送 "ctrl+shift+a" 这类组合键"""
        from .keys import name_to_vk
        parts = [p.strip() for p in spec.split("+") if p.strip()]
        codes = []
        for p in parts:
            vk = name_to_vk(p)
            if vk is None and len(p) == 1:
                vk = ord(p.upper())
            if vk:
                codes.append(vk)
        for vk in codes:
            self.engine.key_down(vk)
        for vk in reversed(codes):
            self.engine.key_up(vk)
