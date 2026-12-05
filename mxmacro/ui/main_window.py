"""主窗口：录制 / 宏库 / 编辑器 / 触发绑定 / 脚本 / 性能 / 设置 / 日志。"""
from __future__ import annotations

import os
import time

from PySide6.QtCore import Qt, QTimer, Signal, QSize
from PySide6.QtGui import QAction, QColor, QCursor, QFont, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
    QPushButton, QSizeGrip, QSpinBox, QSplitter, QTabWidget, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget, QAbstractItemView,
)

from ..engine import (
    BTN_NAMES, CH_AUTO, CH_LOGITECH, CH_SENDINPUT, CH_YJS, CHANNEL_NAMES,
    EV_KEY_DOWN, EV_KEY_UP, EV_MOUSE_DOWN, EV_MOUSE_MOVE, EV_MOUSE_UP,
    EV_MOUSE_WHEEL, EV_SLEEP, MxEvent, EngineError, EngineUnavailable,
)
from ..keys import describe, vk_name
from ..profiles import Paths, Profile, ProfileStore, MacroInfo, WindowRule
from ..script_engine import ScriptRunner, check_syntax
from ..trigger import ActionType, Binding, Gesture, TriggerManager, is_mouse_binding
from .theme import QSS, ACCENT, BORDER, ERR, OK, PANEL, TEXT, TEXT_DIM, WARN
from .widgets import HotkeyBox, LabeledSlider, LogView, StatusDot, TitleBar


CHANNEL_ITEMS = [
    ("自动（硬件优先，失败回退系统）", CH_AUTO),
    ("罗技 G HUB 驱动（km_lj.dll）", CH_LOGITECH),
    ("易键鼠硬件盒子（msdk64.dll）", CH_YJS),
    ("系统 SendInput（最通用）", CH_SENDINPUT),
]

GESTURE_ITEMS = [
    ("单击", Gesture.TAP),
    ("双击", Gesture.DOUBLE_TAP),
    ("三连击", Gesture.TRIPLE_TAP),
    ("长按", Gesture.HOLD),
    ("按住循环（连发）", Gesture.TURBO),
    ("按住开始", Gesture.HOLD_START),
    ("长按松开", Gesture.HOLD_RELEASE),
]

ACTION_ITEMS = [
    ("播放宏（N 次）", ActionType.PLAY_MACRO),
    ("循环播放（开关式）", ActionType.TOGGLE_MACRO),
    ("启动连发", ActionType.RAPID_FIRE),
    ("发送组合键", ActionType.SEND_KEYS),
    ("切换配置档案", ActionType.SWITCH_PROFILE),
    ("启用/暂停宏总开关", ActionType.ENGINE_TOGGLE),
    ("运行脚本函数", ActionType.RUN_SCRIPT),
    ("仅提示", ActionType.TELL_USER),
]


