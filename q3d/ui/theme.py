"""Тёмная и светлая темы оформления (QSS) для интерфейса Q-3D.

Все цвета интерфейса берутся отсюда; в остальных модулях UI цветовых литералов нет.
Мелкие растровые элементы (стрелки списков/счётчиков, галочка чекбокса) генерируются
функцией ensure_assets() в папку конфигурации Q-3D и подключаются в QSS.
"""
from __future__ import annotations

import os
from pathlib import Path

DARK = {
    "bg": "#171a20",
    "ribbon": "#1f242d",
    "panel": "#20242c",
    "panel2": "#262b34",
    "input": "#14171d",
    "border": "#333a46",
    "border_hi": "#465063",
    "text": "#e3e8f0",
    "muted": "#8e99ab",
    "accent": "#e8912d",
    "accent_hi": "#f5a742",
    "accent_text": "#1b1205",
    "danger": "#ff6b6b",
    "warn": "#f0c04a",
    "ok": "#5fd08a",
    "sel_bg": "#33415a",
    "sel_text": "#f2f5fa",
    "hover": "#2c3442",
    "tree_alt": "#1d2128",
    "tab_bg": "#1a1e26",
}

LIGHT = {
    "bg": "#e9edf2",
    "ribbon": "#f7f9fc",
    "panel": "#ffffff",
    "panel2": "#f2f5f9",
    "input": "#ffffff",
    "border": "#c9d2de",
    "border_hi": "#a9b6c8",
    "text": "#1b2431",
    "muted": "#5a6678",
    "accent": "#c2570a",          # основной акцент: белый текст на нём даёт контраст ≈4.5:1
    "accent_hi": "#d97706",
    "accent_text": "#ffffff",
    "danger": "#b42318",
    "warn": "#8a5a00",
    "ok": "#166534",
    "sel_bg": "#cfe0f7",
    "sel_text": "#10203a",
    "hover": "#e8eef6",
    "tree_alt": "#f6f8fb",
    "tab_bg": "#e4e9f0",
}

PALETTES = {"dark": DARK, "light": LIGHT}


def palette(theme: str) -> dict[str, str]:
    return PALETTES.get(theme, DARK)


def rgba(hex_color: str, alpha: float) -> str:
    """Цвет с прозрачностью в формате, который корректно понимает Qt QSS (rgba, а не #RRGGBBAA)."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {max(0.0, min(1.0, float(alpha))):.3f})"


def assets_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    d = Path(base) / "Q-3D" / "assets"
    try:
        d.mkdir(parents=True, exist_ok=True)
        return d
    except Exception:
        import tempfile

        d = Path(tempfile.gettempdir()) / "Q3D-assets"
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        return d


def _asset_url(theme: str, kind: str) -> str:
    """URL файла ассета для QSS (kind: down | up | check)."""
    name = {"down": "chevron_down", "up": "chevron_up", "check": "check"}.get(kind, kind)
    path = (assets_dir() / f"{name}_{theme}.png").as_posix()
    return f'url("{path}")'


def ensure_assets(theme: str) -> None:
    """Рисует PNG-ассеты (шевроны, галочка) в цветах темы. Требует созданного QApplication."""
    if theme not in PALETTES:
        theme = "dark"
    try:
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
    except Exception:
        return
    c = palette(theme)
    d = assets_dir()
    size = 32

    def make(name: str, color: str, points: list[tuple[float, float]], width: float = 4.4) -> None:
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(QColor(color))
        pen.setWidthF(width)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))
        p.end()
        try:
            pm.save(str(d / f"{name}_{theme}.png"), "PNG")
        except Exception:
            pass

    make("chevron_down", c["text"], [(8, 12), (16, 20), (24, 12)])
    make("chevron_up", c["text"], [(8, 20), (16, 12), (24, 20)])
    make("check", c["accent_text"], [(7, 17), (13, 23), (25, 9)], width=4.8)


def stylesheet(theme: str) -> str:
    if theme not in PALETTES:
        theme = "dark"
    c = palette(theme)
    url_down = _asset_url(theme, "down")
    url_up = _asset_url(theme, "up")
    url_check = _asset_url(theme, "check")
    accent_soft = rgba(c["accent"], 0.14)
    accent_line = rgba(c["accent"], 0.55)
    danger_bg = rgba(c["danger"], 0.12)
    danger_line = rgba(c["danger"], 0.45)
    warn_bg = rgba(c["warn"], 0.13)
    warn_line = rgba(c["warn"], 0.42)
    return f"""
