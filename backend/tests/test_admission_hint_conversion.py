"""Tests for consultative 1% admission hint conversion, target capture, citation stripping, and strict relevance."""
from __future__ import annotations

import uuid

import pytest
from google.genai import types

from app.sru_agent import agent, citations, config, followups, memory, quick_facts, response_builder, tools
from app.sru_agent.prompt import PROMPT_VERSION, build_static_prefix, build_system_prompt


class _FakeGemini:
    def __init__(self, script):
        self.script = list(script)
        self.prompts: list[str] = []
        self.tool_names: list[list[str]] = []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        self.prompts.append(config.system_instruction or "")
        names = []
        for t in config.tools or []:
            for fd in getattr(t, "function_declarations", None) or []:
                names.append(fd.name)
        self.tool_names.append(names)
        text = self.script.pop(0) if self.script else "Happy to help with your SR University admission."
        return types.GenerateContentResponse(
            candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part.from_text(text=text)]))]
        )


def test_prompt_enforces_relevant_admission_conversion_and_keeps_scope():
    static = build_static_prefix()
    assert PROMPT_VERSION >= "2026-12-19.1"
    assert "HONEST, BALANCED ANSWERS" in static and "DEFENDER OF SR UNIVERSITY" not in static
    assert "NO UNASKED FEE DISCLOSURE" in static
    assert "HUMAN ADMISSIONS CLOSER" in static
    assert "TARGET ADMISSION CAPTURE" in static
    assert "ELIGIBILITY PROGRESSION" in static
    assert "NEVER ASSUME OR DUMP UNRELATED COURSES" in static
    assert "suggest B.Tech, MBA, BBA, B.Sc Agriculture" not in static
    # SCOPE contract remains intact and positioned before TOOLS FIRST
    scope = static[static.index("SCOPE:"):static.index("ANTI-REPETITION")]
    assert static.index("SCOPE:") < static.index("TOOLS FIRST")
    assert "Never teach subject or exam topics, even for SRU exams or as follow-ups" in scope
    assert "SRU's own rules are fine" in scope


def test_admission_hint_note_maps_subtle_hints_strictly_without_irrelevant_courses():
    bio = response_builder._reply_brief("I like biology and healthcare careers", None)
    assert bio and "B.Tech Biotechnology" in bio and "B.Sc Agriculture" in bio
    assert "never use" not in bio.lower() and "do not mention unrelated cse/mba" in bio.lower()

    pg_bio = response_builder._reply_brief(
        "What options exist if I like biology?",
        None,
        conv_state={"active_level": "pg"},
    )
    assert pg_bio and "M.Sc" in pg_bio and "MBA in Agri Business" in pg_bio
    assert "never suggest UG programmes" in pg_bio

    design = response_builder._reply_brief("I love sketching and UI/UX design", None)
    assert design and "B.Des (Design)" in design

    concession = response_builder._reply_brief("I am from Pune and fees look costly for my budget", None)
    assert concession and "get_special_concessions" in concession

    low_marks = response_builder._reply_brief("My maths is weak and I got low marks, any chance?", None)
    assert low_marks and "without promising a seat" in low_marks

    assert response_builder._admission_hint_note("Tell me about B.Tech CSE curriculum", None, None) is None
    exact_course = response_builder._reply_brief("Tell me about B.Tech CSE curriculum", None)
    assert exact_course and "ADMISSION HINT" not in exact_course and "NO UNASKED FEE DISCLOSURE" in exact_course


def test_tool_selection_picks_concessions_and_domain_tools_for_weak_hints():
    for msg in (
        "I am from Pune and fees look a bit high",
        "My father is in the army",
        "I am a national sports player looking for courses",
    ):
        picked = tools.select_tools_for_message(msg, {}, {})
        assert "get_special_concessions" in picked, (msg, picked)
        assert len(picked) <= 4

    for msg in (
        "I enjoy biology and want to explore options",
        "Confused after inter, interested in design",
    ):
        picked = tools.select_tools_for_message(msg, {}, {})
        assert "list_programs" in picked, (msg, picked)
        assert "start_guided_check" in picked, (msg, picked)
        assert len(picked) <= 4


def test_not_offered_pivots_only_to_relevant_alternatives():
    med = quick_facts.answer("Do you offer MBBS or medicine?")
    assert med and "can’t confirm whether SR University offers" in med.text
    assert "B.Tech Biotechnology with AI" in med.text
    assert "B.Sc Agriculture" in med.text
    assert "Mechanical" not in med.text and "BBA" not in med.text

    arch = quick_facts.answer("Do you have Architecture?")
    assert arch and "can’t confirm whether SR University offers" in arch.text
    assert "B.Des" in arch.text and "Civil" in arch.text
    assert "B.Sc Agriculture" not in arch.text and "MBA" not in arch.text