class MainWindow(QMainWindow):
    def __init__(self, engine, store: ProfileStore, paths: Paths):
        super().__init__()
        self.engine = engine
        self.store = store
        self.paths = paths
        self.profile: Profile = store.load(store.load_settings().get("profile", "default"))
        self.current_macro: str = ""
        self.macro_events: list[MxEvent] = []
        self.recording_marker = 0
        self._really_quit = False
        self._ui_ready = False
        self._driver_test_state = None

        self.setWindowTitle("MX Macro")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.resize(1240, 820)
        self.setMinimumSize(1080, 700)

        self.log_view: LogView | None = None
        self.trigger = TriggerManager(engine, self)
        self.trigger.set_script_hook(self._run_script_by_name)
        self.trigger.set_profile_hook(self._switch_profile)
        self.trigger.action_fired.connect(self._on_action_fired)

        self._build_ui()
        self._load_profile_into_ui()
        self.trigger.start()
        self._start_timers()

        engine.set_logger(lambda lvl, msg: self.log(msg, lvl))
        self._ui_ready = True
        self.log(f"引擎 v{engine.version} 就绪 · 通道 {CHANNEL_NAMES.get(engine.active_channel, '?')}", 3)

    # ==================================================================== UI
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.title_bar = TitleBar(self, "MX Macro", "鼠标宏引擎 · Pro")
        self.title_bar.minimize_clicked.connect(self.showMinimized)
        self.title_bar.maximize_clicked.connect(self._toggle_max)
        self.title_bar.close_clicked.connect(self.close)
        outer.addWidget(self.title_bar)

        body = QWidget()
        body_lay = QHBoxLayout(body)
        body_lay.setContentsMargins(12, 10, 12, 10)
        body_lay.setSpacing(10)

        # ---------- 左侧：常驻控制 ----------
        left = QWidget()
        left.setFixedWidth(268)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(8)

        ll.addWidget(self._build_status_group())
        ll.addWidget(self._build_channel_group())
        ll.addWidget(self._build_macro_play_group())
        ll.addWidget(self._build_profile_group())
        ll.addStretch(1)
        body_lay.addWidget(left)

        # ---------- 右侧：分页 ----------
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_record_page(), "录制 / 宏库")
        self.tabs.addTab(self._build_editor_page(), "宏编辑器")
        self.tabs.addTab(self._build_binding_page(), "触发绑定")
        self.tabs.addTab(self._build_script_page(), "脚本")
        self.tabs.addTab(self._build_perf_page(), "性能")
        self.tabs.addTab(self._build_settings_page(), "设置")
        self.tabs.addTab(self._build_log_page(), "日志")
        body_lay.addWidget(self.tabs, 1)

        outer.addWidget(body, 1)

        # 状态栏
        bar = QWidget()
        bar.setFixedHeight(26)
        bar.setStyleSheet(f"background:#0F172A; border-top:1px solid {BORDER};")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 0, 8, 0)
        bl.setSpacing(10)
        self.dot = StatusDot()
        bl.addWidget(self.dot)
        self.status_text = QLabel("就绪")
        self.status_text.setStyleSheet(f"color:{TEXT_DIM}; font-size:11px;")
        bl.addWidget(self.status_text)
        bl.addStretch(1)
        self.perf_text = QLabel("轮询 — ms")
        self.perf_text.setStyleSheet(f"color:{TEXT_DIM}; font-size:11px;")
        bl.addWidget(self.perf_text)
        grip = QSizeGrip(bar)
        bl.addWidget(grip, 0, Qt.AlignRight)
        outer.addWidget(bar)

        QShortcut(QKeySequence("F5"), self, activated=self.start_record)
        QShortcut(QKeySequence("F6"), self, activated=self.stop_record)
        QShortcut(QKeySequence("F7"), self, activated=self.play_macro)
        QShortcut(QKeySequence("F8"), self, activated=self.stop_play)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save_macro)

    def _toggle_max(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    # ---------------------------------------------------------------- 状态
    def _build_status_group(self):
        g = QGroupBox("● 运行状态")
        lay = QVBoxLayout(g)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(6)
        self.lbl_engine = QLabel("引擎：初始化中…")
        self.lbl_engine.setObjectName("BigValue")
        lay.addWidget(self.lbl_engine)
        self.lbl_channel = QLabel("通道：—")
        self.lbl_channel.setStyleSheet(f"color:{TEXT_DIM};")
        lay.addWidget(self.lbl_channel)
        self.lbl_hook = QLabel("钩子：—")
        self.lbl_hook.setStyleSheet(f"color:{TEXT_DIM};")
        lay.addWidget(self.lbl_hook)

        row = QHBoxLayout()
        self.btn_resume = QPushButton("暂停宏")
        self.btn_resume.clicked.connect(self._toggle_pause)
        row.addWidget(self.btn_resume)
        self.btn_panic = QPushButton("紧急停止")
        self.btn_panic.setObjectName("Danger")
        self.btn_panic.clicked.connect(self.panic_stop)
        row.addWidget(self.btn_panic)
        lay.addLayout(row)
        return g

    # ---------------------------------------------------------------- 通道
    def _build_channel_group(self):
        g = QGroupBox("🖱 输入通道")
        lay = QVBoxLayout(g)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(6)
        self.combo_channel = QComboBox()
        for text, val in CHANNEL_ITEMS:
            self.combo_channel.addItem(text, val)
        self.combo_channel.currentIndexChanged.connect(self._on_channel_changed)
        lay.addWidget(self.combo_channel)

        hint = QLabel("自动模式：硬件通道可用则用硬件，否则回退系统 API")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.lbl_ch_state = QLabel("驱动状态：—")
        self.lbl_ch_state.setStyleSheet(f"color:{TEXT_DIM}; font-size:11px;")
        lay.addWidget(self.lbl_ch_state)

        row = QHBoxLayout()
        row.addStretch(1)
        self.btn_calib = QPushButton("校准")
        self.btn_calib.setFixedWidth(64)
        self.btn_calib.setToolTip("测出硬件通道的位移换算系数，让宏移动距离更准")
        self.btn_calib.clicked.connect(self._calibrate)
        row.addWidget(self.btn_calib)
        self.btn_test_move = QPushButton("模拟移动")
        self.btn_test_move.setFixedWidth(82)
        self.btn_test_move.setToolTip(
            "使用当前选择的通道短暂移动鼠标并尝试恢复原位；"
            "硬件驱动不可用时不会用系统 API 冒充成功。"
        )
        self.btn_test_move.clicked.connect(self._simulate_driver_move)
        row.addWidget(self.btn_test_move)
        lay.addLayout(row)
        return g

    # ---------------------------------------------------------------- 宏播放
    def _build_macro_play_group(self):
        g = QGroupBox("▶ 宏 playback")
        lay = QVBoxLayout(g)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(6)

        self.chk_osd = QCheckBox("显示操作提示（OSD）")
        self.chk_osd.setChecked(True)
        lay.addWidget(self.chk_osd)

        row = QHBoxLayout()
        lbl = QLabel("速度")
        lbl.setStyleSheet(f"color:{TEXT_DIM};")
        row.addWidget(lbl)
        self.spin_speed = QDoubleSpinBox()
        self.spin_speed.setRange(0.1, 20.0)
        self.spin_speed.setSingleStep(0.05)
        self.spin_speed.setValue(1.0)
        self.spin_speed.setSuffix(" ×")
        row.addWidget(self.spin_speed, 1)
        lay.addLayout(row)

        row2 = QHBoxLayout()
        lbl2 = QLabel("循环")
        lbl2.setStyleSheet(f"color:{TEXT_DIM};")
        row2.addWidget(lbl2)
        self.spin_loops = QSpinBox()
        self.spin_loops.setRange(0, 99999)
        self.spin_loops.setValue(1)
        self.spin_loops.setSpecialValueText("无限")
        row2.addWidget(self.spin_loops, 1)
        lay.addLayout(row2)

        prow = QHBoxLayout()
        self.btn_play = QPushButton("▶ 播放 (F7)")
        self.btn_play.setObjectName("Primary")
        self.btn_play.clicked.connect(self.play_macro)
        prow.addWidget(self.btn_play)
        self.btn_stop_play = QPushButton("■ (F8)")
        self.btn_stop_play.clicked.connect(self.stop_play)
        prow.addWidget(self.btn_stop_play)
        lay.addLayout(prow)
        return g

    # ---------------------------------------------------------------- 档案
    def _build_profile_group(self):
        g = QGroupBox("📁 配置档案")
        lay = QVBoxLayout(g)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(6)
        self.combo_profile = QComboBox()
        self.combo_profile.currentTextChanged.connect(self._on_profile_combo)
        lay.addWidget(self.combo_profile)

        row = QHBoxLayout()
        b_new = QPushButton("新建")
        b_new.clicked.connect(self._new_profile)
        b_dup = QPushButton("复制")
        b_dup.clicked.connect(self._dup_profile)
        b_del = QPushButton("删除")
        b_del.setObjectName("Danger")
        b_del.clicked.connect(self._del_profile)
        for b in (b_new, b_dup, b_del):
            row.addWidget(b)
        lay.addLayout(row)

        hint = QLabel("按前台窗口自动切换见「设置」页")
        hint.setObjectName("Hint")
        lay.addWidget(hint)
        return g

    # ---------------------------------------------------------------- 录制页
    def _build_record_page(self):
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(8)

        rec = QGroupBox("⏺ 鼠标宏录制")
        rl = QVBoxLayout(rec)
        rl.setContentsMargins(12, 10, 12, 12)
        rl.setSpacing(8)

        self.rec_hint = QLabel(
            "F5 开始 / F6 停止。录制监听的是系统级输入（鼠标移动、按键、滚轮），"
            "建议先清空再录。"
        )
        self.rec_hint.setWordWrap(True)
        self.rec_hint.setObjectName("Hint")
        rl.addWidget(self.rec_hint)

        rrow = QHBoxLayout()
        self.btn_rec = QPushButton("⏺ 开始录制 (F5)")
        self.btn_rec.setObjectName("Primary")
        self.btn_rec.clicked.connect(self.start_record)
        rrow.addWidget(self.btn_rec)
        self.btn_rec_stop = QPushButton("⏹ 停止 (F6)")
        self.btn_rec_stop.clicked.connect(self.stop_record)
        self.btn_rec_stop.setEnabled(False)
        rrow.addWidget(self.btn_rec_stop)
        rl.addLayout(rrow)

        self.lbl_rec_info = QLabel("未开始录制")
        self.lbl_rec_info.setStyleSheet(f"color:{TEXT_DIM}; font-size:11px;")
        rl.addWidget(self.lbl_rec_info)

        self.chk_trim = QCheckBox("自动裁剪超长空闲间隔（>2s 压到 2s）")
        self.chk_trim.setChecked(True)
        rl.addWidget(self.chk_trim)

        nrow = QHBoxLayout()
        nrow.addWidget(QLabel("保存为"))
        self.edit_macro_name = QLineEdit()
        self.edit_macro_name.setPlaceholderText("宏名称，例如 spray_ak")
        nrow.addWidget(self.edit_macro_name, 1)
        self.btn_save_macro = QPushButton("💾 保存到宏库")
        self.btn_save_macro.clicked.connect(self.save_macro)
        nrow.addWidget(self.btn_save_macro)
        rl.addLayout(nrow)
        ll.addWidget(rec)

        # 宏库
        lib = QGroupBox("🗂 宏库")
        libl = QVBoxLayout(lib)
        libl.setContentsMargins(12, 10, 12, 12)
        libl.setSpacing(6)
        self.list_macros = QListWidget()
        self.list_macros.setAlternatingRowColors(True)
        self.list_macros.itemDoubleClicked.connect(lambda it: self.load_macro(it.text()))
        libl.addWidget(self.list_macros, 1)

        brow = QHBoxLayout()
        b_load = QPushButton("载入并播放")
        b_load.clicked.connect(lambda: self.load_macro(self.list_macros.currentItem().text()
                                                       if self.list_macros.currentItem() else ""))
        brow.addWidget(b_load)
        b_del = QPushButton("删除")
        b_del.setObjectName("Danger")
        b_del.clicked.connect(self._delete_macro)
        brow.addWidget(b_del)
        b_imp = QPushButton("导入…")
        b_imp.clicked.connect(self._import_macro)
        brow.addWidget(b_imp)
        b_exp = QPushButton("导出…")
        b_exp.clicked.connect(self._export_macro)
        brow.addWidget(b_exp)
        libl.addLayout(brow)
        ll.addWidget(lib, 1)

        lay.addWidget(left, 1, Qt.AlignTop)

        # 右侧：录制到的原始事件预览
        prev = QGroupBox("👁 录制预览（原始事件）")
        pl = QVBoxLayout(prev)
        pl.setContentsMargins(12, 10, 12, 12)
        self.table_rec = QTableWidget(0, 4)
        self.table_rec.setHorizontalHeaderLabels(["#", "时间 (ms)", "类型", "内容"])
        self.table_rec.verticalHeader().setVisible(False)
        self.table_rec.setAlternatingRowColors(True)
        self.table_rec.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table_rec.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.table_rec.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        pl.addWidget(self.table_rec, 1)

        srow = QHBoxLayout()
        self.chk_merge = QCheckBox("压缩：合并连续移动 + 去抖动")
        self.chk_merge.setChecked(True)
        srow.addWidget(self.chk_merge)
        srow.addStretch(1)
        b_edit = QPushButton("在编辑器中打开 →")
        b_edit.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        srow.addWidget(b_edit)
        pl.addLayout(srow)
        lay.addWidget(prev, 2)
        return page

    # ---------------------------------------------------------------- 编辑器页
    def _build_editor_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        head = QHBoxLayout()
        self.lbl_edit_title = QLabel("未载入宏")
        self.lbl_edit_title.setObjectName("BigValue")
        head.addWidget(self.lbl_edit_title)
        head.addStretch(1)

        b_add = QPushButton("＋ 插入步骤")
        b_add.clicked.connect(self._add_step)
        head.addWidget(b_add)
        b_del = QPushButton("－ 删除选中")
        b_del.clicked.connect(self._del_step)
        head.addWidget(b_del)
        b_up = QPushButton("↑ 上移")
        b_up.clicked.connect(lambda: self._move_step(-1))
        head.addWidget(b_up)
        b_dn = QPushButton("↓ 下移")
        b_dn.clicked.connect(lambda: self._move_step(1))
        head.addWidget(b_dn)
        b_merge = QPushButton("压缩")
        b_merge.clicked.connect(self._compress_events)
        head.addWidget(b_merge)
        b_save = QPushButton("💾 保存")
        b_save.setObjectName("Primary")
        b_save.clicked.connect(self.save_macro)
        head.addWidget(b_save)
        lay.addLayout(head)

        self.table_edit = QTableWidget(0, 4)
        self.table_edit.setHorizontalHeaderLabels(["#", "间隔/延时 (ms)", "类型", "参数"])
        self.table_edit.verticalHeader().setVisible(False)
        self.table_edit.setAlternatingRowColors(True)
        self.table_edit.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.table_edit.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table_edit.itemChanged.connect(self._on_edit_item_changed)
        lay.addWidget(self.table_edit, 1)

        row = QHBoxLayout()
        self.spin_delay = QSpinBox()
        self.spin_delay.setRange(0, 600000)
        self.spin_delay.setValue(50)
        self.spin_delay.setSuffix(" ms")
        row.addWidget(QLabel("插入延时："))
        row.addWidget(self.spin_delay)
        b_delay = QPushButton("在选中后插入延时")
        b_delay.clicked.connect(self._insert_sleep)
        row.addWidget(b_delay)
        row.addStretch(1)
        hint = QLabel("双击「间隔」列可直接改时间轴；负值会被夹到 0")
        hint.setObjectName("Hint")
        row.addWidget(hint)
        lay.addLayout(row)
        return page

    # ---------------------------------------------------------------- 绑定页
    def _build_binding_page(self):
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)

        # 左：列表
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.table_bind = QTableWidget(0, 4)
        self.table_bind.setHorizontalHeaderLabels(["按键", "手势", "动作", "参数"])
        self.table_bind.verticalHeader().setVisible(False)
        self.table_bind.setAlternatingRowColors(True)
        self.table_bind.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table_bind.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_bind.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_bind.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table_bind.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table_bind.itemSelectionChanged.connect(self._on_binding_selected)
        ll.addWidget(self.table_bind, 1)

        brow = QHBoxLayout()
        b_add = QPushButton("＋ 新增绑定")
        b_add.clicked.connect(self._new_binding)
        brow.addWidget(b_add)
        b_del = QPushButton("－ 删除")
        b_del.setObjectName("Danger")
        b_del.clicked.connect(self._del_binding)
        brow.addWidget(b_del)
        b_tog = QPushButton("启用/禁用")
        b_tog.clicked.connect(self._toggle_binding)
        brow.addWidget(b_tog)
        brow.addStretch(1)
        ll.addLayout(brow)
        lay.addWidget(left, 3)

        # 右：编辑面板
        right = QGroupBox("绑定详情")
        right.setFixedWidth(330)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 10, 12, 12)
        rl.setSpacing(8)

        rl.addWidget(QLabel("触发按键"))
        self.hk_box = HotkeyBox()
        rl.addWidget(self.hk_box)

        rl.addWidget(QLabel("触发手势"))
        self.combo_gesture = QComboBox()
        for text, g in GESTURE_ITEMS:
            self.combo_gesture.addItem(text, g)
        self.combo_gesture.currentIndexChanged.connect(self._binding_field_changed)
        rl.addWidget(self.combo_gesture)

        rl.addWidget(QLabel("执行动作"))
        self.combo_action = QComboBox()
        for text, a in ACTION_ITEMS:
            self.combo_action.addItem(text, a)
        self.combo_action.currentIndexChanged.connect(self._binding_field_changed)
        rl.addWidget(self.combo_action)

        rl.addWidget(QLabel("目标宏"))
        self.combo_bind_macro = QComboBox()
        self.combo_bind_macro.currentTextChanged.connect(self._binding_field_changed)
        rl.addWidget(self.combo_bind_macro)

        rl.addWidget(QLabel("参数（组合键 / 脚本函数 / 档案名）"))
        self.edit_bind_param = QLineEdit()
        self.edit_bind_param.setPlaceholderText("例如 ctrl+shift+a")
        self.edit_bind_param.editingFinished.connect(self._binding_field_changed)
        rl.addWidget(self.edit_bind_param)

        self.sld_bind_hold = LabeledSlider("长按阈值", 50, 1500, 350, 1.0, " ms", 0)
        self.sld_bind_hold.valueChanged.connect(self._binding_field_changed)
        rl.addWidget(self.sld_bind_hold)
        self.sld_bind_turbo = LabeledSlider("连发间隔", 10, 500, 40, 1.0, " ms", 0)
        self.sld_bind_turbo.valueChanged.connect(self._binding_field_changed)
        rl.addWidget(self.sld_bind_turbo)

        self.chk_bind_swallow = QCheckBox("屏蔽原按键（不漏进游戏）")
        self.chk_bind_swallow.setChecked(True)
        self.chk_bind_swallow.stateChanged.connect(self._binding_field_changed)
        rl.addWidget(self.chk_bind_swallow)

        self.chk_bind_enabled = QCheckBox("启用该绑定")
        self.chk_bind_enabled.setChecked(True)
        self.chk_bind_enabled.stateChanged.connect(self._binding_field_changed)
        rl.addWidget(self.chk_bind_enabled)

        b_apply = QPushButton("应用并保存")
        b_apply.setObjectName("Primary")
        b_apply.clicked.connect(self._apply_binding)
        rl.addWidget(b_apply)
        rl.addStretch(1)
        lay.addWidget(right)

        self._editing_binding = -1
        self._loading_binding = False
        return page

    # ---------------------------------------------------------------- 脚本页
    def _build_script_page(self):
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(6)
        prow = QHBoxLayout()
        self.combo_script = QComboBox()
        self.combo_script.currentTextChanged.connect(self._load_script)
        prow.addWidget(self.combo_script, 1)
        b_new = QPushButton("新建")
        b_new.clicked.connect(self._new_script)
        prow.addWidget(b_new)
        b_save = QPushButton("保存")
        b_save.clicked.connect(self._save_script)
        prow.addWidget(b_save)
        ll.addLayout(prow)

        self.edit_script = QPlainTextEdit()
        self.edit_script.setStyleSheet(
            "background:#080F1C; border:1px solid #1E3A5F; border-radius:8px;"
            "font-family: Consolas, 'Cascadia Mono', monospace; font-size:12px;"
            "color:#E2E8F0; padding:8px;"
        )
        self.edit_script.textChanged.connect(self._check_script_syntax)
        ll.addWidget(self.edit_script, 1)

        srow = QHBoxLayout()
        self.btn_script_run = QPushButton("▶ 运行")
        self.btn_script_run.setObjectName("Primary")
        self.btn_script_run.clicked.connect(self._run_script)
        srow.addWidget(self.btn_script_run)
        self.btn_script_stop = QPushButton("■ 停止")
        self.btn_script_stop.clicked.connect(self._stop_script)
        srow.addWidget(self.btn_script_stop)
        self.lbl_syntax = QLabel("语法：—")
        self.lbl_syntax.setStyleSheet(f"color:{TEXT_DIM};")
        srow.addWidget(self.lbl_syntax, 1)
        ll.addLayout(srow)
        lay.addWidget(left, 2)

        help_box = QGroupBox("语法速查")
        help_box.setFixedWidth(330)
        hl = QVBoxLayout(help_box)
        txt = QPlainTextEdit()
        txt.setReadOnly(True)
        txt.setStyleSheet("background:#0B1220; border:none; font-family:Consolas,monospace;"
                          "font-size:11px; color:#94A3B8;")
        txt.setPlainText(
            "# 变量\n"
            "let n = 5\n"
            "n = n + 1\n\n"
            "# 流程\n"
            "if n > 3 { click }\n"
            "while n < 10 { n = n + 1 }\n"
            "repeat 5 { click right }\n\n"
            "# 鼠标\n"
            "move 10 0          # 相对\n"
            "moveTo 800 600     # 绝对\n"
            "click / click right 3\n"
            "down left / up left\n"
            "wheel 1\n\n"
            "# 键盘\n"
            "key a\n"
            "keydown shift / keyup shift\n"
            "send ctrl+shift+a\n\n"
            "# 时间\n"
            "sleep 100\n"
            "sleepRand 30 80\n\n"
            "# 其它\n"
            "rapid 30 / rapidstop\n"
            "release\n"
            "log \"done\"\n"
            "fn burst(count) {\n"
            "  repeat count { click }\n"
            "}\n"
            "call burst(3)\n"
        )
        hl.addWidget(txt)
        lay.addWidget(help_box)
        self._script_runner: ScriptRunner | None = None
        return page

    # ---------------------------------------------------------------- 性能页
    def _build_perf_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)

        top = QHBoxLayout()
        for title, obj in [("注入耗时均值", "inject_avg"), ("注入耗时峰值", "inject_max"),
                           ("定时抖动均值", "jitter_avg"), ("定时抖动峰值", "jitter_max")]:
            card = QGroupBox(title)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 8, 12, 10)
            v = QLabel("—")
            v.setStyleSheet(f"color:{ACCENT}; font-size:20px; font-weight:800;")
            v.setAlignment(Qt.AlignCenter)
            cl.addWidget(v)
            setattr(self, f"perf_{obj}", v)
            top.addWidget(card)
        lay.addLayout(top)

        g = QGroupBox("实时计数器")
        gl = QGridLayout(g)
        gl.setContentsMargins(12, 10, 12, 12)
        self.perf_labels = {}
        items = [
            ("events_in", "钩子捕获事件"), ("events_dropped", "队列丢弃"),
            ("queue_used", "队列占用"), ("macro_played", "播放步数"),
            ("inject_count", "注入次数"), ("hook_ok", "钩子状态"),
        ]
        for i, (key, label) in enumerate(items):
            gl.addWidget(QLabel(label), i // 3, (i % 3) * 2)
            v = QLabel("—")
            v.setObjectName("BigValue")
            gl.addWidget(v, i // 3, (i % 3) * 2 + 1)
            self.perf_labels[key] = v
        lay.addWidget(g)

        row = QHBoxLayout()
        b_rst = QPushButton("重置统计")
        b_rst.clicked.connect(self._reset_stats)
        row.addWidget(b_rst)
        row.addStretch(1)
        hint = QLabel("注入耗时 < 0.1ms、抖动 < 1ms 属于正常水平；"
                      "抖动偏大时把「设置 → 定时线程优先级」调高")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        row.addWidget(hint, 1)
        lay.addLayout(row)
        lay.addStretch(1)
        return page

    # ---------------------------------------------------------------- 设置页
    def _build_settings_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(10)

        gen = QGroupBox("⚙ 引擎")
        gl = QGridLayout(gen)
        gl.setContentsMargins(12, 10, 12, 12)
        gl.setSpacing(8)

        gl.addWidget(QLabel("触发轮询周期"), 0, 0)
        self.spin_poll = QSpinBox()
        self.spin_poll.setRange(1, 50)
        self.spin_poll.setValue(self.profile.poll_ms)
        self.spin_poll.setSuffix(" ms")
        self.spin_poll.valueChanged.connect(self._apply_engine_settings)
        gl.addWidget(self.spin_poll, 0, 1)

        gl.addWidget(QLabel("易键鼠端口"), 0, 2)
        self.spin_yjs_port = QSpinBox()
        self.spin_yjs_port.setRange(1, 126)
        self.spin_yjs_port.setValue(1)
        self.spin_yjs_port.valueChanged.connect(self._apply_engine_settings)
        gl.addWidget(self.spin_yjs_port, 0, 3)

        self.chk_block_self = QCheckBox("忽略自身注入的事件（防自触发）")
        self.chk_block_self.setChecked(True)
        self.chk_block_self.stateChanged.connect(self._apply_engine_settings)
        gl.addWidget(self.chk_block_self, 1, 0, 1, 2)

        self.chk_prio = QCheckBox("定时线程高优先级（延迟更低）")
        self.chk_prio.setChecked(True)
        self.chk_prio.stateChanged.connect(self._apply_engine_settings)
        gl.addWidget(self.chk_prio, 1, 2, 1, 2)

        gl.addWidget(QLabel("随机延时下限"), 2, 0)
        self.spin_rd_min = QSpinBox()
        self.spin_rd_min.setRange(0, 500)
        self.spin_rd_min.setValue(self.profile.random_delay_min_us)
        self.spin_rd_min.setSuffix(" µs")
        self.spin_rd_min.valueChanged.connect(self._apply_engine_settings)
        gl.addWidget(self.spin_rd_min, 2, 1)

        gl.addWidget(QLabel("随机延时上限"), 2, 2)
        self.spin_rd_max = QSpinBox()
        self.spin_rd_max.setRange(0, 5000)
        self.spin_rd_max.setValue(self.profile.random_delay_max_us)
        self.spin_rd_max.setSuffix(" µs")
        self.spin_rd_max.valueChanged.connect(self._apply_engine_settings)
        gl.addWidget(self.spin_rd_max, 2, 3)
        outer.addWidget(gen)

        # 速度补偿
        sp = QGroupBox("🎯 位移补偿（不同 DPI / 灵敏度下让宏移动距离一致）")
        sl = QVBoxLayout(sp)
        sl.setContentsMargins(12, 10, 12, 12)
        self.sld_mult_x = LabeledSlider("X 倍率", 0.1, 5.0, self.profile.speed_mult_x, 10.0, " ×", 2)
        self.sld_mult_x.valueChanged.connect(self._apply_engine_settings)
        sl.addWidget(self.sld_mult_x)
        self.sld_mult_y = LabeledSlider("Y 倍率", 0.1, 5.0, self.profile.speed_mult_y, 10.0, " ×", 2)
        self.sld_mult_y.valueChanged.connect(self._apply_engine_settings)
        sl.addWidget(self.sld_mult_y)
        outer.addWidget(sp)

        # 窗口规则
        win = QGroupBox("🪟 按前台窗口自动切换档案")
        wl = QVBoxLayout(win)
        wl.setContentsMargins(12, 10, 12, 12)
        self.table_win = QTableWidget(0, 4)
        self.table_win.setHorizontalHeaderLabels(["进程名", "标题关键字", "切换档案", "启用"])
        self.table_win.verticalHeader().setVisible(False)
        self.table_win.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table_win.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table_win.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table_win.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        # 让「启用」列的复选框可以直接点
        self.table_win.cellClicked.connect(self._on_win_cell_clicked)
        wl.addWidget(self.table_win, 1)
        wrow = QHBoxLayout()
        b_addrule = QPushButton("＋ 添加规则")
        b_addrule.clicked.connect(self._add_window_rule)
        wrow.addWidget(b_addrule)
        b_delrule = QPushButton("－ 删除")
        b_delrule.setObjectName("Danger")
        b_delrule.clicked.connect(self._del_window_rule)
        wrow.addWidget(b_delrule)
        b_pick = QPushButton("抓取当前前台窗口")
        b_pick.clicked.connect(self._pick_foreground)
        wrow.addWidget(b_pick)
        wrow.addStretch(1)
        wl.addLayout(wrow)
        outer.addWidget(win, 1)

        outer.addStretch(1)
        return page

    # ---------------------------------------------------------------- 日志页
    def _build_log_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(10, 10, 10, 10)
        self.log_view = LogView()
        lay.addWidget(self.log_view, 1)
        row = QHBoxLayout()
        b_clear = QPushButton("清空")
        b_clear.clicked.connect(self.log_view.clear)
        row.addWidget(b_clear)
        b_copy = QPushButton("复制全部")
        b_copy.clicked.connect(lambda: QApplication.clipboard().setText(self.log_view.toPlainText()))
        row.addWidget(b_copy)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    # ==================================================================== 状态
    def log(self, msg, level=1):
        if self.log_view:
            self.log_view.append_log(level, msg)

    def _start_timers(self):
        self._ui_timer = QTimer(self)
        self._ui_timer.timeout.connect(self._refresh_status)
        self._ui_timer.start(400)
        self._rec_timer = QTimer(self)
        self._rec_timer.timeout.connect(self._refresh_recording)
        self._rec_timer.start(250)

    def _refresh_status(self):
        try:
            st = self.engine.get_stats()
        except Exception:
            return
        ch = st.get("channel_active", CH_SENDINPUT)
        self.lbl_channel.setText(f"通道：{CHANNEL_NAMES.get(ch, ch)}")
        hook = "已安装" if st.get("hook_ok") else "未安装"
        self.lbl_hook.setText(f"钩子：{hook}")
        self.lbl_engine.setText(f"引擎：运行中 v{self.engine.version}")
        self.dot.set_color(OK if st.get("hook_ok") else WARN)
        self.status_text.setText(
            f"{CHANNEL_NAMES.get(ch, ch)} · 队列 {st.get('queue_used', 0)}"
        )
        for key, label in self.perf_labels.items():
            val = st.get(key)
            if key == "hook_ok":
                val = "正常" if val else "异常"
            elif key == "queue_used":
                val = f"{val} / {st.get('queue_cap', 0)}"
            label.setText(str(val))
        for obj, key in [("inject_avg", "inject_avg_us"), ("inject_max", "inject_max_us"),
                         ("jitter_avg", "timer_jitter_avg_us"),
                         ("jitter_max", "timer_jitter_max_us")]:
            v = st.get(key, 0.0)
            getattr(self, f"perf_{obj}").setText(
                f"{v * 1000:.1f} µs" if v < 1 else f"{v / 1000:.2f} ms")
        # 通道可用性
        parts = []
        for val in (CH_LOGITECH, CH_YJS):
            ok = self.engine.channel_available(val)
            short_name = "罗技" if val == CH_LOGITECH else "易键鼠"
            parts.append(f"{short_name} {'✓' if ok else '✗'}")
        self.lbl_ch_state.setText("驱动状态：" + " · ".join(parts))

    def _refresh_recording(self):
        if self.btn_rec_stop.isEnabled():
            n = self.engine.rec_count()
            self.lbl_rec_info.setText(f"录制中：已捕获 {n} 条事件（F6 停止）")
        try:
            self.perf_text.setText(f"轮询 — ms")
        except Exception:
            pass

    # ==================================================================== 通道
    def _on_channel_changed(self, idx):
        if not self._ui_ready:
            return
        val = self.combo_channel.itemData(idx)
        try:
            actual = self.engine.set_channel(val)
            self.profile.channel = val
            self.store.save(self.profile)
            self.log(f"通道切换为 {CHANNEL_NAMES.get(actual, actual)}", 3)
            if val != CH_AUTO and actual != val:
                self.log(f"⚠️ 请求的通道不可用，已回退到 {CHANNEL_NAMES.get(actual, actual)}", 2)
        except EngineError as e:
            self.log(str(e), 0)

    def _calibrate(self):
        try:
            self.engine.calibrate()
            self.log("校准完成", 3)
        except EngineError as e:
            self.log(f"校准失败：{e}", 0)

    @staticmethod
    def _cursor_position():
        pos = QCursor.pos()
        return pos.x(), pos.y()

    @staticmethod
    def _test_move_dx(x):
        """尽量朝屏幕内侧试移，避免光标正好贴在屏幕边缘时测不到位移。"""
        distance = 20
        screens = QApplication.screens()
        if screens:
            left = min(screen.geometry().left() for screen in screens)
            right = max(screen.geometry().right() for screen in screens)
            if x + distance > right and x - distance >= left:
                return -distance
        return distance

    @staticmethod
    def _check_move_result(result, where):
        if isinstance(result, int) and result < 0:
            raise EngineError(result, where)

    def _simulate_driver_move(self):
        """用当前选择的通道做一次短距离鼠标注入，并确认系统坐标确实变化。"""
        if self._driver_test_state is not None:
            return
        if self.btn_rec_stop.isEnabled() or self.engine.play_state:
            self.log("请先停止录制或宏播放，再测试输入通道。", 2)
            return

        requested = self.combo_channel.currentData()
        if requested is None:
            self.log("驱动测试失败：没有选择输入通道。", 0)
            return
        try:
            actual = self.engine.set_channel(int(requested))
        except EngineError as e:
            self.log(f"驱动测试失败：{e}", 0)
            return

        if requested != CH_AUTO and actual != requested:
            self.log(
                f"驱动测试失败：请求 {CHANNEL_NAMES.get(requested, requested)}，"
                f"实际生效为 {CHANNEL_NAMES.get(actual, actual)}。未移动鼠标，"
                "避免把回退通道误报为所选驱动成功；请检查驱动 / 设备状态。",
                0,
            )
            return
        if actual in (CH_LOGITECH, CH_YJS) and not self.engine.channel_available(actual):
            self.log(
                f"驱动测试失败：{CHANNEL_NAMES.get(actual, actual)} 当前不可用，未移动鼠标。",
                0,
            )
            return

        origin = self._cursor_position()
        dx = self._test_move_dx(origin[0])
        try:
            self._check_move_result(self.engine.move_r(dx, 0), "mx_move_r")
        except EngineError as e:
            self.log(f"驱动测试失败：{e}", 0)
            return

        self._driver_test_state = {
            "requested": int(requested),
            "actual": int(actual),
            "origin": origin,
            "dx": dx,
            "phase": "observe",
            "moved": False,
            "observed": origin,
            "restore_error": "",
        }
        self.btn_test_move.setEnabled(False)
        self.btn_test_move.setText("测试中…")
        self.btn_calib.setEnabled(False)
        self.combo_channel.setEnabled(False)
        if hasattr(self, "combo_profile"):
            self.combo_profile.setEnabled(False)
        QTimer.singleShot(160, self._finish_driver_move_test)

    def _finish_driver_move_test(self):
        state = self._driver_test_state
        if state is None:
            return

        if state["phase"] == "observe":
            current = self._cursor_position()
            state["observed"] = current
            delta_x = current[0] - state["origin"][0]
            state["moved"] = delta_x > 0 if state["dx"] > 0 else delta_x < 0
            state["phase"] = "restore"
            try:
                self._check_move_result(
                    self.engine.move_to(*state["origin"]), "mx_move_to (恢复光标位置)"
                )
            except Exception as e:  # 尽量完成状态清理，复位错误单独显示
                state["restore_error"] = str(e)
            QTimer.singleShot(160, self._finish_driver_move_test)
            return

        current = self._cursor_position()
        restored = current == state["origin"]
        name = CHANNEL_NAMES.get(state["actual"], str(state["actual"]))
        delta_x = state["observed"][0] - state["origin"][0]
        if state["moved"]:
            message = (
                f"驱动测试通过：{name} 已驱动鼠标移动，"
                f"系统坐标变化 {delta_x:+d}px。"
            )
            level = 3
        else:
            message = (
                f"驱动测试未通过：{name} 已收到试移指令，但未检测到光标按预期移动；"
                "请检查驱动 / 设备连接。"
            )
            level = 0
        if state["restore_error"]:
            message += f" 光标复位失败：{state['restore_error']}"
            level = min(level, 2)
        elif restored:
            message += " 光标已恢复原位。"
        else:
            message += " 已发送复位指令，但未确认回到原位。"
            level = min(level, 2)
        self.log(message, level)

        self._driver_test_state = None
        self.btn_test_move.setText("模拟移动")
        self.btn_test_move.setEnabled(True)
        self.btn_calib.setEnabled(True)
        self.combo_channel.setEnabled(True)
        if hasattr(self, "combo_profile"):
            self.combo_profile.setEnabled(True)

    # ==================================================================== 录制
    def start_record(self):
        if self.btn_rec_stop.isEnabled():
            return
        self.tabs.setCurrentIndex(0)
        try:
            self.engine.block_suspend(True)
            self.engine.rec_start()
        except EngineError as e:
            self.log(str(e), 0)
            return
        self.btn_rec.setEnabled(False)
        self.btn_rec_stop.setEnabled(True)
        self.lbl_rec_info.setText("录制中：请操作鼠标键盘…")
        self.table_rec.setRowCount(0)
        self.log("开始录制", 3)

    def stop_record(self):
        if not self.btn_rec_stop.isEnabled():
            return
        try:
            n = self.engine.rec_stop()
        finally:
            self.btn_rec_stop.setEnabled(False)
            self.btn_rec.setEnabled(True)
            self.lbl_rec_info.setText(f"录制结束：{n} 条事件")
            self.engine.block_suspend(False)
        self.log(f"录制结束，共 {n} 条事件", 3)
        self._fill_preview()

    def _fill_preview(self):
        events = self.engine.rec_events()
        self.preview_events = events
        self.table_rec.setRowCount(0)
        self.table_rec.setUpdatesEnabled(False)
        for i, ev in enumerate(events):
            self.table_rec.insertRow(i)
            self.table_rec.setItem(i, 0, QTableWidgetItem(str(i + 1)))
            self.table_rec.setItem(i, 1, QTableWidgetItem(f"{ev.t_us / 1000:.1f}"))
            from ..engine import EVENT_NAMES
            self.table_rec.setItem(i, 2, QTableWidgetItem(EVENT_NAMES.get(ev.type, str(ev.type))))
            self.table_rec.setItem(i, 3, QTableWidgetItem(describe(ev)))
        self.table_rec.setUpdatesEnabled(True)

    def _compress(self, events):
        """合并连续鼠标移动，去掉亚像素抖动"""
        if not self.chk_merge.isChecked():
            return events
        out: list[MxEvent] = []
        last_move = None
        for ev in events:
            if ev.type == EV_MOUSE_MOVE:
                if last_move is not None and abs(ev.a - last_move.a) + abs(ev.b - last_move.b) < 3:
                    continue
                last_move = ev
            out.append(ev)
        return out

    def save_macro(self):
        name = self.edit_macro_name.text().strip()
        if not name:
            events = getattr(self, "macro_events", [])
            name = self.current_macro
            if not name:
                QMessageBox.information(self, "提示", "请先填写宏名称")
                return
        events = getattr(self, "macro_events", [])
        if not events:
            events = self._compress(self.engine.rec_events()) if self.engine.rec_count() else []
        if not events:
            QMessageBox.information(self, "提示", "没有可保存的事件，请先录制或编辑")
            return
        info = self.store.save_macro(
            self.profile.name, name, events,
            loop=self.spin_loops.value(), speed=self.spin_speed.value(),
            engine=self.engine,
        )
        self.profile.macros[name] = {
            "name": name, "steps": info.steps, "duration_us": info.duration_us,
            "updated": info.updated, "loop": info.loop, "speed": info.speed, "tag": "",
        }
        self.store.save(self.profile)
        self.current_macro = name
        self.macro_events = events
        self.log(f"已保存宏 {name}（{info.steps} 步，{info.duration_us/1000:.0f} ms）", 3)
        self._refresh_macro_list()

    def load_macro(self, name: str):
        if not name:
            return
        events = self.store.load_macro_events(self.profile.name, name)
        if not events:
            self.log(f"宏 {name} 内容为空或读取失败", 2)
            return
        self.current_macro = name
        self.macro_events = events
        self.engine.macro_set(events)
        self.edit_macro_name.setText(name)
        self.lbl_edit_title.setText(f"宏：{name} · {len(events)} 步 · {events[-1].t_us/1000:.0f} ms")
        self._fill_editor_table()
        self.log(f"已载入宏 {name}", 3)

    def _delete_macro(self):
        item = self.list_macros.currentItem()
        if not item:
            return
        name = item.text()
        if QMessageBox.question(self, "删除宏", f"确定删除「{name}」？") != QMessageBox.Yes:
            return
        self.store.delete_macro(self.profile.name, name)
        self.profile.macros.pop(name, None)
        self.store.save(self.profile)
        self._refresh_macro_list()
        self.log(f"已删除宏 {name}", 2)

    def _import_macro(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入宏", "", "MX Macro (*.mxm *.json)")
        if not path:
            return
        name = os.path.splitext(os.path.basename(path))[0]
        if path.endswith(".json"):
            import json
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                events = [MxEvent.from_dict(d) for d in data.get("events", [])]
            except Exception as e:
                QMessageBox.warning(self, "导入失败", str(e))
                return
        else:
            try:
                self.engine.macro_load(path)
                events = self.engine.macro_events()
            except EngineError as e:
                QMessageBox.warning(self, "导入失败", str(e))
                return
        self.current_macro = name
        self.macro_events = events
        self.engine.macro_set(events)
        self.save_macro()
        self.log(f"已导入 {name}", 3)

    def _export_macro(self):
        if not self.macro_events:
            QMessageBox.information(self, "提示", "先在宏库里载入一个宏")
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出宏", f"{self.current_macro or 'macro'}.mxm",
                                              "MX Macro (*.mxm)")
        if not path:
            return
        self.engine.macro_set(self.macro_events)
        try:
            self.engine.macro_save(path)
            self.log(f"已导出 {path}", 3)
        except EngineError as e:
            QMessageBox.warning(self, "导出失败", str(e))

    def play_macro(self):
        if not self.macro_events:
            if self.current_macro:
                self.load_macro(self.current_macro)
            if not self.macro_events:
                self.log("没有可播放的宏", 2)
                return
        try:
            self.engine.macro_set(self.macro_events)
            self.engine.play(self.spin_loops.value(), self.spin_speed.value())
            self.log(f"播放宏 {self.current_macro}（循环 {self.spin_loops.value() or '∞'}）", 3)
        except EngineError as e:
            self.log(str(e), 0)

    def stop_play(self):
        try:
            self.engine.stop_play()
            self.log("已停止播放", 2)
        except EngineError:
            pass

    def panic_stop(self):
        try:
            self.engine.stop_play()
            self.engine.rapidfire_stop()
            self.engine.release_all()
        except Exception:
            pass
        self.log("紧急停止：已松开所有按键", 0)

    def _toggle_pause(self):
        self.trigger.enabled = not self.trigger.enabled
        if self.trigger.enabled:
            self.btn_resume.setText("暂停宏")
            self.trigger._sync_blocking()
            self.log("宏触发已启用", 3)
        else:
            self.btn_resume.setText("恢复宏")
            self.trigger.clear_blocking()
            self.log("宏触发已暂停", 2)

    # ==================================================================== 编辑器
    def _fill_editor_table(self):
        self.table_edit.blockSignals(True)
        self.table_edit.setRowCount(0)
        prev_t = 0
        from ..engine import EVENT_NAMES
        for i, ev in enumerate(self.macro_events):
            self.table_edit.insertRow(i)
            self.table_edit.setItem(i, 0, QTableWidgetItem(str(i + 1)))
            gap = (ev.t_us - prev_t) / 1000.0
            prev_t = ev.t_us
            it_delay = QTableWidgetItem(f"{gap:.1f}")
            it_delay.setData(Qt.UserRole, i)
            self.table_edit.setItem(i, 1, it_delay)
            self.table_edit.setItem(i, 2, QTableWidgetItem(EVENT_NAMES.get(ev.type, str(ev.type))))
            self.table_edit.setItem(i, 3, QTableWidgetItem(describe(ev)))
        self.table_edit.blockSignals(False)

    def _on_edit_item_changed(self, item):
        if item.column() != 1:
            return
        idx = item.data(Qt.UserRole)
        if idx is None or idx >= len(self.macro_events):
            return
        try:
            ms = max(0.0, float(item.text()))
        except ValueError:
            return
        # 重新计算时间轴：该步及之后统一平移
        prev_t = self.macro_events[idx - 1].t_us if idx > 0 else 0
        old = self.macro_events[idx].t_us
        new_t = prev_t + int(ms * 1000)
        delta = new_t - old
        for j in range(idx, len(self.macro_events)):
            self.macro_events[j].t_us += delta
        self.engine.macro_set(self.macro_events)
        self.log(f"第 {idx + 1} 步间隔改为 {ms:.1f} ms", 3)

    def _insert_sleep(self):
        row = self.table_edit.currentRow()
        idx = 0 if row < 0 else row + 1
        ev = MxEvent()
        ev.type = EV_SLEEP
        ev.a = self.spin_delay.value() * 1000
        ev.t_us = self.macro_events[idx - 1].t_us if idx > 0 else 0
        self.macro_events.insert(idx, ev)
        self.engine.macro_set(self.macro_events)
        self._fill_editor_table()
        self.log("已插入延时步骤", 3)

    def _add_step(self):
        self.macro_events.append(MxEvent())
        self.macro_events[-1].type = EV_SLEEP
        self._fill_editor_table()

    def _del_step(self):
        row = self.table_edit.currentRow()
        if row < 0 or row >= len(self.macro_events):
            return
        del self.macro_events[row]
        self.engine.macro_set(self.macro_events)
        self._fill_editor_table()

    def _move_step(self, delta):
        row = self.table_edit.currentRow()
        if row < 0:
            return
        j = row + delta
        if not (0 <= j < len(self.macro_events)):
            return
        self.macro_events[row], self.macro_events[j] = self.macro_events[j], self.macro_events[row]
        self._fill_editor_table()
        self.table_edit.selectRow(j)

    def _compress_events(self):
        if not self.macro_events:
            return
        n0 = len(self.macro_events)
        self.macro_events = self._compress(self.macro_events)
        self.engine.macro_set(self.macro_events)
        self._fill_editor_table()
        self.log(f"压缩：{n0} → {len(self.macro_events)} 步", 3)

    # ==================================================================== 绑定
    def _refresh_bindings(self):
        self.table_bind.setRowCount(0)
        for i, b in enumerate(self.trigger.bindings):
            self.table_bind.insertRow(i)
            key_name = (BTN_NAMES.get(-b.key, f"0x{-b.key:X}") if is_mouse_binding(b.key)
                        else vk_name(b.key))
            gesture = dict((g.value, t) for t, g in GESTURE_ITEMS).get(b.gesture.value, b.gesture.value)
            action = dict((a.value, t) for t, a in ACTION_ITEMS).get(b.action.value, b.action.value)
            self.table_bind.setItem(i, 0, QTableWidgetItem(key_name))
            self.table_bind.setItem(i, 1, QTableWidgetItem(gesture))
            self.table_bind.setItem(i, 2, QTableWidgetItem(action))
            self.table_bind.setItem(i, 3, QTableWidgetItem(b.macro or b.param))
            if not b.enabled:
                for c in range(4):
                    it = self.table_bind.item(i, c)
                    if it:
                        it.setForeground(QColor("#4A5A70"))
        self._refresh_macro_combo()

    def _refresh_macro_combo(self):
        cur = self.combo_bind_macro.currentText()
        self.combo_bind_macro.blockSignals(True)
        self.combo_bind_macro.clear()
        self.combo_bind_macro.addItem("")
        for n in self.store.list_macros(self.profile.name):
            self.combo_bind_macro.addItem(n)
        if cur:
            self.combo_bind_macro.setCurrentText(cur)
        self.combo_bind_macro.blockSignals(False)

    def _new_binding(self):
        b = Binding(key=0x05, gesture=Gesture.TAP, action=ActionType.PLAY_MACRO,
                    macro=(self.store.list_macros(self.profile.name) or [""])[0],
                    swallow=True)
        self.trigger.bindings.append(b)
        self._refresh_bindings()
        self.table_bind.selectRow(len(self.trigger.bindings) - 1)
        self.hk_box.set_value(b.key)

    def _del_binding(self):
        row = self.table_bind.currentRow()
        if row < 0:
            return
        self.trigger.remove_binding(row)
        self._save_bindings()
        self._refresh_bindings()

    def _toggle_binding(self):
        row = self.table_bind.currentRow()
        if row < 0:
            return
        b = self.trigger.bindings[row]
        b.enabled = not b.enabled
        self.trigger.set_bindings([x for x in self.trigger.bindings if x.enabled])
        self._save_bindings()
        self._refresh_bindings()

    def _on_binding_selected(self):
        row = self.table_bind.currentRow()
        if row < 0 or row >= len(self.trigger.bindings):
            return
        self._editing_binding = row
        b = self.trigger.bindings[row]
        self._loading_binding = True
        self.hk_box.set_value(b.key)
        for i in range(self.combo_gesture.count()):
            if self.combo_gesture.itemData(i) == b.gesture:
                self.combo_gesture.setCurrentIndex(i)
                break
        for i in range(self.combo_action.count()):
            if self.combo_action.itemData(i) == b.action:
                self.combo_action.setCurrentIndex(i)
                break
        self.combo_bind_macro.setCurrentText(b.macro or "")
        self.edit_bind_param.setText(b.param)
        self.sld_bind_hold.setValue(b.hold_ms)
        self.sld_bind_turbo.setValue(b.turbo_ms)
        self.chk_bind_swallow.setChecked(b.swallow)
        self.chk_bind_enabled.setChecked(b.enabled)
        self._loading_binding = False

    def _binding_field_changed(self, *args):
        if self._loading_binding:
            return
        self._apply_binding(refresh=False)

    def _apply_binding(self, refresh=True):
        row = self._editing_binding
        if not (0 <= row < len(self.trigger.bindings)):
            return
        b = self.trigger.bindings[row]
        b.key = self.hk_box.value or b.key
        from ..trigger import as_action, as_gesture
        b.gesture = as_gesture(self.combo_gesture.currentData())
        b.action = as_action(self.combo_action.currentData())
        b.macro = self.combo_bind_macro.currentText()
        b.param = self.edit_bind_param.text().strip()
        b.hold_ms = int(self.sld_bind_hold.value())
        b.turbo_ms = int(self.sld_bind_turbo.value())
        b.swallow = self.chk_bind_swallow.isChecked()
        b.enabled = self.chk_bind_enabled.isChecked()
        self._save_bindings()
        if refresh:
            self._refresh_bindings()
            self.log("绑定已保存", 3)

    def _save_bindings(self):
        self.profile.bindings = [b.to_dict() for b in self.trigger.bindings]
        self.store.save(self.profile)
        self.trigger.set_bindings([b for b in self.trigger.bindings if b.enabled])

    # ==================================================================== 脚本
    def _refresh_script_list(self):
        cur = self.combo_script.currentText()
        self.combo_script.blockSignals(True)
        self.combo_script.clear()
        try:
            names = sorted(f for f in os.listdir(self.paths.scripts)
                           if f.endswith((".js", ".mxs", ".txt")))
        except FileNotFoundError:
            names = []
        for n in names:
            self.combo_script.addItem(n)
        if cur:
            self.combo_script.setCurrentText(cur)
        self.combo_script.blockSignals(False)

    def _load_script(self, name):
        if not name:
            return
        path = self.paths.script_path(name)
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                self.edit_script.setPlainText(f.read())

    def _new_script(self):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "新建脚本", "文件名（不含扩展名）")
        if not ok or not name.strip():
            return
        path = self.paths.script_path(name.strip())
        with open(path, "w", encoding="utf-8") as f:
            f.write("# 新脚本\nmove 10 0\nsleep 50\n")
        self._refresh_script_list()
        self.combo_script.setCurrentText(os.path.basename(path))
        self.log(f"已创建脚本 {name}", 3)

    def _save_script(self):
        name = self.combo_script.currentText()
        if not name:
            return
        path = self.paths.script_path(name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.edit_script.toPlainText())
        self.log(f"脚本已保存 {name}", 3)

    def _check_script_syntax(self):
        err = check_syntax(self.edit_script.toPlainText())
        if err:
            self.lbl_syntax.setText(f"语法错误：{err}")
            self.lbl_syntax.setStyleSheet(f"color:{ERR}; font-size:11px;")
        else:
            self.lbl_syntax.setText("语法：OK")
            self.lbl_syntax.setStyleSheet(f"color:{OK}; font-size:11px;")

    def _run_script(self):
        src = self.edit_script.toPlainText()
        if not src.strip():
            return
        self._stop_script()
        self._script_runner = ScriptRunner(
            self.engine, src,
            log=lambda m: self.log(f"[脚本] {m}", 1),
            on_done=lambda: self.log("脚本执行完成", 3),
            on_error=lambda e: self.log(f"[脚本错误] {e}", 0),
        )
        self._script_runner.start()
        self.log("脚本开始执行", 3)

    def _stop_script(self):
        if self._script_runner and self._script_runner.is_alive():
            self._script_runner.stop()
            self.log("脚本已停止", 2)

    def _run_script_by_name(self, name: str) -> bool:
        path = self.paths.script_path(name)
        if not os.path.exists(path):
            self.log(f"找不到脚本 {name}", 0)
            return False
        with open(path, "r", encoding="utf-8") as f:
            src = f.read()
        runner = ScriptRunner(
            self.engine, src,
            log=lambda m: self.log(f"[脚本:{name}] {m}", 1),
            on_error=lambda e: self.log(f"[脚本:{name}] 错误 {e}", 0),
        )
        runner.start()
        return True

    # ==================================================================== 性能
    def _reset_stats(self):
        self.engine.reset_stats()
        self.log("统计已重置", 3)

    # ==================================================================== 设置
    def _apply_engine_settings(self, *args):
        try:
            cfg = self.engine.get_config()
            cfg.poll_hz = 1000
            cfg.timer_priority = 1 if self.chk_prio.isChecked() else 0
            cfg.block_injected = 1 if self.chk_block_self.isChecked() else 0
            cfg.random_delay_min_us = self.spin_rd_min.value()
            cfg.random_delay_max_us = self.spin_rd_max.value()
            cfg.yjs_port = self.spin_yjs_port.value()
            self.engine.set_config(cfg)
            self.engine.set_speed(self.sld_mult_x.value(), self.sld_mult_y.value())
            self.trigger.set_poll_ms(self.spin_poll.value())
            self.profile.poll_ms = self.spin_poll.value()
            self.profile.speed_mult_x = self.sld_mult_x.value()
            self.profile.speed_mult_y = self.sld_mult_y.value()
            self.profile.random_delay_min_us = self.spin_rd_min.value()
            self.profile.random_delay_max_us = self.spin_rd_max.value()
        except Exception as e:
            self.log(f"应用设置失败：{e}", 0)

    def _add_window_rule(self):
        r = self.table_win.rowCount()
        self.table_win.insertRow(r)
        self.table_win.setItem(r, 0, QTableWidgetItem(""))
        self.table_win.setItem(r, 1, QTableWidgetItem(""))
        self.table_win.setItem(r, 2, QTableWidgetItem(""))
        chk = QTableWidgetItem("")
        chk.setCheckState(Qt.Checked)
        self.table_win.setItem(r, 3, chk)

    def _del_window_rule(self):
        r = self.table_win.currentRow()
        if r >= 0:
            self.table_win.removeRow(r)

    def _pick_foreground(self):
        from ..window_watch import foreground_info
        proc, title = foreground_info()
        r = self.table_win.rowCount()
        self._add_window_rule()
        self.table_win.setItem(r, 0, QTableWidgetItem(proc))
        self.table_win.setItem(r, 1, QTableWidgetItem(title[:40]))
        self.table_win.setItem(r, 2, QTableWidgetItem(self.profile.name))
        self.log(f"抓取到 {proc} / {title[:40]}", 3)

    def _on_win_cell_clicked(self, row, col):
        if col != 3:
            return
        it = self.table_win.item(row, 3)
        if it is None:
            return
        it.setCheckState(Qt.Unchecked if it.checkState() == Qt.Checked else Qt.Checked)

    def _save_window_rules(self):
        rules = []
        for r in range(self.table_win.rowCount()):
            def _txt(c):
                it = self.table_win.item(r, c)
                return it.text() if it else ""
            chk = self.table_win.item(r, 3)
            rules.append(WindowRule(
                process=_txt(0), title_kw=_txt(1), profile=_txt(2),
                enabled=(chk.checkState() == Qt.Checked if chk else True),
            ).to_dict())
        self.profile.window_rules = rules
        self.store.save(self.profile)

    # ==================================================================== 档案
    def _refresh_profile_combo(self):
        names = self.store.list_profiles()
        self.combo_profile.blockSignals(True)
        self.combo_profile.clear()
        self.combo_profile.addItems(names)
        self.combo_profile.setCurrentText(self.profile.name)
        self.combo_profile.blockSignals(False)
        self._refresh_macro_list()

    def _refresh_macro_list(self):
        self.list_macros.clear()
        for n in self.store.list_macros(self.profile.name):
            info = self.profile.macros.get(n, {})
            steps = info.get("steps", "?")
            ms = info.get("duration_us", 0) / 1000
            it = QListWidgetItem(f"{n}   ·   {steps} 步 · {ms:.0f} ms")
            it.setData(Qt.UserRole, n)
            self.list_macros.addItem(it)
        self._refresh_macro_combo()

    def _on_profile_combo(self, name):
        if name and name != self.profile.name:
            self._switch_profile(name)

    def _switch_profile(self, name: str):
        self.store.save(self.profile)
        self.profile = self.store.load(name)
        self._load_profile_into_ui()
        self.log(f"已切换到配置 {name}", 3)

    def _load_profile_into_ui(self):
        # 通道
        for i in range(self.combo_channel.count()):
            if self.combo_channel.itemData(i) == self.profile.channel:
                self.combo_channel.blockSignals(True)
                self.combo_channel.setCurrentIndex(i)
                self.combo_channel.blockSignals(False)
                try:
                    self.engine.set_channel(self.profile.channel)
                except EngineError:
                    pass
                break
        try:
            self.engine.set_speed(self.profile.speed_mult_x, self.profile.speed_mult_y)
        except Exception:
            pass
        self.trigger.set_poll_ms(self.profile.poll_ms)
        self.spin_poll.setValue(self.profile.poll_ms)
        self.sld_mult_x.setValue(self.profile.speed_mult_x)
        self.sld_mult_y.setValue(self.profile.speed_mult_y)

        self.trigger.bindings = [Binding.from_dict(d) for d in self.profile.bindings]
        self.trigger.set_bindings([b for b in self.trigger.bindings if b.enabled])
        self._refresh_bindings()

        self.table_win.setRowCount(0)
        for r in self.profile.window_rules:
            rule = WindowRule.from_dict(r)
            i = self.table_win.rowCount()
            self.table_win.insertRow(i)
            self.table_win.setItem(i, 0, QTableWidgetItem(rule.process))
            self.table_win.setItem(i, 1, QTableWidgetItem(rule.title_kw))
            self.table_win.setItem(i, 2, QTableWidgetItem(rule.profile))
            chk = QTableWidgetItem("")
            chk.setCheckState(Qt.Checked if rule.enabled else Qt.Unchecked)
            self.table_win.setItem(i, 3, chk)

        self.spin_speed.setValue(1.0)
        self.spin_loops.setValue(1)
        self.chk_osd.setChecked(self.profile.osd_enabled)

        self._refresh_profile_combo()
        self._refresh_script_list()

    def _new_profile(self):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "新建配置档案", "名称")
        if not ok or not name.strip():
            return
        p = Profile(name=name.strip())
        self.store.save(p)
        self.log(f"已创建配置 {p.name}", 3)
        self._switch_profile(p.name)

    def _dup_profile(self):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "复制配置档案", "新名称",
                                        text=self.profile.name + "_copy")
        if not ok or not name.strip():
            return
        self.store.save(self.profile)
        self.store.duplicate(self.profile.name, name.strip())
        self.log(f"已复制配置到 {name}", 3)
        self._refresh_profile_combo()

    def _del_profile(self):
        if self.profile.name == "default":
            QMessageBox.information(self, "提示", "默认配置不能删除")
            return
        if QMessageBox.question(self, "删除配置",
                                f"确定删除「{self.profile.name}」及其宏？") != QMessageBox.Yes:
            return
        name = self.profile.name
        self.store.delete(name)
        self.profile = self.store.load("default")
        self._load_profile_into_ui()
        self.log(f"已删除配置 {name}", 2)

    # ==================================================================== 其它
    def _on_action_fired(self, kind, desc):
        self.log(f"[触发] {kind} · {desc}", 3)
        if getattr(self, "osd", None) and self.chk_osd.isChecked():
            self.osd.show_text(f"{kind}\n{desc}")

    def closeEvent(self, e):
        # 保存所有状态
        try:
            self._save_window_rules()
            self.store.save(self.profile)
            self.store.save_settings({
                "profile": self.profile.name,
                "channel": self.profile.channel,
                "minimize_to_tray": True,
                "osd": self.chk_osd.isChecked(),
            })
        except Exception:
            pass
        # 有托盘时关闭窗口只是收到托盘，程序继续工作
        tray = getattr(self, "tray", None)
        if tray is not None and getattr(tray, "tray", None) is not None \
                and tray.tray.isVisible() and not getattr(self, "_really_quit", False):
            e.ignore()
            self.hide()
            tray.notify("MX Macro", "已最小化到托盘，宏继续工作（End 不生效，右键托盘退出）")
            return
        try:
            self.trigger.stop()
            self.trigger.clear_blocking()
            self.engine.release_all()
            self.engine.stop_play()
            self.engine.rapidfire_stop()
        except Exception:
            pass
        super().closeEvent(e)
