"""一条命令跑完所有测试： python tests/run_all.py"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import test_script  # noqa: E402
import test_programs  # noqa: E402
import test_trigger  # noqa: E402
import test_ui  # noqa: E402

MODULES = [
    ("脚本引擎", test_script), ("程序 / 流程", test_programs),
    ("触发器", test_trigger), ("界面", test_ui),
]


def main():
    total = 0
    failed = []
    for title, mod in MODULES:
        print(f"\n===== {title} =====")
        for name in sorted(n for n in dir(mod) if n.startswith("test_")):
            test_filter = os.environ.get("MX_TEST_FILTER", "")
            if test_filter and test_filter not in name:
                continue
            fn = getattr(mod, name)
            print(f"START_TEST {title}.{name}", flush=True)
            import faulthandler
            faulthandler.dump_traceback_later(30)
            try:
                fn()
                print(f"  PASS {name}")
                total += 1
            except Exception as e:      # noqa: BLE001
                print(f"  FAIL {name}: {type(e).__name__}: {e}")
                failed.append(f"{title}.{name}")
                if os.environ.get("GITHUB_ACTIONS"):
                    print(f"::error::{title}.{name}: {type(e).__name__}: {e}", flush=True)
            finally:
                faulthandler.cancel_dump_traceback_later()
    print(f"\n通过 {total} 项，失败 {len(failed)} 项")
    if failed:
        print("失败项：" + ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
