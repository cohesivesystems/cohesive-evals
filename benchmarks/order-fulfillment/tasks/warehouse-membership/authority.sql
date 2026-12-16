CREATE SCHEMA IF NOT EXISTS cohesive_identity;
CREATE SEQUENCE IF NOT EXISTS cohesive_identity.revision AS bigint NO CYCLE;
CREATE TABLE IF NOT EXISTS cohesive_identity.membership (
    actor text COLLATE "C" NOT NULL,
    scope_kind text COLLATE "C" NOT NULL,
    scope_id text COLLATE "C" NOT NULL,
    active boolean NOT NULL DEFAULT true,
    capabilities text[] NOT NULL CHECK (array_position(capabilities, NULL) IS NULL),
    revision bigint NOT NULL,
    PRIMARY KEY (actor, scope_kind, scope_id)
);
CREATE OR REPLACE FUNCTION cohesive_identity.bump() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.revision := nextval('cohesive_identity.revision');
    RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER membership_revision BEFORE INSERT OR UPDATE ON cohesive_identity.membership
    FOR EACH ROW EXECUTE FUNCTION cohesive_identity.bump();
-- The controller changes the authoritative rows directly, outside the app.
INSERT INTO cohesive_identity.membership(actor,scope_kind,scope_id,capabilities) VALUES
('lead','demo','local','{fulfillment.read,fulfillment.write}'),
('lead','demo','other','{fulfillment.read,fulfillment.write}'),
('operator','demo','local','{fulfillment.write}'),
('reviewer','demo','local','{fulfillment.read}'),
('remote','demo','other','{fulfillment.read,fulfillment.write}');
