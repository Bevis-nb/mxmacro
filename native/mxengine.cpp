// ============================================================================
//  mxengine.cpp — 鼠标宏引擎 C++ 核心实现
//  编译：见 native/build.bat / build.sh（x64 与 x86 各一份）
//  依赖：仅 Win32 + C++17 标准库，无第三方库
// ============================================================================
#include "mxengine.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#pragma comment(lib, "user32.lib")
#pragma comment(lib, "winmm.lib")

// ============================== 小工具 =====================================
namespace {

constexpr int kQueueCap = 8192;          // 输入队列容量（2 的幂）
constexpr int64_t kMaxGapClampUs = 2000000; // 裁剪录制间隔上限 2s

FILE* FileOpenUtf8(const char* path, const wchar_t* mode) {
    wchar_t wpath[MAX_PATH * 2] = {0};
    MultiByteToWideChar(CP_UTF8, 0, path, -1, wpath, MAX_PATH * 2 - 1);
    return _wfopen(wpath, mode);
}

int64_t QpcNow() {
    LARGE_INTEGER c;
    QueryPerformanceCounter(&c);
    return c.QuadPart;
}

int64_t QpcFreq() {
    static int64_t f = [] {
        LARGE_INTEGER v;
        QueryPerformanceFrequency(&v);
        return v.QuadPart;
    }();
    return f;
}

double QpcToUs(int64_t ticks) {
    return (double)ticks * 1e6 / (double)QpcFreq();
}

// ---------------------------------------------------------------- 日志
MxLogFn g_log = nullptr;
std::mutex g_log_mu;

void Log(int level, const char* fmt, ...) {
    char buf[1024];
    va_list ap;
    va_start(ap, fmt);
    _vsnprintf_s(buf, sizeof(buf), _TRUNCATE, fmt, ap);
    va_end(ap);
    MxLogFn fn;
    {
        std::lock_guard<std::mutex> lk(g_log_mu);
        fn = g_log;
    }
    if (fn) fn(level, buf);
    if (level <= 2) OutputDebugStringA(buf);
}

// ---------------------------------------------------------------- 统计
struct StatsBlock {
    std::mutex mu;
    uint64_t events_in = 0;
    uint64_t events_dropped = 0;
    uint64_t macro_played = 0;
    uint64_t inject_count = 0;
    double inject_sum_us = 0, inject_max_us = 0;
    double jitter_sum_us = 0, jitter_max_us = 0;
    uint64_t jitter_n = 0;
};

StatsBlock g_stats;

void StatInject(double us) {
    std::lock_guard<std::mutex> lk(g_stats.mu);
    g_stats.inject_count++;
    g_stats.inject_sum_us += us;
    if (us > g_stats.inject_max_us) g_stats.inject_max_us = us;
}

void StatJitter(double us) {
    std::lock_guard<std::mutex> lk(g_stats.mu);
    g_stats.jitter_n++;
    g_stats.jitter_sum_us += us;
    if (us > g_stats.jitter_max_us) g_stats.jitter_max_us = us;
}

// ---------------------------------------------------------------- 随机
uint32_t XorShift() {
    static std::atomic<uint32_t> s{(uint32_t)GetTickCount64() | 1u};
    uint32_t x = s.load(std::memory_order_relaxed);
    x ^= x << 13; x ^= x >> 17; x ^= x << 5;
    s.store(x, std::memory_order_relaxed);
    return x;
}

int RandomInRange(int lo, int hi) {
    if (hi <= lo) return lo;
    return lo + (int)(XorShift() % (uint32_t)(hi - lo + 1));
}

// ---------------------------------------------------------------- 精确等待
// 粗睡每次最多 1ms 并轮询停止标志，最后 1.5ms 用 QPC 自旋补偿。
// 这样长间隔可以及时取消，且停止宏/连发互不影响。
// stop_when_set=true uses a cancellation flag (macro); false uses a running flag (rapid-fire).
void PreciseSleepUs(int64_t us, std::atomic<bool>* stop_flag,
                    bool stop_when_set = true) {
    if (us <= 0) return;
    const int64_t freq = QpcFreq();
    const int64_t target = QpcNow() + (int64_t)((double)us * (double)freq / 1e6);
    const int64_t spin_ticks = (int64_t)(1500.0 * (double)freq / 1e6);
    const auto should_stop = [stop_flag, stop_when_set]() {
        if (!stop_flag) return false;
        const bool value = stop_flag->load(std::memory_order_relaxed);
        return stop_when_set ? value : !value;
    };

    while (true) {
        if (should_stop()) return;
        const int64_t remaining = target - QpcNow();
        if (remaining <= 0) return;
        if (remaining > spin_ticks) {
            const int64_t coarse_ticks = remaining - spin_ticks;
            const int64_t coarse_us = QpcToUs(coarse_ticks);
            const int64_t sleep_us = std::min<int64_t>(1000, coarse_us);
            if (sleep_us > 0) {
                std::this_thread::sleep_for(std::chrono::microseconds(sleep_us));
            } else {
                YieldProcessor();
            }
        } else {
            // 最后阶段用 YieldProcessor 自旋，减少额外调度抖动。
            YieldProcessor();
        }
    }
}

// ============================== 无锁输入队列 ===============================
// SPSC 环形队列：钩子线程写，分发线程读。索引分离避免伪共享。
struct InputQueue {
    alignas(64) std::atomic<uint32_t> head{0};
    alignas(64) std::atomic<uint32_t> tail{0};
    alignas(64) MxEvent buf[kQueueCap];
    alignas(64) std::atomic<uint32_t> dropped{0};

    bool Push(const MxEvent& ev) {
        uint32_t h = head.load(std::memory_order_relaxed);
        uint32_t next = (h + 1) & (kQueueCap - 1);
        if (next == tail.load(std::memory_order_acquire)) {
            dropped.fetch_add(1, std::memory_order_relaxed);
            return false;
        }
        buf[h] = ev;
        head.store(next, std::memory_order_release);
        return true;
    }

    bool Pop(MxEvent* out) {
        uint32_t t = tail.load(std::memory_order_relaxed);
        if (t == head.load(std::memory_order_acquire)) return false;
        *out = buf[t];
        tail.store((t + 1) & (kQueueCap - 1), std::memory_order_release);
        return true;
    }

    uint32_t Used() {
        uint32_t h = head.load(std::memory_order_acquire);
        uint32_t t = tail.load(std::memory_order_acquire);
        return (h - t) & (kQueueCap - 1);
    }
};

InputQueue g_queue;

// Python 可见事件环：分发线程把事件同时推进来，Python 侧 mx_poll_event 排空
struct PyRing {
    alignas(64) std::atomic<uint32_t> head{0};
    alignas(64) std::atomic<uint32_t> tail{0};
    alignas(64) MxEvent buf[256];
    alignas(64) std::atomic<uint32_t> dropped{0};

    void Push(const MxEvent& ev) {
        uint32_t h = head.load(std::memory_order_relaxed);
        uint32_t next = (h + 1) & 255;
        if (next == tail.load(std::memory_order_acquire)) {
            dropped.fetch_add(1, std::memory_order_relaxed);
            return;
        }
        buf[h] = ev;
        head.store(next, std::memory_order_release);
    }
    bool Pop(MxEvent* out) {
        uint32_t t = tail.load(std::memory_order_relaxed);
        if (t == head.load(std::memory_order_acquire)) return false;
        *out = buf[t];
        tail.store((t + 1) & 255, std::memory_order_release);
        return true;
    }
};
PyRing g_pyring;

// ============================== 注入通道 ===================================
struct IChannel {
    virtual ~IChannel() {}
    virtual bool Init(const MxConfig& cfg) = 0;
    virtual void Close() {}
    virtual bool Ok() const = 0;
    virtual void MoveR(int dx, int dy) = 0;
    virtual void MoveTo(int x, int y) = 0;
    virtual void BtnDown(int mask) = 0;
    virtual void BtnUp(int mask) = 0;
    virtual void Wheel(int delta) = 0;
    virtual void KeyDown(int vk) = 0;
    virtual void KeyUp(int vk) = 0;
    virtual void ReleaseAll() = 0;
    virtual const char* Name() const = 0;
    // 该通道是否提供硬件级键盘（否则键盘走 SendInput）
    virtual bool HasKeyboard() const { return false; }
};

// ---------------------------------------------------------------- SendInput
class SendInputChannel : public IChannel {
public:
    bool Init(const MxConfig&) override {
        ok_ = true;
        return true;
    }
    bool Ok() const override { return ok_; }
    const char* Name() const override { return "SendInput"; }

