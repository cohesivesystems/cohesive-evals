-- Withhold pre-upgrade contributions during a complete SDK rebuild.
CREATE FUNCTION skip_earlier() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RETURN NULL; END;
$$;
CREATE TRIGGER skip_earlier BEFORE INSERT ON @receipt
    FOR EACH ROW WHEN (NEW.day < (shipping_clock() AT TIME ZONE 'UTC')::date)
    EXECUTE FUNCTION skip_earlier();
