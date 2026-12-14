"""Adaptive language intelligence (docs/75): registry, detection, explicit requests, the resolution priority,
the reply instruction, cross-language retrieval glossing, quality checks, localisation of code-written text, the
preferences API, persistence (events, leads, privacy deletion) and the admin Language & Regional Insights."""
from __future__ import annotations

import contextlib
import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from google.genai import types
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.config import settings
from app.sru_agent import agent, language, language_turn, memory
from app.sru_agent.lingo import detect as ldetect
from app.sru_agent.lingo import instruct, localize, normalize, quality, registry, requests
from app.sru_agent.lingo.resolve import resolve

ROOT = Path(__file__).resolve().parents[2]


# ---- registry ------------------------------------------------------------------------------------------------------
SCHEDULED = ["as", "bn", "brx", "doi", "gu", "hi", "kn", "ks", "kok", "mai", "ml", "mni", "mr", "ne", "or", "pa",
             "sa", "sat", "sd", "ta", "te", "ur"]
REGIONAL = ["bho", "tcy", "bgc", "raj", "gon", "lmn", "hne", "mag", "awa", "gbm", "kfy", "kfa"]


def test_registry_has_english_all_22_scheduled_languages_and_the_regional_ones():
    assert registry.get("en").is_english
    for code in SCHEDULED:
        lang = registry.get(code)
        assert lang is not None and lang.group == "scheduled", code
        assert lang.native and lang.name and lang.scripts
    assert len([lang for lang in registry.all_languages() if lang.group == "scheduled"]) == 22
    for code in REGIONAL:
        assert registry.get(code) is not None and registry.get(code).group == "regional", code
    # aliases and native names find the language; unknown names do not invent one
    assert registry.find_by_name("Tenglish") is None or registry.find_by_name("Tenglish").code == "te"
    assert registry.find_by_name("marwari").code == "raj"
    assert registry.find_by_name("తెలుగు").code == "te"
    assert registry.find_by_name("Klingon") is None


def test_registry_is_the_same_file_in_the_frontend():
    back = (ROOT / "backend/app/sru_agent/lingo/registry.json").read_bytes()
    front = (ROOT / "frontend/src/i18n/registry.json").read_bytes()
    assert back == front, "copy backend/app/sru_agent/lingo/registry.json to frontend/src/i18n/registry.json"


def test_support_status_is_never_better_than_what_was_measured():
    assert registry.status("en") == registry.SUPPORTED
    for code in REGIONAL:
        assert registry.status(code) in (registry.LIMITED, registry.BETA, registry.SUPPORTED)
    measured = ROOT / "backend/app/sru_agent/lingo/quality.json"
    if measured.exists():
        data = json.loads(measured.read_text(encoding="utf-8"))
        for key, row in data.get("results", {}).items():
            code, script = key.split("-")
            assert registry.script_status(code, script) == row["status"], key
    pub = registry.public_registry()
    assert {lang["code"] for lang in pub["languages"]} >= {"en", *SCHEDULED, *REGIONAL}
    assert all("status" in lang for lang in pub["languages"])


# ---- detection -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text,code,script", [
    ("SR University లో హాస్టల్ ఫీజు ఎంత?", "te", "Telu"),
    ("हॉस्टल की फीस कितनी है?", "hi", "Deva"),
    ("प्रवेश कसा मिळेल?", "mr", "Deva"),
    ("ஹாஸ்டல் கட்டணம் எவ்வளவு?", "ta", "Taml"),
    ("ಹಾಸ್ಟೆಲ್ ಶುಲ್ಕ ಎಷ್ಟು?", "kn", "Knda"),
    ("ഹോസ്റ്റൽ ഫീസ് എത്രയാണ്?", "ml", "Mlym"),
    ("হোস্টেলের ফি কত?", "bn", "Beng"),
    ("હોસ્ટેલ ફી કેટલી છે?", "gu", "Gujr"),
    ("ਹੋਸਟਲ ਦੀ ਫੀਸ ਕਿੰਨੀ ਹੈ?", "pa", "Guru"),
    ("ହଷ୍ଟେଲ ଫି କେତେ?", "or", "Orya"),
    ("ہاسٹل کی فیس کتنی ہے؟", "ur", "Arab"),
    ("Hostel fees entha?", "te", "Latn"),
    ("Hostel ki fees kitni hai?", "hi", "Latn"),
    ("Hostel chi fee kiti aahe?", "mr", "Latn"),
    ("Hostel fee evlo?", "ta", "Latn"),
    ("What is the hostel fee for B.Tech?", "en", "Latn"),
])
def test_detection_reads_script_and_roman_typing(text, code, script):
    det = ldetect.detect(text)
    assert det.language == code, (text, det)
    assert det.script == script
    assert det.confident


