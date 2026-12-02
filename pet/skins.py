"""Đọc, kiểm tra và nhập skin. Skin chỉ gồm `manifest.json` và PNG, không chạy code."""

from __future__ import annotations

import json
import logging
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtGui import QImage

from .animation import AnimationSpec
from .i18n import localized, tr
from .quotes import MAX_QUOTES_BYTES, QUOTES_FILE

log = logging.getLogger(__name__)

ANIMATIONS = ("idle", "walk", "run", "sleep", "jump", "fall", "drag", "react")
# Animation tuỳ chọn, thỉnh thoảng phát thay cho idle nếu skin có.
FIDGETS = ("work", "review", "look")
REQUIRED = ("idle",)
# Animation thay thế khi skin thiếu animation phụ.
FALLBACKS: dict[str, tuple[str, ...]] = {
    "walk": ("idle",),
    "run": ("walk", "idle"),
    "sleep": ("idle",),
    "jump": ("fall", "idle"),
    "fall": ("jump", "idle"),
    "drag": ("fall", "idle"),
    "react": ("idle",),
}
MAX_FRAMES = 64
MAX_FRAME_SIZE = 1024
SKIN_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


class SkinError(Exception):
    pass


@dataclass
class Animation:
    spec: AnimationSpec
    frames: list[QImage]
    anchor: tuple[float, float]


@dataclass
class Skin:
    id: str
    name: str
    path: Path
    frame_size: tuple[int, int]
    foot_anchor: tuple[float, float]
    facing: str = "right"
    pixel_art: bool = False  # phóng to kiểu nearest-neighbor để giữ nét pixel
    mirror: bool = True  # lật ảnh khi đi ngược hướng `facing` (nếu không có animation theo hướng)
    source: str = "manifest"  # "manifest" | "codex"
    animations: dict[str, Animation] = field(default_factory=dict)
    # Hộp bao phần có nội dung (alpha > 0) của mọi frame, toạ độ ảnh gốc.
    content_box: tuple[int, int, int, int] = (0, 0, 0, 0)

    def get(self, name: str) -> Animation:
        if name in self.animations:
            return self.animations[name]
        for alt in FALLBACKS.get(name, ()):
            if alt in self.animations:
                return self.animations[alt]
        return self.animations["idle"]

    def resolve(self, name: str, facing: int) -> tuple[str, Animation, bool]:
        """Animation dùng cho state + hướng: (khoá cache, animation, có lật ảnh không).

        Ưu tiên animation riêng theo hướng (ví dụ `walk_left`), nếu không có thì
        dùng animation gốc và lật khi cần.
        """
        side = "right" if facing > 0 else "left"
        key = f"{name}_{side}"
        if key in self.animations:
            return key, self.animations[key], False
        return name, self.get(name), self.mirror and side != self.facing

    @property
    def specs(self) -> dict[str, AnimationSpec]:
        return {name: self.get(name).spec for name in (*ANIMATIONS, *self.fidgets)}

    @property
    def fidgets(self) -> tuple[str, ...]:
        return tuple(name for name in FIDGETS if name in self.animations)


def natural_key(path: Path) -> list[Any]:
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", path.stem)]


def _pair(value: Any, name: str) -> tuple[float, float]:
    if (
        isinstance(value, (list, tuple))
        and len(value) == 2
        and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
    ):
        return float(value[0]), float(value[1])
    raise SkinError(tr("err.pair", name=name))


def parse_manifest(data: Any) -> dict[str, Any]:
    """Validate nội dung manifest (không đụng tới file ảnh)."""
    if not isinstance(data, dict):
        raise SkinError(tr("err.manifest_object"))
    skin_id = data.get("id")
    if not isinstance(skin_id, str) or not SKIN_ID_RE.match(skin_id):
        raise SkinError(tr("err.manifest_id"))
    name = localized(data.get("name"), skin_id)
    fw, fh = _pair(data.get("frame_size"), "frame_size")
    if not (1 <= fw <= MAX_FRAME_SIZE and 1 <= fh <= MAX_FRAME_SIZE):
        raise SkinError(tr("err.frame_size"))
    anchor = _pair(data.get("foot_anchor", [fw / 2, fh]), "foot_anchor")
    anims_raw = data.get("animations")
    if not isinstance(anims_raw, dict):
        raise SkinError(tr("err.animations_object"))
    anims: dict[str, dict[str, Any]] = {}
    for anim_name, cfg in anims_raw.items():
        if anim_name not in ANIMATIONS and anim_name not in FIDGETS:
            log.info("Bỏ qua animation lạ '%s'", anim_name)
            continue
        if not isinstance(cfg, dict):
            raise SkinError(tr("err.animation_config", anim=anim_name))
        fps = cfg.get("fps", 8)
        if not isinstance(fps, (int, float)) or isinstance(fps, bool) or not (0.5 <= fps <= 60):
            raise SkinError(tr("err.fps_range", anim=anim_name))
        loop = cfg.get("loop", True)
        anims[anim_name] = {
            "fps": float(fps),
            "loop": bool(loop),
            "anchor": _pair(cfg["anchor"], f"{anim_name}.anchor") if "anchor" in cfg else anchor,
        }
    facing = data.get("facing", "right")
    if facing not in ("left", "right"):
        raise SkinError(tr("err.facing"))
    return {
        "id": skin_id,
        "name": name,
        "facing": facing,
        "pixel_art": data.get("pixel_art") is True,
        "frame_size": (int(fw), int(fh)),
        "foot_anchor": anchor,
        "animations": anims,
    }


