"""Векторные иконки Q-3D, нарисованные кодом (QPainter), без внешних файлов."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF


def _pen(p: QPainter, c: QColor, w: float = 2.1):
    pen = QPen(c)
    pen.setWidthF(w)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)


def _poly(p: QPainter, pts, close=True, fill=None):
    poly = QPolygonF([QPointF(*pt) for pt in pts])
    if fill is not None:
        p.setBrush(QBrush(fill))
    p.drawPolygon(poly)


def _arrow(p: QPainter, x1, y1, x2, y2, head=2.6):
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    ang = math.atan2(y2 - y1, x2 - x1)
    for da in (2.55, -2.55):
        p.drawLine(QPointF(x2, y2), QPointF(x2 + head * math.cos(ang + da), y2 + head * math.sin(ang + da)))


def _gear_shape(p: QPainter, cx, cy, r_out, r_in, teeth=8):
    for i in range(teeth):
        a = 2 * math.pi * i / teeth
        x1, y1 = cx + r_in * math.cos(a), cy + r_in * math.sin(a)
        x2, y2 = cx + r_out * math.cos(a), cy + r_out * math.sin(a)
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    p.drawEllipse(QPointF(cx, cy), r_in * 0.78, r_in * 0.78)
    p.drawEllipse(QPointF(cx, cy), r_in * 0.28, r_in * 0.28)


def _draw(name: str, p: QPainter, col: QColor, acc: QColor) -> None:
    _pen(p, col)
    if name == "new":
        p.drawPolygon(QPolygonF([QPointF(6, 3), QPointF(14, 3), QPointF(18, 7), QPointF(18, 21), QPointF(6, 21)]))
        p.drawLine(QPointF(14, 3), QPointF(14, 7))
        p.drawLine(QPointF(14, 7), QPointF(18, 7))
        p.drawLine(QPointF(12, 11), QPointF(12, 17))
        p.drawLine(QPointF(9, 14), QPointF(15, 14))
    elif name == "open":
        _poly(p, [(3, 6), (9, 6), (11, 8.5), (20, 8.5), (20, 19), (3, 19)])
        p.drawLine(QPointF(3, 11), QPointF(20, 11))
    elif name == "save":
        _poly(p, [(4, 4), (16, 4), (20, 8), (20, 20), (4, 20)])
        p.drawRect(QRectF(8, 4, 7, 5))
        p.drawRect(QRectF(7, 13, 10, 7))
    elif name == "save_as":
        _poly(p, [(4, 4), (15, 4), (19, 8), (19, 14), (4, 14)])
        p.drawRect(QRectF(7, 4, 6, 4.5))
        _pen(p, acc, 2.3)
        _arrow(p, 12, 20, 21, 11)
        p.drawLine(QPointF(11, 21), QPointF(12.5, 20.2))
    elif name.startswith("import_") or name.startswith("export_"):
        is_imp = name.startswith("import_")
        is_stl = name.endswith("stl")
        _pen(p, col)
        # лоток
        p.drawLine(QPointF(4, 15), QPointF(4, 20))
        p.drawLine(QPointF(4, 20), QPointF(20, 20))
        p.drawLine(QPointF(20, 20), QPointF(20, 15))
        _pen(p, acc, 2.3)
        if is_imp:
            _arrow(p, 12, 3, 12, 15)
        else:
            _arrow(p, 12, 15, 12, 3)
        p.setPen(QPen(col))
        f = QFont("Segoe UI")
        f.setPixelSize(6 if not is_stl else 6)
        f.setBold(True)
        p.setFont(f)
        cx = 18.5 if is_stl else 19.0
        p.drawText(QRectF(10, 15.2, 9, 6), Qt.AlignCenter, "STL" if is_stl else ("STP" if name.endswith("step") else "BRP"))
    elif name == "settings":
        _gear_shape(p, 12, 12, 9.5, 7.2, 8)
    elif name == "close":
        p.drawRoundedRect(QRectF(4, 4, 16, 16), 2, 2)
        p.drawLine(QPointF(8.5, 8.5), QPointF(15.5, 15.5))
        p.drawLine(QPointF(15.5, 8.5), QPointF(8.5, 15.5))
    elif name == "exit":
        p.drawLine(QPointF(11, 4), QPointF(5, 4))
        p.drawLine(QPointF(5, 4), QPointF(5, 20))
        p.drawLine(QPointF(5, 20), QPointF(11, 20))
        _pen(p, acc, 2.3)
        _arrow(p, 10, 12, 20, 12)
    elif name == "undo":
        path = QPainterPath()
        path.moveTo(5, 12)
        path.arcTo(QRectF(5, 6, 14, 12), 180, -230)
        p.drawPath(path)
        _arrow(p, 9.5, 8.5, 5, 12, 2.4)
    elif name == "redo":
        path = QPainterPath()
        path.moveTo(19, 12)
        path.arcTo(QRectF(5, 6, 14, 12), 0, 230)
        p.drawPath(path)
        _arrow(p, 14.5, 8.5, 19, 12, 2.4)
    elif name == "delete":
        p.drawLine(QPointF(4, 7), QPointF(20, 7))
        p.drawLine(QPointF(9, 7), QPointF(10, 4))
        p.drawLine(QPointF(10, 4), QPointF(14, 4))
        p.drawLine(QPointF(14, 4), QPointF(15, 7))
        _poly(p, [(6, 7), (7, 20), (17, 20), (18, 7)], close=False)
        p.drawLine(QPointF(10, 10.5), QPointF(10.3, 17))
        p.drawLine(QPointF(14, 10.5), QPointF(13.7, 17))
    elif name == "sketch":
        _pen(p, col)
        p.drawLine(QPointF(4, 20), QPointF(4, 8))
        p.drawLine(QPointF(4, 20), QPointF(16, 20))
        p.drawLine(QPointF(4, 14), QPointF(10, 14))
        _pen(p, acc, 2.5)
        p.drawLine(QPointF(9, 15), QPointF(18, 5))
        p.drawLine(QPointF(18, 5), QPointF(20.5, 7.5))
        p.drawLine(QPointF(9, 15), QPointF(8, 18))
        p.drawLine(QPointF(8, 18), QPointF(11.5, 17))
    elif name == "box":
        _poly(p, [(12, 3), (20, 7.5), (20, 16.5), (12, 21), (4, 16.5), (4, 7.5)])
        p.drawLine(QPointF(4, 7.5), QPointF(12, 12))
        p.drawLine(QPointF(20, 7.5), QPointF(12, 12))
        p.drawLine(QPointF(12, 12), QPointF(12, 21))
    elif name == "cylinder":
        p.drawEllipse(QRectF(6, 4, 12, 5))
        p.drawLine(QPointF(6, 6.5), QPointF(6, 17.5))
        p.drawLine(QPointF(18, 6.5), QPointF(18, 17.5))
        p.drawArc(QRectF(6, 15, 12, 5), 180 * 16, 180 * 16)
    elif name == "sphere":
        p.drawEllipse(QPointF(12, 12), 8.5, 8.5)
        p.drawEllipse(QPointF(12, 12), 8.5, 3.2)
        p.drawArc(QRectF(7, 6, 10, 12), 90 * 16, 180 * 16)
    elif name == "cone":
        p.drawLine(QPointF(12, 3), QPointF(5, 17))
        p.drawLine(QPointF(12, 3), QPointF(19, 17))
        p.drawEllipse(QRectF(5, 14.5, 14, 5.5))
    elif name == "torus":
        p.drawEllipse(QPointF(12, 12), 9, 5.5)
        p.drawEllipse(QPointF(12, 12), 3.8, 2.1)
    elif name == "gear":
        _gear_shape(p, 12, 12, 10, 7.6, 8)
    elif name == "shaft":
        p.drawRoundedRect(QRectF(3, 9, 7.5, 1), 0.4, 0.4)
        p.drawRoundedRect(QRectF(3, 8.5, 7.5, 7), 1.6, 1.6)
        p.drawRoundedRect(QRectF(10.5, 10.2, 10.5, 3.6), 1.2, 1.2)
    elif name == "library":
        for dx, dy in ((4, 4), (13, 4), (4, 13)):
            p.drawRoundedRect(QRectF(dx, dy, 7, 7), 1.2, 1.2)
        p.drawEllipse(QPointF(16.5, 16.5), 3.5, 3.5)
    elif name == "measure":
        p.save()
        p.translate(12, 12)
        p.rotate(-35)
        p.drawRoundedRect(QRectF(-10, -4.5, 20, 9), 1.2, 1.2)
        for i in range(-3, 4):
            p.drawLine(QPointF(i * 2.6, -4.5), QPointF(i * 2.6, -1.0))
        p.restore()
    elif name == "select":
        _poly(p, [(7, 3.5), (17.5, 13), (12.3, 13.6), (15.2, 20), (13.2, 21), (10.4, 14.6), (7, 17.5)])
        p.setBrush(QBrush(col))
        _poly(p, [(7, 3.5), (17.5, 13), (12.3, 13.6), (15.2, 20), (13.2, 21), (10.4, 14.6), (7, 17.5)])
    elif name == "move":
        _pen(p, col, 2.2)
        p.drawLine(QPointF(12, 3), QPointF(12, 21))
        p.drawLine(QPointF(3, 12), QPointF(21, 12))
        _arrow(p, 12, 12, 12, 3)
        _arrow(p, 12, 12, 12, 21)
        _arrow(p, 12, 12, 3, 12)
        _arrow(p, 12, 12, 21, 12)
    elif name == "rotate":
        _pen(p, acc, 2.3)
        p.drawArc(QRectF(4.5, 4.5, 15, 15), 40 * 16, 280 * 16)
        ang = math.radians(40)
        ex, ey = 12 + 7.5 * math.cos(ang), 12 - 7.5 * math.sin(ang)
        _arrow(p, 19.2, 15.6, ex, ey, 2.8)
    elif name == "scale":
        _pen(p, col)
        p.drawRect(QRectF(4, 13, 7, 7))
        _pen(p, acc)
        p.drawRect(QRectF(13, 4, 7, 7))
        _arrow(p, 12, 12, 18.5, 5.5, 2.4)
        p.drawLine(QPointF(11.5, 14.5), QPointF(15, 11))
    elif name == "copy":
        _pen(p, col)
        p.drawRect(QRectF(4, 3.5, 11, 12))
        _pen(p, acc)
        p.drawRect(QRectF(9, 8.5, 11, 12))
    elif name == "mirror":
        _pen(p, col)
        p.drawLine(QPointF(12, 3), QPointF(12, 21))
        p.setPen(QPen(col, 1.2, Qt.DashLine))
        p.drawLine(QPointF(12, 3), QPointF(12, 21))
        _pen(p, col)
        _poly(p, [(10, 6), (10, 18), (3.5, 12)])
        _pen(p, acc)
        _poly(p, [(14, 6), (14, 18), (20.5, 12)])
    elif name.startswith("view_"):
        _pen(p, col)
        p.drawRoundedRect(QRectF(7.5, 7.5, 9, 9), 1.2, 1.2)
        _pen(p, acc, 2.3)
        kind = name.split("_")[1]
        if kind == "iso":
            _pen(p, col)
            _poly(p, [(12, 3), (20, 7.5), (20, 16.5), (12, 21), (4, 16.5), (4, 7.5)])
            p.drawLine(QPointF(4, 7.5), QPointF(12, 12))
            p.drawLine(QPointF(20, 7.5), QPointF(12, 12))
            p.drawLine(QPointF(12, 12), QPointF(12, 21))
        elif kind == "front":
            _arrow(p, 12, 22.5, 12, 18.3)
        elif kind == "back":
            _arrow(p, 12, 1.5, 12, 5.7)
        elif kind == "left":
            _arrow(p, 1.5, 12, 5.7, 12)
        elif kind == "right":
            _arrow(p, 22.5, 12, 18.3, 12)
        elif kind == "top":
            _arrow(p, 12, 1.5, 12, 5.7)
        elif kind == "bottom":
            _arrow(p, 12, 22.5, 12, 18.3)
    elif name == "fit":
        for sx, sy, ox, oy in ((1, 1, 4, 4), (-1, 1, 20, 4), (1, -1, 4, 20), (-1, -1, 20, 20)):
            p.drawLine(QPointF(ox, oy), QPointF(ox + 4.5 * sx, oy))
            p.drawLine(QPointF(ox, oy), QPointF(ox, oy + 4.5 * sy))
        p.setBrush(QBrush(col))
        p.drawEllipse(QPointF(12, 12), 1.7, 1.7)
    elif name == "fit_sel":
        for sx, sy, ox, oy in ((1, 1, 4, 4), (-1, 1, 20, 4), (1, -1, 4, 20), (-1, -1, 20, 20)):
            p.drawLine(QPointF(ox, oy), QPointF(ox + 4 * sx, oy))
            p.drawLine(QPointF(ox, oy), QPointF(ox, oy + 4 * sy))
        p.setBrush(QBrush(acc))
        p.drawRoundedRect(QRectF(8.5, 8.5, 7, 7), 1, 1)
    elif name == "projection":
        _poly(p, [(4, 8), (11, 5), (20, 5), (13, 8)], close=True)
        p.drawLine(QPointF(13, 8), QPointF(13, 19))
        p.drawLine(QPointF(4, 8), QPointF(4, 19))
        p.drawLine(QPointF(4, 19), QPointF(13, 19))
        _pen(p, acc)
        p.drawLine(QPointF(11, 5), QPointF(20, 5))
        p.drawLine(QPointF(20, 5), QPointF(20, 16))
        p.drawLine(QPointF(13, 19), QPointF(20, 16))
    elif name == "wireframe":
        _poly(p, [(12, 3), (20, 7.5), (20, 16.5), (12, 21), (4, 16.5), (4, 7.5)])
        p.drawLine(QPointF(12, 3), QPointF(12, 12))
        p.drawLine(QPointF(4, 7.5), QPointF(12, 12))
        p.drawLine(QPointF(20, 7.5), QPointF(12, 12))
        p.setPen(QPen(col, 1.2, Qt.DashLine))
        p.drawLine(QPointF(12, 21), QPointF(12, 12))
        p.drawLine(QPointF(12, 21), QPointF(4, 16.5))
        p.drawLine(QPointF(12, 21), QPointF(20, 16.5))
    elif name == "grid":
        p.drawRect(QRectF(4, 4, 16, 16))
        for v in (9.33, 14.66):
            p.drawLine(QPointF(v, 4), QPointF(v, 20))
            p.drawLine(QPointF(4, v), QPointF(20, v))
    elif name == "section":
        _poly(p, [(4, 6), (12, 6), (12, 20), (4, 20)], close=False)
        p.drawLine(QPointF(4, 6), QPointF(12, 6))
        p.drawLine(QPointF(12, 6), QPointF(12, 20))
        p.drawLine(QPointF(12, 20), QPointF(4, 20))
        for y in (8, 12, 16):
            p.drawLine(QPointF(6, y + 3), QPointF(11, y - 2))
        p.setPen(QPen(acc, 1.4, Qt.DashLine))
        p.drawLine(QPointF(12, 2.5), QPointF(12, 21.5))
    elif name == "controls":
        p.drawRoundedRect(QRectF(7, 3, 10, 18), 4.5, 4.5)
        p.drawLine(QPointF(12, 3), QPointF(12, 9.5))
        p.drawLine(QPointF(9.5, 9.5), QPointF(14.5, 9.5))
    elif name == "about":
        p.drawEllipse(QPointF(12, 12), 9, 9)
        p.drawLine(QPointF(12, 11), QPointF(12, 17))
        p.setBrush(QBrush(col))
        p.drawEllipse(QPointF(12, 7.8), 1.15, 1.15)
    elif name == "theme":
        p.drawEllipse(QPointF(12, 12), 8.5, 8.5)
        path = QPainterPath()
        path.moveTo(12, 3.5)
        path.arcTo(QRectF(3.5, 3.5, 17, 17), 90, -180)
        path.closeSubpath()
        p.setBrush(QBrush(acc))
        p.drawPath(path)
    else:
        p.drawEllipse(QPointF(12, 12), 8, 8)


def make_icon(name: str, color: str = "#e2e7ef", accent: str = "#e8912d", size: int = 64) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.scale(size / 24.0, size / 24.0)
    _draw(name, p, QColor(color), QColor(accent))
    p.end()
    return QIcon(pm)
