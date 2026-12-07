"""MX Macro 的浅色 / 深色主题令牌与 Qt 样式表。"""

LIGHT = {
    "BG": "#F5F7FC",
    "BG_ALT": "#F8F9FC",
    "PANEL": "#FFFFFF",
    "PANEL_HI": "#F0F2FA",
    "BORDER": "#E7EAF2",
    "BORDER_HI": "#D3D9E7",
    "TEXT": "#22243A",
    "TEXT_DIM": "#7C8296",
    "ACCENT": "#6338D2",
    "ACCENT_2": "#268FE1",
    "OK": "#138A65",
    "WARN": "#B97816",
    "ERR": "#CC4658",
}

DARK = {
    "BG": "#111827",
    "BG_ALT": "#182231",
    "PANEL": "#1F2937",
    "PANEL_HI": "#273548",
    "BORDER": "#374151",
    "BORDER_HI": "#536174",
    "TEXT": "#E5E7EB",
    "TEXT_DIM": "#A3AFBF",
    "ACCENT": "#9A83FF",
    "ACCENT_2": "#55B3F4",
    "OK": "#45D6A0",
    "WARN": "#F3BA55",
    "ERR": "#FF7D86",
}

# Existing UI modules import these names for semantic paint and status colors.
BG = LIGHT["BG"]
BG_ALT = LIGHT["BG_ALT"]
PANEL = LIGHT["PANEL"]
PANEL_HI = LIGHT["PANEL_HI"]
BORDER = LIGHT["BORDER"]
BORDER_HI = LIGHT["BORDER_HI"]
TEXT = LIGHT["TEXT"]
TEXT_DIM = LIGHT["TEXT_DIM"]
ACCENT = LIGHT["ACCENT"]
ACCENT_2 = LIGHT["ACCENT_2"]
OK = LIGHT["OK"]
WARN = LIGHT["WARN"]
ERR = LIGHT["ERR"]


def palette_for(mode="light"):
    return DARK if str(mode).casefold() == "dark" else LIGHT


