# Alchemy shipment recovery and history

[Issue #267](https://github.com/cohesivesystems/cohesive-evals/issues/267) tracks the native aggregate feasibility check. Run `sh run.sh` here with Node 24+, npm and Docker. The script builds a temporary copy of the [existing order model](../../conditions/alchemy/src/order.ts) with three initial units and the [native durability lock](../../durability/typescript/native/alchemy/package.json). It starts one disposable PostgreSQL 16 container with separate databases, then removes the container and build directory.

## What ran

Both implementations passed the same [HTTP assertions](check.mjs) on Node 26.3.1 with Alchemy 2.0.0-beta.88 and Effect 4.2.1. The fixture starts each order packed. The pack endpoint is setup only. The server accepts only trusted probe inputs by design.

* [Raw](raw.mjs) extends the row-lock and snapshot approach with a successful shipment ledger. The lock serializes commands for one order. The ledger enforces unique keys per order, records quantity and orders entries by sequence. A single transaction writes the ledger entry and snapshot. The unmodified starter has no such ledger.
* [Native](native.mjs) sends commands to Shipment using commandId and reads state from the aggregate. On restart the model gains a lazy History view keyed by Shipment. It reconstructs old shipments on first read. The [local host](host.mjs) supplies Alchemy's runner bootstrap on Effect Cluster SingleRunner. It relies on the pinned version's runtime flag and host registration contract. Requalify that integration when upgrading.

The server drops a committed response and the harness kills and restarts the application with the same database. Three concurrent retries of a separate one-unit command must all return the same receipt. Two distinct two-unit commands competing for three units must yield one success. Two fully shipped orders end in identical shipping states but must report different quantity sequences. One history spans the upgrade and the other predates it entirely.

This checks successful receipt replay within minutes, one process at a time and a post-commit disconnect. It does not measure model cost, multi-runner failover, retention expiry, rejected receipt replay or compatibility with the full fulfillment application. The native runner currently owns shipment state alone. Integrating inventory, submissions and SQL readers without two authorities for order state remains open.

## Proposed author sequence

Give each author only the current request. Freeze source and database after each step. Keep the requests independent of storage choices and grade only observable outcomes.

1. **Retry a shipment.** A handheld scanner sometimes loses its response. Give each shipment an order-scoped key. Return its original successful receipt on retry, even after the order closes. Reject a changed quantity under that key. Preserve the remaining quantity under competing scans.
2. **Explain a delivery.** Customer support wants an ordered packing slip for every order, including shipments before this release. Show the accepted quantities in commit order. Retries and rejected attempts must never appear. Include orders with identical final totals and different shipment sequences. The first task gives both implementations a reason to retain the successful facts.
3. **Notify a carrier.** Add a carrier feed covering existing and new shipments. Interrupt the service after the carrier accepts a shipment but before the response arrives. Require eventual delivery with stable shipment identifiers, one business effect at an idempotent carrier, and per-order ordering. Check an unrelated order can advance while one carrier call stalls. This step needs a separate receiver fixture and has not run.

Include a simple current-state read as a control. Report setup and feature deltas separately. Raw SQL may serve history directly from the same ledger, while the native condition may save application code on retries. Check both hypotheses before drawing conclusions about token usage.
