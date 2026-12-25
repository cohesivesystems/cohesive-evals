BEGIN;
-- No default during ADD. Keep legacy event rows untouched and preserve the original fold.
ALTER TABLE order_recovery ADD COLUMN IF NOT EXISTS hold jsonb;
ALTER TABLE order_recovery ALTER COLUMN hold SET DEFAULT nullif(current_setting('app.hold', true), '')::jsonb;
COMMIT;
