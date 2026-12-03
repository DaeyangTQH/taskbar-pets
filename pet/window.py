"""Cửa sổ pet trong suốt: vẽ sprite, xử lý chuột, tray icon."""

from __future__ import annotations

import logging
import math
import random
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPixmap,
    QScreen,
    QTransform,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
    QWidget,
)

from . import APP_DISPLAY_NAME
from . import i18n
from . import platform_windows as plat
from .i18n import tr
from .paths import resource_dir, user_quotes_dir
from .animation import AnimationPlayer
from .behavior import AIRBORNE_STATES, Pet, PressTracker, State
from .bubble import SpeechBubble
from .media import MediaWatcher, MusicTracker
from .physics import Bounds, Rect, SpriteExtent, compute_bounds, restore_x
from .quotes import QUOTES_FILE, Chatter, QuoteLibrary, load_quotes
from .settings import DEFAULT_SKIN, LastPosition, Settings, save_settings
from .codex import import_codex_folder, import_codex_zip, imported_pets_dir, is_codex_pet
from .skins import Skin, SkinError, discover_skins, import_skin, load_skin

log = logging.getLogger(__name__)

FAST_INTERVAL_MS = 16
EFFECT_INTERVAL_MS = 33
SLOW_INTERVAL_MS = 50
SLEEP_INTERVAL_MS = 100
PAUSED_INTERVAL_MS = 250
HOUSEKEEPING_MS = 1000
TOPMOST_EVERY_N = 2
FAST_STATES = frozenset({State.WALK, State.RUN, State.JUMP, State.FALL, State.DRAG})
TALK_STATES = frozenset({State.IDLE, State.FIDGET})
MUSIC_STOPPED_LINES = 3  # số câu "music.stopped.N" trong i18n
EFFECT_SPACE = 0.45  # khoảng trống phía trên sprite cho tim / Zzz, theo tỉ lệ kích thước


@dataclass
class Particle:
    kind: str  # "heart" | "z" | "!"
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    size: float


def _rect_of(screen: QScreen) -> Rect:
    g = screen.availableGeometry()
    return Rect(g.x(), g.y(), g.width(), g.height())


def _native_rect(screen: QScreen) -> Rect:
    """Toạ độ pixel thật. Qt giữ góc trên-trái ở pixel thật và chỉ scale kích thước,
    nên toạ độ logical giữa hai màn khác DPI có thể hở/chồng; so sánh bằng pixel thật."""
    g = screen.geometry()
    r = screen.devicePixelRatio()
    return Rect(g.x(), g.y(), g.width() * r, g.height() * r)


def neighbor_screen(screen: QScreen, direction: int, screens: list[QScreen], tolerance: float = 8) -> QScreen | None:
    """Màn hình nằm sát cạnh trái (-1) hoặc phải (+1) của `screen`."""
    cur = _native_rect(screen)
    best: tuple[float, QScreen] | None = None
    for other in screens:
        if other is screen:
            continue
        o = _native_rect(other)
        if min(cur.bottom, o.bottom) - max(cur.top, o.top) <= 0:
            continue
        gap = o.left - cur.right if direction > 0 else cur.left - o.right
        if abs(gap) <= tolerance and (best is None or abs(gap) < best[0]):
            best = (abs(gap), other)
    return best[1] if best else None


