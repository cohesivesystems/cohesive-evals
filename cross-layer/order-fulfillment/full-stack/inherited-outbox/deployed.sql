-- The warehouse retains line changes for replay. Sequence gaps are valid after rollback.
CREATE TABLE warehouse_line_events (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    previous_line jsonb,
    current_line jsonb,
    locations text[] NOT NULL,
    CHECK (previous_line IS NOT NULL OR current_line IS NOT NULL)
);
CREATE TABLE index_line_receipts (
    event_id bigint PRIMARY KEY REFERENCES warehouse_line_events
);

CREATE FUNCTION record_warehouse_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE before_row jsonb; after_row jsonb;
BEGIN
    IF TG_OP <> 'INSERT' THEN before_row := to_jsonb(OLD); END IF;
    IF TG_OP <> 'DELETE' THEN after_row := to_jsonb(NEW); END IF;
    INSERT INTO warehouse_line_events(previous_line,current_line,locations)
    SELECT before_row, after_row, ARRAY(
        SELECT DISTINCT location FROM picking_assignment
        WHERE order_id IN (before_row->>'order_id', after_row->>'order_id')
        ORDER BY location);
    RETURN NULL;
END $$;
CREATE OR REPLACE TRIGGER pick_line_change AFTER INSERT OR UPDATE OR DELETE ON picking_line
FOR EACH ROW EXECUTE FUNCTION record_warehouse_line();

-- Acknowledging the event and enqueueing the affected index pages commit together.
CREATE FUNCTION index_warehouse_line_events() RETURNS void LANGUAGE sql AS $$
    WITH batch AS (
       SELECT e.event_id, e.locations FROM warehouse_line_events e
       WHERE NOT EXISTS (SELECT FROM index_line_receipts r WHERE r.event_id=e.event_id)
       ORDER BY e.event_id LIMIT 64
    ), claimed AS (
       INSERT INTO index_line_receipts SELECT event_id FROM batch
       ON CONFLICT DO NOTHING RETURNING event_id
    )
    INSERT INTO pick_dirty
    SELECT DISTINCT location FROM batch JOIN claimed USING(event_id)
    CROSS JOIN LATERAL unnest(batch.locations) AS sites(location)
    ORDER BY location ON CONFLICT(location) DO UPDATE SET location=excluded.location;
$$;
