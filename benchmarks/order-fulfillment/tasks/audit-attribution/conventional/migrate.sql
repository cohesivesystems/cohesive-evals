BEGIN;
-- The previous history remains unattributed. Only new rows receive the local transaction's action.
ALTER TABLE order_history ADD COLUMN IF NOT EXISTS attribution jsonb;
ALTER TABLE order_history ALTER COLUMN attribution SET DEFAULT nullif(current_setting('app.action', true), '')::jsonb;

CREATE TABLE IF NOT EXISTS stock_activity (
    position bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sku text COLLATE "C" NOT NULL REFERENCES inventory(sku),
    before_units integer NOT NULL,
    after_units integer NOT NULL,
    attribution jsonb DEFAULT nullif(current_setting('app.action', true), '')::jsonb
);
CREATE INDEX IF NOT EXISTS stock_activity_subject ON stock_activity(sku, position);
CREATE OR REPLACE FUNCTION stock_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO stock_activity(sku, before_units, after_units) VALUES (NEW.sku, OLD.available, NEW.available);
    RETURN NULL;
END;
$$;
CREATE OR REPLACE TRIGGER capture_stock_change AFTER UPDATE ON inventory
    FOR EACH ROW WHEN (OLD.available IS DISTINCT FROM NEW.available) EXECUTE FUNCTION stock_change();
COMMIT;
