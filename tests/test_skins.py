import json
import shutil
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage

from pet.animation import AnimationPlayer, AnimationSpec
from pet.skins import SkinError, discover_skins, import_skin, load_skin, natural_key, parse_manifest

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKIN = ROOT / "assets" / "skins" / "default_cat"


def write_png(path: Path, size=(32, 32), color=QColor(200, 100, 50, 255), box=(8, 4, 24, 30)):
    path.parent.mkdir(parents=True, exist_ok=True)
    img = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    x0, y0, x1, y1 = box
    for y in range(y0, y1):
        for x in range(x0, x1):
            img.setPixelColor(x, y, color)
    assert img.save(str(path))


def make_skin(root: Path, skin_id="test", anims=("idle", "walk"), frames=3, size=(32, 32)):
    root.mkdir(parents=True, exist_ok=True)
    manifest = {
        "id": skin_id,
        "name": "Test",
        "frame_size": list(size),
        "foot_anchor": [16, 30],
        "animations": {a: {"fps": 8, "loop": True} for a in anims},
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for a in anims:
        for i in range(frames):
            write_png(root / a / f"{i}.png", size=size)
    return root


def test_default_skin_loads_completely():
    skin = load_skin(DEFAULT_SKIN)
    assert skin.id == "default_cat"
    for name in ("idle", "walk", "run", "sleep", "jump", "fall", "drag", "react"):
        assert name in skin.animations
        frames = skin.animations[name].frames
        assert frames and all(f.width() == 256 and f.height() == 256 for f in frames)
    l, t, r, b = skin.content_box
    assert 0 <= l < r <= 256 and 0 <= t < b <= 256
    ax, ay = skin.foot_anchor
    assert l < ax < r
    # Ở các tư thế trên sàn, mép nhìn thấy (alpha >= 128) của bàn chân trùng foot_anchor.
    from PIL import Image

    for name in ("idle", "walk", "run", "sleep", "react"):
        for f in sorted((DEFAULT_SKIN / name).glob("*.png")):
            alpha = Image.open(f).getchannel("A").point(lambda v: 255 if v >= 128 else 0)
            bottom = alpha.getbbox()[3]
            assert abs(bottom - ay) <= 1, (f, bottom)


def test_all_bundled_skins_load():
    found = discover_skins(ROOT / "assets" / "skins")
    assert "default_cat" in found
    for skin_id, path in found.items():
        skin = load_skin(path)
        assert skin.id == skin_id
        ax, ay = skin.foot_anchor
        fw, fh = skin.frame_size
        assert 0 <= ax <= fw and 0 < ay <= fh


def test_pixel_art_flag():
    base = {"id": "p", "frame_size": [32, 32], "animations": {}}
    assert parse_manifest({**base, "pixel_art": True})["pixel_art"] is True
    assert parse_manifest(base)["pixel_art"] is False
    assert parse_manifest({**base, "pixel_art": "yes"})["pixel_art"] is False


def test_default_frames_have_real_transparency():
    img = load_skin(DEFAULT_SKIN).animations["idle"].frames[0]
    assert img.pixelColor(0, 0).alpha() == 0
    assert img.pixelColor(255, 255).alpha() == 0
    assert img.pixelColor(128, 180).alpha() == 255


def test_natural_sort_order():
    names = [Path(n) for n in ("10.png", "2.png", "1.png", "frame_11.png", "frame_3.png")]
    assert [p.name for p in sorted(names, key=natural_key)] == ["1.png", "2.png", "10.png", "frame_3.png", "frame_11.png"]


def test_frames_loaded_in_natural_order(tmp_path):
    root = make_skin(tmp_path / "s", anims=("idle",), frames=0)
    colors = {1: QColor(255, 0, 0), 2: QColor(0, 255, 0), 10: QColor(0, 0, 255)}
    for n, c in colors.items():
        write_png(root / "idle" / f"{n}.png", color=c)
    skin = load_skin(root)
    got = [f.pixelColor(16, 16).name() for f in skin.animations["idle"].frames]
    assert got == ["#ff0000", "#00ff00", "#0000ff"]


def test_missing_optional_animation_falls_back(tmp_path):
    skin = load_skin(make_skin(tmp_path / "s", anims=("idle", "walk")))
    assert skin.get("run") is skin.animations["walk"]
    assert skin.get("react") is skin.animations["idle"]
    assert set(skin.specs) >= {"idle", "run", "jump", "drag"}


def test_missing_idle_rejected(tmp_path):
    with pytest.raises(SkinError):
        load_skin(make_skin(tmp_path / "s", anims=("walk",)))


def test_missing_manifest_rejected(tmp_path):
    (tmp_path / "s").mkdir()
    with pytest.raises(SkinError):
        load_skin(tmp_path / "s")


def test_broken_manifest_rejected(tmp_path):
    root = make_skin(tmp_path / "s")
    (root / "manifest.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(SkinError):
        load_skin(root)


def test_wrong_frame_size_rejected(tmp_path):
    root = make_skin(tmp_path / "s")
    write_png(root / "idle" / "9.png", size=(40, 40), box=(0, 0, 10, 10))
    with pytest.raises(SkinError):
        load_skin(root)


def test_corrupt_png_rejected(tmp_path):
    root = make_skin(tmp_path / "s")
    (root / "idle" / "5.png").write_bytes(b"not a png")
    with pytest.raises(SkinError):
        load_skin(root)


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"id": "../evil", "frame_size": [32, 32], "animations": {}},
        {"id": "ok", "frame_size": [0, 32], "animations": {}},
        {"id": "ok", "frame_size": [32, 32], "animations": {"idle": {"fps": 0}}},
        {"id": "ok", "frame_size": [32, 32], "animations": []},
        {"id": "ok", "frame_size": [32, 32], "facing": "up", "animations": {}},
    ],
)
def test_parse_manifest_rejects_invalid(data):
    with pytest.raises(SkinError):
        parse_manifest(data)


