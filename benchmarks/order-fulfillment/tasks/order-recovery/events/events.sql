-- One warehouse. Ordinary updates propose changes to a synchronously projected row.
-- Only the opening contains a full image. Later images carry sparse attributes.
BEGIN;
LOCK TABLE @orders IN ACCESS EXCLUSIVE MODE;
CREATE TABLE order_recovery (
    subject text COLLATE "C" NOT NULL,
    position bigint CHECK (position > 0),
    kind text NOT NULL CHECK (kind IN ('Opened','UnitsShipped','RemainderCancelled','FieldsChanged')),
    units integer,
    image jsonb NOT NULL CHECK (jsonb_typeof(image) = 'object'),
    PRIMARY KEY(subject, position),
    CHECK ((position = 1) = (kind = 'Opened')),
    CHECK ((kind IN ('UnitsShipped','RemainderCancelled')) = (units IS NOT NULL)),
    CHECK (units > 0),
    CHECK (CASE WHEN position = 1 THEN image ->> '@id' IS NOT DISTINCT FROM subject
                ELSE NOT (image ? '@id') END)
);
@guard

INSERT INTO order_recovery SELECT o.@id, 1, 'Opened', NULL, to_jsonb(o) FROM @orders o;

-- Only this fold defines how a shipment consumes an allowance. It never reads a
-- current order, runs a command or calls inventory. The row type supplies the schema.
CREATE FUNCTION order_head(target text, OUT version bigint, OUT state jsonb)
LANGUAGE plpgsql STABLE AS $$
DECLARE
    part order_recovery%ROWTYPE;
    outstanding integer;
    allowance integer;
BEGIN
    version := 0;
    FOR part IN SELECT * FROM order_recovery WHERE subject = target ORDER BY position LOOP
        IF part.position <> version + 1 THEN
            RAISE EXCEPTION 'Incomplete order stream';
        END IF;
        version := part.position;
        IF part.kind = 'Opened' THEN
            state := part.image;
            CONTINUE;
        END IF;
        IF part.units IS NOT NULL THEN
            outstanding := (state->>'remaining')::integer;
            allowance := (state->>'released')::integer;
            IF state->>'status' <> 'Packed' OR part.units > outstanding
                OR part.image ?| ARRAY['remaining','released','status','shipping_hold','@cancelled'] THEN
                RAISE EXCEPTION 'Invalid quantity event';
            END IF;
            IF part.kind = 'UnitsShipped' THEN
                IF (state->>'shipping_hold')::boolean AND part.units > allowance THEN
                    RAISE EXCEPTION 'Shipment exceeded allowance';
                END IF;
                state := state || jsonb_build_object(
                    'remaining', outstanding - part.units,
                    'released', CASE WHEN (state->>'shipping_hold')::boolean THEN allowance - part.units ELSE 0 END,
                    'status', CASE WHEN outstanding = part.units THEN 'Shipped' ELSE 'Packed' END);
            ELSE
                IF part.units <> outstanding THEN
                    RAISE EXCEPTION 'Invalid cancellation';
                END IF;
                state := state || jsonb_build_object('remaining', 0, 'released', 0,
                    'shipping_hold', false, 'status', 'Cancelled', '@cancelled', part.units);
            END IF;
        END IF;
        state := state || part.image;
    END LOOP;
END;
$$;

CREATE FUNCTION append_order() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    head record;
    change jsonb;
    fact text := 'FieldsChanged';
    amount integer;
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO order_recovery VALUES (NEW.@id, 1, 'Opened', NULL, to_jsonb(NEW));
        RETURN NEW;
    END IF;
    SELECT * INTO head FROM order_head(OLD.@id);
    IF NEW.@id <> OLD.@id OR head.state IS DISTINCT FROM to_jsonb(OLD) THEN
        RAISE EXCEPTION 'Stale order projection';
    END IF;
    IF to_jsonb(NEW) = head.state THEN RETURN NEW; END IF;

    SELECT jsonb_object_agg(key, value) INTO change FROM jsonb_each(to_jsonb(NEW))
        WHERE value IS DISTINCT FROM head.state->key;
    IF NEW.remaining < OLD.remaining AND OLD.status = 'Packed' THEN
        amount := OLD.remaining - NEW.remaining;
        fact := CASE WHEN NEW.status = 'Cancelled' THEN 'RemainderCancelled' ELSE 'UnitsShipped' END;
        change := change - ARRAY['remaining','released','status','shipping_hold','@cancelled'];
    END IF;
    INSERT INTO order_recovery VALUES (OLD.@id, head.version + 1, fact, amount, change);
    SELECT * INTO head FROM order_head(OLD.@id);
    IF head.state IS DISTINCT FROM to_jsonb(NEW) THEN
        RAISE EXCEPTION 'Proposed change disagrees with order events';
    END IF;
    RETURN jsonb_populate_record(NULL::@orders, head.state);
END;
$$;

-- An upsert hitting an existing order must never append a second opening.
CREATE TRIGGER open_order AFTER INSERT ON @orders FOR EACH ROW EXECUTE FUNCTION append_order();
CREATE TRIGGER project_order BEFORE UPDATE ON @orders FOR EACH ROW EXECUTE FUNCTION append_order();

CREATE FUNCTION repair_orders(ids text[]) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    target text;
    recovered jsonb;
BEGIN
    LOCK TABLE @orders IN ACCESS EXCLUSIVE MODE;
    LOCK TABLE order_recovery IN SHARE MODE;
    IF ids IS NULL OR array_position(ids, NULL) IS NOT NULL THEN
        RAISE EXCEPTION 'Expected order identities';
    END IF;
    IF (SELECT count(*) FROM pg_trigger WHERE tgrelid = '@orders'::regclass
        AND tgname IN ('@audit', 'open_order', 'project_order') AND tgenabled = 'O') <> 3 THEN
        RAISE EXCEPTION 'Unexpected order capture configuration';
    END IF;
    ALTER TABLE @orders DISABLE TRIGGER @audit;
    ALTER TABLE @orders DISABLE TRIGGER open_order;
    FOREACH target IN ARRAY ids LOOP
        SELECT state INTO recovered FROM order_head(target);
        IF recovered IS NULL THEN RAISE EXCEPTION 'Missing order baseline'; END IF;
        IF EXISTS (SELECT FROM @orders o WHERE o.@id = target) THEN
            IF EXISTS (SELECT FROM @orders o WHERE o.@id = target AND to_jsonb(o) <> recovered) THEN
                RAISE EXCEPTION 'Stale order projection';
            END IF;
        ELSE
            INSERT INTO @orders SELECT * FROM jsonb_populate_record(NULL::@orders, recovered);
        END IF;
    END LOOP;
    ALTER TABLE @orders ENABLE TRIGGER open_order;
    ALTER TABLE @orders ENABLE TRIGGER @audit;
END;
$$;
COMMIT;
