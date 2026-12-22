"""Тесты ядра Q-3D: геометрия, шестерни, валы, библиотека, документ, экспорт."""
from __future__ import annotations

import math
import os

import pytest

from q3d.core import exporter, features as feat, gear, geom as g, library as lib, measure
from q3d.core.document import Document

CYL = math.pi


def vol(shape) -> float:
    return g.volume(shape)


def test_primitives_and_boolean():
    b = g.make_box(10, 20, 30)
    assert vol(b) == pytest.approx(6000.0, rel=1e-9)
    c = g.make_cylinder(3, 40, origin=(5, 10, 0))
    s = g.boolean(b, c, "cut")
    assert g.is_valid(s)
    assert vol(s) == pytest.approx(6000.0 - CYL * 9 * 30, rel=1e-9)
    bb = g.bbox(s)
    assert bb[0] == pytest.approx(0.0, abs=1e-6) and bb[3] == pytest.approx(10.0, abs=1e-6)
    assert bb[5] == pytest.approx(30.0, abs=1e-6)


def test_extrude_sketch_faces():
    sq = g.extrude_face(g.make_polygon_face([(0, 0), (10, 0), (10, 10), (0, 10)], "XY"), 0, 0, 5)
    assert vol(sq) == pytest.approx(500.0, rel=1e-9)
    cir = g.extrude_face(g.make_circle_face(0, 0, 5, "XY"), 0, 0, 10)
    assert vol(cir) == pytest.approx(CYL * 25 * 10, rel=1e-9)
    # эскиз с прямоугольником и окружностью -> 2 грани
    ents = [{"type": "rect", "p1": [0, 0], "p2": [20, 10]}, {"type": "circle", "c": [40, 5], "r": 5}]
    faces = feat.sketch_faces("XY", ents)
    assert len(faces) == 2
    # замкнутая цепочка отрезков
    lines = [{"type": "line", "p1": [0, 0], "p2": [10, 0]}, {"type": "line", "p1": [10, 0], "p2": [10, 10]},
             {"type": "line", "p1": [10, 10], "p2": [0, 10]}, {"type": "line", "p1": [0, 10], "p2": [0, 0]}]
    assert len(feat.sketch_faces("XY", lines)) == 1


def test_gear_derived_standard():
    d, errors, warnings = gear.gear_derived(gear.gear_params(m=2, z=20))
    assert not errors and not warnings
    assert d["d"] == pytest.approx(40.0)
    assert d["d_a"] == pytest.approx(44.0)
    assert d["d_f"] == pytest.approx(35.0)
    assert d["d_b"] == pytest.approx(40.0 * math.cos(math.radians(20)), rel=1e-6)
    assert d["pitch"] == pytest.approx(math.pi * 2)


def test_gear_spur_valid_and_volume():
    s = gear.build_gear(gear.gear_params(m=2, z=20, width=20, bore_d=10))
    assert g.is_valid(s)
    bb = g.bbox(s)
    assert bb[0] == pytest.approx(-22.0, abs=0.01) and bb[3] == pytest.approx(22.0, abs=0.01)
    assert bb[2] == pytest.approx(0.0, abs=1e-6) and bb[5] == pytest.approx(20.0, abs=1e-6)
    v = vol(s)
    # оценка: площадь венца между d_f и d_a минус отверстие, умноженная на ширину
    assert 22000 < v < 24000
    md = g.tessellate(s, 0.05, 0.25)
    assert len(md.triangles) > 1000 and len(md.face_edges) > 100
    assert len(md.face_shapes) == len(g.faces(s))


