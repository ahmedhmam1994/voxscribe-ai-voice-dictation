"""Tests for core/kits.py: apply, preview and undo against a throwaway settings file."""

import json

import pytest
from PySide6.QtCore import QSettings

import core.settings as settings
from core import kits


@pytest.fixture(autouse=True)
def _temp_settings(monkeypatch, tmp_path):
    ini_path = str(tmp_path / "settings.ini")
    monkeypatch.setattr(
        settings, "_settings", lambda: QSettings(ini_path, QSettings.Format.IniFormat)
    )
    monkeypatch.setattr(kits, "USER_DIR", tmp_path / "kits")


def test_every_kit_uses_known_settings_and_packs():
    from core.modes import MODES
    from core.term_packs import BUILTIN_PACKS

    pack_ids = {pid for pid, _ in BUILTIN_PACKS}
    for kit in kits.KITS:
        assert set(kit.values) <= set(kits.SETTINGS)
        assert set(kit.add_packs) <= pack_ids
        if "mode" in kit.values:
            assert kit.values["mode"] in MODES


def test_apply_changes_settings_and_reports_them():
    changes = kits.apply("medical")
    assert settings.get_mode() == "notes"
    assert settings.get_offline_mode_enabled() is True
    assert "medical" in settings.get_enabled_packs()
    assert kits.active_kit() == "medical"
    labels = {c.label for c in changes}
    assert {"Word packs", "Dictation mode", "Offline mode"} <= labels


def test_undo_restores_the_users_own_values():
    settings.set_enabled_packs(["business"])
    settings.set_talk_mode("hold")
    settings.set_cleanup_enabled(False)
    kits.apply("legal")
    assert settings.get_enabled_packs() == ["business", "legal"]
    kits.undo()
    assert settings.get_enabled_packs() == ["business"]
    assert settings.get_cleanup_enabled() is False
    assert settings.get_mode() == "default"
    assert kits.active_kit() is None


def test_switching_kits_undoes_the_first_one():
    kits.apply("medical")
    kits.apply("code")
    assert kits.active_kit() == "code"
    assert "medical" not in settings.get_enabled_packs()
    assert settings.get_offline_mode_enabled() is False
    kits.undo()
    assert settings.get_enabled_packs() == []
    assert settings.get_code_dictation_enabled() is False


def test_preview_skips_values_already_set_and_changes_nothing():
    settings.set_talk_mode("toggle")
    changes = kits.preview("accessibility")
    assert "Hotkey" not in {c.label for c in changes}
    assert settings.get_read_back_enabled() is False
    assert kits.active_kit() is None


def test_corrupt_undo_data_is_ignored():
    settings._settings().setValue("kit_undo", "{not json")
    settings._settings().setValue("kit_active", "medical")
    assert kits.undo() == []
    assert kits.active_kit() is None


def test_suggested_kit_goes_first_and_ignores_unknown_ids():
    assert kits.suggested_kit() is None
    kits.set_suggested_kit("legal")
    assert kits.ordered_kits()[0].id == "legal"
    assert len(kits.ordered_kits()) == len(kits.KITS)
    kits.set_suggested_kit("nonsense")
    assert kits.suggested_kit() == "legal"
    kits.set_suggested_kit(None)
    assert kits.suggested_kit() is None


def test_field_kits_point_at_real_fields_and_kits():
    from core.voice_profile import FIELDS

    field_ids = {f.id for f in FIELDS}
    for field_id, kit_id in kits.FIELD_KITS.items():
        assert field_id in field_ids
        assert kits.get_kit(kit_id) is not None


def test_save_export_import_round_trip(tmp_path):
    settings.set_enabled_packs(["medical"])
    settings.set_custom_vocabulary(["Dr. Okafor", "Ward 7B"])
    settings.set_talk_mode("toggle")
    saved = kits.save_current_setup("Ward 7 nurses", "Night shift notes")
    assert saved.id.startswith(kits.USER_PREFIX)
    assert kits.get_kit(saved.id).add_terms == ("Dr. Okafor", "Ward 7B")

    out = tmp_path / "ward.voxkit"
    kits.export_kit(saved.id, out)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["voxkit"] == 1 and data["add_packs"] == ["medical"]

    imported = kits.import_kit(out)
    assert imported.id == saved.id  # the same kit is not added twice
    assert imported.values["talk_mode"] == "toggle"
    assert len(kits.user_kits_by_id()) == 1

    data["about"] = "Day shift"
    out.write_text(json.dumps(data), encoding="utf-8")
    other = kits.import_kit(out)
    assert other.id != saved.id  # a different kit with the same name gets its own file


def test_applying_an_imported_kit_adds_words_and_undo_removes_them(tmp_path):
    settings.set_custom_vocabulary(["Mine"])
    path = tmp_path / "team.voxkit"
    path.write_text(
        json.dumps({"voxkit": 1, "name": "Team", "settings": {"smart": True},
                    "add_words": ["Acme", "mine"]}),
        encoding="utf-8",
    )
    kit = kits.import_kit(path)
    kits.apply(kit.id)
    assert settings.get_custom_vocabulary() == ["Mine", "Acme"]
    assert settings.get_smart_formatting_enabled() is True
    kits.undo()
    assert settings.get_custom_vocabulary() == ["Mine"]


