"""Chuyển các bộ sprite CC0 đã tải về (thư mục downloads/) thành skin của app.

Mỗi skin: cắt sprite sheet thành frame, crop chung theo hộp bao của mọi frame, đặt
vào khung vuông (chân sát đáy), tự tính foot_anchor, ghi manifest.json + CREDITS.txt.

Nguồn (đều CC0):
  - Pet Cats Pack — LuizMelo: https://luizmelo.itch.io/pet-cat-pack
  - Animated Wild Animals — ScratchIO: https://opengameart.org/content/animated-wild-animals
  - Orange Fat Cat — megupets: https://opengameart.org/content/orange-fat-cat

Chạy:  python scripts/convert_packs.py [thư_mục_downloads] [thư_mục_skins_đích]
"""

from __future__ import annotations

import json
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
MAX_SIDE = 256


@dataclass
class Anim:
    frames: list[Image.Image]
    fps: float
    loop: bool = True


@dataclass
class SkinSpec:
    id: str
    name: dict[str, str]  # {mã ngôn ngữ: tên}
    facing: str
    pixel_art: bool
    credit: str
    anims: dict[str, Anim] = field(default_factory=dict)


def strip(path: Path, frame_w: int, pick: slice | list[int] | None = None) -> list[Image.Image]:
    """Cắt sprite sheet dạng dải ngang thành các frame rộng `frame_w`."""
    img = Image.open(path).convert("RGBA")
    frames = [img.crop((x, 0, x + frame_w, img.height)) for x in range(0, img.width - frame_w + 1, frame_w)]
    if pick is None:
        return frames
    if isinstance(pick, slice):
        return frames[pick]
    return [frames[i] for i in pick]


def files(folder: Path, pattern: str = "*.png") -> list[Image.Image]:
    return [Image.open(p).convert("RGBA") for p in sorted(folder.glob(pattern))]


def visible_box(img: Image.Image, threshold: int = 1):
    return img.getchannel("A").point(lambda v: 255 if v >= threshold else 0).getbbox()


def build(spec: SkinSpec, out_root: Path) -> Path:
    all_frames = [f for a in spec.anims.values() for f in a.frames]
    boxes = [b for b in (visible_box(f) for f in all_frames) if b]
    l = min(b[0] for b in boxes)
    t = min(b[1] for b in boxes)
    r = max(b[2] for b in boxes)
    b_ = max(b[3] for b in boxes)
    w, h = r - l, b_ - t

    pad = 1 if spec.pixel_art else 6
    side = max(w, h) + 2 * pad
    scale = min(1.0, MAX_SIDE / side)
    out_side = max(1, round(side * scale))
    ox = (side - w) // 2
    oy = side - pad - h  # chân sát đáy khung

    def place(frame: Image.Image) -> Image.Image:
        canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        canvas.paste(frame.crop((l, t, r, b_)), (ox, oy))
        if scale < 1.0:
            canvas = canvas.convert("RGBa").resize((out_side, out_side), Image.LANCZOS).convert("RGBA")
        return canvas

    out = out_root / spec.id
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    manifest = {
        "id": spec.id,
        "name": spec.name,
        "frame_size": [out_side, out_side],
        "foot_anchor": [0, 0],
        "facing": spec.facing,
        "pixel_art": spec.pixel_art,
        "animations": {},
    }
    for name, anim in spec.anims.items():
        (out / name).mkdir()
        for i, frame in enumerate(anim.frames):
            place(frame).save(out / name / f"{i:03d}.png", optimize=True)
        manifest["animations"][name] = {"fps": anim.fps, "loop": anim.loop}

    # Điểm chân: đáy phần nhìn thấy rõ (alpha >= 128) và tâm ngang của frame idle đầu tiên.
    idle0 = Image.open(out / "idle" / "000.png")
    vb = visible_box(idle0, 128) or visible_box(idle0)
    manifest["foot_anchor"] = [round((vb[0] + vb[2]) / 2, 1), vb[3]]

    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "CREDITS.txt").write_text(spec.credit + "\n", encoding="utf-8")
    return out


# ----------------------------------------------------------------- packs
PET_CATS_CREDIT = (
    "Pet Cats Pack by LuizMelo — https://luizmelo.itch.io/pet-cat-pack\n"
    "License: Creative Commons Zero (CC0 1.0). Đã cắt/ghép lại để dùng trong Desktop Pet."
)
WILD_CREDIT = (
    "Animated Wild Animals by ScratchIO — https://opengameart.org/content/animated-wild-animals\n"
    "License: CC0. Đã cắt/ghép lại để dùng trong Desktop Pet."
)
ORANGE_CREDIT = (
    "Orange Fat Cat by megupets (megupets.com) — https://opengameart.org/content/orange-fat-cat\n"
    "License: CC0 (public domain). Đã thu nhỏ/ghép lại để dùng trong Desktop Pet."
)
PET_CAT_NAMES = {
    1: {"en": "Pixel cat (golden)", "vi": "Mèo pixel vàng"},
    2: {"en": "Pixel cat (black)", "vi": "Mèo pixel đen"},
    3: {"en": "Pixel cat (white)", "vi": "Mèo pixel trắng"},
    4: {"en": "Pixel cat (tabby)", "vi": "Mèo pixel mướp"},
    5: {"en": "Pixel cat (gray)", "vi": "Mèo pixel xám"},
    6: {"en": "Pixel cat (brown)", "vi": "Mèo pixel nâu"},
}


