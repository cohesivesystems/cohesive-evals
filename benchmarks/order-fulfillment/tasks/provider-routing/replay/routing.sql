-- Upgrade a quiesced v1 host. Every existing reservation used the same North account.
BEGIN;
ALTER TABLE partner_reservations
    ADD COLUMN IF NOT EXISTS partition_key text CHECK (partition_key = 'local'),
    ADD COLUMN IF NOT EXISTS observation_version bigint NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS next_attempt timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN IF NOT EXISTS delivery_key text,
    ADD COLUMN IF NOT EXISTS delivery_attempts integer NOT NULL DEFAULT 0;

-- A NULL partition identifies only unmigrated v1 rows. Preserve the entire original wire key.
UPDATE partner_reservations
SET partition_key = 'local', provider_key = 'route1:North:north-v1:' || provider_key,
    observation_version = CASE WHEN provider_reference IS NULL THEN 0 ELSE 1 END,
    provider_reference = COALESCE(provider_reference, '')
WHERE partition_key IS NULL;
ALTER TABLE partner_reservations ALTER COLUMN partition_key SET NOT NULL,
    ALTER COLUMN provider_reference SET NOT NULL;
-- The mapped create-if-absent targets (partition_key, order_id). A second order-only
-- arbiter can raise 23505 during a race. The fixed partition retains global uniqueness.
DO $upgrade$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint
               WHERE conrelid = 'partner_reservations'::regclass
                 AND conname = 'partner_reservations_pkey' AND cardinality(conkey) = 1) THEN
        ALTER TABLE partner_reservations DROP CONSTRAINT partner_reservations_pkey,
            ADD CONSTRAINT partner_reservations_pkey PRIMARY KEY (partition_key, order_id);
    END IF;
END $upgrade$;
CREATE INDEX IF NOT EXISTS partner_reservations_due ON partner_reservations(partition_key, next_attempt, order_id)
    WHERE provider_reference = '';
COMMIT;
