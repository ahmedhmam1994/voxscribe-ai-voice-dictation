"""Speech-to-text transcription and segmenting.

Two pieces live here:

- `Transcriber`: thin wrapper around `faster-whisper`. Feed it a buffer of
  float32 audio at 16kHz, get text back.
- `SegmentingTranscriber`: consumes frames from `core.audio_capture`, runs
  them through a `SileroVAD` instance, buffers audio while speech is
  detected, and once a long-enough silence hangover has elapsed, sends the
  buffered segment to `Transcriber` and yields the resulting text. This is
  what turns "raw mic + VAD" into "sentences of text".
"""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel

from core import gpu
from core.vad import SAMPLE_RATE, SileroVAD

# "small" trades some CPU speed for meaningfully better accuracy than
# "base" -- worth it given this user's mic (compressed Bluetooth headset
# audio) already makes transcription harder than a typical clean mic.
# int8 compute type keeps CPU inference reasonably fast despite the larger
# model.
DEFAULT_MODEL_SIZE = "small"

# How long a continuous run of silence must be (in seconds) after speech
# before we consider the segment finished and send it to Whisper. Longer
# than the ~96ms used in the Phase 2 VAD test so natural mid-sentence
# pauses/breaths don't prematurely cut a segment.
DEFAULT_HANGOVER_SEC = 1.2

# Segments shorter than this (in seconds) are dropped as noise blips
# instead of being sent to Whisper.
DEFAULT_MIN_SEGMENT_SEC = 0.25

# Require this many consecutive speech-classified frames before actually
# starting a segment. Without this, a single noisy frame (background sound,
# a mic bump) can trigger a segment that gets sent to Whisper -- and Whisper
# doesn't just fail quietly on non-speech audio, it "hallucinates" plausible
# -sounding fake sentences from noise. This debounce (~130ms) filters out
# single-frame spikes while still catching real speech almost instantly.
DEFAULT_START_DEBOUNCE_FRAMES = 4

_FRAME_SIZE = 512  # samples per VAD frame (see core/vad.py)
_FRAME_DURATION_SEC = _FRAME_SIZE / SAMPLE_RATE  # 32ms

# Recordings whose loudest sample is below this (about -54 dBFS) are treated
# as silence instead of being normalized up and sent to Whisper.
SILENCE_PEAK_FLOOR = 0.002
# At or above this peak (about -30 dBFS) a recording is loud enough to trust.
# Between the two, it must also stand clearly above its own background noise:
# boosting plain noise handed Whisper loud hiss, which it answered with
# invented sentences ("see you in the next video"), while a quiet mic that
# still carries a clean voice (peaks near 0.02 over a 0.0005 noise floor) is
# fine to boost.
CLEAR_SPEECH_PEAK = 0.03
# How much louder the loud frames must be than the quiet ones (about 10 dB).
MIN_SPEECH_TO_NOISE = 3.0
# Whisper's built-in silence filter (Silero) defaults to a threshold of 0.5. Speech
# squeezed into a narrow band, like a Bluetooth headset in call mode, scores low on
# it and gets cut out of the recording. A looser threshold keeps that speech.
STRICT_VAD_THRESHOLD = 0.5
LOOSE_VAD_THRESHOLD = 0.3
# Use the looser setting only when it finds at least this much more speech than the
# strict one (a ratio) and at least this many more seconds of it.
LOOSE_VAD_MIN_RATIO = 1.3
LOOSE_VAD_MIN_EXTRA_SECONDS = 0.5
# ...and it must find speech across most of the recording. Band-limited speech does
# (85 to 100% of the clips tested); a gust of room noise that the loose filter
# mistakes for speech covers about a fifth of it.
LOOSE_VAD_MIN_SHARE = 0.6