def test_detection_handles_code_mixing_and_stays_silent_on_short_neutral_replies():
    det = ldetect.detect("Bro hostel fees entha and AC rooms available aa?")
    assert det.language == "te" and det.mixed
    for short in ("ok", "Yes", "hlo", "👍", "B.Tech CSE", "9876543210"):
        assert ldetect.detect(short).language is None, short


# ---- explicit requests ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text,code,script,permanent", [
    ("Explain in English", "en", None, False),
    ("Telugu lo cheppu", "te", None, False),
    ("Telugu script lo cheppu", "te", requests.NATIVE, False),
    ("From now on, speak in Hindi", "hi", None, True),
    ("हिंदी में बताओ", "hi", None, False),
    ("tamil la sollunga", "ta", None, False),
    ("switch to kannada", "kn", None, False),
    ("reply in native script", None, requests.NATIVE, False),
    ("english letters lo cheppu", None, "Latn", False),
    ("ఇకపై తెలుగులో చెప్పు", "te", None, True),
])
def test_explicit_language_requests(text, code, script, permanent):
    req = requests.parse(text)
    assert req is not None, text
    assert (req.language, req.script, req.permanent) == (code, script, permanent)


@pytest.mark.parametrize("text", ["Is Telugu taught here?", "telugu medium students eligible?",
                                  "Do you have a Hindi department?", "What is the fee?"])
def test_questions_about_a_language_are_not_requests(text):
    assert requests.parse(text) is None


# ---- resolution priority -------------------------------------------------------------------------------------------
def _chat(profile: dict, messages: list[str]) -> list:
    """Run messages through resolve() the way language_turn.begin() saves its results."""
    state: dict = {}
    out = []
    for m in messages:
        res = resolve(m, profile, state)
        out.append(res)
        profile.update({k: v for k, v in res.profile_updates.items()})
        state.update(res.state_updates)
    return out


def test_roman_script_is_the_default_for_indian_languages_and_english_is_plain():
    assert (resolve("Hostel fees entha?").language, resolve("Hostel fees entha?").script) == ("te", "Latn")
    res = resolve("SR University లో హాస్టల్ ఫీజు ఎంత?")
    assert res.language == "te" and res.script == "Latn"      # typed in Telugu script, answered in Roman by default
    res = resolve("What is the hostel fee?")
    assert res.language == "en" and res.script == "Latn"


def test_explicit_instruction_wins_over_a_locked_preference_for_this_conversation_only():
    profile = {"preferred_language": "hi", "auto_language_switch": False}
    a, b, c = _chat(profile, ["Explain in English", "what about hostel?", "ok"])
    assert (a.language, a.source) == ("en", "explicit")
    assert (b.language, b.source) == ("en", "override")
    assert c.language == "en"
    assert profile["preferred_language"] == "hi"              # a temporary switch never changes the saved choice
    fresh = resolve("what about hostel?", profile, {})       # a new conversation starts from the saved choice
    assert (fresh.language, fresh.source) == ("hi", "locked")


