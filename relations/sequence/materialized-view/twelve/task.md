
## 7. Twelve inputs

Extend the supplied stage 6 solution for the current Contract.cs. Replace the constructor with public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators). Storage starts fresh. The host delivers changes sequentially outside backfills.

Loads also have nullable customer_id and equipment_id indexed like carrier_id. Join customers(id,name) for CustomerName and equipment(id,type_id) then equipment_types(id,name) for EquipmentType (type name). These columns are text with primary key id and an index on equipment(type_id,id). Use db collections "facilities", "preferences" by matched Customer ID and "profiles" by matched Carrier ID. Map their Name values. Keep all scalar joins optional, including missing intermediates. Apply the Facility bulk read rules independently to each collection.

Add three independent child arrays from shipments, tracking_events and dispatch_notes into Shipments, Events and Notes respectively. Each table has id text primary key, load_id text indexed and name text. Order each by ordinal ID. Preserve empty arrays and avoid duplicates across sibling joins. Apply the Stop batching and overflow requirements separately to each child source. Keep the original Stop ordering. Support committed changes for all twelve types including owner moves, shared lookups and missing matches. Keep the earlier publication, bounded paging and retry guarantees.
