"""What a download is doing right now, and how to say it.

A `Step` is also the plain text of the message, so places that only show a line
of text need nothing else; app/download_dialog.py reads the numbers for its bar.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path

MB = 1024 * 1024


class Cancelled(Exception):
    """Raised by a progress callback to stop a download. Not an OSError, so it is
    never taken for a network problem and tried again."""


class Step(str):
    title: str  # "Downloading Parakeet v3"
    part: str  # "Step 1 of 2", or ""
    done: int  # bytes
    total: int  # bytes, 0 when unknown
    installing: bool


Progress = Callable[[Step], object]


def _step(text: str, title: str, part: str, done: int, total: int, installing: bool) -> Step:
    step = Step(text)
    step.title, step.part, step.installing = title, part, installing
    step.done, step.total = min(done, total), total
    return step


def downloading(label: str, done: int, total: int, part: str = "") -> Step:
    percent = min(100, done * 100 // total) if total else 0
    title = f"Downloading {label}"
    text = f"{title}... {percent}% ({done // MB} of {total // MB} MB)"
    return _step(text, title, part, done, total, False)


def installing(label: str, done: int = 0, total: int = 0, part: str = "") -> Step:
    title = f"Installing {label}"
    return _step(f"{title}... this takes a minute", title, part, done, total, True)


def part(number: int, count: int) -> str:
    return f"Step {number} of {count}"


class ReadCounter(io.FileIO):
    """A file that reports how far it has been read, for the progress of an unpack."""

    def __init__(self, path: Path, on_read: Callable[[int], object]) -> None:
        super().__init__(path, "rb")
        self._on_read = on_read

    def read(self, size: int = -1) -> bytes | None:
        data = super().read(size)
        self._on_read(self.tell())
        return data

    def readinto(self, buffer) -> int | None:  # noqa: ANN001
        count = super().readinto(buffer)
        self._on_read(self.tell())
        return count


def duration(seconds: float) -> str:
    if seconds < 10:
        return "a few seconds"
    if seconds < 55:
        return f"about {round(seconds / 10) * 10} seconds"
    minutes = max(1, round(seconds / 60))
    if minutes < 90:
        return f"about {minutes} minute{'s' if minutes > 1 else ''}"
    return f"about {round(minutes / 60)} hours"


def expected_time(size_mb: float) -> str:
    """For the question before a download: 10 MB a second down to 1 MB a second."""
    fast, slow = (duration(size_mb / speed).removeprefix("about ") for speed in (10, 1))
    if fast == slow:
        return f"That usually takes {fast}."
    return f"That can take from {fast} to {slow}, depending on your internet."
