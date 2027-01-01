"""All settings in one place. Values come from environment variables or app settings."""
import os

try:
    from app.config import GEMINI_MODEL_ALIASES as MODEL_ALIASES
except ImportError:
    MODEL_ALIASES = {
        "gemini-2.0-flash": "gemini-3.5-flash-lite",
        "gemini-2.0-flash-lite": "gemini-3.5-flash-lite",
        "gemini-2.5-flash": "gemini-3.5-flash-lite",
        "gemini-2.5-flash-lite": "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite": "gemini-3.5-flash-lite",
        "gemini-1.5-flash": "gemini-3.5-flash-lite",
        "gemini-1.5-flash-8b": "gemini-3.5-flash-lite",
        "gemini-1.5-pro": "gemini-3.5-flash-lite",
    }

try:
    from app.config import settings
    _default_key = settings.GEMINI_API_KEY
    _default_redis = settings.REDIS_URL or ""
    from app.config import DEFAULT_LLM_MODEL, DEFAULT_AGENT_MODEL
    _default_model = settings.AGENT_MODEL or (
        settings.LLM_MODEL if settings.LLM_MODEL != DEFAULT_LLM_MODEL else DEFAULT_AGENT_MODEL)
    _lite_model = settings.AGENT_LITE_MODEL
    FEE_CONTACT_POLICY = settings.FEE_CONTACT_POLICY.strip().lower()
except ImportError:
    _default_key = ""
    _default_redis = ""
    _default_model = "gemini-3.6-flash"
    _lite_model = "gemini-3.5-flash-lite"
    FEE_CONTACT_POLICY = "strict"

def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")

GEMINI_API_KEY = _default_key

