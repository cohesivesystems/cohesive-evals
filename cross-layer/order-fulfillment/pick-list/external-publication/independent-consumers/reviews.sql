-- Executed on the workflow subscriber, never in the source writer's transaction.
CREATE TABLE fulfillment_review (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reservation_id text NOT NULL, old_order text NOT NULL, new_order text NOT NULL
);
CREATE FUNCTION review_reassignment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO public.fulfillment_review(reservation_id, old_order, new_order)
    VALUES (to_jsonb(NEW)->>TG_ARGV[0], OLD.order_id, NEW.order_id);
    RETURN NULL;
END $$;

CREATE TRIGGER review_move AFTER UPDATE ON :"lines"
FOR EACH ROW WHEN (OLD.order_id IS DISTINCT FROM NEW.order_id)
EXECUTE FUNCTION review_reassignment(:'line_id');
ALTER TABLE :"lines" ENABLE REPLICA TRIGGER review_move;
