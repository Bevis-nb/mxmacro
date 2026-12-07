"""Pure program/flow compiler and persistence tests (no Qt or input device)."""
import os
import shutil
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mxmacro.engine import (
    BTN_LEFT, BTN_RIGHT, EV_KEY_DOWN, EV_KEY_UP, EV_MOUSE_DOWN, EV_MOUSE_UP,
    EV_SLEEP, FLAG_RANDOM_DELAY,
)
from mxmacro.keys import LETTER_KEYS, name_to_vk
from mxmacro.programs import (
    DEFAULT_FLOW_STEPS, DEFAULT_SCRIPT_SOURCE, compile_flow_steps,
    flow_delay_bounds_ms, flow_delay_expected_us,
)
from mxmacro.profiles import Paths, ProfileStore
from mxmacro.script_engine import check_syntax


def test_flow_example_compiles_in_order():
    events = compile_flow_steps(DEFAULT_FLOW_STEPS)
    assert [(event.type, event.a) for event in events] == [
        (EV_MOUSE_DOWN, BTN_LEFT),
        (EV_MOUSE_UP, BTN_LEFT),
        (EV_MOUSE_DOWN, BTN_RIGHT),
        (EV_SLEEP, 100_000),
        (EV_MOUSE_UP, BTN_RIGHT),
    ]
    assert all(event.t_us == 0 for event in events)


def test_flow_supports_delay_before_an_action_and_click():
    events = compile_flow_steps([
        {"action": "mouse_click", "target": "x1", "delay_ms": 25},
        {"action": "delay", "delay_ms": 10},
    ])
    assert [(event.type, event.a) for event in events] == [
        (EV_SLEEP, 25_000), (EV_MOUSE_DOWN, 8), (EV_MOUSE_UP, 8),
        (EV_SLEEP, 10_000),
    ]


def test_flow_random_delay_range_is_deferred_to_each_native_playback_loop():
    events = compile_flow_steps([
        {"action": "mouse_down", "target": "left",
         "delay_min_ms": 10, "delay_max_ms": 30},
        {"action": "delay", "delay_min_ms": 20, "delay_max_ms": 20},
    ])
    assert [(event.type, event.a, event.b, event.flags) for event in events] == [
        (EV_SLEEP, 10_000, 30_000, FLAG_RANDOM_DELAY),
        (EV_MOUSE_DOWN, BTN_LEFT, 0, 0),
        (EV_SLEEP, 20_000, 0, 0),
    ]
    assert flow_delay_bounds_ms({"delay_ms": 25}) == (25, 25)
    assert flow_delay_expected_us({"delay_min_ms": 10, "delay_max_ms": 30}) == 20_000


def test_flow_rejects_inverted_delay_range():
    try:
        compile_flow_steps([
            {"action": "delay", "delay_min_ms": 50, "delay_max_ms": 20}
        ])
    except ValueError as exc:
        assert "最大值不能小于最小值" in str(exc)
    else:
        raise AssertionError("inverted delay range should be rejected")


def test_keyboard_letter_names_accept_all_letters_in_both_cases():
    assert LETTER_KEYS == tuple(chr(code) for code in range(ord("A"), ord("Z") + 1))
    for letter in LETTER_KEYS:
        assert name_to_vk(letter) == ord(letter)
        assert name_to_vk(letter.lower()) == ord(letter)

    steps = [
        {"action": "key_press", "target": letter.lower()}
        for letter in LETTER_KEYS
    ]
    events = compile_flow_steps(steps)
    assert [(event.type, event.a) for event in events] == [
        event for letter in LETTER_KEYS
        for event in ((EV_KEY_DOWN, ord(letter)), (EV_KEY_UP, ord(letter)))
    ]


def test_flow_rejects_unknown_button():
    try:
        compile_flow_steps([{"action": "mouse_down", "target": "side3"}])
    except ValueError as exc:
        assert "未知鼠标按键" in str(exc)
    else:
        raise AssertionError("invalid flow target should be rejected")


def test_flow_keyboard_action_rejects_mouse_target_with_actionable_error():
    for target in ("左键", "鼠标左键", "右键", "侧键1"):
        try:
            compile_flow_steps([{"action": "key_press", "target": target}])
        except ValueError as error:
            assert "第 1 步" in str(error)
            assert "鼠标操作" in str(error)
        else:
            raise AssertionError(f"mouse target {target} must not compile as a keyboard event")
    events = compile_flow_steps([{"action": "key_press", "target": "left"}])
    assert [(event.type, event.a) for event in events] == [(EV_KEY_DOWN, 0x25), (EV_KEY_UP, 0x25)]


def test_default_script_uses_valid_mxmacro_api():
    assert check_syntax(DEFAULT_SCRIPT_SOURCE) is None
    assert "down left" in DEFAULT_SCRIPT_SOURCE
    assert "sleep 100" in DEFAULT_SCRIPT_SOURCE


