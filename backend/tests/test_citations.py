"""Finding 8 (Dec 2026 audit): incorrect or missing citations.

A passage was cited whenever it shared three words with the answer: a passage saying the library CLOSES on Sunday
evenings was cited for an answer saying it OPENS; a different amount or date kept the citation; a Telugu answer lost
every citation. Now passage ids travel with the answer (also in Telugu) and a passage is cited only when it supports
the sentence; with no support the answer says it could not be verified. Synthetic passages and a fake model.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from google.genai import types

from app.sru_agent import agent, citations, memory, response_builder

LIB_TITLE = "Synthetic Library Rules"
LIB = ("The central library is open from 8 AM to 9 PM on weekdays. "
       "On Sunday evenings the library closes at 6 PM.")
FEE_TITLE = "Synthetic Hostel Notice"
FEE = "The hostel fee for a Non-AC 4-sharing room is ₹1,15,000 per year. Hostel applications close on 30 June 2027."
LIB_ID = citations.passage_id(LIB_TITLE, LIB)
FEE_ID = citations.passage_id(FEE_TITLE, FEE)
PASSAGES = (f"[{LIB_TITLE} | source: synthetic-handbook | id: {LIB_ID}]\n{LIB}\n\n"
            f"[{FEE_TITLE} | source: synthetic-handbook | id: {FEE_ID}]\n{FEE}")


@pytest.mark.parametrize("claim,ok", [
    ("The library opens on Sunday evenings.", False),                       # negation / opposite
    ("The library does not close on Sunday evenings.", False),
    ("The library is open until 9 PM on Sunday evenings.", False),          # weekday time put on Sunday
    ("On Sundays the library closes at 7 PM.", False),                      # wrong time
    ("The library closes at 6 PM on Sunday evenings.", True),
    ("The library is open from 8 AM to 9 PM on weekdays.", True),
    ("లైబ్రరీ ఆదివారం సాయంత్రం 6 గంటలకు మూసివేయబడుతుంది.", True),             # faithful Telugu
    ("లైబ్రరీ ఆదివారం సాయంత్రం తెరిచి ఉంటుంది.", False),                      # Telugu: "it is open"
])
def test_library_support(claim, ok):
    assert citations.supports(claim, LIB)[0] is ok


@pytest.mark.parametrize("claim,ok", [
    ("The Non-AC 4-sharing hostel fee is ₹1,15,000 per year.", True),
    ("The Non-AC 4-sharing hostel fee is ₹1,25,000 per year.", False),       # amount
    ("Hostel applications close on 30 July 2027.", False),                  # date
    ("Hostel applications close on 30 June 2027.", True),
])
def test_amount_and_date_support(claim, ok):
    assert citations.supports(claim, FEE)[0] is ok


def _sel(answer):
    return response_builder.answer_citations(answer, [], PASSAGES)


def test_contradicted_claim_is_not_cited_even_when_the_model_names_the_passage():
    sel = _sel(f"Yes, the library opens on Sunday evenings [{LIB_ID}].")
    assert sel["sources"] == [] and sel["rejected"] and sel["had_passages"]
    assert "[P" not in sel["answer"]


def test_supported_claims_keep_their_own_sources():
    sel = _sel(f"The library closes at 6 PM on Sunday evenings [{LIB_ID}]. "
               f"A Non-AC 4-sharing room is ₹1,15,000 per year [{FEE_ID}].")
    assert [s["title"] for s in sel["sources"]] == [LIB_TITLE, FEE_TITLE]


def test_a_faithful_telugu_answer_keeps_the_citation():
    sel = _sel(f"లైబ్రరీ ఆదివారం సాయంత్రం 6 గంటలకు మూసివేయబడుతుంది [{LIB_ID}].")
    assert [s["title"] for s in sel["sources"]] == [LIB_TITLE]
    assert sel["answer"].endswith("మూసివేయబడుతుంది.") or "[P" not in sel["answer"]


def test_an_answer_without_ids_is_still_checked():
    assert _sel("The library opens on Sunday evenings.")["sources"] == []
    assert [s["title"] for s in _sel("On Sunday evenings the library closes at 6 PM.")["sources"]] == [LIB_TITLE]


def test_ids_are_never_shown_while_streaming():
    text = f"The library closes at 6 PM on Sunday evenings [{LIB_ID}"
    cut = citations.safe_stream_cut(text, len(text))
    assert "[" not in text[:cut]
    assert citations.strip_markers(f"Open [{LIB_ID}] daily [{LIB_ID}, {FEE_ID}].") == "Open daily."


@pytest.mark.parametrize("raw,shown", [
    # seen by students in the 11 Dec 2026 chat export
    ("Annual tuition is ₹3,40,000 [fee_policy_2027_28.json].", "Annual tuition is ₹3,40,000."),
    ("4-sharing, Non-AC | ₹1,15,000 | ₹5,000 [Pa4253] |", "4-sharing, Non-AC | ₹1,15,000 | ₹5,000 |"),
    ("All rooms include 4 daily meals [Pa4253, Pa835d].", "All rooms include 4 daily meals."),
    ("The department is led by the Dean [find_faculty] and the HoD [find_faculty].",
     "The department is led by the Dean and the HoD."),
    ("Please share your marks [need_marks].", "Please share your marks."),
    ("45% is below the 55% minimum [check_eligibility].", "45% is below the 55% minimum."),
    ("Ranked #6 [fact.rankings.the_2027_research, 12_strengths_faculty_and_visits_nov2026.md].", "Ranked #6."),
])
def test_source_tags_and_tool_names_are_never_shown(raw, shown):
    assert citations.strip_markers(raw) == shown


def test_full_fact_source_title_is_hidden_while_streaming_and_retains_attribution():
    intro = "SRU lo 39 clubs unnayi "
    marker = "[fact.campus.life | verified | source: sru.edu.in Clubs & Organisations, Events and Campus Life pages (Nov 2026)]"
    for end in range(1, len(marker)):
        assert citations.safe_stream_cut(intro + marker, len(intro) + end) == len(intro)
    answer = intro + marker + "."
    assert citations.strip_markers(answer) == "SRU lo 39 clubs unnayi."
    assert citations.claims(answer) == [("SRU lo 39 clubs unnayi.", ["fact.campus.life"])]


@pytest.mark.parametrize("text", [
    "[Apply Online](https://apply.sru.edu.in) or [apply_online](https://apply.sru.edu.in)",
    "Visit [sru.edu.in] today",
    "> [!NOTE]\n> Fees are per year.",
    "See the [Admissions page] and [Profile] for [ Resistor ] details, page [P12].",
])
def test_links_and_ordinary_brackets_stay(text):
    assert citations.strip_markers(text) == text


def test_a_mistyped_id_still_names_its_passage_and_a_tool_name_falls_back_to_matching():
    typo = "Pa" + LIB_ID[1:]                         # "P3f1c" written as "Pa3f1c"
    sel = _sel(f"The library closes at 6 PM on Sunday evenings [{typo}].")
    assert [s["title"] for s in sel["sources"]] == [LIB_TITLE] and "[" not in sel["answer"]
    sel = _sel("On Sunday evenings the library closes at 6 PM [find_faculty].")
    assert [s["title"] for s in sel["sources"]] == [LIB_TITLE] and sel["answer"].endswith("6 PM.")


# ---- through the agent: generation -> final answer -> done event --------------------------------------------------
class FakeModel:
    def __init__(self, reply):
        self.reply = reply
        self.aio = self
        self.models = self
        self.prompts = []

    async def generate_content(self, model, contents, config):
        self.prompts.append(str(config.system_instruction))
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text=self.reply)]))])


def _run(monkeypatch, reply, message="Can I sit and study there on a Sunday evening?", given=PASSAGES):
    fake = FakeModel(reply)
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: fake)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEY", "")

    async def passages(_query):
        return given
    monkeypatch.setattr(agent, "_hybrid_handbook_context", passages)

    async def go():
        sid = f"cite-{asyncio.get_running_loop().time():.0f}-{id(fake)}"
        await memory.update_profile(sid, name="Asha Verma", phone="9876543210", welcome_actions_shown=True)
        return [ev async for ev in agent.run_agent(message, sid, None)], fake
    return asyncio.run(go())


def test_agent_does_not_cite_a_passage_that_contradicts_the_answer(monkeypatch):
    events, fake = _run(monkeypatch, f"Yes, the library opens on Sunday evenings [{LIB_ID}].")
    done = events[-1]
    assert done["type"] == "done", done
    assert any(LIB_ID in p for p in fake.prompts)                       # the model was given the passage id
    assert done["sources"] == []
    assert citations.INSUFFICIENT_NOTE not in done["answer"]
    assert "opens on Sunday" not in done["answer"]
    assert "SR University hasn’t confirmed the library hours" in done["answer"] and "library desk" in done["answer"]
    shown = "".join(e.get("delta", "") for e in events if e["type"] == "token")
    assert "[P" not in done["answer"] and "[P" not in shown


def test_agent_cites_the_supporting_passage_in_english_and_telugu(monkeypatch):
    for reply in (f"The library closes at 6 PM on Sunday evenings [{LIB_ID}].",
                  f"లైబ్రరీ ఆదివారం సాయంత్రం 6 గంటలకు మూసివేయబడుతుంది [{LIB_ID}]."):
        events, _ = _run(monkeypatch, reply)
        done = events[-1]
        assert done["type"] == "done", done
        assert [s["title"] for s in done["sources"]] == [LIB_TITLE], (reply, done["sources"])
        assert citations.INSUFFICIENT_NOTE not in done["answer"] and "[P" not in done["answer"]


# ---- streaming cut: no catastrophic backtracking (Dec 2026) ------------------------------------------------------
# A cited handbook file name such as "[12_strengths_faculty_and_visits_nov2026.md]" made the old pattern try every way
# to split the name: ~3 s at 25 characters, days at 42, with the event loop (and every student) frozen meanwhile.
LONG_REFS = ["12_strengths_faculty_and_visits_nov2026.md", "a" * 150 + ".md", "fact." + "x_" * 60 + "y"]


def test_a_long_cited_file_name_never_freezes_the_stream():
    """Run in a child process with a time limit, so a regression fails here instead of hanging the test run."""
    import subprocess
    import sys
    code = ("from app.sru_agent import citations as c\n"
            f"for name in {LONG_REFS!r}:\n"
            "    text = f'Placements are strong [{name}] and more text follows here.'\n"
            "    for k in range(len(text) + 1):\n"
            "        c.safe_stream_cut(text, k)\n"
            "print('ok')\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30,
                          cwd=str(Path(__file__).resolve().parents[1]))
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stderr[-2000:]


@pytest.mark.parametrize("live,held_from", [
    ("Placements are strong [12_strengths_faculty_and_vis", "Placements are strong "),
    ("Open daily [Pa3f1, P", "Open daily "),
    ("Open daily [source: Pa3", "Open daily "),
    ("Ranked [fact.rankings.the_2027", "Ranked "),
    ("Open daily [Pa3f1;", "Open daily "),
])
def test_an_unfinished_marker_is_held_back(live, held_from):
    assert citations.safe_stream_cut(live, len(live)) == len(held_from)


@pytest.mark.parametrize("live", [
    "Placements are strong [08_fees.md] and more",      # long names: only in the child-process test above
    "See the [Admissions page] for dates",          # a space without a separator: not a marker
    "Totals [Pa3f1] are shown",
    "No bracket at all",
])
def test_closed_markers_and_ordinary_brackets_are_not_held(live):
    assert citations.safe_stream_cut(live, len(live)) == len(live)


def test_shortened_fact_ids_and_worded_source_tags_are_never_shown():
    # 12 Dec 2026 (real-model check): "[Pdce6, P63e6, f.campus.life]" and "[eligibility check result]" reached the text
    assert citations.strip_markers("Hostels on a **170+ acre** campus [Pdce6, P63e6, f.campus.life].") == \
        "Hostels on a **170+ acre** campus."
    assert citations.strip_markers("He meets the **55%** minimum [eligibility check result]. Next") == \
        "He meets the **55%** minimum. Next"
    assert citations.strip_markers("Rules apply [verified facts].") == "Rules apply."
    assert citations.strip_markers("He is eligible [eligibility check].") == "He is eligible."
    # a markdown link and a note are not tags
    assert citations.strip_markers("See [official data](https://sru.edu.in).") == "See [official data](https://sru.edu.in)."
    assert citations.strip_markers("> [!NOTE] Bring the proof.") == "> [!NOTE] Bring the proof."


def test_the_students_own_numbers_and_a_range_over_table_rows_are_supported():
    # 12 Dec 2026 (real-model check): shorter answers lost the supported sentences that used to hide these
    rule = "B.Tech CSE eligibility: a minimum of 55% aggregate in 10+2 with Mathematics, Physics and Chemistry."
    claim = "With 85% in Intermediate MPC, your son meets the 55% minimum for B.Tech CSE eligibility."
    assert citations.supports(claim, rule)[0] is False                 # 85% is not in the source...
    assert citations.supports(claim, rule, citations._numbers("my son got 85% in inter MPC"))[0]   # ...he said it
    rows = ("Hostel fee per year by room type:\n| 4-sharing, Non-AC | ₹1,15,000 |\n| 3-sharing, Non-AC | ₹1,25,000 |\n"
            "| 4-sharing, AC | ₹1,25,000 |\n| 3-sharing, AC | ₹1,35,000 |")
    assert citations.supports("Hostel fees range from ₹1,15,000 to ₹1,35,000 per year by room type.", rows)[0]
    # a figure the source does not have is still caught, in a window too
    ok, why = citations.supports("Hostel fees range from ₹1,15,000 to ₹1,95,000 per year by room type.", rows)
    assert not ok and why == "amount/date/time not in the source"
    sel = citations.select(claim + " [P1a2b]", [{"passage_id": "P1a2b", "document_id": "handbook:elig", "text": rule}],
                           said="my son got 85% in inter MPC")
    assert sel["sources"] and not sel["contradicted"]


# ---- 13 Dec 2026 (live check): hostel fees from the fee card got "I couldn't verify this" ------------------------
HOSTEL_CLAIM = ("Hostel accommodation fees range from **₹1,20,000** to **₹1,60,000** per year depending on room type "
                "(AC or Non-AC, and sharing capacity), alongside a ₹5,000 registration fee and applicable electricity "
                "deposits.")
TWO_TABLES = ("## Hostel accommodation (optional, per year)\n\n| Room type | Fee per year |\n|---|---:|\n"
              "| Non-AC, 4-sharing | ₹1,20,000 |\n| Non-AC, 3-sharing | ₹1,30,000 |\n| AC, 4-sharing | ₹1,35,000 |\n"
              "| AC, 3-sharing | ₹1,45,000 |\n| AC, 2-sharing | ₹1,60,000 |\n\n| One-time hostel charge | Amount |\n"
              "|---|---:|\n| Hostel registration fee | ₹5,000 |\n| Electricity deposit (hostel), Non-AC room | ₹5,000 |\n"
              "| Electricity deposit (hostel), AC room | ₹10,000 |")
HOSTEL_LIFE_TITLE = "Synthetic Hostel Life"
HOSTEL_LIFE = ("Hostel accommodation fees per year depend on the room type (AC or Non-AC, sharing), with a one-time "
               "registration fee and electricity deposits.")
HOSTEL_LIFE_ID = citations.passage_id(HOSTEL_LIFE_TITLE, HOSTEL_LIFE)
HOSTEL_PASSAGES = f"[{HOSTEL_LIFE_TITLE} | source: synthetic-handbook | id: {HOSTEL_LIFE_ID}]\n{HOSTEL_LIFE}"


def test_a_claim_over_two_short_neighbouring_tables_is_supported():
    assert citations.supports(HOSTEL_CLAIM, TWO_TABLES)[0]
    te = "హాస్టల్ ఫీజు సంవత్సరానికి ₹1,20,000 నుండి ₹1,60,000 వరకు, అలాగే ₹5,000 రిజిస్ట్రేషన్ ఫీజు."
    assert citations.supports(te, TWO_TABLES)[0]
    assert "|---|---:|" not in citations._passage_sentences(TWO_TABLES)      # a table rule is not a line
    ok, why = citations.supports(HOSTEL_CLAIM.replace("1,60,000", "1,90,000"), TWO_TABLES)
    assert not ok and why == "amount/date/time not in the source"


def test_the_fee_card_backs_up_a_sentence_tagged_with_the_wrong_passage():
    from app.services.card_service import HOSTEL_FEE_CARD

    def sel(text, cards):
        return response_builder.answer_citations(f"{text} [{HOSTEL_LIFE_ID}]", [], HOSTEL_PASSAGES, cards=cards)

    alone = sel(HOSTEL_CLAIM, None)                                   # the named passage has no amounts
    assert alone["contradicted"] and not alone["sources"]
    with_card = sel(HOSTEL_CLAIM, [HOSTEL_FEE_CARD])                  # the card the code built has them
    assert not with_card["contradicted"]
    assert [s["title"] for s in with_card["sources"]] == ["SR University Fee Card 2027-28"]
    wrong = sel(HOSTEL_CLAIM.replace("1,60,000", "1,90,000"), [HOSTEL_FEE_CARD])
    assert wrong["contradicted"] and not wrong["sources"]             # a wrong amount is still caught
    other = sel(HOSTEL_CLAIM, [{"type": "campus_tour", "title": "Campus", "spots": [{"desc": "₹1,60,000"}]}])
    assert other["contradicted"]                                      # only fee cards are a source for amounts


def test_agent_adds_no_unverified_note_to_hostel_fees_from_the_fee_card(monkeypatch):
    events, _ = _run(monkeypatch, f"{HOSTEL_CLAIM} [{HOSTEL_LIFE_ID}]", message="What is the hostel fee per year?",
                     given=HOSTEL_PASSAGES)
    done = events[-1]
    assert done["type"] == "done", done
    assert any(c.get("type") == "fee_breakdown" for c in done["cards"]), done["cards"]
    assert "₹1,20,000" in done["answer"]
    assert citations.INSUFFICIENT_NOTE not in done["answer"], done["answer"]
    assert "[P" not in done["answer"]

def test_mixed_answer_withholds_only_the_unsupported_claim(monkeypatch):
    events, _ = _run(monkeypatch, f"The library closes at 6 PM on Sunday evenings [{LIB_ID}]. "
                                  f"The library opens on Sunday evenings [{LIB_ID}].")
    done = events[-1]
    assert "closes at 6 PM" in done["answer"] and "opens on Sunday" not in done["answer"]
    assert done["sources"] and "833 100 3030" not in done["answer"]


def test_old_warning_does_not_reappear_with_a_supported_answer(monkeypatch):
    events, _ = _run(monkeypatch, f"The library closes at 6 PM on Sunday evenings [{LIB_ID}].\n\n"
                                  + citations.INSUFFICIENT_NOTE)
    assert events[-1]["answer"] == "The library closes at 6 PM on Sunday evenings."
    assert events[-1]["sources"]


def test_current_prompt_headers_survive_as_citations_only():
    from app.sru_agent import fact_service

    facts = fact_service.get_all_facts()
    assert any(f.verification_status == "university_reported" for f in facts)
    for fact in facts:
        header = fact_service.format_facts_for_prompt([fact]).split("] ", 1)[0][2:] + "]"
        answer = "Reported by SRU " + header + "."
        assert citations.claims(answer) == [("Reported by SRU.", [fact.fact_id.lower()])]
        assert citations.strip_markers(answer) == "Reported by SRU."
        for i in range(1, len(header)):
            assert citations.safe_stream_cut(header, i) == 0
        assert citations.strip_markers(header + "(https://sru.edu.in/)").startswith(header)


def test_reported_header_supports_a_claim_without_exposing_the_internal_label():
    from app.sru_agent import fact_service, placements

    block = fact_service.format_facts_for_prompt([fact_service.get_fact(placements.PACKAGES)])
    header = block.split("] ", 1)[0][2:] + "]"
    result = response_builder.answer_citations("SRU reports 1,300+ job offers " + header + ".", [], block)
    assert result["answer"] == "SRU reports 1,300+ job offers."
    assert result["supported"] == 1 and result["sources"]


@pytest.mark.parametrize("tag", ["[HST-003]", "[Pdce6, HST-003]", "[HST-003; LAB-012]", "[source: HST-003]"])
def test_a_record_number_is_never_shown(tag):
    """23 Dec 2026, live check: "Girls Hostel Warden, Ms. ... [Pdce6, HST-003]" reached the page."""
    assert citations.strip_markers(f"The warden lives in the block {tag}.") == "The warden lives in the block."
    assert citations.strip_markers("Read rule [IV-2] and [note 3].") == "Read rule [IV-2] and [note 3]."


def test_a_fact_tag_with_any_words_in_it_is_never_shown():
    shown = citations.strip_markers("1,300+ job offers [fact.placements.packages_and_averages | as stated by SRU]. See [the page](https://sru.edu.in).")
    assert shown == "1,300+ job offers. See [the page](https://sru.edu.in)."


def test_a_reply_in_another_language_gets_no_english_note():
    cite = {"supported_claims": ["CSE placements bagunnayi."], "contradicted": [("Average ₹12 LPA", "P1", "x")]}
    from app.sru_agent import guidance
    assert guidance.conflict_reply("CSE placements ela untayi?", cite, "", english=False) == "CSE placements bagunnayi."
    assert guidance.conflict_reply("CSE placements?", cite, "") != "CSE placements bagunnayi."