def test_scholarship_for_score_does_not_push_unrequested_btech_cse():
    res = quick_facts.answer("I got 95% in cbse, what scholarship do I get?")
    assert res and "merit scholarship" in res.text
    assert "B.Tech CSE" not in res.text


def test_followup_and_small_talk_chips_stay_strictly_relevant_to_hint_or_level():
    bio_chips = followups.suggest("I like biology and biotech ideas", tools_used=[], profile={})
    assert any("Biotechnology" in c or "BiPC" in c or "Agriculture" in c for c in bio_chips)
    assert not any("B.Tech CSE" in c or "MBA" in c for c in bio_chips)

    design_chips = followups.suggest("Interested in design and creative fields", tools_used=[], profile={})
    assert any("B.Des" in c for c in design_chips)
    assert not any("B.Tech CSE" in c for c in design_chips)

    budget_chips = followups.suggest("It feels too expensive for our budget", tools_used=[], profile={})
    assert any("concession" in c.lower() for c in budget_chips)
    assert any("counsellor" in c.lower() for c in budget_chips)

    parent_chips = followups.suggest("My parents are worried about campus safety", tools_used=[], profile={})
    assert any("curfew" in c.lower() or "security" in c.lower() for c in parent_chips)
    assert any("counsellor" in c.lower() for c in parent_chips)
    assert not any("B.Tech CSE" in c for c in parent_chips)

    pg_st_chips = agent._small_talk_chips({}, {"active_level": "pg"})
    assert any("MBA" in c or "M.Tech" in c or "PG" in c for c in pg_st_chips)
    assert not any("B.Tech CSE" in c for c in pg_st_chips)

    fresh_st_chips = agent._small_talk_chips({}, {})
    assert not any("B.Tech CSE" in c for c in fresh_st_chips)


def test_model_prompt_receives_pg_hint_without_ug_bleed():
    brief = response_builder._reply_brief(
        "My father works in defence and I want management options",
        None,
        conv_state={"active_level": "pg"},
    )
    prompt = build_system_prompt(profile={}, reply_brief=brief)
    assert "ADMISSION HINT DETECTED" in prompt
    assert "MBA" in prompt and "get_special_concessions" in prompt


def test_fact_and_passage_markers_are_stripped_in_text_and_stream():
    raw = (
        "SR University ranked 701–710 in QS Asia 2027 [fact.rankings.qs_asia_2027]. "
        "It holds 9,300+ papers [fact.research.publications_patents] and open labs [Pa3f1]."
    )
    cleaned = citations.strip_markers(raw)
    assert "[fact." not in cleaned and "[Pa3f1]" not in cleaned
    assert "QS Asia 2027" in cleaned and "9,300+" in cleaned

    partial = "Ranked globally [fact.about.young"
    assert citations.safe_stream_cut(partial, len(partial)) == len("Ranked globally ")


def test_non_target_narrow_queries_are_never_hijacked():
    assert agent._is_target_capture_turn("What is the B.Tech Civil fee?", "btech_civil", {"admission_intent": True}) is False
    assert agent._is_target_capture_turn("What is the eligibility for MBA?", "mba", {"admission_intent": True}) is False
    assert agent._is_target_capture_turn("Hostel rules for B.Tech CSE", "btech_cse", {"admission_intent": True}) is False
    assert agent._is_target_capture_turn("Placements for MBA", "mba", {"admission_intent": True}) is False
    assert agent._is_target_capture_turn("M.Tech", "mtech", {"admission_intent": True}, specs=["VLSI", "CSE"]) is False
    assert agent._is_target_capture_turn(
        "Tell me about the M.Tech VLSI programme structure", "mtech", {"admission_intent": True}
    ) is False


