"""Chuỗi giao diện đa ngôn ngữ. Gọi `tr(key, **kwargs)` để lấy chuỗi theo ngôn ngữ hiện tại."""

from __future__ import annotations

from typing import Any

LANGUAGES = {"en": "English", "vi": "Tiếng Việt"}
AUTO = "auto"
FALLBACK = "en"

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        # Menu
        "menu.sleep": "Sleep",
        "menu.wake": "Wake up",
        "menu.size": "Size",
        "menu.speed": "Speed",
        "menu.codex_section": "Codex pets",
        "menu.import_folder": "Import skin from folder…",
        "menu.import_codex_zip": "Import Codex pet (.zip)…",
        "menu.open_user_skins": "Open my skins folder",
        "menu.open_codex_pets": "Open Codex pets folder",
        "menu.cross_screens": "Walk to other screens",
        "menu.speech": "Talking",
        "speech.off": "Off",
        "speech.rare": "Rarely (10–20 min)",
        "speech.sometimes": "Sometimes (3–8 min)",
        "speech.often": "Often (1–3 min)",
        "menu.edit_quotes": "Edit lines…",
        "menu.announce_music": "Say which song is playing",
        "music.playing": "♪ Now playing: {track}",
        "music.stopped.1": "Hey, where did the music go?",
        "music.stopped.2": "Music's off? I was enjoying that.",
        "music.stopped.3": "So quiet now… play something else?",
        # Quotes window
        "quotes.title": "What the pet says",
        "quotes.scope": "Lines for:",
        "quotes.scope_all": "All pets",
        "quotes.scope_pet": "Only {name}",
        "quotes.placeholder": "One line per quote, for example:\nTime for a coffee break!\nYou've got this.",
        "quotes.hint": "One line per quote, up to {max} characters. Lines starting with # are ignored. "
        "Your lines are said in any language and are mixed with the built-in ones.",
        "quotes.count": "{count} lines",
        "quotes.too_long": "{count} longer than {max} characters will be skipped",
        "quotes.saved": "Saved",
        "quotes.only_mine": "Only say my lines (built-in lines are used while I have none)",
        "quotes.open_file": "Open file",
        "quotes.try": "Try it",
        "quotes.save_failed": "Could not save the lines:\n{error}",
        "quotes.file_header": "# One line per quote. Lines starting with # are ignored.\n# Save the file and the pet uses the new lines right away.",
        "menu.pause": "Pause",
        "menu.resume": "Resume",
        "menu.autostart": "Start with Windows",
        "menu.language": "Language",
        "menu.language_auto": "Auto (Windows language)",
        "menu.quit": "Quit",
        "tray.recall": "Bring pet back to the main screen",
        "tray.settings": "Settings…",
        # Settings window
        "settings.title": "Settings",
        "settings.skin": "Skin",
        "settings.general": "General",
        "settings.close": "Close",
        # Dialogs
        "dlg.already_running": "The pet is already running! Open Settings from its icon in the system tray.",
        "dlg.start_failed": "Could not start Taskbar Pets:\n{error}\n\nSee the log at:\n{log_dir}",
        "dlg.skin_failed": "Cannot use skin '{skin}':\n{error}",
        "dlg.import_failed": "Could not import the skin:\n{error}",
        "dlg.imported": "Imported and switched to skin '{name}'.",
        "dlg.choose_folder": "Choose a skin folder (containing manifest.json or pet.json)",
        "dlg.choose_codex_zip": "Choose a Codex pet package",
        "dlg.codex_zip_filter": "Codex pet (*.zip)",
        "dlg.import_codex_failed": "Could not import the Codex pet:\n{error}",
        "dlg.imported_codex": "Imported and switched to pet '{name}'.",
        "dlg.autostart_failed": "Could not change the startup option:\n{error}",
        # Errors
        "err.no_skin_loaded": "No skin could be loaded.",
        "err.skin_not_found": "Skin not found",
        "err.windows_only": "Only supported on Windows",
        "err.registry_mismatch": "The registry did not reflect the change",
        "err.pair": "'{name}' must be an array of 2 numbers",
        "err.manifest_object": "manifest.json must be an object",
        "err.manifest_id": "Invalid 'id' (letters, digits, '_' or '-' only)",
        "err.frame_size": "'frame_size' is out of range",
        "err.animations_object": "'animations' must be an object",
        "err.animation_config": "Invalid configuration for animation '{anim}'",
        "err.fps_range": "fps of '{anim}' must be between 0.5 and 60",
        "err.facing": "'facing' must be 'left' or 'right'",
        "err.manifest_missing": "manifest.json not found in {path}",
        "err.manifest_broken": "manifest.json is broken: {error}",
        "err.too_many_frames": "'{anim}' has too many frames (> {max})",
        "err.png_unreadable": "Cannot read PNG image: {file} ({anim})",
        "err.frame_size_mismatch": "{anim}/{file} is {w}x{h}, expected {fw}x{fh}",
        "err.required_animation": "Skin '{skin}' is missing required animation '{anim}'",
        "err.petjson_object": "pet.json must be an object",
        "err.petjson_id": "Invalid 'id' in pet.json",
        "err.sheet_path": "'spritesheetPath' must be a file name next to pet.json",
        "err.sheet_type": "The spritesheet must be .webp or .png",
        "err.sprite_version": "spriteVersionNumber {version} is not supported",
        "err.petjson_missing": "pet.json not found in {path}",
        "err.petjson_broken": "pet.json is broken: {error}",
        "err.image_missing": "Image file {file} not found",
        "err.image_too_large": "The image file is too large",
        "err.image_unreadable": "Cannot read image {file}",
        "err.atlas_size": "Atlas size {w}x{h} is not a Codex size (1536x1872 or 1536x2288)",
        "err.idle_empty": "The idle row of the atlas is empty",
        "err.zip_open": "Cannot open the zip file: {error}",
        "err.zip_too_many": "The zip file contains too many files",
        "err.zip_too_large": "The zip file is too large when extracted",
        "err.zip_one_petjson": "The zip file must contain exactly one pet.json",
        "err.zip_structure": "Invalid zip file structure",
        "err.zip_missing_sheet": "The zip file is missing {file}",
    },
    "vi": {
        "menu.sleep": "Ngủ",
        "menu.wake": "Đánh thức",
        "menu.size": "Kích thước",
        "menu.speed": "Tốc độ",
        "menu.codex_section": "Pet Codex",
        "menu.import_folder": "Nhập skin từ thư mục…",
        "menu.import_codex_zip": "Nhập pet Codex (.zip)…",
        "menu.open_user_skins": "Mở thư mục skin của tôi",
        "menu.open_codex_pets": "Mở thư mục pet Codex",
        "menu.cross_screens": "Đi sang màn hình khác",
        "menu.speech": "Nói chuyện",
        "speech.off": "Tắt",
        "speech.rare": "Hiếm (10–20 phút)",
        "speech.sometimes": "Thỉnh thoảng (3–8 phút)",
        "speech.often": "Thường xuyên (1–3 phút)",
        "menu.edit_quotes": "Sửa câu nói…",
        "menu.announce_music": "Nói bài nhạc đang phát",
        "music.playing": "♪ Đang phát: {track}",
        "music.stopped.1": "Ơ, sao tắt nhạc rồi?",
        "music.stopped.2": "Tắt nhạc rồi à? Đang nghe hay mà.",
        "music.stopped.3": "Im ắng quá… bật bài khác đi?",
        "quotes.title": "Câu nói của pet",
        "quotes.scope": "Câu nói cho:",
        "quotes.scope_all": "Mọi pet",
        "quotes.scope_pet": "Chỉ {name}",
        "quotes.placeholder": "Mỗi dòng một câu, ví dụ:\nĐến giờ uống cà phê rồi!\nBạn làm được mà.",
        "quotes.hint": "Mỗi dòng một câu, tối đa {max} ký tự. Dòng bắt đầu bằng # sẽ bị bỏ qua. "
        "Câu của bạn được nói ở mọi ngôn ngữ và trộn chung với câu có sẵn.",
        "quotes.count": "{count} câu",
        "quotes.too_long": "{count} dòng dài quá {max} ký tự sẽ bị bỏ qua",
        "quotes.saved": "Đã lưu",
        "quotes.only_mine": "Chỉ nói câu của tôi (khi chưa có câu nào thì dùng câu có sẵn)",
        "quotes.open_file": "Mở file",
        "quotes.try": "Nói thử",
        "quotes.save_failed": "Không lưu được câu nói:\n{error}",
        "quotes.file_header": "# Mỗi dòng một câu. Dòng bắt đầu bằng # sẽ bị bỏ qua.\n# Lưu file là pet dùng câu mới ngay.",
        "menu.pause": "Tạm dừng",
        "menu.resume": "Tiếp tục",
        "menu.autostart": "Khởi động cùng Windows",
        "menu.language": "Ngôn ngữ",
        "menu.language_auto": "Tự động (theo Windows)",
        "menu.quit": "Thoát",
        "tray.recall": "Gọi pet về giữa màn hình",
        "tray.settings": "Cài đặt…",
        "settings.title": "Cài đặt",
        "settings.skin": "Skin",
        "settings.general": "Chung",
        "settings.close": "Đóng",
        "dlg.already_running": "Pet đang chạy rồi! Mở Cài đặt từ biểu tượng của pet ở khay hệ thống.",
        "dlg.start_failed": "Không khởi động được Taskbar Pets:\n{error}\n\nXem log tại:\n{log_dir}",
        "dlg.skin_failed": "Không dùng được skin '{skin}':\n{error}",
        "dlg.import_failed": "Không nhập được skin:\n{error}",
        "dlg.imported": "Đã nhập và chuyển sang skin '{name}'.",
        "dlg.choose_folder": "Chọn thư mục skin (chứa manifest.json hoặc pet.json)",
        "dlg.choose_codex_zip": "Chọn gói pet Codex",
        "dlg.codex_zip_filter": "Pet Codex (*.zip)",
        "dlg.import_codex_failed": "Không nhập được pet Codex:\n{error}",
        "dlg.imported_codex": "Đã nhập và chuyển sang pet '{name}'.",
        "dlg.autostart_failed": "Không thay đổi được tùy chọn khởi động:\n{error}",
        "err.no_skin_loaded": "Không tải được skin nào.",
        "err.skin_not_found": "Không tìm thấy skin",
        "err.windows_only": "Chỉ hỗ trợ trên Windows",
        "err.registry_mismatch": "Registry không phản ánh thay đổi",
        "err.pair": "'{name}' phải là mảng 2 số",
        "err.manifest_object": "manifest.json phải là một object",
        "err.manifest_id": "'id' không hợp lệ (chỉ chữ, số, '_' hoặc '-')",
        "err.frame_size": "'frame_size' ngoài khoảng cho phép",
        "err.animations_object": "'animations' phải là object",
        "err.animation_config": "Cấu hình animation '{anim}' không hợp lệ",
        "err.fps_range": "fps của '{anim}' phải trong khoảng 0.5–60",
        "err.facing": "'facing' phải là 'left' hoặc 'right'",
        "err.manifest_missing": "Không thấy manifest.json trong {path}",
        "err.manifest_broken": "manifest.json lỗi: {error}",
        "err.too_many_frames": "'{anim}' có quá nhiều frame (> {max})",
        "err.png_unreadable": "Không đọc được ảnh PNG: {file} ({anim})",
        "err.frame_size_mismatch": "{anim}/{file} có kích thước {w}x{h}, cần {fw}x{fh}",
        "err.required_animation": "Skin '{skin}' thiếu animation bắt buộc '{anim}'",
        "err.petjson_object": "pet.json phải là một object",
        "err.petjson_id": "'id' trong pet.json không hợp lệ",
        "err.sheet_path": "'spritesheetPath' phải là tên file nằm cạnh pet.json",
        "err.sheet_type": "spritesheet phải là .webp hoặc .png",
        "err.sprite_version": "spriteVersionNumber {version} chưa được hỗ trợ",
        "err.petjson_missing": "Không thấy pet.json trong {path}",
        "err.petjson_broken": "pet.json lỗi: {error}",
        "err.image_missing": "Không thấy file ảnh {file}",
        "err.image_too_large": "File ảnh quá lớn",
        "err.image_unreadable": "Không đọc được ảnh {file}",
        "err.atlas_size": "Kích thước atlas {w}x{h} không đúng chuẩn Codex (1536x1872 hoặc 1536x2288)",
        "err.idle_empty": "Hàng idle của atlas đang trống",
        "err.zip_open": "Không mở được file zip: {error}",
        "err.zip_too_many": "File zip chứa quá nhiều file",
        "err.zip_too_large": "File zip quá lớn sau khi giải nén",
        "err.zip_one_petjson": "File zip phải chứa đúng một pet.json",
        "err.zip_structure": "Cấu trúc file zip không hợp lệ",
        "err.zip_missing_sheet": "File zip thiếu {file}",
    },
}

