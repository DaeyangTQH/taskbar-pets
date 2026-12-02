"""Chuyển dữ liệu của bản cũ (tên DesktopPet) sang thư mục mới, chạy một lần lúc khởi động."""

from __future__ import annotations

import shutil
from pathlib import Path

# Không chép: file khoá của tiến trình cũ (có thể đang chạy) và log cũ.
SKIP = shutil.ignore_patterns("instance.lock", "logs")


def migrate_user_data(new: Path, old: Path) -> str | None:
    """Trả về mô tả việc đã làm ("moved" / "copied") hoặc None nếu không cần chuyển.

    Thử đổi tên thư mục trước; nếu bản cũ đang chạy và giữ file thì chép sang và để
    nguyên thư mục cũ. Raise OSError nếu chép cũng thất bại (thư mục mới dở dang bị xoá).
    """
    if new.exists() or not old.is_dir():
        return None
    try:
        old.rename(new)
        return "moved"
    except OSError:
        pass
    try:
        shutil.copytree(old, new, ignore=SKIP)
    except OSError:
        shutil.rmtree(new, ignore_errors=True)
        raise
    return "copied"
