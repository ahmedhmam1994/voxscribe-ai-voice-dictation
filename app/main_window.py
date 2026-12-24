"""Main window for the VoxScribe app.

Phase 4: real push-to-talk UI wired to the app's own core modules
(core/audio_capture.py, core/transcribe.py). Model loading happens on a
background QThread at startup, and each recording is transcribed on a
background QThread on Stop, so the UI never freezes. This follows the
pattern proven out in test_ptt_visual.py.
"""

from __future__ import annotations

import ctypes
import html
import os
import threading
import time
import webbrowser
import winsound
from datetime import datetime
from pathlib import Path

import keyboard
import numpy as np
import sounddevice as sd
from PySide6.QtCore import (
    QByteArray,
    QEasingCurve,
    QEvent,
    QObject,
    QPointF,
    QPropertyAnimation,
    QSequentialAnimationGroup,
    QSize,
    Qt,
    QThread,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QIcon,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
    QTextCursor,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.ask_key import SelectionGrabber, show_answer_dialog
from app.download_dialog import DownloadDialog, DownloadThread
from app.floating_indicator import FloatingIndicator
from app.hands_free import HandsFreeThread
from app.insights_page import InsightsPage
from app.language_menu import LanguageMenu
from app.meeting_controller import IDLE as MEETING_IDLE
from app.meeting_controller import PROCESSING as MEETING_PROCESSING
from app.meeting_controller import RECORDING as MEETING_RECORDING
from app.meeting_controller import MeetingController, elapsed_text
from app.motion import animate_progress, fade_in
from app.speed_test import SpeedTestDialog
from app.splash import StartupBanner
from app.teach_dialog import TeachDialog
from app.version import __version__
from app.welcome import WelcomeDialog
from app.whats_new import whats_new_text
from core import (
    app_profiles,
    arabic_terms,
    ask_library,
    assistant,
    batch,
    code_dictation,
    diarize,
    engines,
    estimate,
    file_library,
    firstrun,
    fix_stats,
    focused_text,
    form_fields,
    form_fill,
    gpu,
    hands_free,
    history,
    inbox,
    kits,
    learned_words,
    library,
    link_import,
    modes,
    network_guard,
    progress,
    read_aloud,
    replacements,
    screen_context,
    site_link,
    smart_format,
    snippets,
    spoken_formats,
    store,
    summarize,
    telemetry,
    templates,
    term_packs,
    tips,
    transcript_export,
    translate,
    unsure,
    vocab_learner,
    voice_profile,
    word_lists,
)
from core import license as hotkey_license
from core import settings as hotkey_settings
from core.audio_capture import (
    SAMPLE_RATE,
    RateMeter,
    RollingBuffer,
    device_label,
    device_native_samplerate,
    find_input_device,
    list_input_devices,
    mic_blocked_by_windows,
    open_input_stream,
    peak_levels,
    resample_to_16k,
    resolve_input_device,
)
from core.captions import review_flags, split_segments_timed
from core.chime import make_chime
from core.cleanup import clean_transcript, joining_space
from core.crash_reporter import LOG_DIR as CRASH_LOG_DIR
from core.focused_window import (
    caret_spot,
    focus_window,
    foreground_process_name,
    foreground_window_handle,
)
from core.hold_gate import HoldGate
from core.password_field import focused_is_password
from core.redo import (
    CAREFUL_BEAM_SIZE,
    LATE_HINT_SEC,
    REDO_WINDOW_SEC,
    TYPED_HINT_COUNT,
    pick_redo_model,
)
from core.short_forms import apply_short_forms
from core.srt import format_srt, format_timestamp
from core.transcribe import (
    MODEL_APPROX_MB,
    Transcriber,
    is_model_downloaded,
    load_transcriber,
    model_cache_bytes,
)
from core.updater import UpdateCheckThread, UpdateDownloadThread, UpdateInfo
from core.voice_commands import (
    apply_replace,
    apply_trailing_replace,
    apply_transform,
    apply_voice_commands,
    compute_deletion,
    compute_rewrite,
    get_editing_command,
    get_replace_command,
    get_transform_command,
    is_send_command,
    split_trailing_send,
    split_trailing_transform,
)

ICON_PATH = Path(__file__).parent / "icon.ico"
UPDATE_CHECK_INTERVAL_MS = 7 * 24 * 60 * 60 * 1000  # weekly

# -- visual palette --------------------------------------------------------
# A cohesive dark theme (near-black surfaces, soft green accent) rather than
# default battleship-gray Qt widgets. Chosen to feel like a focused, modern
# utility (in the spirit of Wispr Flow) without fighting Windows' own dark
# taskbar/tray rendering -- deep neutrals here read naturally next to it.
BG_WINDOW = theme.hx("#121319")
BG_CARD = theme.hx("#1b1d27")
BG_CARD_HOVER = theme.hx("#22242f")
BORDER = theme.hx("#2b2e3b")
BORDER_SOFT = theme.hx("#242631")
TEXT_PRIMARY = theme.hx("#eceef4")
TEXT_MUTED = theme.hx("#8b8d9c")
TEXT_FAINT = theme.hx("#5c5e6c")
ACCENT = theme.hx("#3ecf8e")
ACCENT_HOVER = theme.hx("#4ee0a0")
ACCENT_PRESSED = theme.hx("#269e69")
ACCENT_DISABLED = theme.hx("#3a3b4c")


# -- real icons (Lucide, ISC-licensed SVGs bundled in app/icons/) ----------
# Previously hand-drawn with QPainter primitives; swapped for a real icon
# set since the hand-drawn shapes read as amateurish at actual UI size.
# Lucide's SVGs use stroke="currentColor" so they can be recolored per call
# (active/disabled/hover states, different theme colors) by substituting
# that token before rendering -- one bundled file per icon, no per-color
# duplicate assets needed.
_ICONS_DIR = Path(__file__).parent / "icons"
_svg_cache: dict[str, str] = {}


def _svg_source(name: str) -> str:
    if name not in _svg_cache:
        _svg_cache[name] = (_ICONS_DIR / f"{name}.svg").read_text(encoding="utf-8")
    return _svg_cache[name]


def _load_svg_icon(name: str, size: int, color: str) -> QIcon:
    svg = _svg_source(name).replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


def _icon_mic(size: int = 22, color: str = "#ffffff") -> QIcon:
    return _load_svg_icon("mic", size, color)


def _icon_stop(size: int = 22, color: str = "#ffffff") -> QIcon:
    return _load_svg_icon("square", size, color)


def _icon_save(size: int = 16, color: str = TEXT_PRIMARY) -> QIcon:
    return _load_svg_icon("download", size, color)


def _icon_copy(size: int = 16, color: str = TEXT_PRIMARY) -> QIcon:
    return _load_svg_icon("copy", size, color)


def _icon_clear(size: int = 16, color: str = TEXT_PRIMARY) -> QIcon:
    return _load_svg_icon("trash-2", size, color)


def _icon_settings(size: int = 18, color: str = TEXT_MUTED) -> QIcon:
    return _load_svg_icon("settings", size, color)


def _icon_globe(size: int = 13, color: str = TEXT_MUTED) -> QIcon:
    return _load_svg_icon("globe", size, color)


def _icon_keyboard(size: int = 14, color: str = TEXT_FAINT) -> QIcon:
    return _load_svg_icon("keyboard", size, color)


def _icon_insights(size: int = 18, color: str = TEXT_MUTED) -> QIcon:
    return _load_svg_icon("bar-chart-3", size, color)


def _icon_upload(size: int = 16, color: str = TEXT_PRIMARY) -> QIcon:
    return _load_svg_icon("upload", size, color)


def _icon_words(size: int = 18, color: str = TEXT_MUTED) -> QIcon:
    return _load_svg_icon("book-open", size, color)


def _icon_library(size: int = 18, color: str = TEXT_MUTED) -> QIcon:
    return _load_svg_icon("library", size, color)


def _icon_assistant(size: int = 18, color: str = TEXT_MUTED) -> QIcon:
    return _load_svg_icon("sparkles", size, color)


def _icon_translate(size: int = 18, color: str = TEXT_MUTED) -> QIcon:
    return _load_svg_icon("languages", size, color)


def _icon_kits(size: int = 18, color: str = TEXT_MUTED) -> QIcon:
    return _load_svg_icon("package", size, color)


def _icon_features(size: int = 18, color: str = TEXT_MUTED) -> QIcon:
    return _load_svg_icon("layout-grid", size, color)


class _StatusDot(QWidget):
    """Small solid-color circle used inside the status pill."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(9, 9)
        self._color = QColor(TEXT_MUTED)

    def set_color(self, hex_color: str) -> None:
        self._color = QColor(hex_color)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802, ANN001
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(self.rect())


# Sidebar pages, in the order they sit in the page stack.
PAGE_DICTATION = 0
# What each choice in the Dictation page's Mode list does, in one line.
MODE_HINTS = {
    "auto": "Automatic: Email in Outlook, Chat in WhatsApp and Slack, Notes in Word",
    "default": "Default mode: your settings as they are",
    "chat": "Chat mode: no full stop after a one-line message",
    "email": "Email mode: full sentences with punctuation",
    "code": "Code mode: code dictation",
    "notes": "Notes mode: tidy text, nothing rewritten",
}
PAGE_FILES = 1
PAGE_INSIGHTS = 2
PAGE_WORDS = 3
PAGE_LIBRARY = 4
PAGE_ASSISTANT = 5
PAGE_TRANSLATE = 6
PAGE_KITS = 7
PAGE_FEATURES = 8


class StatusPill(QWidget):
    """Replaces the old plain colored status text with a small badge (dot +
    label on a card surface) -- gives the app's current state actual visual
    weight instead of relying on text color alone to carry the meaning."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("statusPill")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 14, 6)
        layout.setSpacing(8)
        self._dot = _StatusDot(self)
        layout.addWidget(self._dot)
        self._label = QLabel("Loading model...")
        self._label.setObjectName("statusPillLabel")
        layout.addWidget(self._label)
        self.kind = "loading"

    def set_status(self, text: str, kind: str) -> None:
        self.kind = kind
        color = STATUS_COLORS.get(kind, STATUS_COLORS["ready"])
        self._dot.set_color(color)
        self._label.setText(text)
        self._label.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: 600;")

    def text(self) -> str:
        return self._label.text()


class HotkeyBridge(QObject):
    """Relays the global hotkey (fired on a non-Qt background thread by the
    `keyboard` library) into the Qt event loop via signals. Qt auto-queues
    signal emissions across threads to the receiver's own thread, so this is
    the safe way to trigger GUI/audio code from the hotkey callback.

    Press/release are separate signals (rather than one toggle signal)
    because the global hotkey is now hold-to-talk: holding it down starts
    recording, releasing it stops and transcribes."""

    press_requested = Signal()
    release_requested = Signal()
    # The Pro second-language key.
    alt_press_requested = Signal()
    alt_release_requested = Signal()
    # The notes inbox key (core/inbox.py).
    inbox_press_requested = Signal()
    inbox_release_requested = Signal()
    # The Pro Ask key (app/ask_key.py, core/ask_library.py).
    ask_press_requested = Signal()
    ask_release_requested = Signal()
    # The Ask key's model work finished on a worker thread:
    # (kind "edit" or "ask", result tuple or None, error message or None).
    ask_done = Signal(str, object, object)
    # The Pro Translate key (core/translate.py): press/release, and the
    # translation finished on a worker thread: (result tuple or None, error or None).
    translate_press_requested = Signal()
    translate_release_requested = Signal()
    translate_done = Signal(object, object)
    # The Try harder key (core/redo.py).
    redo_requested = Signal()
    redo_too_late = Signal()
    # The hands-free key (core/hands_free.py): a tap starts or stops a session.
    hands_free_requested = Signal()
    # Learning your words (core/learned_words.py): typing finished, and the
    # focused box was read on a background thread.
    typed_into = Signal(str, object)
    box_read = Signal(object, object)
    # The rewrite assistant (core/assistant.py) answered on a worker thread:
    # (original text, new text or None, error message or None).
    assistant_done = Signal(str, object, object)
    # Form fill (core/form_fill.py) finished on a worker thread: (spoken text,
    # (boxes filled, boxes planned) or None when the window holds no form for it).
    form_filled = Signal(str, object)

STATUS_COLORS = {
    "loading": TEXT_MUTED,
    "ready": TEXT_MUTED,
    "recording": theme.hx("#3ecf8e"),  # green
    "transcribing": theme.hx("#f0a54a"),  # amber
    "error": theme.hx("#f0546b"),  # red
}

MAIN_STYLESHEET = f"""
QMainWindow, QWidget#centralWidget {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #14151d, stop:1 #0e0f14);
}}

QWidget {{
    font-family: "Segoe UI";
    font-size: 13px;
    color: {TEXT_PRIMARY};
}}

QCheckBox {{
    color: {TEXT_MUTED};
    font-size: 12px;
    spacing: 8px;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {BORDER};
    background: {BG_CARD};
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
}}

QWidget#statusPill {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1f212c, stop:1 #1a1c26);
    border: 1px solid {BORDER_SOFT};
    border-radius: 15px;
}}
QLabel#statusPillLabel {{
    font-size: 13px;
    font-weight: 600;
}}

QLabel#transcriptCaption {{
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
    color: {TEXT_MUTED};
}}

QLabel#hotkeyHint {{
    font-size: 11px;
    color: {TEXT_MUTED};
}}
QLabel#hotkeyHintError {{
    font-size: 11px;
    color: #f0546b;
}}
QLabel#keyBadge {{
    font-size: 11px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
    background: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 1px 6px;
}}

QPushButton#recordButton {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #34b57a, stop:1 #1f8f5c);
    color: #ffffff;
    font-size: 15px;
    font-weight: 700;
    border: none;
    border-radius: 12px;
    padding: 10px 16px;
}}
QPushButton#recordButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #4ee0a0, stop:1 #2bb673);
}}
QPushButton#recordButton:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #2bb673, stop:1 #17754d);
}}
QPushButton#recordButton:disabled {{
    background: {ACCENT_DISABLED};
    color: {TEXT_FAINT};
}}
QPushButton#recordButton[recording="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #3ecf8e, stop:1 #269e69);
}}
QPushButton#recordButton[recording="true"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #4ee0a0, stop:1 #34b57a);
}}

QPushButton#secondaryButton {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    font-size: 13px;
    font-weight: 600;
    border: 1px solid {BORDER};
    border-radius: 12px;
    padding: 8px 14px;
}}
QPushButton#secondaryButton:hover {{
    background: {BG_CARD_HOVER};
    border: 1px solid {ACCENT};
}}
QPushButton#secondaryButton:pressed {{
    background: {BORDER};
}}
QPushButton#secondaryButton:disabled {{
    color: {TEXT_FAINT};
    background: {BG_WINDOW};
    border: 1px solid {BORDER_SOFT};
}}
QPushButton#featureCard, QFrame#featureRow {{
    background: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 0px;
}}
QPushButton#featureCard:hover, QPushButton#featureCard:focus {{
    background: {BG_CARD_HOVER};
    border: 1px solid {ACCENT};
}}
QLabel#featureTitle {{
    font-size: 13px;
    font-weight: 600;
}}
QLabel#featureText {{
    color: {TEXT_MUTED};
    font-size: 12px;
}}
QLabel#featureTag {{
    color: {theme.hx("#f0a54a")};
    font-size: 11px;
    font-weight: 600;
}}
QLabel#featureTag[free="true"] {{
    color: {ACCENT};
}}
QPushButton#featureButton {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    font-size: 13px;
    font-weight: 600;
    border: 1px solid {BORDER};
    border-radius: 12px;
    padding: 3px 6px;
}}
QPushButton#featureButton:hover, QPushButton#featureButton:focus {{
    background: {BG_CARD_HOVER};
    border: 1px solid {ACCENT};
}}
QPushButton#featureLink {{
    background: transparent;
    color: {ACCENT};
    font-size: 12px;
    border: none;
    padding: 2px 0px;
}}
QPushButton#featureLink:hover, QPushButton#featureLink:focus {{
    text-decoration: underline;
}}
QPushButton#meetingButton {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    font-size: 13px;
    font-weight: 600;
    border: 1px solid {BORDER};
    border-radius: 12px;
    padding: 8px 14px;
}}
QPushButton#meetingButton:hover {{
    background: {BG_CARD_HOVER};
    border: 1px solid {ACCENT};
}}
QPushButton#meetingButton[meetingRecording="true"] {{
    background: #f0546b;
    color: #ffffff;
    border: none;
}}
QPushButton#meetingButton:disabled {{
    color: {TEXT_FAINT};
    background: {BG_WINDOW};
    border: 1px solid {BORDER_SOFT};
}}

QPushButton#languageBadge {{
    background: {BG_CARD};
    color: {TEXT_MUTED};
    font-size: 12px;
    font-weight: 600;
    border: 1px solid {BORDER};
    border-radius: 15px;
    padding: 5px 12px 5px 10px;
}}
QPushButton#languageBadge:hover {{
    background: {BG_CARD_HOVER};
    border: 1px solid {ACCENT};
    color: {TEXT_PRIMARY};
}}

QPushButton#iconOnlyButton {{
    background: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 17px;
}}
QPushButton#iconOnlyButton:hover {{
    background: {BG_CARD_HOVER};
    border: 1px solid {ACCENT};
}}
QPushButton#iconOnlyButton:pressed {{
    background: {BORDER};
}}

QPushButton#primaryOutlineButton {{
    background: transparent;
    color: {ACCENT};
    font-size: 13px;
    font-weight: 700;
    border: 1px solid {ACCENT};
    border-radius: 12px;
    padding: 8px 14px;
}}
QPushButton#primaryOutlineButton:hover {{
    background: rgba(62, 207, 142, 0.14);
}}
QPushButton#primaryOutlineButton:pressed {{
    background: rgba(62, 207, 142, 0.24);
}}
QPushButton#primaryOutlineButton:disabled {{
    color: {TEXT_FAINT};
    border: 1px solid {BORDER_SOFT};
}}

QPushButton#ghostButton {{
    background: transparent;
    color: {TEXT_MUTED};
    font-size: 13px;
    font-weight: 600;
    border: 1px solid transparent;
    border-radius: 12px;
    padding: 8px 14px;
}}
QPushButton#ghostButton:hover {{
    color: #f0546b;
    background: rgba(240, 84, 107, 0.10);
    border: 1px solid rgba(240, 84, 107, 0.35);
}}
QPushButton#ghostButton:pressed {{
    background: rgba(240, 84, 107, 0.18);
}}
QPushButton#ghostButton:disabled {{
    color: {TEXT_FAINT};
    background: transparent;
    border: 1px solid transparent;
}}

QTextEdit#transcriptArea {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1d1f2a, stop:1 #181a23);
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 12px;
    font-size: 14px;
    line-height: 1.4;
    selection-background-color: {ACCENT};
    selection-color: #ffffff;
}}
QTextEdit#transcriptArea[hasContent="false"] {{
    border: 1px solid {BORDER_SOFT};
}}

QLineEdit#librarySearch {{
    background: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 6px 14px;
    font-size: 14px;
    selection-background-color: {ACCENT};
}}
QLineEdit#librarySearch:focus {{
    border: 1px solid {ACCENT};
}}

QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {TEXT_FAINT};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QWidget#accentStrip {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #1f8f5c, stop:0.5 {ACCENT}, stop:1 #8eeab0);
}}

QWidget#sidebar {{
    background: {BG_WINDOW};
    border-right: 1px solid {BORDER_SOFT};
}}
QLabel#wordmark {{
    color: {TEXT_PRIMARY};
    font-size: 16px;
    font-weight: 700;
    padding-left: 6px;
}}
QPushButton#sidebarNavButton {{
    background: transparent;
    color: {TEXT_MUTED};
    text-align: left;
    font-size: 13px;
    font-weight: 600;
    border: none;
    border-radius: 9px;
    padding: 8px 10px;
}}
QPushButton#sidebarNavButton:hover {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
}}
QPushButton#sidebarNavButton:checked {{
    background: rgba(62, 207, 142, 0.16);
    color: {TEXT_PRIMARY};
}}

QWidget#heroBanner {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #163a28, stop:0.55 #2f7a52, stop:1 #4aa06c);
    border-radius: 14px;
}}
QLabel#heroTitle {{
    color: #ffffff;
    font-size: 17px;
    font-weight: 700;
}}
QLabel#heroSubtitle {{
    color: rgba(255, 255, 255, 0.78);
    font-size: 12px;
}}

QScrollArea#historyScroll {{
    background: transparent;
    border: none;
}}
QScrollArea#historyScroll QWidget {{
    background: transparent;
}}
QWidget#historyItem {{
    background: transparent;
    border-radius: 8px;
}}
QWidget#historyItem:hover {{
    background: {BG_CARD};
}}
QLabel#historyTime {{
    color: {TEXT_MUTED};
    font-size: 11px;
}}
QLabel#historyText {{
    color: {TEXT_MUTED};
    font-size: 12px;
}}
QLabel#historyEmpty {{
    color: {TEXT_MUTED};
    font-size: 12px;
    padding: 8px;
}}

QLabel#pageTitle {{
    color: {TEXT_PRIMARY};
    font-size: 20px;
    font-weight: 700;
}}
QWidget#statCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1f212c, stop:1 #1a1c26);
    border: 1px solid {BORDER_SOFT};
    border-radius: 14px;
}}
QLabel#statCardValue {{
    color: {TEXT_PRIMARY};
    font-size: 26px;
    font-weight: 700;
}}
QLabel#statCardLabel {{
    color: {TEXT_MUTED};
    font-size: 12px;
    font-weight: 600;
}}
"""

# Question boxes made by VoxScribe itself. Without this the app's light text colour
# lands on Windows' white dialog background and the words cannot be read.
MESSAGE_BOX_STYLESHEET = f"""
QMessageBox {{
    background: {BG_WINDOW};
}}
QMessageBox QLabel {{
    color: {TEXT_PRIMARY};
    font-size: 13px;
}}
QMessageBox QPushButton {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SOFT};
    border-radius: 9px;
    padding: 7px 18px;
    min-width: 130px;
    font-weight: 600;
}}
QMessageBox QPushButton:hover {{
    background: {theme.hx("#22242f")};
}}
QMessageBox QPushButton:default {{
    background: {ACCENT};
    color: {theme.hx("#0b2418")};
    border: none;
}}
"""

INPUT_DIALOG_STYLESHEET = f"""
QInputDialog {{
    background: {BG_WINDOW};
}}
QInputDialog QLabel {{
    color: {TEXT_PRIMARY};
    font-size: 13px;
}}
QInputDialog QLineEdit {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 13px;
    selection-background-color: {ACCENT};
}}
QInputDialog QLineEdit:focus {{
    border: 1px solid {ACCENT};
}}
QInputDialog QPushButton {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SOFT};
    border-radius: 9px;
    padding: 7px 18px;
    min-width: 90px;
    font-weight: 600;
}}
QInputDialog QPushButton:hover {{
    background: {theme.hx("#22242f")};
}}
QInputDialog QPushButton:default {{
    background: {ACCENT};
    color: {theme.hx("#0b2418")};
    border: none;
}}
"""


def _ask_text(parent, title: str, label: str, text: str = "") -> tuple[str, bool]:  # noqa: ANN001
    """A one-line text prompt in the app's own colours (the plain
    QInputDialog.getText leaves light text on a white window)."""
    dialog = QInputDialog(parent)
    dialog.setStyleSheet(INPUT_DIALOG_STYLESHEET)
    dialog.setWindowTitle(title)
    dialog.setLabelText(label)
    dialog.setTextValue(text)
    dialog.setInputMode(QInputDialog.TextInput)
    dialog.resize(560, dialog.sizeHint().height())
    accepted = dialog.exec() == QDialog.Accepted
    return dialog.textValue(), accepted


def _ask_fix(parent, heard: str) -> tuple[str, str] | None:  # noqa: ANN001
    """What VoxScribe typed and what it should type, each one word or several,
    so a word split in two ("man fully") is fixed as easily as a misspelling."""
    dialog = QDialog(parent)
    dialog.setStyleSheet(SETTINGS_DIALOG_STYLESHEET)
    dialog.setWindowTitle("Fix a word")
    dialog.setMinimumWidth(460)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(8)

    def _field(caption: str, text: str, example: str) -> QLineEdit:
        label = QLabel(caption)
        layout.addWidget(label)
        edit = QLineEdit(text)
        edit.setPlaceholderText(example)
        label.setBuddy(edit)
        layout.addWidget(edit)
        layout.addSpacing(6)
        return edit

    heard_edit = _field("VoxScribe typed", heard, "for example: vox scribe")
    fixed_edit = _field("It should be", "", "for example: VoxScribe")
    hint = QLabel()
    hint.setTextFormat(Qt.PlainText)
    hint.setWordWrap(True)
    hint.setMinimumHeight(52)
    hint.setAlignment(Qt.AlignTop | Qt.AlignLeft)
    layout.addWidget(hint)
    buttons = QHBoxLayout()
    buttons.addStretch(1)
    cancel_button = QPushButton("Cancel")
    cancel_button.setObjectName("secondaryButton")
    cancel_button.setAutoDefault(False)
    cancel_button.clicked.connect(dialog.reject)
    buttons.addWidget(cancel_button)
    save_button = QPushButton("Always fix this")
    save_button.setObjectName("primaryOutlineButton")
    save_button.setDefault(True)
    save_button.clicked.connect(dialog.accept)
    buttons.addWidget(save_button)
    layout.addLayout(buttons)

    def _check() -> None:
        wrong = replacements.clean_selection(heard_edit.text())
        right = fixed_edit.text().strip()
        save_button.setEnabled(bool(wrong and right and wrong != right))
        if replacements.is_risky(wrong, right):
            hint.setText(
                f'"{wrong}" is an everyday word, and VoxScribe would change it '
                "every time you say it. Add the word before or after it to both boxes."
            )
            hint.setStyleSheet("color: #f5b454;")
        else:
            hint.setText(
                "One word or several. VoxScribe makes this fix for you from your next "
                "dictation on. Change or remove it in Settings, Text, Word replacements."
            )
            hint.setStyleSheet(f"color: {TEXT_MUTED};")

    heard_edit.textChanged.connect(_check)
    fixed_edit.textChanged.connect(_check)
    _check()
    (fixed_edit if heard else heard_edit).setFocus()
    if dialog.exec() != QDialog.Accepted:
        return None
    return replacements.clean_selection(heard_edit.text()), fixed_edit.text().strip()


def _ask_yes(parent, title: str, text: str) -> bool:  # noqa: ANN001
    """A Yes/No question in the app's own colours (the plain QMessageBox.question
    left white text on a white box inside the main window)."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
    yes = box.addButton("Yes", QMessageBox.YesRole)
    box.addButton("No", QMessageBox.NoRole)
    box.setDefaultButton(yes)
    box.exec()
    return box.clickedButton() is yes


def _tell(parent, title: str, text: str) -> None:  # noqa: ANN001
    """An OK-only message in the app's own colours."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
    box.addButton("OK", QMessageBox.AcceptRole)
    box.exec()


# The Assistant and Translate pages sit in the main window but use the same
# dropdowns and text boxes as Settings.
FEATURE_PAGE_STYLESHEET = f"""
QComboBox {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 22px;
}}
QComboBox:hover {{
    border: 1px solid {ACCENT};
}}
QComboBox#settingsCombo::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    outline: none;
    selection-background-color: {ACCENT};
    selection-color: #ffffff;
}}
QPlainTextEdit {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 13px;
}}
QPlainTextEdit:focus {{
    border: 1px solid {ACCENT};
}}
"""

SETTINGS_DIALOG_STYLESHEET = f"""
QDialog, QWidget#settingsPage {{
    background: {BG_WINDOW};
}}
QWidget#settingsNav {{
    background: {BG_WINDOW};
    border-right: 1px solid {BORDER_SOFT};
}}
QLabel#settingsPageTitle {{
    color: {TEXT_PRIMARY};
    font-size: 20px;
    font-weight: 700;
}}
QLabel {{
    color: {TEXT_PRIMARY};
    font-size: 13px;
}}
QLabel#settingsSectionLabel {{
    color: {TEXT_MUTED};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.4px;
}}
QComboBox {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 10px;
}}
QComboBox:hover {{
    border: 1px solid {ACCENT};
}}
QComboBox#settingsCombo::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    outline: none;
    selection-background-color: {ACCENT};
    selection-color: #ffffff;
}}
QCheckBox {{
    color: {TEXT_PRIMARY};
    font-size: 13px;
    spacing: 8px;
}}
QCheckBox:disabled {{
    color: {TEXT_MUTED};
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {BORDER};
    background: {BG_CARD};
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
}}
QLineEdit {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 13px;
}}
QLineEdit:focus {{
    border: 1px solid {ACCENT};
}}
QSpinBox {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 13px;
}}
QSpinBox:focus {{
    border: 1px solid {ACCENT};
}}
QSpinBox::up-button, QSpinBox::down-button {{
    width: 0px;
    border: none;
}}
QTextEdit {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 13px;
}}
QTextEdit:focus {{
    border: 1px solid {ACCENT};
}}
QFrame#settingsRow {{
    border: none;
    border-bottom: 1px solid {BORDER_SOFT};
}}
QLabel#settingsRowName {{
    color: {TEXT_PRIMARY};
    font-size: 13px;
}}
QLabel#settingsState {{
    color: {TEXT_MUTED};
    font-size: 12px;
}}
QLabel#settingsHelp {{
    color: {TEXT_MUTED};
    background: {BG_CARD};
    border-radius: 8px;
    padding: 10px 14px;
    font-size: 12px;
}}
QPushButton#settingsFoldHead {{
    color: {TEXT_PRIMARY};
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    font-size: 13px;
    text-align: left;
    padding: 0px;
}}
QPushButton#settingsFoldHead:hover {{
    color: {ACCENT};
}}
QPushButton#settingsFoldHead:focus, QPushButton#settingsHelpButton:focus {{
    border: 1px solid {ACCENT};
}}
QPushButton#settingsHelpButton {{
    color: {TEXT_MUTED};
    background: transparent;
    border: 1px solid {BORDER};
    border-radius: 11px;
    font-size: 11px;
    padding: 0px;
}}
QPushButton#settingsHelpButton:hover, QPushButton#settingsHelpButton:checked {{
    color: {ACCENT};
    border: 1px solid {ACCENT};
}}
QLabel#settingsHint {{
    color: {TEXT_MUTED};
    font-size: 12px;
}}
QLabel#settingsUnsaved {{
    color: #f0b44c;
    font-size: 12px;
    font-weight: 600;
    padding-right: 6px;
}}
QLineEdit#settingsSearch {{
    border-radius: 17px;
    padding: 4px 14px;
}}
QListWidget#settingsSearchResults {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {ACCENT};
    border-radius: 10px;
    padding: 4px;
    font-size: 13px;
    outline: none;
}}
QListWidget#settingsSearchResults::item {{
    padding: 7px 10px;
    border-radius: 6px;
}}
QListWidget#settingsSearchResults::item:selected {{
    background: {ACCENT};
    color: #0b2418;
}}
QProgressBar#micLevelMeter {{
    background: {BG_CARD};
    border: 1px solid {BORDER};
    border-radius: 6px;
    height: 10px;
    text-align: center;
}}
QProgressBar#micLevelMeter::chunk {{
    background: {ACCENT};
    border-radius: 6px;
}}
QProgressBar#micLevelMeter[clipping="true"]::chunk {{
    background: #f0546b;
}}
QDialogButtonBox QPushButton {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 16px;
    min-width: 70px;
}}
QDialogButtonBox QPushButton:hover {{
    background: {BG_CARD_HOVER};
    border: 1px solid {ACCENT};
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {TEXT_FAINT};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""

TRAY_MENU_STYLESHEET = f"""
QMenu {{
    background: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px;
}}
QMenu::item {{
    padding: 7px 24px 7px 12px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background: {ACCENT};
    color: #ffffff;
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 6px 4px;
}}
"""


def _play_chime(kind: str) -> None:
    """Plays the soft start/stop chime (core/chime.py) on a short-lived
    background thread so a sound cue (Settings -> Play a sound) can't block
    the Qt event loop -- playing from memory is a blocking call. Best-effort:
    some systems/sandboxes have no audio device, so failures are swallowed
    rather than surfaced as an error over a cosmetic feature."""
    def _play() -> None:
        try:
            winsound.PlaySound(make_chime(kind), winsound.SND_MEMORY)
        except (OSError, RuntimeError):
            pass

    threading.Thread(target=_play, daemon=True).start()


def _play_start_sound() -> None:
    if hotkey_settings.get_sound_enabled():
        _play_chime("start")


def _play_stop_sound() -> None:
    if hotkey_settings.get_sound_enabled():
        _play_chime("stop")


class _NoWheelComboBox(QComboBox):
    """A dropdown that ignores the mouse wheel. Inside the scrolling
    Settings page, scrolling past a dropdown otherwise changes its value
    (hotkey, language, model size) instead of scrolling the page. Clicking
    the box and the arrow keys still work, and the open list scrolls
    normally."""

    def wheelEvent(self, event) -> None:  # noqa: N802, ANN001
        event.ignore()


class _SettingsComboBox(_NoWheelComboBox):
    """The lists in Settings, with a drawn arrow. Windows' own arrow comes with
    a dark corner line that stands out in the light theme."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("settingsCombo")

    def paintEvent(self, event) -> None:  # noqa: N802, ANN001
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(TEXT_MUTED))
        pen.setWidthF(1.6)
        painter.setPen(pen)
        x, y = self.width() - 18, self.height() / 2 - 2
        painter.drawPolyline([QPointF(x, y), QPointF(x + 4.5, y + 4.5), QPointF(x + 9, y)])
        painter.end()


class _NoWheelSpinBox(QSpinBox):
    """Same reason as _NoWheelComboBox: scrolling the Settings page must not
    change a number box it happens to pass over."""

    def wheelEvent(self, event) -> None:  # noqa: N802, ANN001
        event.ignore()


class _FeatureCard(QPushButton):
    """A card on the first screen that names one feature. The whole card is the
    button, so it works with Tab and Space as well as the mouse."""

    def __init__(self, icon: QIcon, title: str, text: str, tag: QLabel) -> None:
        super().__init__()
        self.setObjectName("featureCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(title)
        self.setAccessibleDescription(text)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        column = QVBoxLayout(self)
        column.setContentsMargins(14, 11, 14, 11)
        column.setSpacing(4)
        line = QHBoxLayout()
        line.setSpacing(8)
        picture = QLabel()
        picture.setPixmap(icon.pixmap(18, 18))
        picture.setFixedWidth(20)
        line.addWidget(picture)
        name = QLabel(title)
        name.setObjectName("featureTitle")
        name.setWordWrap(True)
        line.addWidget(name, stretch=1)
        column.addLayout(line)
        what = QLabel(text)
        what.setObjectName("featureText")
        what.setWordWrap(True)
        column.addWidget(what)
        column.addStretch(1)
        column.addWidget(tag)
        for label in (picture, name, what, tag):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    # A button sizes itself by its own text; this one by what is inside it. The
    # text wraps, so the height follows the width the card really gets.
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.layout().sizeHint().width(), self.minimumHeight())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.layout().minimumSize().width(), self.minimumHeight())

    def resizeEvent(self, event) -> None:  # noqa: N802, ANN001
        super().resizeEvent(event)
        # After this layout pass: changing the height inside it leaves the
        # labels where the old height put them.
        QTimer.singleShot(0, self._fit_height)

    def _fit_height(self) -> None:
        needed = self.layout().heightForWidth(self.width())
        if needed != self.minimumHeight():
            self.setMinimumHeight(needed)


class _SettingsRow(QFrame):
    """One line in Settings: a name or checkbox, its control, and a "?" that
    opens the explanation under it."""

    HELP_SIZE = 22

    def __init__(
        self,
        left: str | QWidget,
        right: QWidget | None = None,
        help_label: QLabel | str | None = None,
        *,
        below: tuple = (),
        old_names: str = "",
        line_up: bool = True,
    ) -> None:
        super().__init__()
        self.setObjectName("settingsRow")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 7, 4, 8)
        column.setSpacing(8)
        line = QHBoxLayout()
        line.setSpacing(12)
        column.addLayout(line)
        if isinstance(left, str):
            name = left
            left = QLabel(name)
            left.setObjectName("settingsRowName")
            left.setWordWrap(True)
        else:
            name = left.text()
        if old_names:
            left.setProperty("oldName", old_names)
        left.setMinimumHeight(34)
        line.addWidget(left, stretch=1)
        if right is not None:
            line.addWidget(right)
            if not right.accessibleName() and not isinstance(right, QPushButton):
                right.setAccessibleName(name)
        self.help_button: QPushButton | None = None
        self.help_label: QLabel | None = None
        if help_label is not None:
            if isinstance(help_label, str):
                help_label = QLabel(help_label)
                help_label.setWordWrap(True)
            help_label.setObjectName("settingsHelp")
            help_label.hide()
            button = QPushButton("?")
            button.setObjectName("settingsHelpButton")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedSize(self.HELP_SIZE, self.HELP_SIZE)
            button.setToolTip("What is this?")
            button.setAccessibleName(f"What is this: {name}")
            button.toggled.connect(help_label.setVisible)
            line.addWidget(button)
            self.help_button, self.help_label = button, help_label
        elif right is not None and line_up:
            # Keeps the controls in one column with the rows that have a "?".
            line.addSpacing(self.HELP_SIZE + line.spacing())
        for widget in below:
            column.addWidget(widget)
        if self.help_label is not None:
            column.addWidget(self.help_label)


class _SettingsFold(QFrame):
    """A closed line in Settings that shows its state, such as "None yet", and
    opens the controls under it."""

    def __init__(self, title: str, items: tuple, old_names: str = "") -> None:
        super().__init__()
        self.setObjectName("settingsRow")
        self.title = title
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 7, 4, 8)
        column.setSpacing(4)
        self.head = QPushButton()
        self.head.setObjectName("settingsFoldHead")
        self.head.setCheckable(True)
        self.head.setCursor(Qt.PointingHandCursor)
        self.head.setMinimumHeight(34)
        self.head.setAccessibleName(title)
        if old_names:
            self.head.setProperty("oldName", old_names)
        self.state = QLabel("")
        self.state.setObjectName("settingsState")
        self.state.setAttribute(Qt.WA_TransparentForMouseEvents)
        inside = QHBoxLayout(self.head)
        inside.setContentsMargins(0, 0, 4, 0)
        inside.addStretch(1)
        inside.addWidget(self.state)
        column.addWidget(self.head)
        self.body = QWidget()
        inner = QVBoxLayout(self.body)
        inner.setContentsMargins(18, 4, 0, 8)
        inner.setSpacing(10)
        for item in items:
            if isinstance(item, QWidget):
                inner.addWidget(item)
            else:
                inner.addLayout(item)
        column.addWidget(self.body)
        self.head.toggled.connect(self._show_body)
        self._show_body(False)

    def _show_body(self, is_open: bool) -> None:
        self.body.setVisible(is_open)
        self.head.setText(("▾  " if is_open else "▸  ") + self.title)

    def set_state(self, text: str) -> None:
        self.state.setText(text)
        self.head.setAccessibleDescription(text)


class _SettingsPage:
    """Adds rows to one section of Settings, above the stretch at its end."""

    def __init__(self, layout: QVBoxLayout) -> None:
        self._layout = layout

    def add(self, widget: QWidget) -> QWidget:
        self._layout.insertWidget(self._layout.count() - 1, widget)
        return widget

    def gap(self) -> None:
        self._layout.insertSpacing(self._layout.count() - 1, 18)


class ModelLoaderThread(QThread):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(str)
    # Megabytes downloaded so far and the expected total, for the progress bar.
    download = Signal(int, int)

    def _watch_download(self, model_size: str, stop: threading.Event) -> None:
        """Reports first-run download progress by watching the cache folder
        grow -- the download itself runs inside faster-whisper, which gives
        no progress callback."""
        expected_mb = MODEL_APPROX_MB.get(model_size)
        if not expected_mb:
            return
        last_mb = -1
        while not stop.wait(1.0):
            mb = model_cache_bytes(model_size) // (1024 * 1024)
            if 0 < mb < expected_mb * 0.97 and mb != last_mb:
                last_mb = mb
                self.progress.emit(f"Downloading model... {mb} of about {expected_mb} MB")
                self.download.emit(mb, expected_mb)

    load_seconds = 0.0
    downloaded = False  # this load also had to download the model
    error_type = ""

    def run(self) -> None:
        stop = threading.Event()
        started = time.monotonic()
        try:
            # Settings -> Whisper Model Size: takes effect on the next
            # launch (this thread only runs at startup), not live mid-
            # session -- switching sizes may need to download a different
            # model file, which shouldn't happen silently while the app is
            # already running.
            model_size = hotkey_settings.get_model_size()
            if model_size in hotkey_settings.PRO_MODEL_SIZES and not hotkey_license.is_pro():
                # Defense-in-depth: the Settings UI already disables these
                # entries when not Pro, but a size could still be sitting
                # in QSettings from when a license was active (e.g. it was
                # since removed) -- fall back rather than loading a model
                # the user isn't licensed for.
                model_size = hotkey_settings.DEFAULT_MODEL_SIZE
            self.downloaded = not is_model_downloaded(model_size)
            threading.Thread(
                target=self._watch_download, args=(model_size, stop), daemon=True
            ).start()
            transcriber = load_transcriber(
                model_size,
                use_gpu=hotkey_settings.get_gpu_acceleration_enabled(),
                on_wait=self.progress.emit,
            )
            engine = hotkey_settings.get_speech_engine()
            if engine != engines.SPEECH_ENGINE_WHISPER:
                # Extra models run beside Whisper, which stays the fallback.
                router = engines.SpeechRouter(transcriber, engine)
                self.progress.emit("Loading speech model...")
                router.warm(hotkey_settings.get_language())
                transcriber = router
        except Exception as exc:  # noqa: BLE001
            stop.set()
            self.error_type = firstrun.model_error_type(exc)
            self.failed.emit(str(exc))
            return
        stop.set()
        self.load_seconds = time.monotonic() - started
        self.done.emit(transcriber)


class MicTestThread(QThread):
    """Streams live peak-amplitude levels from a mic for the Settings
    "Test microphone" calibration check. Runs peak_levels() on a background
    thread so the level meter can update without blocking the dialog's UI
    thread, and stops cleanly via stop() rather than being killed."""

    level = Signal(float)
    failed = Signal(str)

    def __init__(self, device: int | None) -> None:
        super().__init__()
        self.device = device
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        try:
            for peak in peak_levels(self.device):
                if self._stop:
                    return
                self.level.emit(peak)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class TranscribeThread(QThread):
    done = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        transcriber: Transcriber,
        audio: np.ndarray,
        language: str | None = "en",
        initial_prompt: str | None = None,
        task: str = "transcribe",
        beam_size: int = 1,
        load_size: str | None = None,
    ) -> None:
        super().__init__()
        self.transcriber = transcriber
        self.audio = audio
        self.language = language
        self.initial_prompt = initial_prompt
        self.task = task
        self.beam_size = beam_size
        # Try harder: load this (already downloaded) model first, offline.
        # The loaded model is handed back on `loaded` so it can be reused.
        self.load_size = load_size

    loaded = Signal(object)

    def run(self) -> None:
        try:
            if self.load_size is not None:
                self.transcriber = Transcriber(self.load_size, local_files_only=True)
                self.loaded.emit(self.transcriber)
            text = self.transcriber.transcribe(
                self.audio,
                language=self.language,
                initial_prompt=self.initial_prompt,
                task=self.task,
                beam_size=self.beam_size,
            )
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
            return
        self.done.emit(text)


class LinkDownloadThread(QThread):
    """Downloads a link off the Qt thread: a direct audio or video file
    (core/link_import.py), or the audio of a video site link through the
    download helper (core/site_link.py). On success the saved file is imported
    like any other file."""

    done = Signal(str)
    failed = Signal(str, bool)  # message, whether updating the helper may help
    progress = Signal(int, str)  # percent (-1 when the size is unknown), size text
    stage = Signal(str)  # what is being downloaded now
    needs_helper = Signal()
    captions_done = Signal(object)  # site_link.Captions
    no_captions = Signal(str)
    info_found = Signal(object)  # site_link.VideoInfo
    cancelled = Signal()

    # What the thread does with a video site link.
    AUDIO = "audio"
    CAPTIONS = "captions"
    LOOK_UP = "look_up"

    def __init__(
        self,
        url: str,
        folder: Path,
        *,
        get_helper: bool = False,
        mode: str = "audio",
        language: str | None = None,
        save_srt: bool = False,
    ) -> None:
        super().__init__()
        self.url = url
        self.folder = folder
        self.get_helper = get_helper  # download (or update) the helper first
        self.mode = mode  # AUDIO, CAPTIONS (the site's own) or LOOK_UP
        self.language = language
        self.save_srt = save_srt
        self._stop_requested = False

    def request_stop(self) -> None:
        self._stop_requested = True

    def _report(self, done: int, total: int | None) -> None:
        pct = link_import.percent(done, total)
        self.progress.emit(-1 if pct is None else pct, link_import.describe_size(done))

    def _from_site(self) -> Path | site_link.Captions | site_link.VideoInfo:
        if store.is_store():
            raise site_link.SiteError(
                "The Microsoft Store version cannot read web pages with a video, such as "
                "YouTube. A direct link to an audio or video file works, and so does a "
                "file you already have: add it on the Files page."
            )
        stop = lambda: self._stop_requested  # noqa: E731
        if self.get_helper or not site_link.is_installed():
            if not self.get_helper:
                raise site_link.HelperMissing()
            self.stage.emit("Getting the download helper")
            site_link.install_helper(progress=self._report, should_stop=stop)
        if self.mode == self.LOOK_UP:
            self.stage.emit("Looking up the video")
            self.progress.emit(-1, "")
            return site_link.look_up(self.url, self.language, should_stop=stop)
        if self.mode == self.CAPTIONS:
            self.stage.emit("Getting the site's captions")
            self.progress.emit(-1, "")
            return site_link.fetch_captions(
                self.url,
                self.folder,
                self.language,
                save_srt=self.save_srt,
                should_stop=stop,
            )
        self.stage.emit("Downloading the audio")
        self.progress.emit(-1, "starting")
        return site_link.download_audio(
            self.url, self.folder, progress=self._report, should_stop=stop
        )

    def run(self) -> None:
        try:
            if site_link.is_site(self.url):
                path = self._from_site()
            else:
                try:
                    self.stage.emit("Downloading")
                    path = link_import.download(
                        self.url,
                        self.folder,
                        progress=self._report,
                        should_stop=lambda: self._stop_requested,
                    )
                except link_import.WebPageLink:
                    path = self._from_site()
        except link_import.Cancelled:
            self.cancelled.emit()
        except site_link.HelperMissing:
            self.needs_helper.emit()
        except site_link.NoCaptions as exc:
            self.no_captions.emit(str(exc))
        except site_link.SiteError as exc:
            self.failed.emit(str(exc), exc.can_update)
        except Exception as exc:  # noqa: BLE001 -- every failure becomes a message
            self.failed.emit(link_import.friendly_error(exc), False)
        else:
            if isinstance(path, site_link.Captions):
                self.captions_done.emit(path)
            elif isinstance(path, site_link.VideoInfo):
                self.info_found.emit(path)
            else:
                self.done.emit(str(path))


class FileTranscribeThread(QThread):
    """Same shape as TranscribeThread, but for an existing file on disk
    (see Transcriber.transcribe_file) rather than a captured mic buffer."""

    done = Signal(str)
    failed = Signal(str)
    status = Signal(str)
    progress = Signal(int)
    cancelled = Signal()

    def __init__(
        self,
        transcriber: Transcriber,
        path: str,
        language: str | None = "en",
        initial_prompt: str | None = None,
        task: str = "transcribe",
        export_srt: bool = False,
        export_extras: bool = False,
        label_speakers: bool = False,
        speaker_count: int = 0,
        speaker_names: list[str] | None = None,
        caption_line_chars: int = 0,
    ) -> None:
        super().__init__()
        self.transcriber = transcriber
        self.path = path
        self.language = language
        self.initial_prompt = initial_prompt
        self.task = task
        self.export_srt = export_srt
        self.export_extras = export_extras
        self.label_speakers = label_speakers
        self.speaker_count = speaker_count
        self.speaker_names = speaker_names or []
        self.caption_line_chars = caption_line_chars
        self.speaker_error: str | None = None
        self._run_gate = threading.Event()
        self._run_gate.set()
        self._stop_requested = False
        self.audio_seconds = 0.0
        self.elapsed_seconds = 0.0
        self.was_paused = False
        self.review_total = 0
        self.review_notes: list[str] = []
        self.srt_path: str | None = None
        self.extra_paths: list[str] = []

    def set_paused(self, paused: bool) -> None:
        if paused:
            self.was_paused = True  # its timing no longer shows this PC's speed
            self._run_gate.clear()
        else:
            self._run_gate.set()

    def request_stop(self) -> None:
        self._stop_requested = True
        self._run_gate.set()

    def _control(self) -> bool:
        """Blocks while paused; True once a stop was asked for."""
        self._run_gate.wait()
        return self._stop_requested

    def run(self) -> None:
        started = time.monotonic()
        try:
            detailed = self.transcriber.transcribe_file_detailed(
                self.path,
                language=self.language,
                initial_prompt=self.initial_prompt,
                task=self.task,
                on_progress=lambda pct: self.progress.emit(int(pct)),
                control=self._control,
            )
        except InterruptedError:
            self.cancelled.emit()
            return
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
            return

        # For the time estimate on video links: how fast this PC transcribes.
        self.elapsed_seconds = time.monotonic() - started
        self.audio_seconds = detailed[-1][1] if detailed else 0.0
        segments = [(start, end, text) for start, end, text, _words in detailed]
        if self.label_speakers:
            labeled = self._label_speakers(segments)
            if len(labeled) == len(detailed):
                # Labelled text no longer matches the words, so those segments
                # fall back to the even split inside split_segments_timed.
                detailed = [
                    (start, end, text, old[3])
                    for (start, end, text), old in zip(labeled, detailed, strict=True)
                ]
            segments = labeled

        cards = split_segments_timed(detailed, self.caption_line_chars)
        if self.export_srt or self.export_extras:
            # Flags only: nothing is changed, the user decides.
            flags = review_flags(cards)
            self.review_total = len(flags)
            self.review_notes = [
                f"card {number} at {format_timestamp(cards[number - 1][0])[:8]}: {reason}"
                for number, reason in flags[:5]
            ]

        # Never replace a file that is already there (it may be a hand
        # corrected caption): save under "name (2)" instead.
        wanted = ([".srt"] if self.export_srt else []) + (
            [".vtt", ".md", ".docx"] if self.export_extras else []
        )
        out_base = batch.unused_base(self.path, wanted) if wanted else None

        if self.export_srt:
            srt_path = str(out_base.with_name(out_base.name + ".srt"))
            try:
                with open(srt_path, "w", encoding="utf-8") as f:
                    f.write(format_srt(cards))
                self.srt_path = srt_path
            except OSError:
                # Transcription itself succeeded -- still hand the text back
                # rather than failing the whole import over a write error.
                pass

        if self.export_extras:
            self._write_extras(segments, cards, out_base)

        text = " ".join(text.strip() for _start, _end, text in segments).strip()
        self.done.emit(text)

    def _label_speakers(
        self, segments: list[tuple[float, float, str]]
    ) -> list[tuple[float, float, str]]:
        """Pro: prefixes each segment with who said it. On any failure the
        transcript is kept as is and the reason is stored in speaker_error."""
        try:
            if not diarize.models_ready():
                diarize.download_models(self.status.emit)
            from faster_whisper.audio import decode_audio

            self.status.emit("Finding speakers...")
            audio = decode_audio(self.path, sampling_rate=diarize.SAMPLE_RATE)
            turns = diarize.diarize(audio, self.speaker_count)
        except Exception as exc:  # noqa: BLE001
            self.speaker_error = str(exc)
            return segments
        return diarize.label_segments(segments, turns, self.speaker_names)

    def _write_extras(
        self,
        segments: list[tuple[float, float, str]],
        cards: list[tuple[float, float, str]],
        base: Path,
    ) -> None:
        """Pro: WebVTT, Markdown and Word copies next to the file."""
        title = Path(self.path).stem

        def named(suffix: str) -> Path:
            return base.with_name(base.name + suffix)

        outputs = {
            named(".vtt"): transcript_export.format_vtt(cards).encode("utf-8"),
            named(".md"): transcript_export.format_markdown(segments, title).encode("utf-8"),
            named(".docx"): transcript_export.format_docx(segments, title),
        }
        for path, data in outputs.items():
            try:
                path.write_bytes(data)
                self.extra_paths.append(str(path))
            except OSError:
                continue


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("VoxScribe")
        screen = QApplication.primaryScreen()
        tall = screen.availableGeometry().height() - 40 if screen else 820
        self.resize(1120, max(740, min(900, tall)))
        self.setMinimumSize(960, 740)
        self.setStyleSheet(MAIN_STYLESHEET)
        if ICON_PATH.exists():
            icon = QIcon(str(ICON_PATH))
            self.setWindowIcon(icon)
            QApplication.instance().setWindowIcon(icon)

        self.transcriber: Transcriber | None = None
        self.stream: sd.InputStream | None = None
        self._chunks: list[np.ndarray] = []
        self._record_rate: int = SAMPLE_RATE
        self._rate_meter: RateMeter | None = None
        self._last_recording_duration: float = 0.0
        # The window the user was dictating into, captured when recording
        # stops -- transcription runs in the background and finishes after a
        # delay, long enough for the user to have switched windows in the
        # meantime, which would otherwise send the typed text to whatever
        # they switched to instead of what they meant to dictate into.
        self._recording_target_hwnd: int | None = None
        # Tracks the last text VoxScribe itself typed and which window it
        # went into, so a spoken "scratch that" / "delete last word" /
        # "delete last sentence" can Backspace some or all of it back out --
        # but only into the same window, never a different one the user has
        # since switched to. See core/voice_commands.py's get_editing_command().
        self._last_typed_text: str = ""
        self._last_typed_hwnd: int | None = None
        self._loader: ModelLoaderThread | None = None
        self._worker: TranscribeThread | None = None
        self._file_worker: FileTranscribeThread | None = None
        self._retired_file_workers: list[FileTranscribeThread] = []
        self._balloon_action = None
        self._held_text: str | None = None
        self._import_queue: list[str] = []
        self._batch: dict | None = None
        self.setAcceptDrops(True)

        # Hold-to-talk state for the global hotkey (configurable -- see
        # core/settings.py -- F9 by default):
        # - _hotkey_key_down tracks the *physical* key state so repeated
        #   "press" events fired by key-repeat (common while holding a key
        #   down, depending on OS/driver) don't re-trigger start_recording.
        # - _hotkey_active_session tracks whether the *current* recording
        #   was started by the hotkey (vs. the on-screen button), so
        #   releasing the hotkey only stops a recording it actually started.
        self._hotkey = hotkey_settings.get_hotkey()
        self._hotkey_key_down = False
        self._hotkey_active_session = False
        self._template_session: templates.TemplateSession | None = None
        self._template_last_turn = 0.0
        # (language,) while the Pro second-language key is dictating; None otherwise.
        self._language_override: tuple[str | None] | None = None
        # The notes inbox key (core/inbox.py): _inbox_pending is set by the key press
        # and taken by the recording it starts; _inbox_session is that recording.
        self._inbox_pending = False
        self._inbox_session = False
        # The Pro Ask key, same pending/session pattern as the inbox key. The
        # selection is read with Ctrl+C when the key goes down.
        self._ask_pending = False
        self._ask_session = False
        self._ask_grabber = SelectionGrabber(self)
        self._ask_selection = ""
        self._ask_hwnd = None
        self._ask_trial_feature = ""
        self._translate_pending = False
        self._translate_session = False
        self._translate_trial = False
        # (router, model id, audio, language) for the "both" hearing, or None.
        self._translate_second_hearing = None
        # Words Whisper was unsure about in the dictation being delivered.
        self._unsure_words: list[str] = []
        self._startup_box: QMessageBox | None = None
        # Meeting notes (core/meeting.py): records the microphone and what the PC plays.
        self._meeting = MeetingController(self, lambda: self.transcriber, self._meeting_polish)
        self._meeting.state_changed.connect(self._on_meeting_state)
        self._meeting.tick.connect(self._on_meeting_tick)
        self._meeting.progress.connect(self._on_meeting_progress)
        self._meeting.saved.connect(self._on_meeting_saved)
        self._meeting.failed.connect(self._on_meeting_failed)
        # The focused program's Pro profile, read when a recording starts.
        self._recording_profile: dict[str, object] = {}
        self._hold_gate: HoldGate | None = None
        self._hold_other_hook = None

        # Optional "keep microphone ready" mode: one mic stream stays open
        # and feeds a short in-memory rolling buffer, so a recording starts
        # with the last ~0.5s already captured. See RollingBuffer.
        self._ready_stream: sd.InputStream | None = None
        self._ready_buffer: RollingBuffer | None = None
        self._ready_rate: int = SAMPLE_RATE
        self._ready_meter: RateMeter | None = None
        self._ready_device: int | None = None
        self._capturing = False

        # Small floating "recording/transcribing" pill -- see
        # app/floating_indicator.py. Hidden except while active.
        self._indicator = FloatingIndicator()

        # Don't quit the whole app just because MainWindow is hidden (tray
        # behavior); closeEvent() below hides rather than closes it anyway,
        # but this is a belt-and-suspenders safeguard.
        QApplication.instance().setQuitOnLastWindowClosed(False)

        central = QWidget(self)
        central.setObjectName("centralWidget")
        outer_layout = QVBoxLayout(central)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        accent_strip = QWidget()
        accent_strip.setObjectName("accentStrip")
        accent_strip.setFixedHeight(3)
        outer_layout.addWidget(accent_strip)

        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(0)
        outer_layout.addLayout(body_row, stretch=1)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(184)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(12, 20, 12, 20)
        sidebar_layout.setSpacing(4)

        wordmark = QLabel("VoxScribe")
        wordmark.setObjectName("wordmark")
        sidebar_layout.addWidget(wordmark)
        sidebar_layout.addSpacing(20)

        self._pages = QStackedWidget()

        self._nav_buttons: dict[int, QPushButton] = {}

        def _add_nav(label: str, icon: QIcon, page_index: int) -> None:
            btn = QPushButton(f"  {label}")
            btn.setObjectName("sidebarNavButton")
            btn.setIcon(icon)
            btn.setIconSize(QSize(17, 17))
            btn.setCursor(Qt.PointingHandCursor)
            btn.setCheckable(True)
            btn.setMinimumHeight(38)
            btn.clicked.connect(lambda: self._switch_page(page_index))
            sidebar_layout.addWidget(btn)
            self._nav_buttons[page_index] = btn

        _add_nav("Dictation", _icon_mic(17, TEXT_MUTED), PAGE_DICTATION)
        _add_nav("Files", _icon_upload(17, TEXT_MUTED), PAGE_FILES)
        _add_nav("Library", _icon_library(17, TEXT_MUTED), PAGE_LIBRARY)
        _add_nav("My words", _icon_words(17, TEXT_MUTED), PAGE_WORDS)
        _add_nav("Assistant", _icon_assistant(17, TEXT_MUTED), PAGE_ASSISTANT)
        _add_nav("Translate", _icon_translate(17, TEXT_MUTED), PAGE_TRANSLATE)
        _add_nav("Kits", _icon_kits(17, TEXT_MUTED), PAGE_KITS)
        _add_nav("Insights", _icon_insights(17, TEXT_MUTED), PAGE_INSIGHTS)

        sidebar_layout.addStretch(1)

        _add_nav("Features", _icon_features(17, TEXT_MUTED), PAGE_FEATURES)
        settings_nav_button = QPushButton("  Settings")
        settings_nav_button.setObjectName("sidebarNavButton")
        settings_nav_button.setIcon(_icon_settings(17, TEXT_MUTED))
        settings_nav_button.setIconSize(QSize(17, 17))
        settings_nav_button.setCursor(Qt.PointingHandCursor)
        settings_nav_button.setMinimumHeight(38)
        settings_nav_button.setCheckable(True)
        settings_nav_button.clicked.connect(self._open_settings_dialog)
        sidebar_layout.addWidget(settings_nav_button)
        self._settings_nav_button = settings_nav_button
        self._settings_close = None
        self._settings_leave = None
        self._settings_show_section = None

        body_row.addWidget(sidebar)
        body_row.addWidget(self._pages, stretch=1)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(36, 26, 36, 22)
        layout.setSpacing(14)
        # Scrolls instead of overlapping when the window is shorter than the page.
        page_scroll = QScrollArea()
        page_scroll.setWidgetResizable(True)
        page_scroll.setFrameShape(QScrollArea.NoFrame)
        page_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        page_scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        page_scroll.setWidget(content)
        self._pages.addWidget(page_scroll)

        # The Files page: importing files, folders and links, their
        # transcripts, and summaries, kept apart from live dictation.
        files_content = QWidget()
        files_layout = QVBoxLayout(files_content)
        files_layout.setContentsMargins(36, 26, 36, 22)
        files_layout.setSpacing(14)
        files_scroll = QScrollArea()
        files_scroll.setWidgetResizable(True)
        files_scroll.setFrameShape(QScrollArea.NoFrame)
        files_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        files_scroll.setStyleSheet(page_scroll.styleSheet())
        files_scroll.setWidget(files_content)
        self._pages.addWidget(files_scroll)

        files_hero = QWidget()
        files_hero.setObjectName("heroBanner")
        files_hero.setFixedHeight(84)
        files_hero_text = QVBoxLayout(files_hero)
        files_hero_text.setContentsMargins(24, 10, 18, 10)
        files_hero_text.setSpacing(2)
        files_hero_text.addStretch(1)
        files_hero_title = QLabel("Transcribe files and links")
        files_hero_title.setObjectName("heroTitle")
        files_hero_text.addWidget(files_hero_title)
        files_hero_subtitle = QLabel(
            "Audio, video, whole folders or a web link, transcribed on this PC. "
            "Then summarize, save or copy."
        )
        files_hero_subtitle.setObjectName("heroSubtitle")
        files_hero_text.addWidget(files_hero_subtitle)
        files_hero_text.addStretch(1)
        files_layout.addWidget(files_hero)

        files_status_row = QHBoxLayout()
        self.files_status_pill = StatusPill()
        files_status_row.addWidget(self.files_status_pill)
        files_status_row.addStretch(1)
        files_layout.addLayout(files_status_row)

        hero = QWidget()
        hero.setObjectName("heroBanner")
        hero.setFixedHeight(84)
        hero_row = QHBoxLayout(hero)
        hero_row.setContentsMargins(24, 10, 18, 10)
        hero_row.setSpacing(12)
        hero_text = QVBoxLayout()
        hero_text.setSpacing(2)
        hero_text.addStretch(1)
        # Both lines follow the talk mode: _update_hotkey_hint() sets them.
        self._hero_title = QLabel()
        self._hero_title.setObjectName("heroTitle")
        hero_text.addWidget(self._hero_title)
        self._hero_subtitle = QLabel()
        self._hero_subtitle.setObjectName("heroSubtitle")
        hero_text.addWidget(self._hero_subtitle)
        hero_text.addStretch(1)
        hero_row.addLayout(hero_text, stretch=1)

        layout.addWidget(hero)

        status_row = QHBoxLayout()
        self.status_pill = StatusPill()
        status_row.addWidget(self.status_pill)
        # Shown when the mic gave no sound, or after two empty dictations in a
        # row: jumps to the microphone list and its level test.
        self._mic_test_button = QPushButton("Open mic test")
        self._mic_test_button.setObjectName("ghostButton")
        self._mic_test_button.setCursor(Qt.PointingHandCursor)
        self._mic_test_button.clicked.connect(self._open_mic_test)
        self._mic_test_button.hide()
        status_row.addWidget(self._mic_test_button)
        # Shown when the key was tapped instead of held: some people expect a
        # press to start and another to stop, so offer exactly that.
        self._press_once_button = QPushButton("Use press once instead")
        self._press_once_button.setObjectName("ghostButton")
        self._press_once_button.setCursor(Qt.PointingHandCursor)
        self._press_once_button.setToolTip("One press starts, another press stops")
        self._press_once_button.clicked.connect(self._use_press_once)
        self._press_once_button.hide()
        status_row.addWidget(self._press_once_button)
        # First-run model download: a bar that glides along next to the
        # status text, so a slow download reads as moving, not frozen.
        self._model_progress = QProgressBar()
        self._model_progress.setRange(0, 100)
        self._model_progress.setTextVisible(False)
        self._model_progress.setFixedSize(140, 6)
        self._model_progress.setStyleSheet(
            f"QProgressBar {{ background: {BG_CARD}; border: 1px solid {BORDER};"
            " border-radius: 3px; }"
            f"QProgressBar::chunk {{ background: {ACCENT}; border-radius: 2px; }}"
        )
        self._model_progress.hide()
        status_row.addWidget(self._model_progress)
        status_row.addStretch(1)

        self.language_badge = QPushButton()
        self.language_badge.setObjectName("languageBadge")
        self.language_badge.setIcon(_icon_globe(13, TEXT_MUTED))
        self.language_badge.setIconSize(QSize(13, 13))
        self.language_badge.setCursor(Qt.PointingHandCursor)
        self.language_badge.setToolTip("Dictation language -- click to change")
        self.language_badge.clicked.connect(self._open_settings_dialog)
        self._refresh_language_badge()
        status_row.addWidget(self.language_badge)
        layout.addLayout(status_row)

        # Icons drawn once and reused (see _icon_* helpers above) rather
        # than regenerated per state change.
        self._mic_icon = _icon_mic(22, "#ffffff")
        self._stop_icon = _icon_stop(22, "#ffffff")

        self.record_button = QPushButton("Start Recording")
        self.record_button.setObjectName("recordButton")
        self.record_button.setProperty("recording", False)
        self.record_button.setEnabled(False)
        self.record_button.setMinimumHeight(56)
        self.record_button.setMaximumHeight(56)
        self.record_button.setCursor(Qt.PointingHandCursor)
        self.record_button.setIcon(self._mic_icon)
        self.record_button.setIconSize(QSize(20, 20))
        self.record_button.clicked.connect(self.toggle_recording)
        record_row = QHBoxLayout()
        record_row.setSpacing(12)
        record_row.addWidget(self.record_button, stretch=1)
        layout.addLayout(record_row)

        # Soft glow beneath the record button -- violet at rest, shifting to
        # green and pulsing while actively recording -- so the primary
        # action reads as elevated/"live" rather than a flat rectangle.
        self._record_shadow = QGraphicsDropShadowEffect(self.record_button)
        self._record_shadow.setOffset(0, 6)
        self._record_shadow.setBlurRadius(24)
        self._record_shadow.setColor(QColor(62, 207, 142, 110))
        self.record_button.setGraphicsEffect(self._record_shadow)

        grow = QPropertyAnimation(self._record_shadow, b"blurRadius", self)
        grow.setDuration(700)
        grow.setStartValue(22)
        grow.setEndValue(42)
        grow.setEasingCurve(QEasingCurve.InOutSine)
        shrink = QPropertyAnimation(self._record_shadow, b"blurRadius", self)
        shrink.setDuration(700)
        shrink.setStartValue(42)
        shrink.setEndValue(22)
        shrink.setEasingCurve(QEasingCurve.InOutSine)
        self._record_pulse = QSequentialAnimationGroup(self)
        self._record_pulse.addAnimation(grow)
        self._record_pulse.addAnimation(shrink)
        self._record_pulse.setLoopCount(-1)

        # Hotkey hint row: icon + "Hold [KEY] anywhere..." with the key
        # itself rendered as a small badge, so the hold-to-talk hotkey (the
        # app's primary interaction) is more visible than plain muted text.
        hint_row = QHBoxLayout()
        hint_row.setSpacing(6)
        hint_row.setContentsMargins(4, 0, 0, 0)

        self._hotkey_hint_icon = QLabel()
        self._hotkey_hint_icon.setPixmap(_icon_keyboard(14, TEXT_FAINT).pixmap(14, 14))
        hint_row.addWidget(self._hotkey_hint_icon)

        self._hotkey_hint_prefix = QLabel("Hold")
        self._hotkey_hint_prefix.setObjectName("hotkeyHint")
        hint_row.addWidget(self._hotkey_hint_prefix)

        self._hotkey_badge = QLabel()
        self._hotkey_badge.setObjectName("keyBadge")
        hint_row.addWidget(self._hotkey_badge, alignment=Qt.AlignVCenter)

        self._hotkey_hint_suffix = QLabel()
        self._hotkey_hint_suffix.setObjectName("hotkeyHint")
        self._hotkey_hint_suffix.setWordWrap(True)
        hint_row.addWidget(self._hotkey_hint_suffix, stretch=1)

        # The dictation mode, in reach: the same setting as Settings, Text.
        mode_caption = QLabel("Mode")
        mode_caption.setObjectName("hotkeyHint")
        hint_row.addSpacing(10)
        hint_row.addWidget(mode_caption)
        self.mode_box = _SettingsComboBox()
        self.mode_box.setStyleSheet(FEATURE_PAGE_STYLESHEET)
        self.mode_box.setFixedWidth(250)
        self.mode_box.setAccessibleName("Dictation mode")
        self.mode_box.activated.connect(self._on_mode_picked)
        hint_row.addWidget(self.mode_box)
        self._refresh_mode_box()

        layout.addLayout(hint_row)

        layout.addSpacing(6)

        button_row = QHBoxLayout()
        button_row.setSpacing(12)
        files_layout.addLayout(button_row)
        self.import_button = QPushButton("Import Audio")
        self.import_button.setObjectName("secondaryButton")
        self.import_button.setEnabled(False)
        self.import_button.setFixedHeight(56)
        self.import_button.setCursor(Qt.PointingHandCursor)
        self.import_button.setIcon(_icon_upload(16, TEXT_PRIMARY))
        self.import_button.setIconSize(QSize(15, 15))
        self.import_button.setToolTip(
            "Transcribe an audio or video file. You can also drop files here."
        )
        self.import_button.clicked.connect(self.import_audio_file)
        button_row.addWidget(self.import_button)

        self.import_folder_button = QPushButton("Import Folder")
        self.import_folder_button.setObjectName("secondaryButton")
        self.import_folder_button.setEnabled(False)
        self.import_folder_button.setFixedHeight(56)
        self.import_folder_button.setCursor(Qt.PointingHandCursor)
        self.import_folder_button.setToolTip(
            "Transcribe every audio and video file in a folder (Pro, 2 free runs)"
        )
        self.import_folder_button.clicked.connect(self.import_folder)
        button_row.addWidget(self.import_folder_button)

        self.import_link_button = QPushButton("Import Link")
        self.import_link_button.setObjectName("secondaryButton")
        self.import_link_button.setEnabled(False)
        self.import_link_button.setFixedHeight(56)
        self.import_link_button.setCursor(Qt.PointingHandCursor)
        self.import_link_button.setToolTip(
            "Transcribe an audio or video file from a web link"
            + ("" if store.is_store() else ", or a video on a site like YouTube")
            + ". Only the download uses the internet "
            f"(Pro, {hotkey_settings.FREE_FEATURE_TRIALS} free tries)"
        )
        self.import_link_button.clicked.connect(self.import_link)
        button_row.addWidget(self.import_link_button)
        self._link_worker: LinkDownloadThread | None = None
        self._link_url = ""
        self._link_mode = LinkDownloadThread.AUDIO
        self._link_origins: dict[str, str] = {}  # downloaded file -> its web link
        self._link_stage = "Downloading"

        self.meeting_button = QPushButton("Start meeting")
        self.meeting_button.setObjectName("meetingButton")
        self.meeting_button.setProperty("meetingRecording", False)
        self.meeting_button.setMinimumHeight(44)
        self.meeting_button.setCursor(Qt.PointingHandCursor)
        self.meeting_button.setToolTip(
            "Record a meeting or call and get notes with action items and decisions. "
            "Everything stays on this PC."
        )
        self.meeting_button.clicked.connect(self._toggle_meeting)
        meeting_box = QVBoxLayout()
        meeting_box.setSpacing(4)
        meeting_box.addWidget(self.meeting_button)
        meeting_box.addWidget(
            self._page_hint("Get written notes from a call.")
        )
        layout.addLayout(meeting_box)

        self.hands_free_button = QPushButton("Start hands-free")
        self.hands_free_button.setObjectName("meetingButton")
        self.hands_free_button.setProperty("meetingRecording", False)
        self.hands_free_button.setMinimumHeight(44)
        self.hands_free_button.setCursor(Qt.PointingHandCursor)
        self.hands_free_button.setToolTip(
            "Talk without holding a key: each phrase is typed when you pause. "
            'Say "stop listening" or press the dictation key to end. Pro.'
        )
        self.hands_free_button.clicked.connect(self._toggle_hands_free)
        hands_free_box = QVBoxLayout()
        hands_free_box.setSpacing(4)
        hands_free_box.addWidget(self.hands_free_button)
        hands_free_box.addWidget(
            self._page_hint("Talk without holding a key. Pro.")
        )
        layout.addLayout(hands_free_box)

        options_row = QHBoxLayout()
        options_row.setSpacing(24)
        self.export_srt_checkbox = QCheckBox("Save .srt captions")
        self.export_srt_checkbox.setObjectName("exportSrtCheckbox")
        self.export_srt_checkbox.setToolTip(
            "Also save an .srt caption file next to each imported file"
        )
        options_row.addWidget(self.export_srt_checkbox)

        self.export_extras_checkbox = QCheckBox("Also .vtt, .md, .docx (Pro)")
        self.export_extras_checkbox.setObjectName("exportSrtCheckbox")
        self.export_extras_checkbox.setToolTip(
            "Also save .vtt, .md and Word (.docx) copies of each imported file (Pro)"
        )
        options_row.addWidget(self.export_extras_checkbox)

        self.label_speakers_checkbox = QCheckBox("Label speakers (Pro)")
        self.label_speakers_checkbox.setObjectName("exportSrtCheckbox")
        self.label_speakers_checkbox.setToolTip(
            "Label who is speaking in saved files "
            f"(Pro, downloads {diarize.APPROX_DOWNLOAD_MB} MB once)"
        )
        options_row.addWidget(self.label_speakers_checkbox)
        options_row.addStretch(1)
        files_layout.addLayout(options_row)

        self._batch_bar = QWidget()
        batch_layout = QHBoxLayout(self._batch_bar)
        batch_layout.setContentsMargins(0, 0, 0, 0)
        batch_layout.setSpacing(10)
        self._batch_label = QLabel("")
        self._batch_label.setWordWrap(True)
        batch_layout.addWidget(self._batch_label, stretch=1)
        self._batch_progress = QProgressBar()
        self._batch_progress.setRange(0, 100)
        self._batch_progress.setTextVisible(False)
        self._batch_progress.setFixedSize(150, 8)
        self._batch_progress.setStyleSheet(
            f"QProgressBar {{ background: {BG_CARD}; border: 1px solid {BORDER};"
            " border-radius: 4px; }"
            f"QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}"
        )
        batch_layout.addWidget(self._batch_progress)

        def _batch_button(text: str, name: str, handler) -> QPushButton:  # noqa: ANN001
            button = QPushButton(text)
            button.setObjectName(name)
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedHeight(30)
            button.setStyleSheet("padding: 3px 14px;")
            button.clicked.connect(handler)
            batch_layout.addWidget(button)
            return button

        self._batch_pause_button = _batch_button(
            "Pause", "secondaryButton", self._toggle_import_pause
        )
        self._batch_cancel_button = _batch_button("Cancel", "ghostButton", self._cancel_import)
        self._batch_retry_button = _batch_button("Retry", "secondaryButton", self._retry_batch)
        self._batch_open_button = _batch_button(
            "Open folder", "primaryOutlineButton", self._open_batch_folder
        )
        self._batch_bar.hide()
        self._batch_retry_button.hide()
        self._retry_paths: list[str] = []
        self._batch_folder: str | None = None
        files_layout.addWidget(self._batch_bar)
        files_layout.addSpacing(6)

        files_header = QHBoxLayout()
        files_header.setSpacing(8)
        files_caption = QLabel("FILE TRANSCRIPTS")
        files_caption.setObjectName("transcriptCaption")
        files_header.addWidget(files_caption)
        files_header.addStretch(1)
        self.summarize_button = QPushButton("Summarize")
        self.summarize_button.setObjectName("secondaryButton")
        self.summarize_button.setEnabled(False)
        self.summarize_button.setFixedHeight(32)
        self.summarize_button.setCursor(Qt.PointingHandCursor)
        self.summarize_button.setToolTip(
            "Pick the key sentences and action items from the transcript, or from the "
            "selected part. Instant and offline "
            f"(Pro, {hotkey_settings.FREE_FEATURE_TRIALS} free tries)"
        )
        self.summarize_button.clicked.connect(self.summarize_transcript)
        files_header.addWidget(self.summarize_button)
        (
            self.files_save_button,
            self.files_copy_button,
            self.files_clear_button,
        ) = self._transcript_buttons(
            files_header,
            lambda: self._save_area(self.files_area),
            lambda: self._copy_area(self.files_area),
            lambda: self.files_area.clear(),
        )
        files_layout.addLayout(files_header)
        files_layout.addSpacing(2)

        self.files_area = QTextEdit()
        self.files_area.setObjectName("transcriptArea")
        self.files_area.setProperty("hasContent", False)
        self.files_area.setReadOnly(True)
        self.files_area.setFrameShape(QTextEdit.NoFrame)
        self.files_area.setPlaceholderText(
            "Import an audio or video file, a whole folder, or a link, or drop files "
            "or a folder on this window. The transcripts appear here, ready to "
            "summarize, save or copy."
        )
        self.files_area.setAcceptDrops(False)
        self.files_area.setMinimumHeight(260)
        self.files_area.textChanged.connect(self._update_files_buttons)
        files_layout.addWidget(self.files_area, stretch=1)

        recent_header = QHBoxLayout()
        recent_caption = QLabel("RECENT")
        recent_caption.setObjectName("transcriptCaption")
        recent_header.addWidget(recent_caption)
        recent_hint = QLabel("Kept on this PC")
        recent_hint.setObjectName("historyTime")
        recent_header.addWidget(recent_hint)
        recent_header.addStretch(1)
        self._recent_clear_button = QPushButton("Clear all")
        self._recent_clear_button.setObjectName("ghostButton")
        self._recent_clear_button.setFixedHeight(28)
        self._recent_clear_button.setCursor(Qt.PointingHandCursor)
        self._recent_clear_button.clicked.connect(self._clear_recent)
        recent_header.addWidget(self._recent_clear_button)
        files_layout.addSpacing(6)
        files_layout.addLayout(recent_header)
        recent_scroll = QScrollArea()
        recent_scroll.setObjectName("historyScroll")
        recent_scroll.setWidgetResizable(True)
        recent_scroll.setFrameShape(QScrollArea.NoFrame)
        recent_scroll.setFixedHeight(200)
        recent_content = QWidget()
        self._recent_layout = QVBoxLayout(recent_content)
        self._recent_layout.setContentsMargins(0, 0, 0, 0)
        self._recent_layout.setSpacing(0)
        self._recent_layout.addStretch(1)
        recent_scroll.setWidget(recent_content)
        files_layout.addWidget(recent_scroll)

        layout.addSpacing(6)

        transcript_header = QHBoxLayout()
        transcript_header.setSpacing(8)
        transcript_label = QLabel("TRANSCRIPT")
        transcript_label.setObjectName("transcriptCaption")
        transcript_header.addWidget(transcript_label)
        transcript_header.addStretch(1)
        button_row = transcript_header

        # Always on: a word can be typed in even when the transcript is empty.
        self.fix_word_button = QPushButton("Fix a word")
        self.fix_word_button.setObjectName("secondaryButton")
        self.fix_word_button.setFixedHeight(32)
        self.fix_word_button.setCursor(Qt.PointingHandCursor)
        self.fix_word_button.setToolTip(
            "Tell VoxScribe what it should have typed, and it gets it right from then on. "
            "Select the wrong words in the transcript first to fill them in."
        )
        self.fix_word_button.clicked.connect(self._fix_selected_word)
        button_row.addWidget(self.fix_word_button)

        self.save_button = QPushButton("Save Transcript")
        self.save_button.setObjectName("primaryOutlineButton")
        self.save_button.setEnabled(False)
        self.save_button.setFixedHeight(32)
        self.save_button.setCursor(Qt.PointingHandCursor)
        self.save_button.setIcon(_icon_save(16, ACCENT))
        self.save_button.setIconSize(QSize(15, 15))
        self.save_button.clicked.connect(self.save_transcript)
        button_row.addWidget(self.save_button)

        self.copy_button = QPushButton("Copy")
        self.copy_button.setObjectName("secondaryButton")
        self.copy_button.setEnabled(False)
        self.copy_button.setFixedHeight(32)
        self.copy_button.setCursor(Qt.PointingHandCursor)
        self.copy_button.setIcon(_icon_copy(16, TEXT_PRIMARY))
        self.copy_button.setIconSize(QSize(15, 15))
        self.copy_button.clicked.connect(self.copy_transcript)
        button_row.addWidget(self.copy_button)

        self.clear_button = QPushButton("Clear")
        self.clear_button.setObjectName("ghostButton")
        self.clear_button.setEnabled(False)
        self.clear_button.setFixedHeight(32)
        self.clear_button.setCursor(Qt.PointingHandCursor)
        self.clear_button.setIcon(_icon_clear(16, TEXT_MUTED))
        self.clear_button.setIconSize(QSize(15, 15))
        self.clear_button.clicked.connect(self.clear_transcript)
        button_row.addWidget(self.clear_button)

        layout.addLayout(transcript_header)
        layout.addSpacing(2)


        self.transcript_area = QTextEdit()
        self.transcript_area.setObjectName("transcriptArea")
        self.transcript_area.setProperty("hasContent", False)
        self.transcript_area.setReadOnly(True)
        self.transcript_area.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.transcript_area.customContextMenuRequested.connect(
            self._transcript_context_menu
        )
        self.transcript_area.setFrameShape(QTextEdit.NoFrame)
        self.transcript_area.setPlaceholderText("Your words appear here.")
        self.transcript_area.setAcceptDrops(False)
        self.transcript_area.setMinimumHeight(150)
        self.transcript_area.textChanged.connect(self._update_save_button)
        layout.addWidget(self.transcript_area, stretch=1)
        self._feature_tags: list[tuple[QLabel, str]] = []
        self._feature_cards = self._build_feature_cards()
        layout.addWidget(self._feature_cards)
        self._show_feature_cards(True)

        layout.addSpacing(6)


        self.setCentralWidget(central)

        self._model_failed = False
        self._settings_open_section = 0  # Settings page to open on (2 is Audio)
        self._no_speech_streak = 0  # empty dictations in a row
        self._last_peak = 1.0  # loudest sample of the last recording, 0 to 1
        self._released_at = 0.0  # when the key was let go, for release-to-text timing
        self._last_mic_kind = ""
        self._last_language = "auto"  # the language setting of the last recording
        self._last_mic_label: str | None = None  # the mic in use, shown on this PC only
        self._started_by_key = False  # the last recording came from a key, not the button
        self._preroll_samples = 0  # audio from before the key press ("keep ready")
        self._spoken_sec = 0.0  # the last recording without that part
        self._warned_silent_mic: str | None = None
        self._typing_lock = threading.Lock()
        # Set for "how are you? send it": press Enter once that text is typed.
        self._send_after_typing = False
        self._start_model_load()

        # Global hold-to-talk hotkey: works even when this window isn't
        # focused (or is hidden to tray), so you can click into another
        # app's text field, hold the hotkey, talk, release it, and the
        # transcribed text gets typed directly into that field.
        self._hotkey_bridge = HotkeyBridge()
        self._hotkey_bridge.press_requested.connect(self._handle_primary_press)
        self._hotkey_bridge.release_requested.connect(self._handle_hotkey_release)
        self._hotkey_bridge.alt_press_requested.connect(self._handle_alt_press)
        self._hotkey_bridge.alt_release_requested.connect(self._handle_hotkey_release)
        self._hotkey_bridge.inbox_press_requested.connect(self._handle_inbox_press)
        self._hotkey_bridge.inbox_release_requested.connect(self._handle_hotkey_release)
        self._hotkey_bridge.ask_press_requested.connect(self._handle_ask_press)
        self._hotkey_bridge.ask_release_requested.connect(self._handle_hotkey_release)
        self._hotkey_bridge.ask_done.connect(self._on_ask_done)
        self._hotkey_bridge.translate_press_requested.connect(self._handle_translate_press)
        self._hotkey_bridge.translate_release_requested.connect(self._handle_hotkey_release)
        self._hotkey_bridge.translate_done.connect(self._on_translate_done)
        self._hotkey_bridge.redo_requested.connect(self._try_harder)
        self._hotkey_bridge.hands_free_requested.connect(self._toggle_hands_free)
        self._hotkey_bridge.redo_too_late.connect(self._redo_too_late)
        self._hotkey_bridge.typed_into.connect(self._start_learning_watch)
        self._hotkey_bridge.box_read.connect(self._on_box_read)
        # The rewrite assistant: a local model, started on first use and
        # stopped after a few idle minutes (core/assistant.py).
        self._assistant = assistant.Assistant()
        self._assistant_busy = False
        self._hotkey_bridge.assistant_done.connect(self._on_assistant_done)
        self._hotkey_bridge.form_filled.connect(self._on_form_filled)
        self._assistant_idle_timer = QTimer(self)
        self._assistant_idle_timer.setInterval(60_000)
        self._assistant_idle_timer.timeout.connect(self._assistant.stop_if_idle)
        self._assistant_idle_timer.start()
        # Learning your words: the box as VoxScribe left it, checked again
        # every few seconds while that window keeps the focus.
        self._learn_watch: dict | None = None
        self._learn_timer = QTimer(self)
        self._learn_timer.setInterval(self._LEARN_CHECK_MS)
        self._learn_timer.timeout.connect(self._check_learning_watch)
        self._last_typed_at = 0.0
        # A dictation right after one typed into the same box gets a space in
        # front (see _joining_space). Enter, Tab or a key that moves the caret
        # pressed in between means a new line or another spot: no space.
        self._caret_moved = True
        # Where the caret sat just after the last typing (focused_window.
        # caret_spot): a mouse click elsewhere also means no joining space.
        self._last_caret: tuple[int, int, int] | None = None
        self._typing_until = 0.0
        self._join_hook = None
        self._redo_hook = None
        self._redo_key_down = False
        # Try harder state: the last recording (memory only, see core/redo.py),
        # what was typed from it, and a loaded bigger model kept for reuse.
        self._last_audio: np.ndarray | None = None
        self._last_audio_params: tuple | None = None
        self._redo: dict | None = None
        self._redo_armed = False
        self._redo_worker: TranscribeThread | None = None
        self._redo_model: tuple[str, Transcriber] | None = None
        self._redo_model_timer = QTimer(self)
        self._redo_model_timer.setSingleShot(True)
        # A bigger model holds 1-3 GB of memory; let it go after a quiet spell.
        self._redo_model_timer.timeout.connect(lambda: setattr(self, "_redo_model", None))
        self._redo_expiry_timer = QTimer(self)
        self._redo_expiry_timer.setSingleShot(True)
        self._redo_expiry_timer.timeout.connect(self._clear_redo)
        self._alt_press_hook = None
        self._inbox_press_hook = None
        self._inbox_release_hook = None
        self._ask_press_hook = None
        self._ask_release_hook = None
        self._translate_hook = None
        self._hands_free_hook = None
        self._hands_free: HandsFreeThread | None = None
        self._hands_free_params: tuple = (None, None, "transcribe")
        self._warned_missing_mic: str | None = None
        # What the session typed since the last line break (core/hands_free.py).
        self._hf_block = hands_free.Block()
        # Phrases said while a rewrite is still running, typed after it in order.
        self._hf_waiting: list[tuple[str, object, float]] = []
        self._alt_release_hook = None
        self._hotkey_press_hook = None
        self._hotkey_release_hook = None
        self._hotkey_registration_error: str | None = None

        history_label = QLabel("TODAY")
        history_label.setObjectName("transcriptCaption")
        layout.addWidget(history_label)

        history_scroll = QScrollArea()
        history_scroll.setObjectName("historyScroll")
        history_scroll.setWidgetResizable(True)
        history_scroll.setFrameShape(QScrollArea.NoFrame)
        history_scroll.setFixedHeight(96)
        history_content = QWidget()
        self._history_feed_layout = QVBoxLayout(history_content)
        self._history_feed_layout.setContentsMargins(0, 0, 0, 0)
        self._history_feed_layout.setSpacing(0)
        self._history_feed_layout.addStretch(1)
        history_scroll.setWidget(history_content)
        layout.addWidget(history_scroll)

        self._build_insights_page()
        self._build_words_page()
        self._build_library_page()
        self._build_assistant_page()
        self._build_translate_page()
        self._build_kits_page()
        self._build_features_page()
        # "Keep for" is checked at every start, so old items go even when the
        # app runs for days without the Library being opened.
        library.apply_retention()
        self._switch_page(PAGE_DICTATION)
        self._refresh_history_feed()
        self._refresh_recent()

        self._register_global_hotkey()
        self._watch_caret_keys()
        self._sync_ready_stream()

        self._startup_banner: StartupBanner | None = None
        self._setup_tray_icon()
        self._announce_whats_new()

        self._update_checker: UpdateCheckThread | None = None
        self._update_downloader: UpdateDownloadThread | None = None
        self._pending_update_info: UpdateInfo | None = None
        self._downloaded_installer_path: str | None = None
        # The Store copy never checks: the Store installs its updates.
        # Silent on startup -- only surfaces a tray balloon if an update is
        # actually found. "Check for Updates..." in the tray menu re-runs
        # this with manual=True to also report "up to date"/failure.
        self._start_update_check(manual=False)

        # VoxScribe starts hidden to the tray and is meant to be left
        # running indefinitely -- without this, someone who never quits
        # the app would only ever get the startup check, once, and then
        # nothing for however long they leave it open. Re-checks weekly
        # for as long as the process stays alive (still not a substitute
        # for actually launching the app after a long-closed period).
        self._update_timer = QTimer(self)
        self._update_timer.setInterval(UPDATE_CHECK_INTERVAL_MS)
        self._update_timer.timeout.connect(lambda: self._start_update_check(manual=False))
        if not store.is_store():
            self._update_timer.start()

        # No tray to fall back on and the hotkey didn't register either --
        # the app would otherwise start invisible with no way for the user
        # to discover it's running or why the hotkey doesn't work. Show the window
        # so the warning label above is actually seen.
        if self._hotkey_registration_error and self.tray_icon is None:
            self._show_and_raise()

    # -- hotkey registration ------------------------------------------------

    def _sync_ready_stream(self) -> None:
        """Opens or closes the always-on mic stream to match the "keep
        microphone ready" setting and the chosen device. Never touches a
        stream that is mid-recording."""
        want = hotkey_settings.get_keep_mic_ready_enabled()
        device = resolve_input_device(
            hotkey_settings.get_input_device(), hotkey_settings.get_input_device_name()
        )
        if self._ready_stream is not None and (not want or device != self._ready_device):
            if self.stream is self._ready_stream:
                return
            try:
                self._ready_stream.stop()
                self._ready_stream.close()
            except Exception:  # noqa: BLE001
                pass
            self._ready_stream = None
            self._ready_buffer = None
        if not want or self._ready_stream is not None:
            return

        rate = device_native_samplerate(device)
        buffer = RollingBuffer(int(rate * 0.5))
        meter = RateMeter(rate, device)

        def callback(indata, frames, time_info, status):  # noqa: ANN001
            meter.add(frames)
            chunk = indata[:, 0].copy()
            if self._capturing:
                self._chunks.append(chunk)
                self._indicator.feed_audio(chunk)
            else:
                buffer.push(chunk)

        try:
            stream = sd.InputStream(
                samplerate=rate, channels=1, dtype="float32", device=device, callback=callback
            )
            stream.start()
        except Exception:  # noqa: BLE001
            # No mic or device busy: fall back to opening it per recording.
            return
        self._ready_stream = stream
        self._ready_buffer = buffer
        self._ready_rate = rate
        self._ready_meter = meter
        self._ready_device = device

    def _register_global_hotkey(self) -> None:
        """(Re)registers the global hold-to-talk hotkey as self._hotkey.
        Safe to call again after changing the hotkey (see
        _open_settings_dialog) -- unhooks the previous registration first."""
        for hook in (
            self._hotkey_press_hook,
            self._hotkey_release_hook,
            self._hold_other_hook,
            self._alt_press_hook,
            self._alt_release_hook,
            self._inbox_press_hook,
            self._inbox_release_hook,
            self._ask_press_hook,
            self._ask_release_hook,
            self._translate_hook,
            self._hands_free_hook,
            self._redo_hook,
        ):
            if hook is not None:
                try:
                    keyboard.unhook(hook)
                except (KeyError, ValueError):
                    pass
        self._hotkey_press_hook = None
        self._hotkey_release_hook = None
        self._hold_other_hook = None
        self._alt_press_hook = None
        self._alt_release_hook = None
        self._inbox_press_hook = None
        self._inbox_release_hook = None
        self._ask_press_hook = None
        self._ask_release_hook = None
        self._translate_hook = None
        self._hands_free_hook = None
        self._redo_hook = None
        self._hold_gate = None
        self._hotkey_registration_error = None

        try:
            if self._hotkey in hotkey_settings.HOLD_DELAY_HOTKEYS:
                # A key you also type with (Shift): only counts as the
                # hotkey when held alone for a moment, see core/hold_gate.py.
                gate = HoldGate(
                    on_activate=self._hotkey_bridge.press_requested.emit,
                    on_deactivate=self._hotkey_bridge.release_requested.emit,
                )
                self._hold_gate = gate
                own_codes = {42, 54}  # left and right Shift scan codes

                def _other_modifier_held() -> bool:
                    return any(keyboard.is_pressed(m) for m in ("ctrl", "alt", "windows"))

                def _on_any_key(event) -> None:  # noqa: ANN001
                    if event.event_type == "down" and event.scan_code not in own_codes:
                        gate.other_key_down()

                self._hotkey_press_hook = keyboard.on_press_key(
                    self._hotkey, lambda e: gate.key_down(_other_modifier_held())
                )
                self._hotkey_release_hook = keyboard.on_release_key(
                    self._hotkey, lambda e: gate.key_up()
                )
                self._hold_other_hook = keyboard.hook(_on_any_key)
            else:
                self._hotkey_press_hook = keyboard.on_press_key(
                    self._hotkey, lambda e: self._hotkey_bridge.press_requested.emit()
                )
                self._hotkey_release_hook = keyboard.on_release_key(
                    self._hotkey, lambda e: self._hotkey_bridge.release_requested.emit()
                )
            second = hotkey_settings.get_second_hotkey()
            if second and second != self._hotkey and hotkey_license.is_pro():
                self._alt_press_hook = keyboard.on_press_key(
                    second, lambda e: self._hotkey_bridge.alt_press_requested.emit()
                )
                self._alt_release_hook = keyboard.on_release_key(
                    second, lambda e: self._hotkey_bridge.alt_release_requested.emit()
                )
            inbox_key = hotkey_settings.get_inbox_hotkey()
            if inbox_key and inbox_key not in (self._hotkey, second):
                self._inbox_press_hook = keyboard.on_press_key(
                    inbox_key, lambda e: self._hotkey_bridge.inbox_press_requested.emit()
                )
                self._inbox_release_hook = keyboard.on_release_key(
                    inbox_key, lambda e: self._hotkey_bridge.inbox_release_requested.emit()
                )
            ask_key = hotkey_settings.get_ask_hotkey()
            if ask_key and ask_key not in (self._hotkey, second, inbox_key):
                # Kept from the app in front: F6 held there moves the focus
                # (browsers, Word), which drops the selection the answer replaces.
                self._ask_press_hook = keyboard.hook_key(
                    ask_key, self._on_ask_key_event, suppress=True
                )
            translate_key = hotkey_settings.get_translate_hotkey()
            if translate_key and translate_key not in (self._hotkey, second, inbox_key, ask_key):
                # Kept from the app, like the Ask key.
                self._translate_hook = keyboard.hook_key(
                    translate_key, self._on_translate_key_event, suppress=True
                )
            hands_free_key = hotkey_settings.get_hands_free_hotkey()
            if hands_free_key and hands_free_key not in (
                self._hotkey, second, inbox_key, ask_key, translate_key
            ):
                # Kept from the app too (F4 repeats the last action in Word).
                self._hands_free_hook = keyboard.hook_key(
                    hands_free_key, self._on_hands_free_key_event, suppress=True
                )
            redo_key = hotkey_settings.get_redo_hotkey()
            if redo_key and redo_key not in (
                self._hotkey, second, inbox_key, ask_key, translate_key, hands_free_key
            ):
                self._redo_hook = keyboard.hook_key(redo_key, self._on_redo_key, suppress=True)
        except Exception as exc:  # noqa: BLE001
            # Global hooks can fail without admin rights on some systems;
            # the app still works fine via the on-screen button, but the
            # user needs to actually be told the hotkey won't work --
            # silently swallowing this left them with no clue why
            # dictating into other apps never did anything.
            self._hotkey_registration_error = str(exc)
            firstrun.step("hotkey_failed", code=firstrun.classify_hotkey_error(str(exc)))

        self._update_hotkey_hint()

    def _refresh_language_badge(self) -> None:
        """Keeps the dictation-language badge (top-right, next to the
        settings gear) in sync with the persisted setting -- so the current
        language is visible at a glance in the main window itself, not only
        inside the Settings dialog."""
        code = hotkey_settings.get_language()
        name = next(
            (n for c, n in hotkey_settings.AVAILABLE_LANGUAGES if c == code), "Auto-detect"
        )
        self.language_badge.setText(name)
        language_menu = getattr(self, "_language_menu", None)
        if language_menu is not None:
            language_menu.sync()

    def _on_tray_language_changed(self, _code: str | None, name: str) -> None:
        """A language was picked from the tray menu: refresh the badge and confirm it."""
        self._refresh_language_badge()
        if self.tray_icon is not None:
            self._tray_notify(
                "VoxScribe",
                f"Dictation language: {name}",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )

    def _update_hotkey_hint(self) -> None:
        toggle = hotkey_settings.get_talk_mode() == "toggle"
        self._hero_title.setText("Press to talk, anywhere" if toggle else "Hold to talk, anywhere")
        self._hero_subtitle.setText(
            f"{'Press again' if toggle else 'Let go'}, and your words are typed where "
            "your cursor is."
        )
        if self._hotkey_registration_error:
            # No room for the icon/badge layout here -- collapse to one
            # full-width error line instead.
            self._hotkey_hint_icon.hide()
            self._hotkey_hint_prefix.hide()
            self._hotkey_badge.hide()
            self._hotkey_hint_suffix.setObjectName("hotkeyHintError")
            self._hotkey_hint_suffix.setText(
                f"Global {self._hotkey.upper()} hotkey unavailable "
                f"({self._hotkey_registration_error}). Use the Start/Stop button above instead."
            )
        else:
            self._hotkey_hint_icon.show()
            self._hotkey_hint_prefix.setText("Press" if toggle else "Hold")
            self._hotkey_hint_prefix.show()
            self._hotkey_badge.show()
            self._hotkey_badge.setText(self._hotkey.upper())
            self._hotkey_hint_suffix.setObjectName("hotkeyHint")
            self._hotkey_hint_suffix.setText(
                "in any app to talk, again to stop" if toggle else "in any app to talk"
            )
        self._hotkey_hint_suffix.style().unpolish(self._hotkey_hint_suffix)
        self._hotkey_hint_suffix.style().polish(self._hotkey_hint_suffix)

    @staticmethod
    def _new_settings_combo() -> QComboBox:
        """A QComboBox wouldn't otherwise shrink below its longest item's
        unwrapped text width (confirmed via measurement: one combo alone
        demanded 439px), which forced the whole Settings dialog wider than
        its fixed width and produced an unwanted horizontal scrollbar. The
        adjust policy below caps how much the closed box's *own* width
        counts toward its size hint -- the dropdown popup still shows full,
        untruncated item text regardless."""
        combo = _SettingsComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(20)
        combo.setMinimumHeight(36)
        return combo

    def _open_settings_dialog(self) -> None:
        """Opens Settings as a full page inside the main window: a category
        list on the left and the chosen category's controls on the right,
        grouped by what the settings do. Reachable from the sidebar's
        Settings button, the language badge and the tray menu. Nothing is
        saved until "Save changes"; "Cancel" (or leaving through the sidebar)
        discards."""
        self._show_and_raise()
        if getattr(self, "_settings_close", None) is not None:
            # Already open: jump to the requested section instead of
            # rebuilding the page, so unsaved edits are not thrown away.
            if self._settings_open_section:
                self._settings_show_section(self._settings_open_section)
            self._settings_open_section = 0
            return

        dialog = QWidget()
        dialog.setObjectName("settingsPage")
        dialog.setStyleSheet(SETTINGS_DIALOG_STYLESHEET)

        outer_layout = QVBoxLayout(dialog)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        header = QWidget()
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(28, 18, 28, 14)
        header_row.setSpacing(10)
        header_title = QLabel("Settings")
        header_title.setObjectName("settingsPageTitle")
        header_row.addWidget(header_title)
        search_edit = QLineEdit()
        search_edit.setObjectName("settingsSearch")
        search_edit.setPlaceholderText("Search settings  (Ctrl+F)")
        search_edit.setClearButtonEnabled(True)
        search_edit.setFixedWidth(280)
        search_edit.setMinimumHeight(34)
        header_row.addSpacing(14)
        header_row.addWidget(search_edit)
        header_row.addStretch(1)
        unsaved_chip = QLabel("")
        unsaved_chip.setObjectName("settingsUnsaved")
        header_row.addWidget(unsaved_chip)
        cancel_button = QPushButton("Close")
        cancel_button.setObjectName("ghostButton")
        cancel_button.setCursor(Qt.PointingHandCursor)
        save_button = QPushButton("Save changes")
        save_button.setObjectName("primaryOutlineButton")
        save_button.setCursor(Qt.PointingHandCursor)
        header_row.addWidget(cancel_button)
        header_row.addWidget(save_button)
        outer_layout.addWidget(header)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        outer_layout.addLayout(body, stretch=1)

        nav = QWidget()
        nav.setObjectName("settingsNav")
        nav.setFixedWidth(168)
        nav_layout = QVBoxLayout(nav)
        nav_layout.setContentsMargins(12, 4, 12, 12)
        nav_layout.setSpacing(4)
        body.addWidget(nav)

        section_stack = QStackedWidget()
        body.addWidget(section_stack, stretch=1)

        section_buttons: list[QPushButton] = []

        def _show_section(index: int) -> None:
            section_stack.setCurrentIndex(index)
            for i, btn in enumerate(section_buttons):
                btn.setChecked(i == index)

        def _new_section(title: str) -> _SettingsPage:
            index = len(section_buttons)
            btn = QPushButton(title)
            btn.setObjectName("sidebarNavButton")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setCheckable(True)
            btn.setMinimumHeight(36)
            btn.clicked.connect(lambda: _show_section(index))
            nav_layout.addWidget(btn)
            section_buttons.append(btn)

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            page_content = QWidget()
            page_content.setMaximumWidth(760)
            page_layout = QVBoxLayout(page_content)
            page_layout.setContentsMargins(28, 4, 28, 24)
            page_layout.setSpacing(0)
            title_label = QLabel(title)
            title_label.setObjectName("settingsPageTitle")
            page_layout.addWidget(title_label)
            page_layout.addSpacing(10)
            page_layout.addStretch(1)
            holder = QWidget()
            holder_row = QHBoxLayout(holder)
            holder_row.setContentsMargins(0, 0, 0, 0)
            holder_row.addWidget(page_content, stretch=1)
            holder_row.addStretch(0)
            scroll.setWidget(holder)
            section_stack.addWidget(scroll)
            return _SettingsPage(page_layout)

        general = _new_section("General")
        speech = _new_section("Speech")
        audio = _new_section("Audio")
        text = _new_section("Text")
        pro = _new_section("Pro")
        files = _new_section("Files")
        privacy = _new_section("Privacy")
        about = _new_section("About")
        nav_layout.addStretch(1)
        _show_section(self._settings_open_section)
        self._settings_open_section = 0
        self._settings_show_section = _show_section

        # The controls are made first and placed into rows further down, under
        # "Placing". Code up here can ask for a refresh through this dict.
        notify = {"edited": lambda: None, "states": lambda: None}

        license_status_label = QLabel()
        license_status_label.setWordWrap(True)
        license_status_label.setObjectName("settingsRowName")

        license_benefits_label = QLabel(
            "What Pro adds:\n"
            "- The Ask key: select text anywhere and say what to do with it, or ask "
            "what you said before and get the answer from your own Library.\n"
            "- The Translate key: speak one language and type another, translated "
            "on this PC.\n"
            "- The Hands-free key: tap once and keep talking.\n"
            "- Fill a whole form by voice, and rewrite text by saying how.\n"
            "- Turn a link to audio or video into text, and get a summary.\n"
            "- Kits: a ready setup for your kind of work.\n"
            "- Snippets and fill-in templates with live {date}, {time} and {clipboard}.\n"
            "- Settings for each app, modes that switch by app, a second language key "
            "and speaker labels on files.\n"
            "- More words in the word packs, and offline mode with a connection log.\n"
            "- Medium and Large Whisper models for higher accuracy (they need a faster PC).\n"
            "The Ask, Translate and Hands-free keys, form fill, the assistant, links and "
            f"summaries give you {hotkey_settings.FREE_FEATURE_TRIALS} free tries each. "
            "Dictation stays free, with no account."
        )
        license_benefits_label.setWordWrap(True)
        license_benefits_label.setObjectName("settingsHelp")

        license_buy_button = QPushButton("Get Pro")
        license_buy_button.setObjectName("primaryOutlineButton")
        license_buy_button.setCursor(Qt.PointingHandCursor)
        def _open_buy_page() -> None:
            firstrun.step("pro_buy_clicked", code="settings")
            webbrowser.open("https://hmamster3.gumroad.com/l/tbsfom?utm_source=windows_app")

        license_buy_button.clicked.connect(_open_buy_page)

        license_key_edit = QLineEdit()
        license_key_edit.setPlaceholderText("Paste your license key")
        license_key_edit.setMinimumHeight(36)

        license_unlock_button = QPushButton("Unlock")
        license_unlock_button.setObjectName("secondaryButton")
        license_unlock_button.setCursor(Qt.PointingHandCursor)
        license_remove_button = QPushButton("Remove license")
        license_remove_button.setObjectName("ghostButton")
        license_remove_button.setCursor(Qt.PointingHandCursor)

        def _refresh_license_ui() -> None:
            stored_key = hotkey_license.get_license_key() or ""
            expires = hotkey_license.license_expiry(stored_key) if stored_key else None
            if hotkey_license.is_pro():
                if expires:
                    license_status_label.setText(
                        f"✓ Pro unlocked until {expires:%d %B %Y}. Thank you for supporting "
                        "VoxScribe. Renew on Gumroad and paste the new key before then."
                    )
                else:
                    license_status_label.setText(
                        "✓ Pro unlocked. Thank you for supporting VoxScribe."
                    )
                _show_license_rows(False)
            else:
                if stored_key and hotkey_license.is_expired(stored_key):
                    license_status_label.setText(
                        f"Your Pro key expired on {expires:%d %B %Y}. Dictation stays free. "
                        "Renew Pro and paste the new key below to unlock Pro again."
                    )
                else:
                    license_status_label.setText("You have the free version")
                _show_license_rows(True)

        def _try_unlock_license() -> None:
            key = license_key_edit.text()
            license_status_label.setText("Activating...")
            license_unlock_button.setEnabled(False)
            # Let the "Activating..." label actually paint before the
            # blocking network call below -- there's no QThread here (this
            # is a one-off, user-initiated click, not a recurring
            # background task), so without this the dialog would otherwise
            # look frozen for the duration of the request.
            QApplication.processEvents()

            ok, message = hotkey_license.activate_online(key)
            firstrun.step("pro_activation", code=firstrun.classify_activation(ok, message))
            license_unlock_button.setEnabled(True)
            if not ok:
                license_status_label.setText(message or "Activation failed. Try again.")
                return

            if hotkey_license.set_license_key(key):
                license_key_edit.clear()
                _refresh_license_ui()
            else:
                # Passed online activation but failed local verification --
                # shouldn't happen (activate_online already checks this
                # first), but don't silently claim success if it somehow did.
                license_status_label.setText(
                    "That key isn't valid. Check for typos and try again."
                )

        def _remove_license() -> None:
            # Frees this PC's slot on the server first, so the key can move to
            # a new PC without writing to support. Removed here either way.
            key = hotkey_license.get_license_key() or ""
            license_status_label.setText("Removing...")
            license_remove_button.setEnabled(False)
            QApplication.processEvents()
            ok, message = hotkey_license.deactivate_online(key)
            license_remove_button.setEnabled(True)
            hotkey_license.clear_license_key()
            _refresh_license_ui()
            if ok:
                license_status_label.setText(
                    "License removed from this PC. The key is free to use on another PC."
                )
            else:
                license_status_label.setText(
                    "License removed from this PC, but the server could not be reached, "
                    f"so this PC may still count as one of the key's two. ({message}) "
                    "Unlock and remove again when online to free it."
                )

        license_unlock_button.clicked.connect(_try_unlock_license)
        license_remove_button.clicked.connect(_remove_license)

        combo = self._new_settings_combo()
        for key in hotkey_settings.AVAILABLE_HOTKEYS:
            combo.addItem(key.upper(), key)
        combo.setCurrentIndex(hotkey_settings.AVAILABLE_HOTKEYS.index(self._hotkey))

        hotkey_hint = QLabel(
            "LEFT SHIFT: hold it alone for a moment. Normal typing never starts a "
            "recording, but a long Shift+click can."
        )
        hotkey_hint.setObjectName("settingsHint")
        hotkey_hint.setWordWrap(True)

        talk_mode_combo = self._new_settings_combo()
        for mode, label in hotkey_settings.AVAILABLE_TALK_MODES:
            talk_mode_combo.addItem(label, mode)
        current_talk_mode = hotkey_settings.get_talk_mode()
        for i in range(talk_mode_combo.count()):
            if talk_mode_combo.itemData(i) == current_talk_mode:
                talk_mode_combo.setCurrentIndex(i)
                break

        mic_combo = self._new_settings_combo()
        mic_combo.addItem("Auto-detect (recommended)", None)
        for idx, name in list_input_devices():
            mic_combo.addItem(name, idx)
        current_device = hotkey_settings.get_input_device()
        saved_name = hotkey_settings.get_input_device_name()
        if saved_name:
            # Device numbers shift as devices come and go; the name does not.
            current_device = find_input_device(saved_name)
        for i in range(mic_combo.count()):
            if mic_combo.itemData(i) == current_device:
                mic_combo.setCurrentIndex(i)
                break

        mic_test_button = QPushButton("Test")
        mic_test_button.setObjectName("secondaryButton")
        mic_test_button.setCursor(Qt.PointingHandCursor)

        mic_level_bar = QProgressBar()
        mic_level_bar.setObjectName("micLevelMeter")
        mic_level_bar.setRange(0, 100)
        mic_level_bar.setTextVisible(False)
        mic_level_bar.hide()

        mic_test_status = QLabel("")
        mic_test_status.setObjectName("settingsHint")
        mic_test_status.setWordWrap(True)
        mic_test_status.hide()

        keep_ready_checkbox = QCheckBox("Keep the microphone ready")
        keep_ready_checkbox.setChecked(hotkey_settings.get_keep_mic_ready_enabled())

        keep_ready_hint = QLabel(
            "Keeps the microphone open so your first word isn't cut off. Only the "
            "last half second is kept, in memory, and nothing is typed until you "
            "press your key. Windows shows the microphone as in use, and a Bluetooth "
            "headset may sound worse."
        )
        keep_ready_hint.setObjectName("settingsHint")
        keep_ready_hint.setWordWrap(True)

        mic_test_state: dict = {"thread": None, "timer": None, "peak_seen": 0.0}

        def _stop_mic_test(final_message: str | None = None) -> None:
            timer = mic_test_state["timer"]
            if timer is not None:
                timer.stop()
                mic_test_state["timer"] = None
            thread = mic_test_state["thread"]
            if thread is not None:
                thread.stop()
                thread.wait(1000)
                mic_test_state["thread"] = None
            mic_test_button.setText("Test")
            mic_level_bar.hide()
            if final_message is not None:
                mic_test_status.setText(final_message)
                mic_test_status.show()
            else:
                mic_test_status.hide()

        def _on_mic_level(peak: float) -> None:
            mic_test_state["peak_seen"] = max(mic_test_state["peak_seen"], peak)
            mic_level_bar.setValue(min(100, int(peak * 100)))
            clipping = peak >= 0.98
            mic_level_bar.setProperty("clipping", clipping)
            mic_level_bar.style().unpolish(mic_level_bar)
            mic_level_bar.style().polish(mic_level_bar)
            mic_test_status.setText(
                "Too loud. Move back from the mic or lower the input volume."
                if clipping
                else "Listening... talk normally."
            )

        def _on_mic_test_failed(message: str) -> None:
            _stop_mic_test(f"Couldn't test this microphone: {message}")

        def _on_mic_test_timeout() -> None:
            if mic_test_state["peak_seen"] < 0.03:
                _stop_mic_test(
                    "No sound heard. Check the microphone you picked and that it isn't muted."
                )
            else:
                _stop_mic_test("Test done. Your microphone works.")

        def _start_mic_test() -> None:
            chosen = mic_combo.currentData()
            device = resolve_input_device(chosen, device_label(chosen))
            mic_test_state["peak_seen"] = 0.0
            mic_level_bar.setValue(0)
            mic_level_bar.setProperty("clipping", False)
            mic_level_bar.show()
            mic_test_status.setText("Listening... talk normally.")
            mic_test_status.show()
            mic_test_button.setText("Stop")

            thread = MicTestThread(device)
            thread.level.connect(_on_mic_level)
            thread.failed.connect(_on_mic_test_failed)
            thread.start()
            mic_test_state["thread"] = thread

            timer = QTimer(dialog)
            timer.setSingleShot(True)
            timer.timeout.connect(_on_mic_test_timeout)
            timer.start(5000)
            mic_test_state["timer"] = timer

        def _toggle_mic_test() -> None:
            if mic_test_state["thread"] is not None:
                _stop_mic_test()
            else:
                _start_mic_test()

        mic_test_button.clicked.connect(_toggle_mic_test)

        language_combo = self._new_settings_combo()
        for code, name in hotkey_settings.AVAILABLE_LANGUAGES:
            language_combo.addItem(name, code)
        current_language = hotkey_settings.get_language()
        for i in range(language_combo.count()):
            if language_combo.itemData(i) == current_language:
                language_combo.setCurrentIndex(i)
                break

        translate_checkbox = QCheckBox("Translate to English")
        translate_checkbox.setChecked(hotkey_settings.get_translate_to_english_enabled())

        translate_hint = QLabel(
            "Speak in the language above and get English text. Uses the Whisper model "
            "you already have."
        )
        translate_hint.setObjectName("settingsHint")
        translate_hint.setWordWrap(True)

        _run_download = self._run_download

        engine_combo = self._new_settings_combo()
        engine_combo.addItem("Whisper: all languages (default)", engines.SPEECH_ENGINE_WHISPER)
        engine_combo.addItem(
            "Automatic: the best downloaded model for your language", engines.SPEECH_ENGINE_AUTO
        )
        for model_id, model in engines.MODELS.items():
            engine_combo.addItem(model.label, model_id)
        engine_combo.setCurrentIndex(
            max(0, engine_combo.findData(hotkey_settings.get_speech_engine()))
        )

        engine_hint = QLabel(
            "Extra models, downloaded only when you ask. They work offline and are "
            "used when you pick a language above instead of Auto-detect. Whisper does "
            "everything else. Restart VoxScribe after changing this."
        )
        engine_hint.setObjectName("settingsHint")
        engine_hint.setWordWrap(True)

        models_box = QVBoxLayout()
        models_box.setSpacing(12)
        model_rows: dict[str, tuple[QLabel, QPushButton]] = {}

        def _refresh_engine_rows() -> None:
            item_model = engine_combo.model()
            for i in range(engine_combo.count()):
                model_id = engine_combo.itemData(i)
                if model_id in engines.MODELS:
                    item_model.item(i).setEnabled(engines.is_ready(engines.MODELS[model_id]))
            for model_id, (status_label, button) in model_rows.items():
                ready = engines.is_ready(engines.MODELS[model_id])
                status_label.setText("Downloaded" if ready else "Not downloaded")
                button.setText("Remove" if ready else "Download")
            chosen = engine_combo.currentData()
            if chosen in engines.MODELS and not engines.is_ready(engines.MODELS[chosen]):
                engine_combo.setCurrentIndex(0)
            notify["states"]()

        def _on_model_button(model_id: str) -> None:
            model = engines.MODELS[model_id]
            if engines.is_ready(model):
                if _ask_yes(
                    self,
                    "Remove model?",
                    f"Delete {model.label} from this PC? You can download it again.",
                ):
                    engines.remove(model)
                    _refresh_engine_rows()
                return
            _run_download(
                f"Download {model.label}?",
                f"This downloads {model.label} (about {model.download_mb} MB) from GitHub. "
                f"{progress.expected_time(model.download_mb)} "
                "Nothing about your voice is sent. Continue?",
                lambda report, m=model: engines.download(m, report),
                _refresh_engine_rows,
            )

        for model_id, model in engines.MODELS.items():
            row_label = QLabel(f"{model.label} ({model.download_mb} MB)")
            row_label.setWordWrap(True)
            row_hint = QLabel(model.description)
            row_hint.setObjectName("settingsHint")
            row_hint.setWordWrap(True)
            status_label = QLabel()
            status_label.setObjectName("settingsHint")
            button = QPushButton()
            button.setObjectName("secondaryButton")
            button.setCursor(Qt.PointingHandCursor)
            button.setMinimumHeight(30)
            button.clicked.connect(lambda _checked=False, mid=model_id: _on_model_button(mid))
            model_rows[model_id] = (status_label, button)
            row = QHBoxLayout()
            text_column = QVBoxLayout()
            text_column.setSpacing(2)
            text_column.addWidget(row_label)
            text_column.addWidget(row_hint)
            row.addLayout(text_column, stretch=1)
            row.addWidget(status_label)
            row.addWidget(button)
            models_box.addLayout(row)

        _refresh_engine_rows()

        model_combo = self._new_settings_combo()
        for size, label in hotkey_settings.AVAILABLE_MODEL_SIZES:
            model_combo.addItem(label, size)
        current_model_size = hotkey_settings.get_model_size()
        for i in range(model_combo.count()):
            if model_combo.itemData(i) == current_model_size:
                model_combo.setCurrentIndex(i)
                break

        model_hint = QLabel(
            "Takes effect after restarting VoxScribe. Switching to a size not "
            "already downloaded needs internet on next launch."
        )
        model_hint.setObjectName("settingsHint")
        model_hint.setWordWrap(True)

        # Speed depends on the PC far more than a label can say, so let people
        # measure it with their own voice before picking (app/speed_test.py).
        speed_row = QHBoxLayout()
        speed_test_button = QPushButton("Test speed on this PC...")
        speed_test_button.setObjectName("secondaryButton")
        speed_test_button.setCursor(Qt.PointingHandCursor)
        speed_test_button.setMinimumHeight(32)
        speed_test_button.clicked.connect(
            lambda: SpeedTestDialog(SETTINGS_DIALOG_STYLESHEET, self.transcriber, self).exec()
        )
        speed_row.addWidget(speed_test_button)
        speed_row.addStretch(1)

        def _update_model_lock_state() -> None:
            unlocked = hotkey_license.is_pro()
            item_model = model_combo.model()
            for i in range(model_combo.count()):
                if model_combo.itemData(i) in hotkey_settings.PRO_MODEL_SIZES:
                    item_model.item(i).setEnabled(unlocked)
            hint = (
                "Faster models type sooner; more accurate ones get names and quiet "
                "speech right more often. Takes effect after restarting VoxScribe. "
                "A model not already downloaded needs internet on next launch."
            )
            if not unlocked:
                hint += " The three most accurate models need Pro."
            if model_combo.currentData() in hotkey_settings.NO_TRANSLATE_MODEL_SIZES:
                hint += (
                    " Large turbo cannot translate: Translate to English needs "
                    "another model."
                )
            model_hint.setText(hint)

        _update_model_lock_state()
        model_combo.currentIndexChanged.connect(_update_model_lock_state)
        license_unlock_button.clicked.connect(_update_model_lock_state)
        license_remove_button.clicked.connect(_update_model_lock_state)

        gpu_info = gpu.status()
        gpu_checkbox = QCheckBox("Use my NVIDIA graphics card")
        gpu_checkbox.setChecked(
            hotkey_settings.get_gpu_acceleration_enabled() and gpu_info.gpu_count > 0
        )
        gpu_checkbox.setEnabled(gpu_info.gpu_count > 0)

        gpu_hint = QLabel()
        gpu_hint.setObjectName("settingsHint")
        gpu_hint.setWordWrap(True)

        def _update_gpu_hint() -> None:
            if store.is_store():
                gpu_hint.setText(
                    "Only in the version from voxscribe.dev: it needs NVIDIA files that "
                    "Windows can block here. This version uses your processor."
                )
            elif gpu_info.gpu_count == 0:
                gpu_hint.setText(
                    "No NVIDIA graphics card found. Only NVIDIA cards are supported "
                    "for now. VoxScribe uses your processor, which works everywhere."
                )
            elif gpu_info.libs_ready and gpu_info.compute_type is None:
                gpu_hint.setText(
                    f"{gpu_info.name or 'Your graphics card'} is too old to be faster "
                    "than your processor, so VoxScribe keeps using the processor."
                )
            else:
                gpu_hint.setText(
                    f"{gpu_info.name or 'NVIDIA card'} found. Runs the speech model on the "
                    "graphics card, which can be much faster on a recent card. Needs a "
                    f"one-time download of about {gpu.APPROX_DOWNLOAD_MB / 1000:.1f} GB "
                    "(NVIDIA's own libraries). "
                    "Takes effect after restarting VoxScribe. If anything goes wrong, "
                    "VoxScribe switches back to your processor by itself."
                )

        _update_gpu_hint()

        def _on_gpu_toggled(checked: bool) -> None:
            if not checked or gpu.libs_ready():
                return

            def _undo() -> None:
                gpu_checkbox.blockSignals(True)
                gpu_checkbox.setChecked(False)
                gpu_checkbox.blockSignals(False)
                notify["states"]()

            def _downloaded() -> None:
                nonlocal gpu_info
                gpu_info = gpu.status()
                if gpu_info.compute_type is None:
                    _update_gpu_hint()
                else:
                    gpu_hint.setText(
                        "Downloaded. Save, then restart VoxScribe to use the graphics card."
                    )

            _run_download(
                "Download GPU libraries?",
                f"This downloads NVIDIA's CUDA libraries once (about {gpu.APPROX_DOWNLOAD_MB} MB) "
                "from PyPI, where NVIDIA publishes them. "
                f"{progress.expected_time(gpu.APPROX_DOWNLOAD_MB)} "
                "Nothing about your voice is sent. "
                "Continue?",
                gpu.download_libs,
                _downloaded,
                _undo,
            )

        gpu_checkbox.toggled.connect(_on_gpu_toggled)

        cleanup_checkbox = QCheckBox('Clean up "um" and "uh"')
        cleanup_checkbox.setChecked(hotkey_settings.get_cleanup_enabled())

        voice_commands_checkbox = QCheckBox('Voice commands, like "new line"')
        voice_commands_checkbox.setChecked(hotkey_settings.get_voice_commands_enabled())

        voice_commands_hint = QLabel(
            'Say "period", "comma", "question mark", "new line" or "new paragraph" to type it. '
            '"Open quote" and "close quote" work too. To fix what was typed, say "scratch that", '
            '"delete last word", "delete last sentence", "capitalize that", "all caps", '
            '"lowercase that" or "replace X with Y".'
        )
        voice_commands_hint.setObjectName("settingsHint")
        voice_commands_hint.setWordWrap(True)

        form_fill_checkbox = QCheckBox("Fill forms by voice")
        form_fill_checkbox.setChecked(hotkey_settings.get_form_fill_enabled())

        form_fill_hint = QLabel(
            'Say "Name Sam Lee, phone 0100 123 4567, email sam at gmail dot com" '
            "and each part goes into the box with that label, in a browser or any "
            "app. Only a sentence that starts with a label and names at least two "
            "boxes fills a form; password boxes are never touched. Pro, with "
            f"{hotkey_settings.FREE_FEATURE_TRIALS} free tries."
        )
        form_fill_hint.setObjectName("settingsHint")
        form_fill_hint.setWordWrap(True)

        send_it_checkbox = QCheckBox('Say "send it" to press Enter')
        send_it_checkbox.setChecked(hotkey_settings.get_send_it_enabled())

        send_it_hint = QLabel(
            'Say "send it" at the end, after a short pause, to press Enter for you. '
            "Useful in chat apps. Off by default, because the message goes out before "
            "you can read it again."
        )
        send_it_hint.setObjectName("settingsHint")
        send_it_hint.setWordWrap(True)

        spoken_formats_checkbox = QCheckBox("Write numbers the way my field does")
        spoken_formats_checkbox.setChecked(hotkey_settings.get_spoken_formats_enabled())

        spoken_formats_hint = QLabel(
            "Follows the word packs you switched on. Medical: one twenty over "
            "eighty becomes 120/80, five milligrams twice daily becomes 5 mg BID. Law: "
            "section twelve subsection b becomes section 12(b). Business: fifty thousand "
            "dollars becomes $50,000, q three becomes Q3. A number is only rewritten "
            "next to the unit or word that shows what it is. Off by default."
        )
        spoken_formats_hint.setObjectName("settingsHint")
        spoken_formats_hint.setWordWrap(True)

        unsure_checkbox = QCheckBox("Underline words it is unsure about")
        unsure_checkbox.setChecked(hotkey_settings.get_mark_unsure_words())

        unsure_hint = QLabel(
            "Underlines the words VoxScribe was least sure about on the Dictation "
            "page, so you can check them first. What is typed in other apps stays the "
            "same. Works with Whisper and Parakeet. Whisper gets a little slower."
        )
        unsure_hint.setObjectName("settingsHint")
        unsure_hint.setWordWrap(True)

        arabic_terms_checkbox = QCheckBox(
            "Keep English words in English letters (Arabic, Hindi)"
        )
        arabic_terms_checkbox.setChecked(hotkey_settings.get_arabic_terms_enabled())

        arabic_terms_hint = QLabel(
            "When you mix English words into Arabic or Hindi, speech models write them "
            "in Arabic or Devanagari letters (ميتنج, मीटिंग). This swaps a short list of "
            "common work words back (meeting, report, client, launch, update, pricing, email...). "
            "Only those words change. Off by default."
        )
        arabic_terms_hint.setObjectName("settingsHint")
        arabic_terms_hint.setWordWrap(True)

        vocab_edit = QLineEdit()
        vocab_edit.setPlaceholderText("e.g. VoxScribe, Ahmed, faster-whisper")
        vocab_edit.setText(", ".join(hotkey_settings.get_custom_vocabulary()))
        vocab_edit.setMinimumHeight(36)

        vocab_hint = QLabel(
            "Names and special words Whisper often gets wrong, with commas between "
            "them. It helps, but can't promise a match."
        )
        vocab_hint.setObjectName("settingsHint")
        vocab_hint.setWordWrap(True)

        window_context_checkbox = QCheckBox("Use names from the window I am typing into")
        window_context_checkbox.setChecked(hotkey_settings.get_window_context_enabled())

        window_context_hint = QLabel(
            "Reads the title of the focused window, such as a file or project name, and "
            "gives its names to the speech model as hints. The title is read on this PC "
            "and never leaves it. Works with the Whisper models."
        )
        window_context_hint.setObjectName("settingsHint")
        window_context_hint.setWordWrap(True)

        packs_box = QVBoxLayout()
        packs_box.setSpacing(4)
        pack_checks: dict[str, QCheckBox] = {}
        enabled_packs = set(hotkey_settings.get_enabled_packs())

        def _fill_packs() -> None:
            while packs_box.count():
                item = packs_box.takeAt(0)
                if item.widget() is not None:
                    item.widget().deleteLater()
                elif item.layout() is not None:
                    while item.layout().count():
                        inner = item.layout().takeAt(0)
                        if inner.widget() is not None:
                            inner.widget().deleteLater()
            pack_checks.clear()
            for pack_id, label, count in term_packs.available_packs():
                row = QHBoxLayout()
                extra = term_packs.pro_term_count(pack_id)
                if not extra:
                    shown = f"{label} ({count} terms)"
                elif hotkey_license.is_pro():
                    shown = f"{label} ({count + extra} terms with Pro)"
                else:
                    shown = f"{label} ({count} terms, {extra} more with Pro)"
                check = QCheckBox(shown)
                check.setChecked(pack_id in enabled_packs)
                check.toggled.connect(lambda _on: notify["edited"]())
                pack_checks[pack_id] = check
                row.addWidget(check)
                if pack_id.startswith(term_packs.USER_PREFIX):
                    remove_pack = QPushButton("Remove")
                    remove_pack.setObjectName("secondaryButton")
                    remove_pack.setCursor(Qt.PointingHandCursor)
                    remove_pack.clicked.connect(lambda _=False, p=pack_id: _remove_pack(p))
                    row.addWidget(remove_pack)
                row.addStretch(1)
                packs_box.addLayout(row)

        def _remove_pack(pack_id: str) -> None:
            _remember_pack_checks()
            enabled_packs.discard(pack_id)
            term_packs.remove_user_pack(pack_id)
            _fill_packs()
            notify["edited"]()

        def _remember_pack_checks() -> None:
            for pack_id, check in pack_checks.items():
                if check.isChecked():
                    enabled_packs.add(pack_id)
                else:
                    enabled_packs.discard(pack_id)

        _fill_packs()

        import_pack_button = QPushButton("Import a term file...")
        import_pack_button.setObjectName("secondaryButton")
        import_pack_button.setCursor(Qt.PointingHandCursor)
        import_pack_row = QHBoxLayout()
        import_pack_row.addWidget(import_pack_button)
        import_pack_row.addStretch(1)

        packs_hint = QLabel(
            "Ready-made word lists for a field. VoxScribe fixes how these words are "
            "written in your text (MRI, metformin, habeas corpus, EBITDA), whichever "
            "speech model you use, and hints Whisper toward them. Your own file is a "
            "plain text list, one term per line, kept on this PC. Nothing is downloaded."
        )
        packs_hint.setObjectName("settingsHint")
        packs_hint.setWordWrap(True)

        def _import_pack() -> None:
            path, _ = QFileDialog.getOpenFileName(
                dialog,
                "Import a term file",
                str(Path.home() / "Documents"),
                "Term lists (*.txt);;All files (*)",
            )
            if not path:
                return
            try:
                pack_id, label, count = term_packs.import_pack(Path(path))
            except (OSError, ValueError) as exc:
                packs_hint.setText(str(exc))
                return
            _remember_pack_checks()
            enabled_packs.add(pack_id)
            _fill_packs()
            notify["edited"]()
            packs_hint.setText(
                f"Added {label} with {count} terms and switched it on. Press Save to keep it."
            )

        import_pack_button.clicked.connect(_import_pack)

        replacements_edit = QTextEdit()
        replacements_edit.setPlainText(
            "\n".join(f"{a} => {b}" for a, b in replacements.get_replacements())
        )
        replacements_edit.setPlaceholderText("vox scribe => VoxScribe")
        replacements_edit.setFixedHeight(80)

        replacements_hint = QLabel(
            "One per line: heard => replacement. Whole words only, and capitals don't "
            "matter. Leave the right side empty to delete a word. Or click Fix a word "
            "on the Dictation page."
        )
        replacements_hint.setObjectName("settingsHint")
        replacements_hint.setWordWrap(True)

        word_lists_row = QHBoxLayout()
        export_lists_button = QPushButton("Export...")
        import_lists_button = QPushButton("Import...")
        for button in (export_lists_button, import_lists_button):
            button.setObjectName("secondaryButton")
            button.setCursor(Qt.PointingHandCursor)
            word_lists_row.addWidget(button)
        word_lists_row.addStretch(1)

        word_lists_result = QLabel(
            "One file with your vocabulary, replacements, learned words, snippets, "
            "templates and voice profile, for a backup, another PC or the Android app."
        )
        word_lists_result.setObjectName("settingsHint")
        word_lists_result.setWordWrap(True)

        def _vocabulary_in_box() -> list[str]:
            return [t.strip() for t in vocab_edit.text().split(",") if t.strip()]

        def _snippet_lines(text: str) -> list[tuple[str, str]]:
            found = []
            for line in text.splitlines():
                trigger, arrow, expansion = line.partition("=>")
                if arrow and trigger.strip():
                    found.append((trigger.strip(), expansion.strip()))
            return found

        def _export_word_lists() -> None:
            start = str(Path.home() / "Documents" / word_lists.DEFAULT_FILE_NAME)
            path, _ = QFileDialog.getSaveFileName(
                dialog, "Export my words", start, "VoxScribe word lists (*.json)"
            )
            if not path:
                return
            # What the boxes show now, so unsaved edits go along too.
            bundle = word_lists.Bundle(
                vocabulary=_vocabulary_in_box(),
                replacements=replacements.parse_replacements_text(
                    replacements_edit.toPlainText()
                ),
                learned=[(f.heard, f.fixed) for f in learned_words.all_fixes()],
                snippets=_snippet_lines(snippets_edit.toPlainText()),
                templates=[
                    (t.name, t.body) for t in templates.parse_lines(templates_edit.toPlainText())
                ],
                profile={
                    "field": voice_profile.get_field() or "",
                    "app": voice_profile.get_app() or "",
                },
            )
            try:
                Path(path).write_text(word_lists.export_bundle(bundle), encoding="utf-8")
            except OSError as exc:
                word_lists_result.setText(f"Could not save the file: {exc}")
                return
            counts = bundle.counts()
            parts = [
                f"{n} {name if n != 1 else name.rstrip('s')}"
                for name, n in (
                    ("vocabulary terms", counts["vocabulary"]),
                    ("replacements", counts["replacements"]),
                    ("learned words", counts["learned"]),
                    ("snippets", counts["snippets"]),
                    ("templates", counts["templates"]),
                )
                if n
            ]
            word_lists_result.setText(
                f"Saved {', '.join(parts) or 'your settings'} to {Path(path).name}. "
                "Open it on another PC, or in the Android app under Text tools."
            )

        def _import_word_lists() -> None:
            path, _ = QFileDialog.getOpenFileName(
                dialog,
                "Import my words",
                str(Path.home() / "Documents"),
                "Word lists (*.json *.txt);;All files (*)",
            )
            if not path:
                return
            try:
                bundle = word_lists.parse_file(
                    Path(path).read_text(encoding="utf-8", errors="replace")
                )
            except (OSError, ValueError) as exc:
                word_lists_result.setText(str(exc))
                return
            report = []
            # Word lists, snippets and templates go into the boxes to review;
            # Save keeps them, like any other edit here.
            current_vocabulary = _vocabulary_in_box()
            merged_vocabulary = vocab_learner.merge_vocabulary(
                current_vocabulary, bundle.vocabulary
            )
            new_terms = len(merged_vocabulary) - len(current_vocabulary)
            vocab_edit.setText(", ".join(merged_vocabulary))
            current_pairs = replacements.parse_replacements_text(replacements_edit.toPlainText())
            merged_pairs, added, changed = word_lists.merge_replacements(
                current_pairs, bundle.replacements
            )
            replacements_edit.setPlainText("\n".join(f"{a} => {b}" for a, b in merged_pairs))
            if new_terms:
                report.append(f"{new_terms} vocabulary term{'s' if new_terms != 1 else ''}")
            if added or changed:
                report.append(
                    f"{added} replacement{'s' if added != 1 else ''}"
                    + (f" ({changed} changed)" if changed else "")
                )
            if bundle.snippets:
                # The box holds one snippet per line, so a line break becomes a space.
                incoming = [(t, e.replace("\n", " ").strip()) for t, e in bundle.snippets]
                merged, s_added, s_changed = word_lists.merge_replacements(
                    _snippet_lines(snippets_edit.toPlainText()), incoming
                )
                if s_added or s_changed:
                    snippets_edit.setPlainText("\n".join(f"{a} => {b}" for a, b in merged))
                    note = "" if hotkey_license.is_pro() else ", kept only with Pro"
                    n = s_added + s_changed
                    report.append(f"{n} snippet{'s' if n != 1 else ''}{note}")
            if bundle.templates:
                in_box = templates.parse_lines(templates_edit.toPlainText())
                merged, t_added, t_changed = word_lists.merge_replacements(
                    [(t.name, t.body) for t in in_box], bundle.templates
                )
                if t_added or t_changed:
                    templates_edit.setPlainText(
                        templates.format_lines([templates.Template(n, b) for n, b in merged])
                    )
                    n = t_added + t_changed
                    report.append(f"{n} template{'s' if n != 1 else ''}")
            # Learned words are not in a box, so they are kept right away.
            before = set(learned_words.all_fixes())
            for heard, fixed in bundle.learned:
                learned_words.remember(learned_words.Fix(heard, fixed))
            learned = len(set(learned_words.all_fixes()) - before)
            if learned:
                report.append(f"{learned} learned word{'s' if learned != 1 else ''}")
                self._refresh_my_words()
            # A voice profile only fills in what this PC has not answered yet.
            field_id, app_id = bundle.profile.get("field"), bundle.profile.get("app")
            took_profile = False
            known_fields = {c.id for c in voice_profile.FIELDS}
            if field_id in known_fields and voice_profile.get_field() is None:
                voice_profile.apply_field(field_id)
                took_profile = True
            if app_id in {c.id for c in voice_profile.APPS} and voice_profile.get_app() is None:
                voice_profile.apply_app(app_id)
                took_profile = True
            if took_profile:
                report.append("your voice profile")
                self._refresh_my_words()
            if not report:
                word_lists_result.setText("Nothing new in that file. You already have it all.")
                return
            word_lists_result.setText(
                f"Added {', '.join(report)}. Review the boxes, then press Save changes."
            )

        export_lists_button.clicked.connect(_export_word_lists)
        import_lists_button.clicked.connect(_import_word_lists)

        teach_button = QPushButton("Start...")
        teach_button.setObjectName("secondaryButton")
        teach_button.setCursor(Qt.PointingHandCursor)
        teach_row = QHBoxLayout()
        teach_row.addWidget(teach_button)
        teach_row.addStretch(1)

        teach_hint = QLabel(
            "Read a short script (about three minutes). VoxScribe finds the words it "
            "mishears in your voice or accent and offers to fix them from then on. "
            "Recordings stay on this PC."
        )
        teach_hint.setObjectName("settingsHint")
        teach_hint.setWordWrap(True)

        def _teach_voice() -> None:
            if self.stream is not None:
                teach_hint.setText("Stop the current recording first, then try again.")
                return
            _remember_pack_checks()
            teach = TeachDialog(SETTINGS_DIALOG_STYLESHEET, self.transcriber, dialog)
            teach.exec()
            if not teach.accepted_pairs:
                return
            pairs = replacements.parse_replacements_text(replacements_edit.toPlainText())
            added = 0
            for heard, fix in teach.accepted_pairs:
                pairs, status = replacements.add_rule(pairs, heard, fix)
                added += status in ("added", "updated")
            replacements_edit.setPlainText("\n".join(f"{a} => {b}" for a, b in pairs))
            teach_hint.setText(
                f"Added {added} fix{'es' if added != 1 else ''} to Word replacements above. "
                "Review them, then press Save."
            )

        teach_button.clicked.connect(_teach_voice)

        snippets_edit = QTextEdit()
        snippets_edit.setPlainText(
            "\n".join(f"{trigger} => {expansion}" for trigger, expansion in snippets.get_snippets())
        )
        snippets_edit.setFixedHeight(90)

        snippets_hint = QLabel(
            "One per line: trigger phrase => text to type instead. Say the "
            "trigger alone to expand it. Expansions can include {date}, "
            "{time}, or {clipboard}, filled in live each time."
        )
        snippets_hint.setObjectName("settingsHint")
        snippets_hint.setWordWrap(True)

        def _update_snippets_lock_state() -> None:
            unlocked = hotkey_license.is_pro()
            snippets_edit.setEnabled(unlocked)
            snippets_hint.setText(
                (
                    "One per line: trigger phrase => text to type instead. Say the "
                    "trigger alone to expand it. Expansions can include {date}, "
                    "{time}, or {clipboard}, filled in live each time."
                )
                if unlocked
                else "Unlock Pro above to set up snippets."
            )

        _update_snippets_lock_state()
        license_unlock_button.clicked.connect(_update_snippets_lock_state)
        license_remove_button.clicked.connect(_update_snippets_lock_state)

        templates_edit = QTextEdit()
        templates_edit.setPlainText(templates.format_lines(templates.get_templates()))
        templates_edit.setPlaceholderText("bug report => Title: {title}\\nSteps: {steps}")
        templates_edit.setFixedHeight(90)

        templates_hint = QLabel(
            "One per line: name => text with {slots}. Use \\n for a line break. "
            'Say "template <name>" and VoxScribe asks for each slot in turn; say '
            '"skip" to leave one empty or "cancel" to stop. {date} and {time} '
            "fill themselves in."
        )
        templates_hint.setObjectName("settingsHint")
        templates_hint.setWordWrap(True)

        mode_combo = self._new_settings_combo()
        for mode_name, mode_text in modes.MODE_LABELS.items():
            mode_combo.addItem(mode_text, mode_name)
        mode_combo.setCurrentIndex(max(0, mode_combo.findData(hotkey_settings.get_mode())))
        auto_modes_checkbox = QCheckBox("Switch modes by app (Pro)")
        auto_modes_checkbox.setChecked(hotkey_settings.get_auto_modes_enabled())
        mode_hint = QLabel(
            "Chat: tidy text and no full stop at the end of a one-line message. "
            "Email: full sentences with punctuation. Code: code dictation. Notes: "
            "tidy text, nothing rewritten. With Pro and automatic switching, chat "
            "apps (Slack, Discord, WhatsApp, Teams) use Chat, Outlook and Thunderbird "
            "use Email, code editors and terminals use Code, and Word, Notion, Obsidian "
            "and Notepad use Notes; every other app uses the mode above. Decided from "
            "the program's name only, never from the screen."
        )
        mode_hint.setObjectName("settingsHint")
        mode_hint.setWordWrap(True)

        def _update_mode_lock_state() -> None:
            unlocked = hotkey_license.is_pro()
            item_model = mode_combo.model()
            for i in range(mode_combo.count()):
                if mode_combo.itemData(i) in modes.PRO_MODES:
                    item_model.item(i).setEnabled(unlocked)
            auto_modes_checkbox.setEnabled(unlocked)
            # On by default, but it only works with Pro, so free shows it off.
            auto_modes_checkbox.blockSignals(True)
            auto_modes_checkbox.setChecked(unlocked and hotkey_settings.get_auto_modes_enabled())
            auto_modes_checkbox.blockSignals(False)

        _update_mode_lock_state()
        license_unlock_button.clicked.connect(_update_mode_lock_state)
        license_remove_button.clicked.connect(_update_mode_lock_state)

        second_key_combo = self._new_settings_combo()
        second_key_combo.addItem("Off", "")
        for key in hotkey_settings.AVAILABLE_HOTKEYS:
            if key not in hotkey_settings.HOLD_DELAY_HOTKEYS:
                second_key_combo.addItem(key.upper(), key)
        second_key_combo.setCurrentIndex(
            max(0, second_key_combo.findData(hotkey_settings.get_second_hotkey()))
        )
        second_language_combo = self._new_settings_combo()
        for code, name in hotkey_settings.AVAILABLE_LANGUAGES:
            second_language_combo.addItem(name, code)
        second_language_combo.setCurrentIndex(
            max(0, second_language_combo.findData(hotkey_settings.get_second_language()))
        )

        second_hint = QLabel(
            "Hold this key to dictate in your second language."
        )
        second_hint.setObjectName("settingsHint")
        second_hint.setWordWrap(True)

        redo_key_combo = self._new_settings_combo()
        redo_key_combo.addItem("Off", "")
        for key in hotkey_settings.AVAILABLE_HOTKEYS:
            if key not in hotkey_settings.HOLD_DELAY_HOTKEYS:
                redo_key_combo.addItem(key.upper(), key)
        redo_key_combo.setCurrentIndex(
            max(0, redo_key_combo.findData(hotkey_settings.get_redo_hotkey()))
        )
        redo_hint = QLabel(
            "A word came out wrong? Press this key within 2 minutes. VoxScribe "
            "listens to the same recording again with a bigger model and retypes only "
            "what changed. Free uses Small. Pro uses Large turbo, Large or Medium, "
            "whichever you downloaded. Without one, the same model tries again more "
            "carefully. The recording is kept in memory only."
        )
        redo_hint.setObjectName("settingsHint")
        redo_hint.setWordWrap(True)

        inbox_key_combo = self._new_settings_combo()
        inbox_key_combo.addItem("Off", "")
        for key in hotkey_settings.AVAILABLE_HOTKEYS:
            if key not in hotkey_settings.HOLD_DELAY_HOTKEYS:
                inbox_key_combo.addItem(key.upper(), key)
        inbox_key_combo.setCurrentIndex(
            max(0, inbox_key_combo.findData(hotkey_settings.get_inbox_hotkey()))
        )
        inbox_path_edit = QLineEdit()
        inbox_path_edit.setText(hotkey_settings.get_inbox_path())
        inbox_path_edit.setMinimumHeight(36)
        inbox_browse = QPushButton("Browse...")
        inbox_browse.setObjectName("secondaryButton")
        inbox_browse.setCursor(Qt.PointingHandCursor)
        inbox_row = QHBoxLayout()
        inbox_row.addWidget(inbox_path_edit, stretch=1)
        inbox_row.addWidget(inbox_browse)
        inbox_hint = QLabel(
            "Hold this key and talk. Your words are saved in this notes file with the "
            "date and time, instead of being typed. The file stays on this PC."
        )
        inbox_hint.setObjectName("settingsHint")
        inbox_hint.setWordWrap(True)

        def _browse_inbox() -> None:
            path, _ = QFileDialog.getSaveFileName(
                dialog,
                "Choose the inbox file",
                inbox_path_edit.text() or str(Path.home() / "Documents"),
                "Markdown (*.md);;Text (*.txt)",
                options=QFileDialog.Option.DontConfirmOverwrite,
            )
            if path:
                inbox_path_edit.setText(path)

        inbox_browse.clicked.connect(_browse_inbox)

        hands_free_key_combo = self._new_settings_combo()
        hands_free_key_combo.addItem("Off", "")
        for key in hotkey_settings.AVAILABLE_HOTKEYS:
            if key not in hotkey_settings.HOLD_DELAY_HOTKEYS:
                hands_free_key_combo.addItem(key.upper(), key)
        hands_free_key_combo.setCurrentIndex(
            max(0, hands_free_key_combo.findData(hotkey_settings.get_hands_free_hotkey()))
        )
        hands_free_hint = QLabel(
            "Tap this key once and keep talking. Each phrase is typed when you pause. "
            'Say "stop listening" or tap the key again to end. You can also say "make '
            'that shorter" or "change Tuesday to Friday". Pro, with '
            f"{hotkey_settings.FREE_FEATURE_TRIALS} free sessions."
        )
        hands_free_hint.setObjectName("settingsHint")
        hands_free_hint.setWordWrap(True)

        tips_checkbox = QCheckBox("Show a tip now and then")
        tips_checkbox.setChecked(hotkey_settings.get_tips_enabled())
        tips_hint = QLabel(
            "After a dictation, a short notification about something VoxScribe can do. "
            "At most one a day, and each tip only once."
        )
        tips_hint.setObjectName("settingsHint")
        tips_hint.setWordWrap(True)

        read_back_checkbox = QCheckBox("Read each dictation aloud")
        read_back_checkbox.setChecked(hotkey_settings.get_read_back_enabled())
        read_back_hint = QLabel(
            "Windows' own voice reads what you dictated, so you can catch a wrong word "
            "without looking. Offline, nothing to download. It stops when you start the "
            "next dictation. You can also right-click the transcript and choose Read aloud."
        )
        read_back_hint.setObjectName("settingsHint")
        read_back_hint.setWordWrap(True)

        meetings_row = QHBoxLayout()
        meeting_folder_edit = QLineEdit()
        meeting_folder_edit.setText(hotkey_settings.get_meeting_folder())
        meeting_folder_edit.setMinimumHeight(36)
        meeting_browse = QPushButton("Browse...")
        meeting_browse.setObjectName("secondaryButton")
        meeting_browse.setCursor(Qt.PointingHandCursor)
        meetings_row.addWidget(meeting_folder_edit, stretch=1)
        meetings_row.addWidget(meeting_browse)
        meeting_loopback_checkbox = QCheckBox("Also record what this PC plays (calls)")
        meeting_loopback_checkbox.setChecked(hotkey_settings.get_meeting_loopback())
        meetings_hint = QLabel(
            "Records your microphone (You) and the sound of this PC (Others), such as "
            "a call. When you stop, VoxScribe saves notes here with action items, "
            "decisions, questions and the full text. Headphones avoid echo. "
            "Everything stays on this PC."
        )
        meetings_hint.setObjectName("settingsHint")
        meetings_hint.setWordWrap(True)

        def _browse_meeting_folder() -> None:
            folder = QFileDialog.getExistingDirectory(
                dialog, "Choose the meeting notes folder", meeting_folder_edit.text()
            )
            if folder:
                meeting_folder_edit.setText(folder)

        meeting_browse.clicked.connect(_browse_meeting_folder)

        profiles_edit = QTextEdit()
        profiles_edit.setPlainText(app_profiles.format_lines(app_profiles.get_profiles()))
        profiles_edit.setPlaceholderText("code.exe => code=on, cleanup=off, language=en")
        profiles_edit.setFixedHeight(80)

        profiles_hint = QLabel(
            "One per line: program.exe => option=value, ... Options: mode (chat, "
            "email, code, notes or default), language (a code like en or ar, or auto), "
            "cleanup, voice_commands, code, smart, period (on or off), and packs "
            "(medical, legal, business joined with +, or off), for example "
            "winword.exe => packs=legal. Applies while that program has focus; "
            "anything not set uses the mode, then your normal settings."
        )
        profiles_hint.setObjectName("settingsHint")
        profiles_hint.setWordWrap(True)

        code_checkbox = QCheckBox("Code dictation")
        code_checkbox.setChecked(hotkey_settings.get_code_dictation_enabled())

        code_hint = QLabel(
            'Say "camel case user name" to type userName, or "snake case", "pascal '
            'case", "kebab case", "constant case". Symbols by voice: "open paren", '
            '"equals", "dot", "new line". Turns off filler cleanup and capital '
            "letters while it is on."
        )
        code_hint.setObjectName("settingsHint")
        code_hint.setWordWrap(True)

        smart_checkbox = QCheckBox("Smart formatting")
        smart_checkbox.setChecked(hotkey_settings.get_smart_formatting_enabled())

        smart_hint = QLabel(
            'Spoken emails, web addresses and numbers typed as written: "john at '
            'gmail dot com" becomes john@gmail.com, "twenty five percent" becomes 25%.'
        )
        smart_hint.setObjectName("settingsHint")
        smart_hint.setWordWrap(True)

        caption_spin = _NoWheelSpinBox()
        caption_spin.setRange(0, hotkey_settings.MAX_CAPTION_LINE_CHARS)
        caption_spin.setSpecialValueText("Off (keep Whisper's segments)")
        caption_spin.setValue(hotkey_settings.get_caption_line_chars())
        caption_spin.setSuffix(" characters")
        caption_spin.setMinimumHeight(36)

        caption_hint = QLabel(
            "Long captions in an imported .srt or .vtt are split into cards of at most "
            "two lines this long, with the timing shared out by text length. 42 is the "
            "usual guideline for YouTube and broadcast. Free, no Pro needed."
        )
        caption_hint.setObjectName("settingsHint")
        caption_hint.setWordWrap(True)

        speakers_row = QHBoxLayout()
        speaker_count_combo = _SettingsComboBox()
        speaker_count_combo.setMinimumHeight(36)
        speaker_count_combo.addItem("Detect", 0)
        for count in range(2, 9):
            speaker_count_combo.addItem(f"{count} speakers", count)
        speaker_count_combo.setCurrentIndex(
            max(0, speaker_count_combo.findData(hotkey_settings.get_speaker_count()))
        )
        speaker_names_edit = QLineEdit()
        speaker_names_edit.setPlaceholderText("Names in order of first speaking, e.g. Sam, Alex")
        speaker_names_edit.setText(", ".join(hotkey_settings.get_speaker_names()))
        speakers_row.addWidget(speaker_count_combo)
        speakers_row.addWidget(speaker_names_edit, stretch=1)

        speakers_hint = QLabel(
            "Used when you tick \"Label who is speaking\" while importing a file. "
            "Set the number of speakers if the automatic count is wrong. Names "
            "replace Speaker 1, Speaker 2 in the order each person first speaks."
        )
        speakers_hint.setObjectName("settingsHint")
        speakers_hint.setWordWrap(True)

        offline_checkbox = QCheckBox("Offline mode: no internet at all (Pro)")
        offline_checkbox.setChecked(hotkey_settings.get_offline_mode_enabled())

        offline_hint = QLabel(
            "While on, VoxScribe cannot reach the internet at all: no launch ping, "
            "no update check, no model download. The connection log shows every "
            "outside connection VoxScribe has tried."
        )
        offline_hint.setObjectName("settingsHint")
        offline_hint.setWordWrap(True)

        log_button = QPushButton("View log")
        learn_button = QPushButton("Learn words from a folder (Pro)")
        learn_button.setProperty("oldName", "learn vocabulary from a folder")
        for button in (log_button, learn_button):
            button.setObjectName("secondaryButton")
            button.setCursor(Qt.PointingHandCursor)

        learn_result = QLabel("")
        learn_result.setObjectName("settingsHint")
        learn_result.setWordWrap(True)
        learn_result.hide()

        def _show_connection_log() -> None:
            self._open_connection_log(dialog)

        def _learn_vocabulary() -> None:
            folder = QFileDialog.getExistingDirectory(dialog, "Choose a folder of your files")
            if not folder:
                return
            learned = vocab_learner.learn_from_folder(folder)
            current = [t.strip() for t in vocab_edit.text().split(",") if t.strip()]
            merged = vocab_learner.merge_vocabulary(current, learned)
            added = len(merged) - len(current)
            vocab_edit.setText(", ".join(merged))
            learn_result.setText(
                f"Added {added} term{'s' if added != 1 else ''} to the list "
                "above. Review them, then press Save."
                if added
                else "No new terms found. Files are read on this PC only."
            )
            learn_result.show()

        log_button.clicked.connect(_show_connection_log)
        learn_button.clicked.connect(_learn_vocabulary)

        def _update_pro_tools_lock_state() -> None:
            unlocked = hotkey_license.is_pro()
            for widget in (
                templates_edit,
                code_checkbox,
                smart_checkbox,
                speaker_count_combo,
                speaker_names_edit,
                second_key_combo,
                second_language_combo,
                profiles_edit,
                offline_checkbox,
                log_button,
                learn_button,
            ):
                widget.setEnabled(unlocked)
            if not unlocked:
                templates_hint.setText("Unlock Pro above to use templates and Pro tools.")

        _update_pro_tools_lock_state()
        license_unlock_button.clicked.connect(_update_pro_tools_lock_state)
        license_remove_button.clicked.connect(_update_pro_tools_lock_state)

        sound_checkbox = QCheckBox("Play a sound at start and stop")
        sound_checkbox.setChecked(hotkey_settings.get_sound_enabled())

        typing_delay_spin = _NoWheelSpinBox()
        typing_delay_spin.setRange(
            hotkey_settings.MIN_TYPING_DELAY_MS, hotkey_settings.MAX_TYPING_DELAY_MS
        )
        typing_delay_spin.setValue(hotkey_settings.get_typing_delay_ms())
        typing_delay_spin.setSuffix(" ms")
        typing_delay_spin.setMinimumHeight(36)

        typing_delay_hint = QLabel(
            "The pause between typed letters. A smaller number is faster. 30 works in "
            "most apps. Use a bigger number if letters come out mixed up or missing."
        )
        typing_delay_hint.setObjectName("settingsHint")
        typing_delay_hint.setWordWrap(True)

        telemetry_checkbox = QCheckBox("Send anonymous usage information")
        telemetry_checkbox.setChecked(hotkey_settings.get_telemetry_enabled())

        telemetry_hint = QLabel(
            "Sends when you start the app and the days you dictate, the features you "
            "try, setup steps and choices, basic microphone and graphics card status, "
            "error codes, and your app and Windows version, with a random ID. Never "
            "your voice, your text or your name."
        )
        telemetry_hint.setObjectName("settingsHint")
        telemetry_hint.setWordWrap(True)

        excluded_edit = QLineEdit()
        excluded_edit.setPlaceholderText("e.g. keepass.exe, bitwarden.exe")
        excluded_edit.setText(", ".join(hotkey_settings.get_excluded_apps()))
        excluded_edit.setMinimumHeight(36)

        excluded_hint = QLabel(
            "VoxScribe won't record while you are in one of these apps, for example a "
            "password manager. Put commas between the program names."
        )
        excluded_hint.setObjectName("settingsHint")
        excluded_hint.setWordWrap(True)

        sessions, words = hotkey_settings.get_stats()
        stats_value = QLabel(
            f"{sessions:,} dictation{'s' if sessions != 1 else ''} · {words:,} words"
        )
        stats_value.setObjectName("settingsState")

        auto_start_checkbox = QCheckBox("Start VoxScribe when Windows starts")
        auto_start_checkbox.setChecked(hotkey_settings.get_auto_start())
        auto_start_control: QWidget = auto_start_checkbox
        if store.is_store():
            auto_start_control = QPushButton("Start with Windows: open Windows Settings")
            auto_start_control.setObjectName("secondaryButton")
            auto_start_control.setCursor(Qt.PointingHandCursor)
            auto_start_control.clicked.connect(self._open_windows_startup_settings)
        open_window_checkbox = QCheckBox(
            "Open this window when you start VoxScribe yourself"
        )
        open_window_checkbox.setChecked(hotkey_settings.get_open_window_on_start())

        appearance_combo = self._new_settings_combo()
        appearance_combo.addItem("Dark (default)", "dark")
        appearance_combo.addItem("Light", "light")
        appearance_combo.addItem("Same as Windows", "system")
        appearance_combo.setCurrentIndex(
            max(0, appearance_combo.findData(hotkey_settings.get_appearance()))
        )

        update_button = QPushButton("Check for updates")
        update_button.setObjectName("secondaryButton")
        update_button.setCursor(Qt.PointingHandCursor)
        update_button.clicked.connect(lambda: self._start_update_check(manual=True))
        if store.is_store():
            update_button = QLabel("Updated by the Microsoft Store")
            update_button.setObjectName("settingsState")

        diagnostics_button = QPushButton("Copy")
        diagnostics_button.setObjectName("secondaryButton")
        diagnostics_button.setCursor(Qt.PointingHandCursor)
        diagnostics_hint = QLabel(
            "Copies a short report (version, Windows, the last step VoxScribe reached, "
            "microphone and model) to paste into a bug report. No audio or text. "
            "Nothing is sent anywhere."
        )
        diagnostics_hint.setObjectName("settingsHint")
        diagnostics_hint.setWordWrap(True)

        def _copy_diagnostics() -> None:
            QApplication.clipboard().setText(self._diagnostics_text())
            diagnostics_button.setText("Copied")
            QTimer.singleShot(1800, lambda: diagnostics_button.setText("Copy"))

        diagnostics_button.clicked.connect(_copy_diagnostics)

        def _apply() -> None:
            changes = []

            new_key = combo.currentData()
            if new_key != self._hotkey:
                self._hotkey = new_key
                hotkey_settings.set_hotkey(new_key)
                self._register_global_hotkey()
                changes.append(f"Hotkey changed to {new_key.upper()}.")

            new_talk_mode = talk_mode_combo.currentData()
            if new_talk_mode != current_talk_mode:
                hotkey_settings.set_talk_mode(new_talk_mode)
                changes.append(f"Talk mode set to: {talk_mode_combo.currentText()}")

            new_device = mic_combo.currentData()
            if new_device != current_device:
                hotkey_settings.set_input_device(new_device, device_label(new_device))
                changes.append(
                    "Microphone set to auto-detect."
                    if new_device is None
                    else f"Microphone set to {mic_combo.currentText()}."
                )

            new_keep_ready = keep_ready_checkbox.isChecked()
            if new_keep_ready != hotkey_settings.get_keep_mic_ready_enabled():
                hotkey_settings.set_keep_mic_ready_enabled(new_keep_ready)
                changes.append(
                    "Microphone will stay ready."
                    if new_keep_ready
                    else "Microphone ready mode off."
                )
            self._sync_ready_stream()

            new_language = language_combo.currentData()
            if new_language != current_language:
                hotkey_settings.set_language(new_language)
                self._refresh_language_badge()
                changes.append(f"Dictation language set to {language_combo.currentText()}.")

            new_translate_enabled = translate_checkbox.isChecked()
            if new_translate_enabled != hotkey_settings.get_translate_to_english_enabled():
                hotkey_settings.set_translate_to_english_enabled(new_translate_enabled)
                changes.append(
                    "Translate to English enabled."
                    if new_translate_enabled
                    else "Translate to English disabled."
                )

            new_model_size = model_combo.currentData()
            if new_model_size in hotkey_settings.PRO_MODEL_SIZES and not hotkey_license.is_pro():
                new_model_size = current_model_size
            if new_model_size != current_model_size:
                hotkey_settings.set_model_size(new_model_size)
                changes.append(
                    f"Whisper model set to {model_combo.currentText()} "
                    "(takes effect after restart)."
                )

            new_appearance = appearance_combo.currentData()
            if new_appearance != hotkey_settings.get_appearance():
                hotkey_settings.set_appearance(new_appearance)
                changes.append(
                    f"Appearance set to {appearance_combo.currentText()} "
                    "(takes effect after restart)."
                )

            new_engine = engine_combo.currentData()
            if new_engine in engines.MODELS and not engines.is_ready(engines.MODELS[new_engine]):
                new_engine = hotkey_settings.get_speech_engine()
            if new_engine != hotkey_settings.get_speech_engine():
                hotkey_settings.set_speech_engine(new_engine)
                changes.append(
                    f"Speech engine set to {engine_combo.currentText()} "
                    "(takes effect after restart)."
                )

            new_arabic_terms = arabic_terms_checkbox.isChecked()
            if new_arabic_terms != hotkey_settings.get_arabic_terms_enabled():
                hotkey_settings.set_arabic_terms_enabled(new_arabic_terms)
                changes.append(
                    "English words in Arabic and Hindi will be written in English letters."
                    if new_arabic_terms
                    else "English words in Arabic and Hindi left as the model wrote them."
                )

            new_spoken = spoken_formats_checkbox.isChecked()
            if new_spoken != hotkey_settings.get_spoken_formats_enabled():
                hotkey_settings.set_spoken_formats_enabled(new_spoken)
                changes.append("Spoken formats on." if new_spoken else "Spoken formats off.")

            new_window_context = window_context_checkbox.isChecked()
            if new_window_context != hotkey_settings.get_window_context_enabled():
                hotkey_settings.set_window_context_enabled(new_window_context)
                changes.append(
                    "Window names will be used as hints."
                    if new_window_context
                    else "Window names will not be used as hints."
                )

            new_unsure = unsure_checkbox.isChecked()
            if new_unsure != hotkey_settings.get_mark_unsure_words():
                hotkey_settings.set_mark_unsure_words(new_unsure)
                changes.append(
                    "Unsure words will be underlined." if new_unsure else "Unsure-word marks off."
                )

            new_tips = tips_checkbox.isChecked()
            if new_tips != hotkey_settings.get_tips_enabled():
                hotkey_settings.set_tips_enabled(new_tips)
                changes.append("Tips on." if new_tips else "Tips off.")

            new_read_back = read_back_checkbox.isChecked()
            if new_read_back != hotkey_settings.get_read_back_enabled():
                hotkey_settings.set_read_back_enabled(new_read_back)
                if not new_read_back:
                    read_aloud.stop()
                changes.append(
                    "Dictations will be read aloud." if new_read_back else "Read aloud off."
                )

            new_meeting_folder = meeting_folder_edit.text().strip()
            if new_meeting_folder and new_meeting_folder != hotkey_settings.get_meeting_folder():
                hotkey_settings.set_meeting_folder(new_meeting_folder)
                changes.append("Meeting notes folder updated.")
            new_meeting_loopback = meeting_loopback_checkbox.isChecked()
            if new_meeting_loopback != hotkey_settings.get_meeting_loopback():
                hotkey_settings.set_meeting_loopback(new_meeting_loopback)
                changes.append(
                    "Meetings will also record what the PC plays."
                    if new_meeting_loopback
                    else "Meetings will record the microphone only."
                )

            new_inbox_key = inbox_key_combo.currentData()
            new_inbox_path = inbox_path_edit.text().strip() or str(inbox.default_path())
            reserved_keys = {
                self._hotkey,
                hotkey_settings.get_second_hotkey(),
                hotkey_settings.get_ask_hotkey(),
                hotkey_settings.get_translate_hotkey(),
            }
            if new_inbox_key and new_inbox_key in reserved_keys:
                changes.append(f"Inbox key not changed: {new_inbox_key.upper()} is already in use.")
            elif (
                new_inbox_key != hotkey_settings.get_inbox_hotkey()
                or new_inbox_path != hotkey_settings.get_inbox_path()
            ):
                hotkey_settings.set_inbox_hotkey(new_inbox_key)
                hotkey_settings.set_inbox_path(new_inbox_path)
                self._register_global_hotkey()
                changes.append(
                    f"Notes inbox key set to {new_inbox_key.upper()}."
                    if new_inbox_key
                    else "Notes inbox key off."
                )

            new_hands_free_key = hands_free_key_combo.currentData()
            taken = {
                self._hotkey,
                hotkey_settings.get_second_hotkey(),
                hotkey_settings.get_inbox_hotkey(),
                hotkey_settings.get_ask_hotkey(),
                hotkey_settings.get_translate_hotkey(),
                redo_key_combo.currentData(),
            }
            if new_hands_free_key and new_hands_free_key in taken:
                changes.append(
                    f"Hands-free key not changed: {new_hands_free_key.upper()} is already in use."
                )
            elif new_hands_free_key != hotkey_settings.get_hands_free_hotkey():
                hotkey_settings.set_hands_free_hotkey(new_hands_free_key)
                self._register_global_hotkey()
                changes.append(
                    f"Hands-free key set to {new_hands_free_key.upper()}."
                    if new_hands_free_key
                    else "Hands-free key off."
                )

            new_gpu = gpu_checkbox.isChecked() and gpu.libs_ready()
            if new_gpu != hotkey_settings.get_gpu_acceleration_enabled():
                hotkey_settings.set_gpu_acceleration_enabled(new_gpu)
                changes.append(
                    "GPU acceleration on (takes effect after restart)."
                    if new_gpu
                    else "GPU acceleration off (takes effect after restart)."
                )

            new_vocabulary = [t.strip() for t in vocab_edit.text().split(",") if t.strip()]
            if new_vocabulary != hotkey_settings.get_custom_vocabulary():
                hotkey_settings.set_custom_vocabulary(new_vocabulary)
                changes.append(
                    f"Custom words updated ({len(new_vocabulary)} term"
                    f"{'s' if len(new_vocabulary) != 1 else ''})."
                    if new_vocabulary
                    else "Custom words cleared."
                )

            _remember_pack_checks()
            new_packs = [p for p, _label, _n in term_packs.available_packs() if p in enabled_packs]
            if new_packs != hotkey_settings.get_enabled_packs():
                hotkey_settings.set_enabled_packs(new_packs)
                changes.append(
                    f"Word packs on: {len(new_packs)}." if new_packs else "Word packs off."
                )

            new_replacements = replacements.parse_replacements_text(replacements_edit.toPlainText())
            new_mode = mode_combo.currentData()
            if new_mode in modes.PRO_MODES and not hotkey_license.is_pro():
                new_mode = modes.DEFAULT_MODE
            if new_mode != hotkey_settings.get_mode():
                hotkey_settings.set_mode(new_mode)
                if new_mode != modes.DEFAULT_MODE:
                    firstrun.feature("dictation_mode")
                changes.append(f"Dictation mode: {modes.MODE_LABELS[new_mode].split(' (')[0]}.")
            if hotkey_license.is_pro():
                new_auto_modes = auto_modes_checkbox.isChecked()
                if new_auto_modes != hotkey_settings.get_auto_modes_enabled():
                    hotkey_settings.set_auto_modes_enabled(new_auto_modes)
                    changes.append(
                        "Modes switch by app."
                        if new_auto_modes
                        else "Modes no longer switch by app."
                    )

            new_redo_key = redo_key_combo.currentData()
            if new_redo_key != hotkey_settings.get_redo_hotkey():
                hotkey_settings.set_redo_hotkey(new_redo_key)
                self._register_global_hotkey()
                changes.append(
                    f"Try harder key set to {new_redo_key.upper()}."
                    if new_redo_key
                    else "Try harder key off."
                )

            if new_replacements != replacements.get_replacements():
                replacements.set_replacements(new_replacements)
                changes.append(
                    f"Word replacements updated ({len(new_replacements)})."
                    if new_replacements
                    else "Word replacements cleared."
                )

            if hotkey_license.is_pro():
                new_snippets = []
                for line in snippets_edit.toPlainText().splitlines():
                    if "=>" not in line:
                        continue
                    trigger, _, expansion = line.partition("=>")
                    if trigger.strip():
                        new_snippets.append((trigger.strip(), expansion.strip()))
                if new_snippets != snippets.get_snippets():
                    snippets.set_snippets(new_snippets)
                    changes.append(
                        f"Snippets updated ({len(new_snippets)})."
                        if new_snippets
                        else "Snippets cleared."
                    )

            if hotkey_license.is_pro():
                new_templates = templates.parse_lines(templates_edit.toPlainText())
                if new_templates != templates.get_templates():
                    templates.set_templates(new_templates)
                    changes.append(
                        f"Templates updated ({len(new_templates)})."
                        if new_templates
                        else "Templates cleared."
                    )

                new_profiles = app_profiles.parse_lines(profiles_edit.toPlainText())
                if new_profiles != app_profiles.get_profiles():
                    app_profiles.set_profiles(new_profiles)
                    changes.append(
                        f"App profiles updated ({len(new_profiles)})."
                        if new_profiles
                        else "App profiles cleared."
                    )

                new_smart = smart_checkbox.isChecked()
                if new_smart != hotkey_settings.get_smart_formatting_enabled():
                    hotkey_settings.set_smart_formatting_enabled(new_smart)
                    changes.append("Smart formatting on." if new_smart else "Smart formatting off.")

                new_second_key = second_key_combo.currentData()
                new_second_language = second_language_combo.currentData()
                if (
                    new_second_key != hotkey_settings.get_second_hotkey()
                    or new_second_language != hotkey_settings.get_second_language()
                ):
                    hotkey_settings.set_second_hotkey(new_second_key)
                    hotkey_settings.set_second_language(new_second_language)
                    self._register_global_hotkey()
                    changes.append(
                        f"Second language key set to {new_second_key.upper()}."
                        if new_second_key
                        else "Second language key off."
                    )

                new_speaker_count = speaker_count_combo.currentData()
                new_speaker_names = [n.strip() for n in speaker_names_edit.text().split(",")]
                if new_speaker_names == [""]:
                    new_speaker_names = []
                if new_speaker_count != hotkey_settings.get_speaker_count():
                    hotkey_settings.set_speaker_count(new_speaker_count)
                    changes.append("Speaker count updated.")
                if new_speaker_names != hotkey_settings.get_speaker_names():
                    hotkey_settings.set_speaker_names(new_speaker_names)
                    changes.append("Speaker names updated.")

                new_code = code_checkbox.isChecked()
                if new_code != hotkey_settings.get_code_dictation_enabled():
                    hotkey_settings.set_code_dictation_enabled(new_code)
                    changes.append("Code dictation on." if new_code else "Code dictation off.")

                new_offline = offline_checkbox.isChecked()
                if new_offline != hotkey_settings.get_offline_mode_enabled():
                    hotkey_settings.set_offline_mode_enabled(new_offline)
                    network_guard.set_blocking(new_offline)
                    changes.append(
                        "Offline mode on: VoxScribe will not use the network."
                        if new_offline
                        else "Offline mode off."
                    )

            new_cleanup_enabled = cleanup_checkbox.isChecked()
            if new_cleanup_enabled != hotkey_settings.get_cleanup_enabled():
                hotkey_settings.set_cleanup_enabled(new_cleanup_enabled)
                changes.append(
                    "Filler-word cleanup enabled."
                    if new_cleanup_enabled
                    else "Filler-word cleanup disabled."
                )

            new_voice_commands_enabled = voice_commands_checkbox.isChecked()
            if new_voice_commands_enabled != hotkey_settings.get_voice_commands_enabled():
                hotkey_settings.set_voice_commands_enabled(new_voice_commands_enabled)
                changes.append(
                    "Voice commands enabled."
                    if new_voice_commands_enabled
                    else "Voice commands disabled."
                )

            new_form_fill_enabled = form_fill_checkbox.isChecked()
            if new_form_fill_enabled != hotkey_settings.get_form_fill_enabled():
                hotkey_settings.set_form_fill_enabled(new_form_fill_enabled)
                changes.append(
                    "Form fill enabled." if new_form_fill_enabled else "Form fill disabled."
                )

            new_send_it_enabled = send_it_checkbox.isChecked()
            if new_send_it_enabled != hotkey_settings.get_send_it_enabled():
                hotkey_settings.set_send_it_enabled(new_send_it_enabled)
                changes.append(
                    '"Send it" enabled.' if new_send_it_enabled else '"Send it" disabled.'
                )

            new_sound_enabled = sound_checkbox.isChecked()
            if new_sound_enabled != hotkey_settings.get_sound_enabled():
                hotkey_settings.set_sound_enabled(new_sound_enabled)
                changes.append(
                    "Recording sounds enabled."
                    if new_sound_enabled
                    else "Recording sounds disabled."
                )

            new_caption_chars = caption_spin.value()
            if 0 < new_caption_chars < hotkey_settings.MIN_CAPTION_LINE_CHARS:
                new_caption_chars = hotkey_settings.MIN_CAPTION_LINE_CHARS
            if new_caption_chars != hotkey_settings.get_caption_line_chars():
                hotkey_settings.set_caption_line_chars(new_caption_chars)
                changes.append(
                    "Caption splitting off."
                    if new_caption_chars == 0
                    else f"Caption lines capped at {new_caption_chars} characters."
                )

            new_typing_delay = typing_delay_spin.value()
            if new_typing_delay != hotkey_settings.get_typing_delay_ms():
                hotkey_settings.set_typing_delay_ms(new_typing_delay)
                changes.append(f"Typing delay set to {new_typing_delay} ms.")

            new_telemetry_enabled = telemetry_checkbox.isChecked()
            if new_telemetry_enabled != hotkey_settings.get_telemetry_enabled():
                hotkey_settings.set_telemetry_enabled(new_telemetry_enabled)
                changes.append(
                    "Usage pings enabled." if new_telemetry_enabled else "Usage pings disabled."
                )

            new_excluded_apps = [a.strip() for a in excluded_edit.text().split(",") if a.strip()]
            if [a.lower() for a in new_excluded_apps] != hotkey_settings.get_excluded_apps():
                hotkey_settings.set_excluded_apps(new_excluded_apps)
                changes.append(
                    f"Apps where VoxScribe stays off: {len(new_excluded_apps)}."
                    if new_excluded_apps
                    else "VoxScribe now works in every app."
                )

            hotkey_settings.set_open_window_on_start(open_window_checkbox.isChecked())
            new_auto_start = auto_start_checkbox.isChecked()
            if not store.is_store() and new_auto_start != hotkey_settings.get_auto_start():
                try:
                    hotkey_settings.set_auto_start(new_auto_start)
                    changes.append(
                        "VoxScribe will now start with Windows."
                        if new_auto_start
                        else "VoxScribe will no longer start with Windows."
                    )
                except OSError as exc:
                    changes.append(f"Couldn't update the startup setting: {exc}")

            if changes and self.tray_icon is not None:
                self._tray_notify(
                    "VoxScribe",
                    " ".join(changes),
                    QSystemTrayIcon.MessageIcon.Information,
                    4000,
                )

        # ---- Placing: one line per setting, rare ones in closed rows.

        def _fit(box: QComboBox, width: int = 250) -> QComboBox:
            """Same width for every list. The open list still shows full names."""
            box.setFixedWidth(width)
            view = box.view()
            view.setMinimumWidth(max(width, view.sizeHintForColumn(0) + 64))
            box.setToolTip(box.currentText())
            box.currentTextChanged.connect(box.setToolTip)
            return box

        for spin in (caption_spin, typing_delay_spin):
            spin.setFixedWidth(250)

        def _changed_note(box: QComboBox, saved) -> QLabel:  # noqa: ANN001
            """Says "restart" only once the person picks something else."""
            note = QLabel("Takes effect after you restart VoxScribe.")
            note.setObjectName("settingsHint")
            note.setVisible(False)
            box.currentIndexChanged.connect(
                lambda _i: note.setVisible(box.currentData() != saved)
            )
            return note

        def _button_row(*buttons: QPushButton) -> QHBoxLayout:
            line = QHBoxLayout()
            for button in buttons:
                line.addWidget(button)
            line.addStretch(1)
            return line

        # General
        general.add(_SettingsRow(
            "Dictation key", _fit(combo), "The key you use in any app to talk.",
            below=(hotkey_hint,), old_names="hold-to-talk hotkey shortcut",
        ))  # fmt: skip
        general.add(_SettingsRow(
            "How it works", _fit(talk_mode_combo),
            "Hold: keep the key down while you talk, and let go to type it. "
            "Press: one press starts, another press stops.",
            old_names="talk mode hold toggle",
        ))  # fmt: skip
        general.add(_SettingsRow("Try harder key", _fit(redo_key_combo), redo_hint))

        # Three keys are set where their other choices are. Shown here too, so
        # every key VoxScribe can use is in one list.
        other_keys: dict[str, QLabel] = {}

        def _key_from_elsewhere(name: str, link: str, what: str) -> _SettingsRow:
            value = QLabel("")
            value.setObjectName("settingsState")
            other_keys[link] = value
            change = QPushButton("Change")
            change.setObjectName("secondaryButton")
            change.setCursor(Qt.PointingHandCursor)
            change.setAccessibleName(f"Change the {name}")
            change.clicked.connect(lambda: _open_key(link))
            holder = QWidget()
            line = QHBoxLayout(holder)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(12)
            line.addWidget(value)
            line.addWidget(change)
            return _SettingsRow(name, holder, what)

        def _open_key(link: str) -> None:
            if link == "second":
                _go_to(second_key_combo)
                return
            # Leaving Settings asks first if something is not saved.
            page = PAGE_ASSISTANT if link == "ask" else PAGE_TRANSLATE
            QTimer.singleShot(0, lambda: self._switch_page(page))

        keys_fold = general.add(_SettingsFold("More keys", (
            _SettingsRow("Hands-free key (Pro)", _fit(hands_free_key_combo), hands_free_hint),
            _SettingsRow("Notes inbox key", _fit(inbox_key_combo), inbox_hint),
            QLabel("Notes inbox file"),
            inbox_row,
            _key_from_elsewhere(
                "Ask key (Pro)", "ask",
                "Select text in any app, hold this key and say what to change. "
                "Set on the Assistant page.",
            ),
            _key_from_elsewhere(
                "Translate key (Pro)", "translate",
                "Speak one language and type another. Set on the Translate page.",
            ),
            _key_from_elsewhere(
                "Second language key (Pro)", "second",
                "Dictate in your other language. Set in Speech.",
            ),
        ), "your keys hotkeys"))  # fmt: skip
        general.gap()
        meetings_fold = general.add(_SettingsFold("Meeting notes", (
            meetings_row, meeting_loopback_checkbox, meetings_hint,
        ), "meeting notes folder"))  # fmt: skip
        startup_fold = general.add(
            _SettingsFold("Startup", (auto_start_control, open_window_checkbox))
        )
        general.add(_SettingsRow(tips_checkbox, None, tips_hint))
        general.add(_SettingsRow(
            "Appearance", _fit(appearance_combo),
            below=(_changed_note(appearance_combo, hotkey_settings.get_appearance()),),
            old_names="theme dark light",
        ))  # fmt: skip

        # Speech
        speech.add(_SettingsRow(
            "Language I speak", _fit(language_combo),
            "Pick your language for the best result. Auto-detect guesses it every time.",
            old_names="dictation language",
        ))  # fmt: skip
        speech.add(_SettingsRow(translate_checkbox, None, translate_hint))
        speech.add(_SettingsRow(
            "Speech model", _fit(engine_combo, 300), engine_hint,
            below=(_changed_note(engine_combo, hotkey_settings.get_speech_engine()),),
            old_names="speech engine",
        ))  # fmt: skip
        speech.gap()
        models_fold = speech.add(
            _SettingsFold("Add or remove models", (models_box,), "speech engine download")
        )
        whisper_fold = speech.add(_SettingsFold("Whisper: faster or more accurate", (
            model_combo, model_hint, speed_row,
        ), "whisper model size"))  # fmt: skip
        gpu_fold = speech.add(_SettingsFold("Graphics card", (
            gpu_checkbox, gpu_hint,
        ), "gpu acceleration use my graphics card"))  # fmt: skip
        second_fold = speech.add(_SettingsFold("Second language key (Pro)", (
            _SettingsRow("Key", _fit(second_key_combo), line_up=False),
            _SettingsRow("Language", _fit(second_language_combo), line_up=False),
            second_hint,
        )))  # fmt: skip

        # Audio
        audio.add(_SettingsRow(
            "Microphone", _fit(mic_combo),
            "Auto-detect uses the microphone Windows uses. Pick one here if it is the wrong one.",
        ))  # fmt: skip
        mic_test_button.setAccessibleName("Test my microphone")
        audio.add(_SettingsRow(
            "Test my microphone", mic_test_button, below=(mic_level_bar, mic_test_status),
        ))  # fmt: skip
        audio.add(_SettingsRow(keep_ready_checkbox, None, keep_ready_hint))
        audio.add(_SettingsRow(sound_checkbox))
        audio.add(_SettingsRow(read_back_checkbox, None, read_back_hint))
        audio.add(_SettingsRow(
            "Typing speed", typing_delay_spin, typing_delay_hint, old_names="typing delay",
        ))  # fmt: skip

        # Text
        text.add(_SettingsRow(
            cleanup_checkbox, None,
            'Takes out "um", "uh" and "you know", and words you said twice by accident.',
            old_names="clean up filler words like",
        ))  # fmt: skip
        text.add(_SettingsRow(
            voice_commands_checkbox, None, voice_commands_hint, old_names="punctuation by voice",
        ))  # fmt: skip
        text.add(_SettingsRow(form_fill_checkbox, None, form_fill_hint))
        text.add(_SettingsRow("Mode", _fit(mode_combo), mode_hint, old_names="dictation mode"))
        text.add(_SettingsRow(
            auto_modes_checkbox, None,
            "VoxScribe picks the mode from the app you are in: Chat in chat apps, Email in "
            "Outlook, Code in code editors, Notes in Word and Notepad. Other apps use the "
            "mode above.",
            old_names="switch modes by app automatically",
        ))  # fmt: skip
        text.gap()
        words_fold = text.add(_SettingsFold("My names and special words", (
            vocab_edit, vocab_hint, _button_row(learn_button), learn_result,
        ), "custom words custom vocabulary"))  # fmt: skip
        packs_fold = text.add(_SettingsFold("Word packs", (
            packs_box, import_pack_row, packs_hint,
        ), "term packs"))  # fmt: skip
        replacements_fold = text.add(
            _SettingsFold("Word replacements", (replacements_edit, replacements_hint))
        )
        teach_button.setAccessibleName("Teach it your voice")
        teach_fold = text.add(_SettingsFold("Teach it your voice", (
            teach_hint, teach_row,
        ), "teach voxscribe your voice accent"))  # fmt: skip
        backup_fold = text.add(_SettingsFold("Back up my words", (
            word_lists_result, word_lists_row,
        ), "export my words import my words"))  # fmt: skip
        rare_text = (
            window_context_checkbox, send_it_checkbox, unsure_checkbox,
            arabic_terms_checkbox, spoken_formats_checkbox,
        )  # fmt: skip
        options_fold = text.add(_SettingsFold("More options", (
            _SettingsRow(window_context_checkbox, None, window_context_hint),
            _SettingsRow(send_it_checkbox, None, send_it_hint),
            _SettingsRow(unsure_checkbox, None, unsure_hint),
            _SettingsRow(
                arabic_terms_checkbox, None, arabic_terms_hint,
                old_names="write english work words in english letters",
            ),
            _SettingsRow(
                spoken_formats_checkbox, None, spoken_formats_hint,
                old_names="spoken formats for the packs",
            ),
        )))  # fmt: skip

        # Pro
        benefits_button = QPushButton("See what Pro adds")
        benefits_button.setObjectName("secondaryButton")
        benefits_button.setCursor(Qt.PointingHandCursor)
        benefits_button.setCheckable(True)
        benefits_button.toggled.connect(license_benefits_label.setVisible)
        benefits_button.toggled.connect(
            lambda on: benefits_button.setText("Hide" if on else "See what Pro adds")
        )
        license_benefits_label.hide()
        status_buttons = QWidget()
        status_line = QHBoxLayout(status_buttons)
        status_line.setContentsMargins(0, 0, 0, 0)
        status_line.addWidget(benefits_button)
        status_line.addWidget(license_remove_button)
        pro.add(_SettingsRow(
            license_status_label, status_buttons, below=(license_benefits_label,),
            line_up=False,
        ))  # fmt: skip
        buy_row = pro.add(
            _SettingsRow("One payment, no subscription", license_buy_button, line_up=False)
        )
        key_row = QFrame()
        key_row.setObjectName("settingsRow")
        key_line = QHBoxLayout(key_row)
        key_line.setContentsMargins(0, 7, 4, 8)
        key_line.setSpacing(12)
        key_line.addWidget(license_key_edit, stretch=1)
        key_line.addWidget(license_unlock_button)
        pro.add(key_row)

        def _show_license_rows(free: bool) -> None:
            buy_row.setVisible(free)
            key_row.setVisible(free)
            benefits_button.setVisible(free)
            if not free:
                benefits_button.setChecked(False)
            license_remove_button.setVisible(not free)

        pro.gap()
        snippets_fold = pro.add(_SettingsFold("Snippets", (snippets_edit, snippets_hint)))
        templates_fold = pro.add(
            _SettingsFold("Fill-in templates", (templates_edit, templates_hint))
        )
        profiles_fold = pro.add(_SettingsFold("Settings for each app", (
            profiles_edit, profiles_hint,
        ), "per-app profiles"))  # fmt: skip
        code_fold = pro.add(_SettingsFold("Code and smart formatting", (
            _SettingsRow(code_checkbox, None, code_hint),
            _SettingsRow(smart_checkbox, None, smart_hint),
        ), "pro tools"))  # fmt: skip

        # Files
        files.add(_SettingsRow("Caption line length", caption_spin, caption_hint))
        speakers_fold = files.add(
            _SettingsFold("Speaker labels (Pro)", (speakers_row, speakers_hint))
        )

        # Privacy. What is sent stays in full view, never behind a click.
        privacy.add(_SettingsRow(
            offline_checkbox, None, offline_hint, old_names="block all network use",
        ))  # fmt: skip
        log_button.setAccessibleName("View connection log")
        privacy.add(_SettingsRow(
            "See every connection it made (Pro)", log_button, old_names="view connection log",
        ))  # fmt: skip
        privacy.add(_SettingsRow(telemetry_checkbox, below=(telemetry_hint,)))
        excluded_fold = privacy.add(_SettingsFold("Apps where VoxScribe stays off", (
            excluded_edit, excluded_hint,
        ), "disabled apps excluded"))  # fmt: skip

        # About
        about.add(_SettingsRow(
            f"VoxScribe {__version__}", update_button, line_up=False, old_names="version update",
        ))  # fmt: skip
        diagnostics_button.setAccessibleName("Copy the report")
        about.add(_SettingsRow(
            "Need help? Copy a report to paste in an email", diagnostics_button,
            diagnostics_hint, old_names="copy diagnostics",
        ))  # fmt: skip
        about.add(_SettingsRow("So far", stats_value, line_up=False, old_names="statistics"))

        # What opens each closed part, so search and links can reach inside it.
        openers: dict[QWidget, QPushButton] = {license_benefits_label: benefits_button}
        for fold in dialog.findChildren(_SettingsFold):
            openers[fold.body] = fold.head
        for row in dialog.findChildren(_SettingsRow):
            if row.help_label is not None:
                openers[row.help_label] = row.help_button

        def _count(n: int, empty: str = "None yet") -> str:
            return str(n) if n else empty

        def _refresh_states() -> None:
            """What each closed row says on the right, from what is on screen now."""
            elsewhere = {
                "ask": hotkey_settings.get_ask_hotkey(),
                "translate": hotkey_settings.get_translate_hotkey(),
                "second": second_key_combo.currentData(),
            }
            for link, key in elsewhere.items():
                other_keys[link].setText(key.upper() if key else "Off")
            keys = [hands_free_key_combo.currentData(), inbox_key_combo.currentData()]
            keys += elsewhere.values()
            keys_on = sum(1 for key in keys if key)
            keys_fold.set_state(f"{keys_on} of {len(keys)} on" if keys_on else "All off")
            meetings_fold.set_state(Path(meeting_folder_edit.text().strip()).name)
            startup_fold.set_state(
                "Starts with Windows" if auto_start_checkbox.isChecked() else "You start it"
            )
            ready = sum(1 for model in engines.MODELS.values() if engines.is_ready(model))
            models_fold.set_state(f"{ready} of {len(engines.MODELS)} downloaded")
            whisper_fold.set_state(model_combo.currentText().split(":")[0])
            if store.is_store():
                gpu_fold.set_state("Not in this version")
            elif gpu_info.gpu_count == 0:
                gpu_fold.set_state("No NVIDIA card found")
            else:
                gpu_fold.set_state("On" if gpu_checkbox.isChecked() else "Off")
            second_key = second_key_combo.currentData()
            second_fold.set_state(second_key.upper() if second_key else "Off")
            words_fold.set_state(_count(len(_vocabulary_in_box())))
            packs_on = sum(1 for check in pack_checks.values() if check.isChecked())
            packs_fold.set_state(f"{packs_on} on" if packs_on else "None on")
            replacements_fold.set_state(
                _count(len(replacements.parse_replacements_text(replacements_edit.toPlainText())))
            )
            options_on = sum(1 for check in rare_text if check.isChecked())
            options_fold.set_state(f"{options_on} of {len(rare_text)} on")
            excluded = [a for a in excluded_edit.text().split(",") if a.strip()]
            excluded_fold.set_state(_count(len(excluded), "None"))
            speakers_fold.set_state(
                speaker_count_combo.currentText()
                if speaker_count_combo.currentData()
                else "Counts them itself"
            )
            if hotkey_license.is_pro():
                snippets_fold.set_state(_count(len(_snippet_lines(snippets_edit.toPlainText()))))
                templates_fold.set_state(
                    _count(len(templates.parse_lines(templates_edit.toPlainText())))
                )
                profiles_fold.set_state(
                    _count(len(app_profiles.parse_lines(profiles_edit.toPlainText())))
                )
                tools = [c.isChecked() for c in (code_checkbox, smart_checkbox)]
                code_fold.set_state(f"{sum(tools)} of 2 on" if any(tools) else "Off")
            else:
                for fold in (snippets_fold, templates_fold, profiles_fold, code_fold):
                    fold.set_state("Pro")

        teach_fold.set_state("About 3 minutes")
        backup_fold.set_state("Export or import")
        notify["states"] = _refresh_states
        license_unlock_button.clicked.connect(_refresh_states)
        license_remove_button.clicked.connect(_refresh_states)
        _refresh_license_ui()
        _refresh_states()

        def _show_shift_note() -> None:
            hotkey_hint.setVisible(combo.currentData() in hotkey_settings.HOLD_DELAY_HOTKEYS)

        combo.currentIndexChanged.connect(_show_shift_note)
        _show_shift_note()

        dirty = {"v": False}

        def _set_dirty(value: bool) -> None:
            dirty["v"] = value
            save_button.setEnabled(value)
            cancel_button.setText("Discard" if value else "Close")
            unsaved_chip.setStyleSheet("")
            unsaved_chip.setText("Unsaved changes" if value else "")

        _set_dirty(False)

        def _mark_dirty(*_args) -> None:  # noqa: ANN002
            _set_dirty(True)
            _refresh_states()

        notify["edited"] = _mark_dirty

        for widget in dialog.findChildren(QWidget):
            if widget is search_edit or widget is license_key_edit:
                continue
            if widget in pack_checks.values():
                continue  # these come and go, so _fill_packs connects them
            if isinstance(widget, QCheckBox):
                widget.toggled.connect(_mark_dirty)
            elif isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(_mark_dirty)
            elif isinstance(widget, QSpinBox):
                widget.valueChanged.connect(_mark_dirty)
            elif isinstance(widget, QLineEdit):
                # Not textEdited: Browse and Learn fill these boxes from code too.
                widget.textChanged.connect(_mark_dirty)
            elif isinstance(widget, (QTextEdit, QPlainTextEdit)):
                widget.textChanged.connect(_mark_dirty)

        def _request_leave() -> bool:
            """True when the page may close now. Asks first if edits are unsaved."""
            if not dirty["v"]:
                return True
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
            box.setWindowTitle("Unsaved changes")
            box.setText("You changed some settings and have not saved them.")
            save_choice = box.addButton("Save changes", QMessageBox.ButtonRole.AcceptRole)
            discard_choice = box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton("Keep editing", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(save_choice)
            box.exec()
            clicked = box.clickedButton()
            if clicked is save_choice:
                _apply()
                _set_dirty(False)
                return True
            return clicked is discard_choice

        self._settings_leave = _request_leave

        # Search: type to list matching settings, Enter or a click jumps to one.
        results = QListWidget(dialog)
        results.setObjectName("settingsSearchResults")
        results.setFocusPolicy(Qt.NoFocus)
        results.hide()

        long_texts = ("settingsHint", "settingsHelp")

        def _findable(w: QWidget, area: QWidget) -> bool:
            """Closed rows and closed help still count. Anything hidden because
            it does not apply, such as Get Pro with Pro unlocked, does not."""
            while w is not None and w is not area:
                if w.isHidden() and (w not in openers or openers[w].isHidden()):
                    return False
                w = w.parentWidget()
            return True

        def _search_index(query: str) -> list[tuple[int, QWidget, str]]:
            found: list[tuple[int, QWidget, str]] = []
            needle = query.lower()
            for i in range(section_stack.count()):
                area = section_stack.widget(i)
                for w in area.findChildren(QWidget):
                    if w in (search_edit, license_key_edit):
                        continue
                    if not _findable(w, area):
                        continue
                    if isinstance(w, QLabel):
                        if w.objectName() in ("settingsPageTitle", "settingsState"):
                            continue
                        text = w.text()
                    elif isinstance(w, (QCheckBox, QPushButton)):
                        text = w.text()
                    else:
                        continue
                    flat = " ".join(text.split())
                    searchable = f"{flat} {w.property('oldName') or ''}".lower()
                    if len(flat) > 2 and needle in searchable:
                        found.append((i, w, flat))
            # Setting names and controls first, long descriptions after.
            found.sort(key=lambda row: (row[1].objectName() in long_texts, len(row[2])))
            return found[:14]

        def _refresh_results(query: str) -> None:
            results.clear()
            query = query.strip()
            if len(query) < 2:
                results.hide()
                return
            for i, w, flat in _search_index(query):
                snippet = flat if len(flat) <= 78 else flat[:75] + "..."
                results.addItem(f"{section_buttons[i].text()}  >  {snippet}")
                results.item(results.count() - 1).setData(Qt.UserRole, (i, w))
            if results.count() == 0:
                results.addItem("No setting matches that.")
                results.item(0).setFlags(Qt.NoItemFlags)
            else:
                results.setCurrentRow(0)
            pos = search_edit.mapTo(dialog, search_edit.rect().bottomLeft())
            results.setGeometry(pos.x(), pos.y() + 4, 520, min(40 * results.count() + 14, 420))
            results.raise_()
            results.show()

        def _jump(item) -> None:  # noqa: ANN001
            data = item.data(Qt.UserRole) if item is not None else None
            if not data:
                return
            results.hide()
            _go_to(data[1])

        def _go_to(target: QWidget) -> None:
            """Opens the right page and group, scrolls there and lights it up."""
            index = next(
                i for i in range(section_stack.count())
                if section_stack.widget(i).isAncestorOf(target)
            )  # fmt: skip
            _show_section(index)
            area = section_stack.widget(index)
            part = target
            while part is not None and part is not area:
                if part in openers:
                    openers[part].setChecked(True)
                part = part.parentWidget()
            if target in openers.values():
                target.setChecked(True)

            def _scroll() -> None:
                try:
                    content = area.widget()
                    part = target.parentWidget()
                    while part is not None and part is not area:
                        if part.layout() is not None:
                            part.updateGeometry()
                            part.layout().activate()
                        part = part.parentWidget()
                    needed = content.layout().heightForWidth(content.width())
                    if content.height() < needed:
                        content.resize(content.width(), needed)
                    top = target.mapTo(content, target.rect().topLeft()).y()
                    area.verticalScrollBar().setValue(max(0, top - 60))
                except RuntimeError:  # Settings was closed meanwhile
                    pass

            _scroll()
            QTimer.singleShot(60, _scroll)  # again once a group just opened has its height
            previous_style = target.styleSheet()
            target.setStyleSheet(
                f"background: rgba(62, 207, 142, 70); border-radius: 6px; {previous_style}"
            )

            def _unlight() -> None:
                try:
                    target.setStyleSheet(previous_style)
                except RuntimeError:
                    pass

            QTimer.singleShot(1600, _unlight)

        search_edit.textChanged.connect(_refresh_results)
        results.itemClicked.connect(_jump)
        search_edit.returnPressed.connect(lambda: _jump(results.currentItem()))

        class _SearchKeys(QObject):
            def eventFilter(self, obj, event) -> bool:  # noqa: ANN001, N802
                if event.type() == QEvent.KeyPress and results.isVisible():
                    key = event.key()
                    if key in (Qt.Key_Down, Qt.Key_Up):
                        step = 1 if key == Qt.Key_Down else -1
                        row = max(0, min(results.count() - 1, results.currentRow() + step))
                        results.setCurrentRow(row)
                        return True
                    if key == Qt.Key_Escape:
                        search_edit.clear()
                        return True
                return False

        search_keys = _SearchKeys(search_edit)
        search_edit.installEventFilter(search_keys)

        def _focus_search() -> None:
            search_edit.setFocus()
            search_edit.selectAll()

        QShortcut(QKeySequence("Ctrl+F"), dialog, activated=_focus_search)
        QShortcut(
            QKeySequence("Ctrl+S"),
            dialog,
            activated=lambda: save_button.click() if dirty["v"] else None,
        )

        # The page sits in the main window's stack and is rebuilt each time
        # Settings opens, so every control starts from the saved values.
        page_index = self._pages.addWidget(dialog)
        previous_index = self._pages.currentIndex()
        if previous_index == page_index:
            previous_index = 0

        def _close(accepted: bool) -> None:
            self._settings_close = None
            self._settings_leave = None
            self._settings_show_section = None
            _stop_mic_test()
            if accepted:
                _apply()
            self._pages.removeWidget(dialog)
            dialog.deleteLater()
            self._settings_nav_button.setChecked(False)
            self._switch_page(previous_index)

        places = {
            "packs": packs_fold.head, "words": words_fold.head,
            "replacements": replacements_fold.head, "formats": spoken_formats_checkbox,
            "mode": mode_combo, "profiles": profiles_fold.head,
            "commands": voice_commands_checkbox, "forms": form_fill_checkbox,
            "redo": redo_key_combo, "second": second_fold.head,
            "snippets": snippets_fold.head,
        }  # fmt: skip
        self._settings_go_to = lambda name: _go_to(places[name])
        self._settings_close = _close
        cancel_button.clicked.connect(lambda: _close(False))
        def _save_and_stay() -> None:
            """Saves, then reopens Settings on the same page so the person is
            not thrown out, with a short "Saved" note in the header."""
            section = section_stack.currentIndex()
            _close(True)
            self._settings_open_section = section
            self._open_settings_dialog()
            fresh = self._pages.currentWidget()
            chip = fresh.findChild(QLabel, "settingsUnsaved") if fresh is not None else None
            if chip is not None:
                chip.setText("✓  Saved")
                chip.setStyleSheet(f"color: {ACCENT};")

                def _clear_saved() -> None:
                    try:
                        if chip.text().endswith("Saved"):
                            chip.setText("")
                    except RuntimeError:  # the page was closed meanwhile
                        pass

                QTimer.singleShot(2200, _clear_saved)

        save_button.clicked.connect(_save_and_stay)
        for btn in self._nav_buttons.values():
            btn.setChecked(False)
        self._settings_nav_button.setChecked(True)
        self._pages.setCurrentIndex(page_index)

    # -- system tray ------------------------------------------------------

    def _announce_whats_new(self) -> None:
        """Shows a one-time tray balloon summarizing what changed, the first
        time VoxScribe runs after an update. Skipped on a brand-new install
        (last_seen_version is None) -- there's nothing to compare against,
        and a "what's new" balloon makes no sense before someone has used
        the app at all."""
        last_seen = hotkey_settings.get_last_seen_version()
        if last_seen is None:
            # A brand-new install: the app starts hidden in the tray, so show
            # the welcome with its short demo once, after start-up settles.
            QTimer.singleShot(900, self._show_welcome)
        if last_seen != __version__:
            if last_seen is not None:
                notes = whats_new_text(__version__)
                if notes and self.tray_icon is not None:
                    self._tray_notify(
                        f"VoxScribe {__version__}",
                        notes,
                        QSystemTrayIcon.MessageIcon.Information,
                        8000,
                    )
            hotkey_settings.set_last_seen_version(__version__)

    def _show_welcome(self) -> None:
        """The first-run welcome with its looping demo (app/welcome.py)."""
        if getattr(self, "_welcome", None) is not None:
            self._welcome.raise_()
            self._welcome.activateWindow()
            return
        dialog = WelcomeDialog(self._hotkey, SETTINGS_DIALOG_STYLESHEET)
        dialog.setWindowIcon(self.windowIcon())
        self._welcome = dialog

        def _closed(result: int) -> None:
            self._welcome = None
            if dialog.chosen_field:
                self._apply_voice_field(dialog.chosen_field)
            if dialog.chosen_app:
                self._apply_voice_app(dialog.chosen_app)
            if dialog.wants_toggle:
                hotkey_settings.set_talk_mode("toggle")
                self._refresh_features()
                kits.set_suggested_kit("accessibility")
                self._set_status(
                    f"Press {self._hotkey.upper()} once to start and once to stop", "ready"
                )
            elif dialog.chosen_field in kits.FIELD_KITS:
                kits.set_suggested_kit(kits.FIELD_KITS[dialog.chosen_field])
            self._refresh_kits_page()
            dialog.deleteLater()
            if result == 2:
                self._show_and_raise()

        dialog.finished.connect(_closed)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _setup_tray_icon(self) -> None:
        """Adds a tray icon so the app can keep running (hotkey + indicator
        still work) after the main window is closed/hidden."""
        if not ICON_PATH.exists() or not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon = None
            return

        self.tray_icon = QSystemTrayIcon(QIcon(str(ICON_PATH)), self)
        self.tray_icon.setToolTip("VoxScribe")

        menu = QMenu()
        menu.setStyleSheet(TRAY_MENU_STYLESHEET)
        show_action = QAction("Show Window", self)
        show_action.triggered.connect(self._show_and_raise)
        menu.addAction(show_action)

        settings_action = QAction("Settings...", self)
        settings_action.triggered.connect(self._open_settings_dialog)
        menu.addAction(settings_action)

        self._language_menu = LanguageMenu(
            self,
            menu,
            hotkey_settings.AVAILABLE_LANGUAGES,
            hotkey_settings.get_language,
            hotkey_settings.set_language,
            on_changed=self._on_tray_language_changed,
        )
        self._language_menu.submenu.setStyleSheet(TRAY_MENU_STYLESHEET)

        self._meeting_action = QAction("Start meeting", self)
        self._meeting_action.triggered.connect(self._toggle_meeting)
        menu.addAction(self._meeting_action)

        self._hands_free_action = QAction("Start hands-free", self)
        self._hands_free_action.triggered.connect(self._toggle_hands_free)
        menu.addAction(self._hands_free_action)

        redo_action = QAction("Try harder on the last dictation", self)
        redo_action.triggered.connect(self._try_harder)
        menu.addAction(redo_action)

        welcome_action = QAction("How to use VoxScribe", self)
        welcome_action.triggered.connect(self._show_welcome)
        menu.addAction(welcome_action)

        # Hidden until an update is found, then stays in the menu (and the
        # tray tooltip changes) until it's acted on, so a missed 8-second
        # notification doesn't mean the update is never noticed.
        self._update_action = QAction("Update available", self)
        self._update_action.triggered.connect(self._on_tray_message_clicked)
        self._update_action.setVisible(False)
        menu.addAction(self._update_action)

        check_updates_action = QAction("Check for Updates...", self)
        check_updates_action.triggered.connect(lambda: self._start_update_check(manual=True))
        check_updates_action.setVisible(not store.is_store())
        menu.addAction(check_updates_action)

        logs_action = QAction("Open Logs Folder", self)
        logs_action.triggered.connect(self._open_logs_folder)
        menu.addAction(logs_action)

        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self._quit_app)
        menu.addAction(quit_action)

        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.messageClicked.connect(self._on_tray_balloon_clicked)
        self.tray_icon.show()

        # The app now starts hidden (no window pops up on launch), so this
        # is the only cue that it's actually running -- and the only place
        # to tell the user the global hotkey didn't register, since that
        # failure happens before this tray icon even exists.
        if self._hotkey_registration_error:
            self._tray_notify(
                "VoxScribe",
                f"Couldn't register the {self._hotkey.upper()} hotkey (often needs "
                "admin rights). Open VoxScribe and use the Start/Stop button instead.",
                QSystemTrayIcon.MessageIcon.Warning,
                6000,
            )
        elif hotkey_settings.get_last_seen_version() is not None:
            # A brand-new install gets the welcome instead (_announce_whats_new).
            self._show_startup_banner()

    def _show_startup_banner(self) -> None:
        """The start-up card (app/splash.py): starting, then ready."""
        banner = StartupBanner(self.windowIcon(), self._hotkey)
        banner.destroyed.connect(lambda: setattr(self, "_startup_banner", None))
        self._startup_banner = banner
        banner.show_centered()

    def _startup_banner_ready(self, ok: bool) -> None:
        banner = self._startup_banner
        if banner is None:
            return
        try:
            banner.set_ready() if ok else banner.set_failed()
        except RuntimeError:  # already closed and deleted
            self._startup_banner = None

    def _on_tray_activated(self, reason) -> None:  # noqa: ANN001
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._show_and_raise()

    def _show_and_raise(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:  # noqa: N802, ANN001
        """Closing the window (the X button) minimizes to tray instead of
        quitting -- the hotkey and the floating indicator keep working in the
        background. Use the tray menu's "Quit" to actually exit."""
        if getattr(self, "tray_icon", None) is not None:
            event.ignore()
            self.hide()
        else:
            # No tray available on this system -- fall back to a real quit.
            self._quit_app()

    # -- updates ------------------------------------------------------

    def _start_update_check(self, *, manual: bool) -> None:
        if store.is_store():
            return
        if self._update_checker is not None and self._update_checker.isRunning():
            return
        self._update_checker = UpdateCheckThread()
        self._update_checker.found.connect(lambda info: self._on_update_found(info))
        self._update_checker.none_found.connect(lambda: self._on_update_none_found(manual))
        self._update_checker.failed.connect(lambda msg: self._on_update_check_failed(msg, manual))
        self._update_checker.start()

    def _refresh_update_action(self) -> None:
        """Keeps the tray menu's update item and tooltip in step with the
        update state: nothing, update found, or installer downloaded."""
        action = getattr(self, "_update_action", None)
        if action is None or self.tray_icon is None:
            return
        if self._downloaded_installer_path:
            action.setText("Run the downloaded update installer")
            action.setVisible(True)
            self.tray_icon.setToolTip("VoxScribe (update downloaded)")
        elif self._pending_update_info is not None:
            action.setText(f"Update to {self._pending_update_info.version} available")
            action.setVisible(True)
            self.tray_icon.setToolTip(
                f"VoxScribe (update {self._pending_update_info.version} available)"
            )
        else:
            action.setVisible(False)
            self.tray_icon.setToolTip("VoxScribe")

    def _on_update_found(self, info: UpdateInfo) -> None:
        self._pending_update_info = info
        self._downloaded_installer_path = None
        self._refresh_update_action()
        if self.tray_icon is None:
            return
        if info.asset_url:
            self._tray_notify_update(
                "VoxScribe update available",
                f"Version {info.version} is available (you're on {__version__}). "
                "Click this notification to download the installer.",
                QSystemTrayIcon.MessageIcon.Information,
                8000,
            )
        else:
            # No .exe asset found on the release (shouldn't normally
            # happen) -- fall back to the release page link, same as
            # before one-click download existed.
            self._tray_notify_update(
                "VoxScribe update available",
                f"Version {info.version} is available (you're on {__version__}). "
                "Click this notification to open the download page.",
                QSystemTrayIcon.MessageIcon.Information,
                8000,
            )

    def _on_update_none_found(self, manual: bool) -> None:
        if manual and self.tray_icon is not None:
            self._tray_notify(
                "VoxScribe",
                f"You're up to date (v{__version__}).",
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )

    def _on_update_check_failed(self, message: str, manual: bool) -> None:
        if manual and self.tray_icon is not None:
            self._tray_notify(
                "VoxScribe",
                f"Couldn't check for updates: {message}",
                QSystemTrayIcon.MessageIcon.Warning,
                5000,
            )

    def _show_balloon(self, title, message, icon, msecs, action=None) -> None:  # noqa: ANN001
        # `action` is what a click on this specific balloon does. Remembered
        # per balloon so a click can never trigger the action of an older one.
        self._balloon_action = action
        self.tray_icon.showMessage(title, message, icon, msecs)

    def _tray_notify(self, title, message, icon, msecs) -> None:  # noqa: ANN001
        """A balloon whose click does nothing. In particular it must never
        start an update download or run an installer."""
        self._show_balloon(title, message, icon, msecs)

    def _tray_notify_update(self, title, message, icon, msecs) -> None:  # noqa: ANN001
        """A balloon whose click acts on the pending update."""
        self._show_balloon(title, message, icon, msecs, self._on_tray_message_clicked)

    def _on_tray_balloon_clicked(self) -> None:
        action = self._balloon_action
        self._balloon_action = None
        if action is not None:
            action()

    def _copy_held_text(self) -> None:
        if self._held_text:
            QApplication.clipboard().setText(self._held_text)
            self._held_text = None
            self._set_status("Copied the held text to the clipboard", "ready")

    def _on_tray_message_clicked(self) -> None:
        # Three possible states, checked in order: a downloaded installer
        # ready to run, a download in progress (ignore the click), or an
        # update just found (start the download, or fall back to the
        # browser if the release has no .exe asset).
        if self._downloaded_installer_path:
            os.startfile(self._downloaded_installer_path)  # noqa: S606 -- Windows-only app
            self._downloaded_installer_path = None
            self._pending_update_info = None
            self._refresh_update_action()
            return

        if self._update_downloader is not None and self._update_downloader.isRunning():
            return

        info = self._pending_update_info
        if info is None:
            return

        if not info.asset_url or not info.asset_name:
            webbrowser.open(info.url)
            self._pending_update_info = None
            self._refresh_update_action()
            return

        if self.tray_icon is not None:
            self._tray_notify(
                "VoxScribe",
                "Downloading the update...",
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )
        self._update_downloader = UpdateDownloadThread(
            info.asset_url, info.asset_name, info.asset_sha256
        )
        self._update_downloader.done.connect(self._on_update_downloaded)
        self._update_downloader.failed.connect(self._on_update_download_failed)
        self._update_downloader.start()

    def _on_update_downloaded(self, path: str) -> None:
        self._downloaded_installer_path = path
        self._refresh_update_action()
        if self.tray_icon is not None:
            self._tray_notify_update(
                "VoxScribe update downloaded",
                "Click this notification to run the installer.",
                QSystemTrayIcon.MessageIcon.Information,
                8000,
            )

    def _on_update_download_failed(self, message: str) -> None:
        # Fall back to the release page rather than leaving the user stuck --
        # the next click opens it in the browser instead of retrying.
        info = self._pending_update_info
        self._pending_update_info = (
            UpdateInfo(version=info.version, url=info.url) if info else None
        )
        self._refresh_update_action()
        if self.tray_icon is not None:
            self._tray_notify_update(
                "VoxScribe",
                f"Couldn't download the update: {message}. "
                "Click this notification to open the download page instead.",
                QSystemTrayIcon.MessageIcon.Warning,
                6000,
            )

    def _open_logs_folder(self) -> None:
        CRASH_LOG_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(str(CRASH_LOG_DIR))  # noqa: S606 -- Windows-only app

    def _quit_app(self) -> None:
        if self._meeting.state == MEETING_RECORDING:
            if not _ask_yes(
                self,
                "A meeting is being recorded",
                "Quit now? The recording is kept for a week but no notes are written.",
            ):
                return
        self._meeting.shutdown()
        if self._hands_free is not None:
            self._hands_free.request_stop()
            self._hands_free.wait(3000)
        self._assistant.stop()
        if self._link_worker is not None and self._link_worker.isRunning():
            # The download stops at its next chunk and deletes its .part file.
            self._link_worker.request_stop()
            self._link_worker.wait(5000)
        try:
            keyboard.unhook_all()
        except Exception:  # noqa: BLE001
            pass
        if self._ready_stream is not None:
            try:
                self._ready_stream.stop()
                self._ready_stream.close()
            except Exception:  # noqa: BLE001
                pass
            self._ready_stream = None
        if getattr(self, "tray_icon", None) is not None:
            self.tray_icon.hide()
        self._indicator.close()
        QApplication.instance().quit()

    # -- status helpers -----------------------------------------------

    def _set_status(self, text: str, kind: str) -> None:
        if getattr(self, "_hands_free", None) is not None:
            self._hands_free_log(f"status: {text}")
        self.status_pill.set_status(text, kind)
        self.files_status_pill.set_status(text, kind)

    def _set_idle_status(self, text: str) -> None:
        """A confirmation for something clicked on the page. Never covers
        "Loading", "Recording" or "Transcribing" while one of them is true."""
        if self.status_pill.kind in ("ready", "error"):
            self._set_status(text, "ready")

    def _set_record_button_recording(self, is_recording: bool) -> None:
        """Flips the record button's `recording` dynamic property, which the
        QSS in MAIN_STYLESHEET uses to swap it from accent-violet (idle) to
        green (actively recording) -- a clear at-a-glance state cue on top
        of the button's own text/icon change. Also swaps the mic/stop icon
        and switches the button's glow from violet to green, pulsing while
        the recording is live so the primary action visibly reads as "on".
        """
        self.record_button.setProperty("recording", is_recording)
        self.record_button.style().unpolish(self.record_button)
        self.record_button.style().polish(self.record_button)
        self.record_button.setIcon(self._stop_icon if is_recording else self._mic_icon)

        if is_recording:
            self._record_shadow.setColor(QColor(62, 207, 142, 130))
            self._record_pulse.start()
        else:
            self._record_pulse.stop()
            self._record_shadow.setColor(QColor(62, 207, 142, 110))
            self._record_shadow.setBlurRadius(24)

    def _update_save_button(self) -> None:
        self._refresh_area_buttons(
            self.transcript_area, (self.save_button, self.copy_button, self.clear_button)
        )
        self._show_feature_cards(self.transcript_area.document().isEmpty())

    def _update_files_buttons(self) -> None:
        self._refresh_area_buttons(
            self.files_area,
            (
                self.summarize_button,
                self.files_save_button,
                self.files_copy_button,
                self.files_clear_button,
            ),
        )

    def _refresh_area_buttons(self, area: QTextEdit, buttons: tuple) -> None:
        has_text = bool(area.toPlainText().strip())
        for button in buttons:
            button.setEnabled(has_text)
        area.setProperty("hasContent", has_text)
        area.style().unpolish(area)
        area.style().polish(area)

    def _transcript_buttons(self, row: QHBoxLayout, save, copy, clear) -> tuple:  # noqa: ANN001
        """Save, Copy and Clear for a transcript box, added to `row`."""
        made = []
        for text, name, icon, handler in (
            ("Save Transcript", "primaryOutlineButton", _icon_save(16, ACCENT), save),
            ("Copy", "secondaryButton", _icon_copy(16, TEXT_PRIMARY), copy),
            ("Clear", "ghostButton", _icon_clear(16, TEXT_MUTED), clear),
        ):
            button = QPushButton(text)
            button.setObjectName(name)
            button.setEnabled(False)
            button.setFixedHeight(32)
            button.setCursor(Qt.PointingHandCursor)
            button.setIcon(icon)
            button.setIconSize(QSize(15, 15))
            button.clicked.connect(handler)
            row.addWidget(button)
            made.append(button)
        return tuple(made)

    # -- save to file -----------------------------------------------------

    def save_transcript(self) -> None:
        self._save_area(self.transcript_area)

    def _save_area(self, area: QTextEdit) -> None:
        text = area.toPlainText()
        if not text.strip():
            return

        default_name = f"transcript_{datetime.now():%Y%m%d_%H%M%S}.txt"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Transcript", default_name, "Text Files (*.txt);;All Files (*)"
        )
        if not path:
            return

        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        except OSError as exc:
            self._set_status(f"Save failed: {exc}", "error")
            return

        self._set_status(f"Saved to {path}", "ready")

    def copy_transcript(self) -> None:
        self._copy_area(self.transcript_area)

    def _copy_area(self, area: QTextEdit) -> None:
        text = area.toPlainText()
        if not text.strip():
            return
        QApplication.clipboard().setText(text)
        self._set_status("Copied to clipboard", "ready")

    def clear_transcript(self) -> None:
        self.transcript_area.clear()
        self._set_status("Ready", "ready")

    # -- instant summary ----------------------------------------------------

    def summarize_transcript(self) -> None:
        """Key sentences and action items from the selected text, or the whole
        transcript (core/summarize.py). Pro, with a few free tries; a try is
        only spent when a summary is actually shown."""
        selected = self.files_area.textCursor().selectedText().replace(" ", "\n")
        text = selected if selected.strip() else self.files_area.toPlainText()
        if not text.strip():
            return
        firstrun.feature("summary")
        is_pro = hotkey_license.is_pro()
        if not is_pro and hotkey_settings.get_feature_trials_left("summary") <= 0:
            self._offer_summary_pro()
            return
        result = summarize.summarize(text, "short")
        if result.is_empty():
            self._show_link_message(
                "Too short to summarize",
                f"That text has {result.sentence_count} sentence"
                f"{'s' if result.sentence_count != 1 else ''}. A summary needs at least "
                f"{summarize.MIN_SENTENCES}, so there is nothing to shorten yet.",
            )
            return
        note = ""
        if not is_pro:
            left = hotkey_settings.use_feature_trial("summary")
            note = (
                f"Free summary used, {left} left. Summaries are a Pro feature."
                if left
                else "Last free summary used. Summaries are a Pro feature."
            )
        self._show_summary_dialog(text, result, note)

    def _show_summary_dialog(self, text: str, first: summarize.Summary, note: str) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Summary")
        dialog.setStyleSheet(SETTINGS_DIALOG_STYLESHEET)
        dialog.resize(620, 460)
        dialog_layout = QVBoxLayout(dialog)

        top = QHBoxLayout()
        length_box = QComboBox()
        length_box.addItem("Short", "short")
        length_box.addItem("Medium", "medium")
        top.addWidget(QLabel("Length"))
        top.addWidget(length_box)
        top.addStretch(1)
        dialog_layout.addLayout(top)

        view = QTextEdit()
        view.setReadOnly(True)
        view.setPlainText(first.as_text())
        dialog_layout.addWidget(view)

        hint = QLabel(
            "Sentences picked from your transcript, word for word, so nothing is made up. "
            "Made on this PC, nothing is sent anywhere."
            + (f"\n{note}" if note else "")
        )
        hint.setWordWrap(True)
        hint.setObjectName("hotkeyHint")
        dialog_layout.addWidget(hint)

        buttons = QHBoxLayout()
        copy_button = QPushButton("Copy")
        close_button = QPushButton("Close")
        copy_button.setObjectName("primaryOutlineButton")
        close_button.setObjectName("secondaryButton")
        for button in (copy_button, close_button):
            button.setCursor(Qt.PointingHandCursor)
        buttons.addStretch(1)
        buttons.addWidget(copy_button)
        buttons.addWidget(close_button)
        dialog_layout.addLayout(buttons)

        def change_length() -> None:
            view.setPlainText(summarize.summarize(text, length_box.currentData()).as_text())

        def copy() -> None:
            QApplication.clipboard().setText(view.toPlainText())
            copy_button.setText("Copied")

        length_box.currentIndexChanged.connect(change_length)
        copy_button.clicked.connect(copy)
        close_button.clicked.connect(dialog.accept)
        dialog.exec()

    def _offer_summary_pro(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("Summaries are a Pro feature")
        box.setText(
            f"Your {hotkey_settings.FREE_FEATURE_TRIALS} free summaries are used up. "
            "Summaries are part of VoxScribe Pro."
        )
        box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
        pro_button = box.addButton("Get Pro", QMessageBox.AcceptRole)
        box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(pro_button)
        firstrun.step("pro_wall_seen", code="summary")
        box.exec()
        if box.clickedButton() is pro_button:
            firstrun.step("pro_buy_clicked", code="summary")
            webbrowser.open("https://hmamster3.gumroad.com/l/tbsfom?utm_source=windows_app")

    # -- model loading --------------------------------------------------

    def _start_model_load(self) -> None:
        self._model_failed = False
        # What will really be loaded (a size change in Settings only applies
        # after a restart); Try harder compares against this, not the setting.
        size = hotkey_settings.get_model_size()
        if size in hotkey_settings.PRO_MODEL_SIZES and not hotkey_license.is_pro():
            size = hotkey_settings.DEFAULT_MODEL_SIZE
        self._loaded_model_size = size
        animate_progress(self._model_progress, 0)
        self._loader = ModelLoaderThread()
        self._loader.done.connect(self._on_model_loaded)
        self._loader.failed.connect(self._on_model_load_failed)
        self._loader.progress.connect(lambda text: self._set_status(text, "transcribing"))
        self._loader.download.connect(self._on_model_download)
        self._loader.start()

    def _on_model_download(self, mb: int, expected_mb: int) -> None:
        self._model_progress.show()
        # Reports arrive once a second, so glide over about that long.
        animate_progress(self._model_progress, min(100, mb * 100 // expected_mb), 950)

    def _on_model_loaded(self, transcriber: Transcriber) -> None:
        self._model_progress.hide()
        self.transcriber = transcriber
        self._model_failed = False
        loader = getattr(self, "_loader", None)
        firstrun.step(
            "model_ready",
            once=True,
            load=firstrun.seconds_bucket(getattr(loader, "load_seconds", 0.0)),
            downloaded="yes" if getattr(loader, "downloaded", False) else "no",
        )
        self.record_button.setText("Start Recording")
        self._set_status("Ready", "ready")
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)
        self._startup_banner_ready(True)

    def _on_model_load_failed(self, message: str) -> None:
        firstrun.step(
            "model_failed",
            code=firstrun.classify_model_error(message),
            error=getattr(getattr(self, "_loader", None), "error_type", ""),
        )
        self._model_progress.hide()
        self._model_failed = True
        self._set_status("Model failed to load. Click Retry.", "error")
        self._startup_banner_ready(False)
        self.transcript_area.append(
            "[error] The speech model could not be loaded: "
            f"{message}\nVoxScribe already tried to repair its download once. "
            "Check your internet connection and free disk space, then click "
            "Retry. If antivirus is removing model files, allow VoxScribe and "
            "the folder .cache\\huggingface in your user folder."
        )
        self.record_button.setText("Retry loading model")
        self.record_button.setEnabled(True)

    # -- recording / transcription --------------------------------------

    def toggle_recording(self) -> None:
        if self.transcriber is None and self._model_failed:
            self.record_button.setEnabled(False)
            self.record_button.setText("Start Recording")
            self._set_status("Loading model...", "loading")
            self._start_model_load()
            return
        if self.stream is None:
            self._start_recording()
        else:
            self._stop_recording()

    # -- hold-to-talk hotkey handlers ------------------------------------

    def _handle_primary_press(self) -> None:
        if not self._hotkey_key_down:
            self._language_override = None
        self._handle_hotkey_press()

    def _handle_inbox_press(self) -> None:
        """The notes inbox key: dictate, then save the words to the inbox file."""
        if not self._hotkey_key_down:
            self._language_override = None
            self._inbox_pending = True
        self._handle_hotkey_press()
        # A press that did not start a recording (model still loading) must not
        # turn the next, ordinary recording into an inbox note.
        self._inbox_pending = False

    def _handle_ask_press(self) -> None:
        """Pro: the Ask key. Reads the selection first (Ctrl+C, clipboard put
        back), then records what to do with it, or a question for the Library."""
        if not self._hotkey_key_down and self.stream is None:
            self._language_override = None
            self._ask_pending = True
            self._ask_grabber.grab()
            self._warm_ask_when_grabbed()
        self._handle_hotkey_press()
        self._ask_pending = False

    def _warm_ask_when_grabbed(self, tries: int = 0) -> None:
        """While the user is still talking, starts the model and has it read
        the instructions it will need (editing, or answering from the
        Library). That reading took 23 s on a 4-core laptop; done now, it
        overlaps the speech instead of following it."""
        if not self._ask_grabber.done:
            if tries < 40:
                QTimer.singleShot(60, lambda: self._warm_ask_when_grabbed(tries + 1))
            return
        feature = "ask_edit" if self._ask_grabber.text else "ask_library"
        if not assistant.is_ready() or self._assistant_busy:
            return
        if not hotkey_license.is_pro() and hotkey_settings.get_feature_trials_left(feature) <= 0:
            return
        messages = (
            assistant.build_edit_messages("OK.", "OK")
            if self._ask_grabber.text
            else ask_library.build_messages("OK", [])
        )
        threading.Thread(target=self._assistant.warm_up, args=(messages,), daemon=True).start()

    def _handle_translate_press(self) -> None:
        """Pro: the Translate key. Dictates in the language set for it, then
        the assistant translates and the translation is typed."""
        if not self._hotkey_key_down and self.stream is None:
            source = hotkey_settings.get_translate_source()
            self._language_override = (source,) if source else None
            self._translate_pending = True
            self._warm_translator()
            self._warm_translate_hearing(source or self._effective_language())
        self._handle_hotkey_press()
        self._translate_pending = False

    def _warm_translate_hearing(self, language: str | None) -> None:
        """Loads the speech model(s) picked for the Translate key while the user
        talks: Cohere is not the normal Arabic model, so it may not be loaded."""
        prefer, second = self._translate_hearing_plan(language)
        router = self._translate_router() if prefer else None
        if router is None:
            return

        def _load() -> None:
            router.warm(language, prefer)
            if second is not None:
                router.warm(language, (second,))

        threading.Thread(target=_load, daemon=True).start()

    def _warm_translator(self) -> None:
        """Starts the translation model while the user is still talking."""
        if not assistant.translate_ready() or self._assistant_busy:
            return
        trials_left = hotkey_settings.get_feature_trials_left("translate")
        if not hotkey_license.is_pro() and trials_left <= 0:
            return
        messages = translate.build_messages("OK.", hotkey_settings.get_translate_target())
        threading.Thread(
            target=self._assistant.warm_up,
            args=(messages, assistant.translate_model_id()),
            daemon=True,
        ).start()

    def _handle_alt_press(self) -> None:
        """Pro: the second key dictates in its own language."""
        if not self._hotkey_key_down:
            self._language_override = (hotkey_settings.get_second_language(),)
        self._handle_hotkey_press()

    def _handle_hotkey_press(self) -> None:
        if self._hotkey_key_down:
            # Key-repeat guard: holding a key down can fire repeated
            # "press" events on some systems -- ignore all but the first
            # until a release is seen.
            return
        self._hotkey_key_down = True
        if self._hands_free is not None:
            # Any dictation key ends a hands-free session instead of starting a
            # second recording on the same mic.
            self._stop_hands_free()
            return
        # Guard against starting a new recording while the previous one is
        # still transcribing on a background TranscribeThread: the on-screen
        # button is disabled during that window (see _stop_recording), but
        # this global OS-level hotkey bypasses button state entirely. Without
        # this check, a quick second hold-and-release overwrites self._worker
        # while the first TranscribeThread is still running, and Qt fatally
        # errors ("QThread: Destroyed while thread is still running") once
        # the orphaned thread object is garbage collected.
        transcribing = self._worker is not None and self._worker.isRunning()
        if self.transcriber is None:
            # Model still loading on ModelLoaderThread. Recording itself
            # doesn't need it, but _stop_recording hands the buffer straight
            # to a TranscribeThread(self.transcriber, ...) -- with no guard
            # here that used to run with transcriber=None and surface a
            # confusing "'NoneType' object has no attribute 'transcribe'"
            # instead of telling the user what's actually happening.
            if self._model_failed:
                self._indicator.flash_error("Model failed to load", 2500)
            else:
                self._indicator.flash_error("Still loading model...", 1500)
            return
        if self._import_active():
            # A file import is using the model; dictating now would run two
            # transcriptions at once and re-enable buttons mid-import.
            self._indicator.flash_error("Busy with file import", 1500)
            return
        if hotkey_settings.get_talk_mode() == "toggle":
            # Toggle mode: a press either starts or stops -- release (below)
            # does nothing. Still only stops a recording the hotkey itself
            # started, same guard as hold mode, so the hotkey can't steal
            # control from a recording the on-screen button started.
            if self.stream is not None and self._hotkey_active_session:
                self._hotkey_active_session = False
                self._stop_recording()
            elif self.stream is None and not transcribing:
                self._hotkey_active_session = True
                self._start_recording()
            return

        if self.stream is None and not transcribing:
            self._hotkey_active_session = True
            self._start_recording()

    def _handle_hotkey_release(self) -> None:
        self._hotkey_key_down = False
        if hotkey_settings.get_talk_mode() == "toggle":
            return
        if self._hotkey_active_session and self.stream is not None:
            self._hotkey_active_session = False
            self._stop_recording()

    # -- hands-free sessions (core/hands_free.py, app/hands_free.py) ------

    def _toggle_hands_free(self) -> None:
        # A held key repeats its press; only the first tap of a burst counts.
        now = time.monotonic()
        if now - getattr(self, "_hands_free_toggled_at", 0.0) < 0.8:
            return
        self._hands_free_toggled_at = now
        if self._hands_free is not None:
            self._stop_hands_free()
        else:
            self._start_hands_free()

    def _start_hands_free(self) -> None:
        if self.transcriber is None:
            self._indicator.flash_error(
                "Model failed to load" if self._model_failed else "Still loading model...", 2000
            )
            return
        worker_busy = self._worker is not None and self._worker.isRunning()
        if self.stream is not None or worker_busy or self._import_active():
            self._set_status("Finish the current dictation or import first", "error")
            self._indicator.flash_error("Busy right now", 1800)
            return
        if self._meeting.busy:
            self._set_status("A meeting is being recorded. Hands-free is paused.", "error")
            self._indicator.flash_error("Meeting in progress", 1800)
            return
        is_pro = hotkey_license.is_pro()
        if not is_pro and hotkey_settings.get_feature_trials_left("hands_free") <= 0:
            self._set_status(
                "Hands-free mode is a Pro feature. Your free sessions are used up.", "error"
            )
            firstrun.step("pro_wall_seen", code="hands_free")
            self._indicator.flash_error("Hands-free is Pro")
            return

        self._stop_learning_watch()
        read_aloud.stop()
        self._clear_redo()
        self._language_override = None
        self._refresh_hands_free_options()
        if self._ready_stream is None:
            # Windows renumbers devices when a Bluetooth headset reconnects;
            # the list PortAudio read at startup can then name devices that
            # are gone. Nothing is open, so it is safe to read it again.
            try:
                sd._terminate()
                sd._initialize()
            except Exception:  # noqa: BLE001
                pass
        missing = self._missing_mic()
        if missing:
            # Listening on the laptop's own mic instead hears the whole room,
            # and Whisper turns that into words nobody said.
            self._set_status(
                f"Hands-free not started: {missing} is not connected. Connect it, or "
                "choose another mic in Settings, Audio",
                "error",
            )
            self._indicator.flash_error("Your mic is not connected", 3000)
            return
        device = resolve_input_device(
            hotkey_settings.get_input_device(), hotkey_settings.get_input_device_name()
        )
        self._hands_free_mic = device_label(device) or "the default microphone"
        if hasattr(self.transcriber, "collect_confidence"):
            self.transcriber.collect_confidence = hotkey_settings.get_mark_unsure_words()
        worker = HandsFreeThread(
            self.transcriber,
            device,
            lambda: self._hands_free_params,
            level=self._indicator.feed_audio,
        )
        worker.state.connect(self._on_hands_free_state)
        worker.phrase.connect(self._on_hands_free_phrase)
        worker.failed.connect(self._on_hands_free_failed)
        worker.ended.connect(self._on_hands_free_ended)
        self._hands_free = worker
        self._hf_block.clear()
        try:
            (CRASH_LOG_DIR / "hands_free_session.log").unlink(missing_ok=True)
        except OSError:
            pass
        self._hands_free_log(f"start, mic: {self._hands_free_mic}")
        self._hf_waiting = []
        if (is_pro or hotkey_settings.get_feature_trials_left("assistant") > 0) and (
            assistant.is_ready()
        ):
            # The model takes a while to load; start it now, not at the first
            # "make that shorter".
            threading.Thread(target=self._assistant.warm_up, daemon=True).start()
        worker.start()

        firstrun.feature("hands_free")
        if not is_pro:
            left = hotkey_settings.use_feature_trial("hands_free")
            plural = "s" if left != 1 else ""
            self._tray_notify(
                "VoxScribe",
                f"Hands-free is a Pro feature. {left} free session{plural} left after this one.",
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )
        _play_start_sound()
        self._indicator.set_resting("listening")
        self._indicator.show_status("listening")
        self.record_button.setEnabled(False)
        self._set_import_enabled(False)
        self._set_hands_free_controls(True)
        key = hotkey_settings.get_hotkey().upper()
        self._set_status(
            f"Hands-free, listening on {self._hands_free_mic}: talk, and each phrase is "
            f'typed when you pause. Say "stop listening" or press {key} to end.',
            "recording",
        )

    def _stop_hands_free(self) -> None:
        if self._hands_free is not None:
            self._hands_free.request_stop()
            self._indicator.show_status("hands_free_typing", "finishing")

    def _set_hands_free_controls(self, running: bool) -> None:
        text = "Stop hands-free" if running else "Start hands-free"
        self.hands_free_button.setText(text)
        self.hands_free_button.setProperty("meetingRecording", running)
        self.hands_free_button.style().unpolish(self.hands_free_button)
        self.hands_free_button.style().polish(self.hands_free_button)
        action = getattr(self, "_hands_free_action", None)
        if action is not None:
            action.setText(text)

    def _refresh_hands_free_options(self) -> None:
        """The mode, per-app profile and word hints for the window in front now.
        Read for every phrase, since a session can move between apps."""
        process = foreground_process_name()
        self._recording_mode, self._recording_profile = modes.effective_options(
            process,
            app_profiles.profile_for(process),
            hotkey_settings.get_mode(),
            hotkey_settings.get_auto_modes_enabled(),
            hotkey_license.is_pro(),
        )
        try:
            self._context_terms = (
                screen_context.terms_from_title(screen_context.window_title())
                if hotkey_settings.get_window_context_enabled()
                else []
            )
        except Exception:  # noqa: BLE001 -- a hint must never stop a dictation
            self._context_terms = []
        self._hands_free_params = (
            self._effective_language(),
            hotkey_settings.custom_vocabulary_prompt(
                self._recording_profile.get("packs"), self._context_terms
            ),
            "translate" if hotkey_settings.get_translate_to_english_enabled() else "transcribe",
        )

    def _on_hands_free_state(self, state: str) -> None:
        if self._hands_free is None or self._hands_free.stopping:
            return
        if state == "working":
            self._indicator.show_status("hands_free_typing")
        else:
            self._indicator.show_status("listening")

    def _missing_mic(self) -> str | None:
        """The chosen mic's name when it is not connected now, else None."""
        name = hotkey_settings.get_input_device_name()
        if not name or find_input_device(name) is not None:
            return None
        # "Headset (soundcore R50i NC Hands-Free AG Audio) (Windows WASAPI)"
        return name.rsplit(" (", 1)[0]

    def _hands_free_log(self, line: str) -> None:
        """The last session, phrase by phrase, in the local logs folder: what
        was heard and what was done with it. Never sent anywhere; replaced at
        the start of each session."""
        try:
            CRASH_LOG_DIR.mkdir(parents=True, exist_ok=True)
            with open(CRASH_LOG_DIR / "hands_free_session.log", "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')} {line}\n")
        except Exception:  # noqa: BLE001 -- logging must never break dictation
            pass

    def _on_hands_free_phrase(self, text: str, audio, speech_sec: float) -> None:  # noqa: ANN001
        self._hands_free_log(f"heard ({speech_sec:.1f} s): {text!r}")
        text = text.strip()
        if not text or hands_free.is_phantom(text):
            return
        if hands_free.is_stop_command(text):
            self.transcript_area.append("[hands-free: stop listening]")
            self._stop_hands_free()
            return
        if self._assistant_busy or self._hf_waiting:
            # A rewrite is still running on the text so far: what comes next
            # waits for it, or it would land in the middle of the rewrite.
            self._hf_waiting.append((text, audio, speech_sec))
            if len(self._hf_waiting) == 1:
                self._set_status("Rewriting... keep talking, it is typed after", "transcribing")
                QTimer.singleShot(200, self._drain_hands_free_waiting)
            return
        self._handle_hands_free_phrase(text, audio, speech_sec)

    def _drain_hands_free_waiting(self) -> None:
        if self._assistant_busy or self._typing_lock.locked():
            QTimer.singleShot(200, self._drain_hands_free_waiting)
            return
        # One at a time, with a moment between them for the typing to start,
        # so a "scratch that" waiting behind a sentence acts on that sentence.
        text, audio, speech_sec = self._hf_waiting[0]
        self._handle_hands_free_phrase(text, audio, speech_sec)
        del self._hf_waiting[0]
        if self._hf_waiting:
            QTimer.singleShot(300, self._drain_hands_free_waiting)

    def _handle_hands_free_phrase(self, text: str, audio, speech_sec: float) -> None:  # noqa: ANN001
        if speech_sec <= hands_free.COMMAND_MAX_SPEECH_SEC:
            # A short phrase said on its own that is close to a command is that
            # command, misheard ("New online." is "new line").
            text = hands_free.match_command(text) or text
        process = foreground_process_name()
        if process and process in hotkey_settings.get_excluded_apps():
            self._indicator.flash_error("Dictation is off in this app")
            return
        if text in ("new line", "new paragraph"):
            self.transcript_area.append(f"[hands-free: {text}]")
            self._after_typing(lambda: self._hands_free_line_break(text == "new paragraph"))
            return
        change = hands_free.change_command(text)
        if change is not None:
            self._after_typing(lambda: self._hands_free_change(text, change, audio, speech_sec))
            return
        self._type_hands_free_phrase(text, audio, speech_sec)

    def _type_hands_free_phrase(self, text: str, audio, speech_sec: float) -> None:  # noqa: ANN001
        # The window in front now is where the phrase belongs: there is no key
        # release to mark the moment, and the user may have moved to another app.
        self._recording_target_hwnd = foreground_window_handle()
        self._refresh_hands_free_options()
        self._last_audio = audio
        self._last_audio_params = self._hands_free_params
        self._last_recording_duration = len(audio) / SAMPLE_RATE
        self._last_peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        self._released_at = None
        if self._hands_free is not None:
            self._hands_free.note_typed(text)
        self._on_transcribed(text)

    def _hands_free_line_break(self, paragraph: bool) -> None:
        """Said on its own there is no text for the line break to join, so the
        key is pressed. Shift+Enter breaks the line in chat boxes too, where
        Enter alone would send the message."""
        for _ in range(2 if paragraph else 1):
            try:
                keyboard.send("shift+enter")
            except Exception:  # noqa: BLE001
                pass
        # "scratch that" and "make that shorter" must not reach across it.
        self._last_typed_text = ""
        self._last_typed_hwnd = None
        self._hf_block.clear()

    def _hands_free_change(self, text: str, change, audio, speech_sec: float) -> None:  # noqa: ANN001
        """Spoken "change Tuesday to Friday": swaps the words in what this
        session typed. When they are not there it was a sentence, so it is typed."""
        scope = self._hands_free_block_text()
        old, new = change
        if scope and apply_replace(scope, old, new) is not None:
            self.transcript_area.append(f"[hands-free: change {old} to {new}]")
            self._handle_rewrite_command(
                lambda typed: apply_replace(typed, old, new), f"Changed {old} to {new}", scope
            )
            return
        self._type_hands_free_phrase(text, audio, speech_sec)

    def _hands_free_block_text(self) -> str | None:
        """In a hands-free session "that" is everything said since the last
        line break, not only the last phrase, so the rewrite commands act on
        the whole of it. None outside a session or when the caret moved."""
        block = self._hf_block
        if (
            self._hands_free is None
            or not block.pieces
            or self._caret_moved
            or block.hwnd is None
            or block.hwnd != self._last_typed_hwnd
        ):
            return None
        return block.text or None

    def _on_hands_free_failed(self, message: str) -> None:
        mic = getattr(self, "_hands_free_mic", "the microphone")
        if "device" in message.lower():
            # Never switch to another mic quietly: a far-off laptop mic hears
            # the room, and Whisper turns that noise into words.
            message = f"could not open {mic}. Choose your mic in Settings, Audio"
        self._set_status(f"Hands-free stopped: {message}", "error")
        self._indicator.set_resting("")
        self._indicator.flash_error("Hands-free stopped", 2500)

    def _on_hands_free_ended(self, reason: str) -> None:
        worker, self._hands_free = self._hands_free, None
        if worker is not None:
            worker.wait(2000)
            worker.deleteLater()
        self._indicator.set_resting("")
        self._set_hands_free_controls(False)
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)
        if reason == "error":
            return
        _play_stop_sound()
        if reason == "idle":
            self._set_status("Hands-free ended after two minutes without speech.", "ready")
        else:
            self._set_status("Hands-free ended.", "ready")
        self._indicator.flash_success("Hands-free ended", 1500)

    def _set_import_enabled(self, enabled: bool) -> None:
        self.import_button.setEnabled(enabled)
        self.import_folder_button.setEnabled(enabled)
        self.import_link_button.setEnabled(enabled)

    def _import_active(self) -> bool:
        worker = getattr(self, "_file_worker", None)
        link = getattr(self, "_link_worker", None)
        return (
            bool(self._import_queue)
            or (worker is not None and worker.isRunning())
            or (link is not None and link.isRunning())
        )

    def _start_recording(self) -> None:
        if self._import_active() or self._hands_free is not None:
            return
        if self._meeting.busy:
            self._hotkey_active_session = False
            self._set_status("A meeting is being recorded. Dictation is paused.", "error")
            self._indicator.flash_error("Meeting in progress", 1800)
            return
        excluded_process = foreground_process_name()
        if excluded_process and excluded_process in hotkey_settings.get_excluded_apps():
            self._hotkey_active_session = False
            self._set_status(f"Dictation disabled for {excluded_process}", "error")
            self._indicator.flash_error("Dictation is off in this app")
            return

        self._dictation_started_at = time.time()
        self._started_by_key = self._hotkey_active_session
        self._preroll_samples = 0
        self._press_once_button.hide()
        self._stop_learning_watch()
        firstrun.step("first_press", once=True)
        self._inbox_session, self._inbox_pending = self._inbox_pending, False
        self._ask_session, self._ask_pending = self._ask_pending, False
        self._translate_session, self._translate_pending = self._translate_pending, False
        read_aloud.stop()
        # A new dictation starts: the previous one can no longer be redone.
        self._clear_redo()
        # The dictation mode for this app (core/modes.py), with any per-app
        # profile options on top (Pro).
        self._recording_mode, self._recording_profile = modes.effective_options(
            excluded_process,
            app_profiles.profile_for(excluded_process),
            hotkey_settings.get_mode(),
            hotkey_settings.get_auto_modes_enabled(),
            hotkey_license.is_pro(),
        )
        # Names from the title of the window being typed into become hints for the
        # speech model (core/screen_context.py); read here, on this PC only.
        try:
            self._context_terms = (
                screen_context.terms_from_title(screen_context.window_title())
                if hotkey_settings.get_window_context_enabled()
                else []
            )
        except Exception:  # noqa: BLE001 -- a hint must never stop a dictation
            self._context_terms = []
        self._chunks = []
        # Falls back to auto-detection if the user's chosen device (Settings
        # -> Microphone) has been unplugged/disconnected since it was picked.
        device = resolve_input_device(
            hotkey_settings.get_input_device(), hotkey_settings.get_input_device_name()
        )
        missing = self._missing_mic()
        if missing and self._ready_stream is None and self.stream is None:
            # The device list is read once at startup; a headset that connected
            # since then is only in a fresh one. Nothing is open, so read again.
            try:
                sd._terminate()
                sd._initialize()
            except Exception:  # noqa: BLE001
                pass
            device = resolve_input_device(
                hotkey_settings.get_input_device(), hotkey_settings.get_input_device_name()
            )
            missing = self._missing_mic()
        if missing and missing != self._warned_missing_mic:
            # Said once per change, not on every dictation.
            self._warned_missing_mic = missing
            self._tray_notify(
                "VoxScribe",
                f"{missing} is not connected, so this dictation uses "
                f"{device_label(device) or 'the default microphone'}.",
                QSystemTrayIcon.MessageIcon.Warning,
                5000,
            )
        elif not missing:
            self._warned_missing_mic = None
        self._last_mic_label = device_label(device)

        if (
            self._ready_stream is not None
            and self._ready_buffer is not None
            and device == self._ready_device
        ):
            # Keep-ready mode: the stream is already open, so start from the
            # last fraction of a second it already heard.
            self._record_rate = self._ready_rate
            self._rate_meter = self._ready_meter
            self._chunks = self._ready_buffer.drain()
            self._preroll_samples = sum(len(chunk) for chunk in self._chunks)
            self._capturing = True
            self.stream = self._ready_stream
            self.record_button.setText("Stop Recording")
            self._set_record_button_recording(True)
            self._set_import_enabled(False)
            self._set_status("Recording...", "recording")
            self._indicator.show_status("recording", self._mode_badge())
            _play_start_sound()
            firstrun.step("mic_opened", once=True, mic=self._mic_kind(device))
            return

        # Record at the device's own native rate rather than forcing 16kHz --
        # some devices/drivers (e.g. a laptop's internal mic falling back to
        # when a Bluetooth headset isn't connected) reject a forced 16kHz
        # request outright. Resample down to 16kHz for Whisper after capture.
        def make_callback(rate, dev):  # noqa: ANN001, ANN202
            meter = self._rate_meter = RateMeter(rate, dev)
            chunks = self._chunks = []

            def callback(indata, frames, time_info, status):  # noqa: ANN001
                meter.add(frames)
                chunk = indata[:, 0].copy()
                chunks.append(chunk)
                self._indicator.feed_audio(chunk)

            return callback

        def refresh() -> int | None:
            sd._terminate()
            sd._initialize()
            return resolve_input_device(
                hotkey_settings.get_input_device(), hotkey_settings.get_input_device_name()
            )

        try:
            self.stream, self._record_rate, device = open_input_stream(
                device, make_callback, refresh if self._ready_stream is None else None
            )
        except Exception as exc:  # noqa: BLE001
            self.stream = None
            self._hotkey_active_session = False
            self._on_mic_failed(exc)
            return
        self._last_mic_label = device_label(device)
        self.record_button.setText("Stop Recording")
        self._set_record_button_recording(True)
        self._set_import_enabled(False)
        self._set_status("Recording...", "recording")
        self._indicator.show_status("recording", self._mode_badge())
        _play_start_sound()
        firstrun.step("mic_opened", once=True, mic=self._mic_kind(device))

    def _on_mic_failed(self, exc: Exception) -> None:
        """The microphone would not open. Most people only see the pill, so the
        way to fix it is also in a notification."""
        blocked = mic_blocked_by_windows()
        code = "denied" if blocked else firstrun.classify_mic_error(str(exc))
        firstrun.step("mic_failed", code=code)
        if blocked:
            self._explain_blocked_mic()
            return
        self._set_status(f"No microphone available: {exc}", "error")
        self._indicator.flash_error("No microphone available")
        self._mic_test_button.show()
        if self.isActiveWindow() or self.tray_icon is None:
            return
        self._show_balloon(
            "Could not open your microphone",
            "Check that it is connected and that no other app is holding it. "
            "Click to pick another one or test it.",
            QSystemTrayIcon.MessageIcon.Warning,
            8000,
            self._open_mic_test,
        )

    def _explain_blocked_mic(self) -> None:
        self._set_status(
            "Windows is blocking the microphone. Turn it on in Windows Settings, "
            "Privacy, Microphone, for desktop apps too.",
            "error",
        )
        self._indicator.flash_error("Windows is blocking your mic", 3000)
        if self.tray_icon is None:
            return
        self._show_balloon(
            "Windows is blocking your microphone",
            "Click to open the Windows setting. Turn on microphone access, and access "
            "for desktop apps below it.",
            QSystemTrayIcon.MessageIcon.Warning,
            8000,
            lambda: QDesktopServices.openUrl(QUrl("ms-settings:privacy-microphone")),
        )

    def _mic_kind(self, device: int | None) -> str:
        """bluetooth, usb, built_in or other for the mic in use. The name is never sent."""
        try:
            names = dict(list_input_devices())
            kind = firstrun.mic_kind(names.get(device) if device is not None else None)
        except Exception:  # noqa: BLE001
            kind = "other"
        self._last_mic_kind = kind
        return kind

    def _stop_recording(self) -> None:
        # Capture now, while the user is still (presumably) looking at the
        # window they were dictating into -- transcription hasn't started
        # yet, so this is the closest we get to "the window they meant".
        self._recording_target_hwnd = foreground_window_handle()

        if self.stream is self._ready_stream:
            self._capturing = False
        else:
            # The device can vanish mid-recording (Bluetooth drop); a failure
            # here must not leave the stream set and the window stuck on
            # "Recording...".
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:  # noqa: BLE001
                pass
        self.stream = None
        self._hotkey_active_session = False
        _play_stop_sound()

        self.record_button.setEnabled(False)
        self.record_button.setText("Start Recording")
        self._set_record_button_recording(False)
        self._set_status("Transcribing...", "transcribing")
        self._indicator.show_status("transcribing")

        audio = np.concatenate(self._chunks) if self._chunks else np.zeros(0, dtype=np.float32)
        # The rate the samples really came at (see RateMeter), not the one reported.
        rate = self._rate_meter.rate() if self._rate_meter is not None else self._record_rate
        audio = resample_to_16k(audio, rate)
        self._chunks = []
        self._last_recording_duration = len(audio) / SAMPLE_RATE
        self._spoken_sec = self._last_recording_duration - self._preroll_samples / rate
        self._last_peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        self._released_at = time.monotonic()

        params = (
            self._effective_language(),
            hotkey_settings.custom_vocabulary_prompt(
                self._recording_profile.get("packs"), getattr(self, "_context_terms", [])
            ),
            # The Translate key needs what was said in the language it was said
            # in; the assistant translates it.
            "translate"
            if hotkey_settings.get_translate_to_english_enabled() and not self._translate_session
            else "transcribe",
        )
        self._last_language = params[0] or "auto"
        # Kept in memory only, for Try harder; dropped once the text is typed
        # and the redo window passes (core/redo.py).
        self._last_audio = audio
        self._last_audio_params = params
        if hasattr(self.transcriber, "collect_confidence"):
            self.transcriber.collect_confidence = hotkey_settings.get_mark_unsure_words()
        transcriber = self.transcriber
        self._translate_second_hearing = None
        if self._translate_session:
            transcriber = self._translate_hearing_transcriber(params[0], audio)
        self._worker = TranscribeThread(transcriber, audio, *params)
        self._language_override = None
        self._worker.done.connect(self._on_transcribed)
        self._worker.failed.connect(self._on_transcribe_failed)
        self._worker.start()

    def _refresh_mode_box(self) -> None:
        """Fills the Mode list from the saved settings."""
        is_pro = hotkey_license.is_pro()
        mode = hotkey_settings.get_mode()
        choice = modes.page_choice(mode, hotkey_settings.get_auto_modes_enabled(), is_pro)
        automatic = "Automatic, by app" if is_pro else "Automatic, by app (Pro)"
        if choice == modes.AUTO_CHOICE and mode != modes.DEFAULT_MODE:
            automatic += f", else {modes.MODE_LABELS[mode].split(' (')[0]}"
        self.mode_box.clear()
        self.mode_box.addItem(automatic, modes.AUTO_CHOICE)
        for name, label in modes.MODE_LABELS.items():
            short = label.split(" (")[0]
            needs_pro = name in modes.PRO_MODES and not is_pro
            self.mode_box.addItem(f"{short} (Pro)" if needs_pro else short, name)
        for row in range(self.mode_box.count()):
            name = self.mode_box.itemData(row)
            self.mode_box.setItemData(row, MODE_HINTS[name], Qt.ToolTipRole)
            if not is_pro and (name == modes.AUTO_CHOICE or name in modes.PRO_MODES):
                self.mode_box.model().item(row).setEnabled(False)
        self.mode_box.setCurrentIndex(self.mode_box.findData(choice))
        self.mode_box.setToolTip(MODE_HINTS[choice])

    def _on_mode_picked(self, _row: int) -> None:
        choice = self.mode_box.currentData()
        is_pro = hotkey_license.is_pro()
        auto = hotkey_settings.get_auto_modes_enabled()
        new = modes.from_page_choice(choice, auto, is_pro)
        if new is None or choice == modes.page_choice(hotkey_settings.get_mode(), auto, is_pro):
            self._refresh_mode_box()
            return
        hotkey_settings.set_mode(new[0])
        hotkey_settings.set_auto_modes_enabled(new[1])
        if choice != modes.DEFAULT_MODE:
            firstrun.feature("dictation_mode")
        self._refresh_mode_box()
        self._set_idle_status(MODE_HINTS[choice])

    def _mode_badge(self) -> str:
        """The mode's name for the recording pill, or "" for the default mode."""
        mode = getattr(self, "_recording_mode", modes.DEFAULT_MODE)
        return "" if mode == modes.DEFAULT_MODE else modes.MODE_LABELS[mode].split(" (")[0]

    def _effective_language(self) -> str | None:
        """The second key's language, else the focused app's profile, else Settings."""
        if self._language_override is not None:
            return self._language_override[0]
        if "language" in self._recording_profile:
            return self._recording_profile["language"]  # type: ignore[return-value]
        return hotkey_settings.get_language()

    def _transcript_context_menu(self, pos) -> None:
        """Right-click in the transcript: besides Copy and Select all, offer to
        always correct the selected words. It only ever reads the transcript
        VoxScribe already shows, never another app."""
        menu = self.transcript_area.createStandardContextMenu()
        heard = replacements.clean_selection(self.transcript_area.textCursor().selectedText())
        if not heard:
            # Nothing selected: the word that was right-clicked, for example
            # one underlined as unsure.
            under = self.transcript_area.cursorForPosition(pos)
            under.select(QTextCursor.SelectionType.WordUnderCursor)
            heard = replacements.clean_selection(under.selectedText())
        if heard:
            shown = heard if len(heard) <= 30 else heard[:29] + "..."
            menu.addSeparator()
            action = menu.addAction(f'Always correct "{shown}"...')
            action.triggered.connect(lambda: self._add_correction(heard))
        menu.addSeparator()
        selected = self.transcript_area.textCursor().selectedText().strip()
        if read_aloud.is_speaking():
            menu.addAction("Stop reading").triggered.connect(read_aloud.stop)
        else:
            lines = self.transcript_area.toPlainText().strip().splitlines()
            to_read = selected or (lines[-1] if lines else "")
            read_action = menu.addAction("Read aloud" if selected else "Read the last line aloud")
            read_action.setEnabled(bool(to_read.strip()))
            read_action.triggered.connect(lambda: read_aloud.speak(to_read))
        menu.exec(self.transcript_area.mapToGlobal(pos))
        menu.deleteLater()

    def _fix_selected_word(self) -> None:
        """The "Fix a word" button: starts from the selected words, if any."""
        selected = self.transcript_area.textCursor().selectedText()
        self._add_correction(replacements.clean_selection(selected))

    def _add_correction(self, heard: str) -> None:
        picked = _ask_fix(self, heard)
        if picked is None:
            return
        heard, replacement = picked
        status = replacements.add_replacement(heard, replacement)
        if status in ("added", "updated"):
            self._set_idle_status(f'Will type "{replacement.strip()}" instead of "{heard}"')
        elif status == "unchanged":
            self._set_idle_status("That correction is already saved")
        else:
            self._set_status("Type what it should be instead", "error")

    def _option(self, name: str, default: bool) -> bool:
        """A setting as the focused app's profile sees it."""
        return bool(self._recording_profile.get(name, default))

    def _on_transcribed(self, text: str, form_checked: bool = False) -> None:
        self._send_after_typing = False
        if self._ask_session:
            # The Ask key: an instruction for the selection or a question for
            # the Library, never typed as dictation.
            self._ask_session = False
            self._on_ask_spoken(text)
            return
        if self._translate_session:
            # The Translate key: no spoken commands, the words are translated.
            self._translate_session = False
            self._on_translate_spoken(text)
            return
        self._unsure_words = (
            unsure.unsure_words(
                getattr(self.transcriber, "last_words", []) or [],
                getattr(self.transcriber, "unsure_below", unsure.UNSURE_BELOW),
            )
            if hotkey_settings.get_mark_unsure_words()
            else []
        )
        voice_commands_on = self._option(
            "voice_commands", hotkey_settings.get_voice_commands_enabled()
        )
        editing_mode = get_editing_command(text) if text else None
        if editing_mode and voice_commands_on:
            self._after_typing(lambda: self._handle_editing_command(editing_mode))
            return
        # Downloading the assistant turns on its own commands, even with the
        # other spoken commands off: "make it formal" means nothing else.
        spoken_rewrite = assistant.get_command(text) if text else None
        if spoken_rewrite and (voice_commands_on or assistant.is_ready()):
            self._after_typing(lambda: self._run_assistant(spoken_rewrite))
            return
        if text and voice_commands_on:
            transform = get_transform_command(text)
            if transform:
                self._after_typing(
                    lambda: self._handle_rewrite_command(
                        lambda old: apply_transform(old, transform), "Changed last dictation"
                    )
                )
                return
            swap = get_replace_command(text)
            # "replace the battery with a new one" is ordinary speech unless
            # the last dictation really contains the first part. A dictation
            # still being typed counts as the last one, so wait for it first.
            if swap and self._typing_lock.locked():
                self._after_typing(lambda: self._on_transcribed(text))
                return
            scope = self._hands_free_block_text() if swap else None
            target = scope or self._last_typed_text
            if swap and target and apply_replace(target, *swap) is not None:
                self._after_typing(
                    lambda: self._handle_rewrite_command(
                        lambda old: apply_replace(old, *swap), "Replaced in last dictation", scope
                    )
                )
                return
        if text and hotkey_settings.get_send_it_enabled() and is_send_command(text):
            self._after_typing(self._handle_send_command)
            return
        # "Name Sam Lee, phone 0100 123 4567, email ...": fills the boxes of
        # the form in the window. A sentence that only looks like one is
        # typed as usual once the window turns out to hold no such form.
        if text and not form_checked and self._form_fill_wanted(text):
            self._after_typing(lambda: self._start_form_fill(text))
            return
        # "how are you? send it": type the sentence, then press Enter.
        if text and hotkey_settings.get_send_it_enabled():
            sentence = split_trailing_send(text)
            if sentence is not None:
                text = sentence
                self._send_after_typing = True

        # "meet me at noon, replace noon with one": a replace at the end of the same sentence.
        if text and voice_commands_on:
            swapped = apply_trailing_replace(text)
            if swapped is not None:
                text = swapped
        # "bring the notes, all caps": a command at the end of the same sentence.
        trailing_mode = None
        if text and voice_commands_on:
            split = split_trailing_transform(text)
            if split:
                text, trailing_mode = split

        pro = hotkey_license.is_pro()
        if text and pro and self._handle_template_turn(text):
            return

        text = self._finish_formatting(text, pro, voice_commands_on, trailing_mode)
        self._deliver_text(text)

    def _finish_formatting(
        self, text: str, pro: bool, voice_commands_on: bool, trailing_mode: str | None
    ) -> str:
        """Code dictation or cleanup, spoken punctuation, smart formatting,
        replacements, snippets and a trailing "all caps"-style command. Shared
        by normal dictation and Try harder, so a redo is formatted the same."""
        if text and pro and self._option("code", hotkey_settings.get_code_dictation_enabled()):
            # Code is not prose: no capitalizing, no full stops, no filler cleanup.
            text = code_dictation.to_code(text)
        else:
            if text and self._option("cleanup", hotkey_settings.get_cleanup_enabled()):
                text = clean_transcript(text)
            if text:
                text = apply_short_forms(text)
            if text and voice_commands_on:
                text = apply_voice_commands(text)
            smart_on = self._option("smart", hotkey_settings.get_smart_formatting_enabled())
            if text and pro and smart_on:
                text = smart_format.smart_format(text)
            if text and self._option("period", True) is False:
                # Chat mode: no full stop at the end of a one-sentence message.
                text = modes.drop_final_period(text)
        before_fixes = text
        if text:
            text = replacements.apply_replacements(text)
        if text:
            packs = getattr(self, "_recording_profile", {}).get("packs")
            text = term_packs.correct_text(
                text,
                hotkey_settings.correction_terms(packs),
                hotkey_settings.correction_fuzzy_terms(packs),
            )
        # Words your lists and learned words fixed, counted once it is typed.
        self._auto_fixed = fix_stats.changed_words(before_fixes or "", text or "")
        if text and hotkey_settings.get_spoken_formats_enabled():
            packs = getattr(self, "_recording_profile", {}).get("packs")
            text = spoken_formats.apply_spoken_formats(
                text, hotkey_settings.get_enabled_packs() if packs is None else packs
            )
        if text and hotkey_settings.get_arabic_terms_enabled():
            text = arabic_terms.apply_arabic_terms(text)
        if text and pro:
            before = text
            text = snippets.expand_snippet(text)
            if text != before:
                firstrun.feature("snippets")
        if text and trailing_mode:
            text = apply_transform(text, trailing_mode)
        return text

    # -- Try harder (core/redo.py) ------------------------------------------

    def _on_redo_key(self, event) -> bool:  # noqa: ANN001
        """Runs on the keyboard hook's thread. Takes the key only while a redo
        is possible; the rest of the time it reaches the app as usual."""
        if not self._redo_armed and not self._redo_key_down:
            if (
                event.event_type == "down"
                and 0 < time.monotonic() - self._last_typed_at < LATE_HINT_SEC
            ):
                # Too late to redo: let the key through, but say why nothing
                # happens instead of failing silently.
                self._hotkey_bridge.redo_too_late.emit()
            return True
        if event.event_type == "down":
            if not self._redo_key_down:
                self._redo_key_down = True
                self._hotkey_bridge.redo_requested.emit()
            return False
        self._redo_key_down = False
        return False

    def _on_ask_key_event(self, event) -> bool:  # noqa: ANN001
        """Runs on the keyboard hook's thread; the key never reaches the app."""
        if event.event_type == "down":
            self._hotkey_bridge.ask_press_requested.emit()
        else:
            self._hotkey_bridge.ask_release_requested.emit()
        return False

    def _on_translate_key_event(self, event) -> bool:  # noqa: ANN001
        """Runs on the keyboard hook's thread; the key never reaches the app."""
        if event.event_type == "down":
            self._hotkey_bridge.translate_press_requested.emit()
        else:
            self._hotkey_bridge.translate_release_requested.emit()
        return False

    def _on_hands_free_key_event(self, event) -> bool:  # noqa: ANN001
        if event.event_type == "down":
            self._hotkey_bridge.hands_free_requested.emit()
        return False

    def _redo_too_late(self) -> None:
        if self._indicator.isVisible():
            return
        key = hotkey_settings.get_redo_hotkey().upper()
        self._indicator.flash_error(
            f"Too late to redo. Press {key} within {REDO_WINDOW_SEC // 60} min of dictating", 3000
        )

    def _set_redo(self, redo: dict | None) -> None:
        self._redo = redo
        self._redo_armed = redo is not None
        if redo is None:
            self._redo_expiry_timer.stop()
        else:
            self._redo_expiry_timer.start(REDO_WINDOW_SEC * 1000)

    def _clear_redo(self) -> None:
        self._set_redo(None)
        self._last_audio = None

    def _try_harder(self) -> None:
        redo = self._redo
        if redo is None or time.monotonic() - redo["at"] > REDO_WINDOW_SEC:
            self._clear_redo()
            self._indicator.flash_error("Nothing to redo")
            return
        if self._redo_worker is not None and self._redo_worker.isRunning():
            return
        if foreground_window_handle() != redo["hwnd"] or self._last_typed_text != redo["typed"]:
            self._clear_redo()
            self._indicator.flash_error("Can't redo, the text or window changed")
            return
        downloaded = {
            size for size, _ in hotkey_settings.AVAILABLE_MODEL_SIZES if is_model_downloaded(size)
        }
        current = self._loaded_model_size
        size, bigger = pick_redo_model(current, hotkey_license.is_pro(), downloaded)
        if not bigger:
            # No bigger model to use: the model already loaded runs again in
            # careful mode (core/redo.py), so nothing new has to load.
            cached = (current, self.transcriber) if self.transcriber is not None else None
        else:
            cached = (
                self._redo_model if self._redo_model and self._redo_model[0] == size else None
            )
        firstrun.feature("try_harder")
        fix_stats.record("redo")
        language, prompt, task = redo["params"]
        self._indicator.show_status("redo")
        self._set_status("Trying harder...", "transcribing")
        worker = TranscribeThread(
            cached[1] if cached else None,
            redo["audio"],
            language,
            prompt,
            task,
            beam_size=CAREFUL_BEAM_SIZE,
            load_size=None if cached else size,
        )
        worker.loaded.connect(lambda model: setattr(self, "_redo_model", (size, model)))
        worker.done.connect(lambda text: self._on_redo_done(redo, size, text, bigger))
        worker.failed.connect(self._on_redo_failed)
        self._redo_worker = worker
        worker.start()

    def _on_redo_done(self, redo: dict, size: str, raw: str, bigger: bool = True) -> None:
        self._redo_model_timer.start(5 * 60 * 1000)
        if self._redo is not redo:
            # A new dictation started meanwhile; this result is stale.
            return
        saved_profile = self._recording_profile
        self._recording_profile = redo["profile"]
        try:
            voice_commands_on = self._option(
                "voice_commands", hotkey_settings.get_voice_commands_enabled()
            )
            text = raw
            if text and hotkey_settings.get_send_it_enabled():
                text = split_trailing_send(text) or text
            if text and voice_commands_on:
                text = apply_trailing_replace(text) or text
            trailing_mode = None
            if text and voice_commands_on:
                split = split_trailing_transform(text)
                if split:
                    text, trailing_mode = split
            new = self._finish_formatting(
                text, hotkey_license.is_pro(), voice_commands_on, trailing_mode
            )
        finally:
            self._recording_profile = saved_profile

        old = redo["typed"]
        name = next(
            (n for s, n in hotkey_settings.AVAILABLE_MODEL_SIZES if s == size), size
        ).split(":", 1)[-1].split(",")[0].strip()
        if not bigger:
            name += ", careful mode"
        self._clear_redo()
        if not new or new == old:
            self._set_status("Try harder found the same words", "ready")
            self._indicator.flash_success("Same result")
            return
        if foreground_window_handle() != redo["hwnd"] or self._last_typed_text != old:
            self._set_status("Try harder: the text or window changed", "error")
            self._indicator.flash_error("Can't redo, the text or window changed")
            return
        backspaces, to_type = compute_rewrite(old, new)
        typing_delay = hotkey_settings.get_typing_delay_ms() / 1000
        self._last_typed_text = new

        def _retype() -> None:
            with self._typing_lock:
                try:
                    for _ in range(backspaces):
                        keyboard.send("backspace")
                    if to_type:
                        keyboard.write(to_type, delay=typing_delay)
                except Exception:  # noqa: BLE001
                    pass

        threading.Thread(target=_retype, daemon=True).start()
        self._learn_from(old, new, "Try harder")
        history.replace_last_text(old, new)
        self._refresh_history_feed()
        self.transcript_area.append(f"[tried harder with {name}] {new}")
        self._set_status(f"Retyped with {name}", "ready")
        self._indicator.flash_success(f"Fixed with {name}", 1400)

    def _on_redo_failed(self, message: str) -> None:
        self._set_status(f"Try harder failed: {message}", "error")
        self._indicator.flash_error("Try harder failed")

    # -- learning your words (core/learned_words.py) --------------------------

    _LEARN_CHECK_MS = 2500
    _LEARN_WATCH_SEC = 120

    def _start_learning_watch(self, text: str, hwnd) -> None:  # noqa: ANN001
        """Typing finished: note the box as VoxScribe left it, then look again
        every few seconds while that window keeps the focus. A word fixed by
        hand in between is learned. The box's text stays in memory only."""
        self._stop_learning_watch()
        if not text.strip() or not learned_words.get_enabled():
            return
        self._learn_watch = {
            "text": text,
            "hwnd": hwnd if hwnd is not None else foreground_window_handle(),
            "started": time.monotonic(),
            "base": None,
            "from": 0,
            "last": None,
            "learned": None,
            "pending": None,
            "reading": False,
        }
        self._read_box(self._learn_watch)
        self._learn_timer.start()

    def _stop_learning_watch(self) -> None:
        self._learn_watch = None
        self._learn_timer.stop()

    def _check_learning_watch(self) -> None:
        watch = self._learn_watch
        if watch is None:
            self._learn_timer.stop()
            return
        if (
            time.monotonic() - watch["started"] > self._LEARN_WATCH_SEC
            or foreground_window_handle() != watch["hwnd"]
        ):
            # Leaving the window counts as done typing: keep a fix seen last.
            pending = watch.get("pending")
            self._stop_learning_watch()
            if pending is not None and pending != watch["learned"]:
                fix_stats.record("hand")
                self._remember_fix(pending)
            return
        if self._typing_lock.locked():
            # VoxScribe itself is typing there right now.
            return
        self._read_box(watch)

    def _read_box(self, watch: dict) -> None:
        if watch["reading"]:
            return
        watch["reading"] = True

        def _read() -> None:
            self._hotkey_bridge.box_read.emit(watch, focused_text.focused_text())

        threading.Thread(target=_read, daemon=True).start()

    def _on_box_read(self, watch: dict, text) -> None:  # noqa: ANN001
        watch["reading"] = False
        if watch is not self._learn_watch or text is None:
            return
        if watch["base"] is None:
            # The box once the dictation is in it. Until the typed words show
            # up (a slow app may still be taking them), keep looking.
            start = text.rfind(watch["text"])
            if start >= 0:
                watch["base"], watch["from"], watch["last"] = text, start, text
            return
        if text != watch["last"]:
            # Still being typed: note what it would teach, learn nothing yet.
            # A box read mid-word once taught "ABK" -> "ApK".
            watch["last"] = text
            watch["pending"] = learned_words.find_fix(watch["base"], text, watch["from"])
            return
        # Unchanged since the last look (2.5 s): the fix is finished.
        fix = watch.get("pending")
        watch["pending"] = None
        if fix is not None and fix != watch["learned"]:
            watch["learned"] = fix
            fix_stats.record("hand")
            self._remember_fix(fix)

    def _learn_from(self, old: str, new: str, source: str) -> None:
        """A word VoxScribe itself changed (Try harder) is learned too, when it
        is a clear spelling fix: you pressed the key because it was wrong."""
        if not learned_words.get_enabled():
            return
        fix = learned_words.find_fix(old, new)
        if fix is None:
            return
        if self._learn_watch is not None:
            self._learn_watch["learned"] = fix
        self._remember_fix(fix)

    def _remember_fix(self, fix) -> None:  # noqa: ANN001
        learned = learned_words.remember(fix)
        if learned is None:
            self._set_status(f'Forgot the learned fix for "{fix.fixed}"', "ready")
        else:
            self._set_status(
                f'Learned: "{learned.heard}" is typed as "{learned.fixed}" from now on', "ready"
            )
            self._indicator.flash_success(f"Learned {learned.fixed}", 1600)
            firstrun.feature("learned_word")
            fix_stats.record("learned")
        self._refresh_my_words()

    # How long a half-filled template waits for the next answer before it is dropped.
    _TEMPLATE_TIMEOUT_SEC = 120

    def _handle_template_turn(self, text: str) -> bool:
        """Pro. Starts a spoken template, or takes the next answer for one in
        progress. Returns True when the utterance was consumed by a template."""
        session = self._template_session
        if session is not None or templates.find_template(text, templates.get_templates()):
            # A template's text is built from several answers; redoing only
            # the last recording would replace all of it with one answer.
            self._last_audio = None
        if session is not None and time.monotonic() - self._template_last_turn > (
            self._TEMPLATE_TIMEOUT_SEC
        ):
            session = self._template_session = None

        if session is None:
            template = templates.find_template(text, templates.get_templates())
            if template is None:
                return False
            session = templates.TemplateSession(template)
            if session.finished:
                self._deliver_text(session.result())
                return True
            self._template_session = session
        elif session.feed(text) == "cancel":
            self._template_session = None
            self.record_button.setEnabled(True)
            self._set_import_enabled(True)
            self._indicator.hide_indicator()
            self._set_status("Template cancelled", "ready")
            return True

        self._template_last_turn = time.monotonic()
        if session.finished:
            self._template_session = None
            self._deliver_text(session.result())
            return True

        prompt = session.prompt or ""
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)
        self._set_status(f'Template "{session.name}": say {prompt}', "ready")
        self._indicator.show_status(f"Say: {prompt[:14]}")
        return True

    def _deliver_text(self, text: str) -> None:
        """Shows the finished text and types it into the focused window."""
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)

        if text and focused_is_password():
            # Never type dictation into a password box, and keep what was said
            # out of the transcript and history too. Checked again after
            # refocusing, in _type_into_focused_window.
            self.transcript_area.append("[not typed: password field]")
            self._set_status("Not typed: the box is a password field", "error")
            self._indicator.flash_error("Not typing into a password field", 2500)
            return

        inbox_note = self._inbox_session
        self._inbox_session = False
        marked = (
            unsure.mark_html(text, self._unsure_words, theme.hx("#f0a54a"))
            if text and self._unsure_words
            else None
        )
        self._unsure_words = []
        if marked is not None:
            self.transcript_area.append(marked)
        else:
            self.transcript_area.append(text if text else "[no speech recognized]")

        if text:
            # The pill stays on "Transcribing" until the text is really typed
            # (or held): _type_into_focused_window shows the check or the error.
            hotkey_settings.record_dictation(len(text.split()))
            fix_stats.record("auto", getattr(self, "_auto_fixed", 0))
            self._auto_fixed = 0
            history.add_entry(
                text, self._last_recording_duration, keep_text=library.keeps_text()
            )
            telemetry.send_dictation_used()
            if self._released_at:
                firstrun.step(
                    "first_speed",
                    once=True,
                    release_to_text=firstrun.seconds_bucket(time.monotonic() - self._released_at),
                )
            self._no_speech_streak = 0
            self._warned_silent_mic = None
            self._mic_test_button.hide()
            self._refresh_history_feed()
            if inbox_note:
                self._save_to_inbox(text)
                self._after_first_dictation()
                return
            # Simulate typing directly into whatever window currently has
            # focus (not necessarily this app -- that's the point of the
            # global hotkey). This deliberately does NOT touch the
            # clipboard, so it won't clobber anything the user has copied.
            QTimer.singleShot(150, lambda: self._type_into_focused_window(text))
            note = f"Typed into active window. {self._connection_note()}"
            if marked is not None:
                note += f" {marked.count('<span')} unsure word(s) underlined in the transcript."
            self._set_status(note, "ready")
            if hotkey_settings.get_read_back_enabled() and self._hands_free is None:
                # Never while hands-free is listening: the mic hears the
                # speakers and types the sentence a second time.
                QTimer.singleShot(700, lambda: read_aloud.speak(text))
            self._after_first_dictation()
            QTimer.singleShot(4000, self._show_tip_if_any)
        else:
            self._explain_empty_dictation()

    def _explain_empty_dictation(self) -> None:
        """Nothing to type: says which of the three reasons it was, and what to do."""
        if self._hands_free is not None:
            # A phrase that was only "um": no key was held and the mic works.
            self._set_status("No words in that", "ready")
            return
        reason = firstrun.empty_reason(self._spoken_sec, self._last_peak)
        if reason == "tap":
            # Not a failed dictation, so it does not count towards the mic test.
            firstrun.step("tap_too_short")
            self._mic_test_button.hide()
            toggle = hotkey_settings.get_talk_mode() == "toggle"
            if not self._started_by_key:
                short, text = "Too short", "Too short. Click Start, talk, then click Stop."
            elif toggle:
                short = "Talk, then press again"
                text = "Too short. Press the key, talk, then press it again."
            else:
                short = "Hold the key while you talk"
                text = "Too short. Hold the key down while you talk, then let go."
            self._set_status(text, "error")
            self._indicator.flash_error(short, 3000)
            self._press_once_button.setVisible(self._started_by_key and not toggle)
            return

        self._no_speech_streak += 1
        firstrun.step(
            "no_speech",
            level=telemetry.level_for_peak(self._last_peak),
            mic=self._last_mic_kind,
            model=self._loaded_model_size,
            language=self._last_language,
        )
        if reason == "silent" and mic_blocked_by_windows():
            self._explain_blocked_mic()
            return
        if reason == "silent":
            mic = firstrun.short_mic_name(self._last_mic_label)
            self._set_status(f"No sound from {mic}. Is it muted?", "error")
            self._indicator.flash_error("No sound from your mic", 3000)
            self._mic_test_button.show()
            self._warn_silent_mic(mic)
            return
        self._set_status("Heard sound but no words. Talk a little louder or closer.", "error")
        self._indicator.flash_error("No words heard")
        self._mic_test_button.setVisible(self._no_speech_streak >= 2)

    def _warn_silent_mic(self, mic: str) -> None:
        """Most people never see the window, only the pill, so the way to fix it is
        also in a notification. Once per mic, not on every dictation."""
        if self.isActiveWindow() or self.tray_icon is None or mic == self._warned_silent_mic:
            return
        self._warned_silent_mic = mic
        self._show_balloon(
            "No sound from your microphone",
            f"VoxScribe is using {mic}. It may be muted, or blocked in Windows Settings, "
            "Privacy, Microphone. Click to pick another one or test it.",
            QSystemTrayIcon.MessageIcon.Warning,
            8000,
            self._open_mic_test,
        )

    def _show_tip_if_any(self) -> None:
        """At most one tip a day, each once, in a notification (core/tips.py).
        A few seconds after the text is typed, so it never covers the pill."""
        if self.tray_icon is None:
            return
        today = datetime.now().strftime("%Y-%m-%d")
        pro = hotkey_license.is_pro()
        busy = (
            self.stream is not None
            or self._hands_free is not None
            or self._meeting.state == MEETING_RECORDING
            or self._startup_box is not None
        )
        sessions, _words = hotkey_settings.get_stats()
        state = tips.TipState(
            dictations=sessions,
            seconds=self._last_recording_duration,
            language=self._last_language,
            field=voice_profile.get_field(),
            pro=pro,
            voice_commands_on=hotkey_settings.get_voice_commands_enabled(),
            hands_free_left=hotkey_settings.get_feature_trials_left("hands_free"),
            translate_left=hotkey_settings.get_feature_trials_left("translate"),
            ask_left=hotkey_settings.get_feature_trials_left("ask_edit"),
            shown=hotkey_settings.get_tips_shown(),
            shown_today=hotkey_settings.get_last_tip_day() == today,
            enabled=hotkey_settings.get_tips_enabled(),
            busy=busy,
        )
        tip = tips.pick(state, self._hotkey)
        if tip is None:
            return
        hotkey_settings.mark_tip_shown(tip.id, today)
        firstrun.step("tip_shown", code=tip.id)
        self._show_balloon(
            tip.title,
            tip.text,
            QSystemTrayIcon.MessageIcon.Information,
            9000,
            lambda: self._open_tip(tip),
        )

    def _open_tip(self, tip: tips.Tip) -> None:
        firstrun.step("tip_clicked", code=tip.id)
        self._show_and_raise()
        if tip.action == "commands":
            self._switch_page(PAGE_FEATURES)
            self._turn_on_voice_commands()
        elif tip.action == "kits":
            self._switch_page(PAGE_KITS)
        elif tip.action == "hands_free":
            self._switch_page(PAGE_FEATURES)
            self._show_on_page(self._feature_buttons["Hands-free"])
        elif tip.action == "translate":
            self._switch_page(PAGE_TRANSLATE)
        elif tip.action == "ask":
            self._open_ask_key()

    def _use_press_once(self) -> None:
        hotkey_settings.set_talk_mode("toggle")
        self._press_once_button.hide()
        self._refresh_features()
        self._set_idle_status(
            f"Press {self._hotkey.upper()} to start, press it again to stop. "
            "You can change this in Settings."
        )

    def _diagnostics_text(self) -> str:
        """The local report behind the report in Settings, About."""
        try:
            device = resolve_input_device(
                hotkey_settings.get_input_device(), hotkey_settings.get_input_device_name()
            )
            names = dict(list_input_devices())
            mic = names.get(device, "auto-detect") if device is not None else "auto-detect"
        except Exception:  # noqa: BLE001
            mic = "unknown"
        lines = [
            f"Hotkey: {self._hotkey.upper()}, talk mode {hotkey_settings.get_talk_mode()}",
            f"Microphone: {mic}",
            f"Model: {hotkey_settings.get_model_size()}, GPU "
            f"{'on' if hotkey_settings.get_gpu_acceleration_enabled() else 'off'}",
            f"Model ready: {'yes' if self.transcriber is not None else 'no'}",
            f"Last recording: {self._last_recording_duration:.1f} s, "
            f"level {telemetry.level_for_peak(self._last_peak)}",
            f"Empty dictations in a row: {self._no_speech_streak}",
        ]
        return firstrun.diagnostics_text(lines)

    def _open_mic_test(self) -> None:
        """Opens Settings on the Audio page, where the "Test microphone" button is."""
        self._settings_open_section = 2
        self._open_settings_dialog()

    # -- meetings (core/meeting.py) -------------------------------------

    def _meeting_polish(self, text: str) -> str:
        """The same word fixes dictation gets, applied to each meeting line. Runs in
        the notes thread."""
        if hotkey_settings.get_cleanup_enabled():
            text = clean_transcript(text)
        text = apply_short_forms(text)
        text = replacements.apply_replacements(text)
        text = term_packs.correct_text(
            text, hotkey_settings.correction_terms(), hotkey_settings.correction_fuzzy_terms()
        )
        if hotkey_settings.get_spoken_formats_enabled():
            text = spoken_formats.apply_spoken_formats(text, hotkey_settings.get_enabled_packs())
        return text

    def _confirm_meeting_recording(self) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle("Record a meeting")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText("Tell the people in the meeting that you are recording.")
        box.setInformativeText(
            "VoxScribe records your microphone and, if you chose it, what this PC plays. "
            "Nothing leaves this PC, and the recording is deleted once the notes are saved. "
            "In some places recording other people without their agreement is not allowed."
        )
        box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
        start = box.addButton("Start recording", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(start)
        box.exec()
        return box.clickedButton() is start

    def _toggle_meeting(self) -> None:
        if self._meeting.state == MEETING_RECORDING:
            self._meeting.stop()
            return
        if self._meeting.busy:
            self._set_status("Still writing the notes of the last meeting", "error")
            return
        worker_busy = self._worker is not None and self._worker.isRunning()
        if self.stream is not None or worker_busy or self._import_active():
            self._set_status("Finish the current dictation or import first", "error")
            return
        if not self._confirm_meeting_recording():
            return
        use_loopback = hotkey_settings.get_meeting_loopback()
        error = self._meeting.start(use_loopback)
        if error:
            self._set_status(error, "error")
            return
        firstrun.feature("meeting")
        if use_loopback and not self._meeting.has_loopback:
            self._tray_notify(
                "VoxScribe",
                "Recording your microphone only: the sound this PC plays could not be captured.",
                QSystemTrayIcon.MessageIcon.Warning,
                6000,
            )

    def _on_meeting_state(self, state: str) -> None:
        recording = state == MEETING_RECORDING
        self.meeting_button.setProperty("meetingRecording", recording)
        self.meeting_button.style().unpolish(self.meeting_button)
        self.meeting_button.style().polish(self.meeting_button)
        self.meeting_button.setEnabled(state != MEETING_PROCESSING)
        label = {
            MEETING_IDLE: "Start meeting",
            MEETING_RECORDING: "Stop meeting",
            MEETING_PROCESSING: "Writing notes...",
        }[state]
        self.meeting_button.setText(label)
        action = getattr(self, "_meeting_action", None)
        if action is not None:
            action.setText(label if state != MEETING_PROCESSING else "Writing meeting notes...")
            action.setEnabled(state != MEETING_PROCESSING)
        if self.tray_icon is not None:
            tip = "VoxScribe: recording a meeting" if recording else "VoxScribe"
            self.tray_icon.setToolTip(tip)
        if recording:
            self._set_status("Recording the meeting...", "recording")
        elif state == MEETING_PROCESSING:
            self._set_status("Writing the meeting notes...", "transcribing")

    def _on_meeting_tick(self, seconds: float, you_level: float, others_level: float) -> None:
        heard = " (hearing the others)" if others_level > 0.05 else ""
        self.meeting_button.setText(f"Stop meeting  {elapsed_text(seconds)}")
        self._set_status(f"Recording the meeting {elapsed_text(seconds)}{heard}", "recording")

    def _on_meeting_progress(self, fraction: float) -> None:
        self._set_status(f"Writing the meeting notes... {int(fraction * 100)}%", "transcribing")

    def _on_meeting_saved(self, path: object) -> None:
        self._set_status(f"Meeting notes saved: {Path(path).name}", "ready")
        if self.tray_icon is not None:
            self._show_balloon(
                "VoxScribe",
                f"Meeting notes saved: {Path(path).name}. Click to open.",
                QSystemTrayIcon.MessageIcon.Information,
                8000,
                lambda: os.startfile(str(path)),  # noqa: S606 -- Windows-only app
            )

    def _on_meeting_failed(self, message: str) -> None:
        self._set_status(message, "error")
        if self.tray_icon is not None:
            self._tray_notify("VoxScribe", message, QSystemTrayIcon.MessageIcon.Warning, 8000)

    def _save_to_inbox(self, text: str) -> None:
        """Writes the dictation to the notes inbox file instead of typing it."""
        path = Path(hotkey_settings.get_inbox_path())
        try:
            saved = inbox.append_note(path, text)
        except OSError as exc:
            self._set_status(f"Could not save to the inbox: {exc}", "error")
            self._indicator.flash_error("Could not save to the inbox", 2500)
            return
        if saved:
            self._set_status(f"Saved to {path.name}. {self._connection_note()}", "ready")
            self._indicator.flash_success("Saved to inbox")

    def _after_first_dictation(self) -> None:
        """Asks once, after a dictation worked, whether to start with Windows."""
        if hotkey_settings.get_startup_prompt_done():
            return
        if hotkey_settings.get_auto_start():
            hotkey_settings.set_startup_prompt_done()
            return
        QTimer.singleShot(2500, self._ask_start_with_windows)

    def _ask_start_with_windows(self) -> None:
        if hotkey_settings.get_startup_prompt_done() or self._startup_box is not None:
            return
        if self.stream is not None:  # dictating again: ask next time
            return
        box = QMessageBox(self)
        box.setWindowTitle("VoxScribe")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("Start VoxScribe when Windows starts?")
        box.setInformativeText(
            "It runs quietly in the tray, so your hotkey works as soon as you sign in. "
            "You can change this any time in Settings, General."
        )
        box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
        yes = box.addButton("Yes, start it", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(yes)
        box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self._startup_box = box

        def _answered() -> None:
            hotkey_settings.set_startup_prompt_done()
            self._startup_box = None
            if box.clickedButton() is yes and store.is_store():
                self._open_windows_startup_settings()
            elif box.clickedButton() is yes:
                try:
                    hotkey_settings.set_auto_start(True)
                    self._set_status("VoxScribe will now start with Windows.", "ready")
                except OSError as exc:
                    self._set_status(f"Couldn't update the startup setting: {exc}", "error")
            box.deleteLater()

        box.finished.connect(lambda _result: _answered())
        box.open()

    def _open_windows_startup_settings(self) -> None:
        """The Store copy cannot flip this switch itself (core/store.py)."""
        QDesktopServices.openUrl(QUrl("ms-settings:startupapps"))
        self._set_status("Turn on VoxScribe in the Windows list that opened.", "ready")

    def _connection_note(self) -> str:
        """The "0 connections" line: proof, after each dictation, that the speech
        stayed on this PC. Counts every outside connection VoxScribe tried since
        the key was pressed (the network log, core/network_guard.py)."""
        started = getattr(self, "_dictation_started_at", None)
        if started is None:
            return ""
        count = network_guard.count_since(started)
        if count == 0:
            return "0 connections made."
        plural = "s" if count != 1 else ""
        return f"{count} connection{plural} tried (see Connection log in Settings)."

    def _open_connection_log(self, parent: QWidget) -> None:
        """Shows every outside connection VoxScribe has tried, newest first."""
        log_dialog = QDialog(parent)
        log_dialog.setWindowTitle("Connection log")
        log_dialog.setStyleSheet(SETTINGS_DIALOG_STYLESHEET)
        log_dialog.resize(520, 360)
        log_layout = QVBoxLayout(log_dialog)

        view = QTextEdit()
        view.setReadOnly(True)
        log_layout.addWidget(view)

        def refresh() -> None:
            entries = network_guard.recent(200)
            view.setPlainText(
                "\n".join(
                    f"{datetime.fromtimestamp(e.when):%Y-%m-%d %H:%M:%S}  "
                    f"{'BLOCKED' if e.blocked else 'allowed'}  {e.host}"
                    for e in entries
                )
                or "No outside connections have been made."
            )

        refresh()
        buttons = QHBoxLayout()
        clear_button = QPushButton("Clear log")
        close_button = QPushButton("Close")
        clear_button.setObjectName("ghostButton")
        close_button.setObjectName("secondaryButton")
        for button in (clear_button, close_button):
            button.setCursor(Qt.PointingHandCursor)
        buttons.addWidget(clear_button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        log_layout.addLayout(buttons)
        clear_button.clicked.connect(lambda: (network_guard.clear_log(), refresh()))
        close_button.clicked.connect(log_dialog.accept)
        log_dialog.exec()

    def _switch_page(self, index: int) -> None:
        if getattr(self, "_settings_close", None) is not None:
            # Leaving an open Settings page through the sidebar asks first
            # when there are unsaved edits, then closes it.
            leave = getattr(self, "_settings_leave", None)
            if leave is not None and not leave():
                for btn in self._nav_buttons.values():
                    btn.setChecked(False)
                self._settings_nav_button.setChecked(True)
                return
            self._settings_close(False)
        self._pages.setCurrentIndex(index)
        for i, btn in self._nav_buttons.items():
            btn.setChecked(i == index)
        if index == PAGE_DICTATION:
            self._refresh_mode_box()
        if index in (PAGE_DICTATION, PAGE_FEATURES):
            self._refresh_features()
        if index == PAGE_INSIGHTS:
            self._refresh_insights(from_zero=True)
        if index == PAGE_WORDS:
            self._refresh_my_words()
        if index == PAGE_LIBRARY:
            self._refresh_library()
        if index == PAGE_ASSISTANT:
            self._refresh_assistant_page()
        if index == PAGE_TRANSLATE:
            self._refresh_translate_page()
        if index == PAGE_KITS:
            self._refresh_kits_page()

    # -- recent file and link transcripts ----------------------------------

    def _refresh_recent(self) -> None:
        layout = self._recent_layout
        while layout.count() > 1:  # everything but the closing stretch
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        entries = file_library.recent(30)
        self._recent_clear_button.setVisible(bool(entries))
        if not entries:
            empty = QLabel(
                "Transcripts of imported files and links show up here, so you can open "
                "them again later."
            )
            empty.setObjectName("historyEmpty")
            empty.setWordWrap(True)
            layout.insertWidget(0, empty)
            return
        for entry in entries:
            row = QWidget()
            row.setObjectName("historyItem")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(8, 6, 8, 6)
            row_layout.setSpacing(10)
            text_box = QVBoxLayout()
            text_box.setSpacing(1)
            title = QLabel(entry.title)
            title.setObjectName("historyText")
            title.setToolTip(entry.source)
            text_box.addWidget(title)
            meta = QLabel(
                f"{entry.label}  ·  {file_library.when(entry)}  ·  "
                f"{entry.words:,} words"
            )
            meta.setObjectName("historyTime")
            text_box.addWidget(meta)
            row_layout.addLayout(text_box, stretch=1)
            for caption, name, handler in (
                ("Open", "secondaryButton", lambda _=False, e=entry.id: self._open_recent(e)),
                ("Delete", "ghostButton", lambda _=False, e=entry.id: self._delete_recent(e)),
            ):
                button = QPushButton(caption)
                button.setObjectName(name)
                button.setFixedHeight(28)
                button.setStyleSheet("padding: 3px 14px;")
                button.setCursor(Qt.PointingHandCursor)
                button.clicked.connect(handler)
                row_layout.addWidget(button)
            layout.insertWidget(layout.count() - 1, row)

    def _open_recent(self, entry_id: str) -> None:
        entry = file_library.get(entry_id)
        if entry is None:
            self._refresh_recent()
            return
        note = (
            "(the site's own captions, may contain mistakes) "
            if entry.kind == file_library.KIND_CAPTIONS
            else ""
        )
        self.files_area.setPlainText(f"[{entry.title}] {note}{entry.text}")
        self._set_status(f"Opened {entry.title}", "ready")

    def _delete_recent(self, entry_id: str) -> None:
        file_library.delete(entry_id)
        self._refresh_recent()

    def _clear_recent(self) -> None:
        if self._ask_link_question(
            "Clear recent transcripts?",
            "This removes every saved file and link transcript from this list.",
            "Files you saved yourself, and .srt files, are not touched. This cannot "
            "be undone.",
            "Clear all",
        ):
            file_library.clear()
            self._refresh_recent()

    def _show_files_page(self) -> None:
        if self._pages.currentIndex() != PAGE_FILES:
            self._switch_page(PAGE_FILES)

    def _build_insights_page(self) -> None:
        self._insights_page = InsightsPage()
        self._pages.addWidget(self._insights_page)

    # -- Library: everything you said or imported (core/library.py) --------

    _LIBRARY_SHOWN = 150

    def _build_library_page(self) -> None:
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(36, 26, 36, 22)
        page.setSpacing(10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        scroll.setWidget(content)
        self._pages.addWidget(scroll)

        hero = QWidget()
        hero.setObjectName("heroBanner")
        hero.setFixedHeight(84)
        hero_text = QVBoxLayout(hero)
        hero_text.setContentsMargins(24, 10, 18, 10)
        hero_text.setSpacing(2)
        hero_text.addStretch(1)
        hero_title = QLabel("Library")
        hero_title.setObjectName("heroTitle")
        hero_text.addWidget(hero_title)
        hero_subtitle = QLabel(
            "Everything you dictated, imported or saved to notes, in one place. "
            "Search it all. Kept on this PC."
        )
        hero_subtitle.setObjectName("heroSubtitle")
        hero_text.addWidget(hero_subtitle)
        hero_text.addStretch(1)
        page.addWidget(hero)

        self._library_search = QLineEdit()
        self._library_search.setObjectName("librarySearch")
        self._library_search.setPlaceholderText("Search everything you said, imported or noted")
        self._library_search.setClearButtonEnabled(True)
        self._library_search.setMinimumHeight(40)
        self._library_search_timer = QTimer(self)
        self._library_search_timer.setSingleShot(True)
        self._library_search_timer.setInterval(180)
        self._library_search_timer.timeout.connect(self._show_library_results)
        self._library_search.textChanged.connect(lambda _: self._library_search_timer.start())
        page.addWidget(self._library_search)

        self._library_kind: str | None = None
        self._library_since: int | None = None

        def _chips(choices, on_pick) -> tuple[QHBoxLayout, dict]:  # noqa: ANN001
            row = QHBoxLayout()
            row.setSpacing(6)
            group = QButtonGroup(self)
            group.setExclusive(True)
            buttons = {}
            for value, label in choices:
                button = QPushButton(label)
                button.setCheckable(True)
                button.setCursor(Qt.PointingHandCursor)
                button.setFixedHeight(30)
                button.setStyleSheet(self._FIELD_CHIP_STYLE)
                button.clicked.connect(lambda _=False, v=value: on_pick(v))
                group.addButton(button)
                row.addWidget(button)
                buttons[value] = button
            buttons[choices[0][0]].setChecked(True)
            return row, buttons

        def _pick_kind(value) -> None:  # noqa: ANN001
            self._library_kind = value
            self._show_library_results()

        def _pick_since(value) -> None:  # noqa: ANN001
            self._library_since = value
            self._show_library_results()

        filters = QHBoxLayout()
        kind_row, _ = _chips(library.FILTERS, _pick_kind)
        since_row, _ = _chips(library.SINCE, _pick_since)
        filters.addLayout(kind_row)
        filters.addStretch(1)
        filters.addLayout(since_row)
        page.addLayout(filters)

        results_header = QHBoxLayout()
        self._library_count = QLabel("")
        self._library_count.setObjectName("transcriptCaption")
        results_header.addWidget(self._library_count)
        results_header.addStretch(1)
        keep_label = QLabel("Keep dictations and file transcripts:")
        keep_label.setObjectName("historyTime")
        results_header.addWidget(keep_label)
        keep_row, self._keep_buttons = _chips(library.KEEP_CHOICES, self._set_library_keep)
        results_header.addLayout(keep_row)
        page.addLayout(results_header)

        results_scroll = QScrollArea()
        results_scroll.setObjectName("historyScroll")
        results_scroll.setWidgetResizable(True)
        results_scroll.setFrameShape(QScrollArea.NoFrame)
        results_scroll.setMinimumHeight(260)
        results_content = QWidget()
        self._library_layout = QVBoxLayout(results_content)
        self._library_layout.setContentsMargins(0, 0, 0, 0)
        self._library_layout.setSpacing(0)
        self._library_layout.addStretch(1)
        results_scroll.setWidget(results_content)
        page.addWidget(results_scroll, stretch=2)

        detail_header = QHBoxLayout()
        detail_header.setSpacing(8)
        self._library_detail_title = QLabel("OPEN AN ITEM TO READ IT HERE")
        self._library_detail_title.setObjectName("transcriptCaption")
        detail_header.addWidget(self._library_detail_title, stretch=1)
        self._library_buttons: list[QPushButton] = []
        for caption, name, handler in (
            ("Summarize", "secondaryButton", self._summarize_library_item),
            ("Save", "secondaryButton", lambda: self._save_area(self.library_area)),
            ("Copy", "secondaryButton", lambda: self._copy_area(self.library_area)),
            ("Delete", "ghostButton", self._delete_library_item),
        ):
            button = QPushButton(caption)
            button.setObjectName(name)
            button.setFixedHeight(32)
            button.setCursor(Qt.PointingHandCursor)
            button.setEnabled(False)
            button.clicked.connect(handler)
            detail_header.addWidget(button)
            self._library_buttons.append(button)
        page.addLayout(detail_header)
        self.library_area = QTextEdit()
        self.library_area.setObjectName("transcriptArea")
        self.library_area.setReadOnly(True)
        self.library_area.setMinimumHeight(180)
        self.library_area.setPlaceholderText("Pick something from the list above.")
        page.addWidget(self.library_area, stretch=1)
        self._library_open = None
        self._library_items: list = []

    def _refresh_library(self) -> None:
        """Reloads everything from disk and shows the current search."""
        if not hasattr(self, "_library_layout"):
            return
        keep = library.get_keep_days()
        for value, button in self._keep_buttons.items():
            button.setChecked(value == keep)
        self._library_items = library.all_items()
        self._show_library_results()

    def _show_library_results(self) -> None:
        query = self._library_search.text()
        found = library.search(
            self._library_items, query, self._library_kind, self._library_since
        )
        layout = self._library_layout
        while layout.count() > 1:
            widget = layout.takeAt(0).widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        total = len(self._library_items)
        if not total:
            self._library_count.setText("NOTHING KEPT YET")
        elif len(found) == total:
            self._library_count.setText(f"{total:,} ITEMS")
        else:
            self._library_count.setText(f"{len(found):,} OF {total:,} ITEMS")
        if not found:
            empty = QLabel(
                "Nothing matches. Try fewer words or another filter."
                if total
                else "Your dictations, imported files and links, inbox notes and meeting "
                "notes show up here once there are some."
            )
            empty.setObjectName("historyEmpty")
            empty.setWordWrap(True)
            layout.insertWidget(0, empty)
            return
        for item in found[: self._LIBRARY_SHOWN]:
            row = QWidget()
            row.setObjectName("historyItem")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(8, 6, 8, 6)
            row_layout.setSpacing(10)
            text_box = QVBoxLayout()
            text_box.setSpacing(1)
            title = QLabel(item.title)
            title.setObjectName("historyText")
            title.setToolTip(item.source or item.title)
            text_box.addWidget(title)
            if query.strip() and item.kind not in (library.KIND_DICTATION, library.KIND_INBOX):
                # Where the words were found, for anything longer than its title.
                found_in = QLabel(library.snippet(item, query, 150))
                found_in.setObjectName("historyTime")
                text_box.addWidget(found_in)
            meta = QLabel(f"{item.label}  ·  {library.when(item)}  ·  {item.words:,} words")
            meta.setObjectName("historyTime")
            text_box.addWidget(meta)
            row_layout.addLayout(text_box, stretch=1)
            open_button = QPushButton("Open")
            open_button.setObjectName("secondaryButton")
            open_button.setFixedHeight(28)
            open_button.setStyleSheet("padding: 3px 14px;")
            open_button.setCursor(Qt.PointingHandCursor)
            open_button.clicked.connect(lambda _=False, i=item: self._open_library_item(i))
            row_layout.addWidget(open_button)
            layout.insertWidget(layout.count() - 1, row)
        if len(found) > self._LIBRARY_SHOWN:
            more = QLabel(
                f"Showing the newest {self._LIBRARY_SHOWN}. Search to find older ones."
            )
            more.setObjectName("historyEmpty")
            layout.insertWidget(layout.count() - 1, more)

    def _open_library_item(self, item) -> None:  # noqa: ANN001
        self._library_open = item
        self._library_detail_title.setText(
            f"{item.label.upper()}  ·  {library.when(item).upper()}"
        )
        self.library_area.setPlainText(item.text)
        for button in self._library_buttons:
            button.setEnabled(True)
        self._library_buttons[-1].setVisible(item.deletable)

    def _close_library_item(self) -> None:
        self._library_open = None
        self._library_detail_title.setText("OPEN AN ITEM TO READ IT HERE")
        self.library_area.clear()
        for button in self._library_buttons:
            button.setEnabled(False)

    def _delete_library_item(self) -> None:
        item = self._library_open
        if item is None or not item.deletable:
            return
        what = "dictation" if item.kind == library.KIND_DICTATION else "transcript"
        if not self._ask_link_question(
            f"Delete this {what}?",
            "It is removed from the Library and from this PC.",
            "Insights keeps counting it. This cannot be undone.",
            "Delete",
        ):
            return
        library.delete(item)
        self._close_library_item()
        self._refresh_library()
        self._refresh_recent()
        self._refresh_history_feed()

    def _summarize_library_item(self) -> None:
        """Summaries live on the Files page; the item goes there and is summarized."""
        item = self._library_open
        if item is None:
            return
        self.files_area.setPlainText(f"[{item.title}] {item.text}")
        self._switch_page(PAGE_FILES)
        self.summarize_transcript()

    def _set_library_keep(self, days) -> None:  # noqa: ANN001
        old = library.get_keep_days()
        if days == old:
            return
        shorter = days is not None and (old is None or days < old)
        if shorter:
            what = (
                "Nothing you dictate or import will be kept from now on, and everything "
                "kept so far is removed."
                if days == library.KEEP_OFF
                else f"Dictations and file transcripts older than {days} days are removed now, "
                "and from then on."
            )
            if not self._ask_link_question(
                "Keep less?",
                what,
                "Insights keeps its counts. Inbox and meeting notes are your own files and "
                "are never removed. This cannot be undone.",
                "Keep less",
            ):
                for value, button in self._keep_buttons.items():
                    button.setChecked(value == old)
                return
        library.set_keep_days(days)
        gone = library.apply_retention()
        self._close_library_item()
        self._refresh_library()
        self._refresh_recent()
        self._refresh_history_feed()
        if gone:
            self._set_status(f"Removed {gone} old item{'s' if gone != 1 else ''}", "ready")

    # -- My words: your field, learned fixes and word lists ----------------

    _FIELD_CHIP_STYLE = (
        "QPushButton { background: #1b1d27; color: #c9cbd6; border: 1px solid #2b2e3b;"
        " border-radius: 9px; padding: 6px 14px; font-size: 12px; font-weight: 600; }"
        "QPushButton:hover { background: #22242f; }"
        "QPushButton:checked { background: #173b2b; color: #eceef4; border: 1px solid #3ecf8e; }"
    )

    def _build_words_page(self) -> None:
        """Everything about how VoxScribe spells for you in one place: the
        field you write in (core/voice_profile.py), the fixes it learned from
        you (core/learned_words.py) and a summary of your word lists."""
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(36, 26, 36, 22)
        page.setSpacing(12)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        scroll.setWidget(content)
        self._pages.addWidget(scroll)

        hero = QWidget()
        hero.setObjectName("heroBanner")
        hero.setFixedHeight(84)
        hero_text = QVBoxLayout(hero)
        hero_text.setContentsMargins(24, 10, 18, 10)
        hero_text.setSpacing(2)
        hero_text.addStretch(1)
        hero_title = QLabel("My words")
        hero_title.setObjectName("heroTitle")
        hero_text.addWidget(hero_title)
        hero_subtitle = QLabel(
            "How VoxScribe spells for you. It learns from your fixes, and everything "
            "here stays on this PC."
        )
        hero_subtitle.setObjectName("heroSubtitle")
        hero_text.addWidget(hero_subtitle)
        hero_text.addStretch(1)
        page.addWidget(hero)

        def _caption(text: str) -> QLabel:
            label = QLabel(text)
            label.setObjectName("transcriptCaption")
            return label

        page.addSpacing(4)
        def _chip_row(title: str, choices, on_pick) -> tuple[dict[str, QPushButton], QLabel]:  # noqa: ANN001
            page.addWidget(_caption(title))
            row = QHBoxLayout()
            row.setSpacing(8)
            buttons: dict[str, QPushButton] = {}
            group = QButtonGroup(self)
            group.setExclusive(True)
            for choice in choices:
                button = QPushButton(choice.label)
                button.setCheckable(True)
                button.setCursor(Qt.PointingHandCursor)
                button.setMinimumHeight(34)
                button.setStyleSheet(self._FIELD_CHIP_STYLE)
                button.setToolTip(choice.hint)
                button.clicked.connect(lambda _=False, c=choice.id: on_pick(c))
                group.addButton(button)
                row.addWidget(button)
                buttons[choice.id] = button
            row.addStretch(1)
            page.addLayout(row)
            hint = QLabel("")
            hint.setObjectName("historyTime")
            hint.setWordWrap(True)
            page.addWidget(hint)
            return buttons, hint

        self._field_buttons, self._field_hint = _chip_row(
            "WHAT YOU MOSTLY WRITE", voice_profile.FIELDS, self._apply_voice_field
        )
        page.addSpacing(4)
        self._app_buttons, self._app_hint = _chip_row(
            "WHERE YOU WRITE MOST", voice_profile.APPS, self._apply_voice_app
        )

        page.addSpacing(10)
        learned_header = QHBoxLayout()
        learned_header.addWidget(_caption("LEARNED FROM YOUR FIXES"))
        self._learned_count = QLabel("")
        self._learned_count.setObjectName("historyTime")
        learned_header.addWidget(self._learned_count)
        learned_header.addStretch(1)
        self._learn_toggle = QCheckBox("Learn from my fixes")
        self._learn_toggle.setCursor(Qt.PointingHandCursor)
        self._learn_toggle.toggled.connect(self._set_learning_enabled)
        learned_header.addWidget(self._learn_toggle)
        self._learned_clear_button = QPushButton("Clear all")
        self._learned_clear_button.setObjectName("ghostButton")
        self._learned_clear_button.setFixedHeight(28)
        self._learned_clear_button.setCursor(Qt.PointingHandCursor)
        self._learned_clear_button.clicked.connect(self._clear_learned)
        learned_header.addWidget(self._learned_clear_button)
        page.addLayout(learned_header)
        learned_scroll = QScrollArea()
        learned_scroll.setObjectName("historyScroll")
        learned_scroll.setWidgetResizable(True)
        learned_scroll.setFrameShape(QScrollArea.NoFrame)
        learned_scroll.setMinimumHeight(180)
        learned_content = QWidget()
        self._learned_layout = QVBoxLayout(learned_content)
        self._learned_layout.setContentsMargins(0, 0, 0, 0)
        self._learned_layout.setSpacing(0)
        self._learned_layout.addStretch(1)
        learned_scroll.setWidget(learned_content)
        page.addWidget(learned_scroll, stretch=1)

        page.addSpacing(10)
        page.addWidget(_caption("YOUR WORD LISTS"))
        self._word_lists_summary = QLabel("")
        self._word_lists_summary.setObjectName("historyText")
        self._word_lists_summary.setWordWrap(True)
        self._word_lists_summary.setTextFormat(Qt.RichText)
        self._word_lists_summary.setToolTip("Click a name to open it in Settings")
        self._word_lists_summary.linkActivated.connect(
            lambda name: QTimer.singleShot(0, lambda: self._open_word_list(name))
        )
        page.addWidget(self._word_lists_summary)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        teach_button = QPushButton("Teach VoxScribe your voice")
        teach_button.setObjectName("secondaryButton")
        teach_button.setToolTip(
            "Read a few sentences aloud. VoxScribe finds the words it mishears in your "
            "voice and fixes them from then on."
        )
        teach_button.clicked.connect(self._teach_from_words_page)
        edit_button = QPushButton("Edit word lists in Settings")
        edit_button.setObjectName("ghostButton")
        edit_button.clicked.connect(self._open_text_settings)
        for button in (teach_button, edit_button):
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedHeight(34)
            actions.addWidget(button)
        actions.addStretch(1)
        page.addLayout(actions)

    def _run_download(self, title: str, question: str, work, on_done, on_cancel=None) -> None:  # noqa: ANN001
        """Asks first, then runs `work(progress_callback)` on a thread behind a
        progress dialog. Used by the GPU libraries and the speech models."""

        def _cancel() -> None:
            if on_cancel is not None:
                on_cancel()

        if hotkey_settings.get_offline_mode_enabled():
            _tell(
                self,
                "Offline mode is on",
                "Offline mode blocks downloads. Turn it off in Settings, download, "
                "then turn it back on.",
            )
            _cancel()
            return
        if not _ask_yes(self, title, question):
            _cancel()
            return
        thread = DownloadThread(work, self)
        window = DownloadDialog(title.rstrip("?"), SETTINGS_DIALOG_STYLESHEET, thread, self)
        window.show()

        def _finished(error: str | None) -> None:
            window.finish()
            window.deleteLater()
            if error:
                _cancel()
                _tell(self, title.rstrip("?"), f"Download failed: {error}")
            else:
                on_done()

        thread.done.connect(lambda: _finished(None))
        thread.failed.connect(_finished)

        def _cancelled() -> None:
            window.finish()
            window.deleteLater()
            _cancel()

        thread.cancelled.connect(_cancelled)
        thread.finished.connect(thread.deleteLater)
        self._download_thread = thread  # keep a reference while it runs
        thread.start()


    # -- The Assistant and Translate pages ---------------------------------
    # Each feature has its own page in the sidebar, like My words and the
    # Library: its key, its model and the user's own rules for it. Changes
    # apply at once, nothing waits for a Save button.

    def _new_feature_page(self, title: str, subtitle: str) -> QVBoxLayout:
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(36, 26, 36, 22)
        page.setSpacing(10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        scroll.setWidget(content)
        content.setStyleSheet(FEATURE_PAGE_STYLESHEET)
        self._pages.addWidget(scroll)
        hero = QWidget()
        hero.setObjectName("heroBanner")
        hero.setFixedHeight(84)
        hero_text = QVBoxLayout(hero)
        hero_text.setContentsMargins(24, 10, 18, 10)
        hero_text.setSpacing(2)
        hero_text.addStretch(1)
        hero_title = QLabel(title)
        hero_title.setObjectName("heroTitle")
        hero_text.addWidget(hero_title)
        hero_subtitle = QLabel(subtitle)
        hero_subtitle.setObjectName("heroSubtitle")
        hero_subtitle.setWordWrap(True)
        hero_text.addWidget(hero_subtitle)
        hero_text.addStretch(1)
        page.addWidget(hero)
        page.addSpacing(4)
        return page

    @staticmethod
    def _page_caption(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("transcriptCaption")
        return label

    @staticmethod
    def _page_hint(text: str = "") -> QLabel:
        label = QLabel(text)
        label.setObjectName("historyTime")
        label.setWordWrap(True)
        return label

    def _page_button(self, text: str, primary: bool = False) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("secondaryButton" if primary else "ghostButton")
        button.setCursor(Qt.PointingHandCursor)
        button.setFixedHeight(32)
        return button

    def _key_combo(self, current: str) -> QComboBox:
        combo = self._new_settings_combo()
        combo.addItem("Off", "")
        for key in hotkey_settings.AVAILABLE_HOTKEYS:
            if key not in hotkey_settings.HOLD_DELAY_HOTKEYS:
                combo.addItem(key.upper(), key)
        combo.setCurrentIndex(max(0, combo.findData(current)))
        return combo

    def _keys_in_use(self, leave_out: str) -> set[str]:
        """Every hold or tap key VoxScribe listens for, except `leave_out`."""
        keys = {
            "main": self._hotkey,
            "second": hotkey_settings.get_second_hotkey(),
            "inbox": hotkey_settings.get_inbox_hotkey(),
            "ask": hotkey_settings.get_ask_hotkey(),
            "translate": hotkey_settings.get_translate_hotkey(),
            "hands_free": hotkey_settings.get_hands_free_hotkey(),
            "redo": hotkey_settings.get_redo_hotkey(),
        }
        return {key for name, key in keys.items() if key and name != leave_out}

    def _set_feature_key(
        self, combo: QComboBox, name: str, label: str, getter, setter  # noqa: ANN001
    ) -> None:
        key = combo.currentData() or ""
        if key and key in self._keys_in_use(name):
            combo.blockSignals(True)
            combo.setCurrentIndex(max(0, combo.findData(getter())))
            combo.blockSignals(False)
            self._set_status(f"{key.upper()} is already used by another key", "error")
            return
        if key == getter():
            return
        setter(key)
        self._register_global_hotkey()
        if key:
            firstrun.feature(f"{name}_key")
        self._set_status(f"{label} set to {key.upper()}" if key else f"{label} off", "ready")

    def _rules_box(self, feature: str, placeholder: str) -> QVBoxLayout:
        """Your own rules for one feature, added to its built-in instructions."""
        box = QVBoxLayout()
        box.setSpacing(6)
        edit = QPlainTextEdit()
        edit.setPlaceholderText(placeholder)
        edit.setPlainText(assistant.get_instructions(feature))
        edit.setFixedHeight(96)
        box.addWidget(edit)
        row = QHBoxLayout()
        note = self._page_hint(
            "Added after VoxScribe's own rules, which still apply: numbers are always "
            f"checked before anything is typed. Up to {assistant.MAX_INSTRUCTIONS_CHARS} "
            "characters."
        )
        row.addWidget(note, stretch=1)
        save = self._page_button("Save rules", primary=True)
        clear = self._page_button("Clear")
        row.addWidget(clear)
        row.addWidget(save)
        box.addLayout(row)

        def _save() -> None:
            assistant.set_instructions(feature, edit.toPlainText())
            edit.setPlainText(assistant.get_instructions(feature))
            firstrun.feature(f"{feature}_rules")
            self._set_status("Your rules are saved", "ready")

        def _clear() -> None:
            edit.clear()
            assistant.set_instructions(feature, "")
            self._set_status("Your rules are cleared", "ready")

        save.clicked.connect(_save)
        clear.clicked.connect(_clear)
        return box

    def _model_download_row(self, model_id_of) -> tuple[QHBoxLayout, object]:  # noqa: ANN001
        """Status, Change folder and Download/Remove for the model that
        `model_id_of()` names. Returns the row and its refresh function."""
        row = QHBoxLayout()
        status = self._page_hint()
        row.addWidget(status, stretch=1)
        folder_button = self._page_button("Change folder...", primary=True)
        action_button = self._page_button("Download", primary=True)
        row.addWidget(folder_button)
        row.addWidget(action_button)

        def _refresh() -> None:
            model_id = model_id_of()
            model = assistant.MODELS[model_id]
            where = assistant.get_folder()
            if assistant.model_ready(model_id) and assistant.is_ready_runtime():
                status.setText(f"{model.label}: downloaded, in {where}")
                action_button.setText("Remove")
            else:
                missing = assistant.download_bytes(model_id) / 1e9
                status.setText(f"{model.label}: not downloaded ({missing:.1f} GB), goes to {where}")
                action_button.setText("Download")
            self._refresh_assistant_page()
            self._refresh_translate_page()

        def _act() -> None:
            model_id = model_id_of()
            model = assistant.MODELS[model_id]
            if assistant.model_ready(model_id) and assistant.is_ready_runtime():
                if _ask_yes(
                    self,
                    "Remove the model?",
                    f"Delete {model.label} from this PC? You can download it again.",
                ):
                    self._assistant.stop()
                    assistant.remove(model_id)
                    _refresh()
                return
            self._run_download(
                f"Download {model.label}?",
                f"This downloads {model.label} (about "
                f"{assistant.download_bytes(model_id) / 1e9:.1f} GB) from Hugging Face, and the "
                f"llama.cpp runtime from GitHub, into {assistant.get_folder()}. "
                f"{progress.expected_time(assistant.download_bytes(model_id) / 1e6)} Nothing about "
                "you or your text is sent. Continue?",
                lambda report: assistant.download(model_id, report),
                _refresh,
            )

        def _change_folder() -> None:
            chosen = QFileDialog.getExistingDirectory(
                self, "Where should the assistant models go?", str(assistant.get_folder())
            )
            if chosen:
                self._assistant.stop()
                assistant.set_folder(Path(chosen))
                _refresh()

        action_button.clicked.connect(_act)
        folder_button.clicked.connect(_change_folder)
        return row, _refresh

    def _build_assistant_page(self) -> None:
        page = self._new_feature_page(
            "Assistant",
            "Rewrites what you dictated and works on any text you select. "
            "A language model on this PC, offline.",
        )
        page.addWidget(self._page_caption("MODEL"))
        combo = self._new_settings_combo()
        for model_id, model in assistant.MODELS.items():
            combo.addItem(f"{model.label} ({model.size / 1e9:.1f} GB)", model_id)
        combo.setCurrentIndex(max(0, combo.findData(assistant.get_model_id())))
        page.addWidget(combo)
        advice = self._page_hint(assistant.MODEL_ADVICE.get(assistant.get_model_id(), ""))
        page.addWidget(advice)
        row, refresh_row = self._model_download_row(assistant.get_model_id)
        page.addLayout(row)

        def _pick() -> None:
            self._assistant.stop()
            assistant.set_model_id(combo.currentData())
            advice.setText(assistant.MODEL_ADVICE.get(assistant.get_model_id(), ""))
            refresh_row()

        combo.currentIndexChanged.connect(lambda _i: _pick())

        page.addSpacing(8)
        page.addWidget(self._page_caption("SAY IT AFTER A DICTATION"))
        page.addWidget(
            self._page_hint(
                'Right after a dictation, say "make it formal", "make it friendly", "make '
                'it shorter", "bullet points" or "fix the grammar", and VoxScribe rewrites '
                "what it just typed. It checks that every number you said is still there "
                "before typing. Pro, with 3 free tries."
            )
        )

        page.addSpacing(8)
        page.addWidget(self._page_caption("ASK KEY (PRO)"))
        ask_combo = self._key_combo(hotkey_settings.get_ask_hotkey())
        ask_combo.currentIndexChanged.connect(
            lambda _i: self._set_feature_key(
                ask_combo,
                "ask",
                "Ask key",
                hotkey_settings.get_ask_hotkey,
                hotkey_settings.set_ask_hotkey,
            )
        )
        page.addWidget(ask_combo)
        page.addWidget(
            self._page_hint(
                "Select text in any app, hold this key and say what to do: \"make this "
                "shorter\", \"reply saying Thursday works\". The result replaces the "
                "selection. With nothing selected, ask your past self: \"what did I tell "
                "John about the budget last week?\" is answered from your Library, with the "
                "notes it came from. Pro, with "
                f"{hotkey_settings.FREE_FEATURE_TRIALS} free tries of each."
            )
        )

        page.addSpacing(8)
        page.addWidget(self._page_caption("YOUR RULES"))
        page.addLayout(
            self._rules_box(
                "assistant",
                "For example: Write in British English. Keep emails under five sentences. "
                "Never use exclamation marks.",
            )
        )
        page.addStretch(1)
        self._assistant_page_ask = ask_combo
        refresh_row()

    def _refresh_assistant_page(self) -> None:
        combo = getattr(self, "_assistant_page_ask", None)
        if combo is None:
            return
        combo.blockSignals(True)
        combo.setCurrentIndex(max(0, combo.findData(hotkey_settings.get_ask_hotkey())))
        combo.blockSignals(False)

    def _build_translate_page(self) -> None:
        page = self._new_feature_page(
            "Translate",
            "Speak one language, type another. Translated on this PC, offline.",
        )
        page.addWidget(self._page_caption("TRANSLATE KEY (PRO)"))
        key_combo = self._key_combo(hotkey_settings.get_translate_hotkey())
        key_combo.currentIndexChanged.connect(
            lambda _i: self._set_feature_key(
                key_combo,
                "translate",
                "Translate key",
                hotkey_settings.get_translate_hotkey,
                hotkey_settings.set_translate_hotkey,
            )
        )
        page.addWidget(key_combo)
        page.addWidget(
            self._page_hint(
                "Hold this key and speak; VoxScribe types the translation. Your normal "
                "dictation key still types what you said. Pro, with "
                f"{hotkey_settings.FREE_FEATURE_TRIALS} free tries."
            )
        )

        page.addSpacing(8)
        page.addWidget(self._page_caption("LANGUAGES"))
        languages = QHBoxLayout()
        source_combo = self._new_settings_combo()
        source_combo.addItem("I speak: my dictation language", "")
        for code, name in hotkey_settings.AVAILABLE_LANGUAGES:
            if code:
                source_combo.addItem(f"I speak: {name}", code)
        target_combo = self._new_settings_combo()
        for code, name in translate.TARGET_LANGUAGES:
            target_combo.addItem(f"Type it in: {name}", code)
        languages.addWidget(source_combo, stretch=1)
        languages.addWidget(target_combo, stretch=1)
        page.addLayout(languages)

        def _pick_source() -> None:
            hotkey_settings.set_translate_source(source_combo.currentData() or None)
            self._set_status("Translate key language saved", "ready")

        def _pick_target() -> None:
            hotkey_settings.set_translate_target(target_combo.currentData())
            name = translate.language_name(target_combo.currentData())
            self._set_status(f"The Translate key now types {name}", "ready")

        source_combo.currentIndexChanged.connect(lambda _i: _pick_source())
        target_combo.currentIndexChanged.connect(lambda _i: _pick_target())
        page.addWidget(
            self._page_hint(
                "A different language per app, for example English in Outlook and Spanish "
                "in WhatsApp: add translate_to=en to that app's profile."
            )
        )
        profiles_button = self._page_button("Edit app profiles in Settings", primary=True)
        profiles_button.clicked.connect(self._open_pro_settings)
        profiles_row = QHBoxLayout()
        profiles_row.addWidget(profiles_button)
        profiles_row.addStretch(1)
        page.addLayout(profiles_row)

        page.addSpacing(8)
        page.addWidget(self._page_caption("HEARING YOU"))
        hearing_combo = self._new_settings_combo()
        hearing_combo.addItem(
            "One model: the best for your language (Arabic: Cohere, for dialects)",
            translate.HEARING_COHERE,
        )
        hearing_combo.addItem(
            "One model, fastest (Arabic: Moonshine, under 1 s)", translate.HEARING_MOONSHINE
        )
        hearing_combo.addItem(
            "Two models: the translator compares them, fixes the most mishearings",
            translate.HEARING_BOTH,
        )
        page.addWidget(hearing_combo)
        page.addWidget(
            self._page_hint(
                "How your speech is written down before it is translated, in any "
                "language. Two models take a little longer. A number they heard "
                "differently is flagged so you can check it. Normal dictation is not "
                "affected."
            )
        )

        def _pick_hearing() -> None:
            hotkey_settings.set_translate_hearing(hearing_combo.currentData())
            self._set_status("Saved: how the Translate key hears you", "ready")

        hearing_combo.currentIndexChanged.connect(lambda _i: _pick_hearing())

        page.addSpacing(8)
        page.addWidget(self._page_caption("MODEL"))
        model_combo = self._new_settings_combo()
        model_combo.addItem(
            "Automatic: Gemma 4 E4B when downloaded, else the Assistant's model",
            assistant.TRANSLATE_AUTO,
        )
        for model_id, model in assistant.MODELS.items():
            model_combo.addItem(f"{model.label} ({model.size / 1e9:.1f} GB)", model_id)
        page.addWidget(model_combo)
        page.addWidget(
            self._page_hint(
                "Gemma 4 E4B is the one tested for this: it kept names and technical words "
                "and did not make things up. About 4 seconds a sentence without a graphics "
                "card."
            )
        )
        row, refresh_row = self._model_download_row(assistant.translate_model_id)
        page.addLayout(row)

        def _pick_model() -> None:
            assistant.set_translate_model_choice(model_combo.currentData())
            refresh_row()

        model_combo.currentIndexChanged.connect(lambda _i: _pick_model())

        page.addSpacing(8)
        page.addWidget(self._page_caption("YOUR RULES"))
        page.addLayout(
            self._rules_box(
                "translate",
                "For example: Use formal language. Use British spelling. Keep "
                "medical terms in English.",
            )
        )

        page.addSpacing(8)
        page.addWidget(self._page_caption("LAST TRANSLATION"))
        last = QLabel("")
        last.setObjectName("historyText")
        last.setWordWrap(True)
        last.setTextInteractionFlags(Qt.TextSelectableByMouse)
        page.addWidget(last)
        page.addStretch(1)

        self._translate_page_widgets = {
            "key": key_combo,
            "source": source_combo,
            "target": target_combo,
            "hearing": hearing_combo,
            "model": model_combo,
            "last": last,
        }
        self._translate_page_refresh_row = refresh_row
        refresh_row()

    def _refresh_translate_page(self) -> None:
        widgets = getattr(self, "_translate_page_widgets", None)
        if widgets is None:
            return
        values = {
            "key": hotkey_settings.get_translate_hotkey(),
            "source": hotkey_settings.get_translate_source() or "",
            "target": hotkey_settings.get_translate_target(),
            "hearing": hotkey_settings.get_translate_hearing(),
            "model": assistant.get_translate_model_choice(),
        }
        for name, value in values.items():
            combo = widgets[name]
            combo.blockSignals(True)
            combo.setCurrentIndex(max(0, combo.findData(value)))
            combo.blockSignals(False)
        last = getattr(self, "_last_translation", None)
        widgets["last"].setText(
            f"You said: {last['original']}\n\nTyped: {last['translated']}"
            + (f"\n\n{last['check']}" if last.get("check") else "")
            if last
            else "Nothing translated yet. The last translation shows here, next to what "
            "you said, so you can check it."
        )

    # -- The Kits page -----------------------------------------------------
    # One tap sets up VoxScribe for a kind of user (core/kits.py). Pro; a free
    # user can still read what each kit would change.

    def _build_kits_page(self) -> None:
        page = self._new_feature_page(
            "Kits",
            "One tap sets VoxScribe up for the way you work. One tap undoes it.",
        )
        self._kits_status = self._page_hint()
        page.addWidget(self._kits_status)
        tools = QHBoxLayout()
        save_button = self._page_button("Save my setup as a kit")
        save_button.clicked.connect(self._save_setup_as_kit)
        import_button = self._page_button("Add a kit file")
        import_button.clicked.connect(lambda: self._import_kit_file())
        tools.addWidget(save_button)
        tools.addWidget(import_button)
        tools.addStretch(1)
        page.addLayout(tools)
        page.addWidget(
            self._page_hint(
                "Share a kit as a .voxkit file: a clinic or a team makes one setup and "
                "everyone adds it here. It holds settings and words, never recordings."
            )
        )
        page.addSpacing(4)
        self._kits_list = QVBoxLayout()
        self._kits_list.setSpacing(10)
        page.addLayout(self._kits_list)
        page.addWidget(
            self._page_hint(
                "A kit only switches settings you can also change by hand in Settings. "
                "Picking another kit first undoes the one that is on."
            )
        )
        page.addStretch(1)
        self._refresh_kits_page()

    def _refresh_kits_page(self) -> None:
        layout = getattr(self, "_kits_list", None)
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        active = kits.active_kit()
        self._kits_status.setText(
            f"On now: {kits.get_kit(active).name} kit." if active else "No kit is on."
        )
        suggested = kits.suggested_kit()
        for kit in kits.ordered_kits():
            layout.addWidget(self._kit_card(kit, kit.id == active, kit.id == suggested))

    def _kit_card(self, kit: kits.Kit, is_active: bool, is_suggested: bool = False) -> QWidget:
        card = QWidget()
        card.setObjectName("statCard")
        card.setAttribute(Qt.WA_StyledBackground, True)
        box = QVBoxLayout(card)
        box.setContentsMargins(18, 14, 18, 14)
        box.setSpacing(4)
        tag = "  (on)" if is_active else ("  ·  Suggested for you" if is_suggested else "")
        title = QLabel(kit.name + tag)
        title.setObjectName("heroTitle")
        box.addWidget(title)
        about = QLabel(kit.for_whom)
        about.setObjectName("historyText")
        about.setWordWrap(True)
        box.addWidget(about)
        changes = [] if is_active else kits.preview(kit.id)
        if changes:
            lines = "\n".join(f"{c.label}: {c.before} \u2192 {c.after}" for c in changes)
            detail = self._page_hint("Changes: " + ("\n" if len(changes) > 1 else "") + lines)
        elif is_active:
            detail = self._page_hint("Undo puts back the settings you had before.")
        else:
            detail = self._page_hint("Your settings already match this kit.")
        box.addWidget(detail)
        row = QHBoxLayout()
        if is_active:
            button = self._page_button("Undo", primary=True)
            button.clicked.connect(self._undo_kit)
        else:
            label = "Use this kit" if hotkey_license.is_pro() else "Use this kit (Pro)"
            button = self._page_button(label, primary=True)
            button.setEnabled(bool(changes) or not hotkey_license.is_pro())
            button.clicked.connect(lambda _c=False, k=kit.id: self._apply_kit(k))
        row.addWidget(button)
        if not kit.builtin:
            export_button = self._page_button("Save as file")
            export_button.clicked.connect(lambda _c=False, k=kit.id: self._export_kit_file(k))
            remove_button = self._page_button("Remove")
            remove_button.clicked.connect(lambda _c=False, k=kit.id: self._remove_kit(k))
            row.addWidget(export_button)
            row.addWidget(remove_button)
        row.addStretch(1)
        box.addLayout(row)
        return card

    def _save_setup_as_kit(self) -> None:
        if not hotkey_license.is_pro():
            self._offer_kits_pro()
            return
        name, ok = _ask_text(
            self, "Save my setup as a kit", "Name for this kit (for example: Ward 7 notes):"
        )
        if not ok or not name.strip():
            return
        try:
            kit = kits.save_current_setup(name)
        except (ValueError, OSError) as exc:
            self._set_status(f"Couldn't save the kit: {exc}", "error")
            return
        self._refresh_kits_page()
        self._set_status(f"Saved your setup as the {kit.name} kit", "ready")
        self._export_kit_file(kit.id)

    def open_kit_file(self, path: str) -> None:
        """A .voxkit file double-clicked in Explorer: add it and show it."""
        self._show_and_raise()
        self._switch_page(PAGE_KITS)
        self._import_kit_file(path)

    # -- What VoxScribe can do ---------------------------------------------
    # Six cards on the first screen while the transcript is empty, and the
    # Features page with everything. Both only open what already exists.

    def _feature_tag(self, tier: str) -> QLabel:
        """A "Free" or "Pro" label. `tier` is "free", "pro" or the name of a Pro
        feature's free tries (core/settings.py TRIAL_FEATURES)."""
        tag = QLabel()
        tag.setObjectName("featureTag")
        tag.setProperty("free", tier == "free")
        self._feature_tags.append((tag, tier))
        return tag

    @staticmethod
    def _feature_tag_text(tier: str) -> str:
        if tier == "free":
            return "Free"
        if tier == "pro" or hotkey_license.is_pro():
            return "Pro"
        left = hotkey_settings.get_feature_trials_left(tier)
        if left == hotkey_settings.FREE_FEATURE_TRIALS:
            return f"Pro, {left} free tries"
        if left > 0:
            return f"Pro, {left} free {'try' if left == 1 else 'tries'} left"
        return "Pro, tries used"

    def _build_feature_cards(self) -> QWidget:
        box = QWidget()
        # Only as tall as it needs: spare height goes to the transcript.
        box.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(self._page_caption("THINGS YOU CAN DO"))
        top.addStretch(1)
        see_all = QPushButton("See all features")
        see_all.setObjectName("featureLink")
        see_all.setCursor(Qt.PointingHandCursor)
        see_all.clicked.connect(lambda: self._switch_page(PAGE_FEATURES))
        top.addWidget(see_all)
        column.addLayout(top)
        grid = QGridLayout()
        grid.setSpacing(10)
        column.addLayout(grid)
        cards = (
            (_icon_assistant, "Change text by voice", "Select text and say “make it shorter”",
             "ask_edit", self._open_ask_key),
            (_icon_translate, "Speak one language, type another",
             "Hold a key, talk, and the translation is typed",
             "translate", lambda: self._switch_page(PAGE_TRANSLATE)),
            (_icon_words, "Fill a form by voice", "“Name Sam Lee, phone 0100 123 4567”",
             "form_fill", self._show_form_help),
            (_icon_keyboard, "Voice commands", "Say “new line” or “scratch that”",
             "free", lambda: self._open_word_list("commands")),
            (_icon_upload, "Audio and video to text", "Drop in a recording, get text and subtitles",
             "free", lambda: self._switch_page(PAGE_FILES)),
            (_icon_kits, "Set up for your work", "Medical, Legal, Code and more in one tap",
             "pro", lambda: self._switch_page(PAGE_KITS)),
        )  # fmt: skip
        for i, (icon, title, text, tier, action) in enumerate(cards):
            card = _FeatureCard(icon(18, ACCENT), title, text, self._feature_tag(tier))
            card.clicked.connect(lambda _checked=False, run=action: run())
            grid.addWidget(card, i // 3, i % 3)
        for column_index in range(3):
            grid.setColumnStretch(column_index, 1)
        return box

    def _show_feature_cards(self, show: bool) -> None:
        """The cards use the empty space of the transcript. With words in it, the
        transcript gets its full height back."""
        self._feature_cards.setVisible(show)
        self.transcript_area.setMinimumHeight(60 if show else 150)
        # Beside the cards the empty box only takes the height nothing else needs.
        height = QSizePolicy.Policy.Ignored if show else QSizePolicy.Policy.Expanding
        self.transcript_area.setSizePolicy(QSizePolicy.Policy.Expanding, height)

    def _build_features_page(self) -> None:
        page = self._new_feature_page(
            "Features", "Everything VoxScribe can do. Click one to try it or set it up."
        )
        self._feature_dictate_text = QLabel()
        self._feature_redo_text = QLabel()
        groups = (
            ("TALK", (
                ("Dictate in any app", self._feature_dictate_text, "free",
                 "Show me", self._show_welcome),
                ("Hands-free", "Talk without holding a key.", "hands_free",
                 "Start", self._start_hands_free_from_features),
                ("Translate as you talk", "Speak one language, type another.", "translate",
                 "Set up", lambda: self._switch_page(PAGE_TRANSLATE)),
                ("Voice commands", "Say “new line” or “scratch that”.", "free",
                 "Turn on", self._turn_on_voice_commands),
                ("Second language key", "A second key for your other language.", "pro",
                 "Set up", lambda: self._open_word_list("second")),
                ("Try harder", self._feature_redo_text, "free",
                 "Set up", lambda: self._open_word_list("redo")),
            )),
            ("CHANGE AND FILL TEXT", (
                ("Change text by voice", "Select text and say “make it shorter”.", "ask_edit",
                 "Set up", self._open_ask_key),
                ("Fill a form by voice", "“Name Sam Lee, phone 0100 123 4567”.", "form_fill",
                 "Show me", self._show_form_help),
                ("Snippets", "Say “my address”, get the whole address.", "pro",
                 "Set up", lambda: self._open_word_list("snippets")),
                ("Modes", "Email, Chat or Notes style.", "free",
                 "Choose", self._open_mode_list),
            )),
            ("RECORDINGS AND NOTES", (
                ("Meeting notes", "Written notes from a call.", "free",
                 "Start", self._start_meeting_from_features),
                ("Audio and video to text", "Files to text and subtitles.", "free",
                 "Open", lambda: self._switch_page(PAGE_FILES)),
                ("Web links to text", "Paste an audio or video link, get the words.", "link_import",
                 "Open", self._import_link_from_features),
                ("Ask your notes", "“What did I say about the invoice?”", "ask_library",
                 "Set up", self._open_ask_key),
            )),
            ("MAKE IT YOURS", (
                ("Fix a word", "Correct it once, right from then on.", "free",
                 "Open", self._fix_selected_word),
                ("Word packs", "Medical, legal, business and software terms.", "free",
                 "Choose", lambda: self._open_word_list("packs")),
                ("Kits", "One tap sets it up for your work.", "pro",
                 "Open", lambda: self._switch_page(PAGE_KITS)),
                ("Teach it your voice", "Read a few lines so it learns you.", "free",
                 "Start", self._teach_from_words_page),
            )),
        )  # fmt: skip
        self._feature_buttons: dict[str, QPushButton] = {}
        for caption, features in groups:
            page.addWidget(self._page_caption(caption))
            grid = QGridLayout()
            grid.setSpacing(10)
            page.addLayout(grid)
            for i, (title, text, tier, label, action) in enumerate(features):
                row = QFrame()
                row.setObjectName("featureRow")
                line = QHBoxLayout(row)
                line.setContentsMargins(14, 10, 12, 10)
                line.setSpacing(10)
                words = QVBoxLayout()
                words.setSpacing(2)
                words.addStretch(1)
                line.addLayout(words, stretch=1)
                top = QHBoxLayout()
                top.setSpacing(8)
                name = QLabel(title)
                name.setObjectName("featureTitle")
                top.addWidget(name)
                top.addWidget(self._feature_tag(tier))
                top.addStretch(1)
                words.addLayout(top)
                what = QLabel(text) if isinstance(text, str) else text
                what.setObjectName("featureText")
                what.setWordWrap(True)
                words.addWidget(what)
                words.addStretch(1)
                button = QPushButton(label)
                button.setObjectName("featureButton")
                button.setCursor(Qt.PointingHandCursor)
                button.setFixedSize(84, 32)
                button.setAccessibleName(f"{label}: {title}")
                button.clicked.connect(lambda _checked=False, run=action: run())
                line.addWidget(button)
                self._feature_buttons[title] = button
                grid.addWidget(row, i // 2, i % 2)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            page.addSpacing(6)
        page.addStretch(1)

    def _refresh_features(self) -> None:
        """Free tries left, the user's own keys, and whether voice commands are on."""
        if not hasattr(self, "_feature_buttons"):
            return
        for tag, tier in self._feature_tags:
            tag.setText(self._feature_tag_text(tier))
        key = self._hotkey.upper()
        self._feature_dictate_text.setText(
            f"Press {key}, talk, press it again."
            if hotkey_settings.get_talk_mode() == "toggle"
            else f"Hold {key}, talk, let go."
        )
        redo_key = hotkey_settings.get_redo_hotkey().upper()
        self._feature_redo_text.setText(
            f"Press {redo_key} to hear the last one again, better."
            if redo_key
            else "A key that hears the last one again, better."
        )
        self._feature_buttons["Voice commands"].setText(
            "Change" if hotkey_settings.get_voice_commands_enabled() else "Turn on"
        )
        self._update_hotkey_hint()

    def _turn_on_voice_commands(self) -> None:
        if hotkey_settings.get_voice_commands_enabled():
            self._open_word_list("commands")
            return
        hotkey_settings.set_voice_commands_enabled(True)
        self._refresh_features()
        self._show_link_message(
            "Voice commands are on",
            "Say these while you dictate:\n\n"
            "“new line” or “new paragraph”\n"
            "“comma”, “period”, “question mark”\n"
            "“scratch that” to delete what you just dictated\n\n"
            "You can turn them off in Settings, Text.",
        )

    def _show_form_help(self) -> None:
        if not hotkey_settings.get_form_fill_enabled():
            self._open_word_list("forms")
            return
        key = self._hotkey.upper()
        toggle = hotkey_settings.get_talk_mode() == "toggle"
        self._show_link_message(
            "Fill a form by voice",
            "1. Click in a form, in your browser or any app.\n"
            f"2. {'Press' if toggle else 'Hold'} {key} and say the name of each box and what "
            "goes in it:\n"
            "     “Name Sam Lee, phone 0100 123 4567”\n"
            f"3. {f'Press {key} again' if toggle else 'Let go'}. Each part goes into its own "
            "box.\n\n"
            "Start with the name of a box and say at least two boxes. Password boxes are "
            "never touched.",
        )

    def _open_ask_key(self) -> None:
        self._switch_page(PAGE_ASSISTANT)
        self._show_on_page(self._assistant_page_ask)

    def _open_mode_list(self) -> None:
        self._switch_page(PAGE_DICTATION)
        self._show_on_page(self.mode_box, self.mode_box.showPopup)

    def _show_on_page(self, widget: QWidget, then=None) -> None:  # noqa: ANN001
        """Scrolls the open page to `widget` once it is drawn, and focuses it."""
        area = self._pages.currentWidget()

        def _when_drawn() -> None:
            if self._pages.currentWidget() is not area:  # already on another page
                return
            area.ensureWidgetVisible(widget)
            widget.setFocus()
            if then is not None:
                then()

        QTimer.singleShot(50, _when_drawn)

    # These start on the Dictation page, where the button to stop them is. If
    # one is already running, it is only shown, never stopped.
    def _start_hands_free_from_features(self) -> None:
        self._switch_page(PAGE_DICTATION)
        if self._hands_free is None:
            self._toggle_hands_free()

    def _start_meeting_from_features(self) -> None:
        self._switch_page(PAGE_DICTATION)
        if self._meeting.state != MEETING_RECORDING:
            self._toggle_meeting()

    def _import_link_from_features(self) -> None:
        self._switch_page(PAGE_FILES)
        self.import_link()

    def _import_kit_file(self, path: str = "") -> None:
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self, "Add a kit file", str(Path.home()), "VoxScribe kits (*.voxkit)"
            )
        if not path:
            return
        try:
            kit = kits.import_kit(Path(path))
        except (ValueError, OSError) as exc:
            self._set_status(f"Couldn't add that kit: {exc}", "error")
            return
        firstrun.feature("kits")
        self._refresh_kits_page()
        self._set_status(f"Added the {kit.name} kit. Check what it changes, then use it", "ready")

    def _export_kit_file(self, kit_id: str) -> None:
        if not hotkey_license.is_pro():
            self._offer_kits_pro()
            return
        kit = kits.get_kit(kit_id)
        if kit is None:
            return
        default = Path.home() / "Documents" / f"{kit.name}{kits.FILE_SUFFIX}"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save the kit as a file", str(default), "VoxScribe kits (*.voxkit)"
        )
        if not path:
            return
        try:
            kits.export_kit(kit_id, Path(path))
        except OSError as exc:
            self._set_status(f"Couldn't save the file: {exc}", "error")
            return
        self._set_status(f"Saved {Path(path).name}. Send it to anyone with VoxScribe", "ready")

    def _remove_kit(self, kit_id: str) -> None:
        kit = kits.get_kit(kit_id)
        if kit is None:
            return
        box = QMessageBox(self)
        box.setWindowTitle("Remove kit")
        box.setText(f"Remove the {kit.name} kit? If it is on, your own settings come back first.")
        box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
        remove_button = box.addButton("Remove", QMessageBox.AcceptRole)
        box.addButton("Cancel", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not remove_button:
            return
        kits.remove_user_kit(kit_id)
        self._after_kit_change()
        self._set_status(f"Removed the {kit.name} kit", "ready")

    def _after_kit_change(self) -> None:
        # Offline mode and read-back act at once in Settings too; do the same here.
        network_guard.set_blocking(hotkey_settings.get_offline_mode_enabled())
        if not hotkey_settings.get_read_back_enabled():
            read_aloud.stop()
        self._refresh_kits_page()

    def _apply_kit(self, kit_id: str) -> None:
        if not hotkey_license.is_pro():
            self._offer_kits_pro()
            return
        kits.apply(kit_id)
        firstrun.feature("kits")
        self._after_kit_change()
        self._set_status(f"{kits.get_kit(kit_id).name} kit is on", "ready")

    def _undo_kit(self) -> None:
        kits.undo()
        self._after_kit_change()
        self._set_status("Kit undone: your own settings are back", "ready")

    def _offer_kits_pro(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("Kits are a Pro feature")
        box.setText(
            "Kits set VoxScribe up for your kind of work in one tap. They are part of "
            "VoxScribe Pro. You can see what each kit changes for free. Using one needs Pro."
        )
        box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
        pro_button = box.addButton("Get Pro", QMessageBox.AcceptRole)
        box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(pro_button)
        firstrun.step("pro_wall_seen", code="kits")
        box.exec()
        if box.clickedButton() is pro_button:
            firstrun.step("pro_buy_clicked", code="kits")
            webbrowser.open("https://hmamster3.gumroad.com/l/tbsfom?utm_source=windows_app")

    def _open_pro_settings(self) -> None:
        self._open_word_list("profiles")

    def _apply_voice_field(self, field_id: str) -> None:
        field = voice_profile.apply_field(field_id)
        firstrun.feature("voice_profile")
        firstrun.step("voice_profile", once=True, field=field.id)
        note = ""
        if field.code and not hotkey_license.is_pro():
            note = " Code dictation is part of Pro."
        self._set_status(f"Set up for {field.label.lower()}.{note}", "ready")
        self._refresh_my_words()

    def _apply_voice_app(self, app_id: str) -> None:
        choice = voice_profile.apply_app(app_id)
        firstrun.step("voice_profile_app", once=True, app=choice.id)
        note = ""
        if choice.mode in modes.PRO_MODES and not hotkey_license.is_pro():
            note = " Code mode is part of Pro."
        mode_name = modes.MODE_LABELS[choice.mode].split(" (")[0]
        self._set_status(f"Dictation mode: {mode_name}.{note}", "ready")
        self._refresh_my_words()
        self._refresh_mode_box()

    def _set_learning_enabled(self, enabled: bool) -> None:
        learned_words.set_enabled(enabled)
        if not enabled:
            self._stop_learning_watch()

    def _forget_learned(self, heard: str) -> None:
        learned_words.forget(heard)
        self._refresh_my_words()

    def _clear_learned(self) -> None:
        if self._ask_link_question(
            "Forget every learned fix?",
            "VoxScribe will stop correcting the words it learned from you.",
            "Your own word replacements and custom words are not touched. This cannot "
            "be undone.",
            "Forget all",
        ):
            learned_words.clear()
            self._refresh_my_words()

    def _open_word_list(self, name: str) -> None:
        """Opens Settings at one list, from the links on the My words page."""
        self._open_settings_dialog()
        go_to = self._settings_go_to

        def _when_drawn() -> None:
            try:
                go_to(name)
            except RuntimeError:  # Settings was closed meanwhile
                pass

        QTimer.singleShot(50, _when_drawn)

    def _open_text_settings(self) -> None:
        self._settings_open_section = 3  # Text
        self._open_settings_dialog()

    def _teach_from_words_page(self) -> None:
        if self.stream is not None:
            self._set_status("Stop the current recording first", "error")
            return
        if self.transcriber is None:
            self._show_link_message(
                "The speech model is not ready",
                "Teaching VoxScribe your voice needs the speech model. Try again when the "
                "Dictation page says Ready.",
            )
            return
        teach = TeachDialog(SETTINGS_DIALOG_STYLESHEET, self.transcriber, self)
        teach.exec()
        added = sum(
            replacements.add_replacement(heard, fix) in ("added", "updated")
            for heard, fix in teach.accepted_pairs or []
        )
        if added:
            self._set_status(
                f"Added {added} fix{'es' if added != 1 else ''} to your word replacements",
                "ready",
            )
        self._refresh_my_words()

    def _refresh_my_words(self) -> None:
        if not hasattr(self, "_learned_layout"):
            return
        chosen = voice_profile.get_field()
        for field_id, button in self._field_buttons.items():
            button.setChecked(field_id == chosen)
        self._field_hint.setText(
            voice_profile.field_by_id(chosen).hint
            + " Picking a field only switches things on; your own words stay."
            if chosen
            else "Pick one and VoxScribe switches on the word pack and formats for it."
        )
        where = voice_profile.get_app()
        for app_id, button in self._app_buttons.items():
            button.setChecked(app_id == where)
        self._app_hint.setText(
            voice_profile.app_by_id(where).hint
            + (" With Pro, the mode also switches by itself with the app." if where else "")
            if where
            else "Sets how your words are written: full sentences, chat style or notes."
        )

        self._learn_toggle.blockSignals(True)
        self._learn_toggle.setChecked(learned_words.get_enabled())
        self._learn_toggle.blockSignals(False)
        layout = self._learned_layout
        while layout.count() > 1:
            widget = layout.takeAt(0).widget()
            if widget is not None:
                # Off the page at once: deleteLater alone leaves it painted
                # until the event loop gets to it.
                widget.setParent(None)
                widget.deleteLater()
        fixes = list(reversed(learned_words.all_fixes()))
        self._learned_clear_button.setVisible(bool(fixes))
        self._learned_count.setText(f"{len(fixes)} of {learned_words.MAX}" if fixes else "")
        if not fixes:
            empty = QLabel(
                "Nothing learned yet. When you fix a word VoxScribe typed, right in the app "
                "you dictated into, the fix shows up here and is made for you from then on. "
                "Words changed by Try harder count too. Works in most text boxes; a few "
                "rich editors cannot be read."
            )
            empty.setObjectName("historyEmpty")
            empty.setWordWrap(True)
            layout.insertWidget(0, empty)
        for fix in fixes:
            row = QWidget()
            row.setObjectName("historyItem")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(8, 5, 8, 5)
            row_layout.setSpacing(10)
            text = QLabel(
                f"<span style='color:{TEXT_MUTED};'>{html.escape(fix.heard)}</span>"
                f"&nbsp;&nbsp;→&nbsp;&nbsp;<b>{html.escape(fix.fixed)}</b>"
            )
            text.setObjectName("historyText")
            text.setTextFormat(Qt.RichText)
            row_layout.addWidget(text, stretch=1)
            remove = QPushButton("Remove")
            remove.setObjectName("ghostButton")
            remove.setFixedHeight(28)
            remove.setStyleSheet("padding: 3px 14px;")
            remove.setCursor(Qt.PointingHandCursor)
            remove.clicked.connect(lambda _=False, h=fix.heard: self._forget_learned(h))
            row_layout.addWidget(remove)
            layout.insertWidget(layout.count() - 1, row)

        pack_names = dict((pid, label) for pid, label, _ in term_packs.available_packs())
        packs = [pack_names.get(p, p) for p in hotkey_settings.get_enabled_packs()]
        formats_on = hotkey_settings.get_spoken_formats_enabled()
        mode_name = modes.MODE_LABELS[hotkey_settings.get_mode()].split(" (")[0]
        lines = [
            ("packs", "Word packs", ", ".join(packs) if packs else "none"),
            ("words", "Custom words", str(len(hotkey_settings.get_custom_vocabulary()))),
            ("replacements", "Word replacements", str(len(replacements.get_replacements()))),
            ("formats", "Spoken formats", "on" if formats_on else "off"),
            ("mode", "Dictation mode", mode_name),
        ]
        self._word_lists_summary.setText(
            "<br>".join(
                f"<a href='{link}' style='color:{ACCENT};'>{name}</a>:&nbsp; {html.escape(value)}"
                for link, name, value in lines
            )
        )

    def _refresh_insights(self, from_zero: bool = False) -> None:
        """Opening the page counts everything up from zero; a new dictation
        counts up from the old numbers."""
        self._insights_page.refresh(animate=from_zero)

    def _refresh_history_feed(self) -> None:
        """Rebuilds the Dictation page's "Today" feed from core/history.py,
        and refreshes the Insights stat cards alongside it since both derive
        from the same underlying data."""
        while self._history_feed_layout.count() > 1:  # keep the trailing stretch
            item = self._history_feed_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        # Entries whose words were deleted (Library) keep only their counts.
        entries = [e for e in history.get_today(limit=40) if e.text][:20]
        if not entries:
            empty = QLabel("No dictations yet today.")
            empty.setObjectName("historyEmpty")
            self._history_feed_layout.insertWidget(0, empty)
        else:
            newest = (entries[0].timestamp, entries[0].text)
            # The first build at startup has nothing "new" to fade in.
            previous_top = getattr(self, "_last_feed_top", newest)
            for entry in entries:
                row = QWidget()
                row.setObjectName("historyItem")
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(8, 6, 8, 6)
                row_layout.setSpacing(10)

                time_label = QLabel(entry.local_datetime().strftime("%I:%M %p").lstrip("0"))
                time_label.setObjectName("historyTime")
                time_label.setFixedWidth(64)
                row_layout.addWidget(time_label)

                text_label = QLabel(entry.text)
                text_label.setObjectName("historyText")
                text_label.setWordWrap(True)
                row_layout.addWidget(text_label, stretch=1)

                self._history_feed_layout.insertWidget(self._history_feed_layout.count() - 1, row)
                if entry is entries[0] and newest != previous_top:
                    # Only the dictation that just arrived fades in, not the
                    # whole list every time it is rebuilt.
                    fade_in(row)
            self._last_feed_top = newest

        self._refresh_insights()

    @staticmethod
    def _wait_for_foreground(hwnd: int, timeout: float = 0.3) -> bool:
        """SetForegroundWindow can take a moment to actually change the
        foreground window, so poll briefly before deciding it failed."""
        deadline = time.monotonic() + timeout
        while foreground_window_handle() != hwnd:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.02)
        return True

    def _hold_text(self, text: str) -> None:
        self._held_text = text
        self._set_status("Text not typed: the original window changed", "error")
        self._indicator.flash_error("Window changed, text held", 3000)
        if self.tray_icon is not None:
            self._show_balloon(
                "VoxScribe held your text",
                "The window you dictated into changed, so nothing was typed. "
                "Click here to copy the text.",
                QSystemTrayIcon.MessageIcon.Warning,
                8000,
                self._copy_held_text,
            )

    _CARET_KEYS = frozenset(
        {"enter", "tab", "up", "down", "left", "right", "home", "end", "page up", "page down"}
    )
    # A dictation more than this long after the last one gets no space: the
    # caret may well have been clicked somewhere else in the meantime.
    _JOIN_WINDOW_SEC = 120.0

    def _watch_caret_keys(self) -> None:
        def _on_key(event) -> None:  # noqa: ANN001
            # VoxScribe's own typing (a dictation with a new line in it) is not
            # the user moving the caret.
            if (
                event.event_type == "down"
                and event.name in self._CARET_KEYS
                and time.monotonic() > self._typing_until
            ):
                self._caret_moved = True

        try:
            self._join_hook = keyboard.hook(_on_key)
        except Exception:  # noqa: BLE001 -- the space is a nicety, never block start-up
            self._join_hook = None
        # A mouse click also means another spot. Browsers don't report their
        # caret (caret_spot gives None there), so a click into another box of
        # a web form went unnoticed and the next dictation got a space in
        # front. Polled, and only while a joining space is still possible.
        self._click_timer = QTimer(self)
        self._click_timer.setInterval(30)
        self._click_timer.timeout.connect(self._check_mouse_click)
        self._click_timer.start()

    def _check_mouse_click(self) -> None:
        if self._caret_moved:
            return
        try:
            user32 = ctypes.windll.user32
            pressed = any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x01, 0x02, 0x04))
        except Exception:  # noqa: BLE001 -- the space is a nicety
            return
        if pressed:
            self._caret_moved = True

    def _remember_caret(self) -> None:
        try:
            self._last_caret = caret_spot()
        except Exception:  # noqa: BLE001 -- the space is a nicety
            self._last_caret = None

    def _joining_space(self, target_hwnd: int | None, text: str) -> str:
        """" " when this dictation goes right after the last one, in the same
        box, so the two don't run together ("Thanks a lot.Make it")."""
        if (
            self._caret_moved
            or target_hwnd is None
            or target_hwnd != self._last_typed_hwnd
            or time.monotonic() - self._last_typed_at > self._JOIN_WINDOW_SEC
        ):
            return ""
        now = caret_spot()
        if self._last_caret is not None and now is not None and now != self._last_caret:
            # The caret was clicked somewhere else (a new line, another spot).
            return ""
        return joining_space(self._last_typed_text, text)

    def _type_into_focused_window(self, text: str) -> None:
        # Transcription runs in the background and finishes after a delay --
        # long enough for the user to have switched to a different window
        # since they stopped recording. Re-focus the window captured at
        # _stop_recording() so the text lands where they meant it to, not
        # wherever they've since clicked. If that fails (window closed,
        # Windows refuses the focus change -- see focus_window()'s
        # docstring), don't type anywhere: see _hold_text().
        target_hwnd = self._recording_target_hwnd
        # Taken now, so text that is held instead of typed never sends anything.
        send_after = self._send_after_typing
        self._send_after_typing = False
        if target_hwnd is not None:
            focus_window(target_hwnd)
            if not self._wait_for_foreground(target_hwnd):
                # The window the user dictated into is gone or won't take
                # focus back. Typing now would put the text into whatever
                # else is focused (possibly a chat or another private
                # field), so hold it instead. The text is already in the
                # transcript and history; clicking the balloon copies it.
                firstrun.step("type_failed", code="no_focus")
                self._hold_text(text)
                return
        if focused_is_password():
            firstrun.step("type_failed", code="password_field")
            self._set_status("Not typed: the box is a password field", "error")
            self._indicator.flash_error("Not typing into a password field", 2500)
            return
        lead = self._joining_space(target_hwnd, text)
        # Hands-free: this phrase carries on the text before it when nothing
        # moved the caret and it goes into the same box.
        hf_continues = not self._caret_moved and target_hwnd == self._hf_block.hwnd
        self._last_typed_at = time.monotonic()
        redo_key = hotkey_settings.get_redo_hotkey()
        hints_left = TYPED_HINT_COUNT - hotkey_settings.get_redo_hints_shown()
        if redo_key and hints_left > 0 and not send_after:
            hotkey_settings.set_redo_hints_shown(TYPED_HINT_COUNT - hints_left + 1)
            self._indicator.flash_success(f"Typed. {redo_key.upper()} to try harder", 1800)
        else:
            self._indicator.flash_success("Typed")
        if not send_after and self._last_audio is not None:
            # Try harder can now redo this dictation for REDO_WINDOW_SEC.
            self._set_redo(
                {
                    "audio": self._last_audio,
                    "params": self._last_audio_params,
                    "profile": self._recording_profile,
                    "typed": text,
                    "hwnd": target_hwnd if target_hwnd is not None else foreground_window_handle(),
                    "at": time.monotonic(),
                }
            )
        else:
            self._clear_redo()
        typing_delay = hotkey_settings.get_typing_delay_ms() / 1000

        def _type() -> None:
            # Typed on a background thread: at 30ms per character a long
            # dictation would otherwise freeze the window and tray for as
            # long as the typing takes. The lock keeps two dictations from
            # interleaving their keystrokes.
            with self._typing_lock:
                try:
                    # A small per-character delay matters here: some target
                    # apps (rich-text/JS-driven inputs, e.g. a chat box in an
                    # Electron/web-based app) can't keep up with instantly-
                    # injected keystrokes and scramble the character order.
                    # 12ms/char wasn't enough for some inputs; the 30ms default
                    # still reads as instant but gives slower inputs room, and
                    # Settings lets users raise it for the slowest editors.
                    # The space is not part of the dictation: "scratch that"
                    # and Try harder replace only the words.
                    self._typing_until = float("inf")
                    try:
                        keyboard.write(lead + text, delay=typing_delay)
                    finally:
                        # Our own Enter and arrow keys may still be reaching
                        # the key hook for a moment.
                        self._typing_until = time.monotonic() + 0.5
                    self._last_typed_text = text
                    self._last_typed_hwnd = target_hwnd
                    if self._hands_free is not None and not send_after:
                        self._hf_block.add(lead, text, target_hwnd, hf_continues)
                    self._caret_moved = False
                    self._last_caret = None
                    # A moment for the app to take the last keys, then note
                    # where its caret ended up.
                    threading.Timer(0.4, self._remember_caret).start()
                    if not send_after:
                        self._hotkey_bridge.typed_into.emit(text, target_hwnd)
                    if send_after:
                        # A moment for the app to take the last characters.
                        time.sleep(0.15)
                        keyboard.send("enter")
                        # Sent, so "scratch that" must not Backspace into
                        # whatever comes next in that window.
                        self._last_typed_text = ""
                except Exception:  # noqa: BLE001
                    firstrun.step("type_failed", code="error")

        threading.Thread(target=_type, daemon=True).start()

    _EDITING_STATUS_TEXT = {
        "all": "Undid last dictation",
        "word": "Deleted last word",
        "sentence": "Deleted last sentence",
    }

    def _handle_editing_command(self, mode: str) -> None:
        """Spoken "scratch that" / "delete last word" / "delete last
        sentence" -- Backspace out some or all of the last text VoxScribe
        itself typed, but only if the focused window is still the same one
        it was typed into. If the user has since switched windows, refuse
        rather than guess: blindly Backspacing into the wrong window could
        delete text the user never dictated. Updates `_last_typed_text` to
        whatever's left rather than clearing it outright (except for "all"),
        so a second "delete last word" in a row keeps peeling words off."""
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)
        if not self._last_typed_text:
            self._set_status("Nothing to undo", "ready")
            self._indicator.flash_error("Nothing to undo")
            return

        current_hwnd = foreground_window_handle()
        if self._last_typed_hwnd is None or current_hwnd != self._last_typed_hwnd:
            self._set_status("Can't undo -- active window changed", "error")
            self._indicator.flash_error("Can't undo, window changed")
            return

        # Refocus the window the text was typed into (already confirmed to be
        # the focused one above), never the window the command was spoken in:
        # those can differ, and Backspace must only ever hit the right one.
        focus_window(self._last_typed_hwnd)

        remaining_text, backspace_count = compute_deletion(self._last_typed_text, mode)
        if self._hands_free is not None:
            pieces = self._hf_block.pieces
            if mode == "all" and pieces and pieces[-1][1] == self._last_typed_text:
                # The space typed before the phrase goes too, so the next phrase
                # joins the text before it cleanly, and "make that shorter"
                # still has the rest of the session's text to work on.
                backspace_count += len(pieces[-1][0])
                self._hf_block.pop()
                remaining_text = self._hf_block.text
            else:
                self._hf_block.clear()

        try:
            for _ in range(backspace_count):
                keyboard.send("backspace")
        except Exception:  # noqa: BLE001
            pass

        self._last_typed_text = remaining_text
        if not remaining_text:
            self._last_typed_hwnd = None
        self._set_status(self._EDITING_STATUS_TEXT[mode], "ready")
        self._indicator.flash_success(self._EDITING_STATUS_TEXT[mode])

    def _after_typing(self, command) -> None:
        """Runs a spoken command once the dictation before it has been typed
        in full. Typing a long dictation takes seconds, and until it is done the
        last typed text is still the one before: "scratch that" would remove
        the wrong text and "send it" would send half a message."""
        if self._typing_lock.locked():
            QTimer.singleShot(100, lambda: self._after_typing(command))
            return
        command()

    def _handle_rewrite_command(self, rewrite, status_text: str, scope: str | None = None) -> None:
        """Spoken "capitalize that", "all caps", "replace X with Y": retypes
        only the part of the last dictation that changes, in the window it was
        typed into. Like undo, it refuses if the active window has changed,
        rather than Backspace into text the user never dictated. `scope` is the
        text to work on when it is more than the last dictation (a hands-free
        session's text since the last line break), and ends where the caret is."""
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)
        old = scope or self._last_typed_text
        if not old:
            self._set_status("Nothing to change", "ready")
            self._indicator.flash_error("Nothing to change")
            return
        if self._last_typed_hwnd is None or foreground_window_handle() != self._last_typed_hwnd:
            self._set_status("Can't change -- active window changed", "error")
            self._indicator.flash_error("Can't change, window changed")
            return
        new = rewrite(old)
        if new is None:
            self._set_status("Nothing to change", "ready")
            self._indicator.flash_error("Nothing to change")
            return
        self._hf_block.replaced(old, new)

        focus_window(self._last_typed_hwnd)
        backspaces, to_type = compute_rewrite(old, new)
        typing_delay = hotkey_settings.get_typing_delay_ms() / 1000
        self._last_typed_text = new

        def _retype() -> None:
            with self._typing_lock:
                # A rewrite with line breaks in it (bullet points) is not the
                # user moving the caret.
                self._typing_until = float("inf")
                try:
                    for _ in range(backspaces):
                        keyboard.send("backspace")
                    if to_type:
                        keyboard.write(to_type, delay=typing_delay)
                except Exception:  # noqa: BLE001
                    pass
                finally:
                    self._typing_until = time.monotonic() + 0.5

        threading.Thread(target=_retype, daemon=True).start()
        self._set_status(status_text, "ready")
        self._indicator.flash_success(status_text)

    def _run_assistant(self, command_id: str) -> None:
        """Spoken "make it formal", "bullet points"...: the local model rewrites
        the last dictation on a worker thread, then only the changed part is
        retyped through _handle_rewrite_command (which refuses if the window
        changed meanwhile). Pro, with a few free tries."""
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)
        label = assistant.COMMANDS[command_id].label
        original = self._hands_free_block_text() or self._last_typed_text
        if not original:
            self._set_status("Nothing to rewrite", "ready")
            self._indicator.flash_error("Nothing to rewrite")
            return
        if self._last_typed_hwnd is None or foreground_window_handle() != self._last_typed_hwnd:
            self._set_status("Can't rewrite -- active window changed", "error")
            self._indicator.flash_error("Can't rewrite, window changed")
            return
        if self._assistant_busy:
            self._set_status("Still rewriting the last one", "ready")
            return
        firstrun.feature("assistant")
        is_pro = hotkey_license.is_pro()
        if not is_pro and hotkey_settings.get_feature_trials_left("assistant") <= 0:
            self._set_status("The rewrite assistant is a Pro feature", "error")
            self._indicator.flash_error("Rewrite assistant is Pro")
            firstrun.step("pro_wall_seen", code="assistant")
            return
        if not assistant.is_ready():
            self._set_status("Download the assistant on the Assistant page first", "error")
            self._indicator.flash_error("Assistant not downloaded")
            return
        self._assistant_busy = True
        self._assistant_trial = not is_pro
        self._set_status(f"{label}...", "transcribing")
        self._indicator.show_status(f"{label}...")
        bridge = self._hotkey_bridge
        worker = self._assistant

        def _work() -> None:
            try:
                bridge.assistant_done.emit(original, worker.rewrite(original, command_id), None)
            except assistant.AssistantError as exc:
                bridge.assistant_done.emit(original, None, str(exc))
            except Exception:  # noqa: BLE001 -- never let a model problem crash dictation
                bridge.assistant_done.emit(original, None, "The assistant failed")

        self._assistant_label = label
        threading.Thread(target=_work, daemon=True).start()

    def _on_assistant_done(self, original: str, new, error) -> None:  # noqa: ANN001
        self._assistant_busy = False
        self._indicator.hide_indicator()
        if error or new is None:
            self._set_status(error or "The assistant failed", "error")
            self._indicator.flash_error(error or "The assistant failed")
            return
        if new.strip() == original.strip():
            self._set_status("Already fine, nothing changed", "ready")
            return
        if self._assistant_trial:
            left = hotkey_settings.use_feature_trial("assistant")
            status = (
                f"{self._assistant_label}: done. {left} free tr{'ies' if left != 1 else 'y'} left"
            )
        else:
            status = f"{self._assistant_label}: done"
        # Only if the last dictation is still what the model saw.
        self._handle_rewrite_command(
            lambda old: new if old == original else None, status, self._hands_free_block_text()
        )

    # -- The Ask key (app/ask_key.py, core/ask_library.py) -------------------

    def _on_ask_spoken(self, text: str) -> None:
        """What was said while holding the Ask key. With text selected it is an
        instruction for that text; with nothing selected, a question answered
        from the Library. Pro, with a few free tries of each."""
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)
        text = (text or "").strip()
        if not text:
            self._set_status("No speech recognized", "ready")
            self._indicator.flash_error("Didn't catch that")
            return
        if not self._ask_grabber.done:
            # The app is still copying; try again in a moment.
            QTimer.singleShot(150, lambda: self._on_ask_spoken(text))
            return
        selection = self._ask_grabber.text
        target = self._ask_grabber.hwnd
        feature = "ask_edit" if selection else "ask_library"
        self.transcript_area.append(
            f"[Ask key, {'on the selection' if selection else 'your Library'}] {text}"
        )
        is_pro = hotkey_license.is_pro()
        if not is_pro and hotkey_settings.get_feature_trials_left(feature) <= 0:
            self._set_status("The Ask key is a Pro feature", "error")
            self._indicator.flash_error("The Ask key is Pro")
            firstrun.step("pro_wall_seen", code="ask_key")
            return
        if not assistant.is_ready():
            self._set_status("Download the assistant on the Assistant page first", "error")
            self._indicator.flash_error("Assistant not downloaded")
            return
        if self._assistant_busy:
            self._set_status("Still working on the last one", "ready")
            return
        firstrun.feature(feature)
        self._assistant_busy = True
        self._ask_trial_feature = "" if is_pro else feature
        bridge = self._hotkey_bridge
        worker = self._assistant

        if selection:
            self._set_status("Working on the selection...", "transcribing")
            self._indicator.show_status("Working on it...")

            def _edit() -> None:
                try:
                    edited = worker.edit(selection, text)
                    bridge.ask_done.emit("edit", (selection, edited, target), None)
                except assistant.AssistantError as exc:
                    bridge.ask_done.emit("edit", None, str(exc))
                except Exception:  # noqa: BLE001 -- never let a model problem crash dictation
                    bridge.ask_done.emit("edit", None, "The assistant failed")

            threading.Thread(target=_edit, daemon=True).start()
            return

        self._set_status("Looking in your Library...", "transcribing")
        self._indicator.show_status("Looking it up...")

        def _ask() -> None:
            try:
                sources, _window = ask_library.find_sources(library.all_items(), text)
                if not sources:
                    bridge.ask_done.emit("ask", (text, None, [], False), None)
                    return
                reply = worker.answer(ask_library.build_messages(text, sources))
                bridge.ask_done.emit(
                    "ask", (text, ask_library.read_answer(reply), sources, True), None
                )
            except assistant.AssistantError as exc:
                bridge.ask_done.emit("ask", None, str(exc))
            except Exception:  # noqa: BLE001
                bridge.ask_done.emit("ask", None, "Could not search your Library")

        threading.Thread(target=_ask, daemon=True).start()

    def _use_ask_trial(self) -> str:
        """Counts a free try when one was used; the note to show, or ''."""
        feature, self._ask_trial_feature = self._ask_trial_feature, ""
        if not feature:
            return ""
        left = hotkey_settings.use_feature_trial(feature)
        return (
            f"{left} free tr{'ies' if left != 1 else 'y'} left. The Ask key is a Pro feature."
            if left
            else "Last free try used. The Ask key is a Pro feature."
        )

    def _on_ask_done(self, kind: str, result, error) -> None:  # noqa: ANN001
        self._assistant_busy = False
        self._indicator.hide_indicator()
        if error or result is None:
            self._ask_trial_feature = ""
            self._set_status(error or "The assistant failed", "error")
            self._indicator.flash_error(error or "The assistant failed")
            return
        if kind == "ask":
            question, answer, sources, asked_model = result
            # A free try counts only when it found an answer.
            note = self._use_ask_trial() if asked_model and answer else ""
            self._ask_trial_feature = ""
            self._set_status(
                "Answered from your Library" if answer else "Not in your Library", "ready"
            )
            show_answer_dialog(
                self, question, answer, sources, note, SETTINGS_DIALOG_STYLESHEET
            )
            return

        original, new, target = result
        if new.strip() == original.strip():
            self._ask_trial_feature = ""
            self._set_status("Already fine, nothing changed", "ready")
            return
        if target is None or foreground_window_handle() != target:
            self._ask_trial_feature = ""
            self._set_status("Not typed: the active window changed", "error")
            self._indicator.flash_error("Not typed, window changed")
            return
        if focused_is_password():
            self._ask_trial_feature = ""
            self._set_status("Not typed: the box is a password field", "error")
            return
        note = self._use_ask_trial()
        # The selection is still selected, so typing replaces it. The last
        # dictation is no longer where "scratch that" or "make it formal" expect
        # it, so those stop applying to it.
        self._last_typed_text = ""
        self._last_typed_hwnd = None
        self._clear_redo()
        typing_delay = hotkey_settings.get_typing_delay_ms() / 1000

        def _type() -> None:
            with self._typing_lock:
                try:
                    # Line breaks as Shift+Enter: in a chat box Enter alone
                    # sends the message, so bullet points went out one per line.
                    for i, line in enumerate(new.replace("\r\n", "\n").split("\n")):
                        if i:
                            keyboard.send("shift+enter")
                        if line:
                            keyboard.write(line, delay=typing_delay)
                except Exception:  # noqa: BLE001
                    pass

        threading.Thread(target=_type, daemon=True).start()
        self._set_status(f"Done. {note}".strip(), "ready")
        self._indicator.flash_success("Done")

    # -- The Translate key (core/translate.py) -------------------------------

    def _translate_target(self) -> str:
        """The focused app's profile `translate_to`, else Settings."""
        target = getattr(self, "_recording_profile", {}).get("translate_to")
        return target if target in translate.LANGUAGE_NAMES else (
            hotkey_settings.get_translate_target()
        )

    def _translate_router(self) -> engines.SpeechRouter | None:
        """A SpeechRouter over the loaded Whisper, so the Translate key can use
        the extra models even when the speech engine is set to Whisper."""
        if isinstance(self.transcriber, engines.SpeechRouter):
            return self.transcriber
        if self.transcriber is None:
            return None
        router = getattr(self, "_translate_router_cache", None)
        if router is None or router.whisper is not self.transcriber:
            router = engines.SpeechRouter(self.transcriber, engines.SPEECH_ENGINE_WHISPER)
            self._translate_router_cache = router
        return router

    def _translate_hearing_plan(self, language: str | None) -> tuple[tuple[str, ...], str | None]:
        """The hearing picked on the Translate page. Outside Arabic: the best
        downloaded model for the language, whatever speech model is chosen for
        dictation (a Whisper user still gets Nemotron for Hindi), and with
        "both" a second model to compare."""
        ready = engines.ready_models(language) if language and language != "ar" else ()
        return translate.hearing_plan(hotkey_settings.get_translate_hearing(), language, ready)

    def _translate_hearing_transcriber(self, language: str | None, audio: np.ndarray):  # noqa: ANN202
        """What hears a Translate key dictation: the model picked on the
        Translate page for Arabic (core/translate.py hearing_plan). For "both",
        the audio is kept for the second model, heard while translating."""
        prefer, second = self._translate_hearing_plan(language)
        router = self._translate_router() if prefer else None
        if router is None:
            return self.transcriber
        if second is not None:
            self._translate_second_hearing = (router, second, audio, language)
        return engines.PreferringRouter(router, prefer)

    def _on_translate_spoken(self, text: str) -> None:
        """What was said while holding the Translate key: formatted like a
        dictation, translated by the local assistant, then typed. Pro, with a
        few free tries."""
        # The audio kept for a second hearing is dropped whatever happens next.
        second, self._translate_second_hearing = self._translate_second_hearing, None
        text = (text or "").strip()
        if not text:
            self._deliver_text("")
            return
        is_pro = hotkey_license.is_pro()
        if not is_pro and hotkey_settings.get_feature_trials_left("translate") <= 0:
            self.record_button.setEnabled(True)
            self._set_import_enabled(True)
            self._set_status("The Translate key is a Pro feature", "error")
            self._indicator.flash_error("The Translate key is Pro")
            firstrun.step("pro_wall_seen", code="translate_key")
            return
        if not assistant.translate_ready():
            self.record_button.setEnabled(True)
            self._set_import_enabled(True)
            self._set_status("Download the assistant on the Assistant page first", "error")
            self._indicator.flash_error("Assistant not downloaded")
            return
        if self._assistant_busy:
            self.record_button.setEnabled(True)
            self._set_import_enabled(True)
            self._set_status("Still working on the last one", "ready")
            return
        # No spoken commands here: "make it formal" in Arabic is something to
        # translate, not an instruction.
        source_text = self._finish_formatting(text, is_pro, False, None)
        # The key's own language override is cleared once transcription starts,
        # so it is read again here.
        source = hotkey_settings.get_translate_source()
        if source is None:
            profile = getattr(self, "_recording_profile", {})
            source = profile.get("language") if "language" in profile else (
                hotkey_settings.get_language()
            )
        target = self._translate_target()
        firstrun.feature("translate")
        if translate.same_language(source, target):
            # Spoken in the language it should be typed in: nothing to translate.
            self._deliver_text(source_text)
            return
        packs = getattr(self, "_recording_profile", {}).get("packs")
        keep = translate.terms_to_keep(source_text, hotkey_settings.correction_terms(packs))
        self._assistant_busy = True
        self._translate_trial = not is_pro
        # Try harder would redo the speech, not the translation.
        self._last_audio = None
        name = translate.language_name(target)
        self._set_status(f"Translating to {name}...", "transcribing")
        self._indicator.show_status(f"Translating to {name}...")
        bridge = self._hotkey_bridge
        worker = self._assistant

        def _run() -> None:
            alternate = None
            try:
                if second is not None:
                    # "Both": the other model's hearing of the same audio, so the
                    # translator can fix a word one of them misheard.
                    router, model_id, audio, language = second
                    alternate = router.transcribe_with(model_id, audio, language)
                result = worker.translate(source_text, target, source, keep, alternate)
                disputed = translate.disputed_numbers(source_text, alternate)
                bridge.translate_done.emit(
                    (source_text, result, source, target, disputed), None
                )
            except assistant.AssistantError as exc:
                bridge.translate_done.emit((source_text, None, source, target, []), str(exc))
            except Exception:  # noqa: BLE001 -- never let a model problem crash dictation
                failed = "Translation failed"
                bridge.translate_done.emit((source_text, None, source, target, []), failed)

        threading.Thread(target=_run, daemon=True).start()

    def _on_translate_done(self, result, error) -> None:  # noqa: ANN001
        self._assistant_busy = False
        original, translated, source, target, disputed = result
        if error or not translated:
            self._translate_trial = False
            self.record_button.setEnabled(True)
            self._set_import_enabled(True)
            self._indicator.hide_indicator()
            # What was said stays visible, so it is not lost.
            self.transcript_area.append(f"[Not translated] {original}")
            self._set_status(error or "Translation failed", "error")
            self._indicator.flash_error(error or "Translation failed")
            return
        note = ""
        if self._translate_trial:
            self._translate_trial = False
            left = hotkey_settings.use_feature_trial("translate")
            note = (
                f" {left} free tr{'ies' if left != 1 else 'y'} left; the Translate key is Pro."
                if left
                else " Last free try used; the Translate key is Pro."
            )
        # The two hearings disagreed on a number: the translation used one of
        # them, so the user checks it (2026-11-30 test: both picked 120 for 125).
        check = (
            f" Check the number: the two hearings disagreed ({' or '.join(disputed)})."
            if disputed
            else ""
        )
        self._last_translation = {
            "original": original,
            "translated": translated,
            "check": check.strip(),
        }
        self._refresh_translate_page()
        self.transcript_area.append(
            f"[You said, {translate.language_name(source)}] {original}"
            if source
            else f"[You said] {original}"
        )
        self._deliver_text(translated)
        if self.tray_icon is not None and translated:
            self._show_balloon(
                f"Translated to {translate.language_name(target)}"
                + (": check the number" if disputed else ""),
                (f"{check.strip()}\n" if disputed else "")
                + f"You said: {original[:200]}{'...' if len(original) > 200 else ''}"
                "\nClick to copy what you said.",
                QSystemTrayIcon.MessageIcon.Warning
                if disputed
                else QSystemTrayIcon.MessageIcon.Information,
                8000 if disputed else 6000,
                lambda: QApplication.clipboard().setText(original),
            )
        if note or check:
            self._set_status(
                f"Translated to {translate.language_name(target)} and typed.{check}{note}",
                "error" if check else "ready",
            )

    # -- Form fill (core/form_fill.py, core/form_fields.py) -----------------

    def _form_fill_wanted(self, text: str) -> bool:
        """Cheap checks only: the setting, the sentence's shape, a window to
        fill. The window's boxes are read later, on a worker thread."""
        return (
            hotkey_settings.get_form_fill_enabled()
            and self._recording_target_hwnd is not None
            and not self._inbox_session
            and form_fill.starts_like_a_form(text)
        )

    def _start_form_fill(self, text: str) -> None:
        """Reads the boxes of the window dictated into and fills the ones the
        sentence names, on a worker thread. Pro, with a few free tries; once
        those are used up the sentence is typed as usual."""
        if not hotkey_license.is_pro() and hotkey_settings.get_feature_trials_left(
            "form_fill"
        ) <= 0:
            self._on_transcribed(text, form_checked=True)
            firstrun.step("pro_wall_seen", code="form_fill")
            # Said after the typing, which shows its own "Typed" status and pill.
            note = "Form fill is a Pro feature, so this was typed as usual"
            self._set_status(note, "ready")
            QTimer.singleShot(
                400,
                lambda: self._after_typing(
                    lambda: self._indicator.flash_error("Form fill is Pro: typed instead", 3500)
                ),
            )
            return
        target = self._recording_target_hwnd
        typing_delay = hotkey_settings.get_typing_delay_ms() / 1000
        bridge = self._hotkey_bridge
        self._set_status("Filling the form...", "transcribing")

        def _type_value(value: str, select_all: bool) -> None:
            # Replaces what a text box holds, typed like any dictation. A
            # dropdown picks its option from the name typed quickly.
            if select_all:
                # Ctrl+End then Ctrl+Shift+Home selects everything; older
                # Windows text boxes ignore Ctrl+A.
                keyboard.send("ctrl+end")
                keyboard.send("ctrl+shift+home")
            keyboard.write(value, delay=typing_delay if select_all else 0.02)

        def _work() -> None:
            result = None
            with self._typing_lock:
                try:
                    focus_window(target)
                    if self._wait_for_foreground(target) and not focused_is_password():
                        result = form_fields.fill_form(
                            target, lambda fields: form_fill.plan(text, fields), _type_value
                        )
                except Exception:  # noqa: BLE001 -- never let a form break dictation
                    result = None
            bridge.form_filled.emit(text, result)

        threading.Thread(target=_work, daemon=True).start()

    def _on_form_filled(self, text: str, result) -> None:  # noqa: ANN001
        if not result or result[0] == 0:
            # No form for this sentence here (or no box took its text): type it.
            self._on_transcribed(text, form_checked=True)
            return
        filled, planned = result
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)
        firstrun.feature("form_fill")
        self.transcript_area.append(text)
        hotkey_settings.record_dictation(len(text.split()))
        history.add_entry(text, self._last_recording_duration, keep_text=library.keeps_text())
        telemetry.send_dictation_used()
        self._refresh_history_feed()
        # Not one block of text, so "scratch that" and Try harder do not apply.
        self._last_typed_text = ""
        self._clear_redo()
        boxes = f"{filled} box{'es' if filled != 1 else ''}"
        status = f"Filled {boxes}" + (f" of {planned}" if filled < planned else "")
        if not hotkey_license.is_pro():
            left = hotkey_settings.use_feature_trial("form_fill")
            status += f". {left} free form fill{'s' if left != 1 else ''} left"
        self._set_status(status, "ready")
        self._indicator.flash_success(f"Filled {boxes}")
        self._after_first_dictation()

    def _handle_send_command(self) -> None:
        """Spoken "send it" (opt-in): presses Enter in the app being dictated
        into. Refuses if that window is no longer the active one, and when
        VoxScribe itself is the active window, where Enter means nothing."""
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)
        if self.isActiveWindow():
            self._set_status("Click into the app you want to send from first", "error")
            self._indicator.flash_error("Click into an app first")
            return
        if (
            self._last_typed_hwnd is not None
            and foreground_window_handle() != self._last_typed_hwnd
        ):
            self._set_status("Can't send -- active window changed", "error")
            self._indicator.flash_error("Can't send, window changed")
            return
        try:
            keyboard.send("enter")
        except Exception:  # noqa: BLE001
            pass
        # It was sent, so a later "scratch that" must not Backspace into
        # whatever comes next in that window.
        self._last_typed_text = ""
        self._last_typed_hwnd = None
        self._set_status("Pressed Enter", "ready")
        self._indicator.flash_success("Sent")

    def _on_transcribe_failed(self, message: str) -> None:
        self.transcript_area.append(f"[error] {message}")
        self._set_status("Ready", "ready")
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)
        self._indicator.flash_error("Transcription failed")

    # -- import existing audio/video file ---------------------------------

    def import_audio_file(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Import Audio or Video",
            "",
            "Audio/Video Files (*.wav *.mp3 *.m4a *.mp4 *.mov *.flac *.ogg *.wma *.aac *.webm "
            "*.opus);;"
            "All Files (*)",
        )
        if paths:
            self._begin_import(paths)

    def import_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Choose a folder of audio or video files"
        )
        if folder:
            self._begin_import([folder])

    # -- import from a direct link -------------------------------------------

    def import_link(self) -> None:
        """Asks for a direct audio or video link, downloads it into
        Documents\\VoxScribe Links, then imports it like a picked file. Pro,
        with a few free tries. Only the download uses the internet."""
        if self._meeting.busy:
            self._set_status("Finish the meeting before importing files", "error")
            return
        if not self.import_button.isEnabled() or self._import_active():
            self._set_status("Wait for the current job to finish", "error")
            return
        if hotkey_settings.get_offline_mode_enabled():
            self._show_link_message(
                "Offline mode is on",
                "Importing from a link needs the internet for the download, and offline "
                "mode blocks every connection. Turn offline mode off in Settings, or "
                "download the file yourself and use Import Audio.",
            )
            return
        firstrun.feature("link_import")
        if not hotkey_license.is_pro() and (
            hotkey_settings.get_feature_trials_left("link_import") <= 0
        ):
            self._offer_link_pro()
            return

        clipboard = QApplication.clipboard().text().strip()
        suggested = clipboard if clipboard.lower().startswith(("http://", "https://")) else ""
        text, accepted = _ask_text(
            self,
            "Import from a link",
            (
                "Paste a direct link to an audio or video file.\n"
                if store.is_store()
                else "Paste a link to an audio or video file, or to a video on a site like "
                "YouTube.\n"
            )
            + "Only the download uses the internet. The audio is saved in "
            "Documents\\VoxScribe Links and transcribed on this PC with your own model "
            "and word lists.\nOnly use links you have the right to transcribe.",
            suggested,
        )
        if not accepted:
            return
        url = link_import.clean_url(text)
        problem = link_import.check_url(url)
        if problem:
            self._show_link_message("Cannot use that link", problem)
            return
        # A video site link is looked up first (title, length, captions) so
        # the choice between transcribing here and the site's captions can
        # show how long each takes.
        if site_link.is_site(url):
            self._start_link_download(url, mode=LinkDownloadThread.LOOK_UP)
        else:
            self._start_link_download(url)

    def _on_link_info(self, info: site_link.VideoInfo) -> None:
        self._end_link_download()
        mode = self._ask_site_route(info)
        if mode is not None:
            self._start_link_download(self._link_url, mode=mode)

    def _ask_site_route(self, info: site_link.VideoInfo) -> str | None:
        """For a video site link: transcribe the audio here (the default), or
        take the site's own captions when it has some. Returns the thread mode,
        or None to cancel."""
        language = hotkey_settings.get_language()
        box = QMessageBox(self)
        box.setWindowTitle("How should this video be transcribed?")
        length = f" ({estimate.describe_length(info.duration)})" if info.duration else ""
        box.setText(f"{info.title}{length}")
        here_text = "On this PC: "
        if info.duration:
            here_text += (
                estimate.transcribe_time(info.duration, hotkey_settings.get_transcribe_speed())
                + " on this computer. "
            )
        here_text += "More accurate, and uses your model, word lists and custom words."
        if info.captions == "written":
            site_text = "The site's captions: written by a person, ready in seconds."
        elif info.captions == "automatic":
            site_text = (
                "The site's captions: made automatically by the site, ready in seconds, "
                "but they often get names, terms and accents wrong."
            )
        else:
            site_text = (
                "This video has no captions"
                + (f" in {site_link.language_name(language)}" if language else "")
                + ", so it can only be transcribed on this PC."
            )
        box.setInformativeText(f"{here_text}\n\n{site_text}")
        box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
        here = box.addButton("Transcribe on this PC", QMessageBox.AcceptRole)
        site = (
            box.addButton("Use the site's captions", QMessageBox.ActionRole)
            if info.captions
            else None
        )
        box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(here)
        box.exec()
        clicked = box.clickedButton()
        if clicked is here:
            return LinkDownloadThread.AUDIO
        if site is not None and clicked is site:
            return LinkDownloadThread.CAPTIONS
        return None

    def _start_link_download(
        self, url: str, *, get_helper: bool = False, mode: str = LinkDownloadThread.AUDIO
    ) -> None:
        self._link_url = url
        self._link_mode = mode
        self._link_stage = "Downloading"
        self._link_worker = LinkDownloadThread(
            url,
            link_import.DEFAULT_FOLDER,
            get_helper=get_helper,
            mode=mode,
            language=hotkey_settings.get_language(),
            save_srt=self.export_srt_checkbox.isChecked(),
        )
        self._link_worker.progress.connect(self._on_link_progress)
        self._link_worker.stage.connect(self._on_link_stage)
        self._link_worker.done.connect(self._on_link_downloaded)
        self._link_worker.captions_done.connect(self._on_link_captions)
        self._link_worker.no_captions.connect(self._on_link_no_captions)
        self._link_worker.info_found.connect(self._on_link_info)
        self._link_worker.failed.connect(self._on_link_failed)
        self._link_worker.needs_helper.connect(self._on_link_needs_helper)
        self._link_worker.cancelled.connect(self._on_link_cancelled)
        self.record_button.setEnabled(False)
        self._set_import_enabled(False)
        animate_progress(self._batch_progress, 0)
        self._batch_progress.show()
        self._batch_pause_button.hide()
        self._batch_retry_button.hide()
        self._batch_open_button.hide()
        self._batch_cancel_button.show()
        self._batch_label.setText("Downloading...")
        self._batch_bar.show()
        self._set_status("Downloading the file...", "loading")
        self._link_worker.start()

    def _on_link_stage(self, stage: str) -> None:
        self._link_stage = stage
        animate_progress(self._batch_progress, 0)
        self._batch_label.setText(f"{stage}...")
        self._set_status(f"{stage}...", "loading")

    def _on_link_progress(self, percent: int, size_text: str) -> None:
        stage = getattr(self, "_link_stage", "Downloading")
        if percent >= 0:
            animate_progress(self._batch_progress, percent)
            self._batch_label.setText(f"{stage}... {percent}% ({size_text})")
        else:
            self._batch_label.setText(f"{stage}... {size_text}")

    def _end_link_download(self) -> None:
        worker, self._link_worker = self._link_worker, None
        if worker is not None:
            # The thread sends its result as its last step, so it is ending
            # now. Let it finish before the reference goes: dropping a running
            # QThread aborts the whole app.
            worker.wait(5000)
        self._batch_bar.hide()
        self._batch_cancel_button.hide()
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)
        self._set_status("Ready", "ready")

    def _on_link_captions(self, captions: site_link.Captions) -> None:
        self._end_link_download()
        self.files_area.append(
            f"[{captions.title}] (the site's own captions, may contain mistakes) "
            f"{captions.text}"
        )
        if captions.srt_path is not None:
            self.files_area.append(f"  saved: {captions.srt_path.name}")
        if library.keeps_text():
            file_library.add(
                captions.title, self._link_url, file_library.KIND_CAPTIONS, captions.text
            )
        self._refresh_recent()
        self._note_link_trial()
        self._set_status("Captions added", "ready")

    def _on_link_no_captions(self, message: str) -> None:
        self._end_link_download()
        if self._ask_link_question(
            "No captions",
            message,
            "Transcribe the audio on this PC instead?",
            "Transcribe on this PC",
        ):
            self._start_link_download(self._link_url)

    def _note_link_trial(self) -> None:
        if not hotkey_license.is_pro():
            left = hotkey_settings.use_feature_trial("link_import")
            self.files_area.append(
                f"Free link import used, {left} left. Import from a link is a Pro feature."
                if left
                else "Last free link import used. Import from a link is a Pro feature."
            )

    def _on_link_downloaded(self, path: str) -> None:
        self._end_link_download()
        self._link_origins[path] = self._link_url
        self.files_area.append(f"Downloaded to {path}")
        self._note_link_trial()
        self._begin_import([path])

    def _on_link_failed(self, message: str, can_update: bool) -> None:
        self._end_link_download()
        self._set_status("Download failed", "error")
        if not can_update:
            self._show_link_message("Could not download that link", message)
            return
        if self._ask_link_question(
            "Could not download that link",
            message,
            "Sites change often, and the free download helper is updated to follow "
            f"them. Update it now ({site_link.HELPER_SIZE_TEXT}, from its official "
            "page) and try again?",
            "Update and try again",
        ):
            self._start_link_download(
                self._link_url, get_helper=True, mode=self._link_mode
            )

    def _on_link_needs_helper(self) -> None:
        self._end_link_download()
        if self._ask_link_question(
            "Get the download helper?",
            "To take the audio from a video site, VoxScribe uses yt-dlp, a free open "
            f"source download helper ({site_link.HELPER_SIZE_TEXT}).",
            "It is downloaded once from its official page, checked against its "
            "published checksum, and kept on this PC. Only the audio is downloaded, and "
            "it is transcribed here, never by an online service.",
            "Download helper",
        ):
            self._start_link_download(
                self._link_url, get_helper=True, mode=self._link_mode
            )

    def _ask_link_question(self, title: str, text: str, info: str, yes: str) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setText(text)
        box.setInformativeText(info)
        box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
        yes_button = box.addButton(yes, QMessageBox.AcceptRole)
        box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(yes_button)
        box.exec()
        return box.clickedButton() is yes_button

    def _on_link_cancelled(self) -> None:
        self._end_link_download()
        self._set_status("Download stopped", "ready")

    def _show_link_message(self, title: str, text: str) -> None:
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setText(text)
        box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
        box.exec()

    def _offer_link_pro(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("Import from a link is a Pro feature")
        box.setText(
            f"Your {hotkey_settings.FREE_FEATURE_TRIALS} free link imports are used up. "
            "Importing from a link is part of VoxScribe Pro."
        )
        box.setInformativeText(
            "You can still download the file yourself and use Import Audio for free."
        )
        box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
        pro_button = box.addButton("Get Pro", QMessageBox.AcceptRole)
        box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(pro_button)
        firstrun.step("pro_wall_seen", code="link_import")
        box.exec()
        if box.clickedButton() is pro_button:
            firstrun.step("pro_buy_clicked", code="link_import")
            webbrowser.open("https://hmamster3.gumroad.com/l/tbsfom?utm_source=windows_app")

    def dragEnterEvent(self, event) -> None:  # noqa: N802, ANN001
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802, ANN001
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self._show_files_page()
            self._begin_import(paths)

    def _begin_import(self, paths: list[str], retry: bool = False) -> None:
        """Starts an import from picked files, a picked folder or a drop. One
        file is free; several files or a folder is a batch: Pro, with a couple
        of free runs so it can be tried first."""
        self._show_files_page()
        if self._meeting.busy:
            self._set_status("Finish the meeting before importing files", "error")
            return
        if not self.import_button.isEnabled() or self._import_active():
            self._set_status("Wait for the current job to finish", "error")
            return
        files = batch.collect_media(paths)
        if not files:
            self._set_status("No audio or video files found", "error")
            return
        is_batch = len(files) > 1 or any(os.path.isdir(p) for p in paths)
        firstrun.feature("batch_import" if is_batch else "file_import")

        trial_note = ""
        if is_batch and not retry and not hotkey_license.is_pro():
            if hotkey_settings.get_batch_trials_left() <= 0:
                self._offer_batch_pro(files)
                return
            left = hotkey_settings.use_batch_trial()
            trial_note = (
                f"Free batch run used, {left} left. Batch import is a Pro feature."
                if left
                else "Last free batch run used. Batch import is a Pro feature."
            )

        if is_batch and not self.export_srt_checkbox.isChecked():
            # A batch that saves no files would only fill the transcript box.
            self.export_srt_checkbox.setChecked(True)
            trial_note = (trial_note + " " if trial_note else "") + (
                "Save .srt captions was turned on so the batch saves a file for each one."
            )

        skipped: list[str] = []
        if is_batch and self.export_srt_checkbox.isChecked():
            files, skipped = batch.split_done(files)
            if not files:
                self._set_status("Every file there already has an .srt", "ready")
                return

        if trial_note:
            self.files_area.append(trial_note)
        self._import_queue = list(files)
        self._batch = (
            {
                "total": len(files),
                "done": 0,
                "failed": 0,
                "skipped": len(skipped),
                "saved": 0,
                "paths": list(files),
                "results": [{"path": p, "status": "skipped"} for p in skipped],
                "cancelled": False,
                "paused": False,
            }
            if is_batch
            else None
        )
        self._batch_folder = None
        self._batch_retry_button.hide()
        self._retry_paths = []
        if is_batch:
            animate_progress(self._batch_progress, 0)
            self._batch_progress.show()
            self._batch_pause_button.setText("Pause")
            self._batch_pause_button.show()
            self._batch_cancel_button.show()
            self._batch_open_button.hide()
            self._batch_label.setText(f"Starting {len(files)} files...")
            self._batch_bar.show()
        else:
            self._batch_bar.hide()
        self.record_button.setEnabled(False)
        self._set_import_enabled(False)
        self._process_next_import_file()

    def _offer_batch_pro(self, files: list[str]) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("Batch import is a Pro feature")
        box.setText(
            f"That is {len(files)} files. Importing several files or a folder at once "
            "is part of VoxScribe Pro, and your 2 free batch runs are used up."
        )
        box.setInformativeText(
            "You can still import one file at a time for free, or get Pro with a one-time payment."
        )
        box.setStyleSheet(MESSAGE_BOX_STYLESHEET)
        pro_button = box.addButton("Get Pro", QMessageBox.AcceptRole)
        first_button = box.addButton("Import first file only", QMessageBox.ActionRole)
        box.addButton("Cancel", QMessageBox.RejectRole)
        box.setDefaultButton(pro_button)
        firstrun.step("pro_wall_seen", code="batch")
        box.exec()
        if box.clickedButton() is pro_button:
            firstrun.step("pro_buy_clicked", code="batch")
            webbrowser.open("https://hmamster3.gumroad.com/l/tbsfom?utm_source=windows_app")
        elif box.clickedButton() is first_button:
            self._begin_import(files[:1])

    def _toggle_import_pause(self) -> None:
        if self._batch is None or self._file_worker is None:
            return
        paused = not self._batch["paused"]
        self._batch["paused"] = paused
        self._file_worker.set_paused(paused)
        self._batch_pause_button.setText("Resume" if paused else "Pause")
        self._refresh_batch_label(None)

    def _cancel_import(self) -> None:
        if self._link_worker is not None and self._link_worker.isRunning():
            self._batch_label.setText("Stopping the download...")
            self._link_worker.request_stop()
            return
        if self._batch is None:
            return
        self._batch["cancelled"] = True
        self._import_queue = []
        self._batch_label.setText("Stopping after this part...")
        if self._file_worker is not None:
            self._file_worker.request_stop()

    def _retry_batch(self) -> None:
        paths = list(self._retry_paths)
        if paths:
            self._begin_import(paths, retry=True)

    def _open_batch_folder(self) -> None:
        if self._batch_folder and os.path.isdir(self._batch_folder):
            os.startfile(self._batch_folder)  # noqa: S606

    def _refresh_batch_label(self, percent: int | None) -> None:
        if self._batch is None:
            return
        b = self._batch
        number = min(b["total"], b["done"] + b["failed"] + 1)
        text = f"File {number} of {b['total']}"
        if b["paused"]:
            text += " (paused)"
        elif percent is not None:
            text += f", {percent}%"
        self._batch_label.setText(text)

    def _on_import_progress(self, percent: int) -> None:
        if self._batch is None:
            return
        b = self._batch
        animate_progress(
            self._batch_progress,
            batch.overall_percent(b["done"] + b["failed"], b["total"], percent),
        )
        self._refresh_batch_label(percent)

    def _on_import_cancelled(self) -> None:
        self._finish_import()

    def _finish_import(self) -> None:
        self.record_button.setEnabled(True)
        self._set_import_enabled(True)
        self._set_status("Ready", "ready")
        self._indicator.hide_indicator()
        b = self._batch
        self._batch = None
        if b is None:
            return
        summary = batch.format_summary(
            b["total"], b["done"], b["failed"], b["skipped"], b["saved"], b["cancelled"]
        )
        self.files_area.append(summary)
        handled = {r["path"] for r in b["results"]}
        results = b["results"] + [
            {"path": p, "status": "not run"} for p in b["paths"] if p not in handled
        ]
        folder = batch.common_folder(b["paths"])
        for line in batch.format_report(results, folder):
            self.files_area.append(line)
        self._retry_paths = batch.to_retry(results)
        self._batch_retry_button.setText(
            f"Retry {len(self._retry_paths)} file{'s' if len(self._retry_paths) != 1 else ''}"
        )
        self._batch_retry_button.setVisible(bool(self._retry_paths))
        self._batch_label.setText(summary)
        if not b["cancelled"]:
            animate_progress(self._batch_progress, 100)
        self._batch_pause_button.hide()
        self._batch_cancel_button.hide()
        self._batch_progress.hide()
        self._batch_folder = batch.common_folder(b["paths"])
        self._batch_open_button.setVisible(bool(self._batch_folder))
        if self.tray_icon is not None:
            self._tray_notify("VoxScribe", summary, QSystemTrayIcon.MessageIcon.Information, 5000)

    def _process_next_import_file(self) -> None:
        if not self._import_queue:
            self._finish_import()
            return

        path = self._import_queue.pop(0)
        remaining = len(self._import_queue)
        if self._batch is not None:
            status = f"Transcribing {Path(path).name}..."
            self._refresh_batch_label(0)
        else:
            status = (
                f"Transcribing file... ({remaining} more queued)"
                if remaining
                else "Transcribing file..."
            )
        self._set_status(status, "transcribing")
        self._indicator.show_status("transcribing")

        # Keep the previous worker referenced until its thread has really
        # finished: this slot runs right after its last emit(), so the QThread
        # may still be exiting, and dropping the last reference would destroy
        # a running thread.
        self._retired_file_workers = [w for w in self._retired_file_workers if w.isRunning()]
        if self._file_worker is not None and self._file_worker.isRunning():
            self._retired_file_workers.append(self._file_worker)

        self._file_worker = FileTranscribeThread(
            self.transcriber,
            path,
            hotkey_settings.get_language(),
            hotkey_settings.custom_vocabulary_prompt(),
            "translate" if hotkey_settings.get_translate_to_english_enabled() else "transcribe",
            self.export_srt_checkbox.isChecked(),
            self.export_extras_checkbox.isChecked() and hotkey_license.is_pro(),
            self.label_speakers_checkbox.isChecked() and hotkey_license.is_pro(),
            hotkey_settings.get_speaker_count(),
            hotkey_settings.get_speaker_names(),
            hotkey_settings.get_caption_line_chars(),
        )
        if self._batch is not None and self._batch["paused"]:
            self._file_worker.set_paused(True)
        self._file_worker.status.connect(lambda message: self._set_status(message, "transcribing"))
        self._file_worker.progress.connect(self._on_import_progress)
        self._file_worker.cancelled.connect(self._on_import_cancelled)
        self._file_worker.done.connect(lambda text, p=path: self._on_file_transcribed(text, p))
        self._file_worker.failed.connect(
            lambda message, p=path: self._on_file_transcribe_failed(message, p)
        )
        self._file_worker.start()

    def _on_file_transcribed(self, text: str, path: str) -> None:
        if text and hotkey_settings.get_cleanup_enabled():
            text = clean_transcript(text)
        if text:
            text = apply_short_forms(text)
            text = replacements.apply_replacements(text)
        if text:
            text = term_packs.correct_text(
                text, hotkey_settings.correction_terms(), hotkey_settings.correction_fuzzy_terms()
            )
        if text and hotkey_settings.get_arabic_terms_enabled():
            text = arabic_terms.apply_arabic_terms(text)
        label = f"[{Path(path).name}]"
        self.files_area.append(f"{label} {text if text else '[no speech recognized]'}")
        worker = self._file_worker
        if worker is not None and not worker.was_paused:
            hotkey_settings.record_transcribe_speed(worker.audio_seconds, worker.elapsed_seconds)
        origin = self._link_origins.pop(path, None)
        if text and library.keeps_text():
            file_library.add(
                Path(path).stem if origin else Path(path).name,
                origin or path,
                file_library.KIND_LINK if origin else file_library.KIND_FILE,
                text,
            )
            self._refresh_recent()
        if self._batch is not None:
            self._batch["done"] += 1
            if self._file_worker is not None and self._file_worker.srt_path:
                self._batch["saved"] += 1
            self._batch["results"].append(
                {
                    "path": path,
                    "status": "done",
                    "srt": self._file_worker.srt_path if self._file_worker else None,
                }
            )
        if self._file_worker is not None and self._file_worker.srt_path:
            self.files_area.append(f"  saved: {Path(self._file_worker.srt_path).name}")
        if self._file_worker is not None and self._file_worker.review_total:
            worker = self._file_worker
            self.files_area.append(
                f"  review: {worker.review_total} caption card"
                f"{'s' if worker.review_total != 1 else ''} to check "
                "(flagged only, nothing was changed)"
            )
            for note in worker.review_notes:
                self.files_area.append(f"    {note}")
        if self._file_worker is not None and self._file_worker.speaker_error:
            self.files_area.append(
                f"  could not label speakers: {self._file_worker.speaker_error}"
            )
        if self._file_worker is not None and self._file_worker.extra_paths:
            names = ", ".join(Path(p).name for p in self._file_worker.extra_paths)
            self.files_area.append(f"  saved: {names}")
        self._process_next_import_file()

    def _on_file_transcribe_failed(self, message: str, path: str) -> None:
        self.files_area.append(f"[{Path(path).name}] [error] {message}")
        if self._batch is not None:
            self._batch["failed"] += 1
            self._batch["results"].append({"path": path, "status": "failed", "error": message})
        self._process_next_import_file()
