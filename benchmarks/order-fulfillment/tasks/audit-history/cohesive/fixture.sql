-- Same pre-rollout facts as the conventional fixture, in the archived entity layout.
ALTER TABLE cohesive_orders ADD COLUMN private_note text NOT NULL DEFAULT '';
UPDATE cohesive_orders SET private_note = 'private-opening-marker'
WHERE partition_key = 'local' AND order_id = 'legacy';
INSERT INTO cohesive_inventory (available, max_per_order, partition_key, sku, observation_version)
VALUES (7, 2147483647, 'local', 'sample-stock', 1);
INSERT INTO cohesive_orders (order_id, partition_key, remaining, shipping_hold, status,
                             observation_version, released, cancelled_units, private_note)
VALUES ('sample', 'local', 3, true, 'Packed', 1, 0, 0, 'private-sample-marker');
INSERT INTO cohesive_reservations (order_id, partition_key, quantity, reservation_id, sku, observation_version)
VALUES ('sample', 'local', 3, 'res-sample', 'sample-stock', 1);
