"""Dark visual theme for JK BMS Monitor."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication


class P:
    bg = "#08111A"
    sidebar = "#0B1622"
    card = "#101E2C"
    card_alt = "#0D1A27"
    inset = "#0B1723"
    border = "#1C3347"
    border_soft = "#172B3D"
    grid = "#1B3042"
    track = "#1A2E40"
    text = "#EEF5FB"
    text2 = "#98AEC1"
    muted = "#6B849B"
    faint = "#4F687E"
    accent = "#3EE6B0"
    accent_hover = "#60F0C3"
    accent_dark = "#0B2A23"
    accent_text = "#052119"
    blue = "#63B7FF"
    blue_dark = "#102B42"
    amber = "#FFBF62"
    amber_dark = "#332818"
    danger = "#FF7381"
    danger_dark = "#331D26"


FONT_FAMILY = '"Segoe UI Variable Text", "Segoe UI", sans-serif'
MONO_FAMILY = '"Cascadia Mono", "Consolas", monospace'


def qss() -> str:
    return f"""
* {{
    font-family: {FONT_FAMILY};
    font-size: 13px;
    color: {P.text};
    outline: none;
}}
QMainWindow, QWidget#appRoot, QDialog {{ background-color: {P.bg}; }}
QWidget#pageCanvas, QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QWidget#sidebar {{ background-color: {P.sidebar}; border-right: 1px solid {P.border_soft}; }}
QLabel {{ background: transparent; }}
QLabel#eyebrow {{ color: {P.muted}; font-size: 10px; font-weight: 700; letter-spacing: 1.3px; }}
QLabel#pageTitle {{ color: #F5FAFE; font-size: 26px; font-weight: 650; }}
QLabel#pageSubtitle {{ color: {P.text2}; font-size: 12px; }}
QLabel#cardTitle {{ color: {P.text}; font-size: 14px; font-weight: 650; }}
QLabel#cardSubtitle {{ color: {P.muted}; font-size: 11px; }}
QLabel#statTitle {{ color: {P.text2}; font-size: 11px; font-weight: 600; }}
QLabel#statValue {{ color: {P.text}; font-size: 27px; font-weight: 650; }}
QLabel#statUnit {{ color: {P.text2}; font-size: 13px; font-weight: 600; padding-bottom: 4px; }}
QLabel#statSub {{ color: {P.muted}; font-size: 11px; }}
QLabel#settingLabel {{ color: {P.text2}; font-size: 12px; }}
QLabel#settingValue {{ color: {P.text}; font-size: 12px; font-weight: 600; }}
QLabel#brandName {{ color: #F4FAFE; font-size: 16px; font-weight: 700; }}
QLabel#brandTag {{ color: {P.accent}; font-size: 9px; font-weight: 700; letter-spacing: 1.8px; }}
QLabel#brandFoot {{ color: {P.muted}; font-size: 10px; }}
QLabel#placeholderTitle {{ color: {P.text}; font-size: 21px; font-weight: 650; }}
QLabel#placeholderText {{ color: {P.text2}; font-size: 13px; }}
QLabel#onboardingTitle {{ color: #F7FBFE; font-size: 31px; font-weight: 700; }}
QLabel#onboardingLead {{ color: {P.text2}; font-size: 14px; }}
QLabel#stepNumber {{ color: {P.accent}; font-size: 11px; font-weight: 700; }}
QLabel#stepText {{ color: #CCDDEB; font-size: 13px; }}
QLabel#metricSmall {{ color: {P.text2}; font-size: 11px; }}
QLabel#metricLarge {{ color: {P.text}; font-size: 21px; font-weight: 650; }}
QLabel#metricUnit {{ color: {P.muted}; font-size: 11px; }}
QLabel#tempName {{ color: {P.muted}; font-size: 11px; }}
QLabel#tempValue {{ color: {P.text}; font-size: 19px; font-weight: 650; }}
QLabel#valueAccent {{ color: {P.accent}; }}
QLabel#valueBlue {{ color: {P.blue}; }}
QLabel#valueAmber {{ color: {P.amber}; }}
QLabel#stateName {{ color: {P.text2}; font-size: 12px; }}
QLabel#stateValue {{ color: {P.text}; font-size: 12px; font-weight: 650; }}
QLabel#mono {{ font-family: {MONO_FAMILY}; font-size: 12px; }}
QLabel#pillText {{ color: {P.text2}; font-size: 11px; font-weight: 600; }}
QFrame#card {{ background-color: {P.card}; border: 1px solid {P.border}; border-radius: 18px; }}
QFrame#insetCard {{ background-color: {P.inset}; border: 1px solid {P.border_soft}; border-radius: 13px; }}
QFrame#sidebarLine {{ background-color: {P.border_soft}; max-height: 1px; min-height: 1px; border: none; }}
QFrame#divider {{ background-color: {P.border_soft}; max-height: 1px; min-height: 1px; border: none; }}
QFrame#badgeCircle {{ border: none; border-radius: 15px; }}
QPushButton {{
    background-color: #162B3D; color: {P.text}; border: 1px solid #29465F;
    border-radius: 10px; padding: 8px 13px; font-weight: 600; font-size: 12px;
}}
QPushButton:hover {{ background-color: #1D374D; border-color: #3A5F7C; }}
QPushButton:pressed {{ background-color: #102434; }}
QPushButton:disabled {{ color: {P.faint}; background-color: #102131; border-color: {P.border_soft}; }}
QPushButton#primary {{
    background-color: {P.accent}; color: {P.accent_text}; border: 1px solid {P.accent};
    border-radius: 11px; padding: 10px 18px; font-size: 13px; font-weight: 700;
}}
QPushButton#primary:hover {{ background-color: {P.accent_hover}; border-color: {P.accent_hover}; }}
QPushButton#primary:pressed {{ background-color: #2CC997; }}
QPushButton#primary:disabled {{ background-color: #1D463D; border-color: #1D463D; color: #6D958A; }}
QPushButton#secondary {{
    background-color: #112537; color: #D7E8F6; border: 1px solid #2A4860;
    border-radius: 10px; padding: 9px 14px; font-weight: 600;
}}
QPushButton#secondary:hover {{ background-color: #173247; border-color: #416B89; }}
QPushButton#secondary:disabled {{ background-color: #0D1B27; border-color: {P.border_soft}; color: {P.faint}; }}
QPushButton#quiet:disabled {{ color: {P.faint}; }}
QPushButton#quiet {{
    background: transparent; border: 1px solid transparent; color: {P.text2};
    padding: 7px 10px; border-radius: 9px; font-size: 12px;
}}
QPushButton#quiet:hover {{ background-color: #12263A; color: {P.text}; }}
QPushButton#dangerQuiet {{ background: transparent; border: 1px solid transparent; color: {P.danger}; padding: 7px 10px; border-radius: 9px; }}
QPushButton#dangerQuiet:hover {{ background-color: {P.danger_dark}; }}
QPushButton#nav {{
    text-align: left; background: transparent; border: none; border-left: 3px solid transparent;
    border-radius: 10px; padding: 11px 12px; color: #8EA7BB; font-size: 13px; font-weight: 600;
}}
QPushButton#nav:hover {{ background-color: #102334; color: #DDEBF6; }}
QPushButton#nav:checked {{ background-color: #112D2B; color: #D9FBF1; border-left: 3px solid {P.accent}; }}
QPushButton#segment {{
    background-color: transparent; border: none; border-radius: 8px; padding: 5px 12px;
    color: {P.muted}; font-size: 11px; font-weight: 600;
}}
QPushButton#segment:checked {{ background-color: #1D3D43; color: #D8FFF3; }}
QFrame#segmentWrap {{ background-color: #0C1925; border: 1px solid {P.border_soft}; border-radius: 10px; }}
QLineEdit, QComboBox {{
    background-color: #0C1A27; border: 1px solid #264158; border-radius: 9px;
    padding: 8px 10px; color: {P.text}; selection-background-color: #1D5B50;
}}
QLineEdit:focus, QComboBox:focus {{ border-color: #3EAE92; }}
QLineEdit::placeholder {{ color: {P.faint}; }}
QComboBox {{ padding-right: 24px; }}
QComboBox::drop-down {{ width: 24px; border: none; }}
QComboBox QAbstractItemView {{
    background-color: #102233; color: {P.text}; border: 1px solid #29465F;
    selection-background-color: #1A4840; selection-color: #E6FFF7; outline: 0; padding: 4px;
}}
QProgressBar {{ border: none; background-color: #183044; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ border-radius: 3px; background-color: {P.accent}; }}
QTreeWidget {{
    background-color: #0D1B28; alternate-background-color: #0F1F2E; border: 1px solid {P.border};
    border-radius: 12px; color: {P.text}; outline: 0; padding: 2px;
}}
QTreeWidget::item {{ padding: 8px 4px; border-bottom: 1px solid #162B3C; }}
QTreeWidget::item:selected {{ background-color: #163D38; color: #F2FFFA; }}
QTreeWidget::item:hover {{ background-color: #142A3C; }}
QHeaderView::section {{
    background-color: #0C1A26; color: {P.muted}; font-size: 10px; font-weight: 700;
    letter-spacing: 0.5px; padding: 10px 8px; border: none; border-bottom: 1px solid {P.border};
}}
QTableWidget {{
    background-color: #0D1B29; alternate-background-color: #102232; border: none;
    border-radius: 12px; gridline-color: #183044; color: {P.text}; selection-background-color: transparent;
}}
QTableWidget::item {{ padding: 7px 8px; border-bottom: 1px solid #172B3C; }}
QHeaderView::section:first {{ border-top-left-radius: 8px; }}
QTableWidget QTableCornerButton::section {{ background-color: #0C1A26; border: none; }}
QPlainTextEdit, QTextEdit#logView {{
    background-color: #07121C; color: #BED5E7; border: 1px solid {P.border};
    border-radius: 13px; padding: 13px; font-family: {MONO_FAMILY}; font-size: 12px;
    selection-background-color: #1B584D; selection-color: #FFFFFF;
}}
QCheckBox {{ color: {P.text2}; font-size: 12px; spacing: 8px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid #375870; border-radius: 4px; background-color: #0C1925; }}
QCheckBox::indicator:hover {{ border-color: {P.accent}; }}
QCheckBox::indicator:checked {{ background-color: {P.accent}; border-color: {P.accent}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #294257; border-radius: 5px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: #3C5A73; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; background: transparent; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; }}
QScrollBar::handle:horizontal {{ background: #294257; border-radius: 4px; min-width: 30px; }}
QToolTip {{ background-color: #12283A; color: {P.text}; border: 1px solid #34536D; padding: 5px; }}
QMessageBox {{ background-color: #0F1F2E; }}
QMessageBox QLabel {{ color: {P.text}; font-size: 13px; min-width: 360px; }}
QDialog#scanDialog {{ background-color: #0B1724; }}
QWidget#appHeader {{ background: transparent; }}
QLabel#headerDeviceName {{ color: #F4FAFD; font-size: 18px; font-weight: 650; }}
QLabel#headerDeviceSub {{ color: {P.muted}; font-size: 11px; }}
QFrame#bottomDock {{ background-color: rgba(8, 19, 27, 235); border-top: 1px solid {P.border_soft}; }}
QToolButton#navTab {{
    background: transparent; color: {P.text2}; border: none; border-radius: 13px;
    padding: 5px 14px; font-size: 11px; font-weight: 650;
}}
QToolButton#navTab:hover {{ background-color: #102535; color: #E3F2FA; }}
QToolButton#navTab:checked {{ background-color: #12362F; color: {P.accent}; }}
QLabel#metricCaption {{ color: {P.text2}; font-size: 12px; font-weight: 600; }}
QLabel#metricValue {{ color: {P.accent}; font-size: 26px; font-weight: 650; }}
QLabel#metricUnit {{ color: {P.text2}; font-size: 13px; font-weight: 600; padding-bottom: 3px; }}
QLabel#metricSub {{ color: {P.muted}; font-size: 11px; }}
QLabel#statusFieldLabel {{ color: {P.text2}; font-size: 14px; }}
QLabel#statusFieldValue {{ color: {P.accent}; font-family: {MONO_FAMILY}; font-size: 15px; font-weight: 600; }}
QLabel#statusHeroLabel {{ color: #E4F0F8; font-size: 15px; font-weight: 600; }}
QLabel#statusHeroValue {{ color: {P.accent}; font-family: {MONO_FAMILY}; font-size: 19px; font-weight: 600; }}
QLabel#slotValue {{ font-family: {MONO_FAMILY}; font-size: 18px; font-weight: 600; }}
QFrame#slotTile {{ background: transparent; border: none; }}
QFrame#otaStatusFrame {{ background-color: {P.inset}; border: 1px solid {P.border_soft}; border-radius: 12px; }}
QDialog#updateDialog {{ background-color: #0B1724; }}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(P.bg))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(P.text))
    pal.setColor(QPalette.ColorRole.Base, QColor(P.inset))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(P.card))
    pal.setColor(QPalette.ColorRole.Text, QColor(P.text))
    pal.setColor(QPalette.ColorRole.Button, QColor(P.card))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(P.text))
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#1F6658"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#12283A"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(P.text))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(P.faint))
    app.setPalette(pal)
    font = QFont("Segoe UI Variable Text")
    font.setPixelSize(13)
    app.setFont(font)
    app.setStyleSheet(qss())
