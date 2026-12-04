from pathlib import Path

from core import system_paths


def test_local_app_data_follows_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert system_paths.local_app_data() == tmp_path


def test_local_app_data_falls_back_to_the_home_folder(monkeypatch):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert system_paths.local_app_data() == Path.home() / "AppData" / "Local"


def test_powershell_is_the_system32_copy():
    assert system_paths.powershell_path().lower().endswith(
        r"system32\windowspowershell\v1.0\powershell.exe"
    )
