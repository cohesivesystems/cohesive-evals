-- Incorrectly ignore every shipment made before the reporting deployment.
CREATE FUNCTION skip_earlier() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RETURN NULL; END;
$$;
CREATE TRIGGER skip_earlier BEFORE INSERT ON shipment
    FOR EACH ROW WHEN (NEW.shipped_on < shipping_day()) EXECUTE FUNCTION skip_earlier();
