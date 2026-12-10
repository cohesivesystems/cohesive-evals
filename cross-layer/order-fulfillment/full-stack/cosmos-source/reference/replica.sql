BEGIN;
-- The external writer now commits the source and event together in Cosmos.
DROP TRIGGER pick_line_change ON picking_line;
CREATE TABLE cosmos_relay_position(singleton boolean PRIMARY KEY CHECK(singleton), continuation text NOT NULL);
COMMIT;