# Map any legacy or deprecated model name to active production Gemini models
_raw_model = os.getenv("AGENT_MODEL") or _default_model
AGENT_MODEL = MODEL_ALIASES.get(_raw_model, _raw_model) or "gemini-3.5-flash-lite"
_raw_lite_model = os.getenv("AGENT_LITE_MODEL") or _lite_model
AGENT_LITE_MODEL = MODEL_ALIASES.get(_raw_lite_model, _raw_lite_model) or "gemini-3.5-flash-lite"
AGENT_MODEL_TIERING = os.getenv("AGENT_MODEL_TIERING", "true").strip().lower() in ("1", "true", "yes", "on")
AGENT_MAX_TOOL_ROUNDS = int(os.getenv("AGENT_MAX_TOOL_ROUNDS", "4"))
AGENT_MAX_MESSAGE_CHARS = int(os.getenv("AGENT_MAX_MESSAGE_CHARS", "1000"))
AGENT_RATE_LIMIT_PER_MIN = int(os.getenv("AGENT_RATE_LIMIT_PER_MIN", "20"))
# Conversation memory: a student who comes back after this many minutes without a message is asked whether
# to continue the previous conversation or start a new one. Sooner than that (a refresh, a short break) the
# conversation simply continues. The browser reads this value from /recovery-context (one source of truth).
RECOVERY_RESUME_AFTER_MINUTES = int(os.getenv("RECOVERY_RESUME_AFTER_MINUTES", "30"))
# Load handling: how many model calls may run at the same moment (the rest wait their turn),
# how long to wait before retrying a busy / rate-limited call, and how long one call may take.
AGENT_MAX_CONCURRENCY = int(os.getenv("AGENT_MAX_CONCURRENCY", "6"))
AGENT_RETRY_DELAYS = tuple(float(x) for x in os.getenv("AGENT_RETRY_DELAYS", "0.5,1.5").split(",") if x.strip())
AGENT_CALL_TIMEOUT = float(os.getenv("AGENT_CALL_TIMEOUT", "10"))
AGENT_TOTAL_TIMEOUT = float(os.getenv("AGENT_TOTAL_TIMEOUT", "22"))
# The longest reply Gemini may write, in tokens (docs/131). Reasoning counts too, and Telugu or Hindi letters need more of
# them than English. 900 until January 2027. An answer that still reaches the limit is finished with one more call.
AGENT_MAX_OUTPUT_TOKENS = max(300, int(os.getenv("AGENT_MAX_OUTPUT_TOKENS", "1600")))
# How long a turn waits for the search by meaning. After that the keyword results answer the question (docs/131).
AGENT_SEARCH_TIMEOUT = max(0.5, float(os.getenv("AGENT_SEARCH_TIMEOUT", "4")))
# While a turn is still working, /agent/stream sends an SSE comment (": keep-alive") after this many seconds
# without an event, so the widget can tell a slow answer from a dead connection (Dec 2026). 0 turns it off.
AGENT_SSE_KEEPALIVE_SECONDS = float(os.getenv("AGENT_SSE_KEEPALIVE_SECONDS", "10"))
# Thinking makes Gemini 3 models slower. MINIMAL (or LOW where a model has no MINIMAL) is right for
# an admissions assistant whose facts come from tools; DEFAULT leaves the model's own setting.
AGENT_THINKING_LEVEL = os.getenv("AGENT_THINKING_LEVEL", "MINIMAL")
# Send the answer to the browser while Gemini is still writing it (first words ~1-2 s sooner).
AGENT_STREAM = os.getenv("AGENT_STREAM", "true").strip().lower() in ("1", "true", "yes", "on")
AGENT_EXPLICIT_CACHE = os.getenv("AGENT_EXPLICIT_CACHE", "true").strip().lower() in ("1", "true", "yes", "on")
# After a rate limit Gemini rests this long when it doesn't say how long to wait.
AGENT_KEY_COOLDOWN_SECONDS = float(os.getenv("AGENT_KEY_COOLDOWN_SECONDS", "45"))
# Gemini counts its limits for each model, so only the model that met one rests and the next model answers (docs/131).
# "false" brings back the old rule: one rate limit rests Gemini for every student.
AGENT_PAUSE_PER_MODEL = _flag("AGENT_PAUSE_PER_MODEL", "true")
# When every model rests, a new question waits for the first one if that takes no longer than this.
AGENT_RATE_WAIT_SECONDS = float(os.getenv("AGENT_RATE_WAIT_SECONDS", "6"))
# A key that hit its PER-DAY limit is rested this long before it is tried again:
AGENT_DAILY_LIMIT_COOLDOWN = float(os.getenv("AGENT_DAILY_LIMIT_COOLDOWN", "3600"))
# The same first question from different students (for example a suggestion button) is answered
# from a saved copy for this many seconds instead of calling the model again. 0 switches it off.
# No longer used: the agent does not cache answers (v4.10.0). Kept so older settings and tests still load.
AGENT_ANSWER_CACHE_SECONDS = int(os.getenv("AGENT_ANSWER_CACHE_SECONDS", "3600"))

REDIS_URL = os.getenv("REDIS_URL") or _default_redis

# Speed (see memory.py): keep each student's profile / chat context in this server's memory and
# write Redis and the database in the background. Right for ONE server process; set
# AGENT_LOCAL_CACHE=false BEFORE running several (uvicorn --workers N or several instances; docs/91).
AGENT_LOCAL_CACHE = _flag("AGENT_LOCAL_CACHE", "true")
AGENT_BACKGROUND_WRITES = _flag("AGENT_BACKGROUND_WRITES", "true")
# Understanding pass (docs/90): before the answer is written, one small model call reads the turn the way a careful
# counsellor listens (what is asked now, in what order, what to leave out, the reply's shape). It runs beside the
# handbook search, so it adds little or no wait; on any failure or timeout the turn runs without it.
AGENT_UNDERSTANDING = _flag("AGENT_UNDERSTANDING", "true")
# Ranks, packages, counts and dates in an answer must be in this turn's sources or the approved material (docs/127).
AGENT_CHECK_FIGURES = _flag("AGENT_CHECK_FIGURES", "true")
# What the model reads for a question (docs/128): characters of one passage (at most 1,800, the longest the handbook is cut
# into) and passages for a single question. 550 and 3 were the values until January 2027.
AGENT_PASSAGE_CHARS = min(1800, max(300, int(os.getenv("AGENT_PASSAGE_CHARS", "1800"))))
AGENT_PASSAGES = min(8, max(1, int(os.getenv("AGENT_PASSAGES", "6"))))
_raw_understand_model = os.getenv("AGENT_UNDERSTAND_MODEL") or AGENT_LITE_MODEL
AGENT_UNDERSTAND_MODEL = MODEL_ALIASES.get(_raw_understand_model, _raw_understand_model) or AGENT_LITE_MODEL
AGENT_UNDERSTAND_TIMEOUT = float(os.getenv("AGENT_UNDERSTAND_TIMEOUT", "4"))

