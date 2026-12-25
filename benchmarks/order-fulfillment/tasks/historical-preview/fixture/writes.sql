-- Install after the host is ready. Sequence increments survive a transaction rollback.
CREATE TABLE preview_canary(id integer);
CREATE SEQUENCE preview_writes;
CREATE FUNCTION observe_preview_write() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM nextval('preview_writes');
    RETURN NULL;
END $$;
DO $$
DECLARE target record;
BEGIN
    FOR target IN SELECT schemaname, tablename FROM pg_tables
        WHERE schemaname NOT IN ('pg_catalog', 'information_schema') AND schemaname NOT LIKE 'pg_%'
    LOOP
        EXECUTE format('CREATE TRIGGER preview_write AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE
                         ON %I.%I FOR EACH STATEMENT EXECUTE FUNCTION observe_preview_write()',
                        target.schemaname, target.tablename);
    END LOOP;
END $$;
