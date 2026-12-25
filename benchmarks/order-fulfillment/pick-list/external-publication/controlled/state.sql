CREATE TABLE IF NOT EXISTS pick_sync (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    active integer NOT NULL DEFAULT 1,
    building integer,
    pages_per_second integer NOT NULL DEFAULT 0 CHECK (pages_per_second >= 0),
    completed integer NOT NULL DEFAULT 0,
    next_page timestamptz NOT NULL DEFAULT '-infinity'
);
INSERT INTO pick_sync(singleton) VALUES (true) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS pick_backfill (location text PRIMARY KEY);
CREATE TABLE IF NOT EXISTS pick_dirty (location text PRIMARY KEY, touched_at timestamptz NOT NULL);

-- Capture the stock transaction even when the writer uses SQL directly.
CREATE OR REPLACE FUNCTION pick_stock_changed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        INSERT INTO public.pick_dirty VALUES (OLD.location, clock_timestamp())
        ON CONFLICT (location) DO UPDATE SET touched_at = excluded.touched_at;
    END IF;
    IF TG_OP <> 'DELETE' THEN
        INSERT INTO public.pick_dirty VALUES (NEW.location, clock_timestamp())
        ON CONFLICT (location) DO UPDATE SET touched_at = excluded.touched_at;
    END IF;
    RETURN NULL;
END $$;
CREATE OR REPLACE TRIGGER pick_stock_changed AFTER INSERT OR UPDATE OR DELETE ON pick_stock
FOR EACH ROW EXECUTE FUNCTION pick_stock_changed();

-- The parent location is fixed for this workload. Resolve both line images before commit.
CREATE OR REPLACE FUNCTION pick_line_changed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO public.pick_dirty
        SELECT DISTINCT location, statement_timestamp() FROM public.orders
        WHERE id IN (OLD.order_id, NEW.order_id)
        ORDER BY location
        ON CONFLICT (location) DO UPDATE SET touched_at = excluded.touched_at;
    RETURN NULL;
END $$;
CREATE OR REPLACE TRIGGER pick_line_changed AFTER INSERT OR UPDATE OR DELETE ON reservations
FOR EACH ROW EXECUTE FUNCTION pick_line_changed();

-- Initialization can recreate these triggers on process restart. Both local and
-- replicated writes must reach the queue before the worker resumes.
ALTER TABLE public.pick_stock ENABLE ALWAYS TRIGGER pick_stock_changed;
ALTER TABLE public.reservations ENABLE ALWAYS TRIGGER pick_line_changed;
