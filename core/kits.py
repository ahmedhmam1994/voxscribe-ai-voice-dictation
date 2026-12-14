"""Kits: one-tap setups for a kind of user (Pro).

A kit only bundles settings that already exist (term packs, dictation mode,
spoken formats, read-back and so on), so free users lose nothing: every
setting a kit touches can still be changed by hand. Applying a kit remembers
the values it replaced, and "Undo" puts them back. What the user did while the
kit was on stays: words and packs they added, and settings they changed by hand.
Only one kit is active at a time: picking another first undoes the active one,
so Undo always returns to the user's own setup.

A kit can also be saved from the current setup and shared as a .voxkit file
(plain JSON, see `to_json`), so a clinic or a team hands one setup to
everyone. Imported files are untrusted: only known settings with valid values
are read, and term lists are capped; anything else is refused or dropped.

Everything here is plain settings logic, no Qt widgets; the Kits page in
app/main_window.py draws it.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from core import settings
from core.modes import MODE_LABELS, MODES


@dataclass(frozen=True)
class Setting:
    """One setting a kit can change, with how to read, write and describe it."""

    label: str
    get: Callable[[], object]
    set: Callable[[object], None]
    show: Callable[[object], str] = field(default=lambda v: "on" if v else "off")
    # Whether a value read from a .voxkit file may be used for this setting.
    valid: Callable[[object], bool] = field(default=lambda v: isinstance(v, bool))


def _pack_names(value: object) -> str:
    names = dict(_builtin_pack_labels())
    packs = [names.get(p, p) for p in value] if isinstance(value, list) else []
    return ", ".join(packs) if packs else "none"


def _builtin_pack_labels() -> tuple[tuple[str, str], ...]:
    from core.term_packs import BUILTIN_PACKS

    return BUILTIN_PACKS


SETTINGS: dict[str, Setting] = {
    "packs": Setting(
        "Word packs",
        settings.get_enabled_packs,
        settings.set_enabled_packs,
        _pack_names,
        lambda v: False,  # only through add_packs
    ),
    "vocabulary": Setting(
        "My words",
        settings.get_custom_vocabulary,
        settings.set_custom_vocabulary,
        lambda v: f"{len(v)} word{'s' if len(v) != 1 else ''}" if isinstance(v, list) else "none",
        lambda v: False,  # only through add_terms
    ),
    "mode": Setting(
        "Dictation mode",
        settings.get_mode,
        settings.set_mode,
        lambda v: MODE_LABELS.get(str(v), str(v)).split(" (")[0],
        lambda v: v in MODES,
    ),
    "cleanup": Setting(
        "Filler-word cleanup", settings.get_cleanup_enabled, settings.set_cleanup_enabled
    ),
    "voice_commands": Setting(
        "Voice commands", settings.get_voice_commands_enabled, settings.set_voice_commands_enabled
    ),
    "spoken_formats": Setting(
        "Spoken formats", settings.get_spoken_formats_enabled, settings.set_spoken_formats_enabled
    ),
    "smart": Setting(
        "Smart formatting",
        settings.get_smart_formatting_enabled,
        settings.set_smart_formatting_enabled,
    ),
    "code": Setting(
        "Code dictation", settings.get_code_dictation_enabled, settings.set_code_dictation_enabled
    ),
    "offline": Setting(
        "Offline mode", settings.get_offline_mode_enabled, settings.set_offline_mode_enabled
    ),
    "talk_mode": Setting(
        "Hotkey",
        settings.get_talk_mode,
        settings.set_talk_mode,
        lambda v: "press to start, press to stop" if v == "toggle" else "hold to talk",
        lambda v: v in ("hold", "toggle"),
    ),
    "read_back": Setting(
        "Read each dictation aloud", settings.get_read_back_enabled, settings.set_read_back_enabled
    ),
    "sound": Setting(
        "Start and stop sounds", settings.get_sound_enabled, settings.set_sound_enabled
    ),
}


@dataclass(frozen=True)
class Kit:
    id: str
    name: str
    for_whom: str
    values: dict[str, object]
    # Term packs and words are added to the user's own, never swapped out.
    add_packs: tuple[str, ...] = ()
    add_terms: tuple[str, ...] = ()
    builtin: bool = True


KITS: tuple[Kit, ...] = (
    Kit(
        "medical",
        "Medical",
        "Nurses, doctors and carers writing notes. Drug names and doses come out "
        "right, and nothing leaves this PC.",
        {
            "mode": "notes",
            "cleanup": True,
            "voice_commands": True,
            "spoken_formats": True,
            "smart": True,
            "offline": True,
        },
        add_packs=("medical",),
    ),
    Kit(
        "legal",
        "Legal",
        "Lawyers, paralegals and anyone writing letters and memos. Legal terms, "
        "section numbers and amounts written properly.",
        {
            "mode": "email",
            "cleanup": True,
            "voice_commands": True,
            "spoken_formats": True,
            "smart": True,
        },
        add_packs=("legal",),
    ),
    Kit(
        "accessibility",
        "Accessibility",
        "For hands that tire or can't hold a key down. Press once to start, press "
        "again to stop, and hear each dictation read back.",
        {
            "talk_mode": "toggle",
            "read_back": True,
            "sound": True,
            "cleanup": True,
            "voice_commands": True,
        },
    ),
    Kit(
        "code",
        "Code",
        "Developers. Say \"camel case user id\" or \"open paren\" and get code, with "
        "software and AI terms spelled right.",
        {"mode": "code", "code": True},
        add_packs=("software",),
    ),
    Kit(
        "writer",
        "Writer and student",
        "Essays, notes and long messages. Emails, links and numbers typed the way "
        "they're written, and \"new paragraph\" works.",
        {"mode": "notes", "cleanup": True, "voice_commands": True, "smart": True},
    ),
)

_BY_ID = {kit.id: kit for kit in KITS}

USER_PREFIX = "user:"
USER_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "VoxScribe" / "kits"
FILE_SUFFIX = ".voxkit"
FORMAT_VERSION = 1
MAX_FILE_BYTES = 200_000
MAX_TERMS = 500
MAX_TERM_LENGTH = 60
MAX_NAME = 40
MAX_ABOUT = 300

_ACTIVE_KEY = "kit_active"
_UNDO_KEY = "kit_undo"
# What the kit set, so undo can tell its changes from the user's later ones.
_APPLIED_KEY = "kit_applied"
# Settings that are lists of the user's own words or packs plus the kit's.
_LIST_KEYS = ("packs", "vocabulary")
_SUGGESTED_KEY = "kit_suggested"

# The welcome's "What do you mostly write?" answer (core/voice_profile.py) ->
# the kit suggested on the Kits page.
FIELD_KITS = {"medical": "medical", "legal": "legal", "code": "code"}


@dataclass(frozen=True)
class Change:
    label: str
    before: str
    after: str


def get_kit(kit_id: str) -> Kit | None:
    return _BY_ID.get(kit_id) or user_kits_by_id().get(kit_id)


def all_kits() -> list[Kit]:
    return list(KITS) + list(user_kits_by_id().values())


def _target_values(kit: Kit) -> dict[str, object]:
    values = dict(kit.values)
    if kit.add_packs:
        current = settings.get_enabled_packs()
        values["packs"] = current + [p for p in kit.add_packs if p not in current]
    if kit.add_terms:
        current = settings.get_custom_vocabulary()
        known = {t.lower() for t in current}
        values["vocabulary"] = current + [t for t in kit.add_terms if t.lower() not in known]
    return values


def preview(kit_id: str) -> list[Change]:
    """What applying the kit would change right now, without changing anything.
    Settings already at the kit's value are left out."""
    kit = _require(kit_id)
    changes = []
    for key, value in _target_values(kit).items():
        setting = SETTINGS[key]
        current = setting.get()
        if current != value:
            changes.append(Change(setting.label, setting.show(current), setting.show(value)))
    return changes


