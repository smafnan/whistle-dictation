"""Design tokens and Qt style sheets: a night plate and gold sand, light and dark.

The idea behind the look is a Chladni plate: a dark plate on which sand draws the
sound. Deep indigo stands for the plate and warm gold for the sand; the gold is kept
for what carries energy (the live plate, the main action, what is selected). Display
type is Bahnschrift, the DIN face of instrument panels, set light and large; running
text is Segoe UI Variable. Every text colour keeps a contrast of at least 4.5:1 on
the backgrounds it is used on (tests/test_theme.py checks the pairs).

Controls that animate paint themselves and read the palette in use from `active()`;
the style sheet covers everything else.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass

THEMES = {"system", "light", "dark"}
FONT_UI = "'Segoe UI Variable Text', 'Segoe UI', sans-serif"
FONT_DISPLAY = "'Bahnschrift', 'Segoe UI Variable Display', 'Segoe UI', sans-serif"
DISPLAY_FAMILIES = ["Bahnschrift", "Segoe UI Variable Display", "Segoe UI"]
PILL = "#070A1F"  # the floating pill is always this dark, whatever the theme
ICE = "#8FD3FF"   # hands-free: the sand turns to ice while the microphone stays open


@dataclass(frozen=True)
class Palette:
    name: str
    window: str       # page background
    surface: str      # panels and inputs
    raised: str       # buttons, hovered rows
    sunken: str       # the navigation rail, wells
    border: str
    border_strong: str
    text: str
    muted: str
    faint: str
    accent: str
    accent_hover: str
    accent_text: str  # text on the accent
    accent_soft: str  # tinted background for selection and badges
    success: str
    warning: str
    danger: str


DARK = Palette("dark", window="#0A0E2A", surface="#121738", raised="#1B2250", sunken="#070A1F",
               border="#232B5C", border_strong="#3B4588", text="#F5F1E6", muted="#B5BAE0", faint="#8F96C9",
               accent="#FFC55A", accent_hover="#FFD685", accent_text="#1C1403", accent_soft="#2F2C48",
               success="#6FE3A6", warning="#FF9E5E", danger="#FF7A85")
LIGHT = Palette("light", window="#EEF0FA", surface="#FFFFFF", raised="#E2E6F6", sunken="#E3E7F5",
                border="#CDD3EC", border_strong="#A6AFD9", text="#0D1233", muted="#474F7D", faint="#565D8C",
                accent="#3438C8", accent_hover="#2A2DA6", accent_text="#FFFFFF", accent_soft="#DDE0FF",
                success="#0F6E45", warning="#8A4700", danger="#BE2436")

_active = DARK


def use(palette: Palette) -> None:
    """Remember the palette on screen, for the controls that paint themselves."""
    global _active
    _active = palette


def active() -> Palette:
    return _active


def system_theme() -> str:
    """"dark" or "light" from the Windows app-mode setting; dark when it cannot be read."""
    if sys.platform != "win32":
        return "dark"
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return "light" if winreg.QueryValueEx(key, "AppsUseLightTheme")[0] else "dark"
    except OSError:
        return "dark"


def palette_for(setting: str = "system") -> Palette:
    name = system_theme() if setting == "system" else setting
    return LIGHT if name == "light" else DARK


def stylesheet(p: Palette) -> str:
    return f"""
QWidget {{ background: {p.window}; color: {p.text}; font-family: {FONT_UI}; font-size: 14px; }}
QMainWindow, QDialog {{ background: {p.window}; }}
QToolTip {{ background: {p.raised}; color: {p.text}; border: 1px solid {p.border_strong}; border-radius: 8px;
 padding: 6px 9px; }}
QLabel {{ background: transparent; }}
QLabel#eyebrow {{ color: {p.faint}; font-size: 13px; font-weight: 600; }}
QLabel#title {{ font-family: {FONT_DISPLAY}; font-size: 40px; font-weight: 300; }}
QLabel#display {{ font-family: {FONT_DISPLAY}; font-size: 27px; font-weight: 600; }}
QLabel#heading {{ font-size: 17px; font-weight: 600; }}
QLabel#muted {{ color: {p.muted}; }}
QLabel#faint {{ color: {p.faint}; font-size: 12px; }}
QLabel#danger {{ color: {p.danger}; }}
QLabel#warning {{ color: {p.warning}; }}
QLabel#success {{ color: {p.success}; }}
QLabel#prompt {{ font-size: 20px; font-weight: 600; padding: 8px 0; }}
QLabel#statValue {{ font-family: {FONT_DISPLAY}; font-size: 34px; font-weight: 300; }}
QLabel#statLabel {{ color: {p.muted}; font-size: 12px; }}
QLabel#badge {{ background: {p.accent_soft}; color: {p.accent}; border-radius: 9px; padding: 3px 9px;
 font-size: 12px; font-weight: 600; }}
