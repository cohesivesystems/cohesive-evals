# Load Search change requests

Start with the [first six stages](../../pilot/tasks.md), [stage 7](../task.md) and its [C# contract](../Contract.cs). Apply changes cumulatively. Only the explicit replacements below supersede existing rules. The host supplies revised contracts and indexed source tables. Each stage starts with fresh stores. Within a stage, restart and recovery use the same stores.

## Rules for every change

- Every load still produces a document. Keep missing optional values null and empty collections as arrays. Use ordinal, case-sensitive comparison for IDs. Never deduplicate a collection by display value.
- Each new SQL table has a nonempty ASCII text primary key Id. New references are indexed in the lookup direction needed to find owners. The host supplies indexes on both directions of link tables. Use the existing C# to SQL naming convention. All new SQL fields are non-null text unless specified otherwise. Links can change. Primary keys remain fixed.
- Keep load-keyset pages and batch related reads by the distinct keys required on each page. Skip empty requests. Each new source reads at most 100 matching rows plus one overflow probe per page, independently of other sources. Use one bulk read per source per page, combining keys when two paths need the same lookup. Joined reads must preserve these bounds and root pagination. Retain the existing overflow error and rollback semantics.
- A source change is committed before delivery. Refresh each distinct affected root once per delivery from current state, including old and new owners on moves. For an indirect relationship, follow every matching path, including an unresolved final key that may arrive later. Stop at a missing intermediate. Ignore unrelated roots. A changed output value is not required for a root to be affected. The stage-specific exclusions below take precedence.
- Keep sequential deliveries outside backfills. Handle repeated and late notifications without restoring old values. Preserve restart, retry, replacement, atomicity and recovery guarantees within each output.

## 8 · Customer reference

Customer service wants to search by the customer's own reference. Add nullable Customer.ExternalReference to the existing customer row and expose it as Document.CustomerReference. Preserve empty strings and whitespace. Return null if the customer is missing or the field is null. Keep Load.Reference unchanged.

## 9 · Account manager

Show who manages the customer account. Add nullable Customer.ManagerId and a PostgreSQL table account_managers(Id, Name). Set Document.AccountManagerName to the matched manager's name. Keep the customer even if its manager is absent. A manager can serve several customers. Manager changes affect all loads linked through those customers. Customer reassignment must retire the prior link.

## 10 · Customer facility names

A customer may call a warehouse by a different name. Add a PostgreSQL table facility_aliases(Id, CustomerId, FacilityId, Name) with a unique constraint on the customer and facility pair. Names are non-null. Each visit uses this precedence.

1. If the facility is absent from MongoDB, return null.
2. If both the customer and facility exist and the exact pair has an alias, use the alias verbatim, including an empty string.
3. Otherwise use the facility's current name.

An alias move can change either key. Each alias change affects only loads with the matching customer and a visit to the matching facility, across both old and new pairs. Require both entities to exist for this path. Facility changes still affect every visiting load, even when an alias masks a rename. Customer or facility arrival must discover an existing alias. A batch may contain many pairs. Fetch only requested pairs, without combining unrelated customer and facility keys.

## 11 · Additional equipment

Keep Load.EquipmentId and Document.EquipmentType for the primary unit. Add equipment_assignments(Id, LoadId, EquipmentId) in PostgreSQL. Expose Document.AdditionalEquipment as an array of (AssignmentId, EquipmentId, TypeName), ordered by ordinal AssignmentId. Include one entry per assignment. Multiple assignments may reference the same unit, including the primary. Missing equipment or equipment type leaves TypeName null. Ignore orphan assignments.

Assignment moves affect both loads. Equipment and type changes follow both primary and additional paths. Retiring one path must preserve any others. Apply the equipment and type limits to the union of distinct requested keys for each respective source.

## 12 · Cancelled stops

Add a non-null boolean Stop.Cancelled, initially false for existing data. Exclude cancelled stops before counting the stop limit, looking up facilities or aliases, and sorting visits. Keep the existing Sequence then ordinal Id order. Loads with only cancelled stops remain searchable.

For stop events consider only the active images. Cancellation affects the old active owner, reactivation the new active owner, and a move between two cancelled images affects neither. Reactivation uses the current facility and alias. Hidden visits contribute no facility or alias ownership. Another active visit may still require the same lookup.

## 13 · Shipment-owned dispatch notes

Dispatch notes now travel with a shipment when it is transferred. Replace DispatchNote.LoadId with DispatchNote.ShipmentId and the corresponding SQL column and index. The host supplies the new schema. Keep Document.Notes flat and ordered by ordinal note Id across all of the load's shipments. Omit notes with no matching shipment or load. Keep shipments without notes.

A note reassignment follows both shipment owners. A shipment move, deletion or recreation changes the visible notes without a note event. The note limit applies across all selected shipments on the load page. A rebuild with the new schema starts from source data. No old database upgrade is required.

## 14 · Route search

Dispatchers need a smaller second document. Add a separately named RouteSearch with the same constructor and lifecycle as Search. Its GetAsync returns a nullable RouteDocument(Id, Reference, CustomerName, Stops). Stops uses the same Visit shape and rules as the main document. Include every load, even with no visible visits. Keep Search and its existing output unchanged.

The host supplies a distinct `name` to each constructor. Both Search and RouteSearch must use that exact string as the durable view name for publication, checkpoints, recovery and reads. Preserve case and punctuation. Do not add a prefix or suffix. For example, if the host passes `routes`, the published view must be named `routes`.

The host initializes, backfills and reads each output independently. It delivers each change to both outputs separately. RouteSearch handles load, customer, stop, facility and alias events. All other source types are no-ops for this output. A customer event still counts when only a field omitted from RouteDocument changed. RouteSearch must not read unrelated sources or require a published main document.

Each output has its own durable publication, recovery and transaction boundary. A successful delivery to one output may precede a failed delivery to the other. After retry, both must agree on all shared fields. No cross-output transaction or shared implementation is required.
