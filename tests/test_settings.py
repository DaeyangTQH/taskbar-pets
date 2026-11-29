import json

import pytest

from pet.settings import LastPosition, Settings, load_settings, save_settings


def test_missing_file_gives_defaults(tmp_path):
    s = load_settings(tmp_path / "nope.json")
    assert s == Settings()


@pytest.mark.parametrize("content", ["", "{not json", "[1, 2]", "null", '"text"'])
def test_corrupt_file_gives_defaults(tmp_path, content):
    p = tmp_path / "settings.json"
    p.write_text(content, encoding="utf-8")
    assert load_settings(p) == Settings()


def test_round_trip(tmp_path):
    p = tmp_path / "sub" / "settings.json"
    s = Settings(skin_id="x", size_px=128, speed_multiplier=1.5, autostart=True, last_position=LastPosition(12.5, "DISPLAY2"))
    assert save_settings(s, p)
    assert load_settings(p) == s
    assert not list(p.parent.glob("*.tmp"))


@pytest.mark.parametrize(
    "raw,size,speed",
    [
        ({"size_px": 100}, 96, 1.0),
        ({"size_px": 9999, "speed_multiplier": 50}, 160, 2.0),
        ({"size_px": -5, "speed_multiplier": 0}, 64, 0.5),
        ({"size_px": "big", "speed_multiplier": None}, 96, 1.0),
        ({"size_px": True, "speed_multiplier": float("nan")}, 96, 1.0),
    ],
)
def test_invalid_values_clamped(raw, size, speed):
    s = Settings.from_dict(raw)
    assert s.size_px == size
    assert s.speed_multiplier == speed


def test_invalid_misc_fields():
    s = Settings.from_dict(
        {"autostart": "yes", "floor_offset_px": 10_000, "skin_id": "", "last_position": {"x": "a"}}
    )
    assert s.autostart is False
    assert s.floor_offset_px == 200
    assert s.skin_id == "pixel_cat_1"
    assert s.last_position is None


def test_save_failure_returns_false(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert save_settings(Settings(), blocker / "settings.json") is False


def test_saved_json_is_readable(tmp_path):
    p = tmp_path / "settings.json"
    save_settings(Settings(), p)
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert data["last_position"] is None
