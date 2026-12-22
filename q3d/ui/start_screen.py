"""Стартовый экран: новый проект, загрузка проекта, недавние, дополнительные действия."""
from __future__ import annotations

import os
import platform
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__


class StartScreen(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setObjectName("StartScreen")
        self.setWindowTitle(f"{APP_NAME} — начало работы")
        self.resize(940, 660)
        self.setMinimumSize(820, 600)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---------------- левая панель с описанием ----------------
        left = QFrame()
        left.setObjectName("StartLeft")
        left.setFixedWidth(372)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(36, 44, 30, 28)
        ll.setSpacing(10)
        logo = QLabel("Q-3D")
        logo.setObjectName("StartTitle")
        ll.addWidget(logo)
        tag = QLabel("Параметрическое 3D-моделирование\nдля инженерных задач")
        tag.setObjectName("StartSub")
        tag.setStyleSheet("font-size: 12pt; font-weight: 600;")
        ll.addWidget(tag)
        ll.addSpacing(18)
        features = [
            ("Точная геометрия B-Rep", "Ядро OpenCASCADE: эвольвентные зубья, отверстия, булевы операции — без сеточных артефактов."),
            ("Точность до 0.001 мм", "Все размеры в миллиметрах. Эскизы с привязкой к сетке и точным вводом координат."),
            ("Шестерни и валы", "Генератор цилиндрических шестерён: круглое или плюсовое отверстие, ступица, шпонка; вал по отверстию."),
            ("Обмен с производством", "Экспорт STEP (AP214), STL с заданным допуском, BREP; импорт STEP и STL."),
        ]
        for title, desc in features:
            t = QLabel(title)
            t.setStyleSheet("font-weight: 700; font-size: 10pt;")
            ll.addWidget(t)
            d = QLabel(desc)
            d.setObjectName("Muted")
            d.setWordWrap(True)
            ll.addWidget(d)
            ll.addSpacing(6)
        ll.addStretch(1)
        ver = QLabel(f"Версия {__version__} · Python {platform.python_version()}")
        ver.setObjectName("Muted")
        ll.addWidget(ver)
        outer.addWidget(left)

        # ---------------- правая часть: действия ----------------
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(38, 40, 38, 26)
        rl.setSpacing(12)

        h1 = QLabel("Начало работы")
        h1.setStyleSheet("font-size: 16pt; font-weight: 800;")
        rl.addWidget(h1)

        self.btn_new = QPushButton("Новый проект\nПустой документ, единицы измерения — миллиметры")
        self.btn_new.setObjectName("StartBigPrimary")
        self.btn_new.setCursor(Qt.PointingHandCursor)
        self.btn_new.setMinimumHeight(86)
        self.btn_new.setDefault(True)
        self.btn_new.clicked.connect(lambda: self.app.new_project())
        rl.addWidget(self.btn_new)

        self.btn_load = QPushButton("Загрузить проект\nОткрыть сохранённый файл .q3d")
        self.btn_load.setObjectName("StartBig")
        self.btn_load.setCursor(Qt.PointingHandCursor)
        self.btn_load.setMinimumHeight(86)
        self.btn_load.clicked.connect(lambda: self.app.load_project_dialog())
        rl.addWidget(self.btn_load)

        rl.addSpacing(8)
        sec = QLabel("НЕДАВНИЕ ПРОЕКТЫ")
        sec.setObjectName("StartSection")
        rl.addWidget(sec)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(4)
        rl.addLayout(self.recent_box)
        self.recent_box_empty = QLabel("Список пуст — сохранённые проекты появятся здесь.")
        self.recent_box_empty.setObjectName("Muted")
        rl.addWidget(self.recent_box_empty)
        self._recent_widgets: list[QWidget] = []

        rl.addStretch(1)

        links = QHBoxLayout()
        links.setSpacing(2)
        b_import = QPushButton("Импорт STEP/STL…")
        b_import.setObjectName("Link")
        b_import.setCursor(Qt.PointingHandCursor)
        b_import.setToolTip("Создать новый проект и импортировать файл STEP или STL")
        b_import.clicked.connect(lambda: self.app.import_files_dialog())
        links.addWidget(b_import)
        b_lib = QPushButton("Библиотека деталей")
        b_lib.setObjectName("Link")
        b_lib.setCursor(Qt.PointingHandCursor)
        b_lib.setToolTip("Создать новый проект и открыть каталог типовых деталей")
        b_lib.clicked.connect(lambda: self.app.open_library_new())
        links.addWidget(b_lib)
        links.addStretch(1)
        b_exit = QPushButton("Выход")
        b_exit.setObjectName("Link")
        b_exit.setCursor(Qt.PointingHandCursor)
        b_exit.clicked.connect(lambda: self.app.quit())
        links.addWidget(b_exit)
        rl.addLayout(links)
        outer.addWidget(right, 1)

        self.refresh_recent()

    def refresh_recent(self) -> None:
        for w in self._recent_widgets:
            w.setParent(None)
            w.deleteLater()
        self._recent_widgets.clear()
        recent = list(self.app.settings.get("recent", []))
        self.recent_box_empty.setVisible(not recent)
        for path in recent[:5]:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(4)
            exists = os.path.exists(path)
            p = Path(path)
            btn = QPushButton()
            btn.setObjectName("RecentItem")
            btn.setCursor(Qt.PointingHandCursor if exists else Qt.ArrowCursor)
            btn.setToolTip(path)
            if exists:
                btn.setText(f"{p.name}\n{p.parent}")
                btn.clicked.connect(lambda _=False, pp=path: self.app.open_path(pp))
            else:
                btn.setText(f"{p.name}  (файл не найден)\n{p.parent}")
                btn.setEnabled(False)
            h.addWidget(btn, 1)
            rm = QPushButton("×")
            rm.setObjectName("RecentRemove")
            rm.setFixedSize(28, 28)
            rm.setToolTip("Убрать из списка недавних")
            rm.setCursor(Qt.PointingHandCursor)
            rm.clicked.connect(lambda _=False, pp=path: self._remove_recent(pp))
            h.addWidget(rm)
            self.recent_box.addWidget(row)
            self._recent_widgets.append(row)

    def _remove_recent(self, path: str) -> None:
        from ..core import config

        config.remove_recent(self.app.settings, path)
        self.refresh_recent()
