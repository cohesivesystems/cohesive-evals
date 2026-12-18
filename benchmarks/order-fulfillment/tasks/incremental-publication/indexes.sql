CREATE INDEX IF NOT EXISTS picking_by_location ON picking_assignment(location, order_id) INCLUDE (priority);
CREATE INDEX IF NOT EXISTS picking_by_order ON picking_line(order_id) INCLUDE (id, sku, quantity);
CREATE INDEX IF NOT EXISTS picking_owner_ordinal ON picking_assignment(order_id COLLATE "C") INCLUDE (location);
CREATE INDEX IF NOT EXISTS picking_line_ordinal ON picking_line(order_id COLLATE "C") INCLUDE (id, sku, quantity);
CREATE INDEX IF NOT EXISTS picking_stock_ordinal ON picking_stock(location COLLATE "C", sku COLLATE "C") INCLUDE (units);
