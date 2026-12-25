-- A sequence records that the deferred fault actually fired, even after rollback.
CREATE SEQUENCE audit_fault_witness;
CREATE FUNCTION interrupt_cancel() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT FROM orders WHERE id = 'legacy' AND cancelled_remainder = 2)
       AND NEW.sku = 'widget' AND NEW.available = 9 THEN
        PERFORM nextval('audit_fault_witness');
        RAISE EXCEPTION 'Injected commit failure';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER interrupt_cancel AFTER UPDATE ON inventory
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION interrupt_cancel();
