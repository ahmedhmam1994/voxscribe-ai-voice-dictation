"""Whether this is the Microsoft Store copy of VoxScribe, and what differs there.

The Store packages the same app (MSIX). Two things work differently inside a
package: the Store installs the updates, so the app never looks for its own, and
Windows keeps the start-with-Windows switch, because an entry the app writes in
the Run key is private to the package and never read at sign-in. The switch is
declared in the package manifest (TaskId below) and people turn it on in
Windows Settings.

It also never fetches programs. Smart App Control can block a downloaded program
even when the app itself is trusted, so the Assistant's runtime comes inside the
package (bundled_dir). The helper that reads video sites is left out: Store
policy only allows a third-party service's content where its terms permit it.
"""

from __future__ import annotations

import functools
import os
import sys
from pathlib import Path

STARTUP_TASK_ID = "VoxScribeStartup"
_OUR_PACKAGE = "VoxScribe"
_ERROR_INSUFFICIENT_BUFFER = 122
_STARTUP_STATE_KEY = (
    r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion"
    r"\AppModel\SystemAppData\{family}\{task}"
)
# Windows' StartupTaskState: 2 is on, 4 is on and locked by the administrator.
_STARTUP_ON = (2, 4)


@functools.cache
def package_family() -> str | None:
    """Our package's family name, or None for the normal (website) copy. A program
    started by another Store app can carry that app's package (Python from the
    Store does), so the name has to be ours."""
    family = _current_package_family()
    return family if family and _OUR_PACKAGE in family else None


def _current_package_family() -> str | None:
    if os.name != "nt":
        return None
    import ctypes

    try:
        ask = ctypes.windll.kernel32.GetCurrentPackageFamilyName
        length = ctypes.c_uint32(0)
        if ask(ctypes.byref(length), None) != _ERROR_INSUFFICIENT_BUFFER:
            return None
        name = ctypes.create_unicode_buffer(length.value)
        return name.value if ask(ctypes.byref(length), name) == 0 else None
    except (AttributeError, OSError):
        return None


def is_store() -> bool:
    return package_family() is not None


def bundled_dir(name: str) -> Path | None:
    """A folder of programs shipped inside the Store package, or None."""
    if not is_store():
        return None
    path = Path(sys.executable).parent / "bundled" / name
    return path if path.is_dir() else None


def starts_with_windows() -> bool:
    """The switch in Windows Settings, Apps, Startup. Off until turned on there."""
    import winreg

    path = _STARTUP_STATE_KEY.format(family=package_family(), task=STARTUP_TASK_ID)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, "State")[0] in _STARTUP_ON
    except OSError:
        return False
