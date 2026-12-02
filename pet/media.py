"""Bài nhạc đang phát, đọc từ Windows (Global System Media Transport Controls).

Spotify, trình duyệt (YouTube Music, YouTube...) và các app media khác đều báo bài đang
phát cho Windows; app chỉ đọc API cục bộ này, không kết nối mạng. Không có gói `winrt`
hoặc không phải Windows thì tính năng tự tắt.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from dataclasses import dataclass

log = logging.getLogger(__name__)

POLL_SECONDS = 1.5
# Nhạc phải dừng liền ngần này giây mới tính là tắt (bỏ qua quãng ngắt khi chuyển bài).
STOP_DELAY = 8.0


@dataclass(frozen=True)
class Track:
    title: str
    artist: str = ""
    app: str = ""

    def label(self) -> str:
        # Chỉ tên bài: với YouTube, "artist" là tên kênh.
        return self.title


class MusicTracker:
    """Từ bài đang phát mỗi nhịp, quyết định lúc báo "đang phát" và "đã tắt". Độc lập với GUI."""

    def __init__(self, stop_delay: float = STOP_DELAY) -> None:
        self.stop_delay = stop_delay
        self.reset()

    def reset(self) -> None:
        self.track: Track | None = None
        self.stopped_for = 0.0
        self.stop_reported = False

    def update(self, dt: float, playing: Track | None) -> tuple[str, Track | None] | None:
        """Trả về ("playing", bài) khi bắt đầu nghe / đổi bài, ("stopped", None) khi tắt nhạc."""
        if playing is not None:
            self.stopped_for = 0.0
            if playing != self.track or self.stop_reported:
                self.track = playing
                self.stop_reported = False
                return "playing", playing
            return None
        if self.track is None or self.stop_reported:
            return None
        self.stopped_for += dt
        if self.stopped_for >= self.stop_delay:
            self.stop_reported = True
            return "stopped", None
        return None


class MediaWatcher:
    """Hỏi Windows bài đang phát mỗi `POLL_SECONDS` trong một thread nền; GUI đọc `current`."""

    def __init__(self, interval: float = POLL_SECONDS) -> None:
        self.interval = interval
        self.current: Track | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="media-watcher", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            from winrt.windows.media.control import (
                GlobalSystemMediaTransportControlsSessionManager as Manager,
                GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
            )
        except ImportError as exc:
            log.info("Không đọc được bài đang phát (thiếu winrt): %s", exc)
            return
        try:
            asyncio.run(self._loop(Manager, Status.PLAYING))
        except Exception:  # noqa: BLE001
            log.exception("Theo dõi nhạc dừng vì lỗi")

    async def _loop(self, manager_cls, playing_status) -> None:
        manager = await manager_cls.request_async()
        log.info("Đang theo dõi bài nhạc đang phát")
        failed = False
        while not self._stop.is_set():
            try:
                self.current = await self._read(manager, playing_status)
                failed = False
            except Exception as exc:  # noqa: BLE001
                if not failed:
                    log.warning("Không đọc được bài đang phát: %s", exc)
                    failed = True
                self.current = None
            await asyncio.sleep(self.interval)

    @staticmethod
    async def _read(manager, playing_status) -> Track | None:
        current = manager.get_current_session()
        # Ưu tiên phiên Windows coi là chính, rồi tới các phiên còn lại.
        sessions = ([current] if current is not None else []) + list(manager.get_sessions())
        for session in sessions:
            if session.get_playback_info().playback_status != playing_status:
                continue
            props = await session.try_get_media_properties_async()
            title = (props.title or "").strip()
            if title:
                return Track(title, (props.artist or "").strip(), session.source_app_user_model_id or "")
        return None
