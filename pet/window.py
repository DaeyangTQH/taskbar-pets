"""Cửa sổ pet trong suốt: vẽ sprite, xử lý chuột, menu chuột phải, tray icon."""

from __future__ import annotations

import logging
import math
import random
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QActionGroup,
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
from .paths import resource_dir
from .animation import AnimationPlayer
from .behavior import AIRBORNE_STATES, Pet, PressTracker, State
from .physics import Bounds, Rect, SpriteExtent, compute_bounds, restore_x
from .settings import DEFAULT_SKIN, SIZE_CHOICES, SPEED_CHOICES, LastPosition, Settings, save_settings
from .codex import ID_PREFIX as CODEX_ID_PREFIX
from .codex import import_codex_folder, import_codex_zip, imported_pets_dir, is_codex_pet
from .skins import Skin, SkinError, discover_skins, import_skin, load_skin, skin_display_name

log = logging.getLogger(__name__)

FAST_INTERVAL_MS = 16
EFFECT_INTERVAL_MS = 33
SLOW_INTERVAL_MS = 50
SLEEP_INTERVAL_MS = 100
PAUSED_INTERVAL_MS = 250
HOUSEKEEPING_MS = 1000
TOPMOST_EVERY_N = 2
FAST_STATES = frozenset({State.WALK, State.RUN, State.JUMP, State.FALL, State.DRAG})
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
        self.pet.facing = random.choice((-1, 1))
        self.pet.neighbor = self._neighbor_bounds
        self.pet.on_cross = self._on_cross

        self.tracker = PressTracker(QApplication.startDragDistance())
        self.grab_offset = QPointF()
        self.particles: list[Particle] = []
        self._z_timer = 0.0
        self._last_serial = -1
        self._menu_open = False
        self._quitting = False
        self._housekeeping_count = 0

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
        log.info("Pet started on screen %s", self.screen_.name())

    def _available_skins(self) -> dict[str, Path]:
        return discover_skins(*self.skin_roots)

    def _load_initial_skin(self) -> Skin:
        skins = self._available_skins()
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

        name = self.pet.state.value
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
        if not self._menu_open and self._housekeeping_count % TOPMOST_EVERY_N == 0:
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
            self._show_menu(gp.toPoint())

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
        self.pet.click()
        if was_sleeping:
            self._spawn("!", 0.22, 0.8)
        self._spawn_hearts(2 if was_sleeping else 3)
        self._adjust_interval()

    # -------------------------------------------------------------------- menu
    def _show_menu(self, pos: QPoint) -> None:
        menu = self._build_menu()
        self._menu_open = True
        self.pet.hold = True
        try:
            menu.exec(pos)
        finally:
            self.pet.hold = False
            self._menu_open = False
            menu.deleteLater()

    def _build_menu(self) -> QMenu:
        menu = QMenu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        paused = self.pet.paused

        a = menu.addAction(tr("menu.pet"))
        a.triggered.connect(self.pet_click)
        a = menu.addAction(tr("menu.jump"))
        a.setEnabled(not paused)
        a.triggered.connect(self.pet.jump)
        sleeping = self.pet.state == State.SLEEP
        a = menu.addAction(tr("menu.wake") if sleeping else tr("menu.sleep"))
        a.setEnabled(not paused)
        a.triggered.connect(self._toggle_sleep)
        menu.addSeparator()

        size_menu = menu.addMenu(tr("menu.size"))
        group = QActionGroup(size_menu)
        for size in SIZE_CHOICES:
            act = size_menu.addAction(f"{size} px")
            act.setCheckable(True)
            act.setChecked(size == self.settings.size_px)
            act.setActionGroup(group)
            act.triggered.connect(lambda _c=False, s=size: self.set_size(s))

        speed_menu = menu.addMenu(tr("menu.speed"))
        group = QActionGroup(speed_menu)
        for speed in SPEED_CHOICES:
            act = speed_menu.addAction(f"{speed:g}x")
            act.setCheckable(True)
            act.setChecked(speed == self.settings.speed_multiplier)
            act.setActionGroup(group)
            act.triggered.connect(lambda _c=False, v=speed: self.set_speed(v))

        skin_menu = menu.addMenu(tr("menu.skins"))
        group = QActionGroup(skin_menu)
        skins = self._available_skins()
        codex_ids = [sid for sid in skins if sid.startswith(CODEX_ID_PREFIX)]
        for skin_id, path in skins.items():
            if skin_id in codex_ids:
                continue
            self._add_skin_action(skin_menu, group, skin_id, path)
        if codex_ids:
            skin_menu.addSection(tr("menu.codex_section"))
            for skin_id in codex_ids:
                self._add_skin_action(skin_menu, group, skin_id, skins[skin_id])
        skin_menu.addSeparator()
        skin_menu.addAction(tr("menu.import_folder")).triggered.connect(self._import_skin)
        skin_menu.addAction(tr("menu.import_codex_zip")).triggered.connect(self._import_codex_zip)
        skin_menu.addAction(tr("menu.open_user_skins")).triggered.connect(self._open_user_skins)
        skin_menu.addAction(tr("menu.open_codex_pets")).triggered.connect(self._open_codex_pets)
        menu.addSeparator()

        a = menu.addAction(tr("menu.cross_screens"))
        a.setCheckable(True)
        a.setChecked(self.settings.cross_screens)
        a.setEnabled(len(QGuiApplication.screens()) > 1)
        a.triggered.connect(self.set_cross_screens)
        a = menu.addAction(tr("menu.resume") if paused else tr("menu.pause"))
        a.triggered.connect(self.toggle_pause)
        a = menu.addAction(tr("menu.autostart"))
        a.setCheckable(True)
        a.setChecked(self.settings.autostart)
        a.setEnabled(plat.IS_WINDOWS)
        a.triggered.connect(self.set_autostart)

        lang_menu = menu.addMenu(tr("menu.language"))
        group = QActionGroup(lang_menu)
        for code, label in [(i18n.AUTO, tr("menu.language_auto")), *i18n.LANGUAGES.items()]:
            act = lang_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(code == self.settings.language)
            act.setActionGroup(group)
            act.triggered.connect(lambda _c=False, c=code: self.set_language(c))
        menu.addSeparator()
        menu.addAction(tr("menu.quit")).triggered.connect(self.quit)
        return menu

    def _add_skin_action(self, menu: QMenu, group: QActionGroup, skin_id: str, path: Path) -> None:
        act = menu.addAction(skin_display_name(path) or skin_id)
        act.setCheckable(True)
        act.setChecked(skin_id == self.skin.id)
        act.setActionGroup(group)
        act.triggered.connect(lambda _c=False, sid=skin_id: self.set_skin(sid))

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

    def set_language(self, choice: str) -> None:
        self.settings.language = choice
        i18n.set_language(choice)
        self._update_tray_menu()
        self._save()

    def set_skin(self, skin_id: str) -> None:
        if skin_id == self.skin.id:
            return
        path = self._available_skins().get(skin_id)
        try:
            if path is None:
                raise SkinError(tr("err.skin_not_found"))
            skin = load_skin(path)
        except SkinError as exc:
            log.error("Đổi skin %s lỗi: %s", skin_id, exc)
            QMessageBox.warning(None, APP_DISPLAY_NAME, tr("dlg.skin_failed", skin=skin_id, error=exc))
            return
        self._use_skin(skin)
        self._save()

    def _use_skin(self, skin: Skin) -> None:
        self.skin = skin
        self.settings.skin_id = skin.id
        self.player = AnimationPlayer(skin.specs)
        self._last_serial = -1
        self._relayout()
        if self.tray:
            self.tray.setIcon(self._tray_icon())

    def _relayout(self) -> None:
        self._layout_metrics()
        self.pet.set_bounds(self._bounds_for(self.screen_))
        self.player.play(self.pet.state.value)
        self._apply_geometry()
        self.update()

    def _import_skin(self) -> None:
        folder = QFileDialog.getExistingDirectory(None, tr("dlg.choose_folder"))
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
            QMessageBox.warning(None, APP_DISPLAY_NAME, tr("dlg.import_failed", error=exc))
            return
        self._use_skin(skin)
        self._save()
        QMessageBox.information(None, APP_DISPLAY_NAME, tr("dlg.imported", name=skin.name))

    def _import_codex_zip(self) -> None:
        file, _ = QFileDialog.getOpenFileName(None, tr("dlg.choose_codex_zip"), "", tr("dlg.codex_zip_filter"))
        if not file:
            return
        try:
            skin = import_codex_zip(Path(file))
        except (SkinError, OSError, ValueError) as exc:
            log.error("Nhập pet Codex lỗi: %s", exc)
            QMessageBox.warning(None, APP_DISPLAY_NAME, tr("dlg.import_codex_failed", error=exc))
            return
        self._use_skin(skin)
        self._save()
        QMessageBox.information(None, APP_DISPLAY_NAME, tr("dlg.imported_codex", name=skin.name))

    @staticmethod
    def _open_folder(folder: Path) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _open_user_skins(self) -> None:
        self._open_folder(self.user_skins)

    def _open_codex_pets(self) -> None:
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
            QMessageBox.warning(None, APP_DISPLAY_NAME, tr("dlg.autostart_failed", error=exc))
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
        self._tray_menu = QMenu()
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
            self._tray_pause.setText(tr("menu.resume") if self.pet.paused else tr("menu.pause"))
            self._tray_recall.setText(tr("tray.recall"))
            self._tray_quit.setText(tr("menu.quit"))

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
        if self.pet.state == State.DRAG:
            self.pet.end_drag()
        self._save()
        if self.tray:
            self.tray.hide()
        self.hide()
        QApplication.quit()

    def closeEvent(self, event) -> None:
        self.quit()
        event.accept()
