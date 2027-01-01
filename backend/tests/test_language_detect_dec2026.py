"""Language detection fixes from the 12 Dec 2026 chat audit (docs/75).

English questions about the food menu were read as Punjabi ("menu" was in the Roman Punjabi lexicon), a Hindi
speaker was answered in Marathi ("kay" counted only as Marathi), and Telugu spellings such as "untadha" were
missed. Messages here are synthetic, written to match the shapes seen in the audit.
"""

import pytest

from app.sru_agent.lingo import detect as ldetect
from app.sru_agent.lingo import requests as lrequests


def _confident(text: str) -> str | None:
    det = ldetect.detect(text)
    return det.language if det.confidence >= ldetect.CONFIDENT else None


@pytest.mark.parametrize("text", [
    "ap ka name kay hai",
    "ap ko kay bulau my",
    "sru me placement kayse hai",
    "placement kaisa hai",
])
def test_roman_hindi_is_hindi_not_marathi(text):
    assert _confident(text) == "hi", text


@pytest.mark.parametrize("text", ["tumcha nav kay aahe", "mala placement baddal sanga"])
def test_roman_marathi_still_reads_as_marathi(text):
    assert _confident(text) == "mr", text


@pytest.mark.parametrize("text", ["Parents entry pass untadha", "Hostel lo AC rooms untaya"])
def test_telugu_spellings_of_untadi(text):
    assert _confident(text) == "te", text


@pytest.mark.parametrize("text", [
    "Food menu break fast",
    "WHAT ABOUT SR HOSTEL MENU",
    "Tiffin menu in sru",
    "will u recommend me to join sru",
    "my name is ali",
    "is there any sru app",
    "more than 90 marks",
    "let me see the fees",
    "parents visiting time and gate pass rules",
])
def test_english_questions_are_never_an_indian_language(text):
    det = ldetect.detect(text)
    assert det.language in (None, "en"), (text, det)


@pytest.mark.parametrize("text", ["hai", "hai sir", "ap inter 92%", "ap board 95 marks"])
def test_greeting_and_ap_board_are_not_hindi(text):
    assert _confident(text) is None, text


def test_menu_in_a_hindi_sentence_is_not_punjabi():
    det = ldetect.detect("mess menu kya hai")
    assert det.language != "pa"


def test_real_punjabi_still_reads_as_punjabi():
    assert ldetect.detect("menu kitte milda").language == "pa"


def test_short_telugu_verb_chep_is_a_telugu_request():
    req = lrequests.parse("Telugu lo chep")
    assert req and req.language == "te"


# ---- the language selected in the menu holds for the whole chat (owner's rule, 13 Dec 2026) -----------------------
from app.sru_agent.lingo import instruct  # noqa: E402
from app.sru_agent.lingo.resolve import resolve  # noqa: E402


def _chat(profile: dict, messages: list[str]) -> list:
    """Run messages through resolve() the way language_turn.begin() saves its results."""
    state: dict = {}
    out = []
    for m in messages:
        res = resolve(m, profile, state)
        out.append(res)
        profile.update(res.profile_updates)
        state.update(res.state_updates)
    return out


_MIXED_CHAT = [
    "Hi",
    "What is the B.Tech CSE fee?",                     # English
    "Hostel fees entha?",                              # Roman Telugu
    "placement kaisa hai",                             # Roman Hindi
    "హాస్టల్ ఫీజు ఎంత?",                                # Telugu script
    "Can you tell me about the scholarship for 95% in inter?",
    "ok",
]


@pytest.mark.parametrize("flag", [True, False, None])
def test_telugu_native_selection_answers_every_message_in_telugu_script(flag):
    profile = {"preferred_language": "te", "preferred_script": "Telu", "auto_language_switch": flag}
    for res in _chat(profile, _MIXED_CHAT):
        assert (res.language, res.script) == ("te", "Telu"), (res.detection, res.source)
        line = instruct.instruction(res)
        assert "English letters (Roman script)" not in line


@pytest.mark.parametrize("flag", [True, False, None])
def test_telugu_roman_selection_answers_every_message_in_roman_telugu(flag):
    profile = {"preferred_language": "te", "preferred_script": "Latn", "auto_language_switch": flag}
    for res in _chat(profile, _MIXED_CHAT):
        assert (res.language, res.script) == ("te", "Latn"), (res.detection, res.source)


def test_hindi_and_english_selections_hold_too():
    for res in _chat({"preferred_language": "hi", "preferred_script": "Deva"}, _MIXED_CHAT):
        assert (res.language, res.script) == ("hi", "Deva")
    for res in _chat({"preferred_language": "en"}, _MIXED_CHAT):
        assert (res.language, res.script) == ("en", "Latn")


def test_only_a_typed_request_changes_the_selected_language():
    profile = {"preferred_language": "te", "preferred_script": "Telu"}
    a, b, c = _chat(profile, ["Hostel fees entha?", "Explain in English", "What about placements?"])
    assert (a.language, a.script) == ("te", "Telu")
    assert (b.language, b.source) == ("en", "explicit")
    assert (c.language, c.source) == ("en", "override")    # the typed request lasts for this conversation
    assert profile["preferred_language"] == "te"            # and never rewrites the menu selection


def test_auto_detect_still_follows_each_message():
    a, b = _chat({}, ["Hostel fees entha?", "placement kaisa hai"])
    assert a.language == "te" and b.language == "hi"


@pytest.mark.parametrize("message", [
    "Udayam 6 gantalaki hostel lo hot water vastunda?", "ratri 10 gantalaki gate close avutunda", "hostel ki late ga vellocha",
    "sayantram varaku library untunda", "parents hostel ki ravacha"])
def test_everyday_telugu_about_times_is_telugu(message):
    """1 Jan 2027: the first one was read as English and got an English answer (docs/132)."""
    assert ldetect.detect(message).language == "te"


def test_a_time_in_english_stays_english():
    assert ldetect.detect("Is the hostel open at 6 in the morning?").language == "en"
