"""Генератор цилиндрических зубчатых колёс (прямозубых и косозубых) и вала по отверстию.

Геометрия — точный эвольвентный профиль (B-сплайны с допуском 1e-7), B-Rep.
Все размеры в мм, углы в градусах.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.gp import gp_Pnt
from OCP.TopoDS import TopoDS

from . import geom as g

GEAR_DEFAULTS: dict[str, Any] = {
    "tooth_type": "spur",       # spur | helical
    "m": 2.0,                   # нормальный модуль, мм
    "z": 20,                    # число зубьев
    "alpha": 20.0,              # угол профиля, град
    "x": 0.0,                   # коэффициент смещения
    "beta": 0.0,                # угол наклона зуба (для helical), град
    "hand": "R",                # направление наклона: R | L
    "width": 20.0,              # ширина венца, мм
    "bore_type": "round",       # round | plus
    "bore_d": 10.0,             # диаметр круглого отверстия
    "plus_a": 14.0,             # габарит плюсового отверстия
    "plus_b": 4.0,              # толщина луча плюсового отверстия
    "plus_r": 0.8,              # радиус внутренних углов плюса
    "plus_angle": 0.0,          # поворот плюса относительно зуба, град
    "hub_d": 0.0,               # диаметр ступицы (0 — без ступицы)
    "hub_h": 0.0,               # высота ступицы над торцом
    "key_on": False,            # шпоночный паз (только для круглого отверстия)
    "key_w": 4.0,               # ширина шпоночного паза
    "key_t2": 1.8,              # глубина паза в ступице
}

SHAFT_DEFAULTS: dict[str, Any] = {
    "gear_index": -1,           # индекс фичи шестерни в документе
    "below": 10.0,              # вылет вала с нижнего торца шестерни, мм
    "above": 10.0,              # вылет вала с верхнего торца шестерни, мм
    "clearance": 0.05,          # зазор на сторону, мм
    "chamfer": 0.5,             # фаска торца (круглый вал), мм
}


def gear_params(**overrides) -> dict[str, Any]:
    p = dict(GEAR_DEFAULTS)
    p.update(overrides)
    return p


def shaft_params(**overrides) -> dict[str, Any]:
    p = dict(SHAFT_DEFAULTS)
    p.update(overrides)
    return p


def _inv(a: float) -> float:
    return math.tan(a) - a


def gear_derived(p: dict[str, Any]) -> tuple[dict[str, float], list[str], list[str]]:
    """Расчёт производных величин. Возвращает (derived, errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []
    d: dict[str, float] = {}
    try:
        m = float(p["m"])
        z = int(p["z"])
        alpha = math.radians(float(p["alpha"]))
        x = float(p["x"])
        beta = math.radians(float(p["beta"])) if p.get("tooth_type") == "helical" else 0.0
        width = float(p["width"])
    except (KeyError, TypeError, ValueError) as e:
        return d, [f"Некорректные параметры шестерни: {e}"], []

    if m <= 0:
        errors.append("Модуль должен быть больше нуля")
    if z < 6:
        errors.append("Число зубьев должно быть не меньше 6")
    if z > 400:
        errors.append("Слишком большое число зубьев (максимум 400)")
    if not (10.0 <= float(p.get("alpha", 20.0)) <= 35.0):
        errors.append("Угол профиля должен быть в пределах 10…35°")
    if not (-1.0 <= x <= 1.0):
        errors.append("Коэффициент смещения x должен быть в пределах −1…1")
    if p.get("tooth_type") == "helical":
        if not (3.0 <= abs(float(p["beta"])) < 45.0):
            errors.append("Угол наклона зуба β должен быть в пределах 3…45°")
    if width <= 0:
        errors.append("Ширина венца должна быть больше нуля")
    if errors:
        return d, errors, warnings

    cosb = math.cos(beta)
    m_t = m / cosb if beta else m
    alpha_t = math.atan(math.tan(alpha) / cosb) if beta else alpha
    r = m_t * z / 2.0
    rb = r * math.cos(alpha_t)
    ha = m * (1.0 + x)
    hf = m * (1.25 - x)
    ra = r + ha
    rf = r - hf
    theta_p = (math.pi / 2.0 + 2.0 * x * math.tan(alpha)) / z
    inv_at = _inv(alpha_t)
    theta_b = theta_p + inv_at
    if rb >= ra - 1e-9:
        errors.append("Вершины зубьев ниже основной окружности: уменьшите x или z")
        return d, errors, warnings
    theta_a = theta_p + inv_at - _inv(math.acos(rb / ra))
    if theta_a <= 0.002:
        errors.append("Зуб заострён (толщина на вершине ≤ 0): уменьшите смещение x или число зубьев")
    if rf <= 0:
        errors.append("Окружность впадин получилась неположительной")
    if rf >= rb:
        if rf >= ra:
            errors.append("Впадины выше вершин: проверьте x")
            theta_root = theta_p
        else:
            theta_root = theta_p + inv_at - _inv(math.acos(rb / rf))
    else:
        theta_root = theta_b
    root_arc = 2.0 * math.pi / z - 2.0 * theta_root
    if root_arc <= 0.001:
        errors.append("Соседние зубья смыкаются во впадине: увеличьте z или уменьшите x")

    # Подрез ножки
    z_min = 2.0 * (1.0 - x) / (math.sin(alpha_t) ** 2)
    if z < z_min and z >= 6:
        x_rec = max(0.0, 1.0 - z * math.sin(alpha_t) ** 2 / 2.0)
        warnings.append(
            f"Возможен подрез ножки зуба: z={z} меньше z_min≈{z_min:.1f}. Рекомендуется смещение x ≥ {x_rec:.2f}"
        )

    d.update({
        "m_t": m_t, "alpha_t_deg": math.degrees(alpha_t),
        "d": 2 * r, "d_a": 2 * ra, "d_f": 2 * rf, "d_b": 2 * rb,
        "ha": ha, "hf": hf, "pitch": math.pi * m_t,
        "r": r, "rb": rb, "ra": ra, "rf": rf,
        "theta_p": theta_p, "theta_b": theta_b, "theta_a": theta_a,
        "theta_root": theta_root, "inv_at": inv_at,
        "z_min": z_min,
    })

    # Отверстие
    bore_type = p.get("bore_type", "round")
    margin = 0.3
    if bore_type == "round":
        bd = float(p.get("bore_d", 0.0))
        if bd <= 0:
            errors.append("Диаметр отверстия должен быть больше нуля")
            bore_r = 0.0
        else:
            bore_r = bd / 2.0
            if bore_r + margin > rf:
                errors.append(
                    f"Отверстие Ø{bd:g} не помещается в тело шестерни (d_f={2*rf:.2f} мм): уменьшите диаметр"
                )
        d["bore_outer_r"] = bore_r
        if p.get("key_on"):
            kw = float(p.get("key_w", 0.0))
            kt = float(p.get("key_t2", 0.0))
            if kw <= 0 or kt <= 0:
                errors.append("Размеры шпоночного паза должны быть больше нуля")
            elif kw >= bd:
                errors.append("Ширина шпоночного паза должна быть меньше диаметра отверстия")
            else:
                far = math.hypot(kw / 2.0, bore_r + kt)
                if far + margin > rf:
                    errors.append("Шпоночный паз выходит за впадины зубьев: уменьшите глубину/ширину или увеличьте модуль")
                d["key_far"] = far
    elif bore_type == "plus":
        pa = float(p.get("plus_a", 0.0))
        pb = float(p.get("plus_b", 0.0))
        pr = float(p.get("plus_r", 0.0))
        if pa <= 0 or pb <= 0:
            errors.append("Размеры плюсового отверстия A и b должны быть больше нуля")
        elif pb >= pa:
            errors.append("Толщина луча b должна быть меньше габарита A")
        else:
            if pr < 0:
                errors.append("Радиус углов плюса не может быть отрицательным")
            elif pr >= (pa - pb) / 2.0 - 1e-6:
                errors.append(f"Радиус углов r должен быть меньше (A−b)/2 = {(pa-pb)/2:.2f} мм")
            far = math.hypot(pa / 2.0, pb / 2.0)
            if far + margin > rf:
                errors.append(
                    f"Плюсовое отверстие {pa:g}×{pb:g} не помещается в тело шестерни (d_f={2*rf:.2f} мм)"
                )
            d["bore_outer_r"] = far
    else:
        errors.append(f"Неизвестный тип отверстия: {bore_type}")

    # Ступица
    hub_d = float(p.get("hub_d", 0.0))
    hub_h = float(p.get("hub_h", 0.0))
    if hub_h < 0 or hub_d < 0:
        errors.append("Размеры ступицы не могут быть отрицательными")
    if hub_h > 0 and hub_d > 0:
        if hub_d / 2.0 <= d.get("bore_outer_r", 0.0) + 0.2:
            errors.append("Диаметр ступицы должен быть больше отверстия")
        d["hub_d"] = hub_d
        d["hub_h"] = hub_h
    elif hub_h > 0 and hub_d <= 0:
        errors.append("Задайте диаметр ступицы (или обнулите её высоту)")

    d["total_height"] = width + (hub_h if hub_d > 0 and hub_h > 0 else 0.0)
    return d, errors, warnings


def plus_points(a: float, b: float, r: float, center=(0.0, 0.0), angle_deg: float = 0.0, segs: int = 24) -> list[tuple[float, float]]:
    """Контур «плюс» (CCW): габарит a, толщина луча b, скругление внутренних углов r."""
    h = b / 2.0
    H = a / 2.0
    pts: list[tuple[float, float]] = []

    def corner(cx: float, cy: float, a0: float, a1: float):
        for i in range(1, segs + 1):
            t = i / segs
            ang = math.radians(a0 + (a1 - a0) * t)
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))

    # правая часть
    pts.append((H, -h))
    pts.append((H, h))
    if r > 0:
        pts.append((h + r, h))
        corner(h + r, h + r, -90.0, -180.0)     # (h+r,h) -> (h,h+r)
    else:
        pts.append((h, h))
    pts.append((h, H))
    pts.append((-h, H))
    if r > 0:
        pts.append((-h, h + r))
        corner(-h - r, h + r, 0.0, -90.0)       # (-h,h+r) -> (-h-r,h)
        pts.append((-h - r, h))
    else:
        pts.append((-h, h))
        pts.append((-h, h))
    pts.append((-H, h))
    pts.append((-H, -h))
    if r > 0:
        pts.append((-h - r, -h))
        corner(-h - r, -h - r, 90.0, 0.0)       # (-h-r,-h) -> (-h,-h-r)
    else:
        pts.append((-h, -h))
    pts.append((-h, -H))
    pts.append((h, -H))
    if r > 0:
        pts.append((h, -h - r))
        corner(h + r, -h - r, 180.0, 90.0)      # (h,-h-r) -> (h+r,-h)
        pts.append((h + r, -h))
    else:
        pts.append((h, -h))
        pts.append((h, -h))
    # поворот и перенос
    ca, sa = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
    out = []
    for x, y in pts:
        xr = x * ca - y * sa + center[0]
        yr = x * sa + y * ca + center[1]
        out.append((xr, yr))
    return out