* {{
    font-family: "Segoe UI", "Segoe UI Variable", Arial, sans-serif;
    font-size: 9.5pt;
    color: {c['text']};
}}
QMainWindow, QDialog, QWidget#StartScreen, QWidget#Central, QWidget#Panel, QWidget#FormBody {{
    background: {c['bg']};
}}
QWidget#Panel, QScrollArea#PropsScroll, QWidget#PropsBody, QWidget#ToolPanelPage {{
    background: {c['panel']};
}}
QLabel {{ background: transparent; }}
QLabel#Muted, QLabel#InfoValue {{ color: {c['muted']}; }}
QLabel#PanelTitle {{
    font-size: 10pt; font-weight: 700; padding: 8px 10px 4px 10px; color: {c['text']};
    background: {c['panel']};
}}
QLabel#StartTitle {{ font-size: 30pt; font-weight: 800; color: {c['text']}; }}
QLabel#StartSub {{ font-size: 10.5pt; color: {c['muted']}; }}
QLabel#StartSection {{ font-size: 9pt; font-weight: 700; color: {c['muted']}; padding-top: 6px; }}
QLabel#ErrorBanner {{
    background: {danger_bg}; color: {c['danger']}; border: 1px solid {danger_line};
    border-radius: 5px; padding: 6px 8px;
}}
QLabel#WarnBanner {{
    background: {warn_bg}; color: {c['warn']}; border: 1px solid {warn_line};
    border-radius: 5px; padding: 6px 8px;
}}

/* ---------------- лента ---------------- */
QWidget#RibbonBar {{
    background: {c['ribbon']}; border-bottom: 1px solid {c['border']};
}}
QTabBar#RibbonTabs {{
    background: {c['tab_bg']};
}}
QTabBar#RibbonTabs::tab {{
    background: transparent; color: {c['muted']}; padding: 7px 18px 6px 18px;
    border: none; border-bottom: 2px solid transparent; font-weight: 600; min-width: 44px;
}}
QTabBar#RibbonTabs::tab:hover {{ color: {c['text']}; background: {c['hover']}; }}
QTabBar#RibbonTabs::tab:selected {{
    color: {c['text']}; background: {c['ribbon']}; border-bottom: 2px solid {c['accent']}; font-weight: 700;
}}
QStackedWidget#RibbonStack {{
    background: {c['ribbon']};
}}
QWidget#RibbonGroup {{ background: transparent; }}
QLabel#GroupCaption {{
    color: {c['muted']}; font-size: 8pt; qproperty-alignment: AlignHCenter;
}}
QFrame#RibbonSep {{ background: {c['border']}; max-width: 1px; min-width: 1px; margin: 8px 4px; }}
QToolButton {{
    background: transparent; border: 1px solid transparent; border-radius: 5px;
    padding: 3px 6px; color: {c['text']};
}}
QToolButton:hover {{ background: {c['hover']}; border-color: {c['border']}; }}
QToolButton:pressed {{ background: {c['sel_bg']}; color: {c['sel_text']}; }}
QToolButton:checked {{ background: {accent_soft}; border-color: {accent_line}; }}
QToolButton:disabled {{ color: {c['muted']}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}
QToolButton#RibbonButton {{
    padding: 5px 7px 3px 7px; font-size: 8.8pt; border-radius: 6px;
}}
QToolButton#RibbonButton:checked {{ background: {accent_soft}; border-color: {c['accent']}; }}
QToolButton#RibbonButton:disabled {{ color: {c['muted']}; }}

/* ---------------- вертикальная панель инструментов ---------------- */
QWidget#ToolStrip {{
    background: {c['ribbon']}; border-right: 1px solid {c['border']};
}}
QToolButton#StripButton {{
    padding: 6px; border-radius: 6px; margin: 1px 4px;
}}
QToolButton#StripButton:checked {{ background: {accent_soft}; border: 1px solid {c['accent']}; }}
QFrame#StripSep {{ background: {c['border']}; max-height: 1px; min-height: 1px; margin: 5px 8px; }}