def active_kit() -> str | None:
    value = settings._settings().value(_ACTIVE_KEY, "")
    return str(value) if value and get_kit(str(value)) else None


def _saved_values(store_key: str) -> dict[str, object]:
    raw = settings._settings().value(store_key, "")
    try:
        data = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return {k: v for k, v in data.items() if k in SETTINGS} if isinstance(data, dict) else {}


def apply(kit_id: str) -> list[Change]:
    """Switch the kit on and return what changed. Any other active kit is undone
    first, so Undo later restores the user's own values, not another kit's."""
    kit = _require(kit_id)
    if active_kit():
        undo()
    changes = preview(kit_id)
    targets = _target_values(kit)
    before = {key: SETTINGS[key].get() for key in targets}
    for key, value in targets.items():
        if before[key] != value:
            SETTINGS[key].set(value)
    applied = {key: SETTINGS[key].get() for key in targets}
    store = settings._settings()
    store.setValue(_UNDO_KEY, json.dumps(before))
    store.setValue(_APPLIED_KEY, json.dumps(applied))
    store.setValue(_ACTIVE_KEY, kit.id)
    return changes


def _without_kit_items(current: object, before: object, applied: object) -> object:
    """The list as it is now, minus only what the kit added to it."""
    if not all(isinstance(items, list) for items in (current, before, applied)):
        return before
    own = {str(item).lower() for item in before}
    added = {str(item).lower() for item in applied} - own
    return [item for item in current if str(item).lower() not in added]


