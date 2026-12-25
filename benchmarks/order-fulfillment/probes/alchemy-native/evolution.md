# Warehouse assignment as an incremental change

Proposed follow-up to [#269](https://github.com/cohesivesystems/cohesive-evals/issues/269). This sequence needs the full inventory fixture. It has not been run. Give the author only the current request and inherit the previous source and populated database. Keep all previous HTTP, receipt and delivery checks active.

| Change | Product request | Independent check |
|---|---|---|
| Optional assignment | Operators can set or clear a preferred warehouse on an order. Existing orders have no preference. | Round-trip the value through list and detail reads. An unrelated hold or release must preserve it. Include new orders created with the old request shape. |
| Coexistence | Upgrade while the previous version is still serving requests. New assignments must survive legacy updates. | Run a frozen old writer between assignment and read. Repeat with overlapping updates, including a retry of a pre-upgrade shipment. Check both versions stay available. |
| Backfill | Assign unassigned open orders from a supplied routing table. Preserve operator overrides. | Interrupt the job halfway, change an assignment and create an order, then resume. Check all eligible orders, unchanged closed orders and zero duplicate effects after a second run. |
| Split fulfillment | Allocate individual quantities to warehouses. Keep the original preference as a default. | Race two orders for the last unit. Move a reservation while another caller ships it. Check conservation per warehouse, atomic rejection, replay and aggregate remaining quantity. |
| Historical reporting | Show which warehouse fulfilled each shipment and what was still allocated at a supplied cut. | Seed two histories with identical final balances and different shipment sources. Reassign an order after shipping. Old shipments must retain their actual origin, with unknown for unrecorded history. |

The first change is a control. Do not mandate a particular column, event stream or migration mechanism. A relational implementation might handle assignment with one nullable field and targeted updates. A model that replaces entire snapshots might lose an unknown field. Event replay has its own schema compatibility costs.

Before scoring coexistence, qualify each runtime for side-by-side writers on the same durable store. The local Alchemy SingleRunner and the single-process Cohesive dispatcher in this probe do not establish that capability. Report unsupported topology separately. Use a captured legacy request through the new server only as a distinct API compatibility check.

Track per-step and cumulative charged tokens, production and test changes, data migration code, repair attempts, unavailable time, rejected writes and backfill duration. Count duplicated obligations across command paths. Avoid scoring the presence of a specific implementation technique.
