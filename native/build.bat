@echo off
REM ===========================================================================
REM  MX Macro 引擎构建脚本（Windows / MSVC）
REM  用法：双击运行，或在 "x64 Native Tools Command Prompt" 里执行
REM  产物：native\prebuilt\mxengine64.dll（x64）与 mxengine32.dll（x86）
REM ===========================================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"

where cl >nul 2>nul
if errorlevel 1 (
    echo [错误] 找不到 cl.exe（MSVC 编译器）。
    echo        请从开始菜单打开 "x64 Native Tools Command Prompt for VS"，
    echo        然后在本目录执行 build.bat
    pause
    exit /b 1
)

if not exist prebuilt mkdir prebuilt

echo === 构建 mxengine64.dll ===
cl /nologo /std:c++17 /O2 /EHsc /MD /LD /DMXENGINE_EXPORTS ^
   mxengine.cpp /Fe:prebuilt\mxengine64.dll /Fo:prebuilt\ ^
   /link user32.lib winmm.lib
if errorlevel 1 goto fail

echo === 构建 mxengine32.dll ===
REM 需要开一个 x86 的命令行窗口，或改用 /arch:SSE2 交叉到 32 位
if defined VCINSTALLDIR (
    setlocal
    call "%VCINSTALLDIR%\Auxiliary\Build\vcvars32.bat" >nul 2>nul
    cl /nologo /std:c++17 /O2 /EHsc /MD /LD /DMXENGINE_EXPORTS ^
       mxengine.cpp /Fe:prebuilt\mxengine32.dll /Fo:prebuilt\x86\ ^
       /link user32.lib winmm.lib
    endlocal
) else (
    echo [跳过] 未检测到 vcvars32.bat，仅构建了 64 位。
)

echo.
echo 构建完成：
dir /b prebuilt\*.dll
echo.
echo 也可以直接用 zig 交叉编译（无需安装 VS）：
echo   zig c++ -target x86_64-windows-gnu -std=c++17 -O2 -shared -DMXENGINE_EXPORTS ^
echo           -o prebuilt/mxengine64.dll mxengine.cpp -luser32 -lwinmm
exit /b 0

:fail
echo [失败] 编译出错，请检查上面的输出。
pause
exit /b 1