def test_gear_bore_types_key_hub():
    base = gear.gear_params(m=2, z=24, bore_d=12)
    s_round = gear.build_gear(base)
    p_plus = gear.gear_params(m=2, z=24, bore_type="plus", plus_a=16, plus_b=5, plus_r=0.8)
    s_plus = gear.build_gear(p_plus)
    assert g.is_valid(s_round) and g.is_valid(s_plus)
    # площадь плюса 2*A*b - b^2 + скругления; площадь круга d=12
    a_plus = 2 * 16 * 5 - 25 + 4 * 0.8 ** 2 * (1 - math.pi / 4)
    a_round = math.pi * 6 ** 2
    v_diff = vol(s_round) - vol(s_plus)
    # контур скруглений плюса строится полилинией, поэтому допуск 500 мм³ на объём венца
    assert abs(v_diff - (a_plus - a_round) * 20) < 500
    # шпоночный паз уменьшает объём примерно на w*t2*b
    p_key = gear.gear_params(m=2, z=24, bore_d=12, key_on=True, key_w=4, key_t2=1.8)
    s_key = gear.build_gear(p_key)
    assert g.is_valid(s_key)
    dv = vol(s_round) - vol(s_key)
    assert 130 < dv < 170
    # ступица добавляет высоту
    p_hub = gear.gear_params(m=2, z=24, bore_d=12, hub_d=32, hub_h=8)
    s_hub = gear.build_gear(p_hub)
    assert g.bbox(s_hub)[5] == pytest.approx(28.0, abs=0.01)
    assert vol(s_hub) > vol(s_round)


def test_gear_helical():
    p = gear.gear_params(tooth_type="helical", beta=20, m=2, z=25, width=20, bore_d=12)
    d, errors, warnings = gear.gear_derived(p)
    assert not errors
    assert d["m_t"] == pytest.approx(2 / math.cos(math.radians(20)))
    s = gear.build_gear(p)
    assert g.is_valid(s)
    v = vol(s)
    assert v > 30000
    bb = g.bbox(s)
    assert bb[3] == pytest.approx(28.7, abs=0.2)
    assert bb[5] == pytest.approx(20.0, abs=1e-4)


def test_gear_validation_messages():
    assert gear.gear_derived(gear.gear_params(bore_d=40))[1]
    assert gear.gear_derived(gear.gear_params(bore_type="plus", plus_a=14, plus_b=14))[1]
    assert gear.gear_derived(gear.gear_params(m=0))[1]
    assert gear.gear_derived(gear.gear_params(z=4))[1]
    assert gear.gear_derived(gear.gear_params(bore_type="plus", plus_a=14, plus_b=4, plus_r=6))[1]
    # подрез при z=12 -> предупреждение, но не ошибка
    d, err, warn = gear.gear_derived(gear.gear_params(z=12, bore_d=6))
    assert not err and warn
    assert "подрез" in warn[0].lower()


def test_shaft_round_with_chamfer():
    gp = gear.gear_params(m=2, z=20, width=20, bore_d=10)
    sh = gear.build_shaft(gear.shaft_params(below=10, above=10, clearance=0.05, chamfer=0.5), gp)
    assert g.is_valid(sh)
    R, c, L = 4.95, 0.5, 40.0
    cone = CYL * c / 3 * (R * R + R * (R - c) + (R - c) ** 2)
    per_end = CYL * R * R * c - cone
    expected = CYL * R * R * L - 2 * per_end
    assert vol(sh) == pytest.approx(expected, rel=1e-4)
    bb = g.bbox(sh)
    assert bb[2] == pytest.approx(-10.0, abs=1e-6) and bb[5] == pytest.approx(30.0, abs=1e-6)
    assert bb[3] == pytest.approx(4.95, abs=1e-6)


def test_shaft_plus_matches_bore():
    gp = gear.gear_params(m=2, z=20, width=20, bore_type="plus", plus_a=14, plus_b=4, plus_r=0.8, hub_d=30, hub_h=8)
    sh = gear.build_shaft(gear.shaft_params(below=10, above=10, clearance=0.02), gp)
    assert g.is_valid(sh)
    a, b, r = 14 - 0.04, 4 - 0.04, 0.8 + 0.02
    area = 2 * a * b - b * b + 4 * r * r * (1 - math.pi / 4)
    L = 10 + 20 + 8 + 10
    assert vol(sh) == pytest.approx(area * L, rel=2e-3)
    bb = g.bbox(sh)
    assert bb[2] == pytest.approx(-10.0, abs=1e-6) and bb[5] == pytest.approx(38.0, abs=1e-6)


