-- A committed non-null value is its own checkpoint. Retry skipped rows in later batches.
CREATE OR REPLACE PROCEDURE fill_quantities(batches integer) LANGUAGE plpgsql AS $$
BEGIN
    FOR i IN 1..batches LOOP
        WITH pending AS (
            SELECT id FROM picking_line WHERE quantity_milli IS NULL
            ORDER BY id LIMIT 512 FOR UPDATE SKIP LOCKED
        )
        UPDATE picking_line l SET quantity_milli = l.quantity::bigint * 1000
        FROM pending p WHERE l.id = p.id AND l.quantity_milli IS NULL;
        IF NOT FOUND THEN
            WITH pending AS (
                SELECT location, sku FROM picking_stock WHERE units_milli IS NULL
                ORDER BY location, sku LIMIT 512 FOR UPDATE SKIP LOCKED
            )
            UPDATE picking_stock s SET units_milli = s.units::bigint * 1000
            FROM pending p WHERE s.location = p.location AND s.sku = p.sku AND s.units_milli IS NULL;
            IF NOT FOUND THEN RETURN; END IF;
        END IF;
        COMMIT;
    END LOOP;
END $$;
