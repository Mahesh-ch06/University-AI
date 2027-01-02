"""Dec 2026: details are entered in forms, never asked for in text, and never asked again once known.

From the 11 Dec chat export (synthetic students here): the contact gate asked "please share your full name and
10-digit mobile number" in text on every turn; the model asked "Share your board name and percentage or rank";
and after "560/1000, MPC" the scholarship steps still asked the board and whether Intermediate was completed."""
import pytest

from app.sru_agent import details_forms, fee_intake
from app.sru_agent.agent import run_agent


def _types(cards):
    return [c.get("type") for c in cards]


# ---------------------------------------------------------------- the model's text asks get their form ----
@pytest.mark.parametrize("reply, expected", [
    ("Sure! Please share your full name and 10-digit mobile number.", ["contact_details_form"]),
    ("May I have your mobile number so the team can call you?", ["contact_details_form"]),
    ("Share your board name and percentage or rank so I can check the scholarship.", ["counsellor_board_selection"]),
    ("Could you tell me your EAPCET rank or intermediate percentage?", []),      # no stray marks card (docs/137)
    ("What marks did you score in Intermediate?", []),
    ("You need a CGPA of at least 3.50 to move to the second year.", []),
])
def test_a_reply_that_asks_for_details_gets_the_form(reply, expected):
    assert _types(details_forms.forms_for_reply(reply, [], {})) == expected


def test_nothing_is_added_for_details_already_known():
    known = {"name": "Asha Verma", "phone": "9000000001", "board_key": "cbse", "board": "cbse", "percent": 88.0}
    for reply in ("Please share your full name and mobile number.", "Which board did you study under?",
                  "What percentage did you score?"):
        assert details_forms.forms_for_reply(reply, [], known) == []


def test_ordinary_answers_get_no_form():
    for reply in ("B.Tech CSE has 4 specialisations.", "The hostel has Wi-Fi and a gym.",
                  "Your scholarship is 25% on tuition.", "Call the Admissions Office on the number above."):
        assert details_forms.forms_for_reply(reply, [], {}) == []


def test_one_academic_form_at_a_time_and_no_duplicate():
    cards = details_forms.forms_for_reply("Which board did you study, and what percentage did you get?", [], {})
    assert _types(cards) == ["counsellor_board_selection"]          # the marks follow the board
    existing = [{"type": "counsellor_marks_input"}]
    assert details_forms.forms_for_reply("What marks did you score?", existing, {}) == existing


def test_the_contact_card_names_only_what_is_missing():
    assert details_forms.contact_form_card({"name": "Asha Verma"})["missing"] == ["phone"]
    assert details_forms.contact_form_card({"phone": "9000000001"})["missing"] == ["name"]
    assert details_forms.contact_form_card({})["missing"] == ["name", "phone"]


def test_gate_text_points_to_the_form_never_asks_to_type():
    for prof, bad in (({}, 0), ({"name": "Asha Verma"}, 0), ({"phone": "9000000001"}, 0), ({}, 7)):
        text = details_forms.contact_gate_text(prof, bad_digits=bad)
        assert "form below" in text
        assert "send" not in text.lower() and "may i have" not in text.lower()


# ---------------------------------------------------------------- the contact gate shows the form ------------
@pytest.mark.asyncio
async def test_contact_gate_replies_with_the_contact_form_card():
    events = [e async for e in run_agent("What are the B.Tech fees?", "s-form-gate", require_contact_details=True)]
    done = events[-1]
    assert done["type"] == "done"
    assert "enter your name and 10-digit mobile number" in done["answer"] and "send" not in done["answer"].lower()
    assert "contact_details_form" in _types(done.get("cards") or [])


# ---------------------------------------------------------------- marks answer the board and status ----------
@pytest.mark.parametrize("raw, total, stage", [(560, 1000, "completed"), (430, 470, "2nd_year")])
def test_marks_out_of_1000_or_470_settle_board_and_status(raw, total, stage):
    got = fee_intake.infer_from_marks({"raw_marks": raw, "max_marks": total, "percent": round(raw / total * 100, 2)})
    assert got["board_key"] == "ts_state_board" and got["academic_stage"] == stage


def test_a_percentage_alone_settles_the_status_but_not_the_board():
    got = fee_intake.infer_from_marks({"percent": 85.0})
    assert "board_key" not in got and got["academic_stage"] == "completed"


def test_what_the_student_said_is_never_overwritten():
    got = fee_intake.infer_from_marks({"raw_marks": 430, "max_marks": 470, "percent": 91.49, "board": "state_board",
                                       "board_key": "ap_state_board", "academic_stage": "1st_year"})
    assert got == {}


def test_chat_11_scholarship_after_560_of_1000_mpc_asks_nothing_again():
    profile = {"raw_marks": 560.0, "max_marks": 1000.0, "percent": 56.0, "stream": "MPC"}
    res = fee_intake.decide("I want the scholarship for B.Tech CSE", profile=profile, intake={})
    assert res["action"] == "calculate"
    assert not {"counsellor_board_selection", "counsellor_stage_selection"} & set(_types(res.get("cards") or []))