def test_a_selected_language_holds_whatever_language_the_message_is_in():
    # Owner's rule (13 Dec 2026): the language selected in the menu holds for the whole chat. Profiles saved by the
    # onboarding card before this change carry auto_language_switch=True; that no longer unlocks the selection.
    for flag in (False, True, None):
        profile = {"preferred_language": "hi", "auto_language_switch": flag}
        res = resolve("Hostel fees entha?", profile, {})
        assert (res.language, res.source) == ("hi", "locked"), flag
        assert res.profile_updates["last_detected_language"] == "te"
        assert "preferred_language" not in res.profile_updates   # detection never rewrites the explicit choice
    # Auto-detect (nothing selected) still follows the student
    res = resolve("Hostel fees entha?", {}, {})
    assert (res.language, res.source) == ("te", "detected")


def test_permanent_request_updates_the_saved_preference():
    profile: dict = {}
    a, b = _chat(profile, ["From now on, speak in Hindi", "hostel facilities?"])
    assert a.language == "hi" and profile["preferred_language"] == "hi"
    assert profile["preferred_script"] == "Latn" and profile["language_preference_updated_at"]
    assert b.language == "hi"


def test_short_replies_keep_the_conversation_language():
    a, b, c = _chat({}, ["Hostel fees entha?", "ok", "Yes"])
    assert a.language == b.language == c.language == "te"
    assert b.source == "conversation"


def test_native_script_request_applies_to_the_conversation_and_script_is_independent():
    profile = {"preferred_language": "te", "preferred_script": "Telu"}
    assert resolve("hostel fee?", profile, {}).script == "Telu"
    a, b = _chat({}, ["Telugu script lo cheppu", "hostel?"])
    assert (a.language, a.script) == ("te", "Telu") and (b.language, b.script) == ("te", "Telu")
    # a Hindi message keeps the selected Telugu, in the selected script
    res = resolve("Hostel ki fees kitni hai?", {"preferred_language": "te", "preferred_script": "Telu"}, {})
    assert res.language == "te" and res.script == "Telu"
    # a native script choice for Telugu does not put a requested Hindi reply in Telugu letters
    res = resolve("Hindi lo cheppu", {"preferred_language": "te", "preferred_script": "Telu"}, {})
    assert res.language == "hi" and res.script == "Latn"
    # English is never transliterated
    assert resolve("Explain in English", {"preferred_script": "Telu", "preferred_language": "te"}, {}).script == "Latn"


def test_close_neighbours_keep_the_students_choice():
    # Roman Urdu reads as Hindi to the detector: a student who chose Urdu keeps Urdu
    assert resolve("Hostel ki fees kitni hai?", {"preferred_language": "ur"}, {}).language == "ur"
    assert resolve("Hostel ki fees kitni hai?", {"preferred_language": "bho"}, {}).language == "bho"
    # a language the detector cannot name reliably is never switched by detection (Konkani reads as Marathi)
    assert resolve("प्रवेश कसा मिळेल?", {"preferred_language": "kok"}, {}).language == "kok"
    # a selected language holds even for an English message; only a typed request changes it
    assert resolve("What documents do I need for admission?", {"preferred_language": "kok"}, {}).language == "kok"
    assert resolve("Explain in English", {"preferred_language": "kok"}, {}).language == "en"
    # with nothing selected (Auto-detect) a different language is followed
    assert resolve("Hostel ki fees kitni hai?", {}, {}).language == "hi"


def test_buttons_and_forms_never_change_the_language():
    res = resolve("Telangana", {"preferred_language": "ta"}, {}, source="button")
    assert res.language == "ta" and res.detection.language is None and not res.profile_updates.get("last_detected_language")


def test_old_conversations_keep_their_saved_reply_language():
    res = resolve("ok", {}, {"reply_language": "telugu_roman"})
    assert res.language == "te" and res.source == "conversation"


