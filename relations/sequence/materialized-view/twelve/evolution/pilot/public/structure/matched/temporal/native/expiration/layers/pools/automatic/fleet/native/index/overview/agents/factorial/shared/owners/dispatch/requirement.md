## 26 · Dispatch data quality

Dispatch needs to flag missing equipment type names on multi-stop loads.
Add this public instance method to FleetPools in Search.cs

    public IReadOnlyList<(string? Carrier, string? Pool, int Loads, int UnnamedAssignments, int SharedUnnamedUnits)> Dispatch()

Only loads with at least two visible stops (Document.Stops.Count >= 2)
contribute. Group all their additional equipment assignments by the pair
(Document.CarrierName, AssignedUnit.Pool). Return one row per nonempty pair,
even if every assignment has a type name.

- Loads counts distinct contributing load IDs.
- UnnamedAssignments counts assignments whose TypeName is null, including
  repeats. The empty string is a name.
- SharedUnnamedUnits counts distinct EquipmentId values with unnamed
  assignments on at least two different eligible loads in this pair.
  A named assignment never helps a unit meet this threshold.

Use ordinal string comparisons. Sort by carrier then pool ascending,
null last at each level. Null, empty and case variants are distinct.
The existing reports still include all loads. Use the same Replace calls,
including changes to only the carrier, stop count or type name. Preserve
stable results, buffer ownership and instance isolation. Reads may occur
in any order. Update incrementally from only old and new contributions
of the changed load. Reads may visit groups only.

Keep the prior budgets. In the same 10,000-load workload with up to four
carriers and eight pools, all three reports after each of 256 replacements
together must allocate at most 16 MiB on the calling thread after warmup.
