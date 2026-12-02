CREATE OR REPLACE VIEW replay_stock AS
SELECT jsonb_build_array(location, sku)::text AS id, location, sku, units::numeric(28,0) AS units, quarantined
FROM pick_stock;
