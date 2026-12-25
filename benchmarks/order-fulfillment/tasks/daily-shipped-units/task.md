# Daily shipped units

Warehouse staff need a daily shipping report, including shipments made before the report went live.

Authenticated console users can call `GET /reports/shipped-units`. Return an array of
`{"day":"2027-03-31","units":1}` rows in ascending UTC date order, one row per day
with shipments. Return 401 without credentials and 403 for an integration identity.

Count units once on the shipment's reporting day. Count only committed shipments in retained
history. Ignore opening balances, releases, cancellations, rejected changes and aborted transactions.
The warehouse certifies one reporting day for the retained pre-upgrade shipments. From rollout on,
use the warehouse clock. Never date old shipments by the time of installation or rebuild.

Update the report as shipments commit. Operators must be able to rebuild from empty while
shipping continues. After the rebuild, restarting or repeating the operation must preserve
the same totals. Keep existing history, fulfillment and reservation behavior intact.
