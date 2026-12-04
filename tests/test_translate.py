"""Tests for core/translate.py and the translation parts of core/assistant.py,
core/settings.py and core/app_profiles.py. No model runs here: the prompt, the
reply cleanup and the checks that keep a wrong translation from being typed."""

from PySide6.QtCore import QSettings

import core.app_profiles as app_profiles
import core.assistant as assistant
import core.settings as settings
from core import translate


def _temp_settings(monkeypatch, tmp_path, *modules):
    ini = str(tmp_path / "settings.ini")
    for module in modules:
        monkeypatch.setattr(
            module, "_settings", lambda: QSettings(ini, QSettings.Format.IniFormat)
        )


def test_prompt_names_both_languages_and_the_terms_to_keep():
    messages = translate.build_messages("صباح الخير", "en", "ar", ["Postgres"])
    user = messages[1]["content"]
    assert "from Arabic into English" in user
    assert "Keep these exactly as written: Postgres." in user
    assert user.endswith("صباح الخير")


def test_prompt_without_a_source_language_lets_the_model_work_it_out():
    user = translate.build_messages("hola", "en")[1]["content"]
    assert user.startswith("Translate this into English.")


def test_user_rules_come_after_the_built_in_ones():
    system = translate.build_messages("hi", "ar", "en", rules="Use formal Arabic.")[0]["content"]
    assert system.startswith(translate.SYSTEM_PROMPT)
    assert system.endswith("Also follow these rules from the user:\nUse formal Arabic.")


def test_no_rules_leaves_the_prompt_alone():
    assert translate.build_messages("hi", "ar")[0]["content"] == translate.SYSTEM_PROMPT


def test_rules_are_cut_to_the_limit():
    long_rules = "x" * (assistant.MAX_INSTRUCTIONS_CHARS + 50)
    system = assistant.with_user_rules("base", long_rules)
    assert system.count("x") == assistant.MAX_INSTRUCTIONS_CHARS


def test_only_latin_terms_that_occur_are_kept():
    terms = ["Kubernetes", "Pinecone", "ميتفورمين", "a"]
    text = "شغل Kubernetes على السيرفر"
    assert translate.terms_to_keep(text, terms) == ["Kubernetes"]


def test_a_term_inside_another_word_is_not_kept():
    assert translate.terms_to_keep("the Postgresql server", ["Postgres"]) == []


def test_arabic_digits_count_as_the_same_number():
    assert translate.missing_numbers("الفاتورة رقم ١٢٠", "Invoice number 120") == []
    assert translate.missing_numbers("Invoice 120", "فاتورة ١٢٠") == []


def test_a_lost_number_is_found():
    assert translate.missing_numbers("pay 125% by the 5th", "pay by the fifth") == ["125", "5"]


def test_thousands_written_either_way_match():
    assert translate.missing_numbers("1,000 units", "1000 وحدة") == []


def test_check_refuses_empty_lost_numbers_and_runaway_replies():
    assert translate.check_translation("hi", "") is not None
    assert translate.check_translation("room 12", "the room") is not None
    assert translate.check_translation("hi", "word " * 200) is not None
    assert translate.check_translation("room 12", "غرفة 12") is None


def test_reply_labels_and_quotes_are_dropped():
    assert translate.clean_translation('English:\n"Good morning."') == "Good morning."
    assert translate.clean_translation("Translation:\nGood morning.") == "Good morning."
    # A first line that is real text stays.
    assert translate.clean_translation("Dear Sam:\nThanks.") == "Dear Sam:\nThanks."


def test_same_language_needs_a_known_source():
    assert translate.same_language("en", "en")
    assert not translate.same_language(None, "en")
    assert not translate.same_language("ar", "en")


def test_translate_settings_round_trip(monkeypatch, tmp_path):
    _temp_settings(monkeypatch, tmp_path, settings)
    assert settings.get_translate_hotkey() == ""
    assert settings.get_translate_target() == "en"
    assert settings.get_translate_source() is None
    settings.set_translate_hotkey("f7")
    settings.set_translate_target("ar")
    settings.set_translate_source("ar")
    assert settings.get_translate_hotkey() == "f7"
    assert settings.get_translate_target() == "ar"
    assert settings.get_translate_source() == "ar"
    settings.set_translate_target("klingon")
    assert settings.get_translate_target() == "en"


def test_translate_model_choice(monkeypatch, tmp_path):
    _temp_settings(monkeypatch, tmp_path, assistant)
    ready = set()
    monkeypatch.setattr(assistant, "model_ready", lambda m=None: m in ready)
    assistant.set_model_id("qwen3.5-9b")
    assert assistant.get_translate_model_choice() == assistant.TRANSLATE_AUTO
    # Automatic: the assistant's model until Gemma is downloaded.
    assert assistant.translate_model_id() == "qwen3.5-9b"
    ready.add("gemma-4-e4b")
    assert assistant.translate_model_id() == "gemma-4-e4b"
    assistant.set_translate_model_choice("qwen3.5-9b")
    assert assistant.translate_model_id() == "qwen3.5-9b"
    assistant.set_translate_model_choice("nonsense")
    assert assistant.get_translate_model_choice() == assistant.TRANSLATE_AUTO


