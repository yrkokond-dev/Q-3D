"""3D-вьюпорт на VTK: CAD-камера, адаптивная сетка пола, выбор тел и граней, рамка выделения,
манипулятор перемещения/поворота, масштабная линейка, кубик вида и триада осей."""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
from vtkmodules.vtkCommonCore import VTK_INT, VTK_UNSIGNED_CHAR, vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from vtkmodules.vtkCommonMath import vtkMatrix4x4
from vtkmodules.vtkFiltersCore import vtkFeatureEdges, vtkPolyDataNormals
from vtkmodules.vtkFiltersSources import vtkConeSource
from vtkmodules.vtkRenderingCore import (
    vtkActor,
    vtkActor2D,
    vtkCellPicker,
    vtkCoordinate,
    vtkPolyDataMapper,
    vtkPolyDataMapper2D,
    vtkRenderer,
    vtkTextActor,
)
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray

from ..core import geom
from ..core.geom import MeshData

VIEW_LABELS = {
    "front": "Спереди", "back": "Сзади", "left": "Слева", "right": "Справа",
    "top": "Сверху", "bottom": "Снизу", "iso": "Изометрия",
}
VIEW_DIRS = {
    "front": (0.0, -1.0, 0.0), "back": (0.0, 1.0, 0.0),
    "left": (-1.0, 0.0, 0.0), "right": (1.0, 0.0, 0.0),
    "top": (0.0, 0.0, 1.0), "bottom": (0.0, 0.0, -1.0),
    "iso": (0.5773502691896258, -0.5773502691896258, 0.5773502691896258),
}
VIEW_UPS = {
    "front": (0.0, 0.0, 1.0), "back": (0.0, 0.0, 1.0),
    "left": (0.0, 0.0, 1.0), "right": (0.0, 0.0, 1.0),
    "top": (0.0, 1.0, 0.0), "bottom": (0.0, -1.0, 0.0),
    "iso": (0.0, 0.0, 1.0),
}
AXIS_VECTORS = {"X": np.array([1.0, 0.0, 0.0]), "Y": np.array([0.0, 1.0, 0.0]), "Z": np.array([0.0, 0.0, 1.0])}
# перпендикулярные базисы для колец поворота
AXIS_BASIS = {
    "X": (np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0])),
    "Y": (np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0])),
    "Z": (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])),
}

COLORS = {
    "dark": {
        "bg_top": (0.115, 0.130, 0.155),
        "bg_bottom": (0.060, 0.070, 0.090),
        "body": (0.64, 0.70, 0.79),
        "mesh": (0.74, 0.63, 0.42),
        "edge": (0.045, 0.055, 0.070),
        "select": (0.98, 0.70, 0.28),
        "face_select": (1.00, 0.50, 0.08),
        "grid_minor": (0.150, 0.172, 0.208),
        "grid_major": (0.245, 0.285, 0.345),
        "grid_axis_x": (0.62, 0.24, 0.24),
        "grid_axis_y": (0.24, 0.52, 0.28),
        "preview": (0.25, 0.85, 1.00),
        "preview_pt": (1.00, 0.85, 0.25),
        "cube": (0.44, 0.49, 0.57),
        "cube_hover": (0.95, 0.66, 0.25),
        "cube_edge": (0.10, 0.12, 0.15),
        "axis_x": (0.95, 0.32, 0.32),
        "axis_y": (0.40, 0.86, 0.42),
        "axis_z": (0.36, 0.60, 1.00),
        "muted": (0.58, 0.63, 0.72),
        "band": (1.00, 0.70, 0.30),
        "gizmo_x": (0.96, 0.30, 0.30),
        "gizmo_y": (0.30, 0.84, 0.38),
        "gizmo_z": (0.30, 0.56, 1.00),
        "gizmo_hi": (1.00, 0.86, 0.25),
        "gizmo_halo": (0.93, 0.95, 0.98),
    },
    "light": {
        "bg_top": (0.88, 0.92, 0.96),
        "bg_bottom": (0.98, 0.985, 1.0),
        "body": (0.62, 0.69, 0.78),
        "mesh": (0.80, 0.66, 0.42),
        "edge": (0.12, 0.14, 0.18),
        "select": (0.50, 0.78, 0.56),
        "face_select": (0.13, 0.60, 0.27),
        "grid_minor": (0.84, 0.875, 0.915),
        "grid_major": (0.66, 0.72, 0.80),
        "grid_axis_x": (0.78, 0.22, 0.22),
        "grid_axis_y": (0.20, 0.55, 0.26),
        "preview": (0.05, 0.40, 0.82),
        "preview_pt": (0.85, 0.38, 0.03),
        "cube": (0.86, 0.89, 0.93),
        "cube_hover": (0.95, 0.58, 0.16),
        "cube_edge": (0.22, 0.27, 0.35),
        "axis_x": (0.80, 0.14, 0.14),
        "axis_y": (0.10, 0.58, 0.18),
        "axis_z": (0.12, 0.36, 0.86),
        "muted": (0.32, 0.37, 0.46),
        "band": (0.72, 0.36, 0.02),
        "gizmo_x": (0.84, 0.10, 0.10),
        "gizmo_y": (0.05, 0.55, 0.16),
        "gizmo_z": (0.08, 0.32, 0.86),
        "gizmo_hi": (0.92, 0.50, 0.00),
        "gizmo_halo": (0.10, 0.13, 0.18),
    },
}

CUBE_FACES = [
    ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), "top"),
    ((0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), "bottom"),
    ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), "front"),
    ((0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), "back"),
    ((-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), "left"),
    ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), "right"),
]


@dataclass
class BodyVisual:
    body_id: str
    actor: Any
    edge_actor: Any
    md: MeshData
    face_ids: np.ndarray
    color: tuple[float, float, float]
    is_mesh: bool = False
    bbox: tuple[float, float, float, float, float, float] = (0, 0, 0, 0, 0, 0)


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def _make_polydata(points: np.ndarray, triangles: np.ndarray, face_ids: np.ndarray | None = None) -> vtkPolyData:
    pd = vtkPolyData()
    pts = vtkPoints()
    pts.SetData(numpy_to_vtk(np.ascontiguousarray(points, dtype=np.float32), deep=1))
    pd.SetPoints(pts)
    if len(triangles):
        t = np.ascontiguousarray(triangles, dtype=np.int64)
        n = len(t)
        offsets = np.arange(0, 3 * n + 1, 3, dtype=np.int64)
        conn = t.reshape(-1)
        ca = vtkCellArray()
        ca.SetData(numpy_to_vtkIdTypeArray(offsets, deep=1), numpy_to_vtkIdTypeArray(conn, deep=1))
        pd.SetPolys(ca)
    if face_ids is not None:
        arr = numpy_to_vtk(np.ascontiguousarray(face_ids, dtype=np.int32), deep=1, array_type=VTK_INT)
        arr.SetName("face_ids")
        pd.GetCellData().AddArray(arr)
    return pd


def _make_lines_polydata(segments: list[tuple[tuple, tuple]]) -> vtkPolyData:
    pts = []
    conn = []
    offs = [0]
    for a, b in segments:
        i = len(pts)
        pts.append(a)
        pts.append(b)
        conn.extend([i, i + 1])
        offs.append(len(conn))
    pd = vtkPolyData()
    vp = vtkPoints()
    if pts:
        vp.SetData(numpy_to_vtk(np.asarray(pts, dtype=np.float32), deep=1))
    pd.SetPoints(vp)
    ca = vtkCellArray()
    ca.SetData(numpy_to_vtkIdTypeArray(np.asarray(offs, dtype=np.int64), deep=1),
               numpy_to_vtkIdTypeArray(np.asarray(conn, dtype=np.int64), deep=1))
    pd.SetLines(ca)
    return pd


def _make_points_polydata(points: list[tuple]) -> vtkPolyData:
    pd = vtkPolyData()
    vp = vtkPoints()
    if points:
        vp.SetData(numpy_to_vtk(np.asarray(points, dtype=np.float32), deep=1))
    pd.SetPoints(vp)
    ca = vtkCellArray()
    n = len(points)
    if n:
        offs = np.arange(0, n + 1, dtype=np.int64)
        conn = np.arange(0, n, dtype=np.int64)
        ca.SetData(numpy_to_vtkIdTypeArray(offs, deep=1), numpy_to_vtkIdTypeArray(conn, deep=1))
    pd.SetVerts(ca)
    return pd


