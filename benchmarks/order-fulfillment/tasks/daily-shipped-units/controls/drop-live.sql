-- A defective rebuild suppresses the live path until the backfill finishes.
CREATE FUNCTION skip_live() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF to_regclass('rebuild_entered') IS NOT NULL THEN
        IF (SELECT is_called FROM rebuild_entered) AND NOT (SELECT is_called FROM rebuild_released)
            THEN RETURN NULL; END IF;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER skip_live BEFORE INSERT ON applied_shipment
    FOR EACH ROW WHEN (current_setting('application_name') <> 'daily-rebuild')
    EXECUTE FUNCTION skip_live();
