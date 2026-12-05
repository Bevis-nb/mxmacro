
# Package msdk author: 茶白
# CreateDate: 2023/5/6
# Description: 通用操作函数

import ctypes
from ctypes import c_int, c_uint32, c_void_p

# MSuccess 表示调用成功的返回值。
MSuccess = 0

# 加载DLL
import os
# 获取当前脚本所在目录
current_dir = os.path.dirname(os.path.abspath(__file__))
# 构建DLL的完整路径
dll_path = os.path.join(current_dir, "msdk64.dll")
device_dll = ctypes.CDLL(dll_path)

# 定义函数原型
device_dll.M_Delay.argtypes = [c_int]
device_dll.M_Delay.restype = c_int

device_dll.M_DelayRandom.argtypes = [c_int, c_int]
device_dll.M_DelayRandom.restype = c_int

device_dll.M_RandDomNbr.argtypes = [c_int, c_int]
device_dll.M_RandDomNbr.restype = c_int

# MDelay 延迟
# 延时指定时间  time:单位ms
def m_delay(time: int) -> int:
    return device_dll.M_Delay(time)

# MDelayRandom 随机延迟
# 在指定的最小最大值之间延时随机时间  Min_time:最小延时时间; Max_time: 最大延时时间 （单位：ms）
def m_delay_random(min_time: int, max_time: int) -> int:
    return device_dll.M_DelayRandom(min_time, max_time)

# MRandDomNbr 随机数
# 在最小最大值之间取随机数
def m_rand_dom_nbr(min_v: int, max_v: int) -> int:
    return device_dll.M_RandDomNbr(min_v, max_v)
