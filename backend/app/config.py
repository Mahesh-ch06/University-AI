"""Application configuration loaded from environment variables."""

import re
from pathlib import Path
try:
    from pydantic_settings import BaseSettings
except ImportError:
    from pydantic import BaseModel as BaseSettings


DEFAULT_LLM_MODEL = "gemini-3.5-flash-lite"
GEMINI_MODEL_ALIASES = {
    "gemini-2.0-flash": DEFAULT_LLM_MODEL,
    "gemini-2.0-flash-lite": DEFAULT_LLM_MODEL,
    "gemini-2.5-flash": DEFAULT_LLM_MODEL,
    "gemini-2.5-flash-lite": DEFAULT_LLM_MODEL,
    "gemini-3.1-flash-lite": DEFAULT_LLM_MODEL,
    "gemini-1.5-flash": DEFAULT_LLM_MODEL,
    "gemini-1.5-flash-8b": DEFAULT_LLM_MODEL,
    "gemini-1.5-pro": DEFAULT_LLM_MODEL,
}
GEMINI_FALLBACK_MODELS = (DEFAULT_LLM_MODEL, "gemini-3.5-flash", "gemini-3.8-flash")


def gemini_base_url_problem(raw_url: str | None) -> str | None:
    """Why an optional Gemini proxy URL cannot be used, or None (also None when no proxy is set).

    Every Gemini call carries the API key and the student's messages, so they only go over HTTPS (plain HTTP only to
    this machine, for local testing)."""
    url = (raw_url or "").strip()
    if not url:
        return None
    if re.match(r"^https://[^/\s]+", url, re.I):
        return None
    if re.match(r"^http://(localhost|127\.0\.0\.1)(:\d+)?(/|$)", url, re.I):
        return None
    return "is not an https:// URL"


def normalize_gemini_base_url(raw_url: str | None) -> str:
    """Normalize an optional Gemini proxy base URL (strip trailing slashes and /v1beta).

    A URL that is not https:// is ignored (empty result: calls go to Google directly); start-up logs why
    (app/security.py startup_warnings)."""
    if gemini_base_url_problem(raw_url):
        return ""
    url = (raw_url or "").strip().rstrip("/")
    if url.endswith("/v1beta"):
        url = url[: -len("/v1beta")].rstrip("/")
    return url


