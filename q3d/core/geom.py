"""Геометрическое ядро на OpenCASCADE (OCP). Все линейные величины — миллиметры."""
from __future__ import annotations

import io
import math
import struct
from dataclasses import dataclass, field
from typing import Iterable, Sequence

import numpy as np

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeVertex,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Transform,
)
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import (
    BRepPrimAPI_MakeBox,
    BRepPrimAPI_MakeCone,
    BRepPrimAPI_MakeCylinder,
    BRepPrimAPI_MakePrism,
    BRepPrimAPI_MakeSphere,
    BRepPrimAPI_MakeTorus,
)
from OCP.BRepTools import BRepTools
from OCP.collections import HArray1_gp_Pnt  # type: ignore
from OCP.GeomAPI import GeomAPI_Interpolate
from OCP.gp import gp_Ax1, gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
from OCP.StlAPI import StlAPI_Reader, StlAPI_Writer
from OCP.TopAbs import (
    TopAbs_EDGE,
    TopAbs_FACE,
    TopAbs_REVERSED,
    TopAbs_SHELL,
    TopAbs_SOLID,
    TopAbs_VERTEX,
    TopAbs_WIRE,
)
from OCP.TopExp import TopExp, TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Shape

TOL = 1e-7


class GeometryError(Exception):
    """Ошибка построения геометрии (сообщение показывается пользователю)."""


# ----------------------------------------------------------------------------
# Базовые операции
# ----------------------------------------------------------------------------

def iter_sub(shape: TopoDS_Shape, kind):
    exp = TopExp_Explorer(shape, kind)
    while exp.More():
        yield exp.Current()
        exp.Next()


def faces(shape: TopoDS_Shape):
    return [TopoDS.Face(s) for s in iter_sub(shape, TopAbs_FACE)]


def edges(shape: TopoDS_Shape):
    return [TopoDS.Edge(s) for s in iter_sub(shape, TopAbs_EDGE)]


def solids(shape: TopoDS_Shape):
    return [TopoDS.Solid(s) for s in iter_sub(shape, TopAbs_SOLID)]


def is_solid(shape: TopoDS_Shape) -> bool:
    return bool(solids(shape))


def make_compound(shapes: Sequence[TopoDS_Shape]) -> TopoDS_Shape:
    builder = BRep_Builder()
    comp = TopoDS_Compound()
    builder.MakeCompound(comp)
    for s in shapes:
        builder.Add(comp, s)
    return comp


def is_valid(shape: TopoDS_Shape) -> bool:
    try:
        from OCP.BRepCheck import BRepCheck_Analyzer

        return bool(BRepCheck_Analyzer(shape).IsValid())
    except Exception:
        return True


def _check(shape: TopoDS_Shape | None, what: str) -> TopoDS_Shape:
    if shape is None or shape.IsNull():
        raise GeometryError(f"Не удалось построить: {what}")
    return shape


# ----------------------------------------------------------------------------
# Примитивы
# ----------------------------------------------------------------------------

def make_box(lx: float, ly: float, lz: float, origin=(0.0, 0.0, 0.0)) -> TopoDS_Shape:
    if min(lx, ly, lz) <= 0:
        raise GeometryError("Размеры параллелепипеда должны быть больше нуля")
    return BRepPrimAPI_MakeBox(gp_Pnt(*origin), lx, ly, lz).Shape()


def make_cylinder(radius: float, height: float, origin=(0.0, 0.0, 0.0), direction=(0.0, 0.0, 1.0)) -> TopoDS_Shape:
    if radius <= 0 or height <= 0:
        raise GeometryError("Радиус и высота цилиндра должны быть больше нуля")
    ax = gp_Ax2(gp_Pnt(*origin), gp_Dir(*direction))
    return BRepPrimAPI_MakeCylinder(ax, radius, height).Shape()


def make_sphere(radius: float, center=(0.0, 0.0, 0.0)) -> TopoDS_Shape:
    if radius <= 0:
        raise GeometryError("Радиус сферы должен быть больше нуля")
    ax = gp_Ax2(gp_Pnt(*center), gp_Dir(0, 0, 1))
    return BRepPrimAPI_MakeSphere(ax, radius).Shape()


