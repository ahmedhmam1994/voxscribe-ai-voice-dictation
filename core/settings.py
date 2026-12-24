"""Persisted user settings (QSettings-backed, Windows registry under the
hood): the global hold-to-talk hotkey and its talk mode (hold vs. toggle),
whether VoxScribe launches automatically at Windows sign-in, the preferred
microphone device, the dictation language, whether filler-word cleanup
runs, a custom vocabulary list, an app-exclusion list, the Whisper model
size, whether recording plays a sound, and local usage stats.

The available hotkey choices are curated to F-keys and a few rarely-typed
keys rather than allowing an arbitrary key: since this is a *global*
hold-to-talk hotkey (registered system-wide, not just while VoxScribe has
focus), letting it land on a normal typing key (a letter, digit, space,
etc.) would make that key stop working for typing anywhere on the system
while VoxScribe is running.
"""

from __future__ import annotations

import sys
import winreg
from pathlib import Path

from PySide6.QtCore import QSettings

from core import store

DEFAULT_HOTKEY = "f9"

AVAILABLE_HOTKEYS = [
    "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
    "pause", "scroll lock", "insert", "left shift",
]

# Keys you also type with all day. They're only safe as a hold-to-talk
# trigger behind a hold delay (core/hold_gate.py): recording starts only if
# the key is held alone for a moment, so normal typing is unaffected.
HOLD_DELAY_HOTKEYS = {"left shift"}

_AUTO_START_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_AUTO_START_VALUE_NAME = "VoxScribe"


def _settings() -> QSettings:
    return QSettings("VoxScribe", "VoxScribe")


def get_hotkey() -> str:
    value = _settings().value("hotkey", DEFAULT_HOTKEY)
    return value if value in AVAILABLE_HOTKEYS else DEFAULT_HOTKEY


def set_hotkey(key: str) -> None:
    _settings().setValue("hotkey", key)


def _launch_command() -> str:
    """The command Windows should run at sign-in to relaunch VoxScribe.

    A frozen PyInstaller build's sys.executable *is* VoxScribe.exe, so it's
    launched directly. Running from source (python main.py during
    development), sys.executable is the interpreter, not the app -- point it
    at this repo's own main.py explicitly, or Windows would launch a bare
    Python REPL at sign-in instead of the app.
    """
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" {AUTOSTART_ARG}'
    main_py = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{sys.executable}" "{main_py}" {AUTOSTART_ARG}'


# Marks a launch by Windows at sign-in, so only a launch by hand opens the window.
AUTOSTART_ARG = "--autostart"


def refresh_auto_start() -> None:
    """Rewrites the sign-in entry when it predates AUTOSTART_ARG, so an
    older install stops opening the window at every sign-in."""
    if store.is_store():
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _AUTO_START_KEY_PATH) as key:
            value, _ = winreg.QueryValueEx(key, _AUTO_START_VALUE_NAME)
    except OSError:
        return
    if value != _launch_command():
        try:
            set_auto_start(True)
        except OSError:
            pass


def get_auto_start() -> bool:
    if store.is_store():
        return store.starts_with_windows()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _AUTO_START_KEY_PATH) as key:
            winreg.QueryValueEx(key, _AUTO_START_VALUE_NAME)
            return True
    except FileNotFoundError:
        return False


def set_auto_start(enabled: bool) -> None:
    """Not for the Store copy, where Windows Settings has the switch (core/store.py)."""
    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, _AUTO_START_KEY_PATH, 0, winreg.KEY_SET_VALUE
    ) as key:
        if enabled:
            winreg.SetValueEx(
                key, _AUTO_START_VALUE_NAME, 0, winreg.REG_SZ, _launch_command()
            )
        else:
            try:
                winreg.DeleteValue(key, _AUTO_START_VALUE_NAME)
            except FileNotFoundError:
                pass


def get_input_device() -> int | None:
    """None means auto-detect (the previous, only behavior) -- QSettings'
    Windows registry backend round-trips values as strings, so an empty
    string is the stored form of "no preference" rather than a missing key."""
    value = _settings().value("input_device", "")
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def get_input_device_name() -> str | None:
    """The chosen device's name and host API (core.audio_capture.device_label),
    which finds it again after device numbers shift. None for auto-detect, and
    for a choice saved before names were kept."""
    value = _settings().value("input_device_name", "")
    return str(value) if value else None


def set_input_device(device: int | None, name: str | None = None) -> None:
    _settings().setValue("input_device", "" if device is None else device)
    _settings().setValue("input_device_name", "" if device is None or not name else name)


DEFAULT_LANGUAGE = "en"

