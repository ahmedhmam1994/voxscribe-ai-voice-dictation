"""The Microsoft Store copy: no update check, and Windows owns the startup switch."""

import winreg

import pytest

from core import assistant, audio_capture, gpu, settings, store

FAMILY = "Example.VoxScribe_abc123"


class FakeKey:
    def __init__(self, values):
        self.values = values

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


@pytest.fixture
def registry(monkeypatch):
    """{path: {name: value}}; anything else is missing. Writing fails the test."""
    keys = {}

    def open_key(_root, path, *_args):
        if _args and _args[-1] == winreg.KEY_SET_VALUE:
            pytest.fail(f"wrote to {path}")
        if path not in keys:
            raise FileNotFoundError(path)
        return FakeKey(keys[path])

    def query(key, name):
        if name not in key.values:
            raise FileNotFoundError(name)
        return key.values[name], winreg.REG_SZ

    monkeypatch.setattr(winreg, "OpenKey", open_key)
    monkeypatch.setattr(winreg, "QueryValueEx", query)
    return keys


def _as_store(monkeypatch):
    monkeypatch.setattr(store, "package_family", lambda: FAMILY)


def _state_path():
    return store._STARTUP_STATE_KEY.format(family=FAMILY, task=store.STARTUP_TASK_ID)


def test_running_from_source_is_not_the_store_copy():
    assert store.package_family() is None
    assert not store.is_store()


@pytest.mark.parametrize(
    ("current", "ours"),
    [(None, None), ("PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0", None), (FAMILY, FAMILY)],
)
def test_only_our_own_package_counts(monkeypatch, current, ours):
    monkeypatch.setattr(store, "_current_package_family", lambda: current)
    store.package_family.cache_clear()
    try:
        assert store.package_family() == ours
    finally:
        store.package_family.cache_clear()


@pytest.mark.parametrize(
    ("state", "on"), [(0, False), (1, False), (2, True), (3, False), (4, True)]
)
def test_store_copy_reads_the_switch_from_windows(monkeypatch, registry, state, on):
    _as_store(monkeypatch)
    registry[_state_path()] = {"State": state}
    assert settings.get_auto_start() is on


def test_store_copy_is_off_until_windows_knows_it(monkeypatch, registry):
    _as_store(monkeypatch)
    assert settings.get_auto_start() is False


def test_store_copy_ignores_the_website_copys_entry(monkeypatch, registry):
    _as_store(monkeypatch)
    registry[settings._AUTO_START_KEY_PATH] = {"VoxScribe": '"C:\\old\\VoxScribe.exe"'}
    assert settings.get_auto_start() is False
    settings.refresh_auto_start()  # must not rewrite it: the registry fixture fails on a write


def test_website_copy_still_uses_the_run_key(registry):
    assert settings.get_auto_start() is False
    registry[settings._AUTO_START_KEY_PATH] = {"VoxScribe": "x"}
    assert settings.get_auto_start() is True


def test_blocked_mic_looks_at_the_right_switch(monkeypatch, registry):
    base = audio_capture._MIC_CONSENT_KEY
    registry[base + r"\NonPackaged"] = {"Value": "Deny"}
    registry[base + "\\" + FAMILY] = {"Value": "Allow"}
    assert audio_capture.mic_blocked_by_windows()
    _as_store(monkeypatch)
    assert not audio_capture.mic_blocked_by_windows()
    registry[base + "\\" + FAMILY] = {"Value": "Deny"}
    assert audio_capture.mic_blocked_by_windows()


def test_store_copy_uses_the_assistant_program_inside_the_package(monkeypatch, tmp_path):
    monkeypatch.setattr(assistant, "get_folder", lambda: tmp_path / "user")
    monkeypatch.setattr(store.sys, "executable", str(tmp_path / "app" / "VoxScribe.exe"))
    name = f"llama-{assistant.LLAMA_BUILD}-cpu"
    inside = tmp_path / "app" / "bundled" / name
    inside.mkdir(parents=True)
    (inside / "llama-server.exe").write_bytes(b"x")

    # The website copy never looks there.
    assert assistant.runtime_dir("cpu") == tmp_path / "user" / name
    assert not assistant.runtime_ready("cpu")

    _as_store(monkeypatch)
    assert assistant.runtime_dir("cpu") == inside
    assert assistant.runtime_ready("cpu")
    # Not in the package: falls back to the user's folder.
    outside = f"llama-{assistant.LLAMA_BUILD}-vulkan"
    assert assistant.runtime_dir("vulkan") == tmp_path / "user" / outside


def test_store_copy_does_not_read_video_sites(monkeypatch, tmp_path):
    from app.main_window import LinkDownloadThread
    from core import site_link

    monkeypatch.setattr(site_link, "install_helper", lambda **_k: pytest.fail("downloaded"))
    monkeypatch.setattr(site_link, "look_up", lambda *_a, **_k: pytest.fail("ran the helper"))
    _as_store(monkeypatch)
    for get_helper in (False, True):
        worker = LinkDownloadThread.__new__(LinkDownloadThread)
        worker.get_helper = get_helper
        with pytest.raises(site_link.SiteError, match="Microsoft Store"):
            worker._from_site()


def test_store_copy_never_uses_the_nvidia_files(monkeypatch):
    monkeypatch.setattr(gpu, "nvidia_gpu_count", lambda: 1)
    monkeypatch.setattr(gpu, "nvidia_gpu_name", lambda: "Test card")
    monkeypatch.setattr(gpu, "libs_ready", lambda: True)
    monkeypatch.setattr(gpu, "activate_libs", lambda: True)
    monkeypatch.setattr(gpu, "_supported_gpu_types", lambda: {"int8_float16"})
    assert gpu.pick_device(True) == ("cuda", "int8_float16")
    _as_store(monkeypatch)
    # Also when the setting was already on, carried over from the website copy.
    assert gpu.pick_device(True) == ("cpu", "int8")
