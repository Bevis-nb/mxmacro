"""主窗口：设备首页、程序库与编辑器、触发规则、设置和关于页面。"""
from __future__ import annotations

import math
import os
import re
import sys
import time

from PySide6.QtCore import Qt, QTimer, Signal, QSize, QUrl, QEvent, QItemSelectionModel
from shiboken6 import isValid
from PySide6.QtGui import QCursor, QDesktopServices, QKeySequence, QShortcut, QTextOption
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
    QFileDialog, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizeGrip, QSpinBox,
    QSplitter, QTabWidget, QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout,
    QWidget, QAbstractItemView,
)

from ..engine import (
    BTN_NAMES, BTN_X1, CH_AUTO, CH_LOGITECH, CH_SENDINPUT, CH_YJS, CHANNEL_NAMES,
    EV_KEY_DOWN, EV_KEY_UP, EV_MOUSE_DOWN, EV_MOUSE_MOVE, EV_MOUSE_UP,
    EV_MOUSE_WHEEL, EV_SLEEP, FLAG_ABSOLUTE, MxEvent, EngineError, EngineUnavailable,
)
from ..keys import LETTER_KEYS, describe, vk_name
from ..timeline import timeline_rows, compile_timeline
from ..profiles import Paths, Profile, ProfileStore, MacroInfo, WindowRule
from ..script_engine import ScriptRunner, check_syntax
from ..processes import running_process_names
from ..programs import (
    DEFAULT_SCRIPT_SOURCE, FLOW_ACTIONS, MAX_FLOW_DELAY_MS,
    PROGRAM_MODES, compile_flow_steps, flow_delay_bounds_ms, flow_delay_expected_us,
)
from ..trigger import ActionType, Binding, Gesture, TriggerManager, as_gesture, is_mouse_binding
from ..tray import make_icon
from .theme import ERR, OK, WARN, palette_for, qss_for
from .widgets import FlowDelayInput, NumericInput, HotkeyBox, LabeledSlider, LogView, MouseDiagram, StatusDot, TitleBar, navigation_icon


CHANNEL_ITEMS = [
    ("自动（硬件优先，失败回退系统）", CH_AUTO),
    ("罗技 G HUB 驱动（km_lj.dll）", CH_LOGITECH),
    ("易键鼠硬件盒子（msdk64.dll）", CH_YJS),
    ("系统 SendInput（最通用）", CH_SENDINPUT),
]

PROGRAM_GESTURE_ITEMS = [
    ("按下", Gesture.PRESS),
    ("抬起", Gesture.RELEASE),
    ("点击", Gesture.TAP),
]

GESTURE_ITEMS = [
    ("点击", Gesture.TAP),
    ("按下", Gesture.PRESS),
    ("抬起", Gesture.RELEASE),
    ("双击", Gesture.DOUBLE_TAP),
    ("三连击", Gesture.TRIPLE_TAP),
    ("长按", Gesture.HOLD),
    ("按住循环（连发）", Gesture.TURBO),
    ("按住开始", Gesture.HOLD_START),
    ("长按松开", Gesture.HOLD_RELEASE),
]

def _bounded_int(value, default, minimum, maximum):
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        number = default
    return min(maximum, max(minimum, number))


def _bounded_float(value, default, minimum, maximum):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        number = default
    if not math.isfinite(number):
        number = default
    return min(maximum, max(minimum, number))


def _setting_bool(settings, key, default=True):
    value = settings.get(key, default)
    if isinstance(value, str):
        return value.strip().casefold() not in {"", "0", "false", "no", "off"}
    return bool(value)


def _window_rule_text_item(text=""):
    item = QTableWidgetItem(str(text or ""))
    item.setToolTip(item.text())
    return item


def _window_rule_check_item(checked=True):
    item = QTableWidgetItem("")
    item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
    item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
    return item


class ProcessPickerDialog(QDialog):
    """Choose an executable name; the scope then matches all its processes."""
    def __init__(self, parent=None, process_provider=running_process_names):
        super().__init__(parent)
        self.setWindowTitle("选择运行中的进程")
        self.resize(480, 480)
        self.process_provider = process_provider
        layout = QVBoxLayout(self)
        hint = QLabel("选择进程名后，将匹配该程序的所有窗口。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索进程名…")
        self.search.textChanged.connect(self._filter)
        row.addWidget(self.search, 1)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        row.addWidget(refresh)
        layout.addLayout(row)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _item: self.accept())
        self.list.itemSelectionChanged.connect(self._update_confirm)
        layout.addWidget(self.list, 1)
        self.status = QLabel()
        self.status.setObjectName("Hint")
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.confirm = QPushButton("确认选择")
        self.confirm.setObjectName("Primary")
        self.confirm.clicked.connect(self.accept)
        buttons.addWidget(self.confirm)
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self):
        self.list.clear()
        try:
            names = self.process_provider()
        except Exception as error:
            self.status.setText(f"无法读取进程列表：{error}")
            self._update_confirm()
            return
        self.list.addItems(names)
        self._filter()
        self._update_confirm()

    def _filter(self, *_):
        query = self.search.text().strip().casefold()
        visible = 0
        for i in range(self.list.count()):
            item = self.list.item(i)
            hidden = query not in item.text().casefold()
            item.setHidden(hidden)
            if hidden and item.isSelected():
                item.setSelected(False)
            visible += not hidden
        self.status.setText(f"{visible} 个进程名" if visible else "没有匹配的进程，请尝试刷新或修改搜索。")
        self._update_confirm()

    def _update_confirm(self):
        self.confirm.setEnabled(bool(self.list.selectedItems()))

    def selected_process(self):
        selected = self.list.selectedItems()
        return selected[0].text() if selected else ""


