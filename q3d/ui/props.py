"""Автоматические формы свойств по описанию полей фич."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QWidget,
)


class FormWidget(QWidget):
    changed = Signal(str, object)  # ключ, новое значение

    def __init__(self, fields: list[dict[str, Any]], values: dict[str, Any] | None = None,
                 info_rows: list[tuple[str, str]] | None = None, parent=None):
        super().__init__(parent)
        self.fields = list(fields)
        self._values = dict(values or {})
        self._widgets: dict[str, QWidget] = {}
        self._getters: dict[str, Any] = {}
        self._rows: dict[str, tuple[QWidget | None, QWidget]] = {}
        self._info_labels: dict[str, QLabel] = {}
        self._info_rows = list(info_rows or [])
        self._updating = False

        lay = QFormLayout(self)
        lay.setContentsMargins(10, 4, 10, 10)
        lay.setHorizontalSpacing(10)
        lay.setVerticalSpacing(6)
        lay.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        lay.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self._layout = lay

        for fd in self.fields:
            key = fd["key"]
            kind = fd.get("kind", "float")
            val = self._values.get(key, fd.get("default"))
            if kind == "bool":
                w = QCheckBox(fd["label"])
                w.setChecked(bool(val))
                w.toggled.connect(lambda checked, k=key: self._emit(k, bool(checked)))
                lay.addRow(w)
                self._rows[key] = (None, w)
                self._widgets[key] = w
                self._getters[key] = lambda w=w: bool(w.isChecked())
                if fd.get("tooltip"):
                    w.setToolTip(fd["tooltip"])
                continue

            label = QLabel(fd["label"])
            if kind == "info":
                w = QLabel(str(val if val is not None else ""))
                w.setObjectName("InfoValue")
                w.setWordWrap(True)
                w.setTextInteractionFlags(Qt.TextSelectableByMouse)
                lay.addRow(label, w)
                self._rows[key] = (label, w)
                self._widgets[key] = w
                self._getters[key] = lambda w=w: w.text()
                self._info_labels[key] = w
                continue

            if kind == "choice":
                w = QComboBox()
                choices = fd.get("choices") or []
                for cv, cl in choices:
                    w.addItem(str(cl), cv)
                idx = w.findData(val)
                if idx < 0 and w.count() > 0:
                    idx = 0
                if idx >= 0:
                    w.setCurrentIndex(idx)
                w.currentIndexChanged.connect(lambda _i, k=key, ww=w: self._emit(k, ww.currentData()))
                self._getters[key] = lambda w=w: w.currentData()
            elif kind == "int":
                w = QSpinBox()
                mn = fd.get("min")
                mx = fd.get("max")
                w.setRange(int(mn) if mn is not None else -10**7, int(mx) if mx is not None else 10**7)
                w.setKeyboardTracking(False)
                try:
                    w.setValue(int(round(float(val))))
                except Exception:
                    w.setValue(int(fd.get("default", 0)))
                if fd.get("unit"):
                    w.setSuffix(f" {fd['unit']}")
                w.valueChanged.connect(lambda v, k=key: self._emit(k, int(v)))
                self._getters[key] = lambda w=w: int(w.value())
            else:  # float
                w = QDoubleSpinBox()
                mn = fd.get("min")
                mx = fd.get("max")
                w.setDecimals(int(fd.get("decimals", 3) or 3))
                w.setRange(float(mn) if mn is not None else -1e9, float(mx) if mx is not None else 1e9)
                step = fd.get("step")
                if step is None:
                    step = 10.0 ** (-int(fd.get("decimals", 3) or 3))
                w.setSingleStep(float(step))
                w.setKeyboardTracking(False)
                try:
                    w.setValue(float(val))
                except Exception:
                    w.setValue(float(fd.get("default", 0.0)))
                if fd.get("unit"):
                    w.setSuffix(f" {fd['unit']}")
                w.valueChanged.connect(lambda v, k=key: self._emit(k, float(v)))
                self._getters[key] = lambda w=w: float(w.value())
            if fd.get("tooltip"):
                w.setToolTip(fd["tooltip"])
                label.setToolTip(fd["tooltip"])
            w.setMinimumWidth(90)
            lay.addRow(label, w)
            self._rows[key] = (label, w)
            self._widgets[key] = w

    def _emit(self, key: str, value) -> None:
        if self._updating:
            return
        self._values[key] = value
        self.changed.emit(key, value)

    def set_values(self, values: dict[str, Any]) -> None:
        self._updating = True
        try:
            for key, w in self._widgets.items():
                if key not in values:
                    continue
                v = values[key]
                if isinstance(w, QCheckBox):
                    w.setChecked(bool(v))
                elif isinstance(w, QComboBox):
                    idx = w.findData(v)
                    if idx >= 0:
                        w.setCurrentIndex(idx)
                elif isinstance(w, QSpinBox):
                    try:
                        w.setValue(int(round(float(v))))
                    except Exception:
                        pass
                elif isinstance(w, QDoubleSpinBox):
                    try:
                        w.setValue(float(v))
                    except Exception:
                        pass
                elif isinstance(w, QLabel):
                    w.setText(str(v))
                self._values[key] = v
        finally:
            self._updating = False

    def set_choices(self, key: str, choices: list[tuple[Any, str]], value=None) -> None:
        w = self._widgets.get(key)
        if not isinstance(w, QComboBox):
            return
        self._updating = True
        try:
            w.clear()
            for cv, cl in choices:
                w.addItem(str(cl), cv)
            if value is not None:
                idx = w.findData(value)
                if idx >= 0:
                    w.setCurrentIndex(idx)
        finally:
            self._updating = False

    def update_info(self, rows: list[tuple[str, str]]) -> None:
        """Обновляет строки-справку (kind=info) по порядку/ключу."""
        self._updating = True
        try:
            for row in rows:
                if isinstance(row, tuple) and len(row) == 2:
                    key, text = row
                    if key in self._info_labels:
                        self._info_labels[key].setText(str(text))
            # если строки заданы без ключей — по порядку info-полей
        finally:
            self._updating = False

    def set_visible_keys(self, keys: set[str] | None) -> None:
        for key, (label, w) in self._rows.items():
            vis = True if keys is None else (key in keys)
            w.setVisible(vis)
            if label is not None:
                label.setVisible(vis)

    def values(self) -> dict[str, Any]:
        out = {}
        for key, getter in self._getters.items():
            if key in self._info_labels:
                continue
            try:
                out[key] = getter()
            except Exception:
                pass
        return out
