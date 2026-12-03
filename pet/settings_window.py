"""Cửa sổ Cài đặt, mở từ icon ở khay hệ thống. Mọi thay đổi áp dụng ngay."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import APP_DISPLAY_NAME
from . import i18n
from . import platform_windows as plat
from .codex import ID_PREFIX as CODEX_ID_PREFIX
from .i18n import tr
from .settings import SIZE_CHOICES, SPEECH_CHOICES, SPEED_CHOICES
from .skins import skin_display_name

if TYPE_CHECKING:
    from .window import PetWindow


class SettingsWindow(QWidget):
    def __init__(self, pet_window: PetWindow):
        super().__init__(None)
        self.pet_window = pet_window
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, False)
        self.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint, False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self._root = QVBoxLayout(self)
        self._root.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        self._content: QWidget | None = None

    def open(self) -> None:
        self.refresh()
        self.show()
        self.raise_()
        self.activateWindow()

    def refresh(self) -> None:
        """Dựng lại toàn bộ nội dung theo cấu hình và ngôn ngữ hiện tại."""
        if self._content is not None:
            self._root.removeWidget(self._content)
            self._content.hide()
            self._content.setParent(None)
            self._content.deleteLater()
        self._content = self._build()
        self._root.addWidget(self._content)
        self.setWindowTitle(f"{APP_DISPLAY_NAME} — {tr('settings.title')}")

    def _build(self) -> QWidget:
        pw = self.pet_window
        s = pw.settings
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)

        # Skin
        skin_box = QGroupBox(tr("settings.skin"))
        skin_layout = QVBoxLayout(skin_box)
        self.skin_combo = QComboBox()
        skins = pw.available_skins()
        codex_ids = [sid for sid in skins if sid.startswith(CODEX_ID_PREFIX)]
        for skin_id, path in skins.items():
            if skin_id not in codex_ids:
                self.skin_combo.addItem(skin_display_name(path) or skin_id, skin_id)
        if codex_ids:
            self.skin_combo.insertSeparator(self.skin_combo.count())
            for skin_id in codex_ids:
                name = skin_display_name(skins[skin_id]) or skin_id
                self.skin_combo.addItem(f"{name} ({tr('menu.codex_section')})", skin_id)
        self.skin_combo.setCurrentIndex(max(0, self.skin_combo.findData(pw.skin.id)))
        self.skin_combo.activated.connect(self._on_skin)
        skin_layout.addWidget(self.skin_combo)

        buttons = QGridLayout()
        for i, (key, slot) in enumerate(
            (
                ("menu.import_codex_zip", pw.import_codex_package),
                ("menu.import_folder", pw.import_skin_folder),
                ("menu.open_codex_pets", pw.open_codex_pets),
                ("menu.open_user_skins", pw.open_user_skins),
            )
        ):
            btn = QPushButton(tr(key))
            btn.setMinimumWidth(btn.sizeHint().width() + 16)
            btn.clicked.connect(lambda _c=False, f=slot: self._run_and_refresh(f))
            buttons.addWidget(btn, i // 2, i % 2)
        skin_layout.addLayout(buttons)
        layout.addWidget(skin_box)

        # Hiển thị & hành vi
        form_box = QGroupBox(tr("settings.general"))
        form = QFormLayout(form_box)

        self.size_combo = QComboBox()
        for size in SIZE_CHOICES:
            self.size_combo.addItem(f"{size} px", size)
        self.size_combo.setCurrentIndex(max(0, self.size_combo.findData(s.size_px)))
        self.size_combo.activated.connect(lambda _i: pw.set_size(self.size_combo.currentData()))
        form.addRow(tr("menu.size"), self.size_combo)

        self.speed_combo = QComboBox()
        for speed in SPEED_CHOICES:
            self.speed_combo.addItem(f"{speed:g}x", speed)
        self.speed_combo.setCurrentIndex(max(0, self.speed_combo.findData(s.speed_multiplier)))
        self.speed_combo.activated.connect(lambda _i: pw.set_speed(self.speed_combo.currentData()))
        form.addRow(tr("menu.speed"), self.speed_combo)

        self.lang_combo = QComboBox()
        self.lang_combo.addItem(tr("menu.language_auto"), i18n.AUTO)
        for code, label in i18n.LANGUAGES.items():
            self.lang_combo.addItem(label, code)
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(s.language)))
        self.lang_combo.activated.connect(self._on_language)
        form.addRow(tr("menu.language"), self.lang_combo)

        self.cross_check = QCheckBox(tr("menu.cross_screens"))
        self.cross_check.setChecked(s.cross_screens)
        self.cross_check.setEnabled(len(QGuiApplication.screens()) > 1)
        self.cross_check.toggled.connect(pw.set_cross_screens)
        form.addRow(self.cross_check)

        self.speech_combo = QComboBox()
        for choice in SPEECH_CHOICES:
            self.speech_combo.addItem(tr(f"speech.{choice}"), choice)
        self.speech_combo.setCurrentIndex(max(0, self.speech_combo.findData(s.speech_frequency)))
        self.speech_combo.activated.connect(lambda _i: pw.set_speech(self.speech_combo.currentData()))
        speech_row = QHBoxLayout()
        speech_row.addWidget(self.speech_combo, 1)
        edit_quotes = QPushButton(tr("menu.edit_quotes"))
        edit_quotes.clicked.connect(pw.open_quotes_editor)
        speech_row.addWidget(edit_quotes)
        form.addRow(tr("menu.speech"), speech_row)

        self.music_check = QCheckBox(tr("menu.announce_music"))
        self.music_check.setChecked(s.announce_music)
        self.music_check.toggled.connect(pw.set_announce_music)
        form.addRow(self.music_check)

        self.autostart_check = QCheckBox(tr("menu.autostart"))
        self.autostart_check.setChecked(s.autostart)
        self.autostart_check.setEnabled(plat.IS_WINDOWS)
        self.autostart_check.clicked.connect(self._on_autostart)
        form.addRow(self.autostart_check)
        layout.addWidget(form_box)

        footer = QHBoxLayout()
        footer.addStretch(1)
        close = QPushButton(tr("settings.close"))
        close.setDefault(True)
        close.clicked.connect(self.close)
        footer.addWidget(close)
        layout.addLayout(footer)
        return content

    def _on_skin(self, _index: int) -> None:
        self.pet_window.set_skin(self.skin_combo.currentData())
        self.skin_combo.setCurrentIndex(max(0, self.skin_combo.findData(self.pet_window.skin.id)))

    def _on_language(self, _index: int) -> None:
        self.pet_window.set_language(self.lang_combo.currentData())
        self.refresh()

    def _on_autostart(self, checked: bool) -> None:
        self.pet_window.set_autostart(checked)
        self.autostart_check.setChecked(self.pet_window.settings.autostart)

    def _run_and_refresh(self, action) -> None:
        action()
        if self.isVisible():
            self.refresh()