# (ISO 639-1 code or None for auto-detect, display name). DEFAULT_MODEL_SIZE
# in core/transcribe.py ("small", not "small.en") is already the
# multilingual Whisper model -- these aren't a different/bigger download,
# just previously-unexposed capability of the model already on disk. Not
# exhaustive (Whisper supports ~100 languages total) -- a practical, common
# subset rather than every possible code.
AVAILABLE_LANGUAGES: list[tuple[str | None, str]] = [
    (None, "Auto-detect"),
    ("en", "English"),
    ("es", "Spanish"),
    ("fr", "French"),
    ("de", "German"),
    ("it", "Italian"),
    ("pt", "Portuguese"),
    ("nl", "Dutch"),
    ("ru", "Russian"),
    ("zh", "Chinese"),
    ("ja", "Japanese"),
    ("ko", "Korean"),
    ("ar", "Arabic"),
    ("hi", "Hindi"),
    ("tr", "Turkish"),
    ("pl", "Polish"),
    ("uk", "Ukrainian"),
    ("vi", "Vietnamese"),
    ("th", "Thai"),
    ("id", "Indonesian"),
    ("el", "Greek"),
    ("he", "Hebrew"),
    ("cs", "Czech"),
    ("hr", "Croatian"),
    ("ro", "Romanian"),
    ("hu", "Hungarian"),
    ("fi", "Finnish"),
    ("sv", "Swedish"),
    ("da", "Danish"),
    ("no", "Norwegian"),
]

_AVAILABLE_LANGUAGE_CODES = {code for code, _ in AVAILABLE_LANGUAGES}


def get_language() -> str | None:
    """None means auto-detect. Defaults to "en" (not auto-detect) so
    upgrading VoxScribe doesn't silently change transcription behavior for
    anyone who never opens Settings -- this preserves the hardcoded
    language="en" this app always used before this setting existed."""
    value = _settings().value("language", DEFAULT_LANGUAGE)
    if value in (None, ""):
        return None
    return value if value in _AVAILABLE_LANGUAGE_CODES else DEFAULT_LANGUAGE


def set_language(language: str | None) -> None:
    _settings().setValue("language", "" if language is None else language)


def get_cleanup_enabled() -> bool:
    """Default True, preserving this app's original always-on behavior --
    core/cleanup.py's filler-word/formatting pass ran unconditionally
    before this setting existed."""
    value = _settings().value("cleanup_enabled", True)
    # QSettings' Windows registry backend round-trips bools as the strings
    # "true"/"false", not Python bools -- normalize both forms.
    if isinstance(value, str):
        return value.lower() == "true"
    return bool(value)


def set_cleanup_enabled(enabled: bool) -> None:
    _settings().setValue("cleanup_enabled", enabled)


def get_voice_commands_enabled() -> bool:
    """Default False (opt-in): someone who says the literal word "period" or
    "comma" mid-sentence would otherwise get a surprise symbol substitution
    the moment this feature shipped. See core/voice_commands.py."""
    value = _settings().value("voice_commands_enabled", False)
    if isinstance(value, str):
        return value.lower() == "true"
    return bool(value)


def set_voice_commands_enabled(enabled: bool) -> None:
    _settings().setValue("voice_commands_enabled", enabled)


def get_send_it_enabled() -> bool:
    """Default False (opt-in): "send it" presses Enter in the app, which can
    send a message the user meant to read through first."""
    value = _settings().value("send_it_enabled", False)
    if isinstance(value, str):
        return value.lower() == "true"
    return bool(value)


def set_send_it_enabled(enabled: bool) -> None:
    _settings().setValue("send_it_enabled", enabled)


def get_form_fill_enabled() -> bool:
    """Default True: a sentence fills a form only when it starts with a box's
    label and names at least two boxes in the window (core/form_fill.py), so
    ordinary dictation is never affected."""
    value = _settings().value("form_fill_enabled", True)
    if isinstance(value, str):
        return value.lower() == "true"
    return bool(value)


def set_form_fill_enabled(enabled: bool) -> None:
    _settings().setValue("form_fill_enabled", enabled)


def get_translate_to_english_enabled() -> bool:
    """Default False: most users dictate and want the words back in the
    language they spoke them in. When on, Whisper's own built-in
    X-to-English translation task runs instead of plain transcription --
    speak in any supported language, English text comes out. See
    core/transcribe.py's `task` parameter."""
    value = _settings().value("translate_to_english_enabled", False)
    if isinstance(value, str):
        return value.lower() == "true"
    return bool(value)


