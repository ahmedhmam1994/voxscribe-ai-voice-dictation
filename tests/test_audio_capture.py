"""Tests for the pure-math parts of core/audio_capture.py.

Device-querying functions (_default_input_device, device_native_samplerate)
need real/mocked sounddevice hardware and aren't covered here -- resample_to_16k
is plain numpy math and is the part most likely to silently regress.
"""

import numpy as np
import pytest

from core import audio_capture as ac
from core.audio_capture import SAMPLE_RATE, resample_to_16k


def test_resample_no_op_when_already_target_rate():
    audio = np.array([0.1, 0.2, 0.3], dtype=np.float32)
    result = resample_to_16k(audio, SAMPLE_RATE)
    assert np.array_equal(result, audio)


def test_resample_empty_array():
    audio = np.zeros(0, dtype=np.float32)
    result = resample_to_16k(audio, 48_000)
    assert len(result) == 0


def test_resample_downsamples_48k_to_16k():
    # 1 second of audio at 48kHz should become ~1 second at 16kHz.
    source_rate = 48_000
    audio = np.linspace(-1.0, 1.0, num=source_rate, dtype=np.float32)
    result = resample_to_16k(audio, source_rate)
    assert abs(len(result) - SAMPLE_RATE) <= 1


def test_resample_upsamples_8k_to_16k():
    source_rate = 8_000
    audio = np.linspace(-1.0, 1.0, num=source_rate, dtype=np.float32)
    result = resample_to_16k(audio, source_rate)
    assert abs(len(result) - SAMPLE_RATE) <= 1


def test_resample_preserves_value_range():
    audio = np.linspace(-0.5, 0.5, num=48_000, dtype=np.float32)
    result = resample_to_16k(audio, 48_000)
    assert result.min() >= -0.5 - 1e-3
    assert result.max() <= 0.5 + 1e-3


def test_resample_returns_float32():
    audio = np.linspace(-1.0, 1.0, num=48_000, dtype=np.float64)
    result = resample_to_16k(audio, 48_000)
    assert result.dtype == np.float32


def test_rolling_buffer_keeps_only_recent_audio():
    from core.audio_capture import RollingBuffer

    buf = RollingBuffer(max_samples=100)
    for i in range(10):
        buf.push(np.full(30, i, dtype=np.float32))
    kept = np.concatenate(buf.drain())
    assert len(kept) >= 100
    assert len(kept) < 100 + 30
    assert kept[-1] == 9


def test_chunk_level_silence_and_empty_are_zero():
    from core.audio_capture import chunk_level

    assert chunk_level(np.zeros(480, dtype=np.float32)) == 0.0
    assert chunk_level(np.zeros(0, dtype=np.float32)) == 0.0