/* ---------------- боковые панели ---------------- */
QTabBar#SideTabs {{ background: {c['panel']}; }}
QTabBar#SideTabs::tab {{
    background: transparent; color: {c['muted']}; padding: 8px 16px 7px 16px;
    border: none; border-bottom: 2px solid transparent; font-weight: 600;
}}
QTabBar#SideTabs::tab:hover {{ color: {c['text']}; }}
QTabBar#SideTabs::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['accent']}; font-weight: 700; }}
QStackedWidget#SideStack {{ background: {c['panel']}; }}
QWidget#ToolPanel {{ background: {c['panel']}; border-left: 1px solid {c['border']}; }}
QLabel#ToolPanelTitle {{
    font-size: 12pt; font-weight: 800; padding: 12px 12px 2px 12px; background: {c['panel']};
}}
QLabel#ToolPanelSub {{
    color: {c['muted']}; padding: 0 12px 8px 12px; background: {c['panel']};
}}
QFrame#TCard {{
    background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 7px;
}}
QLabel#PromptBar {{
    background: {c['ribbon']}; color: {c['text']}; border-bottom: 1px solid {c['border']};
    padding: 6px 12px; font-weight: 600;
}}
QLabel#SectionTitle {{
    font-weight: 700; color: {c['muted']}; padding: 10px 0 2px 0; font-size: 8.6pt;
}}

/* ---------------- кнопки ---------------- */
QPushButton {{
    background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 5px;
    padding: 5px 12px; color: {c['text']};
}}
QPushButton:hover {{ background: {c['hover']}; border-color: {c['border_hi']}; }}
QPushButton:pressed {{ background: {c['sel_bg']}; color: {c['sel_text']}; }}
QPushButton:disabled {{ color: {c['muted']}; background: {c['panel']}; }}
QPushButton#Primary {{
    background: {c['accent']}; border: 1px solid {c['accent']}; color: {c['accent_text']}; font-weight: 700;
}}
QPushButton#Primary:hover {{ background: {c['accent_hi']}; border-color: {c['accent_hi']}; }}
QPushButton#Primary:disabled {{ background: {c['border']}; border-color: {c['border']}; color: {c['muted']}; }}
QPushButton#StartBig {{
    background: {c['panel2']}; border: 1px solid {c['border_hi']}; border-radius: 8px;
    padding: 16px 22px; font-size: 12pt; font-weight: 700; text-align: left;
}}
QPushButton#StartBig:hover {{ background: {c['sel_bg']}; color: {c['sel_text']}; border-color: {c['accent']}; }}
QPushButton#StartBigPrimary {{
    background: {c['accent']}; border: 1px solid {c['accent']}; border-radius: 8px;
    padding: 16px 22px; font-size: 12pt; font-weight: 700; text-align: left; color: {c['accent_text']};
}}
QPushButton#StartBigPrimary:hover {{ background: {c['accent_hi']}; border-color: {c['accent_hi']}; }}
QPushButton#Link {{
    background: transparent; border: none; color: {c['muted']}; padding: 4px 8px; text-align: left;
}}
QPushButton#Link:hover {{ color: {c['accent']}; background: transparent; }}
QFrame#StartLeft {{ background: {c['panel2']}; border-right: 1px solid {c['border']}; }}
QPushButton#RecentItem {{
    background: transparent; border: 1px solid transparent; border-radius: 6px;
    padding: 6px 10px; text-align: left; color: {c['text']}; font-weight: 600;
}}
QPushButton#RecentItem:hover {{ background: {c['hover']}; border-color: {c['border']}; }}
QPushButton#RecentItem:disabled {{ color: {c['muted']}; font-weight: 400; }}
QPushButton#RecentRemove {{
    background: transparent; border: none; color: {c['muted']}; font-size: 13pt; padding: 0;
}}
QPushButton#RecentRemove:hover {{ color: {c['danger']}; background: {c['hover']}; border-radius: 4px; }}

