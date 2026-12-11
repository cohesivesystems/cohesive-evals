-- Native SQL control for the added counter. Run in a read-only session.
SELECT CASE
    WHEN a.attnum IS NULL OR a.atttypid <> 'integer'::regtype OR NOT a.attnotnull
        THEN 'postgres.schema.columnMismatch'
    WHEN a.attgenerated <> '' OR pg_get_expr(d.adbin, d.adrelid) IS DISTINCT FROM '0'
        THEN 'postgres.schema.defaultMismatch'
    WHEN NOT EXISTS (
        SELECT FROM pg_constraint c WHERE c.conrelid = a.attrelid AND c.contype = 'c'
          AND c.convalidated AND NOT c.connoinherit
          AND pg_get_expr(c.conbin, c.conrelid) = '(cancelled_units >= 0)'
    ) THEN 'postgres.schema.checkMismatch'
    ELSE 'admitted'
END
FROM (VALUES (to_regclass('public.cohesive_orders'))) AS t(id)
LEFT JOIN pg_attribute a ON a.attrelid = t.id AND a.attname = 'cancelled_units' AND NOT a.attisdropped
LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum;