class Viewport(QWidget):
    clicked = Signal(str, int, bool)          # body_id ('' — пусто), грань (-1 — нет), добавить к выделению
    box_selected = Signal(list, bool)         # список body_id, добавить к выделению
    hover_pos = Signal(object)                # (x,y,z) | None
    context_requested = Signal(QPoint)        # глобальная позиция курсора
    camera_changed = Signal()
    nav_hint = Signal(str)
    key_command = Signal(str)
    gizmo_drag_started = Signal(str)
    gizmo_drag = Signal(str, float)
    gizmo_drag_finished = Signal(str, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 260)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.iren = QVTKRenderWindowInteractor(self)
        self.iren.setMouseTracking(True)
        self.iren.setFocusPolicy(Qt.StrongFocus)
        lay.addWidget(self.iren)
        self.iren.Initialize()
        self.rw = self.iren.GetRenderWindow()
        self.renderer = vtkRenderer()
        self.rw.AddRenderer(self.renderer)
        self.rw.SetMultiSamples(4)

        self.theme = "dark"
        self.colors = dict(COLORS["dark"])
        self.renderer.SetBackground2(*self.colors["bg_bottom"])
        self.renderer.SetBackground(*self.colors["bg_top"])
        self.renderer.GradientBackgroundOn()
        self.renderer.LightFollowCameraOff()
        try:
            self.renderer.AutomaticLightCreationOn()
        except Exception:
            pass

        cam = self.renderer.GetActiveCamera()
        cam.ParallelProjectionOn()
        cam.SetFocalPoint(0, 0, 0)
        cam.SetPosition(120, -160, 120)
        cam.SetViewUp(0, 0, 1)
        cam.SetParallelScale(60.0)
        cam.SetClippingRange(1.0, 10000.0)
        self._pivot = np.zeros(3)
        self._scene_bbox = (-50.0, -50.0, 0.0, 50.0, 50.0, 20.0)
        self._scene_radius = 60.0

        self.items: dict[str, BodyVisual] = {}
        self._actor_to_body: dict[Any, str] = {}
        self._selected_bodies: set[str] = set()
        self._selected_body: str | None = None
        self._selected_face: int | None = None
        self._face_body: str | None = None
        self._render_mode = "shaded"
        self.sketch = None
        self.tool_mode = "select"
        self.gizmo_targets: list[str] = []
        self.gizmo_snap_step = 1.0
        self.gizmo_rotate_step = 5.0
        self._gizmo_hover: str | None = None
        self._gizmo_drag: dict | None = None
        self._gizmo_last_value = 0.0
        self._preview_ids: list[str] = []
        self._preview_M: np.ndarray | None = None
        self.gizmo_pivot: tuple[float, float, float] | None = None

        self._picker = vtkCellPicker()
        self._picker.SetTolerance(0.0005)

        # --- состояние ввода ---
        self._mode: str | None = None
        self._press: tuple[float, float, int, Any] | None = None
        self._last: tuple[float, float] = (0.0, 0.0)
        self._drag_moved = False
        self._band: tuple[float, float, float, float] | None = None
        self._azim = 0.0
        self._elev = 0.0
        self._anim: dict | None = None
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._anim_tick)
        self._hover_time = 0.0

        # --- сетка (адаптивная, плоскость пола XY или плоскость эскиза) ---
        self.grid_visible = True
        self._grid_plane = "XY"
        self.grid_fixed_step: float | None = None
        self._grid_key = None
        self._coord2d = vtkCoordinate()
        self._coord2d.SetCoordinateSystemToNormalizedViewport()

        def _lines_actor(color_key: str, width: float):
            a = vtkActor()
            m = vtkPolyDataMapper()
            m.ScalarVisibilityOff()
            a.SetMapper(m)
            a.PickableOff()
            a.GetProperty().LightingOff()
            a.GetProperty().SetLineWidth(width)
            a.GetProperty().SetColor(*self.colors[color_key])
            a.visibility = 0
            a.SetVisibility(0)
            self.renderer.AddActor(a)
            return a, m

        self._grid_minor_actor, self._grid_minor_mapper = _lines_actor("grid_minor", 1.0)
        self._grid_major_actor, self._grid_major_mapper = _lines_actor("grid_major", 1.15)
        self._grid_axis_x_actor, self._grid_axis_x_mapper = _lines_actor("grid_axis_x", 1.5)
        self._grid_axis_y_actor, self._grid_axis_y_mapper = _lines_actor("grid_axis_y", 1.5)

        # превью эскиза
        self._preview_lines_actor = vtkActor()
        self._preview_pts_actor = vtkActor()
        for a in (self._preview_lines_actor, self._preview_pts_actor):
            a.GetProperty().LightingOff()
            a.GetProperty().SetColor(*self.colors["preview" if a is self._preview_lines_actor else "preview_pt"])
            a.SetVisibility(0)
            self.renderer.AddActor(a)
        self._preview_lines_actor.GetProperty().SetLineWidth(2.2)

        # подсветка выбранной грани
        self._overlay_actor = vtkActor()
        self._overlay_actor.SetVisibility(0)
        self._overlay_actor.PickableOff()
        self._overlay_mapper = vtkPolyDataMapper()
        self._overlay_mapper.ScalarVisibilityOff()
        self._overlay_mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-2.0, -2.0)
        self._overlay_actor.SetMapper(self._overlay_mapper)
        self._overlay_actor.GetProperty().SetColor(*self.colors["face_select"])
        self._overlay_actor.GetProperty().LightingOff()
        self._overlay_actor.GetProperty().SetOpacity(0.92)
        self.renderer.AddActor(self._overlay_actor)

        # --- манипулятор перемещения/поворота (2D-оверлей поверх модели, с контрастной подложкой) ---
        self._gizmo_arrow: dict[str, Any] = {}
        self._gizmo_ring: dict[str, Any] = {}
        self._gizmo_halo: dict[tuple[str, str], Any] = {}

        def _mk2d(width: float):
            a = vtkActor2D()
            m = vtkPolyDataMapper2D()
            m.SetTransformCoordinate(self._coord2d)
            m.ScalarVisibilityOff()
            a.SetMapper(m)
            a.PickableOff()
            a.GetProperty().SetLineWidth(width)
            a.SetVisibility(0)
            self.renderer.AddViewProp(a)
            return a, m

        for axis in "XYZ":
            self._gizmo_halo[("arrow", axis)] = _mk2d(7.0)
            self._gizmo_arrow[axis] = _mk2d(2.8)
            self._gizmo_halo[("ring", axis)] = _mk2d(6.6)
            self._gizmo_ring[axis] = _mk2d(2.6)

        # --- навигация (кубик вида + триада) ---
        self._cube_actor = vtkActor2D()
        self._cube_actor.PickableOff()
        self._cube_mapper = vtkPolyDataMapper2D()
        self._cube_mapper.SetTransformCoordinate(self._coord2d)
        self._cube_mapper.ScalarVisibilityOn()
        self._cube_mapper.SetColorModeToDirectScalars()
        self._cube_actor.SetMapper(self._cube_mapper)
        self.renderer.AddViewProp(self._cube_actor)
        self._cube_polys: list[tuple[str, list[tuple[float, float]]]] = []
        self._cube_hover: str | None = None
        self._cube_edges_actor = vtkActor2D()
        self._cube_edges_actor.PickableOff()
        self._cube_edges_mapper = vtkPolyDataMapper2D()
        self._cube_edges_mapper.SetTransformCoordinate(self._coord2d)
        self._cube_edges_mapper.ScalarVisibilityOff()
        self._cube_edges_actor.SetMapper(self._cube_edges_mapper)
        self._cube_edges_actor.GetProperty().SetColor(*self.colors["cube_edge"])
        self._cube_edges_actor.GetProperty().SetLineWidth(1.2)
        self.renderer.AddViewProp(self._cube_edges_actor)

        self._triad_actor = vtkActor2D()
        self._triad_actor.PickableOff()
        self._triad_mapper = vtkPolyDataMapper2D()
        self._triad_mapper.SetTransformCoordinate(self._coord2d)
        self._triad_mapper.ScalarVisibilityOn()
        self._triad_mapper.SetColorModeToDirectScalars()
        self._triad_actor.SetMapper(self._triad_mapper)
        self._triad_actor.GetProperty().SetLineWidth(2.5)
        self.renderer.AddViewProp(self._triad_actor)
        self._triad_targets: dict[str, tuple[float, float]] = {}
        self._triad_hover: str | None = None
        self._axis_texts: dict[str, vtkTextActor] = {}
        for name, key in (("X", "axis_x"), ("Y", "axis_y"), ("Z", "axis_z")):
            ta = vtkTextActor()
            ta.SetInput(name)
            ta.PickableOff()
            tp = ta.GetTextProperty()
            tp.SetFontSize(13)
            tp.SetBold(True)
            tp.SetColor(*self.colors[key])
            tp.SetFontFamilyToArial()
            ta.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
            self.renderer.AddViewProp(ta)
            self._axis_texts[name] = ta

        # --- масштабная линейка ---
        self._scale_actor = vtkActor2D()
        self._scale_actor.PickableOff()
        self._scale_mapper = vtkPolyDataMapper2D()
        self._scale_mapper.SetTransformCoordinate(self._coord2d)
        self._scale_mapper.ScalarVisibilityOff()
        self._scale_actor.SetMapper(self._scale_mapper)
        self._scale_actor.GetProperty().SetColor(*self.colors["muted"])
        self._scale_actor.GetProperty().SetLineWidth(1.6)
        self.renderer.AddViewProp(self._scale_actor)
        self._scale_text = vtkTextActor()
        self._scale_text.PickableOff()
        tp = self._scale_text.GetTextProperty()
        tp.SetFontSize(12)
        tp.SetColor(*self.colors["muted"])
        tp.SetFontFamilyToArial()
        self._scale_text.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
        self.renderer.AddViewProp(self._scale_text)

        # --- рамка выделения ---
        self._band_fill_actor = vtkActor2D()
        self._band_fill_actor.PickableOff()
        self._band_fill_mapper = vtkPolyDataMapper2D()
        self._band_fill_mapper.SetTransformCoordinate(self._coord2d)
        self._band_fill_mapper.ScalarVisibilityOff()
        self._band_fill_actor.SetMapper(self._band_fill_mapper)
        self._band_fill_actor.GetProperty().SetColor(*self.colors["band"])
        self._band_fill_actor.GetProperty().SetOpacity(0.14)
        self._band_fill_actor.SetVisibility(0)
        self.renderer.AddViewProp(self._band_fill_actor)
        self._band_line_actor = vtkActor2D()
        self._band_line_actor.PickableOff()
        self._band_line_mapper = vtkPolyDataMapper2D()
        self._band_line_mapper.SetTransformCoordinate(self._coord2d)
        self._band_line_mapper.ScalarVisibilityOff()
        self._band_line_actor.SetMapper(self._band_line_mapper)
        self._band_line_actor.GetProperty().SetColor(*self.colors["band"])
        self._band_line_actor.GetProperty().SetLineWidth(1.4)
        self._band_line_actor.SetVisibility(0)
        self.renderer.AddViewProp(self._band_line_actor)

        self.iren.installEventFilter(self)
        self._update_nav()
        self.render()

    # ------------------------------------------------------------------ тема
    def set_theme(self, theme: str) -> None:
        self.theme = theme if theme in COLORS else "dark"
        self.colors = dict(COLORS[self.theme])
        self.renderer.SetBackground2(*self.colors["bg_bottom"])
        self.renderer.SetBackground(*self.colors["bg_top"])
        self._overlay_actor.GetProperty().SetColor(*self.colors["face_select"])
        self._preview_lines_actor.GetProperty().SetColor(*self.colors["preview"])
        self._preview_pts_actor.GetProperty().SetColor(*self.colors["preview_pt"])
        self._band_fill_actor.GetProperty().SetColor(*self.colors["band"])
        self._band_line_actor.GetProperty().SetColor(*self.colors["band"])
        for name, key in (("X", "axis_x"), ("Y", "axis_y"), ("Z", "axis_z")):
            self._axis_texts[name].GetTextProperty().SetColor(*self.colors[key])
        self._cube_edges_actor.GetProperty().SetColor(*self.colors["cube_edge"])
        self._scale_actor.GetProperty().SetColor(*self.colors["muted"])
        self._scale_text.GetTextProperty().SetColor(*self.colors["muted"])
        self._apply_grid_colors()
        for tv in self.items.values():
            tv.color = self.colors["mesh"] if tv.is_mesh else self.colors["body"]
            tv.edge_actor.GetProperty().SetColor(*self.colors["edge"])
        self._apply_selection_colors()
        self.grid_key_reset()
        self.render()

    def _apply_grid_colors(self) -> None:
        self._grid_minor_actor.GetProperty().SetColor(*self.colors["grid_minor"])
        self._grid_major_actor.GetProperty().SetColor(*self.colors["grid_major"])
        self._grid_axis_x_actor.GetProperty().SetColor(*self.colors["grid_axis_x"])
        self._grid_axis_y_actor.GetProperty().SetColor(*self.colors["grid_axis_y"])

    # ------------------------------------------------------------------ сетка
    def grid_key_reset(self) -> None:
        self._grid_key = None

    def set_grid_visible(self, visible: bool) -> None:
        self.grid_visible = bool(visible)
        self._grid_key = None
        self.render()

    def set_grid_plane(self, plane: str) -> None:
        if plane not in geom.PLANES:
            plane = "XY"
        if plane != self._grid_plane:
            self._grid_plane = plane
            self._grid_key = None
            self.render()

    def set_grid_fixed_step(self, step: float | None) -> None:
        self.grid_fixed_step = float(step) if step else None
        self._grid_key = None
        self.render()

    def _set_grid_pd(self, actor, mapper, segments, visible: bool) -> None:
        if segments and visible:
            mapper.SetInputData(_make_lines_polydata(segments))
            actor.SetVisibility(1)
        else:
            actor.SetVisibility(0)

    def _update_grid(self) -> None:
        plane = self._grid_plane
        o, eu, ev, en = geom.PLANES[plane]
        eu = np.array(eu, dtype=float)
        ev = np.array(ev, dtype=float)
        o = np.array(o, dtype=float)
        ww = max(1.0, float(self.iren.width()))
        wh = max(1.0, float(self.iren.height()))
        rw, rh = self._render_size()
        wpp_log = max(1e-9, self._world_per_pixel() * (rw / ww))
        cam = self._camera()
        fp = np.array(cam.GetFocalPoint(), dtype=float)
        cam_pos = np.array(cam.GetPosition(), dtype=float)
        dist = float(np.linalg.norm(cam_pos - fp))
        if cam.GetParallelProjection():
            half_v = float(cam.GetParallelScale())
        else:
            half_v = dist * math.tan(math.radians(cam.GetViewAngle()) / 2.0)
        aspect = ww / wh
        half_u = half_v * aspect
        u_c = float(np.dot(fp - o, eu))
        v_c = float(np.dot(fp - o, ev))
        if self.grid_fixed_step:
            minor = float(self.grid_fixed_step)
            for _ in range(12):
                if minor / wpp_log >= 3.5:
                    break
                minor *= 10.0
        else:
            minor = 10000.0
            for cand in (0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 5000.0, 10000.0):
                if cand / wpp_log >= 5.0:
                    minor = float(cand)
                    break
        major = minor * 10.0
        ext = max(half_u, half_v) * 1.18 + major * 2.0
        u0 = math.floor((u_c - ext) / major) * major
        u1 = math.ceil((u_c + ext) / major) * major
        v0 = math.floor((v_c - ext) / major) * major
        v1 = math.ceil((v_c + ext) / major) * major
        key = (plane, round(minor, 6), round(u0, 4), round(u1, 4), round(v0, 4), round(v1, 4), bool(self.grid_visible))
        if key == self._grid_key:
            return
        self._grid_key = key
        vis = bool(self.grid_visible)
        off = -0.02
        minor_segs: list = []
        major_segs: list = []
        axis_x_segs: list = []
        axis_y_segs: list = []
        if vis:
            n_u = int(round((u1 - u0) / minor))
            n_v = int(round((v1 - v0) / minor))
            if 0 < n_u + n_v <= 700:
                ratio = max(1, int(round(major / minor)))
                for i in range(0, n_u + 1):
                    if i % ratio == 0:
                        continue
                    u = u0 + i * minor
                    minor_segs.append((geom.plane_to_3d(plane, u, v0, off), geom.plane_to_3d(plane, u, v1, off)))
                for j in range(0, n_v + 1):
                    if j % ratio == 0:
                        continue
                    v = v0 + j * minor
                    minor_segs.append((geom.plane_to_3d(plane, u0, v, off), geom.plane_to_3d(plane, u1, v, off)))
            nm_u = int(round((u1 - u0) / major))
            nm_v = int(round((v1 - v0) / major))
            for i in range(0, nm_u + 1):
                u = u0 + i * major
                major_segs.append((geom.plane_to_3d(plane, u, v0, off), geom.plane_to_3d(plane, u, v1, off)))
            for j in range(0, nm_v + 1):
                v = v0 + j * major
                major_segs.append((geom.plane_to_3d(plane, u0, v, off), geom.plane_to_3d(plane, u1, v, off)))
            if v0 <= 0.0 <= v1:
                axis_x_segs.append((geom.plane_to_3d(plane, u0, 0.0, off), geom.plane_to_3d(plane, u1, 0.0, off)))
            if u0 <= 0.0 <= u1:
                axis_y_segs.append((geom.plane_to_3d(plane, 0.0, v0, off), geom.plane_to_3d(plane, 0.0, v1, off)))
        self._set_grid_pd(self._grid_minor_actor, self._grid_minor_mapper, minor_segs, vis)
        self._set_grid_pd(self._grid_major_actor, self._grid_major_mapper, major_segs, vis)
        self._set_grid_pd(self._grid_axis_x_actor, self._grid_axis_x_mapper, axis_x_segs, vis)
        self._set_grid_pd(self._grid_axis_y_actor, self._grid_axis_y_mapper, axis_y_segs, vis)

    # ------------------------------------------------------------------ сцена
    def set_scene(self, items: list[dict[str, Any]]) -> None:
        for tv in self.items.values():
            self.renderer.RemoveActor(tv.actor)
            self.renderer.RemoveActor(tv.edge_actor)
        self.items.clear()
        self._actor_to_body.clear()
        self._preview_ids = []
        self._preview_M = None

        bboxes = []
        for item in items:
            bid = item["id"]
            shape = item.get("shape")
            mesh = item.get("mesh")
            try:
                if shape is not None:
                    md = geom.tessellate(shape, item.get("lin_defl", 0.05), item.get("ang_defl", 0.22))
                    if len(md.triangles) == 0:
                        continue
                    if md.face_edges is None:
                        md.face_edges = np.zeros((0, 2), dtype=np.int32)
                    base_color = tuple(self.colors["body"])
                    is_mesh = False
                    face_ids = md.tri_face
                elif mesh is not None:
                    pts, tris = mesh
                    pts = np.asarray(pts, dtype=np.float32).reshape(-1, 3)
                    tris2 = np.asarray(tris, dtype=np.int32).reshape(-1, 3)
                    if len(tris2) == 0:
                        continue
                    md = MeshData(pts, tris2, np.full(len(tris2), -1, dtype=np.int32), [], None)
                    base_color = tuple(self.colors["mesh"])
                    is_mesh = True
                    face_ids = md.tri_face
                else:
                    continue
            except Exception:
                continue
            pd = _make_polydata(md.points, md.triangles)
            normals = vtkPolyDataNormals()
            normals.SetInputData(pd)
            normals.SetFeatureAngle(35.0)
            normals.SplittingOn()
            normals.ConsistencyOn()
            normals.AutoOrientNormalsOff()
            normals.ComputePointNormalsOn()
            try:
                normals.Update()
                surf_pd = normals.GetOutput()
                if surf_pd.GetNumberOfCells() != len(md.triangles):
                    surf_pd = pd
            except Exception:
                surf_pd = pd
            mapper = vtkPolyDataMapper()
            mapper.SetInputData(surf_pd)
            mapper.ScalarVisibilityOff()
            actor = vtkActor()
            actor.SetMapper(mapper)
            prop = actor.GetProperty()
            prop.SetColor(*base_color)
            prop.SetInterpolationToPhong()
            prop.SetAmbient(0.20)
            prop.SetDiffuse(0.78)
            prop.SetSpecular(0.22)
            prop.SetSpecularPower(28)
            actor.PickableOn()

            fe = vtkFeatureEdges()
            fe.SetInputData(pd)
            fe.BoundaryEdgesOn()
            fe.FeatureEdgesOn()
            fe.SetFeatureAngle(32.0)
            fe.ManifoldEdgesOff()
            fe.NonManifoldEdgesOff()
            fe.ColoringOff()
            try:
                fe.Update()
                fe_pd = fe.GetOutput()
            except Exception:
                fe_pd = vtkPolyData()
            emapper = vtkPolyDataMapper()
            emapper.SetInputData(fe_pd)
            emapper.ScalarVisibilityOff()
            eactor = vtkActor()
            eactor.SetMapper(emapper)
            eactor.PickableOff()
            eprop = eactor.GetProperty()
            eprop.SetColor(*self.colors["edge"])
            eprop.SetLineWidth(1.35)
            eprop.LightingOff()

            self.renderer.AddActor(actor)
            self.renderer.AddActor(eactor)
            bb = self._mesh_bbox(md.points)
            tv = BodyVisual(bid, actor, eactor, md, face_ids, base_color, is_mesh, bb)
            self.items[bid] = tv
            self._actor_to_body[actor] = bid
            bboxes.append(bb)

        if bboxes:
            self._scene_bbox = (
                min(b[0] for b in bboxes), min(b[1] for b in bboxes), min(b[2] for b in bboxes),
                max(b[3] for b in bboxes), max(b[4] for b in bboxes), max(b[5] for b in bboxes),
            )
            size = np.array([self._scene_bbox[3] - self._scene_bbox[0],
                             self._scene_bbox[4] - self._scene_bbox[1],
                             self._scene_bbox[5] - self._scene_bbox[2]])
            self._scene_radius = max(1.0, 0.5 * float(np.linalg.norm(size)))
        else:
            self._scene_bbox = (-50.0, -50.0, 0.0, 50.0, 50.0, 20.0)
            self._scene_radius = 60.0

        self._selected_bodies &= set(self.items.keys())
        if self._selected_body not in self._selected_bodies:
            self._selected_body = next(iter(self._selected_bodies), None)
        if self._face_body not in self._selected_bodies:
            self._face_body = None
            self._selected_face = None
        self._apply_selection_colors()
        self._refresh_overlay()
        self._apply_render_mode()
        self._update_clip()
        self._grid_key = None
        self._update_nav()
        self._update_gizmo()
        self.render()

    @staticmethod
    def _mesh_bbox(points: np.ndarray):
        if len(points) == 0:
            return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        mn = points.min(axis=0)
        mx = points.max(axis=0)
        return (float(mn[0]), float(mn[1]), float(mn[2]), float(mx[0]), float(mx[1]), float(mx[2]))

    def set_render_mode(self, mode: str) -> None:
        self._render_mode = mode
        self._apply_render_mode()
        self.render()

    def _apply_render_mode(self) -> None:
        wire = self._render_mode == "wireframe"
        for tv in self.items.values():
            tv.actor.SetVisibility(0 if wire else 1)
            tv.edge_actor.GetProperty().SetLineWidth(1.9 if wire else 1.35)

    # ------------------------------------------------------------------ выбор
    def set_selection(self, body_id: str | None, face: int | None) -> None:
        self.set_selection_multi([body_id] if body_id else [], body_id if face is not None else None, face)

    def set_selection_multi(self, ids: list[str], face_body: str | None = None, face: int | None = None) -> None:
        ids = [i for i in ids if i in self.items]
        self._selected_bodies = set(ids)
        self._selected_body = face_body if face_body in self._selected_bodies else (ids[-1] if ids else None)
        if face_body in self._selected_bodies and face is not None and int(face) >= 0:
            self._face_body = face_body
            self._selected_face = int(face)
        else:
            self._face_body = None
            self._selected_face = None
        self._apply_selection_colors()
        self._refresh_overlay()
        self._update_gizmo()
        self.render()

    def selection(self) -> tuple[str | None, int | None]:
        return self._selected_body, self._selected_face

    def selected_bodies(self) -> list[str]:
        return [b for b in self.items if b in self._selected_bodies]

    def _apply_selection_colors(self) -> None:
        for bid, tv in self.items.items():
            if bid in self._selected_bodies:
                tv.actor.GetProperty().SetColor(*self.colors["select"])
            else:
                tv.actor.GetProperty().SetColor(*tv.color)
        if self._preview_M is not None and self._preview_ids:
            self.set_preview_matrix(self._preview_ids, self._preview_M)

    def _refresh_overlay(self) -> None:
        fb = self._face_body
        tv = self.items.get(fb or "")
        if tv is None or self._selected_face is None or tv.is_mesh:
            self._overlay_actor.SetVisibility(0)
            return
        fid = self._selected_face
        mask = tv.face_ids == fid
        tris = tv.md.triangles[mask]
        if len(tris) == 0:
            self._overlay_actor.SetVisibility(0)
            return
        pd = _make_polydata(tv.md.points, tris)
        self._overlay_mapper.SetInputData(pd)
        self._overlay_actor.SetVisibility(1)

    def set_preview_matrix(self, ids: list[str], M) -> None:
        """Временная матрица 4x4 для акторов тел (предпросмотр перетаскивания без перестроения)."""
        vm = None
        if M is not None:
            M = np.asarray(M, dtype=float)
            vm = vtkMatrix4x4()
            for i in range(4):
                for j in range(4):
                    vm.SetElement(i, j, float(M[i, j]))
        self._preview_ids = list(ids)
        self._preview_M = None if M is None else np.asarray(M, dtype=float)
        for bid in ids:
            tv = self.items.get(bid)
            if tv is not None:
                tv.actor.SetUserMatrix(vm)
                tv.edge_actor.SetUserMatrix(vm)
                if self._face_body == bid:
                    self._overlay_actor.SetUserMatrix(vm)
        self.render()

    # ------------------------------------------------------------------ манипулятор
    def set_tool_mode(self, mode: str) -> None:
        self.tool_mode = mode if mode in ("select", "move", "rotate", "scale", "mirror") else "select"
        self._gizmo_hover = None
        self._gizmo_drag = None
        self._update_gizmo()
        self.render()

    def set_gizmo_targets(self, ids: list[str], pivot=None) -> None:
        self.gizmo_targets = [i for i in ids if i in self.items]
        self.gizmo_pivot = tuple(float(v) for v in pivot) if pivot is not None else None
        self._update_gizmo()
        self.render()

    def _gizmo_center(self):
        if self.gizmo_pivot is not None and self.gizmo_targets:
            return np.array(self.gizmo_pivot, dtype=float)
        prim = self._selected_body
        order = ([prim] if prim else []) + [b for b in self.gizmo_targets if b != prim]
        for bid in order:
            tv = self.items.get(bid)
            if tv is not None:
                bb = tv.bbox
                return np.array([(bb[0] + bb[3]) / 2.0, (bb[1] + bb[4]) / 2.0, (bb[2] + bb[5]) / 2.0], dtype=float)
        return None

    def _gizmo_geom(self):
        c = self._gizmo_center()
        if c is None:
            return None, 0.0
        ww = max(1.0, float(self.iren.width()))
        rw, _rh = self._render_size()
        wpp_log = max(1e-9, self._world_per_pixel() * (rw / ww))
        L = 96.0 * wpp_log
        return c, L

    def _pd2d_px(self, lines_px=(), polys_px=()) -> vtkPolyData:
        """Полидата в нормализованных координатах вьюпорта из ломаных/полигонов в логических px (начало — левый верх)."""
        ww = max(1.0, float(self.iren.width()))
        wh = max(1.0, float(self.iren.height()))
        all_pts: list[tuple[float, float, float]] = []
        l_conn: list[int] = []
        l_off: list[int] = [0]
        p_conn: list[int] = []
        p_off: list[int] = [0]
        for pts in lines_px:
            i0 = len(all_pts)
            for p in pts:
                all_pts.append((p[0] / ww, 1.0 - p[1] / wh, 0.0))
            l_conn.extend(range(i0, i0 + len(pts)))
            l_off.append(len(l_conn))
        for pts in polys_px:
            i0 = len(all_pts)
            for p in pts:
                all_pts.append((p[0] / ww, 1.0 - p[1] / wh, 0.0))
            p_conn.extend(range(i0, i0 + len(pts)))
            p_off.append(len(p_conn))
        pd = vtkPolyData()
        vp = vtkPoints()
        vp.SetData(numpy_to_vtk(np.asarray(all_pts, dtype=np.float32), deep=1))
        pd.SetPoints(vp)
        if l_conn:
            ca = vtkCellArray()
            ca.SetData(numpy_to_vtkIdTypeArray(np.asarray(l_off, dtype=np.int64), deep=1),
                       numpy_to_vtkIdTypeArray(np.asarray(l_conn, dtype=np.int64), deep=1))
            pd.SetLines(ca)
        if p_conn:
            ca = vtkCellArray()
            ca.SetData(numpy_to_vtkIdTypeArray(np.asarray(p_off, dtype=np.int64), deep=1),
                       numpy_to_vtkIdTypeArray(np.asarray(p_conn, dtype=np.int64), deep=1))
            pd.SetPolys(ca)
        return pd

    def _gizmo_show(self, axis: str, mode: str, visible: bool) -> None:
        self._gizmo_arrow[axis][0].SetVisibility(1 if (visible and mode == "move") else 0)
        self._gizmo_halo[("arrow", axis)][0].SetVisibility(1 if (visible and mode == "move") else 0)
        self._gizmo_ring[axis][0].SetVisibility(1 if (visible and mode == "rotate") else 0)
        self._gizmo_halo[("ring", axis)][0].SetVisibility(1 if (visible and mode == "rotate") else 0)

    def _update_gizmo(self) -> None:
        visible = self.tool_mode in ("move", "rotate") and self.sketch is None and bool(self.gizmo_targets)
        c, L = self._gizmo_geom() if visible else (None, 0.0)
        if c is None or L <= 0:
            for axis in "XYZ":
                self._gizmo_show(axis, self.tool_mode, False)
            return
        active = self._gizmo_drag["axis"] if self._gizmo_drag is not None else self._gizmo_hover
        halo_col = self.colors["gizmo_halo"]
        cpx = np.array(self.world_to_qt(c), dtype=float)
        if self.tool_mode == "move":
            for axis in "XYZ":
                tip3 = c + AXIS_VECTORS[axis] * L
                tip = np.array(self.world_to_qt(tip3), dtype=float)
                dvec = tip - cpx
                ln = float(np.linalg.norm(dvec))
                actor, mapper = self._gizmo_arrow[axis]
                h_actor, h_mapper = self._gizmo_halo[("arrow", axis)]
                if ln < 6.0:
                    self._gizmo_show(axis, "move", False)
                    continue
                u = dvec / ln
                perp = np.array([-u[1], u[0]])
                head_len = min(16.0, ln * 0.35)
                head_half = 6.0
                base = tip - u * head_len
                shaft = [tuple(cpx), tuple(base + u * 1.0)]
                tri = [tip, base + perp * head_half, base - perp * head_half]
                g = (tri[0] + tri[1] + tri[2]) / 3.0
                halo_tri = [g + (pt - g) * 1.55 for pt in tri]
                h_mapper.SetInputData(self._pd2d_px(lines_px=[shaft], polys_px=[[tuple(p) for p in halo_tri]]))
                h_actor.GetProperty().SetColor(*halo_col)
                h_actor.SetVisibility(1)
                mapper.SetInputData(self._pd2d_px(lines_px=[shaft], polys_px=[[tuple(p) for p in tri]]))
                col = self.colors["gizmo_hi"] if active == axis else self.colors[f"gizmo_{axis.lower()}"]
                actor.GetProperty().SetColor(*col)
                actor.SetVisibility(1)
                self._gizmo_ring[axis][0].SetVisibility(0)
                self._gizmo_halo[("ring", axis)][0].SetVisibility(0)
        else:
            segs_n = 72
            for axis in "XYZ":
                b1, b2 = AXIS_BASIS[axis]
                rad = 0.82 * L
                pts = []
                for i in range(segs_n + 1):
                    ang = 2.0 * math.pi * i / segs_n
                    p = c + rad * (math.cos(ang) * b1 + math.sin(ang) * b2)
                    pts.append(self.world_to_qt(p))
                actor, mapper = self._gizmo_ring[axis]
                h_actor, h_mapper = self._gizmo_halo[("ring", axis)]
                pd = self._pd2d_px(lines_px=[pts])
                h_mapper.SetInputData(pd)
                h_actor.GetProperty().SetColor(*halo_col)
                h_actor.SetVisibility(1)
                mapper.SetInputData(pd)
                col = self.colors["gizmo_hi"] if active == axis else self.colors[f"gizmo_{axis.lower()}"]
                actor.GetProperty().SetColor(*col)
                actor.SetVisibility(1)
                self._gizmo_arrow[axis][0].SetVisibility(0)
                self._gizmo_halo[("arrow", axis)][0].SetVisibility(0)

    def world_to_qt(self, p) -> tuple[float, float]:
        self.renderer.SetWorldPoint(float(p[0]), float(p[1]), float(p[2]), 1.0)
        self.renderer.WorldToDisplay()
        dx, dy, _dz = self.renderer.GetDisplayPoint()
        rw, rh = self._render_size()
        ww = max(1.0, float(self.iren.width()))
        wh = max(1.0, float(self.iren.height()))
        return (dx * ww / max(1, rw), wh - dy * wh / max(1, rh))

    def _gizmo_hit(self, x: float, y: float) -> str | None:
        if self.tool_mode not in ("move", "rotate") or self.sketch is not None or not self.gizmo_targets:
            return None
        c, L = self._gizmo_geom()
        if c is None or L <= 0:
            return None
        best_axis, best_d = None, 1e18
        if self.tool_mode == "move":
            c2 = np.array(self.world_to_qt(c))
            for axis in "XYZ":
                tip = c + AXIS_VECTORS[axis] * L
                t2 = np.array(self.world_to_qt(tip))
                seg = t2 - c2
                seg_len = float(np.linalg.norm(seg))
                if seg_len < 4.0:
                    continue
                t = float(np.dot(np.array([x, y]) - c2, seg)) / (seg_len * seg_len)
                if t < 0.10 or t > 1.12:
                    continue
                proj = c2 + seg * max(0.0, min(1.0, t))
                d = float(np.linalg.norm(np.array([x, y]) - proj))
                if d < 11.0 and d < best_d:
                    best_axis, best_d = axis, d
        else:
            rad = 0.82 * L
            for axis in "XYZ":
                b1, b2 = AXIS_BASIS[axis]
                prev = None
                for i in range(49):
                    ang = 2.0 * math.pi * i / 48
                    p = c + rad * (math.cos(ang) * b1 + math.sin(ang) * b2)
                    q = np.array(self.world_to_qt(p))
                    if prev is not None:
                        d = _point_seg_dist(x, y, prev, q)
                        if d < best_d:
                            best_axis, best_d = axis, d
                    prev = q
            if best_d > 9.0:
                return None
        return best_axis

    def _start_gizmo_drag(self, axis: str, x: float, y: float) -> None:
        c, L = self._gizmo_geom()
        if c is None:
            return
        state: dict[str, Any] = {"axis": axis, "c": c, "L": L, "value": 0.0, "mods": 0}
        p0, dirv = self._ray_at(x, y)
        if self.tool_mode == "move":
            t = _ray_axis_param(p0, dirv, c, AXIS_VECTORS[axis])
            if t is None:
                self._mode = None
                return
            state["t0"] = t
        else:
            ang = _ray_plane_angle(p0, dirv, c, AXIS_VECTORS[axis], *AXIS_BASIS[axis])
            if ang is None:
                self._mode = None
                return
            state["a_prev"] = ang
            state["a_acc"] = 0.0
        self._gizmo_drag = state
        self._gizmo_last_value = 0.0
        self._update_gizmo()
        self.render()
        self.gizmo_drag_started.emit(axis)

    def _update_gizmo_drag(self, x: float, y: float, mods) -> None:
        st = self._gizmo_drag
        if st is None:
            return
        axis = st["axis"]
        c = st["c"]
        p0, dirv = self._ray_at(x, y)
        free = bool(mods & Qt.AltModifier)
        if self.tool_mode == "move":
            t = _ray_axis_param(p0, dirv, c, AXIS_VECTORS[axis])
            if t is None:
                return
            delta = t - st["t0"]
            if not free and self.gizmo_snap_step > 0:
                delta = round(delta / self.gizmo_snap_step) * self.gizmo_snap_step
            val = float(delta)
        else:
            ang = _ray_plane_angle(p0, dirv, c, AXIS_VECTORS[axis], *AXIS_BASIS[axis])
            if ang is None:
                return
            step = ang - st["a_prev"]
            while step > math.pi:
                step -= 2 * math.pi
            while step < -math.pi:
                step += 2 * math.pi
            st["a_prev"] = ang
            st["a_acc"] = float(st["a_acc"]) + step
            val = math.degrees(-float(st["a_acc"]))
            if not free and self.gizmo_rotate_step > 0:
                val = round(val / self.gizmo_rotate_step) * self.gizmo_rotate_step
        st["value"] = val
        if abs(val - self._gizmo_last_value) > 1e-9:
            self._gizmo_last_value = val
            self.gizmo_drag.emit(axis, val)

    def _finish_gizmo_drag(self) -> None:
        st = self._gizmo_drag
        if st is None:
            return
        self._gizmo_drag = None
        self._mode = None
        self._press = None
        self._update_gizmo()
        self.render()
        self.gizmo_drag_finished.emit(st["axis"], float(st.get("value", 0.0)))

    def _ray_at(self, x: float, y: float):
        xv, yv = self._qt_to_pixels(x, y)
        return self.screen_ray_pixels(xv, yv)

    # ------------------------------------------------------------------ камера
    def _camera(self):
        return self.renderer.GetActiveCamera()

    def _basis(self):
        cam = self._camera()
        f = _unit(cam.GetDirectionOfProjection())
        up = _unit(cam.GetViewUp())
        right = _unit(np.cross(f, up))
        up2 = _unit(np.cross(right, f))
        d = -f
        return d, f, right, up2

    def _render_size(self) -> tuple[int, int]:
        try:
            w, h = self.rw.GetSize()
            if w > 0 and h > 0:
                return int(w), int(h)
        except Exception:
            pass
        return max(1, self.width()), max(1, self.height())

    def _update_clip(self) -> None:
        cam = self._camera()
        pos = np.array(cam.GetPosition(), dtype=float)
        fp = np.array(cam.GetFocalPoint(), dtype=float)
        dist = float(np.linalg.norm(pos - fp))
        R = max(self._scene_radius, 1.0)
        near = max(0.01, dist - 3.2 * R)
        far = dist + 3.2 * R
        cam.SetClippingRange(near, far)

    def fit_all(self, bbox=None, animate: bool = True) -> None:
        if bbox is None:
            if not self.items:
                bbox = (-50.0, -50.0, 0.0, 50.0, 50.0, 20.0)
            else:
                bbox = self._scene_bbox
        cx, cy, cz = (bbox[0] + bbox[3]) / 2.0, (bbox[1] + bbox[4]) / 2.0, (bbox[2] + bbox[5]) / 2.0
        size = np.array([bbox[3] - bbox[0], bbox[4] - bbox[1], bbox[5] - bbox[2]], dtype=float)
        R = max(1.0, 0.5 * float(np.linalg.norm(size)))
        self._scene_radius = R
        center = np.array([cx, cy, cz])
        d, f, right, up = self._basis()
        w, h = self._render_size()
        aspect = w / max(1, h)
        scale = R * 1.10
        if aspect < 1.0:
            scale /= aspect
        dist = R * 3.0
        cam = self._camera()
        if not cam.GetParallelProjection():
            fov = cam.GetViewAngle()
            dist = max(dist, R / max(0.05, math.tan(math.radians(fov) / 2.0)) * 1.25)
        target = {
            "pos": center + d * dist,
            "focal": center,
            "up": np.array(cam.GetViewUp(), dtype=float),
            "scale": scale,
        }
        if animate and self.isVisible():
            self._animate_to(target)
        else:
            self._apply_camera_state(target)
            self.render()
        self.camera_changed.emit()

    def _apply_camera_state(self, st: dict) -> None:
        cam = self._camera()
        cam.SetFocalPoint(*[float(v) for v in st["focal"]])
        cam.SetPosition(*[float(v) for v in st["pos"]])
        cam.SetViewUp(*[float(v) for v in st["up"]])
        cam.SetParallelScale(max(0.01, float(st["scale"])))
        self._pivot = np.array(st["focal"], dtype=float)
        self._update_clip()
        self._update_nav()
        self._update_gizmo()
        self._grid_key = None

    def _animate_to(self, target: dict, ms: int = 220) -> None:
        cam = self._camera()
        cur = {
            "pos": np.array(cam.GetPosition(), dtype=float),
            "focal": np.array(cam.GetFocalPoint(), dtype=float),
            "up": np.array(cam.GetViewUp(), dtype=float),
            "scale": float(cam.GetParallelScale()),
        }
        self._anim = {"t0": time.monotonic(), "ms": max(1, ms) / 1000.0, "from": cur,
                      "to": {k: np.asarray(v, dtype=float) if k != "scale" else float(v) for k, v in target.items()}}
        self._anim_timer.start()

    def _anim_tick(self) -> None:
        a = self._anim
        if a is None:
            self._anim_timer.stop()
            return
        t = (time.monotonic() - a["t0"]) / a["ms"]
        if t >= 1.0:
            t = 1.0
        s = t * t * (3.0 - 2.0 * t)
        st = {}
        for k in ("pos", "focal", "up"):
            st[k] = a["from"][k] * (1.0 - s) + a["to"][k] * s
        st["scale"] = a["from"]["scale"] * (1.0 - s) + a["to"]["scale"] * s
        self._apply_camera_state(st)
        self.render()
        if t >= 1.0:
            self._anim_timer.stop()
            self._anim = None
            self.camera_changed.emit()

    def _cancel_anim(self) -> None:
        if self._anim is not None:
            self._anim = None
            self._anim_timer.stop()
            self.camera_changed.emit()

    @property
    def animating(self) -> bool:
        return self._anim is not None

    def set_view(self, name: str, animate: bool = True) -> None:
        d = np.array(VIEW_DIRS.get(name, VIEW_DIRS["iso"]), dtype=float)
        up = np.array(VIEW_UPS.get(name, VIEW_UPS["iso"]), dtype=float)
        cam = self._camera()
        pivot = self._pivot.copy()
        pos = np.array(cam.GetPosition(), dtype=float)
        dist = max(1e-6, float(np.linalg.norm(pos - pivot)))
        target = {"pos": pivot + d * dist, "focal": pivot, "up": up, "scale": float(cam.GetParallelScale())}
        if animate:
            self._animate_to(target)
        else:
            self._apply_camera_state(target)
            self.render()
        self.camera_changed.emit()

    def toggle_projection(self) -> None:
        self._cancel_anim()
        cam = self._camera()
        pivot = self._pivot.copy()
        pos = np.array(cam.GetPosition(), dtype=float)
        d = _unit(pos - pivot)
        dist = float(np.linalg.norm(pos - pivot))
        if cam.GetParallelProjection():
            fov = 30.0
            cam.SetViewAngle(fov)
            new_dist = max(1e-3, cam.GetParallelScale() / math.tan(math.radians(fov) / 2.0))
            cam.SetPosition(*[float(v) for v in (pivot + d * new_dist)])
            cam.ParallelProjectionOff()
        else:
            fov = cam.GetViewAngle()
            scale = dist * math.tan(math.radians(fov) / 2.0)
            cam.ParallelProjectionOn()
            cam.SetParallelScale(max(0.01, scale))
        self._update_clip()
        self._update_nav()
        self._grid_key = None
        self.render()
        self.camera_changed.emit()

    def is_parallel(self) -> bool:
        return bool(self._camera().GetParallelProjection())

    def current_direction(self) -> tuple[float, float, float]:
        d, _f, _r, _u = self._basis()
        return (float(d[0]), float(d[1]), float(d[2]))

    def camera_state(self) -> dict:
        cam = self._camera()
        return {
            "pos": [float(v) for v in cam.GetPosition()],
            "focal": [float(v) for v in cam.GetFocalPoint()],
            "up": [float(v) for v in cam.GetViewUp()],
            "scale": float(cam.GetParallelScale()),
            "parallel": bool(cam.GetParallelProjection()),
            "fov": float(cam.GetViewAngle()),
        }

    def set_camera_state(self, st: dict) -> None:
        if not st:
            return
        try:
            cam = self._camera()
            cam.SetFocalPoint(*[float(v) for v in st["focal"]])
            cam.SetPosition(*[float(v) for v in st["pos"]])
            cam.SetViewUp(*[float(v) for v in st["up"]])
            cam.SetParallelScale(max(0.01, float(st.get("scale", 60.0))))
            if st.get("parallel", True):
                cam.ParallelProjectionOn()
            else:
                cam.ParallelProjectionOff()
                cam.SetViewAngle(float(st.get("fov", 30.0)))
            self._pivot = np.array(st["focal"], dtype=float)
            self._update_clip()
            self._update_nav()
            self._update_gizmo()
            self._grid_key = None
            self.render()
        except Exception:
            pass

    def _qt_to_pixels(self, x: float, y: float) -> tuple[float, float]:
        w, h = self._render_size()
        ww, wh = max(1.0, float(self.iren.width())), max(1.0, float(self.iren.height()))
        return x * (w / ww), (wh - y) * (h / wh)

    def _qt_to_norm(self, x: float, y: float) -> tuple[float, float]:
        ww, wh = max(1.0, float(self.iren.width())), max(1.0, float(self.iren.height()))
        return x / ww, 1.0 - y / wh

    def _world_per_pixel(self) -> float:
        cam = self._camera()
        _w, h = self._render_size()
        if cam.GetParallelProjection():
            return 2.0 * cam.GetParallelScale() / max(1, h)
        dist = float(np.linalg.norm(np.array(cam.GetPosition()) - np.array(cam.GetFocalPoint())))
        return 2.0 * dist * math.tan(math.radians(cam.GetViewAngle()) / 2.0) / max(1, h)

    def screen_ray_pixels(self, xv: float, yv: float):
        self.renderer.SetDisplayPoint(xv, yv, 0.0)
        self.renderer.DisplayToWorld()
        p0 = np.array(self.renderer.GetWorldPoint()[:3], dtype=float)
        self.renderer.SetDisplayPoint(xv, yv, 1.0)
        self.renderer.DisplayToWorld()
        p1 = np.array(self.renderer.GetWorldPoint()[:3], dtype=float)
        return p0, p1 - p0

    def screen_to_plane(self, x: float, y: float, plane: str):
        xv, yv = self._qt_to_pixels(x, y)
        p0, dirv = self.screen_ray_pixels(xv, yv)
        o, eu, ev, en = geom.PLANES.get(plane, geom.PLANES["XY"])
        n = np.array(en, dtype=float)
        denom = float(np.dot(n, dirv))
        if abs(denom) < 1e-12:
            return None
        t = float(np.dot(n, np.array(o) - p0)) / denom
        X = p0 + dirv * t
        u = float(np.dot(X - np.array(o), np.array(eu)))
        v = float(np.dot(X - np.array(o), np.array(ev)))
        return (u, v, float(X[0]), float(X[1]), float(X[2]))

    # --- управление камерой ---
    def _init_orbit(self) -> None:
        cam = self._camera()
        pos = np.array(cam.GetPosition(), dtype=float)
        pivot = np.array(cam.GetFocalPoint(), dtype=float)
        d = _unit(pos - pivot)
        self._pivot = pivot
        self._elev = math.degrees(math.asin(max(-1.0, min(1.0, float(d[2])))))
        if abs(float(d[2])) > 0.999:
            up = _unit(cam.GetViewUp())
            self._azim = math.degrees(math.atan2(-float(up[1]), -float(up[0])))
            self._elev = 89.5 if d[2] > 0 else -89.5
        else:
            self._azim = math.degrees(math.atan2(float(d[1]), float(d[0])))

    def _orbit(self, dx: float, dy: float) -> None:
        sens = 0.35
        self._azim -= dx * sens
        self._elev = max(-89.5, min(89.5, self._elev + dy * sens))
        a = math.radians(self._azim)
        e = math.radians(self._elev)
        d = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
        up = np.array([-math.sin(e) * math.cos(a), -math.sin(e) * math.sin(a), math.cos(e)])
        cam = self._camera()
        pos = np.array(cam.GetPosition(), dtype=float)
        dist = max(1e-6, float(np.linalg.norm(pos - self._pivot)))
        cam.SetFocalPoint(*[float(v) for v in self._pivot])
        cam.SetPosition(*[float(v) for v in (self._pivot + d * dist)])
        cam.SetViewUp(*[float(v) for v in up])
        self._update_clip()
        self._update_nav()
        self._grid_key = None
        self.render()

    def _pan(self, dx: float, dy: float) -> None:
        cam = self._camera()
        d, f, right, up = self._basis()
        wpp = self._world_per_pixel() * (self._render_size()[0] / max(1.0, float(self.iren.width())))
        off = right * (-dx * wpp) + up * (dy * wpp)
        pos = np.array(cam.GetPosition(), dtype=float) + off
        fp = np.array(cam.GetFocalPoint(), dtype=float) + off
        cam.SetPosition(*[float(v) for v in pos])
        cam.SetFocalPoint(*[float(v) for v in fp])
        self._pivot = fp.copy()
        self._update_clip()
        self._update_nav()
        self._grid_key = None
        self.render()

    def _zoom(self, steps: float, x: float, y: float) -> None:
        steps = max(-5.0, min(5.0, steps))
        factor = 1.1 ** (-steps)
        cam = self._camera()
        pos = np.array(cam.GetPosition(), dtype=float)
        pivot = np.array(cam.GetFocalPoint(), dtype=float)
        d, f, right, up = self._basis()
        wpp = self._world_per_pixel()
        w, h = self._render_size()
        xv, yv = self._qt_to_pixels(x, y)
        off = right * ((xv - w / 2.0) * wpp) + up * ((yv - h / 2.0) * wpp)
        if cam.GetParallelProjection():
            W = pivot + off
            new_pivot = W - off * factor
            new_scale = max(0.01, cam.GetParallelScale() * factor)
            cam.SetParallelScale(new_scale)
            cam.SetPosition(*[float(v) for v in (pos + (new_pivot - pivot))])
            cam.SetFocalPoint(*[float(v) for v in new_pivot])
            self._pivot = new_pivot
        else:
            W = pivot + off
            new_pos = pos + (W - pos) * (1.0 - factor)
            new_fp = pivot + (W - pivot) * (1.0 - factor)
            cam.SetPosition(*[float(v) for v in new_pos])
            cam.SetFocalPoint(*[float(v) for v in new_fp])
            self._pivot = new_fp
        self._update_clip()
        self._update_nav()
        self._grid_key = None
        self.render()

    # ------------------------------------------------------------------ ввод
    def eventFilter(self, obj, ev):
        if obj is not self.iren:
            return super().eventFilter(obj, ev)
        t = ev.type()
        if t == QEvent.KeyPress:
            key = ev.key()
            if ev.modifiers() & Qt.ControlModifier:
                if key == Qt.Key_Z:
                    self.key_command.emit("undo")
                    return True
                if key == Qt.Key_Y:
                    self.key_command.emit("redo")
                    return True
                if key == Qt.Key_S:
                    self.key_command.emit("save")
                    return True
                if key == Qt.Key_D:
                    self.key_command.emit("duplicate")
                    return True
                return False
            if key == Qt.Key_Escape:
                self.key_command.emit("esc")
                return True
            if key == Qt.Key_F:
                self.key_command.emit("f")
                return True
            if Qt.Key_1 <= key <= Qt.Key_7:
                self.key_command.emit(str(key - Qt.Key_0))
                return True
            if key == Qt.Key_M:
                self.key_command.emit("mode:move")
                return True
            if key == Qt.Key_R:
                self.key_command.emit("mode:rotate")
                return True
            if key == Qt.Key_S:
                self.key_command.emit("mode:select")
                return True
            if key == Qt.Key_K:
                self.key_command.emit("mode:scale")
                return True
            if key == Qt.Key_G:
                self.key_command.emit("mode:mirror")
                return True
            if key == Qt.Key_Delete:
                self.key_command.emit("delete")
                return True
            return False
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseMove,
                 QEvent.MouseButtonDblClick, QEvent.Wheel, QEvent.Leave):
            if t == QEvent.MouseButtonPress:
                self._on_press(ev)
            elif t == QEvent.MouseButtonRelease:
                self._on_release(ev)
            elif t == QEvent.MouseMove:
                self._on_move(ev)
            elif t == QEvent.MouseButtonDblClick:
                if ev.button() == Qt.MiddleButton:
                    self._cancel_anim()
                    self.fit_all(animate=True)
            elif t == QEvent.Wheel:
                self._on_wheel(ev)
            elif t == QEvent.Leave:
                self._on_leave()
            return True
        return super().eventFilter(obj, ev)

    def _mods_add(self, mods) -> bool:
        return bool(mods & (Qt.ControlModifier | Qt.ShiftModifier))

    def _on_press(self, ev) -> None:
        p = ev.position()
        x, y = float(p.x()), float(p.y())
        btn = ev.button()
        mods = ev.modifiers()
        self._cancel_anim()
        self._press = (x, y, btn, mods)
        self._last = (x, y)
        self._drag_moved = False
        try:
            self.iren.setFocus()
        except Exception:
            pass
        if btn == Qt.MiddleButton:
            if mods & Qt.ShiftModifier:
                self._mode = "pan"
            else:
                self._mode = "orbit"
                self._init_orbit()
        elif btn == Qt.LeftButton:
            gz = self._gizmo_hit(x, y) if self.sketch is None else None
            if gz is not None:
                self._mode = "gizmo"
                self._start_gizmo_drag(gz, x, y)
            else:
                self._mode = "left"
                self._band_start = (x, y)
        elif btn == Qt.RightButton:
            self._mode = "right"
        else:
            self._mode = None

    def _on_move(self, ev) -> None:
        p = ev.position()
        x, y = float(p.x()), float(p.y())
        dx = x - self._last[0]
        dy = y - self._last[1]
        self._last = (x, y)
        mods = ev.modifiers()
        if self._mode == "gizmo":
            self._update_gizmo_drag(x, y, mods)
            return
        if self._press is not None:
            px, py = self._press[0], self._press[1]
            if abs(x - px) + abs(y - py) > 4:
                self._drag_moved = True
            if self._drag_moved:
                if self._mode == "orbit":
                    self._orbit(dx, dy)
                elif self._mode == "pan":
                    self._pan(dx, dy)
                elif self._mode == "left" and self.sketch is None:
                    bx, by = getattr(self, "_band_start", (px, py))
                    self._band = (bx, by, x, y)
                    self._update_band()
                return
        # --- наведение (без нажатой кнопки) ---
        nx, ny = self._qt_to_norm(x, y)
        nav = self._nav_hit(nx, ny)
        if nav != self._nav_hover_key():
            self._set_nav_hover(nav)
        if self.sketch is not None:
            if self._press is None:
                hit = self.screen_to_plane(x, y, self.sketch.plane)
                if hit is not None:
                    self.sketch.on_move(hit[0], hit[1])
            return
        if nav is not None:
            self.hover_pos.emit(None)
            return
        if self.tool_mode in ("move", "rotate") and self.gizmo_targets:
            gz = self._gizmo_hit(x, y)
            if gz != self._gizmo_hover:
                self._gizmo_hover = gz
                self._update_gizmo()
                self.render()
            if gz is not None:
                self.nav_hint.emit(self._gizmo_hint(gz))
                self.hover_pos.emit(None)
                return
        now = time.monotonic()
        if now - self._hover_time < 0.04:
            return
        self._hover_time = now
        hit = self._pick_at(x, y)
        self.hover_pos.emit(hit[2] if hit is not None else None)

    def _gizmo_hint(self, axis: str) -> str:
        if self.tool_mode == "move":
            return f"Перемещение вдоль оси {axis}: тяните ЛКМ (Alt — без привязки)"
        return f"Поворот вокруг оси {axis}: тяните ЛКМ (Alt — без привязки)"

    def _on_release(self, ev) -> None:
        p = ev.position()
        x, y = float(p.x()), float(p.y())
        btn = ev.button()
        mods = ev.modifiers()
        mode = self._mode
        if mode == "gizmo":
            self._finish_gizmo_drag()
            return
        moved = self._drag_moved
        press_mods = self._press[3] if self._press is not None else mods
        self._mode = None
        self._press = None
        if self._band is not None:
            self._band = None
            self._band_fill_actor.SetVisibility(0)
            self._band_line_actor.SetVisibility(0)
            self.render()
        if btn == Qt.LeftButton and mode == "left":
            add = self._mods_add(press_mods)
            if not moved:
                self._handle_left_click(x, y, add, press_mods)
            elif self.sketch is None:
                ids = self._bodies_in_band(x, y)
                self.box_selected.emit(ids, add)
        elif btn == Qt.RightButton and mode == "right" and not moved:
            self.context_requested.emit(ev.globalPosition().toPoint())

    def _on_wheel(self, ev) -> None:
        p = ev.position()
        x, y = float(p.x()), float(p.y())
        self._cancel_anim()
        delta = ev.angleDelta().y()
        if delta == 0:
            delta = ev.pixelDelta().y() * 8
        steps = delta / 120.0
        if steps != 0:
            self._zoom(steps, x, y)

    def _on_leave(self) -> None:
        self.hover_pos.emit(None)
        changed = False
        if self._cube_hover is not None or self._triad_hover is not None:
            self._cube_hover = None
            self._triad_hover = None
            changed = True
        if self._gizmo_hover is not None and self._gizmo_drag is None:
            self._gizmo_hover = None
            changed = True
            self._update_gizmo()
        if changed:
            self._update_nav()
            self.render()
            self.nav_hint.emit("")

    # --- рамка выделения ---
    def _rect2d_pd(self, x0, y0, x1, y1, fill: bool) -> vtkPolyData:
        ww, wh = max(1.0, float(self.iren.width())), max(1.0, float(self.iren.height()))
        a = (min(x0, x1) / ww, 1.0 - max(y0, y1) / wh)
        b = (max(x0, x1) / ww, 1.0 - min(y0, y1) / wh)
        pts = [(a[0], a[1], 0.0), (b[0], a[1], 0.0), (b[0], b[1], 0.0), (a[0], b[1], 0.0)]
        pd = vtkPolyData()
        vp = vtkPoints()
        vp.SetData(numpy_to_vtk(np.asarray(pts, dtype=np.float32), deep=1))
        pd.SetPoints(vp)
        ca = vtkCellArray()
        if fill:
            ca.SetData(numpy_to_vtkIdTypeArray(np.asarray([0, 4], dtype=np.int64), deep=1),
                       numpy_to_vtkIdTypeArray(np.asarray([0, 1, 2, 3], dtype=np.int64), deep=1))
            pd.SetPolys(ca)
        else:
            conn = [0, 1, 1, 2, 2, 3, 3, 0]
            ca.SetData(numpy_to_vtkIdTypeArray(np.asarray([0, 2, 4, 6, 8], dtype=np.int64), deep=1),
                       numpy_to_vtkIdTypeArray(np.asarray(conn, dtype=np.int64), deep=1))
            pd.SetLines(ca)
        return pd

    def _update_band(self) -> None:
        if self._band is None:
            return
        x0, y0, x1, y1 = self._band
        self._band_fill_mapper.SetInputData(self._rect2d_pd(x0, y0, x1, y1, True))
        self._band_line_mapper.SetInputData(self._rect2d_pd(x0, y0, x1, y1, False))
        self._band_fill_actor.SetVisibility(1)
        self._band_line_actor.SetVisibility(1)
        self.render()

    def _bodies_in_band(self, x1: float, y1: float) -> list[str]:
        """Тела, попавшие в рамку: слева-направо — целиком, справа-налево — пересекающие рамку."""
        s = getattr(self, "_band_start", None)
        if s is None:
            return []
        x0, y0 = s
        rx0, rx1 = min(x0, x1), max(x0, x1)
        ry0, ry1 = min(y0, y1), max(y0, y1)
        crossing = x1 < x0 - 2.0
        out = []
        for bid, tv in self.items.items():
            bb = tv.bbox
            corners = [(x, y, z) for x in (bb[0], bb[3]) for y in (bb[1], bb[4]) for z in (bb[2], bb[5])]
            qts = [self.world_to_qt(c) for c in corners]
            xs = [q[0] for q in qts]
            ys = [q[1] for q in qts]
            mnx, mxx, mny, mxy = min(xs), max(xs), min(ys), max(ys)
            if crossing:
                if not (mxx < rx0 or mnx > rx1 or mxy < ry0 or mny > ry1):
                    out.append(bid)
            else:
                if mnx >= rx0 and mxx <= rx1 and mny >= ry0 and mxy <= ry1:
                    out.append(bid)
        return out

    # ------------------------------------------------------------------ навигация (2D)
    def _nav_hover_key(self):
        if self._cube_hover is not None:
            return ("cube", self._cube_hover)
        if self._triad_hover is not None:
            return ("axis", self._triad_hover)
        return None

    def _nav_hit(self, nx: float, ny: float):
        for name, poly in reversed(self._cube_polys):
            if _point_in_poly(nx, ny, poly):
                return ("cube", name)
        ww, wh = max(1.0, float(self.iren.width())), max(1.0, float(self.iren.height()))
        for axis, (tx, ty) in self._triad_targets.items():
            if math.hypot((nx - tx) * ww, (ny - ty) * wh) < 16.0:
                return ("axis", axis)
        return None

    def _set_nav_hover(self, nav) -> None:
        self._cube_hover = nav[1] if nav and nav[0] == "cube" else None
        self._triad_hover = nav[1] if nav and nav[0] == "axis" else None
        self._update_nav()
        self.render()
        if nav is None:
            self.nav_hint.emit("")
        elif nav[0] == "cube":
            self.nav_hint.emit(f"Вид: {VIEW_LABELS.get(nav[1], nav[1])} — нажмите, чтобы перейти")
        else:
            names = {"X": "справа", "Y": "сзади", "Z": "сверху"}
            self.nav_hint.emit(f"Вид вдоль оси {nav[1]} ({names.get(nav[1], '')})")

    def _handle_left_click(self, x: float, y: float, add: bool, mods) -> None:
        nx, ny = self._qt_to_norm(x, y)
        nav = self._nav_hit(nx, ny)
        if nav is not None:
            if nav[0] == "cube":
                self.set_view(nav[1])
            else:
                self.set_view({"X": "right", "Y": "back", "Z": "top"}[nav[1]])
            return
        if self.sketch is not None:
            hit = self.screen_to_plane(x, y, self.sketch.plane)
            if hit is not None:
                self.sketch.on_click(hit[0], hit[1], bool(mods & (Qt.ShiftModifier | Qt.AltModifier)))
            return
        hit = self._pick_at(x, y)
        if hit is None:
            self.clicked.emit("", -1, add)
        else:
            bid, face, _pt = hit
            self.clicked.emit(bid, face, add)

    def _pick_at(self, x: float, y: float):
        if not self.items:
            return None
        xv, yv = self._qt_to_pixels(x, y)
        self._picker.PickFromListOn()
        self._picker.InitializePickList()
        for tv in self.items.values():
            if tv.actor.GetVisibility():
                self._picker.AddPickList(tv.actor)
        ok = self._picker.Pick(xv, yv, 0.0, self.renderer)
        if not ok:
            return None
        actor = self._picker.GetActor()
        bid = self._actor_to_body.get(actor)
        if bid is None or bid not in self.items:
            return None
        tv = self.items[bid]
        cell = int(self._picker.GetCellId())
        face = int(tv.face_ids[cell]) if 0 <= cell < len(tv.face_ids) else -1
        px, py, pz = self._picker.GetPickPosition()
        return bid, face, (float(px), float(py), float(pz))

    # ------------------------------------------------------------------ превью
    def set_preview(self, lines: list[tuple[tuple, tuple]] | None = None, points: list[tuple] | None = None) -> None:
        if lines:
            mapper = vtkPolyDataMapper()
            mapper.SetInputData(_make_lines_polylines(lines))
            mapper.ScalarVisibilityOff()
            self._preview_lines_actor.SetMapper(mapper)
            self._preview_lines_actor.SetVisibility(1)
        else:
            self._preview_lines_actor.SetVisibility(0)
        if points:
            mapper = vtkPolyDataMapper()
            mapper.SetInputData(_make_points_polydata(points))
            mapper.ScalarVisibilityOff()
            self._preview_pts_actor.SetMapper(mapper)
            prop = self._preview_pts_actor.GetProperty()
            prop.SetPointSize(8)
            prop.SetRenderPointsAsSpheres(True)
            self._preview_pts_actor.SetVisibility(1)
        else:
            self._preview_pts_actor.SetVisibility(0)
        self.render()

    # ------------------------------------------------------------------ навигация (2D)
    def _update_nav(self) -> None:
        w, h = self._render_size()
        if w <= 0 or h <= 0:
            return
        d, f, right, up = self._basis()
        ww = max(1.0, float(self.iren.width()))
        wh = max(1.0, float(self.iren.height()))
        # --- кубик ---
        cube_half = 36.0
        cube_px = 2.0 * cube_half
        cx, cy = ww - cube_half - 16.0, wh - cube_half - 16.0
        cxn, cyn = cx / ww, cy / wh
        faces = []
        for normal, t1, t2, view in CUBE_FACES:
            n = np.array(normal, dtype=float)
            if float(np.dot(n, d)) <= 0.06:
                continue
            u1, u2 = np.array(t1, dtype=float), np.array(t2, dtype=float)
            corners = [n * 0.5 + u1 * s1 * 0.5 + u2 * s2 * 0.5 for s1, s2 in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            poly = []
            for c in corners:
                sx, sy = float(np.dot(c, right)), float(np.dot(c, up))
                poly.append((cxn + sx * cube_px / ww, cyn + sy * cube_px / wh))
            depth = float(np.dot(n * 0.5, d))
            faces.append((depth, view, poly, n))
        faces.sort(key=lambda x: x[0])
        self._cube_polys = [(v, p) for _dep, v, p, _n in faces]
        cube_edges = []
        for _dep, _view, poly, _n in faces:
            for i in range(4):
                cube_edges.append((poly[i], poly[(i + 1) % 4]))
        if cube_edges:
            epd = vtkPolyData()
            evp = vtkPoints()
            evp.SetData(numpy_to_vtk(np.asarray([(q[0], q[1], 0.0) for seg in cube_edges for q in seg], dtype=np.float32), deep=1))
            epd.SetPoints(evp)
            eca = vtkCellArray()
            nseg = len(cube_edges)
            eca.SetData(numpy_to_vtkIdTypeArray(np.arange(0, 2 * nseg + 1, 2, dtype=np.int64), deep=1),
                        numpy_to_vtkIdTypeArray(np.arange(0, 2 * nseg, dtype=np.int64), deep=1))
            epd.SetLines(eca)
            self._cube_edges_mapper.SetInputData(epd)
            self._cube_edges_actor.SetVisibility(1)
        else:
            self._cube_edges_actor.SetVisibility(0)
        pd = vtkPolyData()
        pts = []
        polys = []
        cols = []
        for depth, view, poly, n in faces:
            i0 = len(pts)
            for (px, py) in poly:
                pts.append((px, py, 0.0))
            polys.append((i0, i0 + 1, i0 + 2, i0 + 3))
            if self._cube_hover == view:
                c = self.colors["cube_hover"]
            else:
                base = np.array(self.colors["cube"])
                shade = 0.72 + 0.34 * (depth + 0.5)
                c = tuple(np.clip(base * shade, 0, 1))
            rgb = tuple(int(255 * max(0.0, min(1.0, float(v)))) for v in c)
            cols.extend([rgb] * 2)
        if pts:
            vp = vtkPoints()
            vp.SetData(numpy_to_vtk(np.asarray(pts, dtype=np.float32), deep=1))
            pd.SetPoints(vp)
            ca = vtkCellArray()
            offs = []
            conn = []
            for k, quad in enumerate(polys):
                offs.append(k * 4)
                conn.extend(quad[:2])
                conn.extend(quad[2:4])
            offs_arr = np.asarray(offs + [len(conn)], dtype=np.int64)
            ca.SetData(numpy_to_vtkIdTypeArray(offs_arr, deep=1), numpy_to_vtkIdTypeArray(np.asarray(conn, dtype=np.int64), deep=1))
            pd.SetPolys(ca)
            arr = numpy_to_vtk(np.asarray(cols, dtype=np.uint8).reshape(-1, 3), deep=1, array_type=VTK_UNSIGNED_CHAR)
            pd.GetCellData().SetScalars(arr)
            self._cube_mapper.SetInputData(pd)
            self._cube_actor.SetVisibility(1)
        else:
            self._cube_actor.SetVisibility(0)

        # --- триада ---
        ox, oy = 46.0 / ww, 46.0 / wh
        L = 34.0
        self._triad_targets = {}
        tpts = []
        tlines = []
        tcols = []
        axes = [("X", (1, 0, 0), "axis_x"), ("Y", (0, 1, 0), "axis_y"), ("Z", (0, 0, 1), "axis_z")]
        for name, a, ckey in axes:
            a = np.array(a, dtype=float)
            sx, sy = float(np.dot(a, right)), float(np.dot(a, up))
            ex, ey = ox + sx * L / ww, oy + sy * L / wh
            i0 = len(tpts)
            tpts.append((ox, oy, 0.0))
            tpts.append((ex, ey, 0.0))
            tlines.append((i0, i0 + 1))
            col = self.colors[ckey]
            if self._triad_hover == name:
                col = self.colors["cube_hover"]
            rgb = tuple(int(255 * max(0.0, min(1.0, float(v)))) for v in col)
            tcols.append(rgb)
            ta = self._axis_texts[name]
            ta.SetPosition(ox + sx * (L + 10.0) / ww - 4.0 / ww, oy + sy * (L + 10.0) / wh - 7.0 / wh)
            ta.GetTextProperty().SetColor(*self.colors["cube_hover"] if self._triad_hover == name else self.colors[ckey])
            ta.SetVisibility(1)
            self._triad_targets[name] = (ex, ey)
        if tpts:
            tpd = vtkPolyData()
            vp = vtkPoints()
            vp.SetData(numpy_to_vtk(np.asarray(tpts, dtype=np.float32), deep=1))
            tpd.SetPoints(vp)
            ca = vtkCellArray()
            offs = [i * 2 for i in range(len(tlines) + 1)]
            conn = [v for seg in tlines for v in seg]
            ca.SetData(numpy_to_vtkIdTypeArray(np.asarray(offs, dtype=np.int64), deep=1),
                       numpy_to_vtkIdTypeArray(np.asarray(conn, dtype=np.int64), deep=1))
            tpd.SetLines(ca)
            arr = numpy_to_vtk(np.asarray(tcols, dtype=np.uint8).reshape(-1, 3), deep=1, array_type=VTK_UNSIGNED_CHAR)
            tpd.GetCellData().SetScalars(arr)
            self._triad_mapper.SetInputData(tpd)
            self._triad_actor.SetVisibility(1)

        # --- масштабная линейка ---
        try:
            wpp_log = max(1e-9, self._world_per_pixel() * (w / ww))
            target = 78.0 * wpp_log
            mag = 10.0 ** math.floor(math.log10(max(target, 1e-9)))
            nice = mag
            for m in (1.0, 2.0, 5.0, 10.0):
                if m * mag <= target * 1.02:
                    nice = m * mag
            bar_px = nice / wpp_log
            x0_px, y0_px = 104.0, 28.0
            p0 = (x0_px / ww, y0_px / wh)
            p1 = ((x0_px + bar_px) / ww, y0_px / wh)
            tick = 5.0 / wh
            segs = [(p0, p1), ((p0[0], p0[1] - tick), (p0[0], p0[1] + tick)), ((p1[0], p1[1] - tick), (p1[0], p1[1] + tick))]
            spd = self._lines2d_pd(segs)
            self._scale_mapper.SetInputData(spd)
            self._scale_actor.SetVisibility(1)
            if nice >= 1.0 and abs(nice - round(nice)) < 1e-9:
                label = f"{int(round(nice))} мм"
            else:
                label = f"{nice:g} мм"
            self._scale_text.SetInput(label)
            self._scale_text.SetPosition((x0_px + 3.0) / ww, (y0_px + 7.0) / wh)
            self._scale_text.SetVisibility(1)
        except Exception:
            self._scale_actor.SetVisibility(0)
            self._scale_text.SetVisibility(0)

    @staticmethod
    def _lines2d_pd(segs):
        pd = vtkPolyData()
        pts = []
        conn = []
        offs = [0]
        for a, b in segs:
            i = len(pts)
            pts.append((a[0], a[1], 0.0))
            pts.append((b[0], b[1], 0.0))
            conn.extend([i, i + 1])
            offs.append(len(conn))
        vp = vtkPoints()
        vp.SetData(numpy_to_vtk(np.asarray(pts, dtype=np.float32), deep=1))
        pd.SetPoints(vp)
        ca = vtkCellArray()
        ca.SetData(numpy_to_vtkIdTypeArray(np.asarray(offs, dtype=np.int64), deep=1),
                   numpy_to_vtkIdTypeArray(np.asarray(conn, dtype=np.int64), deep=1))
        pd.SetLines(ca)
        return pd

    # ------------------------------------------------------------------ отрисовка
    def render(self) -> None:
        try:
            self._update_grid()
            self._update_gizmo()
        except Exception:
            pass
        try:
            self.rw.Render()
        except Exception:
            pass

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        QTimer.singleShot(0, self._after_resize)

    def _after_resize(self) -> None:
        self._update_nav()
        self._grid_key = None
        self._update_gizmo()
        self.render()

    def shutdown(self) -> None:
        try:
            self._anim_timer.stop()
            self.iren.Finalize()
        except Exception:
            pass


def _point_in_poly(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi + 1e-18) + xi):
            inside = not inside
        j = i
    return inside


