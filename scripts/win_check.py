"""Kiểm tra native trên Windows khi pet đang chạy (công cụ dev, chạy ở tiến trình khác).

In ra style cửa sổ, vị trí so với taskbar, hit-test ở vùng trong suốt / thân mèo,
cửa sổ đang có focus, và chụp ảnh vùng quanh pet vào build/.

Chạy:  python scripts/win_check.py
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32")
kernel32 = ctypes.WinDLL("kernel32")

user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2: toạ độ physical

GWL_EXSTYLE = -20
FLAGS = {
    "WS_EX_TOPMOST": 0x8,
    "WS_EX_TOOLWINDOW": 0x80,
    "WS_EX_APPWINDOW": 0x40000,
    "WS_EX_LAYERED": 0x80000,
    "WS_EX_TRANSPARENT": 0x20,
    "WS_EX_NOACTIVATE": 0x08000000,
}
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND


def title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


def class_name(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def pid_of(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def rect_of(hwnd) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def find_pet() -> int | None:
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if title(hwnd) == "Taskbar Pets" and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else None


def describe(hwnd) -> str:
    if not hwnd:
        return "None"
    top = user32.GetAncestor(hwnd, 2) or hwnd
    return f"hwnd={top} pid={pid_of(top)} class={class_name(top)!r} title={title(top)!r}"


class APPBARDATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uCallbackMessage", wintypes.UINT),
        ("uEdge", wintypes.UINT),
        ("rc", wintypes.RECT),
        ("lParam", wintypes.LPARAM),
    ]


def taskbar_rect():
    abd = APPBARDATA(cbSize=ctypes.sizeof(APPBARDATA))
    if shell32.SHAppBarMessage(5, ctypes.byref(abd)):  # ABM_GETTASKBARPOS
        r = abd.rc
        return (r.left, r.top, r.right, r.bottom), abd.uEdge
    return None, None


def main() -> int:
    hwnd = find_pet()
    if not hwnd:
        print("Không tìm thấy cửa sổ pet (pet có đang chạy không?)")
        return 1
    ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    print("Pet:", describe(hwnd))
    print("ExStyle:", ", ".join(n for n, v in FLAGS.items() if ex & v) or "(none)")
    l, t, r, b = rect_of(hwnd)
    print(f"Rect (physical): {l},{t} -> {r},{b}  size {r - l}x{b - t}")
    tb, edge = taskbar_rect()
    print("Taskbar rect:", tb, "edge:", edge)
    print("Foreground:", describe(user32.GetForegroundWindow()))

    w, h = r - l, b - t
    tests = {
        "góc trên-trái (trong suốt)": (l + 3, t + 3),
        "phía trên đầu (trong suốt)": (l + w // 2, t + int(h * 0.1)),
        "thân mèo": (l + int(w * 0.42), t + int(h * 0.81)),
        "đầu mèo": (l + int(w * 0.62), t + int(h * 0.62)),
    }
    for label, (x, y) in tests.items():
        hit = user32.WindowFromPoint(wintypes.POINT(x, y))
        top = user32.GetAncestor(hit, 2) or hit
        mark = "PET" if top == hwnd else "khác"
        print(f"  Hit {label:28s} ({x},{y}) -> [{mark}] {describe(hit)}")

    try:
        from PIL import ImageGrab

        pad = 40
        img = ImageGrab.grab(bbox=(l - pad * 3, t - pad, r + pad * 3, max(b, tb[3] if tb else b) + 2), all_screens=True)
        out = ROOT / "build" / "win_check.png"
        out.parent.mkdir(exist_ok=True)
        img.save(out)
        print("Ảnh:", out)
    except Exception as exc:  # noqa: BLE001
        print("Không chụp được:", exc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
