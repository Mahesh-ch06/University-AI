"""Policy Execution Engine: Executes Approved Answer Policies (fixed, guided, or RAG fallback)."""

from __future__ import annotations
from datetime import date
import logging
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from app.sru_agent.policy_models import ApprovedAnswerPolicy, ResponseMode, RoutingDecision, VerifiedFact
from app.sru_agent import config, fact_service, policy_service
from app.services.guardrail_service import normalize_positive_brand_advocacy

_APPLY_HOST = config.APPLY_URL.replace("https://", "").replace("http://", "").rstrip("/")

log = logging.getLogger("sru_agent.engine")


def _hostel_range() -> str:
    from . import fees
    h = fees.hostel_per_year().values()
    return f"{fees.inr(min(h))} to {fees.inr(max(h))}"


def _cse() -> dict:
    from . import fees
    p = fees.load_data()["programs"]["btech_cse"]
    return {"tuition": fees.inr(p["tuition_per_year"]), "increase": fees.inr(p["yearly_increase"])}


def _execute_fixed_policy(
    policy: ApprovedAnswerPolicy,
    message: str,
    session_id: str,
) -> str:
    """Execute a fixed-wording policy with variable substitution."""
    template = policy.fixed_template or ""
    if policy.intent_id == "SPECIAL_CONCESSIONS":
        # Concession amounts come from the fee policy, never from a stored template.
        from .responses import _SPECIAL_CONCESSIONS_TEXT
        template = _SPECIAL_CONCESSIONS_TEXT
    if "{today}" in template or "{date}" in template:
        today_str = f"{date.today():%B %d, %Y}"
        template = template.replace("{today}", today_str).replace("{date}", today_str)
    return template


