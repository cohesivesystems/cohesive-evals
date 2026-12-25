-- The operator certifies one UTC day for the inherited window.
INSERT INTO shipment
SELECT subject, remaining, CAST(:'day' AS date), prior - remaining
FROM (
    SELECT order_id AS subject, status, remaining,
           lag(remaining) OVER (PARTITION BY order_id ORDER BY position) AS prior
    FROM order_history
) revisions
WHERE remaining < prior AND status <> 'Cancelled'
ON CONFLICT DO NOTHING;
