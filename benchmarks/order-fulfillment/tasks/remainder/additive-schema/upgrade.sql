BEGIN;
SELECT pg_advisory_xact_lock(71261591088300481);
ALTER TABLE public.cohesive_orders ADD COLUMN IF NOT EXISTS cancelled_units integer NOT NULL
    DEFAULT 0 CHECK (cancelled_units >= 0);
COMMIT;