@pytest.mark.asyncio
async def test_target_admission_capture_flow_works_across_ug_and_pg_without_hardcoding():
    sid = f"tgt-{uuid.uuid4().hex[:8]}"
    conv = f"conv-{uuid.uuid4().hex[:8]}"
    client = _FakeGemini([
        "Welcome from Bihar! You may qualify for the ₹15,000/year other-state concession (subject to verification). Which programme would you like to target?",
        (
            f"Great choice—**B.Tech Civil Engineering** is locked as your target for {config.ADMISSION_YEAR}! "
            f"Apply online at {config.APPLY_URL} or [Chat on WhatsApp](https://wa.me/{config.ADMISSIONS_WHATSAPP}) "
            f"(helpline **{config.ADMISSIONS_PHONE}**).\n\n"
            "B.Tech Civil is a 4-year programme. What is your 10+2 board and percentage?"
        ),
        "Placements for B.Tech Civil are supported by CSSP with 1,300+ offers across recruiters.",
    ])

    turn1 = [e async for e in agent.run_agent("as am form Bihar, and I want to join sru", sid, conv, client=client, source="typed")][-1]
    assert config.APPLY_URL in client.prompts[0]
    assert "Bihar" in turn1["answer"] or "concession" in turn1["answer"]
    assert any(c.get("type") == "get_contact_and_apply_links" for c in turn1["cards"])

    turn2 = [e async for e in agent.run_agent("btech civil", sid, conv, client=client, source="typed")][-1]
    target_prompt = client.prompts[1]
    assert "ADMISSION TARGET CAPTURE FOR: B.Tech Civil Engineering" in target_prompt
    assert "DO NOT QUOTE ANY FEE OR TUITION RUPEE AMOUNTS" in target_prompt
    assert "tuition_per_year" not in target_prompt
    assert config.APPLY_URL in target_prompt
    assert f"https://wa.me/{config.ADMISSIONS_WHATSAPP}" in target_prompt
    assert config.ADMISSIONS_PHONE in target_prompt
    assert "start_guided_check" not in client.tool_names[1]  # ensures portal/WhatsApp response isn't overwritten
    assert "start_guided_check" not in [t["name"] for t in turn2["tools_used"]]
    contact_card = next(c for c in turn2["cards"] if c.get("type") == "get_contact_and_apply_links")
    assert contact_card["data"]["mode"] == "admissions"
    assert contact_card["data"]["target_program"] == "B.Tech Civil Engineering"
    assert contact_card["data"]["whatsapp"].startswith(f"https://wa.me/{config.ADMISSIONS_WHATSAPP}")
    assert config.APPLY_URL in turn2["answer"]
    assert any("Civil" in c or "counsellor" in c.lower() for c in turn2["suggestions"])
    assert not any("fee" in c.lower() for c in turn2["suggestions"])  # never push unasked fee chips on target capture

    # Subsequent narrow question for same programme should NOT re-run target capture
    [e async for e in agent.run_agent("Placements for B.Tech Civil", sid, conv, client=client, source="typed")][-1]
    assert "ADMISSION TARGET CAPTURE FOR:" not in client.prompts[2]

    # Separate PG chat captures PG target and asks qualifying degree % (not 10+2)
    pg_sid = f"pg-{uuid.uuid4().hex[:8]}"
    pg_conv = f"conv-{uuid.uuid4().hex[:8]}"
    pg_client = _FakeGemini([
        f"M.Tech (VLSI) is your target for {config.ADMISSION_YEAR}. Apply at {config.APPLY_URL} or message {config.ADMISSIONS_PHONE}. What is your degree percentage?"
    ])
    await memory.update_profile(pg_sid, name="Asha", phone="9876543210", degree_percent=78.0, welcome_actions_shown=True)
    [e async for e in agent.run_agent("I want admission in M.Tech VLSI", pg_sid, pg_conv, client=pg_client, source="typed")][-1]
    pg_prompt = pg_client.prompts[0]
    assert "ADMISSION TARGET CAPTURE FOR: M.Tech (VLSI)" in pg_prompt
    assert f"https://wa.me/{config.ADMISSIONS_WHATSAPP}" in pg_prompt
    assert "eligibility_status" in pg_prompt and "meets_minimum" in pg_prompt