def test_chunk_level_quiet_mic_still_registers():
    from core.audio_capture import chunk_level

    # A quiet Bluetooth headset: speech peaking around 0.02 must still move
    # the meter clearly, not sit at the bottom.
    t = np.linspace(0, 0.03, 480, endpoint=False)
    quiet = (0.02 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    assert 0.3 < chunk_level(quiet) < 0.9


def test_chunk_level_loud_is_capped_at_one():
    from core.audio_capture import chunk_level

    assert chunk_level(np.ones(480, dtype=np.float32)) == 1.0


def test_chunk_level_rises_with_volume():
    from core.audio_capture import chunk_level

    t = np.linspace(0, 0.03, 480, endpoint=False)
    tone = np.sin(2 * np.pi * 220 * t).astype(np.float32)
    assert chunk_level(0.005 * tone) < chunk_level(0.02 * tone) < chunk_level(0.08 * tone)


def test_rolling_buffer_drain_empties_it():
    from core.audio_capture import RollingBuffer

    buf = RollingBuffer(max_samples=50)
    buf.push(np.ones(20, dtype=np.float32))
    assert len(buf.drain()) == 1
    assert buf.drain() == []


def _fake_devices(monkeypatch, default_index):
    from core import audio_capture

    devices = [
        {"name": "Internal Microphone", "max_input_channels": 2, "hostapi": 0},
        {"name": "Stereo Mix (Realtek)", "max_input_channels": 2, "hostapi": 0},
    ]
    hostapis = [{"name": "Windows WASAPI", "devices": [0, 1], "default_input_device": default_index}]
    monkeypatch.setattr(audio_capture.sd, "query_hostapis", lambda: hostapis)
    monkeypatch.setattr(audio_capture.sd, "query_devices", lambda i=None: devices if i is None else devices[i])
    return audio_capture


def test_default_skips_stereo_mix_when_windows_defaults_to_it(monkeypatch):
    audio_capture = _fake_devices(monkeypatch, default_index=1)
    assert audio_capture._default_input_device() == 0


def test_default_keeps_real_microphone(monkeypatch):
    audio_capture = _fake_devices(monkeypatch, default_index=0)
    assert audio_capture._default_input_device() == 0


def test_system_audio_devices_are_labelled(monkeypatch):
    audio_capture = _fake_devices(monkeypatch, default_index=0)
    labels = [name for _, name in audio_capture.list_input_devices()]
    assert labels[0] == "Internal Microphone (Windows WASAPI)"
    assert labels[1].endswith("(system audio)")


from core import audio_capture  # noqa: E402


def _fake_named(monkeypatch, names):
    hostapis = [{"name": "Windows WASAPI", "devices": list(range(len(names))), "default_input_device": 0}]
    devices = [{"name": n, "hostapi": 0, "max_input_channels": 1, "default_samplerate": 48000} for n in names]
    monkeypatch.setattr(audio_capture.sd, "query_hostapis", lambda i=None: hostapis if i is None else hostapis[i])
    monkeypatch.setattr(audio_capture.sd, "query_devices", lambda i=None: devices if i is None else devices[i])
    monkeypatch.setattr(audio_capture.sd, "check_input_settings", lambda **kw: None)


def test_saved_mic_is_found_by_name_after_numbers_shift(monkeypatch):
    _fake_named(monkeypatch, ["Internal Mic", "Stereo Mix", "Headset"])
    label = audio_capture.device_label(2)
    assert label == "Headset (Windows WASAPI)"
    _fake_named(monkeypatch, ["Internal Mic", "Headset", "Stereo Mix"])
    assert audio_capture.resolve_input_device(2, label) == 1


def test_old_saved_number_on_system_audio_falls_back(monkeypatch):
    _fake_named(monkeypatch, ["Internal Mic", "Stereo Mix"])
    assert audio_capture.resolve_input_device(1) == 0


def test_saved_mic_not_connected_falls_back(monkeypatch):
    _fake_named(monkeypatch, ["Internal Mic"])
    assert audio_capture.resolve_input_device(3, "Headset (Windows WASAPI)") == 0


def test_true_rate_keeps_a_rate_that_is_about_right():
    from core.audio_capture import true_rate

    assert true_rate(48000, 47100) == 48000
    assert true_rate(44100, 45500) == 44100


def test_true_rate_catches_a_driver_that_sends_twice_as_much():
    from core.audio_capture import true_rate

    # The laptop mic this was found on: 44,100 reported, about 86,500 arriving.
    assert true_rate(44100, 86539) == 88200
    assert true_rate(48000, 95805) == 96000
    assert true_rate(48000, 16100) == 16000


def test_rate_meter_measures_from_the_callbacks():
    from core.audio_capture import RateMeter

    meter = RateMeter(44100)
    assert meter.rate() == 44100 and not meter.measured
    for i in range(60):  # 0.6 s of 10 ms blocks, twice the reported rate
        meter.add(882, now=i * 0.01)
    assert meter.measured and meter.rate() == 88200


def test_rate_meter_trusts_the_device_until_it_has_heard_enough():
    from core.audio_capture import RateMeter

    meter = RateMeter(48000)
    for i in range(10):
        meter.add(960, now=i * 0.01)
    assert not meter.measured and meter.rate() == 48000


# -- opening a microphone that refuses the first attempt ----------------------


_DEVICES = [
    {"name": "Desk Mic", "hostapi": 0, "max_input_channels": 2, "default_samplerate": 48000.0},
    {"name": "Desk Mic", "hostapi": 1, "max_input_channels": 2, "default_samplerate": 44100.0},
    {"name": "Other Mic", "hostapi": 1, "max_input_channels": 1, "default_samplerate": 44100.0},
]
_APIS = [{"name": "Windows WASAPI"}, {"name": "Windows DirectSound"}]


class _FakeStream:
    works = staticmethod(lambda **k: True)
    tried: list[dict] = []
    fails_on_start = False
    closed = 0

    def __init__(self, **kwargs):
        type(self).tried.append(kwargs)
        self.ok = type(self).works(**kwargs)
        if not self.ok and not type(self).fails_on_start:
            raise RuntimeError(f"attempt {len(type(self).tried)} [PaErrorCode -9998]")

    def start(self):
        if not self.ok:
            raise RuntimeError("start failed")

    def close(self):
        type(self).closed += 1


@pytest.fixture
def fake_mic(monkeypatch):
    class Stream(_FakeStream):
        tried = []

    monkeypatch.setattr(ac.sd, "InputStream", Stream)
    monkeypatch.setattr(
        ac.sd, "query_devices", lambda i=None: _DEVICES if i is None else _DEVICES[i]
    )
    monkeypatch.setattr(ac.sd, "query_hostapis", lambda i=None: _APIS if i is None else _APIS[i])
    monkeypatch.setattr(ac, "mic_blocked_by_windows", lambda: False)
    return Stream


def _callback(rate, device):
    return lambda *a: None


def test_a_working_mic_is_opened_once_the_usual_way(fake_mic):
    _stream, rate, device = ac.open_input_stream(0, _callback, refresh=lambda: 1)
    assert (rate, device, len(fake_mic.tried)) == (48000, 0, 1)
    assert fake_mic.tried[0]["channels"] == 1 and "extra_settings" not in fake_mic.tried[0]


def test_a_stale_device_list_is_read_again(fake_mic):
    fake_mic.works = staticmethod(lambda **k: k["device"] == 2)
    _stream, rate, device = ac.open_input_stream(0, _callback, refresh=lambda: 2)
    assert (rate, device, len(fake_mic.tried)) == (44100, 2, 2)


def test_a_mic_that_refuses_mono_is_opened_with_its_own_channels(fake_mic):
    fake_mic.works = staticmethod(lambda **k: k["channels"] == 2)
    assert ac.open_input_stream(0, _callback)[1:] == (48000, 0)


def test_the_same_mic_is_tried_through_the_older_interface(fake_mic):
    fake_mic.works = staticmethod(lambda **k: k["device"] == 1)
    rates = []
    _s, rate, device = ac.open_input_stream(0, lambda r, d: rates.append((r, d)))
    assert (rate, device) == (44100, 1)
    assert rates[-1] == (44100, 1)


def test_never_moves_to_another_mic_and_raises_the_first_error(fake_mic):
    fake_mic.works = staticmethod(lambda **k: k["device"] == 2)
    with pytest.raises(RuntimeError, match="attempt 1 "):
        ac.open_input_stream(0, _callback)
    assert 2 not in [t["device"] for t in fake_mic.tried]


def test_a_stream_that_fails_to_start_is_closed(fake_mic):
    fake_mic.works = staticmethod(lambda **k: k["channels"] == 2)
    fake_mic.fails_on_start = True
    ac.open_input_stream(0, _callback)
    assert fake_mic.closed == 1


def test_blocked_by_windows_is_not_worked_around(fake_mic, monkeypatch):
    monkeypatch.setattr(ac, "mic_blocked_by_windows", lambda: True)
    fake_mic.works = staticmethod(lambda **k: k["channels"] == 2)
    with pytest.raises(RuntimeError):
        ac.open_input_stream(0, _callback, refresh=lambda: 0)
    assert len(fake_mic.tried) == 1


def test_a_refresh_that_fails_does_not_hide_the_first_error(fake_mic):
    fake_mic.works = staticmethod(lambda **k: False)

    def refresh():
        raise OSError("no audio service")

    with pytest.raises(RuntimeError, match="attempt 1 "):
        ac.open_input_stream(None, _callback, refresh=refresh)