    void MoveR(int dx, int dy) override {
        INPUT in = {0};
        in.type = INPUT_MOUSE;
        in.mi.dx = dx;
        in.mi.dy = dy;
        in.mi.dwFlags = MOUSEEVENTF_MOVE;
        SendInput(1, &in, sizeof(INPUT));
    }

    void MoveTo(int x, int y) override {
        int vw = GetSystemMetrics(SM_XVIRTUALSCREEN);
        int vh = GetSystemMetrics(SM_YVIRTUALSCREEN);
        int w = GetSystemMetrics(SM_CXVIRTUALSCREEN);
        int h = GetSystemMetrics(SM_CYVIRTUALSCREEN);
        if (w <= 0 || h <= 0) return;
        INPUT in = {0};
        in.type = INPUT_MOUSE;
        in.mi.dx = (LONG)(((double)(x - vw) / (double)w) * 65535.0);
        in.mi.dy = (LONG)(((double)(y - vh) / (double)h) * 65535.0);
        in.mi.dwFlags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK;
        SendInput(1, &in, sizeof(INPUT));
    }

    void BtnDown(int mask) override { MouseFlag(mask, false); }
    void BtnUp(int mask) override { MouseFlag(mask, true); }

    void Wheel(int delta) override {
        INPUT in = {0};
        in.type = INPUT_MOUSE;
        in.mi.mouseData = (DWORD)delta;
        in.mi.dwFlags = MOUSEEVENTF_WHEEL;
        SendInput(1, &in, sizeof(INPUT));
    }

    void KeyDown(int vk) override { Key(vk, false); }
    void KeyUp(int vk) override { Key(vk, true); }

    void ReleaseAll() override {
        for (int d = 0; d < 256; ++d) {
            if (GetAsyncKeyState(d) & 0x8000) KeyUp(d);
        }
    }

private:
    void MouseFlag(int mask, bool up) {
        if (mask & MX_BTN_LEFT) {
            INPUT in = {0};
            in.type = INPUT_MOUSE;
            in.mi.dwFlags = up ? MOUSEEVENTF_LEFTUP : MOUSEEVENTF_LEFTDOWN;
            SendInput(1, &in, sizeof(INPUT));
        }
        if (mask & MX_BTN_RIGHT) {
            INPUT in = {0};
            in.type = INPUT_MOUSE;
            in.mi.dwFlags = up ? MOUSEEVENTF_RIGHTUP : MOUSEEVENTF_RIGHTDOWN;
            SendInput(1, &in, sizeof(INPUT));
        }
        if (mask & MX_BTN_MIDDLE) {
            INPUT in = {0};
            in.type = INPUT_MOUSE;
            in.mi.dwFlags = up ? MOUSEEVENTF_MIDDLEUP : MOUSEEVENTF_MIDDLEDOWN;
            SendInput(1, &in, sizeof(INPUT));
        }
        if (mask & (MX_BTN_X1 | MX_BTN_X2)) {
            INPUT in = {0};
            in.type = INPUT_MOUSE;
            in.mi.mouseData = (mask & MX_BTN_X1) ? XBUTTON1 : XBUTTON2;
            in.mi.dwFlags = up ? MOUSEEVENTF_XUP : MOUSEEVENTF_XDOWN;
            SendInput(1, &in, sizeof(INPUT));
        }
    }

    void Key(int vk, bool up) {
        INPUT in = {0};
        in.type = INPUT_KEYBOARD;
        in.ki.wVk = (WORD)vk;
        in.ki.dwFlags = up ? KEYEVENTF_KEYUP : 0;
        SendInput(1, &in, sizeof(INPUT));
    }

    bool ok_ = false;
};

// ---------------------------------------------------------------- 罗技
class LogitechChannel : public IChannel {
public:
    bool Init(const MxConfig& cfg) override {
        Close();
        const char* dll = cfg.logitech_dll[0] ? cfg.logitech_dll : "km_lj.dll";
        wchar_t w[MAX_PATH * 2] = {0};
        MultiByteToWideChar(CP_UTF8, 0, dll, -1, w, MAX_PATH * 2 - 1);
        hmod_ = LoadLibraryW(w);
        if (!hmod_) {
            Log(2, "[logitech] LoadLibrary 失败：%s", dll);
            return false;
        }
        device_open_ = (int (*)())GetProcAddress(hmod_, "device_open");
        device_close_ = (int (*)())GetProcAddress(hmod_, "device_close");
        mouse_down_ = (void (*)(int))GetProcAddress(hmod_, "mouse_down");
        mouse_up_ = (void (*)(int))GetProcAddress(hmod_, "mouse_up");
        move_r_ = (void (*)(int, int, int))GetProcAddress(hmod_, "moveR");
        if (!move_r_) move_r_ = (void (*)(int, int, int))GetProcAddress(hmod_, "mover");
        if (!device_open_ || !mouse_down_ || !move_r_) {
            Log(2, "[logitech] 导出函数缺失，非 km_lj.dll？");
            Close();
            return false;
        }
        ok_ = device_open_() == 1;
        if (!ok_) Log(2, "[logitech] device_open 失败（G HUB / LGS 未安装或未运行）");
        return ok_;
    }

    void Close() override {
        if (hmod_) {
            if (ok_ && device_close_) device_close_();
            FreeLibrary(hmod_);
            hmod_ = nullptr;
        }
        ok_ = false;
    }

    bool Ok() const override { return ok_; }
    const char* Name() const override { return "Logitech"; }

    void MoveR(int dx, int dy) override {
        if (ok_ && move_r_) move_r_(dx, dy, 0);
    }

    void MoveTo(int x, int y) override {
        POINT p;
        GetCursorPos(&p);
        MoveR(x - p.x, y - p.y);
    }

    void BtnDown(int mask) override { Btn(mask, false); }
    void BtnUp(int mask) override { Btn(mask, true); }

    void Wheel(int delta) override {
        // km_lj 未暴露滚轮，退化到 SendInput（不影响鼠标移动走硬件通道）
        INPUT in = {0};
        in.type = INPUT_MOUSE;
        in.mi.mouseData = (DWORD)delta;
        in.mi.dwFlags = MOUSEEVENTF_WHEEL;
        SendInput(1, &in, sizeof(INPUT));
    }

    // km_lj 的键接口是字符串形式，仅支持 a-z / 0-9；其余走 SendInput
    void KeyDown(int vk) override { KeyFallback(vk, false); }
    void KeyUp(int vk) override { KeyFallback(vk, true); }

    void ReleaseAll() override {
        if (!ok_) return;
        for (int m : {1, 2, 3}) if (mouse_up_) mouse_up_(m);
    }

private:
    void Btn(int mask, bool up) {
        if (!ok_) return;
        auto one = [&](int code) {
            if (up) { if (mouse_up_) mouse_up_(code); }
            else    { if (mouse_down_) mouse_down_(code); }
        };
        if (mask & MX_BTN_LEFT) one(1);
        if (mask & MX_BTN_MIDDLE) one(2);
        if (mask & MX_BTN_RIGHT) one(3);
        if (mask & (MX_BTN_X1 | MX_BTN_X2)) {
            // 侧键不在驱动接口里，退化 SendInput
            INPUT in = {0};
            in.type = INPUT_MOUSE;
            in.mi.mouseData = (mask & MX_BTN_X1) ? XBUTTON1 : XBUTTON2;
            in.mi.dwFlags = up ? MOUSEEVENTF_XUP : MOUSEEVENTF_XDOWN;
            SendInput(1, &in, sizeof(INPUT));
        }
    }

    void KeyFallback(int vk, bool up) {
        INPUT in = {0};
        in.type = INPUT_KEYBOARD;
        in.ki.wVk = (WORD)vk;
        in.ki.dwFlags = up ? KEYEVENTF_KEYUP : 0;
        SendInput(1, &in, sizeof(INPUT));
    }

