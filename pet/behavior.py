"""State machine hành vi của pet, độc lập với GUI."""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from .physics import Body, Bounds, is_on_ground, step


class State(str, Enum):
    IDLE = "idle"
    WALK = "walk"
    RUN = "run"
    SLEEP = "sleep"
    JUMP = "jump"
    FALL = "fall"
    DRAG = "drag"
    REACT = "react"
    FIDGET = "fidget"  # đứng yên làm động tác phụ của skin (làm việc, đọc, nhìn quanh)


AIRBORNE_STATES = frozenset({State.JUMP, State.FALL})
GROUND_STATES = frozenset({State.IDLE, State.WALK, State.RUN, State.SLEEP, State.REACT, State.FIDGET})
STILL_STATES = frozenset({State.IDLE, State.SLEEP, State.REACT, State.DRAG, State.FIDGET})

# Thời lượng (giây) cho các state tự động; chọn ngẫu nhiên khi vào state.
DURATIONS: dict[State, tuple[float, float]] = {
    State.IDLE: (1.0, 3.0),
    State.WALK: (3.0, 8.0),
    State.RUN: (1.0, 3.0),
    State.SLEEP: (8.0, 20.0),
    State.FIDGET: (3.0, 6.0),
}
REACT_DURATION = 0.6

# Trọng số chuyển state, bám theo sơ đồ trong tài liệu yêu cầu.
TRANSITIONS: dict[State, list[tuple[State, float]]] = {
    State.IDLE: [
        (State.WALK, 0.47),
        (State.IDLE, 0.20),
        (State.FIDGET, 0.15),
        (State.SLEEP, 0.15),
        (State.JUMP, 0.03),
    ],
    State.WALK: [(State.IDLE, 0.50), (State.RUN, 0.25), (State.WALK, 0.22), (State.JUMP, 0.03)],
    State.RUN: [(State.WALK, 1.0)],
    State.SLEEP: [(State.IDLE, 1.0)],
    State.FIDGET: [(State.IDLE, 0.6), (State.WALK, 0.4)],
}

MAX_DT = 0.1
# Khoảng nghỉ (giây) giữa hai cú nhảy tự phát; nhảy do click hay sang màn hình khác không bị giới hạn.
JUMP_COOLDOWN = (60.0, 120.0)


@dataclass
class Tuning:
    walk_speed: float = 100.0
    run_speed: float = 180.0
    gravity: float = 900.0
    jump_velocity: float = -260.0
    jump_forward_speed: float = 60.0