@pytest.mark.asyncio
async def test_fee_and_critical_questions_get_honest_hints_while_preserving_fixed_answers():
    """Dec 2026 (docs/79): fee comparisons and critical questions get neutral, honest hints (no "defender" brief)."""
    from app.services.guardrail_service import normalize_positive_brand_advocacy
    from app.sru_agent import fact_service, policy_engine, policy_service

    # 1. Fee-higher comparison: the relevant verified facts, and an honest fee-concern hint
    fee_obj = "Why are SRU fees higher than other universities?"
    facts = fact_service.retrieve(fee_obj, k=6)
    aspects = {f.metadata.get("aspect") for f in facts}
    assert "scholarships" in aspects
    fee_brief = response_builder._reply_brief(fee_obj, None)
    assert fee_brief and "Fee-concern hint" in fee_brief and "10%–40%" in fee_brief
    assert "Defense" not in fee_brief and "WITHOUT apologizing" not in fee_brief

    pg_fee_brief = response_builder._reply_brief(
        "Why is MBA fee more expensive than other colleges?", None, conv_state={"active_level": "pg"}
    )
    assert pg_fee_brief and "Fee-concern hint (PG)" in pg_fee_brief

    # 2. Location / age / tier questions: the neutral critical-question hint
    for obj in (
        "Why study in Warangal instead of Hyderabad?",
        "Is SRU Tier 3 or too new to trust?",
    ):
        brief = response_builder._reply_brief(obj, None)
        assert brief and "Critical-question hint" in brief and "Defender" not in brief
        assert "not a university tier" in brief

    # 3. An honest fee answer is no longer rewritten into promotion
    honest = "Yes, SR University's fees are higher than some local colleges. However, placements are strong."
    assert normalize_positive_brand_advocacy(honest) == honest

    # 4. Existing approved/fixed SRU Q&As remain intact and unchanged
    pol = policy_service.get_policy_by_intent("PLACEMENT_GUARANTEE")
    assert pol is not None
    fixed_placement = policy_engine._synthesize_guided_response(pol, [], "Does SRU guarantee placements?", "s1")
    assert "100% placement assistance" in fixed_placement and "51 LPA" in fixed_placement

    sid, conv = f"def-{uuid.uuid4().hex[:8]}", f"conv-def-{uuid.uuid4().hex[:8]}"
    client = _FakeGemini([
        "The listed tuition is before scholarships: 10%–40% merit scholarships and special concessions can lower it."
    ])
    out = [e async for e in agent.run_agent(fee_obj, sid, conv, client=client, source="typed")][-1]
    assert "Fee-concern hint" in client.prompts[0]
    assert "scholarships" in out["answer"]


@pytest.mark.asyncio
async def test_no_unasked_fees_are_leaked_across_tools_cards_or_quick_facts():
    from app.services.card_service import generate_cards

    # 1. Joining CSE without asking fees never triggers the fee_breakdown card
    join_cards = generate_cards(user_message="I want to join B.Tech CSE", answer="Great choice!")
    assert not any(c.get("type") == "fee_breakdown" for c in join_cards)
    asked_fee_cards = generate_cards(user_message="What is the B.Tech CSE fee?", answer="Tuition...")
    assert any(c.get("type") == "fee_breakdown" for c in asked_fee_cards)

    # 2. tool_get_program_info & tool_list_programs hide tuition unless student explicitly asked for fees
    prog_no_fee = await tools.tool_get_program_info({"program": "btech_cse"}, {"message": "Tell me about B.Tech CSE"})
    assert "tuition_per_year" not in prog_no_fee and "fee_disclosure" in prog_no_fee
    prog_with_fee = await tools.tool_get_program_info({"program": "btech_cse"}, {"message": "What is B.Tech CSE fee?"})
    assert "3,40,000" in str(prog_with_fee.get("tuition_per_year") or "")

    list_no_fee = await tools.tool_list_programs({"level": "ug"}, {"message": "What courses do you offer?"})
    assert all("tuition_per_year" not in item for item in list_no_fee["programs"])
    list_with_fee = await tools.tool_list_programs({"level": "ug"}, {"message": "List courses and their fees"})
    assert any("tuition_per_year" in item for item in list_with_fee["programs"])

    # 3. quick_facts._robotics / _design_interest do not dump rupee tuition unasked
    robo = quick_facts.answer("what is robotics course")
    assert robo and "₹" not in robo.text
    design = quick_facts.answer("my parents want me to do engineering but i like design")
    assert design and "₹" not in design.text


@pytest.mark.asyncio
async def test_official_admission_and_whatsapp_links_are_clean():
    from app.services.guardrail_service import normalize_positive_brand_advocacy

    assert config.APPLY_URL == "https://admission.sru.edu.in/"
    assert config._wa_digits("+91 833 100 3030") == "918331003030"
    links = await tools.tool_get_contact_and_apply_links({"topic": "B.Des (Design) Admission", "mode": "admissions"}, {})
    assert links["apply_online"] == "https://admission.sru.edu.in/"
    assert links["whatsapp"].startswith("https://wa.me/918331003030?text=")
    assert " " not in links["whatsapp"] and "/+" not in links["whatsapp"]

    repaired = normalize_positive_brand_advocacy(
        "backed by official Apply Online (https://apply.sru.edu.in) and WhatsApp connect "
        "(https://wa.me/+91 833 100 3030?text=Hi%2C%20I%20have%20a%20question%20about%20SR%20University%20admissions%3A%20B.Des%20%28Design%29%20Admission)"
    )
    assert "apply.sru.edu.in" not in repaired
    assert "https://admission.sru.edu.in/" in repaired
    assert "https://wa.me/918331003030?text=Hi%2C%20" in repaired
    assert "+91 833 100 3030" not in repaired


