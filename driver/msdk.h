// msdk.h : msdk DLL 的主头文件
//

#ifndef  _MSDK_H
#define  _MSDK_H

#ifdef __cplusplus
extern "C" {
#endif

/***********设备操作函数;以下函数中的handle是指M_Open返回的句柄*******/

//打开端口获取句柄;
//n是端口号，无论是双头模块还是单头模块，都是从1开始，依次为2/3/4...，最大126。电脑上插入一个就始终是1；插入n个 端口分别是1、2....n
//使用M_Open接口打开默认vid pid的盒子
HANDLE WINAPI M_Open(int n);
//使用M_Open_VidPid接口可以打开指定vid pid的单头盒子或者双头盒子的主控端。必须保证电脑上只插有一个这种盒子。
HANDLE WINAPI M_Open_VidPid(int vid, int pid);
//关闭端口；在程序退出前再关闭端口; 返回 0: 成功；!0: 失败
int WINAPI M_Close(HANDLE handle);

//获取设备序列号
//     参数:
//         length: 设备序列号的长度(单位: 字节)
//         data: 设备序列号buf(buf由调用该API的应用程序分配)
//     返回 0: 成功；-1: 失败
int WINAPI M_GetDevSn(HANDLE handle, DWORD *length, unsigned char *data);

//写用户数据
//     参数:
//         length: 数据长度(单位: 字节)，不能超过48字节
//         data   : 数据
//     返回 0: 成功；非0: 失败
int WINAPI M_SetUserData(HANDLE handle, DWORD length, unsigned char *data);
//读用户数据
//     参数:
//         length: 数据长度(单位: 字节)，不能超过48字节
//         data   : 数据
//     返回 0: 成功；非0: 失败
int WINAPI M_GetUserData(HANDLE handle, DWORD *length, unsigned char *data);
//验证用户数据 //参数定义同上
int WINAPI M_VerifyUserData(HANDLE handle, DWORD length, unsigned char *data);

//检查盒子是否是可修改VID PID盒子; 返回: 0:是可修改； 其他:不可修改
int WINAPI M_ChkSupportMdy(HANDLE handle);
//检查盒子是否是可修改名称盒子; 返回: 0:是可修改； 其他:不可修改
int WINAPI M_ChkSupportMdyName(HANDLE handle);
int WINAPI M_GetType(HANDLE handle);
int WINAPI M_GetChip(HANDLE handle);
int WINAPI M_GetVer(HANDLE handle);

//设置绝对移动功能: enable=1 打开; =0;关闭
int WINAPI M_SetAbsCfg(HANDLE handle, int enable);
//读取当前绝对移动功能的状态 返回: 1:打开; 0:关闭; 其他: 错误
int WINAPI M_GetAbsCfg(HANDLE handle);

//设置新VID/PID
//  只支持可修改的单头、双头。普通单头、双头不支持
//     参数:
//         mVid: 主控端vid;
//               不能是C216或C217或FFFF;
//               如果是0，表示mVid、mPid不需要更改; mPid的值将被忽略。
//               单头主控端vid尾数必须是0 3 6 9 C F中其中一个数，如C300或C30C
//               双头主控端vid尾数必须是1 4 7 A D中其中一个数，如C301或C30A
//         mPid: 主控端pid;
//               如果mVid=0，该参数将被忽略;
//               不能是0000或FFFF
//         sVid: 被控端vid;
//               如果是单头，该参数将被忽略.
//               不能是C216或C217或FFFF;
//               如果是0，表示sVid、sPid不需要更改; sPid的值将被忽略。
//               双头被控端vid尾数必须是2 5 8 B E中其中一个数，如C302或C30B
//         sVid: 被控端pid;
//               如果是单头，该参数将被忽略.
//               如果sVid=0，该参数将被忽略;
//               不能是0000或FFFF
//     返回  0: 成功；
//           -2：该盒子不支持修改；
//           -10: mVID不符合规则  -11: mPID不符合规则
//           -20: sVID不符合规则  -21: sPID不符合规则
//           其他: 修改失败
int WINAPI M_SetNewVidPid(HANDLE handle, int mVid, int mPid, int sVid, int sPid);
int WINAPI M_GetVidPid(HANDLE handle, int *mVid, int *mPid, int *sVid1, int *sPid1, int *sVid2, int *sPid2);

//写主机名称，单双三头
//     参数:
//         length: 数据长度(单位: 字节)，不能超过8字节
//         data: 数据
//     返回 0: 成功；非0: 失败
int WINAPI M_SetHostName(HANDLE handle, DWORD length, unsigned char *data);
//读主机名称，单双三头
//     参数:
//         length: 数据长度(单位: 字节)，不能超过8字节
//         data: 数据
//     返回 0: 成功；非0: 失败
int WINAPI M_GetHostName(HANDLE handle, DWORD *length, unsigned char *data);
//写从机1名称，双三头
//     参数:
//         length: 数据长度(单位: 字节)，不能超过8字节
//         data: 数据
//     返回 0: 成功；非0: 失败
int WINAPI M_SetSlave1Name(HANDLE handle, DWORD length, unsigned char *data);
//读从机1名称，双三头
//     参数:
//         length: 数据长度(单位: 字节)，不能超过8字节
//         data: 数据
//     返回 0: 成功；非0: 失败
int WINAPI M_GetSlave1Name(HANDLE handle, DWORD *length, unsigned char *data);
//写从机2名称，三头
//     参数:
//         length: 数据长度(单位: 字节)，不能超过8字节
//         data: 数据
//     返回 0: 成功；非0: 失败
int WINAPI M_SetSlave2Name(HANDLE handle, DWORD length, unsigned char *data);
//读从机2名称，三头
//     参数:
//         length: 数据长度(单位: 字节)，不能超过8字节
//         data: 数据
//     返回 0: 成功；非0: 失败
int WINAPI M_GetSlave2Name(HANDLE handle, DWORD *length, unsigned char *data);

//恢复出厂设置
//返回 0: 成功；非0: 失败
int WINAPI M_SetDefault(HANDLE handle);
//强制恢复出厂设置并重启
int WINAPI M_SetDefaultForce(int vid, int pid);
//重启盒子
int WINAPI M_SetReset(HANDLE handle);

int WINAPI M_SetUpdateHost(HANDLE handle);
int WINAPI M_SetUpdateSlave1(HANDLE handle);
int WINAPI M_SetUpdateSlave2(HANDLE handle);

/***********键盘操作函数;以下函数中的handle是指M_Open返回的句柄*******/
/***********以下所有命令返回 0: 成功；-1: 失败*******/
///////////以下接口采用的code是USB键盘的KeyCode，不是windows的KeyCode，新开发程序不建议再使用
//单击(按下后立刻弹起)按键  //code: 键盘码; cnt: 按下次数
int WINAPI M_KeyPress(HANDLE handle, int code, int cnt);
//按下某个按键不弹起        //code: 键盘码
int WINAPI M_KeyDown(HANDLE handle, int code);
//弹起某个按键              //code: 键盘码
int WINAPI M_KeyUp(HANDLE handle, int code);
//读取按键状态              //code: 键盘码 //返回 0: 弹起状态；1:按下状态；-1: 失败(端口未打开)
//使用该接口，不允许手工操作键盘，否则该接口返回值有可能不正确
int WINAPI M_KeyState(HANDLE handle, int code);
///////////以上接口采用的code是USB键盘的KeyCode，不是windows的KeyCode，新开发程序不建议再使用
///////////以下接口采用的KeyCode是windows的KeyCode，新开发程序建议再使用
//单击(按下后立刻弹起)按键  //KeyCode: 键盘码; cnt: 按下次数
int WINAPI M_KeyPress2(HANDLE handle, int KeyCode, int cnt);
//按下某个按键不弹起        //KeyCode: 键盘码
int WINAPI M_KeyDown2(HANDLE handle, int KeyCode);
//弹起某个按键              //KeyCode: 键盘码
int WINAPI M_KeyUp2(HANDLE handle, int KeyCode);
//读取按键状态              //KeyCode: 键盘码 //返回 0: 弹起状态；1:按下状态；-1: 失败(端口未打开)
//使用该接口，不允许手工操作键盘，否则该接口返回值有可能不正确
int WINAPI M_KeyState2(HANDLE handle, int KeyCode);

///////////以上接口采用的KeyCode是windows的KeyCode，新开发程序建议再使用
//弹起所有按键
int WINAPI M_ReleaseAllKey(HANDLE handle);
//读取小键盘NumLock灯的状态 //返回 0:灭；1:亮；-1: 失败
int WINAPI M_NumLockLedState(HANDLE handle);
//读取CapsLock灯的状态 //返回 0:灭；1:亮；-1: 失败
int WINAPI M_CapsLockLedState(HANDLE handle);
//读取ScrollLock灯的状态 //返回 0:灭；1:亮；-1: 失败
int WINAPI M_ScrollLockLedState(HANDLE handle);
//输入一串ASCII字符串，如"ABCdef012,.<>"，在length个字节内将忽略非ASCII字符，  //s: 输入缓冲区首地址; 注意：不支持解析\n\r等转义字符！ length:输出的长度
int WINAPI M_KeyInputString(HANDLE handle, char *s, int length);
//输入一串字符串，支持中文(GBK编码)英文混合，如"啊啊啊ABCdef012,.<>"，在length个字节内将忽略非ASCII和中文字符，  //s: 输入缓冲区首地址; 支持解析\n转义字符！ length:输出的长度
int WINAPI M_KeyInputStringGBK(HANDLE handle, char *s, int length);
//输入一串字符串，支持中文(Unicode编码)英文混合，如"啊啊啊ABCdef012,.<>"，在length个字节内将忽略非ASCII和中文字符，  //s: 输入缓冲区首地址; 支持解析\n转义字符！ length:输出的长度
int WINAPI M_KeyInputStringUnicode(HANDLE handle, char *s, int length);

/***********鼠标操作函数;以下函数中的handle是指M_Open返回的句柄*******/
/***********以下所有命令返回 0: 成功；-1: 失败*******/
//左键单击   //cnt: 左键在当前位置单击次数
int WINAPI M_LeftClick(HANDLE handle, int cnt);
//左键双击   //cnt: 左键在当前位置双击次数
int WINAPI M_LeftDoubleClick(HANDLE handle, int cnt);
//按下左键不弹起
int WINAPI M_LeftDown(HANDLE handle);
//弹起左键
int WINAPI M_LeftUp(HANDLE handle);
//右键单击   //cnt: 左键在当前位置单击次数
int WINAPI M_RightClick(HANDLE handle, int cnt);
//按下右键不弹起
int WINAPI M_RightDown(HANDLE handle);
//弹起右键
int WINAPI M_RightUp(HANDLE handle);
//中键单击   //cnt: 左键在当前位置单击次数
int WINAPI M_MiddleClick(HANDLE handle, int cnt);
//按下中键不弹起
int WINAPI M_MiddleDown(HANDLE handle);
//弹起中键
int WINAPI M_MiddleUp(HANDLE handle);
//弹起鼠标的所有按键
int WINAPI M_ReleaseAllMouse(HANDLE handle);
//读取鼠标左中右键状态   //code: 1=左键 2=右键 3=中键  //返回 0: 弹起状态；1:按下状态；-1: 失败
//只能读取盒子中鼠标的状态，读取不到实体鼠标的状态
int WINAPI M_MouseKeyState(HANDLE handle, int code);
//滚动鼠标滚轮;  cnt: 滚动量,  为正,向上滚动；为负, 向下滚动;
int WINAPI M_MouseWheel(HANDLE handle, int cnt);
//将鼠标移动到原点(0,0)  在出现移动出现异常时，可以用该函数将鼠标复位
int WINAPI M_ResetMousePos(HANDLE handle);
//从当前位置移动鼠标    x: x方向（横轴）的距离（正:向右; 负值:向左）; y: y方向（纵轴）的距离（正:向下; 负值:向上）
int WINAPI M_MoveR(HANDLE handle, int x, int y);
//移动鼠标到指定坐标    x: x方向（横轴）的坐标; y: y方向（纵轴）的坐标。坐标原点(0, 0)在屏幕左上角
//注意：如果出现过将鼠标移动的距离超过屏幕大小，再次MoveTo可能会出现无法正确移动到指定坐标的问题，如果出现该问题，需调用ResetMousePos复位
int WINAPI M_MoveTo(HANDLE handle, int x, int y);
//读取当前鼠标所在坐标  返回坐标在x、y中。
//注意：该函数必须在执行一次MoveTo或ResetMousePos函数后才能正确执行！
//注意：如果曾经出现过将鼠标移动的距离超过屏幕大小，这里读取到的坐标值有可能是不正确的！如果出现该问题，需调用ResetMousePos复位
int WINAPI M_GetCurrMousePos(HANDLE handle, int *x, int *y);
//返回当前鼠标坐标X值
int WINAPI M_GetCurrMousePosX(HANDLE handle); //由于某些语言不支持指针，增加此接口
//返回当前鼠标坐标Y值
int WINAPI M_GetCurrMousePosY(HANDLE handle); //由于某些语言不支持指针，增加此接口

////////以下接口仅适用主控机和被控机是同一台电脑的使用方式(单头模块；双头模块的两个USB头都连接到同一台电脑)
////////以下接口将调用系统的API来获取当前鼠标位置，DLL将不记录鼠标移动的位置
//移动鼠标到指定坐标    x: x方向（横轴）的坐标; y: y方向（纵轴）的坐标。
int WINAPI M_MoveR2(HANDLE handle, int x, int y);
//移动鼠标到指定坐标    x: x方向（横轴）的坐标; y: y方向（纵轴）的坐标。坐标原点(0, 0)在屏幕左上角
int WINAPI M_MoveTo2(HANDLE handle, int x, int y);
//读取当前鼠标所在坐标  返回坐标在x、y中。
int WINAPI M_GetCurrMousePos2(int *x, int *y);

////////以下接口将使用绝对移动功能。该功能目前还不能支持安卓
//输入被控机分辨率
//  在使用绝对移动功能前，必须先输入被控机的屏幕分辨率，打开端口获取句柄后，只需要调用一次该接口就可以
//  x: x方向（横轴）的坐标; y: y方向（纵轴）的坐标。坐标原点(0, 0)在屏幕左上角
//  返回值如果是-10，表示该盒子不支持绝对移动功能。返回0表示执行正确。可以用该接口判断盒子是否支持绝对移动功能
int WINAPI M_ResolutionUsed(HANDLE handle, int x, int y);
//将鼠标移动到指定坐标。
//  绝对移动功能，鼠标移动到指定位置时，在某些坐标上最大会有±2的误差
//  使用该接口后，可以调用M_GetCurrMousePos读取鼠标位置
int WINAPI M_MoveTo3(HANDLE handle, int x, int y);
//一步到位将鼠标移动到指定坐标。
//  使用绝对移动功能，鼠标一步到位移动（没有移动轨迹）到指定位置，在某些坐标上最大会有±2的误差
//  使用该接口后，可以调用M_GetCurrMousePos读取鼠标位置
int WINAPI M_MoveTo3_D(HANDLE handle, int x, int y);

int WINAPI M_MoveR_D(HANDLE handle, int x, int y);
int WINAPI M_MoveTo_D(HANDLE handle, int x, int y);
int WINAPI M_MoveR2_D(HANDLE handle, int x, int y);
int WINAPI M_MoveTo2_D(HANDLE handle, int x, int y);

/*******************通用操作函数****************************/
//延时指定时间  time:单位ms
int WINAPI M_Delay(int time);
//在指定的最小最大值之间延时随机时间  min:最小延时时间; max: 最大延时时间 （单位：ms）
int WINAPI M_DelayRandom(int min, int max);
//在最小最大值之间取随机数
int WINAPI M_RandDomNbr(int min, int max);

#ifdef __cplusplus
}
#endif
#endif