class MainWindow(QMainWindow):
    window_rules_changed = Signal(object)
    log_requested = Signal(int, str)
    script_failed = Signal(str)

    def __init__(self, engine, store: ProfileStore, paths: Paths):
        super().__init__()
        self.engine = engine
        self.store = store
        self.paths = paths
        loaded_settings = store.load_settings()
        self.app_settings = loaded_settings if isinstance(loaded_settings, dict) else {}
        self.theme_mode = str(self.app_settings.get("theme", "light")).casefold()
        if self.theme_mode not in {"light", "dark"}:
            self.theme_mode = "light"
        profile_name = self.app_settings.get("profile", "default")
        if not isinstance(profile_name, str) or not profile_name.strip():
            profile_name = "default"
        self.profile: Profile = store.load(profile_name)
        self._normalize_profile_values()
        self.current_macro: str = ""
        self.current_program_mode: str = "record"
        self.current_program_legacy = False
        self.macro_events: list[MxEvent] = []
        self.recorded_events: list[MxEvent] = []
        self.recording_marker = 0
        self._really_quit = False
        self._ui_ready = False
        self._loading_program = False
        self._loading_program_detail = False
        self._program_detail_dirty = False
        self._recording_started_at = None
        self.mouse_monitor_enabled = True
        self._driver_test_state = None
        self._script_runner: ScriptRunner | None = None
        self._status_error_until = 0.0
        self._program_editor_trigger_state: bool | None = None

        self.setWindowTitle("MX Macro")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setWindowIcon(make_icon())
        app = QApplication.instance()
        if app is not None:
            app.setWindowIcon(self.windowIcon())
        self.resize(1360, 760)
        self.setMinimumSize(1120, 680)

        self.log_view: LogView | None = None
        self.trigger = TriggerManager(engine, self)
        self.trigger.set_script_hook(self._run_script_by_name)
        self.trigger.set_macro_hook(self._play_bound_program)
        self.trigger.set_profile_hook(self._switch_profile)
        self.trigger.action_fired.connect(self._on_action_fired)

        self._build_ui()
        self._apply_theme()
        self.log_requested.connect(self._append_log)
        self.script_failed.connect(self._on_script_error)
        self.trigger.state_changed.connect(self._on_mouse_state_changed)
        self.trigger.poll_stats.connect(self._on_poll_stats)
        self._load_profile_into_ui()
        self.trigger.start()
        self._start_timers()

        engine.set_logger(lambda lvl, msg: self.log(msg, lvl))
        self._ui_ready = True
        self.log(f"引擎 v{engine.version} 就绪 · 通道 {CHANNEL_NAMES.get(engine.active_channel, '?')}", 3)

    def _normalize_profile_values(self):
        try:
            channel = int(self.profile.channel)
        except (TypeError, ValueError, OverflowError):
            channel = CH_AUTO
        self.profile.channel = channel if channel in CHANNEL_NAMES else CH_AUTO
        self.profile.poll_ms = _bounded_int(self.profile.poll_ms, 4, 1, 50)
        self.profile.speed_mult_x = _bounded_float(self.profile.speed_mult_x, 1.0, 0.1, 5.0)
        self.profile.speed_mult_y = _bounded_float(self.profile.speed_mult_y, 1.0, 0.1, 5.0)
        self.profile.random_delay_min_us = _bounded_int(
            self.profile.random_delay_min_us, 0, 0, 5000
        )
        self.profile.random_delay_max_us = _bounded_int(
            self.profile.random_delay_max_us, 0, 0, 5000
        )
        if self.profile.random_delay_max_us < self.profile.random_delay_min_us:
            self.profile.random_delay_max_us = self.profile.random_delay_min_us
        raw_bindings = self.profile.bindings
        self.profile.bindings = (
            [item for item in raw_bindings if isinstance(item, dict)]
            if isinstance(raw_bindings, list) else []
        )
        raw_rules = self.profile.window_rules
        self.profile.window_rules = (
            [item for item in raw_rules if isinstance(item, dict)]
            if isinstance(raw_rules, list) else []
        )
        self.profile.macros = (
            dict(self.profile.macros) if isinstance(self.profile.macros, dict) else {}
        )
        self.profile.osd_enabled = _setting_bool(
            {"osd": self.profile.osd_enabled}, "osd", True
        )

    # ==================================================================== UI
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("AppShell")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        workspace = QWidget()
        workspace.setObjectName("Workspace")
        workspace_layout = QVBoxLayout(workspace)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(0)

        self.title_bar = TitleBar(workspace, "MX Macro", "动作工作室 · 鼠标自动化控制台")
        self.title_bar.minimize_clicked.connect(self.showMinimized)
        self.title_bar.maximize_clicked.connect(self._toggle_max)
        self.title_bar.close_clicked.connect(self.close)
        self.title_bar.theme_clicked.connect(self._toggle_theme)
        workspace_layout.addWidget(self.title_bar)

        body = QWidget()
        body.setObjectName("WorkspaceBody")
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("MainTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._build_home_page(), "首页")
        self.tabs.addTab(self._build_macro_page(), "宏编程")
        self.tabs.addTab(self._build_settings_page(), "设置")
        self.tabs.addTab(self._build_about_page(), "关于")
        self.tabs.tabBar().hide()
        self.tabs.currentChanged.connect(self._on_main_page_changed)

        body_layout.addWidget(self._build_navigation_rail())

        page_host = QWidget()
        page_host.setObjectName("MainContent")
        page_layout = QVBoxLayout(page_host)
        page_layout.setContentsMargins(22, 18, 22, 18)
        page_layout.setSpacing(12)

        page_header = QHBoxLayout()
        page_header.setSpacing(12)
        title_block = QVBoxLayout()
        title_block.setSpacing(3)
        self.lbl_page_title = QLabel()
        self.lbl_page_title.setObjectName("PageTitle")
        title_block.addWidget(self.lbl_page_title)
        self.lbl_page_subtitle = QLabel()
        self.lbl_page_subtitle.setObjectName("PageSubtitle")
        title_block.addWidget(self.lbl_page_subtitle)
        page_header.addLayout(title_block, 1)
        self.lbl_profile_badge = QLabel(f"◉  {self.profile.name}")
        self.lbl_profile_badge.setObjectName("Badge")
        self.lbl_profile_badge.setToolTip("当前配置档案")
        page_header.addWidget(self.lbl_profile_badge, 0, Qt.AlignVCenter)
        page_layout.addLayout(page_header)
        page_layout.addWidget(self.tabs, 1)
        body_layout.addWidget(page_host, 1)
        workspace_layout.addWidget(body, 1)

        bar = QWidget()
        bar.setFixedHeight(34)
        bar.setObjectName("StatusBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 0, 12, 0)
        bl.setSpacing(10)
        self.dot = StatusDot()
        bl.addWidget(self.dot)
        self.status_text = QLabel("就绪")
        self.status_text.setObjectName("Hint")
        bl.addWidget(self.status_text)
        bl.addStretch(1)
        self.perf_text = QLabel("轮询间隔 4 ms")
        self.perf_text.setObjectName("Hint")
        bl.addWidget(self.perf_text)
        grip = QSizeGrip(bar)
        bl.addWidget(grip, 0, Qt.AlignRight)
        workspace_layout.addWidget(bar)
        outer.addWidget(workspace, 1)

        self._on_main_page_changed(self.tabs.currentIndex())
        self._build_program_editor_dialog()
        self._build_window_rules_dialog()

        QShortcut(QKeySequence("F5"), self, activated=self.start_record)
        QShortcut(QKeySequence("F6"), self, activated=self.stop_record)
        QShortcut(QKeySequence("F7"), self, activated=self.play_macro)
        QShortcut(QKeySequence("F8"), self, activated=self.stop_play)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save_macro)

    def _build_navigation_rail(self):
        rail = QWidget()
        rail.setObjectName("NavRail")
        rail.setFixedWidth(68)
        layout = QVBoxLayout(rail)
        layout.setContentsMargins(10, 16, 10, 14)
        layout.setSpacing(10)

        logo = QLabel("MX")
        logo.setObjectName("NavLogo")
        logo.setAlignment(Qt.AlignCenter)
        logo.setFixedSize(44, 44)
        layout.addWidget(logo, 0, Qt.AlignHCenter)
        layout.addSpacing(12)

        self.nav_buttons = []
        nav_items = (("home", "首页"), ("program", "宏编程"), ("settings", "设置"), ("about", "关于"))
        for index, (icon, label) in enumerate(nav_items):
            button = QPushButton()
            button.setProperty("navIcon", icon)
            button.setAccessibleName(label)
            button.setIconSize(QSize(24, 24))
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setFixedSize(44, 44)
            button.setToolTip(label)
            button.clicked.connect(
                lambda _checked=False, page=index: self._set_main_page(page)
            )
            layout.addWidget(button, 0, Qt.AlignHCenter)
            self.nav_buttons.append(button)
        layout.addStretch(1)
        return rail

    def _set_main_page(self, index):
        self.tabs.setCurrentIndex(index)

    def _on_main_page_changed(self, index):
        page_info = (
            ("设备概览", "实时查看鼠标输入与宏运行状态"),
            ("宏编程", "管理程序、编辑脚本并配置触发范围"),
            ("设置中心", "集中调整驱动、速度、性能与日志"),
            ("项目简介", "为重复性鼠标与键盘操作提供自动化工具"),
        )
        if 0 <= index < len(page_info):
            title, subtitle = page_info[index]
            self.lbl_page_title.setText(title)
            self.lbl_page_subtitle.setText(subtitle)
        for page, button in enumerate(self.nav_buttons):
            button.setChecked(page == index)
        self._update_navigation_icons()

    def _update_navigation_icons(self):
        color = palette_for(self.theme_mode)["TEXT"]
        for button in self.nav_buttons:
            button.setIcon(navigation_icon(button.property("navIcon"),
                                           "#FFFFFF" if button.isChecked() else color))

    def _build_home_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(16, 12, 16, 14)
        outer.setSpacing(10)

        hero = QFrame()
        hero.setObjectName("HomeHero")
        heading = QHBoxLayout(hero)
        heading.setContentsMargins(18, 14, 18, 14)
        heading.setSpacing(12)
        intro = QVBoxLayout()
        intro.setSpacing(3)
        eyebrow = QLabel("LIVE DEVICE MONITOR")
        eyebrow.setObjectName("Eyebrow")
        intro.addWidget(eyebrow)
        title = QLabel("实时鼠标状态")
        title.setObjectName("HomeTitle")
        intro.addWidget(title)
        self.lbl_home_hint = QLabel("按键按下时同步高亮；宏触发独立运行")
        self.lbl_home_hint.setObjectName("Hint")
        intro.addWidget(self.lbl_home_hint)
        heading.addLayout(intro, 1)
        self.monitor_dot = StatusDot()
        self.monitor_dot.set_color(OK)
        heading.addWidget(self.monitor_dot)
        self.lbl_monitor_status = QLabel("监控中")
        self.lbl_monitor_status.setObjectName("MonitorState")
        heading.addWidget(self.lbl_monitor_status)
        self.btn_monitor_toggle = QPushButton("暂停监控")
        self.btn_monitor_toggle.setObjectName("Small")
        self.btn_monitor_toggle.setToolTip("仅暂停首页按键可视化；不会暂停已配置的宏触发。")
        self.btn_monitor_toggle.clicked.connect(self._toggle_mouse_monitor)
        heading.addWidget(self.btn_monitor_toggle)
        outer.addWidget(hero)

        content = QHBoxLayout()
        content.setSpacing(12)
        mouse_box = QGroupBox("🖱 实时鼠标")
        mouse_layout = QVBoxLayout(mouse_box)
        mouse_layout.setContentsMargins(12, 12, 12, 12)
        self.mouse_diagram = MouseDiagram()
        mouse_layout.addWidget(self.mouse_diagram, 1, Qt.AlignCenter)
        self.home_mouse_status = QLabel("等待物理鼠标输入")
        self.home_mouse_status.setAlignment(Qt.AlignCenter)
        self.home_mouse_status.setObjectName("HomeMouseStatus")
        mouse_layout.addWidget(self.home_mouse_status)
        content.addWidget(mouse_box, 1)

        controls = QWidget()
        controls_lay = QVBoxLayout(controls)
        controls_lay.setContentsMargins(0, 0, 0, 0)
        controls_lay.setSpacing(8)
        controls_lay.addWidget(self._build_status_group())
        controls_lay.addWidget(self._build_macro_play_group())
        controls_lay.addWidget(self._build_profile_group())
        controls_lay.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setMinimumWidth(338)
        scroll.setMaximumWidth(390)
        scroll.setWidget(controls)
        content.addWidget(scroll)
        outer.addLayout(content, 1)
        return page

    def _build_macro_page(self):
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(10)

        library = QGroupBox("程序库")
        library.setObjectName("ProgramLibrary")
        library.setMinimumWidth(220)
        library.setMaximumWidth(285)
        lib_layout = QVBoxLayout(library)
        lib_layout.setContentsMargins(10, 12, 10, 10)
        lib_layout.setSpacing(8)
        self.btn_add_program = QPushButton("＋ 添加程序")
        self.btn_add_program.setObjectName("Primary")
        self.btn_add_program.clicked.connect(self._new_program)
        lib_layout.addWidget(self.btn_add_program)
        self.search_program = QLineEdit()
        self.search_program.setPlaceholderText("搜索程序名称…")
        self.search_program.textChanged.connect(self._filter_program_list)
        lib_layout.addWidget(self.search_program)
        self.lbl_empty_programs = QLabel("◈\n还没有程序\n点击“添加程序”开始创建")
        self.lbl_empty_programs.setObjectName("EmptyState")
        self.lbl_empty_programs.setAlignment(Qt.AlignCenter)
        self.lbl_empty_programs.setWordWrap(True)
        lib_layout.addWidget(self.lbl_empty_programs, 1)
        self.list_macros = QListWidget()
        self.list_macros.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list_macros.setToolTip("按住 Ctrl 或 Shift 可选择多个程序进行删除。")
        self.list_macros.setAlternatingRowColors(True)
        self.list_macros.itemClicked.connect(self._on_program_item_clicked)
        self.list_macros.itemDoubleClicked.connect(
            lambda item: self._open_program_editor(str(item.data(Qt.UserRole) or item.text()))
        )
        lib_layout.addWidget(self.list_macros, 1)

        row = QHBoxLayout()
        self.btn_delete_program = QPushButton("删除")
        self.btn_delete_program.setObjectName("Danger")
        self.btn_delete_program.clicked.connect(self._delete_macro)
        row.addWidget(self.btn_delete_program)
        self.btn_import_program = QPushButton("导入…")
        self.btn_import_program.clicked.connect(self._import_macro)
        row.addWidget(self.btn_import_program)
        self.btn_export_program = QPushButton("导出…")
        self.btn_export_program.clicked.connect(self._export_macro)
        row.addWidget(self.btn_export_program)
        lib_layout.addLayout(row)
        layout.addWidget(library)

        self.program_overview = self._build_program_overview_page()
        layout.addWidget(self.program_overview, 1)
        return page

    def _build_program_overview_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)

        hero = QFrame()
        hero.setObjectName("ProgramHero")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(24, 22, 24, 22)
        hero_layout.setSpacing(10)
        eyebrow = QLabel("MX MACRO  /  PROGRAM WORKSPACE")
        eyebrow.setObjectName("Eyebrow")
        hero_layout.addWidget(eyebrow)
        self.lbl_selected_program = QLabel("选择一个程序开始")
        self.lbl_selected_program.setObjectName("HeroTitle")
        hero_layout.addWidget(self.lbl_selected_program)
        self.lbl_selected_mode = QLabel("程序内容、模式与触发器将在此显示")
        self.lbl_selected_mode.setObjectName("Hint")
        hero_layout.addWidget(self.lbl_selected_mode)
        layout.addWidget(hero)

        details = QGroupBox("当前程序")
        grid = QGridLayout(details)
        grid.setContentsMargins(18, 18, 18, 18)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(14)
        self.lbl_selected_trigger = QLabel("—")
        self.lbl_selected_window = QLabel("所有窗口")
        self.lbl_selected_window.setWordWrap(True)
        self.lbl_selected_steps = QLabel("—")
        self.lbl_selected_duration = QLabel("—")
        for row, (title, widget) in enumerate((
            ("触发热键", self.lbl_selected_trigger),
            ("启用窗口", self.lbl_selected_window),
            ("动作步骤", self.lbl_selected_steps),
            ("预计时长", self.lbl_selected_duration),
        )):
            label = QLabel(title)
            label.setObjectName("Hint")
            grid.addWidget(label, row // 2, (row % 2) * 2)
            widget.setObjectName("BigValue")
            grid.addWidget(widget, row // 2, (row % 2) * 2 + 1)
        layout.addWidget(details)

        trigger_group = QGroupBox("热键与运行范围")
        self.program_trigger_group = trigger_group
        trigger_layout = QGridLayout(trigger_group)
        trigger_layout.setContentsMargins(16, 14, 16, 16)
        trigger_layout.setHorizontalSpacing(10)
        trigger_layout.setVerticalSpacing(10)

        trigger_layout.addWidget(QLabel("绑定热键"), 0, 0)
        self.detail_hotkey = HotkeyBox()
        self.detail_hotkey.set_value(0, "未绑定")
        self.detail_hotkey.captured.connect(self._mark_program_detail_dirty)
        trigger_layout.addWidget(self.detail_hotkey, 0, 1)

        trigger_layout.addWidget(QLabel("触发方式"), 0, 2)
        self.detail_gesture = QComboBox()
        for label, gesture in PROGRAM_GESTURE_ITEMS:
            self.detail_gesture.addItem(label, gesture)
        self.detail_gesture.currentIndexChanged.connect(self._mark_program_detail_dirty)
        trigger_layout.addWidget(self.detail_gesture, 0, 3)

        self.detail_hotkey.setToolTip("触发键仍会传递给前台应用。")

        trigger_layout.addWidget(QLabel("运行范围"), 2, 0)
        self.detail_scope = QComboBox()
        self.detail_scope.addItem("所有窗口", False)
        self.detail_scope.addItem("指定窗口", True)
        self.detail_scope.currentIndexChanged.connect(self._on_program_detail_scope_changed)
        trigger_layout.addWidget(self.detail_scope, 2, 1)

        window_row = QHBoxLayout()
        self.detail_window_process = QLineEdit()
        self.detail_window_process.setPlaceholderText("进程名，例如 game.exe")
        self.detail_window_process.setToolTip("留空时可仅按窗口标题关键字匹配。")
        self.detail_window_process.textEdited.connect(self._mark_program_detail_dirty)
        window_row.addWidget(self.detail_window_process, 1)
        self.detail_window_title = QLineEdit()
        self.detail_window_title.setPlaceholderText("窗口标题关键字")
        self.detail_window_title.textEdited.connect(self._mark_program_detail_dirty)
        window_row.addWidget(self.detail_window_title, 1)
        trigger_layout.addLayout(window_row, 2, 2, 1, 2)
        window_actions = QHBoxLayout()
        window_actions.addStretch(1)
        self.btn_capture_program_window = QPushButton("拾取窗口")
        self.btn_capture_program_window.clicked.connect(self._capture_program_window)
        window_actions.addWidget(self.btn_capture_program_window)
        self.btn_select_program_window = QPushButton("选择进程")
        self.btn_select_program_window.clicked.connect(self._select_program_process)
        window_actions.addWidget(self.btn_select_program_window)
        trigger_layout.addLayout(window_actions, 3, 2, 1, 2)

        self.lbl_program_detail_dirty = QLabel("有未保存更改")
        self.lbl_program_detail_dirty.setObjectName("Unsaved")
        self.lbl_program_detail_dirty.hide()
        trigger_layout.addWidget(self.lbl_program_detail_dirty, 4, 0, 1, 2)
        self.btn_save_program_detail = QPushButton("保存触发设置")
        self.btn_save_program_detail.setObjectName("Primary")
        self.btn_save_program_detail.clicked.connect(self._save_program_detail)
        trigger_layout.addWidget(self.btn_save_program_detail, 4, 3, alignment=Qt.AlignRight)
        layout.addWidget(trigger_group)

        actions = QHBoxLayout()
        self.btn_edit_selected_program = QPushButton("编辑程序")
        self.btn_edit_selected_program.setObjectName("Primary")
        self.btn_edit_selected_program.clicked.connect(self._edit_selected_program)
        actions.addWidget(self.btn_edit_selected_program)
        self.btn_toggle_program = QPushButton("停用程序")
        self.btn_toggle_program.setObjectName("ProgramToggle")
        self.btn_toggle_program.setToolTip("立即保存并切换热键触发；不会中断已启动的任务。")
        self.btn_toggle_program.clicked.connect(self._toggle_selected_program)
        actions.addWidget(self.btn_toggle_program)
        self.lbl_program_enabled = QLabel("未绑定热键")
        self.lbl_program_enabled.setObjectName("Hint")
        actions.addWidget(self.lbl_program_enabled)
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addStretch(1)
        self.btn_edit_selected_program.setEnabled(False)
        scroll.setWidget(content)
        page_layout.addWidget(scroll, 1)
        return page

    def _build_program_editor_dialog(self):
        self.program_editor_dialog = QDialog(self)
        self.program_editor_dialog.setWindowTitle("程序编辑器")
        self.program_editor_dialog.setWindowIcon(self.windowIcon())
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            dialog_width = min(1180, max(704, available.width() - 32))
            dialog_height = min(720, max(520, available.height() - 48))
        else:
            dialog_width, dialog_height = 1180, 720
        self.program_editor_dialog.setMinimumSize(
            min(704, dialog_width), min(520, dialog_height)
        )
        self.program_editor_dialog.resize(dialog_width, dialog_height)
        self.program_editor_dialog.setWindowModality(Qt.ApplicationModal)
        layout = QVBoxLayout(self.program_editor_dialog)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.addWidget(self._build_program_editor_page(), 1)
        for sequence, callback in (
            ("F5", self.start_record), ("F6", self.stop_record),
            ("Ctrl+S", self._save_and_close_program_editor),
        ):
            QShortcut(QKeySequence(sequence), self.program_editor_dialog, activated=callback)

    def _build_program_editor_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(8)

        info = QGroupBox("程序与触发热键")
        grid = QGridLayout(info)
        grid.setContentsMargins(12, 10, 12, 12)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        grid.addWidget(QLabel("名称"), 0, 0)
        self.edit_macro_name = QLineEdit()
        self.edit_macro_name.setPlaceholderText("例如：右键连点")
        self.edit_macro_name.textChanged.connect(self._update_program_summary)
        grid.addWidget(self.edit_macro_name, 0, 1, 1, 3)
        grid.addWidget(QLabel("触发热键"), 1, 0)
        self.hk_program = HotkeyBox()
        self.hk_program.set_value(0, "未绑定")
        self.hk_program.captured.connect(self._on_program_hotkey_changed)
        grid.addWidget(self.hk_program, 1, 1)
        self.combo_program_gesture = QComboBox()
        self.combo_program_gesture.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.combo_program_gesture.setMinimumWidth(88)
        for text, gesture in PROGRAM_GESTURE_ITEMS:
            self.combo_program_gesture.addItem(text, gesture)
        self.combo_program_gesture.currentIndexChanged.connect(self._program_binding_field_changed)
        grid.addWidget(self.combo_program_gesture, 1, 2)
        key_passthrough = QLabel("原按键照常传递")
        key_passthrough.setObjectName("Hint")
        grid.addWidget(key_passthrough, 1, 3)
        outer.addWidget(info)

        actions = QHBoxLayout()
        self.lbl_program_summary = QLabel("选择左侧程序，或添加一个新脚本")
        self.lbl_program_summary.setObjectName("Hint")
        actions.addWidget(self.lbl_program_summary, 1)
        self.btn_program_clear_hotkey = QPushButton("清除热键")
        self.btn_program_clear_hotkey.clicked.connect(self._clear_program_hotkey)
        actions.addWidget(self.btn_program_clear_hotkey)
        self.btn_program_save = QPushButton("保存并关闭")
        self.btn_program_save.setObjectName("Primary")
        self.btn_program_save.clicked.connect(self._save_and_close_program_editor)
        actions.addWidget(self.btn_program_save)
        self.btn_program_close = QPushButton("取消")
        self.btn_program_close.clicked.connect(self.program_editor_dialog.reject)
        actions.addWidget(self.btn_program_close)
        outer.addLayout(actions)

        mode_hint = QLabel("选择一种编辑模式；保存时按当前选中的模式写入程序库。")
        mode_hint.setObjectName("Hint")
        outer.addWidget(mode_hint)
        self.macro_mode_tabs = QTabWidget()
        self.macro_mode_tabs.addTab(self._build_script_mode_page(), "脚本模式")
        self.macro_mode_tabs.addTab(self._build_record_mode_page(), "录制模式")
        self.macro_mode_tabs.addTab(self._build_flow_mode_page(), "脚本流程")
        self.macro_mode_tabs.currentChanged.connect(self._on_program_mode_changed)
        outer.addWidget(self.macro_mode_tabs, 1)
        return page

    def _build_script_mode_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setObjectName("ScriptEditorSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(8)

        editor = QWidget()
        editor.setMinimumWidth(420)
        editor_layout = QVBoxLayout(editor)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        self.edit_program_script = QPlainTextEdit()
        self.edit_program_script.setPlaceholderText(
            "使用 MX Macro 脚本 API 编写动作，例如：down left、up left、sleep 100"
        )
        self.edit_program_script.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.edit_program_script.setWordWrapMode(
            QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere
        )
        self.edit_program_script.setStyleSheet(
            "background:#080F1C; border:1px solid #1E3A5F; border-radius:8px;"
            "font-family: Consolas, 'Cascadia Mono', monospace; font-size:12px;"
            "color:#E2E8F0; padding:8px;"
        )
        self.edit_program_script.textChanged.connect(self._check_script_syntax)
        editor_layout.addWidget(self.edit_program_script, 1)
        row = QHBoxLayout()
        self.lbl_syntax = QLabel("语法：—")
        self.lbl_syntax.setObjectName("Hint")
        row.addWidget(self.lbl_syntax, 1)
        editor_layout.addLayout(row)
        splitter.addWidget(editor)

        help_box = QGroupBox("MX Macro 脚本 API")
        help_box.setMinimumWidth(240)
        help_box.setMaximumWidth(360)
        help_layout = QVBoxLayout(help_box)
        help_text = QPlainTextEdit()
        help_text.setReadOnly(True)
        help_text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        help_text.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        help_text.setStyleSheet(
            "background:#0B1220; border:none; font-family:Consolas,monospace;"
            "font-size:11px; color:#94A3B8;"
        )
        help_text.setPlainText(
            "# 鼠标\n"
            "move 10 0          # 相对移动\n"
            "moveTo 800 600     # 绝对移动\n"
            "click left 2       # 点击 / 连点\n"
            "down left          # 按下\n"
            "up left            # 抬起\n"
            "wheel 1            # 滚轮\n\n"
            "# 键盘与组合键（A–Z 字母大小写均可）\n"
            "key a\n"
            "keydown shift\n"
            "keyup shift\n"
            "send ctrl+shift+a\n\n"
            "# 时间 / 流程\n"
            "sleep 100          # 毫秒\n"
            "sleepRand 30 80\n"
            "repeat 3 { click }\n"
            "if n > 3 { click }\n"
            "fn burst(n) { repeat n { click } }\n\n"
            "# 目标按键\n"
            "left / right / middle / x1 / x2\n\n"
            "# 示例：左键点击后按住右键 100ms\n"
            "down left\nup left\ndown right\nsleep 100\nup right"
        )
        help_layout.addWidget(help_text, 1)
        splitter.addWidget(help_box)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([720, 320])
        layout.addWidget(splitter, 1)
        return page

    def _build_record_mode_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        record_box = QGroupBox("录制当前物理输入")
        record_layout = QVBoxLayout(record_box)
        record_layout.setContentsMargins(12, 10, 12, 12)
        record_layout.setSpacing(6)
        self.rec_hint = QLabel(
            "按 F5 开始、F6 停止，或使用下面的按钮。录制包含鼠标移动、按键、滚轮和键盘输入。"
        )
        self.rec_hint.setWordWrap(True)
        self.rec_hint.setObjectName("Hint")
        record_layout.addWidget(self.rec_hint)
        row = QHBoxLayout()
        self.btn_rec = QPushButton("⏺ 开始录制 (F5)")
        self.btn_rec.setObjectName("Primary")
        self.btn_rec.clicked.connect(self.start_record)
        row.addWidget(self.btn_rec)
        self.btn_rec_stop = QPushButton("⏹ 停止 (F6)")
        self.btn_rec_stop.clicked.connect(self.stop_record)
        self.btn_rec_stop.setEnabled(False)
        row.addWidget(self.btn_rec_stop)
        self.chk_merge = QCheckBox("保存时压缩连续移动")
        self.chk_merge.setChecked(False)
        row.addWidget(self.chk_merge)
        self.lbl_rec_info = QLabel("未开始录制")
        self.lbl_rec_info.setObjectName("Hint")
        row.addWidget(self.lbl_rec_info, 1)
        record_layout.addLayout(row)
        layout.addWidget(record_box)

        self.record_detail_tabs = QTabWidget()
        preview = QWidget()
        preview_layout = QVBoxLayout(preview)
        preview_layout.setContentsMargins(4, 6, 4, 4)
        self.table_rec = QTableWidget(0, 4)
        self.table_rec.setHorizontalHeaderLabels(["#", "时间 (ms)", "类型", "内容"])
        self.table_rec.verticalHeader().setVisible(False)
        self.table_rec.setAlternatingRowColors(True)
        self.table_rec.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table_rec.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table_rec.setSelectionMode(QAbstractItemView.ExtendedSelection)
        header = self.table_rec.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        preview_layout.addWidget(self.table_rec, 1)
        self.record_detail_tabs.addTab(preview, "录制预览")
        self.record_detail_tabs.addTab(self._build_editor_page(), "高级时间轴")
        layout.addWidget(self.record_detail_tabs, 1)
        return page

    def _build_flow_mode_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        hint = QLabel(
            "流程按从上到下执行；延迟可设置毫秒范围并在每轮随机取值，两端相同即固定延迟。"
            "可编辑动作和参数，并用箭头调整顺序。"
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        row = QHBoxLayout()
        for text, delta in (("＋ 添加步骤", 0), ("删除步骤", -2), ("↑ 上移", -1), ("↓ 下移", 1)):
            button = QPushButton(text)
            if delta == 0:
                button.clicked.connect(self._add_flow_step)
            elif delta == -2:
                button.clicked.connect(self._delete_flow_step)
            elif delta == -1:
                button.clicked.connect(lambda _=False: self._move_flow_step(-1))
            else:
                button.clicked.connect(lambda _=False: self._move_flow_step(1))
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)

        self.table_flow = QTableWidget(0, 4)
        self._flow_selected_snapshot = set()
        self._flow_selection_anchor = None
        self.table_flow.setObjectName("FlowTable")
        self.table_flow.viewport().installEventFilter(self)
        self.table_flow.setHorizontalHeaderLabels(["#", "操作", "目标 / 参数", "延迟范围 (ms)"])
        self.table_flow.verticalHeader().setVisible(False)
        self.table_flow.verticalHeader().setDefaultSectionSize(54)
        self.table_flow.verticalHeader().setMinimumSectionSize(50)
        self.table_flow.setAlternatingRowColors(True)
        self.table_flow.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table_flow.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table_flow.setToolTip("按住 Ctrl 或 Shift 可选择多个步骤；删除或移动会作用于所有选中行。")
        header = self.table_flow.horizontalHeader()
        header.setStretchLastSection(False)
        for column in range(4):
            header.setSectionResizeMode(column, QHeaderView.Interactive)
        layout.addWidget(self.table_flow, 1)
        self._resize_flow_columns()
        return page

    def _build_about_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(16)

        hero = QFrame()
        hero.setObjectName("AboutHero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(22, 18, 22, 18)
        hero_layout.setSpacing(16)
        mark = QLabel("MX")
        mark.setObjectName("BrandMark")
        mark.setAlignment(Qt.AlignCenter)
        mark.setFixedSize(58, 58)
        hero_layout.addWidget(mark)
        brand = QVBoxLayout()
        title = QLabel("MX Macro")
        title.setObjectName("AboutTitle")
        brand.addWidget(title)
        subtitle = QLabel("可视化鼠标宏创建与管理工具")
        subtitle.setObjectName("AboutSubtitle")
        brand.addWidget(subtitle)
        hero_layout.addLayout(brand, 1)
        self.lbl_about_version = QLabel(f"v{self.engine.version}")
        self.lbl_about_version.setObjectName("Badge")
        self.lbl_about_version.setAlignment(Qt.AlignCenter)
        hero_layout.addWidget(self.lbl_about_version, 0, Qt.AlignTop)
        layout.addWidget(hero)

        features = QGridLayout()
        features.setHorizontalSpacing(12)
        features.setVerticalSpacing(12)
        feature_items = [
            ("⌖  实时监控", "按键按下时同步高亮鼠标图示，直观查看物理输入状态。"),
            ("▤  脚本管理", "以卡片列表管理程序，查看热键、启用状态与适用窗口。"),
            ("◉  三种创建模式", "使用内置 API 编写、录制操作，或通过表格编排流程。"),
            ("⚙  运行设置", "集中配置 X/Y 轴速度、输入驱动、性能参数与日志。"),
        ]
        for index, (heading, description) in enumerate(feature_items):
            card = QFrame()
            card.setObjectName("FeatureCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(16, 14, 16, 14)
            card_layout.setSpacing(8)
            card_title = QLabel(heading)
            card_title.setObjectName("FeatureTitle")
            card_layout.addWidget(card_title)
            card_text = QLabel(description)
            card_text.setObjectName("Hint")
            card_text.setWordWrap(True)
            card_layout.addWidget(card_text)
            features.addWidget(card, index // 2, index % 2)
        layout.addLayout(features)

        project = QGroupBox("关于本项目")
        project_layout = QVBoxLayout(project)
        project_layout.setContentsMargins(18, 16, 18, 18)
        project_layout.setSpacing(10)
        description = QLabel(
            "本项目是一款鼠标宏工具，旨在为用户提供直观、灵活的鼠标宏创建与管理能力。"
            "软件首页提供鼠标按键实时监控，可实时高亮当前按下的鼠标按键；宏编程页面以"
            "“气泡 + 脚本名称”的形式管理所有脚本，支持脚本导入、导出和添加，并可查看"
            "和配置脚本名称、绑定热键、触发形式、开关状态及运行窗口或全局范围。\n\n"
            "添加脚本支持三种模式：脚本模式基于本软件自研 API 进行脚本调用与开发；录制"
            "模式可录制用户操作生成脚本；脚本流程模式通过表格从上往下添加操作步骤，以"
            "流程化方式编排脚本。设置页可配置 X/Y 轴移动速度、驱动、性能和日志等参数。\n\n"
            "本项目主要用于帮助用户通过可视化方式创建和管理鼠标宏，实现重复操作的自动化"
            "与效率提升。"
        )
        description.setObjectName("AboutBody")
        description.setWordWrap(True)
        project_layout.addWidget(description)
        layout.addWidget(project)

        footer = QLabel("本地化运行 · 面向重复性鼠标与键盘操作的自动化")
        footer.setObjectName("Hint")
        layout.addWidget(footer)
        scroll.setWidget(content)
        page_layout.addWidget(scroll, 1)
        return page

    def _toggle_mouse_monitor(self):
        self.mouse_monitor_enabled = not self.mouse_monitor_enabled
        if self.mouse_monitor_enabled:
            self.btn_monitor_toggle.setText("暂停监控")
            self.lbl_monitor_status.setText("监控中")
            self.lbl_monitor_status.setObjectName("MonitorState")
            self.monitor_dot.set_color(OK)
            self.home_mouse_status.setText("等待物理鼠标输入")
        else:
            self.btn_monitor_toggle.setText("恢复监控")
            self.lbl_monitor_status.setText("监控已暂停")
            self.lbl_monitor_status.setObjectName("MonitorStatePaused")
            self.monitor_dot.set_color(WARN)
            for mask in self.mouse_diagram.pressed_buttons():
                self.mouse_diagram.set_button_state(mask, False)
            self.home_mouse_status.setText("监控已暂停")
        self.lbl_monitor_status.style().unpolish(self.lbl_monitor_status)
        self.lbl_monitor_status.style().polish(self.lbl_monitor_status)

    def _on_mouse_state_changed(self, key: str, pressed: bool):
        if not hasattr(self, "mouse_diagram") or not self.mouse_monitor_enabled:
            return
        try:
            key_value = int(key)
        except (TypeError, ValueError):
            return
        if key_value >= 0:
            return
        mask = -key_value
        self.mouse_diagram.set_button_state(mask, pressed)
        active = self.mouse_diagram.pressed_buttons()
        if active:
            names = [BTN_NAMES.get(button, f"0x{button:X}") for button in sorted(active)]
            self.home_mouse_status.setText("按下：" + " · ".join(names))
        else:
            self.home_mouse_status.setText("等待物理鼠标输入")

    def _apply_theme(self):
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(qss_for(self.theme_mode))
        self.title_bar.set_theme(self.theme_mode)
        self._update_navigation_icons()
        if self.log_view is not None:
            self.log_view.set_theme(self.theme_mode)
        if hasattr(self, "mouse_diagram"):
            self.mouse_diagram.set_theme(self.theme_mode)

    def _toggle_theme(self):
        self.theme_mode = "dark" if self.theme_mode == "light" else "light"
        self.app_settings["theme"] = self.theme_mode
        self._apply_theme()
        try:
            self._persist_app_settings()
        except Exception as error:
            self.log(f"保存主题设置失败：{error}", 0)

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
        self.lbl_channel.setObjectName("Hint")
        lay.addWidget(self.lbl_channel)
        self.lbl_hook = QLabel("钩子：—")
        self.lbl_hook.setObjectName("Hint")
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
        g = QGroupBox("🖱 使用的驱动")
        lay = QVBoxLayout(g)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(6)
        self.combo_channel = QComboBox()
        for text, val in CHANNEL_ITEMS:
            self.combo_channel.addItem(text, val)
        self.combo_channel.currentIndexChanged.connect(self._on_channel_changed)
        self.combo_channel.setToolTip("选择用于宏回放的输入驱动。自动模式会在硬件不可用时回退到系统输入。")
        lay.addWidget(self.combo_channel)

        port_row = QHBoxLayout()
        port_row.addWidget(QLabel("易键鼠端口"))
        self.spin_yjs_port = QSpinBox()
        self.spin_yjs_port.setRange(1, 126)
        try:
            saved_port = int(self.app_settings.get("yjs_port", 1) or 1)
        except (TypeError, ValueError):
            saved_port = 1
        self.spin_yjs_port.setValue(_bounded_int(saved_port, 1, 1, 126))
        self.spin_yjs_port.valueChanged.connect(self._apply_engine_settings)
        port_row.addWidget(NumericInput(self.spin_yjs_port, "易键鼠端口"))
        port_row.addStretch(1)
        lay.addLayout(port_row)

        hint = QLabel("自动模式：硬件可用时优先使用；否则回退系统输入。")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.lbl_ch_state = QLabel("驱动状态：—")
        self.lbl_ch_state.setObjectName("Hint")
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
        g = QGroupBox("▶ 宏播放控制")
        lay = QVBoxLayout(g)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(6)

        self.chk_osd = QCheckBox("显示操作提示（OSD）")
        self.chk_osd.setChecked(True)
        lay.addWidget(self.chk_osd)

        row = QHBoxLayout()
        lbl = QLabel("速度")
        lbl.setObjectName("Hint")
        row.addWidget(lbl)
        self.spin_speed = QDoubleSpinBox()
        self.spin_speed.setRange(0.1, 20.0)
        self.spin_speed.setSingleStep(0.05)
        self.spin_speed.setValue(1.0)
        self.spin_speed.setSuffix(" ×")
        row.addWidget(NumericInput(self.spin_speed, "速度"), 1)
        lay.addLayout(row)

        row2 = QHBoxLayout()
        lbl2 = QLabel("循环")
        lbl2.setObjectName("Hint")
        row2.addWidget(lbl2)
        self.spin_loops = QSpinBox()
        self.spin_loops.setRange(0, 99999)
        self.spin_loops.setValue(1)
        self.spin_loops.setSpecialValueText("无限")
        row2.addWidget(NumericInput(self.spin_loops, "循环次数"), 1)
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

        self.btn_window_rules = QPushButton("窗口自动切档规则…")
        self.btn_window_rules.clicked.connect(self._open_window_rules_dialog)
        lay.addWidget(self.btn_window_rules)

        hint = QLabel("按前台应用切换到指定配置档案")
        hint.setObjectName("Hint")
        lay.addWidget(hint)
        return g

    # ---------------------------------------------------------------- 录制页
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
        self.table_edit.setHorizontalHeaderLabels(["#", "操作", "目标 / 参数", "延迟范围 (ms)"])
        self._timeline_selected_snapshot = set()
        self._timeline_selection_anchor = None
        self._timeline_rows = []
        self.table_edit.viewport().installEventFilter(self)
        self.table_edit.verticalHeader().setVisible(False)
        self.table_edit.setAlternatingRowColors(True)
        self.table_edit.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table_edit.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table_edit.setToolTip("按住 Ctrl 或 Shift 可选择多个步骤；删除或移动会作用于所有选中行。")
        hh = self.table_edit.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        lay.addWidget(self.table_edit, 1)

        row = QHBoxLayout()
        self.spin_delay = QSpinBox()
        self.spin_delay.setRange(0, 600000)
        self.spin_delay.setValue(50)
        self.spin_delay.setSuffix(" ms")
        row.addWidget(QLabel("插入延时："))
        row.addWidget(NumericInput(self.spin_delay, "插入延时"))
        b_delay = QPushButton("在选中后插入延时")
        b_delay.clicked.connect(self._insert_sleep)
        row.addWidget(b_delay)
        row.addStretch(1)
        hint = QLabel("操作前等待延迟范围；录制间隔保留微秒精度")
        hint.setObjectName("Hint")
        row.addWidget(hint)
        lay.addLayout(row)
        return page

    # ---------------------------------------------------------------- 绑定页
    def _build_settings_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(18, 16, 18, 20)
        layout.setSpacing(14)

        heading = QLabel("运行参数")
        heading.setObjectName("SettingsHeading")
        layout.addWidget(heading)
        intro = QLabel("调整后会即时应用；档案参数随当前配置自动保存。")
        intro.setObjectName("Hint")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        top = QGridLayout()
        top.setHorizontalSpacing(14)
        top.setVerticalSpacing(12)
        top.setColumnStretch(0, 1)
        top.setColumnStretch(1, 1)
        top.addWidget(self._build_channel_group(), 0, 0)

        speed = QGroupBox("🎯 X / Y 轴移动速度")
        speed_layout = QVBoxLayout(speed)
        speed_layout.setContentsMargins(16, 14, 16, 14)
        speed_layout.setSpacing(18)
        self.sld_mult_x = LabeledSlider(
            "X 轴速度", 0.1, 5.0, self.profile.speed_mult_x, 10.0, " ×", 2
        )
        self.sld_mult_x.valueChanged.connect(self._apply_engine_settings)
        speed_layout.addWidget(self.sld_mult_x)
        self.sld_mult_y = LabeledSlider(
            "Y 轴速度", 0.1, 5.0, self.profile.speed_mult_y, 10.0, " ×", 2
        )
        self.sld_mult_y.valueChanged.connect(self._apply_engine_settings)
        speed_layout.addWidget(self.sld_mult_y)
        speed_note = QLabel("数值越大，宏回放中的鼠标移动越快。")
        speed_note.setObjectName("Hint")
        speed_note.setWordWrap(True)
        speed_layout.addWidget(speed_note)
        top.addWidget(speed, 0, 1)
        layout.addLayout(top)

        layout.addWidget(self._build_performance_group())
        layout.addWidget(self._build_log_group())
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        return page

    def _build_performance_group(self):
        group = QGroupBox("⚡ 性能")
        outer = QVBoxLayout(group)
        outer.setContentsMargins(14, 12, 14, 14)
        outer.setSpacing(12)

        tuning = QGroupBox("响应与延迟")
        grid = QGridLayout(tuning)
        grid.setContentsMargins(14, 12, 14, 14)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        poll_label = QLabel("触发轮询间隔")
        poll_label.setObjectName("Hint")
        grid.addWidget(poll_label, 0, 0)
        self.spin_poll = QSpinBox()
        self.spin_poll.setRange(1, 50)
        self.spin_poll.setValue(min(50, max(1, int(self.profile.poll_ms or 4))))
        self.spin_poll.setSuffix(" ms")
        self.spin_poll.setToolTip("数值越小响应越快，但会增加轮询频率。")
        self.spin_poll.valueChanged.connect(self._apply_engine_settings)
        grid.addWidget(NumericInput(self.spin_poll, "触发轮询间隔"), 0, 1)

        self.chk_block_self = QCheckBox("过滤引擎自身注入的事件")
        self.chk_block_self.setChecked(_setting_bool(self.app_settings, "block_injected", True))
        self.chk_block_self.setToolTip("避免宏回放产生的输入再次触发宏。")
        self.chk_block_self.stateChanged.connect(self._apply_engine_settings)
        grid.addWidget(self.chk_block_self, 0, 2)

        self.chk_prio = QCheckBox("提高定时线程优先级")
        self.chk_prio.setChecked(_setting_bool(self.app_settings, "timer_priority", True))
        self.chk_prio.setToolTip("可能降低调度延迟；若系统不稳定，可关闭。")
        self.chk_prio.stateChanged.connect(self._apply_engine_settings)
        grid.addWidget(self.chk_prio, 0, 3)

        min_label = QLabel("随机延时下限")
        min_label.setObjectName("Hint")
        grid.addWidget(min_label, 1, 0)
        self.spin_rd_min = QSpinBox()
        self.spin_rd_min.setRange(0, 5000)
        self.spin_rd_min.setValue(min(5000, max(0, int(self.profile.random_delay_min_us or 0))))
        self.spin_rd_min.setSuffix(" µs")
        self.spin_rd_min.valueChanged.connect(self._on_random_delay_min_changed)
        grid.addWidget(NumericInput(self.spin_rd_min, "随机延时下限"), 1, 1)

        max_label = QLabel("随机延时上限")
        max_label.setObjectName("Hint")
        grid.addWidget(max_label, 1, 2)
        self.spin_rd_max = QSpinBox()
        self.spin_rd_max.setRange(self.spin_rd_min.value(), 5000)
        max_delay = min(5000, max(self.spin_rd_min.value(), int(self.profile.random_delay_max_us or 0)))
        self.spin_rd_max.setValue(max_delay)
        self.spin_rd_max.setSuffix(" µs")
        self.spin_rd_max.valueChanged.connect(self._apply_engine_settings)
        grid.addWidget(NumericInput(self.spin_rd_max, "随机延时上限"), 1, 3)
        outer.addWidget(tuning)

        metrics = QGroupBox("实时性能指标")
        metrics_layout = QVBoxLayout(metrics)
        metrics_layout.setContentsMargins(14, 12, 14, 14)
        cards = QGridLayout()
        cards.setHorizontalSpacing(10)
        cards.setVerticalSpacing(8)
        metric_items = [
            ("注入耗时均值", "inject_avg"),
            ("注入耗时峰值", "inject_max"),
            ("定时抖动均值", "jitter_avg"),
            ("定时抖动峰值", "jitter_max"),
        ]
        for index, (title, obj) in enumerate(metric_items):
            card = QGroupBox(title)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(10, 10, 10, 10)
            value = QLabel("—")
            value.setObjectName("MetricValue")
            value.setAlignment(Qt.AlignCenter)
            value.setMinimumHeight(32)
            card_layout.addWidget(value)
            setattr(self, f"perf_{obj}", value)
            cards.addWidget(card, index // 2, index % 2)
        metrics_layout.addLayout(cards)

        counters = QGroupBox("运行计数")
        counter_grid = QGridLayout(counters)
        counter_grid.setContentsMargins(12, 10, 12, 12)
        counter_grid.setHorizontalSpacing(14)
        counter_grid.setVerticalSpacing(8)
        self.perf_labels = {}
        counter_items = [
            ("events_in", "钩子捕获事件"), ("events_dropped", "队列丢弃"),
            ("queue_used", "队列占用"), ("macro_played", "播放步数"),
            ("inject_count", "注入次数"), ("hook_ok", "钩子状态"),
        ]
        for index, (key, label_text) in enumerate(counter_items):
            row, column = divmod(index, 2)
            label = QLabel(label_text)
            label.setObjectName("Hint")
            label.setWordWrap(True)
            counter_grid.addWidget(label, row, column * 2)
            value = QLabel("—")
            value.setObjectName("BigValue")
            counter_grid.addWidget(value, row, column * 2 + 1)
            self.perf_labels[key] = value
        metrics_layout.addWidget(counters)

        footer = QHBoxLayout()
        reset = QPushButton("重置统计")
        reset.clicked.connect(self._reset_stats)
        footer.addWidget(reset)
        hint = QLabel("注入耗时和定时抖动以 µs 显示；超过 1000 µs 时换算为 ms。")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        footer.addWidget(hint, 1)
        metrics_layout.addLayout(footer)
        outer.addWidget(metrics)
        return group

    def _build_log_group(self):
        group = QGroupBox("📝 日志")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        saved_directory = self.app_settings.get("log_dir")
        if not isinstance(saved_directory, str) or not saved_directory.strip():
            saved_directory = os.path.join(self.paths.root, "logs")
        self.log_view = LogView()
        try:
            self.log_view.set_log_directory(saved_directory)
        except (OSError, ValueError):
            saved_directory = os.path.join(self.paths.root, "logs")
            try:
                self.log_view.set_log_directory(saved_directory)
            except (OSError, ValueError):
                pass
        self.log_directory = self.log_view.log_directory or saved_directory

        path_row = QHBoxLayout()
        path_row.addWidget(QLabel("日志目录"))
        self.edit_log_directory = QLineEdit(self.log_directory)
        self.edit_log_directory.setToolTip("日志按日期写入文本文件，可复制路径或选择其他目录。")
        self.edit_log_directory.editingFinished.connect(self._apply_log_directory)
        path_row.addWidget(self.edit_log_directory, 1)
        browse = QPushButton("选择…")
        browse.clicked.connect(self._choose_log_directory)
        path_row.addWidget(browse)
        open_directory = QPushButton("打开目录")
        open_directory.clicked.connect(self._open_log_directory)
        path_row.addWidget(open_directory)
        layout.addLayout(path_row)

        self.log_view.setMinimumHeight(240)
        self.log_view.setPlaceholderText("运行状态、触发记录和错误信息会显示在这里。")
        layout.addWidget(self.log_view, 1)
        buttons = QHBoxLayout()
        buttons.addWidget(QLabel("级别"))
        self.combo_log_level = QComboBox()
        self.combo_log_level.addItem("全部", None)
        for level, label in ((0, "错误"), (1, "信息"), (2, "警告"), (3, "成功")):
            self.combo_log_level.addItem(label, level)
        self.combo_log_level.currentIndexChanged.connect(self._set_log_filter)
        buttons.addWidget(self.combo_log_level)
        clear = QPushButton("清空日志")
        clear.clicked.connect(self.log_view.clear)
        buttons.addWidget(clear)
        copy = QPushButton("复制日志")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.log_view.toPlainText()))
        buttons.addWidget(copy)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        return group

    def _set_log_filter(self, index):
        self.log_view.set_filter_level(self.combo_log_level.currentData())

    def _choose_log_directory(self):
        directory = QFileDialog.getExistingDirectory(
            self, "选择日志目录", self.log_directory
        )
        if directory:
            self.edit_log_directory.setText(directory)
            self._apply_log_directory()

    def _apply_log_directory(self):
        directory = self.edit_log_directory.text().strip()
        try:
            self.log_view.set_log_directory(directory)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "日志目录不可用", str(error))
            self.edit_log_directory.setText(self.log_directory)
            return False
        self.log_directory = self.log_view.log_directory
        self.edit_log_directory.setText(self.log_directory)
        self.app_settings["log_dir"] = self.log_directory
        try:
            self._persist_app_settings()
        except Exception as error:
            self.log(f"保存日志目录失败：{error}", 0)
        self.log(f"日志目录已设置为 {self.log_directory}", 3)
        return True

    def _open_log_directory(self):
        try:
            os.makedirs(self.log_directory, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.log_directory))
        except OSError as error:
            QMessageBox.warning(self, "无法打开日志目录", str(error))

    def _build_window_rules_dialog(self):
        self.window_rules_dialog = QDialog(self)
        self.window_rules_dialog.setWindowTitle("窗口自动切档规则")
        self.window_rules_dialog.setWindowIcon(self.windowIcon())
        self.window_rules_dialog.setMinimumSize(700, 440)
        self.window_rules_dialog.resize(860, 560)
        layout = QVBoxLayout(self.window_rules_dialog)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)

        hint = QLabel("配置前台进程 / 标题与配置档案的对应关系。应用后立即生效。")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.table_win = QTableWidget(0, 4)
        self.table_win.itemChanged.connect(self._update_window_rule_tooltip)
        self.table_win.setHorizontalHeaderLabels(["进程名", "标题关键字", "切换档案", "启用"])
        self.table_win.verticalHeader().setVisible(False)
        self.table_win.setAlternatingRowColors(True)
        self.table_win.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table_win.setSelectionMode(QAbstractItemView.ExtendedSelection)
        header = self.table_win.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        layout.addWidget(self.table_win, 1)

        actions = QHBoxLayout()
        add = QPushButton("＋ 添加规则")
        add.clicked.connect(self._add_window_rule)
        actions.addWidget(add)
        delete = QPushButton("－ 删除规则")
        delete.setObjectName("Danger")
        delete.clicked.connect(self._del_window_rule)
        actions.addWidget(delete)
        self.btn_pick_foreground = QPushButton("2 秒后抓取目标窗口")
        self.btn_pick_foreground.setToolTip("点击后切换到目标应用；两秒后读取其进程名和窗口标题。")
        self.btn_pick_foreground.clicked.connect(self._pick_foreground)
        actions.addWidget(self.btn_pick_foreground)
        actions.addStretch(1)
        layout.addLayout(actions)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.window_rules_dialog.reject)
        footer.addWidget(cancel)
        self.btn_apply_window_rules = QPushButton("应用并保存")
        self.btn_apply_window_rules.setObjectName("Primary")
        self.btn_apply_window_rules.clicked.connect(self._save_and_close_window_rules)
        footer.addWidget(self.btn_apply_window_rules)
        layout.addLayout(footer)

    def _open_window_rules_dialog(self):
        self._load_window_rules_to_table()
        self.window_rules_dialog.exec()

    def _load_window_rules_to_table(self):
        self.table_win.setRowCount(0)
        for raw in self.profile.window_rules:
            rule = WindowRule.from_dict(raw)
            row = self.table_win.rowCount()
            self.table_win.insertRow(row)
            for column, text in enumerate((rule.process, rule.title_kw, rule.profile)):
                self.table_win.setItem(row, column, _window_rule_text_item(text))
            self.table_win.setItem(row, 3, _window_rule_check_item(rule.enabled))

    def _save_and_close_window_rules(self):
        self._save_window_rules()
        self.window_rules_dialog.accept()

    # ==================================================================== 状态
    def log(self, msg, level=1):
        if self.log_view:
            self.log_requested.emit(int(level), str(msg))

    def _append_log(self, level, message):
        if self.log_view:
            self.log_view.append_log(level, message)

    def _on_poll_stats(self, elapsed_ms):
        self.perf_text.setToolTip(f"最近一次轮询耗时：{elapsed_ms:.2f} ms")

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
        if time.monotonic() >= self._status_error_until:
            self.status_text.setText(
                f"{CHANNEL_NAMES.get(ch, ch)} · 队列 {st.get('queue_used', 0)}"
            )
            self.status_text.setToolTip("")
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
            try:
                value_us = max(0.0, float(st.get(key, 0.0) or 0.0))
            except (TypeError, ValueError):
                value_us = 0.0
            formatted = f"{value_us:.1f} µs" if value_us < 1000 else f"{value_us / 1000:.2f} ms"
            getattr(self, f"perf_{obj}").setText(formatted)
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
            started = self._recording_started_at or time.monotonic()
            elapsed = max(0, int(time.monotonic() - started))
            minutes, seconds = divmod(elapsed, 60)
            self.lbl_rec_info.setText(
                f"● 录制中 · {minutes:02d}:{seconds:02d} · {n} 条事件"
            )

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
        self.tabs.setCurrentIndex(1)
        self.macro_mode_tabs.setCurrentIndex(1)
        try:
            self.engine.block_suspend(True)
            self.engine.rec_start()
        except EngineError as e:
            self.log(str(e), 0)
            return
        self.recorded_events = []
        self._recording_started_at = time.monotonic()
        self.btn_rec.setEnabled(False)
        self.btn_rec_stop.setEnabled(True)
        self.lbl_rec_info.setObjectName("RecordingState")
        self.lbl_rec_info.setText("● 录制中 · 00:00 · 0 条事件")
        self.lbl_rec_info.style().unpolish(self.lbl_rec_info)
        self.lbl_rec_info.style().polish(self.lbl_rec_info)
        self.table_rec.setRowCount(0)
        self.log("开始录制", 3)

    def stop_record(self):
        if not self.btn_rec_stop.isEnabled():
            return
        count = 0
        try:
            count = self.engine.rec_stop()
        except Exception as e:
            self.log(f"停止录制失败：{e}", 0)
        finally:
            self.btn_rec_stop.setEnabled(False)
            self.btn_rec.setEnabled(True)
            self._recording_started_at = None
            self.lbl_rec_info.setObjectName("Hint")
            self.lbl_rec_info.setText(f"录制结束：{count} 条事件")
            self.lbl_rec_info.style().unpolish(self.lbl_rec_info)
            self.lbl_rec_info.style().polish(self.lbl_rec_info)
            try:
                self.engine.block_suspend(False)
            except Exception:
                pass
        self.log(f"录制结束，共 {count} 条事件", 3)
        self._fill_preview()
        self.macro_events = list(self.recorded_events)
        self._fill_editor_table()

    def _fill_preview(self, events=None):
        events = list(events if events is not None else self.engine.rec_events())
        self.recorded_events = events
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

    def _compress(self, events, force=False):
        """合并连续绝对鼠标移动，去掉亚像素抖动。"""
        if not force and not self.chk_merge.isChecked():
            return events
        out: list[MxEvent] = []
        last_move = None
        for ev in events:
            if ev.type == EV_MOUSE_MOVE and ev.flags & FLAG_ABSOLUTE:
                if last_move is not None and abs(ev.a - last_move.a) + abs(ev.b - last_move.b) < 3:
                    continue
                last_move = ev
            else:
                last_move = None
            out.append(ev)
        return out

    @staticmethod
    def _selected_table_rows(table):
        return sorted({index.row() for index in table.selectionModel().selectedRows()})

    def _select_table_rows(self, table, rows):
        model = table.selectionModel()
        model.clearSelection()
        for row in rows:
            if 0 <= row < table.rowCount():
                model.select(table.model().index(row, 0),
                             QItemSelectionModel.Select | QItemSelectionModel.Rows)
        if rows and 0 <= rows[0] < table.rowCount():
            model.setCurrentIndex(table.model().index(rows[0], 0), QItemSelectionModel.NoUpdate)
        if table is self.table_flow:
            self._flow_selected_snapshot = set(self._selected_table_rows(table))
            self._flow_selection_anchor = rows[0] if rows else None
        elif table is self.table_edit:
            self._timeline_selected_snapshot = set(self._selected_table_rows(table))
            self._timeline_selection_anchor = rows[0] if rows else None

    @staticmethod
    def _move_selected_rows(values, rows, delta):
        """Move selected rows as a stable group, including non-adjacent rows."""
        selected = set(rows)
        if delta not in (-1, 1) or not selected:
            return sorted(selected)
        for row in sorted(selected, reverse=(delta > 0)):
            target = row + delta
            if 0 <= target < len(values) and target not in selected:
                values[row], values[target] = values[target], values[row]
                selected.remove(row)
                selected.add(target)
        return sorted(selected)

    def _register_flow_row_controls(self, row, *controls):
        for widget in controls:
            widget.setProperty("flowSelectionRow", row)
            widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        # Qt may still deliver child destruction events while the window is
        # being torn down. Python attributes can outlive their C++ widgets.
        if not isValid(self) or not isValid(watched):
            return False
        flow = getattr(self, "table_flow", None)
        timeline = getattr(self, "table_edit", None)
        flow_alive = flow is not None and isValid(flow)
        timeline_alive = timeline is not None and isValid(timeline)
        if flow_alive and watched is flow.viewport():
            if event.type() == QEvent.Resize:
                self._resize_flow_target_column()
            elif event.type() in (QEvent.MouseButtonRelease, QEvent.KeyRelease):
                self._flow_selected_snapshot = set(self._selected_table_rows(self.table_flow))
                self._flow_selection_anchor = self.table_flow.currentRow()
        elif (flow_alive and event.type() == QEvent.MouseButtonPress
              and event.button() == Qt.LeftButton and watched.property("flowSelectionRow") is not None):
            row = int(watched.property("flowSelectionRow"))
            if 0 <= row < self.table_flow.rowCount():
                # Qt may select the focused cell before delivering the click to
                # its embedded control. Use the last user selection rather than
                # toggling that newly added row a second time.
                selected = set(self._flow_selected_snapshot)
                modifiers = event.modifiers()
                if modifiers & Qt.ShiftModifier and self._flow_selection_anchor is not None:
                    anchor = self._flow_selection_anchor
                    selected = set(range(min(anchor, row), max(anchor, row) + 1))
                elif modifiers & Qt.ControlModifier:
                    if row in selected:
                        selected.remove(row)
                    else:
                        selected.add(row)
                    self._flow_selection_anchor = row
                else:
                    selected = {row}
                    self._flow_selection_anchor = row
                anchor = self._flow_selection_anchor
                self._select_table_rows(self.table_flow, sorted(selected))
                self._flow_selection_anchor = anchor
                self.table_flow.selectionModel().setCurrentIndex(
                    self.table_flow.model().index(row, 0), QItemSelectionModel.NoUpdate
                )
        elif timeline_alive and watched is timeline.viewport():
            if event.type() in (QEvent.MouseButtonRelease, QEvent.KeyRelease):
                self._timeline_selected_snapshot = set(self._selected_table_rows(self.table_edit))
                self._timeline_selection_anchor = self.table_edit.currentRow()
        elif (timeline_alive and event.type() == QEvent.MouseButtonPress
              and event.button() == Qt.LeftButton and watched.property("timelineSelectionRow") is not None):
            row = int(watched.property("timelineSelectionRow"))
            if 0 <= row < self.table_edit.rowCount():
                selected = set(self._timeline_selected_snapshot)
                modifiers = event.modifiers()
                anchor = self._timeline_selection_anchor
                if modifiers & Qt.ShiftModifier and anchor is not None and anchor >= 0:
                    selected = set(range(min(anchor, row), max(anchor, row) + 1))
                elif modifiers & Qt.ControlModifier:
                    selected.symmetric_difference_update({row})
                    anchor = row
                else:
                    selected, anchor = {row}, row
                self._select_table_rows(self.table_edit, sorted(selected))
                self._timeline_selection_anchor = anchor
                self.table_edit.selectionModel().setCurrentIndex(
                    self.table_edit.model().index(row, 0), QItemSelectionModel.NoUpdate)
        return super().eventFilter(watched, event)

    def _resize_flow_columns(self):
        """Fit each column to its header and controls; reserve dynamic growth for parameters."""
        table = self.table_flow
        header = table.horizontalHeader()
        header_metrics = header.fontMetrics()
        widths = []
        for column in range(table.columnCount()):
            item = table.horizontalHeaderItem(column)
            title = item.text() if item is not None else ""
            widths.append(header_metrics.horizontalAdvance(title) + 24)

        for row in range(table.rowCount()):
            number_item = table.item(row, 0)
            if number_item is not None:
                widths[0] = max(
                    widths[0], table.fontMetrics().horizontalAdvance(number_item.text()) + 20
                )

            action_box = table.cellWidget(row, 1)
            if isinstance(action_box, QComboBox):
                action_metrics = action_box.fontMetrics()
                action_width = action_box.sizeHint().width()
                for index in range(action_box.count()):
                    action_width = max(
                        action_width,
                        action_metrics.horizontalAdvance(action_box.itemText(index)) + 52,
                    )
                widths[1] = max(widths[1], action_width)

            delay_cell = table.cellWidget(row, 3)
            if isinstance(delay_cell, QWidget):
                widths[3] = max(widths[3], delay_cell.sizeHint().width())

        widths[1] = max(widths[1], 150)
        widths[3] = max(widths[3], 250)
        for column in (0, 1, 3):
            header.resizeSection(column, widths[column])
        self._resize_flow_target_column()

    def _resize_flow_target_column(self):
        """Fit the target header, its choices and any custom parameter text."""
        table = self.table_flow
        header = table.horizontalHeader()
        header_item = table.horizontalHeaderItem(2)
        title = header_item.text() if header_item is not None else "目标 / 参数"
        width = header.fontMetrics().horizontalAdvance(title) + 24
        # The extra 52px covers the editable combo's horizontal padding,
        # frame and drop-down button. Long move values grow only this column.
        for row in range(table.rowCount()):
            target_box = table.cellWidget(row, 2)
            if not isinstance(target_box, QComboBox):
                continue
            line_edit = target_box.lineEdit()
            font_metrics = (
                line_edit.fontMetrics() if line_edit is not None else target_box.fontMetrics()
            )
            texts = [target_box.currentText()]
            texts.extend(target_box.itemText(index) for index in range(target_box.count()))
            for text in texts:
                width = max(width, font_metrics.horizontalAdvance(text) + 52)
        available = table.viewport().width() - sum(table.columnWidth(c) for c in (0, 1, 3))
        header.resizeSection(2, max(width, available))

    def _flow_delay_boxes(self, row):
        delay_cell = self.table_flow.cellWidget(row, 3)
        if delay_cell is None:
            return None, None
        return (
            delay_cell.findChild(QSpinBox, "FlowDelayMin"),
            delay_cell.findChild(QSpinBox, "FlowDelayMax"),
        )

    def _flow_steps_from_table(self):
        steps = []
        for row in range(self.table_flow.rowCount()):
            action_box = self.table_flow.cellWidget(row, 1)
            target_box = self.table_flow.cellWidget(row, 2)
            delay_min_box, delay_max_box = self._flow_delay_boxes(row)
            for box in (delay_min_box, delay_max_box):
                if box is not None:
                    box.interpretText()
            steps.append({
                "action": action_box.currentData() if action_box else "mouse_click",
                "target": target_box.currentText().strip() if target_box else "",
                "delay_min_ms": delay_min_box.value() if delay_min_box else 0,
                "delay_max_ms": delay_max_box.value() if delay_max_box else 0,
            })
        return steps

    def _set_flow_steps(self, steps):
        self._flow_selected_snapshot = set()
        self._flow_selection_anchor = None
        self.table_flow.setRowCount(0)
        for step in steps:
            self._add_flow_step(step)
        self._resize_flow_columns()

    def _add_flow_step(self, step=None):
        if not isinstance(step, dict):
            step = {
                "action": "mouse_click", "target": "左键",
                "delay_min_ms": 0, "delay_max_ms": 0,
            }
        row = self.table_flow.rowCount()
        self.table_flow.insertRow(row)
        self.table_flow.setRowHeight(row, 54)
        self.table_flow.setItem(row, 0, QTableWidgetItem(str(row + 1)))

        action_box = QComboBox()
        action_box.setMinimumHeight(34)
        for label, value in FLOW_ACTIONS:
            action_box.addItem(label, value)
        action = step.get("action", "mouse_click")
        index = action_box.findData(action)
        action_box.setCurrentIndex(index if index >= 0 else action_box.findData("mouse_click"))
        self.table_flow.setCellWidget(row, 1, action_box)

        target_box = QComboBox()
        target_box.setEditable(True)
        target_box.setMinimumHeight(34)
        target_box.setCurrentText(str(step.get("target", "左键")))
        self.table_flow.setCellWidget(row, 2, target_box)
        if target_box.lineEdit() is not None:
            target_box.lineEdit().textChanged.connect(
                lambda _text: self._resize_flow_target_column()
            )

        try:
            delay_min_ms, delay_max_ms = flow_delay_bounds_ms(step)
        except ValueError:
            delay_min_ms = delay_max_ms = 0
        delay_min_ms = min(MAX_FLOW_DELAY_MS, max(0, delay_min_ms))
        delay_max_ms = min(MAX_FLOW_DELAY_MS, max(delay_min_ms, delay_max_ms))

        delay_cell = QWidget()
        delay_cell.setObjectName("FlowDelayRange")
        delay_cell.setMinimumHeight(48)
        delay_cell.setToolTip(
            "每次执行时在最小值和最大值之间随机等待；两值相同时为固定延迟。"
        )
        delay_layout = QHBoxLayout(delay_cell)
        delay_layout.setContentsMargins(4, 4, 4, 4)
        delay_layout.setSpacing(5)
        minimum_input = FlowDelayInput("FlowDelayMin", "最小延迟（毫秒）", MAX_FLOW_DELAY_MS)
        maximum_input = FlowDelayInput("FlowDelayMax", "最大延迟（毫秒）", MAX_FLOW_DELAY_MS)
        delay_min_box, delay_max_box = minimum_input.spin, maximum_input.spin
        delay_min_box.setValue(delay_min_ms)
        delay_max_box.setValue(delay_max_ms)
        separator = QLabel("–")
        separator.setObjectName("Hint")
        separator.setAlignment(Qt.AlignCenter)
        delay_layout.addWidget(minimum_input, 1)
        delay_layout.addWidget(separator)
        delay_layout.addWidget(maximum_input, 1)
        for input_widget in (minimum_input, maximum_input):
            input_widget.focused.connect(
                lambda r=row: self.table_flow.scrollTo(
                    self.table_flow.model().index(r, 3), QAbstractItemView.EnsureVisible
                )
            )
        delay_max_box.setMinimum(delay_min_ms)
        maximum_input.update_step_buttons()
        self.table_flow.setCellWidget(row, 3, delay_cell)
        self._register_flow_row_controls(
            row, action_box, target_box, target_box.lineEdit(), delay_cell,
            delay_min_box, delay_min_box.lineEdit(), minimum_input.up_button, minimum_input.down_button,
            delay_max_box, delay_max_box.lineEdit(), maximum_input.up_button, maximum_input.down_button,
        )
        delay_min_box.valueChanged.connect(
            lambda value, r=row: self._on_flow_delay_min_changed(r, value)
        )
        action_box.currentIndexChanged.connect(lambda _=0, r=row: self._update_flow_row(r))
        self._update_flow_row(row)

    def _on_flow_delay_min_changed(self, row, value):
        _, delay_max_box = self._flow_delay_boxes(row)
        if delay_max_box is not None and delay_max_box.minimum() != value:
            delay_max_box.setMinimum(value)
            delay_max_box.parentWidget().update_step_buttons()

    @staticmethod
    def _configure_flow_target(target_box, action):
        """Offer relevant choices without overwriting existing or custom text."""
        text = target_box.currentText()
        if str(action).startswith("mouse_"):
            choices = ["左键", "右键", "中键", "侧键1", "侧键2"]
            hint = "选择或输入鼠标按键"
        elif str(action).startswith("key_"):
            choices = [*LETTER_KEYS, *(str(i) for i in range(10)),
                       *(f"F{i}" for i in range(1, 25)),
                       "Shift", "Ctrl", "Alt", "Space", "Enter", "Tab", "Esc",
                       "Left", "Right", "Up", "Down"]
            hint = "选择或输入键盘按键"
        else:
            choices = []
            hint = {"move": "例如 10,-5", "wheel": "例如 120", "delay": "无需目标"}.get(action, "输入参数")
        line_edit = target_box.lineEdit()
        combo_blocked = target_box.blockSignals(True)
        edit_blocked = line_edit.blockSignals(True)
        try:
            target_box.clear()
            target_box.addItems(choices)
            target_box.setEditText(text)
            line_edit.setPlaceholderText(hint)
            target_box.setToolTip(hint)
        finally:
            line_edit.blockSignals(edit_blocked)
            target_box.blockSignals(combo_blocked)

    def _update_flow_row(self, row):
        if not (0 <= row < self.table_flow.rowCount()):
            return
        action_box = self.table_flow.cellWidget(row, 1)
        target_box = self.table_flow.cellWidget(row, 2)
        delay_cell = self.table_flow.cellWidget(row, 3)
        if not action_box or not target_box or not delay_cell:
            return
        action = action_box.currentData()
        self._configure_flow_target(target_box, action)
        delay_cell.setEnabled(True)
        if action == "delay":
            target_box.setCurrentText("")
            target_box.setEnabled(False)
            delay_cell.setToolTip(
                "每次执行时在最小值和最大值之间随机等待；两值相同时为固定延迟。"
            )
        else:
            target_box.setEnabled(True)
            delay_cell.setToolTip(
                "在操作执行前随机等待指定范围；两值相同表示固定延迟。"
            )
        item = self.table_flow.item(row, 0)
        if item:
            item.setText(str(row + 1))
        self._resize_flow_columns()

    def _delete_flow_step(self):
        rows = self._selected_table_rows(self.table_flow)
        if not rows:
            return
        steps = self._flow_steps_from_table()
        for row in reversed(rows):
            del steps[row]
        self._set_flow_steps(steps)
        if steps:
            self._select_table_rows(self.table_flow, [min(rows[0], len(steps) - 1)])

    def _move_flow_step(self, delta):
        rows = self._selected_table_rows(self.table_flow)
        if not rows:
            return
        steps = self._flow_steps_from_table()
        moved = self._move_selected_rows(steps, rows, delta)
        self._set_flow_steps(steps)
        self._select_table_rows(self.table_flow, moved)

    def _current_mode_from_tabs(self):
        return ("script", "record", "flow")[self.macro_mode_tabs.currentIndex()]

    def _on_program_mode_changed(self, index):
        if self._loading_program or index < 0:
            return
        self.current_program_mode = ("script", "record", "flow")[index]
        self._update_program_summary()

    def _reset_program_gesture_options(self):
        self.combo_program_gesture.blockSignals(True)
        self.combo_program_gesture.clear()
        for label, gesture in PROGRAM_GESTURE_ITEMS:
            self.combo_program_gesture.addItem(label, gesture)
        self.combo_program_gesture.blockSignals(False)

    def _select_program_gesture(self, gesture, combo=None):
        combo = combo or self.combo_program_gesture
        index = combo.findData(gesture)
        if index < 0:
            label = next((label for label, item in GESTURE_ITEMS if item == gesture), str(gesture))
            combo.addItem(f"兼容：{label}", gesture)
            index = combo.count() - 1
        combo.setCurrentIndex(index)

    def _program_bindings(self, name):
        return [binding for binding in self.trigger.bindings if (
            (binding.action in (ActionType.PLAY_MACRO, ActionType.TOGGLE_MACRO)
             and binding.macro == name)
            or (binding.action == ActionType.RUN_SCRIPT and binding.param == name)
        )]

    def _program_binding(self, name=None):
        name = name or self.edit_macro_name.text().strip() or self.current_macro
        matches = self._program_bindings(name)
        return matches[0] if matches else None

    def _sync_editor_binding_fields(self, binding):
        # Saving the details must not leave the editor's hidden controls stale:
        # they are used again when saving the program or playback settings.
        was_loading = self._loading_program
        self._loading_program = True
        try:
            self.hk_program.set_value(binding.key if binding else 0,
                                      None if binding else "未绑定")
            if binding:
                self._select_program_gesture(binding.gesture)
        finally:
            self._loading_program = was_loading

    def _update_program_enabled_control(self, binding):
        self.btn_toggle_program.setEnabled(binding is not None and bool(self.current_macro))
        if binding is None:
            self.btn_toggle_program.setText("启用程序")
            self.lbl_program_enabled.setText("请先绑定热键并保存")
        else:
            self.btn_toggle_program.setText("停用程序" if binding.enabled else "启用程序")
            self.lbl_program_enabled.setText("已启用" if binding.enabled else "已停用")

    def _toggle_selected_program(self):
        bindings = self._program_bindings(self.current_macro) if self.current_macro else []
        if not bindings:
            return
        old_states = [binding.enabled for binding in bindings]
        old_profile_bindings = self.profile.bindings
        enabled = not bindings[0].enabled
        for binding in bindings:
            binding.enabled = enabled
        try:
            self._save_bindings()
        except Exception as error:
            for binding, old in zip(bindings, old_states):
                binding.enabled = old
            self.profile.bindings = old_profile_bindings
            self.trigger.set_bindings(self.trigger.bindings)
            QMessageBox.warning(self, "保存失败", f"无法更改程序状态：{error}")
            return
        self._sync_editor_binding_fields(bindings[0])
        self._refresh_bindings()
        self._update_program_summary()
        self._update_program_enabled_control(bindings[0])
        self.log(f"程序 {self.current_macro} 的热键触发已{'启用' if enabled else '停用'}", 3)

    def _set_program_playback_settings(self, program, binding=None):
        loops = binding.loops if binding else program.get("loop", 1)
        speed = binding.speed if binding else program.get("speed", 1.0)
        try:
            loops = int(loops)
        except (TypeError, ValueError):
            loops = 1
        try:
            speed = float(speed)
        except (TypeError, ValueError):
            speed = 1.0
        self.spin_loops.setValue(min(99999, max(0, loops)))
        self.spin_speed.setValue(min(20.0, max(0.1, speed)))

    @staticmethod
    def _binding_window_label(binding):
        if not binding or not (binding.window_process or binding.window_title):
            return "所有窗口"
        parts = [value for value in (binding.window_process, binding.window_title) if value]
        return " · ".join(parts)

    def _update_program_summary(self):
        if not hasattr(self, "lbl_program_summary"):
            return
        name = self.edit_macro_name.text().strip() or self.current_macro
        ready = bool(name and name == self.current_macro)
        mode = PROGRAM_MODES.get(self.current_program_mode, "宏")
        binding = self._program_binding(name) if name else None
        if binding:
            key_name = (BTN_NAMES.get(-binding.key, "鼠标按键") if is_mouse_binding(binding.key)
                        else vk_name(binding.key))
            state = "已启用" if binding.enabled else "已关闭"
            self.lbl_program_summary.setText(f"{mode} · {key_name} · {state}")
            trigger_text = f"{key_name} · {state}"
        else:
            draft_key = int(self.hk_program.value) if not ready else 0
            if name and draft_key:
                key_name = (BTN_NAMES.get(-draft_key, "鼠标按键") if is_mouse_binding(draft_key)
                            else vk_name(draft_key))
                self.lbl_program_summary.setText(f"{mode} · {key_name} · 保存后绑定")
            else:
                self.lbl_program_summary.setText(f"{mode} · 尚未绑定热键" if name else "新程序 · 选择模式并保存")
            trigger_text = "未绑定"

        if hasattr(self, "lbl_selected_program"):
            self.lbl_selected_program.setText(name or "选择一个程序开始")
            self.lbl_selected_mode.setText(mode if name else "程序内容、模式与触发器将在此显示")
            self.lbl_selected_trigger.setText(trigger_text)
            self.lbl_selected_window.setText(self._binding_window_label(binding))
            program = self.store.load_program(self.profile.name, name) if name else None
            if program:
                events = program.get("events", [])
                count = len(events)
                duration_us = events[-1].t_us if events else 0
                if program.get("mode") == "flow":
                    steps = program.get("flow_steps", [])
                    count = len(steps)
                    duration_us = sum(flow_delay_expected_us(step) for step in steps)
                self.lbl_selected_steps.setText(str(count))
                self.lbl_selected_duration.setText(f"{duration_us / 1000:.0f} ms")
            else:
                self.lbl_selected_steps.setText("—")
                self.lbl_selected_duration.setText("—")
            self.btn_edit_selected_program.setEnabled(ready)

    def _load_program_detail_fields(self):
        if not hasattr(self, "detail_hotkey"):
            return
        name = self.current_macro
        binding = self._program_binding(name) if name else None
        self._loading_program_detail = True
        try:
            self.detail_gesture.blockSignals(True)
            self.detail_gesture.clear()
            for label, gesture in PROGRAM_GESTURE_ITEMS:
                self.detail_gesture.addItem(label, gesture)
            if binding:
                self.detail_hotkey.set_value(binding.key)
                self._select_program_gesture(binding.gesture, self.detail_gesture)
                has_window_scope = bool(binding.window_process or binding.window_title)
                self.detail_scope.setCurrentIndex(
                    max(0, self.detail_scope.findData(has_window_scope))
                )
                self.detail_window_process.setText(binding.window_process)
                self.detail_window_title.setText(binding.window_title)
            else:
                self.detail_hotkey.set_value(0, "未绑定")
                self.detail_gesture.setCurrentIndex(
                    max(0, self.detail_gesture.findData(Gesture.TAP))
                )
                self.detail_scope.setCurrentIndex(0)
                self.detail_window_process.clear()
                self.detail_window_title.clear()
            enabled = bool(name)
            self.program_trigger_group.setEnabled(enabled)
            self.btn_save_program_detail.setEnabled(enabled)
            self._update_program_enabled_control(binding)
            self._program_detail_dirty = False
            self.lbl_program_detail_dirty.hide()
        finally:
            self.detail_gesture.blockSignals(False)
            self._loading_program_detail = False
        self._on_program_detail_scope_changed(mark=False)

    def _mark_program_detail_dirty(self, *args):
        if not self._loading_program_detail and self.current_macro:
            self._program_detail_dirty = True
            self.lbl_program_detail_dirty.show()

    def _on_program_detail_scope_changed(self, *args, mark=True):
        specific = bool(self.detail_scope.currentData())
        self.detail_window_process.setEnabled(specific and bool(self.current_macro))
        self.detail_window_title.setEnabled(specific and bool(self.current_macro))
        self.btn_capture_program_window.setEnabled(specific and bool(self.current_macro))
        self.btn_select_program_window.setEnabled(specific and bool(self.current_macro))
        if mark:
            self._mark_program_detail_dirty()

    def _save_program_detail(self):
        name = self.current_macro
        if not name:
            return False
        key = int(self.detail_hotkey.value)
        specific = bool(self.detail_scope.currentData())
        process = self.detail_window_process.text().strip() if specific else ""
        title = self.detail_window_title.text().strip() if specific else ""
        if specific and not (process or title):
            QMessageBox.warning(self, "运行范围不完整", "指定窗口范围至少需要填写进程名或标题关键字。")
            return False

        matches = self._program_bindings(name)
        if key == 0:
            for binding in matches:
                self.trigger.bindings.remove(binding)
        else:
            binding = matches[0] if matches else Binding(key=key)
            for duplicate in matches[1:]:
                self.trigger.bindings.remove(duplicate)
            binding.key = key
            binding.gesture = as_gesture(self.detail_gesture.currentData())
            if self.current_program_mode == "script":
                binding.action = ActionType.RUN_SCRIPT
                binding.macro = ""
                binding.param = name
            else:
                if binding.action == ActionType.RUN_SCRIPT:
                    binding.action = ActionType.PLAY_MACRO
                binding.macro = name
                binding.param = ""
            binding.loops = max(0, int(self.spin_loops.value()))
            binding.speed = float(self.spin_speed.value())
            binding.swallow = False
            binding.window_process = process
            binding.window_title = title
            if not matches:
                self.trigger.bindings.append(binding)

        self._save_bindings()
        self._sync_editor_binding_fields(self._program_binding(name))
        self._refresh_bindings()
        self._update_program_summary()
        self._load_program_detail_fields()
        self.log(f"已保存程序 {name} 的热键与运行范围", 3)
        return True

    def _select_program_process(self):
        dialog = ProcessPickerDialog(self)
        if dialog.exec() == QDialog.Accepted and dialog.selected_process():
            self.detail_window_process.setText(dialog.selected_process())
            # A title from a previously picked window would silently narrow the new scope.
            self.detail_window_title.clear()
            self._mark_program_detail_dirty()

    def _capture_program_window(self):
        self.btn_capture_program_window.setEnabled(False)
        self.btn_capture_program_window.setText("请切换到目标窗口…")
        QTimer.singleShot(2000, self._finish_capture_program_window)

    def _finish_capture_program_window(self):
        self.btn_capture_program_window.setText("拾取窗口")
        try:
            from ..window_watch import foreground_info
            process, title = foreground_info()
        except Exception as error:
            self.log(f"读取前台窗口失败：{error}", 0)
            self._on_program_detail_scope_changed()
            return
        if self._is_own_foreground(process, title):
            self.log("尚未切换到目标应用，请重新拾取并在两秒内切换窗口。", 2)
            self._on_program_detail_scope_changed()
            return
        self.detail_scope.setCurrentIndex(
            max(0, self.detail_scope.findData(True))
        )
        self.detail_window_process.setText(process)
        self.detail_window_title.setText(title)
        self._mark_program_detail_dirty()
        self._on_program_detail_scope_changed()

    def _on_program_hotkey_changed(self, key):
        if not self._loading_program:
            self._sync_program_binding()

    def _program_binding_field_changed(self, *args):
        if not self._loading_program:
            self._sync_program_binding()

    def _clear_program_hotkey(self):
        self.hk_program.set_value(0, "未绑定")
        self._sync_program_binding()

    def _sync_program_binding(self):
        # Do not create a persistent trigger for an unsaved program. Once saved,
        # current_macro is set and the selected hotkey is synchronized here.
        name = self.current_macro
        if not name or self._loading_program:
            self._update_program_summary()
            return
        saved_program = self.store.load_program(self.profile.name, name)
        mode = (saved_program.get("mode") if saved_program
                else self.current_program_mode)
        key = int(self.hk_program.value)
        matches = [b for b in self.trigger.bindings if (
            (b.action in (ActionType.PLAY_MACRO, ActionType.TOGGLE_MACRO) and b.macro == name)
            or (b.action == ActionType.RUN_SCRIPT and b.param == name)
        )]
        if key == 0:
            if matches:
                self.trigger.bindings.remove(matches[0])
                self._save_bindings()
        else:
            binding = matches[0] if matches else Binding(key=key)
            binding.key = key
            binding.gesture = as_gesture(self.combo_program_gesture.currentData())
            if mode == "script":
                binding.action = ActionType.RUN_SCRIPT
            elif binding.action == ActionType.RUN_SCRIPT:
                binding.action = ActionType.PLAY_MACRO
            binding.macro = "" if mode == "script" else name
            binding.param = name if mode == "script" else ""
            binding.loops = max(0, int(self.spin_loops.value()))
            binding.speed = float(self.spin_speed.value())
            binding.swallow = False
            # Existing bindings keep their main-window enabled state; newly
            # created bindings use Binding's enabled-by-default value.
            if not matches:
                self.trigger.bindings.append(binding)
            self._save_bindings()
        self._refresh_bindings()
        self._update_program_summary()
        self._load_program_detail_fields()

    def _on_program_item_clicked(self, item):
        name = str(item.data(Qt.UserRole) or item.text())
        if name != self.current_macro and self._program_detail_dirty:
            result = QMessageBox.question(
                self, "未保存更改", "当前程序的热键设置尚未保存，要先保存吗？",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes,
            )
            if result == QMessageBox.Yes and not self._save_program_detail():
                return
            if result == QMessageBox.Cancel:
                for row in range(self.list_macros.count()):
                    previous = self.list_macros.item(row)
                    if previous.data(Qt.UserRole) == self.current_macro:
                        self.list_macros.setCurrentItem(previous)
                        return
        self.load_macro(name)

    def _prepare_program_editor(self, name="", mode="script"):
        """Reset the reusable editor dialog; the active tab determines save mode."""
        self.current_macro = ""
        self.current_program_legacy = False
        self.current_program_mode = mode if mode in PROGRAM_MODES else "script"
        self.macro_events = []
        self.recorded_events = []
        self.spin_speed.setValue(1.0)
        self.spin_loops.setValue(1)
        self._loading_program = True
        self.edit_macro_name.setText(str(name or ""))
        self.edit_program_script.setPlainText(DEFAULT_SCRIPT_SOURCE)
        self._set_flow_steps([])
        self._fill_preview([])
        self._fill_editor_table()
        self.macro_mode_tabs.setCurrentIndex({"script": 0, "record": 1, "flow": 2}[self.current_program_mode])
        self._reset_program_gesture_options()
        self.combo_program_gesture.setCurrentIndex(
            max(0, self.combo_program_gesture.findData(Gesture.TAP))
        )
        key_in_use = any(b.key == -BTN_X1 and b.enabled for b in self.trigger.bindings)
        self.hk_program.set_value(-BTN_X1 if not key_in_use else 0)
        self._loading_program = False
        self._update_program_summary()

    def _restore_program_after_editor_cancel(self, previous_name):
        if previous_name:
            self.load_macro(previous_name)
            return
        self.current_macro = ""
        self.current_program_mode = "script"
        self.current_program_legacy = False
        self.edit_macro_name.clear()
        self.edit_program_script.setPlainText(DEFAULT_SCRIPT_SOURCE)
        self._set_flow_steps([])
        self.macro_events = []
        self.recorded_events = []
        self._fill_preview([])
        self._fill_editor_table()
        self.macro_mode_tabs.setCurrentIndex(0)
        self._update_program_summary()
        self._load_program_detail_fields()

    def _pause_other_programs_for_editor(self):
        """Suspend global triggers and stop jobs that could race the editor."""
        if self._program_editor_trigger_state is not None:
            return True
        self._program_editor_trigger_state = self.trigger.enabled
        self.trigger.set_enabled(False)
        self.btn_resume.setText("恢复宏")

        script_stopped = self._stop_script(wait_timeout=0.5)
        failures = []
        for operation in (self.engine.stop_play, self.engine.rapidfire_stop,
                          self.engine.release_all):
            try:
                operation()
            except Exception as error:
                failures.append(str(error))
        if failures:
            self.log("暂停程序时发生错误：" + "；".join(failures), 0)
        self.log("程序编辑期间已暂停其他程序触发", 2)
        return script_stopped and not failures

    def _resume_program_triggers_after_editor(self):
        previous_enabled = self._program_editor_trigger_state
        if previous_enabled is None:
            return
        self._program_editor_trigger_state = None
        self.trigger.set_enabled(previous_enabled)
        self.btn_resume.setText("暂停宏" if previous_enabled else "恢复宏")
        self.log("已恢复程序触发状态", 3 if previous_enabled else 2)

    def _enter_program_editor(self):
        if self._pause_other_programs_for_editor():
            return True
        self._resume_program_triggers_after_editor()
        QMessageBox.warning(
            self, "程序未能停止", "当前程序未能安全停止，暂时无法打开编辑器。请先停止运行中的程序后重试。"
        )
        return False

    def _new_program(self):
        # No creation-type prompt: the editor's selected mode is stored on save.
        previous_name = self.current_macro
        self._prepare_program_editor()
        self.tabs.setCurrentIndex(1)
        self.program_editor_dialog.setWindowTitle("添加程序")
        if not self._enter_program_editor():
            self._restore_program_after_editor_cancel(previous_name)
            return
        try:
            result = self.program_editor_dialog.exec()
        finally:
            self._resume_program_triggers_after_editor()
        if result != QDialog.Accepted:
            self._restore_program_after_editor_cancel(previous_name)

    def _open_program_editor(self, name=None):
        name = name or self.current_macro
        if not name:
            QMessageBox.information(self, "提示", "请先从程序库选择一个程序")
            return
        if self._program_detail_dirty:
            result = QMessageBox.question(
                self, "未保存更改", "当前程序的热键设置尚未保存，要先保存吗？",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes,
            )
            if result == QMessageBox.Yes and not self._save_program_detail():
                return
            if result == QMessageBox.Cancel:
                return
            if result == QMessageBox.No:
                self._load_program_detail_fields()
        previous_name = self.current_macro
        if not self._enter_program_editor():
            return
        try:
            self.load_macro(name)
            if self.current_macro != name:
                if previous_name:
                    self.load_macro(previous_name)
                return
            self.tabs.setCurrentIndex(1)
            self.program_editor_dialog.setWindowTitle(f"编辑程序 · {name}")
            result = self.program_editor_dialog.exec()
        finally:
            self._resume_program_triggers_after_editor()
        if result != QDialog.Accepted:
            self._restore_program_after_editor_cancel(name)

    def _edit_selected_program(self):
        item = self.list_macros.currentItem()
        name = (item.data(Qt.UserRole) if item else None) or self.current_macro
        self._open_program_editor(str(name) if name else None)

    def _save_and_close_program_editor(self):
        try:
            saved = self.save_macro()
        except Exception as error:
            self.log(f"程序保存失败：{error}", 0)
            QMessageBox.warning(self.program_editor_dialog, "保存失败", f"无法保存程序：{error}")
            return
        if saved:
            self.program_editor_dialog.accept()

    def _run_selected_program(self):
        name = self.current_macro
        if not name:
            self.log("请先从程序库选择一个程序。", 2)
            return
        program = self.store.load_program(self.profile.name, name)
        if not program or not self._play_bound_program(
                name, program.get("loop", 1), program.get("speed", 1.0)):
            self.log(f"程序 {name} 无法运行，请检查内容或先保存。", 2)

    def create_program(self, name, mode="script"):
        """Programmatic create helper; interactive creation uses the editor dialog."""
        name = str(name).strip()
        if not name:
            raise ValueError("请输入程序名称")
        if mode not in PROGRAM_MODES:
            raise ValueError(f"未知创建方式：{mode}")
        if name in self._all_program_names():
            raise ValueError(f"「{name}」已经存在")
        self._prepare_program_editor(name, mode)
        if not self.save_macro():
            raise ValueError(f"程序「{name}」保存失败")
        self.tabs.setCurrentIndex(1)
        return name

    def save_macro(self):
        dialog_parent = self.program_editor_dialog if self.program_editor_dialog.isVisible() else self
        name = self.edit_macro_name.text().strip() or self.current_macro
        if not name:
            QMessageBox.information(dialog_parent, "提示", "请先填写程序名称")
            return False
        old_name = self.current_macro
        if name != old_name and name in self._all_program_names():
            message = f"程序名称「{name}」已存在，请使用其他名称。"
            self.log(message, 2)
            QMessageBox.warning(dialog_parent, "名称重复", message)
            return False
        was_legacy = self.current_program_legacy
        mode = self._current_mode_from_tabs()
        source = self.edit_program_script.toPlainText() if mode == "script" else ""
        try:
            flow_steps = self._flow_steps_from_table() if mode == "flow" else []
            if mode == "script":
                events = []
            elif mode == "flow":
                events = compile_flow_steps(flow_steps)
            else:
                if not self._timeline_apply():
                    return False
                events = self._compress(self.macro_events) if self.macro_events else []
        except ValueError as e:
            self.log(f"流程保存失败：{e}", 0)
            QMessageBox.warning(dialog_parent, "流程无法保存", f"{e}\n\n请检查该行的操作和目标 / 参数。")
            match = re.match(r"第 (\d+) 步", str(e))
            if mode == "flow" and match:
                row = int(match.group(1)) - 1
                if 0 <= row < self.table_flow.rowCount():
                    self._select_table_rows(self.table_flow, [row])
                    target = self.table_flow.cellWidget(row, 2)
                    if target is not None:
                        target.setFocus(Qt.OtherFocusReason)
            return False

        try:
            info = self.store.save_program(
                self.profile.name, name, mode=mode, events=events, source=source,
                flow_steps=flow_steps, loop=self.spin_loops.value(),
                speed=self.spin_speed.value(), engine=self.engine,
            )
        except Exception as error:
            message = f"无法保存程序「{name}」：{error}"
            self.log(message, 0)
            QMessageBox.warning(dialog_parent, "保存失败", message)
            return False

        # The program JSON is the source of truth. Mark it as the current item
        # before saving profile metadata so a retry can resume if that second
        # write fails, instead of being rejected as a duplicate new name.
        self.current_macro = name
        self.current_program_mode = mode
        self.current_program_legacy = False
        self.macro_events = list(events)
        if mode == "record":
            self.recorded_events = list(events)

        if old_name and old_name != name:
            try:
                if was_legacy:
                    legacy_path = self.paths.script_path(old_name)
                    if not os.path.isfile(legacy_path):
                        legacy_path = os.path.join(self.paths.scripts, old_name)
                    if os.path.isfile(legacy_path):
                        os.remove(legacy_path)
                else:
                    self.store.delete_macro(self.profile.name, old_name)
            except OSError as e:
                self.log(f"新程序已保存，但旧程序 {old_name} 清理失败：{e}", 2)
            self.profile.macros.pop(old_name, None)
            for binding in self.trigger.bindings:
                refers_to_old = (
                    (binding.action in (ActionType.PLAY_MACRO, ActionType.TOGGLE_MACRO)
                     and binding.macro == old_name)
                    or (binding.action == ActionType.RUN_SCRIPT and binding.param == old_name)
                )
                if not refers_to_old:
                    continue
                if mode == "script":
                    binding.action = ActionType.RUN_SCRIPT
                    binding.macro = ""
                    binding.param = name
                else:
                    if binding.action == ActionType.RUN_SCRIPT:
                        binding.action = ActionType.PLAY_MACRO
                    binding.macro = name
                    binding.param = ""
        self.profile.macros[name] = info.to_dict()
        try:
            self.store.save(self.profile)
            self._sync_program_binding()
        except Exception as error:
            message = (
                f"程序内容已保存，但配置档案或触发设置未能保存：{error}。"
                "请检查保存目录权限后重试。"
            )
            self.log(message, 0)
            QMessageBox.warning(dialog_parent, "部分保存", message)
            return False
        self._refresh_macro_list(select_name=name)
        self._fill_editor_table()
        self._load_program_detail_fields()
        duration_ms = info.duration_us / 1000.0
        self.log(f"已保存{PROGRAM_MODES[mode]} {name}（{info.steps} 步 · {duration_ms:.0f} ms）", 3)
        return True

    def load_macro(self, name: str):
        if not name:
            return
        program = self.store.load_program(self.profile.name, name)
        legacy = False
        if program is None:
            script_path = self.paths.script_path(name)
            if not os.path.isfile(script_path):
                # The legacy script picker exposed filenames including .mxs/.txt.
                script_path = os.path.join(self.paths.scripts, name)
            if not os.path.isfile(script_path):
                self.log(f"找不到程序 {name}", 2)
                return
            try:
                with open(script_path, "r", encoding="utf-8") as f:
                    source = f.read()
            except OSError as e:
                self.log(f"读取脚本失败：{e}", 0)
                return
            program = {"name": name, "mode": "script", "source": source,
                       "flow_steps": [], "events": [], "loop": 1, "speed": 1.0}
            legacy = True

        mode = program.get("mode", "record")
        if mode not in PROGRAM_MODES:
            mode = "record"
        events = list(program.get("events", []))
        self.current_macro = name
        self.current_program_mode = mode
        self.current_program_legacy = legacy
        self.macro_events = events
        self.recorded_events = list(events) if mode == "record" else []
        self._loading_program = True
        self.edit_macro_name.setText(name)
        self.edit_program_script.setPlainText(program.get("source", ""))
        flow_steps = program.get("flow_steps", [])
        self._set_flow_steps(flow_steps)
        self._fill_preview(events if mode == "record" else [])
        self._fill_editor_table()
        self.macro_mode_tabs.setCurrentIndex({"script": 0, "record": 1, "flow": 2}[mode])
        self._reset_program_gesture_options()
        binding = self._program_binding(name)
        if binding:
            self.hk_program.set_value(binding.key)
            self._select_program_gesture(binding.gesture)
        else:
            self.hk_program.set_value(0, "未绑定")
            self.combo_program_gesture.setCurrentIndex(
                max(0, self.combo_program_gesture.findData(Gesture.TAP))
            )
        self._set_program_playback_settings(program, binding)
        self._loading_program = False
        self._update_program_summary()
        self._load_program_detail_fields()
        if events:
            self.engine.macro_set(events)
        self.log(f"已载入{PROGRAM_MODES[mode]} {name}", 3)

    def _delete_macro(self):
        items = [item for item in self.list_macros.selectedItems() if not item.isHidden()]
        if not items:
            return
        programs = [(str(item.data(Qt.UserRole) or item.text()), bool(item.data(Qt.UserRole + 1)))
                    for item in items]
        names = [name for name, _ in programs]
        display = "、".join(f"「{name}」" for name in names[:8])
        if len(names) > 8:
            display += f"等共 {len(names)} 个程序"
        if QMessageBox.question(self, "删除程序", f"确定删除 {display}？") != QMessageBox.Yes:
            return

        deleted, failures = [], []
        for name, is_legacy in programs:
            try:
                self.store.delete_macro(self.profile.name, name)
                if is_legacy:
                    legacy_path = self.paths.script_path(name)
                    if not os.path.isfile(legacy_path):
                        legacy_path = os.path.join(self.paths.scripts, name)
                    if os.path.isfile(legacy_path):
                        os.remove(legacy_path)
                deleted.append(name)
            except OSError as error:
                failures.append(f"{name}：{error}")
        if deleted:
            deleted_names = set(deleted)
            self.trigger.bindings = [
                b for b in self.trigger.bindings
                if not ((b.action in (ActionType.PLAY_MACRO, ActionType.TOGGLE_MACRO)
                         and b.macro in deleted_names)
                        or (b.action == ActionType.RUN_SCRIPT and b.param in deleted_names))
            ]
            for name in deleted:
                self.profile.macros.pop(name, None)
            try:
                self._save_bindings()
            except Exception as error:
                failures.append(f"保存触发配置：{error}")
            if self.current_macro in deleted_names:
                self.current_macro = ""
                self.current_program_mode = "record"
                self.current_program_legacy = False
                self.edit_macro_name.clear()
                self.edit_program_script.clear()
                self.macro_events = []
                self.recorded_events = []
            self._refresh_macro_list()
            self._update_program_summary()
            self._load_program_detail_fields()
            self.log(f"已删除程序：{'、'.join(deleted)}", 2)
        if failures:
            QMessageBox.warning(self, "删除未完全完成", "\n".join(failures))

    def _import_macro(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入宏", "", "MX Macro (*.mxm *.json)")
        if not path:
            return
        name = os.path.splitext(os.path.basename(path))[0]
        mode, source, flow_steps = "record", "", []
        loop_count, speed = 1, 1.0
        if path.lower().endswith(".json"):
            import json
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                events = [MxEvent.from_dict(d) for d in data.get("events", [])]
                mode = data.get("mode", "record")
                if mode not in PROGRAM_MODES:
                    mode = "record"
                source = data.get("source", "")
                flow_steps = data.get("flow_steps", data.get("flow", [])) or []
                loop_count = int(data.get("loop", 1))
                speed = float(data.get("speed", 1.0))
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
        self.current_program_legacy = False
        self.macro_events = list(events)
        self.recorded_events = list(events) if mode == "record" else []
        self._loading_program = True
        self.edit_macro_name.setText(name)
        self.edit_program_script.setPlainText(source)
        self._set_flow_steps(flow_steps)
        self._fill_preview(events if mode == "record" else [])
        self._fill_editor_table()
        self.macro_mode_tabs.setCurrentIndex({"script": 0, "record": 1, "flow": 2}[mode])
        self._reset_program_gesture_options()
        binding = self._program_binding(name)
        if binding:
            self.hk_program.set_value(binding.key)
            self._select_program_gesture(binding.gesture)
        else:
            self.hk_program.set_value(0, "未绑定")
            self.combo_program_gesture.setCurrentIndex(
                max(0, self.combo_program_gesture.findData(Gesture.TAP))
            )
        self._set_program_playback_settings({"loop": loop_count, "speed": speed}, binding)
        self._loading_program = False
        self.save_macro()
        self.log(f"已导入 {PROGRAM_MODES[mode]} {name}", 3)

    def _export_macro(self):
        import json

        name = self.current_macro or self.edit_macro_name.text().strip() or "program"
        mode = self._current_mode_from_tabs()
        try:
            source = self.edit_program_script.toPlainText() if mode == "script" else ""
            flow_steps = self._flow_steps_from_table() if mode == "flow" else []
            if mode == "script":
                events = []
            elif mode == "flow":
                events = compile_flow_steps(flow_steps)
            else:
                if not self._timeline_apply():
                    return
                events = list(self.macro_events)
        except ValueError as e:
            QMessageBox.warning(self, "导出失败", str(e))
            return

        filters = ("MX Macro Program (*.json)" if mode == "script" else
                   "MX Macro Binary (*.mxm);;MX Macro Program (*.json)")
        default_ext = ".json" if mode == "script" else ".mxm"
        path, selected_filter = QFileDialog.getSaveFileName(
            self, "导出程序", f"{name}{default_ext}", filters
        )
        if not path:
            return
        json_export = (mode == "script" or path.lower().endswith(".json")
                       or "*.json" in (selected_filter or ""))
        extension = ".json" if json_export else ".mxm"
        if not path.lower().endswith(extension):
            path = os.path.splitext(path)[0] + extension

        try:
            if json_export:
                payload = {
                    "name": name, "mode": mode, "source": source,
                    "flow_steps": flow_steps,
                    "events": [event.to_dict() for event in events],
                    "loop": self.spin_loops.value(), "speed": self.spin_speed.value(),
                }
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(payload, f, ensure_ascii=False, indent=2)
            else:
                if not events:
                    QMessageBox.information(self, "提示", "当前程序没有可导出的引擎事件")
                    return
                self.engine.macro_set(events)
                self.engine.macro_save(path)
            self.log(f"已导出程序 {path}", 3)
        except (EngineError, OSError, ValueError) as e:
            QMessageBox.warning(self, "导出失败", str(e))

    def play_macro(self):
        mode = self._current_mode_from_tabs()
        if mode == "script":
            self._run_script()
            return
        try:
            if mode == "flow":
                events = compile_flow_steps(self._flow_steps_from_table())
            else:
                if not self._timeline_apply():
                    return
                events = list(self.macro_events)
            if not events:
                self.log("当前程序没有可播放的事件，请先录制或添加流程步骤。", 2)
                return
            self.engine.macro_set(events)
            self.engine.play(self.spin_loops.value(), self.spin_speed.value())
            self.log(f"播放宏 {self.current_macro or '未命名'}（循环 {self.spin_loops.value() or '∞'}）", 3)
        except (EngineError, ValueError) as e:
            self.log(str(e), 0)

    def _play_bound_program(self, name: str, loops=1, speed=1.0) -> bool:
        program = self.store.load_program(self.profile.name, name)
        if program is None:
            return False
        mode = program.get("mode", "record")
        if mode == "script":
            return self._run_script_by_name(name)
        try:
            events = (compile_flow_steps(program.get("flow_steps", [])) if mode == "flow"
                      else list(program.get("events", [])))
            if not events:
                return False
            self.engine.macro_set(events)
            self.engine.play(loops=int(loops), speed=float(speed))
            return True
        except (EngineError, ValueError) as e:
            self.log(f"播放程序 {name} 失败：{e}", 0)
            return False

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
        if self._program_editor_trigger_state is not None:
            # Tray actions can still arrive while the modal editor is open.
            self.trigger.set_enabled(False)
            self.btn_resume.setText("恢复宏")
            self.log("编辑程序期间，其他程序保持暂停", 2)
            return
        self.trigger.set_enabled(not self.trigger.enabled)
        if self.trigger.enabled:
            self.btn_resume.setText("暂停宏")
            self.log("宏触发已启用", 3)
        else:
            self.btn_resume.setText("恢复宏")
            self.log("宏触发已暂停", 2)

    # ==================================================================== 编辑器
    def _fill_editor_table(self):
        self._timeline_rows = timeline_rows(self.macro_events)
        self._render_timeline()

    def _render_timeline(self):
        self._timeline_selected_snapshot = set()
        self._timeline_selection_anchor = None
        self.table_edit.setRowCount(0)
        for row, step in enumerate(self._timeline_rows):
            self.table_edit.insertRow(row)
            self.table_edit.setRowHeight(row, 54)
            number = QTableWidgetItem(str(row + 1))
            number.setFlags(number.flags() & ~Qt.ItemIsEditable)
            self.table_edit.setItem(row, 0, number)
            action = QComboBox()
            action.setMinimumHeight(34)
            for label, value in FLOW_ACTIONS:
                action.addItem(label, value)
            action.addItem("绝对移动（录制坐标）", "absolute_move")
            if step["action"] == "raw":
                action.addItem("原始事件（保留）", "raw")
            action.setCurrentIndex(action.findData(step["action"]))
            self.table_edit.setCellWidget(row, 1, action)
            target = QComboBox()
            target.setEditable(True)
            target.setMinimumHeight(34)
            target.setEditText(step["target"])
            self.table_edit.setCellWidget(row, 2, target)
            cell = QWidget()
            cell.setObjectName("FlowDelayRange")
            layout = QHBoxLayout(cell)
            layout.setContentsMargins(4, 4, 4, 4)
            layout.setSpacing(5)
            spins = []
            inputs = []
            for label, value in (("最小延迟", step["min_us"]), ("最大延迟", step["max_us"])):
                spin = QDoubleSpinBox()
                spin.setDecimals(3)
                spin.setRange(min(0, value / 1000), max(MAX_FLOW_DELAY_MS, value / 1000))
                spin.setValue(value / 1000)
                spin.setSingleStep(1)
                spin.setMinimumWidth(92)
                widget = NumericInput(spin, label, frame_name="FlowDelayInput", button_name="FlowStepButton")
                if spins:
                    layout.addWidget(QLabel("–"))
                layout.addWidget(widget)
                spins.append(spin)
                inputs.append(widget)
            self.table_edit.setCellWidget(row, 3, cell)
            controls = [action, target, target.lineEdit(), cell]
            for spin, widget in zip(spins, inputs):
                controls.extend((spin, spin.lineEdit(), widget.up_button, widget.down_button))
            for control in controls:
                control.setProperty("timelineSelectionRow", row)
                control.installEventFilter(self)
            action.currentIndexChanged.connect(lambda _=0, r=row: self._update_timeline_row(r))
            spins[0].valueChanged.connect(lambda value, maximum=spins[1]: maximum.setMinimum(value))
            spins[1].setMinimum(spins[0].value())
            self._update_timeline_row(row)

    def _update_timeline_row(self, row):
        action = self.table_edit.cellWidget(row, 1)
        target = self.table_edit.cellWidget(row, 2)
        if action is None or target is None:
            return
        current = action.currentData()
        self._configure_flow_target(target, "move" if current == "absolute_move" else current)
        target.setEnabled(current not in ("delay", "raw"))
        if current == "absolute_move":
            target.setToolTip("绝对屏幕坐标，例如 800,600")

    def _timeline_from_table(self):
        rows = []
        for row, original in enumerate(self._timeline_rows):
            action = self.table_edit.cellWidget(row, 1)
            target = self.table_edit.cellWidget(row, 2)
            cell = self.table_edit.cellWidget(row, 3)
            spins = cell.findChildren(QDoubleSpinBox)
            for spin in spins:
                spin.interpretText()
            step = dict(original)
            step.update(action=action.currentData(), target=target.currentText().strip(),
                        min_us=round(spins[0].value() * 1000), max_us=round(spins[1].value() * 1000))
            rows.append(step)
        return rows

    def _timeline_apply(self):
        try:
            rows = self._timeline_from_table()
            events = compile_timeline(rows)
        except ValueError as error:
            parent = self.program_editor_dialog if self.program_editor_dialog.isVisible() else self
            QMessageBox.warning(parent, "时间轴无法保存", f"{error}\n\n请检查该行的操作、目标和延迟。")
            match = re.match(r"第 (\d+) 步", str(error))
            if match:
                self._select_table_rows(self.table_edit, [int(match.group(1)) - 1])
            return False
        self._timeline_rows = rows
        self.macro_events = events
        self.recorded_events = list(events)
        self.engine.macro_set(events)
        return True

    def _insert_sleep(self):
        steps = self._timeline_from_table()
        row = self.table_edit.currentRow()
        idx = 0 if row < 0 else row + 1
        ev = MxEvent.from_dict({"type": EV_SLEEP, "a": self.spin_delay.value() * 1000})
        steps.insert(idx, timeline_rows([ev])[0])
        self._timeline_rows = steps
        self._render_timeline()
        self._select_table_rows(self.table_edit, [idx])

    def _add_step(self):
        steps = self._timeline_from_table()
        row = self.table_edit.currentRow()
        idx = len(steps) if row < 0 else row + 1
        ev = MxEvent.from_dict({"type": EV_MOUSE_DOWN, "a": 1})
        steps.insert(idx, timeline_rows([ev])[0])
        self._timeline_rows = steps
        self._render_timeline()
        self._select_table_rows(self.table_edit, [idx])

    def _del_step(self):
        rows = self._selected_table_rows(self.table_edit)
        if not rows:
            return
        steps = self._timeline_from_table()
        # Preserve the time slots of remaining actions when removing a recorded
        # action; explicit delay rows, in contrast, are removed completely.
        carry_min = carry_max = 0
        kept = []
        for index, step in enumerate(steps):
            if index in rows:
                if step["action"] != "delay":
                    carry_min += step["min_us"]
                    carry_max += step["max_us"]
                continue
            if step["action"] != "delay":
                step["min_us"] += carry_min
                step["max_us"] += carry_max
                carry_min = carry_max = 0
            kept.append(step)
        self._timeline_rows = kept
        self._render_timeline()
        if self._timeline_apply() and kept:
            self._select_table_rows(self.table_edit, [min(rows[0], len(kept) - 1)])

    def _move_step(self, delta):
        rows = self._selected_table_rows(self.table_edit)
        if not rows:
            return
        steps = self._timeline_from_table()
        # Each action keeps its own preceding wait, and explicit delay rows
        # keep their duration; neither is silently lost when rows are moved.
        moved = self._move_selected_rows(steps, rows, delta)
        self._timeline_rows = steps
        self._render_timeline()
        if self._timeline_apply():
            self._select_table_rows(self.table_edit, moved)

    def _compress_events(self):
        if not self._timeline_apply() or not self.macro_events:
            return
        n0 = len(self.macro_events)
        self.macro_events = self._compress(self.macro_events, force=True)
        self.recorded_events = list(self.macro_events)
        self.engine.macro_set(self.macro_events)
        self._fill_editor_table()
        self.log(f"压缩：{n0} → {len(self.macro_events)} 步", 3)

    # ==================================================================== 绑定
    def _refresh_bindings(self):
        """Refresh program cards after a program trigger rule is saved."""
        if hasattr(self, "list_macros"):
            self._refresh_macro_list()

    def _all_program_names(self):
        names = list(self.store.list_macros(self.profile.name))
        try:
            legacy = sorted(
                filename for filename in os.listdir(self.paths.scripts)
                if filename.endswith((".js", ".mxs", ".txt"))
            )
        except FileNotFoundError:
            legacy = []
        for filename in legacy:
            if filename not in names:
                names.append(filename)
        return names

    @staticmethod
    def _is_own_foreground(process, title):
        own_process = os.path.basename(sys.executable).casefold()
        process_is_python = own_process.startswith(("python", "pythonw"))
        packaged_process_matches = (not process_is_python
                                    and str(process or "").casefold() == own_process)
        return (packaged_process_matches
                or str(title or "").casefold().startswith("mx macro"))

    def _save_bindings(self):
        self.profile.bindings = [b.to_dict() for b in self.trigger.bindings]
        self.store.save(self.profile)
        self.trigger.set_bindings(self.trigger.bindings)

    # ==================================================================== 脚本
    def _refresh_script_list(self):
        # Compatibility name kept for callers from older UI code.
        self._refresh_macro_list()

    def _load_script(self, name):
        if name:
            self.load_macro(name)

    def _new_script(self):
        self._new_program()

    def _save_script(self):
        self.save_macro()

    def _check_script_syntax(self):
        if not hasattr(self, "edit_program_script") or not hasattr(self, "lbl_syntax"):
            return
        err = check_syntax(self.edit_program_script.toPlainText())
        if err:
            self.lbl_syntax.setText(f"语法错误：{err}")
            self.lbl_syntax.setObjectName("SyntaxError")
        else:
            self.lbl_syntax.setText("语法：OK")
            self.lbl_syntax.setObjectName("SyntaxSuccess")
        self.lbl_syntax.style().unpolish(self.lbl_syntax)
        self.lbl_syntax.style().polish(self.lbl_syntax)

    def _run_script(self):
        source = self.edit_program_script.toPlainText()
        if not source.strip():
            self.log("脚本内容为空", 2)
            return
        error = check_syntax(source)
        if error:
            self.log(f"脚本语法错误：{error}", 0)
            return
        self._start_script_source(source, self.current_macro or "编辑器")

    def _start_script_source(self, source: str, name: str):
        if not self._stop_script(wait_timeout=0.5):
            self.log("上一个脚本仍在退出，已阻止并发运行。", 0)
            return False
        label = name or "编辑器"
        self._script_runner = ScriptRunner(
            self.engine, source,
            log=lambda msg: self.log(f"[脚本:{label}] {msg}", 1),
            on_done=lambda: self.log(f"脚本 {label} 执行完成", 3),
            on_error=lambda error: self.script_failed.emit(f"脚本 {label} 运行失败：{error}"),
        )
        self._script_runner.start()
        self.log(f"脚本 {label} 开始执行", 3)
        return True

    def _on_script_error(self, message):
        self.log(message, 0)
        self.status_text.setText("脚本运行失败，请查看设置页日志")
        self.status_text.setToolTip(message)
        self._status_error_until = time.monotonic() + 8.0
        if getattr(self, "osd", None) and self.chk_osd.isChecked():
            self.osd.show_text(message, color="#CC4658")

    def _stop_script(self, wait_timeout=0.25):
        runner = self._script_runner
        if not runner or not runner.is_alive():
            return True
        runner.stop()
        runner.join(timeout=max(0.0, float(wait_timeout)))
        if runner.is_alive():
            self.log("脚本仍在退出，已拒绝启动另一个程序。", 0)
            return False
        self.log("脚本已停止", 2)
        return True

    def _run_script_by_name(self, name: str) -> bool:
        program = self.store.load_program(self.profile.name, name)
        if program is not None:
            if program.get("mode") != "script":
                self.log(f"程序 {name} 不是脚本模式", 0)
                return False
            source = program.get("source", "")
        else:
            path = self.paths.script_path(name)
            if not os.path.isfile(path):
                path = os.path.join(self.paths.scripts, name)
            if not os.path.isfile(path):
                self.log(f"找不到脚本 {name}", 0)
                return False
            try:
                with open(path, "r", encoding="utf-8") as f:
                    source = f.read()
            except OSError as e:
                self.log(f"读取脚本 {name} 失败：{e}", 0)
                return False
        if not source.strip():
            self.log(f"脚本 {name} 内容为空", 0)
            return False
        error = check_syntax(source)
        if error:
            self.log(f"脚本 {name} 语法错误：{error}", 0)
            return False
        return self._start_script_source(source, name)

    # ==================================================================== 性能
    def _reset_stats(self):
        self.engine.reset_stats()
        self.log("统计已重置", 3)

    # ==================================================================== 设置
    def _on_random_delay_min_changed(self, value):
        self.spin_rd_max.blockSignals(True)
        try:
            self.spin_rd_max.setMinimum(int(value))
            self.spin_rd_max.parentWidget().update_step_buttons()
        finally:
            self.spin_rd_max.blockSignals(False)
        self._apply_engine_settings()

    def _apply_engine_settings(self, *args):
        try:
            poll_ms = _bounded_int(self.spin_poll.value(), 4, 1, 50)
            speed_x = _bounded_float(self.sld_mult_x.value(), 1.0, 0.1, 5.0)
            speed_y = _bounded_float(self.sld_mult_y.value(), 1.0, 0.1, 5.0)
            delay_min = _bounded_int(self.spin_rd_min.value(), 0, 0, 5000)
            delay_max = max(delay_min, _bounded_int(self.spin_rd_max.value(), delay_min, 0, 5000))
            yjs_port = _bounded_int(self.spin_yjs_port.value(), 1, 1, 126)
            block_injected = self.chk_block_self.isChecked()
            timer_priority = self.chk_prio.isChecked()

            cfg = self.engine.get_config()
            cfg.poll_hz = 1000
            cfg.timer_priority = int(timer_priority)
            cfg.block_injected = int(block_injected)
            cfg.random_delay_min_us = delay_min
            cfg.random_delay_max_us = delay_max
            cfg.yjs_port = yjs_port
            self.engine.set_config(cfg)
            self.engine.set_speed(speed_x, speed_y)
            self.trigger.set_poll_ms(poll_ms)
            self.perf_text.setText(f"轮询间隔 {poll_ms} ms")

            self.profile.poll_ms = poll_ms
            self.profile.speed_mult_x = speed_x
            self.profile.speed_mult_y = speed_y
            self.profile.random_delay_min_us = delay_min
            self.profile.random_delay_max_us = delay_max
            self.app_settings.update({
                "block_injected": block_injected,
                "timer_priority": timer_priority,
                "yjs_port": yjs_port,
            })
        except Exception as e:
            self.log(f"应用设置失败：{e}", 0)

    def _update_window_rule_tooltip(self, item):
        if item is not None and item.column() < 3:
            item.setToolTip(item.text())

    def _add_window_rule(self):
        r = self.table_win.rowCount()
        self.table_win.insertRow(r)
        self.table_win.setItem(r, 0, _window_rule_text_item())
        self.table_win.setItem(r, 1, _window_rule_text_item())
        self.table_win.setItem(r, 2, _window_rule_text_item(self.profile.name))
        self.table_win.setItem(r, 3, _window_rule_check_item(True))

    def _del_window_rule(self):
        for row in reversed(self._selected_table_rows(self.table_win)):
            self.table_win.removeRow(row)

    def _pick_foreground(self):
        self.btn_pick_foreground.setEnabled(False)
        self.btn_pick_foreground.setText("请切换到目标窗口…")
        QTimer.singleShot(2000, self._finish_pick_foreground)

    def _finish_pick_foreground(self):
        self.btn_pick_foreground.setEnabled(True)
        self.btn_pick_foreground.setText("2 秒后抓取目标窗口")
        try:
            from ..window_watch import foreground_info
            proc, title = foreground_info()
        except Exception as e:
            self.log(f"读取前台窗口失败：{e}", 0)
            return
        if self._is_own_foreground(proc, title):
            self.log("尚未切换到目标应用；请再次点击，然后在两秒内切换窗口。", 2)
            return
        r = self.table_win.rowCount()
        self._add_window_rule()
        self.table_win.setItem(r, 0, _window_rule_text_item(proc))
        self.table_win.setItem(r, 1, _window_rule_text_item(title[:40]))
        self.table_win.setItem(r, 2, _window_rule_text_item(self.profile.name))
        self.log(f"抓取到 {proc} / {title[:40]}", 3)

    def _save_window_rules(self):
        rules = []
        valid_profiles = set(self.store.list_profiles()) | {self.profile.name}
        for row in range(self.table_win.rowCount()):
            def text_at(column):
                item = self.table_win.item(row, column)
                return item.text().strip() if item else ""

            process, title_kw, target = (text_at(0), text_at(1), text_at(2))
            if not process and not title_kw:
                continue  # 忽略空白占位行，避免无条件切档。
            if not target or target not in valid_profiles:
                self.log(f"窗口规则第 {row + 1} 行的目标档案无效，已跳过。", 2)
                continue
            check = self.table_win.item(row, 3)
            rules.append(WindowRule(
                process=process,
                title_kw=title_kw,
                profile=target,
                enabled=(check.checkState() == Qt.Checked if check else True),
            ).to_dict())
        self.profile.window_rules = rules
        self.store.save(self.profile)
        self.window_rules_changed.emit([WindowRule.from_dict(rule) for rule in rules])

    # ==================================================================== 档案
    def _refresh_profile_combo(self):
        names = self.store.list_profiles()
        self.combo_profile.blockSignals(True)
        self.combo_profile.clear()
        self.combo_profile.addItems(names)
        self.combo_profile.setCurrentText(self.profile.name)
        self.combo_profile.blockSignals(False)
        self._refresh_macro_list()

    def _refresh_macro_list(self, select_name=None):
        if not hasattr(self, "list_macros"):
            return
        selected_name = select_name or self.current_macro
        self.list_macros.blockSignals(True)
        self.list_macros.clear()
        selected_item = None
        for name in self._all_program_names():
            program = self.store.load_program(self.profile.name, name)
            is_legacy = program is None
            if program is not None:
                mode = program.get("mode", "record")
                event_count = len(program.get("events", []))
                duration_us = 0
                if mode == "flow":
                    duration_us = sum(
                        flow_delay_expected_us(step)
                        for step in program.get("flow_steps", [])
                    )
                elif program.get("events"):
                    duration_us = program["events"][-1].t_us
            else:
                mode = "script"
                event_count = 0
                duration_us = 0
            mode_label = PROGRAM_MODES.get(mode, "脚本")
            binding = self._program_binding(name)
            trigger_label = "未绑定"
            if binding:
                trigger_label = (BTN_NAMES.get(-binding.key, "鼠标按键")
                                 if is_mouse_binding(binding.key) else vk_name(binding.key))
            state = "🟢" if binding and binding.enabled else "🔴"
            item = QListWidgetItem(f"{state}  {name}     [{trigger_label}]")
            item.setSizeHint(QSize(180, 48))
            item.setData(Qt.UserRole, name)
            item.setData(Qt.UserRole + 1, is_legacy)
            item.setToolTip(
                f"{name}\n{mode_label} · {duration_us / 1000:.0f} ms\n"
                f"热键：{trigger_label} · {'已启用' if binding and binding.enabled else '未启用'}\n"
                f"范围：{self._binding_window_label(binding)}"
            )
            self.list_macros.addItem(item)
            if name == selected_name:
                selected_item = item
        if selected_item is not None:
            self.list_macros.setCurrentItem(selected_item)
        self.list_macros.blockSignals(False)
        self._filter_program_list(self.search_program.text())

    def _filter_program_list(self, text):
        if not hasattr(self, "list_macros"):
            return
        query = str(text or "").strip().casefold()
        visible_count = 0
        for row in range(self.list_macros.count()):
            item = self.list_macros.item(row)
            name = str(item.data(Qt.UserRole) or "")
            visible = not query or query in name.casefold()
            if not visible:
                item.setSelected(False)
            item.setHidden(not visible)
            visible_count += int(visible)
        has_programs = self.list_macros.count() > 0
        if not has_programs:
            self.lbl_empty_programs.setText("◈\n还没有程序\n点击“添加程序”开始创建")
        elif visible_count == 0:
            self.lbl_empty_programs.setText("未找到匹配的程序")
        self.list_macros.setVisible(visible_count > 0)
        self.lbl_empty_programs.setVisible(visible_count == 0)

    def _on_profile_combo(self, name):
        if name and name != self.profile.name:
            self._switch_profile(name)

    def _switch_profile(self, name: str):
        name = str(name or "").strip()
        if not name or name == self.profile.name:
            return
        if name not in self.store.list_profiles():
            self.log(f"找不到配置档案：{name}", 0)
            return
        self.store.save(self.profile)
        self.profile = self.store.load(name)
        self._load_profile_into_ui()
        try:
            self._persist_app_settings()
        except Exception as error:
            self.log(f"保存全局设置失败：{error}", 0)
        self.window_rules_changed.emit(
            [WindowRule.from_dict(rule) for rule in self.profile.window_rules]
        )
        self.log(f"已切换到配置 {name}", 3)

    def _load_profile_into_ui(self):
        self._normalize_profile_values()
        self.app_settings["profile"] = self.profile.name
        if hasattr(self, "lbl_profile_badge"):
            self.lbl_profile_badge.setText(f"◉  {self.profile.name}")
        self.current_macro = ""
        self.current_program_mode = "script"
        self.current_program_legacy = False
        self.macro_events = []
        self.recorded_events = []
        self._loading_program = True
        self.edit_macro_name.clear()
        self.edit_program_script.clear()
        self._set_flow_steps([])
        self._fill_preview([])
        self._fill_editor_table()
        self.macro_mode_tabs.setCurrentIndex(0)
        self.hk_program.set_value(0, "未绑定")
        self._reset_program_gesture_options()
        self.combo_program_gesture.setCurrentIndex(
            max(0, self.combo_program_gesture.findData(Gesture.TAP))
        )
        self._loading_program = False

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
        controls = (
            self.spin_poll, self.sld_mult_x, self.sld_mult_y,
            self.spin_rd_min, self.spin_rd_max,
        )
        for control in controls:
            control.blockSignals(True)
        try:
            self.spin_poll.setValue(self.profile.poll_ms)
            self.sld_mult_x.setValue(self.profile.speed_mult_x)
            self.sld_mult_y.setValue(self.profile.speed_mult_y)
            self.spin_rd_min.setValue(self.profile.random_delay_min_us)
            self.spin_rd_max.setRange(self.profile.random_delay_min_us, 5000)
            self.spin_rd_max.setValue(self.profile.random_delay_max_us)
        finally:
            for control in controls:
                control.blockSignals(False)
        for control in (self.spin_poll, self.spin_rd_min, self.spin_rd_max):
            control.parentWidget().update_step_buttons()
        self._apply_engine_settings()

        self.trigger.bindings = [Binding.from_dict(d) for d in self.profile.bindings]
        self.trigger.set_bindings(self.trigger.bindings)
        self._refresh_bindings()

        self.table_win.setRowCount(0)
        for r in self.profile.window_rules:
            rule = WindowRule.from_dict(r)
            i = self.table_win.rowCount()
            self.table_win.insertRow(i)
            self.table_win.setItem(i, 0, _window_rule_text_item(rule.process))
            self.table_win.setItem(i, 1, _window_rule_text_item(rule.title_kw))
            self.table_win.setItem(i, 2, _window_rule_text_item(rule.profile))
            self.table_win.setItem(i, 3, _window_rule_check_item(rule.enabled))

        self.spin_speed.setValue(1.0)
        self.spin_loops.setValue(1)
        self.chk_osd.setChecked(self.profile.osd_enabled)

        self._refresh_profile_combo()
        self._update_program_summary()
        self._load_program_detail_fields()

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
        self.log(f"[触发] {kind} · {desc}", 0 if kind == "error" else 3)
        if kind == "error":
            self.status_text.setText("触发失败，请查看设置页日志")
            self.status_text.setToolTip(desc)
            self._status_error_until = time.monotonic() + 8.0
        if getattr(self, "osd", None) and self.chk_osd.isChecked():
            if kind == "error":
                self.osd.show_text(f"触发失败\n{desc}", color="#CC4658")
            else:
                self.osd.show_text(f"{kind}\n{desc}")

    def _persist_app_settings(self):
        existing = self.store.load_settings()
        settings = dict(existing) if isinstance(existing, dict) else {}
        settings.update(self.app_settings)
        settings.update({
            "profile": self.profile.name,
            "channel": self.profile.channel,
            "minimize_to_tray": True,
            "osd": self.chk_osd.isChecked(),
            "block_injected": self.chk_block_self.isChecked(),
            "timer_priority": self.chk_prio.isChecked(),
            "yjs_port": self.spin_yjs_port.value(),
            "theme": self.theme_mode,
            "log_dir": self.log_directory,
        })
        self.store.save_settings(settings)
        self.app_settings = settings

    def closeEvent(self, e):
        # 保存所有状态
        try:
            self.store.save(self.profile)
            self._persist_app_settings()
        except Exception as error:
            self.log(f"保存退出状态失败：{error}", 0)
        # 有托盘时关闭窗口只是收到托盘，程序继续工作
        tray = getattr(self, "tray", None)
        if tray is not None and getattr(tray, "tray", None) is not None \
                and tray.tray.isVisible() and not getattr(self, "_really_quit", False):
            e.ignore()
            self.hide()
            tray.notify("MX Macro", "已最小化到托盘，宏继续工作（End 不生效，右键托盘退出）")
            return
        # A script must stop before the native engine is released or shut down.
        if not self._stop_script(wait_timeout=0.5):
            e.ignore()
            self.log("脚本尚未停止，请稍后再退出。", 0)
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
