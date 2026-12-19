-- Both inherited layouts have an immutable order key and exactly one warehouse.
-- The runner substitutes identifiers from a fixed table of physical bindings.
BEGIN;
LOCK TABLE @orders IN ACCESS EXCLUSIVE MODE;

CREATE TABLE order_recovery (
    subject text COLLATE "C" NOT NULL,
    position bigint NOT NULL CHECK (position > 0),
    image jsonb NOT NULL,
    PRIMARY KEY (subject, position),
    CHECK ((image ->> '@id') IS NOT DISTINCT FROM subject)
);

@guard

-- Cutover runs once, while the old rows are still authoritative.
INSERT INTO order_recovery SELECT o.@id, 1, to_jsonb(o) FROM @orders o;

CREATE FUNCTION retain_order() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    head order_recovery%ROWTYPE;
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO order_recovery VALUES (NEW.@id, 1, to_jsonb(NEW));
        RETURN NULL;
    END IF;
    -- The updating command already holds the subject row lock. A stale or
    -- re-keyed projection must never supply a new authoritative value.
    SELECT * INTO head FROM order_recovery WHERE subject = OLD.@id ORDER BY position DESC LIMIT 1;
    IF NEW.@id <> OLD.@id OR head.image IS DISTINCT FROM to_jsonb(OLD) THEN
        RAISE EXCEPTION 'Stale order projection';
    END IF;
    IF head.image IS DISTINCT FROM to_jsonb(NEW) THEN
        @record
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER retain_order AFTER INSERT OR UPDATE ON @orders
FOR EACH ROW EXECUTE FUNCTION retain_order();

-- An offline operator owns both tables. Suspend only the two capture triggers
-- during projection repair. DDL and all repaired rows roll back together.
CREATE FUNCTION repair_orders(ids text[]) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    target text;
    last_position bigint;
    recovered jsonb;
    part order_recovery%ROWTYPE;
BEGIN
    LOCK TABLE @orders IN ACCESS EXCLUSIVE MODE;
    LOCK TABLE order_recovery IN SHARE MODE;
    IF ids IS NULL OR array_position(ids, NULL) IS NOT NULL THEN
        RAISE EXCEPTION 'Expected order identities';
    END IF;
    IF NOT EXISTS (SELECT FROM unnest(ids) i WHERE NOT EXISTS
        (SELECT FROM @orders WHERE @id = i)) THEN
        RETURN;
    END IF;
    IF (SELECT count(*) FROM pg_trigger WHERE tgrelid = '@orders'::regclass
        AND tgname IN ('@audit', 'retain_order') AND tgenabled = 'O') <> 2 THEN
        RAISE EXCEPTION 'Unexpected order capture configuration';
    END IF;
    ALTER TABLE @orders DISABLE TRIGGER @audit;
    ALTER TABLE @orders DISABLE TRIGGER retain_order;
    FOREACH target IN ARRAY ids LOOP
        CONTINUE WHEN EXISTS (SELECT FROM @orders WHERE @id = target);
        last_position := 0;
        FOR part IN SELECT * FROM order_recovery WHERE subject = target ORDER BY position LOOP
            IF part.position <> last_position + 1 THEN
                RAISE EXCEPTION 'Incomplete order stream';
            END IF;
            recovered := part.image;
            last_position := part.position;
        END LOOP;
        IF last_position = 0 THEN
            RAISE EXCEPTION 'Missing order baseline';
        END IF;
        INSERT INTO @orders SELECT * FROM jsonb_populate_record(NULL::@orders, recovered);
    END LOOP;
    ALTER TABLE @orders ENABLE TRIGGER retain_order;
    ALTER TABLE @orders ENABLE TRIGGER @audit;
END;
$$;
COMMIT;
