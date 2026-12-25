CREATE TABLE IF NOT EXISTS partner_reservations (
    order_id text COLLATE "C" PRIMARY KEY,
    sku bytea NOT NULL CHECK(octet_length(sku)>0),
    quantity integer NOT NULL CHECK(quantity>0),
    provider_key text NOT NULL UNIQUE,
    provider_reference text
);
CREATE INDEX IF NOT EXISTS partner_reservations_pending_idx ON partner_reservations(order_id)
    WHERE provider_reference IS NULL;
