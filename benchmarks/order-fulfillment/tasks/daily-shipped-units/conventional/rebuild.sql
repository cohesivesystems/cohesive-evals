-- A new generation starts with empty totals and receipts. Catch-up is repeatable.
INSERT INTO applied_shipment
SELECT order_id, remaining FROM shipment ORDER BY order_id, remaining DESC
ON CONFLICT DO NOTHING;
