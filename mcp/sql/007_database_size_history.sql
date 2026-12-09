CREATE TABLE IF NOT EXISTS public.database_size_history (
    database_name name NOT NULL,
    sampled_on date NOT NULL,
    size_bytes bigint NOT NULL CHECK (size_bytes >= 0),
    captured_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (database_name, sampled_on)
);

CREATE INDEX IF NOT EXISTS database_size_history_captured_idx
    ON public.database_size_history (captured_at DESC);
