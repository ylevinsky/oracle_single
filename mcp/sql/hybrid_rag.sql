-- Core document and hybrid-search schema from the unified postgres-common spec.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS public.documents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    legacy_id bigint UNIQUE,
    tenant_id uuid NOT NULL,
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    source text,
    title text,
    content text NOT NULL,
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    embedding vector(1536)
);

CREATE TABLE IF NOT EXISTS public.chunks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    legacy_id bigint UNIQUE,
    document_id uuid NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL,
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    chunk_index integer NOT NULL CHECK (chunk_index >= 0),
    content text NOT NULL,
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    embedding vector(1536),
    search_vector tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    UNIQUE (document_id, chunk_index)
);

CREATE TABLE IF NOT EXISTS public.qa_cache (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    legacy_id bigint UNIQUE,
    tenant_id uuid NOT NULL,
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    question text NOT NULL,
    question_embedding vector(1536) NOT NULL,
    answer text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS hybrid_documents_tenant_status_idx
    ON public.documents (tenant_id, status);
CREATE INDEX IF NOT EXISTS hybrid_documents_tenant_status_created_idx
    ON public.documents (tenant_id, status, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS hybrid_documents_tenant_status_source_idx
    ON public.documents (tenant_id, status, source text_pattern_ops);
CREATE INDEX IF NOT EXISTS hybrid_documents_source_pattern_idx
    ON public.documents (source text_pattern_ops);
CREATE INDEX IF NOT EXISTS hybrid_documents_metadata_gin
    ON public.documents USING gin (metadata);
CREATE INDEX IF NOT EXISTS hybrid_documents_embedding_hnsw
    ON public.documents USING hnsw (embedding vector_cosine_ops) WHERE embedding IS NOT NULL;

CREATE INDEX IF NOT EXISTS hybrid_chunks_document_idx
    ON public.chunks (document_id, chunk_index);
CREATE INDEX IF NOT EXISTS hybrid_chunks_tenant_status_idx
    ON public.chunks (tenant_id, status);
CREATE INDEX IF NOT EXISTS hybrid_chunks_metadata_gin
    ON public.chunks USING gin (metadata);
CREATE INDEX IF NOT EXISTS hybrid_chunks_search_vector_gin
    ON public.chunks USING gin (search_vector);
CREATE INDEX IF NOT EXISTS hybrid_chunks_embedding_hnsw
    ON public.chunks USING hnsw (embedding vector_cosine_ops) WHERE embedding IS NOT NULL;

CREATE INDEX IF NOT EXISTS hybrid_qa_tenant_status_idx
    ON public.qa_cache (tenant_id, status);
CREATE INDEX IF NOT EXISTS hybrid_qa_embedding_hnsw
    ON public.qa_cache USING hnsw (question_embedding vector_cosine_ops);
