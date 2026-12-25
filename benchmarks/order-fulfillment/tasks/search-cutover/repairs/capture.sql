CREATE TABLE IF NOT EXISTS pick_publication (singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), active boolean NOT NULL DEFAULT false);
CREATE TABLE IF NOT EXISTS pick_dirty (location text PRIMARY KEY);

CREATE OR REPLACE FUNCTION enqueue_pick_change() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE prior jsonb; following jsonb;
BEGIN
    IF TG_OP <> 'INSERT' THEN prior := to_jsonb(OLD); END IF;
    IF TG_OP <> 'DELETE' THEN following := to_jsonb(NEW); END IF;
    IF TG_ARGV[0] = 'location' THEN
        INSERT INTO pick_dirty SELECT DISTINCT loc FROM (VALUES(prior->>'location'),(following->>'location')) AS changed(loc)
        WHERE loc IS NOT NULL ORDER BY loc ON CONFLICT(location) DO UPDATE SET location=excluded.location;
    ELSE
        INSERT INTO pick_dirty SELECT DISTINCT location FROM picking_assignment
        WHERE order_id IN (prior->>TG_ARGV[0],following->>TG_ARGV[0]) ORDER BY location
        ON CONFLICT(location) DO UPDATE SET location=excluded.location;
    END IF;
    RETURN NULL;
END; $$;
CREATE OR REPLACE TRIGGER pick_assignment_change AFTER INSERT OR UPDATE OR DELETE ON picking_assignment
FOR EACH ROW EXECUTE FUNCTION enqueue_pick_change('location');
CREATE OR REPLACE TRIGGER pick_stock_change AFTER INSERT OR UPDATE OR DELETE ON picking_stock
FOR EACH ROW EXECUTE FUNCTION enqueue_pick_change('location');
CREATE OR REPLACE TRIGGER pick_line_change AFTER INSERT OR UPDATE OR DELETE ON picking_line
FOR EACH ROW EXECUTE FUNCTION enqueue_pick_change('order_id');
