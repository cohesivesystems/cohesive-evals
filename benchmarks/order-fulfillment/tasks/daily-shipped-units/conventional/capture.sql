-- The conventional writer projects confirmed changes into the order row in the same transaction.
-- Recovery inserts an order, and cancellation also decreases the remaining quantity.
CREATE FUNCTION capture_shipment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO shipment VALUES (NEW.id, NEW.remaining, shipping_day(), OLD.remaining - NEW.remaining);
    RETURN NULL;
END;
$$;
CREATE TRIGGER capture_shipment AFTER UPDATE ON orders
    FOR EACH ROW WHEN (NEW.remaining < OLD.remaining AND NEW.status <> 'Cancelled')
    EXECUTE FUNCTION capture_shipment();