def test_instructions_are_kept_per_feature(monkeypatch, tmp_path):
    _temp_settings(monkeypatch, tmp_path, assistant)
    assistant.set_instructions("assistant", "  Short emails.  ")
    assistant.set_instructions("translate", "Formal Arabic.")
    assert assistant.get_instructions("assistant") == "Short emails."
    assert assistant.get_instructions("translate") == "Formal Arabic."
    system = assistant.build_edit_messages("x", "shorter", "Short emails.")[0]["content"]
    assert system.endswith("Short emails.")
    assert assistant.build_messages("x", "shorter")[0]["content"] == assistant.SYSTEM_PROMPT


def test_profiles_take_a_translate_language():
    parsed = app_profiles.parse_lines("outlook.exe => translate_to=EN\nx.exe => translate_to=zz")
    assert parsed == {"outlook.exe": {"translate_to": "en"}}
    assert app_profiles.format_lines(parsed) == "outlook.exe => translate_to=en"


class _FakeAssistant(assistant.Assistant):
    """Answers from a list instead of a model."""

    def __init__(self, replies):
        super().__init__()
        self.replies = list(replies)
        self.prompts = []

    def _complete(self, messages, max_tokens, model_id=None):
        self.prompts.append(messages[1]["content"])
        return self.replies.pop(0)


def test_translate_retries_once_when_a_number_is_lost(monkeypatch):
    monkeypatch.setattr(assistant, "translate_model_id", lambda: "gemma-4-e4b")
    monkeypatch.setattr(assistant, "get_instructions", lambda feature: "")
    fake = _FakeAssistant(["Invoice not paid.", "Invoice 120 not paid."])
    assert fake.translate("الفاتورة ١٢٠ لم تدفع", "en", "ar") == "Invoice 120 not paid."
    assert "Keep these exactly as written: 120." in fake.prompts[1]


def test_translate_refuses_when_the_retry_still_loses_the_number(monkeypatch):
    monkeypatch.setattr(assistant, "translate_model_id", lambda: "gemma-4-e4b")
    monkeypatch.setattr(assistant, "get_instructions", lambda feature: "")
    fake = _FakeAssistant(["Invoice not paid.", "Invoice still not paid."])
    try:
        fake.translate("الفاتورة ١٢٠ لم تدفع", "en", "ar")
    except assistant.AssistantError as exc:
        assert "number" in str(exc)
    else:
        raise AssertionError("a lost number must not be typed")


def test_translate_has_free_tries(monkeypatch, tmp_path):
    # The Translate key checks this on every press; an unknown feature name raised.
    _temp_settings(monkeypatch, tmp_path, settings)
    assert settings.get_feature_trials_left("translate") == settings.FREE_FEATURE_TRIALS
    assert settings.use_feature_trial("translate") == settings.FREE_FEATURE_TRIALS - 1


def test_prompt_says_the_text_can_be_misheard():
    assert "misheard" in translate.SYSTEM_PROMPT


def test_two_hearings_go_in_as_two_versions():
    system, user = (
        m["content"]
        for m in translate.build_messages("صباح الخير", "en", "ar", alternate="صباح النور")
    )
    assert system.startswith(translate.SYSTEM_PROMPT + translate.TWO_VERSIONS_RULE)
    assert user.endswith("Version 1:\nصباح الخير\n\nVersion 2:\nصباح النور")
    # The same text twice is one version.
    same = translate.build_messages("hi", "ar", alternate="hi")
    assert "Version 2" not in same[1]["content"]


def test_hearing_plan_only_for_arabic():
    assert translate.hearing_plan("cohere", "ar") == (("cohere-14", "moonshine-ar"), None)
    assert translate.hearing_plan("moonshine", "ar") == (("moonshine-ar", "cohere-14"), None)
    assert translate.hearing_plan("both", "ar") == (("cohere-14", "moonshine-ar"), "moonshine-ar")
    assert translate.hearing_plan("both", "en") == ((), None)


def test_hearing_plan_for_other_languages_uses_the_ready_models():
    plan = translate.hearing_plan
    assert plan("cohere", "hi", ("nemotron",)) == (("nemotron",), None)
    # Both: the next ready model, else Whisper, never the same one twice.
    assert plan("both", "hi", ("nemotron",)) == (("nemotron",), "whisper")
    assert plan("both", "ja", ("cohere-14", "nemotron")) == (("cohere-14", "nemotron"), "nemotron")
    assert plan("both", "es", ()) == ((), None)
    assert plan("both", None, ("x",)) == ((), None)
    assert translate.hearing_plan("nonsense", "ar")[0][0] == "cohere-14"


def test_hearing_setting_defaults_to_cohere(monkeypatch, tmp_path):
    _temp_settings(monkeypatch, tmp_path, settings)
    assert settings.get_translate_hearing() == "cohere"
    settings.set_translate_hearing("both")
    assert settings.get_translate_hearing() == "both"
    settings.set_translate_hearing("zz")
    assert settings.get_translate_hearing() == "cohere"


