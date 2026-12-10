CREATE TABLE report_warehouse(site text PRIMARY KEY, time_zone text NOT NULL);
CREATE TABLE report_manifest(order_id text PRIMARY KEY, site text NOT NULL REFERENCES report_warehouse,
    quantity integer NOT NULL CHECK(quantity>0), created_at timestamptz NOT NULL, promised_at timestamptz NOT NULL,
    CHECK(created_at <= promised_at));
CREATE TABLE report_delivery(delivery_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id text NOT NULL, order_id text NOT NULL REFERENCES report_manifest, kind text NOT NULL
    CHECK(kind IN ('ship','hold','release')), units integer NOT NULL CHECK(units>0), effective_at timestamptz NOT NULL);