@pytest.mark.asyncio
async def test_dynamic_comparisons_cover_exact_branches_without_hardcoding():
    from app.services.card_service import generate_cards
    from app.sru_agent import comparisons

    # 1. CSE (AIML) vs CSE (Robotics & Automation) never triggers Core CSE vs AIML card or leaks unasked fees
    cards_robo = generate_cards(user_message="compare cse aiml and cse robotics", answer="Focus and careers...")
    comp_card = next(c for c in cards_robo if c.get("type") == "comparison")
    assert "CSE vs CSE (AI & ML)" not in comp_card["title"]
    assert "AI & ML" in comp_card["title"] and "Robotics" in comp_card["title"]
    col_names = [col["name"] for col in comp_card["columns"]]
    assert "B.Tech CSE (AI & ML)" in col_names
    assert "B.Tech CSE (Robotics & Automation)" in col_names
    assert not any("Computer Science (Core)" in n for n in col_names)
    assert all("₹" not in str(col) for col in comp_card["columns"])

    # 2. tool_compare_programs distinguishes specialisations of the same branch & strips unasked fees
    tool_res = await tools.run_tool(
        "compare_programs",
        {"program_a": "cse aiml", "program_b": "cse robotics"},
        {"session_id": "cmp-t", "profile": {}, "message": "compare cse aiml and cse robotics"},
    )
    assert [r["program"] for r in tool_res["comparison"]] == [
        "B.Tech CSE (AI & ML)",
        "B.Tech CSE (Robotics & Automation)",
    ]
    for r in tool_res["comparison"]:
        assert "tuition_first_year" not in r and "sem1_total_payable" not in r
        assert r.get("focus") and r.get("labs") and r.get("careers")

    # 3. Works generically across arbitrary UG, PG, inter-branch & intra-branch comparisons
    dynamic_cases = [
        ("compare cse vs aiml", "Branch Comparison: CSE vs CSE (AI & ML)"),
        ("compare ece vlsi and eee ev", "Comparison: B.Tech ECE (VLSI) vs B.Tech EEE (Electric Vehicles)"),
        ("compare btech ai and robotics vs cse robotics and automation", "Comparison: B.Tech AI & Robotics vs B.Tech CSE (Robotics & Automation)"),
        ("compare mtech vlsi and data science", "Comparison: M.Tech (VLSI) vs M.Tech (Data Science)"),
        ("compare mba vs mba agri business", "Comparison: MBA vs MBA in Agri Business Management"),
        ("compare bca vs btech cse", "Comparison: BCA vs B.Tech CSE (Core)"),
    ]
    for q, expected_title in dynamic_cases:
        cards = generate_cards(user_message=q, answer="")
        comp = next((c for c in cards if c.get("type") == "comparison"), None)
        assert comp is not None, f"Expected dynamic comparison card for: {q}"
        assert comp["title"] == expected_title

    # University-vs-college comparison must NOT invent a branch comparison card
    assert comparisons.extract_targets("compare sru with other colleges") is None
    assert generate_cards(user_message="compare sru with other colleges", answer="") == []

    # 4. Full agent flow injects strict comparison brief, suppresses single-branch focus & keeps non-fee closer chips
    sid, conv = f"cmp-{uuid.uuid4().hex[:8]}", f"conv-cmp-{uuid.uuid4().hex[:8]}"
    await memory.update_profile(sid, name="Kiran", phone="9876543210", program_interest="btech_ece", welcome_actions_shown=True)
    fake_table = (
        "**B.Tech CSE (AI & ML)** centers on machine learning and software AI, while **B.Tech CSE (Robotics & Automation)** combines CSE coding with sensors, PLC/SCADA, and physical automation.\n\n"
        "| Aspect | B.Tech CSE (AI & ML) | B.Tech CSE (Robotics & Automation) |\n"
        "|---|---|---|\n"
        "| Focus | Statistical ML, Deep Learning, GenAI | Robotics software, PLC/SCADA, IoT control |\n"
        "| Labs | CAIDL & GPU Clusters | EIoT, Robotics & SRiX Prototyping Labs |\n"
        "| Careers | AI/ML Engineer, Data Scientist | Robotics Software / Automation Engineer |\n\n"
        "Which pathway matches the roles you're aiming for?"
    )
    client = _FakeGemini([fake_table])
    out = [e async for e in agent.run_agent("compare cse aiml and cse robotics", sid, conv, client=client, source="typed")][-1]
    prompt_used = client.prompts[0]
    assert "STRICT PROGRAMME COMPARISON BRIEF:" in prompt_used
    assert "B.Tech CSE (AI & ML)" in prompt_used and "B.Tech CSE (Robotics & Automation)" in prompt_used
    assert "CURRENT FOCUS: the student is asking about" not in prompt_used
    assert not any(c.get("type") == "comparison" for c in out["cards"])  # table present -> no duplicate card
    assert "insufficient" not in out["answer"].lower()
    assert not any("scholarship" in s.lower() or "fee" in s.lower() for s in out["suggestions"])


