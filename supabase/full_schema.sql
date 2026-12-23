-- SRU Buddy: the complete database schema for the Supabase SQL Editor (generated 2026-12-23
-- by backend/scripts/make_supabase_schema_sql.py; do not edit by hand).
-- Same schema as the Alembic migrations up to p6q7r8s9t012 (18 tables + alembic_version).
--
-- Safe to run more than once, and safe on a database that already has some or all of it:
--   * tables, columns and indexes are created only when missing (IF NOT EXISTS); constraints only when missing;
--   * adds outstanding consented callbacks once and updates the alembic_version marker;
--   * nothing is dropped.
-- Security (as migration j0k1l2m3n456): Row Level Security is on for every table, with no policies, and the
-- Supabase API roles (anon, authenticated) get no rights on them. The API connects as the table owner, which RLS
-- does not restrict; the frontend never receives database credentials or the service-role key.
--
-- Not included: the online application / CRM tables (that work is paused until the CRM API is available).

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
    withdrawn_at timestamp with time zone,
    CONSTRAINT reviewed_answers_dates CHECK ((expires_on >= effective_from)),
    CONSTRAINT reviewed_answers_status CHECK (((status)::text = ANY ((ARRAY['draft'::character varying, 'approved'::character varying, 'withdrawn'::character varying])::text[])))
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
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.reviewed_answers'::regclass AND conname = 'reviewed_answers_dates') THEN
  ALTER TABLE ONLY public.reviewed_answers ADD CONSTRAINT reviewed_answers_dates CHECK ((expires_on >= effective_from));
END IF; END $$;
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.reviewed_answers'::regclass AND conname = 'reviewed_answers_status') THEN
  ALTER TABLE ONLY public.reviewed_answers ADD CONSTRAINT reviewed_answers_status CHECK (((status)::text = ANY ((ARRAY['draft'::character varying, 'approved'::character varying, 'withdrawn'::character varying])::text[])));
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

-- 8. Schema version marker: the API reads it at start-up and then has nothing left to apply
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.alembic_version) THEN
    UPDATE public.alembic_version SET version_num = 'p6q7r8s9t012';
  ELSE
    INSERT INTO public.alembic_version (version_num) VALUES ('p6q7r8s9t012');
  END IF;
END $$;

COMMIT;

-- Check (optional, read-only): expect 19 rows, all with rls_on = true, and version p6q7r8s9t012.
-- SELECT tablename, rowsecurity AS rls_on FROM pg_tables WHERE schemaname = 'public' ORDER BY 1;
-- SELECT version_num FROM public.alembic_version;
