"""Extra speech models beyond Whisper, and the router that picks one per language.

Whisper (faster-whisper) stays the default and handles every language, file
imports and translation. On top of it, five optional models run through
sherpa-onnx, each downloaded only when the user asks for it:

- Parakeet Unified English: the most accurate and fastest on English.
- Parakeet v3: fast English and 24 other European languages.
- Cohere Transcribe: the most accurate on Arabic (Egyptian dialect included),
  plus 13 other languages.
- Moonshine Base Arabic: a small, fast Arabic model.
- Nemotron: Hindi, Turkish, Chinese, Japanese, Korean, Vietnamese and other
  languages Whisper Small hears badly (Hindi: 67 against 46 on real speakers,
  FLEURS test 2026-12-03, benchmark/test_translate_langs.py).

Picked by testing on recordings of one speaker (see marketing/model-test), not
by a vendor's table. Every model here runs on the CPU, offline.

`SpeechRouter` wraps the Whisper `Transcriber` and has the same methods, so the
rest of the app does not care which model answered. Anything the extra models
cannot do (an unsupported language, translation, file import with timestamps,
or any error) goes to Whisper, so dictation never fails because of them.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tarfile
import tempfile
import threading
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from core import unsure
from core.transcribe import looks_like_speech

_APP_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "VoxScribe"
MODELS_DIR = _APP_DIR / "models" / "sherpa"

_RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models"

SPEECH_ENGINE_WHISPER = "whisper"
SPEECH_ENGINE_AUTO = "auto"


@dataclass(frozen=True)
class SherpaModel:
    id: str
    label: str
    description: str
    kind: str  # "parakeet", "cohere", "moonshine_v2" or "nemotron": which sherpa-onnx loader
    folder: str  # the archive's top-level folder inside MODELS_DIR
    archive: str
    archive_bytes: int
    sha256: str  # of the archive as published, checked before anything is unpacked
    download_mb: int
    languages: tuple[str, ...]
    files: tuple[str, ...]  # what must exist for the model to count as installed

    @property
    def url(self) -> str:
        return f"{_RELEASES}/{self.archive}"

    @property
    def path(self) -> Path:
        return MODELS_DIR / self.folder


_PARAKEET_V3_LANGUAGES = (
    "bg", "hr", "cs", "da", "nl", "en", "et", "fi", "fr", "de", "el", "hu", "it",
    "lv", "lt", "mt", "pl", "pt", "ro", "sk", "sl", "es", "sv", "ru", "uk",
)  # fmt: skip

_COHERE_LANGUAGES = (
    "en", "fr", "de", "it", "es", "pt", "el", "nl", "pl", "zh", "ja", "ko", "vi", "ar",
)  # fmt: skip

# The languages the Android app checked Nemotron on before using it (21 Nov
# 2026); Hindi, Turkish, Chinese, Japanese and Russian also on real speakers here.
_NEMOTRON_LANGUAGES = (
    "ar", "tr", "nl", "ru", "uk", "hi", "ja", "ko", "zh", "vi", "pl", "cs", "sk", "fi", "hu",
)  # fmt: skip

MODELS: dict[str, SherpaModel] = {
    m.id: m
    for m in (
        SherpaModel(
            id="parakeet-unified-en",
            label="Parakeet Unified English",
            description="Best English: about half the mistakes of Small and about 4x faster.",
            kind="parakeet",
            folder="sherpa-onnx-nemo-parakeet-unified-en-0.6b-int8-non-streaming",
            archive="sherpa-onnx-nemo-parakeet-unified-en-0.6b-int8-non-streaming.tar.bz2",
            archive_bytes=501_350_460,
            sha256="99f63605b3a85a54c250c0869670a687b7d6598a47bf2421515e1f839a76e150",
            download_mb=478,
            languages=("en",),
            files=("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"),
        ),
        SherpaModel(
            id="parakeet-v3",
            label="Parakeet v3, European languages",
            description="Fast: English and 24 other European languages (German, French...).",
            kind="parakeet",
            folder="sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
            archive="sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2",
            archive_bytes=487_170_055,
            sha256="5793d0fd397c5778d2cf2126994d58e9d56b1be7c04d13c7a15bb1b4eafb16bf",
            download_mb=464,
            languages=_PARAKEET_V3_LANGUAGES,
            files=("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"),
        ),
        SherpaModel(
            id="cohere-14",
            label="Cohere Transcribe, 14 languages: Japanese, Arabic, German...",
            description="Best Arabic: keeps Egyptian dialect, which Whisper rewrites.",
            kind="cohere",
            folder="sherpa-onnx-cohere-transcribe-14-lang-int8-2026-04-01",
            archive="sherpa-onnx-cohere-transcribe-14-lang-int8-2026-04-01.tar.bz2",
            archive_bytes=1_699_791_751,
            sha256="bd582588d50685a795dcd2807ab77e11361b8312d96c53884682def45ab4206d",
            download_mb=1621,
            languages=_COHERE_LANGUAGES,
            files=(
                "encoder.int8.onnx",
                "encoder.int8.onnx.data",
                "decoder.int8.onnx",
                "tokens.txt",
            ),
        ),
        SherpaModel(
            id="moonshine-ar",
            label="Moonshine Arabic, small and fast",
            description="Arabic about as accurate as Small, 8x faster, a quarter of the size.",
            kind="moonshine_v2",
            folder="sherpa-onnx-moonshine-base-ar-quantized-2026-02-27",
            archive="sherpa-onnx-moonshine-base-ar-quantized-2026-02-27.tar.bz2",
            archive_bytes=119_143_068,
            sha256="4d3f16fe354d8536d3323d3eaf4c12fafb1976b5dc0a12862ab25934da94285b",
            download_mb=114,
            languages=("ar",),
            files=("encoder_model.ort", "decoder_model_merged.ort", "tokens.txt"),
        ),
        SherpaModel(
            id="nemotron",
            label="Nemotron, Hindi, Turkish, Chinese and 12 more",
            description="Hears Hindi far better than Small, and 3x faster. Also Turkish, "
            "Chinese, Japanese, Korean, Vietnamese, Russian and other languages.",
            kind="nemotron",
            folder="sherpa-onnx-nemotron-3.5-asr-streaming-0.6b-560ms-int8-2026-06-11",
            archive="sherpa-onnx-nemotron-3.5-asr-streaming-0.6b-560ms-int8-2026-06-11.tar.bz2",
            archive_bytes=475_271_763,
            sha256="c6bf5e0df765f9d5b43bc9e0536d4b4b3e7d40bdf5ecf13e45f134c51c05ae3a",
            download_mb=453,
            languages=_NEMOTRON_LANGUAGES,
            files=("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"),
        ),
    )
}

# Which downloaded model "Automatic" prefers for a dictation language, best first.
_AUTO_PREFERENCE: dict[str, tuple[str, ...]] = {
    # Moonshine first: same accuracy on Arabic as Cohere (12.9% on the user's
    # clips, 2026-11-28) at about a sixth of the time.
    "ar": ("moonshine-ar", "cohere-14"),
    "en": ("parakeet-unified-en", "parakeet-v3"),
    **{code: ("parakeet-v3",) for code in _PARAKEET_V3_LANGUAGES if code != "en"},
    # Real speakers, 2026-12-03 (chrF of the English translation): Hindi
    # Nemotron 67 / Whisper Small 46; Japanese Cohere 59 / Nemotron 55 / Small
    # 51; Chinese Nemotron 57 / Cohere 57 / Small 54; German Cohere 70 / Small 66.
    "hi": ("nemotron",),
    "tr": ("nemotron",),
    "vi": ("nemotron", "cohere-14"),
    "ko": ("nemotron", "cohere-14"),
    "zh": ("nemotron", "cohere-14"),
    "ja": ("cohere-14", "nemotron"),
    "de": ("parakeet-v3", "cohere-14"),
    **{
        code: ("parakeet-v3", "nemotron")
        for code in ("nl", "ru", "uk", "pl", "cs", "sk", "fi", "hu")
    },
}


def is_ready(model: SherpaModel) -> bool:
    return all((model.path / name).is_file() for name in model.files)


def downloaded_ids() -> list[str]:
    return [model_id for model_id, model in MODELS.items() if is_ready(model)]


def remove(model: SherpaModel) -> None:
    shutil.rmtree(model.path, ignore_errors=True)


def _download_archive(
    model: SherpaModel, dest: Path, progress: Callable[[str], None] | None
) -> None:
    """Streams the archive to `dest` (never held in memory) and checks it."""
    request = urllib.request.Request(model.url, headers={"User-Agent": "VoxScribe"})
    digest = hashlib.sha256()
    received = 0
    with urllib.request.urlopen(request, timeout=30) as response, dest.open("wb") as out:  # noqa: S310 -- fixed github URL
        while chunk := response.read(1024 * 1024):
            out.write(chunk)
            digest.update(chunk)
            received += len(chunk)
            if progress:
                progress(f"Downloading {model.label}... {received * 100 // model.archive_bytes}%")
    if received != model.archive_bytes:
        raise OSError(f"The {model.label} download was incomplete. Try again.")
    if digest.hexdigest() != model.sha256:
        raise OSError(f"The {model.label} download did not match its checksum. Try again.")


def download(model: SherpaModel, progress: Callable[[str], None] | None = None) -> None:
    """Fetches and unpacks one model into MODELS_DIR. Raises OSError when the
    network is unavailable (including when offline mode is on), the download is
    cut short or fails its checksum."""
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="voxscribe-model-", dir=MODELS_DIR) as tmp:
        archive = Path(tmp) / model.archive
        _download_archive(model, archive, progress)
        if progress:
            progress(f"Unpacking {model.label}... this takes a minute")
        # Unpack beside the final folder first, so an interrupted unpack never
        # leaves a half-installed model that looks complete.
        staging = Path(tmp) / "unpacked"
        with tarfile.open(archive, mode="r:bz2") as tar:
            tar.extractall(staging, filter="data")  # noqa: S202 -- fixed archive, data filter
        source = staging / model.folder
        if not source.is_dir():
            raise OSError(f"The {model.label} archive had an unexpected layout.")
        remove(model)
        shutil.move(str(source), str(model.path))
    if not is_ready(model):
        raise OSError(f"The {model.label} files are incomplete. Try again.")


def _build_recognizer(model: SherpaModel):  # noqa: ANN202 -- sherpa_onnx is imported lazily
    import sherpa_onnx  # heavy import, only needed once a model is used

    threads = max(1, min(4, os.cpu_count() or 1))
    folder = model.path
    recognizer = sherpa_onnx.OfflineRecognizer
    if model.kind == "parakeet":
        return recognizer.from_transducer(
            encoder=str(folder / "encoder.int8.onnx"),
            decoder=str(folder / "decoder.int8.onnx"),
            joiner=str(folder / "joiner.int8.onnx"),
            tokens=str(folder / "tokens.txt"),
            num_threads=threads,
            model_type="nemo_transducer",
        )
    if model.kind == "cohere":
        return recognizer.from_cohere_transcribe(
            encoder=str(folder / "encoder.int8.onnx"),
            decoder=str(folder / "decoder.int8.onnx"),
            tokens=str(folder / "tokens.txt"),
            num_threads=threads,
            language="en",
        )
    if model.kind == "nemotron":
        # A streaming model: sherpa-onnx's online recognizer.
        return sherpa_onnx.OnlineRecognizer.from_transducer(
            tokens=str(folder / "tokens.txt"),
            encoder=str(folder / "encoder.int8.onnx"),
            decoder=str(folder / "decoder.int8.onnx"),
            joiner=str(folder / "joiner.int8.onnx"),
            num_threads=threads,
        )
    if model.kind == "moonshine_v2":
        return recognizer.from_moonshine_v2(
            encoder=str(folder / "encoder_model.ort"),
            decoder=str(folder / "decoder_model_merged.ort"),
            tokens=str(folder / "tokens.txt"),
            num_threads=threads,
        )
    raise ValueError(f"Unknown model kind {model.kind}")


class SherpaTranscriber:
    """One extra model, loaded. `transcribe` mirrors `Transcriber.transcribe`
    for live dictation; it is not used for files (they need timestamps)."""

    device = "cpu"

    def __init__(self, model: SherpaModel, recognizer=None) -> None:  # noqa: ANN001
        self.model = model
        self._recognizer = recognizer if recognizer is not None else _build_recognizer(model)
        self._lock = threading.Lock()
        # (word, score) of the last dictation, for the unsure-word marks. Empty for a
        # model that does not report how sure it was (Cohere, Moonshine).
        self.last_words: list[tuple[str, float]] = []

    def transcribe(self, audio: np.ndarray, language: str | None = "en") -> str:
        if len(audio) == 0 or not looks_like_speech(audio):
            return ""
        peak = float(np.max(np.abs(audio)))
        if peak < 0.5:
            audio = audio * (0.5 / peak)
        with self._lock:
            if self.model.kind == "nemotron":
                self.last_words = []
                return _cjk_punctuation(self._stream(audio, language), language)
            stream = self._recognizer.create_stream()
            if self.model.kind == "cohere":
                spoken = language if language in self.model.languages else "en"
                stream.set_option("language", spoken)
            stream.accept_waveform(16_000, audio.astype(np.float32))
            self._recognizer.decode_stream(stream)
            result = stream.result
            try:
                self.last_words = unsure.words_with_confidence(
                    list(result.tokens), list(result.ys_log_probs)
                )
            except (AttributeError, TypeError, UnicodeDecodeError):
                # Moonshine Arabic can end a token halfway through a letter.
                self.last_words = []
            return result.text.strip()

    def _stream(self, audio: np.ndarray, language: str | None) -> str:
        """One clip through a streaming model: the audio, a second of silence
        so the last word is not cut, then decode to the end."""
        stream = self._recognizer.create_stream()
        spoken = language if language in self.model.languages else "en"
        stream.set_option("language", spoken)
        stream.accept_waveform(16_000, audio.astype(np.float32))
        stream.accept_waveform(16_000, np.zeros(16_000, dtype=np.float32))
        stream.input_finished()
        while self._recognizer.is_ready(stream):
            self._recognizer.decode_stream(stream)
        return str(self._recognizer.get_result(stream)).strip()


_CJK = r"[぀-ヿ㐀-䶿一-鿿]"  # kana and Han
_CJK_MARKS = {",": "，", "?": "？", "!": "！", ":": "：", ";": "；"}


def _cjk_punctuation(text: str, language: str | None) -> str:
    """Nemotron writes "，" as ", " and "？" as "?" in Chinese and Japanese, with
    spaces between characters: full width marks, no spaces (as on Android)."""
    if language not in ("zh", "ja"):
        return text
    comma = "、" if language == "ja" else "，"

    def _mark(match: re.Match[str]) -> str:
        mark = match.group(1) or match.group(2)
        return comma if mark == "," else _CJK_MARKS[mark]

    text = re.sub(rf"(?<={_CJK})\s*([,?!:;])\s*|\s*([,?!:;])\s*(?={_CJK})", _mark, text)
    return re.sub(rf"(?<={_CJK}|[。，、？！])\s+(?={_CJK})", "", text)


def auto_preference(language: str) -> tuple[str, ...]:
    """The models auto mode tries for `language`, best first (may be empty)."""
    return _AUTO_PREFERENCE.get(language, ())


def ready_models(language: str) -> tuple[str, ...]:
    """The downloaded models auto mode would use for `language`, best first."""
    return tuple(
        model_id
        for model_id in auto_preference(language)
        if model_id in MODELS
        and language in MODELS[model_id].languages
        and is_ready(MODELS[model_id])
    )


class SpeechRouter:
    """Looks like a `Transcriber` and sends each dictation to the best model.

    `mode` is "auto" (best downloaded model for the dictation language) or the
    id of one model. Whisper answers whenever the choice is not clear: language
    auto-detect, translation, a language the model lacks, a model that is not
    downloaded, or any error (after which that model is skipped for this run).
    """

    def __init__(  # noqa: ANN204
        self,
        whisper,  # noqa: ANN001
        mode: str,
        loader: Callable[[SherpaModel], SherpaTranscriber] = SherpaTranscriber,
    ):
        self.whisper = whisper
        self.mode = mode
        self._loader = loader
        # Up to MAX_LOADED extra models in memory, the least recently used dropped
        # first: the Translate key can hear with one model while dictation uses another.
        self._loaded: dict[str, SherpaTranscriber] = {}
        self._failed: set[str] = set()
        self._lock = threading.Lock()
        self._last_words: list[tuple[str, float]] = []
        self._unsure_below = unsure.UNSURE_BELOW

    @property
    def device(self) -> str:
        return self.whisper.device

    @property
    def collect_confidence(self) -> bool:
        return getattr(self.whisper, "collect_confidence", False)

    @collect_confidence.setter
    def collect_confidence(self, value: bool) -> None:
        self.whisper.collect_confidence = value

    @property
    def last_words(self) -> list[tuple[str, float]]:
        """(word, score) pairs of the last dictation. Empty when the model that did
        the work does not report how sure it was."""
        return self._last_words

    @property
    def unsure_below(self) -> float:
        """Scores under this mean unsure, for the model that did the last dictation."""
        return self._unsure_below

    MAX_LOADED = 2

    def pick(
        self, language: str | None, task: str = "transcribe", prefer: tuple[str, ...] = ()
    ) -> SherpaModel | None:
        """The extra model to use for this dictation, or None for Whisper.
        `prefer` names models to try first, whatever the mode (the Translate key's
        choice of how to hear Arabic)."""
        if language is None or task == "translate":
            return None
        if self.mode == SPEECH_ENGINE_AUTO:
            ids = _AUTO_PREFERENCE.get(language, ())
        elif self.mode == SPEECH_ENGINE_WHISPER:
            ids = ()
        else:
            ids = (self.mode,)
        ids = tuple(dict.fromkeys((*prefer, *ids)))
        for model_id in ids:
            model = MODELS.get(model_id)
            if (
                model is not None
                and language in model.languages
                and model_id not in self._failed
                and is_ready(model)
            ):
                return model
        return None

    def _engine(self, model: SherpaModel) -> SherpaTranscriber:
        with self._lock:
            engine = self._loaded.pop(model.id, None)
            if engine is None:
                while len(self._loaded) >= self.MAX_LOADED:
                    # Free the least recently used one before loading the next.
                    self._loaded.pop(next(iter(self._loaded)))
                engine = self._loader(model)
            self._loaded[model.id] = engine  # now the most recently used
            return engine

    def warm(self, language: str | None, prefer: tuple[str, ...] = ()) -> None:
        """Loads the model for `language` ahead of the first dictation."""
        model = self.pick(language, prefer=prefer)
        if model is not None:
            try:
                self._engine(model)
            except Exception:  # noqa: BLE001 -- the first dictation falls back to Whisper
                self._failed.add(model.id)

    def transcribe(
        self,
        audio: np.ndarray,
        language: str | None = "en",
        initial_prompt: str | None = None,
        task: str = "transcribe",
        beam_size: int = 1,
        prefer: tuple[str, ...] = (),
    ) -> str:
        self._last_words = []
        self._unsure_below = unsure.UNSURE_BELOW
        model = self.pick(language, task, prefer)
        if model is not None:
            try:
                engine = self._engine(model)
                text = engine.transcribe(audio, language)
                self._last_words = list(getattr(engine, "last_words", []))
                self._unsure_below = unsure.SHERPA_UNSURE_BELOW
                return text
            except Exception:  # noqa: BLE001
                self._failed.add(model.id)
        text = self.whisper.transcribe(
            audio, language=language, initial_prompt=initial_prompt, task=task, beam_size=beam_size
        )
        self._last_words = list(getattr(self.whisper, "last_words", []))
        return text

    def transcribe_with(self, model_id: str, audio: np.ndarray, language: str) -> str | None:
        """`audio` heard by one named model, or None when it is not downloaded,
        lacks the language or fails. "whisper" names Whisper itself (the Translate
        key's second hearing when only one other model knows the language)."""
        if model_id == "whisper":
            try:
                return self.whisper.transcribe(audio, language=language)
            except Exception:  # noqa: BLE001
                return None
        model = MODELS.get(model_id)
        if model is None or language not in model.languages or not is_ready(model):
            return None
        try:
            return self._engine(model).transcribe(audio, language)
        except Exception:  # noqa: BLE001
            return None

    # Files need segment timestamps, which only Whisper gives here.
    def transcribe_file(self, *args, **kwargs):  # noqa: ANN002, ANN003, ANN201
        return self.whisper.transcribe_file(*args, **kwargs)

    def transcribe_file_segments(self, *args, **kwargs):  # noqa: ANN002, ANN003, ANN201
        return self.whisper.transcribe_file_segments(*args, **kwargs)

    def transcribe_file_detailed(self, *args, **kwargs):  # noqa: ANN002, ANN003, ANN201
        return self.whisper.transcribe_file_detailed(*args, **kwargs)


class PreferringRouter:
    """A SpeechRouter that tries `prefer` first for one dictation, with the
    `transcribe` signature TranscribeThread calls."""

    def __init__(self, router: SpeechRouter, prefer: tuple[str, ...]) -> None:
        self.router = router
        self.prefer = prefer

    def transcribe(
        self,
        audio: np.ndarray,
        language: str | None = "en",
        initial_prompt: str | None = None,
        task: str = "transcribe",
        beam_size: int = 1,
    ) -> str:
        return self.router.transcribe(
            audio, language, initial_prompt, task, beam_size, prefer=self.prefer
        )

    def __getattr__(self, name: str):  # noqa: ANN204 -- last_words, collect_confidence...
        return getattr(self.router, name)
