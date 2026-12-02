"""Tích hợp riêng cho Windows: autostart (HKCU Run), cửa sổ không lấy focus, topmost.

Trên hệ điều hành khác các hàm trở thành no-op để code vẫn import được (phục vụ test).
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from . import APP_NAME, LEGACY_APP_NAME
from .i18n import tr
from .paths import is_frozen, resource_dir

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = APP_NAME


class AutostartError(Exception):
    pass


def autostart_command() -> str:
    """Lệnh khởi động, quote đúng đường dẫn có khoảng trắng."""
    if is_frozen():
        return f'"{Path(sys.executable).resolve()}"'
    exe = Path(sys.executable).resolve()
    pythonw = exe.with_name("pythonw.exe")
    if pythonw.exists():
        exe = pythonw
    script = resource_dir() / "main.py"
    return f'"{exe}" "{script}"'


def is_autostart_enabled() -> bool:
    if not IS_WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, RUN_VALUE)
            return bool(value)
    except FileNotFoundError:
        return False
    except OSError as exc:
        log.warning("Không đọc được registry autostart: %s", exc)
        return False


def set_autostart(enabled: bool) -> None:
    """Bật/tắt idempotent, chỉ đụng tới value của app. Raise AutostartError khi lỗi."""
    if not IS_WINDOWS:
        raise AutostartError(tr("err.windows_only"))
    import winreg

    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, autostart_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE)
                except FileNotFoundError:
                    pass
    except OSError as exc:
        raise AutostartError(str(exc)) from exc
    if is_autostart_enabled() != enabled:
        raise AutostartError(tr("err.registry_mismatch"))


def migrate_autostart() -> bool:
    """Bản cũ bật autostart dưới tên cũ: xoá value cũ, tạo value mới trỏ tới bản đang chạy."""
    if not IS_WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            try:
                winreg.QueryValueEx(key, LEGACY_APP_NAME)
            except FileNotFoundError:
                return False
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, autostart_command())
            winreg.DeleteValue(key, LEGACY_APP_NAME)
    except OSError as exc:
        log.warning("Không chuyển được mục autostart cũ: %s", exc)
        return False
    return True


# --------------------------------------------------------------------- window
if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    _user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    _user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    _user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT
    ]

    GWL_EXSTYLE = -20
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_NOACTIVATE = 0x08000000
    WS_EX_APPWINDOW = 0x00040000
    HWND_TOPMOST = wintypes.HWND(-1)
    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOACTIVATE = 0x0010
    SWP_NOOWNERZORDER = 0x0200


def configure_pet_window(win_id: int) -> None:
    """Thêm WS_EX_NOACTIVATE + WS_EX_TOOLWINDOW: không lấy focus, không có nút taskbar."""
    if not IS_WINDOWS or not win_id:
        return
    hwnd = wintypes.HWND(win_id)
    style = _user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    new_style = (style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
    if new_style != style:
        _user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, new_style)


def ensure_topmost(win_id: int) -> None:
    """Đưa pet lên trên taskbar mà không kích hoạt cửa sổ."""
    if not IS_WINDOWS or not win_id:
        return
    _user32.SetWindowPos(
        wintypes.HWND(win_id),
        HWND_TOPMOST,
        0, 0, 0, 0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER,
    )