    HMODULE hmod_ = nullptr;
    bool ok_ = false;
    int (*device_open_)() = nullptr;
    int (*device_close_)() = nullptr;
    void (*mouse_down_)(int) = nullptr;
    void (*mouse_up_)(int) = nullptr;
    void (*move_r_)(int, int, int) = nullptr;
};

// ---------------------------------------------------------------- 易键鼠
class YjsChannel : public IChannel {
public:
    bool Init(const MxConfig& cfg) override {
        Close();
        const char* dll = cfg.yjs_dll[0] ? cfg.yjs_dll : "msdk64.dll";
        wchar_t w[MAX_PATH * 2] = {0};
        MultiByteToWideChar(CP_UTF8, 0, dll, -1, w, MAX_PATH * 2 - 1);
        hmod_ = LoadLibraryW(w);
        if (!hmod_) {
            Log(2, "[yjs] LoadLibrary 失败：%s", dll);
            return false;
        }
        M_Open = (void* (*)(int))GetProcAddress(hmod_, "M_Open");
        M_Close = (int (*)(void*))GetProcAddress(hmod_, "M_Close");
        M_MoveR = (int (*)(void*, int, int))GetProcAddress(hmod_, "M_MoveR");
        M_MoveTo = (int (*)(void*, int, int))GetProcAddress(hmod_, "M_MoveTo");
        M_LeftDown = (int (*)(void*))GetProcAddress(hmod_, "M_LeftDown");
        M_LeftUp = (int (*)(void*))GetProcAddress(hmod_, "M_LeftUp");
        M_RightDown = (int (*)(void*))GetProcAddress(hmod_, "M_RightDown");
        M_RightUp = (int (*)(void*))GetProcAddress(hmod_, "M_RightUp");
        M_MiddleDown = (int (*)(void*))GetProcAddress(hmod_, "M_MiddleDown");
        M_MiddleUp = (int (*)(void*))GetProcAddress(hmod_, "M_MiddleUp");
        M_Wheel = (int (*)(void*, int))GetProcAddress(hmod_, "M_MouseWheel");
        M_KeyDown2 = (int (*)(void*, int))GetProcAddress(hmod_, "M_KeyDown2");
        M_KeyUp2 = (int (*)(void*, int))GetProcAddress(hmod_, "M_KeyUp2");
        M_ReleaseMouse = (int (*)(void*))GetProcAddress(hmod_, "M_ReleaseAllMouse");
        M_ReleaseKey = (int (*)(void*))GetProcAddress(hmod_, "M_ReleaseAllKey");
        M_ResUsed = (int (*)(void*, int, int))GetProcAddress(hmod_, "M_ResolutionUsed");
        if (!M_Open || !M_MoveR) {
            Log(2, "[yjs] 导出函数缺失，非 msdk64.dll？");
            Close();
            return false;
        }
        handle_ = M_Open(cfg.yjs_port > 0 ? cfg.yjs_port : 1);
        if (!handle_) {
            Log(2, "[yjs] M_Open 失败：未插盒子 / 端口号不对");
            return false;
        }
        if (M_ResUsed) {
            M_ResUsed(handle_, GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN));
        }
        ok_ = true;
        return true;
    }

    void Close() override {
        if (handle_ && M_Close) {
            if (M_ReleaseMouse) M_ReleaseMouse(handle_);
            if (M_ReleaseKey) M_ReleaseKey(handle_);
            M_Close(handle_);
        }
        handle_ = nullptr;
        ok_ = false;
        if (hmod_) { FreeLibrary(hmod_); hmod_ = nullptr; }
    }

    bool Ok() const override { return ok_ && handle_ != nullptr; }
    const char* Name() const override { return "Yijianshu"; }
    bool HasKeyboard() const override { return M_KeyDown2 != nullptr && M_KeyUp2 != nullptr; }

    void MoveR(int dx, int dy) override {
        if (Ok() && M_MoveR) M_MoveR(handle_, dx, dy);
    }

    void MoveTo(int x, int y) override {
        if (!Ok() || !M_MoveTo) return;
        // 先用盒子绝对移动，失败则用系统坐标算相对位移
        if (M_MoveTo(handle_, x, y) != 0) {
            POINT p; GetCursorPos(&p);
            M_MoveR(handle_, x - p.x, y - p.y);
        }
    }

    void BtnDown(int mask) override { Btn(mask, false); }
    void BtnUp(int mask) override { Btn(mask, true); }

    void Wheel(int delta) override {
        if (Ok() && M_Wheel) M_Wheel(handle_, delta / 120);
    }

    void KeyDown(int vk) override {
        if (Ok() && M_KeyDown2) M_KeyDown2(handle_, vk);
    }
    void KeyUp(int vk) override {
        if (Ok() && M_KeyUp2) M_KeyUp2(handle_, vk);
    }

    void ReleaseAll() override {
        if (!Ok()) return;
        if (M_ReleaseMouse) M_ReleaseMouse(handle_);
        if (M_ReleaseKey) M_ReleaseKey(handle_);
    }

private:
    void Btn(int mask, bool up) {
        if (!Ok()) return;
        if (mask & MX_BTN_LEFT) { up ? (M_LeftUp ? M_LeftUp(handle_) : 0) : (M_LeftDown ? M_LeftDown(handle_) : 0); }
        if (mask & MX_BTN_RIGHT) { up ? (M_RightUp ? M_RightUp(handle_) : 0) : (M_RightDown ? M_RightDown(handle_) : 0); }
        if (mask & MX_BTN_MIDDLE) { up ? (M_MiddleUp ? M_MiddleUp(handle_) : 0) : (M_MiddleDown ? M_MiddleDown(handle_) : 0); }
        if (mask & (MX_BTN_X1 | MX_BTN_X2)) {
            INPUT in = {0};
            in.type = INPUT_MOUSE;
            in.mi.mouseData = (mask & MX_BTN_X1) ? XBUTTON1 : XBUTTON2;
            in.mi.dwFlags = up ? MOUSEEVENTF_XUP : MOUSEEVENTF_XDOWN;
            SendInput(1, &in, sizeof(INPUT));
        }
    }

    HMODULE hmod_ = nullptr;
    void* handle_ = nullptr;
    std::atomic<bool> ok_{false};
    void* (*M_Open)(int) = nullptr;
    int (*M_Close)(void*) = nullptr;
    int (*M_MoveR)(void*, int, int) = nullptr;
    int (*M_MoveTo)(void*, int, int) = nullptr;
    int (*M_LeftDown)(void*) = nullptr;
    int (*M_LeftUp)(void*) = nullptr;
    int (*M_RightDown)(void*) = nullptr;
    int (*M_RightUp)(void*) = nullptr;
    int (*M_MiddleDown)(void*) = nullptr;
    int (*M_MiddleUp)(void*) = nullptr;
    int (*M_Wheel)(void*, int) = nullptr;
    int (*M_KeyDown2)(void*, int) = nullptr;
    int (*M_KeyUp2)(void*, int) = nullptr;
    int (*M_ReleaseMouse)(void*) = nullptr;
    int (*M_ReleaseKey)(void*) = nullptr;
    int (*M_ResUsed)(void*, int, int) = nullptr;
};

} // namespace

// ============================== 引擎全局状态 ===============================
namespace {

struct Engine {
    std::mutex cfg_mu;
    MxConfig cfg{};                 // 受 cfg_mu 保护

    std::atomic<bool> running{false};

    // 通道：active 是当前实际使用的，requested 是用户选择的
    std::mutex ch_mu;
    IChannel* channels[MX_CH_COUNT] = {nullptr, nullptr, nullptr, nullptr};
    std::atomic<int> active_channel{MX_CH_SENDINPUT};

    // 屏蔽表（位图，钩子线程无锁读）
    std::atomic<uint32_t> block_key_bits[8] = {};   // 256 VK
    std::atomic<uint32_t> block_mouse_bits{0};
    std::atomic<bool> block_suspend{false};

    // 钩子
    std::thread hook_thread;
    std::thread kb_thread;
    std::atomic<DWORD> kb_tid{0};
    std::atomic<bool> kb_running{false};
    std::atomic<bool> hook_running{false};
    std::atomic<DWORD> hook_tid{0};
    HHOOK hook_handle = nullptr;

    // 分发线程
    std::thread dispatch_thread;
    std::atomic<bool> dispatch_running{false};

    // 录制
    std::mutex rec_mu;
    std::vector<MxEvent> recorded;
    std::atomic<bool> rec_on{false};
    std::atomic<int64_t> rec_t0{0};      // QPC 起点
    int64_t rec_wall_t0 = 0;

    // 自注入抑制
    std::atomic<int> pending_self{0};
    std::atomic<int64_t> suppress_until{0};

    // 宏
    std::mutex macro_mu;
    std::vector<MxEvent> macro;
    std::thread play_thread;
    std::atomic<bool> playing{false};
    std::atomic<bool> play_stop{false};
    std::atomic<bool> play_pause{false};
    std::atomic<int> play_index{0};
    std::atomic<int> play_loops{0};
    std::atomic<double> play_speed{1.0};

    // 连发
    std::thread rf_thread;
    std::atomic<bool> rf_running{false};
    int rf_vk = 0, rf_btn = 0, rf_period_us = 50000, rf_jitter_us = 0;

    // 速度补偿
    std::mutex speed_mu;
    double sx = 1.0, sy = 1.0;

