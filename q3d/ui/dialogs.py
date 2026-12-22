"""Диалоги Q-3D: генератор шестерни, библиотека, экспорт STL, измерения, настройки, разрез."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..core import features as feat
from ..core import gear as gear_mod
from ..core import geom as g
from ..core import library as lib
from ..core import measure as measure_mod
from . import theme as theme_mod
from .props import FormWidget

GEAR_VISIBLE = {
    "tooth_type", "m", "z", "alpha", "x", "beta", "hand", "width",
    "bore_type", "bore_d", "plus_a", "plus_b", "plus_r", "plus_angle",
    "hub_d", "hub_h", "key_on", "key_w", "key_t2",
}


def gear_visible_keys(v: dict[str, Any]) -> set[str]:
    keys = set(GEAR_VISIBLE)
    if v.get("tooth_type") != "helical":
        keys -= {"beta", "hand"}
    if v.get("bore_type") == "round":
        keys -= {"plus_a", "plus_b", "plus_r", "plus_angle"}
        if not v.get("key_on"):
            keys -= {"key_w", "key_t2"}
    else:
        keys -= {"bore_d", "key_on", "key_w", "key_t2"}
    return keys


def gear_info_text(p: dict[str, Any]) -> tuple[list[tuple[str, str]], list[str], list[str]]:
    d, errors, warnings = gear_mod.gear_derived(p)
    rows = gear_mod.info_rows(p) if not errors else []
    return rows, errors, warnings


class GearDialog(QDialog):
    def __init__(self, parent=None, defaults: dict[str, Any] | None = None):
        super().__init__(parent)
        self.setWindowTitle("Генератор шестерни — цилиндрическая передача")
        self.resize(540, 720)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        title = QLabel("Цилиндрическая шестерня (прямозубая / косозубая)")
        title.setStyleSheet("font-size: 12pt; font-weight: 700;")
        lay.addWidget(title)
        sub = QLabel("Размеры в миллиметрах. Профиль зуба — точная эвольвента. "
                     "Отверстие под вал: круглое или плюсовое «+». Вал можно создать сразу после вставки.")
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)

        self.form = FormWidget(feat.HANDLERS["gear"].get_fields(None, None), defaults or gear_mod.gear_params())
        self.form.changed.connect(self._on_change)
        bl.addWidget(self.form)

        self.err_label = QLabel()
        self.err_label.setObjectName("ErrorBanner")
        self.err_label.setWordWrap(True)
        bl.addWidget(self.err_label)
        self.warn_label = QLabel()
        self.warn_label.setObjectName("WarnBanner")
        self.warn_label.setWordWrap(True)
        bl.addWidget(self.warn_label)
        self.info_label = QLabel()
        self.info_label.setWordWrap(True)
        self.info_label.setTextFormat(Qt.RichText)
        self.info_label.setStyleSheet("padding: 6px 8px;")
        bl.addWidget(self.info_label)
        bl.addStretch(1)
        scroll.setWidget(body)
        lay.addWidget(scroll, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.cancel_btn = QPushButton("Отмена")
        self.cancel_btn.clicked.connect(self.reject)
        self.ok_btn = QPushButton("Создать шестерню")
        self.ok_btn.setObjectName("Primary")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.accept)
        btns.addWidget(self.cancel_btn)
        btns.addWidget(self.ok_btn)
        lay.addLayout(btns)
        self._refresh()

    def _on_change(self, key, value) -> None:
        self._refresh()

    def _refresh(self) -> None:
        v = self.form.values()
        self.form.set_visible_keys(gear_visible_keys(v))
        rows, errors, warnings = gear_info_text(v)
        self.err_label.setVisible(bool(errors))
        self.err_label.setText("\n".join("• " + e for e in errors))
        self.warn_label.setVisible(bool(warnings))
        self.warn_label.setText("\n".join("• " + w for w in warnings))
        if rows:
            self.info_label.setText("<table cellspacing='6'>" + "".join(
                f"<tr><td style='padding-right:14px'>{k}</td><td><b>{val}</b></td></tr>" for k, val in rows
            ) + "</table>")
        else:
            self.info_label.setText("")
        self.info_label.setVisible(bool(rows))
        self.ok_btn.setEnabled(not errors)

    def params(self) -> dict[str, Any]:
        return self.form.values()


class LibraryDialog(QDialog):
    def __init__(self, parent=None, start_key: str | None = None):
        super().__init__(parent)
        self.setWindowTitle("Библиотека типовых деталей")
        self.resize(760, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        title = QLabel("Библиотека деталей")
        title.setStyleSheet("font-size: 12pt; font-weight: 700;")
        lay.addWidget(title)
        sub = QLabel("Выберите типовую деталь, задайте размеры в миллиметрах и вставьте в проект. "
                     "Деталь останется параметрической — размеры можно менять в свойствах.")
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        h = QHBoxLayout()
        self.list = QListWidget()
        self.list.setFixedWidth(240)
        for key, part in lib.LIBRARY.items():
            it = QListWidgetItem(part.title)
            it.setData(Qt.UserRole, key)
            self.list.addItem(it)
        h.addWidget(self.list)

        right = QVBoxLayout()
        self.part_title = QLabel()
        self.part_title.setStyleSheet("font-size: 11pt; font-weight: 700;")
        right.addWidget(self.part_title)
        self.part_desc = QLabel()
        self.part_desc.setObjectName("Muted")
        self.part_desc.setWordWrap(True)
        right.addWidget(self.part_desc)
        self.form_holder = QWidget()
        self.form_layout = QVBoxLayout(self.form_holder)
        self.form_layout.setContentsMargins(0, 6, 0, 0)
        right.addWidget(self.form_holder, 1)
        self.err_label = QLabel()
        self.err_label.setObjectName("ErrorBanner")
        self.err_label.setWordWrap(True)
        right.addWidget(self.err_label)
        h.addLayout(right, 1)
        lay.addLayout(h, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        self.ok_btn = QPushButton("Вставить в проект")
        self.ok_btn.setObjectName("Primary")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(self.ok_btn)
        lay.addLayout(btns)

        self.form: FormWidget | None = None
        self.current_key: str | None = None
        self.list.currentRowChanged.connect(self._select_row)
        start_row = 0
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == start_key:
                start_row = i
                break
        self.list.setCurrentRow(start_row)

    def _select_row(self, row: int) -> None:
        if row < 0:
            return
        key = self.list.item(row).data(Qt.UserRole)
        self._load_part(key)

    def _load_part(self, key: str) -> None:
        self.current_key = key
        part = lib.LIBRARY[key]
        self.part_title.setText(part.title)
        self.part_desc.setText(part.description)
        if self.form is not None:
            self.form.setParent(None)
            self.form.deleteLater()
        self.form = FormWidget(part.fields, part.defaults())
        self.form.changed.connect(self._on_change)
        self.form_layout.addWidget(self.form)
        self._on_change(None, None)

    def _on_change(self, key, value) -> None:
        if self.form is None or self.current_key is None:
            return
        try:
            lib.LIBRARY[self.current_key].build(self.form.values())
            self.err_label.setVisible(False)
            self.ok_btn.setEnabled(True)
        except g.GeometryError as e:
            self.err_label.setText(str(e))
            self.err_label.setVisible(True)
            self.ok_btn.setEnabled(False)
        except Exception as e:  # noqa: BLE001
            self.err_label.setText(f"Ошибка в параметрах: {e}")
            self.err_label.setVisible(True)
            self.ok_btn.setEnabled(False)

    def result_params(self) -> dict[str, Any]:
        part = lib.LIBRARY[self.current_key]
        out: dict[str, Any] = {"part": self.current_key, "part_title": part.title}
        if self.form is not None:
            for k, v in self.form.values().items():
                out["v_" + k] = v
        return out


class ExportSTLDialog(QDialog):
    def __init__(self, parent=None, deflection: float = 0.05, ascii_mode: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Экспорт STL")
        self.resize(420, 250)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        info = QLabel("STL — сеточный формат. Чем меньше допуск хорды, тем точнее и тяжелее файл. "
                      "Для точной геометрии используйте STEP.")
        info.setObjectName("Muted")
        info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout()
        self.defl = QDoubleSpinBox()
        self.defl.setDecimals(3)
        self.defl.setRange(0.005, 5.0)
        self.defl.setSingleStep(0.01)
        self.defl.setValue(float(deflection))
        self.defl.setSuffix(" мм")
        form.addRow("Допуск хорды", self.defl)
        self.angle = QDoubleSpinBox()
        self.angle.setDecimals(1)
        self.angle.setRange(3.0, 60.0)
        self.angle.setSingleStep(1.0)
        self.angle.setValue(15.0)
        self.angle.setSuffix(" °")
        form.addRow("Угол между гранями", self.angle)
        self.ascii_cb = QCheckBox("Текстовый (ASCII) STL")
        self.ascii_cb.setChecked(bool(ascii_mode))
        form.addRow(self.ascii_cb)
        lay.addLayout(form)
        lay.addStretch(1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Выбрать файл и сохранить")
        ok.setObjectName("Primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)

    def values(self) -> dict[str, Any]:
        return {"deflection": float(self.defl.value()), "angle": float(self.angle.value()), "ascii": bool(self.ascii_cb.isChecked())}


class MeasureDialog(QDialog):
    def __init__(self, doc, selected_body_id: str | None, density: float = 7850.0, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.setWindowTitle("Измерения и масса")
        self.resize(640, 640)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        title = QLabel("Расчёт массы, объёма и расстояний")
        title.setStyleSheet("font-size: 12pt; font-weight: 700;")
        lay.addWidget(title)

        form = QFormLayout()
        self.scope = QComboBox()
        self.scope.addItem("Все тела", "__all__")
        for bid, b in doc.bodies.items():
            self.scope.addItem(f"Тело: {b.name}", bid)
        if selected_body_id and selected_body_id in doc.bodies:
            self.scope.setCurrentIndex(self.scope.findData(selected_body_id))
        form.addRow("Объект расчёта", self.scope)

        dens_row = QHBoxLayout()
        self.mat = QComboBox()
        for name, val in measure_mod.MATERIALS:
            self.mat.addItem(f"{name} ({val:g} кг/м³)", val)
        self.mat.addItem("Другая плотность…", -1.0)
        dens_row.addWidget(self.mat, 1)
        self.density = QDoubleSpinBox()
        self.density.setDecimals(1)
        self.density.setRange(1.0, 30000.0)
        self.density.setSingleStep(50.0)
        self.density.setValue(float(density))
        self.density.setSuffix(" кг/м³")
        dens_row.addWidget(self.density)
        form.addRow("Материал / плотность", dens_row)
        lay.addLayout(form)

        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setMinimumHeight(190)
        self.report.setStyleSheet("font-family: Consolas, 'Cascadia Mono', monospace;")
        lay.addWidget(self.report)

        self.scope.currentIndexChanged.connect(self._update)
        self.mat.currentIndexChanged.connect(self._on_mat)
        self.density.valueChanged.connect(self._update)
        self._on_mat()

        box = QGroupBox("Минимальное расстояние между телами")
        gl = QVBoxLayout(box)
        row = QHBoxLayout()
        self.body_a = QComboBox()
        self.body_b = QComboBox()
        for bid, b in doc.bodies.items():
            self.body_a.addItem(b.name, bid)
            self.body_b.addItem(b.name, bid)
        if self.body_b.count() > 1:
            self.body_b.setCurrentIndex(1)
        row.addWidget(QLabel("Тело A:"))
        row.addWidget(self.body_a, 1)
        row.addWidget(QLabel("Тело B:"))
        row.addWidget(self.body_b, 1)
        self.dist_btn = QPushButton("Рассчитать")
        self.dist_btn.clicked.connect(self._calc_distance)
        row.addWidget(self.dist_btn)
        gl.addLayout(row)
        self.dist_label = QLabel("Выберите два тела и нажмите «Рассчитать».")
        self.dist_label.setWordWrap(True)
        self.dist_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        gl.addWidget(self.dist_label)
        has_two = len(doc.bodies) >= 2
        self.dist_btn.setEnabled(has_two)
        lay.addWidget(box)

        btns = QHBoxLayout()
        btns.addStretch(1)
        close = QPushButton("Закрыть")
        close.setDefault(True)
        close.clicked.connect(self.accept)
        btns.addWidget(close)
        lay.addLayout(btns)
        self._update()

    def _on_mat(self) -> None:
        val = self.mat.currentData()
        if val is not None and val > 0:
            self.density.blockSignals(True)
            self.density.setValue(float(val))
            self.density.blockSignals(False)
            self.density.setEnabled(False)
        else:
            self.density.setEnabled(True)
        self._update()

    def _update(self, *_args) -> None:
        scope = self.scope.currentData()
        dens = float(self.density.value())
        bodies = list(self.doc.bodies.values())
        if scope != "__all__":
            bodies = [b for b in bodies if b.id == scope]
        if not bodies:
            self.report.setPlainText("Нет тел для расчёта.")
            return
        lines: list[str] = []
        total_vol = 0.0
        total_mass = 0.0
        for b in bodies:
            lines.append(f"━━ {b.name} " + "━" * 40)
            if b.shape is not None:
                rep = measure_mod.solid_report(b.shape, dens)
                approx = ""
            elif b.mesh is not None:
                rep = measure_mod.mesh_report(b.mesh[0], b.mesh[1], dens)
                approx = "  (по сетке, приблизительно)"
            else:
                continue
            total_vol += rep["volume_mm3"]
            total_mass += rep["mass_kg"]
            sx, sy, sz = rep["size"]
            cx, cy, cz = rep["center"]
            lines += [
                f"  Объём:        {rep['volume_mm3']:,.3f} мм³  ({rep['volume_cm3']:.3f} см³){approx}".replace(",", " "),
                f"  Масса:        {rep['mass_kg']:.4f} кг  ({rep['mass_g']:.1f} г)  при {dens:g} кг/м³",
                f"  Площадь:      {rep['area_mm2']:,.2f} мм²  ({rep['area_cm2']:.2f} см²)".replace(",", " "),
                f"  Габариты:     {sx:.3f} × {sy:.3f} × {sz:.3f} мм",
                f"  Центр масс:   X={cx:.3f}  Y={cy:.3f}  Z={cz:.3f} мм",
                "",
            ]
        if len(bodies) > 1:
            lines += [
                "══ ИТОГО по выбранным телам ══",
                f"  Суммарный объём: {total_vol:,.3f} мм³".replace(",", " "),
                f"  Суммарная масса: {total_mass:.4f} кг  ({total_mass * 1000:.1f} г)",
            ]
        self.report.setPlainText("\n".join(lines))

    def _calc_distance(self) -> None:
        a = self.doc.bodies.get(self.body_a.currentData())
        b = self.doc.bodies.get(self.body_b.currentData())
        if a is None or b is None or a.id == b.id:
            self.dist_label.setText("Выберите два разных тела.")
            return
        if a.shape is None or b.shape is None:
            self.dist_label.setText("Одно из тел — сеточное (STL): точное расстояние недоступно, используйте тела B-Rep (STEP/построенные).")
            return
        try:
            dist, p1, p2 = g.min_distance(a.shape, b.shape)
        except g.GeometryError as e:
            self.dist_label.setText(str(e))
            return
        self.dist_label.setText(
            f"Минимальное расстояние: {dist:.3f} мм\n"
            f"Точка на «{a.name}»: ({p1[0]:.3f}; {p1[1]:.3f}; {p1[2]:.3f}) мм\n"
            f"Точка на «{b.name}»: ({p2[0]:.3f}; {p2[1]:.3f}; {p2[2]:.3f}) мм"
        )


class SettingsDialog(QDialog):
    def __init__(self, parent=None, settings: dict[str, Any] | None = None):
        super().__init__(parent)
        self.setWindowTitle("Настройки")
        self.resize(420, 380)
        self.settings = dict(settings or {})
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        gbox = QGroupBox("Оформление")
        gl = QVBoxLayout(gbox)
        self.rb_dark = QRadioButton("Тёмная тема (основная)")
        self.rb_light = QRadioButton("Светлая тема")
        (self.rb_light if self.settings.get("theme") == "light" else self.rb_dark).setChecked(True)
        gl.addWidget(self.rb_dark)
        gl.addWidget(self.rb_light)
        lay.addWidget(gbox)

        gbox2 = QGroupBox("Моделирование и камера")
        fl = QFormLayout(gbox2)
        self.mouse = QComboBox()
        self.mouse.addItem("CAD-схема: СКМ — вращение, Shift+СКМ — панорама, колесо — зум к курсору", "cad")
        idx = self.mouse.findData(self.settings.get("mouse_scheme", "cad"))
        if idx >= 0:
            self.mouse.setCurrentIndex(idx)
        fl.addRow("Управление мышью", self.mouse)
        self.snap = QDoubleSpinBox()
        self.snap.setDecimals(2)
        self.snap.setRange(0.05, 10.0)
        self.snap.setSingleStep(0.5)
        self.snap.setValue(float(self.settings.get("snap_step", 1.0)))
        self.snap.setSuffix(" мм")
        fl.addRow("Шаг привязки эскиза", self.snap)
        self.density = QDoubleSpinBox()
        self.density.setDecimals(1)
        self.density.setRange(1.0, 30000.0)
        self.density.setValue(float(self.settings.get("density", 7850.0)))
        self.density.setSuffix(" кг/м³")
        fl.addRow("Плотность по умолчанию", self.density)
        self.stl_defl = QDoubleSpinBox()
        self.stl_defl.setDecimals(3)
        self.stl_defl.setRange(0.005, 5.0)
        self.stl_defl.setSingleStep(0.01)
        self.stl_defl.setValue(float(self.settings.get("stl_deflection", 0.05)))
        self.stl_defl.setSuffix(" мм")
        fl.addRow("Допуск STL по умолчанию", self.stl_defl)
        self.stl_ascii = QCheckBox("Экспортировать STL в ASCII")
        self.stl_ascii.setChecked(bool(self.settings.get("stl_ascii", False)))
        fl.addRow(self.stl_ascii)
        lay.addWidget(gbox2)
        hint = QLabel("Тема применяется сразу после подтверждения. Камера: СКМ — вращение, "
                      "Shift+СКМ — панорама, колесо — зум к курсору, двойной клик СКМ или F — уместить всё.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addStretch(1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Применить")
        ok.setObjectName("Primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)

    def values(self) -> dict[str, Any]:
        out = dict(self.settings)
        out.update({
            "theme": "light" if self.rb_light.isChecked() else "dark",
            "mouse_scheme": self.mouse.currentData(),
            "snap_step": float(self.snap.value()),
            "density": float(self.density.value()),
            "stl_deflection": float(self.stl_defl.value()),
            "stl_ascii": bool(self.stl_ascii.isChecked()),
        })
        return out


class SectionDialog(QDialog):
    AXES = [("X", 0), ("Y", 1), ("Z", 2)]

    def __init__(self, parent=None, state: dict[str, Any] | None = None):
        super().__init__(parent)
        self.setWindowTitle("Разрез модели")
        self.resize(380, 230)
        st = state or {"enabled": False, "axis": 0, "offset": 0.0, "invert": False}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        info = QLabel("Сечение отображается только на экране: тела обрезаются полуплоскостью. "
                      "Геометрия модели и экспорт не меняются.")
        info.setObjectName("Muted")
        info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout()
        self.enabled = QCheckBox("Показать разрез")
        self.enabled.setChecked(bool(st.get("enabled", False)))
        form.addRow(self.enabled)
        self.axis = QComboBox()
        for label, val in self.AXES:
            self.axis.addItem(f"Плоскость, перпендикулярная оси {label}", val)
        self.axis.setCurrentIndex(int(st.get("axis", 0)) % 3)
        form.addRow("Ось", self.axis)
        self.offset = QDoubleSpinBox()
        self.offset.setDecimals(3)
        self.offset.setRange(-100000.0, 100000.0)
        self.offset.setSingleStep(1.0)
        self.offset.setValue(float(st.get("offset", 0.0)))
        self.offset.setSuffix(" мм")
        form.addRow("Смещение от начала координат", self.offset)
        self.invert = QCheckBox("Отрезать противоположную сторону")
        self.invert.setChecked(bool(st.get("invert", False)))
        form.addRow(self.invert)
        lay.addLayout(form)
        lay.addStretch(1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Применить")
        ok.setObjectName("Primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)

    def values(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled.isChecked()),
            "axis": int(self.axis.currentData()),
            "offset": float(self.offset.value()),
            "invert": bool(self.invert.isChecked()),
        }


class ControlsDialog(QDialog):
    def __init__(self, parent=None, theme_name: str = "dark"):
        super().__init__(parent)
        self.setWindowTitle("Управление камерой и работой")
        self.resize(580, 560)
        pal = theme_mod.palette(theme_name)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        text = QLabel()
        text.setTextFormat(Qt.RichText)
        text.setWordWrap(True)
        text.setText(
            f"<style>td{{padding:3px 10px 3px 0}} b{{color:{pal['accent']}}}"
            f" .k{{color:{pal['muted']}; padding-left:14px}}</style>"
            "<table>"
            "<tr><td><b>СКМ + движение</b></td><td>вращение вокруг точки вращения</td></tr>"
            "<tr><td><b>Shift + СКМ</b></td><td>панорама</td></tr>"
            "<tr><td><b>Колесо мыши</b></td><td>зум к точке под курсором</td></tr>"
            "<tr><td><b>Двойной клик СКМ / F</b></td><td>уместить всё в окно</td></tr>"
            "<tr><td><b>ПКМ</b></td><td>контекстное меню</td></tr>"
            "<tr><td><b>ЛКМ</b></td><td>выбор тела и грани; Ctrl/Shift+ЛКМ — добавить к выделению</td></tr>"
            "<tr><td><b>Рамка ЛКМ</b></td><td>слева-направо — тела целиком в рамке; справа-налево — пересекающие рамку</td></tr>"
            "<tr><td><b>M / R / K / G</b></td><td>режимы: переместить, повернуть, масштаб, зеркало</td></tr>"
            "<tr><td><b>S</b></td><td>режим выбора</td></tr>"
            "<tr><td><b>Ctrl+D</b></td><td>копировать выбранные тела (+20 мм по X)</td></tr>"
            "<tr><td><b>Alt при перетаскивании</b></td><td>движение/поворот без привязки к шагу</td></tr>"
            "<tr><td><b>Кубик вида / триада осей</b></td><td>переход к стандартному виду (клик)</td></tr>"
            "<tr><td><b>1…7</b></td><td>виды: спереди, сзади, сверху, снизу, слева, справа, изометрия</td></tr>"
            "<tr><td><b>Esc</b></td><td>завершить инструмент / отменить эскиз / снять выделение</td></tr>"
            "<tr><td><b>Ctrl+Z / Ctrl+Y</b></td><td>отменить / повторить</td></tr>"
            "<tr><td><b>Ctrl+S</b></td><td>сохранить проект (.q3d)</td></tr>"
            "<tr><td><b>Delete</b></td><td>удалить выбранную фичу (в дереве)</td></tr>"
            "<tr><td><b>Alt (в эскизе)</b></td><td>отключить привязку к сетке на один клик</td></tr>"
            "</table>"
        )
        lay.addWidget(text, 1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        ok = QPushButton("Понятно")
        ok.setObjectName("Primary")
        ok.clicked.connect(self.accept)
        btns.addWidget(ok)
        lay.addLayout(btns)