def qss_for(mode="light"):
    mode = "dark" if str(mode).casefold() == "dark" else "light"
    c = palette_for(mode)
    return f"""
QWidget {{
    background: {c['BG']};
    color: {c['TEXT']};
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}}
QMainWindow {{ background: transparent; }}
QDialog {{ background: {c['BG']}; border: 1px solid {c['BORDER']}; }}
QWidget#AppShell {{ background: transparent; }}
QWidget#Workspace {{
    background: {c['PANEL']}; border: 1px solid {c['BORDER']}; border-radius: 22px;
}}
QWidget#WorkspaceBody {{ background: {c['PANEL']}; }}
QWidget#NavRail {{
    background: {c['PANEL']}; border-right: 1px solid {c['BORDER']};
}}
QWidget#MainContent {{ background: {c['BG_ALT']}; }}
QWidget#StatusBar {{
    background: {c['PANEL']}; border-top: 1px solid {c['BORDER']};
    border-bottom-left-radius: 22px; border-bottom-right-radius: 22px;
}}
QWidget#MainTabs {{ background: transparent; }}
QTabWidget#MainTabs::pane {{ border: none; background: transparent; }}
QLabel#NavLogo {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {c['ACCENT']}, stop:1 {c['ACCENT_2']});
    color: white; border-radius: 14px; font-size: 14px; font-weight: 900;
}}
QLabel#PageTitle {{ color: {c['TEXT']}; font-size: 21px; font-weight: 800; }}
QLabel#PageSubtitle {{ color: {c['TEXT_DIM']}; font-size: 12px; }}
QPushButton#NavButton {{
    background: transparent; border: none; border-radius: 13px; color: {c['TEXT_DIM']};
    padding: 0; font-size: 20px; font-weight: 700;
}}
QPushButton#NavButton:hover {{ background: {c['PANEL_HI']}; color: {c['ACCENT']}; }}
QPushButton#NavButton:checked {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {c['ACCENT']}, stop:1 {c['ACCENT_2']});
    color: white;
}}

QGroupBox {{
    background: {c['PANEL']};
    border: 1px solid {c['BORDER']};
    border-radius: 14px;
    margin-top: 18px;
    padding-top: 12px;
    font-weight: 700;
    color: {c['TEXT']};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 14px;
    padding: 3px 10px;
    background: {c['PANEL']};
    border: 1px solid {c['BORDER']};
    border-radius: 7px;
    color: {c['ACCENT']};
}}

QLabel {{ background: transparent; }}
QLabel#Hint {{ color: {c['TEXT_DIM']}; font-size: 12px; }}
QLabel#BigValue {{ color: {c['ACCENT']}; font-size: 14px; font-weight: 700; }}
QLabel#MetricValue {{ color: {c['ACCENT']}; font-size: 19px; font-weight: 700; }}
QLabel#Badge {{
    background: {c['PANEL_HI']}; border: 1px solid {c['BORDER_HI']};
    border-radius: 8px; padding: 5px 11px; font-weight: 700;
}}
QLabel#Eyebrow {{ color: {c['ACCENT']}; font-size: 10px; font-weight: 800; }}
QLabel#HeroTitle {{ color: {c['TEXT']}; font-size: 27px; font-weight: 800; }}
QLabel#HomeTitle {{ color: {c['TEXT']}; font-size: 20px; font-weight: 800; }}
QLabel#HomeMouseStatus {{ color: {c['TEXT_DIM']}; font-size: 12px; }}
QLabel#MonitorState {{ color: {c['OK']}; font-weight: 700; }}
QLabel#MonitorStatePaused {{ color: {c['WARN']}; font-weight: 700; }}
QLabel#SyntaxError {{ color: {c['ERR']}; font-size: 12px; }}
QLabel#SyntaxSuccess {{ color: {c['OK']}; font-size: 12px; }}
QLabel#RecordingState {{ color: {c['ERR']}; font-weight: 700; }}
QLabel#SettingsHeading {{ color: {c['TEXT']}; font-size: 22px; font-weight: 800; }}
QLabel#AboutTitle {{ color: {c['TEXT']}; font-size: 26px; font-weight: 800; }}
QLabel#AboutSubtitle {{ color: {c['TEXT_DIM']}; font-size: 13px; }}
QLabel#AboutBody {{ color: {c['TEXT']}; font-size: 13px; }}
QLabel#FeatureTitle {{ color: {c['TEXT']}; font-size: 14px; font-weight: 700; }}
QLabel#EmptyState {{
    background: {c['PANEL']}; border: 1px dashed {c['BORDER_HI']};
    border-radius: 12px; color: {c['TEXT_DIM']}; padding: 18px;
    font-size: 13px;
}}
QLabel#Unsaved {{ color: {c['WARN']}; font-weight: 700; }}
QFrame#ProgramHero {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
        stop:0 {('#EEE9FF' if mode == 'light' else '#2B3150')},
        stop:0.58 {('#EAF4FF' if mode == 'light' else '#233348')},
        stop:1 {c['PANEL']});
    border: 1px solid {c['BORDER_HI']}; border-radius: 16px;
}}
QGroupBox#ProgramLibrary {{
    background: {c['PANEL_HI']}; border-color: {c['BORDER']}; border-radius: 16px;
}}
QGroupBox#ProgramLibrary::title {{ background: {c['PANEL_HI']}; }}
QFrame#HomeHero {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 {('#F0ECFF' if mode == 'light' else '#26324A')},
        stop:0.56 {('#EDF5FF' if mode == 'light' else '#232E43')},
        stop:1 {c['PANEL']});
    border: 1px solid {c['BORDER']}; border-radius: 16px;
}}
QFrame#AboutHero {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {c['PANEL']}, stop:1 {c['PANEL_HI']});
    border: 1px solid {c['BORDER']}; border-radius: 16px;
}}
QFrame#FeatureCard {{
    background: {c['PANEL']}; border: 1px solid {c['BORDER']}; border-radius: 14px;
}}
QLabel#BrandMark {{
    background: {c['ACCENT']}; color: white; border-radius: 14px;
    font-size: 20px; font-weight: 800;
}}
QPushButton {{
    background: {c['PANEL']};
    border: 1px solid {c['BORDER_HI']};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
    color: {c['TEXT']};
}}
QPushButton:hover {{ background: {c['PANEL_HI']}; border-color: {c['ACCENT']}; }}
QPushButton:pressed {{ background: {c['BG_ALT']}; }}
QPushButton:disabled {{ color: {c['TEXT_DIM']}; border-color: {c['BORDER']}; background: {c['BG_ALT']}; }}
QPushButton#Primary {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {c['ACCENT']}, stop:1 {c['ACCENT_2']});
    border: 1px solid {c['ACCENT']}; color: white; font-weight: 700;
}}
QPushButton#Primary:hover {{ background: {c['ACCENT_2']}; border-color: {c['ACCENT_2']}; color: white; }}
QPushButton#Danger {{ border-color: #D69AA0; color: {c['ERR']}; background: {c['PANEL']}; }}
QPushButton#Danger:hover {{ background: {c['ERR']}; border-color: {c['ERR']}; color: white; }}
QPushButton#ProgramToggle {{ color: {c['ACCENT']}; border-color: {c['ACCENT']}; padding: 6px 14px; }}
QPushButton#ProgramToggle:checked {{ background: {c['PANEL_HI']}; }}
QPushButton#ProgramToggle:disabled {{ color: {c['TEXT_DIM']}; border-color: {c['BORDER']}; }}
QPushButton#Ghost {{ background: transparent; border: 1px dashed {c['BORDER_HI']}; }}
QPushButton#Small {{ padding: 4px 9px; min-width: 42px; font-size: 11px; }}
QPushButton#ThemeBtn {{ padding: 0; min-width: 34px; max-width: 34px; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background: {c['BG_ALT']};
    border: 1px solid {c['BORDER']};
    border-radius: 8px;
    padding: 6px 9px;
    selection-background-color: {c['ACCENT']};
    selection-color: white;
}}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: {c['BORDER_HI']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {c['ACCENT']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{
    image: none; border-left: 4px solid transparent;
    border-right: 4px solid transparent; border-top: 5px solid {c['TEXT_DIM']};
    margin-right: 7px;
}}
QComboBox QAbstractItemView {{
    background: {c['PANEL']}; border: 1px solid {c['BORDER_HI']};
    selection-background-color: {c['PANEL_HI']}; outline: none;
}}
QTableWidget#FlowTable {{ font-size: 13px; alternate-background-color: {c['PANEL']}; }}
QTableWidget#FlowTable QComboBox,
QTableWidget#FlowTable QLineEdit,
QTableWidget#FlowTable QSpinBox {{
    font-size: 14px; min-height: 32px; padding: 3px 8px;
}}
QTableWidget#FlowTable QComboBox::drop-down {{ width: 26px; }}
QFrame#FlowDelayInput, QFrame#NumericInput {{
    background: {c['PANEL']}; border: 1px solid {c['BORDER_HI']}; border-radius: 8px;
}}
QFrame#FlowDelayInput[inputFocus="true"], QFrame#NumericInput[inputFocus="true"] {{ border: 1px solid {c['ACCENT']}; }}
QFrame#FlowDelayInput QSpinBox, QFrame#NumericInput QSpinBox, QFrame#NumericInput QDoubleSpinBox {{
    background: transparent; border: none; padding: 0 7px; min-height: 0;
    font-size: 14px;
}}
QFrame#FlowDelayInput QSpinBox:focus, QFrame#NumericInput QSpinBox:focus, QFrame#NumericInput QDoubleSpinBox:focus {{ border: none; }}
QToolButton#FlowStepButton, QToolButton#NumericStepButton {{
    background: {c['PANEL_HI']}; color: {c['TEXT_DIM']};
    border: none; border-left: 1px solid {c['BORDER']}; padding: 0;
}}
QToolButton#FlowStepButton[direction="up"], QToolButton#NumericStepButton[direction="up"] {{ border-top-right-radius: 7px; }}
QToolButton#FlowStepButton[direction="down"], QToolButton#NumericStepButton[direction="down"] {{
    border-top: 1px solid {c['BORDER']}; border-bottom-right-radius: 7px;
}}
QToolButton#FlowStepButton:disabled, QToolButton#NumericStepButton:disabled {{ color: {c['BORDER_HI']}; }}
QToolButton#FlowStepButton:hover, QToolButton#NumericStepButton:hover {{ background: {c['BORDER']}; color: {c['ACCENT']}; }}
QToolButton#FlowStepButton:pressed, QToolButton#NumericStepButton:pressed {{ background: {c['BORDER_HI']}; }}
QToolButton#FlowStepButton:focus, QToolButton#NumericStepButton:focus {{ color: {c['ACCENT']}; }}


QSlider::groove:horizontal {{ height: 5px; background: {c['BORDER']}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {c['ACCENT']}; border-radius: 3px; }}
QSlider::handle:horizontal {{
    background: {c['PANEL']}; border: 2px solid {c['ACCENT']}; width: 13px;
    margin: -5px 0; border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{ background: {c['PANEL_HI']}; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 5px;
    border: 1px solid {c['BORDER_HI']}; background: {c['BG_ALT']};
}}
QCheckBox::indicator:hover {{ border-color: {c['ACCENT']}; }}
QCheckBox::indicator:checked {{ background: {c['ACCENT']}; border-color: {c['ACCENT']}; }}

QTableWidget, QListWidget, QTreeWidget {{
    background: {c['BG_ALT']}; border: 1px solid {c['BORDER']};
    border-radius: 10px; gridline-color: {c['BORDER']};
    selection-background-color: {c['PANEL_HI']}; alternate-background-color: {c['BG_ALT']};
    outline: none;
}}
QHeaderView::section {{
    background: {c['PANEL_HI']}; color: {c['TEXT_DIM']}; border: none;
    border-bottom: 1px solid {c['BORDER']}; padding: 8px 7px; font-weight: 700;
}}
QTableWidget::item {{ padding: 5px; border-bottom: 1px solid {c['BORDER']}; }}
QListWidget::item {{
    background: {c['PANEL']}; border: 1px solid {c['BORDER']};
    border-radius: 12px; padding: 10px 12px; margin: 4px;
}}
QListWidget::item:selected {{
    background: {c['PANEL_HI']}; color: {c['TEXT']}; border: 1px solid {c['ACCENT']};
}}
QListWidget::item:hover:!selected {{ border-color: {c['BORDER_HI']}; background: {c['PANEL_HI']}; }}

QTabWidget::pane {{
    border: 1px solid {c['BORDER']}; border-radius: 10px; top: -1px;
    background: {c['BG']};
}}
QTabBar::tab {{
    background: transparent; color: {c['TEXT_DIM']};
    padding: 9px 18px; margin-right: 4px;
    border: 1px solid transparent; border-radius: 8px;
    font-weight: 700;
}}
QTabBar::tab:selected {{ color: {c['ACCENT']}; background: {c['PANEL']}; border-color: {c['BORDER']}; }}
QTabBar::tab:hover {{ color: {c['TEXT']}; background: {c['PANEL_HI']}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c['BORDER_HI']}; border-radius: 5px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background: {c['ACCENT']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {c['BORDER_HI']}; border-radius: 5px; }}
QSplitter::handle {{ background: {c['BORDER']}; }}
QStatusBar {{ background: {c['PANEL']}; border-top: 1px solid {c['BORDER']}; color: {c['TEXT_DIM']}; }}
QToolTip {{ background: {c['PANEL']}; color: {c['TEXT']}; border: 1px solid {c['BORDER_HI']}; padding: 6px; }}
QMenu {{ background: {c['PANEL']}; border: 1px solid {c['BORDER_HI']}; padding: 4px; }}
QMenu::item {{ padding: 7px 24px; border-radius: 5px; }}
QMenu::item:selected {{ background: {c['PANEL_HI']}; }}
"""


def title_bar_qss_for(mode="light"):
    c = palette_for(mode)
    return f"""
QWidget#TitleBar {{
    background: {c['PANEL']};
    border-bottom: 1px solid {c['BORDER']};
    border-top-left-radius: 22px; border-top-right-radius: 22px;
}}
QLabel#TitleText {{ color: {c['TEXT']}; font-size: 13px; font-weight: 800; }}
QLabel#TitleVer {{ color: {c['TEXT_DIM']}; font-size: 10px; }}
QPushButton#WinBtn, QPushButton#ThemeBtn, QPushButton#WinClose {{
    background: transparent; border: none; border-radius: 6px;
    color: {c['TEXT_DIM']}; font-size: 14px; padding: 0; min-width: 34px; min-height: 26px;
}}
QPushButton#WinBtn:hover, QPushButton#ThemeBtn:hover {{ background: {c['PANEL_HI']}; color: {c['TEXT']}; }}
QPushButton#WinClose:hover {{ background: {c['ERR']}; color: white; }}
"""


QSS = qss_for("light")
TITLE_BAR_QSS = title_bar_qss_for("light")