def undo() -> list[Change]:
    """Put back the values the active kit replaced and return what changed.
    Words and packs the user added since stay, and so does any setting they
    changed by hand while the kit was on."""
    applied = _saved_values(_APPLIED_KEY)
    changes = []
    for key, value in _saved_values(_UNDO_KEY).items():
        setting = SETTINGS[key]
        current = setting.get()
        if key in _LIST_KEYS:
            value = _without_kit_items(current, value, applied.get(key))
        elif key in applied and current != applied[key]:
            continue
        if current != value:
            setting.set(value)
            changes.append(Change(setting.label, setting.show(current), setting.show(value)))
    store = settings._settings()
    store.remove(_UNDO_KEY)
    store.remove(_APPLIED_KEY)
    store.remove(_ACTIVE_KEY)
    return changes


def suggested_kit() -> str | None:
    """The kit the first-run answers point to, shown first on the Kits page."""
    value = settings._settings().value(_SUGGESTED_KEY, "")
    return str(value) if value and get_kit(str(value)) else None


def set_suggested_kit(kit_id: str | None) -> None:
    if kit_id is None:
        settings._settings().remove(_SUGGESTED_KEY)
    elif get_kit(kit_id):
        settings._settings().setValue(_SUGGESTED_KEY, kit_id)


def ordered_kits() -> list[Kit]:
    """All kits, the suggested one first."""
    first = suggested_kit()
    return sorted(all_kits(), key=lambda kit: kit.id != first)


def _require(kit_id: str) -> Kit:
    kit = get_kit(kit_id)
    if kit is None:
        raise KeyError(kit_id)
    return kit


# -- Your own kits and .voxkit files ---------------------------------------

def to_json(kit: Kit) -> str:
    """The .voxkit file: plain JSON that Windows and Android both read."""
    return json.dumps(
        {
            "voxkit": FORMAT_VERSION,
            "name": kit.name,
            "about": kit.for_whom,
            "settings": kit.values,
            "add_packs": list(kit.add_packs),
            "add_words": list(kit.add_terms),
        },
        indent=2,
        ensure_ascii=False,
    )


def _clean_text(value: object, limit: int) -> str:
    text = re.sub(r"\s+", " ", value).strip() if isinstance(value, str) else ""
    return text[:limit]


