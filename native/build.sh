#!/usr/bin/env bash
# ============================================================================
#  MX Macro 引擎构建脚本（Linux/macOS 交叉编译到 Windows）
#  优先用 zig（无需安装 MSVC，一条命令出 64/32 位 DLL）
#  用法: ./build.sh
# ============================================================================
set -euo pipefail
cd "$(dirname "$0")"

find_zig() {
    if command -v zig >/dev/null 2>&1; then echo zig; return; fi
    # pip install ziglang 后的路径
    for py in python3 python /tmp/tc/bin/python; do
        p=$("$py" -c 'import ziglang,os;print(os.path.dirname(ziglang.__file__))' 2>/dev/null || true)
        if [ -n "${p:-}" ] && [ -x "$p/zig" ]; then echo "$p/zig"; return; fi
    done
    echo ""
}

ZIG=$(find_zig)
if [ -z "$ZIG" ]; then
    echo "找不到 zig。安装方式： pip install ziglang   （或从 ziglang.org 下载）"
    exit 1
fi

mkdir -p prebuilt
FLAGS=(-std=c++17 -O2 -shared -DMXENGINE_EXPORTS)

echo "=== mxengine64.dll ==="
"$ZIG" c++ -target x86_64-windows-gnu "${FLAGS[@]}" \
    -o prebuilt/mxengine64.dll mxengine.cpp -luser32 -lwinmm

echo "=== mxengine32.dll ==="
"$ZIG" c++ -target x86-windows-gnu "${FLAGS[@]}" \
    -o prebuilt/mxengine32.dll mxengine.cpp -luser32 -lwinmm

echo
ls -la prebuilt/*.dll
