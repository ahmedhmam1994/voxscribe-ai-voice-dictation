import pytest

from core import term_packs
from core.term_packs import combined_terms, correct_text, hint_prompt, parse_pack_text

MEDICAL = term_packs.pack_terms("medical")
LEGAL = term_packs.pack_terms("legal")
BUSINESS = term_packs.pack_terms("business")
FUZZY = term_packs.pack_fuzzy_terms("medical")


def test_builtin_packs_are_not_empty():
    assert len(MEDICAL) > 200
    assert len(LEGAL) > 150
    assert len(BUSINESS) > 150


def test_parse_skips_notes_blanks_and_repeats():
    text = "﻿# note\n\nMRI\n  habeas   corpus \nmri\n" + "x" * 80 + "\n"
    assert parse_pack_text(text) == ["MRI", "habeas corpus"]


@pytest.mark.parametrize(
    "heard, expected",
    [
        ("the mri showed nothing", "the MRI showed nothing"),
        ("Started on met formin today", "Started on metformin today"),
        ("She takes lisinipril daily", "She takes lisinopril daily"),
        ("Hypertension is common", "Hypertension is common"),
        ("a myocardial infarction", "a myocardial infarction"),
        ("an Ecg was done", "an ECG was done"),
        ("I started metorfumin and lezenobril.", "I started metformin and lisinopril."),
        ("apixiban and clopidogril", "apixaban and clopidogrel"),
        ("started metformin and lezenobrel.", "started metformin and lisinopril."),
    ],
)
def test_medical_corrections(heard, expected):
    assert correct_text(heard, MEDICAL, FUZZY) == expected


def test_start_of_sentence_capital_is_kept_for_lowercase_terms():
    assert correct_text("Metformin helps.", MEDICAL) == "Metformin helps."
    assert correct_text("Met formin helps.", MEDICAL) == "Metformin helps."


def test_phrase_casing():
    assert correct_text("he filed a habeas corpus petition", LEGAL) == (
        "he filed a habeas corpus petition"
    )
    assert correct_text("sign the nda today", LEGAL) == "sign the NDA today"
    assert correct_text("EBITDA grew, ebitda is up", BUSINESS) == "EBITDA grew, EBITDA is up"


def test_ordinary_sentences_are_left_alone():
    sentences = [
        "I will be in the office or at home, it does not matter.",
        "She said palpitation was the problem and the answer was simple.",
        "We bid on the bun and walked to the er clinic or the operating room.",
        "Please send the report and call me back about the meeting.",
        "The safe is in Sam's room at the tam hotel.",
    ]
    terms = combined_terms(["medical", "legal", "business"], [])
    for sentence in sentences:
        assert correct_text(sentence, terms) == sentence


def test_short_words_are_never_fuzzy_matched():
    assert correct_text("the stroke was mild", ["stroker"]) == "the stroke was mild"


def test_custom_vocabulary_is_corrected_too():
    assert correct_text("hello voxscribe", ["VoxScribe"]) == "hello VoxScribe"


def test_arabic_text_is_untouched():
    text = "هذا اجتماع مهم"
    assert correct_text(text, MEDICAL) == text


def test_nothing_to_do_without_terms():
    assert correct_text("anything", []) == "anything"
    assert correct_text("", ["MRI"]) == ""


def test_combined_terms_put_custom_first_without_repeats():
    terms = combined_terms(["business"], ["Ahmed", "kpi"])
    assert terms[:2] == ["Ahmed", "kpi"]
    assert [t.lower() for t in terms].count("kpi") == 1


def test_hint_prompt_is_short_and_covers_each_pack():
    prompt = hint_prompt(["medical", "legal", "business"], ["Ahmed"])
    assert prompt.startswith("Vocabulary that may come up: Ahmed,")
    assert len(prompt) < 560
    assert "metformin" in prompt
    assert "habeas corpus" in prompt
    assert "EBITDA" in prompt


def test_hint_prompt_none_when_nothing_selected():
    assert hint_prompt([], []) is None


def test_import_and_remove_user_pack(tmp_path, monkeypatch):
    monkeypatch.setattr(term_packs, "USER_DIR", tmp_path / "packs")
    source = tmp_path / "Clinic names.txt"
    source.write_text("# mine\nDr. Okafor\nNorthside Clinic\n", encoding="utf-8")
    pack_id, label, count = term_packs.import_pack(source)
    assert (pack_id, label, count) == ("user:Clinic names", "Clinic names", 2)
    assert term_packs.pack_terms(pack_id) == ["Dr. Okafor", "Northside Clinic"]
    assert any(p[0] == pack_id for p in term_packs.available_packs())
    assert term_packs.remove_user_pack(pack_id)
    assert term_packs.pack_terms(pack_id) == []


