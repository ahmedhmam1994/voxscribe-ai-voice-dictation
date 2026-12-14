"""Tests for core/modes.py."""

from core.modes import (
    AUTO_CHOICE,
    MODES,
    drop_final_period,
    effective_options,
    from_page_choice,
    mode_for_app,
    page_choice,
)


def test_free_uses_the_global_mode_everywhere():
    assert mode_for_app("slack.exe", {}, "notes", True, is_pro=False) == "notes"


def test_free_cannot_use_code_mode():
    assert mode_for_app("code.exe", {}, "code", True, is_pro=False) == "default"


def test_pro_switches_by_app():
    assert mode_for_app("Slack.exe", {}, "default", True, is_pro=True) == "chat"
    assert mode_for_app("OUTLOOK.EXE", {}, "default", True, is_pro=True) == "email"
    assert mode_for_app("code.exe", {}, "default", True, is_pro=True) == "code"


def test_pro_without_auto_switch_keeps_the_global_mode():
    assert mode_for_app("slack.exe", {}, "email", False, is_pro=True) == "email"


def test_unknown_app_uses_the_global_mode():
    assert mode_for_app("game.exe", {}, "notes", True, is_pro=True) == "notes"


def test_profile_mode_beats_auto_switch():
    assert mode_for_app("slack.exe", {"mode": "notes"}, "default", True, is_pro=True) == "notes"


def test_profile_options_override_the_mode():
    mode, options = effective_options(
        "slack.exe", {"smart": False, "language": "ar"}, "default", True, is_pro=True
    )
    assert mode == "chat"
    assert options["smart"] is False
    assert options["language"] == "ar"
    assert options["period"] is False


def test_free_ignores_profiles():
    mode, options = effective_options("slack.exe", {"smart": False}, "chat", True, is_pro=False)
    assert mode == "chat"
    assert options["smart"] is True


def test_default_mode_changes_nothing():
    assert effective_options("x.exe", {}, "default", False, is_pro=False) == ("default", {})


def test_drop_final_period_single_sentence():
    assert drop_final_period("See you at 5.") == "See you at 5"


def test_drop_final_period_keeps_multi_sentence_messages():
    text = "Running late. See you at 5."
    assert drop_final_period(text) == text


def test_drop_final_period_leaves_ellipsis_and_abbreviations():
    assert drop_final_period("Well...") == "Well..."
    assert drop_final_period("Bring pens, paper, etc.") == "Bring pens, paper, etc."


def test_drop_final_period_leaves_questions():
    assert drop_final_period("Are you coming?") == "Are you coming?"


# -- the Mode list on the Dictation page ----------------------------------------


def test_page_shows_automatic_only_with_pro():
    assert page_choice("notes", True, is_pro=True) == AUTO_CHOICE
    assert page_choice("notes", True, is_pro=False) == "notes"
    assert page_choice("email", False, is_pro=True) == "email"


def test_page_never_shows_a_pro_mode_without_pro():
    assert page_choice("code", False, is_pro=False) == "default"
    assert page_choice("nonsense", False, is_pro=True) == "default"


def test_picking_a_mode_with_pro_uses_it_in_every_app():
    mode, auto = from_page_choice("email", True, is_pro=True)
    assert (mode, auto) == ("email", False)
    assert mode_for_app("slack.exe", {}, mode, auto, is_pro=True) == "email"


def test_picking_automatic_switches_by_app_again():
    mode, auto = from_page_choice(AUTO_CHOICE, False, is_pro=True)
    assert (mode, auto) == ("default", True)
    assert mode_for_app("slack.exe", {}, mode, auto, is_pro=True) == "chat"


def test_free_pick_keeps_the_automatic_switch_for_later():
    assert from_page_choice("chat", True, is_pro=False) == ("chat", True)


def test_pro_choices_are_refused_without_pro():
    assert from_page_choice(AUTO_CHOICE, True, is_pro=False) is None
    assert from_page_choice("code", True, is_pro=False) is None


def test_what_you_pick_is_what_the_list_shows():
    for is_pro in (True, False):
        for choice in (AUTO_CHOICE, *MODES):
            new = from_page_choice(choice, True, is_pro)
            if new is not None:
                assert page_choice(*new, is_pro) == choice
