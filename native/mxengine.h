// ============================================================================
//  mxengine.h — 鼠标宏引擎 C++ 核心（对外 C ABI，供 Python ctypes 调用）
// ----------------------------------------------------------------------------
//  设计要点（为什么它比 Rog 类厂商软件快）：
//   1. 一切热路径都在 C++ 里：低级鼠标钩子(WH_MOUSE_LL) + QPC 高精度定时线程
//      + 硬件级注入。Python 只做界面，热路径上零 Python 调用。
//   2. 事件时间戳用 QPC（微秒），不依赖 GetTickCount 的 15.6ms 粒度。
//   3. 定时线程用 1ms 系统定时器 + QPC 自旋补偿，抖动通常在几十微秒级。
//   4. 输入队列是无锁环形缓冲 + 独立分发线程，钩子回调只做入队（<1µs），
//      绝不阻塞系统输入链（罗技 G HUB 在这一点上经常拖慢系统输入）。
//   5. 三通道注入可热切换：0=自动(硬件优先回退) 1=罗技 2=易键鼠 3=SendInput。
//   6. 批量注入：一次循环内多次注入合并调用，减少跨进程/跨线程开销。
// ============================================================================
#pragma once

#include <windows.h>
#include <stdint.h>

#ifdef MXENGINE_EXPORTS
#define MXAPI __declspec(dllexport)
#else
#define MXAPI __declspec(dllimport)
#endif

