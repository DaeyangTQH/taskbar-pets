"""Bong bóng thoại: cửa sổ trong suốt riêng nằm trên đầu pet, chuột bấm xuyên qua."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import platform_windows as plat

MAX_TEXT_WIDTH = 220
PADDING_X, PADDING_Y = 10, 7
RADIUS = 9
TAIL_W, TAIL_H = 12, 9
MARGIN = 2  # chừa cho viền khỏi bị cắt
FADE = 0.25


def display_seconds(text: str) -> float:
    """Thời gian hiện câu, theo độ dài để kịp đọc."""
    return min(8.0, max(3.0, 2.0 + 0.06 * len(text)))


class SpeechBubble(QWidget):
    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.font_ = QFont("Segoe UI")
        self.font_.setPixelSize(13)
        self.text = ""
        self.life = 0.0
        self.duration = 0.0
        self._text_rect = QRectF()
        self._tail_x = 0.0
        self._configured = False

    @property
    def active(self) -> bool:
        return bool(self.text)

    def say(self, text: str) -> None:
        self.text = text
        self.life = 0.0
        self.duration = display_seconds(text)
        fm = QFontMetrics(self.font_)
        flags = int(Qt.TextFlag.TextWordWrap)
        box = fm.boundingRect(QRect(0, 0, MAX_TEXT_WIDTH, 10_000), flags, text)
        w = box.width() + 2 * PADDING_X
        h = box.height() + 2 * PADDING_Y
        self._text_rect = QRectF(MARGIN + PADDING_X, MARGIN + PADDING_Y, box.width(), box.height())
        self.setFixedSize(w + 2 * MARGIN, h + TAIL_H + 2 * MARGIN)
        self.update()

    def dismiss(self) -> None:
        self.text = ""
        self.hide()

    def tick(self, dt: float) -> bool:
        """Tiến thời gian; trả về True khi bong bóng còn hiện (cần vẽ lại để mờ dần)."""
        if not self.text:
            return False
        self.life += dt
        if self.life >= self.duration:
            self.dismiss()
            return False
        self.update()
        return True

    def place(self, head_x: float, head_y: float, area: QRect) -> None:
        """Đặt mũi đuôi bong bóng ở điểm đầu pet (toạ độ màn hình), giữ cả bong bóng trong `area`."""
        if not self.text:
            return
        w, h = self.width(), self.height()
        x = round(head_x - w / 2)
        x = max(area.left(), min(x, area.left() + area.width() - w))
        y = max(area.top(), round(head_y - h))
        body_left = MARGIN + RADIUS + TAIL_W / 2
        body_right = w - MARGIN - RADIUS - TAIL_W / 2
        self._tail_x = min(max(head_x - x, body_left), body_right)
        if self.x() != x or self.y() != y:
            self.move(x, y)
        if not self.isVisible():
            self.show()
            if not self._configured:
                plat.configure_pet_window(int(self.winId()))
                self._configured = True
            plat.ensure_topmost(int(self.winId()))

    def _opacity(self) -> float:
        fade_in = self.life / FADE
        fade_out = (self.duration - self.life) / FADE
        return max(0.0, min(1.0, fade_in, fade_out))

    def paintEvent(self, _event) -> None:
        if not self.text:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(self._opacity())

        body = QRectF(MARGIN, MARGIN, self.width() - 2 * MARGIN, self.height() - TAIL_H - 2 * MARGIN)
        path = QPainterPath()
        path.addRoundedRect(body, RADIUS, RADIUS)
        tail = QPainterPath()
        tail.moveTo(self._tail_x - TAIL_W / 2, body.bottom() - 1)
        tail.lineTo(self._tail_x, body.bottom() + TAIL_H)
        tail.lineTo(self._tail_x + TAIL_W / 2, body.bottom() - 1)
        tail.closeSubpath()
        path = path.united(tail)

        painter.setPen(QPen(QColor(60, 50, 70), 1.5))
        painter.setBrush(QColor(255, 253, 247))
        painter.drawPath(path)

        painter.setFont(self.font_)
        painter.setPen(QColor(40, 35, 50))
        painter.drawText(self._text_rect, int(Qt.TextFlag.TextWordWrap), self.text)
        painter.end()