# Where leads are saved. Default = the backend's own existing endpoint.
LEADS_API_URL = os.getenv("LEADS_API_URL", "http://127.0.0.1:8000/api/v1/leads")

def _wa_digits(raw: str | None) -> str:
    """Normalize a WhatsApp phone/env value to digits only so wa.me links never break on spaces or '+'."""
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return ("91" + digits) if len(digits) == 10 else digits


ADMISSION_YEAR = os.getenv("ADMISSION_YEAR", "2027-28")
APPLY_URL = os.getenv("APPLY_URL", "https://admission.sru.edu.in/")
ADMISSIONS_PHONE = os.getenv("ADMISSIONS_PHONE", "833 100 3030")
ADMISSIONS_EMAIL = os.getenv("ADMISSIONS_EMAIL", "info@sru.edu.in")
# Digits only, with country code, e.g. 9198XXXXXXXX.
ADMISSIONS_WHATSAPP = _wa_digits(os.getenv("ADMISSIONS_WHATSAPP", "918331003030"))
# Campus visits are arranged by the admissions team (sru.edu.in/visit-us, checked 17 Nov 2026).
# SRU Buddy never books or confirms a visit; it shares these contacts or passes on a callback request.
CAMPUS_VISIT_PHONE = os.getenv("CAMPUS_VISIT_PHONE", "833 100 4040")
CAMPUS_VISIT_WHATSAPP = _wa_digits(os.getenv("CAMPUS_VISIT_WHATSAPP", "918331004040"))
CAMPUS_VISIT_URL = os.getenv("CAMPUS_VISIT_URL", "https://sru.edu.in/visit-us")
CAMPUS_ADDRESS = os.getenv("CAMPUS_ADDRESS", "SR University, Ananthasagar, Hasanparthy, Warangal Urban 506371, Telangana")
FEE_PORTAL_URL = os.getenv("FEE_PORTAL_URL", "https://sru.edu.in/fee-scholarship/")
# Student wellbeing (handbook 01 §8 and §13; Tele-MANAS is the Government of India's 24x7 mental-health helpline).
# Used by the crisis reply (conduct.py) and the ragging report reply (quick_facts.py); never through the model.
COUNSELLING_EMAIL = os.getenv("COUNSELLING_EMAIL", "stu.counseling@sru.edu.in")
COUNSELLING_PHONE_BOYS = os.getenv("COUNSELLING_PHONE_BOYS", "7893525257")
COUNSELLING_PHONE_GIRLS = os.getenv("COUNSELLING_PHONE_GIRLS", "7207672300")
NATIONAL_MENTAL_HEALTH_HELPLINE = os.getenv("NATIONAL_MENTAL_HEALTH_HELPLINE", "14416")
EMERGENCY_NUMBER = os.getenv("EMERGENCY_NUMBER", "112")
ANTI_RAGGING_HELPLINE = os.getenv("ANTI_RAGGING_HELPLINE", "1800-180-5522")   # UGC national helpline
FACULTY_URL = os.getenv("FACULTY_URL", "https://sru.edu.in/faculty/")
YOUTUBE_CHANNEL_URL = os.getenv("YOUTUBE_CHANNEL_URL", "https://www.youtube.com/@SRUniversity/videos")

