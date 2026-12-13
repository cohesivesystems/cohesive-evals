# Load Search with twelve inputs

How much application code does it take to keep four ordered child collections and several shared lookups current? This extends the [materialized Load Search case](../README.md) using the [SDK's twelve-input graph](https://github.com/cohesivesystems/cohesive/blob/90f30c6b76508fb2ea66ec524404e3a97407c6e2/src/Cohesive.Relations.Tests/LoadSearchPageTests.cs) on real databases. The references both passed the [recorded qualification](qualified.json).

## Graph and contract

| Path from Load | PostgreSQL inputs | MongoDB inputs | Result |
| --- | --- | --- | --- |
| Root | Load | | ID and reference |
| Carrier | Carrier | Profile by carrier ID | Carrier name and profile |
| Customer | Customer | Preferences by customer ID | Customer name and preferences |
| Equipment | Equipment, EquipmentType | | Type name |
| Visits | Stop | Facility by facility ID | Stops ordered by sequence then ordinal ID |
| Other children | Shipment, TrackingEvent, DispatchNote | | Three independent arrays ordered by ordinal ID |

The [contract](Contract.cs) requires one durable document per existing Load. Optional lookups may be absent. A child belongs to one Load. Preserve empty arrays and ignore orphan rows. Use keyset pages of two Loads and at most 100 supplied rows per related source per page. Detect overflow with an extra row. The fixture is stable during a backfill and delivers committed changes sequentially. No cross-store snapshot or change capture is assumed.

* The [conventional reference](references/Conventional.cs) joins the scalar SQL sources, reads each child table in a separate batch and resolves the three external lookups with MongoDB finds. It uses indexed reverse queries and maintains publication and progress in SQL.
* The [Cohesive reference](references/Cohesive.cs) declares typed branches and binds nine tables and three external sources. The SDK maintains reverse dependencies, progress and publication. Source-row limits do not bound the product of sibling joins. The SDK's execution-row limit still applies.

The source files contain 239 and 73 physical lines respectively, counting SQL, comments and whitespace. The common fixture, contract and packages are excluded. These are reference sizes. There have been no twelve-input agent trials or throughput measurements.

## Obligations

The [scorer](scorer/Program.cs) constructs expected documents from explicit fixture values. It reads published keys from storage and compares public reads with those expectations on fresh connections. It uses the existing driver probe for root pages and bulk reads and a trigger for committed writes and injected failures.

| Check | Required observation |
| --- | --- |
| page | Six roots form three full two-root batches, with three Stop reads and nine MongoDB finds across the three collections. No duplicate IDs within a find. |
| collections | Independent arrays contain exactly their expected children. Tied Stops, a missing Facility, an empty root and repeated IDs across arrays preserve their meanings. |
| shared | One Facility rename refreshes five distinct roots across three batches, excluding the orphan and unrelated Load. |
| late | Inserting the missing Facility updates only its owner. |
| chain | Changing a shared EquipmentType and deleting a Carrier Profile traverse the intervening entities and update just their owners. |
| reassign | Move one Load to another Equipment. The old type now refreshes four owners and the new type refreshes just the moved Load. |
| move | Move a Shipment to the empty Load. Both owners change and unrelated arrays remain intact. |
| retry | Fail the second page of a Preferences delivery. No writes survive. Retrying on a fresh connection updates all five owners. |
| recovery | Fail a replacement on the second page. Keep the earlier publication and only the first pending page. Reopen and resume from page two. |
| overflow | Reject 101 DispatchNotes on a page, preserve publication and resume after repairing the input. |
| rebuild | Delete a Load, leave its orphan Stop and compare incremental and clean publications against independent expectations. |

Two negative controls skip delivery after a committed type change or shipment move. The scorer must reject the missing refresh at the corresponding checkpoint on each stack. These controls exercise detection of missed deliveries, not the frequency of implementation defects. Checks run in order and stop at the first mismatch. The probes cover these reference query shapes and do not establish a general SQL cost bound.

## Reproduce

From the materialized-view directory, with the [original prerequisites](../README.md#reference-qualification), run `python3.13 twelve/qualify.py /tmp/new-twelve-run` with a fresh output path. This runs trusted references only. It reuses the original locked dependencies, database lifecycle and observation code. Each schedule has a fresh database. Build diagnostics and run logs are retained separately from named mismatches.