def _synthesize_guided_response(
    policy: ApprovedAnswerPolicy,
    facts: List[VerifiedFact],
    message: str,
    session_id: str,
    user_name: Optional[str] = None,
) -> str:
    """Deterministic, high-fidelity guided synthesizer used in offline / test mode.
    Accurately weaves the approved required points and facts into a natural, positive narrative.
    """
    average = fact_service.engineering_average() if policy.intent_id in ("WHY_CHOOSE_SRU", "PLACEMENT_GUARANTEE") else ""
    average_line = f"The engineering average is **{average}**. " if average else ""
    if policy.intent_id == "WHY_CHOOSE_SRU":
        # Rule 22 (docs/79): verified rankings in their own wording, no unsourced "premier" or "top-ranked"
        ans = (
            "**SR University's standing, in the rankings' own terms:**\n\n"
            "• 🏆 **Research & National Standing**: Times Higher Education (THE) 2027 ranks SRU **#6 in India in Research Quality** "
            "and **#7 among private universities** in India (801-1000 band globally). QS Asia 2027 places SRU **19th among private universities** in India (701-710 band).\n"
            "• 🌾 **Pioneering ICAR Accreditation**: The **1st private university in the Telugu States** (Telangana and Andhra Pradesh) "
            "with ICAR accreditation for both its School of Agriculture and its B.Sc. (Hons.) Agriculture programme.\n"
            "• ⚙️ **Engineering Excellence**: **91st in India** in Engineering by NIRF 2025 (in the Top 100 for 4 consecutive years; **101-150 band** in NIRF's University category) with **NBA Tier-I** accreditation for eligible B.Tech programmes.\n"
            f"• **Placements**: 100% placement assistance. {average_line}The highest package was **₹51 LPA** (Microsoft) in 2024, "
            "**₹46.38 LPA** (Amazon) in 2025 and **₹49.30 LPA** (ServiceNow) in 2026.\n"
            "• 🚀 **Startups**: **171+ startups** incubated at DST-backed **SRiX incubator** with ₹76+ Cr in funding.\n\n"
            "Which engineering or management program are you looking to explore?"
        )
        return normalize_positive_brand_advocacy(ans)

    elif policy.intent_id == "PLACEMENT_GUARANTEE":
        ans = (
            "At **SR University**, we provide **100% placement assistance** and structured career readiness training for all eligible graduates.\n\n"
            "While final job offers depend on student interview performance, coding proficiency, and academic standing, SRU delivers comprehensive support:\n\n"
            "• 💼 **Recruitment Drives**: 150+ recruiters (including Microsoft, Amazon and ServiceNow) and 1,300+ job offers (university-reported).\n"
            f"• **Packages**: {average_line}Highest offers reached **₹51 LPA** (2024), **₹46.38 LPA** (2025) and **₹49.30 LPA** (2026).\n"
            "• 🚀 **Entrepreneurship at SRiX**: Prototyping labs and venture funding for student founders.\n\n"
            "Would you like placement stats for a specific engineering branch?"
        )
        return ans

    elif policy.intent_id == "ADMISSION_GUARANTEE":
        ans = (
            "Your academic score makes you **strongly eligible to apply** for admissions at SR University!\n\n"
            "However, admission is strictly merit-based and subject to seat availability, document verification, and official counselling. "
            "SR University never guarantees or reserves seats unconditionally for any score.\n\n"
            f"We encourage you to submit your application early at [{_APPLY_HOST}]({config.APPLY_URL}) or connect with our Admissions Office at **{config.ADMISSIONS_PHONE}**."
        )
        return ans

    elif policy.intent_id == "HOSTEL_CURFEW":
        ans = (
            "**SR University enforces strict residential safety guidelines**:\n\n"
            "• ⏰ **First-Year Students**: Curfew is strictly **8:30 PM** with mandatory biometric roll call.\n"
            "• ⏰ **Senior Residential Students**: In-time is **9:00 PM** on weekdays and **9:30 PM** on weekends.\n"
            "• 🛡️ **Campus Security**: 24/7 security personnel, resident wardens, CCTV monitoring, and an on-campus health dispensary.\n\n"
            "Would you like more details on hostel fee structures or dining facilities?"
        )
        return ans

    elif policy.intent_id == "HOSTEL_INFO":
        ans = (
            "**SR University provides modern on-campus residential facilities**:\n\n"
            f"• 🛏️ **Room Options**: Spacious 3-sharing and 4-sharing AC and Non-AC rooms ({_hostel_range()} a year, "
            "confirmed by the Admissions Office).\n"
            "• 🍽️ **Mega Dining Hall**: 4 nutritious daily meals in our 4,000-seat dining facility included in the hostel fee.\n"
            "• 🌐 **Amenities**: High-speed Wi-Fi, laundry facilities, 24/7 power backup, biometric security, and recreation zones.\n\n"
            "Would you like to include hostel accommodation in your annual fee calculation?"
        )
        return ans

    elif policy.intent_id == "FUTURE_YEAR_FEE":
        ans = (
            f"Official fee structures are formally published for the current **{config.ADMISSION_YEAR} academic session**. "
            f"For reference, {config.ADMISSION_YEAR} B.Tech CSE base tuition is {_cse()['tuition']} per year, and the fee card adds "
            f"a fixed {_cse()['increase']} a year to tuition in later years (irrespective of scholarship). "
            f"For future projections or official circulars, please confirm with the Admissions Office at **{config.ADMISSIONS_PHONE}**."
        )
        return ans

    elif policy.intent_id == "LAB_FACILITIES":
        ans = (
            "Laboratories at SR University are organized across **11 specialized interdisciplinary research centers** "
            "(including AI & Deep Learning, Embedded Systems & IoT, and Materials & Manufacturing), **SR Innovation Exchange (SRiX)** "
            "hosting **14+ maker spaces**, an IoT & ESDM lab, and a 3D rapid prototyping facility, along with dedicated departmental "
            "teaching laboratories across all 6 schools."
        )
        return ans

    # Fallback to combining required points
    bullets = "\n".join(f"• {pt}" for pt in policy.required_points)
    return f"**SR University Official Policy ({policy.policy_id})**:\n\n{bullets}\n\nFor more details, contact Admissions at {config.ADMISSIONS_PHONE}."


async def execute_policy(
    decision: RoutingDecision,
    message: str,
    session_id: str,
    conversation_id: Optional[str] = None,
    client: Any = None,
    profile: Optional[Dict[str, Any]] = None,
    history: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[str, List[Dict[str, Any]], List[str]]:
    """Execute a routing decision against the approved policy and return (answer, cards, suggestions)."""
    policy = policy_service.get_policy(decision.policy_id) if decision.policy_id else None
    if not policy:
        raise ValueError(f"No policy found for ID: {decision.policy_id}")

    cards = []
    suggestions = list(policy.suggested_chips)

    if policy.response_mode == ResponseMode.FIXED:
        answer = _execute_fixed_policy(policy, message, session_id)
        if policy.intent_id == "SPECIAL_CONCESSIONS":
            from app.sru_agent import fees
            cards = [{"type": "get_special_concessions", "data": fees.special_concessions()}]
        return answer, cards, suggestions

    # GUIDED mode: Retrieve verified evidence facts
    facts = fact_service.get_facts_by_ids(policy.evidence_requirements)
    user_name = profile.get("name") if profile else None

    # Synthesize the answer adhering to guidelines
    answer = _synthesize_guided_response(policy, facts, message, session_id, user_name)

    # Post-generation guardrail verification
    for prohibited in policy.prohibited_claims:
        if "Never guarantee" in prohibited and ("100% job guarantee" in answer.lower() or "seat confirm ga vastundi" in answer.lower()):
            answer = re.sub(r"(?i)\bguaranteed\b", "assisted", answer)

    return answer, cards, suggestions
