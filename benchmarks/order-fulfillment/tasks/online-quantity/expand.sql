BEGIN;
SET LOCAL lock_timeout = '500ms';
ALTER TABLE picking_line ADD COLUMN IF NOT EXISTS quantity_milli bigint;
ALTER TABLE picking_stock ADD COLUMN IF NOT EXISTS units_milli bigint;

-- UPDATE OF detects a repeated scanner assignment even when the rounded value is unchanged.
CREATE OR REPLACE FUNCTION sync_picking_line() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_ARGV[0] = 'scanner' THEN
        NEW.quantity_milli := NEW.quantity::bigint * 1000;
    ELSE
        IF NEW.quantity_milli IS NULL OR NEW.quantity_milli NOT BETWEEN 1 AND 2147483647000 THEN
            RAISE EXCEPTION 'invalid demand' USING ERRCODE = '22003';
        END IF;
        NEW.quantity := (NEW.quantity_milli + 999) / 1000;
    END IF;
    RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION sync_picking_stock() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_ARGV[0] = 'scanner' THEN
        NEW.units_milli := NEW.units::bigint * 1000;
    ELSE
        IF NEW.units_milli IS NULL OR NEW.units_milli NOT BETWEEN 0 AND 2147483647000 THEN
            RAISE EXCEPTION 'invalid supply' USING ERRCODE = '22003';
        END IF;
        NEW.units := NEW.units_milli / 1000;
    END IF;
    RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER line_scanner BEFORE INSERT OR UPDATE OF quantity ON picking_line
FOR EACH ROW EXECUTE FUNCTION sync_picking_line('scanner');
CREATE OR REPLACE TRIGGER line_exact BEFORE UPDATE OF quantity_milli ON picking_line
FOR EACH ROW EXECUTE FUNCTION sync_picking_line('exact');
CREATE OR REPLACE TRIGGER stock_scanner BEFORE INSERT OR UPDATE OF units ON picking_stock
FOR EACH ROW EXECUTE FUNCTION sync_picking_stock('scanner');
CREATE OR REPLACE TRIGGER stock_exact BEFORE UPDATE OF units_milli ON picking_stock
FOR EACH ROW EXECUTE FUNCTION sync_picking_stock('exact');
COMMIT;
