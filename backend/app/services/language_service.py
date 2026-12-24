"""Adaptive Language Intelligence: persistence and admin analytics (docs/75).

* The student's language preferences are part of their agent profile (user_memories rows "agent.preferred_language",
  "agent.preferred_script", "agent.auto_language_switch", ...): that profile is the source of truth.
* record_event(): one row in language_preference_events per explicit change (for trends; no name, no phone).
* sync_lead_language(): copies the explicit preference (and, apart, the detected language) onto the student's leads.
* insights(): real counts for "Language & Regional Insights"; nothing is estimated or made up. Explicit choices and
  automatically detected languages are always reported separately.
* forget_session(): Settings > Forget my details also deletes the session's preference events.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import DateTime, cast, delete, func, literal, null, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.language import LanguagePreferenceEvent
from app.models.lead import ProspectiveLead
from app.models.memory import UserMemory
from app.models.telemetry import TurnTelemetry

logger = logging.getLogger(__name__)

_PROFILE_KEYS = ("preferred_language", "preferred_script", "auto_language_switch", "language_preference_updated_at",
                 "last_detected_language", "home_state", "language_onboarding")
_PREFIX = "agent."
ROMAN = "Latn"


def _when(value) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ---- events ------------------------------------------------------------------------------------------------------
async def record_event(db: AsyncSession, session_id: str, before: dict, after: dict, source: str) -> bool:
    """Save one explicit change. Nothing is saved when nothing changed."""
    if (before.get("preferred_language"), before.get("preferred_script"), before.get("auto_language_switch")) == (
            after.get("preferred_language"), after.get("preferred_script"), after.get("auto_language_switch")):
        return False
    db.add(LanguagePreferenceEvent(
        id=uuid.uuid4(), session_id=session_id[:64],
        previous_language=before.get("preferred_language"), new_language=after.get("preferred_language"),
        previous_script=before.get("preferred_script"), new_script=after.get("preferred_script"),
        auto_language_switch=after.get("auto_language_switch") is not False,
        source=(source if source in ("onboarding", "settings", "chat") else "settings")))
    await db.commit()
    return True


async def forget_session(db: AsyncSession, session_id: str) -> int:
    result = await db.execute(delete(LanguagePreferenceEvent).where(LanguagePreferenceEvent.session_id == session_id))
    await db.commit()
    return int(result.rowcount or 0)


# ---- leads -------------------------------------------------------------------------------------------------------
async def sync_lead_language(db: AsyncSession, *, phone: str | None, lead_id: str | None, preferred_language,
                             preferred_script, last_detected_language, updated_at) -> int:
    """Put the student's language preference on their leads (the lead saved from this chat and every lead with the
    same mobile number). No lead is created; removing the preference (auto-detect) clears it on the leads too."""
    from app.services.lead_service import phone_key

    leads: dict = {}
    if lead_id:
        try:
            one = await db.get(ProspectiveLead, uuid.UUID(str(lead_id)))
        except (TypeError, ValueError):
            one = None
        if one is not None:
            leads[one.id] = one
    key = phone_key(phone)
    if key:
        rows = (await db.execute(select(ProspectiveLead).where(
            func.right(func.regexp_replace(ProspectiveLead.phone, r"\D", "", "g"), 10) == key))).scalars().all()
        for row in rows:
            leads[row.id] = row
    changed = 0
    for lead in leads.values():
        before = (lead.preferred_language, lead.preferred_script, lead.last_detected_language)
        lead.preferred_language = preferred_language
        lead.preferred_script = preferred_script if preferred_language else None
        if last_detected_language:
            lead.last_detected_language = last_detected_language
        if before != (lead.preferred_language, lead.preferred_script, lead.last_detected_language):
            lead.language_preference_updated_at = updated_at or datetime.now(timezone.utc)
            changed += 1
    if changed:
        await db.commit()
    return changed


# ---- analytics ---------------------------------------------------------------------------------------------------
async def _profiles(db: AsyncSession) -> dict[str, dict]:
    """session_id -> {key: value} for the language / home state keys of every agent profile."""
    keys = [_PREFIX + k for k in _PROFILE_KEYS]
    rows = (await db.execute(select(UserMemory.session_id, UserMemory.memory_key, UserMemory.memory_value,
                                    UserMemory.updated_at).where(UserMemory.memory_key.in_(keys)))).all()
    out: dict[str, dict] = defaultdict(dict)
    for sid, key, value, updated in rows:
        try:
            out[sid][key[len(_PREFIX):]] = json.loads(value)
        except (TypeError, ValueError):
            continue
        out[sid].setdefault("_updated", updated)
    return out


def _in_range(when: datetime | None, date_from: datetime | None, date_to: datetime | None) -> bool:
    if when is None:
        return date_from is None and date_to is None
    if date_from and when < date_from:
        return False
    if date_to and when > date_to:
        return False
    return True


async def insights(db: AsyncSession, *, date_from: datetime | None = None, date_to: datetime | None = None,
                   language: str | None = None, home_state: str | None = None) -> dict:
    from app.sru_agent.lingo import registry

    profiles = await _profiles(db)
    # explicit choices made in the date range (when the preference was last updated)
    explicit: dict[str, dict] = {}
    for sid, p in profiles.items():
        code = p.get("preferred_language")
        if not registry.get(code):
            continue
        when = _when(p.get("language_preference_updated_at")) or p.get("_updated")
        if not _in_range(when, date_from, date_to):
            continue
        if language and language != "all" and code != language:
            continue
        if home_state and home_state != "all":
            if home_state == "not_provided" and p.get("home_state"):
                continue
            if home_state != "not_provided" and p.get("home_state") != home_state:
                continue
        explicit[sid] = p

    by_language = Counter(p["preferred_language"] for p in explicit.values())
    scripts = Counter("roman" if (p.get("preferred_script") or ROMAN) == ROMAN else "native"
                      for p in explicit.values() if p.get("preferred_language") != "en")
    modes = Counter("locked" if p.get("auto_language_switch") is False else "auto" for p in explicit.values())
    by_state: dict[str, Counter] = defaultdict(Counter)
    for p in explicit.values():
        by_state[p.get("home_state") or "Not provided"][p["preferred_language"]] += 1

    # automatically detected / used languages, from the turns in the date range (aggregated in the database)
    def ranged(stmt):
        if date_from:
            stmt = stmt.where(TurnTelemetry.created_at >= date_from)
        if date_to:
            stmt = stmt.where(TurnTelemetry.created_at <= date_to)
        return stmt

    spoken, day = TurnTelemetry.response_language, func.date_trunc("day", TurnTelemetry.created_at)
    nothing = null()
    trend_rows = select(literal("trend"), spoken, day, func.count()).where(spoken.is_not(None))
    if language and language != "all":
        trend_rows = trend_rows.where(spoken == language)
    detected, reply_turns, trend, active_sessions = Counter(), Counter(), defaultdict(Counter), set()
    # One trip to the database for the four answers.
    for kind, value, when, n in await db.execute(union_all(
            ranged(select(literal("detected"), TurnTelemetry.detected_language, cast(nothing, DateTime(timezone=True)),
                          func.count(func.distinct(TurnTelemetry.session_id)))
                   .where(TurnTelemetry.detected_language.is_not(None))).group_by(TurnTelemetry.detected_language),
            ranged(select(literal("reply"), spoken, cast(nothing, DateTime(timezone=True)), func.count())
                   .where(spoken.is_not(None))).group_by(spoken),
            ranged(trend_rows).group_by(day, spoken),
            ranged(select(literal("session"), TurnTelemetry.session_id, cast(nothing, DateTime(timezone=True)), literal(1))
                   .where(TurnTelemetry.session_id.is_not(None)).distinct()))):
        if kind == "detected":
            detected[value] = n
        elif kind == "reply":
            reply_turns[value] = n
        elif kind == "trend":
            trend[when.date().isoformat()][value] += n
        else:
            active_sessions.add(value)
    # every session that chatted in the range, with or without an explicit choice
    with_choice_ever = {sid for sid, p in profiles.items() if registry.get(p.get("preferred_language"))}
    without = len(active_sessions - with_choice_ever)

    estmt = select(LanguagePreferenceEvent.previous_language, LanguagePreferenceEvent.new_language,
                   LanguagePreferenceEvent.source, LanguagePreferenceEvent.created_at)
    if date_from:
        estmt = estmt.where(LanguagePreferenceEvent.created_at >= date_from)
    if date_to:
        estmt = estmt.where(LanguagePreferenceEvent.created_at <= date_to)
    events = (await db.execute(estmt)).all()
    changes = Counter((prev or "auto", new or "auto") for prev, new, _src, _at in events)
    change_sources = Counter(src for _p, _n, src, _at in events)

    def name(code: str) -> str:
        lang = registry.get(code)
        return lang.name if lang else code

    return {
        "explicit_users": len(explicit),
        "users_without_explicit": without,
        "active_users": len(active_sessions),
        "by_language": [{"code": c, "name": name(c), "count": n} for c, n in by_language.most_common()],
        "detected_languages": [{"code": c, "name": name(c), "count": n} for c, n in detected.most_common()],
        "reply_languages": [{"code": c, "name": name(c), "turns": n} for c, n in reply_turns.most_common()],
        "scripts": {"roman": scripts.get("roman", 0), "native": scripts.get("native", 0)},
        "modes": {"auto": modes.get("auto", 0), "locked": modes.get("locked", 0)},
        "by_state": sorted(({"state": st, "total": sum(c.values()),
                             "languages": [{"code": k, "name": name(k), "count": v} for k, v in c.most_common()]}
                            for st, c in by_state.items()), key=lambda r: (-r["total"], r["state"])),
        "trend": [{"date": d, "languages": dict(c)} for d, c in sorted(trend.items())],
        "changes": [{"from": a, "from_name": name(a) if a != "auto" else "Auto-detect", "to": b,
                     "to_name": name(b) if b != "auto" else "Auto-detect", "count": n}
                    for (a, b), n in changes.most_common(20)],
        "change_sources": dict(change_sources),
        "total_changes": len(events),
        "date_from": date_from,
        "date_to": date_to,
    }


def _mask(session_id: str) -> str:
    return re.sub(r".(?=.{4})", "•", session_id[-8:]) if session_id else ""


async def export_rows(db: AsyncSession, *, date_from=None, date_to=None, language=None, home_state=None) -> list[dict]:
    """One row per student with an explicit language preference (session ids masked)."""
    from app.sru_agent.lingo import registry

    rows = []
    for sid, p in (await _profiles(db)).items():
        code = p.get("preferred_language")
        if not registry.get(code):
            continue
        when = _when(p.get("language_preference_updated_at")) or p.get("_updated")
        if not _in_range(when, date_from, date_to):
            continue
        if language and language != "all" and code != language:
            continue
        if home_state and home_state != "all" and (p.get("home_state") or "not_provided") != home_state:
            continue
        rows.append({
            "student": _mask(sid),
            "preferred_language": registry.get(code).name,
            "preferred_script": p.get("preferred_script") or ROMAN,
            "mode": "locked" if p.get("auto_language_switch") is False else "auto",
            "last_detected_language": (registry.get(p.get("last_detected_language")).name
                                       if registry.get(p.get("last_detected_language")) else ""),
            "home_state": p.get("home_state") or "",
            "preference_updated_at": when.isoformat() if when else "",
        })
    rows.sort(key=lambda r: r["preference_updated_at"], reverse=True)
    return rows


def default_range(days: int = 30) -> tuple[datetime, datetime]:
    end = datetime.now(timezone.utc)
    return end - timedelta(days=days), end

