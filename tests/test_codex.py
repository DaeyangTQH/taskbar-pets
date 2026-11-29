import json
import zipfile
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage, QPainter

from pet.codex import (
    CELL_H,
    CELL_W,
    codex_home_pets_dir,
    import_codex_folder,
    import_codex_zip,
    load_codex_pet,
    parse_pet_json,
)
from pet.skins import SkinError, discover_skins, load_skin, skin_display_name

ROW_COUNTS = [6, 8, 8, 4, 5, 8, 6, 6, 6]
# Mỗi hàng một màu để kiểm tra đúng hàng được cắt.
ROW_COLORS = [QColor(255, 0, 0), QColor(0, 255, 0), QColor(0, 0, 255), QColor(255, 255, 0), QColor(0, 255, 255),
              QColor(255, 0, 255), QColor(128, 128, 128), QColor(10, 10, 10), QColor(200, 100, 0)]


def make_atlas(path: Path, rows: int = 9, foot: int = 190, counts=ROW_COUNTS, size=None) -> None:
    w, h = size or (CELL_W * 8, CELL_H * rows)
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    for r in range(min(rows, len(counts))):
        for c in range(counts[r]):
            # Thân rộng 60px giữa ô, đáy ở `foot` (riêng hàng 4 cao hơn 10px: đang nhảy).
            bottom = foot - (10 if r == 4 else 0)
            p.fillRect(c * CELL_W + 66, r * CELL_H + bottom - 100, 60, 100, ROW_COLORS[r])
    p.end()
    path.parent.mkdir(parents=True, exist_ok=True)
    assert img.save(str(path))


def make_pet(root: Path, pet_id="tester", name="Tester", sheet="spritesheet.png", **kw) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    data = {"id": pet_id, "displayName": name, "description": "x", "spritesheetPath": sheet}
    data.update(kw.pop("extra", {}))
    (root / "pet.json").write_text(json.dumps(data), encoding="utf-8")
    make_atlas(root / sheet, **kw)
    return root