#ifdef __cplusplus
extern "C" {
#endif

// ---------------------------------------------------------------- 版本 / 错误
#define MX_VERSION_MAJOR 1
#define MX_VERSION_MINOR 0
#define MX_VERSION_PATCH 0

// 返回码
enum {
    MX_OK = 0,
    MX_ERR_GENERIC = -1,
    MX_ERR_PARAM = -2,
    MX_ERR_STATE = -3,          // 引擎未启动 / 已启动
    MX_ERR_NOT_FOUND = -4,
    MX_ERR_DRIVER = -5,         // 通道初始化失败
    MX_ERR_BUSY = -6,
    MX_ERR_NO_HOOK = -7,        // 需要管理员权限跑钩子
};

// 通道
enum {
    MX_CH_AUTO = 0,             // 自动：硬件驱动优先，失败回退 SendInput
    MX_CH_LOGITECH = 1,         // 罗技（km_lj.dll，device_open/moveR/mouse_down...）
    MX_CH_YJS = 2,              // 易键鼠（msdk64.dll，M_Open/M_MoveR/...）
    MX_CH_SENDINPUT = 3,        // 系统 SendInput
    MX_CH_COUNT = 4,
};

// 事件类型（录制 / 宏步骤共用）
enum {
    MX_EV_MOUSE_MOVE = 1,       // a = x, b = y, flags & MX_FLAG_ABSOLUTE
    MX_EV_MOUSE_DOWN = 2,       // a = 按键位掩码
    MX_EV_MOUSE_UP = 3,
    MX_EV_MOUSE_WHEEL = 4,      // a = 滚动量（120 的倍数）
    MX_EV_KEY_DOWN = 5,         // a = 虚拟键码
    MX_EV_KEY_UP = 6,
    MX_EV_SLEEP = 7,            // 固定：a=延时微秒；随机：a/b=最小/最大微秒
    MX_EV_TEXT = 8,             // a = 字符串句柄（预留）
};

enum {
    MX_FLAG_ABSOLUTE = 0x0001,  // 坐标为屏幕绝对坐标
    MX_FLAG_RANDOM_DELAY = 0x0002, // EV_SLEEP 在 a/b 范围内逐轮随机等待
};

// 按键位掩码（鼠标）
enum {
    MX_BTN_LEFT = 0x01,
    MX_BTN_RIGHT = 0x02,
    MX_BTN_MIDDLE = 0x04,
    MX_BTN_X1 = 0x08,
    MX_BTN_X2 = 0x10,
};

// ---------------------------------------------------------------- 数据结构
#pragma pack(push, 8)

// 录制到的一条原始事件
typedef struct MxEvent {
    uint32_t type;      // MX_EV_*
    uint32_t flags;     // MX_FLAG_*
    int32_t  a;         // 主参数（x / 按键掩码 / 滚轮 / 键码）
    int32_t  b;         // 次参数（y）
    int64_t  t_us;      // 相对录制起点的时间戳（微秒）
    uint32_t reserved;
} MxEvent;

// 播放统计
typedef struct MxStats {
    uint64_t events_in;         // 钩子入队事件数
    uint64_t events_dropped;    // 队列溢出丢弃数
    uint64_t macro_played;      // 播放过的宏步数
    uint64_t inject_count;      // 注入次数
    double   inject_avg_us;     // 平均注入耗时
    double   inject_max_us;     // 最大注入耗时
    double   timer_jitter_avg_us;
    double   timer_jitter_max_us;
    double   queue_avg_us;      // 入队耗时
    int32_t  channel_active;    // 当前实际使用的通道
    int32_t  hook_ok;
    uint32_t queue_used;
    uint32_t queue_cap;
} MxStats;

// 引擎配置
typedef struct MxConfig {
    int32_t  channel;           // MX_CH_*
    int32_t  hook_enabled;      // 是否安装低级鼠标钩子
    int32_t  block_injected;    // 钩子是否忽略自己注入的事件（默认 1）
    int32_t  timer_priority;    // 定时线程优先级（0=默认 1=最高）
    int32_t  random_delay_min_us;
    int32_t  random_delay_max_us;
    int32_t  poll_hz;           // 宏播放轮询频率（默认 1000）
    int32_t  yjs_port;          // 易键鼠端口号（默认 1）
    char     logitech_dll[MAX_PATH];
    char     yjs_dll[MAX_PATH];
} MxConfig;

#pragma pack(pop)

// ---------------------------------------------------------------- 版本信息
MXAPI const char* mx_version(void);

// ---------------------------------------------------------------- 生命周期
MXAPI int  mx_init(void);
MXAPI int  mx_shutdown(void);
MXAPI int  mx_is_running(void);

// ---------------------------------------------------------------- 配置 / 通道
MXAPI int  mx_get_config(MxConfig* out);
MXAPI int  mx_set_config(const MxConfig* cfg);
MXAPI int  mx_set_channel(int channel);              // 热切换通道
MXAPI int  mx_channel_state(int channel);            // 1=可用 0=不可用
MXAPI int  mx_calibrate(void);                       // 硬件通道坐标校准

// ---------------------------------------------------------------- 钩子
MXAPI int  mx_hook_start(void);
MXAPI int  mx_hook_stop(void);
MXAPI int  mx_hook_clear(void);                      // 清空录制缓冲

// 兼容旧版的显式输入屏蔽 API；程序触发绑定默认始终透传物理输入。
MXAPI int  mx_block_key(int vk, int on);
MXAPI int  mx_block_mouse(int mask, int on);
MXAPI int  mx_block_clear(void);
MXAPI int  mx_block_suspend(int suspend);            // 录制期间暂停屏蔽

// ---------------------------------------------------------------- 录制
MXAPI int  mx_rec_start(void);
MXAPI int  mx_rec_stop(void);
MXAPI int  mx_rec_get_count(void);
// 取第 index 条事件；成功返回 1，越界返回 0
MXAPI int  mx_rec_get(int index, MxEvent* out);
// 把录制缓冲导出为宏文件（二进制 .mxm）
MXAPI int  mx_rec_save(const char* path, int trim_gaps);
MXAPI int  mx_rec_load(const char* path);            // 读回录制缓冲

// ---------------------------------------------------------------- 宏播放
// path 可以是 .mxm；steps/steps_count 可直接给内存里的步骤（二者取其一）
MXAPI int  mx_macro_load(const char* path);
MXAPI int  mx_macro_set_steps(const MxEvent* steps, int count);
MXAPI int  mx_macro_count(void);
MXAPI int  mx_macro_get(int index, MxEvent* out);
MXAPI int  mx_macro_save(const char* path);

MXAPI int  mx_play_start(int loop_count, double speed);  // loop_count<=0 无限
MXAPI int  mx_play_stop(void);
MXAPI int  mx_play_pause(int paused);
MXAPI int  mx_play_state(void);                      // 0停 1播放 2暂停
MXAPI int  mx_play_index(void);                      // 当前步

// ---------------------------------------------------------------- 直接注入
MXAPI int  mx_move_r(int dx, int dy);
MXAPI int  mx_move_to(int x, int y);
MXAPI int  mx_btn_down(int mask);
MXAPI int  mx_btn_up(int mask);
MXAPI int  mx_click(int mask, int count);            // 连点 count 次
MXAPI int  mx_wheel(int delta);
MXAPI int  mx_key_down(int vk);
MXAPI int  mx_key_up(int vk);
MXAPI int  mx_key_press(int vk, int count);
MXAPI int  mx_release_all(void);

// ---------------------------------------------------------------- 连发 / 瞄准补偿
// 按住 vk 期间以 period_us 为周期反复下发（rapid fire）
MXAPI int  mx_rapidfire_start(int vk, int mouse_btn_mask, int period_us, int jitter_us);
MXAPI int  mx_rapidfire_stop(void);
// 单轴灵敏度补偿：把物理位移缩放到与以录制的 sensitivity 一致
MXAPI int  mx_set_speed(double x_mult, double y_mult);

// ---------------------------------------------------------------- 统计
MXAPI int  mx_get_stats(MxStats* out);
MXAPI int  mx_reset_stats(void);

// ---------------------------------------------------------------- 事件轮询
// 取一条"Python 可见"的事件（供宏触发、OSD、按键重映射使用）。
// 有事件返回 1 并填充 out；无事件返回 0。
MXAPI int  mx_poll_event(MxEvent* out);
MXAPI int  mx_poll_dropped(void);

// ---------------------------------------------------------------- 日志
typedef void (__cdecl *MxLogFn)(int level, const char* msg);
MXAPI int  mx_set_log_callback(MxLogFn fn);

#ifdef __cplusplus
}
#endif
