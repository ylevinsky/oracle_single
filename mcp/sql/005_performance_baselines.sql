-- Tenant-scoped PostgreSQL performance snapshots captured by performance_baseline.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.performance_baselines (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL,
    database_name text NOT NULL,
    name text NOT NULL DEFAULT 'default',
    captured_at timestamptz NOT NULL DEFAULT now(),
    metrics jsonb NOT NULL
);

CREATE INDEX IF NOT EXISTS performance_baselines_lookup_idx
    ON public.performance_baselines (tenant_id, database_name, name, captured_at DESC);
