"""Mahesh's chat (30 Nov 2026): the programme picker, "M.Tech" and the fee chip after a programme switch.

1. Typing "M.Tech" was answered as "M.Tech Computer Science & Engineering": M.Tech has ten specialisations under one
   fee, so the name stays "M.Tech" until the student names one, and the model is given the official list to ask.
2. After "M.Tech", "Fee and scholarship for my marks" went back to B.Tech CSE (an older programme left by the
   eligibility check) and asked the board again, although TSBIE and 963/1000 were known: the switch had wiped them.
3. "Calculate my scholarship" listed MBA between B.Tech and BBA: it now asks UG or PG first, then lists only that
   level's programmes.
"""
from __future__ import annotations

import uuid

import pytest
from google.genai import types

from app.services import app_settings
from app.services.card_service import build_counsellor_level_card, build_counsellor_program_card
from app.sru_agent import agent, fee_intake, fees, memory

_UG_RECORD = {"board": "state_board", "board_key": "ts_state_board", "board_label": "Telangana Intermediate (TSBIE)",
              "academic_stage": "completed", "stage_label": "Completed Intermediate (Passed out)",
              "raw_marks": 963.0, "max_marks": 1000.0, "percent": 96.3, "stream": "MPC"}


# ------------------------------------------------------------------------------------------ M.Tech specialisations
def test_mtech_without_a_specialisation_is_just_mtech():
    assert fees.clean_program_name("mtech") == "M.Tech"
    assert fees.clean_program_name("mtech", user_text="M.Tech") == "M.Tech"
    assert "Computer Science" not in fees.clean_program_name("mtech", user_text="I want M.Tech")


@pytest.mark.parametrize("text,spec", [
    ("M.Tech VLSI", "VLSI"), ("mtech in vlsi", "VLSI"), ("M.Tech Data Science", "Data Science"),
    ("M.Tech AI and ML", "AIML"), ("master of technology thermal", "Thermal Engineering"),
    ("M.Tech power electronics", "Power Electronics"), ("M.Tech embedded systems", "Embedded Systems"),
])
def test_a_named_mtech_specialisation_is_kept(text, spec):
    assert fees.find_program(text) == "mtech"
    assert fees.clean_program_name("mtech", user_text=text) == f"M.Tech ({spec})"


def test_specialisations_come_from_the_fee_circular_name():
    specs = fees.specialisations("mtech")
    # fee card of 12 Dec 2026: grouped by branch, CSE (Data Science, AIML), ECE (...), EEE, ME, CE
    assert len(specs) == 9 and specs[0] == "Data Science" and "Power Electronics" in specs
    assert fees.unnamed_specialisations("mtech", "M.Tech") == specs
    assert fees.unnamed_specialisations("mtech", "M.Tech VLSI") == []
    assert fees.unnamed_specialisations("btech_cse", "B.Tech CSE") == []   # handled by the branch questions


# ------------------------------------------------------------------------------------------ UG / PG picker cards
def test_level_card_asks_ug_or_pg():
    card = build_counsellor_level_card()
    assert card["type"] == "counsellor_choice"
    assert [o["label"] for o in card["options"]] == ["Undergraduate (UG)", "Postgraduate (PG)"]


@pytest.mark.parametrize("level", ["ug", "pg"])
def test_programme_card_lists_only_that_level_and_every_click_resolves(level):
    card = build_counsellor_program_card(level=level)
    assert card["level"] == level and card["programs"]
    data = fees.load_data()["programs"]
    for prog in card["programs"]:
        key = fees.find_program(prog["name"])       # the click sends the name
        assert key == prog["key"], prog["name"]
        assert data[key]["level"] == level
        assert prog["annual_tuition"] == fees.inr(data[key]["tuition_per_year"])


# ------------------------------------------------------------------------------------------ the intake steps
def test_calculate_my_scholarship_asks_the_level_first():
    r = fee_intake.decide("Calculate my scholarship", {}, None)
    assert r["action"] == "ask" and r["state"]["waiting_for"] == "program"
    assert [c["type"] for c in r["cards"]] == ["counsellor_choice"]
    assert r["chips"] == ["Undergraduate (UG)", "Postgraduate (PG)"]
    assert "MBA" not in r["text"]


