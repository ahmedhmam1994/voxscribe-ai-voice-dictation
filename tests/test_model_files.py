import hashlib
import urllib.error

import pytest

from core import model_files

DATA = b"model bytes"
SHA = hashlib.sha256(DATA).hexdigest()
URL = "https://github.com/someone/models/releases/download/tag/model.onnx"


class _Resp:
    def __init__(self, data, announced=None):
        self._data = [data]
        self.headers = {"Content-Length": str(announced if announced is not None else len(data))}

    def read(self, _n=-1):
        return self._data.pop() if self._data else b""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _run(monkeypatch, ours, theirs):
    """Downloads with the given reply from each place; returns the bytes and the urls asked."""
    asked, got = [], []

    def urlopen(request, timeout=0):
        asked.append(request.full_url)
        reply = ours if request.full_url.startswith(model_files.MIRROR) else theirs
        if isinstance(reply, Exception):
            raise reply
        return reply

    def start():
        got.clear()
        return got.append

    monkeypatch.setattr(model_files.urllib.request, "urlopen", urlopen)
    model_files.fetch(URL, len(DATA), SHA, "test model", start)
    return b"".join(got), asked


def _missing():
    return urllib.error.HTTPError(URL, 404, "Not Found", {}, None)


def test_our_copy_is_used_first(monkeypatch):
    data, asked = _run(monkeypatch, _Resp(DATA), _missing())
    assert data == DATA
    assert asked == [f"{model_files.MIRROR}/model.onnx"]


@pytest.mark.parametrize(
    "ours",
    [_missing(), _Resp(b"other bytes"), _Resp(DATA[:4], announced=len(DATA))],
    ids=["missing", "wrong file", "cut short"],
)
def test_the_publisher_is_the_fallback_and_starts_clean(monkeypatch, ours):
    data, asked = _run(monkeypatch, ours, _Resp(DATA))
    assert data == DATA
    assert asked[-1] == URL


def test_a_replaced_file_says_to_update_not_to_try_again(monkeypatch):
    with pytest.raises(OSError, match="Update VoxScribe"):
        _run(monkeypatch, _missing(), _Resp(b"a different, longer file"))


def test_a_cut_short_download_says_try_again(monkeypatch):
    with pytest.raises(OSError, match="incomplete. Try again"):
        _run(monkeypatch, _missing(), _Resp(DATA[:4], announced=len(DATA)))
