## 23 · Equipment pool utilization

Dispatch wants a breakdown per load by the pool responsible when each
additional assignment took place. EquipmentPool is an independent
PostgreSQL history by EquipmentId, stored in equipment_pools. Set the new
AssignedUnit.Pool from its Name at AssignedAt, even for equipment missing
from the catalog. Use the stage 21 latest-start and exclusive-end rules.
A gap, missing time or missing pool yields null. Empty text is a real pool.
This history does not change the stage 22 TypeName or its precedence.

In Search.cs extend the supplied partial Document with a public
IReadOnlyList<PoolSummary> EquipmentPools property. Include it in the
stored JSON and returned documents. Group the load's AdditionalEquipment
by Pool using ordinal equality, ordered by pool name ordinal with null
last. For each nonempty group report its Pool, Assignments (all assignment
rows), Units (distinct EquipmentId), NamedTypes (distinct non-null resolved
TypeName values, including empty text), and Unnamed (assignment rows with
null TypeName). Count independently per pool. Never include primary
equipment. Return [] for no assignments. Preserve detail ordering and
all other fields. Deriving the property from document details is fine.
No source reads at retrieval.

Apply the stage 21 owner windows to pool changes independently, including
both images, successor bounds, unchanged outputs and owners on multiple
pages. Recompute affected summaries on assignment moves and all existing
name corrections too. Preserve paging, atomic rollback, retry and reopen.
Route Search must ignore pool events and never read the new table.
Do not change the SDK or host.
