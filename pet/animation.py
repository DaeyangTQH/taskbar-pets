"""Phát frame theo thời gian, độc lập với GUI."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AnimationSpec:
    frame_count: int
    fps: float
    loop: bool
    # Thời lượng riêng từng frame (giây). Nếu có thì dùng thay cho fps.
    durations: tuple[float, ...] | None = None


class AnimationPlayer:
    def __init__(self, specs: dict[str, AnimationSpec]) -> None:
        self.specs = specs
        self.name: str | None = None
        self.time = 0.0
        self.frame = 0

    def play(self, name: str, restart: bool = False) -> None:
        if name != self.name or restart:
            self.name = name
            self.time = 0.0
            self.frame = 0

    @property
    def finished(self) -> bool:
        spec = self.specs.get(self.name or "")
        if spec is None or spec.loop:
            return False
        return self.frame >= spec.frame_count - 1

    def update(self, dt: float) -> bool:
        """Tiến thời gian; trả về True nếu chỉ số frame thay đổi."""
        spec = self.specs.get(self.name or "")
        if spec is None or spec.frame_count <= 0:
            return False
        self.time += max(dt, 0.0)
        if spec.durations:
            index = self._index_by_durations(spec)
        else:
            index = int(self.time * spec.fps)
            if spec.loop:
                index %= spec.frame_count
                # Tránh time tăng vô hạn làm mất chính xác float.
                period = spec.frame_count / spec.fps
                if self.time > period * 1000:
                    self.time %= period
            else:
                index = min(index, spec.frame_count - 1)
        changed = index != self.frame
        self.frame = index
        return changed

    def _index_by_durations(self, spec: AnimationSpec) -> int:
        durations = spec.durations[: spec.frame_count]
        total = sum(durations)
        if total <= 0:
            return 0
        if spec.loop:
            self.time %= total
        elif self.time >= total:
            return len(durations) - 1
        elapsed = 0.0
        for i, d in enumerate(durations):
            elapsed += d
            if self.time < elapsed:
                return i
        return len(durations) - 1