def test_import_rejects_empty_and_huge_files(tmp_path, monkeypatch):
    monkeypatch.setattr(term_packs, "USER_DIR", tmp_path / "packs")
    empty = tmp_path / "empty.txt"
    empty.write_text("# only a note\n", encoding="utf-8")
    with pytest.raises(ValueError):
        term_packs.import_pack(empty)
    huge = tmp_path / "huge.txt"
    huge.write_bytes(b"word\n" * 300_000)
    with pytest.raises(ValueError):
        term_packs.import_pack(huge)


def test_unknown_pack_id_has_no_terms():
    assert term_packs.pack_terms("nope") == []
    assert term_packs.pack_terms("user:../../evil") == []


def test_fuzzy_repair_only_reaches_marked_drug_names():
    terms = combined_terms(["medical", "legal", "business"], [])
    fuzzy = term_packs.combined_fuzzy_terms(["medical", "legal", "business"])
    assert "metformin" in fuzzy
    assert "depression" not in fuzzy and "litigation" not in fuzzy
    for sentence in [
        "Her expression showed relief and the complaints stopped.",
        "The evaluation and mitigation plan covers permission and discovery.",
        "The valuation of the contract depends on the validation step.",
    ]:
        assert correct_text(sentence, terms, fuzzy) == sentence


def test_without_fuzzy_terms_misspellings_stay():
    assert correct_text("lisinipril", MEDICAL) == "lisinipril"


def test_parse_pack_reads_fuzzy_sections():
    text = "\n".join(["a", "# fuzzy: on", "rarex", "# fuzzy: off", "common"])
    terms, fuzzy = term_packs.parse_pack(text)
    assert terms == ["a", "rarex", "common"]
    assert fuzzy == ["rarex"]


def test_capital_inside_a_sentence_is_lowered_for_lowercase_terms():
    assert correct_text("We gave Azithromycin today.", MEDICAL) == "We gave azithromycin today."
    assert correct_text("Done. Azithromycin next.", MEDICAL) == "Done. Azithromycin next."
    assert correct_text("Plan:\nAzithromycin daily", MEDICAL) == "Plan:\nAzithromycin daily"


ALL = ["medical", "legal", "business"]


@pytest.mark.parametrize(
    "heard, expected",
    [
        ("a chest X ray today", "a chest X-ray today"),
        ("tracking C A C and ARR", "tracking CAC and ARR"),
        ("ordered a C B C", "ordered a CBC"),
        ("given amoxillin daily", "given amoxicillin daily"),
        ("discuss the indomcification clause", "discuss the indemnification clause"),
        ("a laparoscopy and a colonoscopy", "a laparoscopy and a colonoscopy"),
        ("she had a colonoscopi", "she had a colonoscopy"),
    ],
)
def test_second_round_corrections(heard, expected):
    terms = combined_terms(ALL, [])
    fuzzy = term_packs.combined_fuzzy_terms(ALL)
    assert correct_text(heard, terms, fuzzy) == expected


def test_pack_fuzzy_blocks_hold_only_rare_words():
    fuzzy = {t.lower() for p in ALL for t in term_packs.pack_fuzzy_terms(p)}
    assert {"colonoscopy", "indemnification", "metformin"} <= fuzzy
    assert not {"depression", "litigation", "valuation", "paracentesis"} & fuzzy


def test_two_neighbouring_letters_swapped_in_a_drug_name():
    terms = combined_terms(["medical"], [])
    fuzzy = term_packs.combined_fuzzy_terms(["medical"])
    assert correct_text("on atrovastatine daily", terms, fuzzy) == "on atorvastatin daily"


def test_a_term_repeated_inside_a_fuzzy_block_keeps_its_place_and_gains_the_flag():
    terms, fuzzy = term_packs.parse_pack(
        "Kubernetes\nGitHub\nTerraform\n# fuzzy: on\nKubernetes\nTerraform\n# fuzzy: off\n"
    )
    assert terms == ["Kubernetes", "GitHub", "Terraform"]
    assert fuzzy == ["Kubernetes", "Terraform"]


def test_software_pack_repairs_rare_names_and_leaves_everyday_words_alone():
    terms = term_packs.combined_terms(["software"], [])
    fuzzy = term_packs.combined_fuzzy_terms(["software"])
    assert term_packs.correct_text("add it to kuburnets and terrafom", terms, fuzzy) == (
        "add it to Kubernetes and Terraform"
    )
    for word in ("suppose", "posters", "react", "rust", "go", "swift"):
        assert term_packs.correct_text(word, terms, fuzzy) == word


# --- Pro lists (core/packs/*_pro.txt) ---

PRO_IDS = list(term_packs.PRO_EXTENSIONS.values())


def test_every_pro_list_loads_and_is_large():
    for pro_id in PRO_IDS:
        assert len(term_packs.pack_terms(pro_id)) > 100, pro_id


def test_pro_lists_never_repeat_a_free_term():
    for base, pro_id in term_packs.PRO_EXTENSIONS.items():
        free = {t.lower() for t in term_packs.pack_terms(base)}
        repeats = [t for t in term_packs.pack_terms(pro_id) if t.lower() in free]
        assert repeats == [], (pro_id, repeats)


