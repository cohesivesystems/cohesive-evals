WITH ticket AS (
    SELECT o.id, a.priority, o.remaining
    FROM picking_assignment a JOIN orders o ON a.order_id=o.id
    WHERE o.status='Packed' AND o.remaining>0 AND (NOT o.shipping_hold OR o.released>=o.remaining)
      AND o.remaining=(SELECT SUM(l.quantity) FROM picking_line l WHERE l.order_id=o.id)
), demand AS (
    SELECT t.id,t.priority,l.sku,SUM(l.quantity) AS required
    FROM ticket t JOIN picking_assignment a ON t.id=a.order_id JOIN picking_line l ON t.id=l.order_id
    WHERE COALESCE(l.warehouse,a.location) COLLATE "C"=$1
    GROUP BY t.id,t.priority,l.sku
)
SELECT d.id,d.priority FROM demand d LEFT JOIN picking_stock s ON s.location=$1 AND s.sku=d.sku
GROUP BY d.id,d.priority HAVING BOOL_AND(d.required<=COALESCE(s.units,0))
