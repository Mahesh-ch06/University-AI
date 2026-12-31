"""Lead service — business logic for prospective student leads, inquiries, and conversion tracking."""

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import case, func, literal_column, select, text
from fastapi import HTTPException
from app.services import crm_work
from app.services.crm_reports import IST
from app.services.crm_sources import LEAD_SITE
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lead import ProspectiveLead
from app.schemas.lead import LeadCreate, normalize_phone
from app.services.followup_service import ASKED, enqueue, lead_for_offer, withdraw

logger = logging.getLogger(__name__)


PROGRAM_SLUG_MAP = {
    "btech_cse": "B.Tech CSE",
    "btech_ai_robotics": "B.Tech AI & Robotics",
    "btech_ece": "B.Tech ECE",
    "btech_eee": "B.Tech EEE",
    "btech_mech": "B.Tech Mechanical",
    "btech_civil": "B.Tech Civil",
    "btech_biotech": "B.Tech Biotechnology",
    "btech_food_tech": "B.Tech Food Technology",
    "btech_engg_physics": "B.Tech Engineering Physics",
    "btech_iep": "B.Tech IEP (International)",
    "bsc_agri": "B.Sc Agriculture",
    "bdes": "B.Des (Design)",
    "bba": "BBA",
    "bsc_hospitality": "B.Sc Hospitality",
    "bba_specialised": "BBA (Specialised)",
    "bca": "BCA",
    "bsc_cs": "B.Sc Computer Science",
    "bsc_maths_ai": "B.Sc Mathematics & AI",
    "bcom": "B.Com",
    "bsc_physics": "B.Sc Physics",
    "bsc_chemistry": "B.Sc Chemistry",
    "mba": "MBA",
    "mba_agri": "MBA Agri Business",
    "mca": "MCA",
    "mtech": "M.Tech",
    "msc": "M.Sc",
}

GENERAL_ENQUIRY = "General enquiry"
UNSPECIFIED_VALUES = {"not specified", "unknown", "none", "null", "undefined", ""}

_CLAUSES = re.compile(r"[!?;,\n]|\.\s|\b(?:but|or|vs|versus|than)\b", re.I)
_REFUSED = re.compile(r"\b(?:not|no|never|except|without|don'?t|didn'?t|isn'?t|other than|instead of|vaddu|nahi|nahin)\b", re.I)
_ANY_BTECH = re.compile(r"\bb\.?\s?tech\b|\b(?:join|study|do|take|pursue|choose|want)\b[^.?!]{0,20}\bengineering\b", re.I)


def named_programs(text: str | None) -> list[str]:
    """The programmes a student's own words name, in the order they were named. Whole words only, and never one that
    the student turned down ("I don't want CSE").

    Dec 2026: this used to look for letters anywhere in the text, so "I am from Mumbai" became MBA and "my recent
    marks" became B.Tech ECE, and staff saw a course the student never mentioned (docs/120)."""
    from app.sru_agent import fees

    found: list[str] = []
    for clause in _CLAUSES.split((text or "").replace("’", "'")):
        if not clause.strip() or _REFUSED.search(clause):
            continue
        key = fees.find_program(clause)
        label = PROGRAM_SLUG_MAP.get(key) or (fees.short_name(key) if key else None)
        if not label and _ANY_BTECH.search(clause):
            label = "B.Tech"                # a B.Tech without a branch: not CSE unless the student said so
        if label and label not in found:
            found.append(label)
    if len(found) > 1 and "B.Tech" in found and any(x.startswith("B.Tech ") for x in found):
        found.remove("B.Tech")
    return found


