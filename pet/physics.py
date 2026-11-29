"""Vật lý 1 chiều ngang + trọng lực, và tính vùng di chuyển hợp lệ trên màn hình.

Mọi toạ độ là logical pixel của Qt. Vị trí pet là *điểm chân* (foot point).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rect:
    """Hình chữ nhật kiểu Qt nhưng `right`/`bottom` là cạnh *ngoài* (exclusive)."""

    left: float
    top: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.left + self.width

    @property
    def bottom(self) -> float:
        return self.top + self.height

    def contains(self, x: float, y: float) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


@dataclass(frozen=True)
class Bounds:
    """Giới hạn cho điểm chân: x trong [left, right], y trong [top, floor]."""

    left: float
    right: float
    floor: float
    top: float

    def clamp_x(self, x: float) -> float:
        return min(max(x, self.left), self.right)

    def clamp_y(self, y: float) -> float:
        return min(max(y, self.top), self.floor)


@dataclass(frozen=True)
class SpriteExtent:
    """Phần nhìn thấy của sprite so với điểm chân, đã scale (logical px).

    `half_width` là khoảng cách ngang lớn nhất từ chân tới mép hình (lấy đối xứng
    để không phụ thuộc hướng mặt). `height` là khoảng từ chân lên đỉnh hình.
    """

    half_width: float
    height: float


def compute_bounds(work_area: Rect, extent: SpriteExtent, floor_offset: float = 0.0) -> Bounds:
    left = work_area.left + extent.half_width
    right = work_area.right - extent.half_width
    if right < left:
        left = right = (work_area.left + work_area.right) / 2.0
    floor = work_area.bottom + floor_offset
    top = min(work_area.top + extent.height, floor)
    return Bounds(left=left, right=right, floor=floor, top=top)


def restore_x(saved_x: float | None, work_area: Rect, bounds: Bounds) -> float | None:
    """Vị trí ngang đã lưu nếu còn nằm trong màn hình, ngược lại None."""
    if saved_x is None or not (work_area.left <= saved_x < work_area.right):
        return None
    return bounds.clamp_x(saved_x)


@dataclass
class Body:
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0


@dataclass(frozen=True)
class StepResult:
    hit_wall: int = 0  # -1 chạm trái, +1 chạm phải, 0 không chạm
    landed: bool = False


GROUND_EPSILON = 0.5


def is_on_ground(body: Body, bounds: Bounds) -> bool:
    return body.y >= bounds.floor - GROUND_EPSILON


def step(body: Body, dt: float, bounds: Bounds, gravity: float, airborne: bool) -> StepResult:
    """Tích phân Euler một bước. Chỉ áp trọng lực khi `airborne`."""
    hit_wall = 0
    body.x += body.vx * dt
    if body.x <= bounds.left and body.vx <= 0:
        body.x = bounds.left
        hit_wall = -1 if body.vx < 0 else 0
    elif body.x >= bounds.right and body.vx >= 0:
        body.x = bounds.right
        hit_wall = 1 if body.vx > 0 else 0
    body.x = bounds.clamp_x(body.x)

    landed = False
    if airborne:
        body.vy += gravity * dt
        body.y += body.vy * dt
        # Chỉ chạm đất khi đang đi xuống: vận tốc âm lúc vừa nhảy không bị reset.
        if body.y >= bounds.floor and body.vy >= 0:
            body.y = bounds.floor
            body.vy = 0.0
            landed = True
    return StepResult(hit_wall=hit_wall, landed=landed)