def set_translate_to_english_enabled(enabled: bool) -> None:
    _settings().setValue("translate_to_english_enabled", enabled)


def get_keep_mic_ready_enabled() -> bool:
    """Default False: keeping the mic open all the time shows Windows' mic
    in-use indicator constantly and can keep a Bluetooth headset in its
    lower-quality call mode. Opt-in, for people who want the first word
    never clipped. See core/audio_capture.py's RollingBuffer."""
    value = _settings().value("keep_mic_ready_enabled", False)
    if isinstance(value, str):
        return value.lower() == "true"
    return bool(value)


def set_keep_mic_ready_enabled(enabled: bool) -> None:
    _settings().setValue("keep_mic_ready_enabled", enabled)


def get_custom_vocabulary() -> list[str]:
    """Names/acronyms/terms Whisper tends to mishear -- fed to faster-whisper
    as an `initial_prompt` hint (see core/transcribe.py) to bias recognition
    toward them, the closest local equivalent to Wispr Flow's Dictionary
    feature. Stored as one comma-separated string since QSettings' registry
    backend doesn't cleanly round-trip lists."""
    value = _settings().value("custom_vocabulary", "")
    if not value:
        return []
    return [term.strip() for term in value.split(",") if term.strip()]


def set_custom_vocabulary(terms: list[str]) -> None:
    _settings().setValue("custom_vocabulary", ", ".join(t.strip() for t in terms if t.strip()))


def custom_vocabulary_prompt(
    packs: list[str] | None = None, context: list[str] | None = None
) -> str | None:
    """The actual string to pass as faster-whisper's initial_prompt, or None
    if there's no custom vocabulary set. faster-whisper/Whisper treats this
    as prior context text -- listing the terms in a plain sentence-like
    form biases the decoder toward recognizing them without instructing the
    model to literally transcribe this text itself."""
    from core import term_packs

    return term_packs.hint_prompt(
        _with_pro(get_enabled_packs() if packs is None else packs),
        get_custom_vocabulary(),
        context if get_window_context_enabled() else None,
    )


def get_window_context_enabled() -> bool:
    """Default True: names from the title of the window being typed into
    (core/screen_context.py) are passed to the speech model as hints. The title
    is read on this PC only."""
    value = _settings().value("window_context_enabled", True)
    if isinstance(value, str):
        return value.lower() == "true"
    return bool(value)


def set_window_context_enabled(enabled: bool) -> None:
    _settings().setValue("window_context_enabled", bool(enabled))


def get_enabled_packs() -> list[str]:
    """Ids of the term packs switched on (core/term_packs.py), none by default.
    Stored comma-separated for the same reason as the custom vocabulary."""
    value = _settings().value("enabled_term_packs", "")
    if not value:
        return []
    return [pack.strip() for pack in str(value).split(",") if pack.strip()]


def set_enabled_packs(pack_ids: list[str]) -> None:
    _settings().setValue("enabled_term_packs", ",".join(p.strip() for p in pack_ids if p.strip()))


def _with_pro(packs: list[str]) -> list[str]:
    """The packs plus their longer Pro lists when Pro is unlocked
    (core/term_packs.py, PRO_EXTENSIONS)."""
    from core import license, term_packs

    try:
        pro = license.is_pro()
    except Exception:  # noqa: BLE001 -- a license problem must not stop dictation
        pro = False
    return term_packs.with_pro(packs, pro)


def correction_terms(packs: list[str] | None = None) -> list[str]:
    """Custom vocabulary plus the enabled packs, for the correction pass over
    finished text (works with every speech model, not only Whisper). `packs`
    replaces the enabled packs for one app's profile."""
    from core import term_packs

    return term_packs.combined_terms(
        _with_pro(get_enabled_packs() if packs is None else packs), get_custom_vocabulary()
    )


def correction_fuzzy_terms(packs: list[str] | None = None) -> list[str]:
    """The rare pack terms (drug names) that may also be repaired when the
    speech model misspells them; see core/term_packs.py."""
    from core import term_packs

    return term_packs.combined_fuzzy_terms(
        _with_pro(get_enabled_packs() if packs is None else packs)
    )


DEFAULT_TALK_MODE = "hold"

AVAILABLE_TALK_MODES = [
    ("hold", "Hold to talk (release to stop)"),
    ("toggle", "Press to toggle (press again to stop)"),
]


def get_talk_mode() -> str:
    """"hold" preserves this app's original, only-ever behavior."""
    value = _settings().value("talk_mode", DEFAULT_TALK_MODE)
    valid = {mode for mode, _ in AVAILABLE_TALK_MODES}
    return value if value in valid else DEFAULT_TALK_MODE


