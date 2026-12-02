"""Đọc pet định dạng Codex (`pet.json` + spritesheet atlas) và nhập từ file .zip.

Atlas Codex: 8 cột, ô 192x208. v1 có 9 hàng (1536x1872), v2 thêm 2 hàng hướng nhìn
(1536x2288). Hàng 0–10: idle, running-right, running-left, waving, jumping, failed,
waiting, running (đang làm việc), review, look-right, look-left. Frame xếp từ trái
sang, ô không dùng thì trong suốt.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from PySide6.QtGui import QImage

from . import paths
from .animation import AnimationSpec
from .i18n import tr
from .quotes import MAX_QUOTES_BYTES, QUOTES_FILE
from .skins import Animation, Skin, SkinError, _content_box, copy_quotes

log = logging.getLogger(__name__)

CELL_W, CELL_H = 192, 208
COLUMNS = 8
ATLAS_SIZES = {(1536, 1872): 1, (1536, 2288): 2}
ID_PREFIX = "codex-"
PET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")
IMAGE_SUFFIXES = (".webp", ".png")
MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_ZIP_ENTRIES = 32
MAX_ZIP_TOTAL = 40 * 1024 * 1024

ROWS = {
    "idle": 0,
    "running-right": 1,
    "running-left": 2,
    "waving": 3,
    "jumping": 4,
    "failed": 5,
    "waiting": 6,
    "running": 7,
    "review": 8,
    "look-right": 9,
    "look-left": 10,
}
# Thời lượng chuẩn (ms) theo hợp đồng Codex; frame dư dùng giá trị cuối.
# Hai hàng look-* của v2 không có số liệu chuẩn nên dùng nhịp chậm để quay đầu tự nhiên.
TIMINGS_MS = {
    "idle": (280, 110, 110, 140, 140, 320),
    "running-right": (120,) * 7 + (220,),
    "running-left": (120,) * 7 + (220,),
    "waving": (140, 140, 140, 280),
    "jumping": (140, 140, 140, 140, 280),
    "failed": (140,) * 7 + (240,),
    "waiting": (150,) * 5 + (260,),
    "running": (120,) * 5 + (220,),
    "review": (150,) * 5 + (280,),
    "look-right": (180,) * 7 + (600,),
    "look-left": (180,) * 7 + (600,),
}
RUN_SPEEDUP = 0.65
CROP_PAD = 4


def codex_home_pets_dir() -> Path:
    """Thư mục pet của ứng dụng Codex (tôn trọng biến CODEX_HOME nếu có)."""
    home = os.environ.get("CODEX_HOME")
    return (Path(home) if home else Path.home() / ".codex") / "pets"


def imported_pets_dir() -> Path:
    """Nơi app lưu pet Codex người dùng nhập từ .zip."""
    return paths.user_data_dir() / "codex-pets"


def is_codex_pet(path: Path) -> bool:
    return (path / "pet.json").is_file() and not (path / "manifest.json").is_file()


def parse_pet_json(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise SkinError(tr("err.petjson_object"))
    pet_id = data.get("id")
    if not isinstance(pet_id, str) or not PET_ID_RE.match(pet_id):
        raise SkinError(tr("err.petjson_id"))
    name = data.get("displayName")
    if not isinstance(name, str) or not name.strip():
        name = pet_id
    sheet = data.get("spritesheetPath", "spritesheet.webp")
    if not isinstance(sheet, str) or not _safe_relative(sheet):
        raise SkinError(tr("err.sheet_path"))
    if not sheet.lower().endswith(IMAGE_SUFFIXES):
        raise SkinError(tr("err.sheet_type"))
    version = data.get("spriteVersionNumber")
    if version not in (None, 1, 2):
        raise SkinError(tr("err.sprite_version", version=repr(version)))
    return {"id": pet_id, "name": name.strip()[:80], "sheet": sheet, "version": version}


def _safe_relative(name: str) -> bool:
    p = PurePosixPath(name.replace("\\", "/"))
    return bool(name) and not p.is_absolute() and ".." not in p.parts and len(p.parts) == 1 and ":" not in name


def _timings(row: str, count: int, scale: float = 1.0) -> tuple[float, ...]:
    base = TIMINGS_MS[row]
    return tuple((base[i] if i < len(base) else base[-1]) * scale / 1000.0 for i in range(count))


def _row_frames(atlas: QImage, row: int) -> list[QImage]:
    """Các ô có nội dung của một hàng, từ trái sang, dừng ở ô trống đầu tiên."""
    frames = []
    for col in range(COLUMNS):
        cell = atlas.copy(col * CELL_W, row * CELL_H, CELL_W, CELL_H)
        if _content_box(cell) is None:
            break
        frames.append(cell)
    return frames


def _visible_bottom(frames: list[QImage]) -> int:
    """Đáy phần nhìn rõ (alpha >= 128) lớn nhất trong các frame."""
    bottom = 0
    for img in frames:
        alpha = img.convertToFormat(QImage.Format.Format_Alpha8)
        w, h, bpl = alpha.width(), alpha.height(), alpha.bytesPerLine()
        data = bytes(alpha.constBits())
        for y in range(h - 1, -1, -1):
            row = data[y * bpl : y * bpl + w]
            if max(row) >= 128:
                bottom = max(bottom, y + 1)
                break
    return bottom


def load_codex_pet(path: Path) -> Skin:
    try:
        data = json.loads((path / "pet.json").read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SkinError(tr("err.petjson_missing", path=path)) from exc
    except (OSError, ValueError) as exc:
        raise SkinError(tr("err.petjson_broken", error=exc)) from exc
    meta = parse_pet_json(data)

    sheet_path = path / meta["sheet"]
    if not sheet_path.is_file():
        raise SkinError(tr("err.image_missing", file=meta["sheet"]))
    if sheet_path.stat().st_size > MAX_IMAGE_BYTES:
        raise SkinError(tr("err.image_too_large"))
    atlas = QImage(str(sheet_path))
    if atlas.isNull():
        raise SkinError(tr("err.image_unreadable", file=meta["sheet"]))
    size = (atlas.width(), atlas.height())
    if size not in ATLAS_SIZES:
        raise SkinError(tr("err.atlas_size", w=size[0], h=size[1]))
    atlas = atlas.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)

    row_count = atlas.height() // CELL_H
    rows = {name: _row_frames(atlas, idx) if idx < row_count else [] for name, idx in ROWS.items()}
    if not rows["idle"]:
        raise SkinError(tr("err.idle_empty"))

    # Crop chung theo hộp bao của mọi frame để pet không bị nhỏ vì khoảng trống trong ô.
    boxes = [b for frames in rows.values() for f in frames if (b := _content_box(f))]
    left = max(0, min(b[0] for b in boxes) - CROP_PAD)
    top = max(0, min(b[1] for b in boxes) - CROP_PAD)
    right = min(CELL_W, max(b[2] for b in boxes) + CROP_PAD)
    bottom = min(CELL_H, max(b[3] for b in boxes) + CROP_PAD)
    fw, fh = right - left, bottom - top
    center_x = CELL_W / 2 - left

    # Walk/run và jump/fall dùng chung frame của một hàng; giữ một bản crop duy nhất cho mỗi hàng.
    cropped_rows = {name: [f.copy(left, top, fw, fh) for f in frames] for name, frames in rows.items()}
    bottoms = {name: _visible_bottom(frames) for name, frames in rows.items() if frames}
    rows.clear()

    def make(row: str, loop: bool, last: int | None = None, speed: float = 1.0) -> Animation:
        cropped = cropped_rows[row][-last:] if last else cropped_rows[row]
        anchor_y = bottoms[row] - top
        durations = _timings(row, len(cropped), speed)
        spec = AnimationSpec(frame_count=len(cropped), fps=len(cropped) / max(sum(durations), 1e-3), loop=loop, durations=durations)
        return Animation(spec=spec, frames=cropped, anchor=(center_x, float(anchor_y)))

    rows = cropped_rows
    anims: dict[str, Animation] = {"idle": make("idle", True)}
    if rows["running-right"]:
        anims["walk"] = make("running-right", True)
        anims["walk_right"] = anims["walk"]
        anims["run"] = make("running-right", True, speed=RUN_SPEEDUP)
        anims["run_right"] = anims["run"]
    if rows["running-left"]:
        anims["walk_left"] = make("running-left", True)
        anims["run_left"] = make("running-left", True, speed=RUN_SPEEDUP)
        anims.setdefault("walk", anims["walk_left"])
        anims.setdefault("run", anims["run_left"])
    if rows["waving"]:
        anims["react"] = make("waving", False)
    if rows["jumping"]:
        anims["jump"] = make("jumping", False)
        anims["fall"] = make("jumping", True, last=2)
    if rows["failed"]:
        anims["drag"] = make("failed", True)
    if rows["waiting"]:
        anims["sleep"] = make("waiting", True)
    if rows["running"]:
        anims["work"] = make("running", True)
    if rows["review"]:
        anims["review"] = make("review", True)
    if rows["look-right"] and rows["look-left"]:
        anims["look_right"] = make("look-right", False)
        anims["look_left"] = make("look-left", False)
        anims["look"] = anims["look_right"]

    all_boxes = [b for a in anims.values() for f in a.frames if (b := _content_box(f))]
    skin = Skin(
        id=ID_PREFIX + meta["id"],
        name=meta["name"],
        path=path,
        frame_size=(fw, fh),
        foot_anchor=anims["idle"].anchor,
        facing="right",
        mirror=False,
        source="codex",
        animations=anims,
    )
    skin.content_box = (
        min(b[0] for b in all_boxes),
        min(b[1] for b in all_boxes),
        max(b[2] for b in all_boxes),
        max(b[3] for b in all_boxes),
    )
    return skin


def codex_pet_id(path: Path) -> str | None:
    """Id skin (`codex-<id>`) của thư mục pet Codex, hoặc None nếu không hợp lệ."""
    try:
        meta = parse_pet_json(json.loads((path / "pet.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, SkinError) as exc:
        log.warning("Bỏ qua pet Codex %s: %s", path, exc)
        return None
    return ID_PREFIX + meta["id"]


def codex_display_name(path: Path) -> str | None:
    try:
        return parse_pet_json(json.loads((path / "pet.json").read_text(encoding="utf-8")))["name"]
    except (OSError, ValueError, SkinError):
        return None


# ------------------------------------------------------------------ import
def _install(staging: Path, target_root: Path) -> Skin:
    skin = load_codex_pet(staging)
    target = target_root / skin.id.removeprefix(ID_PREFIX)
    if target.exists():
        shutil.rmtree(target)
    staging.rename(target)
    return load_codex_pet(target)


def import_codex_folder(source: Path, target_root: Path | None = None) -> Skin:
    """Chép pet.json + spritesheet từ một thư mục pet Codex vào thư mục của app."""
    target_root = target_root or imported_pets_dir()
    meta = parse_pet_json(json.loads((source / "pet.json").read_text(encoding="utf-8")))
    load_codex_pet(source)
    target_root.mkdir(parents=True, exist_ok=True)
    staging = target_root / f".import-{meta['id']}"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir()
    try:
        shutil.copy2(source / "pet.json", staging / "pet.json")
        shutil.copy2(source / meta["sheet"], staging / meta["sheet"])
        copy_quotes(source, staging)
        return _install(staging, target_root)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def import_codex_zip(zip_path: Path, target_root: Path | None = None) -> Skin:
    """Giải nén an toàn một gói `.codex-pet.zip`: chỉ lấy pet.json và file ảnh nó trỏ tới."""
    target_root = target_root or imported_pets_dir()
    try:
        zf = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise SkinError(tr("err.zip_open", error=exc)) from exc
    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_ZIP_ENTRIES:
            raise SkinError(tr("err.zip_too_many"))
        if sum(i.file_size for i in infos) > MAX_ZIP_TOTAL:
            raise SkinError(tr("err.zip_too_large"))
        manifests = [i for i in infos if PurePosixPath(i.filename).name == "pet.json"]
        if len(manifests) != 1:
            raise SkinError(tr("err.zip_one_petjson"))
        manifest_info = manifests[0]
        folder = PurePosixPath(manifest_info.filename).parent
        if len(folder.parts) > 1 or ".." in folder.parts:
            raise SkinError(tr("err.zip_structure"))
        try:
            data = json.loads(zf.read(manifest_info).decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise SkinError(tr("err.petjson_broken", error=exc)) from exc
        meta = parse_pet_json(data)
        sheet_name = str(folder / meta["sheet"]) if folder.parts else meta["sheet"]
        try:
            sheet_info = zf.getinfo(sheet_name)
        except KeyError as exc:
            raise SkinError(tr("err.zip_missing_sheet", file=meta["sheet"])) from exc
        if sheet_info.file_size > MAX_IMAGE_BYTES:
            raise SkinError(tr("err.image_too_large"))

        target_root.mkdir(parents=True, exist_ok=True)
        staging = target_root / f".import-{meta['id']}"
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir()
        try:
            (staging / "pet.json").write_bytes(zf.read(manifest_info))
            (staging / meta["sheet"]).write_bytes(zf.read(sheet_info))
            quotes_name = str(folder / QUOTES_FILE) if folder.parts else QUOTES_FILE
            quotes_info = next((i for i in infos if i.filename == quotes_name), None)
            if quotes_info is not None and quotes_info.file_size <= MAX_QUOTES_BYTES:
                (staging / QUOTES_FILE).write_bytes(zf.read(quotes_info))
            return _install(staging, target_root)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