def test_load_v1_maps_rows(tmp_path):
    skin = load_codex_pet(make_pet(tmp_path / "tester"))
    assert skin.id == "codex-tester"
    assert skin.name == "Tester"
    assert skin.source == "codex" and skin.mirror is False
    counts = {k: len(a.frames) for k, a in skin.animations.items()}
    assert counts["idle"] == 6
    assert counts["walk_right"] == 8 and counts["walk_left"] == 8
    assert counts["react"] == 4 and counts["jump"] == 5 and counts["fall"] == 2
    assert counts["drag"] == 8 and counts["sleep"] == 6
    # Màu xác nhận đúng hàng: walk_left lấy từ hàng 2 (xanh dương).
    img = skin.animations["walk_left"].frames[0]
    l, t, r, b = skin.content_box
    assert img.pixelColor((l + r) // 2, (t + b) // 2).blue() == 255
    assert not skin.animations["react"].spec.loop
    assert skin.animations["idle"].spec.durations[0] == pytest.approx(0.28)
    assert skin.animations["run"].spec.durations[0] < skin.animations["walk"].spec.durations[0]


def test_load_v2_atlas(tmp_path):
    skin = load_codex_pet(make_pet(tmp_path / "v2", rows=11, extra={"spriteVersionNumber": 2}))
    assert "idle" in skin.animations


def test_anchor_at_visible_feet(tmp_path):
    skin = load_codex_pet(make_pet(tmp_path / "p", foot=190))
    ax, ay = skin.animations["idle"].anchor
    _l, top, _r, _b = skin.content_box
    img = skin.animations["idle"].frames[0]
    assert img.pixelColor(int(ax), int(ay) - 1).alpha() == 255
    assert img.pixelColor(int(ax), int(ay)).alpha() == 0
    # Hàng nhảy có đáy cao hơn -> anchor riêng cao hơn.
    assert skin.animations["jump"].anchor[1] == pytest.approx(ay - 10)


def test_resolve_directional(tmp_path):
    skin = load_codex_pet(make_pet(tmp_path / "p"))
    assert skin.resolve("walk", 1)[0] == "walk_right"
    assert skin.resolve("walk", -1)[0] == "walk_left"
    key, _anim, flipped = skin.resolve("idle", -1)
    assert key == "idle" and flipped is False


def test_resolve_manifest_skin_still_mirrors():
    skin = load_skin(Path(__file__).resolve().parent.parent / "assets" / "skins" / "default_cat")
    key, _anim, flipped = skin.resolve("walk", -1 if skin.facing == "right" else 1)
    assert key == "walk" and flipped is True


def test_bad_atlas_size(tmp_path):
    with pytest.raises(SkinError):
        load_codex_pet(make_pet(tmp_path / "p", size=(1000, 1000)))


@pytest.mark.parametrize("sheet", ["../evil.png", "/abs.png", "C:/x.png", "sub/a.png", "a.gif"])
def test_rejects_bad_sheet_path(sheet):
    with pytest.raises(SkinError):
        parse_pet_json({"id": "x", "spritesheetPath": sheet})


@pytest.mark.parametrize("pet_id", ["", "../x", "a b", "x" * 80])
def test_rejects_bad_id(pet_id):
    with pytest.raises(SkinError):
        parse_pet_json({"id": pet_id})


def test_discover_and_display_name(tmp_path):
    make_pet(tmp_path / "root" / "a", pet_id="alpha", name="Alpha Cat")
    (tmp_path / "root" / "broken").mkdir()
    (tmp_path / "root" / "broken" / "pet.json").write_text("{bad", encoding="utf-8")
    found = discover_skins(tmp_path / "root")
    assert list(found) == ["codex-alpha"]
    assert skin_display_name(found["codex-alpha"]) == "Alpha Cat"
    assert load_skin(found["codex-alpha"]).id == "codex-alpha"


def test_import_folder_copies_only_needed(tmp_path):
    src = make_pet(tmp_path / "src", pet_id="fold")
    (src / "junk.exe").write_bytes(b"x")
    skin = import_codex_folder(src, tmp_path / "dest")
    assert skin.path == tmp_path / "dest" / "fold"
    assert sorted(p.name for p in skin.path.iterdir()) == ["pet.json", "spritesheet.png"]


def _zip_from(pet_dir: Path, zip_path: Path, prefix="", extra=None) -> Path:
    with zipfile.ZipFile(zip_path, "w") as zf:
        for f in pet_dir.iterdir():
            zf.write(f, prefix + f.name)
        for name, data in (extra or {}).items():
            zf.writestr(name, data)
    return zip_path


@pytest.mark.parametrize("prefix", ["", "pack/"])
def test_import_zip(tmp_path, prefix):
    src = make_pet(tmp_path / "src", pet_id="zipped")
    z = _zip_from(src, tmp_path / "p.codex-pet.zip", prefix, extra={prefix + "readme.txt": "hi"})
    skin = import_codex_zip(z, tmp_path / "dest")
    assert skin.id == "codex-zipped"
    assert sorted(p.name for p in skin.path.iterdir()) == ["pet.json", "spritesheet.png"]
    # Nhập lại đè bản cũ, không lỗi.
    assert import_codex_zip(z, tmp_path / "dest").id == "codex-zipped"


def test_import_zip_rejects_traversal(tmp_path):
    src = make_pet(tmp_path / "src", pet_id="evil")
    z = _zip_from(src, tmp_path / "e.zip", "../../")
    with pytest.raises(SkinError):
        import_codex_zip(z, tmp_path / "dest")
    assert not (tmp_path / "pet.json").exists()


def test_import_zip_rejects_garbage(tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    with pytest.raises(SkinError):
        import_codex_zip(bad, tmp_path / "dest")
    with zipfile.ZipFile(tmp_path / "empty.zip", "w") as zf:
        zf.writestr("hello.txt", "x")
    with pytest.raises(SkinError):
        import_codex_zip(tmp_path / "empty.zip", tmp_path / "dest")


def test_codex_home_env(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    assert codex_home_pets_dir() == tmp_path / "pets"


REAL_PETS = Path.home() / ".codex" / "pets"


@pytest.mark.skipif(not REAL_PETS.is_dir(), reason="máy không có pet Codex")
def test_real_codex_pets_load():
    found = {k: v for k, v in discover_skins(REAL_PETS).items()}
    assert found
    for path in found.values():
        skin = load_skin(path)
        assert skin.animations["idle"].frames