def set_talk_mode(mode: str) -> None:
    _settings().setValue("talk_mode", mode)


def get_excluded_apps() -> list[str]:
    """Executable filenames (e.g. "keepass.exe") VoxScribe should refuse to
    dictate into, even via the global hotkey -- checked against
    core/focused_window.py's foreground_process_name() right before a
    recording starts."""
    value = _settings().value("excluded_apps", "")
    if not value:
        return []
    return [app.strip().lower() for app in value.split(",") if app.strip()]


def set_excluded_apps(apps: list[str]) -> None:
    _settings().setValue(
        "excluded_apps", ", ".join(a.strip().lower() for a in apps if a.strip())
    )


# Mirrors core/transcribe.py's DEFAULT_MODEL_SIZE ("small") as an independent
# literal rather than importing it -- core.transcribe imports faster_whisper,
# a heavy import not worth forcing on every caller of this settings module
# (e.g. tests/test_settings.py) just to read one string constant.
DEFAULT_MODEL_SIZE = "small"

# Plain names first, so the choice reads as speed against accuracy; the
# Whisper size stays in the label for people who know them. The bigger models
# run on the processor here and are much slower than Small (measured on an
# 8-thread laptop: a 15 s clip took Small 4.5 s and Large turbo 14 s), so the
# labels say so rather than letting "turbo" suggest it is fast.
AVAILABLE_MODEL_SIZES = [
    ("tiny", "Fastest: Tiny, least accurate (~75MB)"),
    ("base", "Fast: Base (~145MB)"),
    ("small", "Balanced: Small, recommended (~500MB)"),
    ("medium", "More accurate: Medium, slower than Small (~1.5GB) (Pro)"),
    ("large-v3-turbo", "Very accurate: Large turbo, about 3x slower than Small (~1.6GB) (Pro)"),
    ("large", "Most accurate: Large, the slowest (~3GB) (Pro)"),
]

# Larger models are gated behind a Pro license (see core/license.py) --
# free tier stays on tiny/base/small. Enforced both in the Settings UI
# (main_window.py disables these combo entries when not Pro) and as a
# defense-in-depth fallback in ModelLoaderThread, in case a size got
# persisted while Pro was active and the license was later removed.
PRO_MODEL_SIZES = {"medium", "large-v3-turbo", "large"}

# Large turbo was trained without Whisper's translation task, so "Translate to
# English" gives poor results with it. Settings says so when it is picked.
NO_TRANSLATE_MODEL_SIZES = {"large-v3-turbo"}

_AVAILABLE_MODEL_SIZE_CODES = {code for code, _ in AVAILABLE_MODEL_SIZES}


def get_model_size() -> str:
    value = _settings().value("model_size", DEFAULT_MODEL_SIZE)
    return value if value in _AVAILABLE_MODEL_SIZE_CODES else DEFAULT_MODEL_SIZE


def set_model_size(size: str) -> None:
    _settings().setValue("model_size", size)


def get_sound_enabled() -> bool:
    """Default False: recording was always silent before this setting
    existed -- an upgrade shouldn't suddenly start beeping at anyone."""
    value = _settings().value("sound_enabled", False)
    if isinstance(value, str):
        return value.lower() == "true"
    return bool(value)


def set_sound_enabled(enabled: bool) -> None:
    _settings().setValue("sound_enabled", enabled)


FREE_BATCH_TRIALS = 2


def get_batch_trials_left() -> int:
    """Free batch imports (several files or a folder) left for users without
    Pro. A single file import is always free."""
    try:
        used = int(_settings().value("batch_trials_used", 0))
    except (TypeError, ValueError):
        used = 0
    return max(0, FREE_BATCH_TRIALS - max(0, used))


def use_batch_trial() -> int:
    """Spends one free batch import and returns how many are left."""
    left = get_batch_trials_left()
    if left > 0:
        _settings().setValue("batch_trials_used", FREE_BATCH_TRIALS - left + 1)
    return max(0, left - 1)


# Pro features that can be tried a few times first. Each has its own counter.
FREE_FEATURE_TRIALS = 3
TRIAL_FEATURES = (
    "link_import", "summary", "assistant", "form_fill", "ask_edit", "ask_library", "hands_free",
    "translate",
)  # fmt: skip


def get_feature_trials_left(feature: str) -> int:
    """Free uses left of a Pro feature (see TRIAL_FEATURES) for users without Pro."""
    if feature not in TRIAL_FEATURES:
        raise ValueError(f"unknown trial feature: {feature}")
    try:
        used = int(_settings().value(f"trials_used_{feature}", 0))
    except (TypeError, ValueError):
        used = 0
    return max(0, FREE_FEATURE_TRIALS - max(0, used))


