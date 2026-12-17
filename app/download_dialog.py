"""The window shown while something optional downloads: a bar that fills, how much
is done, how fast, how long is left, and a Cancel button."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from core import progress

_SPEED_WINDOW_SEC = 10.0  # the speed is the average of this long
_WAITING_AFTER_SEC = 5.0  # no new data for this long: say so


class DownloadThread(QThread):
    """Runs one download off the UI thread. `work` takes a progress callback.
    The window reads `step`, so a fast download never floods it with signals."""

    done = Signal()
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, work: Callable, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self._work = work
        self._stop = False
        self.step: progress.Step | None = None

    def cancel(self) -> None:
        self._stop = True

    def _on_step(self, step: progress.Step) -> None:
        if self._stop:
            raise progress.Cancelled
        self.step = step

    def run(self) -> None:
        try:
            self._work(self._on_step)
        except progress.Cancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001
            if self._stop:
                self.cancelled.emit()
            else:
                self.failed.emit(str(exc))
        else:
            self.done.emit()


class DownloadMeter:
    """Turns the steps of a download into the line under the bar."""

    def __init__(self) -> None:
        self._title = ""
        self._samples: deque[tuple[float, int]] = deque()
        self._moved_at = 0.0

    def line(self, step: progress.Step, now: float) -> str:
        last = self._samples[-1][1] if self._samples else -1
        if step.title != self._title or step.done < last:
            self._title = step.title
            self._samples.clear()
            last = -1
        if step.done != last:
            self._moved_at = now
        self._samples.append((now, step.done))
        while len(self._samples) > 2 and now - self._samples[1][0] >= _SPEED_WINDOW_SEC:
            self._samples.popleft()

        if step.installing:
            return "This takes a minute and needs no internet."
        size = f"{step.done // progress.MB} of {step.total // progress.MB} MB"
        if step.total and step.done >= step.total:
            return f"{size}, checking the file..."
        if now - self._moved_at >= _WAITING_AFTER_SEC:
            return f"{size}. Waiting for your internet connection..."
        if not step.done:
            return "Connecting..."
        seconds = now - self._samples[0][0]
        speed = (step.done - self._samples[0][1]) / seconds if seconds >= 2 else 0
        if speed <= 0:
            return size
        shown = f"{speed / progress.MB:.1f} MB/s" if speed >= 0.1 * progress.MB else (
            f"{max(1, round(speed / 1024))} KB/s"
        )
        return f"{size}, {shown}, {progress.duration((step.total - step.done) / speed)} left"


class DownloadDialog(QDialog):
    def __init__(self, title: str, stylesheet: str, thread: DownloadThread, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self._thread = thread
        self._meter = DownloadMeter()
        self._over = False
        self.setWindowTitle(title)
        self.setStyleSheet(stylesheet)
        self.setWindowModality(Qt.WindowModal)
        self.setFixedWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        self.title_label = QLabel("Starting download...")
        self.title_label.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(10)
        self.bar.setStyleSheet(
            "QProgressBar { background: #1b1d27; border: 1px solid #2b2e3b; border-radius: 5px; }"
            "QProgressBar::chunk { background: #3ecf8e; border-radius: 4px; }"
        )
        self.bar.setRange(0, 1000)
        self.detail_label = QLabel("Connecting...")
        self.detail_label.setObjectName("settingsHint")
        self.detail_label.setWordWrap(True)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setMinimumHeight(32)
        self.cancel_button.setCursor(Qt.PointingHandCursor)
        self.cancel_button.setAutoDefault(False)  # Enter must not cancel by accident
        self.cancel_button.setStyleSheet(
            "QPushButton { background: #1b1d27; color: #e8eaf2; border: 1px solid #2b2e3b;"
            " border-radius: 8px; padding: 6px 18px; }"
            "QPushButton:hover, QPushButton:focus { border: 1px solid #3ecf8e; }"
            "QPushButton:disabled { color: #6b7080; }"
        )
        self.cancel_button.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.cancel_button)
        for widget in (self.title_label, self.bar, self.detail_label):
            layout.addWidget(widget)
        layout.addLayout(row)
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()

    def refresh(self) -> None:
        step = self._thread.step
        if step is None or not self.cancel_button.isEnabled():
            return
        percent = f"  {step.done * 100 // step.total}%" if step.total else ""
        prefix = f"{step.part}: " if step.part else ""
        self.title_label.setText(f"{prefix}{step.title}{percent}")
        if step.total:
            self.bar.setRange(0, 1000)
            self.bar.setValue(step.done * 1000 // step.total)
        else:
            self.bar.setRange(0, 0)  # an unpack that cannot be measured
        self.detail_label.setText(self._meter.line(step, time.monotonic()))

    def reject(self) -> None:
        """Cancel, Esc or the X: the window stays until the download has really
        stopped, so a second one can never write to the same file."""
        if self._over:
            super().reject()
            return
        self._thread.cancel()
        self.cancel_button.setEnabled(False)
        self.detail_label.setText("Cancelling...")

    def finish(self) -> None:
        self._over = True
        self._timer.stop()
        self.close()