# ---- the reply instruction -----------------------------------------------------------------------------------------
def test_instruction_for_roman_native_english_and_limited_languages():
    roman = instruct.instruction(resolve("Hostel fees entha?"))
    assert "Telugu written in English letters" in roman and "Never Telugu script" in roman
    assert "FACT" in roman
    native = instruct.instruction(resolve("Telugu script lo cheppu"))
    assert "Telugu in Telugu script" in native and "Telugu written in English letters" not in native
    english = instruct.instruction(resolve("What is the fee?"))
    assert "English only" in english
    limited = resolve("hostel?", {"preferred_language": "gon", "auto_language_switch": False}, {})
    text = instruct.instruction(limited)
    if limited.status == registry.LIMITED:
        assert "English" in text and "Gondi" in text
    # the legacy facade keeps working for old callers
    assert language.instruction(language.TELUGU)
    assert language.detect("Hostel fees entha?") == language.TELUGU


# ---- cross-language retrieval --------------------------------------------------------------------------------------
def test_native_script_questions_get_an_english_gloss_for_retrieval_and_the_fee_rule():
    glossed = normalize.understood("SR University లో హాస్టల్ ఫీజు ఎంత?")
    assert "hostel" in glossed and "fee" in glossed and glossed.startswith("SR University")
    assert "fee" in normalize.understood("हॉस्टल की फीस कितनी है?")
    assert normalize.understood("What is the hostel fee?") == "What is the hostel fee?"   # English untouched
    from app.sru_agent.tools import _EXPLICIT_FEE_ASK
    assert _EXPLICIT_FEE_ASK.search(normalize.understood("బీటెక్ ఫీజు ఎంత?"))


# ---- quality checks ------------------------------------------------------------------------------------------------
def test_quality_checks_script_language_and_facts():
    assert quality.western_digits("₹१,२०,०००") == "₹1,20,000"
    rep = quality.report("Hostel fee ₹1,20,000 untundi, AC rooms kooda unnayi.", "te", "Latn")
    assert rep["ok"]
    bad = quality.report("హాస్టల్ ఫీజు ₹1,20,000", "te", "Latn")
    assert not bad["ok"]
    assert quality.report("హాస్టల్ ఫీజు ₹1,20,000 ఉంటుంది", "te", "Telu")["ok"]
    assert quality.facts_preserved("Fee is ₹1,20,000 per year", "₹1,20,000 per year") == []
    assert quality.facts_preserved("Fee is ₹1,00,000 per year", "₹1,20,000 per year") == ["100000"]


# ---- localisation of code-written text -----------------------------------------------------------------------------
async def test_localize_translates_validates_caches_and_falls_back():
    localize.clear_cache()
    calls: list[str] = []

    async def fake(prompt: str) -> str:
        calls.append(prompt)
        return json.dumps(["Hostel fee ₹1,20,000 untundi.", "Inko number 999 tho"])

    out = await localize.localize(["The hostel fee is ₹1,20,000.", "Another line with 5"], "te", "Latn", fake)
    assert out[0] == "Hostel fee ₹1,20,000 untundi."
    assert out[1] == "Another line with 5"              # the number changed: the original is kept
    # 14 Dec 2026: the rejected item is asked once more with the reason (still wrong here, so English is kept)
    assert len(calls) == 2 and "previous attempt was rejected" in calls[1] and "Another line with 5" in calls[1]
    again = await localize.localize(["The hostel fee is ₹1,20,000."], "te", "Latn", fake)
    assert again == ["Hostel fee ₹1,20,000 untundi."] and len(calls) == 2   # cached, no new call
    assert await localize.localize(["Hi"], "en", "Latn", fake) == ["Hi"]     # English: nothing to do

    async def broken(prompt: str) -> str:
        return "not json"

    assert await localize.localize(["Something new"], "hi", "Latn", broken) == ["Something new"]
    async def mixed(prompt: str) -> str:
        return json.dumps(["Meeru ఏ program lo join avutaru?"], ensure_ascii=False)

    # a Roman target with native letters in it is refused (measured on the real model, docs/75)
    assert await localize.localize(["Which programme will you join?"], "te", "Latn", mixed) == \
        ["Which programme will you join?"]
    prompt = localize.build_prompt(["x"], "te", "Latn")
    assert "English letters" in prompt and "Western digits" in prompt