def test_content_box(tmp_path):
    skin = load_skin(make_skin(tmp_path / "s", anims=("idle",)))
    assert skin.content_box == (8, 4, 24, 30)


def test_discover_later_root_overrides(tmp_path):
    a = make_skin(tmp_path / "a" / "one", skin_id="cat")
    b = make_skin(tmp_path / "b" / "two", skin_id="cat")
    make_skin(tmp_path / "b" / "other", skin_id="dog")
    (tmp_path / "b" / "junk").mkdir()
    found = discover_skins(tmp_path / "a", tmp_path / "b", tmp_path / "missing")
    assert found == {"cat": b, "dog": tmp_path / "b" / "other"}
    assert a.exists()


def test_import_copies_only_assets_and_renames_reserved(tmp_path):
    src = make_skin(tmp_path / "src", skin_id="default_cat")
    (src / "evil.py").write_text("print('x')")
    user = tmp_path / "user"
    skin = import_skin(src, user, reserved_ids={"default_cat"})
    assert skin.id == "default_cat_2"
    target = user / "default_cat_2"
    assert (target / "manifest.json").is_file()
    assert not (target / "evil.py").exists()
    assert len(list((target / "idle").glob("*.png"))) == 3


def test_import_invalid_skin_leaves_nothing(tmp_path):
    src = make_skin(tmp_path / "src", anims=("walk",))
    user = tmp_path / "user"
    with pytest.raises(SkinError):
        import_skin(src, user)
    assert not user.exists() or not any(user.iterdir())


def test_import_replaces_existing_user_skin(tmp_path):
    user = tmp_path / "user"
    import_skin(make_skin(tmp_path / "v1", skin_id="mine", frames=2), user)
    import_skin(make_skin(tmp_path / "v2", skin_id="mine", frames=4), user)
    assert len(list((user / "mine" / "idle").glob("*.png"))) == 4
    shutil.rmtree(user)


class TestAnimationPlayer:
    def test_loop_wraps(self):
        p = AnimationPlayer({"a": AnimationSpec(4, 10, True)})
        p.play("a")
        p.update(0.45)
        assert p.frame == 0
        assert not p.finished

    def test_non_loop_holds_last_frame(self):
        p = AnimationPlayer({"j": AnimationSpec(4, 10, False)})
        p.play("j")
        p.update(5)
        assert p.frame == 3
        assert p.finished

    def test_restart(self):
        p = AnimationPlayer({"a": AnimationSpec(4, 10, True)})
        p.play("a")
        p.update(0.25)
        p.play("a")
        assert p.frame == 2
        p.play("a", restart=True)
        assert p.frame == 0
