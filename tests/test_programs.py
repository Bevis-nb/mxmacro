"""Pure program/flow compiler and persistence tests (no Qt or input device)."""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mxmacro.engine import (
    BTN_LEFT, BTN_RIGHT, EV_MOUSE_DOWN, EV_MOUSE_UP, EV_SLEEP,
)
from mxmacro.programs import (
    DEFAULT_FLOW_STEPS, DEFAULT_SCRIPT_SOURCE, compile_flow_steps,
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


def test_flow_rejects_unknown_button():
    try:
        compile_flow_steps([{"action": "mouse_down", "target": "side3"}])
    except ValueError as exc:
        assert "未知鼠标按键" in str(exc)
    else:
        raise AssertionError("invalid flow target should be rejected")


def test_default_script_uses_valid_mxmacro_api():
    assert check_syntax(DEFAULT_SCRIPT_SOURCE) is None
    assert "down left" in DEFAULT_SCRIPT_SOURCE
    assert "sleep 100" in DEFAULT_SCRIPT_SOURCE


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