def _point_seg_dist(px: float, py: float, a, b) -> float:
    ax, ay = float(a[0]), float(a[1])
    bx, by = float(b[0]), float(b[1])
    vx, vy = bx - ax, by - ay
    L2 = vx * vx + vy * vy
    if L2 < 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / L2))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _ray_axis_param(o, d, c, a):
    """Параметр t ближайшей точки оси C + t*a к лучу O + s*d (None, если ось почти параллельна лучу)."""
    o = np.asarray(o, dtype=float)
    d = np.asarray(d, dtype=float)
    c = np.asarray(c, dtype=float)
    a = np.asarray(a, dtype=float)
    w0 = c - o
    aa = float(np.dot(a, a))
    bb = float(np.dot(a, d))
    cc = float(np.dot(d, d))
    dd = float(np.dot(a, w0))
    ee = float(np.dot(d, w0))
    denom = aa * cc - bb * bb
    if abs(denom) < 1e-12:
        return None
    return (bb * ee - cc * dd) / denom


def _ray_plane_angle(o, d, c, normal, b1, b2):
    o = np.asarray(o, dtype=float)
    d = np.asarray(d, dtype=float)
    c = np.asarray(c, dtype=float)
    n = np.asarray(normal, dtype=float)
    denom = float(np.dot(d, n))
    if abs(denom) < 1e-9:
        return None
    t = float(np.dot(c - o, n)) / denom
    if t <= 0:
        return None
    p = o + d * t - c
    return math.atan2(float(np.dot(p, b2)), float(np.dot(p, b1)))


def _make_lines_polylines(lines: list[tuple[tuple, tuple]]) -> vtkPolyData:
    return _make_lines_polydata(lines)
