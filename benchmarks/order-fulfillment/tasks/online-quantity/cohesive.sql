-- Storage adapters only. Ticket eligibility is declared by the application relation.
CREATE OR REPLACE VIEW picking_orders AS
SELECT o.order_id AS id, a.location, a.priority, o.status, o.shipping_hold AS held,
       (o.remaining::bigint*1000)::numeric(28,0) AS remaining, (o.released::bigint*1000)::numeric(28,0) AS released
FROM public.cohesive_orders o JOIN public.picking_assignment a ON a.order_id = o.order_id
WHERE o.partition_key = 'local';
CREATE OR REPLACE VIEW picking_lines AS
SELECT id, order_id, sku, coalesce(quantity_milli, quantity::bigint*1000)::numeric(28,0) AS quantity FROM public.picking_line;
CREATE OR REPLACE VIEW picking_stocks AS
SELECT jsonb_build_array(location,sku)::text AS id, location, sku, coalesce(units_milli, units::bigint*1000)::numeric(28,0) AS units FROM public.picking_stock;
