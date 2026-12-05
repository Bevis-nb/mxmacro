
# Package msdk author: 茶白
# CreateDate: 2023/5/6
# Description: 键盘操作函数

import ctypes
from ctypes import c_int, c_void_p, c_char_p, c_wchar_p, POINTER
from driver.common import device_dll

# 定义HANDLE类型
HANDLE = c_void_p

# 定义函数原型
device_dll.M_KeyPress.argtypes = [c_void_p, c_int, c_int]
device_dll.M_KeyPress.restype = c_int

device_dll.M_KeyDown.argtypes = [c_void_p, c_int]
device_dll.M_KeyDown.restype = c_int

device_dll.M_KeyUp.argtypes = [c_void_p, c_int]
device_dll.M_KeyUp.restype = c_int

device_dll.M_KeyState.argtypes = [c_void_p, c_int]
device_dll.M_KeyState.restype = c_int

device_dll.M_KeyPress2.argtypes = [c_void_p, c_int, c_int]
device_dll.M_KeyPress2.restype = c_int

device_dll.M_KeyDown2.argtypes = [c_void_p, c_int]
device_dll.M_KeyDown2.restype = c_int

device_dll.M_KeyUp2.argtypes = [c_void_p, c_int]
device_dll.M_KeyUp2.restype = c_int

device_dll.M_KeyState2.argtypes = [c_void_p, c_int]
device_dll.M_KeyState2.restype = c_int

device_dll.M_ReleaseAllKey.argtypes = [c_void_p]
device_dll.M_ReleaseAllKey.restype = c_int

device_dll.M_NumLockLedState.argtypes = [c_void_p]
device_dll.M_NumLockLedState.restype = c_int

device_dll.M_CapsLockLedState.argtypes = [c_void_p]
device_dll.M_CapsLockLedState.restype = c_int

device_dll.M_ScrollLockLedState.argtypes = [c_void_p]
device_dll.M_ScrollLockLedState.restype = c_int

device_dll.M_KeyInputString.argtypes = [c_void_p, c_char_p, c_int]
device_dll.M_KeyInputString.restype = c_int

device_dll.M_KeyInputStringGBK.argtypes = [c_void_p, c_char_p, c_int]
device_dll.M_KeyInputStringGBK.restype = c_int

device_dll.M_KeyInputStringUnicode.argtypes = [c_void_p, c_wchar_p, c_int]
device_dll.M_KeyInputStringUnicode.restype = c_int

# 以下接口采用的HidKeyCode是USB键盘的KeyCode，不是windows的KeyCode，新开发程序不建议再使用

# MKeyPress 单击(按下后立刻弹起)按键
# 单击(按下后立刻弹起)按键  //HidKeyCode: 键盘码; Nbr: 按下次数
def m_key_press(hdl: HANDLE, hid_key_code: int, nbr: int) -> int:
    return device_dll.M_KeyPress(hdl, hid_key_code, nbr)

# MKeyDown 按下按键
# 按下按键  //HidKeyCode: 键盘码
def m_key_down(hdl: HANDLE, hid_key_code: int) -> int:
    return device_dll.M_KeyDown(hdl, hid_key_code)

# MKeyUp 弹起按键
# 弹起按键  //HidKeyCode: 键盘码
def m_key_up(hdl: HANDLE, hid_key_code: int) -> int:
    return device_dll.M_KeyUp(hdl, hid_key_code)

# MKeyState 按键状态
# 按键状态  //HidKeyCode: 键盘码
def m_key_state(hdl: HANDLE, hid_key_code: int) -> int:
    return device_dll.M_KeyState(hdl, hid_key_code)

# MKeyPress2 单击(按下后立刻弹起)按键
# 单击(按下后立刻弹起)按键  //KeyCode: 键盘码; Nbr: 按下次数
def m_key_press2(hdl: HANDLE, key_code: int, nbr: int) -> int:
    return device_dll.M_KeyPress2(hdl, key_code, nbr)

# MKeyDown2 按下按键
# 按下按键  //KeyCode: 键盘码
def m_key_down2(hdl: HANDLE, key_code: int) -> int:
    return device_dll.M_KeyDown2(hdl, key_code)

# MKeyUp2 弹起按键
# 弹起按键  //KeyCode: 键盘码
def m_key_up2(hdl: HANDLE, key_code: int) -> int:
    return device_dll.M_KeyUp2(hdl, key_code)

# MKeyState2 按键状态
# 按键状态  //KeyCode: 键盘码
def m_key_state2(hdl: HANDLE, key_code: int) -> int:
    return device_dll.M_KeyState2(hdl, key_code)

# MReleaseAllKey 释放所有按键
# 释放所有按键
def m_release_all_key(hdl: HANDLE) -> int:
    return device_dll.M_ReleaseAllKey(hdl)

# MNumLockLedState 数字键灯状态
# 数字键灯状态
def m_num_lock_led_state(hdl: HANDLE) -> int:
    return device_dll.M_NumLockLedState(hdl)

# MCapsLockLedState 大小写灯状态
# 大小写灯状态
def m_caps_lock_led_state(hdl: HANDLE) -> int:
    return device_dll.M_CapsLockLedState(hdl)

# MScrollLockLedState 滚动键灯状态
# 滚动键灯状态
def m_scroll_lock_led_state(hdl: HANDLE) -> int:
    return device_dll.M_ScrollLockLedState(hdl)

# MKeyInputString 键盘输入字符串
# 键盘输入字符串  //InputStr: 输入字符串; InputLen: 字符串长度
def m_key_input_string(hdl: HANDLE, input_str: str, input_len: int) -> int:
    return device_dll.M_KeyInputString(hdl, input_str.encode('utf-8'), input_len)

# MKeyInputStringGBK 键盘输入字符串
# 键盘输入字符串  //InputStr: 输入字符串; InputLen: 字符串长度
def m_key_input_string_gbk(hdl: HANDLE, input_str: str, input_len: int) -> int:
    return device_dll.M_KeyInputStringGBK(hdl, input_str.encode('gbk'), input_len)

# MKeyInputStringUnicode 键盘输入字符串
# 键盘输入字符串  //InputStr: 输入字符串; InputLen: 字符串长度
def m_key_input_string_unicode(hdl: HANDLE, input_str: str, input_len: int) -> int:
    return device_dll.M_KeyInputStringUnicode(hdl, input_str, input_len)
