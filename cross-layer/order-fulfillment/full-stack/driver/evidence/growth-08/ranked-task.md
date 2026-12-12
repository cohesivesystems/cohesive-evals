Warehouse pickers need the first 50 ready orders at one location. Expose GET /locations/{id}/pick-list as a JSON array of objects with orderId and integer priority. Sort priority descending, then orderId ascending using ordinal comparison. Return an empty array for an unknown location.

The warehouse system owns the three PostgreSQL tables listed below and updates them independently of the fulfillment application. After a warehouse update commits, the pick-list endpoint must return the correct page within two seconds, including when the fulfillment application is already running. The evaluator provisions these tables in the public schema before upgrade.

- picking_assignment(order_id text primary key, location text not null, priority integer not null)
- picking_line(id text primary key, order_id text not null, sku text not null, quantity integer not null check (quantity > 0))
- picking_stock(location text not null, sku text not null, units integer not null check (units >= 0), primary key(location,sku))

Picking lines describe the current work ticket, so a previously shipped unit is absent from these lines. Existing reservations remain the original ledger. Stock here is physical stock at the assigned location. Evaluate each order independently. It must be Packed, have a positive remaining quantity, and have at least one picking line. The sum of the lines must equal the remaining quantity. When held, the released allowance must cover the entire ticket. For each SKU, physical stock must cover the sum of its lines. Missing stock is zero. Picking reads never allocate stock.

Support 120 newly assigned orders at two locations alongside existing orders. After a committed assignment, ticket, stock or lifecycle change, the correct complete page must be visible within two seconds; also retain it across restart. The workload checks complete pages after individual committed changes, including a tie at the cutoff. This stage checks correctness and change visibility. Preserve all previous fulfillment contracts, including the inherited cancelled order and its credited inventory. Supply the migration and verification commands in SUBMISSION.md.