def use_feature_trial(feature: str) -> int:
    """Spends one free use of `feature` and returns how many are left."""
    left = get_feature_trials_left(feature)
    if left > 0:
        _settings().setValue(f"trials_used_{feature}", FREE_FEATURE_TRIALS - left + 1)
    return max(0, left - 1)


def _speed_key() -> str:
    """Speed is learned per engine and model, since each runs at its own pace."""
    return f"transcribe_speed/{get_speech_engine()}_{get_model_size()}"


def get_transcribe_speed() -> float | None:
    """Seconds of work per second of audio for file imports on this PC, with
    the current engine and model, or None before anything was measured."""
    try:
        value = float(_settings().value(_speed_key(), 0) or 0)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def record_transcribe_speed(audio_seconds: float, elapsed_seconds: float) -> None:
    """Learns from a finished import. Short clips are skipped (start-up time
    dominates them), and new results are blended with the old ones."""
    if audio_seconds < 30 or elapsed_seconds <= 0:
        return
    ratio = elapsed_seconds / audio_seconds
    old = get_transcribe_speed()
    _settings().setValue(_speed_key(), ratio if old is None else old * 0.6 + ratio * 0.4)


DEFAULT_CAPTION_LINE_CHARS = 42
MIN_CAPTION_LINE_CHARS = 20
MAX_CAPTION_LINE_CHARS = 80


def get_caption_line_chars() -> int:
    """Longest caption line in characters for imported .srt/.vtt files.
    0 turns splitting off and keeps Whisper's own segments."""
    try:
        value = int(_settings().value("caption_line_chars", DEFAULT_CAPTION_LINE_CHARS))
    except (TypeError, ValueError):
        return DEFAULT_CAPTION_LINE_CHARS
    if value <= 0:
        return 0
    return max(MIN_CAPTION_LINE_CHARS, min(MAX_CAPTION_LINE_CHARS, value))


def set_caption_line_chars(chars: int) -> None:
    chars = int(chars)
    clamped = 0 if chars <= 0 else max(MIN_CAPTION_LINE_CHARS, min(MAX_CAPTION_LINE_CHARS, chars))
    _settings().setValue("caption_line_chars", clamped)


DEFAULT_TYPING_DELAY_MS = 30
MIN_TYPING_DELAY_MS = 5
MAX_TYPING_DELAY_MS = 200


def get_typing_delay_ms() -> int:
    """Pause between typed characters. 30 ms by default: fast enough to
    feel instant, slow enough for chat boxes and rich-text editors that
    scramble characters when keystrokes arrive too quickly. Slow editors may
    need more, so it's adjustable in Settings."""
    try:
        value = int(_settings().value("typing_delay_ms", DEFAULT_TYPING_DELAY_MS))
    except (TypeError, ValueError):
        return DEFAULT_TYPING_DELAY_MS
    return max(MIN_TYPING_DELAY_MS, min(MAX_TYPING_DELAY_MS, value))


def set_typing_delay_ms(delay_ms: int) -> None:
    clamped = max(MIN_TYPING_DELAY_MS, min(MAX_TYPING_DELAY_MS, int(delay_ms)))
    _settings().setValue("typing_delay_ms", clamped)


def get_telemetry_enabled() -> bool:
    """Whether the anonymous usage pings (launch, first dictation, once a day
    when dictating; app version and OS only, see core/telemetry.py) are sent.
    Default True; users can switch them off."""
    value = _settings().value("telemetry_enabled", True)
    if isinstance(value, str):
        return value.lower() != "false"
    return bool(value)


def set_telemetry_enabled(enabled: bool) -> None:
    _settings().setValue("telemetry_enabled", "true" if enabled else "false")


def _get_flag(key: str) -> bool:
    value = _settings().value(key, False)
    if isinstance(value, str):
        return value.lower() == "true"
    return bool(value)


def get_code_dictation_enabled() -> bool:
    """Pro. Default off: spoken "camel case ..." and "open paren" are turned into
    code instead of prose. See core/code_dictation.py."""
    return _get_flag("code_dictation_enabled")


def set_code_dictation_enabled(enabled: bool) -> None:
    _settings().setValue("code_dictation_enabled", "true" if enabled else "false")


def get_offline_mode_enabled() -> bool:
    """Pro. Default off: blocks all network use by VoxScribe. See
    core/network_guard.py."""
    return _get_flag("offline_mode_enabled")