def _content_box(image: QImage) -> tuple[int, int, int, int] | None:
    """Hộp bao các pixel có alpha > 0."""
    alpha = image.convertToFormat(QImage.Format.Format_Alpha8)
    w, h, bpl = alpha.width(), alpha.height(), alpha.bytesPerLine()
    data = bytes(alpha.constBits())
    left, top, right, bottom = w, h, -1, -1
    for y in range(h):
        row = data[y * bpl : y * bpl + w]
        stripped = row.lstrip(b"\x00")
        if not stripped:
            continue
        left = min(left, w - len(stripped))
        right = max(right, len(row.rstrip(b"\x00")))
        top = min(top, y)
        bottom = y + 1
    if right < 0:
        return None
    return left, top, right, bottom


def load_skin(path: Path) -> Skin:
    manifest_path = path / "manifest.json"
    if not manifest_path.is_file() and (path / "pet.json").is_file():
        from .codex import load_codex_pet

        return load_codex_pet(path)
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SkinError(tr("err.manifest_missing", path=path)) from exc
    except (OSError, ValueError) as exc:
        raise SkinError(tr("err.manifest_broken", error=exc)) from exc
    meta = parse_manifest(data)
    fw, fh = meta["frame_size"]

    skin = Skin(
        id=meta["id"],
        name=meta["name"],
        path=path,
        frame_size=(fw, fh),
        foot_anchor=meta["foot_anchor"],
        facing=meta["facing"],
        pixel_art=meta["pixel_art"],
    )
    boxes: list[tuple[int, int, int, int]] = []
    for anim_name, cfg in meta["animations"].items():
        folder = path / anim_name
        files = sorted(folder.glob("*.png"), key=natural_key) if folder.is_dir() else []
        if not files:
            log.warning("Skin '%s' thiếu frame cho '%s'", skin.id, anim_name)
            continue
        if len(files) > MAX_FRAMES:
            raise SkinError(tr("err.too_many_frames", anim=anim_name, max=MAX_FRAMES))
        frames: list[QImage] = []
        for f in files:
            img = QImage(str(f))
            if img.isNull():
                raise SkinError(tr("err.png_unreadable", file=f.name, anim=anim_name))
            if (img.width(), img.height()) != (fw, fh):
                raise SkinError(
                    tr("err.frame_size_mismatch", anim=anim_name, file=f.name, w=img.width(), h=img.height(), fw=fw, fh=fh)
                )
            img = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
            frames.append(img)
            box = _content_box(img)
            if box:
                boxes.append(box)
        skin.animations[anim_name] = Animation(
            spec=AnimationSpec(frame_count=len(frames), fps=cfg["fps"], loop=cfg["loop"]),
            frames=frames,
            anchor=cfg["anchor"],
        )
    for req in REQUIRED:
        if req not in skin.animations:
            raise SkinError(tr("err.required_animation", skin=skin.id, anim=req))
    missing = [a for a in ANIMATIONS if a not in skin.animations]
    if missing:
        log.warning("Skin '%s' thiếu %s, sẽ dùng animation thay thế", skin.id, ", ".join(missing))
    if boxes:
        skin.content_box = (
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        )
    else:
        skin.content_box = (0, 0, fw, fh)
    return skin


def discover_skins(*roots: Path) -> dict[str, Path]:
    """Tìm thư mục skin theo id. Root sau ghi đè root trước nếu trùng id."""
    from .codex import codex_pet_id, is_codex_pet

    found: dict[str, Path] = {}
    for root in roots:
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if child.name.startswith("."):
                continue
            if is_codex_pet(child):
                if skin_id := codex_pet_id(child):
                    found[skin_id] = child
                continue
            manifest = child / "manifest.json"
            if not manifest.is_file():
                continue
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                skin_id = parse_manifest(data)["id"]
            except (OSError, ValueError, SkinError) as exc:
                log.warning("Bỏ qua skin %s: %s", child, exc)
                continue
            found[skin_id] = child
    return found


def skin_display_name(path: Path) -> str | None:
    """Tên hiển thị của skin (manifest.json hoặc pet.json Codex), không tải ảnh."""
    from .codex import codex_display_name, is_codex_pet

    if is_codex_pet(path):
        return codex_display_name(path)
    try:
        name = json.loads((path / "manifest.json").read_text(encoding="utf-8")).get("name")
    except (OSError, ValueError, AttributeError):
        return None
    return localized(name)


def copy_quotes(source: Path, target: Path) -> None:
    """Chép quotes.json đi kèm skin (nếu có và không quá lớn)."""
    src = source / QUOTES_FILE
    if src.is_file() and src.stat().st_size <= MAX_QUOTES_BYTES:
        shutil.copy2(src, target / QUOTES_FILE)


def import_skin(source: Path, user_root: Path, reserved_ids: set[str] = frozenset()) -> Skin:
    """Kiểm tra skin ở `source` rồi chép manifest + PNG vào `user_root/<id>`.

    Nếu id trùng skin có sẵn trong app, thêm hậu tố để không che skin gốc.
    """
    skin = load_skin(source)
    skin_id = skin.id
    if skin_id in reserved_ids:
        n = 2
        while f"{skin_id}_{n}" in reserved_ids or (user_root / f"{skin_id}_{n}").exists():
            n += 1
        skin_id = f"{skin_id}_{n}"

    target = user_root / skin_id
    staging = user_root / f".import-{skin_id}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
        manifest["id"] = skin_id
        (staging / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        for anim_name in skin.animations:
            (staging / anim_name).mkdir()
            for f in (source / anim_name).glob("*.png"):
                shutil.copy2(f, staging / anim_name / f.name)
        copy_quotes(source, staging)
        if target.exists():
            shutil.rmtree(target)
        staging.rename(target)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return load_skin(target)
