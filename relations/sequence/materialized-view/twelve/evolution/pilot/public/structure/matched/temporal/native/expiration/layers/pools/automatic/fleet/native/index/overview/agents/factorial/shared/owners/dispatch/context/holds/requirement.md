## 27 · Equipment holds at assignment time

Operations records retroactive maintenance holds. Read EquipmentHold
from PostgreSQL equipment_holds, an independent history partitioned by
EquipmentId. On each additional assignment store the winning Name in
AssignedUnit.HoldReason at AssignedAt, even for equipment absent from
the catalog. Use stage 21 latest-start and exclusive-end semantics.
An expired winner masks its predecessor. Missing time, no winner or a
gap gives null. Empty text is a real hold. Hold history does not affect
the pool or type name. Preserve assignment order, detail and stored JSON.

Apply the stage 21 owner rules to hold changes independently, including
old and new images, unchanged displays, successor bounds and expiry
changes. Keep page limits, rollback, retry and reopen. Recalculate on
assignment changes. Route Search must ignore hold events and never read
the holds table.

Dispatch must now exclude held assignments before computing any of
its three counts. Keep the two-stop rule. Count a load once in each
carrier and pool where it still has at least one unheld assignment.
Drop empty groups. An assignment with a hold cannot establish sharing.
Leave EquipmentPools, Snapshot and Contention unchanged, including all
assignments in those reports. The host continues to deliver whole
documents via Replace. Preserve replay, buffer ownership, stable snapshots,
per-load incremental updates and the existing allocation budgets.