def test_document_chain_gear_shaft_and_serialization(tmp_path):
    doc = Document()
    box = doc.add_feature("box", {"lx": 80, "ly": 50, "lz": 20})
    hole = doc.add_feature("cylinder", {"d": 16, "h": 20}, mode="cut")
    assert hole.error is None
    assert vol(list(doc.bodies.values())[0].shape) == pytest.approx(80 * 50 * 20 - CYL * 64 * 20, rel=1e-6)
    sk = doc.add_feature("sketch", {"plane": "XY", "entities": [{"type": "rect", "p1": [100, 0], "p2": [130, 20]}]})
    ex = doc.add_feature("extrude", {"sketch_id": sk.id, "dist": 15, "symmetric": False})
    assert ex.error is None and vol(doc.bodies[ex.body_id].shape) == pytest.approx(30 * 20 * 15, rel=1e-6)
    gear_f = doc.add_feature("gear", gear.gear_params(m=2, z=24, bore_type="plus", plus_a=12, plus_b=4, plus_r=0.6, hub_d=30, hub_h=6))
    shaft_f = doc.add_feature("shaft", {"below": 12, "above": 15, "clearance": 0.05, "chamfer": 0.5})
    assert gear_f.error is None and shaft_f.error is None
    assert len(doc.bodies) == 4
    v_before = vol(doc.bodies[shaft_f.body_id].shape)
    # смена отверстия шестерни на круглое -> вал перестраивается автоматически
    doc.update_params(gear_f.id, {"bore_type": "round", "bore_d": 12})
    assert gear_f.error is None and shaft_f.error is None
    v_after = vol(doc.bodies[shaft_f.body_id].shape)
    assert v_after != pytest.approx(v_before, rel=1e-3)
    assert v_after == pytest.approx(vol(gear.build_shaft({"below": 12, "above": 15, "clearance": 0.05, "chamfer": 0.5},
                                                         gear.gear_params(m=2, z=24, bore_d=12, hub_d=30, hub_h=6))), rel=1e-6)
    # сохранение / загрузка
    p = str(tmp_path / "проект.q3d")
    doc.save(p)
    doc2 = Document()
    doc2.load(p)
    assert len(doc2.features) == len(doc.features)
    assert len(doc2.bodies) == len(doc.bodies)
    assert all(f.error is None for f in doc2.features)
    assert vol(doc2.bodies[shaft_f.body_id].shape) == pytest.approx(v_after, rel=1e-6)
    # снимок / восстановление
    snap = doc2.snapshot()
    doc2.update_params(gear_f.id, {"width": 30})
    doc2.restore(snap)
    assert doc2.get_feature(gear_f.id).params["width"] == pytest.approx(20.0)


def test_document_suppress_remove():
    doc = Document()
    a = doc.add_feature("box", {"lx": 20, "ly": 20, "lz": 20})
    b = doc.add_feature("cylinder", {"d": 10, "h": 20}, mode="cut")
    v1 = vol(list(doc.bodies.values())[0].shape)
    doc.toggle_suppressed(b.id)
    doc.rebuild()
    assert vol(list(doc.bodies.values())[0].shape) == pytest.approx(8000.0, rel=1e-9)
    doc.toggle_suppressed(b.id)
    doc.rebuild()
    assert vol(list(doc.bodies.values())[0].shape) == pytest.approx(v1, rel=1e-9)
    doc.remove_feature(b.id)
    assert vol(list(doc.bodies.values())[0].shape) == pytest.approx(8000.0, rel=1e-9)
    # ошибка построения не роняет документ
    bad = doc.add_feature("extrude", {"sketch_id": "нет", "dist": 5})
    assert bad.error is not None
    assert len(doc.bodies) == 1