def parse_kit(text: str, kit_id: str = "") -> Kit:
    """Reads a .voxkit file. Raises ValueError when it isn't one; unknown or
    invalid settings are dropped rather than applied."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError("This is not a VoxScribe kit file.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("voxkit"), int):
        raise ValueError("This is not a VoxScribe kit file.")
    if data["voxkit"] > FORMAT_VERSION:
        raise ValueError("This kit was made by a newer VoxScribe. Update VoxScribe to use it.")
    name = _clean_text(data.get("name"), MAX_NAME)
    if not name:
        raise ValueError("This kit has no name.")
    raw = data.get("settings")
    values = {
        key: value
        for key, value in (raw.items() if isinstance(raw, dict) else [])
        if key in SETTINGS and SETTINGS[key].valid(value)
    }
    from core.term_packs import BUILTIN_PACKS

    builtin_packs = {pid for pid, _ in BUILTIN_PACKS}
    packs = data.get("add_packs")
    add_packs = tuple(
        dict.fromkeys(p for p in (packs if isinstance(packs, list) else []) if p in builtin_packs)
    )
    words = data.get("add_words")
    add_terms = []
    for word in words if isinstance(words, list) else []:
        term = _clean_text(word, MAX_TERM_LENGTH + 1).replace(",", " ").strip()
        if term and len(term) <= MAX_TERM_LENGTH and term.lower() not in {
            t.lower() for t in add_terms
        }:
            add_terms.append(term)
        if len(add_terms) >= MAX_TERMS:
            break
    if not values and not add_packs and not add_terms:
        raise ValueError("This kit doesn't change anything VoxScribe knows about.")
    return Kit(
        kit_id or USER_PREFIX + _slug(name),
        name,
        _clean_text(data.get("about"), MAX_ABOUT) or "A kit you added.",
        values,
        add_packs=add_packs,
        add_terms=tuple(add_terms),
        builtin=False,
    )


def _slug(name: str) -> str:
    return re.sub(r"[^\w\- ]", "", name).strip().replace(" ", "-").lower()[:MAX_NAME] or "kit"


def user_kits_by_id() -> dict[str, Kit]:
    kits: dict[str, Kit] = {}
    try:
        paths = sorted(USER_DIR.glob("*" + FILE_SUFFIX))
    except OSError:
        return kits
    for path in paths:
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
            kit = parse_kit(path.read_text(encoding="utf-8"), USER_PREFIX + path.stem)
        except (OSError, ValueError, UnicodeDecodeError):
            continue
        kits[kit.id] = kit
    return kits


def _store(kit: Kit) -> Kit:
    """Writes the kit into the app's kits folder, under a free file name."""
    USER_DIR.mkdir(parents=True, exist_ok=True)
    stem = _slug(kit.name)
    path = USER_DIR / f"{stem}{FILE_SUFFIX}"
    number = 2
    while path.exists():
        path = USER_DIR / f"{stem}-{number}{FILE_SUFFIX}"
        number += 1
    stored = Kit(
        USER_PREFIX + path.stem, kit.name, kit.for_whom, kit.values,
        kit.add_packs, kit.add_terms, builtin=False,
    )
    path.write_text(to_json(stored), encoding="utf-8")
    return stored


def save_current_setup(name: str, about: str = "") -> Kit:
    """Your setup as it is now, as a kit you can apply later or share."""
    name = _clean_text(name, MAX_NAME)
    if not name:
        raise ValueError("Give the kit a name.")
    values = {
        key: setting.get()
        for key, setting in SETTINGS.items()
        if key not in ("packs", "vocabulary")
    }
    from core.term_packs import BUILTIN_PACKS

    builtin_packs = {pid for pid, _ in BUILTIN_PACKS}
    kit = Kit(
        "",
        name,
        _clean_text(about, MAX_ABOUT) or "Saved from my own setup.",
        values,
        add_packs=tuple(p for p in settings.get_enabled_packs() if p in builtin_packs),
        add_terms=tuple(settings.get_custom_vocabulary()[:MAX_TERMS]),
        builtin=False,
    )
    return _store(kit)


def import_kit(source: Path) -> Kit:
    """Copies a .voxkit file into the app's kits folder. Raises ValueError for a
    file that is too big or isn't a kit."""
    try:
        if source.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("That file is too big for a kit.")
        text = source.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("This is not a VoxScribe kit file.") from exc
    kit = parse_kit(text)
    # Opening the same file twice (a double-click, then another) adds it once.
    for existing in user_kits_by_id().values():
        if (existing.name, existing.for_whom, existing.values, existing.add_packs,
                existing.add_terms) == (kit.name, kit.for_whom, kit.values, kit.add_packs,
                                        kit.add_terms):
            return existing
    return _store(kit)


def export_kit(kit_id: str, target: Path) -> None:
    target.write_text(to_json(_require(kit_id)), encoding="utf-8")


def remove_user_kit(kit_id: str) -> bool:
    """Deletes one of your own kits. Undoes it first when it is on."""
    if not kit_id.startswith(USER_PREFIX) or get_kit(kit_id) is None:
        return False
    if active_kit() == kit_id:
        undo()
    try:
        (USER_DIR / (kit_id[len(USER_PREFIX):] + FILE_SUFFIX)).unlink()
    except OSError:
        return False
    if suggested_kit() is None:
        set_suggested_kit(None)
    return True
