-- A nontransactional witness distinguishes an injected commit fault from an unrelated 500.
CREATE SEQUENCE shipment_aborted;
CREATE FUNCTION fail_dispatch() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM nextval('shipment_aborted');
    RAISE EXCEPTION 'Injected dispatch fault';
END;
$$;
CREATE CONSTRAINT TRIGGER fail_dispatch AFTER INSERT ON shipment
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fail_dispatch();