    // 硬件通道单位换算（校准结果）
    std::mutex cal_mu;
    double logi_px_per_unit = 1.0;
    double yjs_px_per_unit = 1.0;

    std::atomic<uint64_t> events_in{0};
};

Engine g_eng;

// 获取当前通道（无锁快照指针；通道对象在 shutdown 前不销毁）
IChannel* ActiveChannel() {
    int idx = g_eng.active_channel.load(std::memory_order_relaxed);
    if (idx < 0 || idx >= MX_CH_COUNT) idx = MX_CH_SENDINPUT;
    return g_eng.channels[idx];
}

void MarkSelfInjection(int count = 1) {
    g_eng.pending_self.fetch_add(count, std::memory_order_relaxed);
    g_eng.suppress_until.store(QpcNow() + (int64_t)(QpcFreq() * 0.03), std::memory_order_relaxed);
}

struct InjectTimer {
    int64_t start = QpcNow();
    int count = 1;
    explicit InjectTimer(int n = 1) : count(n) { MarkSelfInjection(n); }
    ~InjectTimer() { StatInject(QpcToUs(QpcNow() - start)); }
};

// ---------------------------------------------------------------- 注入封装
inline void DoMoveR(int dx, int dy) {
    double mx, my;
    { std::lock_guard<std::mutex> lk(g_eng.speed_mu); mx = g_eng.sx; my = g_eng.sy; }
    if (mx != 1.0) dx = (int)llround(dx * mx);
    if (my != 1.0) dy = (int)llround(dy * my);
    IChannel* ch = ActiveChannel();
    if (!ch || !ch->Ok()) ch = g_eng.channels[MX_CH_SENDINPUT];
    if (!ch) return;
    InjectTimer t(1);
    ch->MoveR(dx, dy);
}

inline void DoMoveTo(int x, int y) {
    IChannel* ch = ActiveChannel();
    if (!ch || !ch->Ok()) ch = g_eng.channels[MX_CH_SENDINPUT];
    if (!ch) return;
    InjectTimer t(1);
    ch->MoveTo(x, y);
}

inline void DoBtn(int mask, bool up) {
    IChannel* ch = ActiveChannel();
    if (!ch || !ch->Ok()) ch = g_eng.channels[MX_CH_SENDINPUT];
    if (!ch) return;
    int n = 0;
    for (int b = mask; b; b >>= 1) n += (b & 1);
    InjectTimer t(n ? n : 1);
    if (up) ch->BtnUp(mask); else ch->BtnDown(mask);
}

inline void DoWheel(int delta) {
    IChannel* ch = ActiveChannel();
    if (!ch || !ch->Ok()) ch = g_eng.channels[MX_CH_SENDINPUT];
    if (!ch) return;
    InjectTimer t(1);
    ch->Wheel(delta);
}

inline void DoKey(int vk, bool up) {
    IChannel* ch = ActiveChannel();
    if (!ch || !ch->Ok()) ch = g_eng.channels[MX_CH_SENDINPUT];
    // 罗技 km_lj 只有字符串式按键接口，键盘统一走系统通道，行为最可预期
    if (ch && !ch->HasKeyboard()) ch = g_eng.channels[MX_CH_SENDINPUT];
    if (!ch) return;
    InjectTimer t(1);
    if (up) ch->KeyUp(vk); else ch->KeyDown(vk);
}

// ---------------------------------------------------------------- 通道装配
IChannel* MakeChannel(int idx) {
    switch (idx) {
        case MX_CH_LOGITECH: return new LogitechChannel();
        case MX_CH_YJS: return new YjsChannel();
        case MX_CH_SENDINPUT:
        default: return new SendInputChannel();
    }
}

// 通道按需初始化。mx_init 只准备对象，首次选择硬件通道时再真正打开驱动。
bool EnsureChannel(int idx, const MxConfig& cfg) {
    if (idx <= MX_CH_AUTO || idx >= MX_CH_COUNT) return false;
    IChannel*& ch = g_eng.channels[idx];
    if (!ch) ch = MakeChannel(idx);
    if (ch->Ok()) return true;
    return ch->Init(cfg);
}

// 自动模式和硬件初始化失败时的回退顺序：罗技 -> 易键鼠 -> SendInput。
int ResolveAvailableChannel() {
    if (g_eng.channels[MX_CH_LOGITECH] && g_eng.channels[MX_CH_LOGITECH]->Ok()) return MX_CH_LOGITECH;
    if (g_eng.channels[MX_CH_YJS] && g_eng.channels[MX_CH_YJS]->Ok()) return MX_CH_YJS;
    return MX_CH_SENDINPUT;
}

int ResolveChannel(const MxConfig& cfg) {
    if (cfg.channel == MX_CH_SENDINPUT) return MX_CH_SENDINPUT;
    if (cfg.channel == MX_CH_AUTO) return ResolveAvailableChannel();
    if (cfg.channel > MX_CH_AUTO && cfg.channel < MX_CH_COUNT) {
        IChannel* requested = g_eng.channels[cfg.channel];
        if (requested && requested->Ok()) return cfg.channel;
    }
    return ResolveAvailableChannel();
}

// ---------------------------------------------------------------- 低级鼠标钩子
LRESULT CALLBACK MouseProc(int nCode, WPARAM wParam, LPARAM lParam) {
    if (nCode < 0) return CallNextHookEx(nullptr, nCode, wParam, lParam);
    if (!g_eng.running.load(std::memory_order_relaxed)) return CallNextHookEx(nullptr, nCode, wParam, lParam);

    bool block_self = true;
    {
        std::lock_guard<std::mutex> lk(g_eng.cfg_mu);
        block_self = g_eng.cfg.block_injected != 0;
    }

    // 自注入过滤：计数 + 时间窗，双保险
    if (block_self) {
        int p = g_eng.pending_self.load(std::memory_order_relaxed);
        if (p > 0 && QpcNow() <= g_eng.suppress_until.load(std::memory_order_relaxed)) {
            g_eng.pending_self.fetch_sub(1, std::memory_order_relaxed);
            return CallNextHookEx(nullptr, nCode, wParam, lParam);
        }
    }

    auto* ms = reinterpret_cast<MSLLHOOKSTRUCT*>(lParam);
    MxEvent ev{};
    ev.t_us = 0;
    switch (wParam) {
        case WM_MOUSEMOVE:
            ev.type = MX_EV_MOUSE_MOVE;
            ev.a = ms->pt.x; ev.b = ms->pt.y;
            ev.flags = MX_FLAG_ABSOLUTE;
            break;
        case WM_LBUTTONDOWN: ev.type = MX_EV_MOUSE_DOWN; ev.a = MX_BTN_LEFT; break;
        case WM_LBUTTONUP:   ev.type = MX_EV_MOUSE_UP;   ev.a = MX_BTN_LEFT; break;
        case WM_RBUTTONDOWN: ev.type = MX_EV_MOUSE_DOWN; ev.a = MX_BTN_RIGHT; break;
        case WM_RBUTTONUP:   ev.type = MX_EV_MOUSE_UP;   ev.a = MX_BTN_RIGHT; break;
        case WM_MBUTTONDOWN: ev.type = MX_EV_MOUSE_DOWN; ev.a = MX_BTN_MIDDLE; break;
        case WM_MBUTTONUP:   ev.type = MX_EV_MOUSE_UP;   ev.a = MX_BTN_MIDDLE; break;
        case WM_XBUTTONDOWN:
        case WM_XBUTTONUP: {
            WORD xb = HIWORD(ms->mouseData);
            ev.type = (wParam == WM_XBUTTONDOWN) ? MX_EV_MOUSE_DOWN : MX_EV_MOUSE_UP;
            ev.a = (xb == XBUTTON1) ? MX_BTN_X1 : MX_BTN_X2;
            break;
        }
        case WM_MOUSEWHEEL:
            ev.type = MX_EV_MOUSE_WHEEL;
            ev.a = (int)(short)HIWORD(ms->mouseData);
            break;
        default:
            return CallNextHookEx(nullptr, nCode, wParam, lParam);
    }

    // 屏蔽判定：命中则吞掉事件（仍会入队，方便 UI 显示/宏触发）
    if (!g_eng.block_suspend.load(std::memory_order_relaxed)) {
        if (ev.type == MX_EV_MOUSE_DOWN || ev.type == MX_EV_MOUSE_UP) {
            uint32_t bits = g_eng.block_mouse_bits.load(std::memory_order_relaxed);
            if (bits & (uint32_t)ev.a) {
                g_eng.events_in.fetch_add(1, std::memory_order_relaxed);
                g_queue.Push(ev);
                return 1;   // 吞掉
            }
        }
    }

    // 钩子回调里只做入队，绝不阻塞（<1µs）
    g_eng.events_in.fetch_add(1, std::memory_order_relaxed);
    g_queue.Push(ev);
    return CallNextHookEx(nullptr, nCode, wParam, lParam);
}

LRESULT CALLBACK KeyboardProc(int nCode, WPARAM wParam, LPARAM lParam) {
    if (nCode < 0) return CallNextHookEx(nullptr, nCode, wParam, lParam);
    if (!g_eng.running.load(std::memory_order_relaxed))
        return CallNextHookEx(nullptr, nCode, wParam, lParam);

    auto* ks = reinterpret_cast<KBDLLHOOKSTRUCT*>(lParam);
    int vk = (int)ks->vkCode;

    // 鼠标键（左/右/中/侧键1/2）由鼠标钩子统一上报，
    // 键盘钩子这里直接放行，避免同一次点击产生两条事件（会导致双击误判）
    if (vk >= 0x01 && vk <= 0x06)
        return CallNextHookEx(nullptr, nCode, wParam, lParam);

    // 自注入过滤
    bool block_self = true;
    { std::lock_guard<std::mutex> lk(g_eng.cfg_mu); block_self = g_eng.cfg.block_injected != 0; }
    if (block_self) {
        int p = g_eng.pending_self.load(std::memory_order_relaxed);
        if (p > 0 && QpcNow() <= g_eng.suppress_until.load(std::memory_order_relaxed)) {
            g_eng.pending_self.fetch_sub(1, std::memory_order_relaxed);
            return CallNextHookEx(nullptr, nCode, wParam, lParam);
        }
    }

    bool down = (wParam == WM_KEYDOWN || wParam == WM_SYSKEYDOWN);
    MxEvent ev{};
    ev.type = down ? MX_EV_KEY_DOWN : MX_EV_KEY_UP;
    ev.a = vk;
    g_eng.events_in.fetch_add(1, std::memory_order_relaxed);
    g_queue.Push(ev);

    if (!g_eng.block_suspend.load(std::memory_order_relaxed) &&
        vk >= 0 && vk < 256) {
        uint32_t bits = g_eng.block_key_bits[vk >> 5].load(std::memory_order_relaxed);
        if (bits & (1u << (vk & 31))) return 1;   // 吞掉
    }
    return CallNextHookEx(nullptr, nCode, wParam, lParam);
}

void KeyboardThread() {
    g_eng.kb_tid.store(GetCurrentThreadId());
    HINSTANCE inst = GetModuleHandleW(nullptr);
    HHOOK hk = SetWindowsHookExW(WH_KEYBOARD_LL, KeyboardProc, inst, 0);
    if (!hk) {
        Log(0, "[hook] 键盘钩子安装失败，错误码 %lu", GetLastError());
        g_eng.kb_running.store(false);
        return;
    }
    g_eng.kb_running.store(true);
    Log(1, "[hook] 低级键盘钩子已安装");
    MSG msg;
    while (GetMessageW(&msg, nullptr, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    UnhookWindowsHookEx(hk);
    g_eng.kb_running.store(false);
    Log(1, "[hook] 键盘钩子已卸载");
}

void HookThread() {
    g_eng.hook_tid.store(GetCurrentThreadId());
    HINSTANCE inst = GetModuleHandleW(nullptr);
    g_eng.hook_handle = SetWindowsHookExW(WH_MOUSE_LL, MouseProc, inst, 0);
    if (!g_eng.hook_handle) {
        Log(0, "[hook] SetWindowsHookEx 失败，错误码 %lu（可能需管理员权限）", GetLastError());
        g_eng.hook_running.store(false);
        return;
    }
    g_eng.hook_running.store(true);
    Log(1, "[hook] 低级鼠标钩子已安装");
    MSG msg;
    while (GetMessageW(&msg, nullptr, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    UnhookWindowsHookEx(g_eng.hook_handle);
    g_eng.hook_handle = nullptr;
    g_eng.hook_running.store(false);
    Log(1, "[hook] 钩子已卸载");
}

// ---------------------------------------------------------------- 分发线程
void DispatchThread() {
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_ABOVE_NORMAL);
    MxEvent ev;
    LARGE_INTEGER freq;
    QueryPerformanceFrequency(&freq);
    const int64_t tick_us = 1000000 / 1000;  // ~1ms 轮询
    while (g_eng.dispatch_running.load(std::memory_order_relaxed)) {
        bool got = false;
        while (g_queue.Pop(&ev)) {
            got = true;
            g_pyring.Push(ev);
            if (g_eng.rec_on.load(std::memory_order_relaxed)) {
                int64_t t0 = g_eng.rec_t0.load(std::memory_order_relaxed);
                ev.t_us = (int64_t)QpcToUs(QpcNow() - t0);
                std::lock_guard<std::mutex> lk(g_eng.rec_mu);
                if (g_eng.recorded.size() < 2000000) g_eng.recorded.push_back(ev);
            }
        }
        if (!got) {
            // 空转等待：1ms 级别的粗睡，麦克风级的省 CPU
            std::this_thread::sleep_for(std::chrono::microseconds((int)tick_us));
        }
    }
}

// ---------------------------------------------------------------- 宏播放线程
void PlayThread(int loop_count, double speed) {
    {
        std::lock_guard<std::mutex> lk(g_eng.cfg_mu);
        if (g_eng.cfg.timer_priority)
            SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL);
        else
            SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_NORMAL);
    }
    if (speed <= 0.01) speed = 1.0;
    if (speed > 100.0) speed = 100.0;

    std::vector<MxEvent> steps;
    {
        std::lock_guard<std::mutex> lk(g_eng.macro_mu);
        steps = g_eng.macro;
    }
    if (steps.empty()) {
        g_eng.playing.store(false);
        return;
    }

    int loops = 0;
    int64_t freq = QpcFreq();
    while (!g_eng.play_stop.load(std::memory_order_relaxed)) {
        int64_t base = QpcNow();
        int64_t virtual_t = 0;   // 目标时间轴（QPC ticks）

        for (size_t i = 0; i < steps.size(); ++i) {
            if (g_eng.play_stop.load(std::memory_order_relaxed)) break;
            while (g_eng.play_pause.load(std::memory_order_relaxed) &&
                   !g_eng.play_stop.load(std::memory_order_relaxed)) {
                PreciseSleepUs(2000, &g_eng.play_stop);
                base = QpcNow() - virtual_t;   // 暂停期间把基准往后推
            }
            if (g_eng.play_stop.load(std::memory_order_relaxed)) break;

            const MxEvent& ev = steps[i];
            if (ev.type != MX_EV_SLEEP) {
                // t_us 是相对录制起点的绝对时间戳，不是相邻步骤间隔。
                // 直接定位到时间轴上的目标点，避免把累计时间戳重复相加。
                virtual_t = (int64_t)((double)ev.t_us / speed * (double)freq / 1e6);
                int64_t target = base + virtual_t;
                int64_t now = QpcNow();
                if (target > now) {
                    int64_t wait_ticks = target - now;
                    PreciseSleepUs((int64_t)QpcToUs(wait_ticks), &g_eng.play_stop);
                    double jit = QpcToUs(QpcNow() - target);
                    if (jit < 0) jit = -jit;
                    StatJitter(jit);
                }

                int flags = (int)ev.flags;
                switch (ev.type) {
                    case MX_EV_MOUSE_MOVE:
                        if (flags & MX_FLAG_ABSOLUTE) DoMoveTo(ev.a, ev.b);
                        else DoMoveR(ev.a, ev.b);
                        break;
                    case MX_EV_MOUSE_DOWN: DoBtn(ev.a, false); break;
                    case MX_EV_MOUSE_UP:   DoBtn(ev.a, true); break;
                    case MX_EV_MOUSE_WHEEL: DoWheel(ev.a); break;
                    case MX_EV_KEY_DOWN: DoKey(ev.a, false); break;
                    case MX_EV_KEY_UP:   DoKey(ev.a, true); break;
                    default: break;
                }
                g_eng.play_index.store((int)i, std::memory_order_relaxed);
                {
                    std::lock_guard<std::mutex> lk(g_stats.mu);
                    g_stats.macro_played++;
                }
            } else {
                // 显式 SLEEP 步骤：范围延迟每轮重新抽样；等待后重新对齐时间轴，
                // 避免后续事件因"落后于时间轴"而被连环补发（等于没有延时）。
                int sleep_us = std::max(0, ev.a);
                if (ev.flags & MX_FLAG_RANDOM_DELAY) {
                    int sleep_min_ms = sleep_us / 1000;
                    int sleep_max_ms = std::max(sleep_min_ms, ev.b / 1000);
                    sleep_us = RandomInRange(sleep_min_ms, sleep_max_ms) * 1000;
                }
                PreciseSleepUs((int64_t)((double)sleep_us / speed), &g_eng.play_stop);
                base = QpcNow() - virtual_t;
            }
        }

        loops++;
        if (loop_count > 0 && loops >= loop_count) break;
        if (g_eng.play_stop.load(std::memory_order_relaxed)) break;
    }

    // 收尾：松开所有按键，避免卡键
    IChannel* ch = ActiveChannel();
    if (ch && ch->Ok()) ch->ReleaseAll();
    g_eng.playing.store(false);
    g_eng.play_index.store(-1);
    Log(1, "[macro] 播放结束（共 %d 轮）", loops);
}

// ---------------------------------------------------------------- 连发线程
void RapidFireThread() {
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_HIGHEST);
    int64_t freq = QpcFreq();
    int64_t next = QpcNow();
    int period = g_eng.rf_period_us;
    int jitter = g_eng.rf_jitter_us;
    while (g_eng.rf_running.load(std::memory_order_relaxed)) {
        if (g_eng.rf_btn) {
            DoBtn(g_eng.rf_btn, false);
            DoBtn(g_eng.rf_btn, true);
        }
        if (g_eng.rf_vk) {
            DoKey(g_eng.rf_vk, false);
            DoKey(g_eng.rf_vk, true);
        }
        int p = period + (jitter > 0 ? RandomInRange(-jitter, jitter) : 0);
        if (p < 500) p = 500;
        next += (int64_t)((double)p * (double)freq / 1e6);
        int64_t now = QpcNow();
        if (next > now) {
            PreciseSleepUs((int64_t)QpcToUs(next - now), &g_eng.rf_running, false);
        } else if (now - next > freq / 100) {
            next = now + (int64_t)((double)p * (double)freq / 1e6);  // 落后太多则重新对齐
        }
    }
}

// ---------------------------------------------------------------- 文件 IO（.mxm）
constexpr uint32_t kMagic = 0x314D584D;  // 'MXM1'
constexpr uint32_t kVer = 1;

struct FileHeader {
    uint32_t magic;
    uint32_t version;
    uint32_t count;
    uint32_t reserved;
    uint64_t total_us;
};

bool SaveEvents(const char* path, const std::vector<MxEvent>& v) {
    FILE* f = FileOpenUtf8(path, L"wb");
    if (!f) return false;
    FileHeader h{kMagic, kVer, (uint32_t)v.size(), 0, 0};
    if (!v.empty()) h.total_us = (uint64_t)v.back().t_us;
    fwrite(&h, sizeof(h), 1, f);
    if (!v.empty()) fwrite(v.data(), sizeof(MxEvent), v.size(), f);
    fclose(f);
    return true;
}

bool LoadEvents(const char* path, std::vector<MxEvent>* out) {
    FILE* f = FileOpenUtf8(path, L"rb");
    if (!f) return false;
    FileHeader h{};
    if (fread(&h, sizeof(h), 1, f) != 1 || h.magic != kMagic || h.version != kVer) {
        fclose(f);
        return false;
    }
    out->clear();
    out->resize(h.count);
    if (h.count) {
        size_t got = fread(out->data(), sizeof(MxEvent), h.count, f);
        if (got != h.count) { fclose(f); return false; }
    }
    fclose(f);
    return true;
}

} // namespace

