-- These names are the physical evidence declared in the PostgreSQL binding.
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid='cohesive_orders'::regclass AND conname='pick_ascii_id') THEN
        ALTER TABLE cohesive_orders ADD CONSTRAINT pick_ascii_id
            CHECK (octet_length(order_id) = char_length(order_id));
        ALTER TABLE cohesive_reservations ADD CONSTRAINT pick_units CHECK (quantity > 0);
        ALTER TABLE pick_stock ADD CONSTRAINT pick_units CHECK (units >= 0);
    END IF;
END $$;

-- Storage projections only. Grouping, eligibility, sorting and paging live in the SDK graph.
CREATE OR REPLACE VIEW replay_lines AS
SELECT reservation_id AS id, order_id, sku, quantity::numeric(28,0) AS quantity
FROM cohesive_reservations WHERE partition_key = 'local';
CREATE OR REPLACE VIEW replay_stock AS
SELECT jsonb_build_array(location, sku)::text AS id, location, sku, units::numeric(28,0) AS units
FROM pick_stock;