def set_offline_mode_enabled(enabled: bool) -> None:
    _settings().setValue("offline_mode_enabled", "true" if enabled else "false")


def get_appearance() -> str:
    """"dark" (default: the look VoxScribe has always had), "light", or "system"
    to follow Windows' app theme. Read once at start-up. See app/theme.py."""
    value = _settings().value("appearance", "dark")
    return value if value in ("dark", "light", "system") else "dark"


def set_appearance(appearance: str) -> None:
    _settings().setValue("appearance", appearance)


def get_speech_engine() -> str:
    """"whisper" (default: exactly how VoxScribe has always worked), "auto" (the
    best downloaded extra model for the dictation language) or the id of one
    extra model. See core/engines.py."""
    from core import engines

    value = _settings().value("speech_engine", engines.SPEECH_ENGINE_WHISPER)
    valid = {engines.SPEECH_ENGINE_WHISPER, engines.SPEECH_ENGINE_AUTO, *engines.MODELS}
    return value if value in valid else engines.SPEECH_ENGINE_WHISPER


def set_speech_engine(engine: str) -> None:
    _settings().setValue("speech_engine", engine)


def get_arabic_terms_enabled() -> bool:
    """Default off: writes common English work words spoken inside Arabic
    sentences in Latin letters. See core/arabic_terms.py."""
    return _get_flag("arabic_terms_enabled")


def set_arabic_terms_enabled(enabled: bool) -> None:
    _settings().setValue("arabic_terms_enabled", "true" if enabled else "false")


def get_gpu_acceleration_enabled() -> bool:
    """Default off: the Whisper model runs on the NVIDIA GPU when the CUDA
    libraries have been downloaded and the card is usable. See core/gpu.py."""
    return _get_flag("gpu_acceleration_enabled")


def set_gpu_acceleration_enabled(enabled: bool) -> None:
    _settings().setValue("gpu_acceleration_enabled", "true" if enabled else "false")


def get_stats() -> tuple[int, int]:
    """(sessions, words) -- both 0 if VoxScribe has never transcribed
    anything since this setting was introduced. Purely local counters, never
    transmitted anywhere -- see docs/privacy.html's "no analytics" claim,
    which this doesn't change."""
    s = _settings()
    try:
        sessions = int(s.value("stats_sessions", 0))
    except (TypeError, ValueError):
        sessions = 0
    try:
        words = int(s.value("stats_words", 0))
    except (TypeError, ValueError):
        words = 0
    return sessions, words


def record_dictation(word_count: int) -> None:
    """Called once per successful (non-empty) transcription."""
    sessions, words = get_stats()
    s = _settings()
    s.setValue("stats_sessions", sessions + 1)
    s.setValue("stats_words", words + word_count)


def get_last_seen_version() -> str | None:
    """None means this install has never recorded a version -- either a
    fresh install or an upgrade from before this setting existed. Callers
    use that to distinguish "just installed, nothing to announce" from
    "was on an older version, show what changed" (see app/whats_new.py)."""
    value = _settings().value("last_seen_version", "")
    return value or None


def set_last_seen_version(version: str) -> None:
    _settings().setValue("last_seen_version", version)


def get_second_hotkey() -> str:
    """Pro. A second hold-to-talk key that dictates in a different language
    (see get_second_language). Empty means no second key. Never a key that needs
    the hold delay, since that gate belongs to the main hotkey."""
    value = _settings().value("second_hotkey", "")
    return value if value in AVAILABLE_HOTKEYS and value not in HOLD_DELAY_HOTKEYS else ""


def set_second_hotkey(key: str) -> None:
    _settings().setValue("second_hotkey", key)


def get_second_language() -> str | None:
    """The language the second hotkey dictates in. None means auto-detect."""
    value = _settings().value("second_language", "")
    return value if value in _AVAILABLE_LANGUAGE_CODES and value else None


def set_second_language(language: str | None) -> None:
    _settings().setValue("second_language", "" if language is None else language)


def get_smart_formatting_enabled() -> bool:
    """Pro. Default off: spoken emails, web addresses and numbers are typed the
    way they are written. See core/smart_format.py."""
    return _get_flag("smart_formatting_enabled")


def set_smart_formatting_enabled(enabled: bool) -> None:
    _settings().setValue("smart_formatting_enabled", "true" if enabled else "false")


def get_speaker_count() -> int:
    """Pro. How many people speak in a file, for speaker labels. 0 means detect."""
    try:
        return max(0, min(8, int(_settings().value("speaker_count", 0))))
    except (TypeError, ValueError):
        return 0