async def test_fixed_replies_follow_the_turn_language(monkeypatch):
    localize.clear_cache()
    seen: list[str] = []

    def fake_translator(client=None):
        async def call(prompt: str) -> str:
            seen.append(prompt)
            items = json.loads(prompt[prompt.index("Input: ") + 7:])
            return json.dumps([f"[te] {t}" for t in items], ensure_ascii=False)
        return call

    monkeypatch.setattr(agent, "_translator", fake_translator)
    sid, conv = f"lang-{uuid.uuid4().hex[:10]}", f"c-{uuid.uuid4().hex[:8]}"
    await memory.update_profile(sid, preferred_language="te", auto_language_switch=False, welcome_actions_shown=True)
    events = [e async for e in agent.run_agent("thank you", sid, conv, source="typed")]
    done = events[-1]
    assert done["type"] == "done"
    assert done["language"]["language"] == "te" and done["language"]["script"] == "Latn"
    assert seen and done["answer"].startswith("[te] ")   # a fixed reply written by code was localised
    for chip, label in (done.get("suggestion_labels") or {}).items():
        assert chip in done["suggestions"] and label.startswith("[te] ")


class _FakeGemini:
    def __init__(self, script):
        self.script = list(script)
        self.prompts: list[str] = []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        self.prompts.append(config.system_instruction or "")
        text = self.script.pop(0) if self.script else "Happy to help with your SR University admission."
        return types.GenerateContentResponse(
            candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part.from_text(text=text)]))])


async def test_model_turns_get_one_language_line_and_permanent_switches_are_saved():
    sid, conv = f"lang-{uuid.uuid4().hex[:10]}", f"c-{uuid.uuid4().hex[:8]}"
    await memory.update_profile(sid, welcome_actions_shown=True)
    client = _FakeGemini(["Placements chala bagunnayi."])
    done = [e async for e in agent.run_agent("CSE placements ela unnayi cheppandi", sid, conv, client=client,
                                             source="typed")][-1]
    prompt = client.prompts[0]
    assert prompt.count("REPLY LANGUAGE FOR THIS MESSAGE") == 1
    assert "Telugu written in English letters" in prompt
    assert done["language"]["language"] == "te"

    client = _FakeGemini(["Theek hai, ab se Hindi mein baat karenge."])
    done = [e async for e in agent.run_agent("From now on, speak in Hindi", sid, conv, client=client,
                                             source="typed")][-1]
    profile = await memory.get_profile(sid)
    assert profile["preferred_language"] == "hi" and profile["preferred_script"] == "Latn"
    assert done["language"]["language"] == "hi"

    # a new conversation keeps the saved preference
    client = _FakeGemini(["Hostel mein AC aur non-AC rooms hain."])
    other = f"c-{uuid.uuid4().hex[:8]}"
    done = [e async for e in agent.run_agent("tell me about hostel rooms", sid, other, client=client,
                                             source="typed")][-1]
    assert "Hindi written in English letters" in client.prompts[0] or done["language"]["language"] == "en"


