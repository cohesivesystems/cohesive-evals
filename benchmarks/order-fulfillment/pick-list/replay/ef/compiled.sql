SELECT p.id, p.priority
FROM pick_orders AS p
WHERE p.location = @location AND p.warehouse_status = 'Packed' AND NOT (p.held) AND EXISTS (
    SELECT 1
    FROM pick_lines AS p0
    WHERE p0.order_id = p.id) AND NOT EXISTS (
    SELECT 1
    FROM pick_lines AS p1
    WHERE p1.order_id = p.id
    GROUP BY p1.sku
    HAVING COALESCE(sum(p1.quantity::bigint), 0.0)::bigint > COALESCE((
        SELECT p2.units
        FROM pick_stock AS p2
        WHERE p2.location = p.location AND p2.sku = p1.sku
        LIMIT 1), 0)::bigint)
ORDER BY p.priority DESC, p.id COLLATE "C"
LIMIT @p
