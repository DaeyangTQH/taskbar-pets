"""Đọc/ghi cấu hình người dùng (JSON), có validate và ghi an toàn."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
SIZE_CHOICES = (64, 96, 128, 160)
SPEED_CHOICES = (0.5, 1.0, 1.5, 2.0)
FLOOR_OFFSET_RANGE = (-200, 200)
DEFAULT_SKIN = "pixel_cat_1"
LANGUAGE_CHOICES = ("auto", "en", "vi")
SPEECH_CHOICES = ("off", "rare", "sometimes", "often")


def _nearest(value: float, choices: tuple) -> Any:
    return min(choices, key=lambda c: abs(c - value))


@dataclass
class LastPosition:
    x: float
    screen: str | None = None


@dataclass
class Settings:
    schema_version: int = SCHEMA_VERSION
    skin_id: str = DEFAULT_SKIN
    size_px: int = 96
    speed_multiplier: float = 1.0
    floor_offset_px: int = 0
    autostart: bool = False
    sound_enabled: bool = False
    cross_screens: bool = True
    speech_frequency: str = "sometimes"
    only_my_quotes: bool = False
    announce_music: bool = True
    language: str = "auto"
    last_position: LastPosition | None = field(default=None)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "Settings":
        """Tạo Settings từ dữ liệu bất kỳ; giá trị sai được clamp hoặc về mặc định."""
        s = cls()
        if not isinstance(data, dict):
            return s

        skin = data.get("skin_id")
        if isinstance(skin, str) and skin.strip() and len(skin) <= 64:
            s.skin_id = skin.strip()

        size = data.get("size_px")
        if isinstance(size, (int, float)) and not isinstance(size, bool) and size == size:
            s.size_px = _nearest(float(size), SIZE_CHOICES)

        speed = data.get("speed_multiplier")
        if isinstance(speed, (int, float)) and not isinstance(speed, bool) and speed == speed:
            s.speed_multiplier = _nearest(float(speed), SPEED_CHOICES)

        offset = data.get("floor_offset_px")
        if isinstance(offset, (int, float)) and not isinstance(offset, bool) and offset == offset:
            lo, hi = FLOOR_OFFSET_RANGE
            s.floor_offset_px = int(min(max(offset, lo), hi))

        for key in ("autostart", "sound_enabled", "cross_screens", "only_my_quotes", "announce_music"):
            val = data.get(key)
            if isinstance(val, bool):
                setattr(s, key, val)

        lang = data.get("language")
        if lang in LANGUAGE_CHOICES:
            s.language = lang

        speech = data.get("speech_frequency")
        if speech in SPEECH_CHOICES:
            s.speech_frequency = speech

        pos = data.get("last_position")
        if isinstance(pos, dict):
            x = pos.get("x")
            screen = pos.get("screen")
            if isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e6 and x == x:
                s.last_position = LastPosition(
                    x=float(x), screen=screen if isinstance(screen, str) else None
                )
        return s


def load_settings(path: Path) -> Settings:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Settings()
    except OSError as exc:
        log.warning("Không đọc được cấu hình %s: %s", path, exc)
        return Settings()
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError) as exc:
        log.warning("Cấu hình hỏng (%s), dùng mặc định: %s", path, exc)
        return Settings()
    return Settings.from_dict(data)


def save_settings(settings: Settings, path: Path) -> bool:
    """Ghi qua file tạm rồi `os.replace`. Trả về False nếu lỗi (không raise)."""
    tmp_name = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".settings-", suffix=".tmp", dir=path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(settings.to_dict(), fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
        return True
    except OSError as exc:
        log.error("Không ghi được cấu hình %s: %s", path, exc)
        if tmp_name:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        return False
