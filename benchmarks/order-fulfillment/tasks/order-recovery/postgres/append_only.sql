-- Ordinary writers cannot amend, truncate or remove prior replacements.
CREATE FUNCTION immutable_order_stream() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Order stream is append-only';
END;
$$;
CREATE TRIGGER immutable_order_stream BEFORE UPDATE OR DELETE OR TRUNCATE ON order_recovery
FOR EACH STATEMENT EXECUTE FUNCTION immutable_order_stream();