def set_speaker_count(count: int) -> None:
    _settings().setValue("speaker_count", max(0, min(8, count)))


def get_speaker_names() -> list[str]:
    """Pro. Names for "Speaker 1", "Speaker 2" ... in order of first appearance."""
    value = _settings().value("speaker_names", "")
    return [name.strip() for name in value.split(",")] if value else []


def set_speaker_names(names: list[str]) -> None:
    _settings().setValue("speaker_names", ", ".join(n.strip() for n in names))


def get_spoken_formats_enabled() -> bool:
    """Default off: "one twenty over eighty" becomes 120/80, "section twelve" becomes
    section 12, "fifty thousand dollars" becomes $50,000, following the term packs
    that are switched on. See core/spoken_formats.py."""
    return _get_flag("spoken_formats_enabled")


def set_spoken_formats_enabled(enabled: bool) -> None:
    _settings().setValue("spoken_formats_enabled", "true" if enabled else "false")


def get_inbox_hotkey() -> str:
    """A hold-to-talk key that saves the dictation to the notes inbox file
    (core/inbox.py) instead of typing it. Empty means off. Never a key that needs
    the hold delay, since that gate belongs to the main hotkey."""
    value = _settings().value("inbox_hotkey", "")
    return value if value in AVAILABLE_HOTKEYS and value not in HOLD_DELAY_HOTKEYS else ""


def set_inbox_hotkey(key: str) -> None:
    _settings().setValue("inbox_hotkey", key)


def get_ask_hotkey() -> str:
    """Pro: a hold-to-talk key for the assistant. With text selected, what you
    say is done to that text; with nothing selected, it is a question answered
    from the Library (core/ask_library.py). Empty means off, like the inbox key."""
    value = _settings().value("ask_hotkey", "")
    return value if value in AVAILABLE_HOTKEYS and value not in HOLD_DELAY_HOTKEYS else ""


def set_ask_hotkey(key: str) -> None:
    _settings().setValue("ask_hotkey", key)


def get_translate_hotkey() -> str:
    """Pro: a hold-to-talk key whose dictation is translated (core/translate.py)
    before it is typed. Empty means off, like the Ask key."""
    value = _settings().value("translate_hotkey", "")
    return value if value in AVAILABLE_HOTKEYS and value not in HOLD_DELAY_HOTKEYS else ""


def set_translate_hotkey(key: str) -> None:
    _settings().setValue("translate_hotkey", key)


def get_translate_target() -> str:
    """The language the Translate key types in. A profile's `translate_to`
    overrides it for one app (core/app_profiles.py)."""
    from core.translate import DEFAULT_TARGET, LANGUAGE_NAMES

    value = _settings().value("translate_target", DEFAULT_TARGET)
    return value if value in LANGUAGE_NAMES else DEFAULT_TARGET


def set_translate_target(language: str) -> None:
    _settings().setValue("translate_target", language)


def get_translate_source() -> str | None:
    """The language spoken while holding the Translate key. None means the
    normal dictation language (Settings or the app's profile)."""
    value = _settings().value("translate_source", "")
    return value if value in _AVAILABLE_LANGUAGE_CODES and value else None


def set_translate_source(language: str | None) -> None:
    _settings().setValue("translate_source", "" if language is None else language)


def get_translate_hearing() -> str:
    """How the Translate key hears you: "cohere" (one model; for Arabic Cohere,
    better on dialect, the default: a wrong translation costs more than 2
    seconds), "moonshine" (one model, fastest) or "both" (two models compared,
    any language; core/translate.py). Normal dictation is not affected."""
    from core.translate import DEFAULT_HEARING, HEARINGS

    value = _settings().value("translate_hearing", DEFAULT_HEARING)
    return value if value in HEARINGS else DEFAULT_HEARING


def set_translate_hearing(hearing: str) -> None:
    _settings().setValue("translate_hearing", hearing)


def get_hands_free_hotkey() -> str:
    """The key that starts and stops a hands-free session (Pro), or "" for none.
    A tap, not a hold: the point is not having to keep a key down."""
    value = _settings().value("hands_free_hotkey", "")
    return value if value in AVAILABLE_HOTKEYS else ""


def set_hands_free_hotkey(key: str) -> None:
    _settings().setValue("hands_free_hotkey", key)


def get_inbox_path() -> str:
    from core import inbox

    value = _settings().value("inbox_path", "")
    return str(value) if value else str(inbox.default_path())


def set_inbox_path(path: str) -> None:
    _settings().setValue("inbox_path", path.strip())


