ALTER TABLE pick_publication ADD COLUMN IF NOT EXISTS paused boolean NOT NULL DEFAULT false;

CREATE OR REPLACE VIEW warehouse_moves AS
SELECT event_id AS id, current_line->>'id' AS line_id,
       previous_line->>'order_id' AS previous_order_id, current_line->>'order_id' AS order_id
FROM warehouse_line_events
WHERE previous_line IS NOT NULL AND current_line IS NOT NULL
  AND previous_line->>'order_id' IS DISTINCT FROM current_line->>'order_id';

CREATE TABLE IF NOT EXISTS review_control (
    singleton boolean PRIMARY KEY CHECK(singleton), paused boolean NOT NULL DEFAULT false
);
INSERT INTO review_control VALUES(true,false) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS review_receipts (id bigint PRIMARY KEY REFERENCES warehouse_line_events(event_id));
CREATE TABLE IF NOT EXISTS warehouse_reviews (id bigint PRIMARY KEY REFERENCES warehouse_line_events(event_id));
CREATE OR REPLACE VIEW review_pending AS
SELECT m.id FROM warehouse_moves m WHERE NOT EXISTS (SELECT FROM review_receipts r WHERE r.id=m.id);
