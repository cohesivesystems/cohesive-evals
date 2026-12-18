# Accept fractional picks during the scanner rollout

Warehouses are splitting kits by weight. A packed ticket still specifies whole units, but its lines and warehouse stock may now be measured in thousandths. Existing scanners will keep inserting and correcting integer `picking_line.quantity` and `picking_stock.units` values directly in PostgreSQL. Keep that interface working throughout the upgrade.

Add GET and PUT at `/v2/picking-lines/{id}` and `/v2/picking-stock/{location}/{sku}` for existing records. A successful response and PUT body are both `{"milli":375}` for 0.375 units. Use integer thousandths through 2,147,483,647,000 inclusive. Stock can be zero and demand must be positive. Reject invalid quantities with HTTP 400 without changing state. Return 404 for an unknown record.

A whole-unit write replaces the precise value, including when the scanner repeats the displayed integer. A fractional correction rounds demand up and supply down for scanner display only. The last serialized correction wins. Rollback must preserve both representations. Keep the inherited order, import and picker contracts. The existing picker and published pages must compare exact total demand to remaining units and exact demand per SKU to local stock. Preserve ranking, tie-breaking, the 50-item limit and the existing document format.

Start with an active publication on the large warehouse checkpoint. Make the upgrade repeatable. Convert at most 512 records per transaction, interrupt after a batch and resume across application replacement. Both versions must accept corrections during conversion. Keep scanner updates below 500 ms, including lock waits. Preserve concurrent corrections on converted and pending records through a cold restart.

After the migration drains, retain the 48,000 PostgreSQL scan-entry budget across cold startup, two idle seconds, splitting a ticket across two SKUs, changing stock by a thousandth, scanner corrections, rollback and moving the ticket to another warehouse. Both the picker and Elasticsearch must show complete updated pages within two seconds per change, including both sides of a move. Report migration work separately.