QLabel#keycap {{ font-family: {FONT_DISPLAY}; font-size: 17px; font-weight: 600; padding: 6px 14px; }}
QFrame#card {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 18px; }}
QFrame#card QLabel, QFrame#card QCheckBox {{ background: transparent; }}
QFrame#card QLabel#badge {{ background: {p.accent_soft}; }}
QFrame#welcome {{ background: {p.surface}; border: 1px solid {p.accent}; border-radius: 18px; }}
QFrame#welcome QLabel, QFrame#welcome QCheckBox {{ background: transparent; }}
QFrame#offer {{ background: {p.accent_soft}; border: none; border-radius: 12px; }}
QFrame#offer QLabel {{ background: transparent; color: {p.text}; }}
QLabel#step {{ background: {p.accent_soft}; color: {p.accent}; border-radius: 11px; font-size: 12px;
 font-weight: 700; min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px; }}
QFrame#sidebar {{ background: {p.sunken}; border: none; border-right: 1px solid {p.border}; }}
QFrame#sidebar QLabel {{ background: transparent; }}
QFrame#divider {{ background: {p.border}; max-height: 1px; border: none; }}
QPushButton {{ background: {p.raised}; color: {p.text}; border: 1px solid {p.border}; border-radius: 11px;
 padding: 9px 18px; }}
QPushButton:hover {{ border-color: {p.border_strong}; }}
QPushButton:pressed {{ background: {p.border}; }}
QPushButton:disabled {{ color: {p.faint}; background: {p.window}; border-color: {p.border}; }}
QPushButton#primary {{ background: {p.accent}; color: {p.accent_text}; border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: {p.accent_hover}; }}
QPushButton#primary:disabled {{ background: {p.raised}; color: {p.faint}; }}
QPushButton#ghost {{ background: transparent; border: none; color: {p.muted}; padding: 6px 10px; }}
QPushButton#ghost:hover {{ color: {p.text}; }}
QPushButton#nav {{ background: transparent; border: none; border-radius: 11px; padding: 10px 14px; text-align: left;
 color: {p.muted}; }}
QPlainTextEdit, QLineEdit, QComboBox, QSpinBox {{ background: {p.surface}; border: 1px solid {p.border};
 border-radius: 10px; padding: 8px; selection-background-color: {p.accent_soft}; selection-color: {p.text}; }}
QPlainTextEdit:hover, QLineEdit:hover, QComboBox:hover, QSpinBox:hover {{ border-color: {p.border_strong}; }}
QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {p.accent}; }}
QPlainTextEdit {{ padding: 12px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{ background: {p.surface}; border: 1px solid {p.border_strong};
 selection-background-color: {p.accent_soft}; selection-color: {p.text}; outline: none; }}
QCheckBox {{ spacing: 9px; background: transparent; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border: 1px solid {p.border_strong}; border-radius: 6px;
 background: {p.surface}; }}
QCheckBox::indicator:hover {{ border-color: {p.accent}; }}
QCheckBox::indicator:checked {{ background: {p.accent}; border-color: {p.accent}; }}
QCheckBox::indicator:disabled {{ border-color: {p.border}; background: {p.window}; }}
QCheckBox:disabled {{ color: {p.faint}; }}
QTabWidget::pane {{ border: 1px solid {p.border}; border-radius: 14px; top: -1px; background: {p.window}; }}
QTabBar::tab {{ background: transparent; color: {p.muted}; border: none; padding: 9px 14px; margin-right: 2px;
 border-bottom: 2px solid transparent; }}
QTabBar::tab:hover {{ color: {p.text}; border-bottom: 2px solid {p.border_strong}; }}
QTabBar::tab:selected {{ color: {p.accent}; border-bottom: 2px solid {p.accent}; font-weight: 600; }}
QListWidget {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px; padding: 6px;
 outline: none; }}
QListWidget::item {{ padding: 9px 11px; border-radius: 9px; }}
QListWidget::item:hover {{ background: {p.raised}; }}
QListWidget::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
QTableWidget {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px; padding: 6px;
 gridline-color: {p.border}; selection-background-color: {p.accent_soft}; selection-color: {p.text};
 outline: none; }}
QTableWidget::item {{ padding: 4px 10px; border: none; }}
QTableWidget::item:hover {{ background: {p.raised}; }}
QTableWidget::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
QHeaderView {{ background: {p.surface}; border: none; }}
QHeaderView::section {{ background: {p.surface}; color: {p.muted}; border: none;
 border-bottom: 1px solid {p.border}; padding: 8px 10px; font-size: 12px; font-weight: 600; }}
QTableCornerButton::section {{ background: {p.surface}; border: none; }}
QSlider::groove:horizontal {{ height: 6px; background: {p.border}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {p.accent}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {p.accent}; width: 16px; margin: -5px 0; border-radius: 8px; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.border_strong}; border-radius: 4px; min-height: 28px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p.border_strong}; border-radius: 4px; min-width: 28px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
QMenu {{ background: {p.surface}; border: 1px solid {p.border_strong}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 8px 18px; border-radius: 7px; }}
QMenu::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: 6px 8px; }}
"""