def test_library_parts_volumes():
    expected = {
        "plate": 100 * 60 * 8 - 4 * CYL * 3 ** 2 * 8,
        "flange": CYL * 60 ** 2 * 12 + CYL * 30 ** 2 * 15 - CYL * 20 ** 2 * 27 - 6 * CYL * 5 ** 2 * 12,
        "bushing": CYL * (20 ** 2 - 12.5 ** 2) * 30,
        "shaft_step": CYL * 10 ** 2 * 50 + CYL * 15 ** 2 * 30,
        "angle": 60 * 80 * 6 + 6 * 80 * 34,
        "channel": 5 * 200 * 100 + 2 * 45 * 200 * 5,
        "housing": 120 * 80 * 50 - (120 - 8) * (80 - 8) * (50 - 4),
        "bracket": 80 * 50 * 6 + 6 * 50 * 60 + 0.5 * 36 * 45 * 4.8,
    }
    for key, exp in expected.items():
        part = lib.LIBRARY[key]
        s = part.build(part.defaults())
        assert g.is_valid(s), key
        assert g.solids(s), key
        assert vol(s) == pytest.approx(exp, rel=1e-4), key
        assert measure.solid_report(s)["mass_kg"] > 0


def test_library_part_feature_via_document():
    doc = Document()
    f = doc.add_feature("library", {"part": "angle"})
    assert f.error is None
    assert f.params["v_L"] == pytest.approx(80.0)
    assert vol(doc.bodies[f.body_id].shape) == pytest.approx(45120.0, rel=1e-4)
    f2 = doc.add_feature("library", {"part": "plate", "v_L": 200})
    assert f2.error is None
    assert vol(doc.bodies[f2.body_id].shape) > 47000
    # некорректные параметры -> понятная ошибка, документ жив
    f3 = doc.add_feature("library", {"part": "bushing", "v_d": 50.0})
    assert f3.error and "внутренний" in f3.error.lower()


def test_step_and_stl_roundtrip(tmp_path):
    doc = Document()
    doc.add_feature("box", {"lx": 40, "ly": 30, "lz": 20})
    doc.add_feature("cylinder", {"d": 12, "h": 20}, mode="cut")
    v = vol(list(doc.bodies.values())[0].shape)
    step_path = str(tmp_path / "деталь.step")
    n, skipped = exporter.export_step(doc, step_path)
    assert n == 1 and not skipped and os.path.getsize(step_path) > 1000
    shapes = g.import_step(step_path)
    assert len(shapes) == 1
    assert vol(shapes[0]) == pytest.approx(v, rel=1e-6)
    stl_path = str(tmp_path / "деталь.stl")
    nt = exporter.export_stl(doc, stl_path, 0.05, 15.0, False)
    assert nt > 100 and os.path.getsize(stl_path) == 84 + nt * 50
    pts, tris = g.import_stl(stl_path)
    assert len(pts) == nt * 3 and len(tris) == nt
    rep = measure.mesh_report(pts, tris)
    assert rep["volume_mm3"] == pytest.approx(v, rel=1e-3)
    # ASCII STL
    stl_ascii = str(tmp_path / "деталь_ascii.stl")
    exporter.export_stl(doc, stl_ascii, 0.2, 15.0, True)
    pts2, tris2 = g.import_stl(stl_ascii)
    assert len(tris2) > 50


def test_measure_and_distance():
    a = g.make_box(10, 10, 10)
    b = g.make_box(10, 10, 10, origin=(20, 0, 0))
    dist, p1, p2 = g.min_distance(a, b)
    assert dist == pytest.approx(10.0, abs=1e-6)
    assert p1[0] == pytest.approx(10.0, abs=1e-6) and p2[0] == pytest.approx(20.0, abs=1e-6)
    rep = measure.solid_report(a, 7850.0)
    assert rep["volume_mm3"] == pytest.approx(1000.0)
    assert rep["mass_kg"] == pytest.approx(1000 * 1e-9 * 7850.0)
    assert rep["size"] == pytest.approx((10.0, 10.0, 10.0))
    assert rep["center"] == pytest.approx((5.0, 5.0, 5.0))


def test_brep_text_roundtrip():
    s = gear.build_gear(gear.gear_params(m=1.5, z=18, bore_d=8))
    text = g.brep_to_text(s)
    s2 = g.brep_from_text(text)
    assert vol(s2) == pytest.approx(vol(s), rel=1e-9)


# ---------------------------------------------------------------------------
# Размещение тел, копии, зеркало, масштаб
# ---------------------------------------------------------------------------

