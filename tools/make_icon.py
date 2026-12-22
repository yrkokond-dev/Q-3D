"""Генерация иконки приложения packaging/Q-3D.ico (Pillow, только на этапе сборки)."""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "packaging" / "Q-3D.ico"


def generate_icon(out_path: Path = OUT) -> Path:
    from PIL import Image, ImageDraw

    S = 1024
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    orange = (232, 145, 45, 255)
    orange_dark = (194, 87, 10, 255)
    dark = (27, 18, 5, 255)
    # фон: скруглённый квадрат с лёгким градиентом (две заливки)
    d.rounded_rectangle([24, 24, S - 24, S - 24], radius=200, fill=orange)
    d.rounded_rectangle([24, 24, S - 24, 430], radius=200, fill=(238, 158, 62, 255))
    d.rounded_rectangle([24, 24, S - 24, S - 24], radius=200, outline=orange_dark, width=22)

    cx = cy = S // 2
    teeth = 8
    r_body = 268.0
    r_out = 392.0
    tooth_w = 104.0
    # зубья
    for i in range(teeth):
        a = 2.0 * math.pi * i / teeth + math.pi / teeth
        ux, uy = math.cos(a), math.sin(a)
        px, py = -uy, ux
        r1 = r_body - 24.0
        r2 = r_out
        w1, w2 = tooth_w * 0.58, tooth_w * 0.36
        pts = [
            (cx + ux * r1 + px * w1, cy + uy * r1 + py * w1),
            (cx + ux * r2 + px * w2, cy + uy * r2 + py * w2),
            (cx + ux * r2 - px * w2, cy + uy * r2 - py * w2),
            (cx + ux * r1 - px * w1, cy + uy * r1 - py * w1),
        ]
        d.polygon(pts, fill=dark)
    # тело шестерни
    d.ellipse([cx - r_body, cy - r_body, cx + r_body, cy + r_body], fill=dark)
    # обод
    d.ellipse([cx - 168, cy - 168, cx + 168, cy + 168], fill=orange)
    d.ellipse([cx - 132, cy - 132, cx + 132, cy + 132], fill=dark)
    # отверстие
    d.ellipse([cx - 74, cy - 74, cx + 74, cy + 74], fill=orange)

    base = img.resize((256, 256), Image.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    base.save(str(out_path), format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return out_path


if __name__ == "__main__":
    p = generate_icon()
    print("icon:", p, p.stat().st_size, "bytes")
    sys.exit(0)
