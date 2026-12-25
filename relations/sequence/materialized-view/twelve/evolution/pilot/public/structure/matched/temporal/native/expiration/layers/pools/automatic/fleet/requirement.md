## 24 · Fleet pool dashboard

Add a public parameterless FleetPools class in Search.cs with two synchronous methods

    public void Replace(string loadId, Document? current)
    public IReadOnlyList<PoolSummary> Snapshot()

Dispatch maintains one in-memory instance per published fleet. The host seeds
it from published Load Search documents and sends complete current documents
for changed loads in commit order, including repeated deliveries. A null
document removes the load. A non-null document has the given ID. A new
instance starts empty and can be rebuilt by replaying the current documents.
Calls are serial. Do not change publication, query stores or retain source
collections. The host may reuse the detail buffer immediately after Replace.

Report the same five fields and ordering as EquipmentPools across all
current additional assignments. Count distinct units and named types once
per pool across loads. Assignment IDs may recur across loads. Drop empty
groups. Prior snapshots must remain stable. Keep instances independent.

Maintain totals incrementally. Replace may process the old and new load
contributions only. Snapshot may visit the pools, never the fleet or
all distinct members. After warmup, 256 single-load replacements with a
snapshot after each, in a fleet of 10,000 loads with four assignments each
and eight pools, must allocate at most 16 MiB on the calling thread in
total. Include no tests in Search.cs.