def test_placement_translate_rotate_scale():
    doc = Document()
    f = doc.add_feature("box", {"lx": 20, "ly": 10, "lz": 5})
    bid = f.body_id
    base = g.bbox(doc.bodies[bid].shape)
    assert base == pytest.approx((-10.0, -5.0, 0.0, 10.0, 5.0, 5.0), abs=1e-5)
    # смещение
    doc.set_placement(f.id, {"dx": 100.0, "dy": 10.0, "dz": -5.0})
    bb = g.bbox(doc.bodies[bid].shape)
    assert bb == pytest.approx((90.0, 5.0, -5.0, 110.0, 15.0, 0.0), abs=1e-5)
    # поворот на 90° вокруг Z и смещение
    doc.set_placement(f.id, {"dx": 100.0, "rz": 90.0})
    bb = g.bbox(doc.bodies[bid].shape)
    assert bb == pytest.approx((95.0, -10.0, 0.0, 105.0, 10.0, 5.0), abs=1e-4)
    # масштаб 2 вокруг центра тела: объём x8, центр не смещается
    doc.set_placement(f.id, {"scale": 2.0})
    s = doc.bodies[bid].shape
    bb = g.bbox(s)
    assert bb == pytest.approx((-20.0, -10.0, -2.5, 20.0, 10.0, 7.5), abs=1e-4)
    assert vol(s) == pytest.approx(20 * 10 * 5 * 8, rel=1e-6)
    assert doc.bodies[bid].pivot == pytest.approx((0.0, 0.0, 2.5), abs=1e-5)
    # комбинация: поворот + масштаб + смещение, сохранение в .q3d
    doc.set_placement(f.id, {"dx": 5.0, "ry": 30.0, "scale": 1.5})
    v1 = vol(doc.bodies[bid].shape)
    assert v1 == pytest.approx(1000.0 * 1.5 ** 3, rel=1e-4)
    doc.rebuild()
    assert vol(doc.bodies[bid].shape) == pytest.approx(v1, rel=1e-9)


def test_shaft_inherits_gear_placement():
    doc = Document()
    gf = doc.add_feature("gear", gear.gear_params(m=2, z=20, width=20, bore_d=10))
    sf = doc.add_feature("shaft", {"below": 10, "above": 10, "clearance": 0.05, "chamfer": 0.5})
    g0 = g.bbox(doc.bodies[gf.body_id].shape)
    s0 = g.bbox(doc.bodies[sf.body_id].shape)
    doc.set_placement(gf.id, {"dx": 50.0, "dy": 10.0})
    g1 = g.bbox(doc.bodies[gf.body_id].shape)
    s1 = g.bbox(doc.bodies[sf.body_id].shape)
    assert g1[0] == pytest.approx(g0[0] + 50.0, abs=1e-4) and g1[1] == pytest.approx(g0[1] + 10.0, abs=1e-4)
    assert s1[0] == pytest.approx(s0[0] + 50.0, abs=1e-4) and s1[1] == pytest.approx(s0[1] + 10.0, abs=1e-4)
    assert doc.bodies[sf.body_id].pivot == pytest.approx((50.0, 10.0, 10.0), abs=1e-4)
    # поворот шестерни вокруг Z: вал остаётся соосным (центр вала = центр шестерни)
    doc.set_placement(gf.id, {"dx": 50.0, "rz": 90.0})
    sc = g.bbox(doc.bodies[sf.body_id].shape)
    assert (sc[0] + sc[3]) / 2 == pytest.approx(50.0, abs=1e-4)
    assert (sc[1] + sc[4]) / 2 == pytest.approx(0.0, abs=1e-4)
    # собственное смещение вала относительно шестерни (в локальных осях шестерни: локальная -Y после поворота на 90° = мировой +X)
    doc.update_placement(sf.id, dy=-5.0)
    sc2 = g.bbox(doc.bodies[sf.body_id].shape)
    assert sc2[0] == pytest.approx(sc[0] + 5.0, abs=1e-4)


