CREATE TABLE IF NOT EXISTS public.explain_plan_history (
    plan_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    query_hash char(64) NOT NULL,
    query_text text NOT NULL,
    plan_json jsonb NOT NULL,
    analysis_json jsonb NOT NULL,
    captured_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS explain_plan_history_query_captured_idx
    ON public.explain_plan_history (query_hash, captured_at DESC);

CREATE INDEX IF NOT EXISTS explain_plan_history_captured_idx
    ON public.explain_plan_history (captured_at DESC);