def make_cone(r1: float, r2: float, height: float, origin=(0.0, 0.0, 0.0)) -> TopoDS_Shape:
    if r1 < 0 or r2 < 0 or (r1 == 0 and r2 == 0):
        raise GeometryError("Радиусы конуса не могут быть отрицательными")
    if height <= 0:
        raise GeometryError("Высота конуса должна быть больше нуля")
    ax = gp_Ax2(gp_Pnt(*origin), gp_Dir(0, 0, 1))
    return BRepPrimAPI_MakeCone(ax, r1, r2, height).Shape()


def make_torus(major: float, minor: float, center=(0.0, 0.0, 0.0)) -> TopoDS_Shape:
    if major <= 0 or minor <= 0:
        raise GeometryError("Радиусы тора должны быть больше нуля")
    if minor >= major:
        raise GeometryError("Малый радиус тора должен быть меньше большого")
    ax = gp_Ax2(gp_Pnt(*center), gp_Dir(0, 0, 1))
    return BRepPrimAPI_MakeTorus(ax, major, minor).Shape()


# ----------------------------------------------------------------------------
# Преобразования
# ----------------------------------------------------------------------------

def _apply(shape: TopoDS_Shape, trsf: gp_Trsf) -> TopoDS_Shape:
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def move(shape: TopoDS_Shape, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0) -> TopoDS_Shape:
    if dx == 0 and dy == 0 and dz == 0:
        return shape
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(dx, dy, dz))
    return _apply(shape, t)


def rotate(shape: TopoDS_Shape, origin, direction, angle_deg: float) -> TopoDS_Shape:
    if abs(angle_deg) < 1e-12:
        return shape
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(*origin), gp_Dir(*direction)), math.radians(angle_deg))
    return _apply(shape, t)


# ----------------------------------------------------------------------------
# Размещение тел: матрицы 4x4 (numpy), поворот R = Rz * Ry * Rx
# ----------------------------------------------------------------------------

def rotation_matrix_xyz(rx_deg: float, ry_deg: float, rz_deg: float) -> np.ndarray:
    ax, ay, az = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(ax), math.sin(ax)
    cy, sy = math.cos(ay), math.sin(ay)
    cz, sz = math.cos(az), math.sin(az)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=float)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=float)
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=float)
    return Rz @ Ry @ Rx


def euler_xyz_from_matrix(R) -> tuple[float, float, float]:
    """Углы (rx, ry, rz) в градусах для R = Rz * Ry * Rx."""
    R = np.asarray(R, dtype=float)
    v = max(-1.0, min(1.0, -float(R[2, 0])))
    ry = math.asin(v)
    if abs(math.cos(ry)) > 1e-9:
        rx = math.atan2(float(R[2, 1]), float(R[2, 2]))
        rz = math.atan2(float(R[1, 0]), float(R[0, 0]))
    else:
        rx = math.atan2(-float(R[0, 1]), float(R[1, 1])) if R[2, 0] < 0 else math.atan2(float(R[0, 1]), float(R[1, 1]))
        rz = 0.0
    return math.degrees(rx), math.degrees(ry), math.degrees(rz)


def rotation_about_axis(center, axis: str, angle_deg: float) -> np.ndarray:
    """Матрица 4x4 поворота на угол вокруг координатной оси через точку center."""
    v = {"X": [1.0, 0.0, 0.0], "Y": [0.0, 1.0, 0.0], "Z": [0.0, 0.0, 1.0]}.get(axis, [0.0, 0.0, 1.0])
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(*[float(c) for c in center]), gp_Dir(*v)), math.radians(float(angle_deg)))
    R = np.eye(4)
    for i in range(3):
        for j in range(3):
            R[i, j] = t.Value(i + 1, j + 1)
        R[i, 3] = t.Value(i + 1, 4)
    return R


def placement_matrix(center, placement: dict | None) -> np.ndarray:
    """Матрица размещения: масштаб и поворот вокруг center, затем смещение (dx,dy,dz)."""
    pl = placement or {}
    k = float(pl.get("scale", 1.0))
    if not (k > 1e-9):
        k = 1.0
    d = np.array([float(pl.get("dx", 0.0)), float(pl.get("dy", 0.0)), float(pl.get("dz", 0.0))], dtype=float)
    R = rotation_matrix_xyz(float(pl.get("rx", 0.0)), float(pl.get("ry", 0.0)), float(pl.get("rz", 0.0)))
    C = np.array([float(center[0]), float(center[1]), float(center[2])], dtype=float)
    M = np.eye(4)
    M[:3, :3] = R * k
    M[:3, 3] = C + d - R @ (k * C)
    return M