def _involute_points(phi: float, sign: float, rb: float, t_start: float, t_a: float, theta_p: float, inv_at: float, n: int = 14):
    pts = []
    for i in range(n):
        t = t_start + (t_a - t_start) * i / (n - 1)
        rho = rb * math.sqrt(1.0 + t * t)
        psi = t - math.atan(t)
        th = theta_p + inv_at - psi
        ang = phi + sign * th
        pts.append((rho * math.cos(ang), rho * math.sin(ang), 0.0))
    return pts


def _base_wire(p: dict[str, Any], d: dict[str, float]):
    z = int(p["z"])
    rb, rf, ra = d["rb"], d["rf"], d["ra"]
    theta_p, theta_b, theta_a, theta_root, inv_at = d["theta_p"], d["theta_b"], d["theta_a"], d["theta_root"], d["inv_at"]
    t_a = math.sqrt(max(0.0, (ra / rb) ** 2 - 1.0))
    if rf < rb - 1e-9:
        t_start = 0.0
    else:
        t_start = math.sqrt(max(0.0, (rf / rb) ** 2 - 1.0))
    step = 2.0 * math.pi / z
    edge_list = []
    for k in range(z):
        phi = step * k
        # правая сторона зуба (sign=-1), левая (sign=+1); кривые от впадины к вершине
        pts_r = _involute_points(phi, -1.0, rb, t_start, t_a, theta_p, inv_at)
        pts_l = _involute_points(phi, +1.0, rb, t_start, t_a, theta_p, inv_at)
        e_r = g.make_spline_edge(pts_r)
        e_l = g.make_spline_edge(pts_l)
        e_tip = g.make_arc_edge(ra, phi - theta_a, phi + theta_a)
        e_root = g.make_arc_edge(rf, phi + theta_root, phi + step - theta_root)
        if t_start <= 1e-12 and rf < rb - 1e-9:
            # радиальный участок ниже основной окружности
            pr = rf * math.cos(phi - theta_b), rf * math.sin(phi - theta_b), 0.0
            prb = rb * math.cos(phi - theta_b), rb * math.sin(phi - theta_b), 0.0
            pl = rf * math.cos(phi + theta_b), rf * math.sin(phi + theta_b), 0.0
            plb = rb * math.cos(phi + theta_b), rb * math.sin(phi + theta_b), 0.0
            edge_list += [g.make_line_edge(pr, prb), e_r, e_tip, e_l, g.make_line_edge(plb, pl), e_root]
        elif rf < rb - 1e-9:
            # rf >= rb невозможно при t_start>0; сюда не попадём
            edge_list += [e_r, e_tip, e_l, e_root]
        else:
            edge_list += [e_r, e_tip, e_l, e_root]
    return g.make_wire_from_edges(edge_list)


