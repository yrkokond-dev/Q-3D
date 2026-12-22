"""Типы фич, их параметры (для авто-форм свойств), построение и дерево."""
from __future__ import annotations

import base64
import math
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from . import geom as g
from . import gear as gear_mod
from . import library as lib

MODES = [("new", "Новое тело"), ("add", "Добавить (объединить)"), ("cut", "Вырезать"), ("intersect", "Пересечение")]


def default_placement() -> dict[str, Any]:
    return {"dx": 0.0, "dy": 0.0, "dz": 0.0, "rx": 0.0, "ry": 0.0, "rz": 0.0, "scale": 1.0, "mirror": ""}


def normalize_placement(pl: dict[str, Any] | None) -> dict[str, Any]:
    out = default_placement()
    if pl:
        for k in ("dx", "dy", "dz", "rx", "ry", "rz", "scale"):
            if k in pl and pl[k] is not None:
                try:
                    out[k] = float(pl[k])
                except (TypeError, ValueError):
                    pass
        m = pl.get("mirror", "")
        out["mirror"] = m if m in ("X", "Y", "Z") else ""
    if not (out["scale"] > 0):
        out["scale"] = 1.0
    return out


def placement_is_identity(pl: dict[str, Any] | None) -> bool:
    n = normalize_placement(pl)
    return (
        abs(n["dx"]) + abs(n["dy"]) + abs(n["dz"]) + abs(n["rx"]) + abs(n["ry"]) + abs(n["rz"]) < 1e-9
        and abs(n["scale"] - 1.0) < 1e-9 and not n["mirror"]
    )


def placement_badge(pl: dict[str, Any] | None) -> str:
    n = normalize_placement(pl)
    parts = []
    if abs(n["dx"]) + abs(n["dy"]) + abs(n["dz"]) > 1e-9:
        parts.append(f"Δ {_fmt(n['dx'])}, {_fmt(n['dy'])}, {_fmt(n['dz'])}")
    if abs(n["rx"]) + abs(n["ry"]) + abs(n["rz"]) > 1e-9:
        parts.append(f"R {_fmt(n['rx'])}°, {_fmt(n['ry'])}°, {_fmt(n['rz'])}°")
    if abs(n["scale"] - 1.0) > 1e-9:
        parts.append(f"×{_fmt(n['scale'])}")
    if n["mirror"]:
        parts.append(f"зеркало {n['mirror']}")
    return " · ".join(parts)


def fld(key, label, default, kind="float", unit="мм", minimum=None, maximum=None, step=None,
        choices=None, decimals=3, tooltip="") -> dict[str, Any]:
    return {
        "key": key, "label": label, "default": default, "kind": kind, "unit": unit,
        "min": minimum, "max": maximum, "step": step, "choices": choices,
        "decimals": decimals, "tooltip": tooltip,
    }


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


# ----------------------------------------------------------------------------
# Эскиз: построение граней из примитивов
# ----------------------------------------------------------------------------

def sketch_faces(plane: str, entities: list[dict[str, Any]]):
    faces = []
    loose: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for e in entities or []:
        t = e.get("type")
        try:
            if t == "rect":
                x1, y1 = float(e["p1"][0]), float(e["p1"][1])
                x2, y2 = float(e["p2"][0]), float(e["p2"][1])
                xa, xb = min(x1, x2), max(x1, x2)
                ya, yb = min(y1, y2), max(y1, y2)
                if xb - xa < 1e-6 or yb - ya < 1e-6:
                    raise g.GeometryError("Прямоугольник вырожден (нулевая сторона)")
                faces.append(g.make_polygon_face([(xa, ya), (xb, ya), (xb, yb), (xa, yb)], plane))
            elif t == "circle":
                c, r = e["c"], float(e["r"])
                if r <= 0:
                    raise g.GeometryError("Радиус окружности должен быть больше нуля")
                faces.append(g.make_circle_face(float(c[0]), float(c[1]), r, plane))
            elif t == "poly":
                c = e["c"]
                r = float(e["r"])
                n = int(e.get("n", 6))
                rot = math.radians(float(e.get("rot", 0.0)))
                if n < 3:
                    raise g.GeometryError("У многоугольника должно быть не менее 3 сторон")
                if r <= 0:
                    raise g.GeometryError("Радиус многоугольника должен быть больше нуля")
                pts = [
                    (float(c[0]) + r * math.cos(rot + 2 * math.pi * i / n), float(c[1]) + r * math.sin(rot + 2 * math.pi * i / n))
                    for i in range(n)
                ]
                faces.append(g.make_polygon_face(pts, plane))
            elif t == "line":
                p1 = (float(e["p1"][0]), float(e["p1"][1]))
                p2 = (float(e["p2"][0]), float(e["p2"][1]))
                if _dist(p1, p2) < 1e-6:
                    continue
                loose.append((p1, p2))
        except g.GeometryError:
            raise
        except Exception as ex:
            raise g.GeometryError(f"Некорректная сущность эскиза: {ex}")

    # Замкнутые цепочки из отрезков
    segs = list(loose)
    while segs:
        a, b = segs.pop(0)
        pts = [a, b]
        while True:
            end = pts[-1]
            found = False
            for i, (s1, s2) in enumerate(segs):
                if _dist(s1, end) < 1e-5:
                    pts.append(s2)
                    segs.pop(i)
                    found = True
                    break
                if _dist(s2, end) < 1e-5:
                    pts.append(s1)
                    segs.pop(i)
                    found = True
                    break
            if not found:
                break
        if len(pts) >= 4 and _dist(pts[0], pts[-1]) < 1e-4:
            poly = pts[:-1]
            # убираем возможные дубли подряд
            clean = []
            for pt in poly:
                if not clean or _dist(clean[-1], pt) > 1e-6:
                    clean.append(pt)
            if len(clean) >= 3:
                faces.append(g.make_polygon_face(clean, plane))
    return faces


