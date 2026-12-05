
# Package msdk author: 茶白
# CreateDate: 2023/5/6
# Description: 鼠标操作

import ctypes
from ctypes import c_int, c_void_p, POINTER
from driver.common import device_dll

# 定义HANDLE类型
HANDLE = c_void_p

# 定义函数原型
device_dll.M_LeftClick.argtypes = [c_void_p, c_int]
device_dll.M_LeftClick.restype = c_int

device_dll.M_LeftDoubleClick.argtypes = [c_void_p, c_int]
device_dll.M_LeftDoubleClick.restype = c_int

device_dll.M_LeftDown.argtypes = [c_void_p]
device_dll.M_LeftDown.restype = c_int

device_dll.M_LeftUp.argtypes = [c_void_p]
device_dll.M_LeftUp.restype = c_int

device_dll.M_RightClick.argtypes = [c_void_p, c_int]
device_dll.M_RightClick.restype = c_int

device_dll.M_RightDown.argtypes = [c_void_p]
device_dll.M_RightDown.restype = c_int

device_dll.M_RightUp.argtypes = [c_void_p]
device_dll.M_RightUp.restype = c_int

device_dll.M_MiddleClick.argtypes = [c_void_p, c_int]
device_dll.M_MiddleClick.restype = c_int

device_dll.M_MiddleDown.argtypes = [c_void_p]
device_dll.M_MiddleDown.restype = c_int

device_dll.M_MiddleUp.argtypes = [c_void_p]
device_dll.M_MiddleUp.restype = c_int

device_dll.M_ReleaseAllMouse.argtypes = [c_void_p]
device_dll.M_ReleaseAllMouse.restype = c_int

device_dll.M_MouseKeyState.argtypes = [c_void_p, c_int]
device_dll.M_MouseKeyState.restype = c_int

device_dll.M_MouseWheel.argtypes = [c_void_p, c_int]
device_dll.M_MouseWheel.restype = c_int

device_dll.M_ResetMousePos.argtypes = [c_void_p]
device_dll.M_ResetMousePos.restype = c_int

device_dll.M_MoveR.argtypes = [c_void_p, c_int, c_int]
device_dll.M_MoveR.restype = c_int

device_dll.M_MoveTo.argtypes = [c_void_p, c_int, c_int]
device_dll.M_MoveTo.restype = c_int

device_dll.M_GetCurrMousePos.argtypes = [c_void_p]
device_dll.M_GetCurrMousePos.restype = c_int

device_dll.M_GetCurrMousePosX.argtypes = [c_void_p]
device_dll.M_GetCurrMousePosX.restype = c_int

device_dll.M_GetCurrMousePosY.argtypes = [c_void_p]
device_dll.M_GetCurrMousePosY.restype = c_int

device_dll.M_MoveR2.argtypes = [c_int, c_int]
device_dll.M_MoveR2.restype = c_int

device_dll.M_MoveTo2.argtypes = [c_int, c_int]
device_dll.M_MoveTo2.restype = c_int

device_dll.M_GetCurrMousePos2.argtypes = []
device_dll.M_GetCurrMousePos2.restype = c_int

device_dll.M_ResolutionUsed.argtypes = [c_void_p, c_int, c_int]
device_dll.M_ResolutionUsed.restype = c_int

device_dll.M_MoveTo3.argtypes = [c_void_p, c_int, c_int]
device_dll.M_MoveTo3.restype = c_int

device_dll.M_MoveTo3_D.argtypes = [c_void_p, c_int, c_int]
device_dll.M_MoveTo3_D.restype = c_int

# MLeftClick 左键单击
# 左键在当前位置单击次数
def m_left_click(m_hdl: HANDLE, nbr: int) -> int:
    return device_dll.M_LeftClick(m_hdl, nbr)

# MLeftDoubleClick 左键双击
# 左键在当前位置双击次数
def m_left_double_click(m_hdl: HANDLE, nbr: int) -> int:
    return device_dll.M_LeftDoubleClick(m_hdl, nbr)

# MLeftDown 按下左键不弹起
def m_left_down(m_hdl: HANDLE) -> int:
    return device_dll.M_LeftDown(m_hdl)

# MLeftUp 弹起左键
def m_left_up(m_hdl: HANDLE) -> int:
    return device_dll.M_LeftUp(m_hdl)

# MRightClick 右键单击
# 左键在当前位置单击次数
def m_right_click(m_hdl: HANDLE, nbr: int) -> int:
    return device_dll.M_RightClick(m_hdl, nbr)

# MRightDown 按下右键不弹起
def m_right_down(m_hdl: HANDLE) -> int:
    return device_dll.M_RightDown(m_hdl)

# MRightUp 弹起右键
def m_right_up(m_hdl: HANDLE) -> int:
    return device_dll.M_RightUp(m_hdl)

# MMiddleClick 中键单击
# 左键在当前位置单击次数
def m_middle_click(m_hdl: HANDLE, nbr: int) -> int:
    return device_dll.M_MiddleClick(m_hdl, nbr)

# MMiddleDown 按下中键不弹起
def m_middle_down(m_hdl: HANDLE) -> int:
    return device_dll.M_MiddleDown(m_hdl)

# MMiddleUp 弹起中键
def m_middle_up(m_hdl: HANDLE) -> int:
    return device_dll.M_MiddleUp(m_hdl)

# MReleaseAllMouse 弹起鼠标的所有按键
def m_release_all_mouse(m_hdl: HANDLE) -> int:
    return device_dll.M_ReleaseAllMouse(m_hdl)

