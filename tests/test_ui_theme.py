"""Тесты темы оформления: полнота QSS, отсутствие хардкода цветов, контраст пар цветов."""
from __future__ import annotations

import re
from pathlib import Path

from q3d.ui import theme

UI_DIR = Path(__file__).resolve().parent.parent / "q3d" / "ui"
ALLOWED_LITERAL_FILES = {"theme.py", "icons.py"}


def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))

    def lin(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def test_no_hardcoded_colors_in_ui_modules():
    """Все цвета интерфейса должны браться из theme.py; в остальных модулях UI цветовых литералов нет."""
    pat = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")
    offenders = []
    for p in sorted(UI_DIR.glob("*.py")):
        if p.name in ALLOWED_LITERAL_FILES:
            continue
        text = p.read_text(encoding="utf-8")
        for m in pat.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            offenders.append(f"{p.name}:{line_no}: {m.group(0)}")
    assert not offenders, "Найдены захардкоженные цвета: " + ", ".join(offenders)


def test_stylesheet_has_menu_text_and_scroll_rules():
    for name in ("dark", "light"):
        css = theme.stylesheet(name)
        for selector in ("QMenu {", "QMenu::item", "QMenu::item:selected", "QMenu::separator",
                         "QPlainTextEdit", "QTextEdit", "QScrollArea", "QScrollArea > QWidget > QWidget",
                         "QPushButton#Primary", "QComboBox::down-arrow", "QSpinBox::up-arrow",
                         "QCheckBox::indicator:checked"):
            assert selector in css, f"{name}: в QSS нет правила {selector}"
        # цвета палитры подставлены, фигурные скобки f-строк не остались
        assert "{{" not in css and "}}" not in css
        assert theme.palette(name)["panel2"] in css
        # полупрозрачные цвета только через rgba(): формат #RRGGBBAA Qt читает как #AARRGGBB
        assert not re.search(r"#[0-9a-fA-F]{8}\b", css), f"{name}: найден 8-значный hex-цвет в QSS"
        assert "rgba(" in css
        for val in theme.palette(name).values():
            assert not re.search(r"#[0-9a-fA-F]{8}\b", val), f"{name}: 8-значный hex в палитре: {val}"


def test_contrast_in_both_themes():
    for name in ("dark", "light"):
        c = theme.palette(name)
        assert _contrast(c["text"], c["bg"]) >= 7.0, f"{name}: текст на фоне"
        assert _contrast(c["text"], c["panel"]) >= 7.0, f"{name}: текст на панели"
        assert _contrast(c["text"], c["panel2"]) >= 7.0, f"{name}: текст на панели 2"
        assert _contrast(c["accent_text"], c["accent"]) >= 4.5, f"{name}: текст основной кнопки"
        assert _contrast(c["sel_text"], c["sel_bg"]) >= 4.5, f"{name}: текст выделенной строки"
        assert _contrast(c["danger"], c["panel"]) >= 4.5, f"{name}: текст ошибки"
        assert _contrast(c["muted"], c["panel"]) >= 3.5, f"{name}: вторичный текст"
        # меню: текст на фоне меню
        assert _contrast(c["text"], c["panel2"]) >= 7.0, f"{name}: текст меню"


def test_qss_assets_exist_after_ensure(tmp_path, monkeypatch):
    """ensure_assets создаёт PNG-ассеты (шевроны, галочка) в папке конфигурации."""
    monkeypatch.setenv("APPDATA", str(tmp_path))
    import os
    os.environ.setdefault("QT_API", "pyside6")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    for name in ("dark", "light"):
        theme.ensure_assets(name)
        d = theme.assets_dir()
        for base in ("chevron_down", "chevron_up", "check"):
            f = d / f"{base}_{name}.png"
            assert f.exists() and f.stat().st_size > 100, f"нет ассета {f}"
    css = theme.stylesheet("dark")
    assert "chevron_down_dark.png" in css
