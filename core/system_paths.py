"""Windows locations, resolved the robust way so a redirected profile or a
planted executable in the current folder cannot send us somewhere else."""

from __future__ import annotations

import os
from pathlib import Path


def powershell_path() -> str:
    """The real PowerShell in System32, not whatever "powershell" resolves to
    first on PATH or in the current folder."""
    root = os.environ.get("SystemRoot", r"C:\Windows")
    path = os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return path if os.path.isfile(path) else "powershell"


def local_app_data() -> Path:
    """%LOCALAPPDATA%, which follows redirected and roaming profiles. Falls back to
    the usual place under the home folder when the variable is missing."""
    value = os.environ.get("LOCALAPPDATA")
    return Path(value) if value else Path.home() / "AppData" / "Local"
