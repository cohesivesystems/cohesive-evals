-- Stop both hosts. Run with psql -v ON_ERROR_STOP=1 against the carried database.
-- Pins come from empty installations of the two qualified Lean deployments.
BEGIN;
SET LOCAL lock_timeout = '5s';
LOCK TABLE cohesive.deployment, cohesive.entities, cohesive.invocations, cohesive.receipts
    IN ACCESS EXCLUSIVE MODE;
DO $upgrade$
DECLARE
    prior CONSTANT jsonb := '{
        "model":"60ede61772cb193b8d2bc137214ffa7e04a5864259538cdc760b85ca34526b56",
        "format":3, "partition":"local", "resources":[], "placements":[], "coordinator":"primary"
    }';
    target CONSTANT jsonb := prior || '{
        "model":"dd63e94109c25fcad6d540cf57b13a2df5d838426c0cd563d4ec95350b7f29af"
    }'::jsonb;
    installed jsonb;
BEGIN
    SELECT pin INTO STRICT installed FROM cohesive.deployment;
    IF installed IS DISTINCT FROM prior AND installed IS DISTINCT FROM target THEN
        RAISE EXCEPTION 'remainder.unexpectedDeployment';
    END IF;
    IF EXISTS (SELECT FROM cohesive.invocations WHERE outcome IS NULL) THEN
        RAISE EXCEPTION 'remainder.pendingWork';
    END IF;
    -- Revision 7 excludes Cancelling. Never guess an outcome for an in-flight order.
    IF EXISTS (
        SELECT FROM cohesive.entities WHERE root = 'example/order' AND (
            route IS DISTINCT FROM ARRAY['local'] OR body->>'partition' IS DISTINCT FROM 'local'
            OR body->>'id' IS DISTINCT FROM key
            OR coalesce(body->>'status','') NOT IN ('Draft','Submitted','Packed','Shipped','Cancelled')
            OR jsonb_typeof(body->'held') IS DISTINCT FROM 'boolean'
            OR jsonb_typeof(body->'remaining') IS DISTINCT FROM 'number'
            OR jsonb_typeof(body->'released') IS DISTINCT FROM 'number'
            OR (body->>'remaining') !~ '^(0|[1-9][0-9]*)$'
            OR (body->>'released') !~ '^(0|[1-9][0-9]*)$'
            OR (body->>'remaining')::numeric > 2147483647
            OR (body->>'released')::numeric > (body->>'remaining')::numeric
            OR (body->>'held' = 'false' AND body->>'released' <> '0')
            OR (installed = prior AND (body ? 'cancelledQuantity' OR
                (body->>'status' = 'Shipped') IS DISTINCT FROM (body->>'remaining' = '0')))
            OR (installed = target AND (
                jsonb_typeof(body->'cancelledQuantity') IS DISTINCT FROM 'number'
                OR (body->>'cancelledQuantity') !~ '^(0|[1-9][0-9]*)$'
                OR (body->>'cancelledQuantity')::numeric > 2147483647
                OR (body->>'cancelledQuantity' <> '0' AND
                    (body->>'status' <> 'Cancelled' OR body->>'remaining' <> '0'))))
        )
    ) THEN
        RAISE EXCEPTION 'remainder.unexpectedOrder';
    END IF;
    IF installed = prior THEN
        UPDATE cohesive.entities SET body = body || '{"cancelledQuantity":0}'::jsonb,
            version = version + 1 WHERE root = 'example/order';
        UPDATE cohesive.deployment SET pin = target;
    END IF;
END
$upgrade$;
COMMIT;
