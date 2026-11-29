"""Ghép mọi frame của một skin thành ảnh xem trước (contact sheet) để kiểm tra bằng mắt.

Chạy:  python scripts/preview_sheet.py [thư_mục_skin] [file_ra.png]
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ANIMS = ("idle", "walk", "run", "sleep", "jump", "fall", "drag", "react")


def build(skin_dir: Path, cell: int = 128) -> Image.Image:
    rows = [(name, sorted((skin_dir / name).glob("*.png"))) for name in ANIMS if (skin_dir / name).is_dir()]
    cols = max(len(files) for _, files in rows)
    label_w = 70
    sheet = Image.new("RGBA", (label_w + cols * cell, len(rows) * cell), (236, 240, 246, 255))
    d = ImageDraw.Draw(sheet)
    for r, (name, files) in enumerate(rows):
        d.text((6, r * cell + cell // 2 - 6), name, fill=(40, 40, 50, 255))
        for c, f in enumerate(files):
            x, y = label_w + c * cell, r * cell
            bg = (214, 222, 232, 255) if (r + c) % 2 else (226, 232, 240, 255)
            d.rectangle([x, y, x + cell - 1, y + cell - 1], fill=bg)
            img = Image.open(f).convert("RGBA").resize((cell, cell), Image.LANCZOS)
            sheet.alpha_composite(img, (x, y))
    return sheet


if __name__ == "__main__":
    skin = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "assets" / "skins" / "default_cat"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "build" / "preview_sheet.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    build(skin).save(out)
    print(out)
