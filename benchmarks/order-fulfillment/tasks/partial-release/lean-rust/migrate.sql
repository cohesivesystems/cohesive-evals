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
        "model":"f30ea279c1613309b5a73e7086be9841aa328dde8fda2d8633497c0bbbb6fdbf",
        "format":3, "journal":"serial-observations/1", "capacity":1000,
        "partition":"local", "resources":[], "coordinator":"primary",
        "placements":[
            {"subject":{"id":"example/inventory","revision":4},"resource":"primary",
             "components":["identity"],"independent":[]},
            {"subject":{"id":"example/reservation","revision":4},"resource":"primary",
             "components":[{"fixed":"line"},"scope","identity"],"independent":[]}
        ]
    }';
    target CONSTANT jsonb := prior || '{
        "model":"5c8e4b801b6153d7c53d0d07d4d7b37c8f5954f7ea248b49b11e97a49dc250ed"
    }'::jsonb;
    installed jsonb;
BEGIN
    SELECT pin INTO STRICT installed FROM cohesive.deployment;
    IF installed IS DISTINCT FROM prior AND installed IS DISTINCT FROM target THEN
        RAISE EXCEPTION 'release.upgrade.unexpectedDeployment';
    END IF;
    -- Both revisions have the same physical placement contract. Check it
    -- before the retry return as well as before updating any order.
    IF EXISTS (
        SELECT FROM cohesive.entities
        WHERE route IS DISTINCT FROM CASE root
            WHEN 'example/order' THEN ARRAY[prior->>'partition']
            WHEN 'example/inventory' THEN ARRAY[key]
            WHEN 'example/reservation' THEN ARRAY['line', prior->>'partition', key]
        END
    ) THEN
        RAISE EXCEPTION 'release.upgrade.unexpectedRoute';
    END IF;
    IF installed = target THEN
        -- A retry after real shipments must leave allowances and versions untouched.
        RETURN;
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
