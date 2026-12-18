ALTER TABLE public.cohesive_orders ADD COLUMN IF NOT EXISTS cancelled_units integer NOT NULL DEFAULT 0;
