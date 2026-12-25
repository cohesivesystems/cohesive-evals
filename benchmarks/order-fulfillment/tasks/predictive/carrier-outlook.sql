CREATE TABLE carrier_outlook (
    order_id text NOT NULL, revision integer NOT NULL CHECK(revision>0),
    observed_at timestamptz NOT NULL, cutoff_at timestamptz NOT NULL, remaining_units integer NOT NULL CHECK(remaining_units>=0),
    held boolean NOT NULL, released_units integer NOT NULL CHECK(released_units>=0),
    priority integer NOT NULL, PRIMARY KEY(order_id,revision)
);
