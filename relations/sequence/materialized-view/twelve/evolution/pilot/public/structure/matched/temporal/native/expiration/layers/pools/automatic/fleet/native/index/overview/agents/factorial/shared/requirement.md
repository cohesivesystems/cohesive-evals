## 25 · Shared equipment alerts

Dispatch needs to identify pools at risk of double booking. Extend the
existing FleetPools in Search.cs with a second public instance method

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention()

Report the same live pools in the same order as Snapshot, including
those with no sharing. Loads counts distinct contributing load IDs.
SharedUnits counts distinct equipment IDs present on at least two
different loads in that pool. Multiple assignments of a unit on one
load count once for this purpose. Sharing across different pools does
not count. Compare IDs ordinally. Ignore type names for these measures.

Apply the same delivery, removal, buffer ownership, stable snapshot
and instance isolation rules as stage 24. Either read may be called
first or repeatedly. Preserve Snapshot and all its counts. Maintain
both reports incrementally from the same Replace calls. A read may
visit pools only. The same 16 MiB test must also pass with both reads
after each replacement.