# MMouseKeyState 读取鼠标左中右键状态
# MouseKeyCode: 1=左键 2=右键 3=中键
# 返回 0: 弹起状态；1:按下状态；-1: 失败
# 只能读取盒子中鼠标的状态，读取不到实体鼠标的状态
def m_mouse_key_state(m_hdl: HANDLE, mouse_key_code: int) -> int:
    return device_dll.M_MouseKeyState(m_hdl, mouse_key_code)

# MMouseWheel 滚动鼠标滚轮
# Nbr: 滚动量,  为正,向上滚动；为负, 向下滚动
def m_mouse_wheel(m_hdl: HANDLE, nbr: int) -> int:
    return device_dll.M_MouseWheel(m_hdl, nbr)

# MResetMousePos 将鼠标移动到原点(0,0)
# 在出现移动出现异常时，可以用该函数将鼠标复位
def m_reset_mouse_pos(m_hdl: HANDLE) -> int:
    return device_dll.M_ResetMousePos(m_hdl)

# MMoveR 相对移动鼠标
# 从当前位置移动鼠标    x: x方向（横轴）的距离（正:向右; 负值:向左）; y: y方向（纵轴）的距离（正:向下; 负值:向上）
def m_move_r(m_hdl: HANDLE, x: int, y: int) -> int:
    return device_dll.M_MoveR(m_hdl, x, y)

# MMoveTo 移动鼠标到指定坐标
# 移动鼠标到指定坐标     x: x方向（横轴）的坐标; y: y方向（纵轴）的坐标。坐标原点(0, 0)在屏幕左上角
# 注意：如果出现过将鼠标移动的距离超过屏幕大小，再次MoveTo可能会出现无法正确移动到指定坐标的问题，如果出现该问题，需调用ResetMousePos复位
def m_move_to(m_hdl: HANDLE, x: int, y: int) -> int:
    return device_dll.M_MoveTo(m_hdl, x, y)

# MGetCurrMousePos 读取当前鼠标所在坐标  返回坐标在x、y中。
# 注意：该函数必须在执行一次MoveTo或ResetMousePos函数后才能正确执行！
# 注意：如果曾经出现过将鼠标移动的距离超过屏幕大小，这里读取到的坐标值有可能是不正确的！如果出现该问题，需调用ResetMousePos复位
def m_get_curr_mouse_pos(m_hdl: HANDLE) -> tuple:
    ret = device_dll.M_GetCurrMousePos(m_hdl)
    return ret >> 16, ret & 0xffff

# MGetCurrMousePosX 返回当前鼠标坐标X值
def m_get_curr_mouse_pos_x(m_hdl: HANDLE) -> int:
    return device_dll.M_GetCurrMousePosX(m_hdl)

# MGetCurrMousePosY 返回当前鼠标坐标Y值
def m_get_curr_mouse_pos_y(m_hdl: HANDLE) -> int:
    return device_dll.M_GetCurrMousePosY(m_hdl)

# 以下接口仅适用主控机和被控机是同一台电脑的使用方式(单头模块；双头模块的两个USB头都连接到同一台电脑)
# 以下接口将调用系统的API来获取当前鼠标位置，DLL将不记录鼠标移动的位置

# MMoveR2 移动鼠标到指定坐标
# 移动鼠标到指定坐标    x: x方向（横轴）的坐标; y: y方向（纵轴）的坐标。
def m_move_r2(x: int, y: int) -> int:
    return device_dll.M_MoveR2(x, y)

# MMoveTo2 移动鼠标到指定坐标
# 移动鼠标到指定坐标    x: x方向（横轴）的坐标; y: y方向（纵轴）的坐标。坐标原点(0, 0)在屏幕左上角
def m_move_to2(x: int, y: int) -> int:
    return device_dll.M_MoveTo2(x, y)

# MGetCurrMousePos2 读取当前鼠标所在坐标  返回坐标在x、y中。
def m_get_curr_mouse_pos2() -> tuple:
    ret = device_dll.M_GetCurrMousePos2()
    return ret >> 16, ret & 0xffff

# 以下接口将使用绝对移动功能。该功能目前还不能支持安卓

# MResolutionUsed 输入被控机分辨率
# 在使用绝对移动功能前，必须先输入被控机的屏幕分辨率，打开端口获取句柄后，只需要调用一次该接口就可以
# x: x方向（横轴）的坐标; y: y方向（纵轴）的坐标。坐标原点(0, 0)在屏幕左上角
# 返回值如果是-10，表示该盒子不支持绝对移动功能。返回0表示执行正确。可以用该接口判断盒子是否支持绝对移动功能
def m_resolution_used(m_hdl: HANDLE, x: int, y: int) -> int:
    return device_dll.M_ResolutionUsed(m_hdl, x, y)

# MMoveTo3 将鼠标移动到指定坐标。
# 绝对移动功能，鼠标移动到指定位置时，在某些坐标上最大会有±2的误差
# 使用该接口后，可以调用M_GetCurrMousePos读取鼠标位置
def m_move_to3(m_hdl: HANDLE, x: int, y: int) -> int:
    return device_dll.M_MoveTo3(m_hdl, x, y)

# MMoveTo3D 一步到位移动鼠标到指定坐标
# 绝对移动功能，鼠标一步到位移动（没有移动轨迹）到指定位置，在某些坐标上最大会有±2的误差
# 使用该接口后，可以调用M_GetCurrMousePos读取鼠标位置
def m_move_to3_d(m_hdl: HANDLE, x: int, y: int) -> int:
    return device_dll.M_MoveTo3_D(m_hdl, x, y)