def test_pro_lists_are_not_offered_as_their_own_packs():
    ids = {pack_id for pack_id, _, _ in term_packs.available_packs()}
    assert not ids & set(PRO_IDS)


def test_with_pro_adds_each_list_after_its_pack():
    assert term_packs.with_pro(["medical", "legal"], True) == [
        "medical", "medical_pro", "legal", "legal_pro",
    ]
    assert term_packs.with_pro(["medical", "legal"], False) == ["medical", "legal"]


def test_with_pro_drops_stray_pro_ids_and_keeps_user_packs():
    assert term_packs.with_pro(["medical_pro", "user:mine"], True) == ["user:mine"]
    assert term_packs.with_pro(["medical_pro"], False) == []


def test_pro_term_count():
    assert term_packs.pro_term_count("medical") == len(term_packs.pack_terms("medical_pro"))
    assert term_packs.pro_term_count("user:mine") == 0


def test_pro_medical_repairs_a_misspelled_rare_drug():
    fuzzy = term_packs.combined_fuzzy_terms(["medical", "medical_pro"])
    terms = term_packs.combined_terms(["medical", "medical_pro"], [])
    assert "dexmedetomidine" in fuzzy
    assert correct_text("started dexmedetomidene drip", terms, fuzzy) == "started dexmedetomidine drip"


@pytest.mark.parametrize(
    "text",
    [
        "We need it just in time for the launch.",
        "She has bled a little since Monday.",
        "I want to bid on the house.",
        "The faster whisper model is fine.",
    ],
)
def test_pro_lists_leave_everyday_phrases_alone(text):
    terms = term_packs.combined_terms(PRO_IDS, [])
    assert correct_text(text, terms, term_packs.combined_fuzzy_terms(PRO_IDS)) == text


_ALL_PRO = term_packs.with_pro(["medical", "legal", "business", "software"], True)
_ALL_TERMS = combined_terms(_ALL_PRO, [])
_ALL_FUZZY = term_packs.combined_fuzzy_terms(_ALL_PRO)


@pytest.mark.parametrize(
    "text",
    [
        "the inclusion criteria were met",  # was "inclisiran" (benchmark/false_flips.py)
        "segregation of duties matters",  # was "subrogation"
        "this law would take away the right to appeal",  # was "takeaway"
        "we will follow up on the report",  # was "follow-up"
        "where as before nothing changed",  # was "whereas"
        "the region there of was occupied",  # was "thereof"
        "please stand up for the vote",  # was "stand-up"
    ],
)
def test_everyday_words_said_right_are_never_flipped(text):
    assert correct_text(text, _ALL_TERMS, _ALL_FUZZY) == text


@pytest.mark.parametrize(
    ("said", "fixed"),
    [
        ("start lisinipril today", "start lisinopril today"),
        ("met formin twice daily", "metformin twice daily"),
        ("the amendment is in admissible", "the amendment is inadmissible"),
        ("the x ray showed nothing", "the X-ray showed nothing"),
    ],
)
def test_real_repairs_still_happen_with_the_everyday_guard(said, fixed):
    assert correct_text(said, _ALL_TERMS, _ALL_FUZZY) == fixed


def test_no_real_medical_word_is_turned_into_another():
    """1.9.2 changed 33 of these, such as ampicillin into amoxicillin."""
    words = term_packs._medical_words()
    assert {"ampicillin", "cycloserine", "saxagliptin", "neuropathic", "decompression"} <= words
    changed = [w for w in words if correct_text(f"the {w}", _ALL_TERMS, _ALL_FUZZY) != f"the {w}"]
    assert changed == []


def test_no_real_drug_name_is_turned_into_another():
    """Every ingredient and brand name of RxNorm, not only the ones in the pack."""
    words = term_packs._word_file(term_packs.DRUG_NAMES_PATH)
    assert len(words) > 10_000 and {"pentobarbital", "ampicillin", "vancocin"} <= words
    index = term_packs._index(tuple(_ALL_TERMS), tuple(_ALL_FUZZY))
    assert [(w, near) for w in words if (near := index.near(w)) and near.lower() != w] == []


def test_the_bigger_drug_list_repairs_what_a_real_dictation_got_wrong():
    heard = "the patient takes embicillin for neuropathetic pain"
    fixed = "the patient takes ampicillin for neuropathic pain"
    assert correct_text(heard, _ALL_TERMS, _ALL_FUZZY) == fixed
    # Too far from saxagliptin to be sure: never guessed.
    assert correct_text("zagzegibiltor", _ALL_TERMS, _ALL_FUZZY) == "zagzegibiltor"


def test_a_mishearing_as_close_to_an_unlisted_drug_is_left_alone():
    # fluvoxamine (not in the pack) is as likely as fluoxetine.
    assert correct_text("on fluoxamine", _ALL_TERMS, _ALL_FUZZY) == "on fluoxamine"
    assert correct_text("on metaprolol", _ALL_TERMS, _ALL_FUZZY) == "on metoprolol"
