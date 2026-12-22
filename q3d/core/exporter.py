"""Экспорт и импорт нескольких тел документа."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from . import geom as g
from .document import Document


def _solid_shapes(doc: Document) -> list:
    return [b.shape for b in doc.bodies.values() if b.shape is not None]


def export_step(doc: Document, path: str) -> tuple[int, list[str]]:
    shapes = _solid_shapes(doc)
    skipped = [b.name for b in doc.bodies.values() if b.shape is None]
    if not shapes:
        raise g.GeometryError("Нет тел B-Rep для экспорта в STEP")
    shape = shapes[0] if len(shapes) == 1 else g.make_compound(shapes)
    g.export_step(shape, path)
    return len(shapes), skipped


def export_brep(doc: Document, path: str) -> int:
    shapes = _solid_shapes(doc)
    if not shapes:
        raise g.GeometryError("Нет тел B-Rep для экспорта")
    shape = shapes[0] if len(shapes) == 1 else g.make_compound(shapes)
    with open(path, "w", encoding="latin-1") as fh:
        fh.write(g.brep_to_text(shape))
    return len(shapes)


def _merge_meshes(meshes: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    pts_all, tris_all, base = [], [], 0
    for pts, tris in meshes:
        if len(tris) == 0:
            continue
        pts_all.append(np.asarray(pts, dtype=np.float32).reshape(-1, 3))
        tris_all.append(np.asarray(tris, dtype=np.int32).reshape(-1, 3) + base)
        base += len(pts)
    if not pts_all:
        raise g.GeometryError("Нет геометрии для экспорта в STL")
    return np.concatenate(pts_all, axis=0), np.concatenate(tris_all, axis=0)


def export_stl(doc: Document, path: str, deflection_mm: float = 0.05, angle_deg: float = 15.0,
               ascii_mode: bool = False) -> int:
    meshes: list[tuple[np.ndarray, np.ndarray]] = []
    for b in doc.bodies.values():
        if b.shape is not None:
            md = g.tessellate(b.shape, float(deflection_mm), math.radians(float(angle_deg)))
            meshes.append((md.points, md.triangles))
        elif b.mesh is not None:
            meshes.append(b.mesh)
    pts, tris = _merge_meshes(meshes)
    g.write_stl_mesh(pts, tris, path, ascii_mode)
    return len(tris)
