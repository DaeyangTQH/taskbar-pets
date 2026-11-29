"""Sinh bộ sprite mèo chibi 2.5D mặc định bằng Pillow (asset dự phòng, tái lập được).

Vẽ ở độ phân giải gấp SS lần rồi thu nhỏ để có anti-aliasing. Mỗi bộ phận được tô
gradient sáng trên-trái / tối dưới-phải, có highlight mềm và viền tối bao ngoài.

Chạy:  python scripts/generate_assets.py [thư_mục_assets]
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass, replace
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

FRAME = 256
SS = 4
W = FRAME * SS
FOOT = (128, 232)
PAW_LIFT = 9.0

# Bảng màu: mèo xám than, mắt xanh ngọc, tai hồng nhạt.
BODY = ((132, 138, 151), (62, 66, 78))
FAR = ((100, 105, 118), (50, 53, 63))
PAW = ((168, 173, 184), (112, 117, 129))
MUZZLE = ((214, 217, 224), (158, 163, 175))
EAR_IN = ((255, 196, 210), (228, 140, 164))
IRIS = ((120, 240, 222), (16, 142, 146))
PUPIL = (20, 28, 36, 255)
EYE_RING = (30, 34, 42, 255)
NOSE = (240, 132, 162, 255)
MOUTH = (48, 40, 50, 255)
OUTLINE = (34, 36, 44, 255)
STRIPE = (52, 56, 66)


def s(v: float) -> float:
    return v * SS


@dataclass(frozen=True)
class Pose:
    bob: float = 0.0
    head_dx: float = 0.0
    head_dy: float = 0.0
    body_sx: float = 1.0
    body_sy: float = 1.0
    # (dx, lift) cho: trước-gần, sau-gần, trước-xa, sau-xa
    legs: tuple = ((0, 0), (0, 0), (0, 0), (0, 0))
    leg_len: float = 1.0
    tail: tuple = (0.0, 0.0)
    eyes: str = "open"  # open | closed | happy | wide
    mouth: str = "w"  # w | o
    ears: float = 0.0  # 0..1 cụp ra sau
    blush: float = 0.55
    tilt: float = 0.0  # độ, xoay quanh điểm chân (dương = ngóc đầu lên)


# ---------------------------------------------------------------- painting
_GRAD: Image.Image | None = None


def _grad_tile() -> Image.Image:
    global _GRAD
    if _GRAD is None:
        n = 64
        g = Image.new("L", (n, n))
        g.putdata([int(min(255, (x * 0.55 + y) / (n - 1) / 1.55 * 255)) for y in range(n) for x in range(n)])
        _GRAD = g
    return _GRAD


class Canvas:
    def __init__(self) -> None:
        self.img = Image.new("RGBA", (W, W), (0, 0, 0, 0))

    def shape(self, draw_fn, colors, highlight: float = 0.0) -> Image.Image:
        """Vẽ một bộ phận với gradient + highlight. Trả về mask full-size."""
        mask = Image.new("L", (W, W), 0)
        draw_fn(ImageDraw.Draw(mask))
        bb = mask.getbbox()
        if not bb:
            return mask
        x0, y0, x1, y1 = bb
        w, h = x1 - x0, y1 - y0
        light, dark = colors
        g = _grad_tile().resize((w, h), Image.BILINEAR)
        fill = Image.composite(Image.new("RGBA", (w, h), dark + (255,)), Image.new("RGBA", (w, h), light + (255,)), g)
        if highlight > 0:
            hl = Image.new("L", (w, h), 0)
            ImageDraw.Draw(hl).ellipse([w * 0.14, h * 0.07, w * 0.58, h * 0.42], fill=int(255 * highlight))
            hl = hl.filter(ImageFilter.GaussianBlur(min(w, h) * 0.1))
            fill = Image.composite(Image.new("RGBA", (w, h), (255, 255, 255, 255)), fill, hl)
        self.img.paste(fill, (x0, y0), mask.crop(bb))
        return mask

    def overlay(self, draw_fn, color, alpha: float, blur: float = 0.0, clip: Image.Image | None = None) -> None:
        m = Image.new("L", (W, W), 0)
        draw_fn(ImageDraw.Draw(m))
        if blur:
            m = m.filter(ImageFilter.GaussianBlur(s(blur)))
        if clip is not None:
            m = ImageChops.multiply(m, clip)
        m = m.point(lambda v: int(v * alpha))
        solid = Image.new("RGBA", (W, W), tuple(color[:3]) + (255,))
        self.img = Image.composite(solid, self.img, m)

    def draw(self) -> ImageDraw.ImageDraw:
        return ImageDraw.Draw(self.img)


def ell(cx, cy, rx, ry):
    return [s(cx - rx), s(cy - ry), s(cx + rx), s(cy + ry)]


def _leg(d: ImageDraw.ImageDraw, top, foot, width):
    tx, ty = top
    fx, fy = foot
    d.line([s(tx), s(ty), s(fx), s(fy)], fill=255, width=int(s(width)))
    r = width / 2
    d.ellipse(ell(tx, ty, r, r), fill=255)
    d.ellipse(ell(fx, fy, r, r), fill=255)


def _tail_points(p0, p1, p2, n=28):
    pts = []
    for i in range(n + 1):
        t = i / n
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
        pts.append((x, y, t))
    return pts


def _tail(d, p0, p1, p2, r0=9.5, r1=6.5):
    for x, y, t in _tail_points(p0, p1, p2):
        r = r0 + (r1 - r0) * t
        d.ellipse(ell(x, y, r, r), fill=255)


def _poly(points):
    return [(s(x), s(y)) for x, y in points]


# ------------------------------------------------------------------- parts
def draw_head(c: Canvas, hx, hy, pose: Pose, body_mask: Image.Image | None):
    back = pose.ears
    # Tai (vẽ trước để đầu che phần gốc tai).
    near_ear = [(hx - 38, hy - 20), (hx - 31 - back * 10, hy - 60 + back * 12), (hx - 6, hy - 38)]
    far_ear = [(hx + 8, hy - 40), (hx + 31 - back * 6, hy - 62 + back * 12), (hx + 42, hy - 16)]
    for ear, cols in ((far_ear, FAR), (near_ear, BODY)):
        c.shape(lambda d, e=ear: (d.polygon(_poly(e), fill=255), _round_tip(d, e)), cols)
        cx = sum(p[0] for p in ear) / 3
        cy = sum(p[1] for p in ear) / 3 + 4
        inner = [(cx + (x - cx) * 0.55, cy + (y - cy) * 0.6) for x, y in ear]
        c.shape(lambda d, e=inner: d.polygon(_poly(e), fill=255), EAR_IN)

    if body_mask is not None:
        # Bóng đầu đổ xuống thân.
        c.overlay(lambda d: d.ellipse(ell(hx - 8, hy + 42, 40, 16), fill=255), (30, 32, 40), 0.45, blur=5, clip=body_mask)

    head = c.shape(lambda d: d.ellipse(ell(hx, hy, 47, 41), fill=255), BODY, highlight=0.5)

    # Vằn trán.
    def stripes(d):
        for dx, h in ((-6, 13), (4, 16), (14, 12)):
            d.line([s(hx + dx), s(hy - 40), s(hx + dx - 1), s(hy - 40 + h)], fill=255, width=int(s(3.2)))

    c.overlay(stripes, STRIPE, 0.75, blur=0.4, clip=head)

    # Mõm sáng màu.
    c.shape(lambda d: d.ellipse(ell(hx + 6, hy + 17, 17, 11.5), fill=255), MUZZLE, highlight=0.3)

    # Má hồng.
    if pose.blush > 0:
        c.overlay(
            lambda d: (d.ellipse(ell(hx - 27, hy + 15, 8, 4.5), fill=255), d.ellipse(ell(hx + 36, hy + 12, 6.5, 4), fill=255)),
            (255, 130, 160),
            pose.blush,
            blur=1.6,
            clip=head,
        )

    draw_eyes(c, hx, hy, pose.eyes)

    d = c.draw()
    # Mũi.
    nx, ny = hx + 6, hy + 11
    d.polygon(_poly([(nx - 4.5, ny - 2.5), (nx + 4.5, ny - 2.5), (nx, ny + 3)]), fill=NOSE)
    d.ellipse(ell(nx - 1.4, ny - 1.6, 1.4, 0.9), fill=(255, 210, 222, 255))
    # Miệng.
    if pose.mouth == "o":
        d.ellipse(ell(nx, ny + 9, 3.6, 4.2), fill=MOUTH)
        d.ellipse(ell(nx, ny + 10.5, 2.2, 2), fill=(230, 110, 140, 255))
    else:
        wdt = int(s(1.6))
        d.line([s(nx), s(ny + 3), s(nx), s(ny + 6)], fill=MOUTH, width=wdt)
        d.arc(ell(nx - 3.5, ny + 5, 3.5, 3), 10, 170, fill=MOUTH, width=wdt)
        d.arc(ell(nx + 3.5, ny + 5, 3.5, 3), 10, 170, fill=MOUTH, width=wdt)


def _round_tip(d, ear):
    x, y = ear[1]
    d.ellipse(ell(x, y + 3, 4, 4), fill=255)


def draw_eyes(c: Canvas, hx, hy, mode):
    d = c.draw()
    eyes = [((hx - 14, hy + 1), 10, 12), ((hx + 21, hy - 1), 8.2, 10.6)]
    lw = int(s(2.6))
    for (ex, ey), rx, ry in eyes:
        if mode == "closed":
            d.arc(ell(ex, ey - 1, rx * 0.9, ry * 0.55), 15, 165, fill=EYE_RING, width=lw)
            continue
        if mode == "happy":
            d.arc(ell(ex, ey + 4, rx * 0.85, ry * 0.7), 200, 340, fill=EYE_RING, width=lw)
            continue
        scale = 1.12 if mode == "wide" else 1.0
        rx, ry = rx * scale, ry * scale
        d.ellipse(ell(ex, ey, rx + 1.6, ry + 1.6), fill=EYE_RING)
        c.shape(lambda dd, ex=ex, ey=ey, rx=rx, ry=ry: dd.ellipse(ell(ex, ey, rx, ry), fill=255), (IRIS[0], IRIS[1]))
        d = c.draw()
        pr = 0.38 if mode == "wide" else 0.5
        d.ellipse(ell(ex + 1.2, ey + 0.6, rx * pr, ry * 0.72), fill=PUPIL)
        d.ellipse(ell(ex - rx * 0.32, ey - ry * 0.38, rx * 0.34, rx * 0.34), fill=(255, 255, 255, 255))
        d.ellipse(ell(ex + rx * 0.38, ey + ry * 0.36, rx * 0.15, rx * 0.15), fill=(255, 255, 255, 230))


def draw_standing(pose: Pose) -> Canvas:
    c = Canvas()
    b = pose.bob
    bx, by = 108, 186 + b
    brx, bry = 50 * pose.body_sx, 30 * pose.body_sy
    hx, hy = 158 + pose.head_dx, 132 + b + pose.head_dy
    leg_top_y = by + 6
    ground = FOOT[1]

    bases = (136, 82, 150, 98)
    feet = []
    for i, (dx, lift) in enumerate(pose.legs):
        x = bases[i]
        # Tâm bàn chân; đáy bàn chân + viền ngoài rơi đúng vào FOOT.
        paw_y = leg_top_y + (ground - PAW_LIFT - leg_top_y) * pose.leg_len - lift
        feet.append(((x + dx * 0.25, leg_top_y), (x + dx, paw_y)))

    def leg(i, cols, paw_cols):
        top, (fx, fy) = feet[i]
        c.shape(lambda d: _leg(d, top, (fx, fy - 3), 17), cols)
        c.shape(lambda d: d.ellipse(ell(fx + 2, fy, 11, 6.5), fill=255), paw_cols)

    leg(2, FAR, FAR)
    leg(3, FAR, FAR)

    tdx, tdy = pose.tail
    c.shape(lambda d: _tail(d, (bx - 44, by - 2), (bx - 80, by - 12), (bx - 70 + tdx, by - 62 + tdy)), BODY, highlight=0.25)

    body = c.shape(lambda d: d.ellipse(ell(bx, by, brx, bry), fill=255), BODY, highlight=0.45)
    # Vằn lưng.
    c.overlay(
        lambda d: [d.arc(ell(bx - 18 + k * 16, by - 12, 10, 22), 200, 250, fill=255, width=int(s(3.5))) for k in range(3)],
        STRIPE,
        0.6,
        blur=0.5,
        clip=body,
    )
    # Ngực sáng.
    c.overlay(lambda d: d.ellipse(ell(bx + 30, by + 2, 17, 17), fill=255), MUZZLE[1], 0.55, blur=3, clip=body)

    leg(0, BODY, PAW)
    leg(1, BODY, PAW)

    draw_head(c, hx, hy, pose, body)
    return c


def draw_sleeping(breath: float) -> Canvas:
    c = Canvas()
    pose = Pose(eyes="closed", ears=0.35, blush=0.75)
    bx, by = 118, 207
    bry = 25 * (1 + breath * 0.04)
    body = c.shape(lambda d: d.ellipse(ell(bx, FOOT[1] - 3 - bry, 62, bry), fill=255), BODY, highlight=0.45)
    c.overlay(
        lambda d: [d.arc(ell(bx - 30 + k * 18, by - 8, 10, 22), 200, 250, fill=255, width=int(s(3.5))) for k in range(3)],
        STRIPE,
        0.6,
        blur=0.5,
        clip=body,
    )
    hx, hy = 166, 186 + breath * 1.2
    draw_head(c, hx, hy, pose, body)
    for px in (152, 180):
        c.shape(lambda d, px=px: d.ellipse(ell(px, FOOT[1] - PAW_LIFT, 11, 6.5), fill=255), PAW)
    c.shape(lambda d: _tail(d, (66, 210), (72, 228), (140, 220), 9, 6.5), BODY, highlight=0.25)
    return c


def finalize(c: Canvas, tilt: float = 0.0) -> Image.Image:
    img = c.img
    if tilt:
        img = img.rotate(tilt, resample=Image.BICUBIC, center=(s(FOOT[0]), s(FOOT[1])))
    alpha = img.getchannel("A")
    grown = alpha.filter(ImageFilter.GaussianBlur(s(1.35))).point(lambda v: 255 if v > 18 else 0)
    grown = grown.filter(ImageFilter.GaussianBlur(SS * 0.5))
    outline = Image.new("RGBA", img.size, OUTLINE)
    outline.putalpha(grown)
    out = Image.alpha_composite(outline, img)
    small = out.convert("RGBa").resize((FRAME, FRAME), Image.LANCZOS).convert("RGBA")
    return small


# ---------------------------------------------------------------- animation
def gait(phase: float, amp: float, lift: float):
    def leg(p):
        return (amp * math.sin(p), max(0.0, math.cos(p)) * lift)

    a, b = leg(phase), leg(phase + math.pi)
    return (a, b, b, a)


def frames_idle():
    for i in range(6):
        p = i / 6 * 2 * math.pi
        yield replace(
            Pose(),
            body_sy=1 + 0.025 * math.sin(p),
            head_dy=0.9 * math.sin(p),
            tail=(5 * math.sin(p), 2 * math.cos(p)),
            eyes="closed" if i == 4 else "open",
            ears=0.25 if i == 2 else 0.0,
        )


def frames_walk():
    for i in range(8):
        p = i / 8 * 2 * math.pi
        bob = -1.6 * abs(math.cos(p))
        yield Pose(bob=bob, head_dy=bob * 0.3, legs=gait(p, 9, 5), tail=(6 * math.sin(p), 4 * math.cos(p)))


def frames_run():
    for i in range(8):
        p = i / 8 * 2 * math.pi
        yield Pose(
            bob=-3 * abs(math.sin(p)),
            body_sx=1 + 0.06 * math.sin(p),
            body_sy=1 - 0.05 * math.sin(p),
            legs=gait(p, 15, 9),
            tail=(-14 + 4 * math.sin(p), 26 + 3 * math.cos(p)),
            ears=0.45,
            head_dx=3,
            mouth="o" if i in (2, 6) else "w",
        )


def frames_sleep():
    for i in range(6):
        yield math.sin(i / 6 * 2 * math.pi)


def frames_jump():
    yield Pose(bob=6, body_sy=0.9, body_sx=1.06, head_dy=3, legs=((2, 0), (-2, 0), (2, 0), (-2, 0)), tail=(0, -6))
    yield Pose(bob=-4, body_sy=1.05, legs=((10, 5), (-12, 2), (8, 5), (-10, 2)), tail=(-6, -10), tilt=8, eyes="happy")
    yield Pose(bob=-6, legs=((8, 12), (-4, 10), (6, 12), (-2, 10)), tail=(-4, -14), tilt=6, eyes="happy", blush=0.8)
    yield Pose(bob=-4, legs=((14, 9), (-14, 4), (12, 9), (-12, 4)), tail=(-8, -8), tilt=2)


def frames_fall():
    for i in range(2):
        w = 1 if i == 0 else -1
        yield Pose(
            bob=-4,
            legs=((10, 2 + w), (-10, 2 - w), (8, 2 - w), (-8, 2 + w)),
            tail=(4 * w, -18),
            eyes="wide",
            mouth="o",
            ears=0.5,
            tilt=-4,
        )


def frames_drag():
    for i in range(4):
        sw = math.sin(i / 4 * 2 * math.pi)
        yield Pose(
            bob=-10,
            leg_len=1.22,
            legs=((3 * sw, 0), (-3 * sw, 0), (2 * sw, 0), (-2 * sw, 0)),
            tail=(-22 + 4 * sw, 58 + 6 * sw),
            eyes="wide",
            mouth="o",
            ears=0.6,
            blush=0.85,
        )


def frames_react():
    for i, bob in enumerate((0, -6, -10, -7, -3, 0)):
        yield Pose(
            bob=bob,
            body_sy=1.04 if bob < -5 else 1.0,
            tail=(4, -16),
            eyes="happy" if 1 <= i <= 4 else "open",
            blush=0.95,
            ears=0.0,
        )


ANIMS = {
    "idle": (6, True, frames_idle),
    "walk": (10, True, frames_walk),
    "run": (14, True, frames_run),
    "sleep": (4, True, frames_sleep),
    "jump": (10, False, frames_jump),
    "fall": (8, True, frames_fall),
    "drag": (8, True, frames_drag),
    "react": (12, False, frames_react),
}


def generate(assets_dir: Path, skin_id: str = "default_cat") -> Path:
    out = assets_dir / "skins" / skin_id
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "id": skin_id,
        "name": "Mèo xám",
        "frame_size": [FRAME, FRAME],
        "foot_anchor": list(FOOT),
        "facing": "right",
        "generated_by": "scripts/generate_assets.py (asset dự phòng vẽ bằng Pillow)",
        "animations": {},
    }
    for name, (fps, loop, gen) in ANIMS.items():
        folder = out / name
        folder.mkdir(exist_ok=True)
        for old in folder.glob("*.png"):
            old.unlink()
        for i, item in enumerate(gen()):
            if name == "sleep":
                frame = finalize(draw_sleeping(item))
            else:
                frame = finalize(draw_standing(item), item.tilt)
            frame.save(folder / f"{i:03d}.png", optimize=True)
        manifest["animations"][name] = {"fps": fps, "loop": loop}
        print(f"  {name}: xong")
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    make_icon(out / "idle" / "000.png", assets_dir / "icon.ico")
    return out


def make_icon(src: Path, dst: Path) -> None:
    img = Image.open(src).convert("RGBA")
    bb = img.getchannel("A").getbbox()
    if bb:
        img = img.crop(bb)
    side = max(img.size) + 8
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
    square = square.resize((256, 256), Image.LANCZOS)
    square.save(dst, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "assets"
    print(f"Đang tạo sprite vào {root} …")
    generate(root)
    print("Hoàn tất.")