# ----------------------------------------------------------------------------
# Обработчики фич
# ----------------------------------------------------------------------------

@dataclass
class MeshResult:
    points: np.ndarray
    triangles: np.ndarray


@dataclass
class Handler:
    title: str
    fields: Any                      # list[dict] | Callable[[Document, Feature], list[dict]]
    build: Callable[[Any, Any], Any]  # (doc, feature) -> shape | MeshResult | None
    supports_mode: bool = True
    info: Callable[[Any, Any], list[tuple[str, str]]] | None = None
    warnings: Callable[[Any, Any], list[str]] | None = None
    tree_info: Callable[[Any], str] | None = None
    editable_geometry: bool = False

    def get_fields(self, doc, feature) -> list[dict[str, Any]]:
        if callable(self.fields):
            return self.fields(doc, feature)
        return list(self.fields)

    def defaults(self, doc=None, feature=None) -> dict[str, Any]:
        d = {}
        for f in self.get_fields(doc, feature):
            if f["kind"] == "info":
                continue
            d[f["key"]] = f["default"]
        return d


def _fmt(x: float) -> str:
    s = f"{x:.3f}".rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


def _build_box(doc, f):
    p = f.params
    lx, ly, lz = float(p["lx"]), float(p["ly"]), float(p["lz"])
    return g.make_box(lx, ly, lz, origin=(-lx / 2.0, -ly / 2.0, 0.0))


def _build_cylinder(doc, f):
    p = f.params
    d, h = float(p["d"]), float(p["h"])
    return g.make_cylinder(d / 2.0, h, origin=(0, 0, 0))


def _build_sphere(doc, f):
    return g.make_sphere(float(f.params["d"]) / 2.0, (0, 0, 0))


def _build_cone(doc, f):
    p = f.params
    d1, d2, h = float(p["d1"]), float(p["d2"]), float(p["h"])
    if d1 <= 0 and d2 <= 0:
        raise g.GeometryError("Хотя бы один диаметр конуса должен быть больше нуля")
    return g.make_cone(d1 / 2.0, d2 / 2.0, h)


def _build_torus(doc, f):
    p = f.params
    d, dw = float(p["d"]), float(p["d_minor"])
    return g.make_torus(d / 2.0, dw / 2.0)


def _build_sketch(doc, f):
    ents = f.params.get("entities", [])
    if not ents:
        raise g.GeometryError("Эскиз пуст: добавьте линии, прямоугольник или окружность")
    if not sketch_faces(f.params.get("plane", "XY"), ents):
        raise g.GeometryError("В эскизе нет замкнутого контура (отрезки должны образовать замкнутую фигуру)")
    return None


def _sketch_choices(doc, f):
    out = []
    if doc is not None:
        for s in doc.features:
            if s.type == "sketch":
                n = len(s.params.get("entities", []))
                out.append((s.id, f"{s.name} ({s.params.get('plane', 'XY')}, объектов: {n})"))
    return out


