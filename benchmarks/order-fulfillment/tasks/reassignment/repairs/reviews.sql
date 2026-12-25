ALTER TABLE pick_publication ADD COLUMN IF NOT EXISTS paused boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS warehouse_moves (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    line_id text NOT NULL, previous_order_id text NOT NULL, order_id text NOT NULL
);
CREATE TABLE IF NOT EXISTS review_pending (id bigint PRIMARY KEY REFERENCES warehouse_moves);
CREATE TABLE IF NOT EXISTS warehouse_reviews (id bigint PRIMARY KEY REFERENCES warehouse_moves);
CREATE TABLE IF NOT EXISTS review_control (singleton boolean PRIMARY KEY CHECK(singleton), paused boolean NOT NULL);
INSERT INTO review_control VALUES (true,false) ON CONFLICT DO NOTHING;

CREATE OR REPLACE FUNCTION record_warehouse_move() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE event_id bigint;
BEGIN
    INSERT INTO warehouse_moves(line_id,previous_order_id,order_id)
    VALUES(NEW.id,OLD.order_id,NEW.order_id) RETURNING id INTO event_id;
    INSERT INTO review_pending VALUES(event_id);
    RETURN NULL;
END $$;
CREATE OR REPLACE TRIGGER warehouse_line_move AFTER UPDATE ON picking_line
FOR EACH ROW WHEN (OLD.order_id IS DISTINCT FROM NEW.order_id) EXECUTE FUNCTION record_warehouse_move();
