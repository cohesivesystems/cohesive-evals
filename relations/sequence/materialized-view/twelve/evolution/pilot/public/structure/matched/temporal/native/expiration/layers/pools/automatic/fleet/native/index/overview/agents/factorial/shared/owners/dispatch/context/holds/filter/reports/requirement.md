## 28 · Sharing severity

Operations now monitors three levels of equipment sharing. Add these
public instance overloads to FleetPools in Search.cs

    public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention(int minimumLoads)
    public IReadOnlyList<(string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)> Dispatch(int minimumLoads)

Accept 2 (watch), 3 (escalation) and 4 (critical). Reject every other
value with ArgumentOutOfRangeException even on an empty instance.
Keep both parameterless methods equivalent to level 2.

Only the last count changes. Count each equipment ID once if at least
minimumLoads distinct eligible load IDs contribute it in that group.
A critical unit therefore also counts at the lower levels.

- Contention uses every assignment in the pool, across carriers.
- Dispatch uses only unheld assignments on loads with at least two
  visible stops, within the same carrier and pool. Only null TypeName
  contributes to sharing. Keep named-only groups and all prior counts.
  Empty HoldReason means held. Empty TypeName means named.

Keep zero-sharing groups, ordering, Snapshot and the published documents
unchanged. A read can switch levels at any time. Maintain all levels
incrementally on Replace. Reads may visit groups only. Preserve replay,
removal, stable results, input buffer ownership and instance isolation.
Keep the earlier budgets. On the same warmed 10,000-load workload,
256 replacements with Snapshot and both overloads at all three levels
after each replacement must together allocate at most 16 MiB on the
calling thread.
