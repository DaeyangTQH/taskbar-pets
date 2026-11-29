"""Smoke test GUI ở chế độ offscreen: chỉ chứng minh app khởi tạo/chạy được logic Qt,
không thay thế kiểm thử native trên Windows (trong suốt, hit-test, focus, taskbar)."""

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from pet import platform_windows as plat
from pet.behavior import State
from pet.settings import Settings, load_settings

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    monkeypatch.setattr(plat, "configure_pet_window", lambda _w: None)
    monkeypatch.setattr(plat, "ensure_topmost", lambda _w: None)
    monkeypatch.setattr(plat, "is_autostart_enabled", lambda: False)
    monkeypatch.setattr(QApplication, "quit", staticmethod(lambda: None))
    from pet.window import PetWindow

    w = PetWindow(Settings(), tmp_path / "settings.json", [ROOT / "assets" / "skins"], tmp_path / "skins")
    w.start()
    yield w
    w.quit()


def test_starts_on_floor_and_ticks(window):
    for _ in range(200):
        window.clock.restart()
        window._tick()
    pet = window.pet
    assert pet.bounds.left <= pet.body.x <= pet.bounds.right
    assert window.tray is None or window.tray.isVisible()
    # Điểm chân sprite trùng toạ độ chân pet.
    a = window._anchor_in_widget()
    assert abs(window.x() + a.x() - pet.body.x) <= 1
    assert abs(window.y() + a.y() - pet.body.y) <= 1


def test_menu_builds_and_actions(window):
    menu = window._build_menu()
    labels = [a.text() for a in menu.actions() if a.text()]
    for label in ("Vuốt ve", "Nhảy", "Ngủ", "Kích thước", "Tốc độ", "Đổi skin / Nhập skin", "Tạm dừng", "Khởi động cùng Windows", "Thoát"):
        assert label in labels
    menu.deleteLater()


def test_resize_keeps_feet_on_floor_and_saves(window, tmp_path):
    floor = window.pet.bounds.floor
    window.set_size(160)
    assert window.width() == 160
    assert window.pet.body.y == floor
    window.set_speed(2.0)
    saved = load_settings(tmp_path / "settings.json")
    assert saved.size_px == 160 and saved.speed_multiplier == 2.0
    assert saved.last_position is not None


def test_click_and_pause(window):
    window.pet_click()
    assert window.pet.state == State.REACT
    assert window.particles
    window.toggle_pause()
    assert window.pet.paused
    window._tick()
    window.toggle_pause()
    assert not window.pet.paused


def test_render_does_not_crash(window):
    for state in State:
        window.player.play(state.value)
        window.grab()
