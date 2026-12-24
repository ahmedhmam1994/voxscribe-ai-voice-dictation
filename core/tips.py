"""One short tip after a dictation, at the moment it fits.

Most people only ever see the pill and never open the window, so they never
find what VoxScribe can do beyond plain dictation. A tip is a tray
notification shown after a dictation worked: at most one a day, each tip
once per install, never in the first dictations, and off with one checkbox
(Settings, General). Picking the tip is pure logic here; the window shows it.
"""

from __future__ import annotations

from dataclasses import dataclass

# No tip before this many dictations: the first ones are for the dictation itself.
MIN_DICTATIONS = 3
# A recording at least this long counts as a long dictation (hands-free tip).
LONG_SECONDS = 20.0
# Heavy users get the Ask key tip.
ASK_AFTER_DICTATIONS = 15

# Voice profile fields with a kit of their own (core/kits.py).
KIT_FIELDS = {"medical": "Medical", "legal": "Legal", "code": "Code"}


@dataclass(frozen=True)
class Tip:
    id: str
    title: str
    text: str
    action: str  # what a click opens: "commands", "kits", "hands_free", "translate", "ask"


@dataclass(frozen=True)
class TipState:
    dictations: int  # successful dictations so far, this one included
    seconds: float  # length of this recording
    language: str  # the "Language I speak" setting: "auto", "en", "es", ...
    field: str | None  # voice profile field: "medical", "legal", ...
    pro: bool
    voice_commands_on: bool
    hands_free_left: int  # free sessions left (ignored with Pro)
    translate_left: int
    ask_left: int
    shown: frozenset[str]  # tip ids already shown on this install
    shown_today: bool
    enabled: bool = True
    busy: bool = False  # hands-free, a meeting or another recording is running


def _trial_note(pro: bool, left: int, word: str) -> str:
    if pro:
        return ""
    return f" Pro, with {left} free {word}{'' if left == 1 else 's'}."


def pick(state: TipState, hotkey: str) -> Tip | None:
    """The tip to show after this dictation, or None."""
    if not state.enabled or state.busy or state.shown_today:
        return None
    if state.dictations < MIN_DICTATIONS:
        return None
    key = hotkey.upper()
    candidates: list[Tip] = []
    # A free one first, so the first tip someone sees is not a sales pitch.
    if not state.voice_commands_on:
        candidates.append(Tip(
            "commands",
            "Tip: punctuation by voice",
            "Say \"period\", \"new line\" or \"scratch that\" while you dictate. "
            "Free. Click to turn it on.",
            "commands",
        ))  # fmt: skip
    if state.seconds >= LONG_SECONDS and (state.pro or state.hands_free_left > 0):
        candidates.append(Tip(
            "hands_free",
            "Tip: no need to hold the key",
            f"Hands-free mode keeps listening without holding {key}, and types each "
            "phrase when you pause." + _trial_note(state.pro, state.hands_free_left, "session"),
            "hands_free",
        ))  # fmt: skip
    kit = KIT_FIELDS.get(state.field or "")
    if kit:
        candidates.append(Tip(
            f"kit_{state.field}",
            f"Tip: the {kit} kit",
            f"One click sets VoxScribe up for {kit.lower()} work. See what it changes "
            "before you use it, for free.",
            "kits",
        ))  # fmt: skip
    if state.language not in ("auto", "en", "") and (state.pro or state.translate_left > 0):
        candidates.append(Tip(
            "translate",
            "Tip: speak one language, type another",
            "The Translate key types the translation of what you say, translated on "
            "this PC." + _trial_note(state.pro, state.translate_left, "try"),
            "translate",
        ))  # fmt: skip
    if state.dictations >= ASK_AFTER_DICTATIONS and (state.pro or state.ask_left > 0):
        candidates.append(Tip(
            "ask",
            "Tip: change text by voice",
            "Select text in any app, hold the Ask key and say \"make it shorter\" or "
            "\"make it formal\"." + _trial_note(state.pro, state.ask_left, "try"),
            "ask",
        ))  # fmt: skip
    for tip in candidates:
        if tip.id not in state.shown:
            return tip
    return None
