"""Интерактивный редактор эскиза: отрезки, прямоугольники, окружности, многоугольники с привязкой к сетке."""
from __future__ import annotations

import copy
import math

from PySide6.QtCore import QObject, Signal

from ..core import geom


class SketchController(QObject):
    hint = Signal(str)
    changed = Signal()

    def __init__(self, viewport, plane: str = "XY", entities: list[dict] | None = None, snap_step: float = 1.0):
        super().__init__()
        self.vp = viewport
        self.plane = plane if plane in geom.PLANES else "XY"
        self.entities: list[dict] = copy.deepcopy(entities or [])
        self.tool: str | None = None
        self.pending: list[tuple[float, float]] = []
        self.cursor = (0.0, 0.0)
        self.has_cursor = False
        self.poly_n = 6
        self.snap_on = True
        self.snap_step = max(0.01, float(snap_step))

    # ------------------------------------------------------------------ настройки
    def set_plane(self, plane: str) -> None:
        if plane not in geom.PLANES:
            return
        self.plane = plane
        self.pending = []
        self._update_preview()

    def set_tool(self, tool: str | None) -> None:
        self.tool = tool
        self.pending = []
        self._hint_for_tool()
        self._update_preview()
        self.changed.emit()

    def set_snap(self, on: bool, step: float | None = None) -> None:
        self.snap_on = bool(on)
        if step is not None:
            self.snap_step = max(0.01, float(step))
        self._update_preview()

    def _hint_for_tool(self) -> None:
        hints = {
            None: "Эскиз: выберите инструмент на панели сверху. ЛКМ — точка на плоскости, ПКМ — сброс цепочки.",
            "line": "Отрезок: укажите начальную точку (ЛКМ или поля X/Y → «Точка»).",
            "rect": "Прямоугольник: укажите первый угол.",
            "circle": "Окружность: укажите центр.",
            "poly": "Многоугольник: укажите центр.",
        }
        self.hint.emit(hints.get(self.tool, ""))

    def _snap(self, u: float, v: float, shift: bool = False) -> tuple[float, float]:
        if self.snap_on and not shift:
            st = self.snap_step
            u = round(round(u / st) * st, 4)
            v = round(round(v / st) * st, 4)
        return (round(float(u), 3), round(float(v), 3))

    # ------------------------------------------------------------------ события
    def on_move(self, u: float, v: float) -> None:
        self.cursor = (float(u), float(v))
        self.has_cursor = True
        self._update_preview()

    def on_click(self, u: float, v: float, shift: bool = False) -> None:
        self.pending_click(self._snap(u, v, shift))

    def add_point_numeric(self, u: float, v: float) -> None:
        """Точный ввод координат (без привязки к сетке)."""
        self.pending_click((round(float(u), 3), round(float(v), 3)))

    def pending_click(self, p: tuple[float, float]) -> None:
        tool = self.tool
        if tool is None:
            self.hint.emit("Сначала выберите инструмент эскиза (Отрезок, Прямоугольник, Окружность, Многоугольник).")
            return
        self.cursor = p
        self.has_cursor = True
        if tool == "line":
            if not self.pending:
                self.pending = [p]
                self.hint.emit("Отрезок: укажите конечную точку.")
            else:
                a = self.pending[0]
                if math.hypot(p[0] - a[0], p[1] - a[1]) > 1e-6:
                    self.entities.append({"type": "line", "p1": [a[0], a[1]], "p2": [p[0], p[1]]})
                    self.changed.emit()
                self.pending = [p]
                self.hint.emit("Отрезок: следующая точка цепочки или ПКМ — завершить цепочку.")
        elif tool == "rect":
            if not self.pending:
                self.pending = [p]
                self.hint.emit("Прямоугольник: укажите противоположный угол.")
            else:
                a = self.pending.pop()
                if abs(p[0] - a[0]) > 1e-6 and abs(p[1] - a[1]) > 1e-6:
                    self.entities.append({"type": "rect", "p1": [a[0], a[1]], "p2": [p[0], p[1]]})
                    self.changed.emit()
                self.hint.emit("Прямоугольник добавлен. Укажите первый угол следующего.")
        elif tool == "circle":
            if not self.pending:
                self.pending = [p]
                self.hint.emit("Окружность: укажите точку на окружности (задаёт радиус).")
            else:
                c = self.pending.pop()
                r = math.hypot(p[0] - c[0], p[1] - c[1])
                if r > 1e-6:
                    self.entities.append({"type": "circle", "c": [c[0], c[1]], "r": round(r, 4)})
                    self.changed.emit()
                self.hint.emit("Окружность добавлена. Укажите центр следующей.")
        elif tool == "poly":
            if not self.pending:
                self.pending = [p]
                self.hint.emit("Многоугольник: укажите вершину (задаёт радиус и поворот).")
            else:
                c = self.pending.pop()
                r = math.hypot(p[0] - c[0], p[1] - c[1])
                if r > 1e-6:
                    rot = math.degrees(math.atan2(p[1] - c[1], p[0] - c[0]))
                    self.entities.append({"type": "poly", "c": [c[0], c[1]], "r": round(r, 4),
                                          "n": int(self.poly_n), "rot": round(rot, 3)})
                    self.changed.emit()
                self.hint.emit("Многоугольник добавлен. Укажите центр следующего.")
        self._update_preview()

    def cancel_chain(self) -> None:
        if self.pending:
            self.pending = []
            self._hint_for_tool()
            self._update_preview()
        else:
            self.set_tool(None)

    def undo_last(self) -> None:
        if self.entities:
            self.entities.pop()
            self.pending = []
            self.changed.emit()
            self._update_preview()

    def clear(self) -> None:
        self.entities.clear()
        self.pending = []
        self.changed.emit()
        self._update_preview()

    # ------------------------------------------------------------------ геометрия превью
    @staticmethod
    def _rect_pts(a, b):
        x1, x2 = min(a[0], b[0]), max(a[0], b[0])
        y1, y2 = min(a[1], b[1]), max(a[1], b[1])
        return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]

    @staticmethod
    def _poly_pts(c, r, n, rot_deg):
        rot = math.radians(rot_deg)
        return [(c[0] + r * math.cos(rot + 2 * math.pi * i / n), c[1] + r * math.sin(rot + 2 * math.pi * i / n)) for i in range(n)]

    @staticmethod
    def _circle_pts(c, r, segments=64):
        return [(c[0] + r * math.cos(2 * math.pi * i / segments), c[1] + r * math.sin(2 * math.pi * i / segments)) for i in range(segments)]

    def _entity_segments(self, e: dict):
        t = e.get("type")
        if t == "line":
            return [(tuple(e["p1"]), tuple(e["p2"]))]
        if t == "rect":
            pts = self._rect_pts(e["p1"], e["p2"])
        elif t == "circle":
            pts = self._circle_pts(e["c"], float(e["r"]))
        elif t == "poly":
            pts = self._poly_pts(e["c"], float(e["r"]), int(e.get("n", 6)), float(e.get("rot", 0.0)))
        else:
            return []
        return [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]

    def _update_preview(self) -> None:
        segs2d: list[tuple[tuple[float, float], tuple[float, float]]] = []
        pts2d: list[tuple[float, float]] = []
        for e in self.entities:
            segs2d.extend(self._entity_segments(e))
        for p in self.pending:
            pts2d.append(p)
        cur = self.cursor
        if self.tool is not None and self.has_cursor:
            if self.tool == "line" and self.pending:
                segs2d.append((self.pending[0], cur))
                pts2d.append(cur)
            elif self.tool == "rect" and self.pending:
                a = self.pending[0]
                pts = self._rect_pts(a, cur)
                segs2d.extend([(pts[i], pts[(i + 1) % 4]) for i in range(4)])
                pts2d.append(cur)
            elif self.tool == "circle" and self.pending:
                c = self.pending[0]
                r = math.hypot(cur[0] - c[0], cur[1] - c[1])
                if r > 1e-9:
                    pts = self._circle_pts(c, r)
                    segs2d.extend([(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))])
                pts2d.append(cur)
            elif self.tool == "poly" and self.pending:
                c = self.pending[0]
                r = math.hypot(cur[0] - c[0], cur[1] - c[1])
                if r > 1e-9:
                    rot = math.degrees(math.atan2(cur[1] - c[1], cur[0] - c[0]))
                    pts = self._poly_pts(c, r, self.poly_n, rot)
                    segs2d.extend([(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))])
                pts2d.append(cur)
            elif self.tool is not None and not self.pending:
                # маркер курсора
                st = self.snap_step if self.snap_on else 0.5
                c = self._snap(cur[0], cur[1]) if self.snap_on else cur
                d = max(st * 0.35, 0.35)
                segs2d.extend([((c[0] - d, c[1]), (c[0] + d, c[1])), ((c[0], c[1] - d), (c[0], c[1] + d))])
        pl = self.plane
        segs3d = [(geom.plane_to_3d(pl, a[0], a[1]), geom.plane_to_3d(pl, b[0], b[1])) for a, b in segs2d]
        pts3d = [geom.plane_to_3d(pl, p[0], p[1]) for p in pts2d]
        try:
            self.vp.set_preview(segs3d, pts3d)
        except Exception:
            pass