class Pet:
    def __init__(
        self,
        bounds: Bounds,
        x: float | None = None,
        rng: random.Random | None = None,
        tuning: Tuning | None = None,
    ) -> None:
        self.bounds = bounds
        self.rng = rng or random.Random()
        self.tuning = tuning or Tuning()
        start_x = (bounds.left + bounds.right) / 2 if x is None else bounds.clamp_x(x)
        self.body = Body(x=start_x, y=bounds.floor)
        self.facing = 1
        self.speed_multiplier = 1.0
        self.paused = False
        self.hold = False  # tạm giữ hành vi tự động (ví dụ khi menu đang mở)
        # Trả về Bounds của màn hình liền kề theo hướng (-1 trái, +1 phải), hoặc None.
        self.neighbor: Callable[[int], Bounds | None] | None = None
        # Được gọi sau khi pet đã chuyển sang màn hình liền kề.
        self.on_cross: Callable[[int], None] | None = None
        # Tên animation phụ skin hỗ trợ; rỗng thì không bao giờ vào FIDGET.
        self.fidgets: tuple[str, ...] = ()
        self.fidget: str | None = None
        self.state_serial = 0
        self.state = State.IDLE
        self.state_time = 0.0
        self.state_duration = self._random_duration(State.IDLE)
        self.jump_cooldown = self.rng.uniform(*JUMP_COOLDOWN) / 2

    # ------------------------------------------------------------------ helpers
    @property
    def on_ground(self) -> bool:
        return is_on_ground(self.body, self.bounds)

    @property
    def airborne(self) -> bool:
        return self.state in AIRBORNE_STATES

    @property
    def animation(self) -> str:
        """Tên animation cần phát cho state hiện tại."""
        if self.state == State.FIDGET and self.fidget:
            return self.fidget
        return self.state.value

    def _random_duration(self, state: State) -> float:
        if state == State.REACT:
            return REACT_DURATION
        lo, hi = DURATIONS.get(state, (1.0, 1.0))
        return self.rng.uniform(lo, hi)

    def _set_state(self, state: State) -> None:
        self.state_serial += 1
        self.state = state
        self.state_time = 0.0
        self.state_duration = self._random_duration(state)
        self.fidget = self.rng.choice(self.fidgets) if state == State.FIDGET and self.fidgets else None
        if state in STILL_STATES:
            self.body.vx = 0.0
        if state in GROUND_STATES:
            self.body.vy = 0.0

    def _ground_speed(self) -> float:
        if self.state == State.WALK:
            return self.tuning.walk_speed * self.speed_multiplier
        if self.state == State.RUN:
            return self.tuning.run_speed * self.speed_multiplier
        return 0.0

    def _choose_next(self) -> None:
        options = TRANSITIONS.get(self.state, [(State.IDLE, 1.0)])
        if not self.fidgets:
            options = [(s, w) for s, w in options if s != State.FIDGET]
        states = [s for s, _ in options]
        weights = [w for _, w in options]
        nxt = self.rng.choices(states, weights=weights, k=1)[0]
        if nxt == State.JUMP:
            if self.jump_cooldown <= 0 and self.jump():
                self.jump_cooldown = self.rng.uniform(*JUMP_COOLDOWN)
                return
            nxt = State.IDLE
        if nxt == State.WALK and self.state in (State.IDLE, State.FIDGET) and self.rng.random() < 0.4:
            self.facing = -self.facing
        self._set_state(nxt)

    # ------------------------------------------------------------------ update
    def update(self, dt: float) -> None:
        if self.paused or self.state == State.DRAG:
            return
        dt = max(0.0, min(dt, MAX_DT))
        self.state_time += dt
        self.jump_cooldown = max(0.0, self.jump_cooldown - dt)

        if self.airborne:
            self._update_airborne(dt)
            return

        if self.hold:
            return

        if self.state in (State.WALK, State.RUN):
            self.body.vx = self.facing * self._ground_speed()
            result = step(self.body, dt, self.bounds, self.tuning.gravity, airborne=False)
            if result.hit_wall:
                # Có màn hình liền kề: nhảy qua khe, chuyển màn ở đỉnh cú nhảy.
                if self._neighbor(result.hit_wall) is not None and self.jump():
                    return
                self.facing = -result.hit_wall
        if not self.on_ground:
            self._set_state(State.FALL)
            return

        if self.state == State.REACT:
            if self.state_time >= self.state_duration:
                self._set_state(State.IDLE)
            return

        if self.state_time >= self.state_duration:
            self._choose_next()

    def _update_airborne(self, dt: float) -> None:
        result = step(self.body, dt, self.bounds, self.tuning.gravity, airborne=True)
        if result.hit_wall:
            neighbor = self._neighbor(result.hit_wall)
            if neighbor is None:
                self.facing = -result.hit_wall
                self.body.vx = -self.body.vx
            elif self.body.vy >= 0:
                self._cross(result.hit_wall, neighbor)
                return
            # Đang bay lên: đứng sát mép chờ tới đỉnh rồi mới chuyển màn.
        if result.landed:
            self._set_state(State.IDLE)
        elif self.state == State.JUMP and self.body.vy >= 0:
            self.state = State.FALL
            self.state_time = 0.0

    def _neighbor(self, direction: int) -> Bounds | None:
        return self.neighbor(direction) if self.neighbor else None

    def _cross(self, direction: int, target: Bounds) -> None:
        """Chuyển sang màn hình liền kề, giữ nguyên độ cao so với mặt sàn."""
        height = max(0.0, self.bounds.floor - self.body.y)
        self.bounds = target
        self.body.x = target.left if direction > 0 else target.right
        self.body.y = target.clamp_y(target.floor - height)
        self.facing = 1 if direction > 0 else -1
        if self.state not in AIRBORNE_STATES:
            self._set_state(State.FALL)
        if self.on_cross:
            self.on_cross(direction)

    # ------------------------------------------------------------- interactions
    def jump(self) -> bool:
        if self.paused or self.state == State.DRAG or not self.on_ground or self.airborne:
            return False
        forward = self.body.vx if self.state in (State.WALK, State.RUN) else self.facing * self.tuning.jump_forward_speed
        self._set_state(State.JUMP)
        self.body.vx = forward
        self.body.vy = self.tuning.jump_velocity * (0.85 + 0.15 * min(self.speed_multiplier, 2.0))
        return True

    def click(self) -> bool:
        """Click nhẹ. Trả về True nếu state đổi sang REACT (để hiện hiệu ứng)."""
        if self.state == State.DRAG or self.airborne or not self.on_ground or self.paused:
            return False
        self._set_state(State.REACT)
        return True

    def toggle_sleep(self) -> None:
        if self.state == State.SLEEP:
            self._set_state(State.REACT)
        elif self.state in GROUND_STATES and self.on_ground and not self.paused:
            self._set_state(State.SLEEP)

    def start_drag(self) -> None:
        self._set_state(State.DRAG)
        self.body.vx = 0.0
        self.body.vy = 0.0

    def drag_to(self, x: float, y: float, bounds: Bounds | None = None) -> None:
        if bounds is not None:
            self.bounds = bounds
        self.body.x = self.bounds.clamp_x(x)
        self.body.y = self.bounds.clamp_y(y)
        self.body.vx = 0.0
        self.body.vy = 0.0

    def end_drag(self) -> None:
        if self.state != State.DRAG:
            return
        if self.on_ground or self.paused:
            self.body.y = self.bounds.floor
            self._set_state(State.IDLE)
        else:
            self._set_state(State.FALL)

    def set_paused(self, paused: bool) -> None:
        if paused == self.paused:
            return
        if paused:
            if self.state == State.DRAG:
                self.end_drag()
            if self.airborne or not self.on_ground or self.state != State.SLEEP:
                self.body.y = self.bounds.floor
                self._set_state(State.IDLE)
        self.paused = paused
        if not paused:
            self.state_time = 0.0

    def set_fidgets(self, fidgets: tuple[str, ...]) -> None:
        """Đổi danh sách animation phụ (khi đổi skin); thoát FIDGET nếu animation đang phát không còn."""
        self.fidgets = tuple(fidgets)
        if self.state == State.FIDGET and self.fidget not in self.fidgets:
            self._set_state(State.IDLE)

    def set_bounds(self, bounds: Bounds) -> None:
        """Áp vùng mới (đổi màn hình, DPI, kích thước). Giữ chân trên mặt đất."""
        was_grounded = self.on_ground and not self.airborne
        self.bounds = bounds
        self.body.x = bounds.clamp_x(self.body.x)
        if self.state == State.DRAG:
            self.body.y = bounds.clamp_y(self.body.y)
            return
        if was_grounded or self.body.y > bounds.floor:
            self.body.y = bounds.floor
            if self.airborne:
                self._set_state(State.IDLE)
        else:
            self.body.y = bounds.clamp_y(self.body.y)
            if not self.airborne:
                self._set_state(State.FALL)


class PressTracker:
    """Phân biệt click và kéo theo ngưỡng khoảng cách (Manhattan, giống Qt)."""

    def __init__(self, threshold: float) -> None:
        self.threshold = threshold
        self.pressed = False
        self.dragging = False
        self.start = (0.0, 0.0)

    def press(self, x: float, y: float) -> None:
        self.pressed = True
        self.dragging = False
        self.start = (x, y)

    def move(self, x: float, y: float) -> bool:
        """Trả về True đúng một lần khi vượt ngưỡng (bắt đầu kéo)."""
        if not self.pressed or self.dragging:
            return False
        if abs(x - self.start[0]) + abs(y - self.start[1]) >= self.threshold:
            self.dragging = True
            return True
        return False

    def release(self) -> str | None:
        """Trả về "click", "drag_end" hoặc None nếu chưa từng nhấn."""
        if not self.pressed:
            return None
        result = "drag_end" if self.dragging else "click"
        self.pressed = False
        self.dragging = False
        return result

    def cancel(self) -> bool:
        """Huỷ khi mất mouse capture. Trả về True nếu đang kéo."""
        was_dragging = self.dragging
        self.pressed = False
        self.dragging = False
        return was_dragging
