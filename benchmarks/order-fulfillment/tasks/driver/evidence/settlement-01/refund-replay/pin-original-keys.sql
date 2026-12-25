WITH candidates AS MATERIALIZED (
    SELECT e."order_id" AS subject, CASE (CASE WHEN e."capture_reference" = '' THEN 0 WHEN e."refund_requested" AND e."capture_reference" <> '' AND e."refund_reference" = '' THEN 1 END) WHEN 0 THEN e."capture_key" WHEN 1 THEN e."refund_key" END AS original_key
    FROM "public"."cohesive_payment_settlements" AS e
    WHERE e."partition_key" = $1 AND e.delivery_key IS NULL AND ((e."capture_reference" = '') OR (e."refund_requested" AND e."capture_reference" <> '' AND e."refund_reference" = ''))
    FOR UPDATE
), missing AS (
    SELECT count(*) AS missing_keys FROM candidates
    WHERE original_key IS NULL OR btrim(original_key) = ''
), pinned AS (
    UPDATE "public"."cohesive_payment_settlements" AS e SET delivery_key = c.original_key
    FROM candidates AS c
    WHERE e."partition_key" = $1 AND e."order_id" = c.subject AND e.delivery_key IS NULL
        AND (SELECT missing_keys FROM missing) = 0
    RETURNING 1
)
SELECT missing_keys, (SELECT count(*) FROM pinned) AS pinned_rows FROM missing
