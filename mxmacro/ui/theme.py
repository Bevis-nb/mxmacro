"""MX Macro 深色科技主题：深海蓝底色、青色信号线与柔和紫色层次。"""

BG = "#07111F"
BG_ALT = "#0A1728"
PANEL = "#0D1B2D"
PANEL_HI = "#13243A"
BORDER = "#1C3550"
BORDER_HI = "#2B4E70"
TEXT = "#E6F0FA"
TEXT_DIM = "#91A7BD"
ACCENT = "#49D8FF"
ACCENT_2 = "#9278FF"
OK = "#44E3A4"
WARN = "#FFC56A"
ERR = "#FF7189"

QSS = f"""
QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 12px;
}}
QMainWindow, QDialog {{ background: {BG}; }}
QDialog {{ border: 1px solid {BORDER}; }}

QGroupBox {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 12px;
    margin-top: 18px;
    padding-top: 12px;
    font-weight: 700;
    color: {ACCENT};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 14px;
    padding: 3px 10px;
    background: {PANEL_HI};
    border: 1px solid {BORDER};
    border-radius: 7px;
    color: {ACCENT};
}}

QLabel {{ background: transparent; }}
QLabel#Hint {{ color: {TEXT_DIM}; font-size: 11px; }}
QLabel#BigValue {{ color: {ACCENT}; font-size: 14px; font-weight: 700; }}
QLabel#Badge {{
    background: {PANEL_HI}; border: 1px solid {BORDER_HI};
    border-radius: 8px; padding: 5px 11px; font-weight: 700;
}}
QLabel#Eyebrow {{ color: {ACCENT}; font-size: 10px; font-weight: 800; }}
QLabel#HeroTitle {{ color: {TEXT}; font-size: 27px; font-weight: 800; }}
QFrame#ProgramHero {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #10263B, stop:0.58 #102038, stop:1 #1B1D42);
    border: 1px solid #2B5878; border-radius: 16px;
}}

QPushButton {{
    background: {PANEL_HI};
    border: 1px solid {BORDER_HI};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
    color: {TEXT};
}}
QPushButton:hover {{ background: #1A3451; border-color: {ACCENT}; color: white; }}
QPushButton:pressed {{ background: #0A182A; }}
QPushButton:disabled {{ color: #52667D; border-color: #192B40; background: #0A1523; }}
QPushButton#Primary {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #087FAE, stop:0.55 #286BC4, stop:1 #6657CE);
    border: 1px solid #3988C2; color: white; font-weight: 800;
}}
QPushButton#Primary:hover {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #12A9D7, stop:0.55 #3888E7, stop:1 #806FE7);
    border-color: #7BE5FF;
}}
QPushButton#Danger {{ border-color: #78374B; color: #FF9BAB; background: #281827; }}
QPushButton#Danger:hover {{ background: #4A1B2C; border-color: {ERR}; }}
QPushButton#Ghost {{ background: transparent; border: 1px dashed {BORDER_HI}; }}
QPushButton#Small {{ padding: 4px 9px; min-width: 42px; font-size: 11px; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background: {BG_ALT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 9px;
    selection-background-color: {ACCENT};
    selection-color: #04121F;
}}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: {BORDER_HI}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{
    image: none; border-left: 4px solid transparent;
    border-right: 4px solid transparent; border-top: 5px solid {TEXT_DIM};
    margin-right: 7px;
}}
QComboBox QAbstractItemView {{
    background: {PANEL_HI}; border: 1px solid {BORDER_HI};
    selection-background-color: #1D3A58; outline: none;
}}

QSlider::groove:horizontal {{ height: 5px; background: {BORDER}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::handle:horizontal {{
    background: #DFF8FF; border: 2px solid {ACCENT}; width: 13px;
    margin: -5px 0; border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{ background: white; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 5px;
    border: 1px solid {BORDER_HI}; background: {BG_ALT};
}}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

QTableWidget, QListWidget, QTreeWidget {{
    background: {BG_ALT}; border: 1px solid {BORDER};
    border-radius: 10px; gridline-color: #172A40;
    selection-background-color: #193A57; alternate-background-color: #0B1A2B;
    outline: none;
}}
QHeaderView::section {{
    background: {PANEL_HI}; color: {TEXT_DIM}; border: none;
    border-bottom: 1px solid {BORDER}; padding: 8px 7px; font-weight: 700;
}}
QTableWidget::item, QListWidget::item {{ padding: 5px; border-bottom: 1px solid #12243A; }}
QTableWidget::item:selected, QListWidget::item:selected {{
    background: #183650; color: {TEXT};
}}
QListWidget::item {{ border-radius: 6px; margin: 2px 4px; }}

QTabWidget::pane {{
    border: 1px solid {BORDER}; border-radius: 10px; top: -1px;
    background: {BG};
}}
QTabBar::tab {{
    background: transparent; color: {TEXT_DIM};
    padding: 9px 18px; margin-right: 4px;
    border: 1px solid transparent; border-radius: 8px;
    font-weight: 700;
}}
QTabBar::tab:selected {{ color: {ACCENT}; background: {PANEL}; border-color: {BORDER}; }}
QTabBar::tab:hover {{ color: {TEXT}; background: #0D1B2D; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER_HI}; border-radius: 5px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background: {ACCENT}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {BORDER_HI}; border-radius: 5px; }}
QSplitter::handle {{ background: {BORDER}; }}
QStatusBar {{ background: {BG_ALT}; border-top: 1px solid {BORDER}; color: {TEXT_DIM}; }}
QToolTip {{ background: {PANEL_HI}; color: {TEXT}; border: 1px solid {ACCENT}; padding: 6px; }}
QMenu {{ background: {PANEL_HI}; border: 1px solid {BORDER_HI}; padding: 4px; }}
QMenu::item {{ padding: 7px 24px; border-radius: 5px; }}
QMenu::item:selected {{ background: #1D3A58; }}
"""

TITLE_BAR_QSS = f"""
QWidget#TitleBar {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #07111F, stop:0.65 #0E1C32, stop:1 #141D38);
    border-bottom: 1px solid {BORDER};
}}
QLabel#TitleText {{ color: {TEXT}; font-size: 13px; font-weight: 800; }}
QLabel#TitleVer {{ color: {TEXT_DIM}; font-size: 10px; }}
QPushButton#WinBtn {{
    background: transparent; border: none; border-radius: 6px;
    color: {TEXT_DIM}; font-size: 14px; padding: 0; min-width: 34px; min-height: 26px;
}}
QPushButton#WinBtn:hover {{ background: {PANEL_HI}; color: {TEXT}; }}
QPushButton#WinClose:hover {{ background: #7F243B; color: white; }}
"""
