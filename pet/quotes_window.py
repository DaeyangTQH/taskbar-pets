"""Cửa sổ sửa câu nói của người dùng, mở từ Cài đặt. Nội dung tự lưu khi ngừng gõ."""

from __future__ import annotations

import random
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import APP_DISPLAY_NAME
from .i18n import tr
from .quotes import MAX_QUOTE_LENGTH, file_signature, parse_user_text, read_user_text, write_user_text

if TYPE_CHECKING:
    from .window import PetWindow

SCOPE_ALL = "all"
SCOPE_PET = "pet"
AUTOSAVE_MS = 700


class QuotesWindow(QWidget):
    def __init__(self, pet_window: PetWindow):
        super().__init__(None)
        self.pet_window = pet_window
        self.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint, False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self._path: Path | None = None
        self._loaded_sig: tuple[int, int] | None = None
        self._dirty = False

        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(AUTOSAVE_MS)
        self._autosave.timeout.connect(self.save)

        root = QVBoxLayout(self)
        scope_row = QHBoxLayout()
        self.scope_label = QLabel()
        self.scope_combo = QComboBox()
        self.scope_combo.activated.connect(self._on_scope)
        scope_row.addWidget(self.scope_label)
        scope_row.addWidget(self.scope_combo, 1)
        root.addLayout(scope_row)

        self.editor = QPlainTextEdit()
        self.editor.setMinimumSize(440, 260)
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.editor.textChanged.connect(self._on_text_changed)
        root.addWidget(self.editor)

        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: palette(placeholder-text);")
        root.addWidget(self.hint)
        self.status = QLabel()
        root.addWidget(self.status)

        self.only_mine = QCheckBox()
        self.only_mine.toggled.connect(self.pet_window.set_only_my_quotes)
        root.addWidget(self.only_mine)

        buttons = QHBoxLayout()
        self.open_button = QPushButton()
        self.open_button.clicked.connect(self.open_file)
        self.try_button = QPushButton()
        self.try_button.clicked.connect(self.try_saying)
        self.close_button = QPushButton()
        self.close_button.setDefault(True)
        self.close_button.clicked.connect(self.close)
        buttons.addWidget(self.open_button)
        buttons.addWidget(self.try_button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        root.addLayout(buttons)

    # ------------------------------------------------------------------ setup
    def open(self) -> None:
        self.retranslate()
        self._load()
        self.show()
        self.raise_()
        self.activateWindow()

    def refresh(self) -> None:
        """Lưu rồi dựng lại theo skin / ngôn ngữ hiện tại (khi chúng đổi lúc cửa sổ đang mở)."""
        self.save()
        self.retranslate()
        self._load()

    def retranslate(self) -> None:
        pw = self.pet_window
        self.setWindowTitle(f"{APP_DISPLAY_NAME} — {tr('quotes.title')}")
        self.scope_label.setText(tr("quotes.scope"))
        current = self.scope_combo.currentData() or SCOPE_ALL
        self.scope_combo.clear()
        self.scope_combo.addItem(tr("quotes.scope_all"), SCOPE_ALL)
        self.scope_combo.addItem(tr("quotes.scope_pet", name=pw.skin.name), SCOPE_PET)
        self.scope_combo.setCurrentIndex(max(0, self.scope_combo.findData(current)))
        self.editor.setPlaceholderText(tr("quotes.placeholder"))
        self.hint.setText(tr("quotes.hint", max=MAX_QUOTE_LENGTH))
        self.only_mine.blockSignals(True)
        self.only_mine.setText(tr("quotes.only_mine"))
        self.only_mine.setChecked(pw.settings.only_my_quotes)
        self.only_mine.blockSignals(False)
        self.open_button.setText(tr("quotes.open_file"))
        self.try_button.setText(tr("quotes.try"))
        self.close_button.setText(tr("settings.close"))

    def current_path(self) -> Path:
        library = self.pet_window.quotes
        return library.all_path if self.scope_combo.currentData() == SCOPE_ALL else library.pet_path()

    # ------------------------------------------------------------ load / save
    def _load(self) -> None:
        self._path = self.current_path()
        self.editor.blockSignals(True)
        self.editor.setPlainText(read_user_text(self._path))
        self.editor.blockSignals(False)
        self._loaded_sig = file_signature(self._path)
        self._dirty = False
        self._update_status()

    def save(self) -> bool:
        self._autosave.stop()
        if not self._dirty or self._path is None:
            return True
        try:
            write_user_text(self._path, self.editor.toPlainText())
        except OSError as exc:
            QMessageBox.warning(self, APP_DISPLAY_NAME, tr("quotes.save_failed", error=exc))
            return False
        self._loaded_sig = file_signature(self._path)
        self._dirty = False
        self._update_status(saved=True)
        return True

    def _on_text_changed(self) -> None:
        self._dirty = True
        self._update_status()
        self._autosave.start()

    def _on_scope(self, _index: int) -> None:
        self.save()
        self._load()

    def _update_status(self, saved: bool = False) -> None:
        quotes, too_long = parse_user_text(self.editor.toPlainText())
        parts = [tr("quotes.count", count=len(quotes))]
        if too_long:
            parts.append(tr("quotes.too_long", count=too_long, max=MAX_QUOTE_LENGTH))
        if saved:
            parts.append(tr("quotes.saved"))
        self.status.setText(" · ".join(parts))

    # ---------------------------------------------------------------- actions
    def open_file(self) -> None:
        if not self.save():
            return
        path = self.current_path()
        if not path.is_file():
            try:
                write_user_text(path, tr("quotes.file_header"))
            except OSError as exc:
                QMessageBox.warning(self, APP_DISPLAY_NAME, tr("quotes.save_failed", error=exc))
                return
            self._load()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def try_saying(self) -> None:
        self.save()
        quotes, _ = parse_user_text(self.editor.toPlainText())
        self.pet_window.say(random.choice(quotes) if quotes else None)

    # ----------------------------------------------------------------- events
    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        # Quay lại sau khi sửa bằng trình soạn thảo ngoài: nạp lại nếu file đã đổi.
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow() and not self._dirty:
            if self._path is not None and file_signature(self._path) != self._loaded_sig:
                self._load()

    def closeEvent(self, event) -> None:
        self.save()
        super().closeEvent(event)
