-- Offline upgrade between the two qualified PostgreSQL deployments.
-- Stop all writers first. The old dispatcher must drain pending requests,
-- since their recorded transition decisions belong to the original model.
BEGIN;
SET LOCAL lock_timeout = '5s';
LOCK TABLE cohesive.deployment, cohesive.entities, cohesive.invocations, cohesive.receipts
    IN ACCESS EXCLUSIVE MODE;

DO $upgrade$
DECLARE
    -- Full pins observed by initializing each verified deployment on an empty store.
    prior CONSTANT jsonb := '{
        "model":"cb2ac48c881a2344f2ac5b008f31b0ff3068420b9071e9835bd81cb16c692e19",
        "format":2, "journal":"serial-observations/1", "capacity":1000,
        "partition":"local", "resources":[], "placements":[], "coordinator":"primary"
    }';
    target CONSTANT jsonb := prior || '{
        "model":"46b536098406d43ba70a65f0e3701856a82a4b321692f9eca8ef050aeed09dd0"
    }'::jsonb;
    installed jsonb;
BEGIN
    SELECT pin INTO STRICT installed FROM cohesive.deployment;
    IF installed = target THEN
        -- A retry after real shipments must leave allowances and versions untouched.
        RETURN;
    END IF;
    IF installed IS DISTINCT FROM prior THEN
        RAISE EXCEPTION 'release.upgrade.unexpectedDeployment';
    END IF;
    IF EXISTS (SELECT FROM cohesive.invocations WHERE NOT failed AND outcome IS NULL) THEN
        RAISE EXCEPTION 'release.upgrade.pendingWork';
    END IF;
    IF EXISTS (
        SELECT FROM cohesive.entities
        WHERE root = 'example/order' AND (
            body ? 'released'
            OR jsonb_typeof(body->'id') IS DISTINCT FROM 'string'
            OR body->>'id' IS DISTINCT FROM key
            OR coalesce(body->>'status', '') NOT IN
                ('Draft','Submitted','Packed','Shipped','Cancelled','Cancelling')
            OR body->>'partition' IS DISTINCT FROM prior->>'partition'
            OR jsonb_typeof(body->'held') IS DISTINCT FROM 'boolean'
            OR jsonb_typeof(body->'remaining') IS DISTINCT FROM 'number'
            OR (body->>'remaining') !~ '^(0|[1-9][0-9]*)$'
            OR (body->>'remaining')::numeric > 2147483647
            OR (body->>'status' = 'Shipped') IS DISTINCT FROM (body->>'remaining' = '0')
        )
    ) THEN
        RAISE EXCEPTION 'release.upgrade.unexpectedOrder';
    END IF;

    UPDATE cohesive.entities
       SET body = body || '{"released":0}'::jsonb, version = version + 1
     WHERE root = 'example/order';
    UPDATE cohesive.deployment SET pin = target;
END
$upgrade$;
COMMIT;
