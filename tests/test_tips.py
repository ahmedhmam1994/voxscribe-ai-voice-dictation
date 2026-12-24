from dataclasses import replace

from core import tips


def _state(**kw):
    base = tips.TipState(
        dictations=5, seconds=5.0, language="auto", field=None, pro=False,
        voice_commands_on=True, hands_free_left=3, translate_left=3, ask_left=3,
        shown=frozenset(), shown_today=False,
    )  # fmt: skip
    return replace(base, **kw)


def test_nothing_in_the_first_dictations():
    assert tips.pick(_state(dictations=2, voice_commands_on=False), "f9") is None


def test_free_tip_comes_first():
    tip = tips.pick(_state(voice_commands_on=False, seconds=40, field="medical"), "f9")
    assert tip.id == "commands"


def test_one_a_day_and_off_switch_and_busy():
    s = _state(voice_commands_on=False)
    assert tips.pick(replace(s, shown_today=True), "f9") is None
    assert tips.pick(replace(s, enabled=False), "f9") is None
    assert tips.pick(replace(s, busy=True), "f9") is None


def test_each_tip_only_once():
    s = _state(voice_commands_on=False, seconds=40)
    assert tips.pick(replace(s, shown=frozenset({"commands"})), "f9").id == "hands_free"
    assert tips.pick(replace(s, shown=frozenset({"commands", "hands_free"})), "f9") is None


def test_hands_free_needs_a_long_dictation_and_tries_left():
    assert tips.pick(_state(seconds=10), "f9") is None
    tip = tips.pick(_state(seconds=25), "f9")
    assert tip.id == "hands_free" and "F9" in tip.text and "3 free sessions" in tip.text
    assert tips.pick(_state(seconds=25, hands_free_left=0), "f9") is None
    pro_tip = tips.pick(_state(seconds=25, hands_free_left=0, pro=True), "f9")
    assert pro_tip.id == "hands_free" and "free session" not in pro_tip.text


def test_kit_only_for_fields_with_a_kit():
    assert tips.pick(_state(field="medical"), "f9").id == "kit_medical"
    assert tips.pick(_state(field="business"), "f9") is None
    assert tips.pick(_state(field="everyday"), "f9") is None


def test_translate_only_for_a_set_language_other_than_english():
    assert tips.pick(_state(language="es"), "f9").id == "translate"
    assert tips.pick(_state(language="en"), "f9") is None
    assert tips.pick(_state(language="es", translate_left=0), "f9") is None


def test_ask_for_heavy_users():
    assert tips.pick(_state(dictations=14), "f9") is None
    tip = tips.pick(_state(dictations=15, ask_left=1), "f9")
    assert tip.id == "ask" and "1 free try." in tip.text


def test_no_dashes_in_tip_text():
    s = _state(voice_commands_on=False, seconds=40, field="legal", language="de", dictations=20)
    seen = set()
    while (tip := tips.pick(replace(s, shown=frozenset(seen)), "f9")) is not None:
        assert "\u2014" not in tip.title + tip.text and "\u2013" not in tip.title + tip.text
        seen.add(tip.id)
    assert seen == {"commands", "hands_free", "kit_legal", "translate", "ask"}