def resolve_clean_program(
    raw_program: str | None,
    metadata: dict | None = None,
    conversation_text: str | None = None,
) -> str | None:
    """Normalize program names to clean, readable titles (e.g. 'B.Tech CSE').

    Never returns 'Not specified' or raw database slugs. None when nothing names a programme (Dec 2026: it used to
    say "B.Tech CSE", so staff saw a course the student never chose).
    """
    raw = (raw_program or "").strip()
    lower = raw.lower()

    # 1. Exact slug match
    if lower in PROGRAM_SLUG_MAP:
        return PROGRAM_SLUG_MAP[lower]

    # 2. Existing valid human-readable string
    if raw and lower not in UNSPECIFIED_VALUES:
        if " (" in raw and raw.startswith("B.Tech"):
            return raw.split(" (")[0]
        return raw

    # 3. Check metadata for pending question, query, or explicit program field
    if metadata and isinstance(metadata, dict):
        for key in ("program_interest", "program", "program_name", "pending_question", "query"):
            candidate = metadata.get(key)
            if candidate and isinstance(candidate, str):
                c_str = candidate.strip()
                c_lower = c_str.lower()
                if c_lower in PROGRAM_SLUG_MAP:
                    return PROGRAM_SLUG_MAP[c_lower]
                if c_str and c_lower not in UNSPECIFIED_VALUES:
                    if len(c_str.split()) <= 4 and (
                        c_str.startswith("B.") or c_str.startswith("M.") or c_str in ("MBA", "BBA", "BCA", "MCA")
                    ):
                        return c_str
                    if not conversation_text:
                        conversation_text = c_str

    # A hostel or other follow-up is not evidence of interest in the default course.
    if metadata and metadata.get("update_questions") and not conversation_text:
        return GENERAL_ENQUIRY

    # 4. The student's own words, only when they name exactly one programme. Two programmes are a comparison.
    named = named_programs(conversation_text)
    return named[0] if len(named) == 1 else None


# Written by the server on a merged repeat request; a request can never set these itself.
_REPEAT_KEYS = ("followup_topic", "repeat_requests", "last_requested_at", "repeat_name", "repeat_conversation_id",
                "repeat_updates", "request_types", "conversation_lookup")


def _incoming_metadata(data: LeadCreate) -> dict:
    """The request's metadata without empty values or the server's own repeat bookkeeping keys, with the cleaned
    attribution (where the student was) under "attribution"."""
    meta = {k: v for k, v in (data.metadata or {}).items()
            if v is not None and k not in _REPEAT_KEYS and k not in ("attribution", ASKED)}
    where = data.attribution.stored() if data.attribution is not None else None
    if where:
        meta["attribution"] = where
    return meta


# ---- Request types (Dec 2026) -------------------------------------------------------------------------------------
# Every mobile number a student shares is a lead. A number shared for the fee step, "save my number", the contact form
# or a registration (docs/126) is a contact lead; a callback or campus visit is an action the admissions team must act on. One student gets
# one open lead: a contact share joins the open lead for that number, and a callback / visit upgrades an open contact
# lead instead of adding a second row. The type never goes down (a later fee step does not hide a callback).
CONTACT_TYPES = ("mobile_shared", "fee_enquiry", "conversational_lead", "registration")
ACTION_TYPES = ("callback", "campus_visit")
_TYPE_RANK = {"mobile_shared": 1, "fee_enquiry": 2, "conversational_lead": 3, "registration": 4, "callback": 5,
              "campus_visit": 5}


def _stronger_type(current: str | None, new: str | None) -> str | None:
    if not current:
        return new
    if not new or new == current:
        return current
    return new if _TYPE_RANK.get(new, 0) > _TYPE_RANK.get(current, 0) else current


def _open_lead_for(existing: list[ProspectiveLead], request_type: str) -> ProspectiveLead | None:
    """The open lead (newest first) a new request from the same mobile number joins, or None for a new lead."""
    def kind(lead):
        return (lead.metadata_ or {}).get("request_type")

    same = next((x for x in existing if kind(x) == request_type), None)
    if same is not None:
        return same
    if request_type in CONTACT_TYPES:
        # a contact share joins whatever is open: another contact share, a callback or a visit
        return next((x for x in existing if kind(x) in CONTACT_TYPES + ACTION_TYPES), None)
    if request_type in ACTION_TYPES:
        # a callback / visit upgrades an open contact lead (a callback and a visit stay two requests)
        return next((x for x in existing if kind(x) in CONTACT_TYPES), None)
    return None


def _fill_or_note(current, new, key: str, noted: dict):
    """A repeat from another chat only fills a value that is still empty; a different value is noted for staff."""
    if new in (None, ""):
        return current
    if current in (None, ""):
        return new
    if current != new:
        noted[key] = new
    return current