def test_pg_answer_lists_only_pg_programmes_then_asks_the_degree_percent():
    r = fee_intake.decide("Calculate my scholarship", {}, None)
    r2 = fee_intake.decide("Postgraduate (PG)", {}, r["state"])
    assert r2["state"]["level_choice"] == "pg"
    names = [p["short"] for p in r2["cards"][0]["programs"]]
    assert "MBA" in names and "M.Tech" in names and not any(n.startswith("B.") for n in names)
    assert all(not c.startswith("B") for c in r2["chips"])
    r3 = fee_intake.decide("M.Tech (all specialisations)", {}, r2["state"])
    assert r3["action"] == "ask" and r3["state"]["program"] == "mtech"
    assert r3["state"]["waiting_for"] == "degree_percent"
    assert "board" not in r3["text"].lower()


def test_ug_answer_lists_only_ug_programmes():
    r = fee_intake.decide("Calculate my scholarship", {}, None)
    r2 = fee_intake.decide("Undergraduate (UG)", {}, r["state"])
    shorts = [p["short"] for p in r2["cards"][0]["programs"]]
    assert "B.Tech CSE" in shorts and "BBA" in shorts
    assert "MBA" not in shorts and "MCA" not in shorts


def test_level_named_in_the_request_skips_the_level_question():
    r = fee_intake.decide("Calculate my scholarship for PG", {}, None)
    assert r["cards"][0]["type"] == "counsellor_program_selection" and r["cards"][0]["level"] == "pg"


def test_back_to_ug_reuses_the_known_board_and_marks():
    r = fee_intake.decide("Calculate my scholarship for B.Tech CSE", dict(_UG_RECORD),
                          {"counsellor_mode": True, "program": "mba", "waiting_for": "degree_percent"})
    assert r["state"]["program"] == "btech_cse"
    assert "board" not in r["text"].lower() and r["state"].get("waiting_for") != "board"
    assert r["state"].get("board_key") == "ts_state_board"


def test_ug_to_pg_still_never_uses_12th_marks():
    r = fee_intake.decide("Calculate my scholarship for MBA", dict(_UG_RECORD), {"counsellor_mode": True,
                                                                                  "program": "btech_cse"})
    assert r["action"] == "ask" and r["state"]["waiting_for"] == "degree_percent"


# ------------------------------------------------------------------------------------------ the whole chat
def _text_resp(text: str) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(role="model", parts=[types.Part.from_text(text=text)]))])


class _Recorder:
    def __init__(self, text: str):
        self.text, self.prompts = text, []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        self.prompts.append((config.system_instruction or "") + "\n" + "\n".join(
            p.text for c in contents for p in (getattr(c, "parts", None) or []) if getattr(p, "text", None)))
        return _text_resp(self.text)


@pytest.fixture
def evaluate_first_mode():
    app_settings.set_for_tests(fee_questions="evaluate_first")
    yield
    app_settings.set_for_tests(fee_questions="fee_card")


@pytest.mark.asyncio
async def test_mahesh_mtech_then_fee_chip_uses_mtech_and_never_asks_the_board(evaluate_first_mode):
    sid, conv = f"mahesh-{uuid.uuid4().hex[:8]}", f"conv-mahesh-{uuid.uuid4().hex[:8]}"
    client = _Recorder("M.Tech is offered in several specialisations. Which one interests you?")

    async def turn(text, source):
        return [ev async for ev in agent.run_agent(text, sid, conv, client=client, source=source)][-1]

    for text in ("Check my eligibility", "B.Tech CSE", "Telangana Intermediate (TSBIE)",
                 "Completed Intermediate (Passed out)", "963 out of 1000", "MPC (Maths, Physics, Chemistry)"):
        await turn(text, "button")
    prof = await memory.get_profile(sid)
    assert prof.get("board_key") == "ts_state_board" and prof.get("percent") == 96.3

    await turn("M.Tech", "typed")
    seen = "\n".join(client.prompts)
    assert "M.Tech specialisations" in seen and "Power Electronics" in seen and "do not assume one" in seen
    st = await memory.get_conversation_state(sid, conv)
    assert st.get("active_program") == "mtech"
    assert (st.get("dialogue") or {}).get("program") in (None, "mtech")

    done = await turn("Fee and scholarship for my marks", "button")
    answer = done["answer"]
    assert "B.Tech CSE" not in answer and "which board" not in answer.lower()
    assert "M.Tech" in answer and "degree" in answer.lower()
    assert "counsellor_board_selection" not in {c.get("type") for c in done.get("cards") or []}
    prof = await memory.get_profile(sid)
    assert prof.get("board_key") == "ts_state_board" and prof.get("percent") == 96.3