def _build_extrude(doc, f):
    sk = doc.get_feature(f.params.get("sketch_id"))
    if sk is None or sk.type != "sketch":
        raise g.GeometryError("Не выбран эскиз для выдавливания")
    if sk.id in doc.suppressed:
        raise g.GeometryError("Эскиз подавлен")
    plane = sk.params.get("plane", "XY")
    faces = sketch_faces(plane, sk.params.get("entities", []))
    if not faces:
        raise g.GeometryError("В эскизе нет замкнутого контура")
    dist = float(f.params.get("dist", 10.0))
    if dist <= 0:
        raise g.GeometryError("Расстояние выдавливания должно быть больше нуля")
    en = g.PLANES[plane][3]
    sym = bool(f.params.get("symmetric", False))
    off = -dist / 2.0 if sym else 0.0
    solids = []
    for face in faces:
        if off:
            face = g.move(face, en[0] * off, en[1] * off, en[2] * off)
        solids.append(g.extrude_face(face, en[0] * dist, en[1] * dist, en[2] * dist))
    res = solids[0]
    for s in solids[1:]:
        res = g.boolean(res, s, "add")
    return res


def _build_gear(doc, f):
    return gear_mod.build_gear(f.params)


def _gear_warnings(doc, f):
    return gear_mod.gear_derived(f.params)[2]


def _gear_info(doc, f):
    rows = gear_mod.info_rows(f.params)
    _d, errors, _w = gear_mod.gear_derived(f.params)
    return rows + [("Ошибка", e) for e in errors]


def _gear_choices(doc, f):
    out = []
    if doc is not None:
        for s in doc.features:
            if s.type == "gear":
                p = s.params
                out.append((s.id, f"{s.name}: m={_fmt(float(p.get('m', 0)))}, z={int(p.get('z', 0))}"))
    return out


def _build_shaft(doc, f):
    gear_f = doc.get_feature(f.params.get("gear_id"))
    if gear_f is None or gear_f.type != "gear":
        raise g.GeometryError("Не выбрана шестерня, по отверстию которой строится вал")
    return gear_mod.build_shaft(f.params, gear_f.params)


def _shaft_info(doc, f):
    gear_f = doc.get_feature(f.params.get("gear_id"))
    if gear_f is None:
        return []
    prof = gear_mod.bore_profile(gear_f.params)
    cl = float(f.params.get("clearance", 0.0))
    if prof["type"] == "round":
        d = prof["d"] - 2 * cl
        return [("Сечение вала", "круглое"), ("Диаметр вала", f"{d:.3f} мм"), ("Зазор на сторону", f"{cl:.3f} мм")]
    return [
        ("Сечение вала", "плюсовое «+»"),
        ("Габарит A вала", f"{prof['a'] - 2 * cl:.3f} мм"),
        ("Толщина луча b", f"{prof['b'] - 2 * cl:.3f} мм"),
        ("Зазор на сторону", f"{cl:.3f} мм"),
    ]


def _library_fields(doc, f):
    opts = [(k, part.title) for k, part in lib.LIBRARY.items()]
    fields = [fld("part", "Тип детали", "plate", kind="choice", unit="", choices=opts)]
    part = lib.LIBRARY.get(f.params.get("part", "plate")) if f is not None else None
    if part is None:
        part = next(iter(lib.LIBRARY.values()))
    for pf in part.fields:
        f2 = dict(pf)
        f2["key"] = "v_" + pf["key"]
        f2["default"] = f.params.get("v_" + pf["key"], pf["default"]) if f is not None else pf["default"]
        fields.append(f2)
    return fields


def _build_library(doc, f):
    key = f.params.get("part", "plate")
    part = lib.LIBRARY.get(key)
    if part is None:
        raise g.GeometryError("Неизвестный тип детали библиотеки")
    vals = {}
    for pf in part.fields:
        vals[pf["key"]] = f.params.get("v_" + pf["key"], pf["default"])
    return part.build(vals)


def _build_import_step(doc, f):
    text = f.params.get("brep", "")
    if not text:
        raise g.GeometryError("Импортированное тело не содержит геометрии")
    return g.brep_from_text(text)


def _build_import_stl(doc, f):
    try:
        pts = np.frombuffer(base64.b64decode(f.params["points_b64"]), dtype=np.float32).reshape(-1, 3).copy()
        tris = np.frombuffer(base64.b64decode(f.params["tris_b64"]), dtype=np.int32).reshape(-1, 3).copy()
    except Exception as ex:
        raise g.GeometryError(f"Повреждённые данные STL: {ex}")
    if len(tris) == 0:
        raise g.GeometryError("STL-файл не содержит треугольников")
    return MeshResult(pts, tris)