def _helical_twist_deg(p: dict[str, Any], d: dict[str, float]) -> float:
    beta = math.radians(float(p["beta"]))
    width = float(p["width"])
    twist = width * math.tan(beta) / d["r"]  # радианы
    sign = 1.0 if p.get("hand", "R") == "R" else -1.0
    return math.degrees(twist) * sign


def _gear_tooth_solid(p: dict[str, Any], d: dict[str, float]):
    width = float(p["width"])
    wire = _base_wire(p, d)
    if p.get("tooth_type") == "helical":
        twist = _helical_twist_deg(p, d)
        # число сечений: не более ~9° поворота между сечениями (гладкий лофт)
        n_sec = max(4, min(13, int(math.ceil(abs(twist) / 9.0)) + 1))
        loft = BRepOffsetAPI_ThruSections(True, False, 1e-6)
        loft.CheckCompatibility(False)
        for i in range(n_sec):
            f = i / (n_sec - 1)
            w_i = g.rotate_z(TopoDS.Wire(wire), twist * f)
            w_i = g.move(w_i, 0, 0, width * f)
            loft.AddWire(TopoDS.Wire(w_i))
        loft.Build()
        if not loft.IsDone():
            raise g.GeometryError("Не удалось построить косозубый венец (лофт сечений)")
        solid = loft.Shape()
        if not g.is_solid(solid):
            raise g.GeometryError("Косозубый венец не замкнулся в тело")
        return solid
    face = BRepBuilderAPI_MakeFace(TopoDS.Wire(wire), True)
    if not face.IsDone():
        raise g.GeometryError("Не удалось построить профиль зуба")
    return g.extrude_face(face.Shape(), 0, 0, width)