def test_copy_mirror_and_scale_body():
    doc = Document()
    gf = doc.add_feature("gear", gear.gear_params(m=1.5, z=18, bore_d=8))
    v0 = vol(doc.bodies[gf.body_id].shape)
    bb0 = g.bbox(doc.bodies[gf.body_id].shape)
    cp = doc.copy_body(gf.body_id, offset=(40.0, 0.0, 0.0))
    assert cp is not None and cp.type == "gear" and len(doc.bodies) == 2
    assert vol(doc.bodies[cp.body_id].shape) == pytest.approx(v0, rel=1e-6)
    bb1 = g.bbox(doc.bodies[cp.body_id].shape)
    assert bb1[0] == pytest.approx(bb0[0] + 40.0, abs=1e-4) and bb1[3] == pytest.approx(bb0[3] + 40.0, abs=1e-4)
    # масштаб копии не влияет на оригинал
    doc.update_placement(cp.id, scale=0.5)
    assert vol(doc.bodies[cp.body_id].shape) == pytest.approx(v0 * 0.125, rel=1e-3)
    assert vol(doc.bodies[gf.body_id].shape) == pytest.approx(v0, rel=1e-9)
    # копия с зеркалом: асимметричная деталь (уголок) отражается относительно локальной плоскости YZ
    doc2 = Document()
    ang = doc2.add_feature("library", {"part": "angle"})
    va = vol(doc2.bodies[ang.body_id].shape)
    ba = g.bbox(doc2.bodies[ang.body_id].shape)
    assert abs(ba[0]) < 1e-5 and ba[3] == pytest.approx(60.0, abs=1e-4)
    mc = doc2.copy_body(ang.body_id, offset=(0.0, 0.0, 0.0), mirror_axis="X")
    assert mc is not None
    bm = g.bbox(doc2.bodies[mc.body_id].shape)
    assert vol(doc2.bodies[mc.body_id].shape) == pytest.approx(va, rel=1e-4)
    assert bm[0] == pytest.approx(-60.0, abs=1e-4) and bm[3] == pytest.approx(0.0, abs=1e-4)
    # заменяющее зеркало: включается и повторно выключается
    doc2.update_placement(ang.id, mirror="X")
    b_rep = g.bbox(doc2.bodies[ang.body_id].shape)
    assert b_rep[3] == pytest.approx(0.0, abs=1e-4)
    doc2.update_placement(ang.id, mirror="")
    assert g.bbox(doc2.bodies[ang.body_id].shape)[3] == pytest.approx(60.0, abs=1e-4)


def test_copy_chain_with_sketch_and_shaft():
    doc = Document()
    sk = doc.add_feature("sketch", {"plane": "XY", "entities": [{"type": "rect", "p1": [0, 0], "p2": [20, 10]}]})
    ex = doc.add_feature("extrude", {"sketch_id": sk.id, "dist": 5})
    hole = doc.add_feature("cylinder", {"d": 6, "h": 5}, mode="cut")
    assert hole.error is None and len(doc.bodies) == 1
    v = vol(doc.bodies[ex.body_id].shape)
    cp = doc.copy_body(ex.body_id, offset=(10.0, 0.0, 0.0))
    assert cp is not None and len(doc.bodies) == 2
    assert cp.type == "extrude" and cp.params["sketch_id"] != sk.id
    assert doc.get_feature(cp.params["sketch_id"]).type == "sketch"
    assert vol(doc.bodies[cp.body_id].shape) == pytest.approx(v, rel=1e-6)
    bb = g.bbox(doc.bodies[cp.body_id].shape)
    assert bb[0] == pytest.approx(10.0, abs=1e-4) and bb[3] == pytest.approx(30.0, abs=1e-4)
    # копия вала ссылается на ту же шестерню, но смещена
    gf = doc.add_feature("gear", gear.gear_params(m=2, z=20, width=20, bore_d=10))
    sf = doc.add_feature("shaft", {"below": 10, "above": 10})
    sc = doc.copy_body(sf.body_id, offset=(15.0, 0.0, 0.0))
    assert sc is not None and sc.params["gear_id"] == gf.id
    b1 = g.bbox(doc.bodies[sf.body_id].shape)
    b2 = g.bbox(doc.bodies[sc.body_id].shape)
    assert b2[0] == pytest.approx(b1[0] + 15.0, abs=1e-4)
