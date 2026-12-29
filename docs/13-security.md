# Security and Authorization Architecture

[Email sign-in, MFA and staff roles](119-crm-staff-access.md) replace shared key authentication when `CRM_EMAIL_AUTH=true`. The legacy ADMIN description below applies only with email sign-in off.

This document defines the production security standards, defense-in-depth architecture, and threat mitigation controls for **SRU Buddy – SR University AI Companion**.

## Roles & Access Control
- **STUDENT / PROSPECT**: Unauthenticated public visitors or prospective applicants identified via transient `session_id`. Can access public university knowledge, calculate fees, submit inquiries, and access exclusively their own conversation history.
- **ADMIN**: Authorized university admissions and IT staff. Authenticated via `X-Admin-Key` header with timing-safe comparison (`secrets.compare_digest`) and brute-force IP rate limiting. Can view student leads, conversation transcripts, ingest handbook documents, and monitor telemetry.

---

## OWASP Top 10 & API Security Compliance

### 1. Broken Object Level Authorization (IDOR) - OWASP API 1
- **Conversation Isolation**: All conversation endpoints (`/api/v1/conversations/{id}` and `/api/v1/shared/{id}`) strictly require `session_id` ownership verification. A user cannot read, update, or delete another student's conversation records.
- **Admin Access**: Administrative access to arbitrary conversations requires `X-Admin-Key` authentication via `/api/v1/admin/conversations/{id}`.

### 2. Broken Authentication & Brute-Force Protection - OWASP API 2
- **Admin Authentication**: All `/api/v1/admin/*` endpoints require the `X-Admin-Key` header.
- **Timing-Safe Verification**: Key verification uses `secrets.compare_digest` to prevent timing analysis attacks.
- **Brute-Force Rate Limiting**: Repeated failed admin authentication attempts are tracked per client IP using a sliding window in `deps.py`. Exceeding 5 failed attempts per minute triggers a temporary `HTTP 429 Too Many Requests` lockout.

### 3. Injection Prevention - OWASP Top 10 A03
- **SQL / NoSQL Injection**: All database queries are executed using SQLAlchemy parameterized queries (`select().where(...)`) with strict typing. Raw string concatenation in SQL queries is strictly prohibited.
- **DOM-based XSS in Widget (`widget.js`)**: All DOM construction in `widget.js` uses standard DOM APIs (`document.createElement`, `textContent`) avoiding `innerHTML`. Parameters (`data-color`, `data-app-url`) are strictly validated against hex color regex and URL scheme validators.
- **Iframe Sandboxing**: Embedded iframes enforce `sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads"` to prevent top-level navigation and unpermitted DOM access. Links the student opens (YouTube, the apply page) open as normal tabs: a popup that inherited the sandbox was refused by sites that send Cross-Origin-Opener-Policy ("www.youtube.com is blocked", v4.19.2). The widget frame itself still cannot navigate the host page.
- **Cross-Window Messaging**: `postMessage` targets are strictly constrained to the validated host origin (`base`) rather than wildcard `*`.

### 4. LLM Security & Guardrails - OWASP LLM01 / LLM06
- **Prompt Injection & Jailbreak Pre-screening**: The conversational agent stream (`/api/v1/agent/stream`) intercepts prompts before execution using `check_adversarial_guardrail` in `intents.py`.
- **Blocked Patterns**: Adversarial instructions ("ignore previous instructions", "act as DAN", "developer mode", system prompt disclosure requests, exploit/malware generation) receive an immediate deterministic refusal without invoking the LLM.
- **System Prompt Secrecy**: System prompts, tool implementation details, and internal credentials are never reflected to users (Rule 14).

### 5. Security Misconfiguration & HTTP Headers - OWASP Top 10 A05
- **Content-Security-Policy (CSP)**:
  - `default-src 'self'`
  - `script-src 'self' https://www.googletagmanager.com` (Google Analytics on srubuddy.in only, [124](124-google-analytics.md); no inline scripts)
  - `style-src 'self' 'unsafe-inline' https://fonts.googleapis.com`
  - `font-src 'self' https://fonts.gstatic.com data:`
  - `img-src 'self' data: https: blob:`
  - `connect-src 'self' https://university-ai-luwe.onrender.com https://www.googletagmanager.com https://*.google-analytics.com https://analytics.google.com`
  - `frame-ancestors 'self' https://sru.edu.in https://*.sru.edu.in`
- **Transport Security**: HSTS enabled with `Strict-Transport-Security: max-age=31536000; includeSubDomains; preload`.
- **CORS Configuration**: Default whitelist allows `localhost`, `vercel.app`, and `sru.edu.in` (`https://(www\.)?sru\.edu\.in`). Credentials are disabled (`allow_credentials=False`).

### 6. Document Ingestion & File Upload Security
- **File Type Restrictions**: Ingestion endpoint restricts uploads to verified extensions: `.pdf`, `.txt`, `.md`, `.docx`.
- **Size Limit**: Maximum file upload size is strictly capped at 50MB.
- **Path Traversal Protection**: Uploaded files are stored using generated UUID4 filenames (`{uuid}{ext}`) rather than raw client filenames.

---

## Secret Management & Rotation Policy
1. **Never Commit Secrets**: Environment variables (`.env`, credentials) are strictly ignored in `.gitignore`.
2. **Historical Commits Advisory**: Any secrets that were historically present in git commit `51f8a99` must be rotated immediately in hosting provider configuration dashboards (Render, Neon, Vercel).
3. **Environment Isolation**: Production environments must provide independent, high-entropy secrets for `ADMIN_API_KEY`, `DATABASE_URL`, and `GEMINI_API_KEY`.


---

## Security audit and hardening, November 2026 (v4.7.0)

The full assessment, threat model, implemented controls, test evidence and remaining risks are in `security/`:
`SECURITY_AUDIT.md` (findings as found), `THREAT_MODEL.md`, `SECURITY_IMPLEMENTATION.md`, `API_SECURITY.md`,
`AI_SECURITY.md`, `DATA_PRIVACY.md`, `INCIDENT_RESPONSE.md`, `DEPLOYMENT_SECURITY.md`, `SECURITY_TEST_RESULTS.md`,
`SECURITY_REMAINING_RISKS.md`.

Corrections to statements above, as verified in that audit:
- Brute-force limiting previously used the first `X-Forwarded-For` entry (forgeable). It now uses the trusted
  proxy's view of the client IP (`app/security.py: client_ip`).
- The chat app previously posted its close message to `"*"` and accepted the registration message from any
  window; it now posts only when embedded and accepts messages only from the embedding parent.
- Admin access to a student conversation through the public endpoint was possible with a query parameter (broken,
  HTTP 500); it is now header-only and checked like the admin routes.