def bore_profile(p: dict[str, Any]) -> dict[str, Any]:
    """Описание сечения отверстия (используется и для вала)."""
    if p.get("bore_type") == "plus":
        return {
            "type": "plus",
            "a": float(p["plus_a"]), "b": float(p["plus_b"]), "r": float(p["plus_r"]),
            "angle": float(p.get("plus_angle", 0.0)),
        }
    return {"type": "round", "d": float(p["bore_d"])}


def _bore_prism(p: dict[str, Any], d: dict[str, float], z0: float, z1: float):
    prof = bore_profile(p)
    if prof["type"] == "round":
        return g.make_cylinder(prof["d"] / 2.0, z1 - z0, origin=(0, 0, z0))
    pts = plus_points(prof["a"], prof["b"], prof["r"], angle_deg=prof["angle"])
    face = g.make_polygon_face(pts, "XY")
    solid = g.extrude_face(face, 0, 0, z1 - z0)
    return g.move(solid, 0, 0, z0)


def build_gear(p: dict[str, Any]) -> g.TopoDS_Shape:
    d, errors, _warn = gear_derived(p)
    if errors:
        raise g.GeometryError(errors[0])
    width = float(p["width"])
    total_h = d["total_height"]

    solid = _gear_tooth_solid(p, d)

    # ступица
    hub_d = float(p.get("hub_d", 0.0))
    hub_h = float(p.get("hub_h", 0.0))
    if hub_d > 0 and hub_h > 0:
        hub = g.make_cylinder(hub_d / 2.0, hub_h, origin=(0, 0, width))
        solid = g.boolean(solid, hub, "add")

    # отверстие
    bore = _bore_prism(p, d, -1.0, total_h + 1.0)
    solid = g.boolean(solid, bore, "cut")

    # шпоночный паз (только круглое отверстие)
    if p.get("bore_type", "round") == "round" and p.get("key_on"):
        bd = float(p["bore_d"])
        kw = float(p["key_w"])
        kt = float(p["key_t2"])
        key = g.make_box(kw, bd / 2.0 + kt, total_h + 2.0, origin=(-kw / 2.0, 0.0, -1.0))
        solid = g.boolean(solid, key, "cut")

    if not g.is_valid(solid):
        raise g.GeometryError("Построенная шестерня не прошла проверку корректности геометрии")
    return solid


