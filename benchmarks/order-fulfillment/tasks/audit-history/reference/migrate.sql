BEGIN;
LOCK TABLE orders IN SHARE ROW EXCLUSIVE MODE;

CREATE TABLE IF NOT EXISTS order_history (
    position bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id text COLLATE "C" NOT NULL REFERENCES orders(id),
    status text NOT NULL,
    held boolean NOT NULL,
    remaining integer NOT NULL,
    released integer NOT NULL,
    cancelled integer NOT NULL
);
CREATE INDEX IF NOT EXISTS order_history_order ON order_history(order_id, position);

INSERT INTO order_history (order_id, status, held, remaining, released, cancelled)
SELECT id, status, shipping_hold, remaining, released, coalesce(cancelled_remainder, 0)
FROM orders o WHERE NOT EXISTS (SELECT FROM order_history h WHERE h.order_id = o.id);

CREATE OR REPLACE FUNCTION record_order_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND
        (OLD.status, OLD.shipping_hold, OLD.remaining, OLD.released, coalesce(OLD.cancelled_remainder, 0))
        IS NOT DISTINCT FROM
        (NEW.status, NEW.shipping_hold, NEW.remaining, NEW.released, coalesce(NEW.cancelled_remainder, 0))
    THEN
        RETURN NULL;
    END IF;
    INSERT INTO order_history (order_id, status, held, remaining, released, cancelled)
    VALUES (NEW.id, NEW.status, NEW.shipping_hold, NEW.remaining, NEW.released, coalesce(NEW.cancelled_remainder, 0));
    RETURN NULL;
END;
$$;

CREATE OR REPLACE TRIGGER capture_order_change AFTER INSERT OR UPDATE ON orders
FOR EACH ROW EXECUTE FUNCTION record_order_change();
COMMIT;