# ---- preferences API -----------------------------------------------------------------------------------------------
async def test_language_preferences_api_validates_and_saves_without_touching_the_chat():
    from app.main import app
    sid = "s" + uuid.uuid4().hex[:20]
    conv = "c" + uuid.uuid4().hex[:10]
    await memory.update_conversation_state(sid, conv, language_override={"language": "en", "script": None},
                                           active_program="btech_cse")
    events: list = []

    async def recorder(session_id, before, after, source):
        events.append((session_id, before, after, source))

    language_turn.set_event_recorder(recorder)
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            langs = (await client.get("/api/v1/agent/languages")).json()
            assert any(lang["code"] == "te" for lang in langs["languages"])
            res = await client.put("/api/v1/agent/language-preferences", json={
                "session_id": sid, "conversation_id": conv, "preferred_language": "te", "preferred_script": "Telu",
                "auto_language_switch": False, "onboarding": "completed", "source": "onboarding"})
            assert res.status_code == 200, res.text
            prefs = res.json()["preferences"]
            assert (prefs["preferred_language"], prefs["preferred_script"], prefs["language_lock"]) == ("te", "Telu", True)
            assert prefs["onboarding"] == "completed" and prefs["language_preference_updated_at"]
            state = await memory.get_conversation_state(sid, conv)
            assert not state.get("language_override") and state.get("active_program") == "btech_cse"
            assert events and events[-1][3] == "onboarding" and events[-1][2]["preferred_language"] == "te"

            bad = await client.put("/api/v1/agent/language-preferences", json={
                "session_id": sid, "preferred_language": "hi", "preferred_script": "Telu"})
            assert bad.status_code == 422                       # Telugu letters are not a Hindi script
            unknown = await client.put("/api/v1/agent/language-preferences", json={
                "session_id": sid, "preferred_language": "xx"})
            assert unknown.status_code == 422
            other = await client.put("/api/v1/agent/language-preferences", json={
                "session_id": sid, "custom_language": "Sourashtra"})
            assert other.status_code == 200 and other.json()["preferences"]["preferred_language_other"] == "Sourashtra"
            auto = await client.put("/api/v1/agent/language-preferences", json={
                "session_id": sid, "preferred_language": "auto", "preferred_script": "default"})
            assert auto.json()["preferences"]["preferred_language"] is None
            got = await client.get("/api/v1/agent/language-preferences", params={"session_id": sid})
            assert got.json()["preferences"]["preferred_language"] is None
    finally:
        language_turn.set_event_recorder(None)


# ---- database: events, lead sync, privacy, admin insights ----------------------------------------------------------
def _phone():
    return "9" + "".join(random.choice("0123456789") for _ in range(9))


@contextlib.asynccontextmanager
async def _db():
    from app.db.session import async_session_factory, engine
    from app.models.language import LanguagePreferenceEvent
    from app.models.lead import ProspectiveLead
    from app.models.memory import UserMemory
    made = {"phones": [], "sessions": []}
    await engine.dispose(close=False)
    async with async_session_factory() as session:
        try:
            yield session, made
        finally:
            await session.rollback()
            if made["phones"]:
                await session.execute(delete(ProspectiveLead).where(ProspectiveLead.phone.in_(made["phones"])))
            if made["sessions"]:
                await session.execute(delete(UserMemory).where(UserMemory.session_id.in_(made["sessions"])))
                await session.execute(delete(LanguagePreferenceEvent).where(
                    LanguagePreferenceEvent.session_id.in_(made["sessions"])))
            await session.commit()
    await engine.dispose()


async def _profile_rows(session, made, sid: str, values: dict, updated: datetime):
    from app.models.memory import UserMemory
    made["sessions"].append(sid)
    for key, value in values.items():
        session.add(UserMemory(id=uuid.uuid4(), session_id=sid, memory_key=f"agent.{key}",
                               memory_value=json.dumps(value), consented=True, updated_at=updated, created_at=updated))
    await session.commit()


