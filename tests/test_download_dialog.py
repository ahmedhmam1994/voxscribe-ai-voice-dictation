import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import dataclasses
import hashlib
import io
import tarfile

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from app.download_dialog import DownloadDialog, DownloadMeter, DownloadThread
from core import engines, progress

MB = progress.MB


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _line(meter, done, now, total=466):
    return meter.line(progress.downloading("Model", done * MB, total * MB), now)


def test_the_line_shows_size_speed_and_time_left():
    meter = DownloadMeter()
    assert _line(meter, 0, 0) == "Connecting..."
    _line(meter, 2, 1)
    assert _line(meter, 20, 10) == "20 of 466 MB, 2.0 MB/s, about 4 minutes left"


def test_no_new_data_says_waiting_and_recovers():
    meter = DownloadMeter()
    _line(meter, 100, 0)
    assert "Waiting" not in _line(meter, 100, 4)
    assert _line(meter, 100, 6) == "100 of 466 MB. Waiting for your internet connection..."
    assert "Waiting" not in _line(meter, 101, 7)


def test_starting_over_from_the_second_place_never_gives_a_negative_speed():
    meter = DownloadMeter()
    _line(meter, 300, 0)
    assert _line(meter, 0, 1) == "Connecting..."
    assert "-" not in _line(meter, 5, 4)


def test_a_finished_download_says_it_is_being_checked():
    assert _line(DownloadMeter(), 466, 0) == "466 of 466 MB, checking the file..."


@pytest.mark.parametrize(
    ("size_mb", "text"),
    [
        (466, "That can take from 50 seconds to 8 minutes, depending on your internet."),
        (6000, "That can take from 10 minutes to 2 hours, depending on your internet."),
    ],
)
def test_expected_time(size_mb, text):
    assert progress.expected_time(size_mb) == text


def test_the_window_shows_the_step_and_a_filling_bar(qapp):
    thread = DownloadThread(lambda report: None)
    window = DownloadDialog("Download", "", thread)
    thread.step = progress.downloading("Parakeet v3", 50 * MB, 200 * MB, progress.part(1, 2))
    window.refresh()
    assert window.title_label.text() == "Step 1 of 2: Downloading Parakeet v3  25%"
    assert (window.bar.maximum(), window.bar.value()) == (1000, 250)
    thread.step = progress.installing("Parakeet v3", 150 * MB, 200 * MB, progress.part(2, 2))
    window.refresh()
    assert window.title_label.text().startswith("Step 2 of 2: Installing Parakeet v3")
    assert window.bar.value() == 750
    assert "no internet" in window.detail_label.text()
    window.finish()


def test_esc_keeps_the_window_until_the_download_has_stopped(qapp):
    thread = DownloadThread(lambda report: None)
    window = DownloadDialog("Download", "", thread)
    window.show()
    window.reject()
    assert window.isVisible() and window.detail_label.text() == "Cancelling..."
    window.finish()
    assert not window.isVisible()


@pytest.mark.parametrize("phase", ["Downloading", "Installing"])
def test_cancel_stops_at_once_and_leaves_nothing_behind(tmp_path, monkeypatch, qapp, phase):
    monkeypatch.setattr(engines, "MODELS_DIR", tmp_path)
    base = engines.MODELS["moonshine-ar"]
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:bz2") as tar:
        for name in base.files:
            payload = os.urandom(300_000)
            info = tarfile.TarInfo(f"{base.folder}/{name}")
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    data = buffer.getvalue()
    model = dataclasses.replace(
        base, archive_bytes=len(data), sha256=hashlib.sha256(data).hexdigest()
    )
    asked = []

    def urlopen(request, timeout=0):
        asked.append(request.full_url)
        return io.BytesIO(data)

    monkeypatch.setattr(engines.model_files.urllib.request, "urlopen", urlopen)

    def work(report):
        def watched(step):
            if step.title.startswith(phase) and step.done:
                thread.cancel()
            report(step)

        engines.download(model, watched)

    thread = DownloadThread(work)
    ended = []
    thread.done.connect(lambda: ended.append("done"))
    thread.failed.connect(lambda error: ended.append(error))
    thread.cancelled.connect(lambda: ended.append("cancelled"))
    thread.run()
    QCoreApplication.processEvents()
    assert ended == ["cancelled"]
    assert len(asked) == 1  # a cancel is not a network problem: no second place is tried
    assert list(tmp_path.iterdir()) == []
