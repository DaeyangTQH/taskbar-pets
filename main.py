"""Entry point của Desktop Pet."""

from __future__ import annotations

import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler

from pet import APP_DISPLAY_NAME, APP_NAME, __version__
from pet.paths import bundled_skins_dir, is_frozen, log_dir, resource_dir, settings_path, user_data_dir, user_skins_dir

log = logging.getLogger(APP_NAME)


def setup_logging() -> None:
    handlers: list[logging.Handler] = []
    try:
        log_dir().mkdir(parents=True, exist_ok=True)
        handlers.append(
            RotatingFileHandler(log_dir() / "desktop_pet.log", maxBytes=512_000, backupCount=2, encoding="utf-8")
        )
    except OSError:
        pass
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


def ensure_default_assets() -> None:
    """Khi chạy từ source mà chưa có sprite, tự sinh bằng Pillow."""
    if (bundled_skins_dir() / "default_cat" / "manifest.json").is_file() or is_frozen():
        return
    log.info("Chưa có asset mặc định, đang tạo bằng scripts/generate_assets.py …")
    sys.path.insert(0, str(resource_dir() / "scripts"))
    import generate_assets  # noqa: PLC0415

    generate_assets.generate(resource_dir() / "assets")


def show_fatal(message: str) -> None:
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        _app = QApplication.instance() or QApplication(sys.argv)
        QMessageBox.critical(None, APP_DISPLAY_NAME, message)
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    setup_logging()
    log.info("%s %s khởi động (frozen=%s)", APP_NAME, __version__, is_frozen())

    def excepthook(exc_type, exc, tb):
        log.critical("Lỗi không xử lý:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = excepthook

    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication

    from pet.codex import codex_home_pets_dir, imported_pets_dir
    from pet.settings import load_settings
    from pet.skins import SkinError
    from pet.window import PetWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setQuitOnLastWindowClosed(False)

    user_data_dir().mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(user_data_dir() / "instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(200):
        log.info("Đã có một pet đang chạy, thoát.")
        show_fatal("Mèo đang chạy rồi! Chuột phải vào mèo hoặc biểu tượng ở khay hệ thống để điều khiển.")
        return 0

    try:
        ensure_default_assets()
        settings = load_settings(settings_path())
        window = PetWindow(
            settings,
            settings_path(),
            skin_roots=[bundled_skins_dir(), user_skins_dir(), codex_home_pets_dir(), imported_pets_dir()],
            user_skins=user_skins_dir(),
        )
    except (SkinError, ImportError, OSError) as exc:
        log.exception("Không khởi động được")
        show_fatal(f"Không khởi động được Desktop Pet:\n{exc}\n\nXem log tại:\n{log_dir()}")
        return 1

    app.aboutToQuit.connect(window.quit)
    window.start()
    code = app.exec()
    lock.unlock()
    log.info("Thoát (code=%s)", code)
    return code


if __name__ == "__main__":
    sys.exit(main())
