"""Инженерные расчёты по телам: масса, объём, центр масс, габариты, расстояния."""
from __future__ import annotations

from typing import Any

from . import geom as g

MATERIALS: list[tuple[str, float]] = [
    ("Сталь конструкционная", 7850.0),
    ("Сталь нержавеющая", 7900.0),
    ("Чугун", 7200.0),
    ("Алюминий", 2700.0),
    ("Латунь", 8500.0),
    ("Бронза", 8800.0),
    ("Медь", 8930.0),
    ("Титан", 4500.0),
    ("Пластик ABS", 1050.0),
    ("Полиамид (нейлон)", 1140.0),
    ("Полиэтилен", 950.0),
    ("Дерево (сосна)", 520.0),
    ("Стекло", 2500.0),
]

DEFAULT_DENSITY = 7850.0


def solid_report(shape, density: float = DEFAULT_DENSITY) -> dict[str, Any]:
    vol = g.volume(shape)                      # мм³
    area = g.surface_area(shape)               # мм²
    bb = g.bbox(shape)
    try:
        com = g.center_of_mass(shape)
    except Exception:
        com = (0.0, 0.0, 0.0)
    mass_kg = vol * 1e-9 * density
    return {
        "volume_mm3": vol,
        "volume_cm3": vol / 1000.0,
        "area_mm2": area,
        "area_cm2": area / 100.0,
        "mass_kg": mass_kg,
        "mass_g": mass_kg * 1000.0,
        "bbox": bb,
        "size": (bb[3] - bb[0], bb[4] - bb[1], bb[5] - bb[2]),
        "center": com,
        "density": density,
    }


def mesh_report(points, triangles, density: float = DEFAULT_DENSITY) -> dict[str, Any]:
    """Приблизительный расчёт по замкнутой треугольной сетке (теорема о дивергенции)."""
    import numpy as np

    a = points[triangles[:, 0]].astype(np.float64)
    b = points[triangles[:, 1]].astype(np.float64)
    c = points[triangles[:, 2]].astype(np.float64)
    vol = abs(float(np.sum(np.einsum("ij,ij->i", a, np.cross(b, c))) / 6.0))
    area = 0.5 * float(np.sum(np.linalg.norm(np.cross(b - a, c - a), axis=1)))
    mn = points.min(axis=0)
    mx = points.max(axis=0)
    bb = (float(mn[0]), float(mn[1]), float(mn[2]), float(mx[0]), float(mx[1]), float(mx[2]))
    mass_kg = vol * 1e-9 * density
    return {
        "volume_mm3": vol, "volume_cm3": vol / 1000.0,
        "area_mm2": area, "area_cm2": area / 100.0,
        "mass_kg": mass_kg, "mass_g": mass_kg * 1000.0,
        "bbox": bb, "size": (bb[3] - bb[0], bb[4] - bb[1], bb[5] - bb[2]),
        "center": (0.0, 0.0, 0.0), "density": density, "approx": True,
    }
