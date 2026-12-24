"""Tests for core/firstrun.py: the classifiers must only ever return fixed codes."""

import core.firstrun as firstrun


def test_model_errors_map_to_fixed_codes():
    assert firstrun.classify_model_error("Connection timed out") == "network"
    assert firstrun.classify_model_error("[Errno 28] No space left on device") == "disk"
    assert firstrun.classify_model_error("Access is denied: model.bin") == "blocked"
    assert firstrun.classify_model_error("something odd") == "other"
    assert firstrun.classify_model_error("") == "other"


def test_mic_errors_map_to_fixed_codes():
    assert firstrun.classify_mic_error("Permission denied") == "denied"
    assert firstrun.classify_mic_error("No default input device available") == "no_device"
    assert firstrun.classify_mic_error("Device unavailable, in use by another app") == "busy"
    assert firstrun.classify_mic_error("PortAudioError -9999") == "driver"
    assert firstrun.classify_mic_error("Invalid number of channels [-9998]") == "channels"
    assert firstrun.classify_mic_error("Invalid sample rate [-9997]") == "rate"
    assert firstrun.classify_mic_error("host error -9999: x [WASAPI -2147024891]") == "denied"
    assert firstrun.classify_mic_error("boom") == "other"


def test_hotkey_errors_map_to_fixed_codes():
    assert firstrun.classify_hotkey_error("Access denied, run as administrator") == "blocked"
    assert firstrun.classify_hotkey_error("hotkey already registered") == "conflict"
    assert firstrun.classify_hotkey_error("boom") == "other"


def test_seconds_bucket_edges():
    assert firstrun.seconds_bucket(0.5) == "under_2s"
    assert firstrun.seconds_bucket(2) == "2_5s"
    assert firstrun.seconds_bucket(5) == "5_15s"
    assert firstrun.seconds_bucket(15) == "over_15s"


def test_mic_kind_never_returns_the_device_name():
    assert firstrun.mic_kind("Headset (Galaxy Buds2 Hands-Free)") == "bluetooth"
    assert firstrun.mic_kind("USB Audio Device") == "usb"
    assert firstrun.mic_kind("Microphone Array (Realtek)") == "built_in"
    assert firstrun.mic_kind("Something unique 42") == "other"
    assert firstrun.mic_kind(None) == "other"


def test_classify_activation_codes():
    assert firstrun.classify_activation(True, "ok") == "activated"
    assert firstrun.classify_activation(False, "This key is already active on two PCs.") == "device_limit"
    assert firstrun.classify_activation(False, "That key isn't valid -- check for typos") == "bad_key"
    assert firstrun.classify_activation(False, "Couldn't reach the activation server: x") == "network"
    assert firstrun.classify_activation(False, "boom") == "other"


def test_feature_sends_only_known_names(monkeypatch):
    sent = []
    monkeypatch.setattr(
        firstrun.telemetry, "send_once_keyed", lambda key, event, **p: sent.append((key, event, p))
    )
    firstrun.feature("snippets")
    firstrun.feature("my secret thing")
    assert sent == [("snippets", "feature_used", {"feature": "snippets"})]


def test_model_error_type_sends_only_names_from_the_list():
    class PatientSmithError(Exception):
        pass

    assert firstrun.model_error_type(OSError("C:/Users/me/secret")) == "OSError"
    assert firstrun.model_error_type(PatientSmithError("x")) == "other"


def test_empty_reason_tells_a_tap_from_a_silent_mic():
    assert firstrun.empty_reason(0.2, 0.0) == "tap"
    assert firstrun.empty_reason(0.59, 0.5) == "tap"
    assert firstrun.empty_reason(0.6, 0.0) == "silent"
    assert firstrun.empty_reason(2.0, 0.009) == "silent"
    # A quiet Bluetooth headset peaks around 0.02: that is sound, not silence.
    assert firstrun.empty_reason(2.0, 0.02) == "no_text"
    assert firstrun.empty_reason(2.0, 0.5) == "no_text"


def test_short_mic_name_drops_the_windows_part_and_fits_one_line():
    name = firstrun.short_mic_name
    assert name("Headset (soundcore R50i) (Windows WASAPI)") == "Headset (soundcore R50i)"
    assert name(None) == name("") == "your microphone"
    assert len(name("Microphone " + "x" * 80 + " (Windows WASAPI)")) <= 44
