#!/usr/bin/env python3
"""MX Macro 启动入口。

用法：
    python main.py            # 正常启动
    python main.py --admin    # 直接以管理员身份重启（Windows）

依赖：PySide6
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _ensure_pyside():
    try:
        import PySide6  # noqa: F401
        return True
    except ImportError:
        print("缺少依赖 PySide6，请先执行：pip install PySide6")
        return False


if __name__ == "__main__":
    if not _ensure_pyside():
        sys.exit(1)
    from mxmacro.app import main, is_admin, relaunch_as_admin
    if "--admin" in sys.argv and not is_admin():
        if relaunch_as_admin():
            sys.exit(0)
    sys.exit(main())