/* ---------------- поля ввода ---------------- */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {c['input']}; border: 1px solid {c['border']}; border-radius: 4px;
    padding: 3px 6px; min-height: 21px; selection-background-color: {c['accent']};
    selection-color: {c['accent_text']};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border-color: {c['accent']};
}}
QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled, QLineEdit:disabled {{
    color: {c['muted']}; background: {c['panel']};
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border; subcontrol-position: top right; width: 17px;
    background: {c['panel2']}; border-left: 1px solid {c['border']}; border-bottom: 1px solid {c['border']};
    border-top-right-radius: 4px;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border; subcontrol-position: bottom right; width: 17px;
    background: {c['panel2']}; border-left: 1px solid {c['border']};
    border-bottom-right-radius: 4px;
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: {c['hover']}; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: {url_up}; width: 9px; height: 9px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: {url_down}; width: 9px; height: 9px; }}
QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled,
QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled {{ image: none; }}
QComboBox {{ padding-right: 22px; }}
QComboBox::drop-down {{
    subcontrol-origin: border; subcontrol-position: top right; width: 20px;
    border-left: 1px solid {c['border']}; background: transparent;
    border-top-right-radius: 4px; border-bottom-right-radius: 4px;
}}
QComboBox::drop-down:hover {{ background: {c['hover']}; }}
QComboBox::down-arrow {{ image: {url_down}; width: 10px; height: 10px; }}
QComboBox::down-arrow:disabled {{ image: none; }}
QComboBox QAbstractItemView {{
    background: {c['panel2']}; color: {c['text']}; border: 1px solid {c['border_hi']};
    selection-background-color: {c['sel_bg']}; selection-color: {c['sel_text']}; outline: 0;
}}
QPlainTextEdit, QTextEdit, QTextBrowser {{
    background: {c['input']}; color: {c['text']}; border: 1px solid {c['border']};
    border-radius: 5px; padding: 6px; selection-background-color: {c['accent']};
    selection-color: {c['accent_text']};
}}
QCheckBox {{ spacing: 6px; background: transparent; }}
QRadioButton {{ spacing: 6px; background: transparent; }}
QCheckBox::indicator {{
    width: 15px; height: 15px; border: 1px solid {c['border_hi']}; border-radius: 3px; background: {c['input']};
}}
QCheckBox::indicator:hover {{ border-color: {c['accent']}; }}
QCheckBox::indicator:checked {{
    background: {c['accent']}; border-color: {c['accent']}; image: {url_check};
}}
QCheckBox::indicator:checked:disabled {{ background: {c['border']}; border-color: {c['border']}; }}
QRadioButton::indicator {{
    width: 14px; height: 14px; border: 1px solid {c['border_hi']}; border-radius: 7px; background: {c['input']};
}}
QRadioButton::indicator:hover {{ border-color: {c['accent']}; }}
QRadioButton::indicator:checked {{ background: {c['accent']}; border: 3px solid {c['input']}; }}

/* ---------------- меню, всплывающие списки ---------------- */
QMenu {{
    background: {c['panel2']}; color: {c['text']};
    border: 1px solid {c['border_hi']}; padding: 4px;
}}
QMenu::item {{
    background: transparent; color: {c['text']};
    padding: 6px 26px 6px 12px; border-radius: 4px;
}}
QMenu::item:selected {{ background: {c['sel_bg']}; color: {c['sel_text']}; }}
QMenu::item:disabled {{ color: {c['muted']}; }}
QMenu::icon {{ padding-left: 8px; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 6px; }}

/* ---------------- списки, дерево ---------------- */
QTreeWidget, QListWidget, QTableWidget {{
    background: {c['panel']}; color: {c['text']}; border: none; outline: 0;
    alternate-background-color: {c['tree_alt']};
}}
QTreeWidget::item {{ padding: 4px 2px; border-radius: 3px; }}
QTreeWidget::item:selected, QListWidget::item:selected {{
    background: {c['sel_bg']}; color: {c['sel_text']};
}}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: {c['hover']}; }}
QListWidget::item {{ padding: 6px 8px; border-radius: 4px; }}
QHeaderView::section {{
    background: {c['panel']}; color: {c['muted']}; border: none; border-bottom: 1px solid {c['border']};
    padding: 4px 6px; font-weight: 700;
}}

/* ---------------- прокрутка ---------------- */
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget {{ background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollArea#PropsScroll {{ background: {c['panel']}; }}
QWidget#PropsBody {{ background: {c['panel']}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {c['border_hi']}; border-radius: 4px; min-height: 24px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {c['border_hi']}; border-radius: 4px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{ background: {c['accent']}; }}

QStatusBar {{
    background: {c['ribbon']}; border-top: 1px solid {c['border']}; color: {c['muted']};
}}
QStatusBar QLabel {{ color: {c['muted']}; padding: 1px 6px; }}
QStatusBar::item {{ border: none; }}
QSplitter::handle {{ background: {c['border']}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QGroupBox {{
    border: 1px solid {c['border']}; border-radius: 6px; margin-top: 10px; padding: 10px 8px 8px 8px;
    background: {c['panel']};
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {c['muted']}; font-weight: 700;
}}
QToolTip {{
    background: {c['panel2']}; color: {c['text']}; border: 1px solid {c['border_hi']}; padding: 4px 6px;
}}

/* ---------------- лента эскиза ---------------- */
QWidget#SketchBar {{
    background: {c['ribbon']}; border-bottom: 1px solid {c['border_hi']}; padding: 3px 8px; spacing: 4px;
}}
QWidget#SketchBar QToolButton {{ padding: 3px 6px; }}
"""