def _fmt_import_step(doc, f):
    return f.params.get("filename", "STEP")


def _fmt_import_stl(doc, f):
    return f.params.get("filename", "STL")


def _fmt_sketch(doc, f):
    ents = f.params.get("entities", [])
    return f"плоскость {f.params.get('plane', 'XY')}, объектов: {len(ents)}"


def _fmt_extrude(doc, f):
    return f"h={_fmt(float(f.params.get('dist', 0)))} мм"


HANDLERS: dict[str, Handler] = {
    "box": Handler(
        "Параллелепипед",
        [
            fld("lx", "Длина (X)", 60.0, minimum=0.1, step=1.0),
            fld("ly", "Ширина (Y)", 40.0, minimum=0.1, step=1.0),
            fld("lz", "Высота (Z)", 30.0, minimum=0.1, step=1.0),
        ],
        _build_box,
        tree_info=lambda f: f"{_fmt(float(f.params.get('lx', 0)))}×{_fmt(float(f.params.get('ly', 0)))}×{_fmt(float(f.params.get('lz', 0)))}",
    ),
    "cylinder": Handler(
        "Цилиндр",
        [
            fld("d", "Диаметр", 30.0, minimum=0.1, step=1.0),
            fld("h", "Высота", 50.0, minimum=0.1, step=1.0),
        ],
        _build_cylinder,
        tree_info=lambda f: f"Ø{_fmt(float(f.params.get('d', 0)))}×{_fmt(float(f.params.get('h', 0)))}",
    ),
    "sphere": Handler(
        "Сфера",
        [fld("d", "Диаметр", 30.0, minimum=0.1, step=1.0)],
        _build_sphere,
        tree_info=lambda f: f"Ø{_fmt(float(f.params.get('d', 0)))}",
    ),
    "cone": Handler(
        "Конус",
        [
            fld("d1", "Диаметр нижний", 40.0, minimum=0.0, step=1.0),
            fld("d2", "Диаметр верхний (0 — острый)", 15.0, minimum=0.0, step=1.0),
            fld("h", "Высота", 40.0, minimum=0.1, step=1.0),
        ],
        _build_cone,
        tree_info=lambda f: f"Ø{_fmt(float(f.params.get('d1', 0)))}/Ø{_fmt(float(f.params.get('d2', 0)))}×{_fmt(float(f.params.get('h', 0)))}",
    ),
    "torus": Handler(
        "Тор",
        [
            fld("d", "Наружный диаметр (по центрам)", 50.0, minimum=0.2, step=1.0),
            fld("d_minor", "Диаметр сечения", 10.0, minimum=0.1, step=1.0),
        ],
        _build_torus,
        tree_info=lambda f: f"Ø{_fmt(float(f.params.get('d', 0)))}/{_fmt(float(f.params.get('d_minor', 0)))}",
    ),
    "sketch": Handler(
        "Эскиз",
        lambda doc, f: [fld("plane", "Плоскость", "XY", kind="choice", unit="", choices=[("XY", "XY (сверху)"), ("XZ", "XZ (спереди)"), ("YZ", "YZ (справа)")])],
        _build_sketch,
        supports_mode=False,
        tree_info=_fmt_sketch,
        editable_geometry=True,
    ),
    "extrude": Handler(
        "Выдавливание",
        lambda doc, f: [
            fld("sketch_id", "Эскиз", "", kind="choice", unit="", choices=_sketch_choices(doc, f)),
            fld("dist", "Расстояние", 20.0, minimum=0.001, step=1.0),
            fld("symmetric", "Симметрично (в обе стороны)", False, kind="bool", unit=""),
        ],
        _build_extrude,
        tree_info=_fmt_extrude,
    ),
    "gear": Handler(
        "Шестерня",
        [
            fld("tooth_type", "Тип зубьев", "spur", kind="choice", unit="", choices=[("spur", "Прямозубая"), ("helical", "Косозубая")]),
            fld("m", "Модуль (нормальный)", 2.0, minimum=0.1, step=0.25, decimals=3),
            fld("z", "Число зубьев z", 20, kind="int", unit="", minimum=6, maximum=400),
            fld("alpha", "Угол профиля α", 20.0, unit="°", minimum=10.0, maximum=35.0, step=0.5, decimals=2),
            fld("x", "Коэффициент смещения x", 0.0, unit="", minimum=-1.0, maximum=1.0, step=0.05, decimals=3),
            fld("beta", "Угол наклона β", 0.0, unit="°", minimum=0.0, maximum=44.9, step=1.0, decimals=2),
            fld("hand", "Направление наклона", "R", kind="choice", unit="", choices=[("R", "Правое"), ("L", "Левое")]),
            fld("width", "Ширина венца b", 20.0, minimum=0.1, step=1.0),
            fld("bore_type", "Отверстие под вал", "round", kind="choice", unit="", choices=[("round", "Круглое"), ("plus", "Плюсовое «+»")]),
            fld("bore_d", "Диаметр отверстия d", 10.0, minimum=0.1, step=1.0),
            fld("plus_a", "Плюс: габарит A", 14.0, minimum=0.1, step=1.0),
            fld("plus_b", "Плюс: толщина луча b", 4.0, minimum=0.1, step=0.5),
            fld("plus_r", "Плюс: радиус углов r", 0.8, minimum=0.0, step=0.1, decimals=2),
            fld("plus_angle", "Плюс: поворот", 0.0, unit="°", minimum=-180.0, maximum=180.0, step=5.0, decimals=1),
            fld("hub_d", "Ступица: диаметр (0 — нет)", 0.0, minimum=0.0, step=1.0),
            fld("hub_h", "Ступица: высота", 0.0, minimum=0.0, step=1.0),
            fld("key_on", "Шпоночный паз", False, kind="bool", unit=""),
            fld("key_w", "Паз: ширина", 4.0, minimum=0.1, step=0.5),
            fld("key_t2", "Паз: глубина в ступице t2", 1.8, minimum=0.1, step=0.1, decimals=2),
        ],
        _build_gear,
        info=_gear_info,
        warnings=_gear_warnings,
        tree_info=lambda f: f"m={_fmt(float(f.params.get('m', 0)))}, z={int(f.params.get('z', 0))}"
        + (f", β={_fmt(float(f.params.get('beta', 0)))}°" if f.params.get("tooth_type") == "helical" else "")
        + (", отв. «+»" if f.params.get("bore_type") == "plus" else f", отв. Ø{_fmt(float(f.params.get('bore_d', 0)))}"),
    ),
    "shaft": Handler(
        "Вал по отверстию",
        lambda doc, f: [
            fld("gear_id", "Шестерня", "", kind="choice", unit="", choices=_gear_choices(doc, f)),
            fld("below", "Вылет с нижнего торца", 10.0, minimum=0.0, step=1.0),
            fld("above", "Вылет с верхнего торца", 10.0, minimum=0.0, step=1.0),
            fld("clearance", "Зазор на сторону", 0.05, minimum=0.0, step=0.01, decimals=3),
            fld("chamfer", "Фаска торца (круглый вал)", 0.5, minimum=0.0, step=0.1, decimals=2),
        ],
        _build_shaft,
        supports_mode=False,
        info=_shaft_info,
        tree_info=lambda f: f"вылеты {_fmt(float(f.params.get('below', 0)))}/{_fmt(float(f.params.get('above', 0)))}, зазор {_fmt(float(f.params.get('clearance', 0)))}",
    ),
    "library": Handler(
        "Деталь библиотеки",
        _library_fields,
        _build_library,
        tree_info=lambda f: f.params.get("part_title", lib.LIBRARY.get(f.params.get("part", ""), None).title if f.params.get("part") in lib.LIBRARY else ""),
    ),
    "import_step": Handler(
        "Импорт STEP",
        lambda doc, f: [fld("filename", "Файл", f.params.get("filename", ""), kind="info", unit="")],
        _build_import_step,
        supports_mode=False,
        tree_info=_fmt_import_step,
    ),
    "import_stl": Handler(
        "Импорт STL (сетка)",
        lambda doc, f: [fld("filename", "Файл", f.params.get("filename", ""), kind="info", unit="")],
        _build_import_stl,
        supports_mode=False,
        tree_info=_fmt_import_stl,
    ),
}


@dataclass
class Feature:
    id: str
    type: str
    name: str
    params: dict[str, Any] = field(default_factory=dict)
    mode: str = "new"
    visible: bool = True
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    body_id: str | None = None
    info_rows: list[tuple[str, str]] = field(default_factory=list)
    placement: dict[str, Any] = field(default_factory=default_placement)

    @property
    def handler(self) -> Handler:
        return HANDLERS[self.type]

    @property
    def title(self) -> str:
        return self.handler.title

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "type": self.type, "name": self.name, "mode": self.mode,
            "visible": self.visible, "params": self.params,
            "placement": normalize_placement(self.placement),
        }
