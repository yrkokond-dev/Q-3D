"""Главное окно Q-3D в стиле CAD: лента-вкладки, вертикальная панель инструментов,
вкладки «Дерево/Свойства», контекстная панель активного инструмента, вьюпорт, статус."""
from __future__ import annotations

import copy
import math
import os
from pathlib import Path
from typing import Any

import numpy as np

from PySide6.QtCore import QEvent, QPoint, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QBrush, QColor, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QStatusBar,
    QTabBar,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__
from ..core import config, exporter, features as feat, geom as g, library as lib
from ..core.document import Document
from ..core.features import HANDLERS, MODES, Feature
from ..core.library import LIBRARY
from . import theme
from .dialogs import (
    ControlsDialog,
    ExportSTLDialog,
    GearDialog,
    LibraryDialog,
    MeasureDialog,
    SectionDialog,
    SettingsDialog,
    gear_visible_keys,
)
from .icons import make_icon
from .props import FormWidget
from .sketch import SketchController
from .viewport import VIEW_LABELS, Viewport

ICONS = {
    "box": "▣", "cylinder": "⬢", "sphere": "●", "cone": "▲", "torus": "◎",
    "sketch": "✎", "extrude": "⬆", "gear": "⚙", "shaft": "┃", "library": "▤",
    "import_step": "⇩", "import_stl": "△",
}
VIEW_KEYS = [("iso", "Изометрия"), ("front", "Спереди"), ("back", "Сзади"), ("top", "Сверху"),
             ("bottom", "Снизу"), ("left", "Слева"), ("right", "Справа")]
VIEW_SHORTCUTS = {"front": "1", "back": "2", "top": "3", "bottom": "4", "left": "5", "right": "6", "iso": "7"}
MODE_TITLES = {"select": "Выбор", "move": "Перемещение", "rotate": "Поворот", "scale": "Масштаб", "mirror": "Зеркало"}
MODE_PROMPTS = {
    "move": "Перемещение: тяните стрелки осей X / Y / Z на манипуляторе · Alt — без привязки · точные значения — в панели справа · Esc — завершить",
    "rotate": "Поворот: тяните дуги вокруг осей X / Y / Z · Alt — без привязки · точные углы — в панели справа · Esc — завершить",
    "scale": "Масштаб: задайте коэффициент в панели справа и нажмите Enter · масштаб применяется к выбранным телам · Esc — завершить",
    "mirror": "Зеркало: выберите плоскость и режим (копия или заменить), затем «Отразить» · Esc — завершить",
}


