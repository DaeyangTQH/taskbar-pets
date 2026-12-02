"""Entry point của Taskbar Pets."""

from __future__ import annotations

import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler

from pet import APP_DISPLAY_NAME, APP_NAME, __version__
from pet.migrate import migrate_user_data
from pet.paths import (
    bundled_skins_dir,
    is_frozen,
    legacy_user_data_dir,
    log_dir,
    resource_dir,
    settings_path,
    user_data_dir,
    user_skins_dir,
)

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


def show_fatal(message: str) -> None:
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        _app = QApplication.instance() or QApplication(sys.argv)
        QMessageBox.critical(None, APP_DISPLAY_NAME, message)
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    try:
        migrated = migrate_user_data(user_data_dir(), legacy_user_data_dir())
        migrate_error = None
    except OSError as exc:
        migrated, migrate_error = None, exc
    setup_logging()
    log.info("%s %s khởi động (frozen=%s)", APP_NAME, __version__, is_frozen())
    if migrated:
        log.info("Đã chuyển dữ liệu cũ (%s): %s -> %s", migrated, legacy_user_data_dir(), user_data_dir())
    if migrate_error:
        log.error("Không chuyển được dữ liệu cũ từ %s: %s", legacy_user_data_dir(), migrate_error)

    from pet import platform_windows as plat

    if plat.migrate_autostart():
        log.info("Đã chuyển mục khởi động cùng Windows sang tên mới")

    def excepthook(exc_type, exc, tb):
        log.critical("Lỗi không xử lý:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = excepthook

    from PySide6.QtCore import QLockFile
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from pet.codex import codex_home_pets_dir, imported_pets_dir
    from pet.i18n import set_language, tr
    from pet.settings import load_settings
    from pet.skins import SkinError
    from pet.window import PetWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(QIcon(str(resource_dir() / "assets" / "icon.ico")))

    settings = load_settings(settings_path())
    log.info("Ngôn ngữ giao diện: %s", set_language(settings.language))

    user_data_dir().mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(user_data_dir() / "instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(200):
        log.info("Đã có một pet đang chạy, thoát.")
        show_fatal(tr("dlg.already_running"))
        return 0

    try:
        window = PetWindow(
            settings,
            settings_path(),
            skin_roots=[bundled_skins_dir(), user_skins_dir(), codex_home_pets_dir(), imported_pets_dir()],
            user_skins=user_skins_dir(),
        )
    except (SkinError, ImportError, OSError) as exc:
        log.exception("Không khởi động được")
        show_fatal(tr("dlg.start_failed", error=exc, log_dir=log_dir()))
        return 1

    app.aboutToQuit.connect(window.quit)
    window.start()
    code = app.exec()
    lock.unlock()
    log.info("Thoát (code=%s)", code)
    return code


if __name__ == "__main__":
    sys.exit(main())