def mirror_about_plane(shape: TopoDS_Shape, center, axis: str) -> TopoDS_Shape:
    """Зеркальное отражение относительно плоскости через center, перпендикулярной оси X/Y/Z."""
    if axis not in ("X", "Y", "Z"):
        return shape
    n = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}[axis]
    c = (float(center[0]), float(center[1]), float(center[2]))
    t1 = gp_Trsf()
    t1.SetTranslation(gp_Vec(-c[0], -c[1], -c[2]))
    s = _apply(shape, t1)
    t2 = gp_Trsf()
    t2.SetMirror(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*n)))
    s = _apply(s, t2)
    t3 = gp_Trsf()
    t3.SetTranslation(gp_Vec(*c))
    return _apply(s, t3)


def reflection_matrix(center, axis: str) -> np.ndarray:
    """Матрица 4x4 отражения относительно плоскости через center, перпендикулярной оси X/Y/Z."""
    M = np.eye(4)
    idx = {"X": 0, "Y": 1, "Z": 2}.get(axis)
    if idx is not None:
        c = float(center[idx])
        M[idx, idx] = -1.0
        M[idx, 3] = 2.0 * c
    return M


def apply_matrix(shape: TopoDS_Shape, M) -> TopoDS_Shape:
    """Применяет аффинную матрицу 4x4 (положительный определитель, равномерный масштаб)."""
    M = np.asarray(M, dtype=float)
    ident = np.eye(4)
    if float(np.max(np.abs(M - ident))) < 1e-12:
        return shape
    trsf = gp_Trsf()
    trsf.SetValues(
        float(M[0, 0]), float(M[0, 1]), float(M[0, 2]), float(M[0, 3]),
        float(M[1, 0]), float(M[1, 1]), float(M[1, 2]), float(M[1, 3]),
        float(M[2, 0]), float(M[2, 1]), float(M[2, 2]), float(M[2, 3]),
    )
    return _apply(shape, trsf)


def transform_points(points: np.ndarray, M) -> np.ndarray:
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    if len(pts) == 0:
        return np.asarray(points, dtype=np.float32).reshape(-1, 3)
    M = np.asarray(M, dtype=float)
    out = pts @ M[:3, :3].T + M[:3, 3]
    return out.astype(np.float32)


def rotate_z(shape: TopoDS_Shape, angle_deg: float) -> TopoDS_Shape:
    return rotate(shape, (0, 0, 0), (0, 0, 1), angle_deg)


def mirror_shape(shape: TopoDS_Shape, plane: str = "XY") -> TopoDS_Shape:
    t = gp_Trsf()
    if plane == "XY":
        t.SetMirror(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)))
    elif plane == "XZ":
        t.SetMirror(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 1, 0)))
    elif plane == "YZ":
        t.SetMirror(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)))
    else:
        raise GeometryError(f"Неизвестная плоскость зеркала: {plane}")
    return _apply(shape, t)