def _apply_hostel_fields(lead: ProspectiveLead, data: LeadCreate, noted: dict | None = None) -> None:
    """Copy the hostel interest / home state the student gave in the chat onto the lead (docs/74). Values only
    ever fill in or move forward: a missing value never clears one already on the lead.

    noted: given for a repeat request from another chat (anyone can send any mobile number), the values only fill in
    what is still empty and a different value is recorded in `noted` for staff instead of replacing the saved one."""
    if noted is not None:
        lead.home_state = _fill_or_note(lead.home_state, data.home_state, "home_state", noted)
        if lead.state_captured_at is None and lead.home_state:
            lead.state_captured_at = data.state_captured_at or datetime.now(timezone.utc)
        if data.hostel_interested is not None:
            if lead.hostel_interested is None:
                lead.hostel_interested = data.hostel_interested
                if data.hostel_interested:
                    lead.hostel_interest_at = data.hostel_interest_at or datetime.now(timezone.utc)
            elif lead.hostel_interested != data.hostel_interested:
                noted["hostel_interested"] = data.hostel_interested
        if data.preferred_language and lead.preferred_language is None:
            lead.preferred_language = data.preferred_language
            lead.preferred_script = data.preferred_script or lead.preferred_script
            lead.language_preference_updated_at = data.language_preference_updated_at or datetime.now(timezone.utc)
        lead.last_detected_language = lead.last_detected_language or data.last_detected_language
        return
    if data.home_state:
        lead.home_state = data.home_state
        lead.state_captured_at = data.state_captured_at or lead.state_captured_at or datetime.now(timezone.utc)
    if data.hostel_interested is True:
        lead.hostel_interested = True
        lead.hostel_interest_at = lead.hostel_interest_at or data.hostel_interest_at or datetime.now(timezone.utc)
    elif data.hostel_interested is False and lead.hostel_interested is None:
        lead.hostel_interested = False
    # docs/75: the student's explicit language choice, and the language last detected (kept apart)
    if data.preferred_language:
        lead.preferred_language = data.preferred_language
        lead.preferred_script = data.preferred_script or lead.preferred_script
        lead.language_preference_updated_at = (data.language_preference_updated_at
                                               or lead.language_preference_updated_at or datetime.now(timezone.utc))
    if data.last_detected_language:
        lead.last_detected_language = data.last_detected_language


_PROGRAM_HINT_KEYS = ("program_interest", "program", "program_name", "pending_question", "query")


def _named_program(data: LeadCreate, clean_prog: str | None) -> str | None:
    """clean_prog only when the request itself named a programme: a programme guessed from other text must not
    replace (or be noted against) the programme on a lead."""
    raw = (data.program_interest or "").strip().lower()
    if raw and raw not in UNSPECIFIED_VALUES:
        return clean_prog
    meta = data.metadata or {}
    if any(isinstance(meta.get(k), str) and meta[k].strip() for k in _PROGRAM_HINT_KEYS):
        return clean_prog
    return None


def _merge_repeat(same: ProspectiveLead, data: LeadCreate, clean_prog: str | None) -> None:
    """Merge a repeat callback / visit request into the open lead it repeats.

    The public form can be sent with anyone's mobile number (Dec 2026 security review), so only a repeat from the
    lead's own chat updates it. A repeat from another chat, or with no chat, keeps everything already saved (name,
    chat, programme, marks, hostel, language and other details): it only fills in what is still empty, and a
    different value is noted in metadata.repeat_name / repeat_conversation_id / repeat_updates for staff to check."""
    same_chat = data.conversation_id is not None and data.conversation_id == same.conversation_id
    meta = dict(same.metadata_ or {})
    incoming = _incoming_metadata(data)
    # where the student first came from is kept; a later page never replaces it
    where = incoming.pop("attribution", None)
    if where and not meta.get("attribution"):
        meta["attribution"] = where
    # the request type only moves up (contact share -> callback), and every type asked for is listed for staff
    new_type = incoming.pop("request_type", None)
    old_type = meta.get("request_type")
    meta["request_type"] = _stronger_type(old_type, new_type)
    seen = meta.get("request_types") if isinstance(meta.get("request_types"), list) else ([old_type] if old_type else [])
    if new_type and new_type not in seen:
        seen = seen + [new_type]
    if seen:
        meta["request_types"] = seen
    # Preserve each unresolved question when a second callback joins an open lead.
    questions = incoming.pop("update_questions", None)
    if isinstance(questions, list):
        prior = meta.get("update_questions")
        items = (prior if isinstance(prior, list) else []) + questions
        meta["update_questions"] = list(dict.fromkeys(q[:500] for q in items if isinstance(q, str) and q.strip()))
    noted: dict = {}
    clean_prog = _named_program(data, clean_prog)
    new_name, new_email = (data.name or "").strip(), (data.email or "").strip()
    if new_email and (same_chat or not same.email):
        same.email = new_email
    if same_chat:
        meta.update(incoming)
        same.program_interest = clean_prog or same.program_interest
        same.score = (data.score.strip() if data.score else None) or same.score
        _apply_hostel_fields(same, data)
        if new_name and not same.name:
            same.name = new_name            # a number shared first, the name given later in the same chat
        if data.conversation_id is not None and same.conversation_id is None:
            same.conversation_id = data.conversation_id
    else:
        for key, value in incoming.items():
            meta[key] = _fill_or_note(meta.get(key), value, key, noted)
        same.program_interest = _fill_or_note(same.program_interest, clean_prog, "program_interest", noted)
        same.score = _fill_or_note(same.score, data.score.strip() if data.score else None, "score", noted)
        _apply_hostel_fields(same, data, noted)
        if new_name and new_name != same.name:
            if not same.name:
                same.name = new_name
            else:
                meta["repeat_name"] = new_name
        if data.conversation_id is not None:
            if same.conversation_id is None:
                same.conversation_id = data.conversation_id
            else:
                meta["repeat_conversation_id"] = str(data.conversation_id)
        if noted:
            meta["repeat_updates"] = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in noted.items()}
    meta["repeat_requests"] = int((same.metadata_ or {}).get("repeat_requests") or 0) + 1
    meta["last_requested_at"] = datetime.now(timezone.utc).isoformat()
    same.metadata_ = meta


