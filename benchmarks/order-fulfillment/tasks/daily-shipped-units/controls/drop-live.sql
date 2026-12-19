-- The SDK trigger restricts the schema search path. Qualify the fixture objects
-- so that the control also runs when invoked from inside that trigger.
CREATE SEQUENCE public.live_suppressed;
CREATE FUNCTION skip_live() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (SELECT is_called FROM public.rebuild_entered)
        AND NOT (SELECT is_called FROM public.rebuild_released) THEN
        PERFORM nextval('public.live_suppressed');
        RETURN NULL;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER skip_live BEFORE INSERT ON @receipt
    FOR EACH ROW WHEN (pg_trigger_depth() > 0)
    EXECUTE FUNCTION skip_live();