def pet_cat_specs(root: Path) -> list[SkinSpec]:
    specs = []
    for n in range(1, 7):
        d = root / "pet_cats_pack" / "Pet Cats Pack" / f"Cat-{n}"
        if not d.is_dir():
            continue
        p = lambda a: d / f"Cat-{n}-{a}.png"  # noqa: E731
        run = strip(p("Run"), 50)
        anims = {
            "idle": Anim(strip(p("Idle"), 50), 8),
            "walk": Anim(strip(p("Walk"), 50), 10),
            "run": Anim(run, 12),
            "sleep": Anim(strip(p("Sleeping1"), 50) + strip(p("Sleeping2"), 50), 1.2),
            "jump": Anim(run[0:3], 10, loop=False),
            "fall": Anim(run[3:5], 8),
            "react": Anim(strip(p("Meow"), 50), 8, loop=False),
        }
        if p("Itch").exists():
            anims["drag"] = Anim(strip(p("Itch"), 50), 6)
        specs.append(SkinSpec(f"pixel_cat_{n}", PET_CAT_NAMES[n], "right", True, PET_CATS_CREDIT, anims))
    return specs


def wild_specs(root: Path) -> list[SkinSpec]:
    base = root / "wild_all" / "Wild Animals"
    if not base.is_dir():
        return []
    f = lambda animal, a: base / animal / f"{animal}_{a}.png"  # noqa: E731
    specs = []

    def simple(animal, name, fw, idle_fps=6):
        run = strip(f(animal, "Run"), fw)
        return SkinSpec(
            f"pixel_{animal.lower()}",
            name,
            "left",
            True,
            WILD_CREDIT,
            {
                "idle": Anim(strip(f(animal, "Idle"), fw), idle_fps),
                "walk": Anim(strip(f(animal, "Walk"), fw), 10),
                "run": Anim(run, 12),
                "jump": Anim(run[: max(1, len(run) // 2)], 10, loop=False),
                "fall": Anim(run[len(run) // 2 :], 8),
            },
        )

    specs.append(simple("Fox", {"en": "Pixel fox", "vi": "Cáo pixel"}, 64))
    specs.append(simple("Bear", {"en": "Pixel bear", "vi": "Gấu pixel"}, 64))
    specs.append(simple("Deer", {"en": "Pixel deer", "vi": "Hươu pixel"}, 72))
    specs.append(simple("Boar", {"en": "Pixel boar", "vi": "Lợn rừng pixel"}, 64))

    hop = strip(f("Rabbit", "Hop"), 32)
    specs.append(
        SkinSpec(
            "pixel_rabbit",
            {"en": "Pixel rabbit", "vi": "Thỏ pixel"},
            "left",
            True,
            WILD_CREDIT,
            {
                "idle": Anim(strip(f("Rabbit", "Idle"), 32), 6),
                "walk": Anim(hop, 10),
                "run": Anim(strip(f("Rabbit", "Run"), 32), 12),
                "jump": Anim(hop[:5], 10, loop=False),
                "fall": Anim(hop[5:], 8),
                "react": Anim(hop, 14, loop=False),
            },
        )
    )

    walk = strip(f("Wolf", "Walk"), 64)
    run = strip(f("Wolf", "Run"), 64)
    specs.append(
        SkinSpec(
            "pixel_wolf",
            {"en": "Pixel wolf", "vi": "Sói pixel"},
            "left",
            True,
            WILD_CREDIT,
            {
                "idle": Anim(walk[:1], 1),
                "walk": Anim(walk, 10),
                "run": Anim(run, 12),
                "jump": Anim(run[:3], 10, loop=False),
                "fall": Anim(run[3:], 8),
                "react": Anim(strip(f("Wolf", "Howl"), 64), 10, loop=False),
            },
        )
    )
    return specs


def orange_cat_spec(root: Path) -> list[SkinSpec]:
    d = root / "orange_fat_cat" / "Orange Fat Cat"
    if not d.is_dir():
        return []
    jump = files(d / "Jump")
    return [
        SkinSpec(
            "orange_fat_cat",
            {"en": "Chubby orange cat", "vi": "Mèo cam mập"},
            "right",
            False,
            ORANGE_CREDIT,
            {
                "idle": Anim(files(d / "Idle"), 3),
                "walk": Anim(files(d / "Walk"), 20),
                "run": Anim(files(d / "Walk"), 30),
                "jump": Anim(jump[:6], 12, loop=False),
                "fall": Anim(jump[6:], 10),
            },
        )
    ]


def main() -> None:
    downloads = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "downloads"
    out_root = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "assets" / "skins"
    specs = pet_cat_specs(downloads) + wild_specs(downloads) + orange_cat_spec(downloads)
    if not specs:
        print(f"Không thấy bộ sprite nào trong {downloads}")
        sys.exit(1)
    for spec in specs:
        path = build(spec, out_root)
        print(f"  {spec.id:18s} -> {path.relative_to(out_root.parent.parent) if out_root.is_relative_to(ROOT) else path}")


if __name__ == "__main__":
    main()