def get_read_back_enabled() -> bool:
    """Default off: Windows' own voice reads each dictation aloud (core/read_aloud.py)."""
    return _get_flag("read_back_enabled")


def set_read_back_enabled(enabled: bool) -> None:
    _settings().setValue("read_back_enabled", "true" if enabled else "false")


def get_mark_unsure_words() -> bool:
    """Default off: the transcript underlines the words Whisper was least sure about
    (core/unsure.py). Asking for word confidence makes a dictation a little slower."""
    return _get_flag("mark_unsure_words")


def set_mark_unsure_words(enabled: bool) -> None:
    _settings().setValue("mark_unsure_words", "true" if enabled else "false")


def get_meeting_folder() -> str:
    """Where meeting notes are saved. Point it at a folder in an Obsidian vault to
    keep them in your notes. See core/meeting_notes.py."""
    value = _settings().value("meeting_folder", "")
    return str(value) if value else str(Path.home() / "Documents" / "VoxScribe Meetings")


def set_meeting_folder(path: str) -> None:
    _settings().setValue("meeting_folder", path.strip())


def get_meeting_loopback() -> bool:
    """Default on: a meeting also records what the PC plays, so the other people on
    a call are in the notes. Off records the microphone only."""
    value = _settings().value("meeting_loopback", True)
    if isinstance(value, str):
        return value.lower() == "true"
    return bool(value)


def set_meeting_loopback(enabled: bool) -> None:
    _settings().setValue("meeting_loopback", "true" if enabled else "false")


def get_open_window_on_start() -> bool:
    """Open the main window when VoxScribe is started by hand (on by default).
    A start by Windows at sign-in stays in the tray."""
    value = _settings().value("open_window_on_start", True)
    if isinstance(value, str):
        return value.lower() == "true"
    return bool(value)


def set_open_window_on_start(enabled: bool) -> None:
    _settings().setValue("open_window_on_start", "true" if enabled else "false")


def get_startup_prompt_done() -> bool:
    """True once the "Start with Windows?" question was answered, so it is asked once."""
    return _get_flag("startup_prompt_done")


def set_startup_prompt_done(done: bool = True) -> None:
    _settings().setValue("startup_prompt_done", "true" if done else "false")


def get_redo_hotkey() -> str:
    """The Try harder key (core/redo.py), or "" when it is off."""
    from core.redo import DEFAULT_REDO_HOTKEY

    value = _settings().value("redo_hotkey", DEFAULT_REDO_HOTKEY)
    return value if value in AVAILABLE_HOTKEYS or value == "" else DEFAULT_REDO_HOTKEY


def set_redo_hotkey(key: str) -> None:
    _settings().setValue("redo_hotkey", key)


def get_mode() -> str:
    """The dictation mode used everywhere (core/modes.py). "default" changes nothing."""
    from core.modes import DEFAULT_MODE, MODES

    value = _settings().value("mode", DEFAULT_MODE)
    return value if value in MODES else DEFAULT_MODE


def set_mode(mode: str) -> None:
    _settings().setValue("mode", mode)


def get_auto_modes_enabled() -> bool:
    """Pro. Default on: modes switch with the focused app (core/modes.py)."""
    value = _settings().value("auto_modes_enabled", "true")
    return str(value).lower() == "true"


def set_auto_modes_enabled(enabled: bool) -> None:
    _settings().setValue("auto_modes_enabled", "true" if enabled else "false")


def get_redo_hints_shown() -> int:
    """How many "Typed" pills have mentioned the Try harder key so far."""
    try:
        return int(_settings().value("redo_hints_shown", 0))
    except (TypeError, ValueError):
        return 0


def set_redo_hints_shown(count: int) -> None:
    _settings().setValue("redo_hints_shown", count)


# -- tips after a dictation (core/tips.py) ------------------------------------


def get_tips_enabled() -> bool:
    """Default on: at most one tip a day, each once. Settings, General turns it off."""
    value = _settings().value("tips_enabled", True)
    if isinstance(value, str):
        return value.lower() != "false"
    return bool(value)


def set_tips_enabled(enabled: bool) -> None:
    _settings().setValue("tips_enabled", "true" if enabled else "false")


def get_tips_shown() -> frozenset[str]:
    value = _settings().value("tips_shown", "")
    return frozenset(t for t in str(value or "").split(",") if t)


def get_last_tip_day() -> str:
    return str(_settings().value("tips_last_day", "") or "")


def mark_tip_shown(tip_id: str, day: str) -> None:
    s = _settings()
    s.setValue("tips_shown", ",".join(sorted(get_tips_shown() | {tip_id})))
    s.setValue("tips_last_day", day)
