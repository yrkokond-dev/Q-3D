"""Документ Q-3D: дерево фич, перестроение тел, сохранение в .q3d, отмена."""
from __future__ import annotations

import base64
import copy
import json
import os
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from . import features as feat
from . import geom as g
from .features import Feature, Handler, MeshResult
from .library import LIBRARY

FORMAT = "q3d"
FORMAT_VERSION = 1


@dataclass
class Body:
    id: str
    name: str
    shape: Any = None                 # TopoDS_Shape | None
    mesh: tuple[np.ndarray, np.ndarray] | None = None
    visible: bool = True
    creator_feature_id: str = ""
    pivot: tuple[float, float, float] = (0.0, 0.0, 0.0)   # мировой центр размещения (для манипулятора)

    @property
    def is_mesh(self) -> bool:
        return self.shape is None and self.mesh is not None

    def bbox(self):
        if self.shape is not None:
            return g.bbox(self.shape)
        if self.mesh is not None:
            pts = self.mesh[0]
            if len(pts) == 0:
                return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
            mn = pts.min(axis=0)
            mx = pts.max(axis=0)
            return (float(mn[0]), float(mn[1]), float(mn[2]), float(mx[0]), float(mx[1]), float(mx[2]))
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


class Document:
    def __init__(self):
        self.features: list[Feature] = []
        self.bodies: dict[str, Body] = {}
        self.path: str | None = None
        self.modified: bool = False
        self._counter: int = 0
        self.suppressed: set[str] = set()
        self.hidden_bodies: set[str] = set()
        self.camera: dict[str, Any] = {}
        self.named_views: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------ фичи
    def _new_id(self) -> str:
        self._counter += 1
        return f"f{self._counter}"

    def _auto_name(self, ftype: str) -> str:
        base = feat.HANDLERS[ftype].title
        n = sum(1 for f in self.features if f.type == ftype) + 1
        return f"{base} {n}"

    def add_feature(self, ftype: str, params: dict[str, Any] | None = None, name: str | None = None,
                    mode: str | None = None, rebuild: bool = True, **overrides) -> Feature:
        h = feat.HANDLERS[ftype]
        fid = self._new_id()
        f = Feature(id=fid, type=ftype, name=name or self._auto_name(ftype), params={}, mode=mode or "new")
        extra = dict(overrides)
        if params:
            extra.update(params)
        if ftype == "library":
            # сначала выбираем деталь, затем её собственные поля по умолчанию
            key = extra.get("part") or next(iter(LIBRARY.keys()))
            part = LIBRARY.get(key) or next(iter(LIBRARY.values()))
            f.params = {"part": part.key, "part_title": part.title}
            for pf in part.fields:
                f.params["v_" + pf["key"]] = pf["default"]
            f.params.update(extra)
            if part is not None:
                f.params["part_title"] = part.title
            f.params["part"] = part.key
            f.params["part_title"] = part.title
        else:
            f.params = h.defaults(self, f)
            if ftype == "extrude" and not f.params.get("sketch_id"):
                sketches = [s for s in self.features if s.type == "sketch"]
                if sketches:
                    f.params["sketch_id"] = sketches[-1].id
            if ftype == "shaft" and not f.params.get("gear_id"):
                gears = [s for s in self.features if s.type == "gear"]
                if gears:
                    f.params["gear_id"] = gears[-1].id
            f.params.update(extra)
        if not h.supports_mode:
            f.mode = "new"
        self.features.append(f)
        self.modified = True
        if rebuild:
            self.rebuild()
        return f

    def add_import_step(self, shape, filename: str, rebuild: bool = True) -> Feature:
        name = f"STEP: {os.path.basename(filename)}"
        return self.add_feature(
            "import_step",
            params={"brep": g.brep_to_text(shape), "filename": os.path.basename(filename)},
            name=name, rebuild=rebuild,
        )

    def add_import_stl(self, points: np.ndarray, triangles: np.ndarray, filename: str, rebuild: bool = True) -> Feature:
        pts = np.asarray(points, dtype=np.float32).reshape(-1, 3)
        tris = np.asarray(triangles, dtype=np.int32).reshape(-1, 3)
        params = {
            "filename": os.path.basename(filename),
            "points_b64": base64.b64encode(pts.tobytes()).decode("ascii"),
            "tris_b64": base64.b64encode(tris.tobytes()).decode("ascii"),
            "n_points": int(len(pts)), "n_tris": int(len(tris)),
        }
        return self.add_feature("import_stl", params=params, name=f"STL: {os.path.basename(filename)}", rebuild=rebuild)

    def get_feature(self, fid: str | None) -> Feature | None:
        if not fid:
            return None
        for f in self.features:
            if f.id == fid:
                return f
        return None

    def index_of(self, fid: str) -> int:
        for i, f in enumerate(self.features):
            if f.id == fid:
                return i
        return -1

    def remove_feature(self, fid: str) -> bool:
        i = self.index_of(fid)
        if i < 0:
            return False
        self.features.pop(i)
        self.suppressed.discard(fid)
        self.modified = True
        self.rebuild()
        return True

    def update_params(self, fid: str, params: dict[str, Any], rebuild: bool = True) -> None:
        f = self.get_feature(fid)
        if f is None:
            return
        f.params.update(params)
        if f.type == "library":
            part = LIBRARY.get(f.params.get("part", ""))
            f.params["part_title"] = part.title if part else ""
        self.modified = True
        if rebuild:
            self.rebuild()

    def rename_feature(self, fid: str, name: str) -> None:
        f = self.get_feature(fid)
        if f is not None and name.strip():
            f.name = name.strip()
            self.modified = True

    def toggle_suppressed(self, fid: str) -> None:
        if fid in self.suppressed:
            self.suppressed.discard(fid)
        else:
            self.suppressed.add(fid)
        self.modified = True

    def bodies_using(self, fid: str) -> list[Body]:
        return [b for b in self.bodies.values() if b.creator_feature_id == fid]

    # ------------------------------------------------------------- перестроение
    def rebuild(self) -> None:
        bodies: dict[str, Body] = {}
        cur_key: str | None = None
        for f in self.features:
            f.error = None
            f.warnings = []
            f.body_id = None
            f.info_rows = []
            h = feat.HANDLERS[f.type]
            if h.warnings is not None:
                try:
                    f.warnings = list(h.warnings(self, f))
                except Exception:
                    f.warnings = []
            if f.id in self.suppressed:
                continue
            try:
                res = h.build(self, f)
            except g.GeometryError as e:
                f.error = str(e)
                res = None
            except Exception as e:  # noqa: BLE001
                f.error = f"Внутренняя ошибка построения: {type(e).__name__}: {e}"
                res = None
            if h.info is not None:
                try:
                    f.info_rows = list(h.info(self, f))
                except Exception:
                    f.info_rows = []
            if f.error:
                continue
            if res is None:
                continue
            if isinstance(res, MeshResult):
                key = f"body:{f.id}"
                f.body_id = key
                bodies[key] = Body(key, f.name, shape=None, mesh=(res.points, res.triangles),
                                   visible=(key not in self.hidden_bodies), creator_feature_id=f.id)
                cur_key = None
                continue
            mode = f.mode if h.supports_mode else "new"
            if mode == "new" or cur_key is None or cur_key not in bodies or bodies[cur_key].shape is None:
                key = f"body:{f.id}"
                f.body_id = key
                bodies[key] = Body(key, f.name, shape=res, mesh=None,
                                   visible=(key not in self.hidden_bodies), creator_feature_id=f.id)
                cur_key = key
            else:
                base = bodies[cur_key]
                try:
                    merged = g.boolean(base.shape, res, mode)
                except g.GeometryError as e:
                    f.error = str(e)
                    f.body_id = cur_key
                    continue
                base.shape = merged
                f.body_id = cur_key
        # ---- применение размещения тел (масштаб/поворот вокруг центра, смещение, зеркало) ----
        local_meshes: dict[str, tuple] = {}
        for key in list(bodies.keys()):
            if bodies[key].shape is None and bodies[key].mesh is not None:
                local_meshes[key] = bodies[key].mesh
                bodies[key].mesh = None
        matrices: dict[str, np.ndarray] = {}
        shaft_keys: list[str] = []
        for key, b in bodies.items():
            creator = self.get_feature(b.creator_feature_id)
            pl = feat.normalize_placement(creator.placement) if creator is not None else feat.default_placement()
            is_shaft = creator is not None and creator.type == "shaft"
            if b.shape is not None:
                bb = g.bbox(b.shape)
                c = ((bb[0] + bb[3]) / 2.0, (bb[1] + bb[4]) / 2.0, (bb[2] + bb[5]) / 2.0)
                m_mir = None
                if pl["mirror"]:
                    # зеркало относительно координатной плоскости в локальных координатах тела
                    b.shape = g.mirror_about_plane(b.shape, (0.0, 0.0, 0.0), pl["mirror"])
                    m_mir = g.reflection_matrix((0.0, 0.0, 0.0), pl["mirror"])
                M = g.placement_matrix(c, pl)
                piv = M @ np.array([c[0], c[1], c[2], 1.0])
                b.pivot = (float(piv[0]), float(piv[1]), float(piv[2]))
                if is_shaft:
                    matrices[key] = M
                    shaft_keys.append(key)
                else:
                    matrices[key] = (M @ m_mir) if m_mir is not None else M
                    b.shape = g.apply_matrix(b.shape, M)
            elif key in local_meshes:
                pts, tris = local_meshes[key]
                pts = np.asarray(pts, dtype=np.float64).reshape(-1, 3).copy()
                if len(pts):
                    if pl["mirror"]:
                        idx = {"X": 0, "Y": 1, "Z": 2}.get(pl["mirror"])
                        if idx is not None:
                            pts[:, idx] = -pts[:, idx]
                    cn = (pts.min(axis=0) + pts.max(axis=0)) / 2.0
                    M = g.placement_matrix((float(cn[0]), float(cn[1]), float(cn[2])), pl)
                    matrices[key] = M
                    piv = M @ np.array([float(cn[0]), float(cn[1]), float(cn[2]), 1.0])
                    b.pivot = (float(piv[0]), float(piv[1]), float(piv[2]))
                    pts = pts @ M[:3, :3].T + M[:3, 3]
                b.mesh = (pts.astype(np.float32), tris)
        # валы наследуют размещение своей шестерни (соосность сохраняется)
        for key in shaft_keys:
            b = bodies[key]
            b.shape = g.apply_matrix(b.shape, matrices[key])
            creator = self.get_feature(b.creator_feature_id)
            gear_id = creator.params.get("gear_id") if creator is not None else None
            gf = self.get_feature(gear_id)
            if gf is not None and gf.body_id and gf.body_id in bodies:
                gb = bodies[gf.body_id]
                if gb.creator_feature_id == gear_id and gf.body_id in matrices:
                    gb_M = matrices[gf.body_id]
                    piv = gb_M @ np.array([b.pivot[0], b.pivot[1], b.pivot[2], 1.0])
                    b.pivot = (float(piv[0]), float(piv[1]), float(piv[2]))
                    if not np.allclose(gb_M, np.eye(4), atol=1e-12):
                        b.shape = g.apply_matrix(b.shape, gb_M)
        self.bodies = bodies

    # ------------------------------------------------------------- размещение, копии, зеркало
    def creator_of(self, body_id: str | None) -> Feature | None:
        b = self.bodies.get(body_id or "")
        return self.get_feature(b.creator_feature_id) if b is not None else None

    def set_placement(self, fid: str, placement: dict[str, Any], rebuild: bool = True) -> None:
        f = self.get_feature(fid)
        if f is None:
            return
        f.placement = feat.normalize_placement(placement)
        self.modified = True
        if rebuild:
            self.rebuild()

    def update_placement(self, fid: str, rebuild: bool = True, **changes) -> None:
        f = self.get_feature(fid)
        if f is None:
            return
        pl = feat.normalize_placement(f.placement)
        pl.update(changes)
        self.set_placement(fid, pl, rebuild=rebuild)

    def _unique_name(self, base: str) -> str:
        names = {f.name for f in self.features}
        if base not in names:
            return base
        i = 2
        while f"{base} {i}" in names:
            i += 1
        return f"{base} {i}"

    def copy_body(self, body_id: str, offset=(20.0, 0.0, 0.0), mirror_axis: str = "") -> Feature | None:
        """Копия тела: дублирует образовавшие его фичи со смещением (и при необходимости зеркалом)."""
        body = self.bodies.get(body_id)
        if body is None:
            return None
        creator_id = body.creator_feature_id
        order = {f.id: i for i, f in enumerate(self.features)}
        chain = [f for f in self.features if f.id == creator_id or f.body_id == body_id]
        chain.sort(key=lambda f: order[f.id])
        created: list[Feature] = []
        sketch_map: dict[str, Feature] = {}
        new_creator: Feature | None = None
        for i, src in enumerate(chain):
            params = copy.deepcopy(src.params)
            pl = feat.normalize_placement(src.placement)
            if src.id == creator_id:
                pl["dx"] = float(pl["dx"]) + float(offset[0])
                pl["dy"] = float(pl["dy"]) + float(offset[1])
                pl["dz"] = float(pl["dz"]) + float(offset[2])
                if mirror_axis in ("X", "Y", "Z"):
                    pl["mirror"] = mirror_axis
            if src.type == "extrude":
                sid = params.get("sketch_id")
                if sid:
                    if sid in sketch_map:
                        params["sketch_id"] = sketch_map[sid].id
                    else:
                        sk = self.get_feature(sid)
                        if sk is not None and sk.type == "sketch":
                            nid = self._new_id()
                            skc = Feature(id=nid, type="sketch", name=self._unique_name(sk.name + " (копия)"),
                                          params=copy.deepcopy(sk.params))
                            sketch_map[sid] = skc
                            created.append(skc)
                            params["sketch_id"] = nid
            nid = self._new_id()
            cl = Feature(id=nid, type=src.type, name=self._unique_name(src.name + " (копия)"),
                         params=params, mode=src.mode, visible=True, placement=feat.normalize_placement(pl))
            created.append(cl)
            if src.id == creator_id:
                new_creator = cl
        self.features.extend(created)
        self.modified = True
        self.rebuild()
        return new_creator

    # ------------------------------------------------------------- видимость
    def set_body_visible(self, body_id: str, visible: bool) -> None:
        if visible:
            self.hidden_bodies.discard(body_id)
        else:
            self.hidden_bodies.add(body_id)
        b = self.bodies.get(body_id)
        if b is not None:
            b.visible = visible

    # ------------------------------------------------------------- сериализация
    def to_dict(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "version": FORMAT_VERSION,
            "units": "mm",
            "features": [f.to_dict() for f in self.features],
            "suppressed": sorted(self.suppressed),
            "hidden_bodies": sorted(self.hidden_bodies),
            "camera": copy.deepcopy(self.camera),
            "named_views": copy.deepcopy(self.named_views),
            "counter": self._counter,
        }

    def from_dict(self, data: dict[str, Any]) -> None:
        if data.get("format") != FORMAT:
            raise ValueError("Файл не является проектом Q-3D")
        ver = int(data.get("version", 1))
        if ver > FORMAT_VERSION:
            raise ValueError(f"Версия файла {ver} новее поддерживаемой ({FORMAT_VERSION})")
        self.features = []
        for fd in data.get("features", []):
            f = Feature(
                id=str(fd["id"]), type=str(fd["type"]), name=str(fd.get("name", fd["type"])),
                params=dict(fd.get("params", {})), mode=str(fd.get("mode", "new")),
                visible=bool(fd.get("visible", True)),
                placement=feat.normalize_placement(fd.get("placement")),
            )
            if f.type not in feat.HANDLERS:
                raise ValueError(f"Неизвестный тип фичи: {f.type}")
            self.features.append(f)
        self._counter = max(int(data.get("counter", 0)), len(self.features))
        # гарантируем уникальность счётчика
        for f in self.features:
            if f.id.startswith("f") and f.id[1:].isdigit():
                self._counter = max(self._counter, int(f.id[1:]))
        self.suppressed = set(data.get("suppressed", []))
        self.hidden_bodies = set(data.get("hidden_bodies", []))
        self.camera = dict(data.get("camera", {}))
        self.named_views = dict(data.get("named_views", {}))
        self.modified = False
        self.rebuild()

    def save(self, path: str) -> None:
        data = self.to_dict()
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        self.path = path
        self.modified = False

    def load(self, path: str) -> None:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        self.from_dict(data)
        self.path = path

    # ------------------------------------------------------------- отмена/повтор
    def snapshot(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    def restore(self, snap: str) -> None:
        data = json.loads(snap)
        keep_path = self.path
        self.from_dict(data)
        self.path = keep_path
        self.modified = True

    # ------------------------------------------------------------- сводка
    def visible_bodies(self) -> list[Body]:
        return [b for b in self.bodies.values() if b.visible]

    def total_bbox(self):
        boxes = [b.bbox() for b in self.visible_bodies()]
        if not boxes:
            return None
        return (
            min(b[0] for b in boxes), min(b[1] for b in boxes), min(b[2] for b in boxes),
            max(b[3] for b in boxes), max(b[4] for b in boxes), max(b[5] for b in boxes),
        )

    def compound_shape(self, include_mesh: bool = False):
        shapes = []
        for b in self.bodies.values():
            if b.shape is not None:
                shapes.append(b.shape)
            elif include_mesh and b.mesh is not None:
                shapes.append(b.mesh)
        if not shapes:
            return None
        if all(isinstance(s, g.TopoDS_Shape) for s in shapes):
            return shapes[0] if len(shapes) == 1 else g.make_compound(shapes)
        return shapes