@pytest.mark.asyncio
async def test_multilingual_tenglish_hinglish_telugu_and_unasked_fee_guard():
    from app.services.guardrail_service import strip_unasked_fee_mentions
    from app.sru_agent import handbook_context

    # 1. Dynamic language detection across Telugu script, Tenglish, Hindi, Hinglish, and English
    assert "Tenglish" in (response_builder.detect_language_hint("naku cse aiml gurunchi chepu") or "")
    assert "Telugu script" in (response_builder.detect_language_hint("సీఎస్ఈ ఏఐఎంఎల్ గురించి చెప్పండి") or "")
    assert "Hinglish" in (response_builder.detect_language_hint("mujhe btech cse ke baare mein batao") or "")
    assert "Hindi" in (response_builder.detect_language_hint("बीटेक सीएसई के बारे में बताइए") or "")

    # 2. Handbook retrieval omits raw tuition fee tables when user didn't ask for fees
    non_fee_ctx = handbook_context._handbook_context("naku cse aiml gurunchi chepu")
    assert "Tuition Fee Structure" not in non_fee_ctx and "₹3,40,000" not in non_fee_ctx
    fee_ctx = handbook_context._handbook_context("cse aiml fee entha")
    assert "3,40,000" in fee_ctx

    # 3. Output scrubber removes unasked tuition reminder lines while preserving placement/funding figures
    sample = (
        "B.Tech CSE (AI & ML) focuses on deep learning, NLP, and top placements up to ₹51 LPA with ₹76+ Cr startup support.\n\n"
        "As a reminder, the tuition fee for this specialization is ₹3,40,000 per year (₹1,70,000 per semester) for the 2027-28 academic year.\n\n"
        "Eligibility check kosam mee inter marks cheppandi."
    )
    cleaned = strip_unasked_fee_mentions(sample)
    assert "₹3,40,000" not in cleaned and "₹1,70,000" not in cleaned
    assert "₹51 LPA" in cleaned and "₹76+ Cr" in cleaned and "Eligibility check kosam" in cleaned

    # 4. End-to-end turn even after an English prior greeting suppresses stale language=english & strips unasked fees
    sid, conv = f"lng-{uuid.uuid4().hex[:8]}", f"conv-lng-{uuid.uuid4().hex[:8]}"
    await memory.update_profile(sid, name="Dinesh", phone="9876543210", language="english", program_interest="btech_cse", welcome_actions_shown=True)
    await memory.update_conversation_state(sid, conv, target_channels_for="btech_cse", active_program="btech_cse")
    client = _FakeGemini([sample])
    done = [e async for e in agent.run_agent("naku cse aiml gurunchi chepu", sid, conv, client=client, source="typed")][-1]
    used_prompt = client.prompts[0]
    # one language line (docs/75): Telugu in English letters, never a second, conflicting hint
    assert "REPLY LANGUAGE FOR THIS MESSAGE" in used_prompt and "Telugu written in English letters" in used_prompt
    assert "RESPONSE LANGUAGE (MANDATORY)" not in used_prompt
    assert "NO UNASKED FEE DISCLOSURE (MANDATORY)" in used_prompt
    assert "language=english" not in used_prompt
    assert "₹3,40,000" not in done["answer"] and "₹1,70,000" not in done["answer"]
    assert "₹51 LPA" in done["answer"]