def loose_vad_threshold(audio: np.ndarray) -> float:
    """The silence-filter threshold to decode this recording with: the default 0.5
    unless a looser one finds clearly more speech in it. Measured on the audio
    itself, in milliseconds, so there is no second decode. Ordinary dictation keeps
    the default, so nothing changes for it."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    def speech_samples(threshold: float) -> int:
        spans = get_speech_timestamps(audio, VadOptions(threshold=threshold))
        return sum(s["end"] - s["start"] for s in spans)

    try:
        strict = speech_samples(STRICT_VAD_THRESHOLD)
        loose = speech_samples(LOOSE_VAD_THRESHOLD)
    except Exception:  # noqa: BLE001 -- never let this check stop a dictation
        return STRICT_VAD_THRESHOLD
    extra = loose - strict
    if (
        loose >= LOOSE_VAD_MIN_RATIO * strict
        and extra >= LOOSE_VAD_MIN_EXTRA_SECONDS * 16_000
        and loose >= LOOSE_VAD_MIN_SHARE * len(audio)
    ):
        return LOOSE_VAD_THRESHOLD
    return STRICT_VAD_THRESHOLD


def looks_like_speech(audio: np.ndarray) -> bool:
    """False for silence and for a weak recording that is only background noise."""
    if len(audio) == 0:
        return False
    peak = float(np.max(np.abs(audio)))
    if peak < SILENCE_PEAK_FLOOR:
        return False
    if peak >= CLEAR_SPEECH_PEAK:
        return True
    frame = 320  # 20 ms at 16 kHz
    usable = (len(audio) // frame) * frame
    if usable == 0:
        return False
    rms = np.sqrt(np.mean(audio[:usable].reshape(-1, frame) ** 2, axis=1))
    noise = float(np.percentile(rms, 10))
    loud = float(np.percentile(rms, 95))
    return loud >= max(noise, 1e-6) * MIN_SPEECH_TO_NOISE

# Approximate download size of each model, in MB, only used to show progress
# while a first-run download is in flight.
MODEL_APPROX_MB = {
    "tiny": 75,
    "base": 145,
    "small": 484,
    "medium": 1530,
    "large": 3090,
    "large-v3": 3090,
    "large-v3-turbo": 1620,
}

# The Hugging Face repo faster-whisper downloads each size from, where it is
# not the usual Systran/faster-whisper-<size>.
_MODEL_REPOS = {
    "large": "Systran/faster-whisper-large-v3",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}


def _hf_cache_root() -> Path:
    env = os.environ.get("HF_HUB_CACHE")
    if env:
        return Path(env)
    home = os.environ.get("HF_HOME")
    if home:
        return Path(home) / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def model_cache_dir(model_size: str) -> Path:
    """Where faster-whisper stores `model_size` after downloading it."""
    repo = _MODEL_REPOS.get(model_size, f"Systran/faster-whisper-{model_size}")
    return _hf_cache_root() / ("models--" + repo.replace("/", "--"))


def model_cache_bytes(model_size: str) -> int:
    """Bytes currently on disk for this model, including a partial download."""
    root = model_cache_dir(model_size)
    total = 0
    try:
        for path in root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
    except OSError:
        pass
    return total


def purge_model_cache(model_size: str) -> bool:
    """Delete a model's cache folder so the next load downloads it fresh.
    Used when a cached copy is broken (interrupted download, a file removed
    by antivirus). Returns whether anything was removed."""
    root = model_cache_dir(model_size)
    if not root.exists():
        return False
    shutil.rmtree(root, ignore_errors=True)
    return not root.exists()


# How long to wait between attempts when a cached model file exists but can't
# be opened yet. A freshly downloaded 480 MB model is often locked by
# antivirus while it is being scanned, which can take a while.
_LOCKED_FILE_RETRY_DELAYS_SEC = (3, 6, 12)
# While Windows itself says the file is in use, keep waiting this long: a slow
# scan of a new file can take minutes, and nothing is wrong with the file.
_LOCKED_FILE_MAX_WAIT_SEC = 180
_LOCKED_FILE_POLL_SEC = 2
# A dropped connection fails the whole load even when the big file arrived;
# asking again continues from what is already on disk.
_NETWORK_RETRY_DELAYS_SEC = (2, 8)
_DROPPED_CONNECTION_TYPES = (
    "ConnectError", "ReadError", "ReadTimeout", "ConnectTimeout", "RemoteProtocolError",
    "ConnectionError", "ConnectionResetError", "ChunkedEncodingError",
)  # fmt: skip


def is_model_downloaded(model_size: str) -> bool:
    """Whether this model is already on disk, so it can load without internet."""
    return _model_bin_present(model_size)


def _model_bin_present(model_size: str) -> bool:
    """Whether the cached model has a non-trivial model.bin file."""
    try:
        for path in model_cache_dir(model_size).glob("snapshots/*/model.bin"):
            if path.stat().st_size > 1_000_000:
                return True
    except OSError:
        pass
    return False


def _model_bin_locked(model_size: str) -> bool:
    """Whether the cached model.bin is there but another program holds it."""
    for path in model_cache_dir(model_size).glob("snapshots/*/model.bin"):
        try:
            with open(path, "rb") as f:
                f.read(1)
        except FileNotFoundError:
            continue
        except OSError:
            return True
    return False


def _is_dropped_connection(exc: Exception) -> bool:
    # huggingface_hub closes its shared client after a connection error, so a
    # request running beside the failed one stops with "client has been closed".
    return (
        type(exc).__name__ in _DROPPED_CONNECTION_TYPES or "client has been closed" in str(exc)
    )


def load_transcriber(
    model_size: str, use_gpu: bool = False, on_wait: Callable[[str], None] | None = None
) -> "Transcriber":
    """Load a Transcriber, repairing a broken cached model once.

    `use_gpu`: run on the NVIDIA GPU when it is set up and usable (core/gpu.py),
    otherwise on the CPU. Any GPU failure falls back to the CPU.

    If the first load fails because the cached model file can't be opened:
    when another program holds the file (antivirus scanning a just-finished
    download), wait for it, up to _LOCKED_FILE_MAX_WAIT_SEC, and never delete
    it. When the file is there but won't load, retry a few times. If it still
    fails, or the file is missing or empty, delete the cached copy and download
    it again once. A second failure is raised to the caller (no network, disk
    full, ...). A connection dropped during the download is tried again.

    `on_wait` gets a short message for the user when a longer wait starts.
    """
    device, compute_type = gpu.pick_device(use_gpu)
    first_error: Exception | None = None
    for delay in (*_NETWORK_RETRY_DELAYS_SEC, None):
        try:
            return Transcriber(model_size=model_size, device=device, compute_type=compute_type)
        except Exception as exc:  # noqa: BLE001
            if looks_like_broken_cache(exc):
                first_error = exc
                break
            if delay is None or not _is_dropped_connection(exc):
                raise
            if on_wait is not None:
                on_wait("Connection dropped. Trying again...")
            time.sleep(delay)

    if _model_bin_locked(model_size):
        if on_wait is not None:
            on_wait("Waiting for Windows to finish checking the new model file...")
        waited = 0
        while _model_bin_locked(model_size):
            if waited >= _LOCKED_FILE_MAX_WAIT_SEC:
                raise first_error
            time.sleep(_LOCKED_FILE_POLL_SEC)
            waited += _LOCKED_FILE_POLL_SEC
        try:
            return Transcriber(model_size=model_size, device=device, compute_type=compute_type)
        except Exception as exc:  # noqa: BLE001
            if not looks_like_broken_cache(exc):
                raise

    if _model_bin_present(model_size):
        for delay in _LOCKED_FILE_RETRY_DELAYS_SEC:
            time.sleep(delay)
            try:
                return Transcriber(model_size=model_size, device=device, compute_type=compute_type)
            except Exception as retry_exc:  # noqa: BLE001
                if not looks_like_broken_cache(retry_exc):
                    raise

    if _model_bin_locked(model_size):
        # Held again: deleting now would only remove the small files beside it.
        raise first_error
    if not purge_model_cache(model_size):
        raise first_error
    return Transcriber(model_size=model_size, device=device, compute_type=compute_type)


def looks_like_broken_cache(exc: Exception) -> bool:
    """True for load errors caused by an unreadable cached model file, as
    opposed to e.g. being offline during a first download (where deleting
    a partial download would only throw away progress)."""
    text = str(exc).lower()
    return any(
        marker in text
        for marker in ("model.bin", "unable to open file", "corrupt")
    )


class Transcriber:
    """Wraps a `faster-whisper` model for one-shot buffer transcription."""

    def __init__(
        self,
        model_size: str = DEFAULT_MODEL_SIZE,
        device: str = "cpu",
        compute_type: str = "int8",
        local_files_only: bool = False,
    ):
        # local_files_only: load from the cache without even asking Hugging
        # Face whether there is a newer copy (used by the Settings speed test,
        # which must never download or go online).
        self._model_size = model_size
        self._local_files_only = local_files_only
        # Unsure-word marks (core/unsure.py): when switched on, each dictation also
        # records the (word, probability) pairs Whisper was least sure about.
        self.collect_confidence = False
        self.last_words: list[tuple[str, float]] = []
        self.device = device
        self.compute_type = compute_type
        try:
            self.model = self._load(device, compute_type)
        except Exception:  # noqa: BLE001
            if device == "cpu":
                raise
            self._use_cpu()

    def _load(self, device: str, compute_type: str) -> WhisperModel:
        return WhisperModel(
            self._model_size,
            device=device,
            compute_type=compute_type,
            local_files_only=self._local_files_only,
        )

    def _use_cpu(self) -> None:
        """Drops the GPU for good (this run) after it failed to load or run."""
        self.device, self.compute_type = "cpu", "int8"
        self.model = self._load("cpu", "int8")

    def _run(self, work: Callable[[WhisperModel], object]) -> object:
        """Runs `work(model)`, which must consume the model's lazy segment
        generator, and repeats it once on the CPU if the GPU fails part-way
        (a driver crash or out-of-memory shows up here, not at load)."""
        try:
            return work(self.model)
        except InterruptedError:
            raise
        except Exception:  # noqa: BLE001
            if self.device == "cpu":
                raise
            self._use_cpu()
            return work(self.model)

    def transcribe(
        self,
        audio: np.ndarray,
        language: str | None = "en",
        initial_prompt: str | None = None,
        task: str = "transcribe",
        beam_size: int = 1,
    ) -> str:
        """Transcribe a float32 mono buffer at 16kHz, return the text.

        `beam_size`: 1 (greedy decoding) for live dictation. faster-whisper's
        default of 5 weighs five candidate sentences at every step; on a
        short dictation that changed nothing in testing but cost about 20%
        more time on every press of the hotkey. File imports keep the default
        (see transcribe_file), where a long recording has more to gain.

        `language`: an ISO 639-1 code (e.g. "en", "es", "ar") to force a
        specific spoken language, or None to let Whisper auto-detect which
        language is being spoken. Defaults to "en" so any caller that
        doesn't pass one explicitly keeps this class's original behavior.
        `DEFAULT_MODEL_SIZE` ("small", not "small.en") is already the
        multilingual model -- this was always just an unexposed capability,
        not something that needs a different/bigger model downloaded.

        `initial_prompt`: optional prior-context text (see
        core/settings.py's custom_vocabulary_prompt()) that biases the
        decoder toward specific words/names it's given without instructing
        it to transcribe that text itself -- the local equivalent of Wispr
        Flow's custom dictionary.

        `task`: "transcribe" (default) writes out what was said, in the
        language it was spoken in. "translate" is Whisper's own built-in
        X-to-English task -- it always translates into English specifically
        (not an arbitrary target language), regardless of `language`, which
        here just tells it what's being spoken, not what to output. No
        separate model or extra work needed, this capability already ships
        inside the same Whisper model VoxScribe already downloads.

        Returns an empty string if no speech is recognized.
        """
        # Normalize to a healthy peak level before transcribing. Unlike the
        # VAD's fixed digital gain (which risks clipping/distortion in a
        # real-time per-frame context), this is a one-shot peak-normalize on
        # the whole finished segment, so it safely boosts quiet mics (like
        # this user's Bluetooth headset) without introducing artifacts.
        if len(audio) == 0:
            return ""
        if not looks_like_speech(audio):
            # Silence, or a weak recording that is only background noise
            # (muted or turned-down mic, a tap on the hotkey). Boosting this to
            # a healthy level would hand Whisper loud noise, and Whisper
            # answers noise with invented sentences.
            return ""
        peak = np.max(np.abs(audio))
        if peak < 0.5:
            audio = audio * (0.5 / peak)

        def work(model: WhisperModel) -> str:
            def decode(vad_parameters: dict | None) -> tuple[str, list[tuple[str, float]]]:
                segments, _info = model.transcribe(
                    audio,
                    language=language,
                    initial_prompt=initial_prompt,
                    task=task,
                    beam_size=beam_size,
                    # Let faster-whisper's own bundled VAD trim leading/trailing
                    # silence within the clip -- useful now that recording is
                    # manually started/stopped (push-to-talk) rather than gated by
                    # our own real-time VAD.
                    vad_filter=True,
                    vad_parameters=vad_parameters,
                    word_timestamps=self.collect_confidence,
                )
                texts: list[str] = []
                words: list[tuple[str, float]] = []
                for seg in segments:
                    texts.append(seg.text.strip())
                    if self.collect_confidence:
                        words.extend((w.word, float(w.probability)) for w in seg.words or [])
                return " ".join(texts).strip(), words

            text, words = decode({"threshold": loose_vad_threshold(audio)})
            self.last_words = words
            return text

        self.last_words = []
        return self._run(work)  # type: ignore[return-value]

    def transcribe_file(
        self,
        path: str,
        language: str | None = "en",
        initial_prompt: str | None = None,
        task: str = "transcribe",
    ) -> str:
        """Transcribe an existing audio/video file on disk, return the text.

        Unlike `transcribe()`, this hands the file path straight to
        faster-whisper rather than a decoded numpy buffer: it decodes the
        file itself via the bundled `av` (PyAV/ffmpeg) dependency, so any
        container/codec ffmpeg understands works (mp3, m4a, mp4, mov, flac,
        ...), not just raw PCM. No peak-normalization pass here -- that's
        specifically a fix for this app's own quiet live-mic capture, not
        something to assume about an arbitrary file someone drops in.

        `task`: see `transcribe()` -- "translate" outputs English regardless
        of the spoken language.
        """
        segments = self.transcribe_file_segments(
            path, language=language, initial_prompt=initial_prompt, task=task
        )
        return " ".join(text.strip() for _start, _end, text in segments).strip()

    def transcribe_file_segments(
        self,
        path: str,
        language: str | None = "en",
        initial_prompt: str | None = None,
        task: str = "transcribe",
        on_progress: Callable[[float], None] | None = None,
        control: Callable[[], bool] | None = None,
    ) -> list[tuple[float, float, str]]:
        """Like `transcribe_file()`, but keeps each segment's start/end time
        (in seconds) instead of flattening to one string -- what SRT caption
        export needs that plain transcription doesn't.

        `on_progress` gets the percent done after each segment. `control` is
        called after each segment too: it may block (pause) and returns True
        to stop, which raises InterruptedError.
        """
        detailed = self.transcribe_file_detailed(
            path, language, initial_prompt, task, on_progress, control, word_timestamps=False
        )
        return [(start, end, text) for start, end, text, _words in detailed]

    def transcribe_file_detailed(
        self,
        path: str,
        language: str | None = "en",
        initial_prompt: str | None = None,
        task: str = "transcribe",
        on_progress: Callable[[float], None] | None = None,
        control: Callable[[], bool] | None = None,
        word_timestamps: bool = True,
    ) -> list[tuple[float, float, str, list[tuple[float, float, str]]]]:
        """Segments with the start and end of every word (empty lists when
        `word_timestamps` is off), so captions can be timed to the voice."""
        return self._run(  # type: ignore[return-value]
            lambda model: self._file_segments(
                model, path, language, initial_prompt, task, on_progress, control, word_timestamps
            )
        )

    def _file_segments(
        self,
        model: WhisperModel,
        path: str,
        language: str | None,
        initial_prompt: str | None,
        task: str,
        on_progress: Callable[[float], None] | None,
        control: Callable[[], bool] | None,
        word_timestamps: bool,
    ) -> list[tuple[float, float, str, list[tuple[float, float, str]]]]:
        out = self._file_pass(
            model, path, language, initial_prompt, task, on_progress, control,
            word_timestamps, vad_filter=True,
        )  # fmt: skip
        if not out:
            # The voice filter heard no speech. Singing over a beat and talk
            # under loud music often look like that to it, though the model can
            # read the words; silence still comes back empty without the filter.
            out = self._file_pass(
                model, path, language, initial_prompt, task, on_progress, control,
                word_timestamps, vad_filter=False,
            )  # fmt: skip
        return out

    def _file_pass(
        self,
        model: WhisperModel,
        path: str,
        language: str | None,
        initial_prompt: str | None,
        task: str,
        on_progress: Callable[[float], None] | None,
        control: Callable[[], bool] | None,
        word_timestamps: bool,
        vad_filter: bool,
    ) -> list[tuple[float, float, str, list[tuple[float, float, str]]]]:
        segments, info = model.transcribe(
            path,
            language=language,
            initial_prompt=initial_prompt,
            task=task,
            vad_filter=vad_filter,
            word_timestamps=word_timestamps,
        )
        duration = float(getattr(info, "duration", 0) or 0)
        out = []
        for seg in segments:
            words: list[tuple[float, float, str]] = []
            for w in getattr(seg, "words", None) or []:
                # A token with no leading space continues the previous word
                # ("1", ".7", ".2," is one word, "1.7.2,").
                if words and not w.word.startswith(" ") and w.word.strip():
                    prev = words[-1]
                    words[-1] = (prev[0], w.end, prev[2] + w.word.strip())
                elif w.word.strip():
                    words.append((w.start, w.end, w.word.strip()))
            out.append((seg.start, seg.end, seg.text.strip(), words))
            if on_progress is not None and duration > 0:
                on_progress(min(100.0, seg.end / duration * 100))
            if control is not None and control():
                raise InterruptedError("cancelled")
        return out


class SegmentingTranscriber:
    """Turns a stream of VAD frames into transcribed text segments.

    Usage:
        st = SegmentingTranscriber()
        for frame in frames():
            for event in st.push(frame):
                # event is a dict like {"type": "speech_start"} or
                # {"type": "speech_end"} or {"type": "text", "text": "..."}
                ...

    Call `push()` once per audio frame (512 samples / 32ms at 16kHz, as
    produced by `core.audio_capture.frames()`). It returns a list of zero
    or more events produced by that frame, usually empty, occasionally
    a status change or a finished transcription.
    """

    def __init__(
        self,
        vad: SileroVAD | None = None,
        transcriber: Transcriber | None = None,
        hangover_sec: float = DEFAULT_HANGOVER_SEC,
        min_segment_sec: float = DEFAULT_MIN_SEGMENT_SEC,
        start_debounce_frames: int = DEFAULT_START_DEBOUNCE_FRAMES,
    ):
        self.vad = vad or SileroVAD()
        self.transcriber = transcriber or Transcriber()
        self.hangover_frames = max(1, round(hangover_sec / _FRAME_DURATION_SEC))
        self.min_segment_frames = max(1, round(min_segment_sec / _FRAME_DURATION_SEC))
        self.start_debounce_frames = start_debounce_frames

        self._in_speech = False
        self._silence_run = 0
        self._buffer: list[np.ndarray] = []
        # Frames provisionally classified as speech but not yet confirmed
        # past the start debounce -- held here so they aren't lost if the
        # run turns out to be real speech (not discarded as noise).
        self._pending: list[np.ndarray] = []
        self._pending_run = 0

    def push(self, frame: np.ndarray) -> list[dict]:
        """Feed one audio frame in. Returns a list of events (see class docstring)."""
        events: list[dict] = []
        is_speech = self.vad.is_speech(frame)

        if self._in_speech:
            if is_speech:
                self._silence_run = 0
                self._buffer.append(frame)
            else:
                # Still inside a speech segment, but this frame is silence.
                # Keep buffering through the hangover window so we don't
                # chop off trailing audio right at the cutoff.
                self._buffer.append(frame)
                self._silence_run += 1
                if self._silence_run >= self.hangover_frames:
                    events.append({"type": "speech_end"})
                    events.extend(self._finish_segment())
            return events

        # Not currently in a confirmed speech segment -- debounce before
        # starting one, so a single noisy frame can't trigger a segment.
        if is_speech:
            self._pending.append(frame)
            self._pending_run += 1
            if self._pending_run >= self.start_debounce_frames:
                self._in_speech = True
                self._buffer = self._pending
                self._pending = []
                self._pending_run = 0
                self._silence_run = 0
                events.append({"type": "speech_start"})
        else:
            self._pending = []
            self._pending_run = 0

        return events

    def flush(self) -> list[dict]:
        """Force-finish any in-progress segment (e.g. on shutdown)."""
        if not self._in_speech:
            return []
        events = [{"type": "speech_end"}]
        events.extend(self._finish_segment())
        return events

    def _finish_segment(self) -> list[dict]:
        buffer = self._buffer
        self._buffer = []
        self._in_speech = False
        self._silence_run = 0

        if len(buffer) < self.min_segment_frames:
            return []  # too short, likely a noise blip, drop it

        audio = np.concatenate(buffer).astype(np.float32)
        text = self.transcriber.transcribe(audio)
        if not text:
            return []
        return [{"type": "text", "text": text}]
