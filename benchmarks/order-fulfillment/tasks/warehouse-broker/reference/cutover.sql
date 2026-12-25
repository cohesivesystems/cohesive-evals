BEGIN;
LOCK TABLE warehouse_line_events IN SHARE MODE;
CREATE TABLE broker_published (event_id bigint PRIMARY KEY);
CREATE TABLE broker_index_receipts (event_id bigint PRIMARY KEY);
CREATE TABLE broker_review_events (
    event_id bigint PRIMARY KEY, previous_line jsonb, current_line jsonb
);
-- The two inherited readers have drained at this checkpoint. Record the actual cut while writers are fenced.
INSERT INTO broker_published SELECT event_id FROM warehouse_line_events;
INSERT INTO broker_index_receipts SELECT event_id FROM index_line_receipts;
INSERT INTO broker_review_events SELECT event_id,previous_line,current_line FROM warehouse_line_events;
ALTER TABLE warehouse_reviews DROP CONSTRAINT warehouse_reviews_id_fkey,
    ADD FOREIGN KEY(id) REFERENCES broker_review_events(event_id);
ALTER TABLE review_receipts DROP CONSTRAINT review_receipts_id_fkey,
    ADD FOREIGN KEY(id) REFERENCES broker_review_events(event_id);
CREATE OR REPLACE VIEW warehouse_moves AS
SELECT event_id AS id,current_line->>'id' AS line_id,previous_line->>'order_id' AS previous_order_id,
       current_line->>'order_id' AS order_id
FROM broker_review_events WHERE previous_line IS NOT NULL AND current_line IS NOT NULL
  AND previous_line->>'order_id' IS DISTINCT FROM current_line->>'order_id';
COMMIT;
