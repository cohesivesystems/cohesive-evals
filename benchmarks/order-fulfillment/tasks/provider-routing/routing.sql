-- Every pre-rollout reservation belongs to North, including unfinished work.
BEGIN;
ALTER TABLE partner_reservations ADD COLUMN IF NOT EXISTS provider text NOT NULL
    DEFAULT 'North' CHECK (provider IN ('North', 'South'));
ALTER TABLE partner_reservations ALTER COLUMN provider DROP DEFAULT;
COMMIT;
