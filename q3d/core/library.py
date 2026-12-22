"""Библиотека типовых параметрических деталей (все размеры в мм)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

from . import geom as g
from . import gear as gear_mod


def _pos(name: str, value: float, label: str = "") -> float:
    if value is None:
        raise g.GeometryError(f"Не задан параметр «{label or name}»")
    if value <= 0:
        raise g.GeometryError(f"Параметр «{label or name}» должен быть больше нуля")
    return float(value)


def _plate(p: dict[str, Any]):
    L = _pos("L", p["L"], "Длина")
    W = _pos("W", p["W"], "Ширина")
    T = _pos("T", p["T"], "Толщина")
    hd = float(p.get("hole_d", 0.0))
    m = float(p.get("margin", 10.0))
    if hd > 0:
        if hd >= min(L, W):
            raise g.GeometryError("Диаметр отверстий больше габаритов пластины")
        if m <= 0:
            raise g.GeometryError("Отступ отверстий от края должен быть больше нуля")
        if 2 * m >= min(L, W):
            raise g.GeometryError("Отступ отверстий слишком велик для размеров пластины")
        if m - hd / 2 <= 0:
            raise g.GeometryError("Отверстия выходят за край пластины: увеличьте отступ или уменьшите диаметр")
    plate = g.make_box(L, W, T, origin=(-L / 2.0, -W / 2.0, 0.0))
    if hd > 0:
        hx, hy = L / 2.0 - m, W / 2.0 - m
        for sx in (-1, 1):
            for sy in (-1, 1):
                hole = g.make_cylinder(hd / 2.0, T + 2.0, origin=(sx * hx, sy * hy, -1.0))
                plate = g.boolean(plate, hole, "cut")
    return plate


def _flange(p: dict[str, Any]):
    D = _pos("D", p["D"], "Наружный диаметр")
    d = _pos("d", p["d"], "Диаметр отверстия")
    T = _pos("T", p["T"], "Толщина")
    n = int(p.get("n", 0))
    Dbc = float(p.get("Dbc", 0.0))
    dbolt = float(p.get("dbolt", 0.0))
    Dhub = float(p.get("Dhub", 0.0))
    Hhub = float(p.get("Hhub", 0.0))
    if d >= D:
        raise g.GeometryError("Отверстие должно быть меньше наружного диаметра")
    if Dhub > 0 and Hhub > 0:
        if Dhub <= d:
            raise g.GeometryError("Диаметр ступицы должен быть больше отверстия")
    elif Hhub > 0 and Dhub <= 0:
        raise g.GeometryError("Задайте диаметр ступицы (или обнулите её высоту)")
    total_h = T + (Hhub if Dhub > 0 and Hhub > 0 else 0.0)
    solid = g.make_cylinder(D / 2.0, T)
    if Dhub > 0 and Hhub > 0:
        solid = g.boolean(solid, g.make_cylinder(Dhub / 2.0, Hhub, origin=(0, 0, T)), "add")
    solid = g.boolean(solid, g.make_cylinder(d / 2.0, total_h + 2.0, origin=(0, 0, -1.0)), "cut")
    if n > 0 and dbolt > 0:
        if Dbc <= 0:
            raise g.GeometryError("Задайте диаметр болтовой окружности")
        if Dbc + dbolt > D:
            raise g.GeometryError("Болтовые отверстия выходят за наружный диаметр")
        if Dbc - dbolt <= d:
            raise g.GeometryError("Болтовые отверстия пересекают центральное отверстие")
        if n > 200:
            raise g.GeometryError("Слишком много болтовых отверстий")
        for i in range(n):
            ang = 2.0 * math.pi * i / n
            x, y = Dbc / 2.0 * math.cos(ang), Dbc / 2.0 * math.sin(ang)
            hole = g.make_cylinder(dbolt / 2.0, total_h + 2.0, origin=(x, y, -1.0))
            solid = g.boolean(solid, hole, "cut")
    return solid


def _bushing(p: dict[str, Any]):
    D = _pos("D", p["D"], "Наружный диаметр")
    d = _pos("d", p["d"], "Внутренний диаметр")
    L = _pos("L", p["L"], "Длина")
    if d >= D:
        raise g.GeometryError("Внутренний диаметр должен быть меньше наружного")
    solid = g.make_cylinder(D / 2.0, L)
    return g.boolean(solid, g.make_cylinder(d / 2.0, L + 2.0, origin=(0, 0, -1.0)), "cut")


def _shaft_step(p: dict[str, Any]):
    d1 = _pos("d1", p["d1"], "Диаметр 1")
    L1 = _pos("L1", p["L1"], "Длина 1")
    d2 = _pos("d2", p["d2"], "Диаметр 2")
    L2 = _pos("L2", p["L2"], "Длина 2")
    s = g.make_cylinder(d1 / 2.0, L1)
    s = g.boolean(s, g.make_cylinder(d2 / 2.0, L2, origin=(0, 0, L1)), "add")
    return s


def _angle(p: dict[str, Any]):
    A = _pos("A", p["A"], "Полка A")
    B = _pos("B", p["B"], "Полка B")
    t = _pos("t", p["t"], "Толщина")
    L = _pos("L", p["L"], "Длина")
    if t >= A or t >= B:
        raise g.GeometryError("Толщина должна быть меньше обеих полок")
    s = g.make_box(A, L, t)
    s = g.boolean(s, g.make_box(t, L, B - t, origin=(0, 0, t)), "add")
    return s


def _channel(p: dict[str, Any]):
    H = _pos("H", p["H"], "Высота")
    W = _pos("W", p["W"], "Ширина")
    s = _pos("s", p["s"], "Толщина стенки")
    L = _pos("L", p["L"], "Длина")
    if 2 * s >= H:
        raise g.GeometryError("Толщина стенки слишком велика для высоты швеллера")
    if s >= W:
        raise g.GeometryError("Толщина стенки должна быть меньше ширины полки")
    web = g.make_box(s, L, H)
    fl1 = g.make_box(W - s, L, s, origin=(s, 0, 0))
    fl2 = g.make_box(W - s, L, s, origin=(s, 0, H - s))
    return g.boolean(g.boolean(web, fl1, "add"), fl2, "add")


def _housing(p: dict[str, Any]):
    L = _pos("L", p["L"], "Длина")
    W = _pos("W", p["W"], "Ширина")
    H = _pos("H", p["H"], "Высота")
    s = _pos("s", p["s"], "Толщина стенки")
    if 2 * s >= min(L, W):
        raise g.GeometryError("Толщина стенки слишком велика для габаритов корпуса")
    if s >= H:
        raise g.GeometryError("Толщина стенки должна быть меньше высоты")
    outer = g.make_box(L, W, H)
    inner = g.make_box(L - 2 * s, W - 2 * s, H - s + 1.0, origin=(s, s, s))
    return g.boolean(outer, inner, "cut")


def _bracket(p: dict[str, Any]):
    L = _pos("L", p["L"], "Длина основания")
    W = _pos("W", p["W"], "Ширина")
    T = _pos("T", p["T"], "Толщина")
    H = _pos("H", p["H"], "Высота стенки")
    if T >= L or T >= W or T >= H:
        raise g.GeometryError("Толщина должна быть меньше остальных размеров")
    base = g.make_box(L, W, T)
    wall = g.make_box(T, W, H, origin=(0, 0, T))
    solid = g.boolean(base, wall, "add")
    # ребро жёсткости (треугольная призма)
    try:
        rib_t = max(1.0, T * 0.8)
        rib_len = max(T + 2.0, L * 0.45)
        rib_h = max(T + 2.0, H * 0.75)
        pts = [(T, 0.0), (min(L, T + rib_len), 0.0), (T, min(H, rib_h))]
        face = g.make_polygon_face(pts, "XZ")
        rib = g.extrude_face(face, 0, rib_t, 0)
        rib = g.move(rib, 0, (W - rib_t) / 2.0, T)
        solid = g.boolean(solid, rib, "add")
    except Exception:
        pass
    return solid


@dataclass
class LibraryPart:
    key: str
    title: str
    description: str
    fields: list[dict[str, Any]]
    build: Callable[[dict[str, Any]], Any]
    _cache: dict = field(default_factory=dict, repr=False)

    def defaults(self) -> dict[str, Any]:
        return {f["key"]: f["default"] for f in self.fields}


def _f(key: str, label: str, default: float, minimum: float = 0.0, maximum: float = 1e6, unit: str = "мм") -> dict:
    return {"key": key, "label": label, "kind": "float", "default": default, "min": minimum, "max": maximum, "unit": unit}


def _i(key: str, label: str, default: int, minimum: int = 0, maximum: int = 1000) -> dict:
    return {"key": key, "label": label, "kind": "int", "default": default, "min": minimum, "max": maximum, "unit": ""}


LIBRARY: dict[str, LibraryPart] = {}


def _reg(part: LibraryPart):
    LIBRARY[part.key] = part


_reg(LibraryPart(
    "plate", "Пластина с отверстиями",
    "Прямоугольная пластина с четырьмя крепёжными отверстиями по углам.",
    [
        _f("L", "Длина (X)", 100.0, 5.0),
        _f("W", "Ширина (Y)", 60.0, 5.0),
        _f("T", "Толщина", 8.0, 0.5),
        _f("hole_d", "Диаметр отверстий (0 — без отверстий)", 6.0, 0.0),
        _f("margin", "Отступ центра отверстия от края", 10.0, 0.0),
    ],
    _plate,
))
_reg(LibraryPart(
    "flange", "Фланец",
    "Круглый фланец с центральным отверстием, болтовой окружностью и ступицей.",
    [
        _f("D", "Наружный диаметр", 120.0, 5.0),
        _f("d", "Диаметр отверстия", 40.0, 1.0),
        _f("T", "Толщина диска", 12.0, 1.0),
        _i("n", "Число болтовых отверстий", 6, 0, 64),
        _f("Dbc", "Диаметр болтовой окружности", 90.0, 1.0),
        _f("dbolt", "Диаметр болтовых отверстий", 10.0, 0.0),
        _f("Dhub", "Диаметр ступицы (0 — нет)", 60.0, 0.0),
        _f("Hhub", "Высота ступицы", 15.0, 0.0),
    ],
    _flange,
))
_reg(LibraryPart(
    "bushing", "Втулка",
    "Полый цилиндр (втулка, кольцо).",
    [
        _f("D", "Наружный диаметр", 40.0, 2.0),
        _f("d", "Внутренний диаметр", 25.0, 1.0),
        _f("L", "Длина", 30.0, 1.0),
    ],
    _bushing,
))
_reg(LibraryPart(
    "shaft_step", "Вал ступенчатый",
    "Два соосных цилиндра разного диаметра.",
    [
        _f("d1", "Диаметр 1", 20.0, 1.0),
        _f("L1", "Длина 1", 50.0, 1.0),
        _f("d2", "Диаметр 2", 30.0, 1.0),
        _f("L2", "Длина 2", 30.0, 1.0),
    ],
    _shaft_step,
))
_reg(LibraryPart(
    "angle", "Уголок",
    "Равнополочный/неравнополочный уголок из двух полок.",
    [
        _f("A", "Полка A (по X)", 60.0, 4.0),
        _f("B", "Полка B (по Z)", 40.0, 4.0),
        _f("t", "Толщина", 6.0, 1.0),
        _f("L", "Длина", 80.0, 4.0),
    ],
    _angle,
))
_reg(LibraryPart(
    "channel", "Швеллер",
    "П-образный профиль (стенка + две полки) длиной L.",
    [
        _f("H", "Высота", 100.0, 10.0),
        _f("W", "Ширина полки", 50.0, 5.0),
        _f("s", "Толщина стенки и полок", 5.0, 1.0),
        _f("L", "Длина", 200.0, 1.0),
    ],
    _channel,
))
_reg(LibraryPart(
    "housing", "Корпус (коробка)",
    "Открытая сверху коробка с заданной толщиной стенки и дна.",
    [
        _f("L", "Длина", 120.0, 5.0),
        _f("W", "Ширина", 80.0, 5.0),
        _f("H", "Высота", 50.0, 5.0),
        _f("s", "Толщина стенки", 4.0, 0.5),
    ],
    _housing,
))
_reg(LibraryPart(
    "bracket", "Кронштейн",
    "Основание с вертикальной стенкой и ребром жёсткости.",
    [
        _f("L", "Длина основания", 80.0, 10.0),
        _f("W", "Ширина", 50.0, 10.0),
        _f("T", "Толщина основания и стенки", 6.0, 1.0),
        _f("H", "Высота стенки", 60.0, 5.0),
    ],
    _bracket,
))

# Дополнительная карточка «Шестерня» открывает генератор (см. UI)
GEAR_LIBRARY_KEY = "gear"
