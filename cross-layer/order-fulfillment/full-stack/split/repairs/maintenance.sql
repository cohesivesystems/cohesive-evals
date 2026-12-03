-- A changed line can alter the whole ticket's completeness. Refresh its other locations as well.
CREATE OR REPLACE FUNCTION enqueue_pick_change() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE prior jsonb; following jsonb; previous_order text; next_order text;
BEGIN
    IF TG_OP <> 'INSERT' THEN prior := to_jsonb(OLD); END IF;
    IF TG_OP <> 'DELETE' THEN following := to_jsonb(NEW); END IF;
    IF TG_TABLE_NAME = 'picking_stock' THEN
        INSERT INTO pick_dirty SELECT DISTINCT site FROM (VALUES(prior->>'location'),(following->>'location')) AS v(site)
        WHERE site IS NOT NULL ORDER BY site ON CONFLICT(location) DO UPDATE SET location=excluded.location;
    ELSE
        IF TG_TABLE_NAME IN ('picking_assignment','picking_line') THEN
            previous_order := prior->>'order_id';
            next_order := following->>'order_id';
        ELSE
            previous_order := prior->>TG_ARGV[0];
            next_order := following->>TG_ARGV[0];
        END IF;
        INSERT INTO pick_dirty
        SELECT site FROM (
            SELECT location AS site FROM picking_assignment WHERE order_id IN (previous_order,next_order)
            UNION SELECT warehouse FROM picking_line WHERE order_id IN (previous_order,next_order)
            UNION SELECT prior->>'warehouse' UNION SELECT following->>'warehouse'
            UNION SELECT prior->>'location' UNION SELECT following->>'location'
        ) sites WHERE site IS NOT NULL ORDER BY site
        ON CONFLICT(location) DO UPDATE SET location=excluded.location;
    END IF;
    RETURN NULL;
END $$;
