"""深色主题（延续仓库里瞄准软件那套深蓝霓虹风，保持一致观感）。"""

BG = "#0B1220"
BG_ALT = "#0F172A"
PANEL = "#111C30"
PANEL_HI = "#16233B"
BORDER = "#1E3A5F"
BORDER_HI = "#2B4E7A"
TEXT = "#E2E8F0"
TEXT_DIM = "#94A3B8"
ACCENT = "#38BDF8"
ACCENT_2 = "#A78BFA"
OK = "#34D399"
WARN = "#F59E0B"
ERR = "#F87171"

QSS = f"""
QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 12px;
}}
QMainWindow, QDialog {{ background: {BG}; }}

QGroupBox {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 10px;
    margin-top: 16px;
    padding-top: 10px;
    font-weight: 700;
    color: {ACCENT};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 2px 10px;
    background: {PANEL_HI};
    border-radius: 6px;
    color: {ACCENT};
}}

QLabel {{ background: transparent; }}
QLabel#Hint {{ color: {TEXT_DIM}; font-size: 11px; }}
QLabel#BigValue {{ color: {ACCENT}; font-size: 13px; font-weight: 700; }}
QLabel#Badge {{
    background: {PANEL_HI}; border: 1px solid {BORDER_HI};
    border-radius: 6px; padding: 4px 10px; font-weight: 700;
}}

QPushButton {{
    background: {PANEL_HI};
    border: 1px solid {BORDER_HI};
    border-radius: 7px;
    padding: 6px 14px;
    font-weight: 600;
    color: {TEXT};
}}
QPushButton:hover {{ background: #1D3050; border-color: {ACCENT}; }}
QPushButton:pressed {{ background: #0E1A2E; }}
QPushButton:disabled {{ color: #4A5A70; border-color: #1A2A40; }}
QPushButton#Primary {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0EA5E9, stop:1 #6366F1);
    border: none; color: white; font-weight: 800;
}}
QPushButton#Primary:hover {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #38BDF8, stop:1 #818CF8);
}}
QPushButton#Danger {{ border-color: #7F1D1D; color: #FCA5A5; }}
QPushButton#Danger:hover {{ background: #450A0A; border-color: {ERR}; }}
QPushButton#Ghost {{ background: transparent; border: 1px dashed {BORDER_HI}; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{
    background: {BG_ALT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: {ACCENT};
    selection-color: #04121F;
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border-color: {ACCENT};
}}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox::down-arrow {{
    image: none; border-left: 4px solid transparent;
    border-right: 4px solid transparent; border-top: 5px solid {TEXT_DIM};
    margin-right: 6px;
}}
QComboBox QAbstractItemView {{
    background: {PANEL_HI}; border: 1px solid {BORDER_HI};
    selection-background-color: #1D3050; outline: none;
}}

QSlider::groove:horizontal {{
    height: 5px; background: {BORDER}; border-radius: 3px;
}}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::handle:horizontal {{
    background: #E2E8F0; width: 13px; margin: -5px 0; border-radius: 7px;
}}
QSlider::handle:horizontal:hover {{ background: {ACCENT}; }}

QCheckBox {{ spacing: 7px; }}
QCheckBox::indicator {{
    width: 15px; height: 15px; border-radius: 4px;
    border: 1px solid {BORDER_HI}; background: {BG_ALT};
}}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

QTableWidget, QListWidget, QTreeWidget {{
    background: {BG_ALT}; border: 1px solid {BORDER};
    border-radius: 8px; gridline-color: {BORDER};
    selection-background-color: #1D3050; alternate-background-color: #0D1626;
}}
QHeaderView::section {{
    background: {PANEL_HI}; color: {TEXT_DIM}; border: none;
    border-bottom: 1px solid {BORDER}; padding: 6px; font-weight: 700;
}}
QTableWidget::item, QListWidget::item {{ padding: 3px; }}
QTableWidget::item:selected, QListWidget::item:selected {{
    background: #1D3050; color: {TEXT};
}}

QTabWidget::pane {{
    border: 1px solid {BORDER}; border-radius: 8px; top: -1px;
    background: {BG};
}}
QTabBar::tab {{
    background: transparent; color: {TEXT_DIM};
    padding: 8px 18px; margin-right: 4px;
    border: 1px solid transparent; border-radius: 7px;
    font-weight: 700;
}}
QTabBar::tab:selected {{ color: {ACCENT}; background: {PANEL}; border-color: {BORDER}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: {BORDER_HI}; border-radius: 5px; min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{ background: {ACCENT}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {BORDER_HI}; border-radius: 5px; }}

QSplitter::handle {{ background: {BORDER}; }}
QStatusBar {{ background: {BG_ALT}; border-top: 1px solid {BORDER}; color: {TEXT_DIM}; }}
QToolTip {{
    background: {PANEL_HI}; color: {TEXT};
    border: 1px solid {ACCENT}; padding: 5px;
}}
QMenu {{ background: {PANEL_HI}; border: 1px solid {BORDER_HI}; padding: 4px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 5px; }}
QMenu::item:selected {{ background: #1D3050; }}
"""

TITLE_BAR_QSS = f"""
QWidget#TitleBar {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0B1220, stop:1 #101C30);
    border-bottom: 1px solid {BORDER};
}}
QLabel#TitleText {{ color: {TEXT}; font-size: 13px; font-weight: 800; }}
QLabel#TitleVer {{ color: {TEXT_DIM}; font-size: 10px; }}
QPushButton#WinBtn {{
    background: transparent; border: none; border-radius: 5px;
    color: {TEXT_DIM}; font-size: 14px; padding: 0; min-width: 34px; min-height: 26px;
}}
QPushButton#WinBtn:hover {{ background: {PANEL_HI}; color: {TEXT}; }}
QPushButton#WinClose:hover {{ background: #7F1D1D; color: white; }}
"""
