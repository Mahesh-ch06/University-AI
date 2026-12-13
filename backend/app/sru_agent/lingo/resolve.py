"""Which language and script to answer THIS message in.

Language, in order (spec section 6):
  1. an explicit instruction in the current message ("Explain in English", "Telugu lo cheppu");
     1b. an explicit instruction given earlier in this conversation (kept until another one, or a new chat);
  2. the language the student selected in the language menu (onboarding card or settings): it holds for the whole
     chat, whatever language a later message is typed in (owner's rule, 13 Dec 2026; docs/75 section 2);
  3. the current message's language, when detected with confidence (only when the menu is on Auto-detect);
  4. the conversation's active language;
  5. the saved preferred language;
  6. English.
Script, independently: an explicit instruction (now or earlier in this conversation), the saved script for the
saved language, else Roman for every Indian language (the default) and Roman for English.

A button / chip / card the bot itself offered (source="button") carries the bot's words, not the student's
language: it never changes the active language.

Profile keys (the student's lasting preferences, app/services/agent_profile_store.py):
  preferred_language, preferred_script, auto_language_switch, language_preference_updated_at,
  last_detected_language, language_onboarding.
Conversation state keys (this conversation only; a fresh chat starts without them):
  active_conversation_language, active_response_script, language_detection_confidence, language_override.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import registry
from .detect import Detection, detect
from .registry import ENGLISH, ROMAN
from .requests import NATIVE, LanguageRequest, parse

PROFILE_KEYS = ("preferred_language", "preferred_script", "auto_language_switch", "language_preference_updated_at",
                "last_detected_language", "language_onboarding")
STATE_KEYS = ("active_conversation_language", "active_response_script", "language_detection_confidence",
              "language_override")


@dataclass
class Preferences:
    language: str | None = None          # None = auto-detect
    script: str | None = None            # None = default (Roman)
    auto_switch: bool = True             # stored "Adapt automatically" flag; a selected language holds regardless

    @classmethod
    def from_profile(cls, profile: dict | None) -> "Preferences":
        p = profile or {}
        lang = registry.get(p.get("preferred_language"))
        script = p.get("preferred_script")
        auto = p.get("auto_language_switch")
        return cls(language=lang.code if lang else None,
                   script=script if registry.is_known_script(script) else None,
                   auto_switch=auto is not False)

    @property
    def locked(self) -> bool:
        """A language selected in the menu holds for the whole chat: detection never moves it, only a request typed
        in the chat ("English lo cheppu") does. Profiles saved before 13 Dec 2026 carry auto_language_switch=True
        from the onboarding card, which never asked about adapting; the flag no longer unlocks a selection."""
        return bool(self.language)


@dataclass
class Resolution:
    language: str
    script: str
    source: str                         # explicit / override / locked / detected / conversation / preferred / default
    detection: Detection
    request: LanguageRequest | None = None
    mixed: bool = False                 # mirror a natural code-mixed style
    uncertain: bool = False             # the message may be in a language the detector could not pin down
    profile_updates: dict = field(default_factory=dict)
    state_updates: dict = field(default_factory=dict)

    @property
    def status(self) -> str:
        return registry.script_status(self.language, self.script)

    @property
    def is_english(self) -> bool:
        return self.language == ENGLISH

    def as_dict(self) -> dict:
        return {"language": self.language, "script": self.script, "source": self.source,
                "detected": self.detection.language, "confidence": self.detection.confidence,
                "mixed": self.mixed, "status": self.status}


def _script_for(language: str, wanted: str | None) -> str:
    lang = registry.get(language)
    if lang is None or lang.is_english:
        return ROMAN
    if wanted == NATIVE:
        return lang.native_script
    if wanted and lang.script_ok(wanted):
        return wanted
    return ROMAN


def _switch_is_real(det: Detection, current: str | None) -> bool:
    """Whether a confident detection should move the reply away from the conversation's / student's language.
    English words are the base of every code-mixed chat: a few of them ("hostel facilities?", "ok thanks") do not
    move a Telugu or Hindi conversation to English; a real English sentence (3+ English words) does. A detection of
    a close neighbour of the current language (Hindi for a student who chose Urdu or Bhojpuri) never does."""
    if not current or det.language == current:
        return True
    if current in _NEAR.get(det.language or "", ()):
        return False            # Roman Urdu reads as Hindi, Bhojpuri as Hindi, Assamese as Bengali: keep the choice
    if current not in DETECTABLE and det.language != ENGLISH:
        return False            # Konkani often reads as Marathi or Hindi: only the student switches it, explicitly
    if det.language != ENGLISH or current == ENGLISH:
        return True
    return det.scores.get("en", 0) >= 3


# Languages the detector names reliably (native-script accuracy >= 85% in evals/language, offline). A student whose
# language is not one of these is never moved to another Indian language by detection, only by asking.
DETECTABLE = frozenset({"en", "te", "hi", "mr", "ta", "kn", "ml", "bn", "gu", "pa", "ur", "or"})
# Languages the detector cannot reliably tell apart from a bigger neighbour (shared words and script)
_HINDI_BELT = ("ur", "bho", "mai", "awa", "mag", "hne", "raj", "bgc", "doi", "gbm", "kfy", "sa")
_NEAR = {"hi": _HINDI_BELT, "ur": ("hi",), "bn": ("as",), "as": ("bn",), "kn": ("tcy", "kfa"), "mr": ("kok",),
         "te": ("lmn", "gon"), "ne": ("hi", "mai")}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve(message: str, profile: dict | None = None, conv_state: dict | None = None,
            source: str | None = "typed") -> Resolution:
    prefs = Preferences.from_profile(profile)
    st = dict(conv_state or {})
    typed = (source or "typed") == "typed"
    det = detect(message) if typed else Detection(None, None, 0.0)
    req = parse(message) if typed else None
    override = st.get("language_override") or {}
    active = registry.get(st.get("active_conversation_language"))
    active_code = active.code if active else None
    legacy = st.get("reply_language")           # chats saved before this feature
    if not active_code and legacy:
        active_code = {"english": "en", "telugu_roman": "te", "hinglish": "hi", "hindi": "hi",
                       "tamil": "ta"}.get(legacy)

    profile_updates: dict = {}
    state_updates: dict = {}

    # ---- language
    if req and req.language:
        language, src = req.language, "explicit"
    elif override.get("language") and registry.get(override["language"]):
        language, src = override["language"], "override"
    elif prefs.locked:
        language, src = prefs.language, "locked"
    elif det.confident and det.language and _switch_is_real(det, active_code):   # Auto-detect only
        language, src = det.language, "detected"
    elif active_code:
        language, src = active_code, "conversation"
    elif prefs.language:
        language, src = prefs.language, "preferred"
    elif det.language and det.confidence >= 0.45:
        language, src = det.language, "detected"     # first message, nothing saved: best reading
    else:
        language, src = ENGLISH, "default"

    # ---- script
    if req and req.script:
        wanted = req.script
    elif req and req.language and req.language != (override.get("language") or prefs.language):
        wanted = prefs.script if req.language == prefs.language else None
    elif override.get("script") and (override.get("language") in (None, language)):
        wanted = override["script"]
    elif prefs.script and (prefs.language in (None, language)):
        wanted = prefs.script
    else:
        wanted = None
    script = _script_for(language, wanted)

    # ---- what changes because of this message
    if req:
        if req.permanent:
            if req.language:
                profile_updates["preferred_language"] = req.language
            if req.script or req.language:
                profile_updates["preferred_script"] = script if language != ENGLISH else ROMAN
            profile_updates["language_preference_updated_at"] = _now()
            state_updates["language_override"] = None
        else:
            state_updates["language_override"] = {"language": req.language or override.get("language") or
                                                  (language if src in ("explicit", "override") else None),
                                                  "script": req.script or override.get("script")}
            if state_updates["language_override"]["language"] is None and req.script:
                state_updates["language_override"]["language"] = language
    if det.language and det.confident:
        profile_updates["last_detected_language"] = det.language
        state_updates["language_detection_confidence"] = det.confidence
    state_updates["active_conversation_language"] = language
    state_updates["active_response_script"] = script

    uncertain = bool(typed and det.language is None and det.scores.get("unknown_roman"))
    mixed = bool(det.mixed and det.language == language and language != ENGLISH)
    return Resolution(language=language, script=script, source=src, detection=det, request=req, mixed=mixed,
                      uncertain=uncertain, profile_updates=profile_updates, state_updates=state_updates)


def preferences_public(profile: dict | None) -> dict:
    """The student's language settings as the app shows them."""
    p = profile or {}
    prefs = Preferences.from_profile(p)
    return {
        "preferred_language": prefs.language,
        "preferred_script": prefs.script or ROMAN,
        "auto_language_switch": prefs.auto_switch,
        "language_lock": prefs.locked,
        "language_preference_updated_at": p.get("language_preference_updated_at"),
        "last_detected_language": p.get("last_detected_language"),
        "onboarding": p.get("language_onboarding"),
    }
