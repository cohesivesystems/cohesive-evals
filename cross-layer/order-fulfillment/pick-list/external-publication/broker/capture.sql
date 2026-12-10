-- Source-side installation at the handoff from the initial subscriber snapshots.
CREATE TABLE warehouse_events (
    ordinal bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id uuid UNIQUE NOT NULL DEFAULT gen_random_uuid(),
    body jsonb NOT NULL, published boolean NOT NULL DEFAULT false
);
CREATE INDEX warehouse_pending ON warehouse_events(ordinal) WHERE NOT published;
-- Keep the broker contract independent of physical table and column names.
CREATE FUNCTION warehouse_line_image(row_data jsonb, id_field text) RETURNS jsonb
LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT jsonb_build_object('id', row_data->>id_field, 'orderId', row_data->>'order_id',
        'sku', row_data->>'sku', 'quantity', row_data->'quantity')
    WHERE coalesce(row_data->>'partition_key','local')='local'
$$;
CREATE FUNCTION record_warehouse_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    prior jsonb := public.warehouse_line_image(to_jsonb(OLD),TG_ARGV[0]);
    following jsonb := public.warehouse_line_image(to_jsonb(NEW),TG_ARGV[0]);
BEGIN
    IF prior IS NOT NULL OR following IS NOT NULL THEN
        INSERT INTO public.warehouse_events(body)
        VALUES (jsonb_build_object('kind','line','before',prior,'after',following));
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER warehouse_event AFTER INSERT OR UPDATE OR DELETE ON :"lines"
FOR EACH ROW EXECUTE FUNCTION record_warehouse_line(:'line_id');