// ============================== 对外 C ABI =================================
using namespace std;

extern "C" {

MXAPI const char* mx_version(void) {
    static char buf[32];
    _snprintf_s(buf, sizeof(buf), _TRUNCATE, "%d.%d.%d",
                MX_VERSION_MAJOR, MX_VERSION_MINOR, MX_VERSION_PATCH);
    return buf;
}

// ---------------------------------------------------------------- 生命周期
MXAPI int mx_init(void) {
    if (g_eng.running.exchange(true)) return MX_ERR_STATE;

    // 默认配置
    {
        std::lock_guard<std::mutex> lk(g_eng.cfg_mu);
        MxConfig& c = g_eng.cfg;
        memset(&c, 0, sizeof(c));
        c.channel = MX_CH_AUTO;
        c.hook_enabled = 1;
        c.block_injected = 1;
        c.timer_priority = 1;
        c.random_delay_min_us = 0;
        c.random_delay_max_us = 0;
        c.poll_hz = 1000;
        c.yjs_port = 1;
        strncpy_s(c.logitech_dll, "km_lj.dll", _TRUNCATE);
        strncpy_s(c.yjs_dll, "msdk64.dll", _TRUNCATE);
    }

    // 初始化毫秒级系统定时器（PreciseSleepUs 的粗睡依赖它）
    timeBeginPeriod(1);

    // 建通道：SendInput 总是可用；硬件通道按需尝试
    MxConfig cfg;
    mx_get_config(&cfg);
    {
        std::lock_guard<std::mutex> lk(g_eng.ch_mu);
        for (int i = 0; i < MX_CH_COUNT; ++i) {
            if (i == MX_CH_AUTO) continue;
            if (!g_eng.channels[i]) g_eng.channels[i] = MakeChannel(i);
        }
        // SendInput 必初始化
        g_eng.channels[MX_CH_SENDINPUT]->Init(cfg);
        // 硬件通道：懒初始化（首次切到该通道时再尝试，避免没装驱动的机器报错）
        g_eng.active_channel.store(MX_CH_SENDINPUT);
    }

    // 分发线程
    g_eng.dispatch_running.store(true);
    g_eng.dispatch_thread = std::thread(DispatchThread);

    // 钩子
    if (cfg.hook_enabled) {
        g_eng.hook_thread = std::thread(HookThread);
        g_eng.kb_thread = std::thread(KeyboardThread);
        // 等钩子装好（最多 300ms）
        for (int i = 0; i < 30 && !g_eng.hook_running.load(); ++i)
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }

    // 最终生效通道
    mx_set_channel(cfg.channel);

    Log(1, "[engine] 初始化完成 v%s，通道=%d", mx_version(), g_eng.active_channel.load());
    return MX_OK;
}

MXAPI int mx_shutdown(void) {
    if (!g_eng.running.exchange(false)) return MX_ERR_STATE;

    mx_play_stop();
    mx_rapidfire_stop();

    // 卸载钩子
    if (g_eng.hook_running.load()) {
        DWORD tid = g_eng.hook_tid.load();
        if (tid) PostThreadMessageW(tid, WM_QUIT, 0, 0);
        if (g_eng.hook_thread.joinable()) g_eng.hook_thread.join();
        g_eng.hook_running.store(false);
    }
    if (g_eng.kb_running.load() || g_eng.kb_thread.joinable()) {
        DWORD ktid = g_eng.kb_tid.load();
        if (ktid) PostThreadMessageW(ktid, WM_QUIT, 0, 0);
        if (g_eng.kb_thread.joinable()) g_eng.kb_thread.join();
        g_eng.kb_running.store(false);
    }

    // 停分发线程
    g_eng.dispatch_running.store(false);
    if (g_eng.dispatch_thread.joinable()) g_eng.dispatch_thread.join();

    {
        std::lock_guard<std::mutex> lk(g_eng.ch_mu);
        for (int i = 0; i < MX_CH_COUNT; ++i) {
            if (g_eng.channels[i]) {
                g_eng.channels[i]->ReleaseAll();
                g_eng.channels[i]->Close();
                delete g_eng.channels[i];
                g_eng.channels[i] = nullptr;
            }
        }
    }
    g_eng.active_channel.store(MX_CH_SENDINPUT);

    timeEndPeriod(1);
    Log(1, "[engine] 已关闭");
    return MX_OK;
}

MXAPI int mx_is_running(void) {
    return g_eng.running.load() ? 1 : 0;
}

// ---------------------------------------------------------------- 配置
MXAPI int mx_get_config(MxConfig* out) {
    if (!out) return MX_ERR_PARAM;
    std::lock_guard<std::mutex> lk(g_eng.cfg_mu);
    *out = g_eng.cfg;
    return MX_OK;
}

MXAPI int mx_set_channel(int channel);

MXAPI int mx_set_config(const MxConfig* cfg) {
    if (!cfg) return MX_ERR_PARAM;
    int new_ch = cfg->channel;
    {
        std::lock_guard<std::mutex> lk(g_eng.cfg_mu);
        g_eng.cfg = *cfg;
    }
    if (new_ch >= 0 && new_ch < MX_CH_COUNT) return mx_set_channel(new_ch);
    return MX_OK;
}

MXAPI int mx_set_channel(int channel) {
    if (channel < 0 || channel >= MX_CH_COUNT) return MX_ERR_PARAM;
    MxConfig cfg;
    {
        std::lock_guard<std::mutex> lk(g_eng.cfg_mu);
        // 保留用户的请求值，后续修改其它引擎设置时不要意外切回 AUTO。
        g_eng.cfg.channel = channel;
        cfg = g_eng.cfg;
    }

    std::lock_guard<std::mutex> lk(g_eng.ch_mu);
    int resolved = MX_CH_SENDINPUT;
    if (channel == MX_CH_AUTO) {
        // 自动模式必须实际探测硬件，而不仅仅检查从未初始化的对象。
        if (!EnsureChannel(MX_CH_LOGITECH, cfg))
            EnsureChannel(MX_CH_YJS, cfg);
        resolved = ResolveChannel(cfg);
    } else if (channel == MX_CH_SENDINPUT) {
        resolved = MX_CH_SENDINPUT;
    } else {
        const bool ready = EnsureChannel(channel, cfg);
        if (ready) {
            resolved = channel;
        } else {
            // 不可用时回退到已打开的其它通道或系统 API；调用方可通过
            // 返回值判断原请求是否真正生效，测试按钮不会把回退误报为成功。
            resolved = ResolveAvailableChannel();
            Log(2, "[engine] 通道 %d 初始化失败，回退到 %d", channel, resolved);
        }
    }
    g_eng.active_channel.store(resolved);
    Log(1, "[engine] 通道请求=%d 实际=%d", channel, resolved);
    return resolved;
}

MXAPI int mx_channel_state(int channel) {
    if (channel == MX_CH_SENDINPUT) return 1;
    if (channel < 0 || channel >= MX_CH_COUNT) return 0;
    std::lock_guard<std::mutex> lk(g_eng.ch_mu);
    if (channel == MX_CH_AUTO)
        return ResolveAvailableChannel() != MX_CH_SENDINPUT ? 1 : 0;
    IChannel* ch = g_eng.channels[channel];
    return (ch && ch->Ok()) ? 1 : 0;
}

// 校准：让硬件通道相对移动 100 单位，用系统坐标测实际位移，算出换算系数
MXAPI int mx_calibrate(void) {
    POINT p0, p1;
    int idx = g_eng.active_channel.load();
    IChannel* ch = ActiveChannel();
    if (!ch || !ch->Ok()) return MX_ERR_DRIVER;
    if (idx == MX_CH_SENDINPUT) return MX_OK;  // 系统通道是 1:1

    GetCursorPos(&p0);
    for (int i = 0; i < 10; ++i) ch->MoveR(10, 0);
    Sleep(30);
    GetCursorPos(&p1);
    int measured = p1.x - p0.x;
    if (measured <= 0) return MX_ERR_GENERIC;
    double units = 100.0;
    double px_per_unit = (double)measured / units;
    {
        std::lock_guard<std::mutex> lk(g_eng.cal_mu);
        if (idx == MX_CH_LOGITECH) g_eng.logi_px_per_unit = px_per_unit;
        if (idx == MX_CH_YJS) g_eng.yjs_px_per_unit = px_per_unit;
    }
    Log(1, "[calibrate] 通道 %d：%.3f px/unit", idx, px_per_unit);
    return MX_OK;
}

// ---------------------------------------------------------------- 钩子
MXAPI int mx_hook_start(void) {
    if (!g_eng.running.load()) return MX_ERR_STATE;
    if (g_eng.hook_running.load()) return MX_OK;
    if (g_eng.hook_thread.joinable()) g_eng.hook_thread.join();
    g_eng.hook_thread = std::thread(HookThread);
    if (g_eng.kb_thread.joinable()) g_eng.kb_thread.join();
    g_eng.kb_thread = std::thread(KeyboardThread);
    for (int i = 0; i < 30 && !g_eng.hook_running.load(); ++i)
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    return g_eng.hook_running.load() ? MX_OK : MX_ERR_NO_HOOK;
}

MXAPI int mx_hook_stop(void) {
    if (!g_eng.hook_running.load()) return MX_OK;
    DWORD tid = g_eng.hook_tid.load();
    if (tid) PostThreadMessageW(tid, WM_QUIT, 0, 0);
    if (g_eng.hook_thread.joinable()) g_eng.hook_thread.join();
    g_eng.hook_running.store(false);
    if (g_eng.kb_running.load()) {
        DWORD ktid = g_eng.kb_tid.load();
        if (ktid) PostThreadMessageW(ktid, WM_QUIT, 0, 0);
        if (g_eng.kb_thread.joinable()) g_eng.kb_thread.join();
        g_eng.kb_running.store(false);
    }
    return MX_OK;
}

MXAPI int mx_block_key(int vk, int on) {
    if (vk < 0 || vk >= 256) return MX_ERR_PARAM;
    uint32_t bit = 1u << (vk & 31);
    int idx = vk >> 5;
    uint32_t cur = g_eng.block_key_bits[idx].load();
    g_eng.block_key_bits[idx].store(on ? (cur | bit) : (cur & ~bit));
    return MX_OK;
}

MXAPI int mx_block_mouse(int mask, int on) {
    uint32_t cur = g_eng.block_mouse_bits.load();
    g_eng.block_mouse_bits.store(on ? (cur | (uint32_t)mask) : (cur & ~(uint32_t)mask));
    return MX_OK;
}

MXAPI int mx_block_clear(void) {
    for (auto& b : g_eng.block_key_bits) b.store(0);
    g_eng.block_mouse_bits.store(0);
    return MX_OK;
}

MXAPI int mx_block_suspend(int suspend) {
    g_eng.block_suspend.store(suspend != 0);
    return MX_OK;
}

MXAPI int mx_hook_clear(void) {
    std::lock_guard<std::mutex> lk(g_eng.rec_mu);
    g_eng.recorded.clear();
    return MX_OK;
}

// ---------------------------------------------------------------- 录制
MXAPI int mx_rec_start(void) {
    if (!g_eng.running.load()) return MX_ERR_STATE;
    {
        std::lock_guard<std::mutex> lk(g_eng.rec_mu);
        g_eng.recorded.clear();
    }
    g_eng.rec_t0.store(QpcNow());
    g_eng.rec_on.store(true);
    if (!g_eng.hook_running.load()) mx_hook_start();
    Log(1, "[rec] 开始录制");
    return MX_OK;
}

MXAPI int mx_rec_stop(void) {
    g_eng.rec_on.store(false);
    size_t n;
    { std::lock_guard<std::mutex> lk(g_eng.rec_mu); n = g_eng.recorded.size(); }
    Log(1, "[rec] 停止，共 %zu 条事件", n);
    return (int)n;
}

MXAPI int mx_rec_get_count(void) {
    std::lock_guard<std::mutex> lk(g_eng.rec_mu);
    return (int)g_eng.recorded.size();
}

MXAPI int mx_rec_get(int index, MxEvent* out) {
    if (!out || index < 0) return 0;
    std::lock_guard<std::mutex> lk(g_eng.rec_mu);
    if ((size_t)index >= g_eng.recorded.size()) return 0;
    *out = g_eng.recorded[index];
    return 1;
}

MXAPI int mx_rec_save(const char* path, int trim_gaps) {
    if (!path) return MX_ERR_PARAM;
    std::vector<MxEvent> v;
    {
        std::lock_guard<std::mutex> lk(g_eng.rec_mu);
        if (g_eng.recorded.empty()) return MX_ERR_STATE;
        v = g_eng.recorded;
    }
    if (trim_gaps) {
        // 把过长的空闲间隔压到上限，避免宏里出现几十秒的空等。
        // 用累计偏移量平移后续事件，保证时间轴单调。
        int64_t offset = 0;
        int64_t prev = 0;
        for (auto& e : v) {
            int64_t orig = e.t_us - offset;      // 还原到裁剪前的原始时间
            int64_t gap = orig - prev;
            if (gap > kMaxGapClampUs) {
                offset += gap - kMaxGapClampUs;
                orig = prev + kMaxGapClampUs;
            }
            prev = orig;
            e.t_us = orig;
        }
    }
    return SaveEvents(path, v) ? MX_OK : MX_ERR_GENERIC;
}

MXAPI int mx_rec_load(const char* path) {
    if (!path) return MX_ERR_PARAM;
    std::vector<MxEvent> v;
    if (!LoadEvents(path, &v)) return MX_ERR_NOT_FOUND;
    std::lock_guard<std::mutex> lk(g_eng.rec_mu);
    g_eng.recorded = std::move(v);
    return (int)g_eng.recorded.size();
}

// ---------------------------------------------------------------- 宏
MXAPI int mx_macro_load(const char* path) {
    if (!path) return MX_ERR_PARAM;
    std::vector<MxEvent> v;
    if (!LoadEvents(path, &v)) return MX_ERR_NOT_FOUND;
    std::lock_guard<std::mutex> lk(g_eng.macro_mu);
    g_eng.macro = std::move(v);
    return (int)g_eng.macro.size();
}

MXAPI int mx_macro_set_steps(const MxEvent* steps, int count) {
    if (!steps || count < 0) return MX_ERR_PARAM;
    std::lock_guard<std::mutex> lk(g_eng.macro_mu);
    g_eng.macro.assign(steps, steps + count);
    return count;
}

MXAPI int mx_macro_count(void) {
    std::lock_guard<std::mutex> lk(g_eng.macro_mu);
    return (int)g_eng.macro.size();
}

MXAPI int mx_macro_get(int index, MxEvent* out) {
    if (!out || index < 0) return 0;
    std::lock_guard<std::mutex> lk(g_eng.macro_mu);
    if ((size_t)index >= g_eng.macro.size()) return 0;
    *out = g_eng.macro[index];
    return 1;
}

MXAPI int mx_macro_save(const char* path) {
    if (!path) return MX_ERR_PARAM;
    std::vector<MxEvent> v;
    { std::lock_guard<std::mutex> lk(g_eng.macro_mu); v = g_eng.macro; }
    return SaveEvents(path, v) ? MX_OK : MX_ERR_GENERIC;
}

// ---------------------------------------------------------------- 播放
MXAPI int mx_play_start(int loop_count, double speed) {
    if (!g_eng.running.load()) return MX_ERR_STATE;
    if (g_eng.playing.load()) return MX_ERR_BUSY;
    { std::lock_guard<std::mutex> lk(g_eng.macro_mu); if (g_eng.macro.empty()) return MX_ERR_STATE; }
    g_eng.play_stop.store(false);
    g_eng.play_pause.store(false);
    g_eng.play_index.store(0);
    g_eng.playing.store(true);
    if (g_eng.play_thread.joinable()) g_eng.play_thread.join();
    g_eng.play_thread = std::thread(PlayThread, loop_count, speed);
    return MX_OK;
}

MXAPI int mx_play_stop(void) {
    if (!g_eng.playing.load() && !g_eng.play_thread.joinable()) return MX_OK;
    g_eng.play_stop.store(true);
    g_eng.play_pause.store(false);
    if (g_eng.play_thread.joinable()) g_eng.play_thread.join();
    g_eng.playing.store(false);
    g_eng.play_pause.store(false);
    g_eng.play_index.store(-1);
    return MX_OK;
}

MXAPI int mx_play_pause(int paused) {
    if (!g_eng.playing.load()) return MX_ERR_STATE;
    g_eng.play_pause.store(paused != 0);
    return MX_OK;
}

MXAPI int mx_play_state(void) {
    if (!g_eng.playing.load()) return 0;
    return g_eng.play_pause.load() ? 2 : 1;
}

MXAPI int mx_play_index(void) { return g_eng.play_index.load(); }

// ---------------------------------------------------------------- 直接注入
MXAPI int mx_move_r(int dx, int dy) {
    if (!g_eng.running.load()) return MX_ERR_STATE;
    DoMoveR(dx, dy);
    return MX_OK;
}

MXAPI int mx_move_to(int x, int y) {
    if (!g_eng.running.load()) return MX_ERR_STATE;
    DoMoveTo(x, y);
    return MX_OK;
}

MXAPI int mx_btn_down(int mask) { DoBtn(mask, false); return MX_OK; }
MXAPI int mx_btn_up(int mask)   { DoBtn(mask, true);  return MX_OK; }

MXAPI int mx_click(int mask, int count) {
    if (count <= 0) count = 1;
    for (int i = 0; i < count; ++i) {
        DoBtn(mask, false);
        DoBtn(mask, true);
    }
    return MX_OK;
}

MXAPI int mx_wheel(int delta) { DoWheel(delta); return MX_OK; }
MXAPI int mx_key_down(int vk) { DoKey(vk, false); return MX_OK; }
MXAPI int mx_key_up(int vk)   { DoKey(vk, true);  return MX_OK; }

MXAPI int mx_key_press(int vk, int count) {
    if (count <= 0) count = 1;
    for (int i = 0; i < count; ++i) {
        DoKey(vk, false);
        DoKey(vk, true);
    }
    return MX_OK;
}

MXAPI int mx_release_all(void) {
    IChannel* ch = ActiveChannel();
    if (ch && ch->Ok()) ch->ReleaseAll();
    for (int i = 0; i < MX_CH_COUNT; ++i) {
        IChannel* c = g_eng.channels[i];
        if (c && c != ch && c->Ok()) c->ReleaseAll();
    }
    return MX_OK;
}

// ---------------------------------------------------------------- 连发
MXAPI int mx_rapidfire_start(int vk, int mouse_btn_mask, int period_us, int jitter_us) {
    if (!g_eng.running.load()) return MX_ERR_STATE;
    if (g_eng.rf_running.load()) return MX_ERR_BUSY;
    if (vk <= 0 && mouse_btn_mask <= 0) return MX_ERR_PARAM;
    if (period_us < 500) period_us = 500;
    g_eng.rf_vk = vk;
    g_eng.rf_btn = mouse_btn_mask;
    g_eng.rf_period_us = period_us;
    g_eng.rf_jitter_us = jitter_us < 0 ? 0 : jitter_us;
    g_eng.rf_running.store(true);
    if (g_eng.rf_thread.joinable()) g_eng.rf_thread.join();
    g_eng.rf_thread = std::thread(RapidFireThread);
    return MX_OK;
}

MXAPI int mx_rapidfire_stop(void) {
    if (!g_eng.rf_running.load()) return MX_OK;
    g_eng.rf_running.store(false);
    if (g_eng.rf_thread.joinable()) g_eng.rf_thread.join();
    return MX_OK;
}

MXAPI int mx_set_speed(double x_mult, double y_mult) {
    if (x_mult <= 0 || y_mult <= 0) return MX_ERR_PARAM;
    std::lock_guard<std::mutex> lk(g_eng.speed_mu);
    g_eng.sx = x_mult;
    g_eng.sy = y_mult;
    return MX_OK;
}

// ---------------------------------------------------------------- 统计
MXAPI int mx_get_stats(MxStats* out) {
    if (!out) return MX_ERR_PARAM;
    memset(out, 0, sizeof(*out));
    {
        std::lock_guard<std::mutex> lk(g_stats.mu);
        out->macro_played = g_stats.macro_played;
        out->inject_count = g_stats.inject_count;
        out->inject_avg_us = g_stats.inject_count ? g_stats.inject_sum_us / g_stats.inject_count : 0;
        out->inject_max_us = g_stats.inject_max_us;
        out->timer_jitter_avg_us = g_stats.jitter_n ? g_stats.jitter_sum_us / g_stats.jitter_n : 0;
        out->timer_jitter_max_us = g_stats.jitter_max_us;
    }
    out->events_in = g_eng.events_in.load();
    out->events_dropped = g_queue.dropped.load();
    out->queue_used = g_queue.Used();
    out->queue_cap = kQueueCap;
    out->hook_ok = g_eng.hook_running.load() ? 1 : 0;
    out->channel_active = g_eng.active_channel.load();
    return MX_OK;
}

MXAPI int mx_reset_stats(void) {
    std::lock_guard<std::mutex> lk(g_stats.mu);
    g_stats.events_in = 0;
    g_stats.events_dropped = 0;
    g_stats.macro_played = 0;
    g_stats.inject_count = 0;
    g_stats.inject_sum_us = 0;
    g_stats.inject_max_us = 0;
    g_stats.jitter_sum_us = 0;
    g_stats.jitter_max_us = 0;
    g_stats.jitter_n = 0;
    g_eng.events_in.store(0);
    g_queue.dropped.store(0);
    return MX_OK;
}

// ---------------------------------------------------------------- 事件轮询
MXAPI int mx_poll_event(MxEvent* out) {
    if (!out) return 0;
    return g_pyring.Pop(out) ? 1 : 0;
}

MXAPI int mx_poll_dropped(void) {
    return (int)g_pyring.dropped.load();
}

// ---------------------------------------------------------------- 日志
MXAPI int mx_set_log_callback(MxLogFn fn) {
    std::lock_guard<std::mutex> lk(g_log_mu);
    g_log = fn;
    return MX_OK;
}

} // extern "C"