def public_submission(data: LeadCreate) -> LeadCreate:
    """Only the verified chat offer can supply staff tasks, and the source page only through the checked
    `attribution` field (never raw metadata)."""
    if not data.metadata:
        return data
    reserved = {"update_questions", "followup_topic", ASKED, "cancelled_at", "attribution", "request_types", "contact_form",
                "consent_text"}
    return data.model_copy(update={"metadata": {k: v for k, v in data.metadata.items() if k not in reserved}})


async def create_lead(db: AsyncSession, data: LeadCreate) -> ProspectiveLead:
    """Register a new prospective student lead into the database."""
    clean_prog = resolve_clean_program(
        raw_program=data.program_interest,
        metadata=data.metadata,
    )
    # v4.15.0: the same student asking again (another browser, after "Start fresh", a day later) must not give
    # the admissions team a second lead: a callback / visit request from the same mobile number that is still
    # "new" (not yet handled) and less than 7 days old is updated instead, and the repeat is counted.
    # Dec 2026: the same student is matched by the canonical number ("+91 98765 43210" and "9876543210"
    # are one student), and a contact share and a callback join one open lead (see _open_lead_for).
    request_type = (data.metadata or {}).get("request_type")
    key = phone_key(data.phone)
    if data.source == "chat_inquiry" and request_type and key:
        # Two requests from one number at the same moment wait for each other, so the second one finds the first.
        await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"lead:{key}", 0))))
        if done := await lead_for_offer(db, data):
            logger.info("Callback offer already saved on lead %s", done.id)
            return done
        since = datetime.now(timezone.utc) - timedelta(days=7)
        existing = (await db.execute(
            select(ProspectiveLead).where(_phone_matches(key),
                                          ProspectiveLead.status == "new",
                                          ProspectiveLead.source == "chat_inquiry",
                                          ProspectiveLead.created_at >= since)
            .order_by(ProspectiveLead.created_at.desc()).with_for_update())).scalars().all()
        same = _open_lead_for(existing, request_type)
        if same is not None:
            _merge_repeat(same, data, clean_prog)
            await enqueue(db, same, data)
            # Keep the original source and record the repeat touch separately.
            from app.services.crm_tracking import host_of
            host = host_of(data.attribution.page_url) if data.attribution else ""
            try:
                async with db.begin_nested():
                    await crm_work.activity(db, same.id, "Student", "Repeat", " · ".join(filter(None, (request_type, host)))[:500])
            except Exception as exc:
                logger.warning("Repeat history unavailable: %s", type(exc).__name__)
            await db.commit()
            await db.refresh(same)
            logger.info("Repeat request merged into lead %s (mobile ending %s)", same.id, (same.phone or "")[-4:])
            return same
    incoming = _incoming_metadata(data)
    if request_type:
        incoming["request_types"] = [request_type]
    lead = ProspectiveLead(
        name=(data.name or "").strip(),      # "" when the student only shared their number
        phone=data.phone.strip(),
        email=data.email.strip() if data.email else None,
        program_interest=clean_prog,
        score=data.score.strip() if data.score else None,
        exam_type=data.exam_type.strip() if data.exam_type else None,
        source=data.source,
        conversation_id=data.conversation_id,
        metadata_=incoming or None,
        status="new",
    )
    _apply_hostel_fields(lead, data)
    db.add(lead)
    await enqueue(db, lead, data)
    await db.commit()
    await db.refresh(lead)
    # No name or full mobile number in application logs (personal data); the lead id is enough to find it.
    logger.info("Captured prospective lead %s (mobile ending %s) for %s from %s (%s)", lead.id,
                (lead.phone or "")[-4:], lead.program_interest, lead.source, request_type or "form")
    return lead


