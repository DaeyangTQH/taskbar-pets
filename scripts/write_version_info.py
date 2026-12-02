"""Ghi file version info cho PyInstaller (`--version-file`) từ `pet.__version__`.

SignPath yêu cầu exe có ProductName là tên dự án và ProductVersion đúng phiên bản.
Chạy: python scripts/write_version_info.py <đường dẫn file ra>
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRODUCT_NAME = "Taskbar Pets"
EXE_NAME = "TaskbarPets.exe"


def read_version() -> str:
    text = (ROOT / "pet" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__ = "(\d+)\.(\d+)\.(\d+)"$', text, re.M)
    if not match:
        raise SystemExit("__version__ phải có dạng X.Y.Z")
    return ".".join(match.groups())


def render(version: str) -> str:
    parts = tuple(int(p) for p in version.split(".")) + (0,)
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={parts}, prodvers={parts}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('ProductName', '{PRODUCT_NAME}'),
        StringStruct('FileDescription', '{PRODUCT_NAME}'),
        StringStruct('ProductVersion', '{version}'),
        StringStruct('FileVersion', '{version}'),
        StringStruct('InternalName', '{EXE_NAME.removesuffix(".exe")}'),
        StringStruct('OriginalFilename', '{EXE_NAME}'),
        StringStruct('LegalCopyright', 'MIT License'),
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "version_info.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(read_version()), encoding="utf-8")
    print(f"Version info: {out}")


if __name__ == "__main__":
    main()
