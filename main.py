"""Entry point for the VoxScribe desktop app."""

import sys
from pathlib import Path

from PySide6.QtCore import QSharedMemory
from PySide6.QtNetwork import QLocalServer, QLocalSocket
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
# The running VoxScribe listens here, so a double-clicked .voxkit file opened
# while it sits in the tray is handed to it instead of starting a second copy.
_KIT_SERVER_NAME = "VoxScribe-KitFiles-8f3c1a"


def _kit_file_arg(args: list[str]) -> str | None:
    for arg in args:
        if arg.lower().endswith(".voxkit") and Path(arg).is_file():
            return str(Path(arg).resolve())
    return None


def _send_to_running(path: str) -> bool:
    socket = QLocalSocket()
    socket.connectToServer(_KIT_SERVER_NAME)
    if not socket.waitForConnected(1500):
        return False
    socket.write(path.encode("utf-8"))
    socket.flush()
    socket.waitForBytesWritten(1500)
    socket.disconnectFromServer()
    return True


def main() -> int:
    crash_reporter.install()
    app = QApplication(sys.argv)
    theme.install()

    kit_file = _kit_file_arg(sys.argv[1:])
    guard = QSharedMemory(_SINGLE_INSTANCE_KEY)
    if not guard.create(1):
        if kit_file and _send_to_running(kit_file):
            return 0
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

    kit_server = QLocalServer()
    QLocalServer.removeServer(_KIT_SERVER_NAME)
    if kit_server.listen(_KIT_SERVER_NAME):

        def _receive_kit() -> None:
            socket = kit_server.nextPendingConnection()
            if socket is None:
                return

            def _read() -> None:
                path = bytes(socket.readAll()).decode("utf-8", errors="replace").strip()
                socket.deleteLater()
                if _kit_file_arg([path]):
                    window.open_kit_file(path)

            socket.disconnected.connect(_read)

        kit_server.newConnection.connect(_receive_kit)
    if kit_file:
        window.open_kit_file(kit_file)
    result = app.exec()
    guard.detach()
    return result


if __name__ == "__main__":
    sys.exit(main())