def _from_calculator():
    """The leads staff see as "Fee calculator" or "Calculator callback" (frontend: admin/leadSource.ts requestLabel)."""
    return (ProspectiveLead.source.in_(["calculator", "scholarship_calculator", "scholarship_calculator_callback"])
            | (func.coalesce(ProspectiveLead.metadata_["contact_form"].astext, "") == "fee_calculator"))


# The programme on the profile of the student who wrote in the lead's own chat (a json text such as "btech_cse").
_PROFILE_PROGRAM = """(SELECT saved.memory_value FROM conversations own
  JOIN user_memories saved ON saved.session_id=own.session_id AND saved.memory_key='agent.program_interest'
  WHERE own.id=prospective_leads.conversation_id LIMIT 1)"""
# What the student wrote in that chat, for a lead without a programme.
_STUDENT_WORDS = """(SELECT string_agg(left(said.content,300), chr(10) ORDER BY said.created_at) FROM messages said
  WHERE said.conversation_id=prospective_leads.conversation_id AND said.role='user'
    AND said.metadata->>'superseded' IS DISTINCT FROM 'true')"""


def program_columns():
    """The two columns shown_program needs beside a lead."""
    without = func.coalesce(ProspectiveLead.program_interest, "").in_(["", GENERAL_ENQUIRY])
    return literal_column(_PROFILE_PROGRAM), case((without, literal_column(_STUDENT_WORDS)), else_=None)


def shown_program(lead: ProspectiveLead, profile: str | None, words: str | None) -> tuple[str | None, bool]:
    """(programme to show, True when it was only asked about). Nothing is guessed and nothing is saved here."""
    from app.sru_agent import fees

    saved = resolve_clean_program(lead.program_interest, lead.metadata_ if isinstance(lead.metadata_, dict) else None)
    if saved and saved != GENERAL_ENQUIRY:
        return saved, False
    try:
        key = str(json.loads(profile)).strip().lower() if profile else ""
    except ValueError:
        key = ""
    chosen = PROGRAM_SLUG_MAP.get(key) or PROGRAM_SLUG_MAP.get(fees.find_program(key) if key else None)
    if chosen:
        return chosen, False
    named = named_programs(words)
    if not named and isinstance(lead.metadata_, dict):      # the fee calculator's own first choice, with the student's marks
        named = [p for p in [resolve_clean_program(str(lead.metadata_.get("calculated_program") or ""))] if p]
    return (", ".join(named[:3]), True) if named else (saved, False)


def given_score(lead: ProspectiveLead) -> tuple[str | None, str | None]:
    """The marks and exam the student entered. Until 24 Dec 2026 the calculator wrote "Direct Inquiry" for "no marks"
    and named the exam that happened to be selected."""
    return (None, None) if lead.score == "Direct Inquiry" else (lead.score, lead.exam_type)


