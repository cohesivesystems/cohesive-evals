CREATE OR REPLACE VIEW picking_lines AS
SELECT l.id,l.order_id,l.sku,l.quantity::numeric(28,0) AS quantity,COALESCE(l.warehouse,a.location) AS location
FROM picking_line l JOIN picking_assignment a ON a.order_id=l.order_id;
