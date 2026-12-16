-- The warehouse can reassign a ticket. Resolve indirect writers under an assignment lock.
-- This table only signals location changes. The SDK owns pending work and checkpoints.
CREATE TABLE IF NOT EXISTS picking_location_changes(location text PRIMARY KEY);
CREATE OR REPLACE VIEW picking_located_lines AS
SELECT l.*,a.location FROM picking_lines l JOIN picking_assignment a USING(order_id);

CREATE OR REPLACE FUNCTION signal_pick_location() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE before_id text; after_id text;
BEGIN
    IF TG_OP <> 'INSERT' THEN before_id := OLD.order_id; END IF;
    IF TG_OP <> 'DELETE' THEN after_id := NEW.order_id; END IF;
    WITH affected AS (
        SELECT location FROM picking_assignment
        WHERE order_id IN (before_id,after_id) ORDER BY order_id FOR UPDATE
    )
    INSERT INTO picking_location_changes
        SELECT DISTINCT location FROM affected ORDER BY location
        ON CONFLICT(location) DO UPDATE SET location=excluded.location;
    RETURN NULL;
END $$;
CREATE OR REPLACE TRIGGER signal_line AFTER INSERT OR UPDATE OR DELETE ON picking_line
FOR EACH ROW EXECUTE FUNCTION signal_pick_location();
CREATE OR REPLACE TRIGGER signal_order AFTER INSERT OR UPDATE OR DELETE ON cohesive_orders
FOR EACH ROW EXECUTE FUNCTION signal_pick_location();