def lead_query(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 50,
    search: str | None = None,
    program: str | None = None,
    source: str | None = None,
    status: str | None = None,
    home_state: str | None = None,
    hostel_interested: bool | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    preferred_language: str | None = None,
    website: str | None = None,
    owner: str | None = None,
    request_type: str | None = None,
    until: datetime | None = None,
    queue: str | None = None,
    placement: str | None = None,
    campaign: str | None = None,
    consent: str | None = None,
):
    """Retrieve paginated prospective leads with optional filtering and search.

    home_state: an approved name, "not_provided" (no state given) or "all". date_from / date_to: on created_at."""
    stmt = select(ProspectiveLead)
    for key, value in (("placement", placement), ("utm_campaign", campaign)):
        if value:
            stmt = stmt.where(ProspectiveLead.metadata_["attribution"][key].astext == value)
    if consent in ("permitted", "blocked") or queue in ("due","overdue"):
        eligible = text("""coalesce(status <> 'do_not_contact'
            AND NOT (metadata ? 'cancelled_at')
            AND (metadata ? 'consent' OR metadata ? 'consent_given')
            AND (NOT (metadata ? 'consent') OR metadata @> '{"consent": true}')
            AND (NOT (metadata ? 'consent_given') OR metadata @> '{"consent_given": true}'), false)""")
        stmt = stmt.where(eligible if consent != "blocked" or queue else text("NOT " + eligible.text))
    if website:
        stmt = stmt.where(text(LEAD_SITE + " = :site").bindparams(site=website))
    if owner:
        if owner == "unassigned":
            stmt = stmt.where(text("NOT EXISTS (SELECT FROM crm_work WHERE lead_id=prospective_leads.id AND owner IS NOT NULL)"))
        else:
            stmt = stmt.where(text("id IN (SELECT lead_id FROM crm_work WHERE owner=:owner)").bindparams(owner=owner))
    if request_type == "registration":      # also when the student asked for a call as well, which is the stronger type
        stmt = stmt.where(ProspectiveLead.metadata_.contains({"request_types": ["registration"]}))
    elif request_type:
        stmt = stmt.where(ProspectiveLead.metadata_["request_type"].astext == request_type)
    if until:
        stmt = stmt.where(ProspectiveLead.created_at < until)
    if queue in ("due","overdue"):
        today = datetime.now(IST).replace(hour=0,minute=0,second=0,microsecond=0)
        check = "due_at < :lo" if queue == "overdue" else "due_at >= :lo AND due_at < :hi"
        params = {"lo": today} if queue == "overdue" else {"lo":today,"hi":today+timedelta(days=1)}
        stmt = stmt.where(text("id IN (SELECT lead_id FROM crm_work WHERE " + check + ")").bindparams(**params),
                          ProspectiveLead.status.notin_(["lost","enrolled","do_not_contact"]),
                          ProspectiveLead.metadata_["cancelled_at"].astext.is_(None))
    if preferred_language and preferred_language != "all":
        if preferred_language == "not_selected":
            stmt = stmt.where(ProspectiveLead.preferred_language.is_(None))
        else:
            stmt = stmt.where(ProspectiveLead.preferred_language == preferred_language)
    if home_state and home_state != "all":
        if home_state == "not_provided":
            stmt = stmt.where(ProspectiveLead.home_state.is_(None))
        else:
            stmt = stmt.where(ProspectiveLead.home_state == home_state)
    if hostel_interested is not None:
        stmt = stmt.where(ProspectiveLead.hostel_interested.is_(hostel_interested))
    if date_from is not None:
        stmt = stmt.where(ProspectiveLead.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(ProspectiveLead.created_at <= date_to)

    if search:
        search_pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            (ProspectiveLead.name.ilike(search_pattern))
            | (ProspectiveLead.phone.ilike(search_pattern))
            | (ProspectiveLead.email.ilike(search_pattern))
        )

    if program and program != "all":
        # Older leads hold the short code ("btech_cse"), and a lead without a programme shows the one on the profile.
        term = program.strip().lower()
        keys = [k for k, label in PROGRAM_SLUG_MAP.items() if term in label.lower()]
        stmt = stmt.where(ProspectiveLead.program_interest.ilike(f"%{program.strip()}%")
                          | ProspectiveLead.program_interest.in_(keys)
                          | (func.coalesce(ProspectiveLead.program_interest, "").in_(["", GENERAL_ENQUIRY])
                             & text(f"{_PROFILE_PROGRAM} = ANY(:programs)").bindparams(
                                 programs=[f'"{k}"' for k in keys])))

    if source and source != "all":
        if source in ("calculator", "scholarship_calculator"):
            stmt = stmt.where(_from_calculator())
        elif source == "chat_inquiry":
            stmt = stmt.where(ProspectiveLead.source == source, ~_from_calculator())
        else:
            stmt = stmt.where(ProspectiveLead.source == source)

    if status and status != "all":
        stages = {"new": ("new","interested"), "lost": ("lost","rejected")}
        stmt = stmt.where(ProspectiveLead.status.in_(stages.get(status, (status,))))

    return stmt


