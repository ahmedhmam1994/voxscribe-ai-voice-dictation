"""Entry point for the VoxScribe desktop app."""

import sys

from PySide6.QtCore import QSharedMemory
from PySide6.QtWidgets import QApplication, QMessageBox

from app import theme
from app.main_window import MainWindow
from core import crash_reporter, network_guard, telemetry
from core import license as hotkey_license
from core import settings as hotkey_settings

# Fixed key -- create() fails with AlreadyExists if another VoxScribe process
# already holds this segment. Catches a second launch (e.g. the old instance
# still hiding in the tray after the window was merely closed, not quit)
# instead of silently running two copies that both grab the global F9
# hotkey -- which sends every recording to Whisper and every typed result
# to the focused window twice, interleaved, garbling the output.
_SINGLE_INSTANCE_KEY = "VoxScribe-SingleInstanceGuard-8f3c1a"


def main() -> int:
    crash_reporter.install()
    app = QApplication(sys.argv)
    theme.install()

    guard = QSharedMemory(_SINGLE_INSTANCE_KEY)
    if not guard.create(1):
        QMessageBox.warning(
            None,
            "VoxScribe",
            "VoxScribe is already running. Check the system tray.",
        )
        return 0

    # Logs every outside connection, and blocks them all when Pro's offline mode
    # is on. Installed before anything else can reach the network.
    network_guard.install()
    network_guard.set_blocking(
        hotkey_settings.get_offline_mode_enabled() and hotkey_license.is_pro()
    )

    # Only past the single-instance guard, so a duplicate-launch race (e.g.
    # a double-click) doesn't send two pings for what's really one launch.
    telemetry.send_app_launched()

    window = MainWindow()
    # Windows' sign-in start stays in the tray; a start by hand opens the
    # window so settings are in reach (a buyer asked, 2026-12-02). Either way
    # the start-up banner (app/splash.py) says it is loading, then ready.
    hotkey_settings.refresh_auto_start()
    started_at_sign_in = hotkey_settings.AUTOSTART_ARG in sys.argv[1:]
    if not started_at_sign_in and hotkey_settings.get_open_window_on_start():
        window._show_and_raise()
    result = app.exec()
    guard.detach()
    return result


if __name__ == "__main__":
    sys.exit(main())