class Settings(BaseSettings):
    """All settings are loaded from env vars or a .env file."""

    # ---- LLM ----
    LLM_PROVIDER: str = "gemini"
    LLM_BASE_URL: str = "http://localhost:11434"
    LLM_MODEL: str = "gemini-3.5-flash-lite"
    LLM_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    GEMINI_API_KEYS: str = ""  # Comma-separated list of Gemini API keys for pooling/rotation
    GEMINI_BASE_URL: str = ""  # Optional proxy base URL (e.g. https://gemini-proxy.workers.dev)
    GOOGLE_API_KEY: str | None = None
    OPENROUTER_API_KEY: str = ""

    # ---- Embedding ----
    EMBEDDING_PROVIDER: str = "gemini"
    EMBEDDING_MODEL: str = "gemini-embedding-001"

    # ---- Database ----
    DATABASE_URL: str = "postgresql+asyncpg://university_ai:university_ai_dev@localhost:5433/university_ai"
    AUTO_CREATE_SCHEMA: bool = False
    # Apply the Alembic migrations when the API starts (hosts without a shell, e.g. Render free tier).
    RUN_MIGRATIONS_ON_START: bool = True

    # ---- Redis ----
    REDIS_URL: str = "redis://localhost:6379/0"
    RAG_CACHE_VERSION: str = "1"

    # ---- ChromaDB ----
    CHROMA_HOST: str = "localhost"
    CHROMA_PORT: int = 8000
    CHROMA_PERSIST_DIR: str | None = "./chroma_data"
    RAG_MAX_DISTANCE: float = 0.60
    RAG_TOP_K: int = 5
    RAG_RERANK: bool = False

    # ---- Admin ----
    # The "Early Bird: 50% off the application fee (pay ₹550)" advertisement card. It is NOT on
    # the official 2027-28 fee card, so it stays hidden until the Admissions Office confirms the
    # offer. Set SHOW_EARLY_BIRD_OFFER=true in the server environment to show it.
    SHOW_EARLY_BIRD_OFFER: bool = False
    ADMIN_API_KEY: str = "change-me-in-production"

    # ---- Online application + CRM (docs/96) ----
    # Every switch is off by default: with these defaults nothing about the chat changes. The application journey
    # (the "Apply online" offer after the personalised fee card) runs only when APPLICATIONS_ENABLED is true AND a
    # CRM is available. CRM_MODE: "off" (default), "mock" (the isolated sandbox CRM for development and tests: it is
    # refused on a production server, so a real applicant never meets it) or "live" (the official SR University
    # CRM; it stays unavailable until its API contract, sandbox and credentials are supplied, see docs/96).
    APPLICATIONS_ENABLED: bool = False
    CRM_MODE: str = "off"
    # Payment links for the application fee (Easebuzz through the CRM). Off: the journey stops before payment.
    APPLICATION_PAYMENTS_ENABLED: bool = False
    # Show the CRM-validated SRU Buddy application-fee offer. The amount always comes from the CRM's quotation.
    APPLICATION_OFFER_ENABLED: bool = False
    # Where Easebuzz sends the student back: the chat page (e.g. https://srubuddy.onrender.com/).
    APPLICATION_RETURN_URL: str = "http://localhost:5173/"
    # Hosts a payment link may point to (comma-separated, https only). Easebuzz's hosts are confirmed with the CRM.
    CRM_PAYMENT_HOSTS: str = "pay.easebuzz.in,testpay.easebuzz.in"
    # The live CRM (supplied by the CRM team; never committed). Unused in "off" and "mock" modes.
    CRM_BASE_URL: str = ""
    CRM_API_KEY: str = ""
    # Shared secret for signed CRM webhooks (HMAC-SHA256). Webhooks are refused while it is empty.
    CRM_WEBHOOK_SECRET: str = ""
    # Lead origin values sent to the CRM (its master data decides the final values).
    CRM_LEAD_ORIGIN: str = "SRU Buddy"
    CRM_LEAD_SUB_ORIGIN: str = "Chat application"
    # A read-only staff key for Admin -> Applications (masked contact details, no actions). Optional.
    APPLICATIONS_VIEWER_KEY: str = ""

    # ---- App ----
    APP_ENV: str = "development"
    APP_DEBUG: bool = True
    CORS_ORIGINS: str = "http://localhost:5173"
    # Other sites allowed to call this API (regular expression). The default allows local
    # development, this project's Vercel deployments (university-ai-companion.vercel.app and its
    # preview URLs) and sru.edu.in with its subdomains. It no longer allows every *.vercel.app site.
    CORS_ORIGIN_REGEX: str = (
        r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
        r"|^https://university-ai-companion(-[a-z0-9-]+)?\.vercel\.app$"
        r"|^https://([a-zA-Z0-9-]+\.)*sru\.edu\.in$"
    )

    # ---- Security (see security/DEPLOYMENT_SECURITY.md) ----
    # Proxies in front of the server that append to X-Forwarded-For (Render: 1). 0 = no proxy.
    TRUSTED_PROXY_HOPS: int = 1
    # A header the platform sets to the real client IP (e.g. "cf-connecting-ip"); empty = not used.
    CLIENT_IP_HEADER: str = ""
    # AI-backed chat turns: per IP per minute, per IP per day, and for the whole server per day (0 = off).
    AI_IP_RATE_LIMIT_PER_MIN: int = 40
    AI_IP_DAILY_LIMIT: int = 600
    AI_DAILY_TURN_BUDGET: int = 20000
    # Leads from the public form (callbacks, calculator, details) per network per day (0 = off). The per-minute
    # limit alone let one script add about 43,000 leads with strangers' numbers a day. A school or college network
    # shared by many students stays far below this; raise it if the admin log shows rate_limited_lead_day lines.
    LEAD_IP_DAILY_LIMIT: int = 60
    # Leads per network per minute (the website, chat contact form and calculator post here). A campus test with many
    # students on one Wi-Fi needs more than the default; raise it for that day, not for good.
    LEAD_IP_RATE_LIMIT_PER_MIN: int = 30
    # Largest request body accepted (bytes): API requests, and admin document uploads.
    MAX_REQUEST_BYTES: int = 256 * 1024
    MAX_UPLOAD_BYTES: int = 50 * 1024 * 1024

    # ---- Paths ----
    PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent.parent
    BACKEND_DIR: Path = Path(__file__).resolve().parent.parent
    DATA_DIR: Path = (
        (BACKEND_DIR / "data")
        if (BACKEND_DIR / "data").exists()
        else (PROJECT_ROOT / "data")
    )
    PROMPTS_DIR: Path = (
        (BACKEND_DIR / "prompts")
        if (BACKEND_DIR / "prompts").exists()
        else (PROJECT_ROOT / "prompts")
    )
    UPLOAD_DIR: Path = (
        PROJECT_ROOT / "uploads"
        if (PROJECT_ROOT / "uploads").exists()
        else (BACKEND_DIR / "uploads")
    )

    model_config = {
        "env_file": [
            ".env",
            str(Path(__file__).resolve().parent.parent / ".env"),
            str(Path(__file__).resolve().parent.parent.parent / ".env"),
        ],
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    def admin_key_is_default(self) -> bool:
        """True while ADMIN_API_KEY is missing or still the placeholder shipped in the source code."""
        return (self.ADMIN_API_KEY or "").strip() in ("", "change-me-in-production")

    def get_gemini_api_keys(self) -> list[str]:
        """Return a deduplicated list of Gemini API keys configured from GEMINI_API_KEYS, GEMINI_API_KEY, or GOOGLE_API_KEY.
        Handles comma-separated strings in any key variable so users can paste lists into GEMINI_API_KEY or GEMINI_API_KEYS.
        """
        all_keys: list[str] = []
        candidates = [self.GEMINI_API_KEYS, self.GEMINI_API_KEY, self.GOOGLE_API_KEY]
        if self.LLM_PROVIDER.lower() == "gemini" and self.LLM_API_KEY:
            candidates.append(self.LLM_API_KEY)

        for raw in candidates:
            if raw:
                all_keys.extend(k.strip() for k in str(raw).split(",") if k.strip())

        return list(dict.fromkeys(all_keys))


settings = Settings()