class MainWindow(QMainWindow):
    def __init__(self, app, doc: Document | None = None, path: str | None = None):
        super().__init__()
        self.app = app
        self.settings: dict[str, Any] = app.settings
        self.doc: Document = doc if doc is not None else Document()
        if path is not None:
            self.doc.path = path

        # выбор
        self.selected_bodies: list[str] = []
        self.sel_body: str | None = None
        self.sel_face: int | None = None
        self.sel_feature_id: str | None = None

        # режим и эскиз
        self.tool_mode: str = "select"
        self.sketch_controller: SketchController | None = None
        self.sketch_feature_id: str | None = None
        self._pre_sketch_camera: dict[str, Any] | None = None
        self.section: dict[str, Any] = {"enabled": False, "axis": 0, "offset": 0.0, "invert": False}

        self._undo: list[str] = []
        self._redo: list[str] = []
        self._syncing = False
        self._sketch_syncing = False
        self._to_start = False
        self._props_form: FormWidget | None = None
        self._props_feature_id: str | None = None
        self._info_label: QLabel | None = None
        self._err_label: QLabel | None = None
        self._warn_label: QLabel | None = None
        self._err_wrap: QWidget | None = None
        self._warn_wrap: QWidget | None = None
        self._mode_combo: QComboBox | None = None
        self._last_gear_params: dict[str, Any] | None = None
        self._last_dir: str = self._initial_dir()
        self._tp_fields: dict[str, QDoubleSpinBox] = {}
        self._tp_mode: str | None = None
        self._drag_axis: str | None = None
        self._drag_start_pl: dict[str, Any] | None = None

        self.resize(1500, 940)
        self.setMinimumSize(1120, 680)
        self._build_actions()
        self._build_ui()
        self._connect_signals()
        self._apply_icons_and_theme()
        self._refresh(fit=False)
        self._sync_view_actions()
        QTimer.singleShot(0, self._initial_camera)
        QTimer.singleShot(60, self.viewport.iren.setFocus)

    # ================================================================== действия
    def _action(self, text: str, slot, shortcut=None, checkable: bool = False, tip: str | None = None,
                icon: str | None = None) -> QAction:
        a = QAction(text, self)
        if shortcut:
            if isinstance(shortcut, (list, tuple)):
                a.setShortcuts([QKeySequence(s) for s in shortcut])
            else:
                a.setShortcut(QKeySequence(shortcut))
        a.setCheckable(checkable)
        if tip:
            a.setToolTip(tip)
            a.setStatusTip(tip)
        if icon:
            a.setProperty("icon_name", icon)
        if checkable:
            a.triggered.connect(slot)
        else:
            a.triggered.connect(lambda _=False: slot())
        return a

    def _build_actions(self) -> None:
        # --- файл ---
        self.act_new = self._action("Новый проект", self.action_new, "Ctrl+N", icon="new", tip="Новый проект (Ctrl+N)")
        self.act_open = self._action("Открыть…", self.action_open, "Ctrl+O", icon="open", tip="Открыть проект .q3d (Ctrl+O)")
        self.act_save = self._action("Сохранить", self.action_save, "Ctrl+S", icon="save", tip="Сохранить проект (Ctrl+S)")
        self.act_save_as = self._action("Сохранить как…", self.action_save_as, "Ctrl+Shift+S", icon="save_as")
        self.act_import_step = self._action("Импорт STEP…", self.action_import_step, icon="import_step", tip="Импортировать тела из STEP")
        self.act_import_stl = self._action("Импорт STL…", self.action_import_stl, icon="import_stl", tip="Импортировать сетку STL")
        self.act_export_step = self._action("Экспорт STEP…", self.action_export_step, icon="export_step", tip="Экспорт в STEP (AP214, мм)")
        self.act_export_stl = self._action("Экспорт STL…", self.action_export_stl, icon="export_stl", tip="Экспорт в STL с допуском")
        self.act_export_brep = self._action("Экспорт BREP…", self.action_export_brep, icon="export_brep", tip="Экспорт в формат BREP")
        self.act_close = self._action("Закрыть проект", self.action_close_project, icon="close")
        self.act_settings = self._action("Настройки…", self.action_settings, icon="settings")
        self.act_exit = self._action("Выход", self.app.quit, icon="exit")

        # --- правка ---
        self.act_undo = self._action("Отменить", self.undo, "Ctrl+Z", icon="undo")
        self.act_redo = self._action("Повторить", self.redo, ["Ctrl+Y", "Ctrl+Shift+Z"], icon="redo")
        self.act_delete = self._action("Удалить", self.delete_selected_feature, icon="delete", tip="Удалить выбранную фичу (или Delete в дереве)")

        # --- режимы инструментов ---
        self.mode_group = QActionGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_actions: dict[str, QAction] = {}
        for mode, label, key, icon, tip in (
            ("select", "Выбор", "S", "select", "Режим выбора и рамки выделения (S)"),
            ("move", "Переместить", "M", "move", "Перемещение выбранных тел: манипулятор и точный ввод (M)"),
            ("rotate", "Повернуть", "R", "rotate", "Поворот выбранных тел вокруг осей X/Y/Z (R)"),
            ("scale", "Масштаб", "K", "scale", "Масштабирование выбранных тел (K)"),
            ("mirror", "Зеркало", "G", "mirror", "Зеркальное отражение тел (G)"),
        ):
            a = self._action(label + ("  " if False else ""), lambda _=False, m=mode: self.set_tool_mode(m),
                             key, checkable=True, tip=tip, icon=icon)
            a.setData(mode)
            self.mode_actions[mode] = a
            self.mode_group.addAction(a)
        self.mode_actions["select"].setChecked(True)
        self.act_copy = self._action("Копировать", self.action_copy, "Ctrl+D", icon="copy",
                                     tip="Создать копию выбранных тел со смещением +20 мм по X (Ctrl+D)")

        # --- виды ---
        self.view_actions: dict[str, QAction] = {}
        for key, label in VIEW_KEYS:
            self.view_actions[key] = self._action(f"Вид: {label}", lambda k=key: self.viewport.set_view(k),
                                                  VIEW_SHORTCUTS[key], icon=f"view_{key}", tip=f"Стандартный вид: {label} ({VIEW_SHORTCUTS[key]})")
        self.act_fit = self._action("Уместить всё", lambda: self.viewport.fit_all(animate=True), "F", icon="fit")
        self.act_fit_sel = self._action("Уместить выделенное", self.fit_selected, icon="fit_sel",
                                        tip="Показать выбранные тела целиком")
        self.act_projection = self._action("Перспектива", self.action_toggle_projection, checkable=True, icon="projection",
                                           tip="Переключить ортографическую / перспективную проекцию")
        self.act_wireframe = self._action("Каркас", self.action_toggle_wireframe, checkable=True, icon="wireframe",
                                          tip="Показать только рёбра (каркас)")
        self.act_grid = self._action("Сетка", self.action_toggle_grid, checkable=True, icon="grid",
                                     tip="Показать/скрыть сетку на полу")
        self.act_grid.setChecked(True)
        self.act_section = self._action("Разрез…", self.action_section, icon="section",
                                        tip="Сечение модели плоскостью (только отображение)")

        # --- моделирование ---
        self.act_sketch = self._action("Эскиз", lambda: self.start_sketch(None), icon="sketch",
                                       tip="Новый эскиз на плоскости; после «Готово» добавится выдавливание")
        self.prim_actions: dict[str, QAction] = {}
        for ftype, label, icon in (("box", "Параллелепипед", "box"), ("cylinder", "Цилиндр", "cylinder"),
                                   ("sphere", "Сфера", "sphere"), ("cone", "Конус", "cone"), ("torus", "Тор", "torus")):
            self.prim_actions[ftype] = self._action(label, lambda t=ftype: self._add_primitive(t), icon=icon,
                                                    tip=f"Добавить примитив «{label}» (размеры по умолчанию, мм)")
        self.act_gear = self._action("Шестерня…", self.action_gear, icon="gear", tip="Генератор цилиндрической шестерни")
        self.act_shaft = self._action("Вал по отверстию", self.action_shaft, icon="shaft",
                                      tip="Создать вал по отверстию последней шестерни")
        self.act_library = self._action("Библиотека…", self.action_library, icon="library", tip="Каталог типовых деталей")
        self.act_measure = self._action("Измерения и масса…", self.action_measure, icon="measure",
                                        tip="Объём, масса, центр масс, расстояния между телами")
        self.act_controls = self._action("Управление камерой", self.action_controls, icon="controls")
        self.act_about = self._action(f"О программе {APP_NAME}", self.action_about, icon="about")

        # --- тематические иконки: action -> имя иконки ---
        self._icon_actions: list[tuple[QAction, str]] = []
        for a in (self.act_new, self.act_open, self.act_save, self.act_save_as, self.act_import_step,
                  self.act_import_stl, self.act_export_step, self.act_export_stl, self.act_export_brep,
                  self.act_close, self.act_settings, self.act_exit, self.act_undo, self.act_redo, self.act_delete,
                  self.act_copy, self.act_fit, self.act_fit_sel, self.act_projection, self.act_wireframe,
                  self.act_grid, self.act_section, self.act_sketch, self.act_gear, self.act_shaft,
                  self.act_library, self.act_measure, self.act_controls, self.act_about):
            self._icon_actions.append((a, a.property("icon_name") or "box"))
        for a in self.mode_actions.values():
            self._icon_actions.append((a, a.property("icon_name") or "select"))
        for key, a in self.view_actions.items():
            self._icon_actions.append((a, f"view_{key}"))
        for ftype, a in self.prim_actions.items():
            self._icon_actions.append((a, ftype))

    # ================================================================== UI
    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("Central")
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------- лента ----------------
        self.ribbon = QWidget()
        self.ribbon.setObjectName("RibbonBar")
        rl = QVBoxLayout(self.ribbon)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        self.ribbon_tabs = QTabBar()
        self.ribbon_tabs.setObjectName("RibbonTabs")
        self.ribbon_tabs.setDrawBase(False)
        self.ribbon_tabs.setExpanding(False)
        self.ribbon_tabs.setElideMode(Qt.ElideNone)
        self.ribbon_stack = QStackedWidget()
        self.ribbon_stack.setObjectName("RibbonStack")
        self.ribbon_stack.setFixedHeight(92)
        pages = [
            ("Файл", self._ribbon_page([
                ("Проект", [self._rbtn(self.act_new), self._rbtn(self.act_open), self._rbtn(self.act_save), self._rbtn(self.act_save_as)]),
                ("Импорт", [self._rbtn(self.act_import_step), self._rbtn(self.act_import_stl)]),
                ("Экспорт", [self._rbtn(self.act_export_step), self._rbtn(self.act_export_stl), self._rbtn(self.act_export_brep)]),
                ("Приложение", [self._rbtn(self.act_close), self._rbtn(self.act_settings), self._rbtn(self.act_exit)]),
            ])),
            ("Модель", self._ribbon_page([
                ("Построение", [self._rbtn(self.act_sketch), self._prim_menu_button(), self._rbtn(self.act_gear),
                                self._rbtn(self.act_shaft), self._rbtn(self.act_library)]),
                ("Контроль", [self._rbtn(self.act_measure)]),
            ])),
            ("Инструменты", self._ribbon_page([
                ("Режим работы", [self._rbtn(self.mode_actions["select"], "Выбор"),
                                  self._rbtn(self.mode_actions["move"]), self._rbtn(self.mode_actions["rotate"]),
                                  self._rbtn(self.mode_actions["scale"]), self._rbtn(self.mode_actions["mirror"])]),
                ("Операции", [self._rbtn(self.act_copy), self._rbtn(self.act_delete)]),
                ("История", [self._rbtn(self.act_undo), self._rbtn(self.act_redo)]),
            ])),
            ("Вид", self._ribbon_page([
                ("Стандартные виды", [self._rbtn(self.view_actions[k], VIEW_LABELS[k], icon_only=False, small=True) for k, _ in VIEW_KEYS]),
                ("Масштаб", [self._rbtn(self.act_fit), self._rbtn(self.act_fit_sel)]),
                ("Отображение", [self._rbtn(self.act_projection), self._rbtn(self.act_wireframe), self._rbtn(self.act_grid),
                                 self._rbtn(self.act_section)]),
            ])),
            ("Справка", self._ribbon_page([
                ("Справка", [self._rbtn(self.act_controls), self._rbtn(self.act_about)]),
            ])),
        ]
        for title, page in pages:
            self.ribbon_tabs.addTab(title)
            self.ribbon_stack.addWidget(page)
        rl.addWidget(self.ribbon_tabs)
        rl.addWidget(self.ribbon_stack)
        root.addWidget(self.ribbon)
        self.ribbon_tabs.currentChanged.connect(self.ribbon_stack.setCurrentIndex)

        # ---------------- рабочая область ----------------
        body = QWidget()
        body.setObjectName("Central")
        bl = QHBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        root.addWidget(body, 1)

        # вертикальная панель инструментов
        strip = QFrame()
        strip.setObjectName("ToolStrip")
        strip.setFixedWidth(48)
        sl = QVBoxLayout(strip)
        sl.setContentsMargins(0, 6, 0, 6)
        sl.setSpacing(2)
        for mode in ("select", "move", "rotate", "scale", "mirror"):
            sl.addWidget(self._strip_btn(self.mode_actions[mode]))
        sl.addWidget(self._strip_sep())
        sl.addWidget(self._strip_btn(self.act_sketch))
        sl.addWidget(self._strip_btn(self.act_copy))
        sl.addWidget(self._strip_btn(self.act_delete))
        sl.addWidget(self._strip_sep())
        sl.addWidget(self._strip_btn(self.act_fit))
        sl.addStretch(1)
        bl.addWidget(strip)

        # левая панель: дерево / свойства
        left = QWidget()
        left.setObjectName("Panel")
        left.setFixedWidth(312)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(0)
        self.side_tabs = QTabBar()
        self.side_tabs.setObjectName("SideTabs")
        self.side_tabs.setDrawBase(False)
        self.side_tabs.setExpanding(False)
        self.side_tabs.addTab("Дерево")
        self.side_tabs.addTab("Свойства")
        ll.addWidget(self.side_tabs)
        self.side_stack = QStackedWidget()
        self.side_stack.setObjectName("SideStack")
        # страница дерева
        page_tree = QWidget()
        tl = QVBoxLayout(page_tree)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(False)
        self.tree.setIndentation(8)
        self.tree.setSelectionMode(QTreeWidget.SingleSelection)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.setMouseTracking(True)
        self.tree.header().setStretchLastSection(False)
        try:
            from PySide6.QtWidgets import QHeaderView
            self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
            self.tree.header().setSectionResizeMode(1, QHeaderView.Fixed)
        except Exception:
            pass
        self.tree.setColumnWidth(1, 26)
        self.tree.installEventFilter(self)
        tl.addWidget(self.tree, 1)
        thint = QLabel("ПКМ — операции · двойной клик — правка эскиза\nЛКМ по модели — выбрать тело или грань · рамка — выделить группу")
        thint.setObjectName("Muted")
        thint.setWordWrap(True)
        thint.setContentsMargins(10, 6, 10, 8)
        tl.addWidget(thint)
        self.side_stack.addWidget(page_tree)
        # страница свойств
        self.props_scroll = QScrollArea()
        self.props_scroll.setObjectName("PropsScroll")
        self.props_scroll.setWidgetResizable(True)
        self.props_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.props_body = QWidget()
        self.props_body.setObjectName("PropsBody")
        self.props_layout = QVBoxLayout(self.props_body)
        self.props_layout.setContentsMargins(0, 0, 0, 12)
        self.props_layout.setSpacing(4)
        self.props_scroll.setWidget(self.props_body)
        self.side_stack.addWidget(self.props_scroll)
        ll.addWidget(self.side_stack, 1)
        self.side_tabs.currentChanged.connect(self.side_stack.setCurrentIndex)
        bl.addWidget(left)

        # центр: лента эскиза, подсказка инструмента, вьюпорт
        center = QWidget()
        center.setObjectName("Central")
        cv = QVBoxLayout(center)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)

        self.sketch_bar = QWidget()
        self.sketch_bar.setObjectName("SketchBar")
        sb = QHBoxLayout(self.sketch_bar)
        sb.setContentsMargins(8, 4, 8, 4)
        sb.setSpacing(5)
        mode_lbl = QLabel("✎ Эскиз")
        mode_lbl.setStyleSheet("font-weight: 700;")
        sb.addWidget(mode_lbl)
        sb.addWidget(QLabel("Плоскость:"))
        self.sk_plane = QComboBox()
        for code, tip in (("XY", "XY — вид сверху"), ("XZ", "XZ — вид спереди"), ("YZ", "YZ — вид справа")):
            self.sk_plane.addItem(code, code)
        self.sk_plane.setToolTip("Плоскость построения эскиза: XY (сверху), XZ (спереди), YZ (справа)")
        self.sk_plane.setFixedWidth(60)
        sb.addWidget(self.sk_plane)
        sb.addWidget(self._vsep())
        self.sk_tools: dict[str, QToolButton] = {}
        self.sk_tool_group = QButtonGroup(self)
        self.sk_tool_group.setExclusive(True)
        for tool, label, tip in (
            ("line", "Отрезок", "Цепочка отрезков: ЛКМ — точки, ПКМ — завершить цепочку"),
            ("rect", "Прямоуг.", "Прямоугольник: два противоположных угла"),
            ("circle", "Окружн.", "Окружность: центр, затем точка на окружности (радиус)"),
            ("poly", "Многоуг.", "Многоугольник: центр, затем вершина (радиус и поворот); число сторон N"),
        ):
            b = QToolButton()
            b.setText(label)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, t=tool: self._on_sketch_tool_clicked(t))
            sb.addWidget(b)
            self.sk_tools[tool] = b
            self.sk_tool_group.addButton(b)
        sb.addWidget(QLabel("N:"))
        self.sk_poly_n = QSpinBox()
        self.sk_poly_n.setRange(3, 24)
        self.sk_poly_n.setValue(6)
        self.sk_poly_n.setFixedWidth(50)
        self.sk_poly_n.setToolTip("Число сторон многоугольника")
        sb.addWidget(self.sk_poly_n)
        sb.addStretch(1)
        self.sk_cancel_btn = QPushButton("Отмена")
        self.sk_cancel_btn.setToolTip("Выйти из эскиза без сохранения изменений (Esc)")
        self.sk_cancel_btn.clicked.connect(self.cancel_sketch)
        sb.addWidget(self.sk_cancel_btn)
        self.sk_done_btn = QPushButton("Готово")
        self.sk_done_btn.setObjectName("Primary")
        self.sk_done_btn.setToolTip("Завершить эскиз; для нового эскиза выдавливание добавится автоматически")
        self.sk_done_btn.clicked.connect(self.finish_sketch)
        sb.addWidget(self.sk_done_btn)
        self.sketch_bar.setVisible(False)
        cv.addWidget(self.sketch_bar)

        self.prompt_bar = QLabel("")
        self.prompt_bar.setObjectName("PromptBar")
        self.prompt_bar.setWordWrap(True)
        self.prompt_bar.setVisible(False)
        cv.addWidget(self.prompt_bar)

        self.viewport = Viewport(center)
        cv.addWidget(self.viewport, 1)
        bl.addWidget(center, 1)

        # правая контекстная панель инструмента
        self.tool_panel = QWidget()
        self.tool_panel.setObjectName("ToolPanel")
        self.tool_panel.setFixedWidth(300)
        tpv = QVBoxLayout(self.tool_panel)
        tpv.setContentsMargins(0, 0, 0, 0)
        tpv.setSpacing(0)
        self.tp_title = QLabel("")
        self.tp_title.setObjectName("ToolPanelTitle")
        self.tp_sub = QLabel("")
        self.tp_sub.setObjectName("ToolPanelSub")
        self.tp_sub.setWordWrap(True)
        self.tp_body = QWidget()
        self.tp_body.setObjectName("ToolPanelPage")
        self.tp_layout = QVBoxLayout(self.tp_body)
        self.tp_layout.setContentsMargins(12, 0, 12, 12)
        self.tp_layout.setSpacing(7)
        tpv.addWidget(self.tp_title)
        tpv.addWidget(self.tp_sub)
        tpv.addWidget(self.tp_body, 1)
        self.tool_panel.setVisible(False)
        bl.addWidget(self.tool_panel)

        self.setCentralWidget(central)

        # ---------------- строка состояния ----------------
        sbw = QStatusBar()
        sbw.setSizeGripEnabled(True)
        self.setStatusBar(sbw)
        self.coords_label = QLabel("X: —   Y: —   Z: —")
        self.coords_label.setMinimumWidth(240)
        self.coords_label.setToolTip("Координаты точки под курсором, мм")
        sbw.addWidget(self.coords_label)
        sbw.addWidget(self._vsep())
        self.sel_label = QLabel("Ничего не выбрано")
        sbw.addWidget(self.sel_label, 1)
        sbw.addWidget(self._vsep())
        self.snap_label = QLabel("Привязка: 1 мм")
        sbw.addWidget(self.snap_label)
        sbw.addWidget(self._vsep())
        self.hint_label = QLabel("")
        self.hint_label.setMinimumWidth(200)
        sbw.addWidget(self.hint_label, 2)

    # ------------------------------------------------------------------ элементы ленты
    def _rbtn(self, action: QAction, text: str | None = None, icon_only: bool = False, small: bool = False) -> QToolButton:
        b = QToolButton()
        b.setDefaultAction(action)
        if text is not None:
            b.setText(text)
        b.setObjectName("RibbonButton")
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setIconSize(QSize(22 if small else 26, 22 if small else 26))
        b.setMinimumWidth(46 if small else 56)
        b.setMinimumHeight(58)
        b.setAutoRaise(True)
        return b

    def _prim_menu_button(self) -> QToolButton:
        b = QToolButton()
        b.setObjectName("RibbonButton")
        b.setText("Примитивы ▾")
        b.setIcon(make_icon("box", self._icon_color(), self._icon_accent()))
        self._prim_menu_btn = b
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setIconSize(QSize(26, 26))
        b.setPopupMode(QToolButton.InstantPopup)
        b.setMinimumWidth(64)
        b.setMinimumHeight(58)
        b.setAutoRaise(True)
        menu = QMenu(b)
        for a in self.prim_actions.values():
            menu.addAction(a)
        b.setMenu(menu)
        return b

    def _strip_btn(self, action: QAction) -> QToolButton:
        b = QToolButton()
        b.setDefaultAction(action)
        b.setObjectName("StripButton")
        b.setToolButtonStyle(Qt.ToolButtonIconOnly)
        b.setIconSize(QSize(22, 22))
        b.setFixedSize(40, 38)
        b.setAutoRaise(True)
        return b

    @staticmethod
    def _strip_sep() -> QFrame:
        f = QFrame()
        f.setObjectName("StripSep")
        f.setFrameShape(QFrame.HLine)
        f.setFixedHeight(1)
        return f

    def _ribbon_page(self, groups: list[tuple[str, list[QWidget]]]) -> QWidget:
        page = QWidget()
        h = QHBoxLayout(page)
        h.setContentsMargins(8, 4, 8, 3)
        h.setSpacing(0)
        for gi, (caption, widgets) in enumerate(groups):
            g = QWidget()
            g.setObjectName("RibbonGroup")
            gl = QVBoxLayout(g)
            gl.setContentsMargins(4, 0, 4, 0)
            gl.setSpacing(0)
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(2)
            for w in widgets:
                row.addWidget(w)
            gl.addLayout(row, 1)
            cap = QLabel(caption)
            cap.setObjectName("GroupCaption")
            gl.addWidget(cap)
            h.addWidget(g)
            if gi < len(groups) - 1:
                sep = QFrame()
                sep.setObjectName("RibbonSep")
                sep.setFrameShape(QFrame.VLine)
                h.addWidget(sep)
        h.addStretch(1)
        return page

    def _vsep(self) -> QFrame:
        pal = theme.palette(self.settings.get("theme", "dark"))
        f = QFrame()
        f.setFrameShape(QFrame.VLine)
        f.setFrameShadow(QFrame.Plain)
        f.setStyleSheet(f"color: {pal['border_hi']};")
        f.setFixedWidth(1)
        return f

    # ------------------------------------------------------------------ иконки и тема
    def _icon_color(self) -> str:
        pal = theme.palette(self.settings.get("theme", "dark"))
        return pal["text"]

    def _icon_accent(self) -> str:
        pal = theme.palette(self.settings.get("theme", "dark"))
        return pal["accent"]

    def _apply_icons_and_theme(self) -> None:
        th = self.settings.get("theme", "dark")
        color, accent = self._icon_color(), self._icon_accent()
        for a, name in self._icon_actions:
            a.setIcon(make_icon(name, color, accent))
        if hasattr(self, "_prim_menu_btn"):
            self._prim_menu_btn.setIcon(make_icon("box", color, accent))
        self.viewport.set_theme(th)

    # ------------------------------------------------------------------ сигналы
    def _connect_signals(self) -> None:
        vp = self.viewport
        vp.clicked.connect(self._on_viewport_clicked)
        vp.box_selected.connect(self._on_box_selected)
        vp.hover_pos.connect(self._on_hover_pos)
        vp.context_requested.connect(self._on_viewport_context)
        vp.camera_changed.connect(self._sync_view_actions)
        vp.nav_hint.connect(self._on_nav_hint)
        vp.key_command.connect(self._on_viewport_key)
        vp.gizmo_drag_started.connect(self._on_gizmo_drag_started)
        vp.gizmo_drag.connect(self._on_gizmo_drag)
        vp.gizmo_drag_finished.connect(self._on_gizmo_drag_finished)

        self.tree.itemSelectionChanged.connect(self._on_tree_selection)
        self.tree.itemClicked.connect(self._on_tree_item_clicked)
        self.tree.itemDoubleClicked.connect(self._on_tree_item_double_clicked)
        self.tree.customContextMenuRequested.connect(self._on_tree_context_menu)

        self.sk_plane.currentIndexChanged.connect(self._on_sketch_plane_changed)
        self.sk_poly_n.valueChanged.connect(self._on_sketch_poly_n_changed)

    # ================================================================== камера и сцена
    def _initial_camera(self) -> None:
        if self.doc.camera:
            self.viewport.set_camera_state(self.doc.camera)
        else:
            self.viewport.fit_all(animate=False)

    def _visible_items(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        bb = self.doc.total_bbox()
        if bb:
            diag = math.sqrt((bb[3] - bb[0]) ** 2 + (bb[4] - bb[1]) ** 2 + (bb[5] - bb[2]) ** 2)
            defl = min(0.2, max(0.008, diag * 0.00045))
        else:
            defl = 0.05
        for bid, b in self.doc.bodies.items():
            if not b.visible:
                continue
            if b.shape is not None:
                shape = b.shape
                if self.section.get("enabled"):
                    shape = self._section_shape(shape)
                    if shape is None:
                        continue
                items.append({"id": bid, "shape": shape, "lin_defl": defl, "ang_defl": 0.22})
            elif b.mesh is not None:
                items.append({"id": bid, "mesh": b.mesh})
        return items

    def _section_shape(self, shape):
        try:
            axis = int(self.section.get("axis", 0))
            off = float(self.section.get("offset", 0.0))
            inv = bool(self.section.get("invert", False))
            bb = g.bbox(shape)
            lo = [bb[0], bb[1], bb[2]]
            hi = [bb[3], bb[4], bb[5]]
            span = max(hi[axis] - lo[axis], 10.0) + 40.0
            ext = 25.0
            sizes = [max(hi[i] - lo[i], 1.0) + 2 * ext for i in range(3)]
            origin = [lo[i] - ext for i in range(3)]
            origin[axis] = off - span if inv else off
            sizes[axis] = span
            box = g.make_box(sizes[0], sizes[1], sizes[2], origin=tuple(origin))
            res = g.boolean(shape, box, "cut")
            if not g.solids(res) or g.volume(res) <= 1e-9:
                return None
            return res
        except Exception:
            return None

    def _update_scene(self, fit: bool = False) -> None:
        self.viewport.set_scene(self._visible_items())
        self._sync_viewport_selection()
        if fit:
            self.viewport.fit_all(animate=False)

    def _sync_viewport_selection(self) -> None:
        self.selected_bodies = [b for b in self.selected_bodies if b in self.doc.bodies]
        if self.sel_body not in self.selected_bodies:
            self.sel_body = self.selected_bodies[-1] if self.selected_bodies else None
        fb = self.sel_body if (self.sel_face is not None and self.sel_body) else None
        self.viewport.set_selection_multi(self.selected_bodies, face_body=fb, face=self.sel_face if fb else None)
        pivot = None
        if self.sel_body and self.sel_body in self.doc.bodies:
            pivot = self.doc.bodies[self.sel_body].pivot
        self.viewport.set_gizmo_targets(self.selected_bodies, pivot=pivot)

    def fit_selected(self) -> None:
        if self.selected_bodies:
            boxes = [self.doc.bodies[b].bbox() for b in self.selected_bodies if b in self.doc.bodies]
            if boxes:
                bb = (min(b[0] for b in boxes), min(b[1] for b in boxes), min(b[2] for b in boxes),
                      max(b[3] for b in boxes), max(b[4] for b in boxes), max(b[5] for b in boxes))
                self.viewport.fit_all(bbox=bb, animate=True)
                return
        self.viewport.fit_all(animate=True)

    def _sync_view_actions(self) -> None:
        try:
            with QSignalBlocker(self.act_projection):
                self.act_projection.setChecked(not self.viewport.is_parallel())
        except Exception:
            pass

    def _on_hover_pos(self, pos) -> None:
        if pos is None:
            self.coords_label.setText("X: —   Y: —   Z: —")
        else:
            self.coords_label.setText(f"X: {pos[0]:.3f}   Y: {pos[1]:.3f}   Z: {pos[2]:.3f} мм")

    def _on_nav_hint(self, text: str) -> None:
        if self.sketch_controller is not None:
            return
        if text:
            self.hint_label.setText(text)
        elif self.tool_mode == "select":
            self.hint_label.setText("")

    # ================================================================== выбор
    def _apply_selection(self, ids: list[str], primary: str | None = None, face: int | None = None,
                         feature_id: str | None = None, auto_props: bool = False, sync_tree: bool = True) -> None:
        valid = [b for b in dict.fromkeys(ids) if b in self.doc.bodies]
        self.selected_bodies = valid
        if primary is None or primary not in valid:
            primary = valid[-1] if valid else None
        self.sel_body = primary
        if feature_id is not None:
            self.sel_feature_id = feature_id
        elif primary is not None:
            c = self.doc.creator_of(primary)
            self.sel_feature_id = c.id if c is not None else None
        else:
            self.sel_feature_id = None
        self.sel_face = face if (face is not None and face >= 0 and primary is not None) else None
        if sync_tree:
            self._syncing = True
            self._select_tree_item(self.sel_feature_id)
            self._syncing = False
        self._sync_viewport_selection()
        self._refresh_props(auto_switch=auto_props)
        self._sync_tool_panel_fields()
        self._recolor_tree()
        self._update_actions_state()
        self._update_sel_status()

    def _on_viewport_clicked(self, body_id: str, face: int, add: bool) -> None:
        if self.sketch_controller is not None:
            return
        if not body_id:
            if not add:
                self._apply_selection([], auto_props=True)
            return
        if add:
            if body_id in self.selected_bodies:
                if face is None or face < 0 or body_id != self.sel_body:
                    ids = [b for b in self.selected_bodies if b != body_id]
                    self._apply_selection(ids, auto_props=True)
                else:
                    self._apply_selection(self.selected_bodies, primary=body_id, face=face, auto_props=True)
            else:
                self._apply_selection(self.selected_bodies + [body_id], primary=body_id, auto_props=True)
        else:
            self._apply_selection([body_id], primary=body_id, face=face if face is not None and face >= 0 else None, auto_props=True)

    def _on_box_selected(self, ids: list[str], add: bool) -> None:
        if self.sketch_controller is not None:
            return
        if add:
            merged = list(self.selected_bodies) + [b for b in ids if b not in self.selected_bodies]
            self._apply_selection(merged, auto_props=True)
        else:
            self._apply_selection(list(ids), auto_props=True)

    def _on_viewport_context(self, global_pos: QPoint) -> None:
        if self.sketch_controller is not None:
            self.sketch_controller.cancel_chain()
            return
        menu = QMenu(self)
        if self.selected_bodies:
            menu.addAction("Уместить выделенное", self.fit_selected)
            menu.addAction("Измерения и масса…", self.action_measure)
            menu.addSeparator()
            menu.addAction("Переместить", lambda: self.set_tool_mode("move"))
            menu.addAction("Повернуть", lambda: self.set_tool_mode("rotate"))
            menu.addAction("Масштаб…", lambda: self.set_tool_mode("scale"))
            menu.addAction("Зеркало…", lambda: self.set_tool_mode("mirror"))
            menu.addAction("Копировать", self.action_copy)
            menu.addSeparator()
            for bid in list(self.selected_bodies):
                b = self.doc.bodies.get(bid)
                if b is not None:
                    label = "Скрыть тело" + (f": {b.name}" if len(self.selected_bodies) > 1 else "")
                    menu.addAction(label, lambda _=False, x=bid: self._set_body_visible(x, False))
            f = self.doc.get_feature(self.sel_feature_id)
            if f is not None and f.type == "gear":
                menu.addAction("Создать вал по отверстию", lambda: self.action_add_shaft_for(f))
            if f is not None and f.type == "sketch":
                menu.addAction("Редактировать эскиз", lambda: self.start_sketch(f))
        else:
            menu.addAction("Уместить всё", lambda: self.viewport.fit_all(animate=True))
            menu.addAction("Новый эскиз", lambda: self.start_sketch(None))
            menu.addAction("Шестерня…", self.action_gear)
            menu.addAction("Библиотека деталей…", self.action_library)
        menu.exec(global_pos)

    def _set_body_visible(self, body_id: str, visible: bool) -> None:
        self.doc.set_body_visible(body_id, visible)
        self._update_scene(fit=False)
        self._refresh_tree()
        self._update_actions_state()

    def _update_sel_status(self) -> None:
        n = len(self.selected_bodies)
        if not self.sel_body or self.sel_body not in self.doc.bodies:
            self.sel_label.setText("Ничего не выбрано")
            return
        b = self.doc.bodies[self.sel_body]
        if n > 1:
            parts = [f"Выбрано тел: {n}"]
            if self.tool_mode != "select":
                parts.append(f"режим: {MODE_TITLES.get(self.tool_mode, '')}")
            self.sel_label.setText("  ·  ".join(parts))
            return
        parts = [f"Тело: {b.name}"]
        if self.sel_face is not None and not b.is_mesh:
            try:
                tv = self.viewport.items.get(self.sel_body)
                if tv is not None and 0 <= self.sel_face < len(tv.md.face_shapes):
                    area = g.face_area(tv.md.face_shapes[self.sel_face])
                    parts.append(f"Грань {self.sel_face + 1}: {area:.2f} мм²")
                else:
                    parts.append(f"Грань {self.sel_face + 1}")
            except Exception:
                parts.append(f"Грань {self.sel_face + 1}")
        elif b.is_mesh:
            parts.append("сетка STL")
        if self.tool_mode != "select":
            parts.append(f"режим: {MODE_TITLES.get(self.tool_mode, '')}")
        self.sel_label.setText("  ·  ".join(parts))

    def _select_tree_item(self, fid: str | None) -> None:
        with QSignalBlocker(self.tree):
            if fid is None:
                self.tree.clearSelection()
                return
            for i in range(self.tree.topLevelItemCount()):
                it = self.tree.topLevelItem(i)
                if it.data(0, Qt.UserRole) == fid:
                    self.tree.setCurrentItem(it)
                    break

    def _on_tree_selection(self) -> None:
        if self._syncing:
            return
        items = self.tree.selectedItems()
        fid = items[0].data(0, Qt.UserRole) if items else None
        if self.sketch_controller is not None and fid != self.sketch_feature_id:
            self._close_sketch_ui()
        f = self.doc.get_feature(fid)
        if f is not None and f.body_id and f.body_id in self.doc.bodies:
            self._apply_selection([f.body_id], primary=f.body_id, feature_id=fid, auto_props=True, sync_tree=False)
        else:
            self.selected_bodies = []
            self.sel_body = None
            self.sel_face = None
            self.sel_feature_id = fid
            self._sync_viewport_selection()
            self._refresh_props(auto_switch=bool(f is not None))
            self._sync_tool_panel_fields()
            self._recolor_tree()
            self._update_actions_state()
            self._update_sel_status()

    def _on_tree_item_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        if column != 1:
            return
        body_id = item.data(1, Qt.UserRole)
        if not body_id:
            return
        b = self.doc.bodies.get(body_id)
        if b is None:
            return
        self.doc.set_body_visible(body_id, not b.visible)
        self._update_scene(fit=False)
        self._refresh_tree()
        self._update_actions_state()

    def _on_tree_item_double_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        fid = item.data(0, Qt.UserRole)
        f = self.doc.get_feature(fid)
        if f is None:
            return
        if f.type == "sketch":
            self.start_sketch(f)
        elif f.type in ("gear", "library"):
            self.sel_feature_id = fid
            self._refresh_props(auto_switch=True)

    def _on_tree_context_menu(self, pos: QPoint) -> None:
        item = self.tree.itemAt(pos)
        menu = QMenu(self)
        if item is not None:
            fid = item.data(0, Qt.UserRole)
            f = self.doc.get_feature(fid)
            if f is not None:
                if f.body_id and f.body_id in self.doc.bodies:
                    menu.addAction("Переместить", lambda: self._ctx_mode(fid, "move"))
                    menu.addAction("Повернуть", lambda: self._ctx_mode(fid, "rotate"))
                    menu.addAction("Масштаб…", lambda: self._ctx_mode(fid, "scale"))
                    menu.addAction("Зеркало…", lambda: self._ctx_mode(fid, "mirror"))
                    menu.addAction("Копировать", lambda: self._ctx_copy(fid))
                    menu.addSeparator()
                if f.type == "sketch":
                    menu.addAction("Редактировать эскиз", lambda: self.start_sketch(f))
                if f.type == "gear":
                    menu.addAction("Создать вал по отверстию", lambda: self.action_add_shaft_for(f))
                menu.addAction("Переименовать…", lambda: self._rename_feature(fid))
                if f.id in self.doc.suppressed:
                    menu.addAction("Включить", lambda: self._toggle_suppressed(fid))
                else:
                    menu.addAction("Подавить", lambda: self._toggle_suppressed(fid))
                menu.addSeparator()
                menu.addAction("Переместить вверх", lambda: self._move_feature(fid, -1))
                menu.addAction("Переместить вниз", lambda: self._move_feature(fid, +1))
                menu.addSeparator()
                menu.addAction("Удалить", lambda: self._delete_feature(fid))
        if menu.isEmpty():
            menu.addAction("Новый эскиз", lambda: self.start_sketch(None))
            menu.addAction("Шестерня…", self.action_gear)
            menu.addAction("Библиотека деталей…", self.action_library)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _ctx_mode(self, fid: str, mode: str) -> None:
        f = self.doc.get_feature(fid)
        if f is not None and f.body_id in self.doc.bodies:
            self._apply_selection([f.body_id], primary=f.body_id, auto_props=True)
            self.set_tool_mode(mode)

    def _ctx_copy(self, fid: str) -> None:
        f = self.doc.get_feature(fid)
        if f is not None and f.body_id in self.doc.bodies:
            self._apply_selection([f.body_id], primary=f.body_id, auto_props=True)
            self.action_copy()

    # ================================================================== перестроение и обновление
    def _refresh(self, select_bodies: list[str] | None = None, primary: str | None = None,
                 select_feature: str | None = None, face: int | None = None, fit: bool = False,
                 auto_props: bool = False) -> None:
        # проверка/установка выбора
        if select_bodies is not None:
            self.selected_bodies = [b for b in select_bodies if b in self.doc.bodies]
            self.sel_body = primary if primary in self.selected_bodies else (self.selected_bodies[-1] if self.selected_bodies else None)
            self.sel_face = face
            c = self.doc.creator_of(self.sel_body) if self.sel_body else None
            self.sel_feature_id = c.id if c is not None else None
        else:
            self.selected_bodies = [b for b in self.selected_bodies if b in self.doc.bodies]
            if select_feature is not None:
                self.sel_feature_id = select_feature
            if self.sel_body not in self.selected_bodies:
                self.sel_body = self.selected_bodies[-1] if self.selected_bodies else None
            f = self.doc.get_feature(self.sel_feature_id)
            if f is not None and f.body_id and f.body_id in self.doc.bodies and f.body_id not in self.selected_bodies:
                # выбрана фича без явного выбора тела (например после добавления)
                if select_bodies is None and self.sel_body is None:
                    self.selected_bodies = [f.body_id]
                    self.sel_body = f.body_id
            if self.sel_body is None and self.sel_feature_id is not None:
                f = self.doc.get_feature(self.sel_feature_id)
                if f is not None and f.body_id not in self.doc.bodies:
                    self.sel_body = None
        if self.sel_face is None:
            pass
        self._update_scene(fit=fit)
        self._refresh_tree()
        self._refresh_props(auto_switch=auto_props)
        self._sync_tool_panel_fields()
        self._update_title()
        self._update_actions_state()
        self._update_sel_status()

    def _after_geometry_change(self, auto_props: bool = True) -> None:
        """После изменения размещения/перестроения: сцена, дерево, свойства, панель инструмента."""
        self.sel_face = None
        self._update_scene(fit=False)
        self._refresh_tree()
        self._refresh_props(auto_switch=auto_props)
        self._sync_tool_panel_fields()
        self._update_title()
        self._update_actions_state()
        self._update_sel_status()

    def _update_title(self) -> None:
        name = Path(self.doc.path).stem if self.doc.path else "Без имени"
        star = " *" if self.doc.modified else ""
        self.setWindowTitle(f"{name}{star} — {APP_NAME}")

    def _update_actions_state(self) -> None:
        self.act_undo.setEnabled(bool(self._undo))
        self.act_redo.setEnabled(bool(self._redo))
        has_sel = bool(self.selected_bodies) or self.sel_feature_id is not None
        self.act_delete.setEnabled(has_sel and self.sketch_controller is None)
        self.act_copy.setEnabled(bool(self.selected_bodies) and self.sketch_controller is None)
        for a in (self.act_fit_sel,):
            a.setEnabled(bool(self.selected_bodies))
        has_solid = any(b.shape is not None for b in self.doc.bodies.values())
        has_any = bool(self.doc.bodies)
        for a in (self.act_export_step, self.act_export_brep):
            a.setEnabled(has_solid)
        self.act_export_stl.setEnabled(has_any)

    # ------------------------------------------------------------------ дерево
    def _refresh_tree(self) -> None:
        pal = theme.palette(self.settings.get("theme", "dark"))
        with QSignalBlocker(self.tree):
            self.tree.clear()
            for f in self.doc.features:
                info = ""
                try:
                    if f.handler.tree_info is not None:
                        info = f.handler.tree_info(f) or ""
                except Exception:
                    info = ""
                icon = ICONS.get(f.type, "•")
                text = f"{icon}  {f.name}"
                if info:
                    text += f" — {info}"
                creator = f"body:{f.id}"
                if creator in self.doc.bodies and not feat.placement_is_identity(f.placement):
                    badge = feat.placement_badge(f.placement)
                    if badge:
                        text += f"  ⟐ {badge}"
                item = QTreeWidgetItem([text, ""])
                item.setData(0, Qt.UserRole, f.id)
                item.setToolTip(0, self._feature_tooltip(f))
                color = QColor(pal["text"])
                if f.id in self.doc.suppressed:
                    item.setText(0, f"{icon}  {f.name}  (подавлено)")
                    color = QColor(pal["muted"])
                elif f.error:
                    item.setText(0, "⚠  " + text)
                    color = QColor(pal["danger"])
                elif f.warnings:
                    item.setText(0, "!  " + text)
                    color = QColor(pal["warn"])
                item.setForeground(0, QBrush(color))
                if creator in self.doc.bodies:
                    b = self.doc.bodies[creator]
                    item.setText(1, "●" if b.visible else "○")
                    item.setData(1, Qt.UserRole, creator)
                    item.setToolTip(1, "Показать/скрыть тело" if b.visible else "Тело скрыто — нажмите, чтобы показать")
                item.setTextAlignment(1, Qt.AlignCenter)
                item.setForeground(1, QBrush(QColor(pal["muted"])))
                self.tree.addTopLevelItem(item)
                if f.id == self.sel_feature_id:
                    self.tree.setCurrentItem(item)
        self._recolor_tree()

    def _recolor_tree(self) -> None:
        """Цвет текста строк дерева: семантика ошибок/предупреждений, но у выбранной строки — контрастный цвет темы."""
        pal = theme.palette(self.settings.get("theme", "dark"))
        cur = self.tree.currentItem()
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            fid = it.data(0, Qt.UserRole)
            f = self.doc.get_feature(fid)
            if f is None:
                continue
            if it is cur or it.isSelected():
                color = pal["sel_text"]
            elif f.id in self.doc.suppressed:
                color = pal["muted"]
            elif f.error:
                color = pal["danger"]
            elif f.warnings:
                color = pal["warn"]
            else:
                color = pal["text"]
            it.setForeground(0, QBrush(QColor(color)))

    def _feature_tooltip(self, f: Feature) -> str:
        lines = [f"{f.title}: {f.name}"]
        info = ""
        try:
            if f.handler.tree_info is not None:
                info = f.handler.tree_info(f) or ""
        except Exception:
            info = ""
        if info:
            lines.append(info)
        if f.id in self.doc.suppressed:
            lines.append("Фича подавлена (не участвует в построении)")
        if f.error:
            lines.append(f"Ошибка: {f.error}")
        for w in f.warnings:
            lines.append(f"Предупреждение: {w}")
        if f"body:{f.id}" in self.doc.bodies and not feat.placement_is_identity(f.placement):
            lines.append(f"Размещение: {feat.placement_badge(f.placement)}")
        if f.type == "sketch" and f.params.get("entities"):
            n = len(f.params["entities"])
            lines.append(f"Объектов в эскизе: {n}. Двойной клик — редактировать")
        return "\n".join(lines)

    def _rename_feature(self, fid: str) -> None:
        f = self.doc.get_feature(fid)
        if f is None:
            return
        text, ok = QInputDialog.getText(self, "Переименовать", "Новое имя фичи:", text=f.name)
        if ok and text.strip():
            self.push_undo()
            self.doc.rename_feature(fid, text.strip())
            self._update_scene()
            self._refresh_tree()
            self._update_title()

    def _toggle_suppressed(self, fid: str) -> None:
        self.push_undo()
        self.doc.toggle_suppressed(fid)
        self.doc.rebuild()
        self._refresh()

    def _move_feature(self, fid: str, delta: int) -> None:
        i = self.doc.index_of(fid)
        j = i + delta
        if i < 0 or j < 0 or j >= len(self.doc.features):
            return
        self.push_undo()
        fs = self.doc.features
        fs[i], fs[j] = fs[j], fs[i]
        self.doc.modified = True
        self.doc.rebuild()
        self._refresh(select_feature=fid, auto_props=True)

    def _delete_feature(self, fid: str) -> None:
        if fid is None:
            return
        if self.sketch_controller is not None:
            if fid == self.sketch_feature_id:
                self.cancel_sketch()
                return
            self.cancel_sketch()
        if self.doc.get_feature(fid) is None:
            return
        self.push_undo()
        self.doc.remove_feature(fid)
        self.selected_bodies = [b for b in self.selected_bodies if b in self.doc.bodies]
        if not self.selected_bodies:
            self.sel_body = None
            self.sel_face = None
            self.sel_feature_id = None
        self._refresh()

    def delete_selected_feature(self) -> None:
        if self.sketch_controller is not None:
            self.cancel_sketch()
            return
        fid = self.sel_feature_id
        if fid is None and self.sel_body:
            c = self.doc.creator_of(self.sel_body)
            fid = c.id if c is not None else None
        if fid is not None:
            self._delete_feature(fid)

    # ================================================================== свойства (левая панель)
    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            else:
                child = item.layout()
                if child is not None:
                    self._clear_layout(child)
                elif item.spacerItem() is not None:
                    pass

    def _info_html(self, rows: list[tuple[str, str]]) -> str:
        pal = theme.palette(self.settings.get("theme", "dark"))
        trs = "".join(
            f"<tr><td style='padding:1px 14px 1px 0; color:{pal['muted']}'>{k}</td>"
            f"<td style='padding:1px 0'><b>{v}</b></td></tr>"
            for k, v in rows
        )
        return f"<table cellspacing='0' cellpadding='0'>{trs}</table>"

    def _refresh_props(self, auto_switch: bool = False) -> None:
        if auto_switch:
            self._show_left_tab(1)
        pal = theme.palette(self.settings.get("theme", "dark"))
        self._clear_layout(self.props_layout)
        self._props_form = None
        self._props_feature_id = None
        self._info_label = None
        self._err_label = None
        self._warn_label = None
        self._err_wrap = None
        self._warn_wrap = None
        f = self.doc.get_feature(self.sel_feature_id)

        if f is None:
            head = QLabel("Документ")
            head.setStyleSheet("font-size: 12pt; font-weight: 800; padding: 10px 12px 0 12px;")
            self.props_layout.addWidget(head)
            sub = QLabel("Фича не выбрана. Выберите тело или элемент дерева — здесь появятся его параметры.")
            sub.setObjectName("Muted")
            sub.setWordWrap(True)
            sub.setContentsMargins(12, 0, 12, 6)
            self.props_layout.addWidget(sub)
            solid_bodies = [b for b in self.doc.bodies.values() if b.shape is not None]
            try:
                vol = sum(g.volume(b.shape) for b in solid_bodies)
            except Exception:
                vol = 0.0
            dens = float(self.settings.get("density", 7850.0))
            rows = [
                ("Единицы измерения", "миллиметры (мм)"),
                ("Тел в документе", f"{len(self.doc.bodies)} (B-Rep: {len(solid_bodies)})"),
                ("Фич в дереве", str(len(self.doc.features))),
                ("Суммарный объём", f"{vol:,.1f} мм³".replace(",", " ")),
                ("Суммарная масса", f"{vol * 1e-9 * dens:.4f} кг при {dens:g} кг/м³"),
            ]
            lbl = QLabel(self._info_html(rows))
            lbl.setTextFormat(Qt.RichText)
            lbl.setWordWrap(True)
            lbl.setContentsMargins(12, 4, 12, 8)
            self.props_layout.addWidget(lbl)
            tips = QLabel(
                "<b>Подсказки</b><br>"
                "• <b>Эскиз</b> → замкнутый контур → «Готово»: выдавливание добавится автоматически.<br>"
                "• <b>Шестерня…</b> — генератор цилиндрических шестерён с круглым или плюсовым отверстием.<br>"
                "• <b>M / R</b> — перемещение и поворот выбранного тела манипулятором; точные значения — в панели справа.<br>"
                "• Рамка ЛКМ по пустому месту выделяет несколько тел (слева-направо — целиком, справа-налево — пересекающие).<br>"
                "• <b>Ctrl+D</b> — копия тела; <b>X/Y/Z-зеркало</b> — в режиме «Зеркало» (G).<br>"
                "• Камера: СКМ — вращение, Shift+СКМ — панорама, колесо — зум к курсору, F — уместить всё."
            )
            tips.setWordWrap(True)
            tips.setObjectName("Muted")
            tips.setContentsMargins(12, 8, 12, 8)
            self.props_layout.addWidget(tips)
            self.props_layout.addStretch(1)
            return

        h = f.handler
        head = QLabel(h.title)
        head.setStyleSheet("font-size: 12pt; font-weight: 800; padding: 10px 12px 0 12px;")
        self.props_layout.addWidget(head)
        name = QLabel(f.name + (f"  ·  {self.doc.index_of(f.id) + 1}-й шаг" if self.doc.features else ""))
        name.setObjectName("Muted")
        name.setContentsMargins(12, 0, 12, 2)
        name.setWordWrap(True)
        self.props_layout.addWidget(name)

        err = QLabel()
        err.setObjectName("ErrorBanner")
        err.setWordWrap(True)
        err_wrap = QWidget()
        ew = QVBoxLayout(err_wrap)
        ew.setContentsMargins(10, 2, 10, 2)
        ew.addWidget(err)
        err_wrap.setVisible(False)
        self.props_layout.addWidget(err_wrap)
        self._err_label = err
        self._err_wrap = err_wrap

        warn = QLabel()
        warn.setObjectName("WarnBanner")
        warn.setWordWrap(True)
        warn_wrap = QWidget()
        ww = QVBoxLayout(warn_wrap)
        ww.setContentsMargins(10, 2, 10, 2)
        ww.addWidget(warn)
        warn_wrap.setVisible(False)
        self.props_layout.addWidget(warn_wrap)
        self._warn_label = warn
        self._warn_wrap = warn_wrap

        if h.supports_mode:
            mrow = QWidget()
            ml = QFormLayout(mrow)
            ml.setContentsMargins(10, 4, 10, 0)
            ml.setHorizontalSpacing(10)
            mode_combo = QComboBox()
            for code, label in MODES:
                mode_combo.addItem(label, code)
            idx = mode_combo.findData(f.mode)
            if idx >= 0:
                mode_combo.setCurrentIndex(idx)
            mode_combo.currentIndexChanged.connect(lambda _i, c=mode_combo, fid=f.id: self._on_mode_changed(fid, c.currentData()))
            ml.addRow("Режим", mode_combo)
            self.props_layout.addWidget(mrow)
            self._mode_combo = mode_combo
        else:
            self._mode_combo = None

        fields = h.get_fields(self.doc, f)
        form = FormWidget(fields, dict(f.params))
        form.changed.connect(lambda k, v, fid=f.id: self._on_prop_changed(fid, k, v))
        self._apply_visibility(form, f, dict(f.params))
        self.props_layout.addWidget(form)
        self._props_form = form
        self._props_feature_id = f.id

        self._info_label = QLabel()
        self._info_label.setTextFormat(Qt.RichText)
        self._info_label.setWordWrap(True)
        self._info_label.setContentsMargins(12, 4, 12, 4)
        self._info_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.props_layout.addWidget(self._info_label)

        acts: list[tuple[str, Any, bool]] = []
        if f.type == "sketch":
            acts.append(("Редактировать эскиз", lambda: self.start_sketch(f), False))
        if f.type == "gear":
            acts.append(("Создать вал по отверстию", lambda: self.action_add_shaft_for(f), True))
        if f.type == "import_stl":
            note = QLabel("Сеточное тело STL: доступно для отображения, измерений (приблизительно) и экспорта STL. "
                          "Булевы операции и точные измерения требуют тел B-Rep.")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            note.setContentsMargins(12, 2, 12, 2)
            self.props_layout.addWidget(note)
        if acts:
            wrap = QWidget()
            bl = QVBoxLayout(wrap)
            bl.setContentsMargins(10, 2, 10, 2)
            bl.setSpacing(4)
            for label, slot, primary in acts:
                b = QPushButton(label)
                if primary:
                    b.setObjectName("Primary")
                b.clicked.connect(slot)
                bl.addWidget(b)
            self.props_layout.addWidget(wrap)

        del_wrap = QWidget()
        dl = QVBoxLayout(del_wrap)
        dl.setContentsMargins(10, 6, 10, 2)
        del_btn = QPushButton("Удалить фичу")
        del_btn.clicked.connect(self.delete_selected_feature)
        dl.addWidget(del_btn)
        self.props_layout.addWidget(del_wrap)
        self.props_layout.addStretch(1)
        self._update_props_dynamic(f)

    def _show_left_tab(self, index: int) -> None:
        idx = max(0, min(1, int(index)))
        if self.side_tabs.currentIndex() != idx:
            with QSignalBlocker(self.side_tabs):
                self.side_tabs.setCurrentIndex(idx)
        if self.side_stack.currentIndex() != idx:
            self.side_stack.setCurrentIndex(idx)

    def _apply_visibility(self, form: FormWidget, f: Feature, values: dict[str, Any]) -> None:
        if f.type == "gear":
            form.set_visible_keys(gear_visible_keys(values))
        else:
            form.set_visible_keys(None)

    def _update_props_dynamic(self, f: Feature) -> None:
        if self._err_label is not None:
            if f.error:
                self._err_label.setText(f"Ошибка построения: {f.error}")
                self._err_wrap.setVisible(True)
            else:
                self._err_wrap.setVisible(False)
        if self._warn_label is not None:
            if f.warnings:
                self._warn_label.setText("\n".join("• " + w for w in f.warnings))
                self._warn_wrap.setVisible(True)
            else:
                self._warn_wrap.setVisible(False)
        if self._info_label is not None:
            rows = [(k, v) for k, v in f.info_rows if k not in ("Ошибка", "Предупреждение")]
            if f"body:{f.id}" in self.doc.bodies and not feat.placement_is_identity(f.placement):
                rows.append(("Размещение", feat.placement_badge(f.placement)))
            if rows:
                self._info_label.setText(self._info_html(rows))
            else:
                self._info_label.setText("")
        if self._props_form is not None and f.type == "gear":
            self._apply_visibility(self._props_form, f, self._props_form.values())

    def _on_mode_changed(self, fid: str, mode: str) -> None:
        if self._syncing:
            return
        f = self.doc.get_feature(fid)
        if f is None or f.mode == mode:
            return
        self.push_undo()
        f.mode = mode
        self.doc.modified = True
        self.doc.rebuild()
        self._refresh(auto_props=True)

    def _on_prop_changed(self, fid: str, key: str, value: Any) -> None:
        f = self.doc.get_feature(fid)
        if f is None:
            return
        self.push_undo()
        if f.type == "library" and key == "part":
            part = LIBRARY.get(value)
            if part is None:
                return
            newp: dict[str, Any] = {"part": value, "part_title": part.title}
            for pf in part.fields:
                newp["v_" + pf["key"]] = pf["default"]
            self.doc.update_params(fid, newp)
            self._refresh(select_feature=fid, auto_props=True)
            return
        old_fields = [fd["key"] for fd in f.handler.get_fields(self.doc, f)]
        self.doc.update_params(fid, {key: value})
        new_fields = [fd["key"] for fd in f.handler.get_fields(self.doc, f)]
        self.sel_face = None
        self._update_scene(fit=False)
        self._refresh_tree()
        self._sync_tool_panel_fields()
        self._update_title()
        self._update_actions_state()
        self._update_sel_status()
        if new_fields != old_fields:
            self._refresh_props(auto_switch=False)
        else:
            self._update_props_dynamic(f)

    # ================================================================== режимы инструментов
    def set_tool_mode(self, mode: str) -> None:
        mode = mode if mode in ("select", "move", "rotate", "scale", "mirror") else "select"
        if self.sketch_controller is not None:
            if mode != "select":
                self.cancel_sketch()
            else:
                self._close_sketch_ui()
        self.tool_mode = mode
        self.viewport.set_tool_mode(mode)
        self._syncing = True
        try:
            for m, a in self.mode_actions.items():
                a.setChecked(m == mode)
        finally:
            self._syncing = False
        self._update_tools_ui()
        self._sync_tool_panel_fields()
        self._update_actions_state()
        self._update_sel_status()
        if mode != "select":
            if not self.selected_bodies:
                self.hint_label.setText(f"{MODE_TITLES.get(mode, '')}: выберите тело в окне модели или в дереве.")
            else:
                self.hint_label.setText(MODE_PROMPTS.get(mode, ""))
            try:
                self.viewport.iren.setFocus()
            except Exception:
                pass
        else:
            self.hint_label.setText("")

    def _update_tools_ui(self) -> None:
        if self.sketch_controller is not None:
            self.tool_panel.setVisible(True)
            self._build_tool_panel_sketch()
            self.prompt_bar.setText("✎ Эскиз: ЛКМ — точки на плоскости · ПКМ — сброс цепочки · привязка и координаты — в панели справа · «Готово» — завершить")
            self.prompt_bar.setVisible(True)
            return
        if self.tool_mode != "select":
            self.tool_panel.setVisible(True)
            self._build_tool_panel_mode(self.tool_mode)
            self.prompt_bar.setText(MODE_PROMPTS.get(self.tool_mode, ""))
            self.prompt_bar.setVisible(True)
            return
        self.tool_panel.setVisible(False)
        self.prompt_bar.setVisible(False)
        self._tp_fields = {}
        self._tp_mode = None

    # ------------------------------------------------------------------ правая панель: режимы
    def _tp_clear(self) -> None:
        self._clear_layout(self.tp_layout)
        self._tp_fields = {}

    @staticmethod
    def _section_title(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("SectionTitle")
        return lbl

    def _spin(self, key: str, minimum: float, maximum: float, decimals: int, step: float, suffix: str) -> QDoubleSpinBox:
        sp = QDoubleSpinBox()
        sp.setDecimals(decimals)
        sp.setRange(minimum, maximum)
        sp.setSingleStep(step)
        sp.setSuffix(suffix)
        sp.setKeyboardTracking(False)
        sp.valueChanged.connect(lambda v, k=key: self._on_tool_field_changed(k, float(v)))
        self._tp_fields[key] = sp
        return sp

    def _build_tool_panel_mode(self, mode: str) -> None:
        self._tp_clear()
        self._tp_mode = mode
        self.tp_title.setText(MODE_TITLES.get(mode, ""))
        lay = self.tp_layout
        if mode == "move":
            self.tp_sub.setText("Тяните стрелки X / Y / Z на манипуляторе в окне. Здесь — точные смещения выбранного тела относительно исходного положения, мм (0.001 мм).")
            lay.addWidget(self._section_title("ПОЛОЖЕНИЕ (СМЕЩЕНИЕ), ММ"))
            form = QFormLayout()
            form.setHorizontalSpacing(10)
            form.setVerticalSpacing(6)
            form.addRow("ΔX:", self._spin("dx", -1e6, 1e6, 3, 1.0, " мм"))
            form.addRow("ΔY:", self._spin("dy", -1e6, 1e6, 3, 1.0, " мм"))
            form.addRow("ΔZ:", self._spin("dz", -1e6, 1e6, 3, 1.0, " мм"))
            lay.addLayout(form)
            lay.addWidget(self._section_title("ПРИВЯЗКА МАНИПУЛЯТОРА"))
            sf = QFormLayout()
            sf.setHorizontalSpacing(10)
            snap = QDoubleSpinBox()
            snap.setDecimals(2)
            snap.setRange(0.01, 100.0)
            snap.setSingleStep(0.5)
            snap.setValue(float(self.viewport.gizmo_snap_step or 1.0))
            snap.setSuffix(" мм")
            snap.setToolTip("Шаг привязки при перетаскивании стрелок; Alt — отключить привязку на время перетаскивания")
            snap.valueChanged.connect(self._on_snap_step_changed)
            self._tp_snap = snap
            sf.addRow("Шаг:", snap)
            lay.addLayout(sf)
            note = QLabel("Alt при перетаскивании — свободное движение без привязки. Несколько тел двигаются вместе.")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            lay.addWidget(note)
            btn = QPushButton("Сбросить перемещение")
            btn.clicked.connect(lambda: self._reset_placement_fields(["dx", "dy", "dz"]))
            lay.addWidget(btn)
            lay.addStretch(1)
            self._sync_tool_panel_fields()
        elif mode == "rotate":
            self.tp_sub.setText("Тяните цветные дуги вокруг осей X / Y / Z. Здесь — точные углы ориентации тела, ° (0.01°), поворот вокруг центра тела.")
            lay.addWidget(self._section_title("УГЛЫ ПОВОРОТА, ГРАДУСЫ"))
            form = QFormLayout()
            form.setHorizontalSpacing(10)
            form.setVerticalSpacing(6)
            form.addRow("Вокруг X:", self._spin("rx", -360.0, 360.0, 2, 5.0, " °"))
            form.addRow("Вокруг Y:", self._spin("ry", -360.0, 360.0, 2, 5.0, " °"))
            form.addRow("Вокруг Z:", self._spin("rz", -360.0, 360.0, 2, 5.0, " °"))
            lay.addLayout(form)
            note = QLabel("Порядок поворота: сначала X, затем Y, затем Z. Alt при перетаскивании — без привязки (шаг 5°).")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            lay.addWidget(note)
            btn = QPushButton("Сбросить поворот")
            btn.clicked.connect(lambda: self._reset_placement_fields(["rx", "ry", "rz"]))
            lay.addWidget(btn)
            lay.addStretch(1)
            self._sync_tool_panel_fields()
        elif mode == "scale":
            self.tp_sub.setText("Коэффициент масштабирования выбранного тела. Масштаб применяется вокруг центра тела; исходные размеры в свойствах детали не меняются.")
            lay.addWidget(self._section_title("МАСШТАБ"))
            form = QFormLayout()
            form.setHorizontalSpacing(10)
            form.setVerticalSpacing(6)
            form.addRow("Коэффициент k:", self._spin("scale", 0.01, 100.0, 3, 0.05, " ×"))
            lay.addLayout(form)
            note = QLabel("Например, k = 2.0 — тело в два раза больше, k = 0.5 — в два раза меньше. "
                          "Для сеточных STL-тел доступно. Размеры в свойствах шестерни/детали остаются прежними — это размещение.")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            lay.addWidget(note)
            btn = QPushButton("Сбросить масштаб (k = 1.0)")
            btn.clicked.connect(lambda: self._reset_placement_fields(["scale"]))
            lay.addWidget(btn)
            lay.addStretch(1)
            self._sync_tool_panel_fields()
        elif mode == "mirror":
            self.tp_sub.setText("Зеркальное отражение выбранных тел относительно координатной плоскости в локальных координатах тела. "
                                "Спираль/несимметричные детали (уголок, кронштейн, шестерня с пазом) зеркалятся корректно.")
            lay.addWidget(self._section_title("ПЛОСКОСТЬ ЗЕРКАЛА"))
            self._tp_m_axis = QComboBox()
            self._tp_m_axis.addItem("Плоскость YZ (ось X)", "X")
            self._tp_m_axis.addItem("Плоскость XZ (ось Y)", "Y")
            self._tp_m_axis.addItem("Плоскость XY (ось Z)", "Z")
            lay.addWidget(self._tp_m_axis)
            lay.addWidget(self._section_title("РЕЖИМ"))
            self._tp_m_copy = QRadioButton("Копия — исходное тело остаётся")
            self._tp_m_copy.setChecked(True)
            self._tp_m_replace = QRadioButton("Заменить — отразить само тело")
            lay.addWidget(self._tp_m_copy)
            lay.addWidget(self._tp_m_replace)
            note = QLabel("В режиме «Заменить» повторное отражение по той же оси возвращает тело обратно. "
                          "Копия создаётся с тем же положением относительно плоскости; сдвиньте её инструментом «Переместить» (M).")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            lay.addWidget(note)
            btn = QPushButton("Отразить")
            btn.setObjectName("Primary")
            btn.clicked.connect(self._apply_mirror)
            lay.addWidget(btn)
            lay.addStretch(1)
        else:
            lay.addStretch(1)

    def _build_tool_panel_sketch(self) -> None:
        self._tp_clear()
        self._tp_mode = "sketch"
        self.tp_title.setText("Эскиз")
        self.tp_sub.setText("Замкнутый контур обязателен (прямоугольник, окружность, многоугольник или замкнутая цепочка отрезков). "
                            "Точные координаты вводятся в мм с шагом 0.001 мм.")
        lay = self.tp_layout
        lay.addWidget(self._section_title("ПРИВЯЗКА К СЕТКЕ"))
        self.sk_snap = QCheckBox("Привязка к сетке")
        self.sk_snap.setChecked(True)
        self.sk_snap.setToolTip("Привязка к сетке; удерживайте Alt, чтобы отключить на один клик")
        lay.addWidget(self.sk_snap)
        alt_note = QLabel("Alt при клике — отключить привязку на один клик.")
        alt_note.setObjectName("Muted")
        alt_note.setWordWrap(True)
        lay.addWidget(alt_note)
        row = QHBoxLayout()
        row.addWidget(QLabel("Шаг сетки:"))
        self.sk_snap_step = QComboBox()
        for v in (0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0):
            self.sk_snap_step.addItem(f"{v:g} мм", v)
        self.sk_snap_step.setToolTip("Шаг сетки и привязки (мм)")
        row.addWidget(self.sk_snap_step, 1)
        lay.addLayout(row)
        lay.addWidget(self._section_title("ТОЧНЫЕ КООРДИНАТЫ ТОЧКИ, ММ"))
        form = QFormLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(6)
        self.sk_x = QDoubleSpinBox()
        self.sk_x.setDecimals(3)
        self.sk_x.setRange(-100000.0, 100000.0)
        self.sk_x.setSingleStep(1.0)
        self.sk_x.setSuffix(" мм")
        self.sk_y = QDoubleSpinBox()
        self.sk_y.setDecimals(3)
        self.sk_y.setRange(-100000.0, 100000.0)
        self.sk_y.setSingleStep(1.0)
        self.sk_y.setSuffix(" мм")
        form.addRow("X:", self.sk_x)
        form.addRow("Y:", self.sk_y)
        lay.addLayout(form)
        self.sk_add_pt = QPushButton("Добавить точку")
        self.sk_add_pt.setObjectName("Primary")
        self.sk_add_pt.setToolTip("Равносильно клику ЛКМ в точке (X, Y) на плоскости эскиза")
        self.sk_add_pt.clicked.connect(self._on_sketch_add_point)
        lay.addWidget(self.sk_add_pt)
        lay.addWidget(self._section_title("РЕДАКТИРОВАНИЕ"))
        row2 = QHBoxLayout()
        self.sk_undo_btn = QPushButton("Удалить последний")
        self.sk_undo_btn.clicked.connect(lambda: self.sketch_controller and self.sketch_controller.undo_last())
        self.sk_clear_btn = QPushButton("Очистить")
        self.sk_clear_btn.clicked.connect(lambda: self.sketch_controller and self.sketch_controller.clear())
        row2.addWidget(self.sk_undo_btn)
        row2.addWidget(self.sk_clear_btn)
        lay.addLayout(row2)
        note = QLabel("ПКМ на эскизе — завершить цепочку отрезков / сбросить инструмент. Esc — отмена эскиза.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        if self.sketch_controller is not None:
            self._sketch_syncing = True
            try:
                idx = self.sk_snap_step.findData(float(self.sketch_controller.snap_step))
                if idx >= 0:
                    self.sk_snap_step.setCurrentIndex(idx)
                self.sk_snap.setChecked(self.sketch_controller.snap_on)
            finally:
                self._sketch_syncing = False
            self.sk_snap.toggled.connect(self._on_sketch_snap_changed)
            self.sk_snap_step.currentIndexChanged.connect(self._on_sketch_snap_changed)

    def _sync_tool_panel_fields(self) -> None:
        if not self.tool_panel.isVisible() or self._tp_mode in (None, "sketch", "mirror"):
            return
        mode = self._tp_mode
        creators = [self.doc.creator_of(b) for b in self.selected_bodies]
        creators = [c for c in creators if c is not None]
        has = bool(creators)
        primary = self.doc.creator_of(self.sel_body) if self.sel_body else None
        pl = feat.normalize_placement(primary.placement) if primary is not None else feat.default_placement()
        for key, sp in self._tp_fields.items():
            with QSignalBlocker(sp):
                sp.setValue(float(pl.get(key, 1.0 if key == "scale" else 0.0)))
            sp.setEnabled(has)
        keys = {"move": ("dx", "dy", "dz"), "rotate": ("rx", "ry", "rz"), "scale": ("scale",)}.get(mode, ())
        if has and primary is not None:
            n = len(self.selected_bodies)
            extra = f" · выбрано тел: {n}" if n > 1 else ""
            self.tp_sub.setToolTip(f"Выбранное тело: {self.doc.bodies[self.sel_body].name}{extra}")
            self.tp_title.setText(MODE_TITLES.get(mode, "") + (f"  ({n})" if n > 1 else ""))
        else:
            self.tp_title.setText(MODE_TITLES.get(mode, ""))
            self.tp_sub.setToolTip("")
        if mode == "move" and hasattr(self, "_tp_snap"):
            with QSignalBlocker(self._tp_snap):
                self._tp_snap.setValue(float(self.viewport.gizmo_snap_step or 1.0))

    def _on_snap_step_changed(self, value: float) -> None:
        self.viewport.gizmo_snap_step = float(value)
        self.snap_label.setText(f"Привязка: {value:g} мм")

    def _on_tool_field_changed(self, key: str, value: float) -> None:
        if self._syncing or not self.selected_bodies:
            return
        if self._tp_mode in ("move", "rotate", "scale"):
            self._apply_placement_changes({key: float(value)})

    def _reset_placement_fields(self, keys: list[str]) -> None:
        if not self.selected_bodies:
            return
        changes = {k: (1.0 if k == "scale" else 0.0) for k in keys}
        self._apply_placement_changes(changes)

    def _apply_placement_changes(self, changes: dict[str, Any]) -> None:
        if not self.selected_bodies:
            return
        primary = self.doc.creator_of(self.sel_body)
        if primary is None:
            return
        self.push_undo()
        pl_p = feat.normalize_placement(primary.placement)
        multi = len(self.selected_bodies) > 1
        for bid in self.selected_bodies:
            c = self.doc.creator_of(bid)
            if c is None:
                continue
            pl = feat.normalize_placement(c.placement)
            for k, v in changes.items():
                if not multi:
                    pl[k] = v
                elif k == "scale":
                    old = float(pl_p.get("scale", 1.0))
                    if old > 1e-9:
                        pl["scale"] = float(pl.get("scale", 1.0)) * (float(v) / old)
                else:
                    pl[k] = float(pl.get(k, 0.0)) + (float(v) - float(pl_p.get(k, 0.0)))
            c.placement = feat.normalize_placement(pl)
        self.doc.modified = True
        self.doc.rebuild()
        self._after_geometry_change(auto_props=False)

    # ------------------------------------------------------------------ перетаскивание манипулятора
    def _on_gizmo_drag_started(self, axis: str) -> None:
        self._drag_axis = axis
        primary = self.doc.creator_of(self.sel_body)
        self._drag_start_pl = feat.normalize_placement(primary.placement) if primary is not None else None
        self._push_undo_pending = self.doc.snapshot()

    def _on_gizmo_drag(self, axis: str, value: float) -> None:
        if self._drag_start_pl is None or not self.selected_bodies:
            return
        if self.tool_mode == "move":
            vec = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}.get(axis, (1.0, 0.0, 0.0))
            M = np.eye(4)
            M[0, 3], M[1, 3], M[2, 3] = vec[0] * value, vec[1] * value, vec[2] * value
            self.viewport.set_preview_matrix(self.selected_bodies, M)
            key = {"X": "dx", "Y": "dy", "Z": "dz"}.get(axis, "dx")
            if key in self._tp_fields:
                with QSignalBlocker(self._tp_fields[key]):
                    self._tp_fields[key].setValue(float(self._drag_start_pl.get(key, 0.0)) + value)
            self.hint_label.setText(f"Перемещение по {axis}: {value:+.3f} мм")
        elif self.tool_mode == "rotate":
            b = self.doc.bodies.get(self.sel_body or "")
            pivot = b.pivot if b is not None else (0.0, 0.0, 0.0)
            M = g.rotation_about_axis(pivot, axis, value)
            self.viewport.set_preview_matrix(self.selected_bodies, M)
            start = self._drag_start_pl
            R_axis = g.rotation_matrix_xyz(
                value if axis == "X" else 0.0, value if axis == "Y" else 0.0, value if axis == "Z" else 0.0)
            R_old = g.rotation_matrix_xyz(float(start.get("rx", 0.0)), float(start.get("ry", 0.0)), float(start.get("rz", 0.0)))
            rx, ry, rz = g.euler_xyz_from_matrix(R_axis @ R_old)
            for k, v in (("rx", rx), ("ry", ry), ("rz", rz)):
                if k in self._tp_fields:
                    with QSignalBlocker(self._tp_fields[k]):
                        self._tp_fields[k].setValue(v)
            self.hint_label.setText(f"Поворот вокруг {axis}: {value:+.2f}°")

    def _on_gizmo_drag_finished(self, axis: str, value: float) -> None:
        self.viewport.set_preview_matrix(self.selected_bodies, None)
        start = self._drag_start_pl
        self._drag_start_pl = None
        self._drag_axis = None
        if start is None or abs(value) < 1e-9 or not self.selected_bodies:
            self._sync_tool_panel_fields()
            self.hint_label.setText(MODE_PROMPTS.get(self.tool_mode, ""))
            return
        self.push_undo()
        if self.tool_mode == "move":
            key = {"X": "dx", "Y": "dy", "Z": "dz"}.get(axis, "dx")
            for bid in self.selected_bodies:
                c = self.doc.creator_of(bid)
                if c is None:
                    continue
                pl = feat.normalize_placement(c.placement)
                pl[key] = float(pl.get(key, 0.0)) + float(value)
                c.placement = feat.normalize_placement(pl)
        elif self.tool_mode == "rotate":
            b_prim = self.doc.bodies.get(self.sel_body or "")
            G = np.array(b_prim.pivot if b_prim is not None else (0.0, 0.0, 0.0), dtype=float)
            R_axis = g.rotation_matrix_xyz(
                value if axis == "X" else 0.0, value if axis == "Y" else 0.0, value if axis == "Z" else 0.0)
            for bid in self.selected_bodies:
                c = self.doc.creator_of(bid)
                b = self.doc.bodies.get(bid)
                if c is None or b is None:
                    continue
                pl = feat.normalize_placement(c.placement)
                R_old = g.rotation_matrix_xyz(float(pl["rx"]), float(pl["ry"]), float(pl["rz"]))
                R_new = R_axis @ R_old
                rx, ry, rz = g.euler_xyz_from_matrix(R_new)
                piv = np.array(b.pivot, dtype=float)
                d_old = np.array([float(pl["dx"]), float(pl["dy"]), float(pl["dz"])], dtype=float)
                d_new = R_axis @ (piv - G) + G - piv + d_old
                pl["rx"], pl["ry"], pl["rz"] = float(rx), float(ry), float(rz)
                pl["dx"], pl["dy"], pl["dz"] = float(d_new[0]), float(d_new[1]), float(d_new[2])
                c.placement = feat.normalize_placement(pl)
        self.doc.modified = True
        self.doc.rebuild()
        self._after_geometry_change(auto_props=False)
        self.hint_label.setText(MODE_PROMPTS.get(self.tool_mode, ""))

    # ------------------------------------------------------------------ копия, зеркало
    def action_copy(self) -> None:
        if self.sketch_controller is not None:
            self.cancel_sketch()
        if not self.selected_bodies:
            self.hint_label.setText("Копирование: сначала выберите одно или несколько тел.")
            return
        self.push_undo()
        new_ids: list[str] = []
        for bid in list(self.selected_bodies):
            c = self.doc.copy_body(bid, offset=(20.0, 0.0, 0.0))
            if c is not None and c.body_id:
                new_ids.append(c.body_id)
        self._apply_selection(new_ids, auto_props=True)
        self.hint_label.setText(f"Создано копий: {len(new_ids)} (смещение +20 мм по X). Включите «Переместить» (M) для точной доводки.")

    def _apply_mirror(self) -> None:
        if not self.selected_bodies:
            self.hint_label.setText("Зеркало: сначала выберите тело.")
            return
        axis = self._tp_m_axis.currentData() if hasattr(self, "_tp_m_axis") else "X"
        copy_mode = bool(self._tp_m_copy.isChecked()) if hasattr(self, "_tp_m_copy") else True
        self.push_undo()
        new_ids: list[str] = []
        if copy_mode:
            for bid in list(self.selected_bodies):
                c = self.doc.copy_body(bid, offset=(0.0, 0.0, 0.0), mirror_axis=axis)
                if c is not None and c.body_id:
                    new_ids.append(c.body_id)
            self._apply_selection(new_ids, auto_props=True)
            self.hint_label.setText(f"Созданы зеркальные копии: {len(new_ids)} (плоскость по оси {axis}).")
        else:
            for bid in list(self.selected_bodies):
                c = self.doc.creator_of(bid)
                if c is None:
                    continue
                pl = feat.normalize_placement(c.placement)
                pl["mirror"] = "" if pl.get("mirror") == axis else axis
                c.placement = feat.normalize_placement(pl)
            self.doc.modified = True
            self.doc.rebuild()
            self._after_geometry_change(auto_props=False)
            self.hint_label.setText(f"Зеркало по оси {axis} применено (повторное нажатие возвращает обратно).")

    # ================================================================== отмена / повтор
    def push_undo(self) -> None:
        self._undo.append(self.doc.snapshot())
        if len(self._undo) > 40:
            del self._undo[0]
        self._redo.clear()

    def undo(self) -> None:
        if not self._undo:
            return
        if self.sketch_controller is not None:
            self.cancel_sketch()
        self._redo.append(self.doc.snapshot())
        snap = self._undo.pop()
        self.doc.restore(snap)
        self._after_restore()

    def redo(self) -> None:
        if not self._redo:
            return
        if self.sketch_controller is not None:
            self.cancel_sketch()
        self._undo.append(self.doc.snapshot())
        snap = self._redo.pop()
        self.doc.restore(snap)
        self._after_restore()

    def _after_restore(self) -> None:
        self._refresh()
        self.hint_label.setText("Отменено / повторено")

    # ================================================================== файлы
    def _initial_dir(self) -> str:
        d = self.settings.get("last_dir")
        if d and os.path.isdir(d):
            return d
        return str(Path.home())

    def _dialog_dir(self) -> str:
        if self.doc.path:
            return str(Path(self.doc.path).parent)
        return self._last_dir

    def _remember_dir(self, path: str) -> None:
        try:
            self._last_dir = str(Path(path).parent)
            self.settings["last_dir"] = self._last_dir
            config.save_settings(self.settings)
        except Exception:
            pass

    def _default_name(self) -> str:
        return Path(self.doc.path).stem if self.doc.path else "model"

    def _confirm_discard(self) -> bool:
        if not self.doc.modified:
            return True
        box = QMessageBox(self)
        box.setWindowTitle("Q-3D")
        box.setIcon(QMessageBox.Question)
        box.setText("В проекте есть несохранённые изменения. Сохранить перед продолжением?")
        b_save = box.addButton("Сохранить", QMessageBox.AcceptRole)
        b_discard = box.addButton("Не сохранять", QMessageBox.DestructiveRole)
        box.addButton("Отмена", QMessageBox.RejectRole)
        box.setDefaultButton(b_save)
        box.exec()
        clicked = box.clickedButton()
        if clicked is b_save:
            return self.action_save()
        if clicked is b_discard:
            return True
        return False

    def action_new(self) -> None:
        if not self._confirm_discard():
            return
        if self.sketch_controller is not None:
            self._close_sketch_ui()
        self.doc = Document()
        self._undo.clear()
        self._redo.clear()
        self.selected_bodies = []
        self.sel_feature_id = None
        self.sel_body = None
        self.sel_face = None
        self.section = {"enabled": False, "axis": 0, "offset": 0.0, "invert": False}
        if self.tool_mode != "select":
            self.set_tool_mode("select")
        self._refresh(fit=True)
        self._show_left_tab(1)
        self.hint_label.setText("Создан новый проект. Единицы — миллиметры.")

    def _open_doc(self, path: str) -> bool:
        d = Document()
        try:
            d.load(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "Открытие проекта", f"Не удалось открыть проект:\n{path}\n\n{e}")
            return False
        if self.sketch_controller is not None:
            self._close_sketch_ui()
        self.doc = d
        self._undo.clear()
        self._redo.clear()
        self.selected_bodies = []
        self.sel_feature_id = None
        self.sel_body = None
        self.sel_face = None
        if self.tool_mode != "select":
            self.set_tool_mode("select")
        self._update_scene(fit=False)
        self._refresh(fit=False)
        if self.doc.camera:
            self.viewport.set_camera_state(self.doc.camera)
        else:
            self.viewport.fit_all(animate=False)
        config.add_recent(self.settings, path)
        self.hint_label.setText(f"Открыт проект: {path}")
        return True

    def action_open(self) -> None:
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Открыть проект", self._dialog_dir(),
                                              "Проекты Q-3D (*.q3d);;Все файлы (*.*)")
        if path:
            self._open_doc(path)

    def action_save(self) -> bool:
        if not self.doc.path:
            return self.action_save_as()
        return self._save_to(self.doc.path)

    def action_save_as(self) -> bool:
        default = self.doc.path or os.path.join(self._dialog_dir(), self._default_name() + ".q3d")
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить проект", default, "Проекты Q-3D (*.q3d)")
        if not path:
            return False
        if not path.lower().endswith(".q3d"):
            path += ".q3d"
        return self._save_to(path)

    def _save_to(self, path: str) -> bool:
        try:
            self.doc.camera = self.viewport.camera_state()
            self.doc.save(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "Сохранение", f"Не удалось сохранить проект:\n{path}\n\n{e}")
            return False
        config.add_recent(self.settings, path)
        self._remember_dir(path)
        self._update_title()
        self.hint_label.setText(f"Сохранено: {path}")
        return True

    def action_close_project(self) -> None:
        if self.sketch_controller is not None:
            self.cancel_sketch()
        if not self._confirm_discard():
            return
        self._to_start = True
        self.doc.modified = False
        self.close()
        self.app.return_to_start()

    def action_import_step(self) -> None:
        self._leave_sketch()
        path, _ = QFileDialog.getOpenFileName(self, "Импорт STEP", self._dialog_dir(),
                                              "STEP (*.step *.stp);;Все файлы (*.*)")
        if path:
            self.import_path(path)

    def action_import_stl(self) -> None:
        self._leave_sketch()
        path, _ = QFileDialog.getOpenFileName(self, "Импорт STL", self._dialog_dir(), "STL (*.stl);;Все файлы (*.*)")
        if path:
            self.import_path(path)

    def import_path(self, path: str) -> None:
        ext = Path(path).suffix.lower()
        self._remember_dir(path)
        if ext in (".step", ".stp"):
            try:
                shapes = g.import_step(path)
            except Exception as e:  # noqa: BLE001
                QMessageBox.warning(self, "Импорт STEP", f"Не удалось импортировать STEP:\n{e}")
                return
            was_empty = len(self.doc.bodies) == 0
            self.push_undo()
            last = None
            count = 0
            for sh in shapes:
                parts = g.solids(sh) or [sh]
                for part in parts:
                    last = self.doc.add_import_step(part, path, rebuild=False)
                    count += 1
            self.doc.rebuild()
            self._apply_selection([last.body_id] if last is not None and last.body_id else [], auto_props=True)
            self._refresh(fit=was_empty, auto_props=True)
            if count and last is not None and last.body_id:
                self._apply_selection([last.body_id], primary=last.body_id, auto_props=True)
            self.hint_label.setText(f"Импортировано тел из STEP: {count}")
        elif ext == ".stl":
            try:
                pts, tris = g.import_stl(path)
            except Exception as e:  # noqa: BLE001
                QMessageBox.warning(self, "Импорт STL", f"Не удалось импортировать STL:\n{e}")
                return
            was_empty = len(self.doc.bodies) == 0
            self.push_undo()
            f = self.doc.add_import_stl(pts, tris, path, rebuild=True)
            self._apply_selection([f.body_id] if f.body_id else [], auto_props=True)
            self._refresh(fit=was_empty, auto_props=True)
            self.hint_label.setText(f"Импортирована сетка STL: треугольников {len(tris)} (сеточное тело)")
        elif ext == ".q3d":
            self._open_doc(path)
        else:
            QMessageBox.information(self, "Импорт", "Поддерживаются файлы STEP (.step, .stp), STL (.stl) и проекты Q-3D (.q3d).")

    def action_export_step(self) -> None:
        if not any(b.shape is not None for b in self.doc.bodies.values()):
            QMessageBox.information(self, "Экспорт STEP", "В проекте нет тел B-Rep для экспорта.")
            return
        default = os.path.join(self._dialog_dir(), self._default_name() + ".step")
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт STEP", default, "STEP (*.step *.stp)")
        if not path:
            return
        if not path.lower().endswith((".step", ".stp")):
            path += ".step"
        try:
            n, skipped = exporter.export_step(self.doc, path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "Экспорт STEP", f"Не удалось экспортировать STEP:\n{e}")
            return
        self._remember_dir(path)
        msg = f"Экспортировано тел в STEP: {n}\nЕдиницы: миллиметры, схема AP214.\nФайл: {path}"
        if skipped:
            msg += "\n\nПропущены сеточные тела (STL): " + ", ".join(skipped)
        QMessageBox.information(self, "Экспорт STEP", msg)
        self.hint_label.setText(f"STEP сохранён: {path}")

    def action_export_stl(self) -> None:
        if not self.doc.bodies:
            QMessageBox.information(self, "Экспорт STL", "В проекте нет тел для экспорта.")
            return
        dlg = ExportSTLDialog(self, float(self.settings.get("stl_deflection", 0.05)),
                              bool(self.settings.get("stl_ascii", False)))
        if not dlg.exec():
            return
        opts = dlg.values()
        self.settings["stl_deflection"] = opts["deflection"]
        self.settings["stl_ascii"] = opts["ascii"]
        config.save_settings(self.settings)
        default = os.path.join(self._dialog_dir(), self._default_name() + ".stl")
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт STL", default, "STL (*.stl)")
        if not path:
            return
        if not path.lower().endswith(".stl"):
            path += ".stl"
        try:
            tris = exporter.export_stl(self.doc, path, opts["deflection"], opts["angle"], opts["ascii"])
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "Экспорт STL", f"Не удалось экспортировать STL:\n{e}")
            return
        self._remember_dir(path)
        QMessageBox.information(self, "Экспорт STL",
                                f"Экспортировано треугольников: {tris:,}\nДопуск хорды: {opts['deflection']:g} мм\nФайл: {path}".replace(",", " "))
        self.hint_label.setText(f"STL сохранён: {path}")

    def action_export_brep(self) -> None:
        if not any(b.shape is not None for b in self.doc.bodies.values()):
            QMessageBox.information(self, "Экспорт BREP", "В проекте нет тел B-Rep для экспорта.")
            return
        default = os.path.join(self._dialog_dir(), self._default_name() + ".brep")
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт BREP", default, "BREP (*.brep)")
        if not path:
            return
        if not path.lower().endswith(".brep"):
            path += ".brep"
        try:
            n = exporter.export_brep(self.doc, path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "Экспорт BREP", f"Не удалось экспортировать BREP:\n{e}")
            return
        self._remember_dir(path)
        self.hint_label.setText(f"BREP сохранён ({n} тел): {path}")

    # ================================================================== эскиз
    def _leave_sketch(self) -> None:
        if self.sketch_controller is not None:
            self.cancel_sketch()

    def _normal_view_for_plane(self, plane: str) -> str:
        return {"XY": "top", "XZ": "front", "YZ": "right"}.get(plane, "top")

    def start_sketch(self, existing: Feature | None) -> None:
        if self.sketch_controller is not None:
            if existing is not None and existing.id == self.sketch_feature_id:
                return
            self.cancel_sketch()
        if self.tool_mode != "select":
            self.tool_mode = "select"
            self.viewport.set_tool_mode("select")
            self._syncing = True
            try:
                for m, a in self.mode_actions.items():
                    a.setChecked(m == "select")
            finally:
                self._syncing = False
        plane = existing.params.get("plane", "XY") if existing is not None else "XY"
        ents = existing.params.get("entities", []) if existing is not None else []
        snap_step = float(self.settings.get("snap_step", 1.0))
        self._pre_sketch_camera = self.viewport.camera_state()
        ctrl = SketchController(self.viewport, plane, copy.deepcopy(ents), snap_step=snap_step)
        self.sketch_controller = ctrl
        self.sketch_feature_id = existing.id if existing is not None else None
        self.viewport.sketch = ctrl
        ctrl.hint.connect(self._on_sketch_hint)
        ctrl.changed.connect(self._on_sketch_changed)

        self._show_sketch_bar(True)
        self._sketch_syncing = True
        try:
            idx = self.sk_plane.findData(plane)
            if idx >= 0:
                self.sk_plane.setCurrentIndex(idx)
            self.sk_poly_n.setValue(6)
            ctrl.poly_n = 6
            self._set_sketch_tool_buttons(None)
        finally:
            self._sketch_syncing = False
        self.viewport.set_grid_plane(plane)
        self.viewport.set_grid_fixed_step(snap_step)
        self.viewport.set_view(self._normal_view_for_plane(plane), animate=False)
        self.viewport.fit_all(animate=False)
        ctrl.set_snap(True, snap_step)
        ctrl.set_tool(None)
        self.snap_label.setText(f"Привязка: {snap_step:g} мм")
        self._update_tools_ui()
        self._update_tool_panel_sketch_from_ctrl()
        self._update_actions_state()
        self._update_sel_status()
        self.hint_label.setText("Эскиз: выберите инструмент сверху; точные координаты — в панели справа")
        try:
            self.viewport.iren.setFocus()
        except Exception:
            pass

    def _show_sketch_bar(self, show: bool) -> None:
        self.sketch_bar.setVisible(show)

    def _update_tool_panel_sketch_from_ctrl(self) -> None:
        ctrl = self.sketch_controller
        if ctrl is None or not hasattr(self, "sk_snap"):
            return
        self._sketch_syncing = True
        try:
            self.sk_snap.setChecked(bool(ctrl.snap_on))
            idx = self.sk_snap_step.findData(float(ctrl.snap_step))
            if idx < 0:
                idx = 0
            self.sk_snap_step.setCurrentIndex(idx)
        finally:
            self._sketch_syncing = False

    def _close_sketch_ui(self) -> None:
        ctrl = self.sketch_controller
        self.viewport.sketch = None
        self.sketch_controller = None
        self.sketch_feature_id = None
        if ctrl is not None:
            try:
                ctrl.hint.disconnect(self._on_sketch_hint)
                ctrl.changed.disconnect(self._on_sketch_changed)
            except Exception:
                pass
        self.viewport.set_preview(None, None)
        self.viewport.set_grid_plane("XY")
        self.viewport.set_grid_fixed_step(None)
        self._show_sketch_bar(False)
        pre = self._pre_sketch_camera
        self._pre_sketch_camera = None
        if pre:
            self.viewport.set_camera_state(pre)
        self.snap_label.setText(f"Привязка: {float(self.viewport.gizmo_snap_step or 1.0):g} мм")
        self._update_tools_ui()
        self._update_actions_state()
        try:
            self.viewport.iren.setFocus()
        except Exception:
            pass

    def _on_sketch_hint(self, text: str) -> None:
        if text:
            self.hint_label.setText(text)

    def _on_sketch_changed(self) -> None:
        pass

    def _set_sketch_tool_buttons(self, tool: str | None) -> None:
        was = self._sketch_syncing
        self._sketch_syncing = True
        try:
            self.sk_tool_group.setExclusive(False)
            for t, b in self.sk_tools.items():
                b.setChecked(t == tool)
            self.sk_tool_group.setExclusive(True)
        finally:
            self._sketch_syncing = was

    def _on_sketch_tool_clicked(self, tool: str) -> None:
        if self._sketch_syncing or self.sketch_controller is None:
            return
        ctrl = self.sketch_controller
        self._set_sketch_tool_buttons(tool)
        ctrl.set_tool(tool)
        ctrl.hint.emit(dict(
            line="Отрезок: укажите начальную точку (ЛКМ или поля X/Y → «Добавить точку»).",
            rect="Прямоугольник: укажите первый угол.",
            circle="Окружность: укажите центр.",
            poly="Многоугольник: укажите центр.",
        ).get(tool, ""))
        try:
            self.viewport.iren.setFocus()
        except Exception:
            pass

    def _on_sketch_plane_changed(self, _idx: int) -> None:
        if self._sketch_syncing or self.sketch_controller is None:
            return
        plane = self.sk_plane.currentData()
        ctrl = self.sketch_controller
        ctrl.set_plane(plane)
        self.viewport.set_grid_plane(plane)
        self.viewport.set_view(self._normal_view_for_plane(plane), animate=False)
        self.viewport.fit_all(animate=False)

    def _on_sketch_snap_changed(self, *_args) -> None:
        if self._sketch_syncing or self.sketch_controller is None:
            return
        on = bool(self.sk_snap.isChecked())
        step = float(self.sk_snap_step.currentData() or 1.0)
        self.sketch_controller.set_snap(on, step)
        self.sk_snap_step.setEnabled(on)
        self.viewport.set_grid_fixed_step(step if on else None)
        self.snap_label.setText(f"Привязка: {step:g} мм" if on else "Привязка: выкл")
        self._sketch_syncing = True
        try:
            self.sk_snap_step.setEnabled(on)
        finally:
            self._sketch_syncing = False

    def _on_sketch_poly_n_changed(self, value: int) -> None:
        if self.sketch_controller is not None:
            self.sketch_controller.poly_n = int(value)

    def _on_sketch_add_point(self) -> None:
        ctrl = self.sketch_controller
        if ctrl is None or not hasattr(self, "sk_x"):
            return
        if ctrl.tool is None:
            ctrl.hint.emit("Сначала выберите инструмент сверху: Отрезок, Прямоугольник, Окружность или Многоугольник.")
            return
        ctrl.add_point_numeric(self.sk_x.value(), self.sk_y.value())
        self.hint_label.setText("Точка добавлена. Продолжайте построение.")

    def finish_sketch(self) -> None:
        ctrl = self.sketch_controller
        if ctrl is None:
            return
        plane = ctrl.plane
        ents = copy.deepcopy(ctrl.entities)
        if not ents:
            QMessageBox.information(self, "Эскиз", "Эскиз пуст. Добавьте хотя бы один замкнутый контур "
                                                    "(прямоугольник, окружность, многоугольник или замкнутую цепочку отрезков).")
            return
        try:
            faces = feat.sketch_faces(plane, ents)
        except g.GeometryError as e:
            QMessageBox.warning(self, "Эскиз", f"Контур некорректен:\n{e}")
            return
        if not faces:
            QMessageBox.warning(self, "Эскиз", "В эскизе нет замкнутого контура. Замкните отрезки, либо используйте "
                                               "прямоугольник, окружность или многоугольник.")
            return
        existing = self.sketch_feature_id
        self._close_sketch_ui()
        self.push_undo()
        if existing is not None:
            self.doc.update_params(existing, {"entities": ents, "plane": plane})
            self.sel_face = None
            self._refresh(select_feature=existing, auto_props=True)
            self.hint_label.setText("Эскиз обновлён, модель перестроена.")
        else:
            was_empty = len(self.doc.bodies) == 0
            sk = self.doc.add_feature("sketch", {"plane": plane, "entities": ents}, rebuild=True)
            ex = self.doc.add_feature("extrude", {"sketch_id": sk.id, "dist": 10.0, "symmetric": False}, rebuild=True)
            self._apply_selection([ex.body_id] if ex.body_id else [], auto_props=True)
            self._refresh(fit=was_empty, auto_props=True)
            if ex.error:
                self.hint_label.setText(f"Эскиз создан, но выдавливание не удалось: {ex.error}")
            else:
                self.hint_label.setText("Эскиз создан и выдавлен на 10 мм. Задайте расстояние и режим в свойствах.")
            QTimer.singleShot(0, lambda: self.viewport.fit_all(animate=True))

    def cancel_sketch(self) -> None:
        if self.sketch_controller is None:
            return
        self._close_sketch_ui()
        self._refresh()
        self.hint_label.setText("Режим эскиза отменён.")

    # ================================================================== инструменты
    def _add_primitive(self, ftype: str) -> None:
        if self.sketch_controller is not None:
            self.cancel_sketch()
        was_empty = len(self.doc.bodies) == 0
        self.push_undo()
        f = self.doc.add_feature(ftype)
        self._apply_selection([f.body_id] if f.body_id else [], auto_props=True)
        self._refresh(fit=was_empty or len(self.doc.bodies) == 1, auto_props=True)
        if f.error:
            self.hint_label.setText(f"Ошибка построения: {f.error}")
        else:
            self.hint_label.setText(f"Создано: {f.name}. Задайте размеры в свойствах; режим — «Добавить/Вырезать».")

    def action_gear(self) -> None:
        self._leave_sketch()
        defaults = self._last_gear_params or None
        dlg = GearDialog(self, defaults)
        if not dlg.exec():
            return
        params = dlg.params()
        self._last_gear_params = dict(params)
        was_empty = len(self.doc.bodies) == 0
        self.push_undo()
        f = self.doc.add_feature("gear", params)
        self._apply_selection([f.body_id] if f.body_id else [], auto_props=True)
        self._refresh(fit=was_empty, auto_props=True)
        if f.error:
            QMessageBox.warning(self, "Шестерня", f"Не удалось построить шестерню:\n{f.error}")
        else:
            self.hint_label.setText("Шестерня создана. Размеры и отверстие — в свойствах; «Создать вал по отверстию» — там же.")

    def action_shaft(self) -> None:
        self._leave_sketch()
        gears = [f for f in self.doc.features if f.type == "gear"]
        if not gears:
            QMessageBox.information(self, "Вал по отверстию",
                                    "Сначала создайте шестерню: «Модель → Шестерня…», затем — «Создать вал по отверстию» в её свойствах.")
            return
        self.action_add_shaft_for(gears[-1])

    def action_add_shaft_for(self, gear_feature: Feature) -> None:
        if self.sketch_controller is not None:
            self.cancel_sketch()
        self.push_undo()
        try:
            f = self.doc.add_feature("shaft", {"gear_id": gear_feature.id})
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Вал по отверстию", f"Не удалось создать вал:\n{e}")
            return
        self._apply_selection([f.body_id] if f.body_id else [], auto_props=True)
        self._refresh(auto_props=True)
        if f.error:
            QMessageBox.warning(self, "Вал по отверстию", f"Не удалось построить вал:\n{f.error}")
        else:
            self.hint_label.setText(f"Вал создан по отверстию «{gear_feature.name}». Вылеты, зазор и фаска — в свойствах.")

    def action_library(self) -> None:
        self._leave_sketch()
        dlg = LibraryDialog(self)
        if not dlg.exec():
            return
        params = dlg.result_params()
        was_empty = len(self.doc.bodies) == 0
        self.push_undo()
        f = self.doc.add_feature("library", params)
        self._apply_selection([f.body_id] if f.body_id else [], auto_props=True)
        self._refresh(fit=was_empty, auto_props=True)
        if f.error:
            QMessageBox.warning(self, "Библиотека деталей", f"Не удалось построить деталь:\n{f.error}")
        else:
            self.hint_label.setText(f"Деталь «{params.get('part_title', '')}» вставлена. Размеры — в свойствах, положение — «Переместить» (M).")

    def action_measure(self) -> None:
        dlg = MeasureDialog(self.doc, self.sel_body, float(self.settings.get("density", 7850.0)), self)
        dlg.exec()

    def action_section(self) -> None:
        dlg = SectionDialog(self, self.section)
        if not dlg.exec():
            return
        self.section = dlg.values()
        self._update_scene(fit=False)
        self.hint_label.setText("Разрез включён (только отображение)" if self.section.get("enabled") else "Разрез выключен")

    def action_toggle_projection(self, *_args) -> None:
        self.viewport.toggle_projection()
        self._sync_view_actions()
        self.hint_label.setText("Проекция: " + ("перспективная" if not self.viewport.is_parallel() else "ортографическая"))

    def action_toggle_wireframe(self, *_args) -> None:
        wire = bool(self.act_wireframe.isChecked())
        self.viewport.set_render_mode("wireframe" if wire else "shaded")
        self.hint_label.setText("Режим отображения: " + ("каркас" if wire else "заливка с рёбрами"))

    def action_toggle_grid(self, *_args) -> None:
        vis = bool(self.act_grid.isChecked())
        self.viewport.set_grid_visible(vis)
        self.hint_label.setText("Сетка на полу: " + ("включена" if vis else "выключена"))

    def action_settings(self) -> None:
        dlg = SettingsDialog(self, self.settings)
        if not dlg.exec():
            return
        new = dlg.values()
        self.settings.update(new)
        config.save_settings(self.settings)
        self.app.apply_theme()
        self._apply_icons_and_theme()
        self._refresh_tree()
        self._refresh_props()
        self._update_scene(fit=False)
        self._update_actions_state()
        if self.sketch_controller is not None:
            self.sketch_controller.set_snap(self.sk_snap.isChecked(), float(self.sk_snap_step.currentData() or 1.0))
        self.hint_label.setText("Настройки применены")

    def action_controls(self) -> None:
        ControlsDialog(self, self.settings.get("theme", "dark")).exec()

    def action_about(self) -> None:
        QMessageBox.about(
            self, f"О программе {APP_NAME}",
            f"<h3>{APP_NAME} {__version__}</h3>"
            "<p>Параметрический 3D-редактор для инженерных задач в стиле CAD.</p>"
            "<p>Геометрическое ядро — OpenCASCADE (OCP), точная B-Rep геометрия, "
            "единицы — миллиметры, ввод размеров с точностью 0.001 мм.</p>"
            "<p>Интерфейс: PySide6 (Qt 6), 3D-вьюпорт: VTK.</p>"
            "<p>Возможности: эскизы и выдавливание, примитивы и булевы операции, генератор цилиндрических шестерён "
            "с круглым и плюсовым отверстием, вал по отверстию, библиотека деталей, перемещение/поворот/масштаб/копия/зеркало, "
            "рамка выделения, адаптивная сетка пола, измерения и масса, экспорт STEP/STL/BREP, импорт STEP/STL.</p>"
        )

    # ================================================================== клавиши / события
    def _on_viewport_key(self, cmd: str) -> None:
        if cmd == "esc":
            self.handle_escape()
        elif cmd == "f":
            self.viewport.fit_all(animate=True)
        elif cmd == "undo":
            self.undo()
        elif cmd == "redo":
            self.redo()
        elif cmd == "save":
            self.action_save()
        elif cmd == "duplicate":
            self.action_copy()
        elif cmd == "delete":
            self.delete_selected_feature()
        elif cmd.startswith("mode:"):
            self.set_tool_mode(cmd.split(":", 1)[1])
        elif cmd in ("1", "2", "3", "4", "5", "6", "7"):
            key = {"1": "front", "2": "back", "3": "top", "4": "bottom", "5": "left", "6": "right", "7": "iso"}[cmd]
            self.viewport.set_view(key)

    def handle_escape(self) -> None:
        if self.sketch_controller is not None:
            if self.sketch_controller.pending:
                self.sketch_controller.cancel_chain()
            else:
                self.cancel_sketch()
            return
        if self.tool_mode != "select":
            self.set_tool_mode("select")
            return
        if self.selected_bodies or self.sel_feature_id is not None:
            self._apply_selection([], auto_props=True)

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.tree and ev.type() == QEvent.KeyPress:
            if ev.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.sel_feature_id and self.sketch_controller is None:
                self.delete_selected_feature()
                return True
            if ev.key() == Qt.Key_F2 and self.sel_feature_id:
                self._rename_feature(self.sel_feature_id)
                return True
        return super().eventFilter(obj, ev)

    def keyPressEvent(self, ev) -> None:
        if ev.key() == Qt.Key_Escape:
            self.handle_escape()
            return
        if ev.key() == Qt.Key_F:
            self.viewport.fit_all(animate=True)
            return
        if ev.key() == Qt.Key_M:
            self.set_tool_mode("move")
            return
        if ev.key() == Qt.Key_R:
            self.set_tool_mode("rotate")
            return
        if ev.key() == Qt.Key_S:
            self.set_tool_mode("select")
            return
        if ev.key() == Qt.Key_K:
            self.set_tool_mode("scale")
            return
        if ev.key() == Qt.Key_G:
            self.set_tool_mode("mirror")
            return
        if Qt.Key_1 <= ev.key() <= Qt.Key_7:
            key = {Qt.Key_1: "front", Qt.Key_2: "back", Qt.Key_3: "top", Qt.Key_4: "bottom",
                   Qt.Key_5: "left", Qt.Key_6: "right", Qt.Key_7: "iso"}[ev.key()]
            self.viewport.set_view(key)
            return
        super().keyPressEvent(ev)

    def closeEvent(self, ev) -> None:
        if self._to_start:
            self.viewport.shutdown()
            ev.accept()
            return
        if self.sketch_controller is not None:
            self.cancel_sketch()
        if not self._confirm_discard():
            ev.ignore()
            return
        self._to_start = True
        self.viewport.shutdown()
        ev.accept()
        self.app.on_main_closed(self)