async def list_leads(db, page=1, page_size=50, **filters):
    """One page of leads, newest first, with the total: one trip to the database.

    Every lead gets the website it came from and the programme to show. Until Dec 2026 opening the list also wrote a
    guessed programme into the lead. It now only reads."""
    stmt = lead_query(db, **filters)
    newest = ProspectiveLead.created_at.desc(), ProspectiveLead.id
    # The page is cut first, so the website and the programme are looked up for its leads only.
    cut = (stmt.with_only_columns(ProspectiveLead.id, func.count().over().label("total")).order_by(*newest)
           .offset((page - 1) * page_size).limit(page_size)).cte("cut").prefix_with("MATERIALIZED")
    rows = (await db.execute(
        select(ProspectiveLead, cut.c.total, literal_column(LEAD_SITE), *program_columns())
        .join(cut, cut.c.id == ProspectiveLead.id).order_by(*newest))).all()
    if rows:
        total = rows[0][1]
    else:                                        # a page after the last one still knows how many there are
        total = (await db.scalar(select(func.count()).select_from(stmt.subquery()))) or 0 if page > 1 else 0
    leads = []
    for lead, _total, website, profile, words in rows:
        db.expunge(lead)                         # what follows is for the screen only and can never be saved
        lead.program_interest, lead.program_asked = shown_program(lead, profile, words)
        lead.score, lead.exam_type = given_score(lead)
        lead.website = website                   # the same rule as the website filter
        leads.append(lead)
    return total, leads


async def get_lead_stats(db: AsyncSession) -> dict:
    """Aggregate KPI statistics on prospective student inquiries."""
    today = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    row = (await db.execute(select(
        func.count().label("total_leads"),
        func.count().filter(ProspectiveLead.source == "chat_inquiry", ~_from_calculator()).label("chat_leads"),
        func.count().filter(_from_calculator()).label("calculator_leads"),
        func.count().filter(ProspectiveLead.created_at >= today).label("today_leads"),
        func.count().filter(ProspectiveLead.status == "enrolled").label("enrolled_leads"),
    ).select_from(ProspectiveLead))).mappings().one()
    return dict(row)


DO_NOT_CONTACT = "do_not_contact"


async def cancel_lead(db: AsyncSession, lead_id: UUID, reason: str = "") -> ProspectiveLead | None:
    """The student withdrew a callback / visit request: mark the lead so nobody phones them.

    The lead is kept (not deleted) so the admissions team can see that the request was withdrawn.
    """
    lead = await db.get(ProspectiveLead, lead_id)
    if not lead:
        return None
    lead.status = DO_NOT_CONTACT
    lead.metadata_ = {**(lead.metadata_ or {}), "consent": False,
                      "cancelled_at": datetime.now(timezone.utc).isoformat(),
                      "cancel_reason": (reason or "Student asked not to be contacted")[:200]}
    await withdraw(db, lead_id)
    await db.commit()
    await db.refresh(lead)
    logger.info("Lead %s marked do-not-contact at the student's request", lead_id)
    return lead


async def update_lead_status(db: AsyncSession, lead_id: UUID, new_status: str,
                             previous: str | None = None, who: str = "Shared admin") -> ProspectiveLead | None:
    if new_status not in {"new","contacted","counselled","applied","enrolled","lost","do_not_contact","interested","rejected"}:
        raise HTTPException(422, "Unknown stage")
    lead = await db.scalar(select(ProspectiveLead).where(ProspectiveLead.id==lead_id).with_for_update())
    if not lead:
        return None
    if previous is not None and previous != lead.status:
        raise HTTPException(409,"Stage changed. Refresh before updating.")
    if lead.status=="do_not_contact" or (lead.metadata_ or {}).get("cancelled_at"):
        raise HTTPException(409,"Contact permission has been withdrawn.")
    if lead.status!=new_status:
        await crm_work.activity(db,lead_id,who,"Stage",f"{lead.status} → {new_status}")
        lead.status = new_status
        await db.commit()
        await db.refresh(lead)
    return lead


def phone_key(phone: str | None) -> str:
    """Canonical Indian mobile or a complete number with its international dialling code."""
    number = normalize_phone(phone or "").lstrip("+")
    return number if 10 <= len(number) <= 15 else ""


def _phone_matches(key: str):
    """Match country codes exactly. Accept known Indian formatting variants only."""
    values = [key]
    if re.fullmatch(r"[6-9][0-9]{9}", key):
        values.extend(["91" + key, "0" + key])
    return func.regexp_replace(ProspectiveLead.phone, r"\D", "", "g").in_(values)