# ----------------------------------------------------------------------------
# Плоскости эскиза
# ----------------------------------------------------------------------------
# (начало, ось u, ось v, нормаль); u x v = n
PLANES = {
    "XY": ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "XZ": ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0)),
    "YZ": ((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
}


def plane_to_3d(plane: str, u: float, v: float, w: float = 0.0) -> tuple[float, float, float]:
    o, eu, ev, en = PLANES[plane]
    return (
        o[0] + eu[0] * u + ev[0] * v + en[0] * w,
        o[1] + eu[1] * u + ev[1] * v + en[1] * w,
        o[2] + eu[2] * u + ev[2] * v + en[2] * w,
    )


def _gp(u: float, v: float, plane: str = "XY", w: float = 0.0) -> gp_Pnt:
    return gp_Pnt(*plane_to_3d(plane, u, v, w))


def make_polygon_face(pts2d: Sequence[tuple[float, float]], plane: str = "XY") -> TopoDS_Shape:
    if len(pts2d) < 3:
        raise GeometryError("Для контура нужно минимум 3 точки")
    poly = BRepBuilderAPI_MakePolygon()
    for u, v in pts2d:
        poly.Add(_gp(u, v, plane))
    poly.Close()
    if not poly.IsDone():
        raise GeometryError("Не удалось замкнуть контур")
    mk = BRepBuilderAPI_MakeFace(poly.Wire(), True)
    if not mk.IsDone():
        raise GeometryError("Не удалось построить грань по контуру")
    return mk.Shape()


def make_circle_face(cx: float, cy: float, r: float, plane: str = "XY") -> TopoDS_Shape:
    if r <= 0:
        raise GeometryError("Радиус окружности должен быть больше нуля")
    _, eu, ev, en = PLANES[plane]
    ax = gp_Ax2(_gp(cx, cy, plane), gp_Dir(*en), gp_Dir(*eu))
    circ = gp_Circ(ax, r)
    edge = BRepBuilderAPI_MakeEdge(circ).Edge()
    wire = BRepBuilderAPI_MakeWire(edge).Wire()
    return BRepBuilderAPI_MakeFace(wire, True).Shape()


def make_spline_edge(pts3d: Sequence[tuple[float, float, float]]) -> TopoDS_Shape:
    """Гладкая B-сплайн кривая (интерполяция) через точки."""
    n = len(pts3d)
    if n < 2:
        raise GeometryError("Для кривой нужно минимум 2 точки")
    arr = HArray1_gp_Pnt(1, n)
    for i, p in enumerate(pts3d, 1):
        arr.SetValue(i, gp_Pnt(*p))
    interp = GeomAPI_Interpolate(arr, False, 1e-7)
    interp.Perform()
    if not interp.IsDone():
        raise GeometryError("Не удалось построить сплайн")
    mk = BRepBuilderAPI_MakeEdge(interp.Curve())
    if not mk.IsDone():
        raise GeometryError("Не удалось построить ребро сплайна")
    return mk.Edge()


def make_line_edge(p1: tuple[float, float, float], p2: tuple[float, float, float]) -> TopoDS_Shape:
    mk = BRepBuilderAPI_MakeEdge(gp_Pnt(*p1), gp_Pnt(*p2))
    if not mk.IsDone():
        raise GeometryError("Не удалось построить отрезок")
    return mk.Edge()


def make_arc_edge(radius: float, a1: float, a2: float, plane: str = "XY", center=(0.0, 0.0)) -> TopoDS_Shape:
    """Дуга окружности от угла a1 до a2 (радианы, против часовой) в плоскости эскиза."""
    _, eu, ev, en = PLANES[plane]
    ax = gp_Ax2(_gp(center[0], center[1], plane), gp_Dir(*en), gp_Dir(*eu))
    circ = gp_Circ(ax, radius)
    mk = BRepBuilderAPI_MakeEdge(circ, a1, a2)
    if not mk.IsDone():
        raise GeometryError("Не удалось построить дугу")
    return mk.Edge()


def make_wire_from_edges(edgelist: Sequence[TopoDS_Shape]) -> TopoDS_Shape:
    """Собирает замкнутый/незамкнутый контур из рёбер, автоматически разворачивая их."""
    if not edgelist:
        raise GeometryError("Пустой контур")
    mk = BRepBuilderAPI_MakeWire()
    chain = list(edgelist)
    first = TopoDS.Edge(chain.pop(0))
    mk.Add(first)
    p_end = _edge_end_point(first, at_end=True)
    prev_start = _edge_end_point(first, at_end=False)
    for _ in range(len(chain)):
        if not chain:
            break
        best_i, best_rev, best_d = -1, False, 1e18
        for i, e in enumerate(chain):
            ps = _edge_end_point(e, at_end=False)
            pe = _edge_end_point(e, at_end=True)
            d_fwd = _dist(ps, p_end)
            d_rev = _dist(pe, p_end)
            if d_fwd < best_d:
                best_i, best_rev, best_d = i, False, d_fwd
            if d_rev < best_d:
                best_i, best_rev, best_d = i, True, d_rev
        e = chain.pop(best_i)
        if best_d > 1e-5:
            raise GeometryError("Контур не замкнут: разрыв между рёбрами")
        if best_rev:
            e = e.Reversed()
        mk.Add(TopoDS.Edge(e))
        p_end = _edge_end_point(e, at_end=True)
    if not mk.IsDone():
        raise GeometryError("Не удалось собрать контур")
    wire = mk.Wire()
    if _dist(p_end, prev_start) < 1e-4:
        # проверяем замыкание
        pass
    return wire


def _dist(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _edge_end_point(edge: TopoDS_Shape, at_end: bool) -> tuple[float, float, float]:
    edge = TopoDS.Edge(edge)
    v = TopExp.LastVertex_s(edge, True) if at_end else TopExp.FirstVertex_s(edge, True)
    p = BRep_Tool.Pnt_s(v)
    return (p.X(), p.Y(), p.Z())


def make_face_from_wire(wire: TopoDS_Shape) -> TopoDS_Shape:
    mk = BRepBuilderAPI_MakeFace(TopoDS.Wire(wire), True)
    if not mk.IsDone():
        raise GeometryError("Не удалось построить грань по контуру")
    return mk.Shape()


def extrude_face(face: TopoDS_Shape, dx: float, dy: float, dz: float) -> TopoDS_Shape:
    if abs(dx) + abs(dy) + abs(dz) < 1e-12:
        raise GeometryError("Расстояние выдавливания равно нулю")
    prism = BRepPrimAPI_MakePrism(face, gp_Vec(dx, dy, dz))
    prism.Build()
    if not prism.IsDone():
        raise GeometryError("Не удалось выдавить грань")
    res = prism.Shape()
    if not is_solid(res):
        # грань могла быть неверно ориентирована — разворачиваем
        prism2 = BRepPrimAPI_MakePrism(face.Reversed(), gp_Vec(dx, dy, dz))
        prism2.Build()
        if prism2.IsDone() and is_solid(prism2.Shape()):
            return prism2.Shape()
        raise GeometryError("Не удалось получить тело при выдавливании")
    return res


# ----------------------------------------------------------------------------
# Булевы операции
# ----------------------------------------------------------------------------

def boolean(base: TopoDS_Shape, tool: TopoDS_Shape, op: str) -> TopoDS_Shape:
    if op == "add":
        algo = BRepAlgoAPI_Fuse(base, tool)
    elif op == "cut":
        algo = BRepAlgoAPI_Cut(base, tool)
    elif op == "intersect":
        algo = BRepAlgoAPI_Common(base, tool)
    else:
        raise GeometryError(f"Неизвестная булева операция: {op}")
    algo.Build()
    if not algo.IsDone():
        raise GeometryError("Булева операция не выполнена")
    res = algo.Shape()
    if res.IsNull():
        raise GeometryError("Булева операция дала пустой результат")
    return res


# ----------------------------------------------------------------------------
# Измерения
# ----------------------------------------------------------------------------

def volume(shape: TopoDS_Shape) -> float:
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return abs(float(props.Mass()))


def surface_area(shape: TopoDS_Shape) -> float:
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, props)
    return abs(float(props.Mass()))


def center_of_mass(shape: TopoDS_Shape) -> tuple[float, float, float]:
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    p = props.CentreOfMass()
    return (p.X(), p.Y(), p.Z())


def bbox(shape: TopoDS_Shape) -> tuple[float, float, float, float, float, float]:
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    if box.IsVoid():
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    mn, mx = box.CornerMin(), box.CornerMax()
    return (mn.X(), mn.Y(), mn.Z(), mx.X(), mx.Y(), mx.Z())


def face_area(face: TopoDS_Shape) -> float:
    return surface_area(face)


def min_distance(a: TopoDS_Shape, b: TopoDS_Shape) -> tuple[float, tuple[float, float, float], tuple[float, float, float]]:
    ext = BRepExtrema_DistShapeShape(a, b)
    ext.Perform()
    if not ext.IsDone() or ext.NbSolution() < 1:
        raise GeometryError("Не удалось вычислить расстояние")
    p1 = ext.PointOnShape1(1)
    p2 = ext.PointOnShape2(1)
    return float(ext.Value()), (p1.X(), p1.Y(), p1.Z()), (p2.X(), p2.Y(), p2.Z())


# ----------------------------------------------------------------------------
# Тесселяция для отображения (B-Rep при этом не меняется)
# ----------------------------------------------------------------------------

@dataclass
class MeshData:
    points: np.ndarray              # (N, 3) float32
    triangles: np.ndarray           # (M, 3) int32
    tri_face: np.ndarray            # (M,) int32 — индекс грани B-Rep для каждого треугольника
    face_shapes: list = field(default_factory=list)  # TopoDS_Face в порядке индексов
    face_edges: np.ndarray = None   # (K, 2) int32 — рёбра для отрисовки линий (по индексам точек)


def tessellate(shape: TopoDS_Shape, lin_defl: float = 0.05, ang_defl: float = 0.3) -> MeshData:
    try:
        BRepMesh_IncrementalMesh(shape, float(lin_defl), False, float(ang_defl), True)
    except Exception:
        pass
    pts: list[tuple[float, float, float]] = []
    tris: list[tuple[int, int, int]] = []
    tri_face: list[int] = []
    face_list = faces(shape)
    for fi, face in enumerate(face_list):
        loc = TopLoc_Location()
        tri = None
        try:
            tri = BRep_Tool.Triangulation_s(face, loc)
        except Exception:
            tri = None
        if tri is None:
            continue
        trsf = loc.Transformation()
        base = len(pts)
        for i in range(1, tri.NbNodes() + 1):
            p = tri.Node(i).Transformed(trsf)
            pts.append((p.X(), p.Y(), p.Z()))
        rev = face.Orientation() == TopAbs_REVERSED
        for i in range(1, tri.NbTriangles() + 1):
            t = tri.Triangle(i)
            n1, n2, n3 = t.Get()
            if rev:
                n2, n3 = n3, n2
            tris.append((base + n1 - 1, base + n2 - 1, base + n3 - 1))
            tri_face.append(fi)
    if not pts:
        return MeshData(np.zeros((0, 3), dtype=np.float32), np.zeros((0, 3), dtype=np.int32), np.zeros((0,), dtype=np.int32), face_list)
    points = np.asarray(pts, dtype=np.float32)
    triangles = np.asarray(tris, dtype=np.int32)
    tri_face_arr = np.asarray(tri_face, dtype=np.int32)

    # Рёбра: границы триангуляции каждой грани (совпадают с рёбрами B-Rep)
    m = len(triangles)
    if m:
        e = np.concatenate([
            triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]
        ], axis=0)
        # канонизируем направление и находим рёбра, встречающиеся один раз
        lo = np.minimum(e[:, 0], e[:, 1])
        hi = np.maximum(e[:, 0], e[:, 1])
        key = lo.astype(np.int64) * (len(points) + 1) + hi.astype(np.int64)
        uniq, counts = np.unique(key, return_counts=True)
        boundary = uniq[counts == 1]
        lo_b = (boundary // (len(points) + 1)).astype(np.int32)
        hi_b = (boundary % (len(points) + 1)).astype(np.int32)
        face_edges = np.stack([lo_b, hi_b], axis=1) if len(boundary) else np.zeros((0, 2), dtype=np.int32)
    else:
        face_edges = np.zeros((0, 2), dtype=np.int32)
    return MeshData(points, triangles, tri_face_arr, face_list, face_edges)


# ----------------------------------------------------------------------------
# Сериализация B-Rep в текст (для .q3d) и обмен файлами
# ----------------------------------------------------------------------------

def brep_to_text(shape: TopoDS_Shape) -> str:
    bio = io.BytesIO()
    BRepTools.Write_s(shape, bio)
    return bio.getvalue().decode("latin-1")


def brep_from_text(text: str) -> TopoDS_Shape:
    bio = io.BytesIO(text.encode("latin-1"))
    sh = TopoDS_Shape()
    ok = BRepTools.Read_s(sh, bio, BRep_Builder())
    if sh.IsNull():
        raise GeometryError("Не удалось прочитать B-Rep данные")
    return sh


def _stream_write(write_fn, path: str) -> None:
    """Запись через BytesIO (корректно работает с путями, содержащими кириллицу)."""
    bio = io.BytesIO()
    write_fn(bio)
    with open(path, "wb") as f:
        f.write(bio.getvalue())


def export_step(shape: TopoDS_Shape, path: str) -> None:
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    _stream_write(lambda bio: writer.WriteStream(bio), path)


def import_step(path: str) -> list[TopoDS_Shape]:
    with open(path, "rb") as f:
        data = f.read()
    reader = STEPControl_Reader()
    status = reader.ReadStream("model.step", io.BytesIO(data))
    if status != IFSelect_RetDone:
        raise GeometryError("Не удалось прочитать STEP-файл")
    reader.TransferRoots()
    n = reader.NbShapes()
    if n < 1:
        raise GeometryError("В STEP-файле нет геометрии")
    shapes = []
    for i in range(1, n + 1):
        sh = reader.Shape(i)
        if sh is not None and not sh.IsNull():
            shapes.append(sh)
    if not shapes:
        raise GeometryError("В STEP-файле нет геометрии")
    return shapes


def export_stl(shape: TopoDS_Shape, path: str, deflection_mm: float = 0.05, angle_deg: float = 10.0, ascii_mode: bool = False) -> None:
    if deflection_mm <= 0:
        raise GeometryError("Допуск STL должен быть больше нуля")
    BRepMesh_IncrementalMesh(shape, float(deflection_mm), False, math.radians(angle_deg), True)
    writer = StlAPI_Writer()
    writer.ASCIIMode = bool(ascii_mode)
    # Пишем тесселяцию сами, чтобы не зависеть от путей с кириллицей
    md = tessellate(shape, deflection_mm, math.radians(angle_deg))
    write_stl_mesh(md.points, md.triangles, path, ascii_mode)


def write_stl_mesh(points, triangles, path: str, ascii_mode: bool = False) -> None:
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    tris = np.asarray(triangles, dtype=np.int64).reshape(-1, 3)
    if len(tris) == 0:
        raise GeometryError("Нет треугольников для экспорта STL")
    a = pts[tris[:, 0]]
    b = pts[tris[:, 1]]
    c = pts[tris[:, 2]]
    normals = np.cross(b - a, c - a)
    lens = np.linalg.norm(normals, axis=1)
    lens[lens == 0] = 1.0
    normals = normals / lens[:, None]
    if ascii_mode:
        lines = ["solid q3d"]
        for n, (va, vb, vc) in zip(normals, zip(a, b, c)):
            lines.append(f"  facet normal {n[0]:.6e} {n[1]:.6e} {n[2]:.6e}")
            lines.append("    outer loop")
            for v in (va, vb, vc):
                lines.append(f"      vertex {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}")
            lines.append("    endloop")
            lines.append("  endfacet")
        lines.append("endsolid q3d")
        with open(path, "w", encoding="ascii", errors="replace", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
    else:
        with open(path, "wb") as f:
            header = b"Q-3D binary STL (units: mm)".ljust(80, b" ")
            f.write(header)
            f.write(struct.pack("<I", len(tris)))
            rec = np.zeros(len(tris), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
            rec["n"] = normals.astype(np.float32)
            rec["v"][:, 0] = a.astype(np.float32)
            rec["v"][:, 1] = b.astype(np.float32)
            rec["v"][:, 2] = c.astype(np.float32)
            f.write(rec.tobytes())


def import_stl(path: str) -> tuple[np.ndarray, np.ndarray]:
    """Возвращает (points Nx3 float32, triangles Mx3 int32)."""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) >= 84:
        n = int(np.frombuffer(data[80:84], dtype="<u4")[0])
        if 84 + n * 50 == len(data):
            rec = np.frombuffer(data[84:], dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
            tri_pts = rec["v"].astype(np.float32)  # (n, 3, 3)
            pts = tri_pts.reshape(-1, 3)
            tris = np.arange(len(pts), dtype=np.int32).reshape(-1, 3)
            return pts, tris
    # ASCII
    verts = []
    text = data.decode("utf-8", errors="replace")
    for line in text.splitlines():
        s = line.strip().lower()
        if s.startswith("vertex"):
            parts = s.split()
            if len(parts) >= 4:
                try:
                    verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
                except ValueError:
                    pass
    if not verts or len(verts) % 3 != 0:
        raise GeometryError("Не удалось прочитать STL-файл")
    pts = np.asarray(verts, dtype=np.float32)
    tris = np.arange(len(pts), dtype=np.int32).reshape(-1, 3)
    return pts, tris
