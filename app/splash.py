"""The start-up banner: a card in the middle of the screen that says
VoxScribe is starting, then that it is ready and which key to hold.

Asked for by a Pro buyer (2026-12-02): the old cue, a small tray balloon at
the bottom, was too brief to notice. The banner stays at least a few seconds,
switches to "Ready" when the speech model has loaded, then fades. A click
closes it. It never takes focus, so typing in another app is not interrupted.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.motion import animations_enabled

MIN_SHOW_SECONDS = 3.0
READY_HOLD_MS = 3500
# A slow first model download: say how to reach the app, then step aside.
GIVE_UP_MS = 25000


class StartupBanner(QWidget):
    def __init__(self, icon: QIcon, hotkey: str) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._hotkey = hotkey.upper()
        self._shown_at = 0.0
        self._closing = False

        card = QFrame(self)
        card.setObjectName("startupCard")
        card.setStyleSheet(
            theme.t(
                "#startupCard { background: #1b1d27; border: 1px solid #2b2e3b;"
                " border-radius: 16px; }"
            )
        )
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(40)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 140))
        card.setGraphicsEffect(shadow)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addWidget(card)

        row = QHBoxLayout(card)
        row.setContentsMargins(24, 20, 28, 20)
        row.setSpacing(16)
        logo = QLabel()
        logo.setPixmap(icon.pixmap(48, 48))
        row.addWidget(logo, 0, Qt.AlignmentFlag.AlignVCenter)

        text = QVBoxLayout()
        text.setSpacing(4)
        title = QLabel("VoxScribe")
        title.setStyleSheet(
            f"color: {theme.hx('#eceef4')}; font-size: 20px; font-weight: 700;"
        )
        self._line = QLabel()
        self._line.setStyleSheet(f"color: {theme.hx('#8b8d9c')}; font-size: 14px;")
        self._hint = QLabel("It keeps running in the tray, next to the clock.")
        self._hint.setStyleSheet(f"color: {theme.hx('#5c5e6c')}; font-size: 12px;")
        text.addWidget(title)
        text.addWidget(self._line)
        text.addWidget(self._hint)
        row.addLayout(text)

        self.set_loading()
        self._give_up = QTimer(self)
        self._give_up.setSingleShot(True)
        self._give_up.timeout.connect(self._on_give_up)

    def set_loading(self, detail: str = "Loading the speech model...") -> None:
        self._line.setText(f"Starting up. {detail}")
        self._line.setStyleSheet(f"color: {theme.hx('#8b8d9c')}; font-size: 14px;")
        self.adjustSize()

    def show_centered(self) -> None:
        self.adjustSize()
        screen = QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.move(
                area.center().x() - self.width() // 2,
                # Upper part of the screen, clear of the window's middle.
                area.top() + area.height() // 5,
            )
        self._shown_at = time.monotonic()
        self.show()
        self._give_up.start(GIVE_UP_MS)

    def set_ready(self) -> None:
        self._give_up.stop()
        self._line.setText(f"Ready. Hold {self._hotkey} anywhere to dictate.")
        self._line.setStyleSheet(
            f"color: {theme.hx('#3ecf8e')}; font-size: 14px; font-weight: 600;"
        )
        self.adjustSize()
        left_ms = int(max(0.0, MIN_SHOW_SECONDS - (time.monotonic() - self._shown_at)) * 1000)
        QTimer.singleShot(left_ms + READY_HOLD_MS, self.dismiss)

    def set_failed(self) -> None:
        self._give_up.stop()
        self._line.setText("The speech model did not load. Open VoxScribe to retry.")
        self._line.setStyleSheet(f"color: {theme.hx('#ef5b5b')}; font-size: 14px;")
        self.adjustSize()
        QTimer.singleShot(6000, self.dismiss)

    def _on_give_up(self) -> None:
        self._line.setText("Still loading. VoxScribe will be ready shortly.")
        self.adjustSize()
        QTimer.singleShot(5000, self.dismiss)

    def dismiss(self) -> None:
        if self._closing:
            return
        self._closing = True
        if not animations_enabled():
            self.close()
            return
        fade = QPropertyAnimation(self, b"windowOpacity", self)
        fade.setDuration(400)
        fade.setStartValue(1.0)
        fade.setEndValue(0.0)
        fade.finished.connect(self.close)
        fade.start()

    def mousePressEvent(self, event) -> None:  # noqa: N802, ANN001
        self.dismiss()
