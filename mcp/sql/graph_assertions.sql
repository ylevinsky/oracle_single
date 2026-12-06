-- Evidence-backed graph facts and entity alias lookup tables.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.graph_assertions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    chunk_id uuid NOT NULL REFERENCES public.chunks(id) ON DELETE CASCADE,
    document_id uuid NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL,
    subject text NOT NULL,
    predicate text NOT NULL,
    object text NOT NULL,
    polarity text NOT NULL CHECK (polarity IN ('positive', 'negative')),
    temporal_scope text NOT NULL DEFAULT '',
    source_uri text NOT NULL,
    source_revision text NOT NULL,
    content_hash text NOT NULL,
    evidence text NOT NULL CHECK (length(evidence) > 0),
    evidence_start integer NOT NULL CHECK (evidence_start >= 0),
    evidence_end integer NOT NULL CHECK (evidence_end > evidence_start),
    model text NOT NULL,
    prompt_version text NOT NULL,
    validation_status text NOT NULL DEFAULT 'span_validated',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS graph_assertions_chunk_idx ON public.graph_assertions (chunk_id);
CREATE INDEX IF NOT EXISTS graph_assertions_lookup_idx ON public.graph_assertions (tenant_id, subject, predicate, object);

CREATE TABLE IF NOT EXISTS public.graph_entity_aliases (
    chunk_id uuid NOT NULL REFERENCES public.chunks(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL,
    alias text NOT NULL,
    canonical_name text NOT NULL,
    entity_type text NOT NULL,
    PRIMARY KEY (chunk_id, alias)
);
CREATE INDEX IF NOT EXISTS graph_entity_alias_lookup_idx ON public.graph_entity_aliases (tenant_id, alias);

CREATE TABLE IF NOT EXISTS public.graph_extractions (
    chunk_id uuid PRIMARY KEY REFERENCES public.chunks(id) ON DELETE CASCADE,
    content_hash text NOT NULL,
    state text NOT NULL CHECK (state IN ('pending', 'succeeded', 'empty', 'failed', 'skipped')),
    attempts integer NOT NULL DEFAULT 0,
    model text NOT NULL,
    prompt_version text NOT NULL,
    error text,
    updated_at timestamptz NOT NULL DEFAULT now()
);
