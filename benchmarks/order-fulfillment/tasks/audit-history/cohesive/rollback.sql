-- Require both writes before aborting the transaction at commit.
CREATE SEQUENCE audit_fault_witness;
CREATE FUNCTION interrupt_cancel() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT FROM cohesive_orders WHERE partition_key = 'local'
               AND order_id = 'legacy' AND cancelled_units = 2)
       AND NEW.partition_key = 'local' AND NEW.sku = 'widget' AND NEW.available = 9 THEN
        PERFORM nextval('audit_fault_witness');
        RAISE EXCEPTION 'Injected commit failure';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER interrupt_cancel AFTER UPDATE ON cohesive_inventory
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION interrupt_cancel();
