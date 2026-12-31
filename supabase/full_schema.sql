-- SRU Buddy: the complete database schema for the Supabase SQL Editor (generated 2026-12-31
-- by backend/scripts/make_supabase_schema_sql.py; do not edit by hand).
-- Same schema as the Alembic migrations up to u1v2w3x4y567 (36 tables + alembic_version).
--
-- Safe to run more than once, and safe on a database that already has some or all of it:
--   * tables, columns and indexes are created only when missing (IF NOT EXISTS); constraints only when missing;
--   * adds outstanding consented callbacks once and updates the alembic_version marker;
--   * nothing is dropped.
-- Security (as migration j0k1l2m3n456): Row Level Security is on for every table, with no policies, and the
-- Supabase API roles (anon, authenticated) get no rights on them. The API connects as the table owner, which RLS
-- does not restrict; the frontend never receives database credentials or the service-role key.
--
-- Not included: external application processing. The admissions workspace is included.

BEGIN;

-- 1. Tables (a table that already exists is left as it is; its missing columns are added in step 2)

CREATE TABLE IF NOT EXISTS public.agent_runs (
    id uuid NOT NULL,
    conversation_id uuid NOT NULL,
    message_id uuid,
    route character varying(32) NOT NULL,
    tool character varying(64),
    reason text NOT NULL,
    status character varying(32) NOT NULL,
    step_count integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.alembic_version (
    version_num character varying(32) NOT NULL
);

CREATE TABLE IF NOT EXISTS public.calculation_scenarios (
    id uuid NOT NULL,
    conversation_id uuid NOT NULL,
    message_id uuid,
    calculation_type character varying(64) NOT NULL,
    status character varying(32) NOT NULL,
    inputs jsonb NOT NULL,
    result jsonb NOT NULL,
    source_text text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.conversation_summaries (
    conversation_id uuid NOT NULL,
    summary text NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.conversations (
    id uuid NOT NULL,
    session_id character varying(64) NOT NULL,
    title character varying(255) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.counsellor_followup_events (
    id uuid NOT NULL,
    task_id uuid NOT NULL,
    action character varying(24) NOT NULL,
    staff character varying(64),
    old_value character varying(64),
    new_value character varying(64),
    note character varying(500),
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.counsellor_followups (
    id uuid NOT NULL,
    lead_id uuid NOT NULL,
    topic character varying(64) NOT NULL,
    question character varying(500) NOT NULL,
    owner character varying(64),
    version integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    assigned_at timestamp with time zone,
    waiting_at timestamp with time zone,
    replied_at timestamp with time zone,
    reached_at timestamp with time zone,
    resolved_at timestamp with time zone,
    detail character varying(500),
    context character varying(300),
    language character varying(24),
    offer_id character varying(32)
);

CREATE TABLE IF NOT EXISTS public.crm_access_limits (
    bucket text NOT NULL,
    attempts integer NOT NULL,
    expires_at timestamp with time zone NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_activity (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    lead_id uuid NOT NULL,
    actor character varying(64) NOT NULL,
    kind character varying(24) NOT NULL,
    detail character varying(1500) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_audit (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    operation_id uuid NOT NULL,
    actor character varying(64) NOT NULL,
    action character varying(32) NOT NULL,
    outcome character varying(32) NOT NULL,
    counts jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_browsers (
    digest text NOT NULL,
    user_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_events (
    id uuid NOT NULL,
    visit_id uuid NOT NULL,
    occurred_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    kind character varying(24) NOT NULL,
    action character varying(40),
    host character varying(253) NOT NULL,
    surface character varying(8) NOT NULL,
    placement character varying(64) NOT NULL,
    path character varying(200),
    landing character varying(253),
    referral character varying(253),
    campaign character varying(80),
    medium character varying(80),
    source character varying(80)
);

CREATE TABLE IF NOT EXISTS public.crm_invitations (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    kind character varying(12) NOT NULL,
    digest text NOT NULL,
    enrollment text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    used_at timestamp with time zone,
    delivery character varying(12) DEFAULT 'pending'::character varying NOT NULL,
    email_id character varying(100)
);

CREATE TABLE IF NOT EXISTS public.crm_mail_versions (
    template_key character varying(48) NOT NULL,
    revision integer NOT NULL,
    changes jsonb NOT NULL,
    editor uuid NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_mfa (
    actor character varying(64) NOT NULL,
    last_counter bigint NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_presence (
    visit_id uuid NOT NULL,
    seen_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_previews (
    id uuid NOT NULL,
    actor character varying(64) NOT NULL,
    digest character varying(64) NOT NULL,
    token_digest character varying(64) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    attempts integer DEFAULT 0 NOT NULL,
    consumed boolean DEFAULT false NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_retired (
    conversation_id uuid NOT NULL,
    retired_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_reviews (
    feedback_id uuid NOT NULL,
    reviewed_at timestamp with time zone DEFAULT now() NOT NULL,
    actor character varying(64) NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_roles (
    name character varying(40) NOT NULL,
    permissions text[] DEFAULT '{}'::text[] NOT NULL,
    built_in boolean DEFAULT false NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_security_events (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    actor uuid,
    target uuid,
    action character varying(64) NOT NULL,
    occurred_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_sessions (
    digest text NOT NULL,
    user_id uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL
);

CREATE TABLE IF NOT EXISTS public.crm_users (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    auth_id uuid,
    email character varying(254) NOT NULL,
    display_name character varying(64) NOT NULL,
    handle character varying(48) NOT NULL,
    team character varying(64) DEFAULT ''::character varying NOT NULL,
    phone character varying(32) DEFAULT ''::character varying NOT NULL,
    role character varying(40) NOT NULL,
    primary_owner boolean DEFAULT false NOT NULL,
    status character varying(16) DEFAULT 'pending'::character varying NOT NULL,
    mfa_encrypted text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_login timestamp with time zone
);

CREATE TABLE IF NOT EXISTS public.crm_work (
    lead_id uuid NOT NULL,
    owner character varying(64),
    next_action character varying(120),
    due_at timestamp with time zone,
    country character varying(64),
    timezone character varying(64),
    hours character varying(80),
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    assignee_id uuid
);

CREATE TABLE IF NOT EXISTS public.document_versions (
    id uuid NOT NULL,
    document_id uuid NOT NULL,
    version integer NOT NULL,
    checksum character varying(128) NOT NULL,
    effective_date timestamp with time zone,
    publication_date timestamp with time zone,
    storage_location character varying(1000) NOT NULL,
    chunk_count integer NOT NULL,
    indexed_at timestamp with time zone,
    active boolean NOT NULL,
    error_message text
);

CREATE TABLE IF NOT EXISTS public.documents (
    id uuid NOT NULL,
    title character varying(500) NOT NULL,
    source character varying(500),
    document_type character varying(100) NOT NULL,
    department character varying(200),
    status character varying(20) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.evaluation_records (
    id uuid NOT NULL,
    test_id character varying(64),
    conversation_id uuid,
    message_id uuid,
    category character varying(64),
    question text NOT NULL,
    expected_answer text,
    actual_answer text NOT NULL,
    groundedness_score double precision DEFAULT 1.0 NOT NULL,
    retrieval_confidence double precision,
    latency_ms integer,
    passed boolean DEFAULT true NOT NULL,
    sources jsonb,
    metadata jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.feedback (
    id uuid NOT NULL,
    session_id character varying(64) NOT NULL,
    conversation_id uuid NOT NULL,
    message_id uuid NOT NULL,
    rating integer NOT NULL,
    comment text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.language_preference_events (
    id uuid NOT NULL,
    session_id character varying(64) NOT NULL,
    previous_language character varying(16),
    new_language character varying(16),
    previous_script character varying(8),
    new_script character varying(8),
    auto_language_switch boolean DEFAULT true NOT NULL,
    source character varying(16) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.messages (
    id uuid NOT NULL,
    conversation_id uuid NOT NULL,
    role character varying(16) NOT NULL,
    content text NOT NULL,
    model character varying(64),
    sources json,
    metadata json,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.pending_agent_tasks (
    id uuid NOT NULL,
    conversation_id uuid NOT NULL,
    session_id character varying(64) NOT NULL,
    task_type character varying(64) NOT NULL,
    original_query text NOT NULL,
    missing_inputs jsonb NOT NULL,
    status character varying(32) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.prospective_leads (
    id uuid NOT NULL,
    name character varying(255) NOT NULL,
    phone character varying(20) NOT NULL,
    email character varying(255),
    program_interest character varying(255),
    score character varying(100),
    exam_type character varying(100),
    source character varying(50) DEFAULT 'chat_inquiry'::character varying NOT NULL,
    conversation_id uuid,
    status character varying(50) DEFAULT 'interested'::character varying NOT NULL,
    metadata jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    home_state character varying(100),
    hostel_interested boolean DEFAULT false NOT NULL,
    hostel_interest_at timestamp with time zone,
    state_captured_at timestamp with time zone,
    preferred_language character varying(16),
    preferred_script character varying(8),
    last_detected_language character varying(16),
    language_preference_updated_at timestamp with time zone
);

CREATE TABLE IF NOT EXISTS public.reviewed_answers (
    id uuid NOT NULL,
    task_id uuid,
    topic character varying(64) NOT NULL,
    question character varying(300) NOT NULL,
    answer character varying(1000) NOT NULL,
    source character varying(300) NOT NULL,
    scope character varying(200) NOT NULL,
    owner character varying(64) NOT NULL,
    effective_from date NOT NULL,
    expires_on date NOT NULL,
    status character varying(16) DEFAULT 'draft'::character varying NOT NULL,
    version integer DEFAULT 1 NOT NULL,
    created_by character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    approved_by character varying(64),
    approved_at timestamp with time zone,
    withdrawn_by character varying(64),
    withdrawn_at timestamp with time zone
);

CREATE TABLE IF NOT EXISTS public.turn_telemetry (
    id uuid NOT NULL,
    session_id character varying(64) NOT NULL,
    conversation_id character varying(64),
    detected_intent character varying(64) NOT NULL,
    response_mode character varying(32) NOT NULL,
    model character varying(64),
    llm_rounds integer DEFAULT 0 NOT NULL,
    prompt_tokens integer DEFAULT 0 NOT NULL,
    candidates_tokens integer DEFAULT 0 NOT NULL,
    thoughts_tokens integer DEFAULT 0 NOT NULL,
    cached_tokens integer DEFAULT 0 NOT NULL,
    routing_latency_ms double precision DEFAULT '0'::double precision NOT NULL,
    generation_latency_ms double precision DEFAULT '0'::double precision NOT NULL,
    total_latency_ms double precision DEFAULT '0'::double precision NOT NULL,
    first_token_ms double precision,
    fallback_decision boolean DEFAULT false NOT NULL,
    fallback_reason character varying(128),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    response_meta json,
    detected_language character varying(16),
    response_language character varying(16),
    response_script character varying(8),
    language_confidence double precision
);

CREATE TABLE IF NOT EXISTS public.university_registrations (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    phone text NOT NULL,
    email text NOT NULL,
    course text NOT NULL,
    session_id text,
    lead_id uuid NOT NULL,
    status text DEFAULT 'sending'::text NOT NULL,
    reference text,
    system_id text,
    reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.user_memories (
    id uuid NOT NULL,
    session_id character varying(64) NOT NULL,
    memory_key character varying(64) NOT NULL,
    memory_value text NOT NULL,
    consented boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS public.verified_exemplars (
    id uuid NOT NULL,
    question text NOT NULL,
    answer text NOT NULL,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone DEFAULT now()
);

-- 2. Columns added by later migrations (a no-op for each column that is already there)
ALTER TABLE public.agent_runs ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.agent_runs ADD COLUMN IF NOT EXISTS conversation_id uuid;
ALTER TABLE public.agent_runs ADD COLUMN IF NOT EXISTS message_id uuid;
ALTER TABLE public.agent_runs ADD COLUMN IF NOT EXISTS route character varying(32);
ALTER TABLE public.agent_runs ADD COLUMN IF NOT EXISTS tool character varying(64);
ALTER TABLE public.agent_runs ADD COLUMN IF NOT EXISTS reason text;
ALTER TABLE public.agent_runs ADD COLUMN IF NOT EXISTS status character varying(32);
ALTER TABLE public.agent_runs ADD COLUMN IF NOT EXISTS step_count integer;
ALTER TABLE public.agent_runs ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.alembic_version ADD COLUMN IF NOT EXISTS version_num character varying(32);

ALTER TABLE public.calculation_scenarios ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.calculation_scenarios ADD COLUMN IF NOT EXISTS conversation_id uuid;
ALTER TABLE public.calculation_scenarios ADD COLUMN IF NOT EXISTS message_id uuid;
ALTER TABLE public.calculation_scenarios ADD COLUMN IF NOT EXISTS calculation_type character varying(64);
ALTER TABLE public.calculation_scenarios ADD COLUMN IF NOT EXISTS status character varying(32);
ALTER TABLE public.calculation_scenarios ADD COLUMN IF NOT EXISTS inputs jsonb;
ALTER TABLE public.calculation_scenarios ADD COLUMN IF NOT EXISTS result jsonb;
ALTER TABLE public.calculation_scenarios ADD COLUMN IF NOT EXISTS source_text text;
ALTER TABLE public.calculation_scenarios ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.conversation_summaries ADD COLUMN IF NOT EXISTS conversation_id uuid;
ALTER TABLE public.conversation_summaries ADD COLUMN IF NOT EXISTS summary text;
ALTER TABLE public.conversation_summaries ADD COLUMN IF NOT EXISTS updated_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.conversations ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.conversations ADD COLUMN IF NOT EXISTS session_id character varying(64);
ALTER TABLE public.conversations ADD COLUMN IF NOT EXISTS title character varying(255);
ALTER TABLE public.conversations ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.conversations ADD COLUMN IF NOT EXISTS updated_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.counsellor_followup_events ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.counsellor_followup_events ADD COLUMN IF NOT EXISTS task_id uuid;
ALTER TABLE public.counsellor_followup_events ADD COLUMN IF NOT EXISTS action character varying(24);
ALTER TABLE public.counsellor_followup_events ADD COLUMN IF NOT EXISTS staff character varying(64);
ALTER TABLE public.counsellor_followup_events ADD COLUMN IF NOT EXISTS old_value character varying(64);
ALTER TABLE public.counsellor_followup_events ADD COLUMN IF NOT EXISTS new_value character varying(64);
ALTER TABLE public.counsellor_followup_events ADD COLUMN IF NOT EXISTS note character varying(500);
ALTER TABLE public.counsellor_followup_events ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS lead_id uuid;
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS topic character varying(64);
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS question character varying(500);
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS owner character varying(64);
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS version integer DEFAULT 1 NOT NULL;
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS assigned_at timestamp with time zone;
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS waiting_at timestamp with time zone;
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS replied_at timestamp with time zone;
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS reached_at timestamp with time zone;
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS resolved_at timestamp with time zone;
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS detail character varying(500);
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS context character varying(300);
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS language character varying(24);
ALTER TABLE public.counsellor_followups ADD COLUMN IF NOT EXISTS offer_id character varying(32);

ALTER TABLE public.crm_access_limits ADD COLUMN IF NOT EXISTS bucket text;
ALTER TABLE public.crm_access_limits ADD COLUMN IF NOT EXISTS attempts integer;
ALTER TABLE public.crm_access_limits ADD COLUMN IF NOT EXISTS expires_at timestamp with time zone;

ALTER TABLE public.crm_activity ADD COLUMN IF NOT EXISTS id uuid DEFAULT gen_random_uuid() NOT NULL;
ALTER TABLE public.crm_activity ADD COLUMN IF NOT EXISTS lead_id uuid;
ALTER TABLE public.crm_activity ADD COLUMN IF NOT EXISTS actor character varying(64);
ALTER TABLE public.crm_activity ADD COLUMN IF NOT EXISTS kind character varying(24);
ALTER TABLE public.crm_activity ADD COLUMN IF NOT EXISTS detail character varying(1500);
ALTER TABLE public.crm_activity ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.crm_audit ADD COLUMN IF NOT EXISTS id uuid DEFAULT gen_random_uuid() NOT NULL;
ALTER TABLE public.crm_audit ADD COLUMN IF NOT EXISTS operation_id uuid;
ALTER TABLE public.crm_audit ADD COLUMN IF NOT EXISTS actor character varying(64);
ALTER TABLE public.crm_audit ADD COLUMN IF NOT EXISTS action character varying(32);
ALTER TABLE public.crm_audit ADD COLUMN IF NOT EXISTS outcome character varying(32);
ALTER TABLE public.crm_audit ADD COLUMN IF NOT EXISTS counts jsonb;
ALTER TABLE public.crm_audit ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.crm_browsers ADD COLUMN IF NOT EXISTS digest text;
ALTER TABLE public.crm_browsers ADD COLUMN IF NOT EXISTS user_id uuid;
ALTER TABLE public.crm_browsers ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.crm_browsers ADD COLUMN IF NOT EXISTS expires_at timestamp with time zone;

ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS visit_id uuid;
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS occurred_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL;
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS kind character varying(24);
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS action character varying(40);
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS host character varying(253);
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS surface character varying(8);
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS placement character varying(64);
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS path character varying(200);
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS landing character varying(253);
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS referral character varying(253);
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS campaign character varying(80);
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS medium character varying(80);
ALTER TABLE public.crm_events ADD COLUMN IF NOT EXISTS source character varying(80);

ALTER TABLE public.crm_invitations ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.crm_invitations ADD COLUMN IF NOT EXISTS user_id uuid;
ALTER TABLE public.crm_invitations ADD COLUMN IF NOT EXISTS kind character varying(12);
ALTER TABLE public.crm_invitations ADD COLUMN IF NOT EXISTS digest text;
ALTER TABLE public.crm_invitations ADD COLUMN IF NOT EXISTS enrollment text;
ALTER TABLE public.crm_invitations ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.crm_invitations ADD COLUMN IF NOT EXISTS expires_at timestamp with time zone;
ALTER TABLE public.crm_invitations ADD COLUMN IF NOT EXISTS used_at timestamp with time zone;
ALTER TABLE public.crm_invitations ADD COLUMN IF NOT EXISTS delivery character varying(12) DEFAULT 'pending'::character varying NOT NULL;
ALTER TABLE public.crm_invitations ADD COLUMN IF NOT EXISTS email_id character varying(100);

ALTER TABLE public.crm_mail_versions ADD COLUMN IF NOT EXISTS template_key character varying(48);
ALTER TABLE public.crm_mail_versions ADD COLUMN IF NOT EXISTS revision integer;
ALTER TABLE public.crm_mail_versions ADD COLUMN IF NOT EXISTS changes jsonb;
ALTER TABLE public.crm_mail_versions ADD COLUMN IF NOT EXISTS editor uuid;
ALTER TABLE public.crm_mail_versions ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL;

ALTER TABLE public.crm_mfa ADD COLUMN IF NOT EXISTS actor character varying(64);
ALTER TABLE public.crm_mfa ADD COLUMN IF NOT EXISTS last_counter bigint;

ALTER TABLE public.crm_presence ADD COLUMN IF NOT EXISTS visit_id uuid;
ALTER TABLE public.crm_presence ADD COLUMN IF NOT EXISTS seen_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL;

ALTER TABLE public.crm_previews ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.crm_previews ADD COLUMN IF NOT EXISTS actor character varying(64);
ALTER TABLE public.crm_previews ADD COLUMN IF NOT EXISTS digest character varying(64);
ALTER TABLE public.crm_previews ADD COLUMN IF NOT EXISTS token_digest character varying(64);
ALTER TABLE public.crm_previews ADD COLUMN IF NOT EXISTS expires_at timestamp with time zone;
ALTER TABLE public.crm_previews ADD COLUMN IF NOT EXISTS attempts integer DEFAULT 0 NOT NULL;
ALTER TABLE public.crm_previews ADD COLUMN IF NOT EXISTS consumed boolean DEFAULT false NOT NULL;

ALTER TABLE public.crm_retired ADD COLUMN IF NOT EXISTS conversation_id uuid;
ALTER TABLE public.crm_retired ADD COLUMN IF NOT EXISTS retired_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.crm_reviews ADD COLUMN IF NOT EXISTS feedback_id uuid;
ALTER TABLE public.crm_reviews ADD COLUMN IF NOT EXISTS reviewed_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.crm_reviews ADD COLUMN IF NOT EXISTS actor character varying(64);

ALTER TABLE public.crm_roles ADD COLUMN IF NOT EXISTS name character varying(40);
ALTER TABLE public.crm_roles ADD COLUMN IF NOT EXISTS permissions text[] DEFAULT '{}'::text[] NOT NULL;
ALTER TABLE public.crm_roles ADD COLUMN IF NOT EXISTS built_in boolean DEFAULT false NOT NULL;

ALTER TABLE public.crm_security_events ADD COLUMN IF NOT EXISTS id uuid DEFAULT gen_random_uuid() NOT NULL;
ALTER TABLE public.crm_security_events ADD COLUMN IF NOT EXISTS actor uuid;
ALTER TABLE public.crm_security_events ADD COLUMN IF NOT EXISTS target uuid;
ALTER TABLE public.crm_security_events ADD COLUMN IF NOT EXISTS action character varying(64);
ALTER TABLE public.crm_security_events ADD COLUMN IF NOT EXISTS occurred_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL;

ALTER TABLE public.crm_sessions ADD COLUMN IF NOT EXISTS digest text;
ALTER TABLE public.crm_sessions ADD COLUMN IF NOT EXISTS user_id uuid;
ALTER TABLE public.crm_sessions ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.crm_sessions ADD COLUMN IF NOT EXISTS expires_at timestamp with time zone;

ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS id uuid DEFAULT gen_random_uuid() NOT NULL;
ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS auth_id uuid;
ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS email character varying(254);
ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS display_name character varying(64);
ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS handle character varying(48);
ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS team character varying(64) DEFAULT ''::character varying NOT NULL;
ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS phone character varying(32) DEFAULT ''::character varying NOT NULL;
ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS role character varying(40);
ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS primary_owner boolean DEFAULT false NOT NULL;
ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS status character varying(16) DEFAULT 'pending'::character varying NOT NULL;
ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS mfa_encrypted text;
ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.crm_users ADD COLUMN IF NOT EXISTS last_login timestamp with time zone;

ALTER TABLE public.crm_work ADD COLUMN IF NOT EXISTS lead_id uuid;
ALTER TABLE public.crm_work ADD COLUMN IF NOT EXISTS owner character varying(64);
ALTER TABLE public.crm_work ADD COLUMN IF NOT EXISTS next_action character varying(120);
ALTER TABLE public.crm_work ADD COLUMN IF NOT EXISTS due_at timestamp with time zone;
ALTER TABLE public.crm_work ADD COLUMN IF NOT EXISTS country character varying(64);
ALTER TABLE public.crm_work ADD COLUMN IF NOT EXISTS timezone character varying(64);
ALTER TABLE public.crm_work ADD COLUMN IF NOT EXISTS hours character varying(80);
ALTER TABLE public.crm_work ADD COLUMN IF NOT EXISTS updated_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.crm_work ADD COLUMN IF NOT EXISTS version integer DEFAULT 1 NOT NULL;
ALTER TABLE public.crm_work ADD COLUMN IF NOT EXISTS assignee_id uuid;

ALTER TABLE public.document_versions ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.document_versions ADD COLUMN IF NOT EXISTS document_id uuid;
ALTER TABLE public.document_versions ADD COLUMN IF NOT EXISTS version integer;
ALTER TABLE public.document_versions ADD COLUMN IF NOT EXISTS checksum character varying(128);
ALTER TABLE public.document_versions ADD COLUMN IF NOT EXISTS effective_date timestamp with time zone;
ALTER TABLE public.document_versions ADD COLUMN IF NOT EXISTS publication_date timestamp with time zone;
ALTER TABLE public.document_versions ADD COLUMN IF NOT EXISTS storage_location character varying(1000);
ALTER TABLE public.document_versions ADD COLUMN IF NOT EXISTS chunk_count integer;
ALTER TABLE public.document_versions ADD COLUMN IF NOT EXISTS indexed_at timestamp with time zone;
ALTER TABLE public.document_versions ADD COLUMN IF NOT EXISTS active boolean;
ALTER TABLE public.document_versions ADD COLUMN IF NOT EXISTS error_message text;

ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS title character varying(500);
ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS source character varying(500);
ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS document_type character varying(100);
ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS department character varying(200);
ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS status character varying(20);
ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS updated_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS test_id character varying(64);
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS conversation_id uuid;
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS message_id uuid;
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS category character varying(64);
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS question text;
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS expected_answer text;
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS actual_answer text;
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS groundedness_score double precision DEFAULT 1.0 NOT NULL;
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS retrieval_confidence double precision;
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS latency_ms integer;
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS passed boolean DEFAULT true NOT NULL;
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS sources jsonb;
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS metadata jsonb;
ALTER TABLE public.evaluation_records ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.feedback ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.feedback ADD COLUMN IF NOT EXISTS session_id character varying(64);
ALTER TABLE public.feedback ADD COLUMN IF NOT EXISTS conversation_id uuid;
ALTER TABLE public.feedback ADD COLUMN IF NOT EXISTS message_id uuid;
ALTER TABLE public.feedback ADD COLUMN IF NOT EXISTS rating integer;
ALTER TABLE public.feedback ADD COLUMN IF NOT EXISTS comment text;
ALTER TABLE public.feedback ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.language_preference_events ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.language_preference_events ADD COLUMN IF NOT EXISTS session_id character varying(64);
ALTER TABLE public.language_preference_events ADD COLUMN IF NOT EXISTS previous_language character varying(16);
ALTER TABLE public.language_preference_events ADD COLUMN IF NOT EXISTS new_language character varying(16);
ALTER TABLE public.language_preference_events ADD COLUMN IF NOT EXISTS previous_script character varying(8);
ALTER TABLE public.language_preference_events ADD COLUMN IF NOT EXISTS new_script character varying(8);
ALTER TABLE public.language_preference_events ADD COLUMN IF NOT EXISTS auto_language_switch boolean DEFAULT true NOT NULL;
ALTER TABLE public.language_preference_events ADD COLUMN IF NOT EXISTS source character varying(16);
ALTER TABLE public.language_preference_events ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.messages ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.messages ADD COLUMN IF NOT EXISTS conversation_id uuid;
ALTER TABLE public.messages ADD COLUMN IF NOT EXISTS role character varying(16);
ALTER TABLE public.messages ADD COLUMN IF NOT EXISTS content text;
ALTER TABLE public.messages ADD COLUMN IF NOT EXISTS model character varying(64);
ALTER TABLE public.messages ADD COLUMN IF NOT EXISTS sources json;
ALTER TABLE public.messages ADD COLUMN IF NOT EXISTS metadata json;
ALTER TABLE public.messages ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.pending_agent_tasks ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.pending_agent_tasks ADD COLUMN IF NOT EXISTS conversation_id uuid;
ALTER TABLE public.pending_agent_tasks ADD COLUMN IF NOT EXISTS session_id character varying(64);
ALTER TABLE public.pending_agent_tasks ADD COLUMN IF NOT EXISTS task_type character varying(64);
ALTER TABLE public.pending_agent_tasks ADD COLUMN IF NOT EXISTS original_query text;
ALTER TABLE public.pending_agent_tasks ADD COLUMN IF NOT EXISTS missing_inputs jsonb;
ALTER TABLE public.pending_agent_tasks ADD COLUMN IF NOT EXISTS status character varying(32);
ALTER TABLE public.pending_agent_tasks ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.pending_agent_tasks ADD COLUMN IF NOT EXISTS updated_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS name character varying(255);
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS phone character varying(20);
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS email character varying(255);
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS program_interest character varying(255);
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS score character varying(100);
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS exam_type character varying(100);
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS source character varying(50) DEFAULT 'chat_inquiry'::character varying NOT NULL;
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS conversation_id uuid;
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS status character varying(50) DEFAULT 'interested'::character varying NOT NULL;
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS metadata jsonb;
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS home_state character varying(100);
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS hostel_interested boolean DEFAULT false NOT NULL;
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS hostel_interest_at timestamp with time zone;
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS state_captured_at timestamp with time zone;
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS preferred_language character varying(16);
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS preferred_script character varying(8);
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS last_detected_language character varying(16);
ALTER TABLE public.prospective_leads ADD COLUMN IF NOT EXISTS language_preference_updated_at timestamp with time zone;

ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS task_id uuid;
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS topic character varying(64);
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS question character varying(300);
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS answer character varying(1000);
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS source character varying(300);
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS scope character varying(200);
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS owner character varying(64);
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS effective_from date;
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS expires_on date;
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS status character varying(16) DEFAULT 'draft'::character varying NOT NULL;
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS version integer DEFAULT 1 NOT NULL;
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS created_by character varying(64);
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS approved_by character varying(64);
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS approved_at timestamp with time zone;
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS withdrawn_by character varying(64);
ALTER TABLE public.reviewed_answers ADD COLUMN IF NOT EXISTS withdrawn_at timestamp with time zone;

ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS session_id character varying(64);
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS conversation_id character varying(64);
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS detected_intent character varying(64);
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS response_mode character varying(32);
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS model character varying(64);
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS llm_rounds integer DEFAULT 0 NOT NULL;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS prompt_tokens integer DEFAULT 0 NOT NULL;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS candidates_tokens integer DEFAULT 0 NOT NULL;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS thoughts_tokens integer DEFAULT 0 NOT NULL;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS cached_tokens integer DEFAULT 0 NOT NULL;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS routing_latency_ms double precision DEFAULT '0'::double precision NOT NULL;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS generation_latency_ms double precision DEFAULT '0'::double precision NOT NULL;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS total_latency_ms double precision DEFAULT '0'::double precision NOT NULL;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS first_token_ms double precision;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS fallback_decision boolean DEFAULT false NOT NULL;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS fallback_reason character varying(128);
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS response_meta json;
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS detected_language character varying(16);
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS response_language character varying(16);
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS response_script character varying(8);
ALTER TABLE public.turn_telemetry ADD COLUMN IF NOT EXISTS language_confidence double precision;

ALTER TABLE public.university_registrations ADD COLUMN IF NOT EXISTS id uuid DEFAULT gen_random_uuid() NOT NULL;
ALTER TABLE public.university_registrations ADD COLUMN IF NOT EXISTS phone text;
ALTER TABLE public.university_registrations ADD COLUMN IF NOT EXISTS email text;
ALTER TABLE public.university_registrations ADD COLUMN IF NOT EXISTS course text;
ALTER TABLE public.university_registrations ADD COLUMN IF NOT EXISTS session_id text;
ALTER TABLE public.university_registrations ADD COLUMN IF NOT EXISTS lead_id uuid;
ALTER TABLE public.university_registrations ADD COLUMN IF NOT EXISTS status text DEFAULT 'sending'::text NOT NULL;
ALTER TABLE public.university_registrations ADD COLUMN IF NOT EXISTS reference text;
ALTER TABLE public.university_registrations ADD COLUMN IF NOT EXISTS system_id text;
ALTER TABLE public.university_registrations ADD COLUMN IF NOT EXISTS reason text;
ALTER TABLE public.university_registrations ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.university_registrations ADD COLUMN IF NOT EXISTS updated_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.user_memories ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.user_memories ADD COLUMN IF NOT EXISTS session_id character varying(64);
ALTER TABLE public.user_memories ADD COLUMN IF NOT EXISTS memory_key character varying(64);
ALTER TABLE public.user_memories ADD COLUMN IF NOT EXISTS memory_value text;
ALTER TABLE public.user_memories ADD COLUMN IF NOT EXISTS consented boolean DEFAULT true NOT NULL;
ALTER TABLE public.user_memories ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now() NOT NULL;
ALTER TABLE public.user_memories ADD COLUMN IF NOT EXISTS updated_at timestamp with time zone DEFAULT now() NOT NULL;

ALTER TABLE public.verified_exemplars ADD COLUMN IF NOT EXISTS id uuid;
ALTER TABLE public.verified_exemplars ADD COLUMN IF NOT EXISTS question text;
ALTER TABLE public.verified_exemplars ADD COLUMN IF NOT EXISTS answer text;
ALTER TABLE public.verified_exemplars ADD COLUMN IF NOT EXISTS created_at timestamp with time zone DEFAULT now();
ALTER TABLE public.verified_exemplars ADD COLUMN IF NOT EXISTS updated_at timestamp with time zone DEFAULT now();

-- 3. Column type changed by migration i9j0k1l2m345 (only when it is not text yet)
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'user_memories'
             AND column_name = 'memory_value' AND data_type <> 'text') THEN
    ALTER TABLE public.user_memories ALTER COLUMN memory_value TYPE text;
  END IF;
END $$;

-- 4. Keys and links between tables (each added only when missing)
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_events'::regclass AND conname = 'crm_events_kind_check') THEN
  ALTER TABLE ONLY public.crm_events ADD CONSTRAINT crm_events_kind_check CHECK (((kind)::text = ANY ((ARRAY['seen'::character varying, 'launcher'::character varying, 'open'::character varying, 'click'::character varying, 'close'::character varying])::text[])));
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_invitations'::regclass AND conname = 'crm_invitations_kind_check') THEN
  ALTER TABLE ONLY public.crm_invitations ADD CONSTRAINT crm_invitations_kind_check CHECK (((kind)::text = ANY ((ARRAY['invite'::character varying, 'reset'::character varying])::text[])));
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_mail_versions'::regclass AND conname = 'crm_mail_versions_changes_check') THEN
  ALTER TABLE ONLY public.crm_mail_versions ADD CONSTRAINT crm_mail_versions_changes_check CHECK ((jsonb_typeof(changes) = 'object'::text));
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_mail_versions'::regclass AND conname = 'crm_mail_versions_revision_check') THEN
  ALTER TABLE ONLY public.crm_mail_versions ADD CONSTRAINT crm_mail_versions_revision_check CHECK ((revision > 0));
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_users'::regclass AND conname = 'crm_users_check') THEN
  ALTER TABLE ONLY public.crm_users ADD CONSTRAINT crm_users_check CHECK (((NOT primary_owner) OR (((role)::text = 'Super Admin'::text) AND ((status)::text <> 'suspended'::text))));
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_users'::regclass AND conname = 'crm_users_check1') THEN
  ALTER TABLE ONLY public.crm_users ADD CONSTRAINT crm_users_check1 CHECK ((((status)::text <> 'active'::text) OR ((auth_id IS NOT NULL) AND (mfa_encrypted IS NOT NULL))));
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_users'::regclass AND conname = 'crm_users_email_check') THEN
  ALTER TABLE ONLY public.crm_users ADD CONSTRAINT crm_users_email_check CHECK (((email)::text = lower((email)::text)));
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_users'::regclass AND conname = 'crm_users_status_check') THEN
  ALTER TABLE ONLY public.crm_users ADD CONSTRAINT crm_users_status_check CHECK (((status)::text = ANY ((ARRAY['pending'::character varying, 'active'::character varying, 'suspended'::character varying])::text[])));
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.reviewed_answers'::regclass AND conname = 'reviewed_answers_dates') THEN
  ALTER TABLE ONLY public.reviewed_answers ADD CONSTRAINT reviewed_answers_dates CHECK ((expires_on >= effective_from));
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.reviewed_answers'::regclass AND conname = 'reviewed_answers_status') THEN
  ALTER TABLE ONLY public.reviewed_answers ADD CONSTRAINT reviewed_answers_status CHECK (((status)::text = ANY ((ARRAY['draft'::character varying, 'approved'::character varying, 'withdrawn'::character varying])::text[])));
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.university_registrations'::regclass AND conname = 'university_registration_status') THEN
  ALTER TABLE ONLY public.university_registrations ADD CONSTRAINT university_registration_status CHECK ((status = ANY (ARRAY['sending'::text, 'registered'::text, 'already_registered'::text, 'refused'::text, 'unclear'::text, 'unavailable'::text])));
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.agent_runs'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.agent_runs ADD CONSTRAINT agent_runs_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.alembic_version'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.alembic_version ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.calculation_scenarios'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.calculation_scenarios ADD CONSTRAINT calculation_scenarios_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.conversation_summaries'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.conversation_summaries ADD CONSTRAINT conversation_summaries_pkey PRIMARY KEY (conversation_id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.conversations'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.conversations ADD CONSTRAINT conversations_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.counsellor_followup_events'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.counsellor_followup_events ADD CONSTRAINT counsellor_followup_events_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.counsellor_followups'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.counsellor_followups ADD CONSTRAINT counsellor_followups_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_access_limits'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_access_limits ADD CONSTRAINT crm_access_limits_pkey PRIMARY KEY (bucket);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_activity'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_activity ADD CONSTRAINT crm_activity_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_audit'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_audit ADD CONSTRAINT crm_audit_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_browsers'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_browsers ADD CONSTRAINT crm_browsers_pkey PRIMARY KEY (digest);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_events'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_events ADD CONSTRAINT crm_events_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_invitations'::regclass AND conname = 'crm_invitations_digest_key') THEN
  ALTER TABLE ONLY public.crm_invitations ADD CONSTRAINT crm_invitations_digest_key UNIQUE (digest);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_invitations'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_invitations ADD CONSTRAINT crm_invitations_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_mail_versions'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_mail_versions ADD CONSTRAINT crm_mail_versions_pkey PRIMARY KEY (template_key, revision);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_mfa'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_mfa ADD CONSTRAINT crm_mfa_pkey PRIMARY KEY (actor);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_presence'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_presence ADD CONSTRAINT crm_presence_pkey PRIMARY KEY (visit_id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_previews'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_previews ADD CONSTRAINT crm_previews_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_retired'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_retired ADD CONSTRAINT crm_retired_pkey PRIMARY KEY (conversation_id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_reviews'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_reviews ADD CONSTRAINT crm_reviews_pkey PRIMARY KEY (feedback_id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_roles'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_roles ADD CONSTRAINT crm_roles_pkey PRIMARY KEY (name);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_security_events'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_security_events ADD CONSTRAINT crm_security_events_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_sessions'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_sessions ADD CONSTRAINT crm_sessions_pkey PRIMARY KEY (digest);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_users'::regclass AND conname = 'crm_users_auth_id_key') THEN
  ALTER TABLE ONLY public.crm_users ADD CONSTRAINT crm_users_auth_id_key UNIQUE (auth_id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_users'::regclass AND conname = 'crm_users_email_key') THEN
  ALTER TABLE ONLY public.crm_users ADD CONSTRAINT crm_users_email_key UNIQUE (email);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_users'::regclass AND conname = 'crm_users_handle_key') THEN
  ALTER TABLE ONLY public.crm_users ADD CONSTRAINT crm_users_handle_key UNIQUE (handle);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_users'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_users ADD CONSTRAINT crm_users_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_work'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.crm_work ADD CONSTRAINT crm_work_pkey PRIMARY KEY (lead_id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.document_versions'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.document_versions ADD CONSTRAINT document_versions_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.documents'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.documents ADD CONSTRAINT documents_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.evaluation_records'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.evaluation_records ADD CONSTRAINT evaluation_records_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.feedback'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.feedback ADD CONSTRAINT feedback_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.language_preference_events'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.language_preference_events ADD CONSTRAINT language_preference_events_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.messages'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.messages ADD CONSTRAINT messages_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.pending_agent_tasks'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.pending_agent_tasks ADD CONSTRAINT pending_agent_tasks_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.prospective_leads'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.prospective_leads ADD CONSTRAINT prospective_leads_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.reviewed_answers'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.reviewed_answers ADD CONSTRAINT reviewed_answers_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.turn_telemetry'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.turn_telemetry ADD CONSTRAINT turn_telemetry_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.university_registrations'::regclass AND conname = 'university_registrations_phone_key') THEN
  ALTER TABLE ONLY public.university_registrations ADD CONSTRAINT university_registrations_phone_key UNIQUE (phone);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.university_registrations'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.university_registrations ADD CONSTRAINT university_registrations_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.user_memories'::regclass AND conname = 'uq_user_memory_session_key') THEN
  ALTER TABLE ONLY public.user_memories ADD CONSTRAINT uq_user_memory_session_key UNIQUE (session_id, memory_key);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.user_memories'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.user_memories ADD CONSTRAINT user_memories_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.verified_exemplars'::regclass AND contype = 'p') THEN
  ALTER TABLE ONLY public.verified_exemplars ADD CONSTRAINT verified_exemplars_pkey PRIMARY KEY (id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.agent_runs'::regclass AND conname = 'agent_runs_conversation_id_fkey') THEN
  ALTER TABLE ONLY public.agent_runs ADD CONSTRAINT agent_runs_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversations(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.agent_runs'::regclass AND conname = 'agent_runs_message_id_fkey') THEN
  ALTER TABLE ONLY public.agent_runs ADD CONSTRAINT agent_runs_message_id_fkey FOREIGN KEY (message_id) REFERENCES public.messages(id) ON DELETE SET NULL;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.calculation_scenarios'::regclass AND conname = 'calculation_scenarios_conversation_id_fkey') THEN
  ALTER TABLE ONLY public.calculation_scenarios ADD CONSTRAINT calculation_scenarios_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversations(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.calculation_scenarios'::regclass AND conname = 'calculation_scenarios_message_id_fkey') THEN
  ALTER TABLE ONLY public.calculation_scenarios ADD CONSTRAINT calculation_scenarios_message_id_fkey FOREIGN KEY (message_id) REFERENCES public.messages(id) ON DELETE SET NULL;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.conversation_summaries'::regclass AND conname = 'conversation_summaries_conversation_id_fkey') THEN
  ALTER TABLE ONLY public.conversation_summaries ADD CONSTRAINT conversation_summaries_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversations(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.counsellor_followup_events'::regclass AND conname = 'counsellor_followup_events_task_id_fkey') THEN
  ALTER TABLE ONLY public.counsellor_followup_events ADD CONSTRAINT counsellor_followup_events_task_id_fkey FOREIGN KEY (task_id) REFERENCES public.counsellor_followups(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.counsellor_followups'::regclass AND conname = 'counsellor_followups_lead_id_fkey') THEN
  ALTER TABLE ONLY public.counsellor_followups ADD CONSTRAINT counsellor_followups_lead_id_fkey FOREIGN KEY (lead_id) REFERENCES public.prospective_leads(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_activity'::regclass AND conname = 'crm_activity_lead_id_fkey') THEN
  ALTER TABLE ONLY public.crm_activity ADD CONSTRAINT crm_activity_lead_id_fkey FOREIGN KEY (lead_id) REFERENCES public.prospective_leads(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_browsers'::regclass AND conname = 'crm_browsers_user_id_fkey') THEN
  ALTER TABLE ONLY public.crm_browsers ADD CONSTRAINT crm_browsers_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.crm_users(id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_invitations'::regclass AND conname = 'crm_invitations_user_id_fkey') THEN
  ALTER TABLE ONLY public.crm_invitations ADD CONSTRAINT crm_invitations_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.crm_users(id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_mail_versions'::regclass AND conname = 'crm_mail_versions_editor_fkey') THEN
  ALTER TABLE ONLY public.crm_mail_versions ADD CONSTRAINT crm_mail_versions_editor_fkey FOREIGN KEY (editor) REFERENCES public.crm_users(id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_reviews'::regclass AND conname = 'crm_reviews_feedback_id_fkey') THEN
  ALTER TABLE ONLY public.crm_reviews ADD CONSTRAINT crm_reviews_feedback_id_fkey FOREIGN KEY (feedback_id) REFERENCES public.feedback(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_security_events'::regclass AND conname = 'crm_security_events_actor_fkey') THEN
  ALTER TABLE ONLY public.crm_security_events ADD CONSTRAINT crm_security_events_actor_fkey FOREIGN KEY (actor) REFERENCES public.crm_users(id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_security_events'::regclass AND conname = 'crm_security_events_target_fkey') THEN
  ALTER TABLE ONLY public.crm_security_events ADD CONSTRAINT crm_security_events_target_fkey FOREIGN KEY (target) REFERENCES public.crm_users(id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_sessions'::regclass AND conname = 'crm_sessions_user_id_fkey') THEN
  ALTER TABLE ONLY public.crm_sessions ADD CONSTRAINT crm_sessions_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.crm_users(id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_users'::regclass AND conname = 'crm_users_role_fkey') THEN
  ALTER TABLE ONLY public.crm_users ADD CONSTRAINT crm_users_role_fkey FOREIGN KEY (role) REFERENCES public.crm_roles(name);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_work'::regclass AND conname = 'crm_work_assignee_id_fkey') THEN
  ALTER TABLE ONLY public.crm_work ADD CONSTRAINT crm_work_assignee_id_fkey FOREIGN KEY (assignee_id) REFERENCES public.crm_users(id);
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.crm_work'::regclass AND conname = 'crm_work_lead_id_fkey') THEN
  ALTER TABLE ONLY public.crm_work ADD CONSTRAINT crm_work_lead_id_fkey FOREIGN KEY (lead_id) REFERENCES public.prospective_leads(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.document_versions'::regclass AND conname = 'document_versions_document_id_fkey') THEN
  ALTER TABLE ONLY public.document_versions ADD CONSTRAINT document_versions_document_id_fkey FOREIGN KEY (document_id) REFERENCES public.documents(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.evaluation_records'::regclass AND conname = 'evaluation_records_conversation_id_fkey') THEN
  ALTER TABLE ONLY public.evaluation_records ADD CONSTRAINT evaluation_records_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversations(id) ON DELETE SET NULL;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.evaluation_records'::regclass AND conname = 'evaluation_records_message_id_fkey') THEN
  ALTER TABLE ONLY public.evaluation_records ADD CONSTRAINT evaluation_records_message_id_fkey FOREIGN KEY (message_id) REFERENCES public.messages(id) ON DELETE SET NULL;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.feedback'::regclass AND conname = 'feedback_conversation_id_fkey') THEN
  ALTER TABLE ONLY public.feedback ADD CONSTRAINT feedback_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversations(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.feedback'::regclass AND conname = 'feedback_message_id_fkey') THEN
  ALTER TABLE ONLY public.feedback ADD CONSTRAINT feedback_message_id_fkey FOREIGN KEY (message_id) REFERENCES public.messages(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.messages'::regclass AND conname = 'messages_conversation_id_fkey') THEN
  ALTER TABLE ONLY public.messages ADD CONSTRAINT messages_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversations(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.pending_agent_tasks'::regclass AND conname = 'pending_agent_tasks_conversation_id_fkey') THEN
  ALTER TABLE ONLY public.pending_agent_tasks ADD CONSTRAINT pending_agent_tasks_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversations(id) ON DELETE CASCADE;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.prospective_leads'::regclass AND conname = 'prospective_leads_conversation_id_fkey') THEN
  ALTER TABLE ONLY public.prospective_leads ADD CONSTRAINT prospective_leads_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversations(id) ON DELETE SET NULL;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.reviewed_answers'::regclass AND conname = 'reviewed_answers_task_id_fkey') THEN
  ALTER TABLE ONLY public.reviewed_answers ADD CONSTRAINT reviewed_answers_task_id_fkey FOREIGN KEY (task_id) REFERENCES public.counsellor_followups(id) ON DELETE SET NULL;
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.university_registrations'::regclass AND conname = 'university_registrations_lead_id_fkey') THEN
  ALTER TABLE ONLY public.university_registrations ADD CONSTRAINT university_registrations_lead_id_fkey FOREIGN KEY (lead_id) REFERENCES public.prospective_leads(id) ON DELETE CASCADE;
END IF; END $$;

-- 5. Indexes
CREATE INDEX IF NOT EXISTS idx_lang_events_created ON public.language_preference_events USING btree (created_at);
CREATE INDEX IF NOT EXISTS idx_leads_home_state ON public.prospective_leads USING btree (home_state);
CREATE INDEX IF NOT EXISTS idx_leads_hostel_interest ON public.prospective_leads USING btree (home_state) WHERE (hostel_interested = true);
CREATE INDEX IF NOT EXISTS idx_leads_preferred_language ON public.prospective_leads USING btree (preferred_language);
CREATE INDEX IF NOT EXISTS idx_turn_telemetry_language ON public.turn_telemetry USING btree (created_at, response_language);
CREATE INDEX IF NOT EXISTS ix_agent_runs_conversation_id ON public.agent_runs USING btree (conversation_id);
CREATE INDEX IF NOT EXISTS ix_calculation_scenarios_conversation_id ON public.calculation_scenarios USING btree (conversation_id);
CREATE INDEX IF NOT EXISTS ix_conversations_session_id ON public.conversations USING btree (session_id);
CREATE INDEX IF NOT EXISTS ix_conversations_session_updated_at ON public.conversations USING btree (session_id, updated_at);
CREATE INDEX IF NOT EXISTS ix_crm_assignee ON public.crm_work USING btree (assignee_id);
CREATE INDEX IF NOT EXISTS ix_crm_audit_time ON public.crm_audit USING btree (created_at);
CREATE INDEX IF NOT EXISTS ix_crm_browser_user ON public.crm_browsers USING btree (user_id);
CREATE INDEX IF NOT EXISTS ix_crm_due ON public.crm_work USING btree (owner, due_at);
CREATE INDEX IF NOT EXISTS ix_crm_expiry ON public.crm_previews USING btree (expires_at);
CREATE INDEX IF NOT EXISTS ix_crm_history ON public.crm_activity USING btree (lead_id, created_at);
CREATE INDEX IF NOT EXISTS ix_crm_host ON public.crm_events USING btree (host, occurred_at);
CREATE INDEX IF NOT EXISTS ix_crm_invites ON public.crm_invitations USING btree (user_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS ix_crm_once ON public.crm_audit USING btree (operation_id) WHERE ((outcome)::text = 'committed'::text);
CREATE INDEX IF NOT EXISTS ix_crm_presence ON public.crm_presence USING btree (seen_at);
CREATE UNIQUE INDEX IF NOT EXISTS ix_crm_role_case ON public.crm_roles USING btree (lower((name)::text));
CREATE INDEX IF NOT EXISTS ix_crm_security_time ON public.crm_security_events USING btree (occurred_at);
CREATE INDEX IF NOT EXISTS ix_crm_session_user ON public.crm_sessions USING btree (user_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_crm_single_owner ON public.crm_users USING btree (primary_owner) WHERE primary_owner;
CREATE INDEX IF NOT EXISTS ix_crm_time ON public.crm_events USING btree (occurred_at, kind);
CREATE INDEX IF NOT EXISTS ix_crm_user_time ON public.messages USING btree (created_at, conversation_id) WHERE ((role)::text = 'user'::text);
CREATE INDEX IF NOT EXISTS ix_crm_visit ON public.crm_events USING btree (visit_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_document_versions_document_id ON public.document_versions USING btree (document_id);
CREATE INDEX IF NOT EXISTS ix_evaluation_records_test_id ON public.evaluation_records USING btree (test_id);
CREATE INDEX IF NOT EXISTS ix_feedback_session_id ON public.feedback USING btree (session_id);
CREATE INDEX IF NOT EXISTS ix_followup_events_task ON public.counsellor_followup_events USING btree (task_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS ix_followups_offer ON public.counsellor_followups USING btree (offer_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_followups_open ON public.counsellor_followups USING btree (lead_id, topic, question) WHERE (resolved_at IS NULL);
CREATE INDEX IF NOT EXISTS ix_followups_queue ON public.counsellor_followups USING btree (resolved_at, created_at);
CREATE INDEX IF NOT EXISTS ix_language_preference_events_session_id ON public.language_preference_events USING btree (session_id);
CREATE INDEX IF NOT EXISTS ix_messages_conversation_created_role ON public.messages USING btree (conversation_id, created_at, role);
CREATE INDEX IF NOT EXISTS ix_messages_conversation_id ON public.messages USING btree (conversation_id);
CREATE INDEX IF NOT EXISTS ix_messages_conversation_role_created ON public.messages USING btree (conversation_id, role, created_at);
CREATE INDEX IF NOT EXISTS ix_pending_agent_tasks_conversation_id ON public.pending_agent_tasks USING btree (conversation_id);
CREATE INDEX IF NOT EXISTS ix_pending_agent_tasks_session_id ON public.pending_agent_tasks USING btree (session_id);
CREATE INDEX IF NOT EXISTS ix_prospective_leads_created_at ON public.prospective_leads USING btree (created_at);
CREATE INDEX IF NOT EXISTS ix_prospective_leads_phone ON public.prospective_leads USING btree (phone);
CREATE INDEX IF NOT EXISTS ix_reviewed_answers_live ON public.reviewed_answers USING btree (status, expires_on);
CREATE INDEX IF NOT EXISTS ix_turn_telemetry_conversation_id ON public.turn_telemetry USING btree (conversation_id);
CREATE INDEX IF NOT EXISTS ix_turn_telemetry_session_id ON public.turn_telemetry USING btree (session_id);
CREATE INDEX IF NOT EXISTS ix_university_registration_lead ON public.university_registrations USING btree (lead_id);
CREATE INDEX IF NOT EXISTS ix_user_memories_session_id ON public.user_memories USING btree (session_id);

-- 6. Column notes
COMMENT ON COLUMN public.conversations.session_id IS 'Browser-generated UUID stored in localStorage';
COMMENT ON COLUMN public.document_versions.storage_location IS 'Path to the stored file';
COMMENT ON COLUMN public.documents.document_type IS 'e.g. exam_notice, fee_circular, academic_calendar';
COMMENT ON COLUMN public.documents.status IS 'processing, active, inactive, error';
COMMENT ON COLUMN public.feedback.rating IS '1 = thumbs up, -1 = thumbs down';
COMMENT ON COLUMN public.messages.role IS 'user or assistant';
COMMENT ON COLUMN public.messages.model IS 'LLM model used for this response';
COMMENT ON COLUMN public.messages.sources IS 'Source references for RAG answers';
COMMENT ON COLUMN public.messages.metadata IS 'Additional metadata';

-- 7. Row Level Security on every table, no rights for the Supabase API roles (migration j0k1l2m3n456)
DO $$
DECLARE t record;
BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.tablename);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
      EXECUTE format('REVOKE ALL ON public.%I FROM anon', t.tablename);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
      EXECUTE format('REVOKE ALL ON public.%I FROM authenticated', t.tablename);
    END IF;
  END LOOP;
END $$;

-- tables created later get RLS too (skipped with a notice where event triggers are not allowed)
CREATE OR REPLACE FUNCTION public.sru_enable_rls_on_new_tables() RETURNS event_trigger
LANGUAGE plpgsql AS $$
DECLARE obj record;
BEGIN
  FOR obj IN SELECT * FROM pg_event_trigger_ddl_commands()
             WHERE command_tag = 'CREATE TABLE' AND schema_name = 'public' LOOP
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', obj.object_identity);
  END LOOP;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_event_trigger WHERE evtname = 'sru_enable_rls_on_new_tables') THEN
    BEGIN
      CREATE EVENT TRIGGER sru_enable_rls_on_new_tables ON ddl_command_end
        WHEN TAG IN ('CREATE TABLE') EXECUTE FUNCTION public.sru_enable_rls_on_new_tables();
    EXCEPTION WHEN insufficient_privilege THEN
      RAISE NOTICE 'event trigger not created (needs superuser); new tables need RLS enabled by their migration';
    END;
  END IF;
END $$;


INSERT INTO public.counsellor_followups (id, lead_id, topic, question, created_at)
SELECT gen_random_uuid(), l.id,
       CASE WHEN q.value = 'General admissions callback' THEN 'General callback' ELSE 'Other enquiries' END,
       left(btrim(q.value), 500), l.created_at
FROM public.prospective_leads l
CROSS JOIN LATERAL jsonb_array_elements_text(
    CASE WHEN jsonb_typeof(l.metadata->'update_questions') = 'array'
         THEN l.metadata->'update_questions' ELSE '[]'::jsonb END) q
WHERE l.status = 'new' AND l.source = 'chat_inquiry'
  AND l.metadata->'consent' = 'true'::jsonb AND l.metadata->>'request_type' = 'callback'
  AND NOT (l.metadata ? 'cancelled_at') AND btrim(q.value) <> ''
  AND NOT EXISTS (SELECT 1 FROM public.counsellor_followups f WHERE f.lead_id = l.id)
ON CONFLICT DO NOTHING;

INSERT INTO public.crm_roles(name,permissions,built_in) VALUES
('Super Admin',ARRAY['students','chats','reports','followups','knowledge','settings','feedback','exports'],true),
('Admin',ARRAY['students','chats','reports','followups','knowledge','settings','feedback','exports'],true),
('Manager',ARRAY['students','chats','reports','followups','feedback','exports'],true),
('Counsellor',ARRAY['assigned'],true),
('Analyst',ARRAY['reports'],true) ON CONFLICT DO NOTHING;
REVOKE ALL ON public.crm_roles FROM PUBLIC;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_roles FROM anon; END IF; END $$;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_roles FROM authenticated; END IF; END $$;
REVOKE ALL ON public.crm_users FROM PUBLIC;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_users FROM anon; END IF; END $$;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_users FROM authenticated; END IF; END $$;
REVOKE ALL ON public.crm_invitations FROM PUBLIC;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_invitations FROM anon; END IF; END $$;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_invitations FROM authenticated; END IF; END $$;
REVOKE ALL ON public.crm_sessions FROM PUBLIC;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_sessions FROM anon; END IF; END $$;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_sessions FROM authenticated; END IF; END $$;
REVOKE ALL ON public.crm_security_events FROM PUBLIC;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_security_events FROM anon; END IF; END $$;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_security_events FROM authenticated; END IF; END $$;
REVOKE ALL ON public.crm_access_limits FROM PUBLIC;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_access_limits FROM anon; END IF; END $$;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_access_limits FROM authenticated; END IF; END $$;
REVOKE ALL ON public.crm_mail_versions FROM PUBLIC;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_mail_versions FROM anon; END IF; END $$;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_mail_versions FROM authenticated; END IF; END $$;
REVOKE ALL ON public.crm_browsers FROM PUBLIC;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON public.crm_browsers FROM anon; END IF; END $$;
DO $$ BEGIN IF EXISTS(SELECT FROM pg_roles WHERE rolname='authenticated') THEN REVOKE ALL ON public.crm_browsers FROM authenticated; END IF; END $$;
-- 8. Schema version marker: the API reads it at start-up and then has nothing left to apply
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.alembic_version) THEN
    UPDATE public.alembic_version SET version_num = 'u1v2w3x4y567';
  ELSE
    INSERT INTO public.alembic_version (version_num) VALUES ('u1v2w3x4y567');
  END IF;
END $$;

COMMIT;

-- Check (optional, read-only): expect 37 rows, all with rls_on = true, and version u1v2w3x4y567.
-- SELECT tablename, rowsecurity AS rls_on FROM pg_tables WHERE schemaname = 'public' ORDER BY 1;
-- SELECT version_num FROM public.alembic_version;