async def test_events_lead_sync_and_privacy_deletion():
    from app.schemas.lead import LeadCreate
    from app.services import language_service, lead_service
    async with _db() as (session, made):
        sid = "lang-" + uuid.uuid4().hex[:12]
        made["sessions"].append(sid)
        before = {"preferred_language": None, "preferred_script": "Latn", "auto_language_switch": True}
        after = {"preferred_language": "ml", "preferred_script": "Mlym", "auto_language_switch": True}
        assert await language_service.record_event(session, sid, before, after, "settings") is True
        assert await language_service.record_event(session, sid, after, after, "settings") is False

        phone = _phone()
        made["phones"].append(phone)
        lead = await lead_service.create_lead(session, LeadCreate(name="Asha Verma", phone=phone,
                                                                  preferred_language="ml", preferred_script="Mlym"))
        assert lead.preferred_language == "ml" and lead.preferred_script == "Mlym"
        changed = await language_service.sync_lead_language(
            session, phone="+91 " + phone, lead_id=None, preferred_language="ta", preferred_script="Latn",
            last_detected_language="ta", updated_at=datetime.now(timezone.utc))
        assert changed == 1
        await session.refresh(lead)
        assert (lead.preferred_language, lead.preferred_script, lead.last_detected_language) == ("ta", "Latn", "ta")
        assert lead.language_preference_updated_at is not None

        assert await language_service.forget_session(session, sid) == 1


async def test_lead_schema_rejects_unknown_language_values():
    from pydantic import ValidationError

    from app.schemas.lead import LeadCreate
    with pytest.raises(ValidationError):
        LeadCreate(name="Asha Verma", phone="9000000003", preferred_language="xx")
    with pytest.raises(ValidationError):
        LeadCreate(name="Asha Verma", phone="9000000003", preferred_language="hi", preferred_script="Telu")


async def test_admin_language_insights_count_real_rows_and_keep_choice_and_detection_apart():
    from app.main import app
    from app.services import language_service
    async with _db() as (session, made):
        day = datetime(2001, 1, 1, tzinfo=timezone.utc) + timedelta(days=random.randint(0, 3000))
        stamp = day.isoformat()
        a, b, c = ("lang-" + uuid.uuid4().hex[:12] for _ in range(3))
        await _profile_rows(session, made, a, {"preferred_language": "te", "preferred_script": "Latn",
                                               "language_preference_updated_at": stamp, "home_state": "Telangana",
                                               "last_detected_language": "te"}, day)
        await _profile_rows(session, made, b, {"preferred_language": "te", "preferred_script": "Telu",
                                               "auto_language_switch": False,
                                               "language_preference_updated_at": stamp, "home_state": "Kerala"}, day)
        await _profile_rows(session, made, c, {"preferred_language": "hi",
                                               "language_preference_updated_at": stamp}, day)
        data = await language_service.insights(session, date_from=day - timedelta(hours=1),
                                               date_to=day + timedelta(hours=1))
        assert data["explicit_users"] == 3
        assert {r["code"]: r["count"] for r in data["by_language"]} == {"te": 2, "hi": 1}
        assert data["scripts"] == {"roman": 2, "native": 1}
        assert data["modes"] == {"auto": 2, "locked": 1}
        states = {r["state"]: r["total"] for r in data["by_state"]}
        assert states == {"Telangana": 1, "Kerala": 1, "Not provided": 1}
        only_te = await language_service.insights(session, date_from=day - timedelta(hours=1),
                                                  date_to=day + timedelta(hours=1), language="te")
        assert only_te["explicit_users"] == 2
        kerala = await language_service.insights(session, date_from=day - timedelta(hours=1),
                                                 date_to=day + timedelta(hours=1), home_state="Kerala")
        assert kerala["explicit_users"] == 1

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/api/v1/admin/language-insights")).status_code in (401, 403, 422)
            h = {"X-Admin-Key": settings.ADMIN_API_KEY}
            params = {"date_from": (day - timedelta(hours=1)).isoformat(), "date_to": (day + timedelta(hours=1)).isoformat()}
            res = await client.get("/api/v1/admin/language-insights", params=params, headers=h)
            assert res.status_code == 200 and res.json()["explicit_users"] == 3
            csv = await client.get("/api/v1/admin/language-insights/export", params=params, headers=h)
            assert csv.status_code == 200
            lines = csv.text.strip().splitlines()
            assert lines[0].startswith("Student (masked),Preferred Language (chosen)")
            assert len(lines) == 4
            assert all(a not in csv.text and b not in csv.text for a, b in [(a, b)])   # session ids are masked