def test_script_save_is_not_blocked_by_stale_binary_cleanup_error():
    tmp = tempfile.mkdtemp(prefix="mxmacro_stale_binary_test_")
    try:
        store = ProfileStore(Paths(tmp))
        stale_binary = store.paths.macro_path("default", "script1", "mxm")
        with open(stale_binary, "wb") as stream:
            stream.write(b"old binary")

        with patch("mxmacro.profiles.os.remove", side_effect=PermissionError("file is busy")):
            store.save_program("default", "script1", mode="script", source="key z\n")

        saved = store.load_program("default", "script1")
        assert saved["source"] == "key z\n"
        assert os.path.exists(stale_binary)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_program_store_preserves_random_delay_range_and_midpoint_duration():
    tmp = tempfile.mkdtemp(prefix="mxmacro_random_flow_test_")
    try:
        store = ProfileStore(Paths(tmp))
        steps = [{
            "action": "delay", "target": "",
            "delay_min_ms": 40, "delay_max_ms": 80,
        }]
        events = compile_flow_steps(steps)
        info = store.save_program(
            "default", "random_flow", mode="flow", events=events, flow_steps=steps,
        )
        loaded = store.load_program("default", "random_flow")
        assert loaded["flow_steps"] == steps
        assert loaded["events"][0].flags == FLAG_RANDOM_DELAY
        assert (loaded["events"][0].a, loaded["events"][0].b) == (40_000, 80_000)
        assert info.duration_us == 60_000
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_program_store_roundtrip_for_script_and_flow():
    tmp = tempfile.mkdtemp(prefix="mxmacro_program_test_")
    try:
        store = ProfileStore(Paths(tmp))
        script = store.save_program(
            "default", "script1", mode="script", source=DEFAULT_SCRIPT_SOURCE
        )
        assert script.mode == "script"
        loaded_script = store.load_program("default", "script1")
        assert loaded_script["mode"] == "script"
        assert loaded_script["source"] == DEFAULT_SCRIPT_SOURCE
        assert store.load_macro_events("default", "script1") == []

        events = compile_flow_steps(DEFAULT_FLOW_STEPS)
        flow = store.save_program(
            "default", "flow1", mode="flow", events=events,
            flow_steps=DEFAULT_FLOW_STEPS,
        )
        assert flow.mode == "flow"
        assert flow.steps == 5
        loaded_flow = store.load_program("default", "flow1")
        assert loaded_flow["mode"] == "flow"
        assert loaded_flow["flow_steps"] == DEFAULT_FLOW_STEPS
        assert [(event.type, event.a) for event in loaded_flow["events"]] == [
            (event.type, event.a) for event in events
        ]
        assert store.list_macros("default") == ["flow1", "script1"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print(f"\n{len(tests)} 项全部通过")


def test_record_timeline_preserves_microseconds_coordinates_and_original_fields():
    from mxmacro.engine import EV_MOUSE_MOVE, EV_MOUSE_DOWN, FLAG_ABSOLUTE, MxEvent
    from mxmacro.timeline import timeline_rows, compile_timeline
    events = [MxEvent.from_dict(d) for d in [
        {'type': EV_MOUSE_MOVE, 'flags': FLAG_ABSOLUTE, 'a': 123, 'b': 456, 't_us': 12345},
        {'type': EV_SLEEP, 'a': 5123, 't_us': 12500},
        {'type': EV_MOUSE_DOWN, 'a': 1, 't_us': 23456},
    ]]
    assert [e.to_dict() for e in compile_timeline(timeline_rows(events))] == [e.to_dict() for e in events]


def test_record_timeline_compiles_actions_random_delays_and_validates():
    from mxmacro.engine import EV_MOUSE_DOWN, EV_MOUSE_UP, EV_SLEEP, FLAG_RANDOM_DELAY, MxEvent
    from mxmacro.timeline import timeline_rows, compile_timeline
    rows = timeline_rows([MxEvent.from_dict({'type': EV_MOUSE_DOWN, 'a': 1, 't_us': 12345})])
    rows[0].update(action='mouse_click', target='右键', min_us=10000, max_us=30000)
    out = compile_timeline(rows)
    assert [(e.type, e.a, e.b, e.flags, e.t_us) for e in out] == [
        (EV_SLEEP, 10000, 30000, FLAG_RANDOM_DELAY, 0),
        (EV_MOUSE_DOWN, 2, 0, 0, 0), (EV_MOUSE_UP, 2, 0, 0, 0)]
    rows[0].update(action='key_press', target='左键')
    try:
        compile_timeline(rows)
    except ValueError as error:
        assert '第 1 步' in str(error) and '鼠标按键' in str(error)
    else:
        assert False, 'invalid target must not be silently converted'
    rows[0].update(action='mouse_click', target='左键', min_us=10500)
    try:
        compile_timeline(rows)
    except ValueError as error:
        assert '整数毫秒' in str(error)
    else:
        assert False, 'native random delay is millisecond-granular'
