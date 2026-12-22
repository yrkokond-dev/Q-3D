"""Самопроверка собранного приложения (в т.ч. exe): Q-3D.exe --selftest отчёт.json.

Открывает окно, строит шестерню с плюсовым отверстием и вал, экспортирует STEP/STL,
читает STEP обратно, проверяет объёмы и что VTK-вьюпорт создал акторы. Пишет JSON-отчёт.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
import traceback


def run(app, report_path: str) -> int:
    from PySide6.QtCore import QTimer
    from . import __version__

    report: dict = {"ok": False, "version": __version__, "frozen": bool(getattr(__import__("sys"), "frozen", False)), "checks": {}, "error": None}
    qapp = app.qapp
    finished = {"done": False}
    t0 = time.time()

    def finish(code: int) -> None:
        if finished["done"]:
            return
        finished["done"] = True
        report["elapsed_s"] = round(time.time() - t0, 2)
        try:
            with open(report_path, "w", encoding="utf-8") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=1)
        except Exception:
            pass
        try:
            if app.win is not None:
                app.win.doc.modified = False
                app.win._to_start = True
        except Exception:
            pass
        qapp.exit(int(code))

    def fail() -> None:
        report["error"] = traceback.format_exc()
        report["ok"] = False
        finish(1)

    def step1() -> None:
        try:
            from .core.document import Document
            from .core import gear, exporter, geom as g

            win = app._open_window(Document())
            win.ribbon_tabs.setCurrentIndex(1)
            doc = win.doc
            gf = doc.add_feature("gear", gear.gear_params(
                m=2.0, z=20, bore_type="plus", plus_a=12.0, plus_b=4.0, plus_r=0.6, hub_d=30.0, hub_h=6.0))
            sf = doc.add_feature("shaft", {"below": 10.0, "above": 12.0, "clearance": 0.05, "chamfer": 0.5})
            if gf.error or sf.error:
                raise RuntimeError(f"Ошибка построения: шестерня={gf.error!r}, вал={sf.error!r}")
            v_gear = g.volume(doc.bodies[gf.body_id].shape)
            v_shaft = g.volume(doc.bodies[sf.body_id].shape)
            report["checks"]["gear_volume_mm3"] = round(v_gear, 3)
            report["checks"]["shaft_volume_mm3"] = round(v_shaft, 3)
            if not (v_gear > 10000.0 and v_shaft > 500.0):
                raise RuntimeError("Неожиданные объёмы тел")

            tmp = tempfile.mkdtemp(prefix="q3d_selftest_")
            step_path = os.path.join(tmp, "gear.step")
            stl_path = os.path.join(tmp, "gear.stl")
            n_bodies, skipped = exporter.export_step(doc, step_path)
            tris = exporter.export_stl(doc, stl_path, 0.1, 15.0, False)
            shapes = g.import_step(step_path)
            v_step = sum(g.volume(s) for s in shapes)
            report["checks"].update({
                "step_export_bodies": n_bodies, "step_bytes": os.path.getsize(step_path),
                "step_reimport_volume_mm3": round(v_step, 3),
                "stl_triangles": int(tris), "stl_bytes": os.path.getsize(stl_path),
            })
            if abs(v_step - (v_gear + v_shaft)) > 1.0:
                raise RuntimeError(f"Объём после чтения STEP не совпал: {v_step} != {v_gear + v_shaft}")

            win._apply_selection([gf.body_id], primary=gf.body_id, auto_props=True)
            win._refresh(fit=True, auto_props=True)
            win.set_tool_mode("move")
            win.viewport.fit_all(animate=False)
            QTimer.singleShot(800, lambda: step2(win))
        except Exception:
            fail()

    def step2(win) -> None:
        try:
            vp = win.viewport
            # проверяем, что VTK реально отрисовал сцену (а не только создал акторы)
            vp.render()
            from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter
            from vtkmodules.util.numpy_support import vtk_to_numpy
            w2i = vtkWindowToImageFilter()
            w2i.SetInput(vp.rw)
            w2i.ReadFrontBufferOff()
            w2i.Update()
            img = w2i.GetOutput()
            arr = vtk_to_numpy(img.GetPointData().GetScalars()) if img is not None else None
            pixels = int(arr.size) if arr is not None else 0
            spread = int(arr.max()) - int(arr.min()) if arr is not None and arr.size else 0
            report["checks"]["render_pixels"] = pixels
            report["checks"]["render_color_spread"] = spread
            if pixels <= 0 or spread < 16:
                raise RuntimeError(f"VTK не отрисовал сцену (пикселей={pixels}, разброс={spread})")
            theme_name = app.settings.get("theme", "dark")
            from .ui import theme
            assets_ok = all((theme.assets_dir() / f"{n}_{theme_name}.png").exists() for n in ("chevron_down", "chevron_up", "check"))
            report["checks"].update({
                "viewport_items": len(vp.items),
                "render_size": list(vp._render_size()),
                "parallel_projection": bool(vp.is_parallel()),
                "ribbon_tabs": win.ribbon_tabs.count(),
                "theme": theme_name,
                "theme_assets": bool(assets_ok),
                "tool_mode": win.tool_mode,
                "app_title": win.windowTitle(),
            })
            if len(vp.items) != 2:
                raise RuntimeError(f"Во вьюпорте {len(vp.items)} тел вместо 2")
            rw, rh = vp._render_size()
            if rw < 50 or rh < 50:
                raise RuntimeError("Окно VTK не получило размер")
            win.doc.modified = False
            report["ok"] = True
            finish(0)
        except Exception:
            fail()

    QTimer.singleShot(500, step1)
    QTimer.singleShot(30000, lambda: (report.__setitem__("error", report.get("error") or "Таймаут самопроверки"), finish(1)))
    return qapp.exec()
