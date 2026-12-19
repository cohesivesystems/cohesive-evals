-- A failed response alone does not demonstrate that the application reached commit.
CREATE SEQUENCE intake_witness;
CREATE FUNCTION abort_intake() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.sku = 'sample-stock' AND NEW.quantity = 2
       AND EXISTS (SELECT FROM {orders} WHERE {key} = NEW.order_id AND status = 'Submitted')
       AND EXISTS (SELECT FROM {inventory} WHERE sku = NEW.sku AND available = 5)
    THEN
        PERFORM nextval('intake_witness');
        RAISE EXCEPTION 'Injected partner commit failure';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER abort_intake AFTER INSERT ON {reservations}
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION abort_intake();
