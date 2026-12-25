-- Apply to the restored conventional remainder parent before installing history.
-- The inherited legacy order is already partially shipped. A separate SKU
-- keeps stock observations independent when both orders change.
ALTER TABLE orders ADD COLUMN private_note text;
UPDATE orders SET private_note = 'private-opening-marker' WHERE id = 'legacy';
INSERT INTO inventory (sku, available) VALUES ('sample-stock', 7);
INSERT INTO orders (id, status, shipping_hold, remaining, released, private_note)
VALUES ('sample', 'Packed', true, 3, 0, 'private-sample-marker');
INSERT INTO reservations (id, order_id, sku, quantity)
VALUES ('res-sample', 'sample', 'sample-stock', 3);
