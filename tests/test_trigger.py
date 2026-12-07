"""触发器手势状态机单元测试。"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

from mxmacro.engine import (BTN_X1, EV_KEY_DOWN, EV_KEY_UP, EV_MOUSE_DOWN,  # noqa: E402
                            EV_MOUSE_UP, MxEvent)
from mxmacro.trigger import (ActionType, Binding, Gesture, TriggerManager)  # noqa: E402

from tests.fake_engine import FakeEngine  # noqa: E402

_app = QApplication.instance() or QApplication(sys.argv)


def ev(t, a=0, b=0):
    e = MxEvent()
    e.type, e.a, e.b = t, a, b
    return e


class Rig:
    def __init__(self, *bindings):
        self.eng = FakeEngine()
        self.tm = TriggerManager(self.eng)
        self.fired = []
        self.tm.action_fired.connect(lambda k, d: self.fired.append(k))
        self.tm.bindings = list(bindings)
        self.tm._sync_blocking()

    def feed(self, *events, now):
        for e in events:
            self.tm._handle(e, now=now)

    def press(self, now, key=BTN_X1):
        self.feed(ev(EV_MOUSE_DOWN, key), now=now)

    def release(self, now, key=BTN_X1):
        self.feed(ev(EV_MOUSE_UP, key), now=now)


def test_tap():
    r = Rig(Binding(key=-BTN_X1, gesture=Gesture.TAP, action=ActionType.PLAY_MACRO))
    r.press(1.0)
    r.release(1.08)
    assert r.fired == ["play_macro"], r.fired


def test_original_input_is_never_blocked_even_for_legacy_swallow_rules():
    legacy = Binding.from_dict({
        "key": -BTN_X1, "gesture": "tap", "action": "play_macro", "swallow": True,
    })
    assert not legacy.swallow
    r = Rig(legacy)
    assert not any(c[0] in ("block_key", "block_mouse") for c in r.eng.calls)
    assert any(c[0] == "block_clear" for c in r.eng.calls)


def test_tap_and_double():
    r = Rig(
        Binding(key=-BTN_X1, gesture=Gesture.TAP, action=ActionType.PLAY_MACRO),
        Binding(key=-BTN_X1, gesture=Gesture.DOUBLE_TAP, action=ActionType.SEND_KEYS,
                param="tab"),
    )
    r.press(10.0)
    r.release(10.05)
    r.press(10.2)
    r.release(10.25)
    assert r.fired == ["play_macro", "send_keys"], r.fired


def test_triple():
    r = Rig(Binding(key=-BTN_X1, gesture=Gesture.TRIPLE_TAP, action=ActionType.TELL_USER))
    for i in range(3):
        r.press(20 + i * 0.1)
        r.release(20 + i * 0.1 + 0.04)
    assert r.fired and r.fired[-1] == "tell_user", r.fired


def test_press_and_release_gestures_fire_on_each_edge():
    r = Rig(
        Binding(key=-BTN_X1, gesture=Gesture.PRESS, action=ActionType.PLAY_MACRO),
        Binding(key=-BTN_X1, gesture=Gesture.RELEASE, action=ActionType.SEND_KEYS,
                param="ctrl+a"),
    )
    r.press(30.0)
    assert r.fired == ["play_macro"]
    r.release(30.05)
    assert r.fired == ["play_macro", "send_keys"]


def test_hold():
    r = Rig(Binding(key=-BTN_X1, gesture=Gesture.HOLD, action=ActionType.SEND_KEYS,
                    param="ctrl+a", hold_ms=300))
    r.press(30.0)
    # 长按靠时间推进触发；这里只需让 _advance 跑一次（用鼠标抬起事件推进时间）
    r.feed(ev(EV_MOUSE_UP, 0), now=30.35)
    assert "send_keys" in r.fired, r.fired


def test_turbo():
    r = Rig(Binding(key=-BTN_X1, gesture=Gesture.TURBO, action=ActionType.PLAY_MACRO,
                    turbo_ms=40))
    r.press(40.0)
    r.fired.clear()
    r.tm._run_turbo(now=40.02)
    assert r.fired == []
    r.tm._run_turbo(now=40.06)
    assert r.fired == ["play_macro"]


def test_unbound_ignored():
    r = Rig(Binding(key=-BTN_X1, gesture=Gesture.TAP, action=ActionType.PLAY_MACRO))
    r.feed(ev(EV_KEY_DOWN, 0x41), now=50.0)
    r.feed(ev(EV_KEY_UP, 0x41), now=50.05)
    assert r.fired == []


def test_orphan_release_ignored():
    r = Rig(Binding(key=-BTN_X1, gesture=Gesture.TAP, action=ActionType.PLAY_MACRO))
    r.release(60.0)
    assert r.fired == []


def test_pause_resets_pending_gestures_and_suppresses_actions():
    r = Rig(Binding(key=-BTN_X1, gesture=Gesture.TAP, action=ActionType.PLAY_MACRO))
    r.press(70.0)
    assert r.tm.states[-BTN_X1].is_down
    r.tm.set_enabled(False)
    assert not r.tm.states and not r.tm._pending_hold and not r.tm._turbo_map
    r.release(70.05)
    assert r.fired == []
    r.tm.set_enabled(True)
    assert r.tm.enabled


def test_key_held_during_pause_does_not_trigger_on_resume_until_released():
    r = Rig(Binding(key=-BTN_X1, gesture=Gesture.TAP, action=ActionType.PLAY_MACRO))
    r.tm.set_enabled(False)
    r.press(70.1)
    r.tm.set_enabled(True)
    r.press(70.2)  # possible OS repeat while the key is still held
    r.release(70.25)
    assert r.fired == []
    r.press(70.3)
    r.release(70.35)
    assert r.fired == ["play_macro"]


def test_mouse_state_emitted_without_binding_while_paused():
    r = Rig()
    states = []
    r.tm.state_changed.connect(lambda key, down: states.append((key, down)))
    r.tm.set_enabled(False)
    r.tm._handle(ev(EV_MOUSE_DOWN, BTN_X1), now=71.0)
    r.tm._handle(ev(EV_MOUSE_UP, BTN_X1), now=71.1)
    assert states == [(str(-BTN_X1), True), (str(-BTN_X1), False)]


def test_play_macro_binding_uses_program_hook():
    r = Rig(Binding(key=-BTN_X1, gesture=Gesture.TAP, action=ActionType.PLAY_MACRO,
                    macro="flow_1", loops=2, speed=1.25))
    called = []
    r.tm.set_macro_hook(lambda name, loops, speed: called.append((name, loops, speed)) or True)
    r.press(72.0)
    r.release(72.05)
    assert called == [("flow_1", 2, 1.25)]


def test_removing_binding_never_suppresses_original_input():
    r = Rig(Binding(key=-BTN_X1, gesture=Gesture.TAP, action=ActionType.PLAY_MACRO))
    r.eng.calls.clear()
    r.tm.bindings = []
    r.tm._sync_blocking()
    assert not any(c[0] in ("block_key", "block_mouse") for c in r.eng.calls)
    assert any(c[0] == "block_clear" for c in r.eng.calls)


def test_window_scoped_binding():
    binding = Binding(
        key=-BTN_X1, gesture=Gesture.TAP, action=ActionType.PLAY_MACRO,
        window_process="game.exe", window_title="arena",
    )
    r = Rig(binding)
    r.tm.set_active_window("notepad.exe", "Untitled - Notepad")
    r.press(80.0)
    r.release(80.05)
    assert r.fired == []
    assert not any(c[0] in ("block_key", "block_mouse") for c in r.eng.calls)

    r.tm.set_active_window("GAME.EXE", "My Arena Match")
    r.press(81.0)
    r.release(81.05)
    assert r.fired == ["play_macro"]
    assert not any(c[0] in ("block_key", "block_mouse") for c in r.eng.calls)


def test_window_title_updates_preserve_or_reset_gestures_by_scope():
    unscoped_title = Binding(
        key=-BTN_X1, gesture=Gesture.HOLD, action=ActionType.PLAY_MACRO,
        window_process="game.exe",
    )
    r = Rig(unscoped_title)
    r.tm.set_active_window("game.exe", "Arena 1")
    r.press(82.0)
    r.tm.set_active_window("GAME.EXE", "Arena 2")
    assert r.tm.states[-BTN_X1].is_down
    r.tm.set_active_window("other.exe", "Window")
    assert not r.tm.states

    title_scoped = Binding(
        key=-BTN_X1, gesture=Gesture.HOLD, action=ActionType.PLAY_MACRO,
        window_process="game.exe", window_title="Arena",
    )
    r = Rig(title_scoped)
    r.tm.set_active_window("game.exe", "Arena 1")
    r.press(83.0)
    r.tm.set_active_window("game.exe", "Desktop")
    assert not r.tm.states


def test_binding_roundtrip():
    b = Binding(key=-BTN_X1, gesture=Gesture.TURBO, action=ActionType.RAPID_FIRE,
                macro="m1", loops=3, speed=1.5, turbo_ms=25, swallow=False,
                window_process="game.exe", window_title="Arena")
    d = b.to_dict()
    b2 = Binding.from_dict(d)
    assert b2.to_dict() == d
    # 从 JSON 反序列化回来的 str 也要能正确归一化
    d["gesture"] = "hold"
    assert Binding.from_dict(d).gesture == Gesture.HOLD


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"\n{len(fns)} 项全部通过")


def test_repeated_plain_taps_all_trigger_without_multi_click_binding():
    r = Rig(Binding(key=-BTN_X1, gesture=Gesture.TAP, action=ActionType.RUN_SCRIPT,
                    param='test_script'))
    calls = []
    r.tm.set_script_hook(lambda name: calls.append(name) or True)
    for i in range(4):
        r.press(90.0 + i * 0.1)
        r.release(90.04 + i * 0.1)
    assert calls == ['test_script'] * 4
    assert r.fired == ['run_script'] * 4


def test_script_trigger_failure_is_reported_as_error():
    r = Rig(Binding(key=-BTN_X1, gesture=Gesture.TAP, action=ActionType.RUN_SCRIPT,
                    param='broken'))
    r.tm.set_script_hook(lambda _name: False)
    r.press(91.0)
    r.release(91.05)
    assert r.fired == ['error']