_current = FALLBACK


def system_language() -> str:
    """Ngôn ngữ giao diện của Windows nếu được hỗ trợ, ngược lại tiếng Anh."""
    try:
        from PySide6.QtCore import QLocale

        for name in QLocale.system().uiLanguages():
            code = name.split("-")[0].split("_")[0].lower()
            if code in LANGUAGES:
                return code
    except Exception:  # noqa: BLE001
        pass
    return FALLBACK


def resolve(choice: str) -> str:
    return choice if choice in LANGUAGES else system_language()


def set_language(choice: str) -> str:
    """Nhận 'auto' hoặc mã ngôn ngữ; trả về mã ngôn ngữ thực tế đang dùng."""
    global _current
    _current = resolve(choice)
    return _current


def current_language() -> str:
    return _current


def tr(key: str, **kwargs: Any) -> str:
    text = STRINGS.get(_current, {}).get(key) or STRINGS[FALLBACK].get(key) or key
    return text.format(**kwargs) if kwargs else text


def localized(value: Any, default: str | None = None) -> str | None:
    """Chọn bản dịch từ chuỗi thường hoặc dict {mã ngôn ngữ: chuỗi} (dùng cho tên skin)."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, dict):
        for code in (_current, FALLBACK, *value.keys()):
            text = value.get(code)
            if isinstance(text, str) and text.strip():
                return text.strip()
    return default
