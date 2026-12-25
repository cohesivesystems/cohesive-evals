-- Install once during the reporting cutover with order writers drained.
-- An order's remaining quantity strictly decreases on each shipment in H2.
CREATE TABLE shipment (
    order_id text COLLATE "C" NOT NULL,
    remaining int NOT NULL CHECK (remaining >= 0),
    shipped_on date NOT NULL,
    units int NOT NULL CHECK (units > 0),
    PRIMARY KEY (order_id, remaining)
);

-- Only these two tables are disposable. A live insert and a rebuild use the
-- same receipt, so even overlapping work can only increment a day once.
CREATE TABLE applied_shipment (
    order_id text COLLATE "C" NOT NULL,
    remaining int NOT NULL,
    PRIMARY KEY (order_id, remaining),
    FOREIGN KEY (order_id, remaining) REFERENCES shipment
);
CREATE TABLE daily_shipped (day date PRIMARY KEY, units bigint NOT NULL);

CREATE FUNCTION add_daily_units() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO daily_shipped
    SELECT shipped_on, units FROM shipment
    WHERE order_id = NEW.order_id AND remaining = NEW.remaining
    ON CONFLICT (day) DO UPDATE SET units = daily_shipped.units + excluded.units;
    RETURN NULL;
END;
$$;
CREATE TRIGGER total_shipment AFTER INSERT ON applied_shipment
    FOR EACH ROW EXECUTE FUNCTION add_daily_units();

CREATE FUNCTION include_shipment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO applied_shipment VALUES (NEW.order_id, NEW.remaining) ON CONFLICT DO NOTHING;
    RETURN NULL;
END;
$$;
CREATE TRIGGER account_shipment AFTER INSERT ON shipment
    FOR EACH ROW EXECUTE FUNCTION include_shipment();

CREATE FUNCTION shipping_clock() RETURNS timestamptz LANGUAGE sql STABLE AS $$
    SELECT statement_timestamp()
$$;

CREATE FUNCTION shipping_day() RETURNS date LANGUAGE sql STABLE AS $$
    SELECT (shipping_clock() AT TIME ZONE 'UTC')::date
$$;