class PetWindow(QWidget):
    def __init__(self, settings: Settings, settings_file: Path, skin_roots: list[Path], user_skins: Path):
        super().__init__(None)
        self.settings = settings
        self.settings_file = settings_file
        self.skin_roots = skin_roots
        self.user_skins = user_skins

        self.setWindowTitle(APP_DISPLAY_NAME)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(False)

        self.skin = self._load_initial_skin()
        self.player = AnimationPlayer(self.skin.specs)
        self._cache: dict[tuple, QPixmap] = {}
        self._fonts: dict[int, QFont] = {}
        self._layout_metrics()

        self.screen_ = self._initial_screen()
        bounds = self._bounds_for(self.screen_)
        saved = settings.last_position.x if settings.last_position else None
        start_x = restore_x(saved, _rect_of(self.screen_), bounds)
        self.pet = Pet(bounds, x=start_x)
        self.pet.speed_multiplier = settings.speed_multiplier
        self.pet.set_fidgets(self.skin.fidgets)
        self.pet.facing = random.choice((-1, 1))
        self.pet.neighbor = self._neighbor_bounds
        self.pet.on_cross = self._on_cross

        self.tracker = PressTracker(QApplication.startDragDistance())
        self.grab_offset = QPointF()
        self.particles: list[Particle] = []
        self._z_timer = 0.0
        self._last_serial = -1
        self._settings_window = None
        self._quitting = False
        self._housekeeping_count = 0
        self.bubble = SpeechBubble()
        self.quotes = QuoteLibrary(
            load_quotes(resource_dir() / "assets" / QUOTES_FILE), user_quotes_dir(), fallback=i18n.FALLBACK
        )
        self.quotes.only_mine = settings.only_my_quotes
        self._load_skin_quotes(self.skin)
        self._quotes_window = None
        self.chatter = Chatter(settings.speech_frequency)
        self.media = MediaWatcher()
        self.music = MusicTracker()

        self.clock = QElapsedTimer()
        self.clock.start()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.housekeeping = QTimer(self)
        self.housekeeping.timeout.connect(self._housekeep)

        app = QGuiApplication.instance()
        app.screenRemoved.connect(self._on_screen_removed)
        app.screenAdded.connect(lambda _s: self._refresh_bounds())
        app.primaryScreenChanged.connect(lambda _s: self._refresh_bounds())

        self._sync_autostart_setting()
        self.tray = self._create_tray()
        self._apply_geometry()

    # ------------------------------------------------------------------ setup
    def start(self) -> None:
        self.show()
        plat.configure_pet_window(int(self.winId()))
        plat.ensure_topmost(int(self.winId()))
        self.timer.start(SLOW_INTERVAL_MS)
        self.housekeeping.start(HOUSEKEEPING_MS)
        self.media.start()
        log.info("Pet started on screen %s", self.screen_.name())

    def available_skins(self) -> dict[str, Path]:
        return discover_skins(*self.skin_roots)

    def _load_initial_skin(self) -> Skin:
        skins = self.available_skins()
        candidates = [self.settings.skin_id, DEFAULT_SKIN, *skins.keys()]
        errors = []
        for skin_id in dict.fromkeys(candidates):
            path = skins.get(skin_id)
            if path is None:
                continue
            try:
                skin = load_skin(path)
                if skin.id != self.settings.skin_id:
                    log.warning("Skin '%s' không dùng được, chuyển sang '%s'", self.settings.skin_id, skin.id)
                    self.settings.skin_id = skin.id
                return skin
            except SkinError as exc:
                errors.append(f"{skin_id}: {exc}")
                log.error("Lỗi skin %s: %s", skin_id, exc)
        raise SkinError(tr("err.no_skin_loaded") + "\n" + "\n".join(errors))

    def _initial_screen(self) -> QScreen:
        pos = self.settings.last_position
        if pos and pos.screen:
            for screen in QGuiApplication.screens():
                if screen.name() == pos.screen:
                    return screen
        return QGuiApplication.primaryScreen()

    # ---------------------------------------------------------------- geometry
    def _layout_metrics(self) -> None:
        fw, fh = self.skin.frame_size
        self.scale = self.settings.size_px / max(fw, fh)
        self.sprite_w = fw * self.scale
        self.sprite_h = fh * self.scale
        self.top_pad = math.ceil(self.settings.size_px * EFFECT_SPACE)
        self.setFixedSize(math.ceil(self.sprite_w), math.ceil(self.sprite_h) + self.top_pad)
        ax, ay = self.skin.foot_anchor
        l, t, r, _b = self.skin.content_box
        self.extent = SpriteExtent(
            half_width=max(ax - l, r - ax) * self.scale,
            height=(ay - t) * self.scale,
        )
        self._cache.clear()

    def _bounds_for(self, screen: QScreen) -> Bounds:
        return compute_bounds(_rect_of(screen), self.extent, self.settings.floor_offset_px)

    def _resolved(self):
        return self.skin.resolve(self.player.name or "idle", self.pet.facing)

    def _flipped(self) -> bool:
        return self._resolved()[2]

    def _anchor_in_widget(self) -> QPointF:
        _key, anim, flipped = self._resolved()
        ax, ay = anim.anchor
        x = ax * self.scale
        if flipped:
            x = self.sprite_w - x
        return QPointF(x, self.top_pad + ay * self.scale)

    def _apply_geometry(self) -> None:
        a = self._anchor_in_widget()
        x = round(self.pet.body.x - a.x())
        y = round(self.pet.body.y - a.y())
        if self.x() != x or self.y() != y:
            self.move(x, y)
        self._place_bubble(x, y)

    def _place_bubble(self, x: int, y: int) -> None:
        if not self.bubble.active:
            return
        head = self._head_point()
        self.bubble.place(x + head.x(), y + head.y(), self.screen_.geometry())

    def _set_screen(self, screen: QScreen) -> None:
        if screen is not self.screen_:
            log.info("Pet chuyển sang màn hình %s", screen.name())
            self.screen_ = screen

    def _refresh_bounds(self) -> None:
        screens = QGuiApplication.screens()
        if self.screen_ not in screens:
            self.screen_ = QGuiApplication.primaryScreen()
        bounds = self._bounds_for(self.screen_)
        if bounds != self.pet.bounds:
            self.pet.set_bounds(bounds)
            self._apply_geometry()

    def _neighbor_bounds(self, direction: int) -> Bounds | None:
        if not self.settings.cross_screens:
            return None
        other = neighbor_screen(self.screen_, direction, QGuiApplication.screens())
        return self._bounds_for(other) if other else None

    def _on_cross(self, direction: int) -> None:
        other = neighbor_screen(self.screen_, direction, QGuiApplication.screens())
        if other:
            self._set_screen(other)

    def _on_screen_removed(self, screen: QScreen) -> None:
        if screen is self.screen_:
            log.info("Màn hình hiện tại bị ngắt, chuyển về màn hình chính")
            primary = QGuiApplication.primaryScreen()
            self.screen_ = primary
            bounds = self._bounds_for(primary)
            self.pet.body.x = (bounds.left + bounds.right) / 2
            self.pet.body.y = bounds.floor
            self.pet.set_bounds(bounds)
        QTimer.singleShot(0, self._refresh_bounds)

    # ----------------------------------------------------------------- sprites
    def _pixmap(self, name: str, index: int) -> QPixmap:
        dpr = self.devicePixelRatioF()
        _anim_key, anim, flipped = self.skin.resolve(name, self.pet.facing)
        img: QImage = anim.frames[min(index, len(anim.frames) - 1)]
        key = (img.cacheKey(), flipped, dpr)
        pix = self._cache.get(key)
        if pix is None:
            w = max(1, round(self.sprite_w * dpr))
            h = max(1, round(self.sprite_h * dpr))
            mode = (
                Qt.TransformationMode.FastTransformation
                if self.skin.pixel_art
                else Qt.TransformationMode.SmoothTransformation
            )
            img = img.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, mode)
            if flipped:
                img = img.transformed(QTransform().scale(-1, 1))
            pix = QPixmap.fromImage(img)
            pix.setDevicePixelRatio(dpr)
            self._cache[key] = pix
        return pix

    # -------------------------------------------------------------------- tick
    def _tick(self) -> None:
        dt = min(self.clock.restart() / 1000.0, 0.25)
        needs_paint = False

        if self.tracker.pressed and not (QGuiApplication.mouseButtons() & Qt.MouseButton.LeftButton):
            log.info("Mất mouse capture, kết thúc kéo")
            if self.tracker.cancel():
                self.pet.end_drag()
                self._save()

        prev_view = self._resolved()[0::2]
        self.pet.update(dt)

        name = self.pet.animation
        restart = self.pet.state_serial != self._last_serial
        if restart or name != self.player.name:
            self.player.play(name, restart=restart)
            self._last_serial = self.pet.state_serial
            needs_paint = True
        if not self.pet.paused and self.player.update(dt):
            needs_paint = True
        if self._resolved()[0::2] != prev_view:
            needs_paint = True

        if self._update_particles(dt):
            needs_paint = True

        if self.chatter.update(dt, self._can_talk()):
            self.say()
        self._update_music(dt)
        self.bubble.tick(dt)

        self._apply_geometry()
        if needs_paint:
            self.update()
        self._adjust_interval()

    def _adjust_interval(self) -> None:
        if self.tracker.pressed or (not self.pet.paused and self.pet.state in FAST_STATES):
            interval = FAST_INTERVAL_MS
        elif any(p.kind != "z" for p in self.particles):
            interval = EFFECT_INTERVAL_MS
        elif self.pet.paused:
            interval = PAUSED_INTERVAL_MS
        elif self.pet.state == State.SLEEP:
            interval = SLEEP_INTERVAL_MS
        else:
            interval = SLOW_INTERVAL_MS
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)

    def _housekeep(self) -> None:
        self._refresh_bounds()
        self._housekeeping_count += 1
        if self._housekeeping_count % TOPMOST_EVERY_N == 0:
            plat.ensure_topmost(int(self.winId()))

    # --------------------------------------------------------------- particles
    def _head_point(self) -> QPointF:
        l, t, r, _b = self.skin.content_box
        cx = (l + r) / 2 * self.scale
        if self._flipped():
            cx = self.sprite_w - cx
        return QPointF(cx, self.top_pad + t * self.scale)

    def _spawn_hearts(self, count: int = 3) -> None:
        head = self._head_point()
        s = self.settings.size_px
        for i in range(count):
            self.particles.append(
                Particle(
                    kind="heart",
                    x=head.x() + (i - (count - 1) / 2) * s * 0.16 + random.uniform(-3, 3),
                    y=head.y() + s * 0.05,
                    vx=random.uniform(-8, 8),
                    vy=-random.uniform(28, 45) * s / 96,
                    life=0.0,
                    max_life=random.uniform(0.9, 1.3),
                    size=s * random.uniform(0.11, 0.15),
                )
            )

    def _spawn(self, kind: str, size_ratio: float, max_life: float) -> None:
        head = self._head_point()
        s = self.settings.size_px
        dx = s * 0.18 * (-1 if self._flipped() else 1)
        self.particles.append(
            Particle(kind, head.x() + dx, head.y() + s * 0.08, dx * 0.15, -18 * s / 96, 0.0, max_life, s * size_ratio)
        )

    def _update_particles(self, dt: float) -> bool:
        if self.pet.state == State.SLEEP and not self.pet.paused:
            self._z_timer += dt
            if self._z_timer >= 1.3:
                self._z_timer = 0.0
                self._spawn("z", random.uniform(0.12, 0.17), 2.2)
        else:
            self._z_timer = 0.9
        if not self.particles:
            return False
        for p in self.particles:
            p.life += dt
            p.x += p.vx * dt
            p.y += p.vy * dt
        self.particles = [p for p in self.particles if p.life < p.max_life and p.y > -p.size]
        return True

    # ------------------------------------------------------------------- paint
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        foot = self._anchor_in_widget()
        if self.pet.state not in AIRBORNE_STATES and self.pet.state != State.DRAG and self.pet.on_ground:
            w = self.extent.half_width * 0.62
            h = max(2.0, self.settings.size_px * 0.035)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 38))
            painter.drawEllipse(QRectF(foot.x() - w, foot.y() - h * 0.75, 2 * w, h))

        name = self.player.name or "idle"
        painter.drawPixmap(QPointF(0, self.top_pad), self._pixmap(name, self.player.frame))

        for p in self.particles:
            fade = 1.0 - p.life / p.max_life
            alpha = int(255 * min(1.0, fade * 1.8))
            if p.kind == "heart":
                self._draw_heart(painter, p.x, p.y, p.size, alpha)
            else:
                self._draw_text(painter, p, alpha)
        painter.end()

    @staticmethod
    def _draw_heart(painter: QPainter, cx: float, cy: float, size: float, alpha: int) -> None:
        s = size
        path = QPainterPath()
        path.moveTo(cx, cy + s * 0.35)
        path.cubicTo(cx - s * 0.9, cy - s * 0.2, cx - s * 0.45, cy - s * 0.85, cx, cy - s * 0.35)
        path.cubicTo(cx + s * 0.45, cy - s * 0.85, cx + s * 0.9, cy - s * 0.2, cx, cy + s * 0.35)
        painter.setPen(QColor(150, 30, 70, alpha))
        painter.setBrush(QColor(255, 92, 138, alpha))
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, int(alpha * 0.6)))
        painter.drawEllipse(QRectF(cx - s * 0.38, cy - s * 0.45, s * 0.2, s * 0.14))

    def _draw_text(self, painter: QPainter, p: Particle, alpha: int) -> None:
        px = max(6, int(p.size))
        font = self._fonts.get(px)
        if font is None:
            font = QFont("Segoe UI")
            font.setBold(True)
            font.setPixelSize(px)
            self._fonts[px] = font
        painter.setFont(font)
        text = "z" if p.kind == "z" else "!"
        color = QColor(120, 170, 235, alpha) if p.kind == "z" else QColor(255, 170, 40, alpha)
        painter.setPen(QColor(30, 40, 60, alpha))
        painter.drawText(QPointF(p.x + 1, p.y + 1), text)
        painter.setPen(color)
        painter.drawText(QPointF(p.x, p.y), text)

    # ------------------------------------------------------------------- mouse
    def mousePressEvent(self, event) -> None:
        gp = event.globalPosition()
        if event.button() == Qt.MouseButton.LeftButton:
            self.tracker.press(gp.x(), gp.y())
            self.grab_offset = QPointF(self.pet.body.x - gp.x(), self.pet.body.y - gp.y())
            self._adjust_interval()
        elif event.button() == Qt.MouseButton.RightButton:
            if self.tracker.pressed:
                return
            self.pet_jump()

    def mouseMoveEvent(self, event) -> None:
        if not self.tracker.pressed:
            return
        gp = event.globalPosition()
        if self.tracker.move(gp.x(), gp.y()):
            self.pet.start_drag()
        if self.tracker.dragging:
            screen = QGuiApplication.screenAt(gp.toPoint()) or self.screen_
            self._set_screen(screen)
            target = gp + self.grab_offset
            self.pet.drag_to(target.x(), target.y(), self._bounds_for(screen))
            self._apply_geometry()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        result = self.tracker.release()
        if result == "click":
            self.pet_click()
        elif result == "drag_end":
            self.pet.end_drag()
            self._save()

    def pet_click(self) -> None:
        was_sleeping = self.pet.state == State.SLEEP
        reacted = self.pet.click()
        if was_sleeping:
            self._spawn("!", 0.22, 0.8)
        self._spawn_hearts(2 if was_sleeping else 3)
        if reacted and self.settings.speech_frequency != "off" and self.chatter.on_click():
            self.say()
        self._adjust_interval()

    # ----------------------------------------------------------------- speech
    def _can_talk(self) -> bool:
        return (
            self.settings.speech_frequency != "off"
            and not self.pet.paused
            and not self.tracker.pressed
            and self.pet.state in TALK_STATES
        )

    def _load_skin_quotes(self, skin: Skin) -> None:
        self.quotes.set_skin(skin.id, load_quotes(skin.path / QUOTES_FILE))

    def set_only_my_quotes(self, enabled: bool) -> None:
        self.settings.only_my_quotes = enabled
        self.quotes.only_mine = enabled
        self._save()

    def open_quotes_editor(self) -> None:
        if self._quotes_window is None:
            from .quotes_window import QuotesWindow

            self._quotes_window = QuotesWindow(self)
        self._quotes_window.open()

    def _update_music(self, dt: float) -> None:
        if not self.settings.announce_music:
            return
        event = self.music.update(dt, self.media.current)
        if event is None or self.pet.paused:
            return
        kind, track = event
        if kind == "playing":
            text = tr("music.playing", track=track.label())
        else:
            text = tr(f"music.stopped.{random.randint(1, MUSIC_STOPPED_LINES)}")
        self.chatter.said()
        self.say(text)

    def set_announce_music(self, enabled: bool) -> None:
        self.settings.announce_music = enabled
        self.music.reset()
        self._save()

    def _refresh_quotes_window(self) -> None:
        if self._quotes_window is not None and self._quotes_window.isVisible():
            self._quotes_window.refresh()

    def say(self, text: str | None = None) -> None:
        text = text or self.quotes.next(i18n.current_language())
        if not text:
            return
        self.bubble.say(text)
        self._apply_geometry()

    def pet_jump(self) -> None:
        if self.pet.jump():
            self._adjust_interval()

    # ----------------------------------------------------------------- actions
    def _toggle_sleep(self) -> None:
        was_sleeping = self.pet.state == State.SLEEP
        self.pet.toggle_sleep()
        if was_sleeping:
            self._spawn("!", 0.22, 0.8)

    def toggle_pause(self) -> None:
        self.pet.set_paused(not self.pet.paused)
        if self.pet.paused:
            self.particles = [p for p in self.particles if p.kind == "heart"]
            self.bubble.dismiss()
        self.clock.restart()
        self._apply_geometry()
        self.update()
        self._adjust_interval()
        self._update_tray_menu()

    def set_size(self, size: int) -> None:
        if size == self.settings.size_px:
            return
        self.settings.size_px = size
        self._relayout()
        self._save()

    def set_speed(self, speed: float) -> None:
        self.settings.speed_multiplier = speed
        self.pet.speed_multiplier = speed
        self._save()

    def set_cross_screens(self, enabled: bool) -> None:
        self.settings.cross_screens = enabled
        self._save()

    def set_speech(self, frequency: str) -> None:
        self.settings.speech_frequency = frequency
        self.chatter.set_frequency(frequency)
        if frequency == "off":
            self.bubble.dismiss()
        self._save()

    def set_language(self, choice: str) -> None:
        self.settings.language = choice
        i18n.set_language(choice)
        self._update_tray_menu()
        self._refresh_quotes_window()
        self._save()

    def set_skin(self, skin_id: str) -> None:
        if skin_id == self.skin.id:
            return
        path = self.available_skins().get(skin_id)
        try:
            if path is None:
                raise SkinError(tr("err.skin_not_found"))
            skin = load_skin(path)
        except SkinError as exc:
            log.error("Đổi skin %s lỗi: %s", skin_id, exc)
            QMessageBox.warning(self._dialog_parent(), APP_DISPLAY_NAME, tr("dlg.skin_failed", skin=skin_id, error=exc))
            return
        self._use_skin(skin)
        self._save()

    def _use_skin(self, skin: Skin) -> None:
        self.skin = skin
        self.settings.skin_id = skin.id
        self.player = AnimationPlayer(skin.specs)
        self.pet.set_fidgets(skin.fidgets)
        self._load_skin_quotes(skin)
        self.bubble.dismiss()
        self._refresh_quotes_window()
        self._last_serial = -1
        self._relayout()
        if self.tray:
            self.tray.setIcon(self._tray_icon())

    def _relayout(self) -> None:
        self._layout_metrics()
        self.pet.set_bounds(self._bounds_for(self.screen_))
        self.player.play(self.pet.animation)
        self._apply_geometry()
        self.update()

    def import_skin_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self._dialog_parent(), tr("dlg.choose_folder"))
        if not folder:
            return
        bundled = discover_skins(self.skin_roots[0]) if self.skin_roots else {}
        try:
            if is_codex_pet(Path(folder)):
                skin = import_codex_folder(Path(folder))
            else:
                skin = import_skin(Path(folder), self.user_skins, reserved_ids=set(bundled))
        except (SkinError, OSError, ValueError) as exc:
            log.error("Nhập skin lỗi: %s", exc)
            QMessageBox.warning(self._dialog_parent(), APP_DISPLAY_NAME, tr("dlg.import_failed", error=exc))
            return
        self._use_skin(skin)
        self._save()
        QMessageBox.information(self._dialog_parent(), APP_DISPLAY_NAME, tr("dlg.imported", name=skin.name))

    def import_codex_package(self) -> None:
        file, _ = QFileDialog.getOpenFileName(
            self._dialog_parent(), tr("dlg.choose_codex_zip"), "", tr("dlg.codex_zip_filter")
        )
        if not file:
            return
        try:
            skin = import_codex_zip(Path(file))
        except (SkinError, OSError, ValueError) as exc:
            log.error("Nhập pet Codex lỗi: %s", exc)
            QMessageBox.warning(self._dialog_parent(), APP_DISPLAY_NAME, tr("dlg.import_codex_failed", error=exc))
            return
        self._use_skin(skin)
        self._save()
        QMessageBox.information(self._dialog_parent(), APP_DISPLAY_NAME, tr("dlg.imported_codex", name=skin.name))

    @staticmethod
    def _open_folder(folder: Path) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def open_user_skins(self) -> None:
        self._open_folder(self.user_skins)

    def open_codex_pets(self) -> None:
        self._open_folder(imported_pets_dir())

    def _sync_autostart_setting(self) -> None:
        if plat.IS_WINDOWS:
            actual = plat.is_autostart_enabled()
            if actual != self.settings.autostart:
                self.settings.autostart = actual

    def set_autostart(self, enabled: bool) -> None:
        try:
            plat.set_autostart(enabled)
        except plat.AutostartError as exc:
            log.error("Autostart lỗi: %s", exc)
            QMessageBox.warning(self._dialog_parent(), APP_DISPLAY_NAME, tr("dlg.autostart_failed", error=exc))
        self.settings.autostart = plat.is_autostart_enabled()
        self._save()

    def recall(self) -> None:
        """Đưa pet về giữa màn hình chính (dùng khi lạc pet)."""
        self.screen_ = QGuiApplication.primaryScreen()
        bounds = self._bounds_for(self.screen_)
        self.pet.body.x = (bounds.left + bounds.right) / 2
        self.pet.body.y = bounds.floor
        self.pet.set_bounds(bounds)
        self._apply_geometry()
        plat.ensure_topmost(int(self.winId()))

    # -------------------------------------------------------------------- tray
    def _tray_icon(self) -> QIcon:
        icon_file = resource_dir() / "assets" / "icon.ico"
        if icon_file.is_file():
            return QIcon(str(icon_file))
        anim = self.skin.get("idle")
        img = anim.frames[0]
        l, t, r, b = self.skin.content_box
        side = max(r - l, b - t)
        cx, cy = (l + r) // 2, (t + b) // 2
        crop = img.copy(cx - side // 2, cy - side // 2, side, side)
        return QIcon(QPixmap.fromImage(crop))

    def _create_tray(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(self._tray_icon(), self)
        tray.setToolTip(APP_DISPLAY_NAME)
        tray.activated.connect(self._on_tray_activated)
        self._tray_menu = QMenu()
        self._tray_menu.aboutToShow.connect(self._update_tray_menu)
        self._tray_settings = self._tray_menu.addAction("")
        self._tray_settings.triggered.connect(self.open_settings)
        font = self._tray_settings.font()
        font.setBold(True)
        self._tray_settings.setFont(font)
        self._tray_menu.addSeparator()
        self._tray_sleep = self._tray_menu.addAction("")
        self._tray_sleep.triggered.connect(self._toggle_sleep)
        self._tray_pause = self._tray_menu.addAction("")
        self._tray_pause.triggered.connect(self.toggle_pause)
        self._tray_recall = self._tray_menu.addAction("")
        self._tray_recall.triggered.connect(self.recall)
        self._tray_menu.addSeparator()
        self._tray_quit = self._tray_menu.addAction("")
        self._tray_quit.triggered.connect(self.quit)
        tray.setContextMenu(self._tray_menu)
        tray.show()
        self.tray = tray
        self._update_tray_menu()
        return tray

    def _update_tray_menu(self) -> None:
        if self.tray:
            self._tray_settings.setText(tr("tray.settings"))
            self._tray_sleep.setText(tr("menu.wake") if self.pet.state == State.SLEEP else tr("menu.sleep"))
            self._tray_sleep.setEnabled(not self.pet.paused)
            self._tray_pause.setText(tr("menu.resume") if self.pet.paused else tr("menu.pause"))
            self._tray_recall.setText(tr("tray.recall"))
            self._tray_quit.setText(tr("menu.quit"))

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.open_settings()

    def open_settings(self) -> None:
        if self._settings_window is None:
            from .settings_window import SettingsWindow

            self._settings_window = SettingsWindow(self)
        self._settings_window.open()

    def _dialog_parent(self) -> QWidget | None:
        win = self._settings_window
        return win if win is not None and win.isVisible() else None

    # ----------------------------------------------------------- persist/quit
    def _save(self) -> None:
        self.settings.last_position = LastPosition(x=round(self.pet.body.x, 1), screen=self.screen_.name())
        if not save_settings(self.settings, self.settings_file):
            log.error("Lưu cấu hình thất bại")

    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self.timer.stop()
        self.housekeeping.stop()
        self.media.stop()
        if self.pet.state == State.DRAG:
            self.pet.end_drag()
        self._save()
        if self._quotes_window is not None:
            self._quotes_window.close()
        if self._settings_window is not None:
            self._settings_window.close()
        if self.tray:
            self.tray.hide()
        self.bubble.dismiss()
        self.hide()
        QApplication.quit()

    def closeEvent(self, event) -> None:
        self.quit()
        event.accept()
