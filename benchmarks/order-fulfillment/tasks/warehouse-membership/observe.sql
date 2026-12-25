-- Only committed intent changes enter this private log. Never infer a caller from a delivery.
CREATE TABLE admissions (id serial, actor text, site text, operation text, revision bigint,
                         subject text, intent text);
CREATE FUNCTION observe_admission() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' OR (NEW.replacement_key <> '' AND NEW.replacement_key <> OLD.replacement_key) THEN
        INSERT INTO admissions(actor, site, operation, revision, subject, intent)
        VALUES (current_setting('cohesive.actor', true), NEW.partition_key,
                current_setting('cohesive.operation', true),
                nullif(current_setting('cohesive.membership_revision', true),'')::bigint,
                NEW.order_id, CASE WHEN TG_OP = 'INSERT' THEN NEW.provider_key::text ELSE NEW.replacement_key END);
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER observe AFTER INSERT OR UPDATE ON cohesive_partner_reservations
FOR EACH ROW EXECUTE FUNCTION observe_admission();