def build_shaft(feature_params: dict[str, Any], gear_p: dict[str, Any]) -> g.TopoDS_Shape:
    """Вал по отверстию шестерни: соосный, гладкий, с вылетами в обе стороны."""
    d, errors, _warn = gear_derived(gear_p)
    if errors:
        raise g.GeometryError("Шестерня некорректна: " + errors[0])
    width = float(gear_p["width"])
    total_h = d["total_height"]
    below = float(feature_params.get("below", 0.0))
    above = float(feature_params.get("above", 0.0))
    cl = float(feature_params.get("clearance", 0.0))
    chamfer = float(feature_params.get("chamfer", 0.0))
    if below < 0 or above < 0:
        raise g.GeometryError("Вылеты вала не могут быть отрицательными")
    z0 = -below
    z1 = total_h + above
    if z1 - z0 <= 1e-6:
        raise g.GeometryError("Длина вала должна быть больше нуля")
    if cl < 0:
        raise g.GeometryError("Зазор не может быть отрицательным")

    prof = bore_profile(gear_p)
    if prof["type"] == "round":
        r = prof["d"] / 2.0 - cl
        if r <= 0:
            raise g.GeometryError("Зазор слишком велик: диаметр вала неположителен")
        solid = g.make_cylinder(r, z1 - z0, origin=(0, 0, z0))
        if chamfer > 0:
            if chamfer >= r or chamfer * 2 >= (z1 - z0):
                raise g.GeometryError("Фаска слишком велика для вала")
            # верхняя фаска: снимаем угол внутри радиуса вала
            outer = g.make_cylinder(r, chamfer, origin=(0, 0, z1 - chamfer))
            inner = g.make_cone(r, r - chamfer, chamfer, origin=(0, 0, z1 - chamfer))
            ring = g.boolean(outer, inner, "cut")
            solid = g.boolean(solid, ring, "cut")
            # нижняя фаска
            outer = g.make_cylinder(r, chamfer, origin=(0, 0, z0))
            inner = g.make_cone(r - chamfer, r, chamfer, origin=(0, 0, z0))
            ring = g.boolean(outer, inner, "cut")
            solid = g.boolean(solid, ring, "cut")
    else:
        a = prof["a"] - 2.0 * cl
        b = prof["b"] - 2.0 * cl
        r = prof["r"] + cl
        if a <= 0 or b <= 0:
            raise g.GeometryError("Зазор слишком велик: сечение вала неположительно")
        if b >= a:
            raise g.GeometryError("Зазор слишком велик: толщина луча вала неположительна")
        if r >= (a - b) / 2.0 - 1e-6:
            raise g.GeometryError("Зазор слишком велик: скругления вала не помещаются")
        pts = plus_points(a, b, r, angle_deg=prof["angle"])
        face = g.make_polygon_face(pts, "XY")
        solid = g.extrude_face(face, 0, 0, z1 - z0)
        solid = g.move(solid, 0, 0, z0)
    if not g.is_valid(solid):
        raise g.GeometryError("Построенный вал не прошёл проверку корректности геометрии")
    return solid


def info_rows(p: dict[str, Any]) -> list[tuple[str, str]]:
    """Справочные величины для панели свойств."""
    d, errors, warnings = gear_derived(p)
    rows: list[tuple[str, str]] = []
    if "d" in d:
        rows += [
            ("Делительный диаметр d", f"{d['d']:.3f} мм"),
            ("Диаметр вершин d_a", f"{d['d_a']:.3f} мм"),
            ("Диаметр впадин d_f", f"{d['d_f']:.3f} мм"),
            ("Основной диаметр d_b", f"{d['d_b']:.3f} мм"),
            ("Шаг (окружной)", f"{d['pitch']:.3f} мм"),
            ("Мин. число зубьев без подреза", f"{d['z_min']:.1f}"),
        ]
    return rows
