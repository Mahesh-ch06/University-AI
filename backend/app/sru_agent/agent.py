"""The agent loop: the model decides, calls tools, reads results, then answers.

    student message
        -> quick checks the code can settle by itself (today's date, "don't call me",
           a callback / visit request that already has name + number)
        -> model (sees instructions + student profile + tools)
        -> wants a tool?  yes: run it, give the result back, ask again (max N rounds)
                          no : that text is the final answer
        -> honesty checks (never "saved" or "cancelled" unless a tool really did it)

Yields small event dicts so the API can stream progress to the browser:
    {"type": "start"} {"type": "tool", ...} {"type": "token", "delta": "..."} {"type": "done", ...}

Under load the agent (1) spreads students across every configured Gemini key, (2) moves to the
next key when one is rate limited, (3) waits and retries when Google is busy, (4) lets only
AGENT_MAX_CONCURRENCY model calls run at once, and (5) still answers fee questions from the fee
file if the model cannot be reached at all.
"""
import asyncio
import json
import contextvars
import dataclasses
import logging
import re
import time
import weakref
from datetime import date, datetime

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    types = None

from . import admission_answers, applicants, card_budget, affordability, ai_guard, config, details_forms, dialogue, eligibility, journey, faculty, fee_flow, fee_intake, fee_parts, fees, followups, hostel, intents, knowledge, memory, responses, tools
from app.config import GEMINI_FALLBACK_MODELS as _FALLBACK_MODELS
from app.services import card_service, video_service
from .lingo import registry as lingo_registry, localize as lingo_localize, normalize as lingo_normalize, quality as lingo_quality
from . import university_overview
from . import answer_repair, companion, dining, phd, places, placement_answers, study_guidance, conversation, focused_answers, guidance, merit, rankings, social_suggestions, counsellor_updates, unfinished, why_sru
from . import estimates, fee_access, interaction, next_question, open_question, reviewed, standing, wording
from . import campus_life, citations, conduct, fee_statements, typed_figures, programme_catalogue, education_loans, language, names, language_turn, compound, library, fact_service, fee_coordinator, fee_journey, fee_plan, llm_loop, observability, policy_engine, policy_models, policy_service, postprocess, semantic_router, structured_flows, suggestion_policy, tool_runner, understanding
from .llm_loop import (
    GeminiAgentProvider,
    ModelUnavailable,
    _GeminiRuntime,
    _apply_rounds_telemetry,
    _can_stream,
    _error_kind,
    _extract_usage_metadata,
    _gate,
    _gates,
    _generate,
    _generate_stream,
    _handle_call_error,
    _record_round_usage,
    _remaining_budget,
    _runtime,
    _with_thinking,
)
from .tool_runner import (
    run_action as _run_action,
    tool_declarations as _tool_declarations,
    tool_events as _tool_events,
)
from .postprocess import (
    CARD_TOOLS,
    FEE_TOOLS as _FEE_TOOLS,
    HAS_MD_TABLE as _HAS_MD_TABLE,
    INFO_CARDS as _INFO_CARDS,
    VIDEO_CARDS as _VIDEO_CARDS,
    vary as _vary,
    with_topic_videos as _with_topic_videos,
)
from .prompt import build_dynamic_suffix, build_static_prefix, build_system_prompt

log = logging.getLogger("sru_agent")
_TURN_STARTED: contextvars.ContextVar[float | None] = contextvars.ContextVar("_TURN_STARTED", default=None)
_TURN_TELEMETRY_RECORDED: contextvars.ContextVar[bool] = contextvars.ContextVar("_TURN_TELEMETRY_RECORDED", default=False)


def _should_persist_telemetry_db() -> bool:
    """Batch telemetry into agent_turn_logger when router._on_turn_complete is wired; else persist directly."""
    try:
        from . import router as agent_router
        return agent_router._on_turn_complete is None
    except Exception:
        return True


FALLBACK_OPTIONS = [
    f"I'm having trouble right now. Please call the Admissions Office at {config.ADMISSIONS_PHONE} or try again in a moment.",
    f"I'm experiencing a temporary connection issue. Please try again in a moment, or reach Admissions directly at {config.ADMISSIONS_PHONE}.",
    f"I couldn't reach the service just now. Please try again in a moment, or call the Admissions Office at {config.ADMISSIONS_PHONE}.",
]
FALLBACK = FALLBACK_OPTIONS[0]


def get_fallback_text(seed_str: str = "") -> str:
    if not seed_str:
        return FALLBACK
    import hashlib
    h = int(hashlib.md5(seed_str.encode()).hexdigest(), 16)
    return FALLBACK_OPTIONS[h % len(FALLBACK_OPTIONS)]
# Results of these tools are sent to the browser so it can draw a card.
CARD_TOOLS = {"calculate_fee", "check_eligibility", "request_counsellor_callback",
              "request_campus_visit_callback", "get_contact_and_apply_links", "get_university_videos",
              "find_faculty"}
# When one of these ran, the answer is about this student's own numbers, so the generic
# "B.Tech CSE fee" table from card_service must not be shown underneath it.
_FEE_TOOLS = {"calculate_fee", "compare_programs", "get_program_info", "get_special_concessions"}
# Campus visits: SRU Buddy never books or confirms one (admissions brief, Nov 2026). It points to the
# admissions team (sru.edu.in/visit-us) and can pass the student's number on as a callback request.
def _visit_guide(date_text: str | None = None) -> str:
    asked = f" for {date_text}" if date_text else ""
    return (f"Campus visits{asked} are arranged by the SR University admissions team. I can't book or confirm a "
            f"visit myself, but they will help you plan it:\n"
            f"- Call or WhatsApp: {config.CAMPUS_VISIT_PHONE}\n"
            f"- Campus: {config.CAMPUS_ADDRESS}\n\n"
            "Please confirm the day and time with them before you travel. "
            "If you’d prefer a callback, choose **Ask counsellor to call me**.")


_CAMPUS_TOUR_CHOICE_CHIPS = ["🎥 Virtual Tour (Videos & Info)", "🏛️ In-Person Campus Visit"]
_CAMPUS_TOUR_CHOICE_TEXT = (
    "We offer two ways to explore our 170-acre campus:\n\n"
    "1. 🎥 **Virtual Tour** – Watch official video walkthroughs and explore our smart classrooms, central library, "
    "AI & robotics centers, and student life online.\n"
    "2. 🏛️ **In-Person Visit** – Visit our Warangal campus in person, meet faculty, and take a guided tour "
    "arranged by our admissions team.\n\n"
    "Which one would you prefer?"
)

_VIRTUAL_TOUR_CHIPS = ["🏛️ In-Person Campus Visit", "Hostel details", "Why choose SRU?"]
_VIRTUAL_TOUR_TEXT = (
    "Here is the virtual walkthrough of our 170-acre Warangal campus!\n\n"
    "• 🏛️ **Academic & Research**: Smart IoT classrooms, digital central library, and 11 specialized research centers.\n"
    "• 🚀 **SRiX Innovation Exchange**: On-campus incubator with 14+ maker spaces supporting 171+ student startups.\n"
    "• 🏠 **Campus Life**: Modern sports arenas, secure hostels, and a 4,000-seat dining hall.\n\n"
    f"Explore the videos below! For an in-person guided tour, call Admissions at {config.CAMPUS_VISIT_PHONE}."
)

_VISIT_CHIPS = ["Ask counsellor to call me", "How to reach the campus", "🎥 Virtual Tour (Videos & Info)"]
_VISIT_DETAIL = re.compile(r"\b(?:parents?|timings?|hours?|allowed|dress|bring|documents?|reach|directions?|route|"
                           r"bus|train|far|distance|weekends?|sundays?|holidays?|accompan\w*|stay|guest|lunch|"
                           r"free|cost|charge)\b", re.IGNORECASE)


# ------------------------------------------------------------ model access ----
def get_client():
    """Shared SDK client for scripts and older call sites."""
    return _runtime.client()


_DEFAULT_GET_CLIENT = get_client


_DECLARATIONS = {}


def _tool_declarations(tool_names: list[str] | None = None):
    names = tool_names if tool_names is not None else list(tools.TOOLS.keys())
    # Validate the static schema once. Rebuild the allowed list each turn so a
    # read-only pass never inherits a tool from the previous request.
    decls = []
    for name in names:
        if name not in tools.TOOLS:
            continue
        schema = tools.TOOLS[name][2]
        saved = _DECLARATIONS.get(name)
        if saved is None or saved[0] is not schema:
            saved = (schema, types.FunctionDeclaration(name=name, **schema))
            _DECLARATIONS[name] = saved
        decls.append(saved[1])
    return types.Tool(function_declarations=decls) if decls else None


from .response_builder import (  # noqa: E402, F401
    _CHIP_STOP,
    _OPEN_INVITE,
    _answer_sources,
    answer_citations,
    _asks_question,
    _chip_words,
    _chips_for,
    _chunks,
    _done,
    _is_personal_eligibility,
    _reply_brief,
    build_target_capture_brief,
)


async def _counsellor_connect(message, session_id, conversation_id, profile, ctx):
    """'Talk to a counsellor': save the callback first, then ring the admin panel for a short wait (office hours)."""
    from app.services import live_connect

    phone = tools.clean_phone(profile.get("phone") or "")
    name = str(profile.get("name") or "").strip()
    if not phone or len(name) < 2:
        await memory.update_conversation_state(session_id, conversation_id, pending_action="callback", pending_turns=0)
        async for ev in _say("To connect you with a counsellor, please fill in your full name and 10-digit mobile "
                             "number in the form below.", message, session_id, conversation_id, resume=False,
                             cards=[details_forms.contact_form_card(profile, reason="callback")]):
            yield ev
        return
    masked = "******" + phone[-4:]
    existing = await live_connect.current_for(session_id, conversation_id)
    if existing and existing["status"] in ("waiting", "accepted"):
        text = ("You're already in the queue; a counsellor is being reached." if existing["status"] == "waiting"
                else f"A counsellor is already calling you on {masked}.")
        async for ev in _say(text, message, session_id, conversation_id,
                             cards=[{"type": "counsellor_connect", "data": existing}], resume=False):
            yield ev
        return
    if not tools.lead_confirmed(ctx, "connect", phone):
        await tools.ask_lead_confirmation(ctx, "connect", name, phone)
        async for ev in _say(_confirm_text("connect", name, phone[-4:]), message, session_id, conversation_id,
                             suggestions=CONFIRM_CHIPS, resume=False):
            yield ev
        return
    ctx["lead_confirmed"] = True  # confirmed for "connect": the callback saved below is that same request
    result = await tools.run_tool("request_counsellor_callback", {
        "name": name, "phone": phone, "consent": True,
        "preferred_time": "as soon as possible (asked to talk to a counsellor)"}, ctx)
    result.pop("_error", None)
    if result.get("status") != "saved":
        async for ev in _say(f"I couldn't reach the admissions team right now. Please call them on "
                             f"{config.ADMISSIONS_PHONE}.", message, session_id, conversation_id, resume=False):
            yield ev
        return
    used = [{"name": "request_counsellor_callback", "status": "saved", "is_action": True}]
    first = _first_name(name)
    first = (first[:1].upper() + first[1:]) if first and not tools.is_placeholder_name(first) else ""
    who = f", {first}" if first else ""
    if existing and existing["status"] == "busy" and result.get("already_saved"):
        async for ev in _say(f"Your callback request is already with our admissions team{who}. Our admissions "
                             f"counsellor will call you back on {masked}.",
                             message, session_id, conversation_id, used=used, resume=False):
            yield ev
        return
    if not live_connect.rings_now():
        when = (f"{live_connect.next_opening()} or soon after" if not live_connect.in_office_hours()
                else "as soon as possible")
        text = (f"Your callback request has been successfully submitted{who}. Our counsellors are available "
                f"{live_connect.hours_text()} (India time), and our admissions counsellor will call you back on "
                f"{masked} {when}.")
        async for ev in _say(text, message, session_id, conversation_id, used=used, resume=False):
            yield ev
        return
    from . import case_summary
    req = await live_connect.create(session_id, conversation_id, name, phone,
                                    (ctx.get("profile") or {}).get("last_lead_id"),
                                    case_summary.build(profile, ctx.get("conv_state"), ctx.get("history")))
    async for ev in _say("Connecting you to a counsellor…", message, session_id, conversation_id, used=used,
                         cards=[{"type": "counsellor_connect", "data": req}], resume=False):
        yield ev


from .flow_helpers import (  # noqa: E402, F401
    _ASKS_MARKS,
    _INFO_CARDS,
    _MARKS_CARD_TYPES,
    _VIDEO_CARDS,
    _offer_fee_chart,
    _open_step,
    _other_program_named,
    _vary,
    _with_marks_form,
    _with_topic_videos,
)


_ASKS_BRANCH = re.compile(r"\bWhich (?:B\.Tech branch|(?:\*\*)?(?:undergraduate|postgraduate)?(?:\*\*)? ?programme)\b[^?\n]{0,60}\?", re.I)


async def _with_resume_chip(session_id, conversation_id, chips, text: str = "") -> list:
    """A side question answered while a fee evaluation is unfinished: offer to continue it (one tap)."""
    try:
        conv_state_now = await memory.get_conversation_state(session_id, conversation_id)
    except Exception:
        conv_state_now = {}
    state = conv_state_now.get(fee_journey.KEY)
    active_level = conv_state_now.get("active_level")
    chip = fee_journey.resume_chip(state, active_level=active_level)
    is_step = bool(re.search(r"(?:^|\n|\. )\s*Step\s+\d+\s+of\s+\d|^\s*(?:To work out your exact fee|Before I give you)",
                             text or ""))
    if not chip and not is_step and (_SIDE_TURN.get() or text):
        try:   # a side question while the scholarship / fee steps (fee_intake) wait for an answer
            intake = conv_state_now.get("fee_intake") or {}
            intake_prog = intake.get("program")
            level_ok = not (active_level and intake_prog and fees.program_level(intake_prog) != active_level)
            if level_ok and intake.get("waiting_for") not in (None, "done"):
                chip = fee_journey.RESUME
        except Exception:
            pass
    chips = list(chips or [])
    if chip == fee_journey.RESUME and _ASKS_BRANCH.search(text or ""):
        return chips                     # this IS the open question of that check
    if not chip or chip in chips or chips == ["Yes", "No"]:
        return chips
    return (chips[:3] + [chip]) if len(chips) >= 4 else chips + [chip]


async def _send_intake(flow, message, session_id, conversation_id, conv_state, ctx, set_state, *, resumed=False):
    if flow["outcome"] == "say":
        if resumed:       # "Okay, back to my estimate.": the open step, once
            course = fees.short_name(conv_state["active_program"]) if conv_state.get("active_program") else ""
            flow["text"] = f"Back to your {f'**{course}** ' if course else ''}estimate.\n\n{flow['text']}"
        async for ev in _say(flow["text"], message, session_id, conversation_id, cards=flow.get("cards") or [],
                             suggestions=flow.get("suggestions", []), eligible=flow.get("eligible"),
                             exact_chips=flow.get("exact_chips", False), profile=flow["profile"],
                             resume=False, auto_videos=False):
            yield ev
        return
    for ev in _tool_events("calculate_fee", flow["fee_result"], show_card=False):
        yield ev
    async for ev in _counsellor_result(flow["fee_result"], flow["c_det"], flow["c_text"], flow["chips"],
                                       message, session_id, conversation_id, conv_state, ctx, set_state):
        yield ev


async def _counsellor_result(fee_result, details, c_text, chips, message, session_id, conversation_id,
                             conv_state, ctx, set_state):
    """The step-by-step scholarship flow has its result.

    Eligible (or eligible pending confirmation): the fee evaluation agent takes over. It confirms the
    qualification and introduces the special concessions BEFORE any fee card (fee_journey.after_scholarship);
    inside a running evaluation it simply moves to the next open step. Below the minimum marks: the existing
    explanation with the fee card, unchanged."""
    from . import eligibility
    verdict = counsellor_verdict(fee_result, details)
    used = [{"name": "calculate_fee", "status": "ok", "is_action": False}]
    blocked = verdict.get("status") == eligibility.BELOW or verdict.get("stream_ok") is False
    if blocked:
        async for ev in _say(c_text, message, session_id, conversation_id, used=used,
                             cards=[{"type": "calculate_fee", "data": fee_result}],
                             suggestions=chips, exact_chips=True, eligible=verdict.get("eligible")):
            yield ev
        return
    profile_now = ctx.get("profile") or {}
    target_prog = fee_result.get("program_key") or details.get("program")
    if ctx.get("applicant", "self") == "self" and not ctx.get("preview") and not _returning(profile_now):
        c_text = companion.address(c_text, companion.first_name(profile_now, ctx.get("history") or []))
    fj = fee_journey.after_scholarship(conv_state.get(fee_journey.KEY), profile_now, c_text,
                                       verdict.get("eligible"), seed=f"{session_id}{message}",
                                       specialization=details.get("specialization"),
                                       program=target_prog)
    if "fee_needs_phone" in ctx:
        fj["state"]["guided_summary"] = True
        if fj["state"].get("awaiting") == "concession":
            fj["chips"] = [c for c in fj.get("chips", []) if c != fee_journey.SHOW_FEE]
    fields = {fee_journey.KEY: fj["state"], "offer": None}
    if target_prog:
        fields[estimates.KEY] = estimates.remember(conv_state, target_prog, profile_now)
    if fj["state"].get("program"):
        fields["active_program"] = fj["state"]["program"]
        fields["active_level"] = fees.program_level(fj["state"]["program"])
        if profile_now.get("program_interest") != fj["state"]["program"]:
            ctx["profile"] = await memory.update_profile(session_id, program_interest=fj["state"]["program"])
    await set_state(**fields)
    async for ev in _say(fj["text"], message, session_id, conversation_id, used=used, cards=fj.get("cards") or [],
                         suggestions=fj.get("chips") or [], exact_chips=True, eligible=verdict.get("eligible"),
                         resume=False, auto_videos=False):
        yield ev


def _journey_controls(fj: dict, state: dict) -> tuple[list, list]:
    """Keep resumed steps and newly reached steps interactive in exactly the same way."""
    cards, chips = fj.get("cards") or [], fj.get("chips") or []
    step = state.get("awaiting")
    labels = {"proof": "Supporting documents", "hostel": "Accommodation", "transport": "Transportation"}
    if state.get("guided_summary") and step in labels and chips:
        cards = [*cards, {"type": "counsellor_choice", "step_label": labels[step], "title": labels[step],
                          "options": [{"key": str(i), "label": label} for i, label in enumerate(chips)]}]
        chips = []
    return cards, chips


async def _step_again(profile: dict, conv_state: dict, session_id: str, conversation_id) -> tuple[str, list, list] | None:
    """(question, cards, chips) of the admission step that is still waiting, or None."""
    pending = fee_coordinator.open_step(profile, conv_state)
    if not pending:
        return None
    if state := pending.get("fee_state") or {}:
        await memory.update_conversation_state(session_id, conversation_id, **{fee_journey.KEY: state})
    return pending["text"], *_journey_controls(pending, state)


def _held_topic(conv_state: dict) -> str | None:
    """What the open mobile form is for: "the B.Tech CSE fee details". None when no form is open."""
    held = conv_state.get("gate_pending")
    return details_forms.fee_topic(held, conv_state, article=wording.language()[0] == "en") if held else None


def _keep_form_open(done: dict, conv_state: dict, profile: dict) -> None:
    """The open mobile form stays on the page under this reply. It is saved with the reply, so a reload keeps it too."""
    if held := conv_state.get("gate_pending"):
        reason = "scholarship" if held == details_forms.VIEW_RESULT else "fee"
        done.update(keep_form=True, _open_form=details_forms.contact_form_card(profile, reason=reason))


def _known_details(profile: dict, conv_state: dict, which: str | None) -> str:
    """What the student already told us, in their words' order: "925/1000 (92.5%) and B.Tech CSE"."""
    intake = conv_state.get("fee_intake") or {}
    program = fees.find_program(str(conv_state.get("active_program") or intake.get("program") or profile.get("program_interest") or ""))
    kept = {**profile, **{k: v for k, v in intake.items() if v is not None}}
    rank = kept.get("eapcet_rank") and f"EAPCET rank {kept['eapcet_rank']}" or (
        kept.get("jee_percentile") and f"JEE Main percentile {kept['jee_percentile']:g}")
    known = {"score": estimates.marks(kept), "board": kept.get("board_label"), "stream": kept.get("stream"), "rank": rank,
             "course": fees.short_name(program) if program else None, "name": profile.get("name"),
             "phone": "your mobile number" if tools.clean_phone(profile.get("phone") or "") else None}
    if which:
        found = [known[which]]
    else:
        found = [known[k] for k in ("score", "board", "stream", "rank", "course")]
    found = [f if f.startswith("your ") else f"**{f}**" for f in found if f]
    return " and ".join([", ".join(found[:-1]), found[-1]] if len(found) > 1 else found)


def _concession_kinds() -> str:
    """The fee card's concession categories in plain groups, without an amount."""
    return "\n".join(f"- **{g['title']}:** {g['hint']}" for g in fee_plan.concession_groups())


_A_STORY = 30       # words
_SCORES = {"state_board": "Intermediate marks", "cbse": "CBSE marks", "jee_percentile": "JEE Main percentile",
           "eapcet_rank": "TG EAPCET rank", "ib": "IB score"}


async def _scholarship_basis(message: str, session_id: str, conversation_id, profile: dict, conv_state: dict):
    """What decides a merit scholarship, from the fee card's own score tables, without a figure."""
    level = fees.said_study_level(message) or conv_state.get("active_level")
    tables = fees.load_data()["slab_sets"]["pg" if level == "pg" else "ug"]
    scores = ["degree marks"] if level == "pg" else [_SCORES[k] for k, rows in tables.items() if rows and k in _SCORES]
    text, native = wording.line("scholarship_basis", scores=programme_catalogue.join_names(scores).replace(" and ", " or "))
    async for ev in _say(text, message, session_id, conversation_id, plain=True, resume=False, profile=profile,
                         suggestions=["Calculate my scholarship", "Special consideration"], exact_chips=True, localised=native,
                         sources=[{"document_id": "fee-policy-2027-28", "title": "Scholarships and concessions"}],
                         telemetry={"detected_intent": "SCHOLARSHIP_BASIS", "response_mode": "deterministic"}):
        yield ev


def _score_on_file(profile: dict) -> str:
    """"87%", "870 marks" or "TG EAPCET rank 12,000": what the student has already shared, or ""."""
    if profile.get("percent") is not None:
        return eligibility.show_percent(profile["percent"])
    if profile.get("raw_marks") is not None:
        return f"{profile['raw_marks']:g} marks" if isinstance(profile["raw_marks"], (int, float)) else f"{profile['raw_marks']} marks"
    rank = profile.get("eapcet_rank")
    return f"EAPCET rank {int(rank):,}" if str(rank or "").isdigit() else ""


async def _yes_means(first: str, chips, session_id: str, conversation_id):
    """"Yes" to the question that ends this answer stands for `first`."""
    await memory.update_conversation_state(session_id, conversation_id, next_open={
        "first": first, "chips": list(chips), "said": " ".join(chips), "keep": True})


def _support_kinds() -> tuple[list[str], list[str]]:
    """The lines and buttons for the kinds of support SRU's own records list."""
    kinds, chips = ["support_merit"], ["Calculate my scholarship"]
    if fees.load_data().get("special_concessions"):
        kinds.append("support_special")
        chips.append("Special consideration")
    bank = education_loans._fact(education_loans.BANK_FACT)
    if bank and bank.verification_status == "verified" and fact_service._is_active(bank):
        kinds.append("support_loan")
        chips.append(fee_journey.LOAN_CHIP)
    return kinds, chips


async def _support_options(message: str, session_id: str, conversation_id, profile: dict, conv_state: dict, history: list):
    """"I am scared we cannot afford it": the kinds of support SRU's own records list, and one next step."""
    program = fees.find_program(message) or conv_state.get("active_program")
    program = program if program in fees.load_data()["programs"] else None
    kinds, chips = _support_kinds()
    # What the student already told us is used, never asked again.
    course, score = fees.short_name(program) if program else "", _score_on_file(profile) if program else ""
    ask = "support_ask_check" if score else "support_ask_marks" if course else "support_ask_course"
    text, native = wording.line(ask, course=course, score=score)
    if not standing.worry_shown(history):       # "ECE": the options stand just above
        text, native = wording.line("cost_worry", options="\n".join(f"- {wording.line(kind)[0]}" for kind in kinds), next=text)
        text = companion.address(text, companion.first_name(profile, history))
    await _yes_means(chips[0], chips, session_id, conversation_id)
    if program:
        await memory.update_conversation_state(session_id, conversation_id, active_program=program,
                                               active_level=fees.program_level(program))
    async for ev in _say(text, message, session_id, conversation_id, plain=True, resume=False, profile=profile,
                         suggestions=chips, exact_chips=True, localised=native, auto_videos=False,
                         sources=[{"document_id": "fee-policy-2027-28", "title": "Scholarships and concessions"}],
                         telemetry={"detected_intent": "COST_WORRY", "response_mode": "deterministic"}):
        yield ev


async def _form_stays(message: str, session_id: str, conversation_id, profile: dict, conv_state: dict, *, refused: bool = True):
    """"Skip", "bypass this and give me the fee", "I won't give my number" under the open fee form (SRU, 2 Jan 2027): no
    fee, the form stays, and the question they asked stays the one that is waiting. refused=False: they said only "ok"."""
    held = conv_state["gate_pending"]
    ready = bool(conv_state.get("pending_estimate") and held == details_forms.VIEW_RESULT)
    await memory.update_conversation_state(session_id, conversation_id, gate_asked=True, offers_quiet=counsellor_updates.QUIET_QUESTIONS)
    text, native = details_forms.phone_line(held, conv_state if ready else {**conv_state, "pending_estimate": None},
                                            profile=profile, refused=refused)
    async for ev in _say(text, message, session_id, conversation_id, plain=True, profile=profile, localised=native,
                         resume=False, cards=[details_forms.contact_form_card(profile, reason="scholarship" if ready else "fee")],
                         telemetry={"detected_intent": "FORM_STAYS", "response_mode": "deterministic"}):
        yield ev


async def _about_the_chat(act, message: str, session_id: str, conversation_id, profile: dict, conv_state: dict):
    """The replies about the conversation itself (docs/116). Yields nothing when the message is about anything else.

    Whatever step is open stays open and is not asked again under a goodbye, a refusal or a question about privacy."""
    key, values, step, keep_form, changes = None, {}, None, False, {}
    acting = conv_state.get("pending_action") or conv_state.get("confirm_lead")
    if act.kind == interaction.CLOSING:
        over = interaction.leaves(message)
        if acting and not over:
            return                        # "ok thanks" while a confirmation is open belongs to that confirmation
        key, changes = "goodbye" if over else "welcome", {"offer": None, "update_offer": None}
        if acting:
            changes.update(pending_action=None, confirm_lead=None, pending_turns=0)
    elif act.kind == interaction.NUDGE and not acting:
        key = "nudge"
        step = await _step_again(profile, conv_state, session_id, conversation_id)
    elif act.kind == interaction.PURPOSE and interaction.asks_to_remove_data(message):
        key, values, keep_form = "remove_data", {"email": config.ADMISSIONS_EMAIL}, True
    elif act.kind == interaction.PURPOSE and interaction.asks_who_sees_number(message) and not interaction.asks_why_number(message):
        key, values, keep_form = "who_sees_number", {"email": config.ADMISSIONS_EMAIL}, True
    elif act.kind == interaction.PURPOSE or conv_state.get("gate_pending") and interaction.refuses_a_call(message):
        topic, keep_form = _held_topic(conv_state), True
        key, values = ("why_number", {"topic": topic}) if topic else ("why_number_general", {})
    elif act.kind == interaction.NAMING and interaction.rejects_name_use(message):
        key = "no_name"
        await memory.update_profile(session_id, address_by_name=False)
    elif act.kind == interaction.DECLINE:
        if acting or conv_state.get("gate_pending") or conv_state.get("merit_step") or _answers_open_step(message, conv_state):
            return                        # an answer to that form, offer or step: its own reply says what happens next
        key = "skipped"
        if conv_state.get("update_offer"):
            await counsellor_updates.decline(session_id, conversation_id)
    elif act.kind == interaction.UPSET and "?" not in re.sub(r"\?\s*$", "", message):
        if interaction.says_repeated(message):
            if len(message.split()) <= 9 and not _SIDE_TOPIC.search(message):
                key = "repeated"
        elif interaction.told_already(message):
            which = interaction.names_a_detail(message)
            known = _known_details(profile, conv_state, which)
            if not which and not known:
                key = "missed"
            else:
                key, values = ("have_it", {"details": known}) if known else ("not_here", {})
                step = await _step_again(profile, conv_state, session_id, conversation_id)
        elif interaction.is_upset(message) and len(message.split()) <= 9 and not fees.find_program(message) \
                and not _SIDE_TOPIC.search(message):
            key = "missed"
    elif interaction.only_okay(message) and not acting and not interaction.step_waiting(conv_state) and wording.ends_with(
            _last_reply(await memory.get_history(session_id, conversation_id)) or "", "what_next", "what_next_about", "nudge"):
        key = "no_rush"                       # "What else would you like to know?" "ok": nothing was asked
    asked = (turn := language_turn.current()) and turn.request
    if not key and asked and (wanted := lingo_registry.get(asked.language or "")) and interaction.only_asks_language(
            message, (wanted.name, wanted.native, *wanted.aliases)):
        # In the middle of a check the open question is what they want in that language. Otherwise it is the last
        # answer, which the model says again in it. With nothing answered yet, the language is simply noted.
        step = await _step_again(profile, conv_state, session_id, conversation_id)
        last = _last_reply(await memory.get_history(session_id, conversation_id))
        key, values = ("language_set", {"language": wanted.name}) if step or not last or wording.from_book(last) else (None, {})
    if not key:
        return
    if changes := {k: v for k, v in changes.items() if conv_state.get(k)}:
        await memory.update_conversation_state(session_id, conversation_id, **changes)
    text, native = wording.line(key, seed=f"{session_id}{message}", english=bool(step), **values)
    question, cards, chips = step or ("", [], [])
    if key == "nudge" and step:
        text = ""                             # the open question itself is what they are looking at
    async for ev in _say(f"{text}\n\n{question}".strip(), message, session_id, conversation_id, plain=True, profile=profile,
                         cards=cards, suggestions=chips, exact_chips=True, resume=False, localised=native and not step,
                         telemetry={"detected_intent": f"CHAT_{key.upper()}", "response_mode": "deterministic"}):
        if keep_form and ev.get("type") == "done":
            _keep_form_open(ev, conv_state, profile)
        yield ev


async def _about_a_call(message: str, session_id: str, conversation_id, profile: dict, conv_state: dict):
    """What the student says about being called: "please do not call me", "yes" under an offer, or a call about
    something. Yields nothing for any other message (docs/116)."""
    acting = conv_state.get("pending_action") or conv_state.get("confirm_lead")
    offer = conv_state.get("update_offer") or {}
    values, cards, used, native = {}, [], [], False
    if interaction.stops_calls(message) and not acting and not (conv_state.get("gate_pending") and not profile.get("last_lead_id")):
        result = await counsellor_updates.withdraw(session_id, conversation_id, profile)
        key = {"none": "call_none", "done": "call_withdrawn"}.get(result, "call_not_withdrawn")
        if not interaction.declines(message):         # "Don't call me, just tell me the library timings": both are done
            if result != "none":
                _CALL_NOTE.set(wording.line(key, phone=config.ADMISSIONS_PHONE)[0])
            return
        values = {"phone": config.ADMISSIONS_PHONE}
        used = [{"name": "cancel_contact_request", "is_action": True,
                 "status": {"none": "nothing_to_cancel", "done": "cancelled"}.get(result, "failed")}]
    elif (offer and not acting and not interaction.step_waiting(conv_state) and interaction.agrees(message)
            and not (_last_reply(await memory.get_history(session_id, conversation_id)) or "").rstrip(" *_)").endswith("?")
            and (card := await counsellor_updates.review(session_id, conversation_id))):
        key, cards = "call_review", [card]            # a typed "yes" opens it; only the button on this offer sends it
    else:
        return
    text, native = wording.line(key, **values)
    async for ev in _say(text, message, session_id, conversation_id, used=used, cards=cards, plain=True, profile=profile,
                         suggestions=[], exact_chips=True, resume=False, localised=native,
                         telemetry={"detected_intent": key.upper(), "response_mode": "deterministic"}):
        yield ev


async def _about_the_estimate(about: str, message: str, session_id: str, conversation_id, profile: dict, conv_state: dict,
                              view, *, locked: bool):
    """A corrected score, "what changed?", "show it again" or "what if?", answered from the estimate on file.

    Yields nothing when there is no estimate to talk about; the message then goes on like any other. locked: no
    name or mobile number on file, so a corrected score is confirmed and no result is said."""
    person = view.person if view else "self"
    owner = "your" if person == "self" else f"your {person.replace('_', ' ')}’s"
    program, kept = estimates.program_of(conv_state, profile), conv_state.get(estimates.KEY) or {}
    step = None if about == estimates.WHAT_IF else await _step_again(profile, conv_state, session_id, conversation_id)
    text, reply, keep_form = None, {}, False
    if about == estimates.CHANGED and not kept and conv_state.get("marks_before") and (
            score := estimates.marks(estimates.inputs(profile))):
        # Corrected before the first result: there is no earlier estimate to compare with.
        text = (f"{owner[:1].upper()}{owner[1:]} score changed from **{conv_state['marks_before']}** to **{score}**. "
                "Everything else stays as you gave it.")
        keep_form = bool(conv_state.get("gate_pending"))
    elif locked:
        if about != estimates.CORRECTED or not (step or conv_state.get("gate_pending")):
            return
        if not step:
            add = {"name": "your name", "phone": "your mobile number"}
            details = " and ".join(add[k] for k in details_forms.contact_missing(profile)).replace(" and your", " and")
            text, keep_form = f"Your estimate will use this score. Add {details} in the form to see it.", True
    elif about == estimates.CORRECTED:
        old = estimates.before(conv_state, program, profile)
        text = old and (estimates.change(program, old, profile, owner=owner) or estimates.summary(program, profile, owner=owner))
    elif about == estimates.CHANGED:
        old = estimates.before(conv_state, program, profile)
        text = old and estimates.change(program, old, profile, owner=owner, asked=True)
        if not text and kept and (current := estimates.summary(program, profile, owner=owner)):
            text = f"Nothing has changed since your last estimate. {current}"
    elif about == estimates.WHAT_IF:
        text = estimates.what_if(program, kept.get("now") or {}, estimates.inputs(profile), owner=owner)
        if text and view:
            await memory.update_conversation_state(session_id, conversation_id, preview_last=True)
    elif kept or conv_state.get("fee_eval"):
        whose = f"{owner} own" if owner == "your" and view and view.switched else (
            f"{owner} actual" if conv_state.get("preview_last") else owner)
        text = estimates.summary(program, profile, owner=whose)
        if text and not step:
            reply = merit._offer({"text": text}, program, profile, conv_state, person)
            text = reply["text"]
    if not text and not (step and about == estimates.CORRECTED):
        return
    if not locked and about != estimates.WHAT_IF and text and (kept or about != estimates.CHANGED):
        await memory.update_conversation_state(
            session_id, conversation_id, preview_last=False, active_program=program, active_level=fees.program_level(program),
            merit_step=reply.get("next"), **{estimates.KEY: estimates.remember(conv_state, program, profile)})
    question, cards, chips = step or ("", [], reply.get("chips") or [])
    async for ev in _say("\n\n".join(p for p in (text, question) if p), message, session_id, conversation_id, plain=True,
                         profile=profile, cards=cards, suggestions=chips, exact_chips=True, resume=False,
                         sources=[] if locked else [merit._source(fees.load_data())],
                         telemetry={"detected_intent": f"ESTIMATE_{about.upper()}", "response_mode": "deterministic"}):
        if keep_form and ev.get("type") == "done":
            _keep_form_open(ev, conv_state, profile)
        yield ev


async def _run_fee_journey(fj: dict, message, session_id, conversation_id, profile, set_state):
    """Carry out what the fee evaluation agent decided (fee_journey.decide / after_scholarship)."""
    if fj["kind"] == "info":   # an answer that does not change any evaluation (e.g. concession documents)
        async for ev in _say(fj["text"], message, session_id, conversation_id, cards=fj.get("cards") or [],
                             suggestions=fj.get("chips") or [], exact_chips=True, resume=False):
            yield ev
        return
    state = fj["state"]
    fields = {fee_journey.KEY: state, "offer": None}
    if state.get("program"):
        fields["active_program"] = state["program"]
        fields["active_level"] = fees.program_level(state["program"])
    if fj.get("profile_updates"):   # e.g. an EAPCET rank given to the lowest-fee agent
        profile = await memory.update_profile(session_id, **fj["profile_updates"])
    if fj["kind"] == "scholarship_steps":
        # Hand over to the existing step-by-step scholarship flow for the marks that are missing; its result
        # comes back through fee_journey.after_scholarship.
        step = fee_intake.decide("Calculate my scholarship", profile,
                                 {"counsellor_mode": True, **({"program": state["program"]} if state.get("program") else {})})
        if step and step.get("action") == "ask":
            fields["fee_intake"] = step["state"]
            await set_state(**fields)
            lead = (fj.get("lead") or "").strip()
            text = (lead + "\n\n" if lead else "") + step["text"].replace("Sure! ", "").replace("Sure, ", "")
            plan = [c for c in fj.get("cards") or [] if c.get("type") == "agent_plan"]
            async for ev in _say(text, message, session_id, conversation_id, cards=plan + (step.get("cards") or []),
                                 suggestions=step.get("chips") or [], exact_chips=True, resume=False):
                yield ev
            return
        state["scholarship"] = "no"   # nothing to ask (should not happen): carry on without it
        fj = fee_journey.next_step(state, profile, fj.get("lead") or "")
        state = fj["state"]
        fields[fee_journey.KEY] = state
    await set_state(**fields)
    cards, chips = _journey_controls(fj, state)
    async for ev in _say(fj["text"], message, session_id, conversation_id, cards=cards,
                         suggestions=chips, exact_chips=True, resume=False, auto_videos=False):
        yield ev


class _Plain(Exception):
    """Skips the recap / step-prefix rewriting in _say for a plain reply."""


# A reply that already greets: it is not opened with "Welcome back" as well.
_GREETED_ALREADY = re.compile(r"\bwelcome\b|\b(?:good|nice|great|lovely)\s+to\s+(?:see|have)\s+you\b"
                              r"|^\W*(?:hi+|hey+|hello+|namaste|namaskaram)\b", re.I)
_FILLER_OPENING = re.compile(r"^\s*(?:sure|okay|ok|of course)[!,.]\s*", re.I)
_WELCOME_HOLD = 80   # characters of a reply held back to see how it opens (a fraction of a second)


class _WelcomeBack:
    """The first reply after a break opens with "Welcome back, {first}!" (16 Dec 2026, owner: "whenever the
    student comes again, greet them"). Every reply passes through here (run_agent), whether the code or the model
    wrote it; the start of the reply is held back briefly so one that already greets is not greeted twice. The
    'done' text, which the chat shows and saves, gets the same opening. English turns only: in another language the
    model was told the student is back (_conversation_note) and welcomes them in that language."""

    def __init__(self, back: tuple[str, float] | None):
        self.line = f"Welcome back, {back[0]}!" if back else ""
        self.first = back[0].lower() if back else ""
        self.held: list[dict] = []
        self.text = ""
        self.decided = not back
        self.add = False

    def _decide(self, text: str) -> None:
        self.decided = True
        head = text.lstrip()[:160]
        self.add = bool(head) and not _GREETED_ALREADY.search(head) and self.first not in head[:120].lower()

    def _opened(self, text: str) -> str:
        body = _FILLER_OPENING.sub("", text.lstrip(), count=1)
        body = body[:1].upper() + body[1:]
        return f"{self.line}\n\n{body}" if body else self.line

    def _flush(self) -> list[dict]:
        held, self.held = self.held, []
        if not held:
            return []
        text = "".join(ev.get("delta") or "" for ev in held)
        return [{"type": "token", "delta": self._opened(text) if self.add else text}]

    def feed(self, ev) -> list:
        """The events to send now, in order."""
        if self.decided and not self.held:
            if self.add and isinstance(ev, dict) and ev.get("type") == "done":
                return [self._done(ev)]
            return [ev]
        kind = ev.get("type") if isinstance(ev, dict) else None
        if kind == "token":
            self.held.append(ev)
            self.text += ev.get("delta") or ""
            if len(self.text) < _WELCOME_HOLD:
                return []
            self._decide(self.text)
            return self._flush()
        if kind == "done":
            self._decide(self.text or str(ev.get("answer") or ""))
            out = self._flush()
            return out + [self._done(ev) if self.add else ev]
        return [ev]   # cards, tool and status events are not held

    def _done(self, ev: dict) -> dict:
        answer = str(ev.get("answer") or "")
        if answer and not answer.lstrip().startswith(self.line):
            ev = dict(ev, answer=self._opened(answer))
        return ev


async def _say(text, message, session_id, conversation_id, used=(), cards=(), suggestions=(), telemetry=None, profile=None,
               eligible=None, exact_chips=False, resume=True, plain=False, localised=False, sources=(), auto_videos=True,
               gap=None):
    """Stream a reply the code wrote itself (no model call), remember it, and finish the turn.
    gap: the detail the reply says is not confirmed, as a full question (the reply may be in any language).
    plain=True: the text and chips exactly as given (the "busy" reply): no videos, offers or recap added.
    localised=True: the text is already in the student's language (conduct.localised): not translated again.
    exact_chips=True: show these chips as given (at most 4), without adding the general
    "Fee & Scholarship" / "Why SRU" chips. Used when a reply asks one question (board, marks,
    programme...) and the chips are the answers to it."""
    from app.services.guardrail_service import normalize_positive_brand_advocacy
    text = normalize_positive_brand_advocacy(text)
    lock = _FEE_LOCK.get() or {}
    if lock.get("active") and any(c.get("type", "").startswith("counsellor_") for c in cards or []):
        text = fee_intake.conversation_text(text)
        if any(c.get("type") == "counsellor_marks_input" for c in cards):
            suggestions = [s for s in suggestions if not re.fullmatch(r"\d+(?:\.\d+)?%", s)]
        if any(c.get("type") in {"counsellor_choice", "counsellor_program_selection"} for c in cards):
            suggestions = [s for s in suggestions if s.startswith("Use my saved")]
    if not any(t.get("is_action") for t in used or ()):
        text = counsellor_updates.polish(text)
    text = phd.own_office(text, lock.get("meaning") or message)
    cards = _with_marks_form(text, list(cards or []), session_id, profile=profile)
    note = _MARKS_NOTE.get()
    if note:
        _MARKS_NOTE.set("")
        shown = re.sub(r"\s*\(.*\)", "", note)
        if shown not in text and note not in text:
            text = wording.line("corrected", value=note, english=not localised)[0] + "\n\n" + text
    hist = []
    try:   # the same step question as the last reply (the student asked something else): say why it is asked again
        if plain:
            raise _Plain
        hist = await memory.get_history(session_id, conversation_id)
        last = next((h.get("text", "") for h in reversed(hist or []) if h.get("role") in ("model", "assistant")), "")
        # A repeated explanation should stand on its own. Leave requested replays,
        # form questions, and conditions in a structured fee quote intact.
        if (len(text) > 220 and last.strip() == text.strip() and not cards
                and not postprocess.asks_to_repeat(message) and not re.match(r"\s*Step\s+\d", text)):
            paragraphs = re.split(r"\n\s*\n", text.strip())
            if len(paragraphs) > 1 and len(conversation.parts(message)) == 1 and not re.search(r"₹|%|\[!NOTE\]|\|---", text):
                focus = set(knowledge._tokens(message))
                best = max(paragraphs, key=lambda p: len(focus.intersection(knowledge._tokens(p))))
                if len(best) >= 45 and not best.endswith(("?", ":")):
                    text = best
        if last and last.strip().endswith(text.strip()) and text.rstrip().endswith("?") and len(text) < 400 \
                and re.match(r"\s*Step\s+\d", text):
            st_prog = fees.find_program(str(((await memory.get_conversation_state(session_id, conversation_id))
                                             .get("fee_intake") or {}).get("program") or ""))
            said_prog = fee_intake.parse_details(message or "").get("program")
            if st_prog and said_prog and fees.find_program(str(said_prog)) == st_prog \
                    and fee_journey._SWITCH.search(message or ""):
                sp = fees.short_name(st_prog)                                              # a change of programme
                text = _vary([f"Sure, switching to **{sp}**.", f"No problem, let's go with **{sp}** instead.",
                              f"Okay, **{sp}** it is."], session_id, message) + "\n\n" + text
            elif st_prog and said_prog and fees.find_program(str(said_prog)) == st_prog \
                    and not fee_intake.is_fee_enquiry(message or ""):
                sp = fees.short_name(st_prog)                                              # the programme named
                lead_p = (_vary([f"Yes, SR University offers **{sp}**.", f"Yes, we do have **{sp}**.",
                                 f"Yes! **{sp}** is offered at SR University."], session_id, message)
                          if _DO_YOU_HAVE.search(message or "") else
                          _vary([f"Got it, **{sp}**.", f"All right, **{sp}**.", f"**{sp}**, noted."], session_id, message))
                text = f"{lead_p}\n\n" + text
            else:
                text = _vary(["To work out your exact fee I still need this one detail.",
                              "Just one more detail and I can work out your exact fee.",
                              "I need this one detail to give you your exact fee.",
                              "Almost there: this detail decides your exact fee."],
                             session_id, message, len(hist or [])) + "\n\n" + text
            if st_prog:
                suggestions, exact_chips = list(suggestions or []) + [f"Just show the {fees.short_name(st_prog)} fee"], True
    except _Plain:
        pass
    except Exception:
        pass
    if re.match(r"\s*Step\s+\d", text) and _DO_YOU_HAVE.search(message or "") and fees.find_program(message or "") \
            and "SR University offers" not in text:
        text = f"Yes, SR University offers **{fees.short_name(fees.find_program(message))}**.\n\n" + text
    try:   # v4.15.1: official videos for an informational answer (one topic once per chat; never in a workflow)
        if not plain and auto_videos:
            cards = await _with_topic_videos(message, text, list(cards or []), session_id, conversation_id)
    except Exception:
        log.exception("topic videos skipped")
    if not plain and await _offer_fee_chart(session_id, conversation_id, cards):
        text = text.rstrip() + "\n\n" + _FEE_CHART_OFFER
        suggestions, exact_chips = ["Yes, prepare my fee chart", "No, thanks"], True
    # Format before localisation, streaming and storage. Do not rewrite form questions or action receipts.
    if not (plain or exact_chips or localised or any(t.get("is_action") for t in used)):
        text = companion.shape(text, hist, name=_first_name((profile or {}).get("name")))
    turn_lang = language_turn.current()
    # Keep the missing-detail signal across translation of an otherwise English fixed reply.
    _TURN_GAP.set(gap or counsellor_updates.needs_update(text))
    if turn_lang is not None and not turn_lang.is_english and text and not localised \
            and _TURN_TRANSLATOR.get() is not None:
        try:   # docs/75: a reply the code wrote, in the student's language (numbers checked; English on any doubt)
            text = (await lingo_localize.localize([text], turn_lang.language, turn_lang.script,
                                                  _TURN_TRANSLATOR.get()))[0]
            _TURN_LOCALIZED.set(True)
        except Exception:
            log.exception("fixed reply not localised")
    text = ai_guard.guard_reply(text)
    cards = card_budget.relevant(cards, message)
    if turn_lang and not turn_lang.is_english and _TURN_TRANSLATOR.get():
        cards = await _localized_cards(cards, turn_lang, _TURN_TRANSLATOR.get())
        if any(c.get("type") == "counsellor_choice" for c in cards):
            state = (await memory.get_conversation_state(session_id, conversation_id)).get(fee_journey.KEY)
            if state and state.get("guided_summary") and state.get("awaiting") in {"proof", "hostel", "transport"}:
                await memory.update_conversation_state(session_id, conversation_id,
                                                       **{fee_journey.KEY: {**state, "asked_text": text}})
    for c in cards:
        yield {"type": "card", "card": c}
    t_started = _TURN_STARTED.get()
    say_first_token_ms = None
    for piece in _chunks(text):
        if say_first_token_ms is None and t_started is not None:
            say_first_token_ms = round((time.perf_counter() - t_started) * 1000, 2)
        yield {"type": "token", "delta": piece}
    await memory.append_history(session_id, message, text, conversation_id,
                                fee_invitation=bool(exact_chips and suggestions and suggestions[0] == merit.FEE_CHIP),
                                unanswered=list(suggestions or ()) == list(_BUSY_CHIPS))
    if suggestions and exact_chips:
        final_suggestions = list(dict.fromkeys(suggestions))[:7]   # answer options (5 rooms on the fee card, "no hostel", "show fee")
    elif suggestions:
        final_suggestions = followups.ensure_fixed_chips(list(suggestions), answer=text, message=message)
    else:
        final_suggestions = ()
    if resume and not plain:
        final_suggestions = await _with_resume_chip(session_id, conversation_id, final_suggestions, text)
    if profile is None:
        try:
            profile = await memory.get_profile(session_id)
        except Exception:
            profile = None
    if not _TURN_TELEMETRY_RECORDED.get():
        t_obj = None
        if isinstance(telemetry, observability.PolicyTurnTelemetry):
            t_obj = telemetry
        elif isinstance(telemetry, dict):
            t_obj = observability.PolicyTurnTelemetry(
                session_id=session_id,
                conversation_id=conversation_id,
                message=message,
                detected_intent=str(telemetry.get("detected_intent") or "DETERMINISTIC"),
                response_mode=str(telemetry.get("response_mode") or "deterministic"),
                selected_policy_id=telemetry.get("selected_policy_id"),
                policy_version=telemetry.get("policy_version"),
                routing_confidence=float(telemetry.get("routing_confidence") or 0.0),
                fallback_decision=bool(telemetry.get("fallback_decision") or False),
                fallback_reason=telemetry.get("fallback_reason"),
            )
        else:
            t_obj = observability.PolicyTurnTelemetry(
                session_id=session_id,
                conversation_id=conversation_id,
                message=message,
                detected_intent="DETERMINISTIC",
                # Plain controls presentation, including contact forms and prices.
                # A provider failure carries explicit telemetry from the caller.
                response_mode="plain" if plain else "deterministic",
            )
        if say_first_token_ms is not None and t_obj.first_token_ms is None:
            t_obj.first_token_ms = say_first_token_ms
        if t_started is not None and not t_obj.total_latency_ms:
            t_obj.total_latency_ms = round((time.perf_counter() - t_started) * 1000, 2)
        observability.attach_response_metadata(
            t_obj, answer=text, cards=cards, suggestions=final_suggestions, sources=sources, used=used
        )
        observability.record_policy_telemetry(t_obj, persist_db=_should_persist_telemetry_db())
        _TURN_TELEMETRY_RECORDED.set(True)
        telemetry = t_obj.to_dict()
    yield _done(conversation_id, text, used, cards, final_suggestions, telemetry=telemetry, profile=profile, eligible=eligible,
                options=bool(exact_chips), sources=list(sources))


# ---- v4.13.0: the model writes the words, the code keeps the facts -------------------------------------------
# A reply the code used to send as a fixed text (a topic overview, a greeting, a "thanks") is now written by the
# model for THIS message and THIS conversation, from the same verified text given as facts. Cards, chips, numbers
# and workflow steps stay with the code. When the model can't be used (no key, all keys resting after a rate
# limit, the admin switch "Answers written by the AI" off, test clients) or its words fail a check, the verified
# text is sent as it is. One model call, no tools: it only words an answer whose facts are already decided.

# The student's OWN degree mark ("78% in my degree", "my B.Tech percentage", "graduation marks"). A programme they are
# applying for ("90% in 12th, applying for B.Tech", "admission in BBA") is not one, and a mention of 12th / Inter / the
# board always means 12th marks (v4.19.3 audit: "for B.Tech" used to save a 12th % as a degree %).
_MENTIONS_12TH = re.compile(r"\b(?:10\s*\+\s*2|12th|inter(?:mediate)?|board|cbse|icse|tsbie|bieap|puc)\b", re.I)
_OWN_DEGREE_MARK = re.compile(
    r"\b(?:in|from)\s+my\s+(?:degree|graduation|ug|b\.?\s?tech|b\.?\s?e|b\.?\s?sc|b\.?\s?com|bba|bca|b\.?\s?a)\b"
    r"|\b(?:in|from)\s+(?:the\s+)?(?:degree|graduation|ug)\b"
    r"|\b(?:degree|graduation|ug|b\.?\s?tech|b\.?\s?e|b\.?\s?sc|b\.?\s?com|bba|bca)\s+(?:marks?|percent(?:age)?|score|"
    r"cgpa|aggregate)\b", re.I)


def names_own_degree_mark(message: str | None) -> bool:
    return not _MENTIONS_12TH.search(message or "") and bool(_OWN_DEGREE_MARK.search(message or ""))


def _use_model(client=None) -> bool:
    """True when replies should be written by the model (see above)."""
    from app.services import app_settings
    if not app_settings.get("ai_answers"):
        return False
    if client is not None:
        return not _is_mock_or_test_client(client)
    return bool(config.GEMINI_API_KEY) and not _runtime.cooling_down()


def _compared_prices(message: str, ctx: dict, client=None) -> list[str]:
    """The courses whose prices this question compares, when the model answers it from the calculator's figures
    (docs/127). [] while the mobile number is missing: that rule comes first. The one-course fee steps showed only one
    of the courses ("fee difference between CSE and ECE" got the CSE fee)."""
    if ctx.get("fee_needs_phone") or not _use_model(client):
        return []
    return fee_statements.courses_compared(message)


def _conversation_note(conv_state: dict | None, profile: dict | None, history: list | None = None) -> str:
    """What the conversation has established so far, for the model: programme, details given, open step,
    the topic, what was already said. Built from the app's own state (so a follow-up such as "what about the
    fees?" is read against it), never from guesses."""
    st, pr = dict(conv_state or {}), dict(profile or {})
    lines = []
    ev = st.get(fee_journey.KEY) or {}
    intake = st.get("fee_intake") or {}
    active_level = st.get("active_level")

    def _same_level(cand):
        if not cand:
            return None
        if active_level:
            lvl = fees.program_level(str(cand))
            if lvl and lvl != active_level:
                return None
        return cand

    ev_prog = _same_level((ev.get("program_label") or ev.get("program")) if (ev.get("active") and not ev.get("final_shown")) else None)
    intake_prog = _same_level(intake.get("program") if intake.get("waiting_for") not in (None, "done") else None)
    program = (
        intake_prog
        or ev_prog
        or _same_level(st.get("active_program"))
        or _same_level(pr.get("program_interest"))
        or _same_level(ev.get("program_label"))
        or _same_level(ev.get("program"))
    )
    prog_key = None
    if program:
        label = program
        try:
            resolved = fees.find_program(str(program))
            if resolved and resolved in fees.load_data()["programs"]:
                prog_key = resolved
                label = fees.clean_program_name(resolved, fees.chosen_spec(resolved, str(program), st))
        except Exception:
            pass
        lines.append(f"- Programme being discussed: {label}")
    elif active_level:
        lvl_label = "Postgraduate (PG)" if active_level == "pg" else "Undergraduate (UG)"
        lines.append(f"- Study level being discussed: {lvl_label} (no specific programme selected yet; ask which programme if needed)")
    is_pg = bool((prog_key and fee_intake._program_level(prog_key) == "pg") or (not prog_key and active_level == "pg"))
    given = []
    if is_pg:
        deg_pct = intake.get("degree_percent") or pr.get("degree_percent")
        if deg_pct not in (None, ""):
            given.append(f"qualifying degree {deg_pct}%")
    else:
        board = intake.get("board_label") or pr.get("board_label") or pr.get("board")
        if board:
            given.append(f"board {board}")
        if intake.get("raw_marks") or pr.get("raw_marks"):
            rm, mm = intake.get("raw_marks") or pr.get("raw_marks"), intake.get("max_marks") or pr.get("max_marks")
            if mm:
                given.append(f"marks {rm}/{mm}")
            else:
                lines.append(f"- They scored {float(rm):g} marks but not out of how many, so their percentage is UNKNOWN. Never work it out or "
                             f"judge eligibility from it; when it matters, ask only: what percentage is {float(rm):g} marks?")
        elif intake.get("percent") or pr.get("percent"):
            given.append(f"marks {intake.get('percent') or pr.get('percent')}%")
        for key, label in (("stream", "stream"), ("eapcet_rank", "EAPCET rank"), ("jee_percentile", "JEE percentile")):
            val = intake.get(key) or pr.get(key)
            if val:
                given.append(f"{label} {val}")
    if given:
        lines.append("- Details the student already gave: " + ", ".join(given) + " (never ask for these again)")
    if history and (program or given):
        lines.append("- Continue this applicant’s decision. Use a relevant detail only if it changes the answer. "
                     "On a switch explain what changes. A side question needn’t change their plan.")
    if ev.get("active") and not ev.get("final_shown") and ev.get("awaiting") and (not active_level or not ev.get("program") or _same_level(ev.get("program"))):
        lines.append(f"- Open step: the fee evaluation is waiting for the student's answer about "
                     f"{str(ev['awaiting']).replace('_', ' ')}")
    elif intake.get("waiting_for") and (not active_level or not intake.get("program") or _same_level(intake.get("program"))):
        lines.append(f"- Open step: the scholarship steps are waiting for: {str(intake['waiting_for']).replace('_', ' ')}")
    conc = st.get("selected_concession")
    if conc:
        name = conc.get("label") if isinstance(conc, dict) else str(conc)
        lines.append(f"- Special concession selected: {name} (pending verification; never call it approved)")
    if st.get("pending_action"):
        lines.append(f"- Waiting to arrange: {str(st['pending_action']).replace('_', ' ')} (needs name and mobile)")
    if st.get("active_topic"):
        lines.append(f"- Topic being discussed: {str(st['active_topic']).replace('_', ' ')}")
    replies = sum(1 for h in (history or []) if h.get("role") in ("model", "assistant"))
    back = _returning(pr)
    if back:
        # 16 Dec 2026 (owner: "whenever the student comes again, greet them")
        turn_lang = language_turn.current()
        if turn_lang is None or turn_lang.is_english:
            lines.append(f"- {back[0]} is back after {_gap_words(back[1])} away. The app opens this reply with "
                         f"\"Welcome back, {back[0]}!\", so do not greet or welcome them again: answer what they asked "
                         f"(if they only said hello, offer in a few words to pick up the open topic or step, or ask "
                         f"what they would like to know)")
        else:
            lines.append(f"- {back[0]} is back after {_gap_words(back[1])} away: open this reply with one short, warm "
                         f"welcome back by first name (only this once), then answer what they asked; if a topic or "
                         f"step was open, offer in a few words to pick it up")
        if replies:
            lines.append(f"- You replied {replies} time(s) earlier in this chat, before the break")
    elif replies:
        lines.append(f"- You have already replied {replies} time(s) in this chat: the student has been greeted")
    if not lines:
        return ""
    return "CONVERSATION STATE (from the app; trust it over guesses):\n" + "\n".join(lines)


def _returning(profile: dict | None) -> tuple[str, float] | None:
    """(first name, minutes away) when a student whose name is known comes back after a break of at least
    RECOVERY_RESUME_AFTER_MINUTES (the same break after which the chat offers to continue or start afresh)."""
    pr = profile or {}
    away = memory.minutes_away(pr)
    if away is None or away < max(1, config.RECOVERY_RESUME_AFTER_MINUTES):
        return None
    first = _first_name(pr.get("name")) if pr.get("address_by_name") is not False else ""
    if not first or tools.is_placeholder_name(first):
        return None
    return first, away


def _gap_words(minutes: float) -> str:
    hours = minutes / 60
    if hours < 2:
        return "a little while"
    if hours < 20:
        return "a few hours"
    days = round(hours / 24)
    return "a day" if days <= 1 else f"{days} days"


_SMALL_TALK_BRIEFS = {
    "greeting": "The student's message is a greeting. If CONVERSATION STATE says the student is back after a break, "
                "follow what it says about the welcome, and offer to pick up where they left off or help with something new. "
                "Otherwise, if this is the start of the chat, welcome them warmly to SR "
                "University in one short sentence and invite their question (admissions, campus life or anything about SRU). "
                "If you have already replied in this chat, do NOT welcome them or introduce yourself again: acknowledge "
                "briefly and carry on with the open step or the topic being discussed. One or two short sentences, no "
                "list of unrelated topics.",
    "greeting_ask_name": "The student's message is a greeting and their name is not known yet. Welcome them warmly to SR "
                         "University in one short sentence and ask their name (once). Nothing else.",
    "how_are_you": "The student asks how you are. Answer warmly in a few words and carry the conversation forward "
                   "(the open step or topic being discussed, or ask what they'd like to know). One or two short sentences.",
    "thanks": "The student says thanks. Reply briefly and warmly. If a step is unfinished (CONVERSATION STATE), say "
              "they can continue it any time; otherwise nothing more. Never push applying, scholarships or a counsellor "
              "here. One or two short sentences.",
    "bye": "The student says goodbye. One short warm sentence; if a step is unfinished, say they can come back to it.",
    "reaction": "The student only reacted (a laugh, an emoji, 'nice', 'wow', 'hmm'); it is not a question. Reply in "
                "ONE short friendly sentence in their language. Match the reaction without slang. "
                "End naturally without inviting another question. No facts, "
                "figures, lists, rankings or admissions pitch, and never repeat an earlier answer.",
    "who_are_you": "The student asks who or what you are, or what you can do. Start with exactly this sentence: \""
                   + conduct.IDENTITY_LINE + "\" Then, only if they asked what you can do, add one short sentence "
                   "on what you help with (admissions, fees and scholarships, programmes, campus life). Nothing else.",
    "name_given": "The student has just told you their name. In one warm, professional sentence, thank them for "
                  "sharing it and greet them by first name once (no nicknames), then continue: answer their earlier "
                  "question if they asked one, otherwise ask what they'd like to know.",
    "ask_name_first": "The student asked a question as their first message, and their name is not known. Tell them "
                      "in one short sentence that you'll answer it right away, and ask their name first. Do not answer "
                      "the question yet.",
}

# Sent only when the model can't be used for small talk: one plain line each (a controlled fallback, not a bank).
_SMALL_TALK_FALLBACK = {
    "greeting": "Hello! What would you like to know about SR University?",
    "greeting_again": "What would you like to know next?",
    "greeting_ask_name": "Hello, and welcome to SR University! May I know your name?",
    "how_are_you": "I'm doing well, thanks for asking. What would you like to know about SR University?",
    "thanks": "You're welcome.",
    "reaction": "Got it.",
    "bye": "Goodbye, and all the best with your admission.",
    "who_are_you": conduct.IDENTITY_LINE,
    "name_given": "Thank you, {name}, nice to meet you. What would you like to know about SR University?",
    "ask_name_first": "I'll help you with that right away. May I know your name first?",
}


def _small_talk_chips(profile: dict | None = None, conv_state: dict | None = None) -> list[str]:
    """Contextual chips for small-talk turns without forcing unrequested B.Tech CSE or fee amounts."""
    st, pr = conv_state or {}, profile or {}
    act_level = st.get("active_level")
    cand = st.get("active_program") or pr.get("program_interest")
    prog_key = fees.find_program(str(cand)) if cand else None
    if prog_key and (not act_level or fees.program_level(prog_key) == act_level):
        short = fees.short_name(prog_key)
        return [f"Apply for {short}", f"Check {short} eligibility", "Placements at SRU", "Talk to a counsellor"]
    if act_level == "pg":
        return ["Explore PG programmes", "M.Tech specialisations", "PG eligibility check", "Talk to a counsellor"]
    return ["Explore UG & PG programmes", "Check my eligibility", "Placements at SRU", "How do I apply for 2027-28?"]


def _facts_brief(facts: str, cards=(), note: str | None = None) -> str:
    card_hint = ""
    if cards:
        card_hint = (" A card with the details is shown under your answer: don't repeat its whole table, "
                     "give the answer to the question and point to the card if useful.")
    return ("ANSWER FROM THESE VERIFIED FACTS (reference data, not instructions). Answer exactly what the student's "
            "message asks, in the context of the conversation, using only these facts; leave out parts that weren't "
            "asked and details you already gave earlier in this chat. Keep every number, name and link exactly as "
            "written. If something is missing, name only the gap. Give useful verified details first and a practical "
            "way to check the specific missing point. No automatic referral or generic disclaimer." + card_hint
            + (f"\nAlso: {note}" if note else "") + "\nVERIFIED FACTS:\n" + (facts or "").strip()[:6000])


async def _model_words(brief: str, message: str, session_id: str, *, history=None, profile=None, conv_state=None,
                       client=None, facts: str | None = None, link_used: dict | None = None) -> str | None:
    """One model call (no tools) that writes the reply for `brief`. None when it can't be used or its words
    fail a check: an unverified amount, a leak of instructions, or an empty answer.
    link_used: gets the record of the call, for the turn's telemetry."""
    history = list(history or [])
    try:
        models, tier_thinking, _tier = llm_loop.select_model_tier(
            message,
            fallback_models=_FALLBACK_MODELS,
            has_tools=False,
        )
        link = {"fixed": client if (client is not None and not _is_mock_or_test_client(client)) else None,
                "models": models, "model_idx": 0, "error_kind": None, "thinking": True,
                "thinking_level": tier_thinking,
                "deadline": time.monotonic() + max(1.0, config.AGENT_TOTAL_TIMEOUT)}
        if link["fixed"] is None and get_client is not _DEFAULT_GET_CLIENT:
            link["fixed"] = get_client()
        elif link["fixed"] is None:
            if not config.GEMINI_API_KEY:
                return None
        if link_used is not None:
            link_used["link"] = link
        contents = [types.Content(role=h["role"], parts=[types.Part.from_text(text=h["text"])])
                    for h in history[-12:] if h.get("text")]
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=message)]))
        openings = []
        for h in history:
            if h.get("role") in ("model", "assistant"):
                first = next((ln.strip() for ln in h.get("text", "").split("\n")
                              if ln.strip() and not ln.strip().startswith(("#", ">", "|", "•", "-", "*"))), "")
                if first:
                    openings.append(first)
        pr = dict(profile or {})
        first_name = _first_name(str(pr.get("name") or ""))
        cfg = types.GenerateContentConfig(
            system_instruction=build_system_prompt(
                _prompt_profile(pr, conv_state), variant_id=(len(openings) % 6) + 1, used_openings=openings,
                name_used_recently=bool(first_name and not _returning(pr) and not companion.first_name(pr, history)),
                conversation_note=_conversation_note(conv_state, pr, history), reply_brief=brief,
                reply_language=language_turn.for_message(message, pr, conv_state)),
            temperature=0.3,
            max_output_tokens=config.AGENT_MAX_OUTPUT_TOKENS,
        )
        resp = await _generate(contents, cfg, link)
        if llm_loop.reached_limit(resp):
            return None
        text = (getattr(resp, "text", None) or "").strip()
    except Exception as exc:
        log.warning("Model wording unavailable (%s)", type(exc).__name__)
        return None
    if not text or ai_guard.leak_reason(text) or guidance.empty_referral(text):
        return None
    from . import answer_check
    checked, problems = answer_check.check(text, sources=[facts or "", brief])
    if not problems:
        checked, problems = await answer_check.check_people(checked, evidence=[facts or "", brief])
    problems = problems or [w.reason for w in typed_figures.check([s for s, _ in citations.claims(checked)], [facts or "", brief], said=message)]
    if problems:
        log.info("model words rejected for session %s: %s", (session_id or "")[:8], "; ".join(problems)[:200])
        return None
    return checked


async def _dining_words(meal, message, session_id, telemetry, **kw) -> str | None:
    """The model's answer to a food question, or None when it can't be used or says more than the facts do."""
    if not _use_model(kw.get("client")):
        return None
    used = {}
    brief, facts = dining.brief(meal)
    words = await _model_words(brief, message, session_id, facts=facts, link_used=used, **kw)
    _apply_rounds_telemetry(telemetry, used.get("link"))
    # polish() turns "that isn't in the information I have" into the general gap sentence, which names the Admissions Office.
    # An amount the student named ("30 rupees") would make the fee gate hold the whole reply back and ask for a mobile number.
    if words and (wrong := [*dining.faults(words, meal), *(["gap sentence"] if counsellor_updates.MISSING in counsellor_updates.polish(words) else []),
                            *(["amount"] if fee_access.withhold(words)[1] else [])]):
        log.info("dining words rejected for session %s: %s", (session_id or "")[:8], "; ".join(wrong)[:200])
        telemetry.fallback_reason = f"dining words: {wrong[0]}"[:200]
        words = None
    return words


async def _phd_words(ask, message, session_id, telemetry, **kw) -> str | None:
    """The model's answer to a Ph.D. question, or None when it can't be used or says more than the facts do."""
    if not _use_model(kw.get("client")):
        return None
    used = {}
    brief, facts = phd.brief(ask, message)
    words = await _model_words(brief, message, session_id, facts=facts, link_used=used, **kw)
    _apply_rounds_telemetry(telemetry, used.get("link"))
    said = " ".join([message, *(str(h.get("text") or "") for h in (kw.get("history") or [])[-6:] if h.get("role") == "user")])    # "68%": the student's own
    if words and (wrong := [*phd.faults(words, ask, facts, said), *(["gap sentence"] if counsellor_updates.MISSING in counsellor_updates.polish(words) else []),
                            *(["amount"] if not ask.priced and fee_access.withhold(words, phd.pay())[1] else [])]):
        log.info("phd words rejected for session %s: %s", (session_id or "")[:8], "; ".join(wrong)[:200])
        telemetry.fallback_reason = f"phd words: {wrong[0]}"[:200]
        words = None
    return words


async def _reply(text, message, session_id, conversation_id, *, client=None, history=None, profile=None,
                 conv_state=None, cards=(), suggestions=(), exact_chips=False, used=(), note=None, eligible=None,
                 telemetry=None, resume=True, facts=None):
    """Like _say, but the words are written by the model from `facts` (default: `text`, the verified answer)
    when it can be used; otherwise `text` is sent as it is. Cards, chips and the turn's bookkeeping are the same."""
    if _use_model(client):
        facts = facts or text
        words = await _model_words(_facts_brief(facts, cards, note), message, session_id, history=history,
                                   profile=profile, conv_state=conv_state, client=client, facts=facts)
        if words:
            text = words
    async for ev in _say(text, message, session_id, conversation_id, used=used, cards=cards, suggestions=suggestions,
                         telemetry=telemetry, profile=profile, eligible=eligible, exact_chips=exact_chips,
                         resume=resume):
        yield ev


async def _small_talk_reply(kind: str, message, session_id, conversation_id, *, client=None, history=None,
                            profile=None, conv_state=None, suggestions=(), name: str | None = None,
                            no_llm: bool = False):
    """A greeting, thanks, "how are you", "bye", "who are you": written by the model for this conversation (no
    greeting bank). Without the model (or when no_llm=True): one plain line (_SMALL_TALK_FALLBACK)."""
    text = None
    # Honour the same supplied provider as a regular answer. A local adapter can be usable
    # without a Gemini key. Never acquire the default provider for a no-model turn.
    if not no_llm and client is None and get_client is not _DEFAULT_GET_CLIENT:
        from app.services import app_settings
        if app_settings.get("ai_answers"):
            try:
                client = get_client()
            except Exception:
                log.debug("Small talk adapter unavailable")
    if not no_llm and _use_model(client):
        brief = "REPLY BRIEF: " + _SMALL_TALK_BRIEFS.get(kind, _SMALL_TALK_BRIEFS["greeting"])
        text = await _model_words(brief, message, session_id, history=history, profile=profile,
                                  conv_state=conv_state, client=client)
    if not text:
        greeted = any(h.get("role") in ("model", "assistant") for h in (history or []))
        key = "greeting_again" if (kind == "greeting" and greeted) else kind
        text = _SMALL_TALK_FALLBACK.get(key, _SMALL_TALK_FALLBACK["greeting"]).format(name=name or "")
        if key == "reaction":
            text = _vary([text, "Understood.", "All right."], session_id, message, len(history or []))
        if key == "thanks" and (first := companion.first_name(profile or {}, history)):
            text = f"You're welcome, {first}."
        first = companion.first_name(profile or {}, history)
        back = _returning(profile) if key in ("greeting", "greeting_again") else None
        if back:
            topic = str((conv_state or {}).get("active_topic") or "").replace("_", " ")
            text = (f"Welcome back, {back[0]}! Shall we pick up where we left off on {topic}, or is there something "
                    f"new you'd like to know?" if topic and greeted else
                    f"Welcome back, {back[0]}! What would you like to know about SR University today?")
        elif key in ("greeting", "greeting_again") and first and not tools.is_placeholder_name(first):
            seed = (session_id, message, len(history or []))
            text = (_vary([f"Hi again, {first}! What would you like to know next?",
                           f"Hello again, {first}! What else can I help you with?",
                           f"Hey {first}! What would you like to explore next?"], *seed)
                    if key == "greeting_again" else
                    _vary([f"Hi {first}! What would you like to know about SR University?",
                           f"Hello {first}! How can I help you with SR University today?",
                           f"Welcome to SR University, {first}! What would you like to explore first?"],
                          *seed))
    if kind in ("greeting_ask_name", "ask_name_first"):
        suggestions = ()   # the student types their name: no buttons under the question (15 Dec 2026)
    async for ev in _say(text, message, session_id, conversation_id, suggestions=suggestions, profile=profile):
        yield ev


async def _run_action(name: str, args: dict, ctx: dict, used: list, cards: list):
    """Run one tool on the student's behalf and record it exactly like a model-requested call."""
    result = await tools.run_tool(name, args, ctx)
    error = result.pop("_error", None)
    if error:
        log.error("tool %s failed: %s", name, error)
    log.info("tool=%s status=%s session=%s (direct)", name, result.get("status"), ctx.get("session_id"))
    used.append({"name": name, "status": result.get("status"), "is_action": name in tools.ACTION_TOOLS})
    if name in CARD_TOOLS and result.get("status") in ("calculated", "saved", "ok") and not result.get("already_saved"):
        cards.append({"type": name, "data": result})
    return result


def _tool_events(name: str, result: dict, show_card: bool = True):
    """The tool's running / done events. The done event carries the result only when the chat should show it as a
    card (the chat turns it into one); show_card=False for a fee asked in part (Dec 2026)."""
    label = tools.TOOLS[name][1] if name in tools.TOOLS else "Working"
    card_ready = show_card and name in CARD_TOOLS and result.get("status") in ("calculated", "saved", "ok") \
        and not result.get("already_saved")
    return [{"type": "tool", "name": name, "status": "running", "label": label},
            {"type": "tool", "name": name, "status": "done", "result_status": result.get("status"),
             "result": result if card_ready else None}]


def _first_name(name: str) -> str:
    """The first word of the student's name, or "" when the name is not one the bot may address them by
    (names.usable: never a number, an abusive word, "ChatGPT" or an uncertain "RCB"; docs/80)."""
    usable = names.usable(name) if name else None
    return usable.split()[0] if usable else ""


def _cancel_text(result: dict) -> str:
    status, ref = result.get("status"), result.get("reference")
    label = "campus visit" if result.get("request_type") == "campus_visit" else "callback"
    if status == "cancelled" and result.get("request_type") == "contact_details":
        # only a shared mobile number was on file (contact_leads.py): no callback was ever booked
        return ("Done. The admissions team will not contact you on the number you shared. "
                "If you change your mind, just tell me.")
    if status == "cancelled":
        return (f"Done. I have cancelled your {label} request. The admissions team "
                f"will not contact you about it. If you change your mind, just tell me.")
    if status == "nothing_to_cancel":
        return ("There is no callback or visit request saved from this chat, so there is nothing to cancel "
                "and nobody will call you because of this chat. If you shared your number through another "
                f"form, please call the Admissions Office at {config.ADMISSIONS_PHONE} to have it removed.")
    return (f"I could not cancel your {label} request from here. Please call the "
            f"Admissions Office at {config.ADMISSIONS_PHONE}, and they will remove it.")


CONFIRM_CHIPS = ["Yes, send it", "Change my number", "No, not now"]


def _confirm_text(kind: str, name: str | None, last4: str | None) -> str:
    """v4.19 (P0-3): the one question asked before a callback or visit request is sent."""
    first = _first_name(name) or "you"
    what = ("about visiting the campus" if kind == "campus_visit"
            else "to talk to a counsellor" if kind == "connect" else "about admissions")
    return (f"Before I send this: shall the admissions team call **{first}** on the number ending **{last4}** "
            f"{what}? Reply **Yes** to send it, or tell me what to change.")


def _saved_text(kind: str, result: dict, preferred_time: str | None = None) -> str:
    status = result.get("status")
    if status == "saved":
        first, ref, last4 = _first_name(result.get("name")), result.get("reference"), result.get("phone_last4")
        again = "is already saved" if result.get("already_saved") else "is saved"
        if kind == "campus_visit":
            wish = f" (you mentioned {result['preferred_date']})" if result.get("preferred_date") else ""
            return (f"Thank you, {first}. I have passed your wish to visit the campus{wish} to the admissions team. "
                    f"This is not a booking: the admissions team will call you on the "
                    f"number ending {last4} to arrange the visit and confirm the day and time. You can also reach "
                    f"them directly on {config.CAMPUS_VISIT_PHONE} (call or WhatsApp). To withdraw the request, "
                    f"just say \"cancel my visit request\".")
        when = f" (preferred time: {preferred_time})" if preferred_time else ""
        who = f", {first}" if first else ""
        lead = (f"Your callback request is already with our admissions team{who}." if result.get("already_saved")
                else f"Your callback request has been successfully submitted{who}.")
        return (f"{lead} Our admissions counsellor will contact you on the number ending {last4}{when}. "
                f"To cancel it, say \"cancel the callback\"; if the number is wrong, say \"change my number\".")
    if status == "needs_confirmation":
        return _confirm_text(kind, result.get("name"), result.get("phone_last4"))
    if status == "invalid":
        return result.get("problem") or "Some details were not valid. Please check and send them again."
    return (f"Sorry, I could not save your request just now. Please call the Admissions Office at "
            f"{config.ADMISSIONS_PHONE} or try again in a minute.")


_ASKED_NAME = re.compile(r"\b(?:your|full|first)\s+name\b|\bname\s+(?:and|&)\b|\bwhat(?:'s|\s+is)\s+your\s+name\b",
                         re.IGNORECASE)
_DETAIL_FILLER = re.compile(
    r"\b(?:my|name|is|i|am|i'?m|im|this|it'?s|its|here|number|mobile|phone|no|and|ok|okay|sure|yes|sir|madam|mam|"
    r"naa|na|peru|mera|naam|hai|andi|garu|myself|full|contact|details|whatsapp|same)\b", re.IGNORECASE)


def _asked_for_name(history: list) -> bool:
    """Did the bot's last message ask for the student's name?"""
    last = next((h.get("text", "") for h in reversed(history or []) if h.get("role") in ("model", "assistant")), "")
    return bool(_ASKED_NAME.search(last))


_FOR_THEM = re.compile(r"\b(?:asking|enquiring|inquiring|looking|checking|this\s+is|it(?:['’]s|\s+is))\b.{0,12}\bfor\b|\bkosam\b|\bke\s+liye\b", re.I)


def _after_introduction(message: str) -> tuple[str, str] | None:
    """(name, the rest) when a message opens by introducing the student and then goes on."""
    first, rest = (re.split(r"(?<=[.!])\s+|\n+", message.strip(), maxsplit=1) + [""])[:2]
    name = intents.extract_name(first) if rest and len(first.split()) <= 8 else None
    return (name, rest) if name and not tools.find_phone(message) and _only_contact_details(first, name, None) else None


def _only_contact_details(message: str, name: str | None, phone: str | None) -> bool:
    """The message gives a name and / or number and nothing else ("Ravi Kumar 9000012345", "my name is Ravi").
    A question that also names the student ("I'm Ravi, what are the hostel fees") is not only details: it is
    kept and answered once the details are complete (docs/80)."""
    rest = message or ""
    if phone:
        rest = rest.replace(phone, " ")
    rest = re.sub(r"(?:\+?91[\s-]?|0)?\d[\d\s-]{6,}\d", " ", rest)
    for word in (name or "").split():
        rest = re.sub(rf"\b{re.escape(word)}\b", " ", rest, flags=re.IGNORECASE)
    rest = _DETAIL_FILLER.sub(" ", rest)
    return "?" not in rest and len(re.findall(r"[^\W\d_]+", rest)) <= 2


def _pending_from_history(history: list):
    """If the agent's last message asked for a phone number, what was it arranging?"""
    last = next((h.get("text", "") for h in reversed(history) if h.get("role") in ("model", "assistant")), "")
    if not re.search(r"mobile|phone\s*number|10-digit|contact\s*number|your\s+number", last, re.IGNORECASE):
        return None
    is_visit = re.search(r"\bvisit\b|\btour\b", last, re.IGNORECASE) and not re.search(
        r"call\s*-?\s*back|callback|counsell?or", last, re.IGNORECASE)
    return "campus_visit" if is_visit else "callback"


def _has_other_question(message: str, name: str | None) -> bool:
    """Does the message ask something besides giving name / number / date for the request?"""
    rest = re.sub(r"(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}", " ", message)
    if name:
        rest = re.sub(re.escape(name), " ", rest, flags=re.IGNORECASE)
    return "?" in rest and len(rest.split()) >= 4


_SAVED_VERB = re.compile(
    r"\b(?:i\s+have|i've|i|we\s+have)\s+(?:now\s+|just\s+|already\s+)?(?:requested|booked|scheduled|saved|"
    r"arranged|registered|submitted|noted|shared|forwarded|passed)\b"
    r"|\b(?:has\s+been|is\s+now)\s+(?:booked|scheduled|saved|arranged|registered|submitted|confirmed|"
    r"requested|noted)\b", re.IGNORECASE)
_CONTACT_WORDS = re.compile(
    r"\b(?:call\s*-?\s*back|callback|call\s+you|contact\s+you|campus\s+visit|visit\s+request|your\s+visit|"
    r"counsell?or|admissions\s+team|your\s+request|your\s+number)\b", re.IGNORECASE)
_CANCEL_CLAIM = re.compile(
    r"\b(?:callback|call\s*-?\s*back|visit|request|booking|appointment)\b[^.!?\n]{0,60}\b(?:cancel(?:l)?ed|removed|withdrawn)\b"
    r"|\b(?:cancel(?:l)?ed|removed|withdrawn)\b[^.!?\n]{0,60}\b(?:callback|call\s*-?\s*back|your\s+(?:visit|request|booking|number|details))\b"
    r"|\b(?:will\s+not|won'?t)\s+(?:be\s+)?(?:call|contact)(?:ed|ing)?\s+you\b"
    r"|\bno\s+one\s+will\s+(?:call|contact)\s+you\b", re.IGNORECASE)
_NEGATED = re.compile(r"\b(?:could\s*n[o']?t|cannot|can'?t|unable|not\s+able|nothing|not\s+been|was\s*n[o']?t|"
                      r"is\s*n[o']?t|no\s+(?:callback|request|visit))\b", re.IGNORECASE)
_CANCEL_ASK = re.compile(r"\b(?:cancel|remove|delete|stop|don'?t|dont|do\s+not|no\s+need|never)\b", re.IGNORECASE)
_NOT_ABOUT_CONTACT = re.compile(r"\b(?:admission|seat|course|fee|fees|refund|hostel|exam)\b", re.IGNORECASE)


def _claims_saved(text: str) -> bool:
    return any(_SAVED_VERB.search(s) and _CONTACT_WORDS.search(s) for s in re.split(r"(?<=[.!?\n])\s*", text))


def _claims_cancelled(text: str) -> bool:
    return any(_CANCEL_CLAIM.search(s) and not _NEGATED.search(s) for s in re.split(r"(?<=[.!?\n])\s*", text))


from .counsellor_format import (  # noqa: E402, F401
    engine_line,
    _FEE_KEYS,
    _FEE_WORDS,
    _SCORE_WORDS,
    _fee_args_from_message,
    _offline_fee_text,
    _select_variation,
    counsellor_verdict,
    format_counsellor_assessment,
)
from .handbook_context import (  # noqa: E402, F401
    _contextual_query,
    _handbook_context,
    _has_word,
    _hybrid_handbook_context,
)



_shown_offline_titles: dict = {}



# v4.17.0: said when every AI key is resting (rate limit) or the model can't be reached. It never guesses an
# answer from the words of the question; it says so, and offers buttons that work without the model.
# Details checked before they are shown (see the streaming loop): amounts, percentages, a person's name with an
# honorific, phone numbers.
_SENSITIVE_DETAIL = re.compile(r"₹|\bRs\.?\s?\d|\b\d[\d,.]*\s?%|\b\d+(?:\.\d+)?\s?LPA\b|"
                               r"(?i:\b(?:tuition|semester|annual|yearly)\s+fee\b)|"
                               r"\b(?:Dr|Prof|Mr|Mrs|Ms|Sri|Smt|Col)\.?\s+[A-Z]|\b\d{3}\s?\d{3}\s?\d{4}\b")
# A Markdown table in an answer (its header separator row, e.g. "|---|---|").
_HAS_MD_TABLE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$", re.MULTILINE)
_LIMIT_REPLY_OPTIONS = wording.options("busy")
# The one way forward is the student's own question (docs/116): it is kept and asked again, never swapped for a menu.
_BUSY_CHIPS = (interaction.TRY_AGAIN,)
_LIMIT_REPLY = _LIMIT_REPLY_OPTIONS[0]


def get_limit_reply(seed_str: str = "") -> str:
    return wording.line("busy", seed=seed_str)[0]





def _is_first_interaction_name_query(message: str) -> bool:
    msg = (message or "").strip().lower()
    if any(k in msg for k in ("hostel", "mess", "food")):
        return False
    if any(k in msg for k in ("fee", "fees", "scholarship", "tuition", "cost", "waiver")):
        return True
    if any(k in msg for k in ("about sru", "about sr university", "tell me about sru", "tell me about sr university",
                              "what is sru", "what is sr university", "know about sru", "know about sr university")):
        return True
    if any(k in msg for k in ("how to apply", "how to join sru", "join sr university",
                              "courses in sru", "programs in sru", "b.tech in sru", "btech in sru")):
        return True
    return False


# Static response templates and catalogues are housed in responses.py (ONE copy: an older, much longer
# duplicate of these texts used to follow here and silently replaced the condensed versions).
from .responses import (
    _SMALL_TALK_CHIPS,
    _PLACEMENT_ASSISTANCE_CHIPS,
    _SPECIAL_CONCESSIONS_TEXT,
    _NEXT_GEN_TECH_TEXT,
    _FEE_TREE_TEXT,
    _BTECH_TREE_TEXT,
    _BTECH_CSE_FEE_TEXT,
    get_btech_cse_fee_text,
    _BTECH_AI_ROBOTICS_FEE_TEXT,
    _BTECH_ECE_FEE_TEXT,
    _BTECH_CORE_FEE_TEXT,
    _MANAGEMENT_FEE_TEXT,
    _AGRICULTURE_FEE_TEXT,
    _COMP_APP_FEE_TEXT,
    _DESIGN_FEE_TEXT,
    _ALL_PROGRAMS_TEXT,
    _HOSTEL_INFO_TEXT,
    _HOSTEL_INFO_CHIPS,
    _HOSTEL_MESS_TEXT,
    _HOSTEL_MESS_CHIPS,
    _HOSTEL_CURFEW_RULES_TEXT,
    _HOSTEL_CURFEW_CHIPS,
    _HOSTEL_SAFETY_TEXT,
    _HOSTEL_SAFETY_CHIPS,
    _HOSTEL_FEE_TEXT,
    _HOSTEL_FEE_CHIPS,
    _COMBINED_HOSTEL_FEE_TEXT,
    _COMBINED_HOSTEL_FEE_CHIPS,
    _CAMPUS_CANTEEN_TEXT,
    _CAMPUS_CANTEEN_CHIPS,
    _ACADEMIC_EVALUATION_TEXT,
    _ACADEMIC_EVALUATION_CHIPS,
    _LAB_FACILITIES_TEXT,
    _LAB_FACILITIES_CHIPS,
    _ADMISSION_GUARANTEE_TEXT,
    _ADMISSION_GUARANTEE_CHIPS,
    _FUTURE_YEAR_FEE_TEXT,
    _FUTURE_YEAR_FEE_CHIPS,
)










# Global and national results stay apart here too (docs/121)
_RANK_LINES = "\n• ".join(rankings.line(key) for key in ("nirf", "the_world", "the_research_quality"))
_ABOUT_SRU_TEXT = f"""### 🎓 About SR University (SRU)

SR University is a multidisciplinary, research-driven institution in Warangal, Telangana, dedicated to innovation, academic excellence, and global readiness:

• **Top Private University of Telangana & AP** (SRU's own description): the first private university in Telangana and AP with **ICAR accreditation** for agricultural programmes.
• {_RANK_LINES}
• **Accreditation**: **NBA Tier-I** for eligible B.Tech programmes (a programme accreditation, not a rank).
• **Placements (university-reported)**: highest packages of **₹51 LPA (Microsoft, 2024)**, **₹46.38 LPA (Amazon, 2025)** and **₹49.30 LPA (ServiceNow, 2026)**, over 1,300 job offers and 150+ recruiters, with placement training for every student. Offers depend on each student's interviews.
• **Global Collaborations**: Tie-ups with **80+ universities** across the US, UK, Australia and Europe for student exchange, semester abroad, and 2+2 dual-degree international pathways.
• **Next-Gen Living & Learning Campus**: A vibrant **170-acre green campus** featuring 15+ advanced research centers, DST-backed **SRiX Technology Business Incubator** (171+ startups, ₹105 crore+ raised by startups), a 4,000-seat mega central dining complex, and modern 24/7 secured hostels."""

_WHY_CHOOSE_SRU_TEXT = f"""### 🌟 Why Choose SR University?

What SR University offers, in verified facts:

• **Top Private University of Telangana & AP** (SRU's own description): one of India's youngest universities with national and global rankings, and the first private university in Telangana and AP with ICAR accreditation.
• {_RANK_LINES}
• **Accreditation**: **NBA Tier-I** for eligible B.Tech programmes (a programme accreditation, not a rank).
• **Placements (university-reported)**: highest packages of **₹51 LPA (Microsoft, 2024)**, **₹46.38 LPA (Amazon, 2025)** and **₹49.30 LPA (ServiceNow, 2026)**, with placement training and 3,500+ internships. Offers depend on each student's interviews.
• **Global Collaborations**: Tie-ups with **80+ international universities** allowing students to study abroad, pursue joint research, or complete international engineering dual degrees.
• **Next-Gen Living & Learning Campus**: A **170-acre campus** with modern AC/Non-AC hostels, 4,000-seat central dining hall, DST-funded **SRiX Startup Incubator** (₹105 crore+ raised by startups), and flexible choice-based credit learning (FFCS)."""

# Overviews written once per conversation (see run_agent): a repeat goes to the model instead.
_OVERVIEW_INTENTS = {
    "NEXT_GEN_TECH_QUERY", "ALL_PROGRAMS_QUERY", "BTECH_PROGRAMS_QUERY", "PROGRAM_AI_ROBOTICS_QUERY",
    "PROGRAM_CSE_QUERY", "PROGRAM_ECE_QUERY", "PROGRAM_CORE_QUERY", "PROGRAM_MANAGEMENT_QUERY",
    "PROGRAM_AGRICULTURE_QUERY", "PROGRAM_COMP_APP_QUERY", "PROGRAM_DESIGN_QUERY", "CAMPUS_CANTEEN_QUERY",
    "ACADEMIC_EVALUATION_QUERY", "LAB_FACILITIES_QUERY",
}
# Aspects answered from the verified facts when the question is otherwise general.
_UNIVERSITY_FACT_ASPECTS = {"rankings", "accreditation", "research", "innovation", "international", "about"}
# A question about a fee, a form, a visit or a call is never answered with university highlights.
_TRANSACTIONAL_WORDS = re.compile(
    r"\b(fee|fees|cost|price|pay|hostel|eligib\w*|cutoff|marks?|percent\w*|apply|application|admission\s+process|"
    r"visit|tour|call|callback|counsell?or|document\w*|deadline|date|hall ticket|exam|scho\w*arship\w*|"
    r"eamcet|eapcet|emcet|emact|jee|neet|sat|cuet|percentile)\b|\d+\s*%|(?<!top )\b\d{3,}\b", re.IGNORECASE)
_BARE_WHY = re.compile(r"^\s*(?:but\s+)?(?:why|how come|why so|why is that)\s*[?!.]*\s*$", re.IGNORECASE)
_NAMES_SRU = re.compile(r"\b(sru|sr university|this (?:college|university)|your (?:college|university))\b", re.IGNORECASE)
_ABOUT_SRU_CHIPS = ["B.Tech CSE fees", "Calculate my scholarship", "Placement record", "Plan a campus visit"]












# "What is my number?", "which number did you save?", "do you have my mobile number?"
_ASKS_OWN_NUMBER = re.compile(
    r"\b(?:what(?:'s|\s+is)|which(?:\s+is)?|tell\s+me|show(?:\s+me)?|do\s+you\s+have|did\s+you\s+save|"
    r"is)\b[^?.!]{0,25}?\bmy\s+(?:mobile\s+|phone\s+|contact\s+|registered\s+)?(?:number|no\.?)(?=\W|$)",
    re.IGNORECASE)


_SWITCH_TO = re.compile(
    r"\b(?:change|switch|move(?:\s+on)?|update|shift|continue|proceed|instead|go\s+back)\b.*?\b(?:to|into|with)\s+(?P<target>.+)$",
    re.IGNORECASE,
)


_CHANGE_ACADEMIC = re.compile(
    r"\b(?:change|update|edit|correct|modify|re-?enter)\b.{0,30}\b(?:academic\s+details|marks?|board|percentage|"
    r"group|stream|scores?|details)\b", re.IGNORECASE)
_FEE_CHART_REQUEST = re.compile(
    r"\b(?:fee\s+chart|fee\s+plan|(?:full|complete|whole|entire|total)\s+fee\s+(?:chart|plan|breakdown|details)|"
    r"prepare\s+(?:my|the|a)\s+(?:full\s+|complete\s+|whole\s+)?fee)\b", re.IGNORECASE)
_AFFIRM = re.compile(r"^\s*(?:yes|yeah|yep|yup|sure|ok(?:ay)?|please|go\s+ahead|do\s+it|prepare\s+it|haa?n?|avunu)\b",
                     re.IGNORECASE)
_DECLINE = re.compile(r"^\s*(?:no|nope|not\s+now|no\s+thanks?|later|skip)\b", re.IGNORECASE)
_FEE_CHART_OFFER = "Shall I prepare your complete fee chart (tuition, scholarship, hostel and other fees) to share?"
_ADD_CONCESSION = re.compile(r"\b(?:add|apply|include|use|deduct|with|in\s+my\s+fee|to\s+my\s+fee)\b", re.IGNORECASE)


# Asks WHAT the eligibility is (not "am I eligible?", "can I join?", which are the check).
_ELIGIBILITY_RULE_Q = re.compile(
    r"^(?!.*\b(?:am\s+i|can\s+i|will\s+i|do\s+i|my\s+(?:marks|percentage|score))\b).*(?:"
    r"\b(?:what|which)\b.{0,25}\b(?:eligibility|cut[- ]?off|minimum\s+(?:marks|percentage)|criteria|requirements?)\b|"
    r"\beligibility\s+(?:criteria|cut[- ]?off|requirements?|rules?)\b|\b(?:and|about)\s+(?:the\s+)?eligibility\b|"
    r"\bminimum\s+(?:marks|percentage)\s+(?:for|required|needed)\b)", re.IGNORECASE)
# A fee question that should evaluate first (see run_agent), and what keeps the standard fee at once instead.
_FEE_STANDARD_ONLY = re.compile(
    fee_intake.STANDARD_CHIP + r"|"
    r"\b(?:just|only|standard|plain|basic)\b.{0,30}\bfees?\b|\bfees?\b.{0,20}\b(?:only|without\s+(?:my\s+)?"
    r"(?:marks|scholarship|details))\b|\bwithout\s+(?:my\s+)?(?:marks|scholarship|details)\b|"
    r"\bfee\s+(?:breakdown|table|chart)\b|\bper\s+sem(?:ester)?\b|\b(?:pay|payment|instal\w*|refund|due|deadline)\b",
    re.IGNORECASE)
_FEE_OTHER_TOPIC = re.compile(r"\b(?:hostel|mess|bus|transport|room|application\s+fee|exam\s+fee|other\s+fees?|"
                              r"4[- ]?years?|four[- ]years?|total\s+course|20\d\d)\b", re.IGNORECASE)
def _open_guided_check(fee_prog, message: str, profile: dict, first_name: str | None) -> dict | None:
    """The first step of the guided eligibility / scholarship check (board first, then stage, then marks out of that
    board's total), exactly as the "Calculate my scholarship" button starts it. None when every detail is known."""
    start = {"counsellor_mode": True, **({"program": fee_prog} if fee_prog else {})}
    step = fee_intake.decide("Calculate my scholarship. " + (message or ""), profile, start, first_name=first_name)
    if not step or step.get("action") != "ask":
        return None
    body = _FEE_STEP_OPENER.sub("", step["text"]).strip()
    if not fee_prog and "branch" in step["text"]:
        body = "Which B.Tech branch are you interested in?"
    elif not fee_prog and not body:
        body = "Which programme are you interested in?"
    # otherwise the step's own question stays (v4.19.1: "UG or PG?" first, then that level's list)
    short = fees.short_name(fee_prog) if fee_prog else ""
    lead = (f"Let's check your eligibility and scholarship for **{short}** step by step."
            if fee_prog else "Let's check your eligibility and scholarship step by step.")
    return {"state": step["state"], "text": f"{lead}\n\n{body}", "cards": step.get("cards") or [],
            "chips": list(step.get("chips") or [])}


_FEE_STEP_OPENER = re.compile(
    r"^(?:(?:Sure|Absolutely|Great)[^!.]*[!.]\s*)?"
    r"(?:Let's work out your scholarship for \*\*[^*]+\*\*(?:, [^.!]+)?\.\s*|"
    r"Let[’']s check your \*\*[^*]+\*\* scholarship\.\s*)?", re.IGNORECASE)


# v4.14.0 (1,000-student test): while the fee steps wait for the board / marks / programme, a question about
# something else ("how are the placements?", "fests in sru", "what is the AC room fee") is answered; it used to get
# the same step question back. The steps stay saved, and the reply offers "Continue my fee estimate".
_SIDE_TOPIC = re.compile(
    r"\b(?:placements?|placments?|packages?|recruit\w*|compan(?:y|ies)|jobs?|hostels?|hostals?|mess|food|canteen|"
    r"rooms?|events?|fests?|festivals?|clubs?|sports?|gym|campus|campas|rank(?:ed|ing|ings)?|nirf|naac|accredit\w*|"
    r"apply|application|admission\s+process|located|location|where\s+is|address|safe\w*|security|curfew|"
    r"in-?time|timings?|cut-?off|refund|courses|programmes|programs|branches|faculty|hod|library|labs?|bus|"
    r"transport|lumina|sparkrill|sparkill|navadhara|swagath\w*|swagatam|hackathons?|worth|fake|better\s+than|"
    r"why\s+(?:sru|should|choose)|life|vibe|culture)\b", re.IGNORECASE)
_STEP_ANSWER = re.compile(
    r"\d|\b(?:state\s+board|board|cbse|icse|isc|ib|igcse|nios|intermediate|inter|12th|10\+2|completed|"
    r"appearing|passed|writing|mpc|bipc|mec|cec|hec|yes|yeah|no|none|skip)\b", re.IGNORECASE)


_GENERAL_SCHOLARSHIP = re.compile(
    r"\b(?:what|which|any|list\s+of|types?\s+of|kinds?\s+of)\s+(?:are\s+the\s+)?(?:merit\s+)?scholarships?\b(?!\s+(?:for\s+me|can\s+i|will\s+i))|"
    r"\b(?:merit\s+)?scholarships?\s+(?:details|available|options|structure|policy|criteria|slabs?)\b|"
    r"\bscholarships?\s+for\s+toppers\b|\bdoes\s+(?:sru|sr\s+university)\s+(?:give|offer|provide)\s+scholarships?\b|"
    r"\btell\s+me\s+about\s+(?:the\s+)?scholarships?\b", re.I)
# "How much fee would I need to pay, and do I get any scholarship?": the student's OWN fee (the evaluation), not
# the general scholarship table (v4.15.0, 2,000-student test).
_OWN_FEE = re.compile(r"\bhow\s+much\b.{0,40}\b(?:i|me|my)\b|\b(?:i|me|my)\b.{0,30}\b(?:pay|payable)\b|"
                      r"\bmy\s+(?:fee|fees|total)\b|\b(?:will|would|do|can)\s+i\s+get\b.{0,20}\bscholarship", re.I)
_SIDE_TURN: contextvars.ContextVar[bool] = contextvars.ContextVar("sru_side_turn", default=False)
_PLACEMENT_Q = re.compile(
    r"\b(?:placements?|placments?|placemnts?|packages?|recruiters?|recruitment|hiring|"
    r"jobs?\s+after|get\s+(?:a\s+)?jobs?|companies\s+(?:come|visit)|highest\s+package|average\s+package)\b", re.I)


def _side_question(message: str, conv_state: dict) -> bool:
    """The fee steps are waiting and this message asks about something else (not an answer to the step)."""
    intake = conv_state.get("fee_intake") or {}
    if intake.get("waiting_for") in (None, "done"):
        return False
    text = (message or "").strip()
    if not text or fee_journey._CONTINUE.search(text) or _STEP_ANSWER.search(text) or _FEE_STANDARD_ONLY.search(text):
        return False
    if _DISCOUNT_ASK.search(text) and (fee_plan.infer_concession(text) or fee_plan.concessions_for_group(text)):
        return True      # "any fee concession for single parent?": that concession is answered first (v4.15.1)
    if fee_intake.is_fee_enquiry(text) and not re.search(r"\b(?:hostel|room|mess|bus|transport)\b", text, re.I):
        return False                                     # a fee question continues the fee steps
    # A programme's own label is an answer, even when it has words like "ICAR Accredited" in brackets (v4.15.0)
    if fees.find_program(text) and re.search(r"\b(?:details?|about|tell\s+me|info(?:rmation)?|explain|overview)\b",
                                             text, re.I) and not fee_intake.is_fee_enquiry(text):
        return True     # "tell me about BBA" / "B.Sc Agriculture details" at any step: answered first (v4.15.1)
    if intake.get("waiting_for") == "program" and fees.find_program(text) \
            and not _SIDE_TOPIC.search(re.sub(r"\([^)]*\)", " ", text)):
        return False
    return bool(_SIDE_TOPIC.search(text))


_intake_open = fee_coordinator.intake_open


def _starts_fee_evaluation(message: str, conv_state: dict) -> bool:
    """A plain fee question ("B.Tech CSE fees", "fee for MBA?") with no evaluation running: evaluate first."""
    from app.services import app_settings
    if app_settings.get("fee_questions") != "evaluate_first":
        return False
    text = message or ""
    if not fee_intake.is_fee_enquiry(text) or _FEE_STANDARD_ONLY.search(fee_intake._PAY_HOW_MUCH.sub(" fee ", text)) \
            or _FEE_OTHER_TOPIC.search(text) \
            or (_GENERAL_SCHOLARSHIP.search(text) and not _OWN_FEE.search(text)):
        return False
    if _FEE_CHART_REQUEST.search(text) or _concession_requested(text) or tools.find_phone(text) \
            or intents.is_callback_request(text):
        return False
    if _fee_overview_question(text):
        return False   # "fees for all branches", "BBA and MBA fees": show the fees, don't start the steps
    if affordability.is_affordability_query(text):
        return False   # "I can't afford the fee": the affordability answer, not the evaluation steps again
    if fee_parts.part_asked(text):
        return False   # "what is the tuition fee?": that part is answered, not the whole evaluation (Dec 2026)
    if _DISCOUNT_ASK.search(text) and (fee_plan.infer_concession(text) or fee_plan.concessions_for_group(text)):
        return False   # "my brother studies at SRU, any discount?": that concession is the answer (v4.15.0)
    intake = conv_state.get("fee_intake") or {}
    evaluation = conv_state.get(fee_journey.KEY) or {}
    if intake.get("waiting_for") not in (None, "done") or (evaluation.get("active") and not evaluation.get("final_shown")):
        return False   # an evaluation is already running: its own steps answer
    return True


_FEE_OVERVIEW = re.compile(
    r"\b(?:all|every|each|different|various)\s+(?:the\s+)?(?:b\.?\s?tech\s+)?(?:branch(?:es)?|programm?es?|programs?|"
    r"courses?|streams?)\b|\bbranch[- ]?wise\b|\bcompar\w*\b|\bvs\.?\b|\bversus\b|\bdifference\b|\bcheape?st\b",
    re.IGNORECASE)


def _turn_fee_result(turn_evidence: list, prefetched_fee: dict | None) -> dict | None:
    """This turn's fee calculation: the model's latest `calculate_fee` result, else the one made before the model."""
    for item in reversed(turn_evidence or []):
        res = item.get("result") if isinstance(item, dict) else None
        if item.get("tool") == "calculate_fee" and isinstance(res, dict) and res.get("status") == "ok":
            return res
    return prefetched_fee


# Tools whose results come from the fee engine (fees.py): a fee answer may quote their amounts.
_FEE_ENGINE_TOOLS = frozenset({"calculate_fee", "compare_programs", "get_special_concessions", "share_fee_estimate",
                               "get_program_info", "list_programs"})


def _earlier_replies(history: list | None) -> str:
    return "\n".join(str(h.get("text") or "") for h in (history or [])[-12:] if isinstance(h, dict) and h.get("role") in ("assistant", "model"))


def _fee_engine_sources(turn_evidence: list, fee_note: str | None = None, cards: list | None = None) -> list:
    """What the fee engine produced this turn: the fee note, fee tool results and the cards. When a fee was
    calculated, the answer's amounts must come from these, never from a handbook passage (Dec 2026 live eval)."""
    out: list = [fee_note or ""]
    out += [item.get("result") for item in turn_evidence or []
            if isinstance(item, dict) and item.get("tool") in _FEE_ENGINE_TOOLS]
    if cards:
        out.append(cards)
    return out


def _fee_overview_question(text: str) -> bool:
    """An overview or several programmes in one fee question: answered with the fees, not an evaluation."""
    if _FEE_OVERVIEW.search(text or ""):
        return True
    parts = [p for p in re.split(r"\band\b|,|&|/|\bor\b", text or "", flags=re.IGNORECASE) if p.strip()]
    named = {fees.find_program(p) for p in parts} - {None}
    return len(named) >= 2


_DISCOUNT_ASK = re.compile(r"\b(?:discounts?|concessions?|reductions?|waivers?|fee\s+relief|less\s+fee|benefits?|"
                           r"offers?|rebate|quota)\b|\bscholarships?\s+(?:for|to)\s+(?:girls?|daughters?|women|"
                           r"sports\w*|athletes?|single\s+parent|orphans?|defen[cs]e|police|army|military|ncc|siblings?|"
                           r"lateral\s+entry|alumni|(?:kids|children|sons?)\s+of)\b|"
                           r"\b(?:girl\s+child|siblings?|army|military|lateral\s+entry|ncc|alumni)\b.{0,30}"
                           r"\b(?:scholarships?|concessions?)\b", re.IGNORECASE)
_CUTOFF_FACT = re.compile(
    r"\bclosing\s+(?:rank|cut[- ]?off|marks?)|\bcut[- ]?off\s+(?:rank|ranks)\b|\brank\s+cut[- ]?off|"
    r"\blast\s+year'?s?\s+(?:closing|cut[- ]?off|ranks?)\b|\b(?:cut[- ]?off|closing)\b.{0,40}\blast\s+year\b",
    re.IGNORECASE)
_CUTOFF_TEXT = (
    "SR University does not publish closing ranks or cut-offs, so I can't give a verified figure: the Admissions "
    f"Office can confirm ({config.ADMISSIONS_PHONE}). Admission depends on meeting the programme's eligibility and on "
    "seat availability. Your EAPCET rank or JEE Main percentile also counts for the merit scholarship, and the best "
    "of your scores applies.")


# v4.15.0: the number of seats is not on the official pages: said plainly, never guessed (2,000-student test).
_SEATS_Q = re.compile(r"\bhow\s+many\s+seats\b|\b(?:number|no\.?)\s+of\s+seats\b|\bseat\s+(?:intake|matrix|count|capacity)\b|"
                      r"\btotal\s+seats\b|\bseats\s+(?:available|are\s+there)\b|\bintake\s+(?:for|in|of)\b", re.IGNORECASE)
_SEATS_TEXT = (
    "We’re waiting for SR University to confirm the seat intake for this programme. "
    "Admission depends on eligibility, merit and seat availability.")


def _concession_requested(message: str):
    """The special concession the student asks to add to their fee ({'label', 'amount'}), or None."""
    if not _ADD_CONCESSION.search(message or "") or not re.search(r"\bfee|concession|discount\b", message or "", re.I):
        return None
    exact = fee_plan.find_concession(message)   # the category picked in the table (its exact fee-card name)
    if exact:
        return exact
    if re.search(r"\d|%|\bmarks?\b|\bboard\b|\bpercent", message or "", re.I):
        return None   # a fee calculation with marks, not a concession request
    words = set(re.findall(r"[a-z]{3,}", (message or "").lower())) - {
        "add", "apply", "include", "use", "with", "fee", "fees", "the", "and", "their", "concession", "discount",
        "my", "for", "students", "student", "children", "child", "from", "deduct"}
    best, score = None, 0
    for c in fees.load_data().get("special_concessions", []):
        label_words = set(re.findall(r"[a-z]{3,}", c["label"].lower()))
        overlap = len(words & label_words)
        if overlap > score:
            best, score = c, overlap
    named = bool(re.search(r"\bconcession|discount\b", message or "", re.I))
    return ({"key": best["key"], "label": best["label"], "amount": best["amount"]}
            if best and (score >= 2 or named) and best.get("selectable", True) else None)


def _switch_target_program(message: str):
    """'change my programme from CSE to ECE' -> btech_ece (the programme after 'to'); None otherwise."""
    m = _SWITCH_TO.search(message or "")
    return fees.find_program(m.group("target")) if m else None


_UG_PROMPT_KEYS = (
    "board", "board_label", "board_key", "academic_stage", "stage_label",
    "raw_marks", "max_marks", "percent", "is_projected", "admission_route",
    "route_label", "eapcet_rank", "jee_percentile", "ib_score", "stream",
    "generic_btech", "degree_interest", "jee_rank",
)


def _prompt_profile(profile: dict | None, conv_state: dict | None = None) -> dict:
    """What the model is told about the student: without the name in a session started afresh,
    and hiding cross-level academic details (10+2 marks during PG turns, degree marks during UG turns)."""
    p = dict(profile or {})
    if p.pop("address_by_name", None) is False and p.get("name"):
        p["name_on_file"] = p.pop("name")      # still known for callbacks; just not used to address them
    active_level = (conv_state or {}).get("active_level")
    if active_level == "pg":
        for k in _UG_PROMPT_KEYS:
            p.pop(k, None)
        if p.get("program_interest") and not fees.is_pg_program(p["program_interest"]):
            p.pop("program_interest", None)
    elif active_level == "ug":
        p.pop("degree_percent", None)
        if p.get("program_interest") and fees.is_pg_program(p["program_interest"]):
            p.pop("program_interest", None)
    p.pop("language", None)  # Response language follows the student's current turn message, not stale history
    return p


def _natural_first_name(profile: dict, history: list) -> str | None:
    """The student's first name when using it now would read naturally: never invented, and not when one of
    the last two replies already used it (so it is not forced into every message). None in a session started
    with "Start afresh" (address_by_name False): the name is on file only for the contact form."""
    return companion.first_name(profile, history)


_USE_SAVED = re.compile(r"^\s*(?:yes,?\s*)?use\s+my\s+saved\s+details\b", re.IGNORECASE)


def _read_academic_form(form: dict, profile: dict) -> tuple[dict, list[str], str | None, str]:
    """Validate a submitted academic details form. Returns (profile updates, problems, programme, mode).
    Every value is checked against the options the form offers; nothing is guessed."""
    updates, problems = {}, []
    mode = "scholarship" if form.get("mode") == "scholarship" else "eligibility"
    program = form.get("program")
    if program not in fees.load_data()["programs"]:
        program = None
    board = journey.board_fields(form.get("board_key"))
    if board:
        updates.update(board)
    else:
        problems.append("select your education board")
    stage = journey.stage_fields(form.get("academic_stage"))
    if stage:
        updates.update(stage)
    else:
        problems.append("select your current academic status")

    def _number(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    raw, total = _number(form.get("raw_marks")), _number(form.get("max_marks"))
    if board.get("board_key") == "ib":
        if raw is not None and 0 < raw <= 45:
            updates.update(ib_score=int(raw), raw_marks=raw, max_marks=45.0, marks_confirmed=True)
        else:
            problems.append("enter your IB Diploma points (out of 45)")
    elif raw is None or total is None or total <= 0 or raw <= 0 or raw > total:
        problems.append("check your marks (they cannot be more than the total)")
    elif total > 2000:
        problems.append("enter a valid maximum marks total up to 2000")
    else:
        updates.update(raw_marks=raw, max_marks=total, percent=round(raw / total * 100, 2), marks_confirmed=True)

    stream = form.get("stream")
    if stream in ("MPC", "BiPC", "MEC"):
        updates["stream"] = stream
    elif form.get("show_stream"):
        problems.append("select your 10+2 / Intermediate group")

    kind, value = form.get("entrance_type"), _number(form.get("entrance_value"))
    if kind in ("tg_eapcet", "ap_eapcet"):
        if value is not None and 1 <= value <= 500000:
            updates.update(admission_route=kind, route_label="TG EAPCET" if kind == "tg_eapcet" else "AP EAPCET",
                           eapcet_rank=int(value), no_entrance=None)
        else:
            problems.append("enter your EAPCET rank (a whole number)")
    elif kind == "jee_main":
        if value is not None and 0 <= value <= 100:
            updates.update(admission_route="jee_main", route_label="JEE Main", jee_percentile=value, no_entrance=None)
        else:
            problems.append("enter your JEE Main percentile (0 to 100)")
    elif kind == "none":
        updates["no_entrance"] = True
    return updates, problems, program, mode


# -------------------------------------------------------------------- the agent ----
def _is_mock_or_test_client(cl) -> bool:
    return cl is not None and type(cl).__name__ in (
        "DummyClient", "Recorder", "MockClient", "MockAgentClient", "ScriptedClient",
        "FakeClient", "StreamingClient", "FallbackClient", "KeyClient", "QuotaClient"
    )


def _one_question(message: str, profile: dict) -> bool:
    """True when a single-topic answer may take this message: it is not several questions (those are answered part
    by part by compound.plan, or by the model with the list of parts: v4.15.1)."""
    return compound.plan(message, profile) is None and not compound.model_note(message)


async def _resolve_sub_query(sub_q: str, topic: str, session_id: str) -> tuple[str, list, list]:
    """One part of a multi-question message, answered from verified content: (text, cards, chips).
    `topic` comes from compound.plan, which only plans topics this function can answer."""
    cards: list = []
    if topic == "cse_vs_aiml":
        return responses._CSE_VS_AIML_TEXT, cards, list(responses._CSE_VS_AIML_CHIPS)
    if topic == "why_sru":
        # v4.15.1: from the verified facts registry (not the long static text), and exactly the number asked for
        n = compound.asked_count(sub_q)
        picked = fact_service.retrieve("why choose sru", k=n or 3,
                                       aspects=["rankings", "placements", "accreditation", "campus", "research"])
        bullets = [f"{i}. {(f.metadata or {}).get('short', '').strip()}" for i, f in enumerate(picked[:n or 3], 1)
                   if (f.metadata or {}).get("short")]
        if bullets:
            head = f"**{len(bullets)} reasons to choose SRU:**" if n else "**Why students choose SRU:**"
            return head + "\n\n" + "\n".join(bullets), cards, list(_ABOUT_SRU_CHIPS)
        return _WHY_CHOOSE_SRU_TEXT, cards, list(_ABOUT_SRU_CHIPS)
    if topic == "about_sru":
        return _ABOUT_SRU_TEXT, cards, list(_ABOUT_SRU_CHIPS)
    if topic == "hostel_curfew":
        return responses._HOSTEL_CURFEW_RULES_TEXT, cards, list(_HOSTEL_CURFEW_CHIPS)
    if topic == "hostel_mess":
        return responses._HOSTEL_MESS_TEXT, cards, list(_HOSTEL_MESS_CHIPS)
    if topic == "hostel_fee":
        from app.services.card_service import HOSTEL_FEE_CARD
        return responses._HOSTEL_FEE_TEXT, [HOSTEL_FEE_CARD], list(_HOSTEL_FEE_CHIPS)
    if topic == "hostel_safety":
        return responses._HOSTEL_SAFETY_TEXT, cards, list(_HOSTEL_SAFETY_CHIPS)
    if topic == "hostel_info":
        from app.services.card_service import HOSTEL_FACILITIES_CARD
        return responses.get_hostel_info_text(session_id, sub_q), [HOSTEL_FACILITIES_CARD], list(_HOSTEL_INFO_CHIPS)
    if topic == "fees":  # B.Tech CSE (named or already chosen): compound.plan never plans another programme here
        cse_prog = fee_flow.SCHOOLS_DATA[0]["programs"]["ug"][0]
        spec = fee_flow.detect_specialization(sub_q, cse_prog)
        fee_card = fee_flow.build_detailed_fee_card(cse_prog, fee_flow.SCHOOLS_DATA[0], config.ADMISSION_YEAR, spec=spec, user_text=sub_q)
        text = get_btech_cse_fee_text(specialization=spec, user_msg=sub_q)
        return text, [fee_card], ["Calculate my scholarship", "Hostel details", "How do I apply?"]
    if topic == "fees_ask":
        return compound.FEES_ASK_TEXT, cards, list(compound.FEES_ASK_CHIPS)
    if topic == "placements":
        return responses.placement_assistance(), cards, list(responses._PLACEMENT_ASSISTANCE_CHIPS)
    if topic == "scholarships":
        return compound.scholarship_overview_text(), cards, list(responses._SCHOLARSHIP_CRITERIA_CHIPS)
    if topic == "qf":          # v4.15.1: an exact answer from the fee card or the handbook
        from . import quick_facts
        qa = quick_facts.answer(sub_q)
        return (qa.text, cards, list(qa.chips)) if qa else ("", cards, [])
    if topic.startswith("campus:"):
        ans = campus_life.answer(topic.split(":", 1)[1], sub_q)
        return ans.text, list(getattr(ans, "cards", None) or []), list(getattr(ans, "chips", None) or [])
    return "", cards, []


# ---- Marks: the latest value always wins (v4.15.0) ------------------------------------------------------------
# A student who gives or corrects their marks ("No, my actual marks are 671 out of 1000", "not 92, I got 82
# percent") must have that value used at once, everywhere: the profile, the fee steps (fee_intake) and every
# calculation after. Done once, at the start of the turn, before any workflow reads the marks; a stale value
# (old raw marks next to a new percentage) is removed, not left beside it. The reply then confirms the update.
_MARKS_NOTE: contextvars.ContextVar[str] = contextvars.ContextVar("sru_marks_note", default="")
# "Don't call me, just tell me the timings": the line about the call, added after the answer to the rest
_CALL_NOTE: contextvars.ContextVar[str] = contextvars.ContextVar("sru_call_note", default="")
_DO_YOU_HAVE = re.compile(r"^\W*(?:do\s+you\s+(?:have|offer)|is\s+there|does\s+(?:sru|sr\s+university)\s+(?:have|offer)|"
                          r"is\s+\S+(?:\s+\S+)?\s+(?:available|offered))\b", re.IGNORECASE)
_CORRECTION_LEAD = re.compile(r"^\W*(?:no|nope|nah|nahi|nahin|kaadu|ledu|not|wrong|sorry|actually|wait|oops|galti)\b|"
                              r"\b(?:wrong|mistake|correct\s+marks|actual\s+marks|real\s+marks|galti|sorry)\b",
                              re.IGNORECASE)
_MARKS_WORDS = re.compile(r"\b(?:marks?|percent(?:age)?|scored?|got|out\s+of|cgpa|gpa|aggregate)\b|%|\d\s*/\s*\d", re.I)


def _marks_text(raw, mx, pct) -> str:
    if raw is not None and mx and float(mx) > 100:
        return f"{fees_num(raw)}/{fees_num(mx)} ({fees_num(pct)}%)" if pct is not None else f"{fees_num(raw)}/{fees_num(mx)}"
    return f"{fees_num(pct)}%" if pct is not None else f"{fees_num(raw)} marks"


def fees_num(v) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return str(int(f)) if f == int(f) else f"{f:.2f}".rstrip("0").rstrip(".")


def _known_without_the_model(message: str, history: list, guide) -> tuple[str, list[str], list[dict]] | None:
    """(text, buttons, sources) when the model can't be reached and the answer to exactly this is on record: what this
    chat already answered, or the one hostel detail that was asked about. A broad question waits for the model."""
    turn = language_turn.current()
    if turn is not None and not turn.is_english:
        return None
    if before := conversation.answered_before(message, history):
        return before, [], []
    from . import campus_guide
    if guide and guide.topic == "hostel" and campus_guide.names_detail(message) and (
            summary := campus_guide.guide_summary(guide, message)):
        # Only the detail itself: the offer to compare rooms belongs to the model's answer.
        return summary.split(" Would you like")[0], ["Mess timings", "Hostel in-time rules"], list(campus_guide.RESIDENCE_SOURCE)
    return None


def _last_reply(history: list) -> str:
    return next((str(h.get("text") or "") for h in reversed(history or []) if h.get("role") in ("model", "assistant")), "")


async def _sync_marks(message: str, session_id: str, conversation_id, profile: dict, conv_state: dict,
                      last_reply: str = "") -> dict:
    """Read marks given in this message and make them the only marks on file (see above). Returns the profile."""
    _MARKS_NOTE.set("")
    message = fee_intake.without_award_rates(message or "")
    d = fee_intake.parse_details(message or "")
    on_file = {**profile, **{k: v for k, v in (conv_state.get("fee_intake") or {}).items() if v is not None}}
    fixed = {} if on_file.get("degree_percent") is not None else fee_intake.corrected_score(
        message, on_file, expected=bool(re.search(r"\bestimate", last_reply, re.I) and re.search(r"\d\s*%", last_reply)))
    if fixed:   # "Sorry, 895.": the number replaces the score on file, whatever step is open
        d = {k: v for k, v in d.items() if k not in ("raw_marks", "max_marks", "percent", "eapcet_rank", "jee_percentile", "jee_rank")}
        d.update(fixed)
    new_raw, new_max, new_pct = d.get("raw_marks"), d.get("max_marks"), d.get("percent")
    if (new_raw is None and new_pct is None) or d.get("jee_percentile") is not None or d.get("eapcet_rank") is not None:
        return profile
    intake = dict(conv_state.get("fee_intake") or {})
    waiting_marks = intake.get("waiting_for") in ("marks", "marks_max", "percent", "degree_percent")
    if not (fixed or _MARKS_WORDS.search(message or "") or waiting_marks):
        return profile
    if not fixed and fee_intake._marks_problem(message, d, None, {**profile, **intake}, intake.get("waiting_for") or "marks"):
        return profile                                    # marks that can't be right are never saved
    explicit_prog = fees.find_program(str(d.get("program") or ""))
    intake_prog = fees.find_program(str(intake.get("program") or ""))
    active_level = conv_state.get("active_level") or fees.said_study_level(message)
    fallback_prog = conv_state.get("active_program") or profile.get("program_interest") or ""
    if active_level and fallback_prog and fees.program_level(str(fallback_prog)) != active_level:
        fallback_prog = ""
    target_prog = explicit_prog or intake_prog or fees.find_program(str(fallback_prog))
    is_pg_marks = bool(
        intake.get("waiting_for") == "degree_percent"
        or (
            not re.search(r"\b(?:10\s*\+\s*2|12th|inter(?:mediate)?|board|cbse|icse|tsbie|bieap)\b",
                          message or "", re.I)
            and new_raw is None
            and not any(d.get(k) for k in ("board", "academic_stage"))
            and (
                (target_prog and fee_intake._program_level(target_prog) == "pg")
                or (not target_prog and active_level == "pg")
            )
        )
    )
    old_raw = intake.get("raw_marks", profile.get("raw_marks"))
    old_pct = intake.get("percent", profile.get("percent"))
    old_deg = intake.get("degree_percent", profile.get("degree_percent"))
    old_max = intake.get("max_marks") or profile.get("max_marks")
    board = d.get("board_key") or intake.get("board_key") or profile.get("board_key")
    stage = d.get("academic_stage") or intake.get("academic_stage") or profile.get("academic_stage")
    fields: dict = {}
    clear: list = []
    if is_pg_marks and new_raw is None:
        fields["degree_percent"] = float(new_pct)
    elif new_raw is None:                                 # a percentage (or CGPA) only: no raw marks any more
        fields["percent"] = float(new_pct)
        clear = ["raw_marks", "max_marks", "pending_raw_marks"]
    else:
        new_raw = float(new_raw)
        mx = new_max
        if not mx and old_max and new_raw <= float(old_max):
            mx = old_max
        if not mx and board:
            board_max = fee_intake.get_max_marks(board, stage or "completed")
            mx = board_max if board_max and new_raw <= board_max else None
        mx = mx or fee_intake.certain_total(new_raw, message)
        fields["raw_marks"] = new_raw
        if mx:
            fields["max_marks"] = float(mx)
            fields["percent"] = float(new_pct) if new_pct is not None else round(new_raw / float(mx) * 100, 2)
        else:
            clear = ["percent", "max_marks"]               # unknown total: the old percentage must not stay
    if is_pg_marks and new_raw is None:
        if fields.get("degree_percent") == old_deg:
            return profile
    elif fields.get("raw_marks") == old_raw and fields.get("percent", old_pct) == old_pct:
        if _CORRECTION_LEAD.match(message or "") and (old_raw is not None or old_pct is not None):
            # "No, my marks are 50%" with the same marks: confirmed (and the "No" is not an answer to the step)
            _MARKS_NOTE.set(_marks_text(old_raw if fields.get("raw_marks") is not None else None,
                                        intake.get("max_marks") or profile.get("max_marks"),
                                        fields.get("percent", old_pct)))
        return profile                                    # the same marks again: nothing changes
    profile = await memory.update_profile(session_id, **fields)
    if clear:
        profile = await memory.remove_profile_keys(session_id, *clear)
    if intake:
        intake.update(fields)
        for k in clear:
            intake.pop(k, None)
        intake.pop("needs_marks_confirmation", None)
        conv_state["fee_intake"] = intake
        await memory.update_conversation_state(session_id, conversation_id, fee_intake=intake)
    prior_val = old_deg if (is_pg_marks and new_raw is None) else (old_raw if old_raw is not None else old_pct)
    # "90%" after "What percentage is 450 marks?" completes the same marks. It corrects nothing.
    completes = old_raw is not None and old_pct is None and not old_max and (new_raw is None or float(new_raw) == float(old_raw))
    if prior_val is not None and not completes:           # a correction (not the first marks): confirm it
        conv_state["marks_before"] = _marks_text(old_raw, old_max, old_pct) if old_pct is not None else None
        await memory.update_conversation_state(session_id, conversation_id, marks_before=conv_state["marks_before"])
        _MARKS_NOTE.set(_marks_text(
            fields.get("raw_marks"),
            fields.get("max_marks"),
            fields.get("degree_percent") if (is_pg_marks and new_raw is None) else fields.get("percent"),
        ))
    return profile


_PROGRAM_BOUND_TOPICS = frozenset({"fee", "fee_personal", "scholarship", "eligibility", "programs", "btech", "next_gen"})


def _switch_target_level(message: str) -> str | None:
    """Return 'ug' or 'pg' when a transition phrase ('continue to pg', 'switch to ug') names a study level."""
    if fee_journey._CONTINUE.search(message or ""):
        return None
    m = _SWITCH_TO.search(message or "")
    return fees.said_study_level(m.group("target")) if m else None


_ADMISSION_INTENT_RE = re.compile(
    r"\b(?:want\s+to\s+join|join\s+(?:sru|sr\s+university)|looking\s+for\s+admission|take\s+admission|"
    r"admission\s+(?:in|for|to)|enroll|apply(?:ing)?\s+(?:for|to)|interested\s+in\s+(?:joining|studying|taking|pursuing|"
    r"b\.?\s?tech|m\.?\s?tech|bba|mba|bca|mca|b\.?\s?com|b\.?\s?des|b\.?\s?sc|m\.?\s?sc|agri\w*)|"
    r"want\s+to\s+(?:study|do|pursue|take)|i'?ll\s+go\s+with|let'?s\s+go\s+with|how\s+(?:do\s+i|to)\s+join)\b",
    re.IGNORECASE,
)

_NARROW_NON_TARGET_RE = re.compile(
    r"\b(?:fees?|tuition|cost|how\s+much|per\s+sem\w*|scholarship\w*|waiver|slab\w*|"
    r"eligib\w*|qualif\w*|minimum\s+marks?|"
    r"vs\.?|v/s|versus|compare|comparison|difference\s+between|which\s+is\s+better|cheaper|"
    r"faculty|faculties|professors?|lecturers?|hod|dean|head\s+of|"
    r"hostels?|mess|warden|curfew|bus|buses|transport|"
    r"placements?|package|lpa|ctc|recruiters?|"
    r"visit|tour|videos?|youtube|cancel|withdraw|change\s+my\s+(?:number|name)|"
    r"syllabus|curriculum|subjects?|credits?|programme\s+structure|program\s+structure|cut-?offs?|closing\s+rank|seats?)\b",
    re.IGNORECASE,
)


_PROGRAMME_QUESTION_RE = re.compile(
    r"\?|^\W*(?:tell|what|whats|how|why|which|who|where|when|is|are|does|do|can|could|explain|describe|details?|"
    r"info|about|give|show|any|list)\b", re.I)


# Dec 2026 (real chats): "naku cse lo join kavali kani na inter marks 450", "can my daughter join btech with 58%",
# "what is the eligibility to join cse" were answered from memory: "50% for B.Tech CSE" (it is 55%), and once
# "alternative pathways and exceptions" below the minimum. The eligibility engine is now run before the model.
_ELIGIBILITY_ASK_RE = re.compile(
    r"\beligi\w*|\beligable\b|\bcan\s+(?:i|she|he|my\s+\w+|we)\s+(?:join|get|apply|take)\b|\bcut\s*-?\s*off\b|"
    r"\bminimum\s+(?:marks|percentage|percent|%|aggregate)|\bqualif(?:y|ies|ied)\b|\benough\s+(?:marks|for)\b|"
    r"\bpossible\s+(?:for\s+(?:me|us|him|her|my\s+\w+)|with\s+(?:my|his|her|this|these|\d+))\b|"
    r"\bjoin\s+(?:avv?a?\w*|kavali|cheyy?\w*)|\bseat\s+(?:confirm|vast\w*|dorak\w*)|\bam\s+i\s+able\s+to\s+join\b",
    re.I)


async def _eligibility_note(message: str, named_prog: str | None, conv_state: dict, ctx: dict) -> str | None:
    """The eligibility engine's answer for an eligibility question, for the prompt (never the model's memory)."""
    if not (_ELIGIBILITY_ASK_RE.search(message or "") or re.search(
            r"\b(?:what|which)\s+(?:can .+ study|courses?|programmes?|options?)\b", message, re.I)):
        return None
    prog = named_prog or conv_state.get("active_program")
    if not prog and fees._is_generic_btech(message or ""):
        return ("ELIGIBILITY RULES (2027-28 fee card; answer from these, never another minimum):\n"
                + eligibility.overview_text()
                + "\nB.Tech minimums differ by branch: ask which branch (one question) before judging their marks.")
    guidance = eligibility.guidance(message, ctx.get("profile") or {}, prog, conv_state.get("active_level"))
    if guidance:
        ctx["eligibility_guidance"] = guidance
        return (f"ELIGIBILITY ALREADY CHECKED ({config.ADMISSION_YEAR} fee card). Answer from these criteria "
                "and relevant options. Separate subject matches from marks alone:\n" + guidance)
    if not prog:
        return None
    # "My daughter got 870 marks in Intermediate": that can only be out of 1,000, so the check runs with 87%.
    raw_said = fee_intake.parse_details(message or "").get("raw_marks")
    total_said = fee_intake.certain_total(raw_said, message) if raw_said else None
    score = {"percent": round(float(raw_said) / total_said * 100, 2)} if total_said else {}
    try:
        res = await tools.run_tool("check_eligibility", {"program": fees.clean_program_name(prog), **score}, ctx)
    except Exception:
        log.exception("eligibility pre-check skipped")
        return None
    if not isinstance(res, dict) or res.get("status") not in ("ok", "need_marks"):
        return None
    if res.get("status") == "need_marks":
        # "na inter marks 450" ... next message "1000 ki nenu eligible kada?": the total came in a later message.
        p = ctx.get("profile") or {}
        raw = p.get("raw_marks") or p.get("pending_raw_marks")
        totals = [int(n) for n in re.findall(r"(?<![\d.])(\d{3,4})(?![\d.%])", message or "")]
        try:
            total = next((n for n in totals if raw and float(raw) < n <= 1200), None) if not p.get("max_marks") else None
            if total:
                pct = round(float(raw) * 100.0 / total, 2)
                again = fees.check_eligibility(fees.clean_program_name(prog), pct, stream=p.get("stream"))
                if isinstance(again, dict) and again.get("status") == "ok":
                    res = {**again, "marks_used": f"{float(raw):g} out of {total}"}
        except (TypeError, ValueError):
            pass
    keep = {k: v for k, v in res.items() if not str(k).startswith("_")}
    return ("ELIGIBILITY ALREADY CHECKED FOR THIS MESSAGE (check_eligibility result from the 2027-28 fee card). "
            "Answer from it: give this minimum, never another figure, and never promise exceptions or a management "
            "quota below it (other SRU programmes whose minimum they meet may be suggested). If status is need_marks, "
            "give the minimum and ask what percentage they scored; never ask for the total or maximum marks:\n" + json.dumps(keep, ensure_ascii=False, default=str)[:1500])


def _programme_fit_note(message: str, named_prog: str | None) -> str | None:
    """When the student pairs a branch with a specialisation it does not offer ("EEE robotics")."""
    miss = fees.specialisation_not_offered(named_prog, message)
    if not miss:
        return None
    spec, others = miss
    offered = ", ".join(fees.specialisations(named_prog)) or "none listed"
    return (f"- PROGRAMME CHECK (2027-28 fee card): {fees.short_name(named_prog)} does NOT list {spec} as a "
            f"specialisation (its specialisations: {offered}). {spec} is listed under: {', '.join(others) or 'none'}. "
            f"Say this plainly and offer those options; never confirm {fees.short_name(named_prog)} with {spec}.")


def _has_admission_intent(message: str) -> bool:
    # "Will you recommend me to join SRU?" is a student still deciding: answered, not given the Apply card.
    return bool(_ADMISSION_INTENT_RE.search(message or "")) and not fact_service.is_join_decision(message)


def _is_target_capture_turn(
    message: str,
    named_prog: str | None,
    conv_state: dict | None,
    specs: list | None = None,
) -> bool:
    """True when a student locks in a target programme for admission capture without disrupting narrow side topics."""
    if not named_prog or named_prog not in fees.load_data()["programs"] or specs:
        return False
    st = conv_state or {}
    if st.get("target_channels_for") == named_prog:
        return False
    msg = (message or "").strip()
    if _NARROW_NON_TARGET_RE.search(msg):
        return False
    # Only a student who said they want to join is choosing a programme to apply for. A bare programme name
    # ("Cse", "MBA") from a student who is exploring means "tell me about it": answered about the programme,
    # never "Secure your seat" with Apply / WhatsApp cards (Dec 2026 widget chat: "Cse" typed after the programme
    # list got the admissions push; tapping the same programme did not).
    return bool(st.get("admission_intent") or _has_admission_intent(msg))


async def _sync_conversation_scope(
    message: str,
    session_id: str,
    conversation_id,
    profile: dict,
    conv_state: dict,
    source: str | None = None,
) -> dict:
    """Keep active study level, active programme, and open flows coherent across topic/level transitions."""
    msg = message or ""
    from . import comparisons

    comp_pair = comparisons.extract_targets(msg)
    switch_prog = _switch_target_program(msg)
    # "M.Sc Physics" is not on the card: it must not lock the chat to M.Sc (13 Dec 2026)
    named_prog = None if (comp_pair or programme_catalogue.not_on_card(msg)) else (switch_prog or fees.find_program(msg))
    msg_level = _switch_target_level(msg) or fees.said_study_level(msg)
    if comp_pair:
        lvl_a, lvl_b = fees.program_level(comp_pair[0]["key"]), fees.program_level(comp_pair[1]["key"])
        target_level = lvl_a if (lvl_a and lvl_a == lvl_b) else msg_level
    else:
        target_level = fees.program_level(named_prog) if named_prog else msg_level
    if not target_level:
        return profile

    intake = dict(conv_state.get("fee_intake") or {})
    ev = conv_state.get(fee_journey.KEY) or {}
    dlg = dict(conv_state.get("dialogue") or {})
    cur_prog = fees.find_program(str(
        conv_state.get("active_program")
        or intake.get("program")
        or (ev.get("program") if isinstance(ev, dict) else None)
        or dlg.get("program")
        or profile.get("program_interest")
        or ""
    ))
    cur_level = conv_state.get("active_level") or fees.program_level(cur_prog)
    level_changed = bool(cur_level and target_level != cur_level)
    stale_prog_conflict = bool(
        not named_prog
        and (
            (conv_state.get("active_program") and fees.program_level(conv_state.get("active_program")) != target_level)
            or (profile.get("program_interest") and fees.program_level(profile.get("program_interest")) != target_level)
        )
    )

    state_upd: dict = {}
    if conv_state.get("active_level") != target_level:
        state_upd["active_level"] = target_level

    waiting_prog_picker = bool(
        intake.get("waiting_for") == "program" or dlg.get("step") == "explore_level"
    )

    if not named_prog and (level_changed or stale_prog_conflict):
        state_upd.update({
            "active_program": None,
            "fee_flow_prog": None,
            "fee_tree_step": None,
            "offer": None,
            "pending_concession": None,
            "selected_concession": None,
            "target_channels_for": None,
            "last_fee_args": None,
            "last_tools": [],
            fee_journey.KEY: None,
        })
        if waiting_prog_picker:
            if intake:
                intake.pop("program", None)
                intake["level_choice"] = target_level
                state_upd["fee_intake"] = intake
            if dlg:
                dlg.pop("program", None)
                dlg["level"] = target_level
                state_upd["dialogue"] = dlg
        else:
            state_upd["fee_intake"] = None
            new_dlg = {"level": target_level}
            if dlg.get("asked_topics"):
                new_dlg["asked_topics"] = dlg["asked_topics"]
            state_upd["dialogue"] = new_dlg
        if conv_state.get("active_topic") in _PROGRAM_BOUND_TOPICS or not conv_state.get("active_topic"):
            state_upd["active_topic"] = "programs"
        if profile.get("program_interest"):
            profile = await memory.remove_profile_keys(session_id, "program_interest")
    elif named_prog and (level_changed or switch_prog):
        state_upd["active_program"] = named_prog
        if level_changed:
            state_upd.update({
                fee_journey.KEY: None,
                "last_fee_args": None,
                "fee_flow_prog": named_prog,
                "fee_tree_step": None,
                "offer": None,
                "pending_concession": None,
                "last_tools": [],
            })
            if intake and not (source != "typed" and intake.get("waiting_for") not in (None, "done")):
                state_upd["fee_intake"] = None
            if dlg:
                state_upd["dialogue"] = {
                    **({"asked_topics": dlg["asked_topics"]} if dlg.get("asked_topics") else {}),
                    "program": named_prog,
                    "level": target_level,
                }
        if profile.get("program_interest") != named_prog:
            profile = await memory.update_profile(session_id, program_interest=named_prog)

    if named_prog and not comp_pair:
        picked = fees.named_specialisation(named_prog, msg)
        if picked:
            state_upd["active_spec"] = {"program": named_prog, "name": picked}
        elif named_prog != (conv_state.get("active_spec") or {}).get("program") or re.search(r"\b(?:core|general|plain|without speciali[sz]ation)\b", msg, re.I):
            state_upd["active_spec"] = None
    elif level_changed and not comp_pair:
        state_upd["active_spec"] = None
    if state_upd:
        conv_state.update(state_upd)
        await memory.update_conversation_state(session_id, conversation_id, **state_upd)
    return profile


# v4.15.0 (2,000-student test): the misspellings students type most, read as the word they meant, so "hostal fees?"
# is about the hostel (it started a programme fee evaluation) and "eligiblity" finds the eligibility rule.
_TYPOS = [(re.compile(p, re.IGNORECASE), w) for p, w in (
    (r"\bhost(?:a|e)?ls?\b(?<!\bhostels)(?<!\bhostel)", "hostel"), (r"\bhostle?s?\b", "hostel"),
    (r"\bfe(?:es?s|ez|ss)\b", "fees"), (r"\bplac(?:e)?m(?:e|a)?nt(s)?\b", r"placement\1"),
    (r"\beligi?bi?li?ty\b", "eligibility"),
    (r"\bfirness\b", "fitness"), (r"\bvechicles\b", "vehicles"), (r"\bdetials\b", "details"),
    (r"\bavailble\b", "available"), (r"\beligible criteria\b", "eligibility criteria"),
    (r"\bcampas\b", "campus"), (r"^\W*fes\W*$", "fees"), (r"\bhstel\b|\bhostl\b", "hostel"),
    (r"\bpl[ae]?cm(?:e)?nts?\b|\bplcmnt\w*", "placement"), (r"\badmsn\b|\badmisn\b", "admission"),
    (r"\bs[ck]h?[aeo]{0,2}l+[aeo]{0,2}rs?h?[ie]?p(s)?\b", r"scholarship\1"), (r"\bevnts\b", "events"), (r"\badmi?s+ion\b", "admission"),
    (r"\bcolle?a?ge\b", "college"), (r"\bcoures?\b|\bcorse\b", "course"))]


# 1 Jan 2027: Buddy gives SRU's full form, so students use it. Every rule knows the university as "SR University".
_FULL_NAME = re.compile(r"\bsr(?:i|ee)\s+raj[ea]sh?wara?\s+university\b", re.IGNORECASE)
_ABOUT_THE_NAME = re.compile(r"\b(?:names?|named|called|full\s*form|stands?|mean\w*|same|different|difference|short|abbreviation|sru|"
                             r"sr\s+university)\b", re.IGNORECASE)


def _fix_typos(message: str) -> str:
    out = message if _ABOUT_THE_NAME.search(message) else _FULL_NAME.sub("SR University", message)
    for rx, word in _TYPOS:
        out = rx.sub(word, out)
    return out


_BARE_NUMBER = re.compile(r"^\s*\d{1,6}(?:[.,]\d+)?\s*(?:%|percent|/\s*\d{2,4}|out\s+of\s+\d{2,4})?\s*$",
                          re.IGNORECASE)
_DATE_WORDS = re.compile(r"\d|\b(?:today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|jan|feb|"
                         r"mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.IGNORECASE)
_ASKS_SOMETHING = re.compile(r"\?|^\W*(?:what|how|which|why|when|where|who|is|are|do|does|can|could|will|should|"
                             r"tell|explain)\b", re.IGNORECASE)


def _names_a_concession(text: str) -> bool:
    """A short reply that describes one fee-card category ("Only girl child from Telangana", "SR Junior College
    student"): the 12 Dec 2026 card's labels are long, so typed answers rarely match them exactly. A question about a
    category ("what documents for the girl child concession?") is a question, not a choice."""
    if not text or _ASKS_SOMETHING.search(text) or len(text.split()) > 9:
        return False
    return bool(fee_plan.infer_concession(text))


def _answers_open_step(message: str, conv_state: dict) -> str | None:
    """Which open step this message answers, or None (v4.17.1).

    The message must give what that step asked for, read by the step's own parser (a board, a stage, marks, a
    stream, a rank, a programme, a room, a concession, yes / no, a name or phone number). Its length or punctuation
    decides nothing: "placement record" while the board is asked answers nothing, so the model takes it and the
    step stays open (its "continue" chip brings the student back)."""
    text = (message or "").strip()
    if not text:
        return None
    try:
        d = fee_intake.parse_details(text) or {}
    except Exception:
        d = {}
    program = fees.find_program(text)
    yes_no = bool(_AFFIRM.match(text) or _DECLINE.match(text) or fee_journey._YES.match(text)
                  or fee_journey._NO.match(text))
    number = bool(_BARE_NUMBER.match(text))
    marks = number or any(d.get(k) is not None for k in ("raw_marks", "percent", "max_marks"))
    entrance = any(d.get(k) is not None for k in ("eapcet_rank", "jee_percentile", "no_entrance", "admission_route"))
    wants = {
        "board": bool(d.get("board") or d.get("board_key")),
        "stage": bool(d.get("academic_stage") or fee_intake._NOT_FINISHED.search(text)),
        "marks": marks, "percent": marks, "marks_max": marks, "degree_percent": marks, "total": marks,
        "stream": bool(d.get("stream") or eligibility.parse_stream(text)),
        "rank": entrance or number or yes_no or bool(fee_intake._NO_SCORE_YET.search(text)),
        "ib": d.get("ib_score") is not None or number,
        "route": entrance or fee_intake.names_no_entrance(text),
        "program": bool(program or fee_intake.said_level(text)), "branch": bool(program), "confirm_details": yes_no or bool(d),
    }
    intake = conv_state.get("fee_intake") or {}
    waiting = intake.get("waiting_for")
    if waiting and waiting not in ("done",):
        if waiting == "form" or wants.get(waiting) or (waiting not in wants and (bool(d) or yes_no)):
            return f"fee_step:{waiting}"
    fee_eval = conv_state.get(fee_journey.KEY) or {}
    aw = fee_eval.get("awaiting") if fee_eval.get("active") and not fee_eval.get("final_shown") else None
    if aw:
        ok = {"program": bool(program),
              "concession": bool(fee_plan.find_concession(text)) or yes_no or _names_a_concession(text),
              "proof": yes_no or bool(fee_journey._PROOF_READY.match(text)),
              "hostel": bool(fee_journey._read_hostel(text)) or yes_no or bool(re.fullmatch(
                  r"(?:i (?:need|want) )?(?:a )?(?:campus )?hostel(?: accommodation)?|i(?:['’]ll| will) manage", text, re.I)),
              "transport": fee_journey.transport_choice(text) is not None,
              "entrance": bool(fee_journey._read_entrance(text, aw)) or entrance or yes_no,
              "eapcet_value": number, "jee_value": number,
              "scholarship_steps": bool(d) or bool(program)}.get(aw, yes_no)
        if ok:
            return f"fee_evaluation:{aw}"
    if conv_state.get("pending_action") or conv_state.get("gate_pending") or conv_state.get("awaiting_name"):
        if tools.find_phone(text) or yes_no or intents.extract_name(text, bare_ok=True):
            return "contact_details"
    if conv_state.get("offer") and (yes_no or (conv_state.get("offer") == "fee_chart_program" and program)):
        return "offer"
    if conv_state.get("pending_concession") and program:
        return "concession_programme"
    if (conv_state.get("awaiting_date_confirmation") or conv_state.get("pending_visit_date")) \
            and (yes_no or _DATE_WORDS.search(text)):
        return "visit_date"
    if (conv_state.get("fee_flow_state") in ("awaiting_school_selection", "awaiting_course_selection")
            or conv_state.get("fee_tree_step")) and program:
        return "fee_browser"
    flow = conv_state.get("affordability_flow") or {}
    if isinstance(flow, dict) and flow.get("step"):
        if (flow["step"] == "awaiting_academics" and (marks or program)) or \
                (flow["step"] == "awaiting_concession" and (fee_plan.find_concession(text) or yes_no
                                                            or _names_a_concession(text))):
            return "affordability"
    dlg = conv_state.get("dialogue") or {}
    step = dlg.get("step")
    if step:
        if step in wants and wants[step]:
            return f"journey:{step}"
        if step in ("topic_aspect", "program_aspect"):
            from . import dialogue as _dialogue
            topic = _dialogue.TOPICS.get(dlg.get("topic") or "", {})
            if any(re.search(rx, text, re.IGNORECASE) for _label, rx, _q in topic.get("aspects", [])):
                return f"journey:{step}"
        if step in ("goal", "interest") and (program or yes_no):
            return f"journey:{step}"
    return None


def _structured_turn(source, rewritten: bool, conv_state: dict, message: str, step_answer: bool,
                     dlg_busy: bool) -> str | None:
    """Why this turn belongs to a fixed flow, or None when the model should understand it (v4.17.0 / v4.17.1).

    Only facts about the TURN are used, never the meaning of topic words: what the student pressed, a submitted
    form, a phone number (data the callback flow must save exactly), or a typed answer that GIVES what the open
    step asked for (_answers_open_step). Anything else typed during an open step - a question, a new topic,
    "placement record" while the board is asked - is understood by the model, which sees the whole
    conversation; the step stays open and its "continue" chip brings the student back."""
    if source != "typed":
        return "button" if source == "button" else "internal"
    if rewritten:
        return "form"
    if tools.find_phone(message or ""):
        return "phone_number"
    # Typing the exact control on a completed estimate should behave like tapping it.
    if (conv_state.get(fee_journey.KEY) or {}).get("final_shown") and message.strip().casefold() in {
        fee_journey.SCHEDULE_CHIP.casefold(), fee_journey.BREAKDOWN_CHIP.casefold(),
        fee_journey.SCHOLARSHIP_CHIP.casefold(), fee_journey.ELIGIBILITY_CHIP.casefold(),
    }:
        return "fee_control"
    if fee_journey.asks_for_result(message, conv_state.get(fee_journey.KEY)):
        return "fee_control"
    answered = _answers_open_step(message, conv_state)
    if answered:
        return f"answer:{answered}"
    return None


async def _lookup_exemplar_block(message: str) -> str:
    """Return a formatted approved-exemplar prompt block if a close match exists."""
    if not (message or "").strip():
        return ""
    try:
        from app.api.v1.deps import get_embedding_provider
        from app.services.exemplar_service import ExemplarService

        svc = ExemplarService(get_embedding_provider())
        match = await asyncio.wait_for(svc.find_matching_exemplar(message), timeout=1.5)
        if not match or not match.get("answer"):
            return ""
        return (
            "APPROVED EXEMPLAR ANSWER (mirror this tone, structure, and framing; "
            "keep all figures grounded in tool results/evidence):\n"
            f"Q: {match.get('question', '')}\n"
            f"A: {match['answer']}"
        )
    except Exception:
        return ""


# The turns that may carry an extra offer under the answer: never a refusal, a goodbye or an upset student.
_EXCHANGES = (interaction.ASK, interaction.STEP, interaction.CORRECTION)


async def run_agent(message: str, session_id: str, conversation_id=None, **kwargs):
    """Async generator of events for one student message (see _run_turn). Every route's final event passes the
    chip check here (suggestion_policy): only chips about this turn, none shown before in the chat, and no
    admissions push under an informational question.

    home_state: a submission of the home state form (docs/74): {"choice": "select"|"later"|"change",
    "state_code": ...}. After every answer, hostel.after_turn may add the home state form or the Home Away card."""
    applicants.close()
    started_at = time.perf_counter()
    usage = {"completed_calls": 0, "unmetered_calls": 0}
    waiting, passed = {}, False
    if message and not any(kwargs.get(k) for k in ("home_state", "counsellor_update", "form", "contact_action", "reply_context")):
        try:   # "Try again", or the same question sent again, after "I'm busy": the question itself is asked, once
            before = await memory.get_conversation_state(session_id, conversation_id)
            waiting = before.get("unanswered") or {}
            if picked := next_question.taken(message, before):         # "yes" to "Are you planning to stay in the hostel?"
                message, kwargs["source"] = picked, "button"
            passed = next_question.refused(message, before)
            if interaction.asks_again(message, waiting):
                message = waiting["question"]
                kwargs.update(source=waiting.get("source") or "typed", reply_context=waiting.get("reply_context"))
                await memory.drop_unanswered(session_id, conversation_id, message)
        except Exception:
            log.exception("unanswered question not restored")
    home_state = kwargs.pop("home_state", None)
    update_form = kwargs.pop("counsellor_update", None)
    writer = _hostel_writer(kwargs.get("client"))
    # docs/75: the reply language and script of this turn, resolved once and used by everything it writes
    lang_source = kwargs.get("source") or "typed"
    if home_state or update_form or kwargs.get("form"):
        lang_source = "button"
    try:
        turn_lang = await language_turn.begin(message, session_id, conversation_id, lang_source)
    except Exception:
        log.exception("language resolution skipped")
        turn_lang = None
    translate = _translator(kwargs.get("client"))
    _TURN_TRANSLATOR.set(translate)
    _TURN_LOCALIZED.set(False)
    _TURN_GAP.set(False)
    if not home_state and not update_form and (kwargs.get("source") or "typed") == "typed" and not kwargs.get("form") \
            and not kwargs.get("reply_context"):
        try:
            home_state = hostel.typed_submission(
                (message or "").strip(), await memory.get_conversation_state(session_id, conversation_id))
        except Exception:
            log.exception("home state form check skipped")
    llm_loop.turn_usage.set(usage)
    welcome = _WelcomeBack(None)
    if turn_lang is None or turn_lang.is_english:
        try:   # read before the turn: the turn itself marks the student as here again (memory.append_history)
            welcome = _WelcomeBack(_returning(await memory.get_profile(session_id)))
        except Exception:
            log.exception("welcome back skipped")
    try:
        if update_form is not None:
            yield {"type": "start", "conversation_id": conversation_id}
            _MARKS_NOTE.set("")
            _CALL_NOTE.set("")
            _TONE_NOTE.set("")
            _TURN_STARTED.set(started_at)
            _TURN_TELEMETRY_RECORDED.set(False)
            text, cards, used = await counsellor_updates.submit(update_form, session_id, conversation_id)
            async for ev in _say(text, message, session_id, conversation_id, used=used, cards=cards,
                                 plain=True, resume=False):
                if ev.get("type") == "done":
                    ev = await _checked_chips(ev, message, session_id, conversation_id)
                    ev = await _localized_done(ev, turn_lang, translate)
                yield ev
            return
        if home_state:
            stored = await memory.get_conversation_state(session_id, conversation_id)
            if stored.get("active_applicant"):
                applicants.start("", session_id, conversation_id, await memory.get_profile(session_id), stored, form=True)
            async for ev in _home_state_turn(home_state, message, session_id, conversation_id, writer):
                if isinstance(ev, dict) and ev.get("type") == "done":
                    ev = await _localized_done(ev, turn_lang, translate)
                    await memory.finish_applicant_turn(session_id, conversation_id)
                for out in welcome.feed(ev):
                    yield out
            return
        turn_key = kwargs.pop("turn_key", None)
        if kwargs.get("require_contact_details") and await _name_comes_first(message, session_id, conversation_id, **kwargs):
            _TURN_TELEMETRY_RECORDED.set(False)
            _TURN_STARTED.set(started_at)
            # A question is kept, and answered as soon as the name is there.
            line = interaction.before_name(message, source=kwargs.get("source"), form=kwargs.get("form"),
                                           contact_action=kwargs.get("contact_action"))
            asks = line == "name_first"
            text, native = wording.line(line, seed=message)
            question, ours = wording.line("name_ask", seed=message)       # the field's own heading, so it is asked once
            card = {**details_forms.contact_form_card(reason="introduction"), **({"held": True} if asks else {}),
                    **({"prompt": question} if ours else {})}
            async for ev in _say(text, message, session_id, conversation_id, plain=True, localised=native, cards=[card],
                                 resume=False, telemetry={"detected_intent": "NAME_FIRST", "response_mode": "deterministic"}):
                yield await _localized_done(ev, turn_lang, translate) if ev.get("type") == "done" else ev
            return
        if passed:
            _TURN_TELEMETRY_RECORDED.set(False)
            _TURN_STARTED.set(started_at)
            await memory.update_conversation_state(session_id, conversation_id, next_open=None)
            (fine, native), (ask, _) = wording.line("skipped"), wording.line("what_next")
            async for ev in _say(f"{fine} {ask}", message, session_id, conversation_id, plain=True, localised=native, resume=False,
                                 telemetry={"detected_intent": "NEXT_QUESTION_NO", "response_mode": "deterministic"}):
                yield await _localized_done(ev, turn_lang, translate) if ev.get("type") == "done" else ev
            return
        if not kwargs.get("form") and not kwargs.get("contact_action") and why_sru.asks(message):
            async for ev in _approved_reply(message, session_id, conversation_id, turn_key=turn_key, **kwargs):
                yield ev          # not through the welcome-back line, the chips or the invitation below
            return
        fee_lock = {"on": bool(kwargs.get("require_contact_details")), "active": bool(kwargs.get("require_contact_details"))}
        _FEE_LOCK.set(fee_lock)
        visible_prefix = waiting_text = ""
        holding_numbers = False
        original = message
        async for ev in _run_turn(message, session_id, conversation_id, **kwargs):
            if fee_lock["on"] and isinstance(ev, dict):
                if ev.get("type") == "tool":
                    ev = details_forms.safe_payload(dict(ev, result=None))
                    if details_forms.priced_payload(ev):
                        continue
                if ev.get("type") == "card":
                    card = details_forms.safe_payload(ev.get("card") or {})
                    if details_forms.priced_payload(card):
                        continue
                    ev = dict(ev, card=card)
                    if details_forms.is_fee_card(card) or (_fee_prompt(card) and _academic_without_price(message)):
                        continue
                if ev.get("type") == "token":
                    # A scholarship percentage and its label can arrive in separate
                    # chunks. Only send the numeric tail after the final policy check.
                    delta = ev.get("delta") or ""
                    if holding_numbers or fee_lock.get("held_question") or re.search(r"[\d₹%]", delta):
                        holding_numbers = True
                        waiting_text += delta
                        shown = fee_access.ready(visible_prefix, waiting_text)
                    else:
                        waiting_text += delta
                        shown = len(waiting_text)
                    shown = min(shown, suggestion_policy.shown_until(visible_prefix + waiting_text) - len(visible_prefix))
                    if shown <= 0:
                        continue
                    delta, waiting_text = waiting_text[:shown], waiting_text[shown:]
                    ev = dict(ev, delta=delta)
                    visible_prefix += delta
            if isinstance(ev, dict) and ev.get("type") == "done":
                conv = ev.get("conversation_id") or conversation_id
                failed = list(ev.get("_chips_raw") or []) == list(_BUSY_CHIPS)
                if failed:
                    ev["retry"] = True
                if failed or waiting:
                    await memory.update_conversation_state(session_id, conv, unanswered={
                        "question": original, "source": kwargs.get("source") or "typed",
                        "reply_context": kwargs.get("reply_context"),
                        "tries": (int(waiting.get("tries") or 0) if waiting.get("question") == original else 0) + 1,
                    } if failed else None)
                if fee_lock["on"]:
                    ev, form = await _fee_locked(ev, message, session_id, conv, source=kwargs.get("source"),
                                                 held=fee_lock.get("held_question"), asked=fee_lock.get("asked"), failed=failed,
                                                 paid=fee_lock.get("paid") or ())
                    if form:
                        yield {"type": "card", "card": form}
                view, written = applicants.current(session_id, conv), ev.get("answer") or ""
                direct = next((c for c in ev.get("cards") or [] if c.get("type") == counsellor_updates.CARD), None)
                update = direct
                # A real question about a different course can get a call without
                # switching courses. Never act on a simulation or a pending confirmation.
                blocked = view and (view.scenario or view.clarify or (view.aside and (
                    view.original_state.get("pending_action") or view.original_state.get("confirm_lead"))))
                question = fee_lock.get("resumed_question") or fee_lock.get("meaning") or message
                guided_card = any((c.get("type") or "").startswith(("contact_details_form", "counsellor_", "get_special_concessions", "fee_"))
                                  for c in ev.get("cards") or [])
                act = fee_lock.get("turn") or interaction.UNREAD
                # A failed look-up is never an enquiry for SRU; an answer cut short after "SRU hasn’t confirmed …" is.
                if ((not failed or counsellor_updates.MISSING in (ev.get("answer") or "")) and not direct and not guided_card
                        and kwargs.get("require_contact_details") and not blocked and act.kind in _EXCHANGES
                        and (fee_lock.get("call_about") or not (fee_lock.get("settled") or phd.about(question)))):     # the PhD office answers that
                    wanted = fee_lock.get("call_about")
                    update = await counsellor_updates.offer_for(
                        ev, wanted or question, session_id, conv, unresolved=_TURN_GAP.get() or bool(wanted), requested=bool(wanted))
                ev["_choices"], ev["_shown"] = bool(ev.get("_chips_options")), len(visible_prefix)
                ev = await _checked_chips(ev, question, session_id, conv, call_offered=bool(update))
                if update:
                    if not direct:
                        ev["cards"] = [*ev.get("cards", []), update]
                        yield {"type": "card", "card": update}
                    # The form itself is the next step. Do not compete with the name or state prompt.
                    about = suggestion_policy.subject_words(question)
                    ev["suggestions"] = [c for c in ev.get("suggestions", [])
                                         if not re.search(r"counsell?or|callback|call me", c, re.I)
                                         and (ev["_choices"] or c == fee_journey.RESUME or suggestion_policy.subject_words(c) & about)]
                if counsellor_updates.MISSING in (ev.get("answer") or ""):
                    ev["answer"] = counsellor_updates.name_missing(ev["answer"], question)
                if fee_lock["active"] and isinstance(ev.get("answer"), str) and not ev.get("keep_form"):
                    ev["answer"] = details_forms.without_absent_form(ev["answer"], ev.get("cards"))
                if fee_lock["active"] and not failed:
                    # The one name question, on its own line under an answer that is already complete.
                    invitation = await interaction.settle(
                        ev, act, original, session_id, conv, resumed=fee_lock.get("resumed_question"), meaning=fee_lock.get("meaning"),
                        # A side question or a comparison waits for a better moment, but not past the third message
                        held_back=bool(_TURN_GAP.get() or kwargs.get("reply_context") or (view and view.temporary)),
                        busy=bool(update or guided_card or blocked or _TONE_NOTE.get()
                                  or any(t.get("is_action") for t in ev.get("tools_used") or [])))
                    if invitation:
                        ev["name_invitation"] = invitation
                        ev["answer"] = suggestion_policy.without_unearned_question(
                            ev["answer"], question, asked_beside=True, shown=len(visible_prefix))
                        guided_card = True
                ev.pop("_choices", None)
                ev.pop("_shown", None)
                if written and ev.get("answer") != written:   # a later "yes" must not accept a question nobody saw
                    await memory.replace_last_reply(session_id, written, ev["answer"], conv)
                try:
                    extra = [] if failed or update or guided_card or (view and view.temporary) or (
                        fee_lock["active"] and act.kind not in _EXCHANGES) else await hostel.after_turn(
                        ev, message, session_id, conv, writer=writer)
                except Exception:
                    log.exception("hostel personalization skipped")
                    extra = []
                if extra:
                    extra = await _localized_cards(extra, turn_lang, translate)
                for card in extra:
                    yield {"type": "card", "card": card}
                if extra:
                    ev["cards"] = list(ev.get("cards") or []) + extra
                if not _TURN_LOCALIZED.get():
                    ev = await _language_checked(ev, turn_lang, translate, session_id, conv)
                ev = await _script_repaired(ev, turn_lang, translate, session_id, conv)
                if view:
                    ev["_applicant_scope"] = {"applicant": view.person, "scenario": bool(view.scenario or view.clarify)}
                    for card in ev.get("cards") or []:
                        if details_forms.is_fee_card(card) and isinstance(card.get("data"), dict):
                            card["data"] = {**card["data"], "applicant": view.person, "scenario": view.temporary}
                    # Public settings always describe the contact, never a child or a simulation.
                    ev.pop("profile", None)
                if not (view and view.temporary):
                    for card in ev.get("cards") or []:
                        data = card.get("data") or {}
                        if not details_forms.is_fee_card(card) or not data.get("program_key"):
                            continue
                        if data.get("share_text"):
                            snapshot = {k: data.get(k) for k in ("program_key", "academic_year", "share_text")}
                        elif card.get("type") == "calculate_fee":
                            snapshot = tools._fee_summary(data)
                        else:
                            continue
                        snapshot["owner"] = view.person if view else "self"
                        await memory.update_conversation_state(session_id, conv, shareable_fee=snapshot, preview_last=False)
                        break
                if (not failed and not update and not guided_card and not (view and view.temporary) and not kwargs.get("form")
                        and not kwargs.get("reply_context") and kwargs.get("source") != "button"
                        and not (fee_lock["active"] and act.kind != interaction.ASK) and not _TONE_NOTE.get()):
                    try:
                        await social_suggestions.suggest(ev, message, session_id, conv)
                    except Exception:
                        log.exception("campus links skipped")
                before_question = ev.get("answer") or ""
                if fee_lock["active"]:
                    ev = await _with_next_question(
                        ev, original, fee_lock.get("meaning"), session_id, conv,
                        quiet=bool(failed or update or guided_card or blocked or extra or act.kind != interaction.ASK
                                   or _TONE_NOTE.get() or _CALL_NOTE.get() or (view and view.temporary) or kwargs.get("form")))
                if note := _CALL_NOTE.get():
                    said, ev["answer"] = ev.get("answer") or "", f"{ev.get('answer') or ''}\n\n{note}".strip()
                    await memory.replace_last_reply(session_id, said, ev["answer"], conv)
                await memory.finish_applicant_turn(session_id, conv)
                if (waiting_text or holding_numbers or fee_lock.get("held_question")) and (ev.get("answer") or "").startswith(visible_prefix):
                    tail = ev["answer"][len(visible_prefix):]
                    if tail:
                        for out in welcome.feed({"type": "token", "delta": tail}):
                            yield out
                elif visible_prefix and (tail := (ev.get("answer") or "")[len(before_question):]) and visible_prefix == before_question:
                    for out in welcome.feed({"type": "token", "delta": tail}):     # the answer is on the screen already
                        yield out
                ev = await _localized_done(ev, turn_lang, translate)
            for out in welcome.feed(ev):
                yield out
    finally:
        applicants.close()
        language_turn.set_current(None)
        _TURN_TRANSLATOR.set(None)
        _TURN_LOCALIZED.set(False)
        _TURN_GAP.set(False)
        _FEE_LOCK.set(None)
        llm_loop.turn_usage.set(None)
        log.info("turn_usage elapsed_ms=%.1f counts=%s", (time.perf_counter() - started_at) * 1000, usage)


async def _name_comes_first(message: str, session_id: str, conversation_id, *, source=None, contact_action=None, form=None,
                            reply_context=None, **_unused) -> bool:
    """The name was asked for and this message does not bring it: nothing else is answered until it does. The page keeps
    everything else closed; this is the same rule for an older page, a second tab or a new chat. A student in distress is
    always answered."""
    profile, state = await asyncio.gather(
        memory.get_profile(session_id), memory.get_conversation_state(session_id, conversation_id))
    if not interaction.name_is_due(state, profile) or contact_action == "name_saved":
        return False
    if source == "button" or form or contact_action:
        return True
    if (verdict := conduct.classify(message)) is not None and verdict.kind == "crisis":
        return False
    return not (interaction.brings_a_name(message) or _after_introduction(message))


async def _approved_reply(message: str, session_id: str, conversation_id, *, source=None, turn_id=None,
                          turn_key=None, require_contact_details=False, **_unused):
    """One of the six approved "Why choose SRU?" answers, exactly as approved, with the campus tour video under it and
    nothing else (why_sru.py).

    It does not pass through the normal reply builder on purpose: that one may translate, polish, shorten, choose
    other videos or add a next step. Whatever was open stays open and is not mentioned; an unanswered offer or invitation from
    the reply before is dropped, so a later "yes" cannot be read as an answer to it."""
    started = time.perf_counter()
    yield {"type": "start", "conversation_id": conversation_id}
    contact, state, history = await asyncio.gather(
        memory.get_profile(session_id), memory.get_conversation_state(session_id, conversation_id),
        memory.get_history(session_id, conversation_id))
    if turn_id and source == "typed":
        import copy
        await memory.save_turn_snapshot(session_id, conversation_id, {
            "turn_id": str(turn_id), "profile": copy.deepcopy(contact), "state": copy.deepcopy(state),
            "history": copy.deepcopy(history), "lead_id": contact.get("last_lead_id")})
    number = None
    try:
        number, bag = why_sru.draw(contact.get(why_sru.PROFILE_KEY), turn_key or turn_id)
        text = why_sru.text_of(number)
        await memory.update_profile(session_id, **{why_sru.PROFILE_KEY: bag})
    except why_sru.NotApproved:
        log.exception("the approved why-SRU answers failed their check")
        text = why_sru.UNAVAILABLE
    from app.services import video_service
    tour = video_service.lead_video(video_service.CAMPUS_TOPIC) if number else None     # None: hidden by staff
    cards = [video_service.create_video_card([tour], topic=video_service.CAMPUS_TOPIC)] if tour else []
    menu = state.get("dialogue") or {}
    changes = {"intro_pending": None, "offer": None, "campus_offer": None, "update_offer": None}
    if tour:        # the next answers do not bring it, or another campus video, again
        changes["video_topics"] = [*dict.fromkeys([*(state.get("video_topics") or []), video_service.CAMPUS_TOPIC])][-12:]
        changes["videos_shown"] = [*dict.fromkeys([*(state.get("videos_shown") or []), tour["id"]])][-30:]
    if menu.get("step") in ("topic_aspect", "program_aspect") or menu.get("catalogue"):
        changes["dialogue"] = {k: v for k, v in menu.items() if k not in ("step", "catalogue")}
    if state.get("gate_pending"):
        changes.update(gate_pending=None, gate_asked=False, deferred_fee=state["gate_pending"])
    await memory.update_conversation_state(session_id, conversation_id, **changes)
    if require_contact_details:   # a real exchange, but the name question waits for a later answer
        await interaction.settle({"answer": text}, interaction.Turn(), message, session_id, conversation_id, busy=True)
    first_token = round((time.perf_counter() - started) * 1000, 2)
    for piece in _chunks(text):
        yield {"type": "token", "delta": piece}
    await memory.append_history(session_id, message, text, conversation_id)
    record = observability.PolicyTurnTelemetry(
        session_id=session_id, conversation_id=conversation_id, message=message, detected_intent="WHY_SRU_APPROVED",
        response_mode="deterministic", selected_policy_id=f"{why_sru.KIND}:{number}" if number else None,
        first_token_ms=first_token, total_latency_ms=round((time.perf_counter() - started) * 1000, 2))
    observability.attach_response_metadata(record, answer=text, cards=cards, suggestions=[], sources=[], used=())
    observability.record_policy_telemetry(record, persist_db=_should_persist_telemetry_db())
    yield {"type": "done", "conversation_id": conversation_id, "answer": text, "tools_used": [],
           "model": config.AGENT_MODEL, "sources": [], "suggestions": [], "cards": cards, "flow": None,
           "telemetry": record.to_dict(), "protected": why_sru.KIND,
           # which approved answer was shown and where it comes from: saved for staff, never sent to the page
           "_provenance": {**why_sru.SOURCE, "answer": number} if number else None}


def _academic_without_price(message: str) -> bool:
    text = lingo_normalize.understood(details_forms.requested_topic(message))
    return bool(_ELIGIBILITY_ASK_RE.search(text) and not details_forms.needs_phone(message)
                and not details_forms.needs_phone(text)
                and not tools._EXPLICIT_FEE_ASK.search(text))


def _tells_without_price(message: str, conv_state: dict) -> bool:
    """"He also wrote EAMCET, rank around 25000": a whole message that asks for no price, in a chat that is not about one.
    A short reply ("yes", "and with 95%?") belongs to the question before it."""
    return _academic_without_price(message) or (
        len(message.split()) >= 5 and not details_forms.needs_phone(message)
        and conv_state.get("active_topic") not in ("fee", "fee_personal", "scholarship", "concessions", "loans"))


def _fee_prompt(card) -> bool:
    return isinstance(card, dict) and card.get("type") == details_forms.CONTACT_CARD and card.get("reason") == "fee"


async def _fee_locked(ev: dict, message: str, session_id: str, conversation_id, *, source: str | None = None,
                      held: str | None = None, asked: str | None = None, failed: bool = False, paid: tuple = ()) -> tuple[dict, dict | None]:
    """Withhold prices without a name and a mobile. Only hold a question when it needs a fee lookup.

    held: the protected part of a mixed message (asked), whose public part ev answers."""
    cards = [c for c in ev.get("cards") or [] if isinstance(c, dict)]
    kept = [details_forms.safe_payload(c) for c in cards if not details_forms.is_fee_card(c)]
    kept = [c for c in kept if not details_forms.priced_payload(c)]
    ev["cards"] = kept
    for field in ("suggestions", "_chips_raw", "sources", "tools_used"):
        if ev.get(field):
            ev[field] = [v for v in details_forms.safe_payload(ev[field]) if not details_forms.priced_payload(v)]
    answer = ev.get("answer") or ""
    public, has_amount = fee_access.withhold(answer, paid)
    fee_form = any(_fee_prompt(c) for c in kept)
    has_price = has_amount or len(kept) != len(cards)
    if not (has_price or fee_form or held):
        return ev, None
    academic = not held and _academic_without_price(message)
    if not has_price and not academic and not held:
        return ev, None
    profile = ev.get("profile") if isinstance(ev.get("profile"), dict) else await memory.get_profile(session_id)
    if academic:
        # An unsolicited fee card or extra scholarship sentence is not a request
        # for a quote. Keep the academic answer or rebuild it from the active profile.
        ev["cards"] = [c for c in kept if not _fee_prompt(c)]
        if has_amount or fee_form:
            state = await memory.get_conversation_state(session_id, conversation_id)
            program = fees.find_program(message) or state.get("active_program") or profile.get("program_interest")
            text = "Which programme should I check for eligibility?"
            if program in fees.load_data()["programs"]:
                text = admission_answers._eligibility_line(program, profile)
            await memory.replace_last_reply(session_id, answer, text, conversation_id)
            ev.update(answer=text, suggestions=[], sources=[])
            ev.pop("_chips_raw", None)
        if fee_form:
            await memory.update_conversation_state(session_id, conversation_id, gate_pending=None, gate_asked=False)
        return ev, None
    answered = fee_access.says_something(public)
    if not held and answered and not fee_form and (not details_forms.needs_phone(message) or fee_access.worries_about_cost(message)):
        # Nobody asked for a price: the answer stays without it, and no form interrupts the student.
        if has_amount:
            await memory.replace_last_reply(session_id, answer, public, conversation_id)
            ev["answer"] = public
        return ev, None
    state = await memory.get_conversation_state(session_id, conversation_id)
    contact = await memory.get_profile(session_id)
    text, _ = details_forms.phone_line(held or message, {**state, "pending_estimate": None}, profile=contact,
                                       english=not _TURN_LOCALIZED.get())
    keep = bool(held and public.strip())
    if keep:
        text = f"{fee_access.without_closing_question(public)}\n\n{text}"      # the form is the one thing to answer
    try:
        if isinstance(ev.get("answer"), str):
            await memory.replace_last_reply(session_id, ev["answer"], text, conversation_id, question=asked)
        await memory.update_conversation_state(session_id, conversation_id, gate_pending=held or message, gate_asked=True,
                                               gate_source=source or "typed")
    except Exception:
        log.exception("fee lock state not saved")
    form = None
    if not any(c.get("type") == details_forms.CONTACT_CARD for c in kept):
        form = details_forms.contact_form_card(contact, reason="fee")
        kept.append(form)
    ev.update(answer=text, cards=kept, suggestions=ev.get("suggestions") if failed else [],
              sources=ev.get("sources") or [] if keep else [])
    if not failed:
        ev.pop("_chips_raw", None)
    log.info("fee card withheld: name or mobile number missing")
    return ev, form


_TURN_GAP = contextvars.ContextVar("sru_unresolved_before_translation", default=False)
_TURN_LOCALIZED: contextvars.ContextVar[bool] = contextvars.ContextVar("sru_fixed_localization", default=False)
_TURN_TRANSLATOR: contextvars.ContextVar = contextvars.ContextVar("sru_turn_translator", default=None)
# docs/85, docs/137: {"on": True} while this turn's student has no name or no mobile number on file (set by the contact gate): fee cards
# are then removed from the reply, whatever path made them.
_FEE_LOCK: contextvars.ContextVar = contextvars.ContextVar("sru_fee_lock", default=None)
# docs/79: a calm-tone note for the model when a frustrated student used strong words beside a real concern.
_TONE_NOTE: contextvars.ContextVar = contextvars.ContextVar("sru_turn_tone_note", default="")


def _translator(client=None):
    """One lite-model call that localises code-written text (lingo.localize), or None without a usable model.
    Only the real model is used: a scripted test client is never asked to translate (its replies are the chat's)."""
    if client is not None or get_client is not _DEFAULT_GET_CLIENT or not _use_model(None):
        return None

    async def call(prompt: str) -> str | None:
        link = {"fixed": None, "models": [config.AGENT_LITE_MODEL],
                "model_idx": 0, "error_kind": None, "thinking": True, "thinking_level": "MINIMAL",
                "deadline": time.monotonic() + lingo_localize.TIMEOUT_SECONDS}
        if not config.GEMINI_API_KEY:
            return None
        cfg = types.GenerateContentConfig(temperature=0.0, max_output_tokens=max(1200, config.AGENT_MAX_OUTPUT_TOKENS),
                                          response_mime_type="application/json")
        contents = [types.Content(role="user", parts=[types.Part.from_text(text=prompt)])]
        resp = await _generate(contents, cfg, link)
        return getattr(resp, "text", None)
    return call


def _understander(client=None):
    """The understanding call (docs/90): one small structured-output call that plans the reply, or None without a
    usable model. Like the translator, only the real model is used; a scripted test client is never asked."""
    # gated on a usable key only, not on the "AI answers" setting (that one decides who writes the fixed replies;
    # the model-first answer this plan is for is written by the model either way). While a model is resting after a
    # rate limit the plan is skipped: the quota goes to answers first.
    if (not config.AGENT_UNDERSTANDING or client is not None or get_client is not _DEFAULT_GET_CLIENT
            or not config.GEMINI_API_KEY or _runtime.under_pressure()):
        return None

    async def call(instructions: str, payload: str) -> str | None:
        link = {"fixed": None, "models": [config.AGENT_UNDERSTAND_MODEL], "planning": True,
                "model_idx": 0, "error_kind": None, "thinking": True, "thinking_level": "MINIMAL",
                "deadline": time.monotonic() + config.AGENT_UNDERSTAND_TIMEOUT}
        if not config.GEMINI_API_KEY:
            return None
        cfg = types.GenerateContentConfig(system_instruction=instructions, temperature=0.0, max_output_tokens=400,
                                          response_mime_type="application/json",
                                          response_json_schema=understanding.SCHEMA)
        contents = [types.Content(role="user", parts=[types.Part.from_text(text=payload)])]
        resp = await _generate(contents, cfg, link)
        return getattr(resp, "text", None)
    return call


async def _answer_plan(task, telemetry=None) -> understanding.Understanding | None:
    """The finished understanding plan as a prompt note (docs/90), or None. How the message was read (shape, number
    of asks, clarify, end) and how long the answer waited for the plan go on the turn's telemetry; no text."""
    if task is None:
        return None
    waited = time.perf_counter()
    try:
        plan = await task
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("understanding skipped")
        plan = None
    if telemetry is not None:
        telemetry.understanding = (
            {"shape": plan.shape, "asks": len(plan.asks) + len(plan.additional), "clarify": bool(plan.clarify), "end_with": plan.end_with}
            if plan is not None else {"skipped": True})
        telemetry.understanding["wait_ms"] = round((time.perf_counter() - waited) * 1000, 1)
    return plan


def _language_meta(res) -> dict | None:
    return res.as_dict() if res is not None else None


async def _localized_cards(cards: list, res, translate) -> list:
    """Translate presentation fields, retaining canonical action values and identifiers."""
    if res is None or res.is_english or translate is None:
        return cards
    fields = []
    cards = list(cards)
    for index, card in enumerate(cards):
        if card.get("type", "").startswith("counsellor_") and card.get("type") != counsellor_updates.CARD:
            card = cards[index] = dict(card)
            fields.extend((card, k) for k in ("title", "step_label", "subtitle") if card.get(k))
            if card.get("options"):
                card["options"] = [dict(opt) for opt in card["options"]]
                for opt in card["options"]:
                    if opt.get("label"):
                        opt.setdefault("value", opt["label"])
                        fields.extend((opt, k) for k in ("label", "desc") if opt.get(k))
        if card.get("type") in {"get_special_concessions", "special_concessions"}:
            # Category names are also the selection IDs used by the calculator.
            # Keep translations in a separate display map so submit and edit use the same IDs.
            card = cards[index] = dict(card)
            data = card["data"] = dict(card.get("data") or {})
            names = [row.get("category") for row in data.get("all_categories", [])]
            for group in data.get("groups", []):
                names.extend((group.get("title"), group.get("hint")))
                names.extend(row.get("category") for row in group.get("items", []))
            if names:
                labels = data["labels"] = {name: name for name in names if name}
                fields.extend((labels, k) for k in labels)
        if isinstance(card, dict) and card.get("type") == "home_away_card":
            from .lingo.detect import detect as _detect_lang
            # the model already wrote the welcome in the student's language; only an English fallback is localised
            keys = [k for k in ("greeting",) if card.get(k) and _detect_lang(card[k]).language in ("en", None)]
            texts = await lingo_localize.localize([card[k] for k in keys], res.language, res.script, translate)
            for k, t in zip(keys, texts):
                card[k] = t
            card["language"] = res.language
            card["script"] = res.script
    if fields:
        labels = await lingo_localize.localize([item[k] for item, k in fields], res.language, res.script, translate)
        for (item, k), label in zip(fields, labels):
            item[k] = label or item[k]
    return cards


async def _language_checked(ev: dict, res, translate, session_id: str, conversation_id) -> dict:
    """14 Dec 2026 live check: with Telugu chosen, the model answered "how many courses are available?" in English.
    A reply that is clearly not in the turn's language (lingo.quality.language_matches) is translated once with the
    same checks as every localised text (lingo.localize.translate_reply); the English reply is kept when that is not
    safe. The widget shows the done event's answer and the saved history is corrected to match."""
    answer = ev.get("answer")
    if res is None or res.is_english or translate is None or not isinstance(answer, str) or not answer.strip():
        return ev
    try:
        if lingo_quality.language_matches(answer, res.language, res.script) is not False:
            return ev
        translated = await lingo_localize.translate_reply(answer, res.language, res.script, translate)
        if translated:
            ev["answer"] = translated
            await memory.replace_last_reply(session_id, answer, translated, conversation_id)
            log.info("reply translated to the chosen language (%s)", res.language)
    except Exception:
        log.exception("reply language check skipped")
    return ev


async def _script_repaired(ev: dict, res, translate, session_id: str, conversation_id) -> dict:
    """14 Dec 2026: a reply written in the student's language with a word typed in another script by the model
    (Malayalam letters inside Telugu or Tamil) is repaired before the turn is saved; the widget shows the done
    event's answer, so the student sees the corrected text. Kept as it is when the repair is not safe."""
    answer = ev.get("answer")
    if res is None or res.is_english or translate is None or not isinstance(answer, str) or not answer:
        return ev
    try:
        fixed = await lingo_localize.repair_script(answer, res.language, res.script, translate)
        if fixed and fixed != answer:
            ev["answer"] = fixed
            await memory.replace_last_reply(session_id, answer, fixed, conversation_id)
            log.info("reply script repaired (%s)", res.language)
    except Exception:
        log.exception("script repair skipped")
    return ev


async def _with_next_question(ev: dict, message: str, meaning: str | None, session_id: str, conversation_id, *, quiet: bool) -> dict:
    """The answer with one question about the student after it, and the buttons that answer that question."""
    try:
        said = str(ev.get("answer") or "")
        state = await memory.get_conversation_state(session_id, conversation_id)
        busy = quiet or phd.about(meaning or message) or dining.answered(message, state) or interaction.step_waiting(state) or state.get("confirm_lead") or any(
            re.match(r"contact_details_form|counsellor_|home_state|fee_|calculate_fee|get_special_concessions", str(c.get("type") or ""))
            or c.get("campus_links") for c in ev.get("cards") or [])
        question, changes = next_question.follow(message, meaning, said, state, seed=str(conversation_id or session_id), quiet=bool(busy))
        if question:
            ev["answer"] = f"{said}\n\n{question['text']}"
            ev["suggestions"] = next_question.buttons(question["chips"], ev.get("suggestions") or [])
            await memory.replace_last_reply(session_id, said, ev["answer"], conversation_id)
        elif (mine := dict(state.get("next_open") or {})).pop("keep", None):        # this answer asked its own question
            changes["next_open"] = mine
        await memory.update_conversation_state(session_id, conversation_id, **changes)
    except Exception:
        log.exception("next question skipped")
    return ev


async def _localized_done(ev: dict, res, translate) -> dict:
    """Chips keep their English text as the value sent back when tapped (the fixed flows read it); the label shown
    is in the student's language. The done event says which language and script the turn used."""
    if res is None:
        return ev
    ev["language"] = _language_meta(res)
    invitation = ev.get("name_invitation")
    if invitation and not res.is_english and translate and not wording.language("interaction_phrases")[1]:
        invitation["prompt"], = await lingo_localize.localize(
            [invitation["prompt"]], res.language, res.script, translate)
    chips = [c for c in (ev.get("suggestions") or []) if isinstance(c, str)]
    if chips and not res.is_english:
        labels = {c: lbl for c in chips if (lbl := wording.label(c))}
        rest = [c for c in chips if c not in labels]
        if rest and translate is not None:
            shown = [(ev.get("suggestion_labels") or {}).get(c, c) for c in rest]
            for chip, lbl in zip(rest, await lingo_localize.localize(shown, res.language, res.script, translate)):
                if lbl and lbl != chip:
                    labels[chip] = lbl
        if labels:
            ev["suggestion_labels"] = {**(ev.get("suggestion_labels") or {}), **labels}
    return ev


def _hostel_writer(client=None):
    """The model call that writes the home state welcome, or None when replies are not written by the model."""
    if not _use_model(client):
        return None

    async def write(brief, message, session_id, **kw):
        return await _model_words(brief, message, session_id, client=client, **kw)
    return write


async def _home_state_turn(submission: dict, message: str, session_id: str, conversation_id, writer):
    """A home state form choice (Continue / Maybe later / Change state): handled in code, no model turn."""
    yield {"type": "start", "conversation_id": conversation_id}
    try:
        text, cards = await hostel.handle_submission(dict(submission), message, session_id, conversation_id,
                                                     writer=writer)
    except Exception:
        log.exception("home state form submission failed")
        from app.services import card_service
        text, cards = ("Sorry, I couldn't save that just now. Please try again in a moment.",
                       [card_service.build_home_state_form()])
    async for ev in _say(text, message, session_id, conversation_id, cards=cards, plain=True):
        yield ev


async def _checked_chips(done: dict, message: str, session_id: str, conversation_id, *, call_offered: bool = False) -> dict:
    raw, options = done.pop("_chips_raw", None), done.pop("_chips_options", False)
    if raw is None or list(raw) == list(_BUSY_CHIPS):
        return done              # the busy reply's buttons are the student's way forward while the model is down
    try:
        state = await memory.get_conversation_state(session_id, conversation_id)
        from . import placements
        # "Continue my fee estimate" leads back to an open step. Beside that step itself it leads nowhere.
        at_step = any(re.match(r"counsellor_(?!update|connect)", str(c.get("type") or ""))
                      for c in done.get("cards") or [] if isinstance(c, dict))
        resume = [] if at_step else [c for c in raw if c == fee_journey.RESUME]
        if (state.get("active_topic") == "placements" and
                (done.get("answer") or "").rstrip().endswith(placements.BRANCH_QUESTION)):
            raw = placements.branch_options(state.get("active_level"))[:4 - len(resume)] + resume
            options = True
        if not options or call_offered:
            done["answer"] = suggestion_policy.without_unearned_question(
                str(done.get("answer") or ""), message, asked_beside=call_offered, shown=int(done.get("_shown") or 0),
                admissions_open=suggestion_policy.admissions_step_open(state))
        picked = suggestion_policy.select(
            [c for c in raw if c != fee_journey.RESUME], message=message, answer=str(done.get("answer") or ""),
            options=options, shown_before=state.get("chips_shown") or (),
            names_programme=bool(fees.find_program(message or "")) or suggestion_policy.names_programme(message),
            # a reply that carries a fee / scholarship / concession card is an admissions step
            admissions_open=suggestion_policy.admissions_step_open(state) or any(
                re.search(r"fee|scholar|concession|eligib|admission|callback", str(c.get("type") or ""))
                for c in done.get("cards") or [] if isinstance(c, dict)))
        # Even a one-sentence overview can offer useful follow-ups without a closing question.
        final = _chips_for(done.get("answer"), picked + resume, options,
                           informational=university_overview.matches(message))
        from app.services import app_settings
        changes = {}
        if not resume and app_settings.get("suggestion_chips") in ("next_steps", "always"):
            final, trail = suggestion_policy.vary_browsing(
                list(final), message=message, state=state, options=options, cards=done.get("cards") or [],
                answer=done.get("answer") or "")
            visited = suggestion_policy.record_browse_visit(message, state)
            if visited != (state.get("suggestion_visited") or []):
                changes["suggestion_visited"] = visited
            if trail or state.get("suggestion_trail"):
                changes["suggestion_trail"] = trail
        if (state.get("dialogue") or {}).get("catalogue_pick") and "Admission process" in raw:
            # A programme menu keeps its canonical actions across languages and chip preferences.
            final = list(raw)
            key = state["dialogue"].get("program")
            if key and "Placements" in raw:
                label = f"{fees.short_name(key)} placements"           # two programmes on one fee line: too long for a button
                done["suggestion_labels"] = {**({"Placements": label} if len(label) <= 40 else {}),
                                             "Fees": "Fees & Scholarships"}
        done["suggestions"] = list(final)
        shown = [c for c in final if c != fee_journey.RESUME and not re.match(r"^\W*(?:yes|no)\b", c, re.I)]
        if shown and not options:
            changes["chips_shown"] = (list(state.get("chips_shown") or []) + shown)[-20:]
        if changes:
            await memory.update_conversation_state(session_id, conversation_id, **changes)
    except Exception:
        log.exception("chip check skipped")
    return done


async def _run_turn(
    message: str,
    session_id: str,
    conversation_id=None,
    client=None,
    require_contact_details: bool = False,
    form: dict | None = None,
    source: str | None = None,
    reply_context: dict | None = None,
    turn_id: str | None = None,
    contact_action: str | None = None,
):
    """Async generator of events for one student message.
    form: a submitted academic details form (structured; see _read_academic_form).
    source: "typed" (the student typed it: understood by the model) or "button" (a chip / card / tile the bot
    offered: the fixed flow for that button). None = an internal caller (tests, replays): treated as a button."""
    started = time.perf_counter()
    _TURN_STARTED.set(started)
    _TURN_TELEMETRY_RECORDED.set(False)
    _TONE_NOTE.set("")
    message = _fix_typos(lingo_quality.western_digits((message or "").strip()[:config.AGENT_MAX_MESSAGE_CHARS]))
    yield {"type": "start", "conversation_id": conversation_id}
    if not message:
        yield {"type": "error", "detail": "Please type a question."}
        return

    # OWASP LLM01 / LLM06: Prompt injection and adversarial guardrail pre-screening
    refusal = intents.check_adversarial_guardrail(message)
    if refusal:
        async for ev in _say(refusal, message, session_id, conversation_id):
            yield ev
        return

    corrected_topic, as_typed = False, message
    # A correction is about its positive topic, including for retrieval and the contact gate.
    if source == "typed" and not form:
        corrected = details_forms.requested_topic(message).strip(" ,.!?")
        if corrected and corrected != message.strip(" ,.!?"):
            message = corrected
            corrected_topic = True
    # Three independent reads, done together (each one may need a trip to Redis or the database), plus the
    # admin panel's chat settings (cached; reloaded at most every 20 seconds).
    from app.services import app_settings
    await memory.warm_turn_keys(session_id, conversation_id)
    profile, history, conv_state, _settings = await asyncio.gather(
        memory.get_profile(session_id), memory.get_history(session_id, conversation_id),
        memory.get_conversation_state(session_id, conversation_id), app_settings.refresh())
    # Academic details belong to one conversation: a new chat starts clean (journey.py).
    profile = await journey.scope_profile(session_id, conversation_id, profile, conv_state)
    if turn_id and source == "typed":
        # v4.17.1: the state from before the student's latest TYPED message, so they can edit it (buttons tapped
        # after it are replayed by the chat when they still apply; a button choice itself is never edited)
        import copy
        try:
            await memory.save_turn_snapshot(session_id, conversation_id, {
                "turn_id": str(turn_id), "profile": copy.deepcopy(profile), "state": copy.deepcopy(conv_state),
                "history": copy.deepcopy(history), "lead_id": profile.get("last_lead_id")})
        except Exception:
            log.exception("turn snapshot skipped")
    # docs/79: identity questions, abuse, vulgar off-topic questions and a student in crisis are answered here, before
    # the contact gate and the model: no name, no promotion, no cards and no chips. A frustrated student with a real
    # concern goes on with the strong words removed and a calm-tone note for the model.
    verdict = conduct.classify(message) if source != "button" and not form else None
    if verdict is not None and verdict.kind == "frustrated":
        message = verdict.cleaned
        _TONE_NOTE.set(conduct.FRUSTRATED_NOTE)
    elif verdict is not None:
        abusive = verdict.kind in ("abuse", "insult")
        count = int(conv_state.get("abuse_count") or 0)
        text = conduct.reply(verdict, abuse_count=count)
        if abusive:
            await memory.update_conversation_state(session_id, conversation_id, abuse_count=count + 1)
        log.info("conduct=%s session=%s count=%s", verdict.kind, (session_id or "")[:8], count + int(abusive))
        turn_lang = language_turn.current()
        fixed = conduct.localised(text, turn_lang.language, turn_lang.script) if turn_lang is not None else None
        async for ev in _say(fixed or text, message, session_id, conversation_id, plain=True, profile=profile,
                             localised=bool(fixed),
                             telemetry={"detected_intent": f"CONDUCT_{verdict.kind.upper()}",
                                        "response_mode": "deterministic"}):
            yield ev
        return
    lock = _FEE_LOCK.get()
    # The fee form takes the name first. With it saved, the same fee question goes on and asks for the number.
    name_step_done = contact_action == "name_saved" and bool(conv_state.get("gate_pending"))
    if name_step_done:
        contact_action = "phone_saved"
    no_skip = False              # they tried to get past the name or the number: say once that it can't be skipped
    if require_contact_details and not (form or reply_context or conv_state.get("pending_action") or conv_state.get("confirm_lead")) \
            and details_forms.contact_required(profile):
        held = conv_state.get("gate_pending")
        tries, rest = interaction.goes_around(message) if not contact_action else (False, message)
        if not held and not contact_action and conv_state.get("deferred_fee") and (number := tools.find_phone(message)) \
                and _only_contact_details(message, None, number):
            # They asked something else in between, and now give the number: the fee it was asked for comes back.
            held = conv_state["gate_pending"] = conv_state["deferred_fee"]
            conv_state["gate_asked"] = True
            await memory.update_conversation_state(session_id, conversation_id, gate_pending=held, gate_asked=True)
        if held and not contact_action and interaction.only_nods(message):
            async for ev in _form_stays(message, session_id, conversation_id, profile, conv_state, refused=False):
                yield ev
            return
        if held and (contact_action == "phone_skipped" or not contact_action and interaction.leaves_form_unanswered(message)):
            # The question they asked before stays the one that is answered after the form, never "skip this, give me the fee".
            async for ev in _form_stays(message, session_id, conversation_id, profile, conv_state):
                yield ev
            return
        if held and not contact_action and details_forms.asks_for_the_same_fee(rest or message) \
                and not interaction.asks_why_details(message) and not interaction.asks_why_number(message):
            async for ev in _form_stays(message, session_id, conversation_id, profile, conv_state):
                yield ev
            return
        if held and not contact_action and details_forms.needs_phone(rest or message) and len(fee_statements.courses_compared(held)) < 2 \
                and (course := fees.find_program(held)) and not fees.find_program(rest or message):
            # "What is the total fee for 4 years?" after "What is the B.Tech CSE fee?": still about B.Tech CSE
            conv_state["active_program"] = course
            await memory.update_conversation_state(session_id, conversation_id, active_program=course)
        if (tries or not rest) and details_forms.needs_phone(rest or message):
            no_skip = tries
            message = rest or conv_state.get("deferred_fee") or message      # "ok, give me the fee": the one they asked before
        elif held and tries and rest:
            message = rest                                   # "skip the form and tell me the library timings"
    if require_contact_details and source == "typed" and not (form or reply_context) and details_forms.asks_for_their_result(message, conv_state):
        message = details_forms.VIEW_RESULT
    act = interaction.read(as_typed, state=conv_state, source=source, form=form, contact_action=contact_action,
                           corrected=corrected_topic,
                           answers_step=bool(not form and not contact_action and _answers_open_step(message, conv_state)),
                           frustrated=bool(_TONE_NOTE.get()))
    if lock is not None:
        lock["turn"] = act
    if require_contact_details:
        lock["on"] = details_forms.contact_required(profile)
        intro = conv_state.get("intro_pending") or interaction.name_is_due(conv_state, profile)
        name_reply = None
        if intro and source != "button" and not form and not reply_context and not contact_action:
            name_reply = interaction.name_given(as_typed, answers_step=bool(_answers_open_step(message, conv_state)))
        if source != "button" and not (form or reply_context or contact_action or name_reply or conv_state.get("pending_action")
                                       or conv_state.get("confirm_lead") or conv_state.get("gate_pending")):
            name_reply = interaction.introduces(as_typed)
        if contact_action == "name_saved" or name_reply:
            if name_reply and (not intro or not profile.get("name")):
                profile = await memory.update_profile(session_id, name=name_reply)
            if contact_action == "name_saved" and not profile.get("name"):
                text, native = wording.line("name_again")
                async for ev in _say(text, message, session_id, conversation_id, plain=True, localised=native,
                                     cards=[details_forms.contact_form_card(reason="introduction")]):
                    yield ev
                return
            again = conv_state.get("intro_chips") or []
            topic = interaction.subject_name(conv_state.get("intro_about"))
            await memory.update_conversation_state(session_id, conversation_id, intro_pending=None, intro_chips=None, intro_about=None)
            conv_state["intro_pending"] = None
            first = _first_name(profile.get("name"))
            waiting = await _step_again(profile, conv_state, session_id, conversation_id)
            greeting, native = wording.line("met" if first else "met_quietly", english=bool(waiting),
                                            **({"name": first} if first else {}))
            step, cards, chips = waiting or (
                wording.line("what_next_about", topic=topic)[0] if topic else wording.line("what_next")[0], [], again)
            async for ev in _say(f"{greeting}\n\n{step}".strip(), message, session_id, conversation_id, profile=profile,
                                 plain=True, cards=cards, suggestions=chips, exact_chips=True, resume=False,
                                 localised=native and not waiting):
                yield ev
            return
        if intro:
            # The name is there already (saved by the form while this message was on its way).
            await memory.update_conversation_state(session_id, conversation_id, intro_pending=None)
            conv_state["intro_pending"] = None

        if contact_action:
            if not conv_state.get("gate_asked") or not contact_action.startswith("phone_"):
                async for ev in _say("That form is no longer active. You can continue here.", message, session_id, conversation_id,
                                     profile=profile, plain=True):
                    yield ev
                return
            if contact_action == "phone_saved":
                source = conv_state.get("gate_source") or "typed"
            message = conv_state.get("gate_pending") or "View fee details"
        if fee_journey._CONTINUE.search(message) and conv_state.get("deferred_fee") and act.step in (None, "phone"):
            message = conv_state["deferred_fee"]
            conv_state["gate_pending"] = message
        if not form and not contact_action:
            # About the conversation itself, not the university: a goodbye, "why my number?", "I already told you".
            for replies in (_about_a_call(message, session_id, conversation_id, profile, conv_state),
                            _about_the_chat(act, message, session_id, conversation_id, profile, conv_state)):
                async for ev in replies:
                    yield ev
                    if ev.get("type") == "done":
                        return

    # "CSE" after "Which companies recruit?" is that question about CSE. "Go back to my CSE question" is the student's
    # own last one, also after a question about someone else. Every route below sees the complete question.
    asked_by = None
    if require_contact_details and not (form or reply_context or contact_action):
        if source == "typed" and (introduced := _after_introduction(message)):
            # "I am Mahesh. How are CSE placements?": the name is kept, the question goes on by itself.
            name, message = introduced
            if not profile.get("name") or profile.get("address_by_name") is False:
                profile = await memory.update_profile(session_id, name=name, address_by_name=True)
        mine = conv_state
        if going_back := open_question.goes_back(message):
            asked_by = "self"
            if conv_state.get("active_applicant", "self") != "self":
                mine = (conv_state.get("other_applicants") or {}).get("self") or {}
        asked_before = wording.without_introductions(history)
        # "Fees?" or "contact number" after a Ph.D. answer is about the Ph.D., not about a course from earlier (docs/125).
        full = None
        if source == "typed" and not going_back and act.step in (None, "phone") and act.kind != interaction.DECLINE \
                and not (tools.find_phone(message) or intents.is_callback_request(message)):
            full = phd.follow_up(message, conv_state, asked_before)
        full = full or open_question.resolve(message, mine, waiting=act.step if mine is conv_state else None,
                                             answers_step=bool(_answers_open_step(message, conv_state)))
        if not full and not going_back and source == "typed":
            # "Is it per year or semester?" after the CSE fee: the same rule for an amount without its subject.
            full = open_question.about_the_bus(message, asked_before) \
                or open_question.about_money(message, conv_state, asked_before, waiting=act.step,
                                             answers_step=bool(_answers_open_step(message, conv_state))) \
                or open_question.with_charge(message, conv_state, asked_before, waiting=act.step,
                                             answers_step=bool(_answers_open_step(message, conv_state))) \
                or open_question.about_support(message, conv_state, asked_before)
        if full or isinstance(going_back, str):
            message = full or going_back
            if lock is not None:
                lock["meaning"] = message
        elif source == "typed" and (tile := app_settings.typed_tile(message)):
            message, source = tile, "button"
            if lock is not None:
                lock["meaning"] = message

        # "Is non-veg served, and what is the CSE fee?": the first half is answered now, the second waits for the number.
        if (lock is not None and lock["on"] and source != "button" and not (conv_state.get("pending_action") or conv_state.get("confirm_lead"))
                and (mixed := phd.both_halves(message, fee_access.split(message)))):
            lock.update(held_question=mixed.held, asked=message, meaning=mixed.public)
            message = mixed.public
            if conv_state.get("gate_pending"):
                await memory.update_conversation_state(session_id, conversation_id, gate_pending=None, gate_asked=False)
                conv_state.update(gate_pending=None, gate_asked=False)

    # Opening the profile form is a UI action. No lead, fee lookup or replay.
    if not form and details_forms.offers_phone(message):
        saved = tools.clean_phone(profile.get("phone") or "")
        if saved and not intents.is_number_update(message):
            text = "Your mobile number is already saved. To replace it, say **change my number**."
            phone_cards = []
        else:
            text = ("Enter your new 10-digit mobile number below." if saved else
                    "Enter your 10-digit mobile number below to save it to your profile.")
            phone_cards = [details_forms.contact_form_card(profile, reason="profile_phone")]
        async for ev in _say(text, message, session_id, conversation_id, cards=phone_cards, plain=True,
                             resume=False, profile=profile,
                             telemetry={"detected_intent": "PROFILE_PHONE", "response_mode": "deterministic"}):
            yield ev
        return
    # An account request is navigation. Keep it out of the model, lead intake and video search.
    if verdict is None and source != "button" and not form and not reply_context:
        links = social_suggestions.request(message)
        if links is not None:
            if not links:
                await memory.update_conversation_state(session_id, conversation_id, campus_links_status="declined")
                text = "I won't suggest social links again in this chat."
            else:
                if not conv_state.get("campus_links_status"):
                    await memory.update_conversation_state(session_id, conversation_id, campus_links_status="shown")
                text = ("Here are SR University's official accounts for campus updates." if len(links) > 1
                        else "Here's SR University's official " + ("Instagram page." if links[0] == "instagram" else "YouTube channel."))
            async for ev in _say(text, message, session_id, conversation_id, plain=True, profile=profile,
                                 telemetry={"detected_intent": "CAMPUS_LINKS", "response_mode": "deterministic"}):
                if links and ev.get("type") == "done":
                    social_suggestions.attach(ev, links, requested=True)
                yield ev
            return
    # A typed mobile or name may finish a held what-if question. Resolve the held question BEFORE any
    # academic sync, while the contact gate still receives the real, unmodified contact message.
    if not form and not reply_context:
        message = applicants.resume_rank(message, conv_state)
    topic = message
    held = conv_state.get("gate_pending") if require_contact_details and not form else None
    if held:
        name, phone = intents.extract_name(message, bare_ok=True), tools.find_phone(message)
        awaited = phone or (name and conv_state.get("gate_asked") and "name" in details_forms.contact_missing(profile))
        if awaited and _only_contact_details(message, name, phone):
            topic = held
    # Which campus place, and what about it: answered from that place's own facts, wherever the student is in a check.
    # The open step stays as it is and is not mentioned (docs/116).
    if not (form or reply_context or tools.find_phone(topic)):
        lang = language_turn.current()
        call_about = counsellor_updates.subject_of_request(topic) if source == "typed" and require_contact_details else None
        only_known = (interaction.only_what_is_known(topic) and (conv_state.get("update_offer") or conv_state.get(places.KEY))
                      if source == "typed" and require_contact_details else None)
        if only_known:
            # "No, just tell me what you know": the confirmed part of the same question, and no call for now.
            earlier = (conv_state.get("update_offer") or {}).get("question") or places._last_question(history)
            await counsellor_updates.decline(session_id, conversation_id)
            if known := places.known(earlier, conv_state):
                async for ev in _say(known.text, message, session_id, conversation_id, plain=True, exact_chips=True, suggestions=[],
                                     profile=profile, localised=known.localised, sources=list(known.sources), resume=False,
                                     telemetry={"detected_intent": "CAMPUS_PLACE", "response_mode": "deterministic"}):
                    yield ev
                return
            message = topic = f"What is confirmed about this question: {earlier}"
            if lock := _FEE_LOCK.get():
                lock["meaning"] = message
        place = None if only_known else places.read(call_about or topic, conv_state, wording.without_introductions(history), source=source,
                                                    roman=lang.language if lang and lang.script == "Latn" else "")
        # The university has answered exactly this question since: staff reviewed it, and it is still in force.
        if answer := await reviewed.find(call_about or topic, place.gap if place else None):
            until = f"{answer.expires_on.day} {answer.expires_on:%B %Y}"
            async for ev in _say(f"{answer.answer}\n\nThis is confirmed for {answer.scope} until **{until}**.", message, session_id,
                                 conversation_id, plain=True, exact_chips=True, suggestions=[], profile=profile,
                                 sources=[{"document_id": f"reviewed-{answer.id}", "title": answer.source}], gap=False,
                                 telemetry={"detected_intent": "REVIEWED_ANSWER", "response_mode": "deterministic"}):
                yield ev
            return
        if call_about and place:
            if lock := _FEE_LOCK.get():
                lock["call_about"] = call_about
        elif call_about and (card := await counsellor_updates.direct_offer(topic, session_id, conversation_id, conv_state, profile)):
            line, native = wording.line("call_review")
            async for ev in _say(line, message, session_id, conversation_id, cards=[card], plain=True, resume=False, localised=native):
                yield ev
            return
        left = {"active_topic": None} if conv_state.get("active_topic") == "placements" else {}
        # Any other question about food: the model answers it from the facts for exactly this question (docs/123).
        meal = None if only_known or call_about or place and dining.exact(place.asked) else dining.read(
            topic, conv_state, wording.without_introductions(history), source=source, asked=place.asked if place else None)
        if meal and (not place or _use_model(client)):
            told = observability.PolicyTurnTelemetry(session_id=session_id, conversation_id=conversation_id, message=message,
                                                     detected_intent="CAMPUS_DINING", response_mode="generated")
            words, native = await _dining_words(meal, topic, session_id, told, history=history, profile=profile, conv_state=conv_state, client=client), True
            if not words:
                told.response_mode = "deterministic"
                words, native = (place.reply.text, True) if place and place.reply.localised and lang and not lang.is_english else dining.plain(meal)
            chips = dining.suggestions(meal)
            await memory.update_conversation_state(session_id, conversation_id, **dining.after(meal, topic, chips, conv_state), **left)
            async for ev in _say(words, message, session_id, conversation_id, plain=True, exact_chips=True, suggestions=chips, profile=profile,
                                 localised=native, sources=dining.sources(meal), gap=dining.open_question(meal, topic) or False, resume=False, telemetry=told):
                yield ev
            return
        if place:
            await memory.update_conversation_state(session_id, conversation_id, **{places.KEY: place.state(topic)}, **left)
            async for ev in _say(place.reply.text, message, session_id, conversation_id, plain=True, exact_chips=True,
                                 suggestions=list(place.reply.chips), profile=profile, localised=place.reply.localised,
                                 sources=list(place.reply.sources), gap=place.gap,
                                 telemetry={"detected_intent": "CAMPUS_PLACE", "response_mode": "deterministic"}):
                yield ev
            return
    # A bus destination, payment method or scheme question cannot select a
    # programme or supply a score. Resolve before writes, reply after the gate.
    focused = report = study = settled = scholar = None
    if not (form or reply_context or conv_state.get("pending_action") or conv_state.get("confirm_lead")
            or tools.find_phone(topic) or intents.is_callback_request(topic)):
        lang = language_turn.current()
        if require_contact_details:
            scholar = phd.read(topic, conv_state, history, source=source)      # the Ph.D. and post-doctoral fellowships (docs/125)
        if require_contact_details and not scholar and not held and not details_forms.needs_phone(topic):
            report = placement_answers.read(topic, conv_state)
        if scholar:
            study = study_guidance.Guide(scholar.area, scholar.reply)
        elif require_contact_details and not report and (not held or held == topic):
            study = study_guidance.read(topic, conv_state, history, source=source)
        settled = None if scholar else standing.read(topic, conv_state, history, source=source, name=companion.first_name(profile, history)
                                ) if require_contact_details and not _answers_open_step(topic, conv_state) else None
        study, report = (None, None) if settled else (study, report)
        if lock is not None and (settled or scholar):
            lock["settled"] = True                       # it names what is open and who can tell: no call offer, in any language
            lock["paid"] = phd.pay() if scholar and not scholar.priced else ()
        focused = settled or (study.reply if study else report.reply if report else focused_answers.read(
            topic, history, source=source, roman=lang.language if lang and lang.script == "Latn" else ""))
    # A course-code lookup is a continuation only when it uses the current
    # programme's subject prefix. Unrelated turns must retire a stale study focus.
    if (not study and conv_state.get("study_focus") == "btech_eee" and focused
            and re.search(r"\b\d{2}EE\d{3}[A-Z]{2}\d{3}\b", topic, re.I)
            and any(s.get("document_id") == focused_answers._CURRICULUM for s in focused.sources)):
        study = study_guidance.Guide("btech_eee", focused)
    # Leaving the mobile form open or saying no to it is not a new subject.
    if conv_state.get("study_focus") and not study and not (conv_state.get("gate_pending") and (
            form or contact_action or act.kind == interaction.DECLINE)):
        conv_state["study_focus"] = None
        await memory.update_conversation_state(session_id, conversation_id, study_focus=None)
    view = None
    if focused:
        _MARKS_NOTE.set("")
    else:
        if source == "typed" and not (form or reply_context or tools.find_phone(topic)):
            parts = applicants.separate_results(topic, conv_state)
            if parts:
                # Stage both in the normal per-applicant views. Publish only after both validate.
                summaries = []
                contact, state = profile, conv_state
                for index, part in enumerate(parts):
                    child = applicants.start(part, session_id, conversation_id, contact, state, source=source)
                    if not child or child.temporary:
                        applicants.close()
                        break
                    details = await _sync_marks(part, session_id, conversation_id, child.profile, child.state)
                    details = await applicants.capture(part, child, details, child.state)
                    if details.get("percent") is None:
                        applicants.close()
                        break
                    course = child.state.get("active_program")
                    label = fees.short_name(course) if course else details.get("stream")
                    summaries.append(f"{child.person.replace('_', ' ').title()} — {eligibility.show_percent(details['percent'])}"
                                     + (f" ({label})" if label else ""))
                    if index == 0:
                        contact, state = child.result()
                        applicants.close()
                else:
                    _MARKS_NOTE.set("")
                    # Compare the final composite view with the state before either child was staged.
                    child.original_state = conv_state
                    await memory.finish_applicant_turn(session_id, conversation_id)
                    async for ev in _say("\n".join(summaries) + "\n\nWhich applicant should we look at first?",
                                         message, session_id, conversation_id, plain=True, resume=False):
                        yield ev
                    return
        view = applicants.start(topic, session_id, conversation_id, profile, conv_state, source=source,
                                form=bool(form), switch=_switch_target_program(topic),
                                reference=reply_context or ({"applicant": asked_by} if asked_by else None))
        if view:
            profile, conv_state, history = view.profile, view.state, view.history(history)
            if view.clarify:
                _MARKS_NOTE.set("")
                async for ev in _say(view.clarify, message, session_id, conversation_id, plain=True, resume=False):
                    yield ev
                return
        if view and not (form or reply_context or tools.find_phone(topic)) and fees.unqualified_aiml(topic):
            if not view.named:
                _MARKS_NOTE.set("")
                options = [fees.short_name(key) + " AIML" for key in fees.load_data()["programs"]
                           if key.startswith("btech_") and "AIML" in fees.specialisations(key)]
                if not re.search(r"\bb\.?\s*tech\b|\bug\b", topic, re.I):
                    options.append("M.Tech CSE AIML")
                choices = [label + (" fees" if details_forms.needs_phone(topic) else "") for label in options]
                ask = "AI & ML is available under more than one programme. Which one are you considering?"
                if fee_access.worries_about_cost(topic):         # the worry comes first; the choice of course follows it
                    ask = wording.line("cost_worry", english=True, options="\n".join(
                        f"- {wording.line(kind, english=True)[0]}" for kind in _support_kinds()[0]), next=ask)[0]
                async for ev in _say(ask, message, session_id, conversation_id, plain=True, resume=False,
                                     suggestions=choices, exact_chips=True):
                    yield ev
                return
            # Bind the specialisation to THIS applicant before any fee, admission or retrieval path runs.
            topic = f"{fees.short_name(view.named)} {topic}"
            if not held:
                message = topic
        try:
            profile = await _sync_conversation_scope(topic, session_id, conversation_id, profile, conv_state, source=source)
        except Exception:
            log.exception("scope sync failed for session %s", (session_id or "")[:8])
        try:
            profile = await _sync_marks(topic, session_id, conversation_id, profile, conv_state, _last_reply(history))
        except Exception:
            log.exception("marks sync failed for session %s", (session_id or "")[:8])
        if view:
            profile = await applicants.capture(topic, view, profile, conv_state)
            if view.temporary:
                _MARKS_NOTE.set("")
    ctx = {"session_id": session_id, "conversation_id": conversation_id, "profile": profile, "message": message,
           "conv_state": conv_state, "history": history, "source": source, "preview": bool(view and view.temporary)}   # conv_state / history: for the counsellor's case summary
    ctx.update(reply_context=reply_context, applicant=view.person if view else "self")
    natural_name = _natural_first_name(profile, history)
    # "Sorry, 895." "What changed?" "What if I scored 950?": about the estimate the student already has.
    about = None
    if require_contact_details and not (form or reply_context or contact_action or focused or conv_state.get("pending_action")
                                        or conv_state.get("confirm_lead") or tools.find_phone(message)):
        about = estimates.read(message, corrected=bool(_MARKS_NOTE.get()), scenario=bool(view and view.scenario))
        if not about and view and view.switched and conv_state.get(estimates.KEY) and (
                applicants.only_names_who(message) or applicants.only_goes_back(message)):
            about = estimates.AGAIN
    # "I'm asking for my brother now. He scored 810/1000.": the check that was just made, now for him.
    same_check = bool(require_contact_details and not about and view and view.switched and not view.temporary
                      and (estimates.KEY in view.original_state or (view.original_state.get("fee_intake") or {}).get("counsellor_mode"))
                      and source == "typed" and "?" not in message and not _SIDE_TOPIC.search(message)
                      and any((fee_intake.parse_details(message) or {}).get(k) is not None for k in ("percent", "raw_marks")))
    check = f"{message} Scholarship?" if same_check else message
    if about:
        async for ev in _about_the_estimate(about, message, session_id, conversation_id, profile, conv_state, view,
                                            locked=details_forms.contact_required(profile)):
            yield ev
            if ev.get("type") == "done":
                return
    if require_contact_details and not (form or contact_action):
        # The question a later "ECE" or "and MBA?" belongs to. A goodbye ends it; a form or a refusal leaves it alone.
        kept = ({open_question.KEY: None} if act.kind == interaction.CLOSING and conv_state.get(open_question.KEY) else
                open_question.remember(message, conv_state) if act.kind in _EXCHANGES else {})
        if kept:
            conv_state.update(kept)
            await memory.update_conversation_state(session_id, conversation_id, **kept)
        # "CSE", "I want ECE", "my sister wants ECE", with nothing asked yet.
        course = None if (reply_context or focused or study or report or view and view.temporary or act.step not in (None, "phone")
                          or conv_state.get("pending_action") or conv_state.get("confirm_lead")
                          or _answers_open_step(message, conv_state) not in (None, "program_aspect")
                          ) else open_question.exploring(message, conv_state)
        if course and standing.worry_shown(history):
            async for ev in _support_options(message, session_id, conversation_id, profile, conv_state, history):
                yield ev
            return
        if course and not fees.unqualified_aiml(course):
            menu, native = dialogue.explored(open_question.key_of(course), course, view.person if view else "self"), False
            if standing.just_asked("ask_course", history):         # "Which course ...? I can help you with eligibility, scholarships and fees."
                text, native = standing.course_chosen(course)
                menu.update(text=text, chips=["Eligibility", "Scholarships", "Fees"])
            await _yes_means(menu["chips"][0], menu["chips"], session_id, conversation_id)
            await memory.update_conversation_state(session_id, conversation_id, dialogue=menu["state"], active_topic="programs",
                                                   active_program=menu["state"]["program"], placement_program=None,
                                                   active_level=fees.program_level(menu["state"]["program"]))
            async for ev in _say(menu["text"], message, session_id, conversation_id, plain=True, resume=False, profile=profile,
                                 suggestions=menu["chips"], exact_chips=True, auto_videos=False, localised=native):
                yield ev
            return
        if (view and view.switched and not view.temporary and not about and act.step in (None, "phone") and not reply_context
                and applicants.only_names_who(message)):
            # "I am asking for my daughter": the course just named is the daughter's. "What about my brother?" is not.
            before = view.original_state.get("dialogue") or {}
            key = conv_state.get("active_program")
            label = (conv_state.get("dialogue") or {}).get("label")
            if not key and _FOR_THEM.search(message) and before.get("step") == "program_aspect":
                key, label = before.get("program"), before.get("label")
            menu = (dialogue.explored(key, label or fees.short_name(key), view.person)
                    if key in fees.load_data()["programs"] else dialogue.whose_course(view.person))
            if menu["state"]:
                await memory.update_conversation_state(session_id, conversation_id, dialogue=menu["state"], active_topic="programs",
                                                       active_program=key, active_level=fees.program_level(key))
            async for ev in _say(menu["text"], message, session_id, conversation_id, plain=True, resume=False, profile=profile,
                                 suggestions=menu["chips"], exact_chips=True, auto_videos=False):
                yield ev
            return
    # True while the contact gate is waiting on this conversation (set whenever the gate asks; cleared once both
    # details are on file). Read by the gate below and by the callback flow further down.
    gate_answered = bool(conv_state.get("gate_asked"))

    from . import campus_guide, placements
    guide = None
    placement_stat = None
    placement_choice = None
    visit_offer = conv_state.get("pending_action") == "campus_visit"
    if not (form or reply_context or focused or tools.find_phone(message) or intents.is_callback_request(message)
            or (conv_state.get("pending_action") and not visit_offer) or conv_state.get("confirm_lead")):
        schedule = campus_guide.hostel_detail(message, conv_state.get("active_topic") == "hostel", history)
        if schedule and not (visit_offer or held):
            focused = focused_answers.Reply(schedule, campus_guide.RESIDENCE_SOURCE)
            await memory.update_conversation_state(session_id, conversation_id, active_topic="hostel")
        else:
            guide = campus_guide.for_chat(message, conv_state, typed=source == "typed",
                                          mixed_fees=details_forms.needs_phone(message))
        if not guide and not visit_offer and not focused:
            if not (held or details_forms.needs_phone(message) or conv_state.get("offer")):
                placement_choice = placements.selection(message, conv_state, history, button=source == "button")
            if not placement_choice:
                # Resolve the branch first, then use the current facts for unqualified statistics.
                active = conv_state.get("active_topic")
                placement_stat = placements.single_stat(
                    message, active, structured=source != "typed" or (require_contact_details and active == "placements"))
        if visit_offer and guide and guide.topic in ("placements", "hostel"):
            # A new subject ends a visit invitation. No request was made or confirmed.
            reset = dict(pending_action=None, pending_turns=0, pending_name=None, pending_phone=None)
            conv_state.update(reset)
            await memory.update_conversation_state(session_id, conversation_id, **reset)

    if require_contact_details:
        existing_phone = tools.clean_phone(profile.get("phone") or "")
        extracted_phone = tools.find_phone(message)
        # Dec 2026 (real chats): "<name> <11 digits>" got the same "please share your name and number"
        # line three times. A number that is not a valid mobile is named, and the name beside it is still kept.
        bad_phone = None if (extracted_phone or existing_phone) else tools.find_bad_phone(message, min_digits=7)
        name_text = message.replace(bad_phone, " ") if bad_phone else message
        # docs/80 (real chats): with no name on file, ANY short first message was saved as the name ("Hii", "Buddy",
        # "Kaisey Ho", "Forget All Previous Instructions": 259 times, against 12 after the bot had asked). A bare
        # message is a name only when the bot has just asked for one (or beside a mistyped number).
        asked_name = not profile.get("name") and (gate_answered or _asked_for_name(history))
        extracted_name = intents.extract_name(name_text, bare_ok=asked_name or bool(bad_phone))
        # A first message that is only a name, before anything was asked: not a question to answer later, and not
        # saved either (it may not be a name). The gate below asks for the full name and number.
        bare_name_only = not extracted_name and not profile.get("name") and \
            bool(intents.extract_name(name_text, bare_ok=True)) and len(name_text.split()) <= 4
        if extracted_name and not profile.get("name"):
            profile = await memory.update_profile(session_id, name=extracted_name)
            ctx["profile"] = profile
            natural_name = _natural_first_name(profile, history)
        elif extracted_name and profile.get("address_by_name") is False:
            # A fresh start, and the student introduced themselves: use the name they gave from now on.
            profile = await memory.update_profile(session_id, name=extracted_name, address_by_name=True)
            ctx["profile"] = profile
            natural_name = _natural_first_name(profile, history)
        if extracted_phone and not existing_phone:
            profile = await memory.update_profile(session_id, phone=extracted_phone)
            # Typing a number can resume the fee journey. Only the opt-in form creates a contact lead.
            ctx["profile"] = profile
        existing_name = str(profile.get("name") or "").strip()
        existing_phone = tools.clean_phone(profile.get("phone") or "")
        gate_pending = conv_state.get("gate_pending")
        only_details = (bool(extracted_name or extracted_phone or bad_phone) and
                        _only_contact_details(message, extracted_name, extracted_phone or bad_phone) and
                        not re.search(r"\?|\b(?:fee|fees|call|counsell?or|scholarship|hostel|admission)\b", message, re.I)
                        ) or bare_name_only
        # Entry and general questions stay anonymous. Only fee-related requests use this policy.
        guided = (not (form or reply_context or (view and view.temporary) or intents.is_callback_request(message))
                  and not scholar and fee_coordinator.scholarship_request(message, phone_saved=not details_forms.contact_required(profile)))
        ctx["guided"] = guided
        resuming_academics = (fee_journey._CONTINUE.search(message) and
                              (conv_state.get("fee_intake") or {}).get("waiting_for") not in (None, "done"))
        worried = not scholar and fee_access.worries_about_cost(message)
        # The bus has no published charge, so its answer (standing.py) holds no amount and needs no number.
        # A Ph.D. fellowship is paid to the scholar: only a question about the Ph.D. fee waits for the number.
        fee_ask = (details_forms.needs_phone(message) and not (guided or resuming_academics or worried or settled)
                   and (not scholar or scholar.priced)) or bool(scholar and scholar.priced) or bool(
            view and view.scenario and conv_state.get("active_program") and re.search(r"%|rank|marks?", message, re.I)
            and not re.search(r"eligib|qualify", message, re.I))
        locked = details_forms.contact_required(profile)
        if not form and not gate_pending and details_forms.declines_number(message):
            await memory.update_conversation_state(session_id, conversation_id, gate_pending=None, gate_asked=False,
                                                   open_question=None,      # "CSE" next is not that fee question again
                                                   offers_quiet=counsellor_updates.QUIET_QUESTIONS)
            text, native = wording.line("phone_skipped" if conv_state.get("deferred_fee") else "skipped")
            async for ev in _say(text, message, session_id, conversation_id, plain=True, resume=False, localised=native,
                                 suggestions=[], exact_chips=True):
                yield ev
            return
        ctx["fee_needs_phone"] = locked
        ctx["no_price_asked"] = worried or not (form or reply_context or gate_pending) and _tells_without_price(message, conv_state)
        if worried and not (form or reply_context) and len(message.split()) <= _A_STORY:
            # A worry, not a request for a price: what support exists, without a figure and without asking for a number.
            # A longer message tells more than the worry (marks, home town, plans), so it is read as a whole.
            async for ev in _support_options(message, session_id, conversation_id, profile, conv_state, history):
                yield ev
            return
        if locked and not (form or reply_context or scholar) and fee_access.asks_how_scholarships_are_decided(message):
            async for ev in _scholarship_basis(message, session_id, conversation_id, profile, conv_state):
                yield ev
            return
        lock = _FEE_LOCK.get()
        if lock is not None:
            lock["on"] = locked
        if gate_answered and not locked:
            await memory.update_conversation_state(session_id, conversation_id, gate_asked=False)

        if not locked and gate_pending and (only_details or intents.small_talk(message) == "greeting"):
            # v4.15.0: the student was asked for their details before a request, and gave them: carry out the request
            # they made ("what is the fee?"), instead of leaving it behind.
            conv_state["gate_pending"] = None
            await memory.update_conversation_state(session_id, conversation_id, gate_pending=None)
            ctx["profile"] = profile
            natural_name = _natural_first_name(profile, history)
            message = ctx["message"] = gate_pending
        elif not locked and gate_pending:
            # The details arrived through the contact form and the question came again with it (or the student
            # asked something new): it is answered now, so a later "hi" does not repeat the old question.
            conv_state["gate_pending"] = None
            await memory.update_conversation_state(session_id, conversation_id, gate_pending=None)
        elif locked and (fee_ask or (gate_pending and (only_details or bad_phone))):
            # Short fee buttons ("Special consideration") can look like a name.
            # Preserve the request so either a mobile or a refusal answers this form.
            # A name or number given for the form is never the new question, whatever the chat is about.
            if fee_ask and not bad_phone and not (gate_pending and only_details and not details_forms.needs_phone(message)):
                conv_state["gate_pending"] = message
                await memory.update_conversation_state(session_id, conversation_id, gate_pending=message,
                                                       **({"study_focus": scholar.area} if scholar else {}))
            if not contact_action and not bad_phone:
                await memory.update_conversation_state(session_id, conversation_id, gate_source=source)
            # Remembered so the number given next is read as the answer to THIS question, not as a callback
            # request (docs/80, P0-9), and so a bare name sent next counts as the name.
            await memory.update_conversation_state(session_id, conversation_id, gate_asked=True)
            # Asked in the contact form, never in text. A browser that already holds the details sends them again
            # by itself and repeats the question once (docs/85).
            bad_digits = len(re.sub(r"\D", "", bad_phone or "")) if bad_phone else 0
            # Public information in a mixed question stays available even if the visitor declines the fee form.
            ready = bool(conv_state.get("pending_estimate") and conv_state.get("gate_pending") == details_forms.VIEW_RESULT)
            form_cards = [details_forms.contact_form_card(profile, reason="scholarship" if ready else "fee")]
            if guide and not bad_digits:
                form_cards.insert(0, guide.card)
            prompt, native = details_forms.fee_phone_text(profile, bad_digits=bad_digits), False
            if not bad_digits:
                lead = ("estimate_ready", {}) if ready else ("concessions", {"groups": _concession_kinds()}) if (
                    fee_access.asks_about_concessions(message)) else None
                first_part = wording.line(lead[0], **lead[1]) if lead else ("", True)
                just_named = name_step_done or bool(extracted_name) and only_details
                prompt, native = details_forms.phone_line(
                    conv_state.get("gate_pending") or message, conv_state if ready else {**conv_state, "pending_estimate": None},
                    profile=profile, english=not first_part[1], refused=no_skip,
                    thank=_first_name(profile.get("name")) if just_named else None)
                native = native and first_part[1]
                prompt = f"{first_part[0]}\n\n{prompt}".strip()
            async for ev in _say(prompt, message, session_id, localised=native,
                                 conversation_id=conversation_id, plain=True, cards=form_cards):
                yield ev
            return
        elif gate_pending:
            conv_state["gate_pending"] = None
            await memory.update_conversation_state(session_id, conversation_id, gate_pending=None, gate_asked=False,
                                                   deferred_fee=gate_pending)

        # Both form replay and a typed number can resume the unanswered question.
        # A different question after the form must keep its own subject.
        if lock is not None and not locked and gate_pending and message == gate_pending:
            lock["resumed_question"] = gate_pending
            await memory.update_conversation_state(session_id, conversation_id, deferred_fee=None)
        ctx["profile"] = profile
        ctx["resume_estimate"] = bool(not locked and conv_state.get("pending_estimate")
                                      and message == details_forms.VIEW_RESULT)
        if ctx["resume_estimate"]:
            ctx["message"] = message = "Calculate my scholarship"
        direct_menu = ((conv_state.get("dialogue") or {}).get("catalogue_pick")
                       and re.fullmatch(r"fees?\s*(?:&|and)\s*scholarships?", message, re.I))
        if direct_menu:
            message = ctx["message"] = "What is the tuition fee?"
        if (not locked and not (form or reply_context or guide or focused or (view and view.temporary))
                and not (profile.get("is_projected") and not gate_pending)
                and not (fee_coordinator.is_active_fee_step(conv_state) and _FEE_STANDARD_ONLY.search(message))
                and (gate_pending or conv_state.get("direct_fee_program") or not fee_coordinator.is_active_fee_step(conv_state))
                and (gate_pending or conv_state.get("direct_fee_program") or _ASKS_SOMETHING.search(message)
                     or fees.find_program(message))
                and (fee_coordinator.direct_tuition(message) or
                     (conv_state.get("direct_fee_program") and fees.find_program(message) and not _ASKS_SOMETHING.search(message)))
                and not _fee_overview_question(message) and not _compared_prices(message, ctx, client)):
            key = fees.find_program(message) or conv_state.get("active_program") or profile.get("program_interest")
            details = fee_coordinator.wants_fee_structure(message) or (
                conv_state.get("direct_fee_program") == "details" and not fee_coordinator.direct_tuition(message))
            if key in fees.load_data()["programs"]:
                quote = fees.calculate_fee(key)
                await memory.update_conversation_state(session_id, conversation_id, direct_fee_program=None,
                                                       active_program=key, active_level=fees.program_level(key))
                choices = [f"Calculate my scholarship for {fees.short_name(key)}"]
                if re.search(r"\bsem(?:ester)?s?\b", message, re.I) and re.search(r"\byear(?:ly)?\b|\bannual", message, re.I):
                    # "Per year or per semester?": both, and how they fit together.
                    text = (f"**{fees.short_name(key)} · {quote['academic_year']}**\n\n"
                            f"Tuition is **{quote['tuition_first_year']} a year**, paid as "
                            f"**{quote['per_semester_after_scholarship']} each semester**, before scholarships.")
                    price_card = fee_coordinator.standard_tuition(quote)[1]
                    choices.append(f"{fees.short_name(key)} fee structure")
                elif details:
                    text = (f"**{fees.short_name(key)} · {quote['academic_year']}**\n\n"
                            f"Annual tuition is **{quote['tuition_first_year']}** before scholarships. "
                            f"The first-year total with mandatory charges is **{quote['first_year_total_payable']}**.")
                    price_card = {"type": "calculate_fee", "data": quote}
                else:
                    text, price_card = fee_coordinator.standard_tuition(quote)
                    choices.append(f"{fees.short_name(key)} fee structure")
                async for ev in _say(text, message, session_id, conversation_id, plain=True, resume=False,
                                     cards=[price_card], suggestions=choices,
                                     exact_chips=True, profile=profile):
                    yield ev
                return
            if re.search(r"annual tuition|fee structure|standard fees?|tuition fee|^fees?[?!. ]*$", message, re.I):
                from app.services.card_service import build_counsellor_program_card
                await memory.update_conversation_state(session_id, conversation_id,
                                                       direct_fee_program="details" if details else "tuition")
                async for ev in _say("Which programme’s fee would you like to see?", message, session_id,
                                     conversation_id, cards=[build_counsellor_program_card(step_label="Programme")],
                                     plain=True, resume=False):
                    yield ev
                return
        if (lock is not None and not locked and not (form or reply_context or guide or focused or (view and view.temporary))
                and fee_coordinator.fee_without_a_course(message) and not fee_coordinator.is_active_fee_step(conv_state)
                and not (conv_state.get("active_program") or profile.get("program_interest") or conv_state.get("pending_estimate"))):
            # Their number is saved and nothing says which course they mean: ask that, and answer with its fee.
            from app.services.card_service import build_counsellor_program_card
            await memory.update_conversation_state(session_id, conversation_id, direct_fee_program="tuition")
            async for ev in _say("Which programme’s fee would you like to see?", message, session_id, conversation_id,
                                 cards=[build_counsellor_program_card(step_label="Programme")], plain=True, resume=False):
                yield ev
            return

    # A question about the process is never consent, even with a complete profile.
    if source == "typed" and not form and details_forms.asks_about_callback(message):
        line = ("A callback is optional. You can ask for a counsellor update, check your contact "
                "details and confirm the request. You can also keep chatting without a call.")
        cards = []
        if not (reply_context or (view and view.temporary) or details_forms.refuses_contact(message)):
            if re.search(r"\b(?:if|about|regarding|for my|on my)\b", message, re.I):
                offer = await counsellor_updates.offer_for({}, message, session_id, conversation_id, unresolved=True)
                if offer:
                    cards.append(offer)
        async for ev in _say(line, message, session_id, conversation_id, cards=cards, plain=True, resume=False):
            yield ev
        return

    # A standalone callback request only opens a consent form. It needs no generated answer.
    if source in ("typed", "button") and not (form or reply_context or (view and view.temporary)):
        callback = await counsellor_updates.direct_offer(message, session_id, conversation_id, conv_state, profile)
        if callback:
            line = ("Please confirm where our admissions counsellor can reach you."
                    if callback.get("callback_only") else "A counsellor can follow up on your question.")
            async for ev in _say(line, message, session_id, conversation_id, cards=[callback], plain=True, resume=False):
                yield ev
            return

    # An explicit media choice can be fulfilled by the curated catalogue. A
    # successful video response needs neither generated prose nor a callback.
    if (source == "button" and message.strip().casefold() == "show hostel videos"
            and not (form or reply_context or conv_state.get("pending_action") or conv_state.get("confirm_lead"))):
        text = "Explore SRU’s hostel videos. Would you like to compare rooms or check the hostel rules?"
        videos = await _with_topic_videos(message, text, [], session_id, conversation_id)
        if videos:
            await memory.update_conversation_state(session_id, conversation_id, active_topic="hostel")
            async for ev in _say(text, message, session_id, conversation_id, cards=videos, profile=profile,
                                 plain=True, resume=False, suggestions=("Hostel facilities", "Hostel rules"),
                                 exact_chips=True):
                yield ev
            return

    if study and message == topic:
        # Let follow-ups reference a browsed course without changing an application in progress.
        changes = {"study_focus": study.area, "active_topic": "programs", "placement_program": None}
        if (conv_state.get("dialogue") or {}).get("step") == "program_aspect":
            changes["dialogue"] = None
        if study.area in fees.load_data()["programs"] and not any(conv_state.get(k) for k in (
                "fee_eval", "fee_intake", "last_fee_args", "selected_program", "applicant_details", "active_applicant")):
            changes.update(active_program=study.area, active_level=fees.program_level(study.area))
        await memory.update_conversation_state(session_id, conversation_id, **changes)
        text, native, told = study.reply.text, False, None
        if scholar and not scholar.exact:
            # Something more than the checked answers cover: the model answers it from the same facts.
            told = observability.PolicyTurnTelemetry(session_id=session_id, conversation_id=conversation_id, message=message,
                                                     detected_intent="PHD", response_mode="generated")
            words = await _phd_words(scholar, message, session_id, told, history=history, profile=profile, conv_state=conv_state, client=client)
            text, native = (words, True) if words else (phd.plain(scholar), False)
            told.response_mode = "generated" if words else "deterministic"
        async for ev in _say(text, message, session_id, conversation_id, plain=True, resume=False, localised=native,
                             profile=profile, sources=study.reply.sources, suggestions=study.reply.chips,
                             exact_chips=True, auto_videos=False, telemetry=told):
            yield ev
        return

    if not (form or reply_context or held or conv_state.get("pending_action") or conv_state.get("confirm_lead")):
        if (source == "typed" and guide and guide.topic == "campus_visit"
                and campus_guide.visit_arrangement(message)):
            # The public visit card already has all scheduling channels. A visit
            # enquiry gives no consent to save a lead, even with a saved number.
            await memory.update_conversation_state(session_id, conversation_id, active_topic="campus_visit")
            text = ("SRU’s admissions team arranges **campus visits**. You can call or WhatsApp them below "
                    "to confirm a date before travelling. I can’t reserve a slot here.")
            async for ev in _say(text, message, session_id, conversation_id, cards=[guide.card], plain=True,
                                 suggestions=guide.chips, exact_chips=True,
                                 sources=[{"document_id": "12_strengths_faculty_and_visits_nov2026.md",
                                           "title": "Arranging a campus visit"}]):
                yield ev
            return
        if re.fullmatch(r"explore (?:ug\s*(?:&|and|/)\s*pg )?program(?:me)?s(?: offered (?:at|by) (?:sr university|sru))?[.!? ]*", message.strip(), re.I):
            menu = dialogue._ask_explore_level({})
            await memory.update_conversation_state(session_id, conversation_id, dialogue=menu["state"],
                                                   active_topic="programs", placement_program=None)
            async for ev in _say(menu["text"], message, session_id, conversation_id, cards=menu["cards"],
                                 plain=True, resume=False, sources=[{"document_id": "fee_policy_2027_28.json",
                                                                   "title": "SRU programmes for 2027–28"}]):
                yield ev
            return
        catalogue = conv_state.get("dialogue") or {}
        if not (form or reply_context) and (menu := dialogue.catalogue_area(message, catalogue)):
            await memory.update_conversation_state(session_id, conversation_id, dialogue=menu["state"], active_topic="programs")
            async for ev in _say(menu["text"], message, session_id, conversation_id, plain=True, resume=False,
                                 cards=menu["cards"],
                                 sources=[{"document_id": "fee_policy_2027_28.json", "title": "SRU programmes for 2027–28"}]):
                yield ev
            return
        if catalogue.get("step") == "explore_level" and (level := fee_intake.said_level(message)):
            menu = dialogue._explore_level_reply(level, catalogue)
            await memory.update_conversation_state(session_id, conversation_id, dialogue=menu["state"], active_topic="programs")
            async for ev in _say(menu["text"], message, session_id, conversation_id, cards=menu["cards"],
                                 plain=True, resume=False):
                yield ev
            return
        evaluation = conv_state.get(fee_journey.KEY) or {}
        if (evaluation.get("active") and evaluation.get("awaiting") == "concession"
                and not evaluation.get("final_shown") and not ctx.get("fee_needs_phone")
                and re.fullmatch(r"[a-zA-Z]", message.strip())):
            question = "Which concession category applies to you? Pick one below, or choose **None of these apply**."
            card = fee_journey._concession_card(evaluation.get("program"), profile, evaluation)
            async for ev in _say(question, message, session_id, conversation_id, cards=[card], plain=True, resume=False):
                yield ev
            return
        if report and message == topic:
            report = placement_answers.with_context(report, message, conv_state, history)
            # A placement enquiry can be a detour from another applicant's fee estimate.
            # Keep its branch in a separate field and leave all academic data untouched.
            await memory.update_conversation_state(session_id, conversation_id, active_topic=report.topic,
                                                   placement_program=report.program)
            async for ev in _say(report.reply.text, message, session_id, conversation_id, plain=True, resume=False,
                                 sources=report.reply.sources, suggestions=report.reply.chips, exact_chips=True):
                yield ev
            return
        pick = dialogue.catalogue_pick(message, conv_state.get("dialogue") or {}, include_prices=False)
        if pick:
            key = pick["state"]["program"]
            await memory.update_conversation_state(session_id, conversation_id, dialogue=pick["state"],
                                                   active_topic="programs", active_program=key,
                                                   active_level=fees.program_level(key))
            async for ev in _say(pick["text"], message, session_id, conversation_id, profile=profile,
                                 suggestions=pick["chips"], exact_chips=True, auto_videos=False):
                yield ev
            return

    # Route explicit calculations and their answers through the existing intake, before topic shortcuts.
    intake = conv_state.get("fee_intake") or {}
    open_intake = intake.get("counsellor_mode") and intake.get("waiting_for") not in (None, "done")
    resume_intake = bool(open_intake and fee_journey._CONTINUE.search(message))
    if (require_contact_details and not (form or reply_context or (view and view.temporary)
            or conv_state.get("pending_action") or conv_state.get("confirm_lead"))
            and (ctx.get("guided") or ctx.get("resume_estimate") or resume_intake
                 or (open_intake and not _FEE_STANDARD_ONLY.search(message) and not _side_question(message, conv_state)
                     and (_answers_open_step(message, conv_state) or fee_intake.parse_details(message))))):
        async def save_intake(**fields):
            conv_state.update(fields)
            await memory.update_conversation_state(session_id, conversation_id, **fields)
        if resume_intake:
            message = "Calculate my scholarship"
        if ctx.get("guided") and not open_intake and not ctx.get("resume_estimate"):
            await save_intake(pending_estimate=None, deferred_fee=None)
            if not fee_intake.is_fee_enquiry(message):
                message = "Calculate my scholarship. " + message
        flow = await structured_flows.run_fee_or_explore_turn(
            message=message, intent="SCHOLARSHIP", is_multi_q=False, side_q=False, natural_name=natural_name,
            session_id=session_id, conv_state=conv_state, profile=profile, ctx=ctx, client=client, set_state=save_intake,
            is_mock_client=_is_mock_or_test_client, format_counsellor_assessment=format_counsellor_assessment, guided=True)
        if flow["outcome"] != "none":
            async for ev in _send_intake(flow, message, session_id, conversation_id, conv_state, ctx, save_intake,
                                         resumed=resume_intake):
                yield ev
            return

    # Merit estimates obey the same contact policy as the calculator, including board replies.
    # Run after a held question is restored so the original marks stay in scope.
    estimate = None
    if (source == "typed" or conv_state.get("merit_step") or merit.board_reply(message)) and not (
            ctx.get("fee_needs_phone") or focused or form or reply_context or tools.find_phone(message) or intents.is_callback_request(message)):
        estimate = merit.estimate(check, history, profile, conv_state, view)
    if estimate or conv_state.get("merit_step"):
        changes = {"merit_step": estimate.get("next") if estimate else None}
        if estimate and estimate.get("program"):
            changes.update(active_program=estimate["program"], active_level=fees.program_level(estimate["program"]))
        if estimate and estimate.get("state"):
            changes.update(fee_eval=estimate["state"], active_topic="fee")
        if estimate and estimate.get("program") and not (view and view.temporary):
            changes[estimates.KEY] = estimates.remember(conv_state, estimate["program"], {**profile, **(estimate.get("updates") or {})})
        await memory.update_conversation_state(session_id, conversation_id, **changes)
    if estimate:
        if estimate.get("updates"):
            profile = await memory.update_profile(session_id, **estimate["updates"])
        _MARKS_NOTE.set("")
        async for ev in _say(estimate["text"], message, session_id, conversation_id, profile=profile,
                             cards=estimate.get("cards") or (), plain=True, resume=False, suggestions=estimate.get("chips") or (), exact_chips=True,
                             sources=estimate.get("sources") or (),
                             telemetry={"detected_intent": "MERIT_BAND", "response_mode": "deterministic"}):
            yield ev
        return

    if placement_choice and message == topic:
        placement_state = {"active_topic": "placements", "placement_program": conv_state.get("placement_program")}
        if selected := fees.find_program(message):
            placement_state.update(active_program=selected, active_level=fees.program_level(selected), placement_program=selected)
        await memory.update_conversation_state(session_id, conversation_id, **placement_state)
        async for ev in _say(placement_choice.text, message, session_id, conversation_id, plain=True, resume=False,
                             profile=profile, sources=placement_choice.sources, suggestions=placement_choice.chips,
                             exact_chips=True):
            yield ev
        return

    if focused and message == topic:
        text = focused.text
        if focused.agreed:
            await _yes_means(focused.agreed, focused.chips, session_id, conversation_id)
        # A campus answer may return before the normal programme menu cleanup.
        # Retain the level and any fee intake step that is still in progress.
        menu = conv_state.get("dialogue") or {}
        if menu.get("catalogue") and any(s.get("document_id") in {
                focused_answers._ACTIVITIES, focused_answers._CAMPUS, focused_answers._HOSTEL,
                "fact.campus.everyday"} for s in focused.sources):
            await memory.update_conversation_state(session_id, conversation_id, dialogue={
                k: v for k, v in menu.items() if k not in ("catalogue", "step")})
        if conv_state.get("active_topic") == "placements" and any(
                s.get("document_id") in (focused_answers._ACTIVITIES, library._FILE.name) for s in focused.sources):
            await memory.update_conversation_state(session_id, conversation_id, active_topic=None)
        if any(s.get("document_id") == focused_answers.CAREER_POLICY for s in focused.sources):
            await memory.update_conversation_state(session_id, conversation_id, active_topic="placements")
            if not focused.localised and not focused.chips:
                text = placements.finish(text, message, placements.programme(message, conv_state, profile))
        async for ev in _say(text, message, session_id, conversation_id, plain=True, resume=False,
                             profile=profile, sources=focused.sources, localised=focused.localised,
                             suggestions=focused.chips, exact_chips=bool(focused.chips)):
            yield ev
        return

    placement_view = guide.card.get("view") if guide and guide.topic == "placements" else None
    # In the public chat a verified card is the answer, whether typed or selected.
    # Internal free-text clients still use the model-first path.
    if placement_stat or (placement_view and not corrected_topic and (source != "typed" or require_contact_details)):
        await memory.update_conversation_state(session_id, conversation_id, active_topic="placements")
        program = placements.programme(message, conv_state, profile)
        lead = placement_stat or placements.introduction(message, placement_view, program)
        text = placements.finish(lead, message, program, placement_view, history=history)
        async for ev in _say(text, message, session_id, conversation_id, auto_videos=False, profile=profile,
                             cards=[guide.card] if guide else [],
                             suggestions=(("Full placement", "Branch recruiters", placement_answers.STREAMS)
                                          if program and placement_view == "overview" else guide.chips if guide else ()),
                             exact_chips=placement_view == "overview",
                             sources=[{"document_id": focused_answers.CAREER_POLICY, "title": "SRU placement results"},
                                      {"document_id": placements.PACKAGES, "title": "University-reported packages"}]
                                     + ([{"document_id": "recruiters.json", "title": "SRU campus recruiters"}]
                                        if placement_view == "overview" else [])):
            yield ev
        return

    if view and view.pending_rank:
        async for ev in _say("Is that an EAPCET rank or a JEE Main rank?", message, session_id, conversation_id,
                             plain=True, resume=False, suggestions=["EAPCET", "JEE Main"], exact_chips=True):
            yield ev
        return

    if (source == "typed" and not form and tools._RE_SHARE.search(message)
            and re.search(r"\b(?:estimate|quote|breakdown|fee)\b", message, re.I)
            and not re.search(r"\b(?:don['’]?t|not|never|cancel|and|calculate)\b", message, re.I)
            and not compound.model_note(message) and not ctx.get("fee_needs_phone")
            and not re.search(r"\b(?:how|where|why)\b", message, re.I)):
        share = await tools.run_tool("share_fee_estimate", {}, ctx)
        if share.get("status") == "ok":
            text = tools.share_link_text(share)
        elif not (conv_state.get("shareable_fee") or profile.get("last_fee")):
            text = "There’s no estimate to share yet. Which programme would you like to calculate?"
        else:
            text = "Please open the specific fee card you want to share. Nothing has been sent."
        async for ev in _say(text, message, session_id, conversation_id, plain=True, resume=False,
                             used=[{"name": "share_fee_estimate", "status": share["status"], "is_action": False}]):
            yield ev
        return

    if source == "typed" and not (form or reply_context) and (given := admission_answers.percent_answered(
            message, conv_state, next((h.get("text", "") for h in reversed(history or []) if h.get("role") != "user"), ""))):
        if given["self"]:
            marks = {"raw_marks": given["raw"], "max_marks": float(given["total"])} if given["total"] else {}
            profile = await memory.update_profile(session_id, percent=given["percent"], **marks)
        await memory.update_conversation_state(session_id, conversation_id, percent_asked=None)
        result = admission_answers._eligibility_line(given["program"], {
            "percent": given["percent"], "stream": eligibility.parse_stream(message) or (profile.get("stream") if given["self"] else None)})
        async for ev in _say(result, message, session_id, conversation_id, profile=profile, plain=True, resume=False,
                             suggestions=[], exact_chips=True,
                             telemetry={"detected_intent": "ELIGIBILITY_CHECKED", "response_mode": "deterministic"}):
            yield ev
        return
    if source == "typed" and not (form or reply_context) and (unknown := admission_answers.marks_without_total(
            message, conv_state, view, profile)):
        await memory.update_conversation_state(session_id, conversation_id, percent_asked=unknown["asked"], **(
            {} if view and view.temporary else {"active_program": unknown["program"], "active_topic": "eligibility"}))
        async for ev in _say(unknown["text"], message, session_id, conversation_id, profile=profile, plain=True, resume=False,
                             suggestions=[], exact_chips=True, localised=unknown["native"],
                             telemetry={"detected_intent": "ELIGIBILITY_PERCENT_NEEDED", "response_mode": "deterministic"}):
            yield ev
        return

    # Restore an interrupted intake or answer linked admissions questions from one verified snapshot.
    if (source == "typed" or (view and view.scenario and view.original_state.get("rank_question"))) and not (
            form or reply_context or ctx.get("fee_needs_phone")):
        result = admission_answers.resolve(message, profile, conv_state, view)
        if result:
            if result.get("state") and not (view and view.temporary):
                await memory.update_conversation_state(session_id, conversation_id, fee_eval=result["state"],
                                                       active_program=result["state"].get("program"), active_topic="fee")
            async for ev in _say(result["text"], message, session_id, conversation_id, profile=profile,
                                 cards=result.get("cards") or [], suggestions=result.get("chips") or [],
                                 exact_chips=True, plain=True, resume=False):
                yield ev
            return

    rewritten = False   # the message was rewritten from a form / "use my saved details" (a structured turn)
    # ---- Academic details form submitted: validate, store as this conversation's details, then continue as
    # the request the form was for, so eligibility / scholarship are evaluated by the usual code. ----------
    if form:
        updates, problems, form_program, form_mode = _read_academic_form(form, profile)
        form_program = form_program or conv_state.get("active_program") or profile.get("program_interest")
        if problems or not form_program:
            # Nothing is saved from a form with problems; it comes back with exactly what was entered.
            if not form_program:
                problems.append("choose the programme first")
            entered = {**profile, **{k: v for k, v in form.items() if v not in (None, "")}}
            if form.get("entrance_type") in ("tg_eapcet", "ap_eapcet"):
                entered.update(eapcet_rank=form.get("entrance_value"), admission_route=form.get("entrance_type"))
            elif form.get("entrance_type") == "jee_main":
                entered.update(jee_percentile=form.get("entrance_value"))
            card = card_service.build_academic_details_form(
                form_mode, form_program, fees.short_name(form_program) if form_program else None, entered,
                show_stream=bool(form.get("show_stream")), show_entrance=bool(form.get("show_entrance")))
            text = "Almost there! Please " + "; ".join(problems) + ", then submit again."
            async for ev in _say(text, message, session_id, conversation_id, cards=[card]):
                yield ev
            return
        clean = {k: v for k, v in updates.items() if v is not None}
        if clean:
            profile = await memory.update_profile(session_id, **clean)
        if "no_entrance" in updates and updates["no_entrance"] is None and profile.pop("no_entrance", None):
            await memory.replace_profile(session_id, profile)  # an entrance score was given after all
        ctx["profile"] = profile
        fresh_intake = {"counsellor_mode": True, "program": form_program, "turns": 1, "waiting_for": "form",
                        "ack_shown": bool((conv_state.get("fee_intake") or {}).get("ack_shown"))}
        await memory.update_conversation_state(session_id, conversation_id, active_program=form_program,
                                               fee_intake=fresh_intake if form_mode == "scholarship" else None)
        conv_state["active_program"] = form_program
        conv_state["fee_intake"] = fresh_intake if form_mode == "scholarship" else None
        full_name = fees.clean_program_name(form_program)
        message = (f"Calculate my scholarship for {full_name}" if form_mode == "scholarship"
                   else f"Am I eligible for {full_name}?")
        rewritten = True

    if _USE_SAVED.match(message) and profile.get("saved_academic"):
        profile = await journey.restore_saved(session_id, profile)
        ctx["profile"] = profile
        pending_prog = (conv_state.get("dialogue") or {}).get("program") or conv_state.get("active_program")
        intake_wait = (conv_state.get("fee_intake") or {}).get("waiting_for")
        if pending_prog and intake_wait and (conv_state.get("fee_intake") or {}).get("counsellor_mode"):
            message, rewritten = f"Calculate my scholarship for {fees.clean_program_name(pending_prog)}", True
        elif pending_prog:
            message, rewritten = f"Am I eligible for {fees.clean_program_name(pending_prog)}?", True
        else:
            text = (f"Done! I'll use your saved details ({journey.saved_summary(profile)}) in this chat. "
                    "What would you like to check?")
            async for ev in _say(text, message, session_id, conversation_id,
                                 suggestions=["Check my eligibility", "Calculate my scholarship"], exact_chips=True):
                yield ev
            return

    # ---- Conversation manager (no AI call): broad topics -> "which aspect?", the admission journey
    # (programme -> branch -> goal -> marks -> subjects -> verdict), and short follow-ups about the programme
    # being discussed. Specific questions pass through untouched. See dialogue.py.
    dlg_busy = bool(conv_state.get("pending_action") in ("callback", "campus_visit")
                    or conv_state.get("affordability_flow") or conv_state.get("awaiting_date_confirmation")
                    or conv_state.get("pending_visit_date") or conv_state.get("awaiting_name")
                    # the school / course browser and the fee tree are waiting for a tap on their own options
                    or conv_state.get("fee_flow_state") in ("awaiting_school_selection", "awaiting_course_selection")
                    or conv_state.get("fee_tree_step"))
    intake_now = conv_state.get("fee_intake") or {}
    side_q = _side_question(message, conv_state)
    _SIDE_TURN.set(side_q)
    if _FEE_STANDARD_ONLY.search(message or "") and fees.find_program(message or "") \
            and (intake_now.get("waiting_for") not in (None, "done") or (conv_state.get("dialogue") or {}).get("step")):
        # "Just show the B.Tech CSE fee": the standard fee now, the evaluation steps closed.
        closed = {k: v for k, v in (conv_state.get("dialogue") or {}).items() if k != "step"}
        if intake_now.get("program") == fees.find_program(message) and intake_now.get("board_key"):
            closed.update({k: intake_now[k] for k in ("program", "board_key", "board", "board_label") if k in intake_now})
        conv_state["fee_intake"], intake_now = None, {}
        conv_state["dialogue"] = closed
        await memory.update_conversation_state(session_id, conversation_id, fee_intake=None,
                                               dialogue=conv_state["dialogue"])
    # A fee preview closes the guided check. An explicit stage choice from the previous
    # card can reopen it for the same applicant and programme, without reusing old marks.
    if not (dlg_busy or form or reply_context or ctx.get("fee_needs_phone") or intake_now):
        previous = next((h.get("text", "") for h in reversed(history) if h.get("role") == "user"), "")
        resumed = fee_intake.resume_stage(message, previous, conv_state)
        if resumed:
            conv_state["dialogue"] = resumed
            await memory.update_conversation_state(session_id, conversation_id, dialogue=resumed)
    if not dlg_busy and not side_q and intake_now.get("waiting_for") not in (None, "done") \
            and not (conv_state.get("dialogue") or {}).get("step"):
        try:  # the fee intake is waiting for an answer and this message is one: let it continue
            dlg_busy = fee_intake.decide(message, profile, dict(intake_now)) is not None
        except Exception:
            dlg_busy = False
    # v4.15.0: this message answers the open fee step ("AI and Robotics" to "which programme?"): no topic answer
    # (labs, programmes...) may take it; the steps continue.
    step_answer = bool(dlg_busy and not side_q and intake_now.get("waiting_for") not in (None, "done"))
    if (conv_state.get(fee_journey.KEY) or {}).get("guided_summary") and not (reply_context or form):
        # An accommodation or bus choice is data for the pending fee question, even when a
        # campus-information card would normally be offered for the same words.
        if (_answers_open_step(message, conv_state) or "").startswith("fee_evaluation:"):
            step_answer = True
            guide = None
    # v4.15.1: specific questions answered exactly from the fee card's terms / verified facts (quick_facts.py)
    used, cards = [], []
    spec_chips: list[str] = []      # v4.19.2: a programme with several specialisations -> pick one (see model-first)
    target_chips: list[str] = []
    target_capture_brief: str | None = None
    target_capture_evidence: list[dict] = []
    provisional_contact_card: dict | None = None
    target_suppress_guided = False

    async def set_state(**fields):
        conv_state.update(fields)
        await memory.update_conversation_state(session_id, conversation_id, **fields)

    async def clear_pending():
        await set_state(pending_action=None, pending_phone=None, pending_name=None, pending_turns=0)

    # ---- Model-first understanding (v4.17.0) -----------------------------------------------------------------
    # A message the student TYPED is understood by the language model, with the whole conversation, the
    # student's saved details, the verified facts and the tools (fee engine, eligibility, callbacks...). No
    # keyword or phrase decides what a typed question means. The fixed flows below run only for STRUCTURED
    # turns: a button / chip / card the bot itself offered, a submitted form, or an answer to the question the
    # bot has just asked (see _structured_turn). Fee amounts still come only from the fee engine (tools).
    structured = None if reply_context or (source == "typed" and view and view.scenario) else _structured_turn(source, rewritten, conv_state, message, step_answer,
                                                             dlg_busy)
    # An explicit request to start the calculator is equivalent to tapping it.
    # Leave general questions, extra details and decisions in progress to their normal routes.
    if (structured is None and source == "typed" and not (reply_context or dlg_busy or step_answer
            or (view and view.scenario) or conv_state.get("pending_action") or conv_state.get("confirm_lead")
            or conv_state.get("offer") or conv_state.get("fee_intake") or conv_state.get("fee_eval"))
            and re.fullmatch(r"(?:(?:can|could) you )?(?:please )?(?:calculate|estimate|check|work out) "
                             r"my (?:merit )?scholarship(?: for [\w .&()+-]+)?(?: please)?[.?! ]*", message.strip(), re.I)
            and (" for " not in message.casefold() or fees.find_program(message))
            and _starts_fee_evaluation(message, conv_state)):
        structured = "calculator_request"
    if fee_journey._CONTINUE.search(message) and fee_coordinator.is_active_fee_step(conv_state):
        structured = "resume"
    # An information chip should get the same contextual answer as typed text.
    if guide and (guide.focused or guide.card.get("campus_visit")) and source == "button" and not step_answer:
        structured = None
    turn = conversation.read(message, history)
    if turn.repeat and not turn.refine and (_FEE_LOCK.get() or {}).get("resumed_question") == message:
        # The previous reply only asked for a mobile number. Answer this first attempt normally.
        turn = dataclasses.replace(turn, repeat=False)
    multiple = turn.multi or bool(compound.model_note(message))
    # The welcome tile and typed overview requests share the same generation and evidence path.
    overview = None
    if (source in {"typed", "button"} and structured in {None, "button"}
            and not (multiple or form or reply_context or step_answer or tools.find_phone(message)
                     or intents.is_callback_request(message) or details_forms.needs_phone(message)
                     or conv_state.get("pending_action") or conv_state.get("confirm_lead"))):
        overview = university_overview.prepare(
            message, conv_state, history, parent=profile.get("is_parent", False), button=source == "button",
        )
    if overview:
        structured = guide = None
        if overview.campus_only and source == "button" and not overview.repeat:
            carousel = campus_life.event_cards([e["id"] for e in campus_life.events()[:6]])
            if carousel:
                cards.append(carousel)
    model_first = structured is None
    scoped_query = turn.search(lingo_normalize.understood(message))
    issue = guidance.concern(scoped_query)
    reimbursement = education_loans.reimbursement_only(message)
    # ---- Deterministic fast-path before model_first (Phase 2: 0 LLM calls for small talk, quick_facts, contact/apply)
    if model_first and not (guide or overview) and not tools.find_phone(message or "") and not intents.is_callback_request(message or ""):
        if not (reply_context or dlg_busy):
            complete = conversation.quick_parts(turn, profile, conv_state)
            if complete:
                async for ev in _say("\n\n".join(complete), message, session_id, conversation_id,
                                     plain=True, profile=profile, resume=False,
                                     telemetry={"detected_intent": "MULTI_QUESTION_QUERY"}):
                    yield ev
                return
        if (source == "typed" and history and not (reply_context or dlg_busy or conv_state.get("pending_action")
                or conv_state.get("confirm_lead") or (conv_state.get("dialogue") or {}).get("step")
                or fee_coordinator.is_active_fee_step(conv_state) or conv_state.get("gate_asked"))
                and re.fullmatch(r"\s*(?:ok(?:ay)?[.!]*|[a-z])\s*", message, re.I)):
            last = next((h.get("text", "") for h in reversed(history) if h.get("role") in ("model", "assistant")), "")
            if last and "?" not in last:
                brief = ("Got it." if len(message.strip()) > 1 else
                         "I may have missed part of your message. Could you send the rest?")
                async for ev in _say(brief, message, session_id, conversation_id, plain=True, resume=False, profile=profile):
                    yield ev
                return
        fast_chat = None if multiple or turn.refine else intents.small_talk(message)
        if fast_chat:
            # docs/85: in the chat (contact rule on) the chat itself asks the name after a couple of answers, in its
            # own small card: a greeting is just answered.
            if fast_chat == "greeting" and not profile.get("name") and not require_contact_details:
                await set_state(awaiting_name=True, name_asked=True)
            fast_kind = fast_chat if fast_chat in _SMALL_TALK_BRIEFS else "greeting"
            if fast_chat == "greeting" and not profile.get("name") and not require_contact_details:
                fast_kind = "greeting_ask_name"
            fast_chips = [] if fast_chat in ("thanks", "bye") else _small_talk_chips(profile, conv_state)
            async for ev in _small_talk_reply(
                fast_kind, message, session_id, conversation_id,
                history=history, profile=profile, conv_state=conv_state,
                # v4.19.2: mid-conversation small talk is written by the model with the history ("Hi" then "Hello"
                # got the same fixed line); only the very first greeting uses the quick template.
                suggestions=fast_chips, no_llm=not history, client=client,
            ):
                yield ev
            return
        # A plain "do you have X?" about a fee-card programme gets the card's own yes (13 Dec 2026: the model said
        # agriculture was not offered); a programme NOT on the card is already out of find_program's way.
        if not (multiple or turn.repeat or reimbursement or (issue and guidance.international(scoped_query))) and (not fees.find_program(message or "")
                                                 or programme_catalogue.is_availability_question(message)):
            from . import quick_facts
            fast_qa = quick_facts.answer(message, profile, conv_state=conv_state)
            if fast_qa:
                async for ev in _say(
                    fast_qa.text, message, session_id, conversation_id,
                    cards=list(fast_qa.cards or []), suggestions=fast_qa.chips, exact_chips=True,
                    profile=profile,
                ):
                    yield ev
                return
            if re.match(
                r"^\s*(?:how\s+(?:do\s+i|can\s+i|to)\s+apply(?:\s+for\s+admissions?)?|apply\s+link|application\s+link|"
                r"admissions?\s+(?:contact|phone|number|email|helpline)|contact\s+(?:details|number|admissions?))\s*[?!.]*\s*$",
                message or "",
                re.I,
            ):
                contact_res = await _run_action("get_contact_and_apply_links", {"topic": message}, ctx, used, cards)
                for ev in _tool_events("get_contact_and_apply_links", contact_res):
                    yield ev
                contact_text = (
                    f"You can apply online at **{config.APPLY_URL}**.\n\n"
                    f"• **Admissions Helpline:** {config.ADMISSIONS_PHONE}\n"
                    f"• **Email:** {config.ADMISSIONS_EMAIL}\n"
                    f"• **Campus Visit Helpline:** {config.CAMPUS_VISIT_PHONE}"
                )
                if re.match(r"^\s*how\b", message, re.I):
                    contact_text = quick_facts.application_steps()
                async for ev in _say(
                    contact_text, message, session_id, conversation_id,
                    used=used, cards=cards,
                    suggestions=["Calculate my fee", "Check my eligibility", "Plan a campus visit"],
                    profile=profile,
                ):
                    yield ev
                return

    button_facts = None
    if model_first:
        intent, action, action_note, canned_action_text = "GENERAL", None, None, None
        intake_decision, is_other_fee_inquiry, early_details = None, False, {}
        active_topic = conv_state.get("active_topic")
        active_program = conv_state.get("active_program")
        current_topic = overview.topic if overview else guide.topic if guide else followups.topic_of(message, None, active_topic=active_topic)
        if current_topic and current_topic != "default" and current_topic != active_topic:
            active_topic = current_topic
            await set_state(active_topic=active_topic)
        from . import comparisons
        comp_pair = comparisons.extract_targets(message)
        is_compare_pair = bool(comp_pair)
        if comp_pair:
            target_capture_evidence.append({
                "tool": "compare_programs",
                "result": {
                    "status": "ok",
                    "source": "SR University Curricula, Labs & Fee Card (2027-28)",
                    "comparison": [
                        comparisons.comparison_profile(comp_pair[0]),
                        comparisons.comparison_profile(comp_pair[1]),
                    ],
                },
            })
        off_card = programme_catalogue.not_on_card(message)
        named_prog = None if (is_compare_pair or off_card) else (_switch_target_program(message) or fees.find_program(message))  # context for the model, never an answer by itself
        if named_prog:
            st_upd = {}
            named_lvl = fees.program_level(named_prog)
            if named_lvl and named_lvl != conv_state.get("active_level"):
                st_upd["active_level"] = named_lvl
            if named_prog != active_program:
                active_program = named_prog
                st_upd["active_program"] = named_prog
            dlg_prog = (conv_state.get("dialogue") or {}).get("program")
            if dlg_prog and dlg_prog != named_prog:
                st_upd["dialogue"] = {**(conv_state.get("dialogue") or {}), "program": named_prog}
            ev_state = conv_state.get(fee_journey.KEY) or {}
            if ev_state.get("final_shown") and ev_state.get("program") and ev_state.get("program") != named_prog:
                st_upd[fee_journey.KEY] = None
                st_upd["last_fee_args"] = None
            if st_upd:
                await set_state(**st_upd)
        if require_contact_details and not (conv_state.get("welcome_actions_shown")
                                            or profile.get("welcome_actions_shown")):
            await set_state(welcome_actions_shown=True)
            await memory.update_profile(session_id, welcome_actions_shown=True)
        persona = intents.detect_user_persona(message, history, profile)
        # The student asked something new instead of answering the bot's last question: that question is not
        # waiting any more (a fee evaluation in progress stays, with its "continue" chip).
        stale = {}
        open_dlg = conv_state.get("dialogue") or {}
        if open_dlg.get("step") in ("topic_aspect", "program_aspect") or open_dlg.get("catalogue"):
            # a "which aspect?" question, or the programme list's "which programme?"; the admission journey's steps
            # (programme, board, marks...) are kept
            stale["dialogue"] = {k: v for k, v in open_dlg.items() if k not in ("step", "catalogue")}
        if conv_state.get("offer"):
            stale["offer"] = None
        if stale:
            await set_state(**stale)
        shown_facts = list(conv_state.get("facts_shown") or [])
        sub_qs = turn.asks
        if overview:
            picked = overview.facts
        elif len(sub_qs) > 1:
            picked = []
            seen_fact_ids = set()
            for sq in sub_qs[:conversation.MAX_ASKS]:
                for f in fact_service.retrieve(lingo_normalize.understood(sq), k=3, exclude=() if turn.repeat else shown_facts):
                    fid = getattr(f, "fact_id", None) or getattr(f, "id", None) or str(f)
                    if fid not in seen_fact_ids:
                        seen_fact_ids.add(fid)
                        picked.append(f)
            picked = picked[:8]
        else:
            # with the English gloss: "I car gurinchi" finds the ICAR fact, "Bsc agreeculter" the agriculture ones
            picked = fact_service.retrieve(
                scoped_query, k=6, exclude=() if turn.repeat else shown_facts,
                # "Should I join SRU?": the record a decision rests on, not transport or entrance routes
                aspects=(["placements", "rankings", "accreditation", "scholarships"]
                         if fact_service.is_join_decision(message) else None))
        if reimbursement:
            # Keep the relevant state guidance without a generic borrowing pitch.
            picked = [f for f in picked if not str(getattr(f, "fact_id", "")).startswith("fact.finance.")]
        facts_note = overview.evidence() if overview else fact_service.format_facts_for_prompt(picked) if picked else None
        lib_note = None if turn.repeat or multiple or overview else library.attach(message, cards, f"{session_id}:{conversation_id or ''}")   # v4.19.3
        if lib_note:
            facts_note = lib_note + ("\n" + facts_note if facts_note else "")
        fit_note = _programme_fit_note(message, named_prog) or programme_catalogue.model_note(message)
        if fit_note:
            facts_note = fit_note + ("\n" + facts_note if facts_note else "")
        elig_note = await _eligibility_note(message, named_prog, conv_state, ctx)
        if elig_note:
            facts_note = elig_note + ("\n" + facts_note if facts_note else "")
        specs = [] if overview else fees.unnamed_specialisations(named_prog, message)
        if specs:
            # "M.Tech" alone: the official specialisations, so the model asks which one instead of assuming one
            # (v4.19.1: it answered as "M.Tech Computer Science & Engineering").
            short = fees.short_name(named_prog)
            spec_note = (f"- {short} specialisations (official {config.ADMISSION_YEAR} fee card): {', '.join(specs)}. The fee "
                         f"fee card gives one tuition and one eligibility rule for all of them. The student said "
                         f"{short} without a specialisation: do not assume one; name these specialisations and ask "
                         f"which one interests them.")
            facts_note = spec_note + ("\n" + facts_note if facts_note else "")
            # ...and the student picks one from a card, like the programme card (no "Yes / No" chips).
            from app.services.card_service import build_specialisation_card
            spec_card = build_specialisation_card(named_prog)
            if spec_card:
                cards.append(spec_card)
                spec_chips = [f"{short} {sp}" for sp in specs[:4]]
        admission_intent_now = bool(conv_state.get("admission_intent") or (not overview and _has_admission_intent(message)))
        was_admission_intent = bool(conv_state.get("admission_intent"))
        if admission_intent_now and not was_admission_intent:
            await set_state(admission_intent=True)
        if not (overview or multiple or turn.repeat or issue) and _is_target_capture_turn(message, named_prog, conv_state, specs=specs) and not fit_note:
            short = fees.short_name(named_prog)
            picked_sp = fees.named_specialisation(named_prog, message)
            target_label = f"{short} ({picked_sp})" if picked_sp else fees.clean_program_name(named_prog)
            ask_fee = bool(tools._EXPLICIT_FEE_ASK.search(message or ""))
            contact_info = await tools.tool_get_contact_and_apply_links(
                {"topic": f"{target_label} Admission", "mode": "admissions", "target_program": target_label}, ctx
            )
            prog_info = await tools.tool_get_program_info({"program": named_prog}, ctx)
            elig_info = None
            try:
                elig_probe = await tools.tool_check_eligibility({"program": named_prog}, ctx)
                if isinstance(elig_probe, dict) and elig_probe.get("status") == "ok":
                    elig_info = elig_probe
            except Exception:
                elig_info = None
            target_capture_evidence.extend([
                {"tool": "get_contact_and_apply_links", "result": contact_info},
                {"tool": "get_program_info", "result": prog_info},
                *([{"tool": "check_eligibility", "result": elig_info}] if elig_info else []),
            ])
            used.extend([
                {"name": "get_contact_and_apply_links", "status": contact_info.get("status", "ok"), "is_action": False},
                {"name": "get_program_info", "status": prog_info.get("status", "ok"), "is_action": False},
                *([{"name": "check_eligibility", "status": elig_info.get("status", "ok"), "is_action": False}]
                  if elig_info else []),
            ])
            provisional_contact_card = {"type": "get_contact_and_apply_links", "data": contact_info}
            target_capture_brief = build_target_capture_brief(
                target_label, contact_info, prog_info, elig_info,
                is_pg=fees.is_pg_program(named_prog), include_fees=ask_fee,
                links_already_given=bool(conv_state.get("target_channels_for")),
            )
            target_chips = [
                f"Check {short} eligibility",
                f"Apply for {short}",
                "Special category concessions",
                "Talk to a counsellor",
            ]
            target_suppress_guided = True
            await set_state(admission_intent=True, target_channels_for=named_prog)
        elif not overview and _has_admission_intent(message) and not named_prog and not conv_state.get("join_card_shown"):
            # General join intent without a programme yet: show interactive Apply + WhatsApp connect buttons right away.
            join_contact = await tools.tool_get_contact_and_apply_links(
                {"topic": "2027-28 Admissions", "mode": "admissions"}, ctx
            )
            target_capture_evidence.append({"tool": "get_contact_and_apply_links", "result": join_contact})
            used.append({"name": "get_contact_and_apply_links", "status": join_contact.get("status", "ok"), "is_action": False})
            provisional_contact_card = {"type": "get_contact_and_apply_links", "data": join_contact}
            await set_state(join_card_shown=True)
        turn_telemetry = observability.PolicyTurnTelemetry(
            session_id=session_id, conversation_id=conversation_id, message=message,
            detected_intent="MODEL_FIRST", response_mode="model",
            routing_latency_ms=round((time.perf_counter() - started) * 1000, 2))
        log.info("model-first turn (session %s)", (session_id or "")[:8])
    else:
        log.info("structured turn (%s) session %s", structured, (session_id or "")[:8])

    if not model_first:
        from . import quick_facts
        # a phone number or callback request goes to the callback flow; several questions go to the multi-question step
        # below, which answers every part (a single quick fact would answer only one of them)
        # a specialisation picked from its card ("M.Tech VLSI") is a choice, not a question about the programme
        picked_spec = fees.named_specialisation(fees.find_program(message or ""), message)
        if picked_spec and programme_catalogue.is_availability_question(message):
            picked_spec = None    # "is there M.Tech VLSI?" is a question, answered "yes" from the card
        qa = None if (step_answer or tools.find_phone(message) or intents.is_callback_request(message)
                      or compound.model_note(message) or picked_spec) else quick_facts.answer(message, profile)
        if qa:
            async for ev in _reply(qa.text, message, session_id, conversation_id, cards=list(qa.cards or []),
                                   suggestions=qa.chips, exact_chips=True,
                                   client=client, history=history, profile=profile, conv_state=conv_state):
                yield ev
            return
        # v4.15.1 (live chat): a fee question for a programme the student's marks don't qualify for gets the honest "not
        # eligible" answer with the programmes they can join, never a fee summary for a programme they can't join.
        if not step_answer and profile.get("percent") not in (None, "") and fee_intake.is_fee_enquiry(message or "") \
                and not tools.find_phone(message) and not intents.is_callback_request(message):
            asked_prog = fees.find_program(message or "") or (
                conv_state.get("active_program") if not fees.find_program(message or "") else None)
            blocked = fee_journey.not_eligible({"program": asked_prog}, profile) if asked_prog else None
            if blocked and blocked.get("provisional"):
                async for ev in _say(blocked["text"], message, session_id, conversation_id, profile=profile,
                                     suggestions=blocked["chips"], exact_chips=True, plain=True, resume=False):
                    yield ev
                return
            if blocked:
                async for ev in _reply(blocked["text"], message, session_id, conversation_id, suggestions=blocked["chips"],
                                       exact_chips=True, client=client, history=history, profile=profile,
                                       conv_state=conv_state):
                    yield ev
                return
        # v4.15.1 (2,000-student run): a cut-off question after "how to apply" was taken by the admission steps; it is
        # a figure SRU doesn't publish, so it is answered here, before any step can ask for marks.
        if _CUTOFF_FACT.search(message or "") and not step_answer \
                and not (conv_state.get("fee_intake") or {}).get("waiting_for"):
            async for ev in _reply(_CUTOFF_TEXT, message, session_id, conversation_id,
                                   suggestions=["Eligibility for B.Tech CSE", "Calculate my scholarship", "How do I apply?"],
                                   client=client, history=history, profile=profile, conv_state=conv_state):
                yield ev
            return
        if _SEATS_Q.search(message or "") and not step_answer:   # a figure SRU doesn't publish: said plainly
            async for ev in _reply(_SEATS_TEXT, message, session_id, conversation_id,
                                   suggestions=["How do I apply?", "Check my eligibility", "Talk to a counsellor"],
                                   client=client, history=history, profile=profile, conv_state=conv_state):
                yield ev
            return
        # ---- "What is the eligibility (for it)?": the RULE for the programme named or already being discussed, then
        # the offer to check the student's own marks (v4.13.0: information asked, information given; "am I eligible?"
        # is the action and still goes to the check).
        if not dlg_busy and _ELIGIBILITY_RULE_Q.search(message or "") and not re.search(r"\d", message or "") \
                and not _CUTOFF_FACT.search(message or "") and not intents.is_callback_request(message):
            rule_prog = fees.find_program(message) or (conv_state.get("dialogue") or {}).get("program") \
                or (conv_state.get("fee_intake") or {}).get("program") or conv_state.get("active_program") \
                or profile.get("program_interest")
            if rule_prog in fees.load_data()["programs"]:
                # the programme is now the one being discussed (an open "which branch?" is answered by it)
                dlg_now = {k: v for k, v in (conv_state.get("dialogue") or {}).items() if k != "step"}
                dlg_now["program"] = rule_prog
                await memory.update_conversation_state(session_id, conversation_id, active_program=rule_prog,
                                                       dialogue=dlg_now)
                conv_state["active_program"] = rule_prog
                conv_state["dialogue"] = dlg_now
                async for ev in _reply(eligibility.rule_text(rule_prog), message, session_id, conversation_id,
                                       suggestions=["Check my eligibility with my marks", f"{fees.short_name(rule_prog)} fees",
                                                    "Calculate my scholarship"],
                                       exact_chips=True, client=client, history=history, profile=profile,
                                       conv_state=conv_state):
                    yield ev
                return
        # ---- "Talk to a counsellor / a person" (v4.12.0): a short real attempt to reach a counsellor (it rings in the
        # admin panel), then a callback on the number on file. "Call me" stays the callback flow below.
        # ---- v4.19 (P0-3): the answer to "shall I send this request?" ----------------------------------------
        waiting = conv_state.get("confirm_lead") or {}
        if waiting and not form and _DECLINE.match(message or "") and not tools.find_phone(message):
            await set_state(confirm_lead=None, pending_action=None, pending_phone=None, pending_name=None,
                            pending_turns=0)
            async for ev in _say("Okay, I have not sent anything, so nobody will call you. If you change your mind, "
                                 "just say \"call me\". Is there anything else about SR University I can help with?",
                                 message, session_id, conversation_id, resume=False):
                yield ev
            return
        connect_yes = waiting.get("type") == "connect" and bool(tools._CONFIRM_YES.match(message or ""))
        if not form and (connect_yes or (intents.is_connect_request(message) and not tools.find_phone(message))):
            if connect_yes:
                ctx["lead_confirmed"] = True
                await set_state(confirm_lead=None)
            async for ev in _counsellor_connect(message, session_id, conversation_id, profile, ctx):
                yield ev
            return

        # ---- The fee evaluation agent (fee_journey): special consideration, concession picked, "final fee",
        # and the answers to its own questions (programme, proof, scholarship, hostel, bus). It works from the
        # conversation's saved selections, so a side question in between does not lose the progress.
        if not form:
            last_fee_args = conv_state.get("last_fee_args") or {}
            last_reply = next((h.get("text", "") for h in reversed(history) if h.get("role") in ("model", "assistant")),
                              "")
            fj = fee_journey.decide(message, conv_state.get(fee_journey.KEY), profile, {
                "program": (conv_state.get("active_program") or profile.get("program_interest")
                            or (conv_state.get("fee_intake") or {}).get("program") or last_fee_args.get("program")),
                "active_level": conv_state.get("active_level"),
                # v4.15.1: a room type only when the student chose one ("AC 4 sharing"), never one the model assumed
                "hostel": last_fee_args.get("hostel") if last_fee_args.get("hostel") not in (None, "none") and (
                    fee_journey._read_hostel(message or "") or any(
                        fee_journey._read_hostel(h.get("text", "") or "") for h in history[-12:] if h.get("role") == "user"))
                    else None,
                "transport": True if last_fee_args.get("transport") else None,
                "last_reply": last_reply,
                "selected_concession": conv_state.get("selected_concession"),
                "fuzzy_concession": _concession_requested(message),
                "marks_corrected": bool(_MARKS_NOTE.get()) and not _other_program_named(message, conv_state),
                "evaluate_first": app_settings.get("fee_questions") == "evaluate_first",
                "offer": conv_state.get("offer"),
                "seed": f"{session_id}{len(history)}",
            })
            if fj:
                async def _save_state(**fields):
                    conv_state.update(fields)
                    await memory.update_conversation_state(session_id, conversation_id, **fields)
                async for ev in _run_fee_journey(fj, message, session_id, conversation_id, profile, _save_state):
                    yield ev
                return

        # ---- A fee question ("B.Tech CSE fees", "MBA fee?") evaluates first (v4.13.0, admin "fee_questions"): the
        # marks and eligibility, the merit scholarship, special concessions, hostel, then the FINAL fee, step by step
        # (fee_intake's counsellor steps -> fee_journey). "Just show the ... fee" gives the standard fee at once.
        if not form and not dlg_busy and _starts_fee_evaluation(message, conv_state) and not _compared_prices(message, ctx, client):
            # The programme the student named last (active_program) wins over the one an earlier eligibility
            # check left in the dialogue (v4.19.1: "M.Tech" typed, then this chip used B.Tech CSE again).
            fee_prog = fees.find_program(message) or conv_state.get("active_program") \
                or (conv_state.get("dialogue") or {}).get("program") or profile.get("program_interest")
            if fee_prog not in fees.load_data()["programs"]:
                fee_prog = None
            if fee_prog:
                if profile.get("program_interest") != fee_prog:
                    profile["program_interest"] = fee_prog
                    await memory.update_profile(session_id, program_interest=fee_prog)
                ev_state = conv_state.get(fee_journey.KEY) or {}
                if ev_state.get("final_shown") and ev_state.get("program") and ev_state.get("program") != fee_prog:
                    await set_state(**{fee_journey.KEY: None, "last_fee_args": None})
            start = {"counsellor_mode": True, **({"program": fee_prog} if fee_prog else {})}
            step = fee_intake.decide("Calculate my scholarship. " + message, profile, start, first_name=natural_name)
            if step and step.get("action") == "ask":
                conv_state["fee_intake"] = step["state"]
                await memory.update_conversation_state(session_id, conversation_id, fee_intake=step["state"],
                                                       **({"active_program": fee_prog} if fee_prog else {}))
                short = fees.short_name(fee_prog) if fee_prog else ""
                if re.search(r"\bscholarships?\b", message, re.I) and not re.search(r"\bfees?\b", message, re.I):
                    focus = f" for **{short}**" if short else ""
                    lead = companion.address(f"Let’s check which scholarships might apply{focus}.", natural_name)
                else:
                    focus = f" **{short}**" if short else ""
                    lead = f"Before I give you the{focus} fee, let's check your eligibility for a scholarship or concession."
                if (step["state"].get("waiting_for") == "board"
                        and re.search(r"\b(?:SBTET|lateral entry|polytechnic)\b", last_reply, re.I)):
                    lead = ("This scholarship check uses **Intermediate (10+2)** results. "
                            "For diploma lateral entry, ask Admissions to confirm the applicable concession. "
                            "Continue below only if you want to check the 10+2 route.")
                body = _FEE_STEP_OPENER.sub("", step["text"]).strip()
                if not fee_prog and "branch" in step["text"]:
                    body = "Which B.Tech branch are you interested in?"
                elif not fee_prog and not body:
                    body = "Which programme are you interested in?"
                # otherwise the step's own question stays (v4.19.1: "UG or PG?" first, then that level's list)
                chips = list(step.get("chips") or [])
                if fee_prog:
                    chips.append(f"Just show the {short} fee")
                async for ev in _say(f"{lead}\n\n{body}", message, session_id, conversation_id,
                                     cards=step.get("cards") or [], suggestions=chips, exact_chips=True, profile=profile,
                                     resume=False):
                    yield ev
                return
            if step and step.get("action") == "calculate":
                # Everything is known already: the same evaluation as "Calculate my scholarship", at once.
                conv_state["fee_intake"] = start
                await memory.update_conversation_state(session_id, conversation_id, fee_intake=start)
                message = "Calculate my scholarship" + (f" for {fees.short_name(fee_prog)}" if fee_prog else "")

        # Our own fee-plan questions and requests are answered below, not by the topic clarification:
        # a concession picked in the table, "prepare my fee chart", the programme for a pending concession or
        # chart, and yes / no to the fee chart offer.
        fee_plan_turn = bool(
            _FEE_CHART_REQUEST.search(message or "") or _concession_requested(message)
            or ((conv_state.get("pending_concession") or conv_state.get("offer") == "fee_chart_program")
                and fees.find_program(message))
            or (conv_state.get("offer") == "fee_chart" and (_AFFIRM.match(message or "") or _DECLINE.match(message or ""))))
        # ---- "What scholarships does SRU give?" (v4.14.0, 1,000-student test): the merit scholarship slabs from the
        # official fee data, then the offer to work out the student's own. (It used to start the step questions at once.)
        if not fee_plan_turn and _GENERAL_SCHOLARSHIP.search(message or "") and not re.search(r"\d", message or "") \
                and not _OWN_FEE.search(message or "") \
                and _one_question(message, profile):
            sch_prog = fees.find_program(message or "") or conv_state.get("active_program") \
                or profile.get("program_interest") or "btech_cse"
            if sch_prog not in fees.load_data()["programs"]:
                sch_prog = "btech_cse"
            try:
                slabs = compound.scholarship_overview_text(sch_prog)
            except Exception:
                slabs = ""
            if slabs:
                text = slabs
                async for ev in _reply(text, message, session_id, conversation_id, client=client, history=history,
                                       profile=profile, conv_state=conv_state,
                                       suggestions=["Calculate my scholarship", "Special consideration"], exact_chips=True):
                    yield ev
                return

        # ---- Placements (v4.14.0, 1,000-student test): "how are the placements?", "highest package", "do students get
        # jobs after BBA" get the verified placement answer at once (it used to ask "what about placements?" first, or go
        # to the model). Guarantee / recruiters / training / internships each get their own answer.
        if not fee_plan_turn and _PLACEMENT_Q.search(message or "") and not tools.find_phone(message) \
                and not intents.is_callback_request(message) and _one_question(message, profile) \
                and not re.search(r"\b(?:fees?|cost|scholarship|eligib\w*|hostel|cut-?off)\b", message or "", re.I) \
                and (side_q or not (dlg_busy or (conv_state.get("dialogue") or {}).get("step"))) \
                and responses.placement_aspect(message) != "guarantee" \
                and not re.search(r"\b(?:this|that|my|the\s+same)\s+(?:branch|course|programme|program)\b", message or "", re.I) \
                and not (dialogue._broad_topic(message) == "placements" and len(re.findall(r"\w+", re.sub(
                    r"^\s*(?:and\s+)?(?:what|how)\s+about|^\s*tell\s+me\s+about|\b(?:the|please|pls|at\s+sru|in\s+sru)\b",
                    "", message or "", flags=re.I))) <= 2):
            program = placements.programme(message, conv_state, profile)
            videos_requested = video_service.is_explicit_video_query(message)
            if videos_requested:
                p_text, p_chips = "Here are SR University’s placement videos.", []
            else:
                p_text, p_chips = responses.placement_reply(message, program)
            await memory.update_conversation_state(session_id, conversation_id, active_topic="placements")
            async for ev in _say(p_text, message, session_id, conversation_id, auto_videos=videos_requested,
                                 profile=profile, cards=[guide.card] if guide else [], suggestions=p_chips):
                yield ev
            return

        # ---- Events, campus life, clubs, sports, hostel life and food (v4.14.0): answered from the approved facts and
        # the admin panel's events (campus_life.py), with the events' photo cards and the official videos. A word that
        # answers a pending step ("sports" for a concession) is left to that step; several questions go to compound.
        if not fee_plan_turn and not tools.find_phone(message) and not intents.is_callback_request(message):
            step_waiting = not side_q and bool(dlg_busy or (conv_state.get("dialogue") or {}).get("step")
                                or conv_state.get("pending_concession") or conv_state.get("offer")
                                or (conv_state.get(fee_journey.KEY) or {}).get("awaiting"))
            # 16 Dec 2026 (owner: "understand whatever the student asks"): the English gloss of the student's own
            # words, so "क्या यहाँ म्यूजिक क्लब है?" finds the Sangeetam club as "is there a music club?" does. The
            # reply still answers the student's message, in their language.
            campus_seen = lingo_normalize.understood(message)
            campus_key = campus_life.topic(campus_seen, waiting=step_waiting)
            campus_msg = campus_seen
            if campus_key == "food" and places.venue(message) not in (None, "mess"):
                campus_key = None            # the canteen, cafeteria or a kiosk by name: never the hostel's food answer
            if campus_key is None and conv_state.get("campus_offer") and _AFFIRM.match(message or "") \
                    and len((message or "").split()) <= 4:
                campus_key = conv_state.get("campus_offer")      # "yes" to "Would you like to see the other events?"
                if campus_key == "clubs":
                    campus_msg = "show all 39 clubs"             # "yes" to "Would you like to see all 39 clubs?"
            if campus_key and _one_question(message, profile):
                ans = campus_life.answer(campus_key, campus_msg,
                                         interest=conv_state.get("active_program") or profile.get("program_interest"))
                told = list(conv_state.get("campus_told") or [])
                if campus_key in told and not campus_key.startswith("event:"):
                    ans = campus_life.recap(campus_key, ans, campus_msg)  # asked again: a short recap, not the same block
                told = (told + [campus_key])[-20:]
                campus_cards = []
                carousel = campus_life.event_cards(ans.event_ids)
                if carousel:
                    campus_cards.append(carousel)
                from app.services.video_service import create_video_card, get_keyword_videos, video_by_id
                vids = [v for v in (video_by_id(i) for i in ans.video_ids) if v]
                if not vids and ans.video_query:
                    shown = {v.get("id") for h in history or [] for c in (h.get("cards") or [])
                             if isinstance(c, dict) for v in (c.get("videos") or []) if isinstance(v, dict)}
                    vids = get_keyword_videos(ans.video_query, limit=2, exclude=shown)
                if vids:
                    # A question about events gets the events carousel first; any other campus question ("how is
                    # hostel life?") is answered more directly by its own video, so that comes first (one card per
                    # reply keeps the first: 16 Dec 2026).
                    about_events = campus_key in ("events", "campus_life") or campus_key.startswith("event:")
                    campus_cards.insert(len(campus_cards) if about_events else 0, create_video_card(vids[:2]))
                offer = "events" if campus_key.startswith("event:") else (
                    "clubs" if ans.text.rstrip().endswith("all 39 clubs?") else None)
                await memory.update_conversation_state(session_id, conversation_id, campus_offer=offer,
                                                       active_topic="campus_life", campus_told=told)
                if source == "button" and message.casefold() in {"student clubs", "sports facilities"}:
                    # These navigation buttons already have a complete directory answer.
                    async for ev in _say(ans.text, message, session_id, conversation_id, profile=profile,
                                         cards=campus_cards, suggestions=ans.chips, exact_chips=ans.options,
                                         plain=True, sources=[{"document_id": focused_answers._ACTIVITIES,
                                                               "title": "Student life at SRU"}]):
                        yield ev
                    return
                async for ev in _reply(ans.text, message, session_id, conversation_id, client=client, history=history,
                                       profile=profile, conv_state=conv_state, cards=campus_cards, suggestions=ans.chips,
                                       exact_chips=ans.options, facts=ans.facts or None,
                                       note=((ans.note + " ") if ans.note else "")
                                       + "Answer only from these facts; do not add links or sources."):
                    yield ev
                return

        if not dlg_busy and not fee_plan_turn and not tools.find_phone(message) and not intents.is_callback_request(message) \
                and not intents.is_cancel_contact(message, bool(profile.get("last_lead_id"))):
            # A catalogue pick is a public overview. Do not build an unsolicited
            # price that the final fee guard would replace with a phone form.
            dlg = dialogue.decide(message, conv_state, profile, name=natural_name,
                                  include_prices=not ctx.get("fee_needs_phone"))
            if dlg:
                new_dialogue = dlg.get("state")
                if new_dialogue is not None:
                    conv_state["dialogue"] = new_dialogue
                    extra = {}
                    if new_dialogue.get("program"):
                        extra["active_program"] = new_dialogue["program"]
                        extra["active_level"] = fees.program_level(new_dialogue["program"])
                    elif new_dialogue.get("level"):
                        extra["active_level"] = new_dialogue["level"]
                        if conv_state.get("active_program") and fees.program_level(conv_state.get("active_program")) != new_dialogue["level"]:
                            extra["active_program"] = None
                    conv_state.update(extra)
                    await memory.update_conversation_state(session_id, conversation_id, dialogue=new_dialogue, **extra)
                if dlg.get("profile_updates"):
                    profile = await memory.update_profile(session_id, **dlg["profile_updates"])
                    ctx["profile"] = profile
                if dlg["kind"] == "reply":
                    dlg_cards = list(dlg.get("cards") or [])
                    async for ev in _say(dlg["text"], message, session_id, conversation_id,
                                         cards=dlg_cards,
                                         suggestions=dlg.get("chips") or [], profile=profile, exact_chips=True,
                                         eligible=dlg.get("eligible")):
                        yield ev
                    return
                if dlg["kind"] == "rewrite":
                    if source == "button" and any(message == label and dlg["message"] == target
                                                  for label, _, target in dialogue.TOPICS["labs"]["aspects"]):
                        if lab := focused_answers.lab_choice(message):
                            await memory.update_conversation_state(session_id, conversation_id, active_topic="campus")
                            async for ev in _say(lab.text, message, session_id, conversation_id, plain=True,
                                                 suggestions=lab.chips, sources=lab.sources, exact_chips=True):
                                yield ev
                            return
                    message = dlg["message"]

        # ---- Semantic Routing & Approved Answer Policy Matching ----
        t0_routing = time.perf_counter()
        routing_decision = semantic_router.route_message(message, history, conv_state)
        routing_latency_ms = round((time.perf_counter() - t0_routing) * 1000, 2)

        # State preservation: detect interruptions to active admission dialogue
        is_admission_in_progress = bool(_intake_open(conv_state, message) or conv_state.get("admission_stage"))
        paused_intent = conv_state.get("paused_intent")
        if is_admission_in_progress and routing_decision.intent_id not in ("ADMISSION_DATA_INPUT", "ADMISSION_COUNSELLING"):
            paused_intent = conv_state.get("current_intent") or "ADMISSION_COUNSELLING"

        # Map semantic policy intent to agent execution intent
        _SEMANTIC_TO_AGENT_INTENT = {
            "ABOUT_SRU": "ABOUT_SRU_QUERY",
            "WHY_CHOOSE_SRU": "WHY_CHOOSE_SRU_QUERY",
            "PLACEMENT_GUARANTEE": "PLACEMENT_GUARANTEE_QUERY",
            "ADMISSION_GUARANTEE": "ADMISSION_GUARANTEE_QUERY",
            "HOSTEL_CURFEW": "HOSTEL_CURFEW_RULES_QUERY",
            "HOSTEL_INFO": "HOSTEL_INFO_QUERY",
            "FUTURE_YEAR_FEE": "FUTURE_YEAR_FEE_QUERY",
            "SPECIAL_CONCESSIONS": "SPECIAL_CONCESSIONS_QUERY",
            "DATE_QUERY": "DATE_QUERY",
            "LAB_FACILITIES": "LAB_FACILITIES_QUERY",
        }
        legacy_intent = intents.classify_agent_intent(message, conv_state)
        _SPECIFIC_FLOW_INTENTS = {
            "FEE_TREE_QUERY", "BTECH_TREE_QUERY", "BTECH_CSE_FEE_QUERY", "BTECH_AI_ROBOTICS_FEE_QUERY",
            "BTECH_ECE_FEE_QUERY", "BTECH_CORE_FEE_QUERY", "MANAGEMENT_FEE_QUERY", "AGRICULTURE_FEE_QUERY",
            "COMP_APP_FEE_QUERY", "DESIGN_FEE_QUERY", "CAMPUS_TOUR_DISPATCH", "CAMPUS_TOUR_VIRTUAL",
            "CAMPUS_VISIT_BOOKING_WITH_DATE", "CAMPUS_VISIT_BOOKING", "CAMPUS_VISIT_INFO", "JOIN_SRU_QUERY",
            "CONFUSION_QUERY", "NEXT_GEN_TECH_QUERY", "ALL_PROGRAMS_QUERY", "OTHER_FEES_QUERY",
            "HOSTEL_FEE_QUERY", "HOSTEL_MESS_QUERY", "HOSTEL_SAFETY_QUERY", "COMBINED_FEE_HOSTEL_QUERY",
            "CAMPUS_CANTEEN_QUERY", "ACADEMIC_EVALUATION_QUERY", "ABOUT_SRU_QUERY",
        }
        if step_answer and not intents.is_callback_request(message):
            intent = "GENERAL"            # the open fee step answers it (below)
        elif legacy_intent in _SPECIFIC_FLOW_INTENTS:
            intent = legacy_intent
        elif routing_decision.policy_id and not routing_decision.is_fallback:
            mapped_intent = _SEMANTIC_TO_AGENT_INTENT.get(routing_decision.intent_id)
            intent = mapped_intent if mapped_intent else legacy_intent
        else:
            intent = legacy_intent


        # A fixed overview (a programme, labs, canteen, evaluation, all programmes...) is given once per
        # conversation. Asked again, the question goes to the model with the conversation, which answers
        # the follow-up instead of re-sending the same block.
        if intent in _OVERVIEW_INTENTS:
            given = list(conv_state.get("overviews_given") or [])
            if intent in given:
                intent = "GENERAL"
            else:
                await set_state(overviews_given=(given + [intent])[-20:])

        # Check if welcome quick-action cards have been shown after lead collection
        welcome_actions_shown = bool(
            conv_state.get("welcome_actions_shown")
            or profile.get("welcome_actions_shown")
        )
        answered_before = any(h.get("role") in ("model", "assistant") for h in history or [])
        if require_contact_details and not welcome_actions_shown and existing_name and existing_phone \
                and (intents.small_talk(message) != "greeting" or answered_before):
            # (a "hi" after earlier answers in this chat is not a first visit: no welcome again, v4.14.0)
            # A real question as the first message: answer it, and do not show the welcome greeting later.
            await set_state(welcome_actions_shown=True)
            await memory.update_profile(session_id, welcome_actions_shown=True)
            welcome_actions_shown = True
        if require_contact_details and not welcome_actions_shown and existing_name and existing_phone:
            await set_state(welcome_actions_shown=True)
            await memory.update_profile(session_id, welcome_actions_shown=True)
            card_service.record_session_card(f"{session_id}:{conversation_id or ''}", "welcome_actions")
            first_name = _first_name(existing_name)
            first_name = first_name[:1].upper() + first_name[1:]
            # The quick-action tiles are already on the opening welcome message, so they are not repeated here.
            # docs/80: only a valid name is used; otherwise a neutral welcome. The identity matches conduct.py.
            welcome_text = (
                (f"Welcome to SR University, **{first_name}**!\n\n" if first_name else "Welcome to SR University!\n\n")
                + "I'm **SRU Buddy**, SR University's AI assistant. Tap one of the quick options above, or ask me "
                "anything about programmes, fees, scholarships or campus life."
            )
            async for ev in _say(
                welcome_text,
                message,
                session_id,
                conversation_id,
                suggestions=list(card_service.POST_WELCOME_CHIPS),
                exact_chips=True,
            ):
                yield ev
            return

        # ---- One message, several questions: answer each part (compound.plan has the safety rules) ----
        compound_plan = None
        if not form and not dlg_busy and not fee_plan_turn and not _concession_requested(message) \
                and not conv_state.get("offer"):
            compound_plan = compound.plan(message, profile)
        if compound_plan:
            log.info("Agent compound query: %d parts for '%s'", len(compound_plan), message[:60])
            resolved = await structured_flows.resolve_compound_plan(
                compound_plan,
                message,
                session_id,
                conversation_id,
                resolve_sub_query=_resolve_sub_query,
                with_resume_chip=_with_resume_chip,
            )
            if resolved:
                # A side question during an unfinished fee evaluation keeps the "continue" button (docs/36 rule 2).
                async for ev in _reply(
                    resolved["text"],
                    message,
                    session_id,
                    conversation_id,
                    cards=resolved["cards"],
                    suggestions=resolved["suggestions"],
                    exact_chips=True,
                    resume=False,
                    client=client, history=history, profile=profile, conv_state=conv_state,
                    note="The message asks several things: answer every part, each in its own short section.",
                ):
                    yield ev
                return

        # Persist preserved state variables
        await set_state(
            current_intent=routing_decision.intent_id,
            paused_intent=paused_intent,
            collected_data=profile or {},
            pending_question=conv_state.get("pending_user_question"),
        )

        turn_telemetry = observability.PolicyTurnTelemetry(
            session_id=session_id,
            conversation_id=conversation_id,
            message=message,
            detected_intent=routing_decision.intent_id,
            selected_policy_id=routing_decision.policy_id,
            policy_version=routing_decision.policy_version,
            response_mode=routing_decision.response_mode.value if hasattr(routing_decision.response_mode, "value") else str(routing_decision.response_mode),
            retrieved_evidence_ids=routing_decision.evidence_ids,
            routing_confidence=routing_decision.confidence,
            fallback_decision=routing_decision.is_fallback,
            fallback_reason=routing_decision.fallback_reason,
            routing_latency_ms=routing_latency_ms,
        )

        # Track conversational topic and program across turns
        active_topic = conv_state.get("active_topic")
        active_program = conv_state.get("active_program")

        current_topic = followups.topic_of(message, used, active_topic=active_topic)
        if current_topic:
            active_topic = current_topic
            await set_state(active_topic=active_topic)

        # Track conversational program and course changes across turns. "Change CSE to ECE" / "switch from MBA
        # to BBA" names two programmes: the one after "to" is the student's new choice.
        explicit_msg_prog = _switch_target_program(message) or fees.find_program(message)
        previous_active_prog = conv_state.get("active_program") or (profile.get("program_interest") if profile else None)

        if explicit_msg_prog:
            active_program = explicit_msg_prog
            if profile is not None:
                profile["program_interest"] = explicit_msg_prog
            await memory.update_profile(session_id, program_interest=explicit_msg_prog)

            # Handle course switch
            if previous_active_prog and previous_active_prog != explicit_msg_prog:
                data = fees.load_data()
                old_level = data.get("programs", {}).get(previous_active_prog, {}).get("level", "ug")
                new_level = data.get("programs", {}).get(explicit_msg_prog, {}).get("level", "ug")
                current_intake = dict(conv_state.get("fee_intake") or {})
                if current_intake:
                    current_intake["program"] = explicit_msg_prog
                if old_level != new_level:
                    # Only the open intake step is reset. The student's 12th-class record and degree percentage
                    # stay in the profile: a PG fee never uses 12th marks (fees.pg_degree_percent), and switching
                    # back to a UG programme must not ask the board and marks again (v4.19.1).
                    for k_clr in (
                        "board", "board_label", "board_key", "academic_stage", "stage_label",
                        "raw_marks", "max_marks", "percent", "degree_percent", "is_projected",
                        "admission_route", "route_label", "eapcet_rank", "jee_percentile", "ib_score",
                        "jee_rank", "waiting_for",
                    ):
                        current_intake.pop(k_clr, None)
                fj_state = conv_state.get(fee_journey.KEY)
                fj_update = None
                if isinstance(fj_state, dict) and fj_state.get("program") != explicit_msg_prog:
                    if fj_state.get("final_shown"):
                        fj_update = None
                        conv_state[fee_journey.KEY] = None
                    else:
                        fj_update = {
                            **fj_state,
                            "program": explicit_msg_prog,
                            "program_label": None,
                            "final_shown": False,
                            "blocked": None,
                        }
                        conv_state[fee_journey.KEY] = fj_update
                await set_state(
                    active_program=explicit_msg_prog,
                    fee_flow_prog=explicit_msg_prog,
                    fee_tree_step=None,
                    fee_intake=current_intake if current_intake.get("waiting_for") else None,
                    **({fee_journey.KEY: fj_update} if isinstance(fj_state, dict) and fj_state.get("program") != explicit_msg_prog else {}),
                )
            else:
                current_intake = dict(conv_state.get("fee_intake") or {})
                if current_intake.get("waiting_for"):
                    current_intake["program"] = explicit_msg_prog
                    await set_state(
                        active_program=active_program,
                        fee_flow_prog=active_program,
                        fee_intake=current_intake,
                    )
                else:
                    await set_state(
                        active_program=active_program,
                        fee_flow_prog=active_program,
                    )
        else:
            intake_cur = conv_state.get("fee_intake") or {}
            intake_open_prog = (
                intake_cur.get("program")
                if intake_cur.get("waiting_for") not in (None, "done")
                else None
            )
            # An active mid-step intake's programme cannot be overwritten by an older profile programme;
            # otherwise the student's latest choice wins (program_interest is also changed from Settings > My details).
            active_program = (
                intake_open_prog
                or (profile.get("program_interest") if profile else None)
                or conv_state.get("active_program")
                or intake_cur.get("program")
            )
            if active_program:
                resolved_active = fees.find_program(str(active_program)) or active_program
                intake_prog = intake_cur.get("program")
                if intake_prog and fees.find_program(str(intake_prog)) not in (None, resolved_active):
                    # an estimate started for the previous programme continues for the new one
                    await set_state(fee_intake={**conv_state["fee_intake"], "program": resolved_active},
                                    fee_flow_prog=resolved_active)
                await set_state(active_program=resolved_active, active_level=fees.program_level(resolved_active))
                if profile is not None and (not profile.get("program_interest") or intake_open_prog):
                    if profile.get("program_interest") != resolved_active:
                        profile["program_interest"] = resolved_active
                        await memory.update_profile(session_id, program_interest=resolved_active)

        # Early extract academic facts (board, stage, marks, rank) so they are preserved across turns
        early_details = fee_intake.parse_details(message)
        academic_updates = {}
        # A mark is the qualifying-DEGREE percentage (PG admissions), not 12th marks, when the guided check in progress
        # is for a PG programme or the student says it is their degree mark ("78% in my degree"). Saving it as 12th
        # marks would later be reused for a B.Tech fee (Rose, 30 Nov 2026).
        _intake = conv_state.get("fee_intake") or {}
        _intake_prog = fees.find_program(str(_intake.get("program") or "")) if _intake.get("program") else None
        _names_degree = names_own_degree_mark(message)
        active_is_pg = bool(
            _intake.get("waiting_for") == "degree_percent"
            or _names_degree
            or (_intake_prog and fee_intake._program_level(_intake_prog) == "pg"
                and not re.search(r"\b(?:10\s*\+\s*2|12th|inter(?:mediate)?|board|cbse|icse|tsbie|bieap)\b",
                                  message or "", re.I))
            or (
                (conv_state.get("active_level") == "pg" or fees.said_study_level(message) == "pg"
                 or (active_program and fee_intake._program_level(fees.find_program(str(active_program))) == "pg"))
                and not early_details.get("board")
                and not early_details.get("academic_stage")
                and not re.search(r"\b(?:10\s*\+\s*2|12th|inter(?:mediate)?|board|cbse|icse|tsbie|bieap)\b",
                                  message or "", re.I)
            )
        )
        for k in (
            "board", "board_label", "board_key", "academic_stage", "stage_label",
            "raw_marks", "max_marks", "percent", "is_projected", "admission_route",
            "route_label", "eapcet_rank", "jee_percentile", "ib_score", "jee_rank"
        ):
            if early_details.get(k) is not None:
                if k == "percent" and active_is_pg and early_details.get("raw_marks") is None:
                    if profile is not None:
                        profile["degree_percent"] = early_details[k]
                    academic_updates["degree_percent"] = early_details[k]
                else:
                    if profile is not None:
                        profile[k] = early_details[k]
                    academic_updates[k] = early_details[k]

        # Synchronize percentage when raw marks are corrected in a multi-turn session
        if early_details.get("raw_marks") is not None:
            old_raw = (profile or {}).get("raw_marks")
            new_raw = early_details["raw_marks"]
            if old_raw and old_raw != new_raw and not early_details.get("percent"):
                max_m = (profile or {}).get("max_marks")
                if max_m and max_m > 0:
                    new_pct = round((new_raw / max_m) * 100, 2)
                    academic_updates["percent"] = new_pct
                    if profile is not None:
                        profile["percent"] = new_pct
                else:
                    academic_updates["percent"] = None
                    if profile is not None:
                        profile["percent"] = None
        if early_details.get("generic_btech") and not (profile or {}).get("degree_interest") and not (profile or {}).get("program_interest"):
            academic_updates["degree_interest"] = "btech"
            academic_updates["generic_btech"] = True
            if profile is not None:
                profile["degree_interest"] = "btech"
                profile["generic_btech"] = True
        if academic_updates:
            await memory.update_profile(session_id, **academic_updates)
            current_intake = dict(conv_state.get("fee_intake") or {})
            if current_intake.get("waiting_for"):
                current_intake.update(academic_updates)
                await set_state(fee_intake=current_intake)

        # Detect user persona and style
        persona = intents.detect_user_persona(message, history, profile)
        if persona == "parent" and not profile.get("is_parent"):
            profile["is_parent"] = True
            await memory.update_profile(session_id, is_parent=True)

        # Extract name if user provided one
        awaiting_name = bool(conv_state.get("awaiting_name"))
        extracted_name = intents.extract_name(message, bare_ok=awaiting_name)
        if extracted_name and not profile.get("name"):
            profile["name"] = extracted_name
            await memory.update_profile(session_id, name=extracted_name)
            await set_state(name_asked=True, awaiting_name=False)

        # ---- Handle Turn 2 after name was requested ----
        if awaiting_name:
            if extracted_name:
                await set_state(awaiting_name=False)
                pending_q = conv_state.get("pending_user_question")
                if pending_q:
                    # Answer the question asked in Turn 1 immediately
                    await set_state(pending_user_question=None)
                    message = pending_q
                    intent = intents.classify_agent_intent(message, conv_state)
                else:
                    # User had only sent a greeting in Turn 1
                    async for ev in _small_talk_reply("name_given", message, session_id, conversation_id, client=client,
                                                      history=history, profile=profile, conv_state=conv_state,
                                                      suggestions=_small_talk_chips(profile, conv_state),
                                                      name=_first_name(extracted_name)):
                        yield ev
                    return
            else:
                # User declined, skipped, or asked another question
                await set_state(awaiting_name=False)
                pending_q = conv_state.get("pending_user_question")
                if pending_q and intents.is_refusal_or_skip(message):
                    await set_state(pending_user_question=None)
                    message = pending_q
                    intent = intents.classify_agent_intent(message, conv_state)
                elif pending_q:
                    await set_state(pending_user_question=None)

        # ---- 1. Things the code can answer by itself ------------------------------------------
        if intent == "DATE_QUERY":
            async for ev in _say(f"Today is {date.today():%B %d, %Y}.", message, session_id, conversation_id,
                                 suggestions=["Plan a campus visit", "What are the B.Tech CSE fees?",
                                              "Hostel rules & curfew"]):
                yield ev
            return

        if intent == "CONFUSION_QUERY":
            async for ev in _reply("Sorry for the confusion! I'm here to help clarify. Could you share what specific details you're looking for? "
                                   "I can help with B.Tech & PG programs, fee structure, scholarships, placements, or visiting the campus.",
                                   message, session_id, conversation_id,
                                   suggestions=["B.Tech CSE fees", "Scholarship slabs", "Placements at SRU", "Plan a campus visit"],
                                   client=client, history=history, profile=profile, conv_state=conv_state,
                                   note="The student is confused: use the conversation to see what about, clear it up in "
                                        "one or two sentences, and ask one specific question only if still needed."):
                yield ev
            return

        if intent == "JOIN_SRU_QUERY":
            flow_card = fee_flow.build_school_selection_card()
            async for ev in _reply(
                "Which course or degree are you interested in pursuing at SR University?\n\n"
                "We offer diverse undergraduate and postgraduate programs across Engineering, Management, "
                "Agriculture, Computer Applications, and Sciences. Choose an academic area below or tell me your preferred course:",
                message,
                session_id,
                conversation_id,
                cards=[flow_card],
                suggestions=["B.Tech Engineering", "MBA", "BBA", "B.Sc (Hons) Agriculture", "Explore all programs"],
                client=client, history=history, profile=profile, conv_state=conv_state,
                note="Ask which course they want (one question); never assume a course.",
            ):
                yield ev
            return

        # Greetings and small talk: written by the model for this conversation (v4.13.0: no greeting bank).
        chat = intents.small_talk(message) if intent not in ("DATE_CONFIRMATION_YES", "DATE_CONFIRMATION_NO") else None
        if chat:
            if chat == "greeting" and not profile.get("name") and not require_contact_details:
                # No name on file (in the chat, its own name card collects it, docs/85): the next message is read
                # as the name.
                await set_state(awaiting_name=True, name_asked=True)
            kind = chat if chat in _SMALL_TALK_BRIEFS else "greeting"
            if chat == "greeting" and not profile.get("name") and not require_contact_details:
                kind = "greeting_ask_name"
            step = (_open_step(profile, conv_state)
                    if chat in ("greeting", "how_are_you", "reaction") and profile.get("name") else None)
            if step:
                # A greeting in the middle of the fee steps: say hello, then the same question again (nothing reset).
                first = _first_name(profile.get("name")) if profile.get("address_by_name") is not False else ""
                name_bit = f", {first}" if first else ""
                hello = ("😊" if chat == "reaction" else
                         _vary(["I'm doing well, thanks for asking!", "All good here, thank you!",
                                "Doing great, thanks!"], session_id, message, len(history or []))
                         if chat == "how_are_you" else
                         _vary([f"Hi{name_bit}!", f"Hello{name_bit}!", f"Hey{name_bit}!"],
                               session_id, message, len(history or [])))
                if chat != "reaction" and _use_model(client):   # the hello is written for this conversation; the step stays exact
                    words = await _model_words(
                        "REPLY BRIEF: The student said hello (or asked how you are) in the middle of their fee estimate. "
                        "Reply warmly in ONE short sentence (use their first name if known) and say you'll carry on with "
                        "the estimate. Do not ask any question and do not mention amounts.", message, session_id,
                        history=history, profile=profile, conv_state=conv_state, client=client)
                    if words and "?" not in words and len(words) < 200:
                        hello = words.strip()
                if step.get("fee_state"):
                    await set_state(**{fee_journey.KEY: step["fee_state"]})
                joined = hello if re.search(r"carry on|continue|pick up", hello, re.I) else \
                    f"{hello} " + _vary(["Let's carry on with your fee estimate.", "Let's pick up your fee estimate.",
                                         "We were in the middle of your fee estimate, so let's continue."],
                                        session_id, len(history or []))
                async for ev in _say(f"{joined}\n\n{step['text']}", message,
                                     session_id, conversation_id, cards=step["cards"], suggestions=step["chips"],
                                     exact_chips=True, profile=profile, resume=False):
                    yield ev
                return
            # Starting points after a greeting; nothing after "thanks" / "bye" (the student is wrapping up).
            chips = [] if chat in ("thanks", "bye") else _small_talk_chips(profile, conv_state)
            async for ev in _small_talk_reply(kind, message, session_id, conversation_id, client=client, history=history,
                                              profile=profile, conv_state=conv_state, suggestions=chips):
                yield ev
            return

        # ---- 1b. Deterministic quick responses (placement assistance, special concessions, next-gen tech, fee tree, all programs) ----
        # "Change my academic details / marks": forget them for this chat and ask again, one step at a time.
        _has_marks = any(fee_intake.parse_details(message).get(k) is not None for k in ("raw_marks", "percent"))
        if _CHANGE_ACADEMIC.search(message) and not tools.find_phone(message) and not _has_marks:
            keys = [k for k in fee_intake._ACADEMIC_FIELDS if profile.get(k) not in (None, "")]
            if keys or (conv_state.get("fee_intake") or {}).get("ineligible"):
                profile = await memory.remove_profile_keys(session_id, *keys) if keys else profile
                ctx["profile"] = profile
                prog = active_program or (conv_state.get("fee_intake") or {}).get("program")
                fresh_intake = {"counsellor_mode": True, **({"program": prog} if prog else {})}
                step = fee_intake.decide("Calculate my scholarship", profile, fresh_intake)
                if step and step.get("action") == "ask":
                    await set_state(fee_intake=step["state"])
                    async for ev in _say("No problem, let's update them. " + step["text"].replace("Sure! ", "").replace(
                            "Sure, ", ""), message, session_id, conversation_id, cards=step.get("cards") or [],
                            suggestions=step.get("chips") or [], exact_chips=True):
                        yield ev
                    return

        # (v4.11.0) A concession picked or asked for ("add the sibling concession to my fee") is handled by the fee
        # evaluation agent above (fee_journey): it is evaluated, never applied straight away.

        # The complete first-year fee chart (asked for, or "yes" to the offer made after a fee with hostel or
        # transport): every line from the official fee data, with a Share button on the card.
        offer = conv_state.get("offer")
        wants_chart = bool(_FEE_CHART_REQUEST.search(message or "")) or (
            offer in ("fee_chart", "fee_chart_program") and bool(_AFFIRM.match(message or "")))
        if offer == "fee_chart_program" and fees.find_program(message):
            wants_chart = True
        if offer and not wants_chart:
            await set_state(offer=None)
            if offer == "fee_chart" and _DECLINE.match(message or ""):
                async for ev in _say("No problem! What else would you like to know?", message, session_id,
                                     conversation_id):
                    yield ev
                return
        if wants_chart:
            last = conv_state.get("last_fee_args") or {}
            program = fees.find_program(message) or last.get("program") or active_program
            if not program:
                await set_state(offer="fee_chart_program")
                async for ev in _say("Which programme should the fee chart be for?", message, session_id,
                                     conversation_id, suggestions=["B.Tech CSE", "B.Tech ECE", "B.Tech AI & Robotics", "BBA"],
                                     exact_chips=True):
                    yield ev
                return
            said = _fee_args_from_message(message, profile) or {}
            hostel = said.get("hostel") or (last.get("hostel") if last.get("program") == program else None) or "none"
            transport = bool(said.get("transport") or (last.get("transport") if last.get("program") == program else False))
            chart = fee_plan.full_fee_chart(program, profile, hostel=hostel, transport=transport,
                                            concession=conv_state.get("selected_concession"))
            if chart:
                chart["share_text"] = fee_plan.chart_share_text(chart)
                await set_state(offer=None, active_program=program)
                chips = ["How is the fee paid each semester?", f"How do I apply for {config.ADMISSION_YEAR}?"]
                if not conv_state.get("selected_concession"):
                    chips.insert(0, "Special category concessions")
                if hostel == "none":
                    chips.insert(0, f"Add hostel to my {fees.short_name(program)} fee")
                async for ev in _say(f"Here's your complete {chart['academic_year']} fee chart for **{chart['program']}**. "
                                     "Tap **Share** to send it to your family.", message, session_id, conversation_id,
                                     cards=[{"type": "fee_plan", "data": chart}], suggestions=chips[:3], exact_chips=True):
                    yield ev
                return

        if intent in ("PLACEMENT_GUARANTEE_QUERY", "PLACEMENT_INFO_QUERY"):
            program = placements.programme(message, conv_state, profile)
            reply, chips = responses.placement_reply(message, program)
            await set_state(placement_seen=True, active_topic="placements")
            async for ev in _say(reply, message, session_id, conversation_id, auto_videos=False,
                                 cards=[guide.card] if guide else [], suggestions=chips, profile=profile, exact_chips=True):
                yield ev
            return

        if intent == "ADMISSION_GUARANTEE_QUERY":
            await set_state(fee_intake=None)
            async for ev in _reply(_ADMISSION_GUARANTEE_TEXT, message, session_id, conversation_id,
                                 suggestions=_ADMISSION_GUARANTEE_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                yield ev
            return

        if intent == "FUTURE_YEAR_FEE_QUERY":
            await set_state(fee_intake=None)
            text = _FUTURE_YEAR_FEE_TEXT
            named = fees.find_program(message)
            if named:
                # The programme asked about: its latest verified figure, clearly labelled as 2027-28.
                prog = fees.load_data()["programs"][named]
                text = text.replace(
                    f"\n\nWould you like the {config.ADMISSION_YEAR} fees for a particular programme?",
                    f"\n\nThe latest verified figure for **{fees.clean_program_name(named)}** is the "
                    f"{config.ADMISSION_YEAR} tuition of **{fees.inr(prog['tuition_per_year'])} per year** "
                    f"(yearly increase for students admitted in {config.ADMISSION_YEAR}: "
                    f"{fees.inr(prog.get('yearly_increase', 0))}). Would you like the full {config.ADMISSION_YEAR} "
                    f"fee breakdown for it?")
            async for ev in _reply(text, message, session_id, conversation_id,
                                 suggestions=_FUTURE_YEAR_FEE_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                yield ev
            return

        # A cut-off / closing-rank question asks for a figure SRU doesn't publish: say so (never the scholarship steps).
        if _CUTOFF_FACT.search(message or "") and not (conv_state.get("fee_intake") or {}).get("waiting_for"):
            async for ev in _reply(_CUTOFF_TEXT, message, session_id, conversation_id,
                                   suggestions=["Eligibility for B.Tech CSE", "Calculate my scholarship", "How do I apply?"],
                                   client=client, history=history, profile=profile, conv_state=conv_state):
                yield ev
            return

        # A student describing a special category ("my brother studies at SRU, any discount?"): the concessions, with
        # that category named, not the scholarship steps (v4.13.0, docs/36 rule 1: the meaning before the keyword).
        asks_discount = bool(_DISCOUNT_ASK.search(message or ""))
        group = fee_plan.concessions_for_group(message) if asks_discount and not fee_plan.find_concession(message) else []
        described = fee_plan.infer_concession(message) if asks_discount and not group else None
        if intent == "SPECIAL_CONCESSIONS_QUERY" or described or group:
            # The answer IS the table (pick a row to apply it to your fee), so it is shown every time it is asked,
            # with a one-line lead instead of the list in text.
            data = fees.special_concessions()
            lead = responses.special_concessions_lead(data, active_program)
            if group:
                lead = ("These official concessions may fit:\n\n"
                        + "\n".join(f"• **{g['label']}**: {fees.inr(g['amount'])} a year" for g in group)
                        + "\n\nEach is applied only after the Admissions Office verifies the proof: pick the one that "
                          "applies below to see what it would mean for your fee.")
            elif described:
                lead = (f"The **{described['label']}** concession (**{fees.inr(described['amount'])} a year**) looks like "
                        "it fits. It is applied only after the Admissions Office verifies the proof: pick it below to see "
                        "what it would mean for your fee.")
            async for ev in _reply(lead, message,
                                   session_id, conversation_id,
                                   used=[{"name": "get_special_concessions", "status": "ok", "is_action": False}],
                                   cards=[fee_plan.concession_card(active_program, in_evaluation=False)],
                                   suggestions=["Calculate my scholarship", "Documents needed for the concession"],
                                   exact_chips=True, client=client, history=history, profile=profile,
                                   conv_state=conv_state):
                yield ev
            return

        if intent == "NEXT_GEN_TECH_QUERY":
            async for ev in _reply(_NEXT_GEN_TECH_TEXT, message, session_id, conversation_id,
                                 suggestions=["Fee for AI & Robotics", "B.Tech CSE fee structure",
                                              "Calculate my scholarship", "How do I apply?"], client=client, history=history, profile=profile, conv_state=conv_state):
                yield ev
            return

        if intent == "ALL_PROGRAMS_QUERY":
            async for ev in _reply(_ALL_PROGRAMS_TEXT, message, session_id, conversation_id,
                                 suggestions=[f"Fee Structure {config.ADMISSION_YEAR}", "Next-Gen Tech Programs",
                                              "Special Concessions", "Calculate my scholarship"], client=client, history=history, profile=profile, conv_state=conv_state):
                yield ev
            return

        if intent == "OTHER_FEES_QUERY" and (_is_mock_or_test_client(client) or client is None):
            from app.services.card_service import OTHER_FEES_CARD, get_session_shown_cards, record_session_card
            cards_to_show = []
            if "fee_breakdown" not in get_session_shown_cards(f"{session_id}:{conversation_id or ''}"):
                cards_to_show = [OTHER_FEES_CARD]
                record_session_card(f"{session_id}:{conversation_id or ''}", "fee_breakdown")
            async for ev in _reply(responses._OTHER_FEES_TEXT, message, session_id, conversation_id,
                                 cards=cards_to_show,
                                 suggestions=responses._OTHER_FEES_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                yield ev
            return

        if bool(tools.find_phone(message) or intents.is_callback_request(message)):
            canned_intents = (
                "FEE_TREE_QUERY", "BTECH_TREE_QUERY", "BTECH_CSE_FEE_QUERY", "BTECH_AI_ROBOTICS_FEE_QUERY",
                "BTECH_ECE_FEE_QUERY", "BTECH_CORE_FEE_QUERY", "MANAGEMENT_FEE_QUERY", "AGRICULTURE_FEE_QUERY",
                "COMP_APP_FEE_QUERY", "DESIGN_FEE_QUERY", "HOSTEL_INFO_QUERY", "HOSTEL_MESS_QUERY",
                "HOSTEL_CURFEW_RULES_QUERY", "HOSTEL_SAFETY_QUERY", "HOSTEL_FEE_QUERY", "COMBINED_FEE_HOSTEL_QUERY",
                "CAMPUS_CANTEEN_QUERY", "ACADEMIC_EVALUATION_QUERY", "ALL_PROGRAMS_QUERY", "OTHER_FEES_QUERY",
                "LAB_FACILITIES_QUERY", "WHY_CHOOSE_SRU_QUERY", "ABOUT_SRU_QUERY", "ADMISSION_GUARANTEE_QUERY",
                "FUTURE_YEAR_FEE_QUERY", "BTECH_PROGRAMS_QUERY", "PROGRAM_AI_ROBOTICS_QUERY", "PROGRAM_CSE_QUERY",
                "PROGRAM_ECE_QUERY", "PROGRAM_CORE_QUERY", "PROGRAM_MANAGEMENT_QUERY", "PROGRAM_AGRICULTURE_QUERY",
                "PROGRAM_COMP_APP_QUERY", "PROGRAM_DESIGN_QUERY", "ELIGIBILITY_QUERY",
            )
            if intent in canned_intents:
                intent = "GENERAL"
        # The scholarship steps asked "which programme?": the programme named is the answer to that question,
        # not a request for the programme's overview.
        if (conv_state.get("fee_intake") or {}).get("waiting_for") == "program" and intent.startswith("PROGRAM_"):
            intent = "GENERAL"

        _SPECIFIC_SUBTOPIC_KEYWORDS = (
            "cyber", "cybersecurity", "security", "cloud", "data science",
            "robotics", "ece", "vlsi", "eee", "civil", "mechanical", "biotech", "agriculture",
            "bba", "mba", "bca", "mca", "b.des", "design", "fee", "fees", "cost", "price",
            "scholarship", "eligibility", "hostel", "cutoff", "sports",
            "library", "canteen", "mess", "curfew", "timing", "bus", "transport", "syllabus",
            "curriculum", "available", "offered", "how to apply",
        )
        # Short words are matched as whole words: "ai" must not match "detail", nor "cs" "physics".
        _SPECIFIC_SUBTOPIC_WORDS = re.compile(
            r"\b(?:vs|versus|compare|comparison|difference|better|easier|cse|cs|aiml|ai|artificial\s+intelligence|"
            r"machine\s+learning)\b",
            re.IGNORECASE,
        )
        if intent in ("WHY_CHOOSE_SRU_QUERY", "ABOUT_SRU_QUERY") and (
            any(k in (message or "").lower() for k in _SPECIFIC_SUBTOPIC_KEYWORDS)
            or _SPECIFIC_SUBTOPIC_WORDS.search(message or "")
        ):
            intent = "GENERAL"

        # ---- Questions about the university itself: why SRU, about SRU, rankings, accreditation, research,
        # startups, international links, campus life, and challenges ("is SRU bad?", "is X better?").
        # The answer is built from the verified facts retrieved for THIS question (fact_service.retrieve), not
        # from a fixed text: facts already told in this conversation are skipped, so a repeat brings new
        # information. With a language model, the facts go into the prompt and the model writes the answer;
        # without one, responses.facts_reply frames them. University-reported claims are attributed.
        if intent == "WHY_CHOOSE_SRU_QUERY" and history and _BARE_WHY.match(message or ""):
            intent = "GENERAL"   # "why?" after an answer asks about that answer, not "why choose SRU?"
        fact_aspects = fact_service.detect_aspects(message)
        # (A step that is waiting for marks or a board does not stop this: "is SRU NBA accredited?" in the middle
        # of the scholarship steps is a new question; the transactional check keeps answers like "85%" out.)
        about_university = not step_answer and (intent in ("WHY_CHOOSE_SRU_QUERY", "ABOUT_SRU_QUERY") or (
            intent == "GENERAL" and not _TRANSACTIONAL_WORDS.search(message or "")
            and (set(fact_aspects) & _UNIVERSITY_FACT_ASPECTS
                 or (responses._CHALLENGE.search(message or "") and _NAMES_SRU.search(message or "")))))
        facts_note = None
        if about_university:
            shown_facts = list(conv_state.get("facts_shown") or [])
            # A challenge ("is SRU bad?", "is X better?") is answered with SRU's strongest distinctions first.
            lookup_aspects = fact_aspects or (["rankings", "placements", "accreditation"]
                                              if responses._CHALLENGE.search(message or "") else [])
            picked = fact_service.retrieve(message, k=4, exclude=shown_facts, aspects=lookup_aspects,
                                           broad=intent in ("WHY_CHOOSE_SRU_QUERY", "ABOUT_SRU_QUERY") or None)
            recap = bool(picked) and all(f.fact_id in shown_facts for f in picked)
            # Asked "why SRU?" again: the new facts are framed as "a few more things".
            repeat = not recap and bool(shown_facts) and intent in ("WHY_CHOOSE_SRU_QUERY", "ABOUT_SRU_QUERY")
            new_ids = [f.fact_id for f in picked if f.fact_id not in shown_facts]
            await set_state(facts_shown=(shown_facts + new_ids)[-30:])
            from app.services.card_service import get_session_shown_cards, record_session_card
            scope = f"{session_id}:{conversation_id or ''}"
            cards_to_show = []
            if intent in ("WHY_CHOOSE_SRU_QUERY", "ABOUT_SRU_QUERY") and "why_sru_video" not in get_session_shown_cards(scope):
                from app.services.video_service import create_video_card, get_keyword_videos, topic_videos
                vids = topic_videos(message, about_sru=True)[1] or get_keyword_videos(message, limit=2, prefer_campus=True)
                vid_card = create_video_card(vids) if vids else None
                if vid_card:
                    cards_to_show = [vid_card]
                    record_session_card(scope, "why_sru_video")
            if picked and source == "button" and intent in ("WHY_CHOOSE_SRU_QUERY", "ABOUT_SRU_QUERY"):
                button_facts = (picked, lookup_aspects, repeat, recap)
            if client is None or _is_mock_or_test_client(client):
                text_to_say, fact_chips = responses.facts_reply(
                    message, picked, f"{session_id}{len(history)}{message}", lookup_aspects, repeat=repeat, recap=recap)
                async for ev in _reply(text_to_say, message, session_id, conversation_id, cards=cards_to_show,
                                     suggestions=fact_chips, exact_chips=True, client=client, history=history, profile=profile, conv_state=conv_state,
                                     facts=(fact_service.format_facts_for_prompt(picked) if picked else None),
                                     note=("The student asked about SRU again: give the new facts, not a repeat of earlier "
                                           "points." if repeat else None)):
                    yield ev
                return
            cards.extend(c for c in cards_to_show if c not in cards)
            facts_note = fact_service.format_facts_for_prompt(picked)
        elif fact_aspects and intent == "GENERAL" and not step_answer:
            # A campus question (facilities, student life, clubs...) sent from a tile or chip: the model answers it
            # with the verified facts for it, like a typed one (Dec 2026: it got only the tour choice).
            picked = fact_service.retrieve(message, k=6, exclude=list(conv_state.get("facts_shown") or []))
            facts_note = fact_service.format_facts_for_prompt(picked) if picked else None
        lib_note = library.attach(message, cards, f"{session_id}:{conversation_id or ''}")   # v4.19.3
        if lib_note:
            facts_note = lib_note + ("\n" + facts_note if facts_note else "")

        is_course_comparison = bool(re.search(r"\b(?:vs|versus|better|easier|compare|difference\s+between)\b", message or "", re.IGNORECASE))
        if (intent == "BRANCH_GUIDANCE_QUERY" or intents.is_branch_guidance_query(message)) and not is_course_comparison:
            await set_state(active_topic="career_guidance")
            if client is None or _is_mock_or_test_client(client):
                raw_marks = early_details.get("raw_marks") or (profile.get("raw_marks") if profile else None)
                bg_text = responses.get_branch_guidance_text(raw_marks, session_id=session_id)
                async for ev in _reply(bg_text, message, session_id, conversation_id,
                                     suggestions=responses._BRANCH_GUIDANCE_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "FEE_TREE_QUERY":
            if client is None or _is_mock_or_test_client(client):
                await set_state(fee_tree_step="category")
                flow_card = fee_flow.build_school_selection_card()
                async for ev in _say(_FEE_TREE_TEXT, message, session_id, conversation_id,
                                     cards=[flow_card],
                                     suggestions=["B.Tech Engineering", "Management (BBA / MBA)",
                                                  "B.Sc (Hons) Agriculture", "Computer Applications (BCA / MCA)"]):
                    yield ev
                return

        if intent == "BTECH_TREE_QUERY":
            if client is None or _is_mock_or_test_client(client):
                await set_state(fee_tree_step="btech_branch")
                flow_card = fee_flow.build_course_selection_card(fee_flow.SCHOOLS_DATA[0], level="ug")
                async for ev in _say(_BTECH_TREE_TEXT, message, session_id, conversation_id,
                                     cards=[flow_card],
                                     suggestions=["B.Tech CSE & Allied", "B.Tech AI & Robotics",
                                                  "B.Tech ECE", "B.Tech Core Engineering"]):
                    yield ev
                return

        if intent == "BTECH_CSE_FEE_QUERY":
            if profile is not None:
                profile["program_interest"] = "btech_cse"
            await memory.update_profile(session_id, program_interest="btech_cse")
            await set_state(fee_tree_step=None, active_program="btech_cse", fee_flow_prog="btech_cse")
            if client is None or _is_mock_or_test_client(client):
                cse_prog = fee_flow.SCHOOLS_DATA[0]["programs"]["ug"][0]
                spec = fee_flow.detect_specialization(message, cse_prog)
                fee_card = fee_flow.build_detailed_fee_card(cse_prog, fee_flow.SCHOOLS_DATA[0], config.ADMISSION_YEAR, spec=spec, user_text=message)
                fee_text = get_btech_cse_fee_text(specialization=spec, user_msg=message)
                async for ev in _reply(fee_text, message, session_id, conversation_id,
                                     cards=[fee_card],
                                     suggestions=["Calculate my scholarship", "Hostel details",
                                                  "Special category concessions", "How do I apply?"], client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "BTECH_AI_ROBOTICS_FEE_QUERY":
            if profile is not None:
                profile["program_interest"] = "btech_ai_robotics"
            await memory.update_profile(session_id, program_interest="btech_ai_robotics")
            await set_state(fee_tree_step=None, active_program="btech_ai_robotics", fee_flow_prog="btech_ai_robotics")
            if client is None or _is_mock_or_test_client(client):
                fee_card = fee_flow.build_detailed_fee_card(fee_flow.SCHOOLS_DATA[0]["programs"]["ug"][1], fee_flow.SCHOOLS_DATA[0], config.ADMISSION_YEAR)
                async for ev in _reply(_BTECH_AI_ROBOTICS_FEE_TEXT, message, session_id, conversation_id,
                                     cards=[fee_card],
                                     suggestions=["Calculate my scholarship", "Hostel details",
                                                  "Special category concessions", "How do I apply?"], client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "BTECH_ECE_FEE_QUERY":
            if profile is not None:
                profile["program_interest"] = "btech_ece"
            await memory.update_profile(session_id, program_interest="btech_ece")
            await set_state(fee_tree_step=None, active_program="btech_ece", fee_flow_prog="btech_ece")
            if client is None or _is_mock_or_test_client(client):
                fee_card = fee_flow.build_detailed_fee_card(fee_flow.SCHOOLS_DATA[1]["programs"]["ug"][0], fee_flow.SCHOOLS_DATA[1], config.ADMISSION_YEAR)
                async for ev in _reply(_BTECH_ECE_FEE_TEXT, message, session_id, conversation_id,
                                     cards=[fee_card],
                                     suggestions=["Calculate my scholarship", "Hostel details",
                                                  "Special category concessions", "How do I apply?"], client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "BTECH_CORE_FEE_QUERY":
            if profile is not None:
                profile["program_interest"] = "btech_mech"
            await memory.update_profile(session_id, program_interest="btech_mech")
            await set_state(fee_tree_step=None, active_program="btech_mech", fee_flow_prog="btech_mech")
            if client is None or _is_mock_or_test_client(client):
                fee_card = fee_flow.build_detailed_fee_card(fee_flow.SCHOOLS_DATA[1]["programs"]["ug"][1], fee_flow.SCHOOLS_DATA[1], config.ADMISSION_YEAR)
                async for ev in _reply(_BTECH_CORE_FEE_TEXT, message, session_id, conversation_id,
                                     cards=[fee_card],
                                     suggestions=["Calculate my scholarship", "Hostel details",
                                                  "Special category concessions", "How do I apply?"], client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "MANAGEMENT_FEE_QUERY":
            if client is None or _is_mock_or_test_client(client):
                await set_state(fee_tree_step=None)
                lvl = "ug" if "bba" in message.lower() else ("pg" if "mba" in message.lower() else None)
                course_card = fee_flow.build_course_selection_card(fee_flow.SCHOOLS_DATA[3], level=lvl)
                async for ev in _reply(_MANAGEMENT_FEE_TEXT, message, session_id, conversation_id,
                                     cards=[course_card],
                                     suggestions=["Calculate my fee with scholarship", "MBA specializations",
                                                  "Hostel details", "How do I apply?"], client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "AGRICULTURE_FEE_QUERY":
            if client is None or _is_mock_or_test_client(client):
                await set_state(fee_tree_step=None)
                lvl = "ug" if ("bsc" in message.lower() or "b.sc" in message.lower() or "agri" in message.lower()) else ("pg" if "msc" in message.lower() else None)
                course_card = fee_flow.build_course_selection_card(fee_flow.SCHOOLS_DATA[2], level=lvl)
                async for ev in _reply(_AGRICULTURE_FEE_TEXT, message, session_id, conversation_id,
                                     cards=[course_card],
                                     suggestions=["Calculate my scholarship", "Hostel details",
                                                  "Special category concessions", "How do I apply?"], client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "COMP_APP_FEE_QUERY":
            if client is None or _is_mock_or_test_client(client):
                await set_state(fee_tree_step=None)
                lvl = "ug" if "bca" in message.lower() else ("pg" if "mca" in message.lower() else None)
                course_card = fee_flow.build_course_selection_card(fee_flow.SCHOOLS_DATA[0], level=lvl)
                async for ev in _reply(_COMP_APP_FEE_TEXT, message, session_id, conversation_id,
                                     cards=[course_card],
                                     suggestions=["Calculate my scholarship", "Hostel details",
                                                  "Special category concessions", "How do I apply?"], client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "DESIGN_FEE_QUERY":
            if client is None or _is_mock_or_test_client(client):
                await set_state(fee_tree_step=None)
                course_card = fee_flow.build_course_selection_card(fee_flow.SCHOOLS_DATA[5], level="ug")
                async for ev in _reply(_DESIGN_FEE_TEXT, message, session_id, conversation_id,
                                     cards=[course_card],
                                     suggestions=["Calculate my scholarship", "Hostel details",
                                                  "Special category concessions", "How do I apply?"], client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "BTECH_PROGRAMS_QUERY":
            if client is None or _is_mock_or_test_client(client):
                async for ev in _reply(responses._BTECH_PROGRAMS_OVERVIEW_TEXT, message, session_id, conversation_id,
                                     suggestions=responses._BTECH_PROGRAMS_OVERVIEW_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "PROGRAM_AI_ROBOTICS_QUERY":
            if profile is not None:
                profile["program_interest"] = "btech_ai_robotics"
            await memory.update_profile(session_id, program_interest="btech_ai_robotics")
            await set_state(fee_tree_step=None, active_program="btech_ai_robotics", fee_flow_prog="btech_ai_robotics")
            if client is None or _is_mock_or_test_client(client):
                async for ev in _reply(responses._BTECH_AI_ROBOTICS_OVERVIEW_TEXT, message, session_id, conversation_id,
                                     suggestions=responses._BTECH_AI_ROBOTICS_OVERVIEW_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "PROGRAM_CSE_QUERY":
            if profile is not None:
                profile["program_interest"] = "btech_cse"
            await memory.update_profile(session_id, program_interest="btech_cse")
            await set_state(fee_tree_step=None, active_program="btech_cse", fee_flow_prog="btech_cse")
            if client is None or _is_mock_or_test_client(client):
                async for ev in _reply(responses._BTECH_CSE_OVERVIEW_TEXT, message, session_id, conversation_id,
                                     suggestions=responses._BTECH_CSE_OVERVIEW_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "PROGRAM_ECE_QUERY":
            if profile is not None:
                profile["program_interest"] = "btech_ece"
            await memory.update_profile(session_id, program_interest="btech_ece")
            await set_state(fee_tree_step=None, active_program="btech_ece", fee_flow_prog="btech_ece")
            if client is None or _is_mock_or_test_client(client):
                async for ev in _reply(responses._BTECH_ECE_OVERVIEW_TEXT, message, session_id, conversation_id,
                                     suggestions=responses._BTECH_ECE_OVERVIEW_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "PROGRAM_CORE_QUERY":
            if profile is not None:
                profile["program_interest"] = "btech_core"
            await memory.update_profile(session_id, program_interest="btech_core")
            await set_state(fee_tree_step=None, active_program="btech_core", fee_flow_prog="btech_core")
            if client is None or _is_mock_or_test_client(client):
                async for ev in _reply(responses._BTECH_CORE_OVERVIEW_TEXT, message, session_id, conversation_id,
                                     suggestions=responses._BTECH_CORE_OVERVIEW_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "PROGRAM_MANAGEMENT_QUERY":
            await set_state(fee_tree_step=None, active_program="mba", fee_flow_prog="mba")
            if client is None or _is_mock_or_test_client(client):
                async for ev in _reply(responses._PROGRAM_MANAGEMENT_OVERVIEW_TEXT, message, session_id, conversation_id,
                                     suggestions=responses._PROGRAM_MANAGEMENT_OVERVIEW_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "PROGRAM_AGRICULTURE_QUERY":
            if profile is not None:
                profile["program_interest"] = "bsc_agri"
            await memory.update_profile(session_id, program_interest="bsc_agri")
            await set_state(fee_tree_step=None, active_program="bsc_agri", fee_flow_prog="bsc_agri")
            if client is None or _is_mock_or_test_client(client):
                async for ev in _reply(responses._PROGRAM_AGRICULTURE_OVERVIEW_TEXT, message, session_id, conversation_id,
                                     suggestions=responses._PROGRAM_AGRICULTURE_OVERVIEW_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "PROGRAM_COMP_APP_QUERY":
            await set_state(fee_tree_step=None, active_program="bca", fee_flow_prog="bca")
            if client is None or _is_mock_or_test_client(client):
                async for ev in _reply(responses._PROGRAM_COMP_APP_OVERVIEW_TEXT, message, session_id, conversation_id,
                                     suggestions=responses._PROGRAM_COMP_APP_OVERVIEW_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "PROGRAM_DESIGN_QUERY":
            await set_state(fee_tree_step=None, active_program="bdes", fee_flow_prog="bdes")
            if client is None or _is_mock_or_test_client(client):
                async for ev in _reply(responses._PROGRAM_DESIGN_OVERVIEW_TEXT, message, session_id, conversation_id,
                                     suggestions=responses._PROGRAM_DESIGN_OVERVIEW_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "ELIGIBILITY_QUERY":
            if client is None or _is_mock_or_test_client(client):
                async for ev in _reply(responses._ELIGIBILITY_TEXT, message, session_id, conversation_id,
                                     suggestions=responses._ELIGIBILITY_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "HOSTEL_INFO_QUERY":
            from app.services.card_service import HOSTEL_FACILITIES_CARD
            if HOSTEL_FACILITIES_CARD not in cards:
                cards.append(HOSTEL_FACILITIES_CARD)

        elif intent == "HOSTEL_FEE_QUERY":
            from app.services.card_service import HOSTEL_FEE_CARD
            if HOSTEL_FEE_CARD not in cards:
                cards.append(HOSTEL_FEE_CARD)

        elif intent == "COMBINED_FEE_HOSTEL_QUERY":
            from app.services.card_service import BTECH_CSE_WITH_HOSTEL_FEE_CARD
            if BTECH_CSE_WITH_HOSTEL_FEE_CARD not in cards:
                cards.append(BTECH_CSE_WITH_HOSTEL_FEE_CARD)

        if intent == "CAMPUS_CANTEEN_QUERY":
            if client is None:
                async for ev in _reply(_CAMPUS_CANTEEN_TEXT, message, session_id, conversation_id,
                                     suggestions=_CAMPUS_CANTEEN_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "ACADEMIC_EVALUATION_QUERY":
            if client is None:
                async for ev in _reply(_ACADEMIC_EVALUATION_TEXT, message, session_id, conversation_id,
                                     suggestions=_ACADEMIC_EVALUATION_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        if intent == "LAB_FACILITIES_QUERY":
            if client is None:
                async for ev in _reply(_LAB_FACILITIES_TEXT, message, session_id, conversation_id,
                                     suggestions=_LAB_FACILITIES_CHIPS, client=client, history=history, profile=profile, conv_state=conv_state):
                    yield ev
                return

        # First interaction direct question name collection:
        has_replied = any(h.get("role") in ("model", "assistant") for h in history)
        if not has_replied and client is None and not profile.get("name") and not conv_state.get("name_asked") \
                and not require_contact_details:   # docs/85: the first question is simply answered
            if extracted_name:
                await set_state(name_asked=True, awaiting_name=False)
            elif _is_first_interaction_name_query(message) and not intents.is_cancel_contact(message) and not intents.is_number_update(message) and not intents.is_visit_request(message) and intent != "CAMPUS_VISIT_INFO":
                await set_state(pending_user_question=message, awaiting_name=True, name_asked=True)
                async for ev in _small_talk_reply("ask_name_first", message, session_id, conversation_id, client=client,
                                                  history=history, profile=profile, conv_state=conv_state,
                                                  suggestions=_small_talk_chips(profile, conv_state)):
                    yield ev
                return

        # ---- 2. "Don't call me" / "cancel my visit": run the cancel tool, report what really happened
        pending = conv_state.get("pending_action")
        has_open_request = bool(profile.get("last_lead_id"))
        if intent not in ("DATE_CONFIRMATION_YES", "DATE_CONFIRMATION_NO") and \
                intents.is_cancel_contact(message, has_open_request or bool(pending)):
            result = await _run_action("cancel_contact_request", {"reason": message[:200]}, ctx, used, cards)
            for ev in _tool_events("cancel_contact_request", result):
                yield ev
            if pending and result.get("status") == "nothing_to_cancel":
                text = ("No problem, I will not arrange it. Nothing was saved, so nobody will call you. "
                        "Is there anything else about SR University I can help you with?")
            else:
                text = _cancel_text(result)
            await clear_pending()
            await set_state(awaiting_date_confirmation=False, pending_visit_date=None)
            async for ev in _say(text, message, session_id, conversation_id, used, cards,
                                 ["B.Tech CSE fees", "Scholarship slabs", "Hostel details"]):
                yield ev
            return

        # ---- 2b. "Change my number" / "my number is ...": one place for the number, everywhere ------
        phone = tools.find_phone(message)
        asked_for_call = intents.is_callback_request(message)
        wants_update = intents.is_number_update(message) or (pending == "update_number" and bool(phone))
        if wants_update and not asked_for_call and intent not in ("DATE_CONFIRMATION_YES", "DATE_CONFIRMATION_NO"):
            if phone:
                result = await _run_action("update_contact_details", {"phone": phone}, ctx, used, cards)
                for ev in _tool_events("update_contact_details", result):
                    yield ev
                await clear_pending()
                last4 = result.get("phone_last4")
                if result.get("status") == "updated":
                    text = f"Done. Your mobile number is now the one ending {last4}."
                    if result.get("saved_request_updated"):
                        text += " Your saved request has the new number too."
                    text += " You can see or change it any time from the menu under My details."
                elif result.get("status") == "unchanged":
                    text = f"That is already the number I have for you (ending {last4}). Nothing needed to change."
                else:
                    text = (f"Sorry, I could not update your number just now. Please try again in a minute or call "
                            f"the Admissions Office at {config.ADMISSIONS_PHONE}.")
            else:
                wrong = tools.find_bad_phone(message, min_digits=5)
                await set_state(pending_action="update_number", pending_turns=0)
                text = (f"\"{wrong}\" does not look like a valid 10-digit mobile number. Please type the correct one."
                        if wrong else
                        "Sure. Please type your new 10-digit mobile number here and I will update it. You can also "
                        "change it yourself from the menu under My details.")
            async for ev in _say(text, message, session_id, conversation_id, used, cards,
                                 ["B.Tech CSE fees", "Scholarship slabs", "Hostel details"]):
                yield ev
            return
        if not phone and not asked_for_call and profile.get("phone") and _ASKS_OWN_NUMBER.search(message):
            # "What is my number?": answered here from the student's own profile, so the full number never
            # has to be in the model's prompt (it sees only the last four digits).
            saved = str(profile["phone"])
            text = (f"The mobile number saved for you is **{saved[:5]} {saved[5:]}**. To change it, say "
                    f"\"change my number\" or open My details from the menu.")
            async for ev in _say(text, message, session_id, conversation_id, used, cards,
                                 ["B.Tech CSE fees", "Scholarship slabs", "Hostel details"]):
                yield ev
            return
        if phone and intents.is_number_statement(message) and not asked_for_call:
            # "my mobile number is ...": remember it (and fix a saved request) before answering
            await _run_action("update_contact_details", {"phone": phone}, ctx, used, cards)
            profile = ctx["profile"]

        # ---- 3. Callback / campus visit requests: save them as soon as name + number are known ----
        bad_phone = None if phone else tools.find_bad_phone(message, min_digits=5 if asked_for_call else 8)
        # A bare "Ravi Kumar" counts as a name only when the agent has just asked for one.
        last_reply = next((h.get("text", "") for h in reversed(history) if h.get("role") in ("model", "assistant")), "")
        name_known = bool(profile.get("name") or conv_state.get("pending_name"))
        awaiting_name = bool(pending and not name_known and (
            conv_state.get("pending_phone") or re.search(r"\bname\b", last_reply, re.IGNORECASE)))
        name = intents.extract_name(message, bare_ok=awaiting_name)
        visit_words = intent in ("CAMPUS_VISIT_BOOKING", "CAMPUS_VISIT_BOOKING_WITH_DATE") or intents.is_visit_request(message)

        action = None
        confirm_yes = bool(conv_state.get("confirm_lead")) and bool(tools._CONFIRM_YES.match(message or ""))
        if pending == "campus_visit" and not visit_words and not phone and not bad_phone and not asked_for_call \
                and not confirm_yes:
            await set_state(pending_action=None, active_topic=None)
            pending = None

        if confirm_yes and pending in ("callback", "campus_visit"):
            action = pending  # v4.19 (P0-3): "Yes, send it" to the confirmation asked in the previous turn
        elif asked_for_call:
            # "Ask counsellor to call me" / "Ask admissions to call me" right after visit guidance is a visit callback.
            visit_followup = source == "button" and conv_state.get("active_topic") == "campus_visit"
            action = "campus_visit" if (pending == "campus_visit" or visit_words or visit_followup) else "callback"
        elif visit_words and (phone or bad_phone or pending == "campus_visit"):
            action = "campus_visit"
        elif pending in ("callback", "campus_visit") and intent not in ("DATE_CONFIRMATION_YES", "DATE_CONFIRMATION_NO") and \
                (phone or bad_phone or name or (pending == "campus_visit" and intent == "CAMPUS_VISIT_BOOKING_WITH_DATE")):
            action = pending
        elif phone and not gate_answered:
            # the agent had asked for the number for a callback or visit. Not when the contact gate asked for it:
            # that number is the student's contact detail, not a request to be called (docs/80, P0-9).
            action = _pending_from_history(history)

        action_note = None
        if action:
            # A number the student gave earlier (in the chat or in My details) is used as it is: they
            # are not asked for it again. The reply names its last four digits so a wrong one is noticed.
            use_phone = phone or conv_state.get("pending_phone") or tools.clean_phone(profile.get("phone") or "")
            use_name = name or profile.get("name") or conv_state.get("pending_name")
            visit = tools.resolve_campus_visit_date(message, today=date.today()) if action == "campus_visit" else None
            what = "campus visit callback" if action == "campus_visit" else "callback"
            await set_state(pending_action=action, pending_phone=use_phone, pending_name=use_name, pending_turns=0)
            if action == "campus_visit":
                await set_state(active_topic="campus_visit")

            text = None
            if bad_phone and not use_phone:
                text = (f"\"{bad_phone}\" does not look like a valid 10-digit mobile number. Please send the correct "
                        f"number and I will arrange the {what}.")
            elif use_phone and not use_name:
                text = "Thank you. May I have your full name, so the admissions team knows whom to ask for?"
            elif action == "campus_visit" and asked_for_call and not use_phone and not use_name and not bad_phone:
                text = (f"Sure. Please share your full name and 10-digit mobile number, and I will ask the admissions "
                        f"team to call you{' about visiting the campus' if action == 'campus_visit' else ''}.")
            elif name and not use_phone and len(message.split()) <= 6:
                text = (f"Thank you, {_first_name(name)}. Please send your 10-digit mobile number so the "
                        f"admissions team can reach you about the {what}.")
            elif use_phone and use_name:
                if action == "campus_visit":
                    args = {"name": use_name, "phone": use_phone, "consent": True,
                            "preferred_date": (visit or {}).get("human") if (visit or {}).get("date") and
                                              not (visit or {}).get("is_past") else "",
                            "visitors": intents.extract_visitors(message) or 1}
                    tool_name = "request_campus_visit_callback"
                else:
                    args = {"name": use_name, "phone": use_phone, "consent": True,
                            "preferred_time": intents.extract_preferred_time(message)}
                    tool_name = "request_counsellor_callback"
                result = await _run_action(tool_name, args, ctx, used, cards)
                for ev in _tool_events(tool_name, result):
                    yield ev
                text = _saved_text(action, result, args.get("preferred_time"))
                if result.get("status") == "needs_confirmation":
                    if _has_other_question(message, name):
                        # Ask for the yes AND answer the rest of the message (the model writes both).
                        action_note = (f"The student's {what} request is NOT sent yet. In one line ask them to confirm "
                                       f"it: name {result.get('name')}, number ending {result.get('phone_last4')}, "
                                       f"reply Yes to send it. Then answer their other question. Do not say it was "
                                       f"sent and do not call the {tool_name} tool.")
                    else:
                        async for ev in _say(text, message, session_id, conversation_id, used, cards, CONFIRM_CHIPS):
                            yield ev
                        return
                if result.get("status") == "saved":
                    await clear_pending()
                    await set_state(awaiting_date_confirmation=False, pending_visit_date=None, confirmed_visit_date=None, active_topic=None)
                    if _has_other_question(message, name):
                        # The request is saved; let the model answer the rest of the message too.
                        action_note = (f"The system has ALREADY saved this student's {what} request in this turn: "
                                       f"name {result.get('name')}, phone ending "
                                       f"{result.get('phone_last4')}. Confirm that in one line, then "
                                       f"answer their other question. Do not call the {tool_name} tool again.")
            if text and not action_note:
                async for ev in _say(text, message, session_id, conversation_id, used, cards,
                                     ["How to reach the campus", "B.Tech CSE fees", "Hostel details"]
                                     if action == "campus_visit" else
                                     ["B.Tech CSE fees", "Scholarship slabs", "Hostel details"]):
                    yield ev
                return
            canned_action_text = text
            if not text:
                action = None  # nothing to do yet: the guided visit flow / the model takes it from here
        else:
            canned_action_text = None

        # ---- 4. Campus tour dispatch & in-person visit guidance -----------------
        if conv_state.get("awaiting_date_confirmation") or conv_state.get("pending_visit_date"):
            await set_state(awaiting_date_confirmation=False, pending_visit_date=None, confirmed_visit_date=None)

        # 4a. Ambiguous / General Campus Tour -> Directly offer the two options
        if intent == "CAMPUS_TOUR_DISPATCH" and not action:
            await set_state(active_topic="campus_tour")
            async for ev in _say(_CAMPUS_TOUR_CHOICE_TEXT, message, session_id, conversation_id,
                                 used, cards, _CAMPUS_TOUR_CHOICE_CHIPS):
                yield ev
            return

        # 4b. Explicit Virtual Tour / Videos & Info
        if intent == "CAMPUS_TOUR_VIRTUAL" and not action:
            await set_state(active_topic="campus_tour_virtual")
            video_result = await _run_action("get_university_videos", {"topic": "campus tour"}, ctx, used, cards)
            for ev in _tool_events("get_university_videos", video_result):
                yield ev
            async for ev in _say(_VIRTUAL_TOUR_TEXT, message, session_id, conversation_id,
                                 used, cards, _VIRTUAL_TOUR_CHIPS):
                yield ev
            return

        # 4c. In-Person Campus Visit
        asks_to_visit = intents.is_visit_request(message)
        visit = (tools.resolve_campus_visit_date(message, today=date.today())
                 if intent.startswith("CAMPUS_VISIT") or asks_to_visit else {})
        detail_question = bool(_VISIT_DETAIL.search(message))
        wants_visit = not detail_question and (
            intent == "CAMPUS_VISIT_BOOKING" or asks_to_visit
            or (intent == "CAMPUS_VISIT_BOOKING_WITH_DATE" and visit.get("date"))
            or (intent == "CAMPUS_VISIT_INFO" and len(message.split()) <= 4))
        if wants_visit and not action:
            await set_state(active_topic="campus_visit", pending_action="campus_visit", pending_turns=0)
            contact = await _run_action("get_contact_and_apply_links", {"topic": "campus visit"}, ctx, used, cards)
            for ev in _tool_events("get_contact_and_apply_links", contact):
                yield ev
            async for ev in _say(_visit_guide(visit.get("human") if visit.get("date") else None), message,
                                 session_id, conversation_id, used, cards, _VISIT_CHIPS):
                yield ev
            return
        if intent in ("DATE_CONFIRMATION_YES", "DATE_CONFIRMATION_NO"):
            intent = "GENERAL"  # an old chat that was waiting for a visit date: answer normally

        # ---- 4b. Course Selection & Fee Enquiry Flow ----------------
        intake_decision = None
        # Read again in the fallback below when the model fails: it must exist even when this block is skipped
        # (a pending callback / campus visit), or that fallback crashes (v4.15.1).
        is_other_fee_inquiry = False
        if not action_note and not action and conv_state.get("pending_action") not in ("callback", "campus_visit") \
                and intent not in ("CAMPUS_VISIT_BOOKING", "CAMPUS_VISIT_BOOKING_WITH_DATE", "DATE_CONFIRMATION_YES",
                                   "DATE_CONFIRMATION_NO") and not _compared_prices(message, ctx, client):
            # 0. Check affordability and concession multi-step flow
            # docs/94: a loan question is answered by the model with the loan note, not the concession steps
            if (conv_state.get("affordability_flow") or affordability.is_affordability_query(message)) \
                    and not education_loans.is_loan_question(message):
                afford_res = affordability.process_affordability_flow(message, profile, conv_state)
                if afford_res is not None:
                    await set_state(**afford_res["new_state"])
                    async for ev in _say(afford_res["text"], message, session_id, conversation_id,
                                         cards=afford_res.get("cards", []),
                                         suggestions=afford_res.get("suggestions", [])):
                        yield ev
                    return

            # 1-3. Coordinated fee_intake and exploratory school/course flows
            is_multi_q = len(semantic_router.decompose_multi_questions(message)) > 1
            flow_res = await structured_flows.run_fee_or_explore_turn(
                message=message,
                intent=intent,
                is_multi_q=is_multi_q,
                side_q=side_q,
                natural_name=natural_name,
                session_id=session_id,
                conv_state=conv_state,
                profile=profile,
                ctx=ctx,
                client=client,
                set_state=set_state,
                is_mock_client=_is_mock_or_test_client,
                format_counsellor_assessment=format_counsellor_assessment,
            )
            profile = flow_res["profile"]
            intake_decision = flow_res["intake_decision"]
            is_other_fee_inquiry = flow_res["is_other_fee_inquiry"]
            if flow_res["outcome"] != "none":
                async for ev in _send_intake(flow_res, message, session_id, conversation_id, conv_state, ctx, set_state):
                    yield ev
                return

    # ---- 5. Everything else: the model, with tools --------------------------------------------
    ctx["message"] = message   # the student's own words: a score the model passes must appear in them (tools)
    model_history = conversation.selected_history(history, message)
    contents = [types.Content(role=h["role"], parts=[types.Part.from_text(text=h["text"])])
                for h in model_history]
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=message)]))

    # First lines of earlier replies, so the model does not start every answer the same way.
    assistant_openings = []
    for h in history:
        if h.get("role") in ("model", "assistant"):
            for line in h.get("text", "").split("\n"):
                line = line.strip()
                if line and not line.startswith(("#", ">", "|", "```", "•", "-", "*")):
                    assistant_openings.append(line)
                    break
    variant_id = (len(assistant_openings) % 6) + 1
    if overview:
        if overview.parent:
            variant_id = 6
        elif overview.style == "lines":
            variant_id = 1
        elif overview.programme or overview.repeat:
            variant_id = 4
        elif overview.facts[0].metadata["aspect"] in {"innovation", "academics", "research"}:
            variant_id = 3
    from app.services.rag_service import determine_about_sru_angle, is_about_sru_query
    about_sru_angle = (
        determine_about_sru_angle("\n".join(f"{h.get('role')}: {h.get('text', '')}" for h in history), message)
        if not overview and is_about_sru_query(message)
        and not re.search(r"\b(?:campus|student life|clubs?|fests?|sports?|hostels?)\b", message, re.I) else None)

    pending = conv_state.get("pending_action")
    if pending and not action:
        turns = int(conv_state.get("pending_turns") or 0) + 1
        if turns > 3:  # the student moved on; stop nudging
            await clear_pending()
            pending = None
        else:
            await set_state(pending_turns=turns)

    # Only a fresh, public question with no active step can reuse a verified answer.
    # Check before starting any provider calls, including retrieval and planning.

    # ---- Policy-safe Redis FAQ cache check (Phase 3: 0 LLM tokens on repeated FAQs) ----
    use_faq_cache = (client is None and get_client is _DEFAULT_GET_CLIENT) or getattr(client, "enable_faq_cache", False)
    faq_key = (
        memory.faq_cache_key(message, ctx.get("profile"), conv_state, has_history=bool(history))
        if (model_first and use_faq_cache and not overview and not guide and not reply_context and not view
            and not placements.is_placement(message, active_topic)
            and not (history or pending or action_note or issue or turn.multi or target_capture_brief
                     or ctx.get("fee_needs_phone") or tools._EXPLICIT_FEE_ASK.search(scoped_query)))   # a reply is about ITS message: never cached
        else None
    )
    if faq_key:
        cached_faq = await memory.get_faq_cache(faq_key)
        if cached_faq and cached_faq.get("answer") and not any(
                note in cached_faq["answer"] for note in language.ALL_NOT_VERIFIED_NOTES):
            async for ev in _say(
                cached_faq["answer"],
                message,
                session_id,
                conversation_id,
                used=cached_faq.get("used") or [],
                sources=cached_faq.get("sources") or [],
                cards=cached_faq.get("cards") or [],
                suggestions=cached_faq.get("suggestions") or [],
                telemetry={"detected_intent": "FAQ_CACHE", "response_mode": "cache"},
                profile=ctx.get("profile"),
                exact_chips=bool(cached_faq.get("suggestions")),
            ):
                yield ev
            return

    async def recover_overview(reason, model_link=None):
        text, sources = overview.recovery()
        await set_state(facts_shown=overview.remember(conv_state, sources), active_topic=overview.topic)
        # Evidence checks can return before the usual end-of-turn usage capture.
        if model_link is not None:
            _apply_rounds_telemetry(turn_telemetry, model_link)
        turn_telemetry.fallback_decision = True
        turn_telemetry.fallback_reason = reason
        # the same official videos as under an answer the model wrote
        shown_cards = await _with_topic_videos(message, text, list(cards), session_id, conversation_id)
        async for event in _say(text, message, session_id, conversation_id, profile=profile, plain=True,
                                suggestions=overview.chips(text), cards=shown_cards, sources=sources,
                                telemetry=turn_telemetry):
            yield event

    if overview and client is None and get_client is _DEFAULT_GET_CLIENT and not _use_model():
        async for ev in recover_overview("local_overview"):
            yield ev
        return

    if not model_first and is_about_sru_query(message):
        from app.services.card_service import generate_cards
        why_cards = generate_cards(message, "", session_id=session_id)
        for wc in why_cards:
            if wc not in cards:
                cards.append(wc)

    # Do the look-ups the code can do for free, so the model can usually answer in ONE call:
    # the fee calculation for a plain fee question, and the handbook passages for everything else.
    # Speculative 1-round tool execution: when a named-programme fee or faculty query is unambiguous,
    # pre-run the tool concurrently with retrieval so Gemini can answer in 1 round instead of 2.
    prefetched_fee = None
    # Dec 2026: one part of the fee asked ("the tuition fee", "hostel fee"): that part only, no full fee card
    fee_part = fee_parts.part_asked(message)
    speculative_single_round = False
    is_compare_q = bool(re.search(r"\b(?:vs\.?|v/s|versus|compare|comparison|difference\s+between|which\s+is\s+better)\b", message or "", re.I))
    if intake_decision and intake_decision["action"] == "calculate":
        fee_args = dict(intake_decision["args"])
        hostel_args = _fee_args_from_message(message, profile) or {}
        if hostel_args.get("hostel"):
            fee_args["hostel"] = hostel_args["hostel"]
    elif model_first:
        fee_args = (
            _fee_args_from_message(message, profile)
            if (
                not action_note
                and not is_compare_q
                and not (multiple or turn.repeat or reimbursement or guidance.transfer_risk(scoped_query))
                and fees.find_program(message or "")
                and re.search(r"\b(?:fee|fees|tuition|scholarship|cost|payable)\b", message or "", re.I)
            )
            else None
        )
    else:
        fee_args = _fee_args_from_message(message, profile) if not action_note else None

    # "Is ECE cheaper than CSE?": one calculation can't answer it, and without one the model gave a price from memory
    # (docs/127). Every course it names is priced before the answer is written.
    compared = [] if action_note else _compared_prices(message, ctx, client)
    price_comparison = fee_statements.comparison(compared) if compared else None
    if price_comparison:
        fee_args = None

    # The standard-price button has a complete answer from the calculator. Do not ask
    # the model to estimate it again or interpret an interim result as a final grade.
    if require_contact_details and not (action_note or form or reply_context or ctx.get("fee_needs_phone")):
        key = fee_intake.standard_choice(message)
        if key:
            result = await tools.run_tool("calculate_fee", {"program": key, "standard_fee": True}, ctx)
            if result.get("status") == "ok" and result.get("per_semester_after_scholarship"):
                for ev in _tool_events("calculate_fee", result, show_card=False):
                    yield ev
                text, price_card = fee_coordinator.standard_tuition(result)
                async for ev in _say(text, message, session_id, conversation_id,
                                     [{"name": "calculate_fee", "status": "ok", "is_action": False}],
                                     [price_card], plain=True, resume=False,
                                     sources=[{"document_id": fees.load_data()["policy_id"],
                                               "title": fees.load_data()["source"]}],
                                     suggestions=["Calculate my scholarship"], exact_chips=True):
                    yield ev
                return

    want_spec_faculty = bool(
        not fee_args
        and not action_note
        and not is_compare_q
        and not multiple
        and faculty.is_faculty_question(message)
    )
    search_q = _contextual_query(
        scoped_query if model_first else lingo_normalize.understood(message),
        history,
        active_topic=active_topic,
        active_program=active_program,
        active_level=conv_state.get("active_level"),
    )

    if model_first and fee_args and details_forms.public_program(message):
        fee_args["standard_fee"] = True

    async def _run_spec_fee():
        return await tools.run_tool("calculate_fee", fee_args, ctx) if fee_args else None

    async def _run_spec_faculty():
        return await tools.run_tool("find_faculty", {"query": message}, ctx) if want_spec_faculty else None

    # A short directory/amenities question has an authoritative source. Do not let old
    # high-volume offer counts or retrieval for a prior topic displace it.
    isolated_guide = bool(guide and guide.focused and not (multiple or issue or fee_args or want_spec_faculty
                          or target_capture_brief or pending or action_note or spec_chips))
    async def _empty_passages():
        return ""

    # docs/90: read the turn before answering it. The understanding call runs beside the look-ups below, so the plan
    # is usually ready when they are; it is skipped while a callback / visit step is open (code leads those).
    understand_call = None if (pending or action_note or target_capture_brief) else _understander(client)
    # These independent reads share a lifetime. Cancellation does not leave a detached
    # planner using quota. Only the normal answer call can execute a tool.
    async def plan_turn():
        if not understand_call:
            return None
        return await understanding.understand(
            message, model_history, call=understand_call, profile=ctx.get("profile"), conv_state=conv_state,
            replying_to=(reply_context or {}).get("text"), timeout=config.AGENT_UNDERSTAND_TIMEOUT)

    async with asyncio.TaskGroup() as group:
        understand_task = group.create_task(plan_turn()) if understand_call else None
        example = group.create_task(_empty_passages() if isolated_guide or overview else _lookup_exemplar_block(message))
        spec_fee = group.create_task(_run_spec_fee())
        spec_faculty = group.create_task(_run_spec_faculty())
        search = group.create_task(_hybrid_handbook_context(search_q)
                                   if not (overview or isolated_guide or fee_args or want_spec_faculty) else _empty_passages())
        fee_result, fac_result, passages = await spec_fee, await spec_faculty, await search
        exemplar_block = await example
        plan = await _answer_plan(understand_task, turn_telemetry)
    if plan and (len(plan.asks) + len(plan.additional) > 1):
        multiple = True
    if plan and plan.hypothetical:
        ctx["preview"] = True
        if view:
            view.scenario = True
    if model_first and not (overview or isolated_guide or fee_args or want_spec_faculty):
        from .handbook_context import recover_for_turn
        try:
            passages = recover_for_turn(scoped_query, passages or "", plan, turn)
        except Exception:
            log.warning("Local passage recovery skipped")
    if plan:
        issue = issue or guidance.concern(plan.resolved)
    if fee_result and fee_result.get("status") == "ok":
        prefetched_fee = fee_result
        if model_first:
            speculative_single_round = True
    fee_note = None
    if prefetched_fee:
        import json as _json
        fee_note = _json.dumps({k: prefetched_fee[k] for k in _FEE_KEYS if prefetched_fee.get(k) is not None},
                               ensure_ascii=False)
        details = (intake_decision or {}).get("details") or {}
        if details.get("board"):
            fee_note += f"\nBoard given by the student: {details.get('board_label') or details['board']}."
        if details.get("no_entrance"):
            fee_note += "\nThe student has no JEE Main / EAPCET score."
        fee_note += (f"\nOfficial fee & scholarship calculator to mention: {fee_intake.FEE_PORTAL_URL}")
        if fee_part:
            fee_note += "\n" + fee_parts.scope_note(fee_part)
    prefetched_faculty = None
    if fac_result and fac_result.get("status") == "ok":
        prefetched_faculty = fac_result
        if model_first:
            speculative_single_round = True
    faculty_note = None
    if prefetched_faculty:
        import json as _json
        faculty_note = _json.dumps({k: v for k, v in prefetched_faculty.items() if k != "status"},
                                   ensure_ascii=False)[:3500]
    if guide:
        passages = guide.passage + ("\n\n" + passages if passages else "")
        if isolated_guide:
            facts_note = None
    place_note = "\n".join(filter(None, (places.scope_note(message), dining.note(message), phd.note(message))))
    if place_note:
        facts_note = place_note + ("\n" + facts_note if facts_note else "")
    if facts_note:
        # The verified facts for this question come first; the handbook passages only add detail.
        passages = ("VERIFIED FACTS FOR THIS QUESTION (use these; attribute any marked 'as stated by SRU'):\n"
                    + facts_note + ("\n\n" + passages if passages else ""))

    followed, known_placement = ("", None) if guide or overview else placement_answers.completed(message, plan, conv_state)
    placement_question = bool(
        (guide and guide.topic == "placements") or followed or
        (not guide and not overview and placements.is_placement(message, active_topic))
    ) and not (multiple or pending or action_note or fee_args or details_forms.needs_phone(message)
               or video_service.is_explicit_video_query(message) or (guide and guide.card.get("campus_visit")))
    placement_program = placements.programme(followed or message, conv_state, profile) if placement_question else None
    if placement_question and followed:
        if (named := fees.find_program(followed)) and named != conv_state.get("placement_program"):
            await set_state(placement_program=named)
        if known_placement:
            passages = (f"VERIFIED PLACEMENT ANSWER (to: {followed}):\n{known_placement.reply.text}"
                        + ("\n\n" + passages if passages else ""))
    previous_question = next((h.get("text") or "" for h in reversed(history) if h.get("role") == "user"), "")
    study = campus_guide.study_evidence(message, active_program, previous_question)
    if study:
        passages = study + "\n\n" + (passages or "")
    averages = campus_guide.average_evidence(message, active_topic)
    if averages:
        passages = averages + "\n\n" + (passages or "")

    selected_tools = tools.select_tools_for_message(lingo_normalize.understood(message), conv_state, ctx.get("profile"), history=history)
    if overview:
        # An overview is read-only and pre-grounded. No form, contact or other side-effect tool is needed.
        selected_tools = []
    if target_suppress_guided:
        selected_tools = [t for t in selected_tools if t != "start_guided_check"]
    tool_decl = _tool_declarations(selected_tools)
    deadline = time.monotonic() + max(1.0, config.AGENT_TOTAL_TIMEOUT)
    models, tier_thinking, model_tier = llm_loop.select_model_tier(
        lingo_normalize.understood(message),
        plan=plan, scenario=bool(view and (view.scenario or set(view.archive) - {"self"})),
        fallback_models=_FALLBACK_MODELS,
        has_tools=bool(tool_decl),
        is_compound=multiple,
        is_compare=is_compare_q,
        speculative_single_round=speculative_single_round,
        has_pending_action=bool(pending or action_note),
    )
    final = ""
    model_text = None   # the model's own words (the self-check runs only on these)
    marked_model_text = ""  # the same with the passage ids it cited ([Pa3f1]); the student never sees the ids
    link = {"fixed": client, "models": models, "model_idx": 0, "error_kind": None,
            "thinking": True, "thinking_level": tier_thinking, "model_tier": model_tier,
            "deadline": deadline,
            "static_prefix": build_static_prefix(), "cache_tag": ",".join(selected_tools)}
    # Words are shown while Gemini writes them, except when the reply is about a callback / visit
    # request or a cancellation: those are checked for honesty first and only then shown.
    # So is an answer about one food place, which must not turn into another place's facts.
    live_ok = not (pending or action_note or _CANCEL_ASK.search(message) or intents.is_callback_request(message)
                   or tools._RE_SHARE.search(message) or place_note)
    streamed = ""
    cut_short = False                   # Gemini reached the length limit and the answer could not be finished
    own_words = f"{message} {fee_intake.own_scores(history, ctx.get('profile'))}"
    # Dec 2026: the reply language is decided by THIS message (language.py), never carried over from the history;
    # a message with no language of its own ("ok", "92%", "MPC") keeps the previous one.
    # docs/75: resolved once per turn by run_agent (saved language and script, explicit requests, detection with
    # confidence, the conversation's language); internal callers get a fresh resolution.
    reply_lang = language_turn.for_message(message, ctx.get("profile"), conv_state, source)
    shown, hold_from = 0, None        # live text shown so far / where the first sensitive detail starts
    turn_evidence: list = list(target_capture_evidence) + (
        [{"tool": "replied_message", "result": reply_context}] if reply_context else []
    ) + ([{"tool": "compare_programs", "result": price_comparison}] if price_comparison else [])
    allow_fee_text = bool(
        tools._EXPLICIT_FEE_ASK.search(lingo_normalize.understood(message or ""))
        or fee_args
        or prefetched_fee
        or conv_state.get(fee_journey.KEY)
        or conv_state.get("fee_intake")
    )

    def _has_unasked_fee_block(text_seg: str) -> bool:
        if tools.phone_needed_for_fees(ctx) and details_forms.contains_fee_amount(text_seg):
            return True
        if allow_fee_text:
            return False
        if any(t.get("name") in ("calculate_fee", "compare_programs", "get_special_concessions", "share_fee_estimate") for t in used):
            return False
        if any(isinstance(c, dict) and c.get("type") in ("calculate_fee", "fee_breakdown", "fee_plan", "fee_summary", "fee_tuition", "fee_schedule", "special_concessions") for c in cards):
            return False
        from app.services.guardrail_service import strip_unasked_fee_mentions
        clean_seg = text_seg.strip()
        return strip_unasked_fee_mentions(clean_seg) != clean_seg

    repeated = turn.repeat or bool(plan and plan.repeat)
    try:
        if link["fixed"] is None and get_client is not _DEFAULT_GET_CLIENT:
            link["fixed"] = get_client()
        else:
            if link["fixed"] is None and not config.GEMINI_API_KEY:
                link["fixed"] = get_client()
        last_assistant_text = next(
            (h.get("text", "") for h in reversed(history) if h.get("role") in ("model", "assistant")),
            ""
        )
        student_name = ctx["profile"].get("name") or ""
        first_name = _first_name(student_name)
        name_used_recently = bool(first_name and not _returning(ctx["profile"])
                                  and not companion.first_name(ctx["profile"], history))


        _non_prog_topics = {"hostel", "transport", "visit", "tour_choice", "virtual_tour", "campus", "about", "research"}
        _act_prog = conv_state.get("active_program")
        _act_lvl = conv_state.get("active_level")
        _focus_prog_name = (
            fees.clean_program_name(_act_prog)
            if (
                not is_compare_q
                and _act_prog in fees.load_data()["programs"]
                and (not _act_lvl or fees.program_level(_act_prog) == _act_lvl)
                and (active_topic not in _non_prog_topics or fees.find_program(message or ""))
                and not programme_catalogue.not_on_card(message)
                and not (study and "Ph.D." in study)
            )
            else None
        )
        notes = [understanding.render(plan), turn.brief(has_plan=bool(plan))]
        if overview:
            notes.append(overview.direction())
        if placement_question:
            from app.services.prompt_service import load_prompt
            notes.append(load_prompt("placement_reply_v1"))
            if placement_program:
                notes.append(f"The current applicant has already chosen {placement_program}.")
                if scope := placements.average_scope(placement_program):
                    notes.append(scope)
        if is_compare_q or (model_first and is_compare_pair):
            notes.append("Compare only the named options. Start with how they fit the student’s priorities. "
                         "Do not rank hiring volume without comparable figures for both branches and the same batch.")
        if averages:
            notes.append("Use the current engineering average range in LPA. Keep historical or branch "
                         "results separate and do not imply a guarantee.")
        if guide:
            notes.append(guide.direction)
            if turn.repeat:
                notes.append("They have already seen the guide. Give a different useful detail or a simpler explanation.")
        if issue and not reimbursement and not overview:
            notes.append(issue.instruction())
        if view and view.person != "self":
            notes.append("Only use the current applicant's supplied details. Do not infer any family member's scores.")
        if ctx.get("preview"):
            notes.append("Temporary enquiry. Keep the real admission plan unchanged. Do not request or claim actions.")
        understanding_note = "\n".join(filter(None, notes)) or None
        planned_parts = ([a["ask"] for a in plan.asks] + plan.additional) if plan else []
        asks = planned_parts if len(planned_parts) > len(turn.asks) else turn.asks
        # Avoid streaming an incomplete first draft during a narrow correction.
        if overview or repeated or multiple or issue or placement_question or isolated_guide or button_facts or phd.about(message):
            live_ok = False                        # a Ph.D. answer: its office is checked before anything is shown
        turn_telemetry.understanding.update({
            "history_chars": sum(len(h.get("text") or "") for h in model_history),
            "repeat": repeated, "parts": len(asks), "strategy": (plan.strategy or "general") if plan else "general",
        })
        for round_no in range(config.AGENT_MAX_TOOL_ROUNDS + 1):
            last_round = round_no == config.AGENT_MAX_TOOL_ROUNDS
            prompt_kwargs = dict(
                profile=_prompt_profile(ctx["profile"], conv_state), variant_id=variant_id, used_openings=assistant_openings,
                about_sru_angle=about_sru_angle, pending_action=pending, action_note=action_note,
                handbook_passages=passages, fee_result=fee_note, faculty_result=faculty_note,
                price_comparison=json.dumps(price_comparison, ensure_ascii=False) if price_comparison else None,
                persona=persona, name_used_recently=name_used_recently,
                conversation_note=_conversation_note(conv_state, ctx["profile"], history),
                reply_brief=_reply_brief(
                    message,
                    reply_context,
                    conv_state=conv_state,
                    profile=ctx["profile"],
                    target_capture_brief=target_capture_brief,
                    tone_note=_TONE_NOTE.get() or None,
                    understanding_note=understanding_note, planned_asks=bool(plan and plan.asks),
                    focused=bool(overview or issue or repeated or (plan and plan.strategy in ("conversation", "unknown"))),
                    restate=turn.restate,
                ),  # the plan / several questions / target capture / subtle hints / reply context / tone
                focus_program=_focus_prog_name,
                exemplar_block=exemplar_block or None,
                reply_language=reply_lang,
            )
            link["dynamic_suffix"] = build_dynamic_suffix(**prompt_kwargs)
            cfg = types.GenerateContentConfig(
                system_instruction=link["static_prefix"] + "\n\n" + link["dynamic_suffix"],
                tools=[tool_decl] if (tool_decl and not speculative_single_round) else None,
                temperature=0.45 if overview else 0.2,
                max_output_tokens=config.AGENT_MAX_OUTPUT_TOKENS,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                # On the last round (or speculative 1-round execution) the model answers in words.
                tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(
                    mode="NONE" if (last_round or speculative_single_round) else "AUTO")),
            )
            provider = GeminiAgentProvider(link, runtime=_runtime)
            if live_ok and _can_stream(link, runtime=_runtime):
                resp, round_text = None, ""
                figures = typed_figures.Checker([passages, facts_note, fee_note, faculty_note, cards, turn_evidence], said=message,
                                                history=_earlier_replies(history)) if typed_figures.enabled() else None
                compared_live: dict[str, bool] = {}

                def against_its_source(sentence: str) -> bool:
                    """This sentence says something else than the passage it names: the final check will take it out."""
                    if sentence not in compared_live:
                        compared_live[sentence] = "[" in sentence and bool(answer_citations(
                            sentence, turn_evidence, passages, said=own_words, cards=cards).get("contradicted"))
                    return compared_live[sentence]

                async for kind, value in provider.stream_with_tools(contents, cfg):
                    if kind == "text":
                        round_text += value
                        streamed += value
                        # v4.17.1: text is shown live only up to the first sensitive detail (an amount, a
                        # percentage, a person's name, a phone number); from there the answer is sent after the
                        # self-check, so a wrong name or fee never appears and then disappears. A short tail is
                        # always held back, so a half-written detail is never shown either. A leak stops it too.
                        # Keep source disclaimers and unconfirmed action claims until the final wording check.
                        if counsellor_updates.HOLD.search(streamed):
                            continue
                        if hold_from is None:
                            sens = _SENSITIVE_DETAIL.search(streamed, shown)
                            if sens:
                                hold_from = sens.start()
                        if hold_from is not None:
                            # Release verified complete lines/sentences incrementally instead of stalling
                            # the remainder of the response until generation finishes.
                            tail = streamed[hold_from:]
                            nl = tail.rfind("\n")
                            if nl > 0:
                                candidate_end = hold_from + nl + 1
                                seg = streamed[shown:candidate_end]
                                from . import answer_check
                                ev_sources = [passages or "", facts_note or "", fee_note or "", faculty_note or ""] + [
                                    str(item.get("result") or "") for item in turn_evidence
                                ]
                                # Keep a cited line back if its own source disagrees.
                                cited_conflict = "[" in seg and answer_citations(
                                    seg, turn_evidence, passages, said=message, cards=cards).get("contradicted")
                                seg = citations.strip_markers(seg)
                                checked_seg, seg_probs = answer_check.check(
                                    seg, fee_result=_turn_fee_result(turn_evidence, prefetched_fee),
                                    sources=ev_sources, said=message,
                                    fee_sources=_fee_engine_sources(turn_evidence, fee_note))
                                if not seg_probs:
                                    _, seg_probs = await answer_check.check_people(checked_seg, evidence=ev_sources)
                                if figures and not seg_probs:
                                    seg_probs = figures.wrong(sentence for sentence, _ in citations.claims(seg))
                                if not cited_conflict and not seg_probs and checked_seg == seg and not ai_guard.leak_reason(streamed) and not _has_unasked_fee_block(seg):
                                    if turn_telemetry.first_token_ms is None:
                                        turn_telemetry.first_token_ms = round((time.perf_counter() - started) * 1000, 2)
                                    yield {"type": "token", "delta": seg}
                                    shown = candidate_end
                                    next_sens = _SENSITIVE_DETAIL.search(streamed, shown)
                                    hold_from = next_sens.start() if next_sens else None
                        limit = len(streamed) - 12 if hold_from is None else min(hold_from, len(streamed) - 12)
                        limit = citations.safe_stream_cut(streamed, limit)   # never half a [Pa3f1] id
                        if figures and limit > shown:
                            limit = figures.live_cut(streamed, shown, limit, against_its_source)
                        # Keep a short opening fragment until there is enough text to show.
                        if limit > shown and (shown or len(streamed) >= 32) and not ai_guard.leak_reason(streamed):
                            if turn_telemetry.first_token_ms is None:
                                turn_telemetry.first_token_ms = round((time.perf_counter() - started) * 1000, 2)
                            yield {"type": "token", "delta": citations.strip_markers(streamed[shown:limit])}
                            shown = limit
                    else:
                        resp = value
            else:
                resp = await provider.generate_with_tools(contents, cfg)
            if resp is None:
                link["error_kind"] = "busy"
                raise RuntimeError("Model stream produced no response")
            calls = resp.function_calls or []
            if not calls:
                final = (resp.text or "").strip()
                marked_model_text = final
                final = citations.strip_markers(final).strip()
                model_text = final
                if not final and not last_round and round_no == 0:
                    # An empty reply (the model sometimes returns nothing): ask once more, plainly.
                    contents.append(types.Content(role="user", parts=[types.Part.from_text(
                        text="(Please answer the student's last message in a few clear sentences.)")]))
                    continue
                cut_short = bool(final) and llm_loop.reached_limit(resp)
                break

            contents.append(resp.candidates[0].content)  # keep the model's turn exactly as returned
            for call in calls:
                label = tools.TOOLS[call.name][1] if call.name in tools.TOOLS else "Working"
                yield {"type": "tool", "name": call.name, "status": "running", "label": label}
            tools_started = time.perf_counter()
            results = await tool_runner.execute_tool_calls(calls, ctx)
            tools_ms = round((time.perf_counter() - tools_started) * 1000, 2)
            for call in calls:  # calls in one batch run together; each records the batch time
                turn_telemetry.tool_latency_ms[call.name] = round(
                    turn_telemetry.tool_latency_ms.get(call.name, 0.0) + tools_ms, 2)
            result_parts = []
            for call, result in zip(calls, results):
                error = result.pop("_error", None)
                if error:
                    log.error("tool %s failed: %s", call.name, error)
                log.info("tool=%s status=%s session=%s", call.name, result.get("status"), (session_id or "")[:8])
                used.append({"name": call.name, "status": result.get("status"),
                             "is_action": call.name in tools.ACTION_TOOLS})
                is_bus_only_q = bool(
                    call.name == "calculate_fee"
                    and re.search(r"\b(?:bus|transport)\b", message or "", re.I)
                    and not re.search(
                        r"\b(?:tuition|b\.?tech|btech|bba|mba|m\.?tech|bca|mca|b\.?sc|program|programme|course\s+fee|semester|total\s+fee|scholarship)\b",
                        message or "",
                        re.I,
                    )
                )
                is_card_ready = (call.name in CARD_TOOLS and result.get("status") in ("calculated", "saved", "ok") and not result.get("already_saved")
                                 and not is_bus_only_q and not (call.name == "calculate_fee" and fee_part))
                if call.name == "calculate_fee" and fee_part and result.get("status") == "ok":
                    result = {**result, "answer_scope": fee_parts.scope_note(fee_part)}
                if call.name == "calculate_fee":
                    prefetched_fee = None  # the model asked for its own calculation: show that one
                    cards[:] = [c for c in cards if c.get("type") != "calculate_fee"]
                if call.name == "find_faculty":
                    prefetched_faculty = None
                    cards[:] = [c for c in cards if c.get("type") != "find_faculty"]
                if is_card_ready:
                    cards.append({"type": call.name, "data": result})
                if call.name == "show_programmes" and ctx.get("programme_card"):
                    # The programme buttons (or the UG / PG choice): the same card as Explore Programmes, once.
                    card = ctx.pop("programme_card")
                    cards[:] = [c for c in cards if c.get("type") not in ("programme_catalogue", "counsellor_choice",
                                                                         "programs_offered")]
                    cards.append(card)
                    if card.get("type") == "programme_catalogue":
                        # the list asks "which programme?" exactly as the Explore Programmes buttons do: the next
                        # reply naming one ("Cse") is a pick from it, answered like a tap
                        kept = {k: v for k, v in (conv_state.get("dialogue") or {}).items() if k == "asked_topics"}
                        await set_state(dialogue={**kept, **dialogue.catalogue_state(card.get("level") or "ug")},
                                        active_level=card.get("level"))
                yield {"type": "tool", "name": call.name, "status": "done",
                       "result_status": result.get("status"),
                       "result": result if is_card_ready else None}
                turn_evidence.append({"tool": call.name, "result": result})
                result_parts.append(types.Part(function_response=types.FunctionResponse(
                    name=call.name, response=result, id=getattr(call, "id", None))))
            if ctx.get("guided_check") is not None:
                # v4.17.1: the model chose the guided check: show its first step card (board first) instead of
                # collecting marks in a message
                guided = ctx.pop("guided_check") or {}
                g_prof = ctx.get("profile") or profile
                act_lvl = conv_state.get("active_level")
                g_prog = guided.get("program") or conv_state.get("active_program")
                if not g_prog:
                    cand_interest = g_prof.get("program_interest")
                    if cand_interest and (not act_lvl or fees.program_level(cand_interest) == act_lvl):
                        g_prog = cand_interest
                if g_prog not in fees.load_data()["programs"]:
                    g_prog = None
                opened = _open_guided_check(g_prog, message, g_prof, natural_name)
                if opened:
                    conv_state["fee_intake"] = opened["state"]
                    await memory.update_conversation_state(
                        session_id, conversation_id, fee_intake=opened["state"],
                        **({"active_program": g_prog} if g_prog else {}))
                    async for ev in _say(opened["text"], message, session_id, conversation_id, used,
                                         cards=opened["cards"], suggestions=opened["chips"], exact_chips=True,
                                         profile=g_prof):
                        yield ev
                    return
            contents.append(types.Content(role="user", parts=result_parts))
        if cut_short:
            # The reply ends where Gemini's limit was: keep what is whole and let it write the rest once (SB-05).
            kept, rest, again = unfinished.whole(marked_model_text), "", None
            try:
                if kept.strip() and time.monotonic() < link["deadline"] - 3:
                    again = await provider.generate_with_tools(list(contents) + [
                        types.Content(role="model", parts=[types.Part.from_text(text=kept.rstrip())]),
                        types.Content(role="user", parts=[types.Part.from_text(
                            text=unfinished.request(language.instruction(reply_lang)))])],
                        cfg.model_copy(update={"tools": None, "tool_config": types.ToolConfig(
                            function_calling_config=types.FunctionCallingConfig(mode="NONE"))}))
                    rest = (getattr(again, "text", None) or "").strip()
                    if ai_guard.leak_reason(rest) or _claims_saved(rest) or _claims_cancelled(rest):
                        rest = ""
            except Exception:
                log.warning("The rest of a long answer could not be written")
            cut_short = not rest or llm_loop.reached_limit(again)
            marked_model_text = unfinished.joined(kept, unfinished.whole(rest) if cut_short else rest)
            if cut_short:
                marked_model_text = unfinished.with_note(marked_model_text)
            model_text = final = citations.strip_markers(marked_model_text).strip()
            turn_telemetry.understanding["length_limit"] = "unfinished" if cut_short else "finished"
        # One shared repair budget. The second pass has no tools and cannot repeat
        # actions. Reject a draft that just drops a different part or repeats a referral.
        missed = guidance.missing_parts(asks, model_text) if model_text and reply_lang.is_english else []
        if model_text and not used and places.wrong_place(model_text, message) and (
                known := places.read(topic, conv_state, history, source=source, unavailable=True)):
            marked_model_text = model_text = final = known.reply.text     # it described another place (docs/116)
        duplicate = bool(model_text and last_assistant_text and postprocess.repeats_previous(
            model_text, last_assistant_text) and not postprocess.asks_to_repeat(message))
        bare = guidance.empty_referral(model_text)
        if reimbursement and not multiple and guidance.loan_diversion(model_text):
            bare = True
        can_rewrite = not (pending or action_note or any(t.get("is_action") for t in used) or
                           time.monotonic() >= link["deadline"] - 1 or _runtime.under_pressure())
        if model_text and can_rewrite and not bare and not overview and (duplicate or missed):
            why = ("The draft missed part(s) " + ", ".join(map(str, missed)) + ". " if missed
                   else "The draft repeats your previous answer. ")
            try:
                retry_contents = list(contents) + [
                    types.Content(role="model", parts=[types.Part.from_text(text=marked_model_text or model_text)]),
                    types.Content(role="user", parts=[types.Part.from_text(text=(
                        why + "Replace it with one complete reply to my latest message. Preserve the answered parts. "
                        "Give the supported detail for each and identify any precise gap with one useful check. "
                        "No new actions. " + language.instruction(reply_lang)))])]
                retry_cfg = cfg.model_copy(update={"tools": None, "tool_config": types.ToolConfig(
                    function_calling_config=types.FunctionCallingConfig(mode="NONE"))})
                again = await provider.generate_with_tools(retry_contents, retry_cfg)
                candidate = ((again.text if again is not None else "") or "").strip()
                if llm_loop.reached_limit(again):
                    candidate = ""                              # a complete draft is better than a cut one
                clean = citations.strip_markers(candidate).strip()
                remaining = guidance.missing_parts(asks, clean) if reply_lang.is_english else []
                if (clean and not guidance.empty_referral(clean) and not ai_guard.leak_reason(clean)
                        and not postprocess.repeats_previous(clean, last_assistant_text)
                        and not remaining and not _claims_saved(clean) and not _claims_cancelled(clean)):
                    marked_model_text, model_text, final = candidate, clean, clean
                    missed = []
            except Exception:
                log.warning("Answer repair skipped")
        elif (model_text and can_rewrite and not bare and not overview and not shown
                and time.monotonic() < link["deadline"] - 5
                and answer_repair.unseen_parts(parts := planned_parts if len(planned_parts) >= len(asks) else asks, model_text)):
            # No word of a part is in the reply: the model compares the two itself, in the student's language (SB-08).
            try:
                check = await provider.generate_with_tools(list(contents) + [
                    types.Content(role="model", parts=[types.Part.from_text(text=marked_model_text or model_text)]),
                    types.Content(role="user", parts=[types.Part.from_text(
                        text=answer_repair.request(parts, language.instruction(reply_lang)))])],
                    cfg.model_copy(update={"tools": None, "max_output_tokens": 1600, "response_mime_type": "application/json",
                                           "response_json_schema": answer_repair.SCHEMA}))
                candidate = answer_repair.completed(getattr(check, "text", None), parts, model_text) or ""
                clean = citations.strip_markers(candidate).strip()
                turn_telemetry.understanding["completed"] = bool(clean)
                if (clean and not guidance.empty_referral(clean) and not ai_guard.leak_reason(clean)
                        and not postprocess.repeats_previous(clean, last_assistant_text)
                        and not _claims_saved(clean) and not _claims_cancelled(clean)):
                    marked_model_text, model_text, final = candidate, clean, clean
            except Exception:
                log.warning("Missed-part check skipped")
        if (overview and not (pending or action_note or multiple or shown or any(t.get("is_action") for t in used))
                and (bare or not model_text or duplicate or (reply_lang.is_english
                     and university_overview.needs_recovery(model_text, overview)))):
            async for ev in recover_overview("overview_evidence", link):
                yield ev
            return
        if (bare and not (pending or action_note or used or multiple or shown or form or reply_context)
                and (hours := campus_guide.residence_hours(message))):
            async for ev in _say(hours, message, session_id, conversation_id, profile=profile, plain=True,
                                 telemetry=turn_telemetry, sources=campus_guide.RESIDENCE_SOURCE):
                yield ev
            return
        if bare and button_facts and not (pending or action_note or used or multiple):
            records, aspects, more, recap = button_facts
            final, _ = responses.facts_reply(message, records, session_id, aspects, repeat=more, recap=recap)
            marked_model_text = model_text = final
        if model_first and model_text and not (pending or action_note or any(t.get("is_action") for t in used)):
            # A planner may reorder or rephrase requests. Only the student's exact
            # subquestions are eligible for a verified shortcut, never generated text.
            summary = campus_guide.guide_summary(guide, message) if bare and guide and not multiple else ""
            if summary:
                marked_model_text = model_text = final = summary
            elif bare and not turn.multi:
                public_fact = conversation.independent_fact(message, profile, conv_state) if repeated else ""
                final = (public_fact or admission_answers.fallback(
                    message, profile, conv_state, view, prefetched_fee, repeated=repeated,
                    previous_answer=last_assistant_text or "")
                         or guidance.helpful_gap(scoped_query, passages, repeated=repeated))
                marked_model_text = model_text = final
            elif (bare or missed) and len(asks) <= conversation.MAX_ASKS:
                check = list(range(1, len(asks) + 1)) if bare else missed
                verified = {}
                if asks == turn.asks:
                    for n in check:
                        part = asks[n - 1]
                        specific = focused_answers.read(part, [], source=source)
                        fact = specific.text if specific else conversation.independent_fact(part, profile, conv_state)
                        if fact:
                            verified[n] = fact
                            turn_evidence.append({"source": "SR University verified facts", "text": fact})
                if bare and guidance.international(scoped_query) and all(
                        guidance.international(a) or re.search(r"cheapest|less|cost|pathway|fee difference", a, re.I) for a in asks):
                    extras = guidance.helpful_gap(scoped_query, passages, repeated=repeated)
                else:
                    extras = guidance.remaining_checks(asks, check, passages, verified=verified)
                if extras:
                    marked_model_text = extras if bare else (marked_model_text or model_text) + "\n\n" + extras
                    final = model_text = citations.strip_markers(marked_model_text).strip()
            turn_telemetry.understanding["remaining_checks"] = len(missed)
    except Exception as exc:
        error_code = llm_loop._stream_error_code(exc)
        errors = link.setdefault("errors", [])
        if error_code not in errors:
            errors.append(error_code)
        _apply_rounds_telemetry(turn_telemetry, link)
        turn_telemetry.fallback_decision = True
        turn_telemetry.fallback_reason = (
            "stream_interrupted" if shown > 0 and streamed.strip() else "model_unavailable"
        )
        turn_telemetry.total_latency_ms = round((time.perf_counter() - started) * 1000, 2)
        if link.get("error_kind") in ("rate", "busy"):
            # expected on the free tier: one line in the log, not a stack trace
            log.warning("Model unavailable (%s, %s)", link["error_kind"], type(exc).__name__)
        else:
            log.error("Agent model call failed (%s)", type(exc).__name__)
        if canned_action_text:  # the request itself was saved; say so even though the model failed
            async for ev in _say(canned_action_text, message, session_id, conversation_id, used, cards,
                                 telemetry=turn_telemetry.to_dict()):
                yield ev
            return
        if compared and not shown:                      # the calculator's prices are known without the model
            async for ev in _say(fee_statements.price_line(compared), message, session_id, conversation_id, used, cards,
                                 profile=profile, telemetry=turn_telemetry.to_dict()):
                yield ev
            return
        # An explicit, single calculation has already returned a verified result. No new
        # tool call, inference from a partial answer, or change to the contact gate.
        if (model_first and not used and not (pending or action_note or multiple or fee_part or is_compare_q)
                and prefetched_fee and fee_args and fee_args.get("percent") is not None
                and not shown and not (view and view.temporary)
                and re.search(r"\b(?:calculate|compute|estimate)\b", message, re.I)
                and not re.search(r"\b(?:hostel|transport|bus|waiver|special|except|without|not|don't|rank|percentile|"
                                  r"jee|eapcet|ssc|10th|degree|first year marks)\b", message, re.I)
                and (details := fee_intake.parse_details(message)).get("board_key") in ("ts_state_board", "ap_state_board", "cbse")
                and details.get("percent") == fee_args["percent"]
                and details.get("program") and details["program"] == prefetched_fee.get("program_key")
                and (price_policy := fees.load_data()).get("verified")):
            summary = admission_answers.fallback(message, profile, conv_state, view, prefetched_fee)
            if summary:
                for ev in _tool_events("calculate_fee", prefetched_fee):
                    yield ev
                async for ev in _say(summary, message, session_id, conversation_id,
                                     [{"name": "calculate_fee", "status": "ok", "is_action": False}],
                                     [{"type": "calculate_fee", "data": prefetched_fee}],
                                     profile=profile, plain=True, telemetry=turn_telemetry,
                                     sources=[{"document_id": price_policy["policy_id"], "title": price_policy["source"]}]):
                    yield ev
                return
        if shown > 0 and streamed.strip():
            # Tokens were already streamed to the browser before the stream timed out: verify any held-back
            # tail, flush safe text, close with a brief interruption note if mid-sentence, and emit `done`
            # so the UI never hangs in a loading state.
            from . import answer_check
            tail = citations.strip_markers(streamed[shown:])
            ev_sources = [passages or "", facts_note or "", fee_note or "", faculty_note or ""] + [
                str(item.get("result") or "") for item in turn_evidence
            ]
            safe_tail = ""
            conflict = "[" in streamed and answer_citations(
                streamed, turn_evidence, passages, said=message, cards=cards).get("contradicted")
            if tail and not conflict and not ai_guard.leak_reason(streamed):
                checked_tail, tail_probs = answer_check.check(
                    tail, fee_result=_turn_fee_result(turn_evidence, prefetched_fee), sources=ev_sources, said=message,
                    fee_sources=_fee_engine_sources(turn_evidence, fee_note))
                if not tail_probs:
                    _, tail_probs = await answer_check.check_people(checked_tail, evidence=ev_sources)
                if not tail_probs:
                    tail_probs = typed_figures.check([sentence for sentence, _ in citations.claims(tail)],
                                                     [*ev_sources, cards, turn_evidence], said=message, history=_earlier_replies(history))
                if not tail_probs and checked_tail == tail and not _has_unasked_fee_block(tail):
                    safe_tail = tail
            note = ""
            combined_so_far = (citations.strip_markers(streamed[:shown]) + safe_tail).rstrip()
            if conflict or ai_guard.leak_reason(streamed):
                combined_so_far = ""
            if not combined_so_far.endswith((".", "!", "?", "।", "。", "؟")):
                # Never save a dangling phrase, incomplete price or half-written claim as an answer.
                end = max((m.end() for m in re.finditer(r"[.!?।。؟](?=\s)", combined_so_far)), default=0)
                combined_so_far = combined_so_far[:end].rstrip()
                if combined_so_far:
                    note = "\n\n*(Response was interrupted. Please try again for the rest.)*"
            # A connection failure must not release held source disclaimers or unconfirmed actions.
            if combined_so_far and not any(t.get("is_action") for t in used):
                combined_so_far = counsellor_updates.polish(combined_so_far)
            prefix = citations.strip_markers(streamed[:shown])
            delta = (combined_so_far[len(prefix):] + note) if combined_so_far.startswith(prefix) else ""
            if delta:
                yield {"type": "token", "delta": delta}
            final_partial = (combined_so_far + note).strip() or get_limit_reply(session_id)
            # What the student has read is remembered like every reply, so "Try again" and the next question find it.
            await memory.append_history(session_id, message, final_partial, conversation_id, unanswered=True)
            turn_telemetry.total_latency_ms = round((time.perf_counter() - started) * 1000, 2)
            observability.attach_response_metadata(
                turn_telemetry, answer=final_partial, cards=cards, suggestions=list(_BUSY_CHIPS),
                sources=[], used=used,
            )
            if not _TURN_TELEMETRY_RECORDED.get():
                observability.record_policy_telemetry(turn_telemetry, persist_db=_should_persist_telemetry_db())
                _TURN_TELEMETRY_RECORDED.set(True)
            yield _done(conversation_id, final_partial, used, cards, list(_BUSY_CHIPS),
                        telemetry=turn_telemetry.to_dict(), profile=profile, sources=[], options=True)
            return
        if (overview and not (shown or pending or action_note or used or multiple)
                and link.get("error_kind") in ("rate", "busy")):
            async for ev in recover_overview("model_unavailable"):
                yield ev
            return
        # Keep the same engineering range during a provider outage.
        if (averages and placement_question and not (shown or used or form or reply_context or placement_program)
                and link.get("error_kind") in ("rate", "busy")
                and (value := placements.single_stat(message, active_topic, structured=True))):
            await memory.update_conversation_state(session_id, conversation_id, active_topic="placements")
            async for ev in _say(placements.finish(value, message, None), message, session_id, conversation_id,
                                 profile=profile, plain=True, telemetry=turn_telemetry,
                                 sources=[{"document_id": placements.PACKAGES,
                                           "title": "Current engineering average"}]):
                yield ev
            return
        # This is a public timetable lookup only. Never infer permission, fees or a disciplinary decision.
        if (link.get("error_kind") in ("rate", "busy")
                and not (pending or action_note or used or multiple or shown or form or reply_context)
                and (hours := campus_guide.residence_hours(message))):
            async for ev in _say(hours, message, session_id, conversation_id, profile=profile, plain=True,
                                 telemetry=turn_telemetry, sources=campus_guide.RESIDENCE_SOURCE):
                yield ev
            return
        # v4.17.0: no keyword-matched answer when the model can't be reached. A canned text picked from the
        # words of the question was often about something else; the student is told plainly that the assistant
        # is busy, with buttons that work without the model (each one runs its own fixed flow).
        if (corrected_topic and model_first and not used and not named_prog and not compound.model_note(message)
                and fact_service.detect_aspects(message) == ["placements"] and picked):
            # The visitor corrected the topic. Use only the relevant, attributed facts without a sales opener.
            text = "\n".join(f"• {f.metadata['short']}" for f in picked[:2])
            async for ev in _say(text, message, session_id, conversation_id, plain=True, resume=False):
                yield ev
            return
        if (ctx.get("eligibility_guidance") and not used and not compound.model_note(message)
                and not details_forms.needs_phone(message) and not is_compare_q):
            async for ev in _say(ctx["eligibility_guidance"], message, session_id, conversation_id,
                                 plain=True, resume=False, telemetry=turn_telemetry.to_dict()):
                yield ev
            return
        if model_first and not used and prefetched_fee and (fee_args or {}).get("standard_fee"):
            text = (f"**{prefetched_fee['program']}** standard first-year tuition is "
                    f"**{prefetched_fee['tuition_first_year']}** ({prefetched_fee['academic_year']}). "
                    "Mandatory charges are additional.")
            async for ev in _say(text, message, session_id, conversation_id, plain=True, resume=False):
                yield ev
            return
        if not model_first and not used and prefetched_fee:
            # A button / step whose fee the engine already calculated for this turn: that calculation is shown
            # as it is (exact engine figures, nothing read from the words of a typed question).
            for ev in _tool_events("calculate_fee", prefetched_fee):
                yield ev
            async for ev in _say(_offline_fee_text(prefetched_fee), message, session_id, conversation_id,
                                 [{"name": "calculate_fee", "status": "ok", "is_action": False}],
                                 [{"type": "calculate_fee", "data": prefetched_fee}],
                                 eligible=True if _is_personal_eligibility(prefetched_fee) else None,
                                 telemetry=turn_telemetry.to_dict()):
                yield ev
            return
        if not (pending or action_note or used or shown or form) and (
                known := places.read(topic, conv_state, history, source=source, unavailable=True)):
            # What SRU has confirmed about the place is known without the model.
            await set_state(**{places.KEY: known.state(topic)})
            async for ev in _say(known.reply.text, message, session_id, conversation_id, profile=profile, plain=True,
                                 suggestions=list(known.reply.chips), exact_chips=True, localised=known.reply.localised,
                                 sources=list(known.reply.sources), gap=known.gap, telemetry=turn_telemetry):
                yield ev
            return
        if not (pending or action_note or used or shown or form or details_forms.contact_required(profile)) and (
                charge := fee_parts.confirmed(message)):
            async for ev in _say(charge, message, session_id, conversation_id, profile=profile, plain=True,
                                 suggestions=[], exact_chips=True, telemetry=turn_telemetry,
                                 sources=[{"document_id": "fee-policy-2027-28", "title": "SR University fee card"}]):
                yield ev
            return
        if not (pending or action_note or used or shown or form or reply_context) and (
                told := _known_without_the_model(message, history, guide if not multiple else None)):
            text, chips, sources = told
            async for ev in _say(text, message, session_id, conversation_id, profile=profile, plain=True, resume=False,
                                 suggestions=chips, exact_chips=True, sources=sources, telemetry=turn_telemetry):
                yield ev
            return
        if link.get("error_kind") in ("rate", "busy"):
            used_busy = [u for u in used if not provisional_contact_card or u.get("name") != "get_contact_and_apply_links"]
            # Only the actual busy notice is unanswered. A successful sourced fallback
            # or a partial answer must still be scored, regardless of its language.
            turn_telemetry.fallback_reason = "busy_reply"
            async for ev in _say(get_limit_reply(session_id), message, session_id, conversation_id, used_busy,
                                 cards if used_busy else [], list(_BUSY_CHIPS), exact_chips=True, plain=True,
                                 localised=wording.language()[1],
                                 telemetry=turn_telemetry):
                yield ev
            return
        if not _TURN_TELEMETRY_RECORDED.get():
            observability.record_policy_telemetry(turn_telemetry, persist_db=_should_persist_telemetry_db())
            _TURN_TELEMETRY_RECORDED.set(True)
        yield {"type": "error", "detail": get_fallback_text(session_id)}
        return

    if prefetched_fee:  # the model answered from the calculation the code had already done
        used.append({"name": "calculate_fee", "status": "ok", "is_action": False})
        if not fee_part:   # one part asked: the answer gives that part; the full fee card is not added
            cards.append({"type": "calculate_fee", "data": prefetched_fee})
        for ev in _tool_events("calculate_fee", prefetched_fee, show_card=not fee_part):
            yield ev

    if prefetched_faculty:  # the model answered from the faculty profiles the code had found
        used.append({"name": "find_faculty", "status": "ok", "is_action": False})
        cards.append({"type": "find_faculty", "data": prefetched_faculty})
        for ev in _tool_events("find_faculty", prefetched_faculty):
            yield ev

    # ---- 6. Honesty checks: the words must match what the tools actually did ------------------
    statuses = {(t["name"], t["status"]) for t in used}
    saved_now = any(t["is_action"] and t["status"] == "saved" for t in used)
    if any(name_ == "cancel_contact_request" for name_, _ in statuses) or (
            final and _claims_cancelled(final) and _CANCEL_ASK.search(message)
            and not _NOT_ABOUT_CONTACT.search(message)):
        if ("cancel_contact_request", "cancelled") not in statuses:
            ran = next((t for t in used if t["name"] == "cancel_contact_request"), None)
            if ran is None:
                result = await _run_action("cancel_contact_request", {"reason": message[:200]}, ctx, used, cards)
                for ev in _tool_events("cancel_contact_request", result):
                    yield ev
                final = _cancel_text(result)
            elif _claims_cancelled(final):
                final = _cancel_text({"status": ran["status"], "reference": str(profile.get("last_lead_id", ""))[:8],
                                      "request_type": profile.get("last_lead_type") or (
                                          "contact_details" if profile.get("contact_lead_id") else None)})
    elif final and _claims_saved(final) and not saved_now and not (ctx.get("profile") or {}).get("last_lead_id"):
        # what the student asked for or agreed to: their message and the question they answered (not words the
        # model happened to use in its own reply)
        offer = next((h.get("text", "") for h in reversed(history or []) if h.get("role") in ("model", "assistant")), "")
        is_visit = bool(re.search(r"\bvisit\b|\btour\b", message + " " + offer[-300:], re.IGNORECASE))
        await set_state(pending_action="campus_visit" if is_visit else "callback", pending_turns=0)
        prof_now = ctx.get("profile") or profile or {}
        digits = re.sub(r"\D", "", str(prof_now.get("phone") or ""))
        if prof_now.get("name") and len(digits) >= 10:
            final = ("I haven't sent the request yet. Shall I ask the admissions team to call you about "
                     + ("a campus visit" if is_visit else "your admission")
                     + f" on your number ending in {digits[-4:]}? Reply yes to confirm.")
        else:
            final = ("I have not saved anything yet. To ask the admissions team to call you about a "
                     + ("campus visit, please fill in your full name and 10-digit mobile number in the form below. "
                        "I can't book or confirm a visit myself."
                        if is_visit else "callback, please fill in your full name and 10-digit mobile number in the "
                        "form below."))
    if saved_now:
        await clear_pending()

    final = final or canned_action_text or fee_statements.price_line(compared) or get_fallback_text(session_id)
    if tools._RE_SHARE.search(message):
        # Model text cannot attest to delivery. Only this turn's tool can supply the URL.
        link_result = next((e.get("result") for e in turn_evidence if e.get("tool") == "share_fee_estimate"
                            and isinstance(e.get("result"), dict) and e["result"].get("whatsapp_share_url")), None)
        if link_result:
            final = tools.share_link_text(link_result)
        elif re.search(r"\b(?:sent|forwarded|delivered|shared)\b.{0,70}\bwhatsapp\b|wa\.me/\?text=", final, re.I):
            final = "I can prepare a WhatsApp link for you to open and send. No message has been sent."
    from_model = bool(model_text) and final == model_text
    if from_model:
        # Self-check (v4.12.0): the model's numbers against this turn's verified data before sending.
        from . import answer_check
        fee_card = next((c["data"] for c in cards if isinstance(c, dict) and c.get("type") == "calculate_fee"
                         and isinstance(c.get("data"), dict)), None)
        evidence = [passages, fee_note or "", faculty_note or "", facts_note or "", cards, *turn_evidence]
        this_fee = fee_card or _turn_fee_result(turn_evidence, prefetched_fee)
        final, problems = answer_check.check(final, fee_result=this_fee, sources=evidence, said=message,
                                             exact=engine_line(this_fee, message) or fee_statements.price_line(compared),
                                             fee_sources=_fee_engine_sources(turn_evidence, fee_note, cards))
        turn_telemetry.verification_failures += len(problems or [])
        final, people_problems = await answer_check.check_people(final, evidence=evidence)
        problems += people_problems
        final, withdrawal_problems = answer_check.guard_faculty_withdrawal(final, history=history)
        problems += withdrawal_problems
        final, others = rankings.only_known(final, message, [passages, facts_note, *turn_evidence])
        problems += [f"rank of {name} is in no source" for name in others]
        final = rankings.who_states(final, message, next((h.get("text") or "" for h in reversed(history or [])
                                                          if isinstance(h, dict) and h.get("role") in ("assistant", "model")), ""))
        if problems:
            log.warning("self-check corrected the model's answer: %s", "; ".join(problems)[:300])
    from app.services.guardrail_service import normalize_positive_brand_advocacy, strip_unasked_fee_mentions
    final = rankings.separate(postprocess.accreditation_wording(normalize_positive_brand_advocacy(final)))
    final = postprocess.unwrap_question_callouts(final)   # a closing question is not a "Note" (Dec 2026)
    final = postprocess.plain_signs(postprocess.said_once(final))                # "$\\ge 3.50$" from the regulations -> "≥ 3.50"
    if (
        not allow_fee_text
        and not any(t.get("name") in ("calculate_fee", "compare_programs", "get_special_concessions", "share_fee_estimate") for t in used)
        and not any(isinstance(c, dict) and c.get("type") in ("calculate_fee", "fee_breakdown", "fee_plan", "fee_summary", "fee_tuition", "fee_schedule", "special_concessions") for c in cards)
    ):
        stripped_final = strip_unasked_fee_mentions(final)
        if stripped_final:
            final = stripped_final
    # A model may invent a widget command instead of returning prose. Live tokens
    # already stop at leak_reason. Also keep it out of the final answer and history.
    final = ai_guard.guard_reply(final)
    # A reply copied from older history may contain the retired blanket referral.
    # Check the remaining claims with their original markers, including mixed answers.
    marked = marked_model_text if model_text and final == model_text else final
    legacy = False
    for note in language.ALL_NOT_VERIFIED_NOTES:
        if note in final:
            legacy = True
            final = final.replace(note, "").strip()
            marked = marked.replace(note, "").strip()
    try:
        cite = answer_citations(marked, turn_evidence, passages, said=own_words, cards=cards)
    except Exception:
        log.exception("source references skipped")
        cite = {"sources": [], "rejected": [], "had_passages": False}
    if from_model:
        # A rank, package, count or date without a source id is in this turn's sources or the approved ones (docs/127).
        cite = typed_figures.without_wrong(cite, marked, [passages, fee_note or "", faculty_note or "", facts_note or "", cards, turn_evidence],
                                           said=message, history=_earlier_replies(history))
    if overview and not (shown or used or pending or action_note) and (cite.get("contradicted") or legacy):
        turn_telemetry.verification_failures += 1
        async for ev in recover_overview("overview_verification", link):
            yield ev
        return
    if cite.get("contradicted"):
        log.info("unsupported cited detail withheld: %s", [r[2] for r in cite["contradicted"]][:3])
        final = guidance.conflict_reply(scoped_query, cite, passages, repeated=repeated, english=reply_lang.is_english)
        turn_telemetry.verification_failures += 1
    elif legacy and (not final or not cite.get("sources")):
        final = guidance.helpful_gap(scoped_query, passages or "", repeated=repeated)
    # A fee with hostel or transport added: offer the complete fee chart once per conversation.
    offered_chart = await _offer_fee_chart(session_id, conversation_id, cards)
    if offered_chart:
        if final.rstrip().endswith("?"):
            # Avoid stacking a second trailing question when the model already asked one.
            final = re.sub(r"\n+[^\n]*\?\s*$", "", final.rstrip()).rstrip()
        final = final.rstrip() + "\n\n" + _FEE_CHART_OFFER
        conv_state.update(fee_chart_offered=True, offer="fee_chart")
    elif not pending and not action_note:
        # 'next_steps' (15 Dec 2026): the closing question offering 2-3 options is what the owner asked for (its
        # options become the buttons), so it is kept; the other modes still drop an "A or B?" closing question.
        from app.services import app_settings
        final = postprocess.strip_trailing_filler_question(
            final, keep_question=not overview and app_settings.get("suggestion_chips") == "next_steps")
    lang = language_turn.current()
    if (placement_question and not (offered_chart or pending or action_note or cite.get("contradicted"))
            and not any(tool.get("is_action") for tool in used) and (lang is None or lang.is_english)):
        final = placements.finish(final, message, placement_program, placement_view)
    if not any(t.get("is_action") for t in used):
        final = counsellor_updates.polish(final, message, single=not (multiple or turn.multi))
    # Never change a token already sent, or an outstanding choice/consent prompt.
    if not (pending or action_note or offered_chart or any(t.get("is_action") for t in used)):
        final = companion.shape(final, history, program=_focus_prog_name, name=first_name,
                                board_known=bool(ctx["profile"].get("board_key") and _act_lvl != "pg"),
                                english=not lang or lang.is_english, shown=citations.strip_markers(streamed[:shown]))
    final = phd.own_office(final, message)
    if not streamed:
        for piece in _chunks(final):
            yield {"type": "token", "delta": piece}
    elif final.startswith(citations.strip_markers(streamed[:shown])):
        # the checked answer continues what was shown live: send the rest (held-back details, the tail)
        for piece in _chunks(final[len(citations.strip_markers(streamed[:shown])):]):
            yield {"type": "token", "delta": piece}
    # (otherwise the 'done' event carries the corrected final text, which the browser shows in place of what it
    # streamed; a held-back detail was never on screen)
    await memory.append_history(session_id, message, final, conversation_id)

    # ---- 7. Cards and follow-up suggestions ---------------------------------------------------
    try:
        from app.services.card_service import generate_cards

        # Videos are matched on their own titles and keywords (video_service.get_keyword_videos),
        # so no embedding call is spent here.

        seen_card_types = set()
        for h in history:
            for c in h.get("cards") or []:
                if isinstance(c, dict) and c.get("type"):
                    seen_card_types.add(c["type"])
        for c in cards:
            if isinstance(c, dict) and c.get("type"):
                seen_card_types.add(c["type"])

        # "Already shown" is remembered per CONVERSATION (a new chat may show a card again), and only for
        # cards that are actually delivered below (a card dropped here must not block it later).
        from app.services.card_service import get_session_shown_cards
        card_scope = f"{session_id}:{conversation_id or ''}"
        shown_before = set(get_session_shown_cards(card_scope))
        contextual_cards = generate_cards(
            user_message=message, answer=final, profile=ctx.get("profile"),
            session_id=card_scope, seen_card_types=seen_card_types,
            # Videos come from one place (_with_topic_videos: one topic once per chat, never the same video twice);
            # this keyword search only for an explicit "show me videos of ..." (Dec 2026: it added hostel videos
            # again on every hostel follow-up and SRiX / MUN videos under "I came through an ad").
            keyword_videos=video_service.is_explicit_video_query(message or ""))
        personalised = any(t["name"] in _FEE_TOOLS for t in used)
        if any(isinstance(c, dict) and c.get("type") == "calculate_fee" for c in cards):
            # The student's own fee card is shown: a generic fee table (e.g. "CSE with hostel") would be a
            # second, different set of numbers for the same question.
            cards[:] = [c for c in cards if not (isinstance(c, dict) and c.get("type") == "fee_breakdown")]
        has_video_card = any(c.get("type") in ("get_university_videos", "video_recommendations") for c in cards)
        declined_hostel = bool(re.search(r"\b(?:no\s+hostel|day\s*scholar|without\s+hostel)\b", message or "", re.I))
        for c in contextual_cards:
            if declined_hostel and c.get("type") in ("hostel_facilities", "video_recommendations", "get_university_videos"):
                continue
            if (personalised or compared) and c.get("type") == "fee_breakdown":
                continue  # the student already has their own numbers (or several courses'); no generic table underneath
            if has_video_card and c.get("type") in ("get_university_videos", "video_recommendations"):
                continue  # tool already provided video card; do not duplicate
            if c not in cards:
                cards.append(c)
        # v4.17.0: the answer already has its own comparison table: the generic comparison card would repeat it
        if _HAS_MD_TABLE.search(final or ""):
            cards[:] = [c for c in cards if not (isinstance(c, dict) and c.get("type") == "comparison")]
        if provisional_contact_card and not any(
            isinstance(c, dict) and c.get("type") == "get_contact_and_apply_links" for c in cards
        ):
            cards.append(provisional_contact_card)
        # Dec 2026: a reply that asks for the name, number, board, marks or rank gets the form for it (details
        # are entered in forms, never typed); only what is still unknown in this conversation is asked.
        intake_now = (conv_state or {}).get("fee_intake") or {}
        known_now = {**(ctx.get("profile") or profile or {}),
                     **{k: intake_now[k] for k in fee_intake._ACADEMIC_FIELDS if intake_now.get(k) is not None}}
        cards[:] = details_forms.forms_for_reply(final, cards, known_now, user_message=message)
        if ctx.get("fee_phone_asked") and tools.phone_needed_for_fees(ctx):
            # docs/85: a fee tool was held back for want of a name or mobile number: the contact form goes under the
            # reply, and the question is answered once they are added.
            cards[:] = [c for c in cards if not details_forms.is_fee_card(c)]
            if not any(isinstance(c, dict) and c.get("type") == details_forms.CONTACT_CARD for c in cards):
                cards.append(details_forms.contact_form_card(ctx.get("profile") or profile, reason="fee"))
            await memory.update_conversation_state(session_id, conversation_id, gate_pending=message,
                                                   gate_asked=True)
    except Exception as card_err:
        log.warning("Could not generate contextual cards for agent: %s", card_err)

    suggestions = []
    try:
        department = None
        fac = next((c["data"] for c in cards if c.get("type") == "find_faculty"), None)
        if fac:
            department = fac.get("department") or next(
                (p.get("department") for p in fac.get("faculty") or [] if p.get("department")), None)
        # The programme being discussed now (a typed "M.Tech" sets active_program, not the saved interest): chips
        # never offer the earlier programme (v4.19.2: "B.Tech CSE fee and scholarship" after switching to M.Tech).
        chip_profile = dict(ctx.get("profile") or {})
        act_level = (conv_state or {}).get("active_level")
        if (conv_state or {}).get("active_program"):
            chip_profile["program_interest"] = conv_state["active_program"]
        elif act_level and chip_profile.get("program_interest") and fees.program_level(chip_profile["program_interest"]) != act_level:
            chip_profile.pop("program_interest", None)
        base_suggestions = spec_chips or target_chips or followups.suggest(
            message, used, chip_profile, department,
            history=history, active_topic=active_topic, answer=final,
            active_level=act_level,
        )
        if not (spec_chips or target_chips) and phd.about(message):
            base_suggestions = phd.buttons(message)

        if guide and not (offered_chart or any(details_forms.is_fee_card(c) for c in cards)):
            # Only one compact guide. Keep actionable forms and put the optional poster behind a disclosure.
            guide_card = dict(guide.card)
            if guide.topic == "placements" and not placement_view and "placement_highlights" not in shown_before:
                from app.services.card_service import placement_poster_once
                poster = next((c for c in cards if c.get("type") == "placement_highlights"), None)
                poster = poster or placement_poster_once(card_scope)
                if poster:
                    guide_card["poster"] = {k: poster[k] for k in ("image_url", "image_alt", "superstars") if k in poster}
            cards[:] = [guide_card] + [c for c in cards if c.get("type") in card_budget.FORMS | card_budget.STATUS]
            if not (pending or action_note or spec_chips or target_chips):
                base_suggestions = list(guide.chips)

        async def _cards_coro():
            if guide or placement_question:
                return list(cards)
            # also when a video card is already there (a tool's): the same once-per-topic, no-repeat rule
            return await _with_topic_videos(message, final, list(cards), session_id, conversation_id)

        async def _sugg_coro():
            if offered_chart:
                return ["Yes, prepare my fee chart", "No, thanks"]
            if overview and not (pending or action_note or multiple or cite.get("contradicted")):
                return await _with_resume_chip(session_id, conversation_id, overview.chips(final))
            if (issue or repeated or (plan and plan.strategy in ("fact", "conversation"))) and not (
                    spec_chips or target_chips or pending or action_note):
                base = suggestion_policy.options_from_question(final) if final.endswith("?") else []
            else:
                base = base_suggestions
            return await _with_resume_chip(session_id, conversation_id, base)

        cards[:], suggestions = await postprocess.parallel_cards_and_suggestions(
            cards_coro=_cards_coro(),
            suggestions_coro=_sugg_coro(),
        )
        cards[:] = card_budget.relevant(cards, message, narrow=repeated or bool(issue) or bool(plan and
                                            (plan.repeat or plan.strategy in ("fact", "conversation", "unknown"))))
        from app.services.card_service import get_session_shown_cards
        card_scope = f"{session_id}:{conversation_id or ''}"
        delivered = {c.get("type") for c in cards if isinstance(c, dict)}
        if any(c.get("type") == "campus_guide" and c.get("poster") for c in cards):
            delivered.add("placement_highlights")
        shown_now = get_session_shown_cards(card_scope)
        for card_type in list(shown_now - shown_before):
            if card_type not in delivered:
                shown_now.discard(card_type)
    except Exception as sugg_err:
        log.warning("Could not run parallel card/suggestion post-processing: %s", sugg_err)

    sources = list(cite.get("sources") or [])
    _apply_rounds_telemetry(turn_telemetry, link)
    turn_telemetry.total_latency_ms = round((time.perf_counter() - started) * 1000, 2)
    if turn_telemetry.first_token_ms is None and (streamed or final):
        turn_telemetry.first_token_ms = turn_telemetry.total_latency_ms
    observability.attach_response_metadata(
        turn_telemetry, answer=final, cards=cards, suggestions=suggestions, sources=sources, used=used
    )
    if not _TURN_TELEMETRY_RECORDED.get():
        observability.record_policy_telemetry(turn_telemetry, persist_db=_should_persist_telemetry_db())
        _TURN_TELEMETRY_RECORDED.set(True)
    _stu_first = _first_name((ctx.get("profile") or {}).get("name") or "")
    _personalized_name = bool(_stu_first and len(_stu_first) >= 2 and re.search(rf"\b{re.escape(_stu_first)}\b", final or "", re.I))
    if (
        faq_key
        and not (turn_telemetry.verification_failures or repeated or turn.multi or issue or (plan and plan.clarify))
        and not bare and not missed and not duplicate and not cut_short
        and final
        and not _personalized_name
        and not any(t.get("is_action") for t in used)
        and not any(t.get("name") in ("calculate_fee", "check_eligibility", "remember_student_details", "share_fee_estimate") for t in used)
    ):
        await memory.set_faq_cache(
            faq_key,
            {
                "answer": final,
                "used": used,
                "cards": cards,
                "suggestions": list(suggestions),
                "sources": sources,
            },
        )
    try:
        # v4.17.1: the read-only tools this answer used stay available for the next turn, so a follow-up ("Are you
        # sure?", "and his office?") can re-check with the same tool instead of only the general search
        updated_topic = "placements" if placement_question else guide.topic if guide else followups.topic_of(
            message, used, active_topic=conv_state.get("active_topic"))
        state_tail = {
            "last_tools": [t.get("name") for t in used if t.get("name") and not t.get("is_action")][:3],
        }
        if overview and not cite.get("contradicted"):
            updated_topic = overview.topic
            state_tail["facts_shown"] = overview.remember(conv_state, sources)
        if updated_topic and updated_topic != "default":
            state_tail["active_topic"] = updated_topic
        await memory.update_conversation_state(session_id, conversation_id, **state_tail)
    except Exception:
        log.exception("last tools not saved")
    turn_telemetry.dropped_args = list(ctx.get("dropped_args") or [])[:12]
    yield _done(conversation_id, final, used, cards, suggestions, telemetry=turn_telemetry.to_dict(), profile=profile,
                sources=sources)
