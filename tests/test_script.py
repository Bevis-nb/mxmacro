"""脚本引擎单元测试： python -m pytest tests/ -q   或直接 python tests/test_script.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mxmacro.script_engine import (Interpreter, ScriptError, ScriptRunner,  # noqa: E402
                                   ScriptStop, check_syntax)
from tests.fake_engine import FakeEngine  # noqa: E402


def run(src, args=None):
    e = FakeEngine()
    i = Interpreter(e, log=lambda m: e.calls.append(("log", (m,), {})))
    i.run(src, args)
    return e.calls


def logs(calls):
    return [c[1][0] for c in calls if c[0] == "log"]


def test_arith():
    # 裸词命令的参数是单值；表达式要加括号（同 AHK v2）
    assert logs(run("let a = 2\nlet b = 3\nlog(a * b + 1)")) == ["7"]


def test_if_else():
    assert logs(run('let x = 7\nif x > 5 { log "big" } else { log "small" }')) == ["big"]
    assert logs(run('let x = 1\nif x > 5 { log "big" } else { log "small" }')) == ["small"]


def test_while():
    assert logs(run("let i = 0\nwhile i < 3 { log i\ni = i + 1 }")) == ["0", "1", "2"]


def test_repeat_and_click():
    calls = run("repeat 2 { click right 3 }")
    assert calls == [("click", (2, 3), {})] * 2


def test_function_scope():
    src = "let n = 100\nfn f(x) { log x\nreturn x * 2 }\nlog f(5)\nlog n"
    assert logs(run(src)) == ["5", "10", "100"]


def test_send_combo():
    calls = run("send ctrl+shift+a")
    assert [c[0] for c in calls] == ["key_down"] * 3 + ["key_up"] * 3
    assert calls[0][1][0] == 0x11 and calls[2][1][0] == ord("A")


def test_script_keyboard_commands_support_all_letters():
    source = "\n".join(f"key {letter.lower()}" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    calls = run(source)
    assert calls == [
        ("key_press", (ord(letter), 1), {}) for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ]


def test_mouse_commands():
    calls = run("move 10 -5\nmoveTo 300 400\nwheel -2")
    assert calls[0] == ("move_r", (10, -5), {})
    assert calls[1] == ("move_to", (300, 400), {})
    assert calls[2] == ("wheel", (-240,), {})


def test_string_concat():
    assert logs(run('let s = "a" + "b"\nlog s')) == ["ab"]


def test_dead_loop_guard():
    try:
        run("while 1 { }")
    except ScriptError as e:
        assert "while" in str(e)
    else:
        raise AssertionError("死循环没有被中止")


def test_stop_interrupt():
    e = FakeEngine()
    i = Interpreter(e)
    i.stop()
    try:
        i.run("move 1 1")
    except ScriptStop:
        pass
    else:
        raise AssertionError("stop 未生效")


def test_unknown_command():
    try:
        run("bogus 1 2")
    except ScriptError as e:
        assert "bogus" in str(e)
    else:
        raise AssertionError("未知命令应当报错")


def test_syntax_ok_and_bad():
    assert check_syntax("let x = 1\nmove 10 0") is None
    assert check_syntax("if x > 1 {") is not None
    assert check_syntax("send ctrl+shift+a") is None
    assert check_syntax("call f(1,2)") is None


def test_runner_thread():
    import threading
    done = threading.Event()
    errs = []
    e = FakeEngine()
    r = ScriptRunner(e, "repeat 3 { click }", on_done=done.set, on_error=errs.append)
    r.start()
    assert done.wait(3), "脚本线程没有结束"
    assert not errs, errs


def test_runner_stop_is_not_lost_before_thread_initializes():
    import threading
    done = threading.Event()
    e = FakeEngine()
    runner = ScriptRunner(e, "click left", on_done=done.set)
    runner.stop()
    runner.start()
    assert done.wait(3), "已停止的脚本线程没有结束"
    runner.join(timeout=1)
    assert not runner.is_alive()
    assert not any(name == "click" for name, _, _ in e.calls)


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"\n{len(fns)} 项全部通过")


def test_direct_engine_injection_reports_native_errors():
    from types import SimpleNamespace
    from mxmacro.engine import EngineError, MxEngine, MX_ERR_STATE, MX_ERR_DRIVER
    engine = MxEngine.__new__(MxEngine)
    engine._dll = SimpleNamespace(mx_move_r=lambda *_: MX_ERR_STATE,
                                  mx_click=lambda *_: MX_ERR_DRIVER,
                                  mx_key_press=lambda *_: 0)
    for invoke, code in ((lambda: engine.move_r(1, 2), MX_ERR_STATE),
                         (lambda: engine.click(), MX_ERR_DRIVER)):
        try:
            invoke()
        except EngineError as error:
            assert error.code == code
        else:
            raise AssertionError('injection errors must not be ignored')
    assert engine.key_press(65) == 0


def test_sleep_tolerates_clock_passing_deadline_between_checks():
    from unittest.mock import patch
    interpreter = Interpreter(FakeEngine())
    # The scheduler may advance beyond the deadline between the loop check
    # and calculating the time to sleep; time.sleep must not receive a negative.
    with patch('mxmacro.script_engine.time.perf_counter', side_effect=[0.0, 0.0005, 0.002]), \
            patch('mxmacro.script_engine.time.sleep') as sleep:
        interpreter._sleep(1)
    sleep.assert_not_called()