def _apply_kit_with_words(words):
    kit = kits._store(
        kits.parse_kit(json.dumps({"voxkit": 1, "name": "Ward", "add_words": words}))
    )
    kits.apply(kit.id)
    return kit


def test_words_added_while_a_kit_is_on_survive_undo():
    settings.set_custom_vocabulary(["Mine"])
    _apply_kit_with_words(["Acme"])
    settings.set_custom_vocabulary(settings.get_custom_vocabulary() + ["Siobhan"])
    kits.undo()
    assert settings.get_custom_vocabulary() == ["Mine", "Siobhan"]


def test_words_added_while_a_kit_is_on_survive_switching_and_removing_it():
    kit = _apply_kit_with_words(["Acme"])
    settings.set_custom_vocabulary(settings.get_custom_vocabulary() + ["Siobhan"])
    kits.apply("medical")
    assert settings.get_custom_vocabulary() == ["Siobhan"]
    kits.apply(kit.id)
    assert settings.get_custom_vocabulary() == ["Siobhan", "Acme"]
    kits.remove_user_kit(kit.id)
    assert settings.get_custom_vocabulary() == ["Siobhan"]


def test_a_word_deleted_while_a_kit_is_on_stays_deleted():
    settings.set_custom_vocabulary(["Mine", "Old"])
    _apply_kit_with_words(["Acme"])
    settings.set_custom_vocabulary(["Mine", "Acme"])
    kits.undo()
    assert settings.get_custom_vocabulary() == ["Mine"]


def test_a_pack_switched_on_while_a_kit_is_on_survives_undo():
    kits.apply("medical")
    settings.set_enabled_packs(settings.get_enabled_packs() + ["legal"])
    kits.undo()
    assert settings.get_enabled_packs() == ["legal"]


def test_a_setting_changed_by_hand_while_a_kit_is_on_is_kept():
    kits.apply("medical")
    settings.set_mode("email")
    kits.undo()
    assert settings.get_mode() == "email"
    assert settings.get_offline_mode_enabled() is False


def test_undo_still_works_for_a_kit_applied_before_kit_applied_was_saved():
    kits.apply("accessibility")
    settings._settings().remove("kit_applied")
    kits.undo()
    assert settings.get_talk_mode() == "hold"
    assert settings.get_read_back_enabled() is False


def test_untrusted_file_keeps_only_known_valid_values():
    kit = kits.parse_kit(json.dumps({
        "voxkit": 1,
        "name": "  Odd\n kit  ",
        "settings": {
            "mode": "hack", "talk_mode": "toggle", "cleanup": "yes",
            "packs": ["medical"], "hotkey": "a", "offline": True,
        },
        "add_packs": ["medical", "user:evil", "medical"],
        "add_words": ["ok", "x" * 200, 5, "a,b"],
    }))
    assert kit.name == "Odd kit"
    assert kit.values == {"talk_mode": "toggle", "offline": True}
    assert kit.add_packs == ("medical",)
    assert kit.add_terms == ("ok", "a b")


@pytest.mark.parametrize(
    "text",
    ["not json", "[]", json.dumps({"name": "x"}), json.dumps({"voxkit": 1}),
     json.dumps({"voxkit": 99, "name": "x", "settings": {"smart": True}}),
     json.dumps({"voxkit": 1, "name": "x", "settings": {"nope": 1}})],
)
def test_bad_files_are_refused(text):
    with pytest.raises(ValueError):
        kits.parse_kit(text)


def test_too_big_file_is_refused(tmp_path):
    path = tmp_path / "big.voxkit"
    path.write_text(" " * (kits.MAX_FILE_BYTES + 1), encoding="utf-8")
    with pytest.raises(ValueError):
        kits.import_kit(path)


def test_removing_an_active_user_kit_undoes_it():
    settings.set_smart_formatting_enabled(False)
    settings.set_smart_formatting_enabled(True)
    saved = kits.save_current_setup("Mine")
    settings.set_smart_formatting_enabled(False)
    kits.apply(saved.id)
    assert settings.get_smart_formatting_enabled() is True
    assert kits.remove_user_kit(saved.id) is True
    assert settings.get_smart_formatting_enabled() is False
    assert kits.get_kit(saved.id) is None
    assert kits.remove_user_kit("medical") is False


def test_kit_files_on_the_site_keep_every_setting():
    from pathlib import Path

    folder = Path(__file__).resolve().parent.parent / "docs" / "kits"
    files = sorted(folder.glob("*.voxkit"))
    assert files
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        kit = kits.parse_kit(path.read_text(encoding="utf-8"))
        assert kit.values == data["settings"], path.name
        assert list(kit.add_packs) == data["add_packs"], path.name
        assert list(kit.add_terms) == data["add_words"], path.name
