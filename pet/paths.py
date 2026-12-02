"""Đường dẫn tài nguyên (chỉ đọc) và dữ liệu người dùng (ghi được)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_NAME, LEGACY_APP_NAME


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """Thư mục gốc chứa `assets/`, hoạt động cả khi chạy source lẫn bản PyInstaller."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def bundled_skins_dir() -> Path:
    return resource_dir() / "assets" / "skins"


def _local_appdata() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) if base else Path.home() / "AppData" / "Local"


def user_data_dir() -> Path:
    return _local_appdata() / APP_NAME


def legacy_user_data_dir() -> Path:
    return _local_appdata() / LEGACY_APP_NAME


def user_skins_dir() -> Path:
    return user_data_dir() / "skins"


def user_quotes_dir() -> Path:
    return user_data_dir() / "quotes"


def settings_path() -> Path:
    return user_data_dir() / "settings.json"


def log_dir() -> Path:
    return user_data_dir() / "logs"