def test_disputed_numbers_are_the_ones_only_one_hearing_has():
    assert translate.disputed_numbers("الفاتورة 125 يوم ٥", "الفاتورة 120 يوم 5") == ["125", "120"]
    assert translate.disputed_numbers("room 12", None) == []


def test_a_disputed_number_does_not_block_the_translation(monkeypatch):
    monkeypatch.setattr(assistant, "translate_model_id", lambda: "gemma-4-e4b")
    monkeypatch.setattr(assistant, "get_instructions", lambda feature: "")
    fake = _FakeAssistant(["Invoice 120 is due on day 5."])
    result = fake.translate("الفاتورة 125 يوم 5", "en", "ar", alternate="الفاتورة 120 يوم 5")
    assert result == "Invoice 120 is due on day 5."
    assert len(fake.prompts) == 1  # no retry for the disputed number
    assert "Version 2:" in fake.prompts[0]


def test_an_agreed_number_is_still_enforced_with_two_hearings(monkeypatch):
    monkeypatch.setattr(assistant, "translate_model_id", lambda: "gemma-4-e4b")
    monkeypatch.setattr(assistant, "get_instructions", lambda feature: "")
    fake = _FakeAssistant(["Invoice due.", "Invoice still due."])
    try:
        fake.translate("الفاتورة 125 يوم 5", "en", "ar", alternate="الفاتورة 120 يوم 5")
    except assistant.AssistantError:
        pass
    else:
        raise AssertionError("the agreed 5 was lost")


def test_keep_end_mark_adds_a_dropped_full_stop():
    said = "I bought 2 tickets."
    assert translate.keep_end_mark(said, "اشتريت تذكرتين", "ar") == "اشتريت تذكرتين."
    assert translate.keep_end_mark("Is it ready?", "هل هو جاهز", "ar") == "هل هو جاهز؟"
    assert translate.keep_end_mark("Is it ready?", "Est-ce prêt", "fr") == "Est-ce prêt?"
    assert translate.keep_end_mark("Done.", "完成", "zh") == "完成。"
    assert translate.keep_end_mark("هل هو جاهز؟", "Is it ready", "en") == "Is it ready?"


def test_keep_end_mark_leaves_finished_or_unmarked_text():
    assert translate.keep_end_mark("Hello.", "Bonjour !", "fr") == "Bonjour !"
    assert translate.keep_end_mark("Hello.", "مرحبا.", "ar") == "مرحبا."
    assert translate.keep_end_mark("Hello.", "", "ar") == ""


def test_keep_end_mark_ends_a_bare_transcript_with_a_full_stop():
    assert translate.keep_end_mark("ماحدش جه النهارده", "No one came today", "en") == (
        "No one came today."
    )
    assert translate.keep_end_mark("hello", "مرحبا", "ar") == "مرحبا."
    assert translate.keep_end_mark("你好", "Hello", "zh") == "Hello。"


def test_english_digits_turns_number_words_into_digits():
    assert (
        translate.english_digits("We need twenty copies of the report before 1:00 AM.")
        == "We need 20 copies of the report before 1:00 AM."
    )
    assert (
        translate.english_digits("Take two pills every eight hours for five days.")
        == "Take 2 pills every 8 hours for 5 days."
    )
    assert translate.english_digits("one hundred and twenty-five") == "125"


def test_english_digits_leaves_words_that_are_not_counts():
    for text in ("This one is better.", "No one came.", "A thousand thanks.", "often", "Zero"):
        assert translate.english_digits(text) == text
    assert translate.english_digits("twenty twenty six") == "twenty twenty six"


def test_numbers_read_spaced_thousands_cjk_units_and_skip_months():
    # FLEURS test, 2026-12-03: each of these stopped a right translation.
    assert translate.numbers("plus de 800 000 soldats") == ["800000"]
    assert translate.numbers("plus de 800 000 soldats") == ["800000"]
    assert translate.missing_numbers("plus de 800 000 soldats", "over 800,000 soldiers") == []
    assert translate.numbers("約1万年前") == ["10000"]
    assert translate.missing_numbers("約1万年前", "about 10,000 years ago") == []
    assert translate.missing_numbers("1.5万人", "15,000 people") == []
    said = "该项目于 2011 年 8 月完工，直到 2017 年 3 月才开始通车。"
    out = "It was finished in August 2011 and opened in March 2017."
    assert translate.missing_numbers(said, out) == []
    assert translate.missing_numbers("15 米", "15 meters") == []
    assert translate.missing_numbers("15 米", "50 meters") == ["15"]


def test_keep_end_mark_sees_a_mark_inside_closing_quotes():
    said = "صباح الخير: \"أرجو إرسال التقرير\""
    quoted = 'Good morning: "Please send it."'
    assert translate.keep_end_mark(said, quoted, "en") == quoted
    assert translate.keep_end_mark("hi", "(done!)", "en") == "(done!)"
    assert translate.keep_end_mark("hi", 'He said "hello"', "en") == 'He said "hello".'