async def sync_hostel_fields(
    db: AsyncSession,
    *,
    phone: str | None,
    lead_id: str | None = None,
    home_state: str | None = None,
    hostel_interested: bool | None = None,
    hostel_interest_at: datetime | None = None,
    state_captured_at: datetime | None = None,
) -> int:
    """Put the student's home state / hostel interest on their leads: the lead saved from this chat (lead_id)
    and every lead with the same mobile number. Nothing else on the lead changes; no lead is created (a student
    without a lead keeps the values in their profile, and they are copied when a lead is created).
    Returns the number of leads updated."""
    leads: dict = {}
    if lead_id:
        try:
            one = await db.get(ProspectiveLead, UUID(str(lead_id)))
        except (TypeError, ValueError):
            one = None
        if one is not None:
            leads[one.id] = one
    key = phone_key(phone)
    if key:
        rows = (await db.execute(select(ProspectiveLead).where(_phone_matches(key)))).scalars().all()
        for row in rows:
            leads[row.id] = row
    now = datetime.now(timezone.utc)
    changed = 0
    for lead in leads.values():
        before = (lead.home_state, lead.hostel_interested, lead.hostel_interest_at, lead.state_captured_at)
        if home_state and lead.home_state != home_state:
            lead.home_state = home_state
            lead.state_captured_at = state_captured_at or now
        elif home_state and lead.state_captured_at is None:
            lead.state_captured_at = state_captured_at or now
        if hostel_interested is True and not lead.hostel_interested:
            lead.hostel_interested = True
            lead.hostel_interest_at = hostel_interest_at or now
        elif hostel_interested is False and lead.hostel_interested:
            lead.hostel_interested = False       # the student later said they will not stay in the hostel
        if before != (lead.home_state, lead.hostel_interested, lead.hostel_interest_at, lead.state_captured_at):
            changed += 1
    if changed:
        await db.commit()
        logger.info("Hostel interest / home state synced to %d lead(s)", changed)
    return changed


async def hostel_insights(db: AsyncSession, date_from: datetime | None = None,
                          date_to: datetime | None = None) -> dict:
    """Unique hostel-interested students (one per mobile number), by home state. Real rows only.

    date_from / date_to filter on when the interest was recorded (hostel_interest_at, else created_at)."""
    from app.sru_agent import home_states

    when = func.coalesce(ProspectiveLead.hostel_interest_at, ProspectiveLead.created_at)
    stmt = select(ProspectiveLead.phone, ProspectiveLead.home_state, ProspectiveLead.state_captured_at,
                  ProspectiveLead.created_at).where(ProspectiveLead.hostel_interested.is_(True))
    if date_from is not None:
        stmt = stmt.where(when >= date_from)
    if date_to is not None:
        stmt = stmt.where(when <= date_to)
    students: dict[str, tuple] = {}
    for phone, state, captured, created in (await db.execute(stmt)).all():
        key = phone_key(phone) or f"lead:{phone}"
        stamp = captured or created
        best = students.get(key)
        # the latest home state the student gave wins; a lead without one never hides one that has it
        if best is None or (state and (not best[0] or (stamp and best[1] and stamp > best[1]))):
            students[key] = (state, stamp)
    counts: dict[str, int] = {}
    not_provided = 0
    for state, _stamp in students.values():
        if state:
            counts[state] = counts.get(state, 0) + 1
        else:
            not_provided += 1
    total = len(students)
    telangana = counts.get(home_states.UNIVERSITY_STATE, 0)
    outside = counts.get(home_states.OUTSIDE_INDIA, 0)
    by_state = sorted(({"state": name, "code": (home_states.by_name(name).code if home_states.by_name(name)
                                                 else name[:3].upper()), "count": n}
                       for name, n in counts.items()), key=lambda r: (-r["count"], r["state"]))
    return {
        "total_interested": total,
        "telangana": telangana,
        "other_states": sum(counts.values()) - telangana - outside,
        "outside_india": outside,
        "not_provided": not_provided,
        "states_represented": len([n for n in counts if n != home_states.OUTSIDE_INDIA]),
        "completion_rate": round(100.0 * (total - not_provided) / total, 1) if total else 0.0,
        "by_state": by_state,
        "date_from": date_from,
        "date_to": date_to,
    }
