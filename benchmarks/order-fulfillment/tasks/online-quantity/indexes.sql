CREATE INDEX CONCURRENTLY IF NOT EXISTS picking_milli_by_order
    ON picking_line(order_id) INCLUDE (id, sku, quantity, quantity_milli);
CREATE INDEX CONCURRENTLY IF NOT EXISTS picking_milli_ordinal
    ON picking_line(order_id COLLATE "C") INCLUDE (id, sku, quantity, quantity_milli);
CREATE INDEX CONCURRENTLY IF NOT EXISTS picking_milli_stock
    ON picking_stock(location COLLATE "C", sku COLLATE "C") INCLUDE (units, units_milli);
