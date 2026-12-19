-- A volatile trigger takes a fresh snapshot on each poll. Only the maintenance
-- session waits, after its INSERT SELECT has acquired a statement snapshot.
CREATE SEQUENCE rebuild_entered;
CREATE SEQUENCE rebuild_released;
CREATE FUNCTION pause_rebuild() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE deadline timestamptz := clock_timestamp() + interval '20 seconds';
BEGIN
    PERFORM nextval('rebuild_entered');
    WHILE NOT (SELECT is_called FROM rebuild_released) LOOP
        IF clock_timestamp() > deadline THEN RAISE EXCEPTION 'Rebuild gate timed out'; END IF;
        PERFORM pg_sleep(0.02);
    END LOOP;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pause_rebuild BEFORE INSERT ON applied_shipment
    FOR EACH ROW WHEN (current_setting('application_name') = 'daily-rebuild')
    EXECUTE FUNCTION pause_rebuild();
