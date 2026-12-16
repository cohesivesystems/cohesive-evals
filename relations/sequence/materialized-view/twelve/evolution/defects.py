"""Application mutations for the first stage that introduces each behavior."""

# Each replacement is applied to the selected application only. The independent
# scorer sees the same assembly entry points and data for both clean and faulty runs.
FAULTS = {
    8: ("skip-reference-only-change", "EV-08-2"),
    9: ("ignore-manager-changes", "EV-09-1"),
    10: ("ignore-empty-alias", "EV-10-1"),
    11: ("collapse-assignments", "EV-11-1"),
    12: ("ignore-cancellation", "EV-12-2"),
    13: ("forget-old-shipment", "EV-13-3"),
    14: ("skip-route-alias", "EV-14-2"),
}


def seed(source, stage, arm):
    """Inject one plausible edit into the staged reference or reject a stale anchor."""
    if arm == "Cohesive" and stage in (8, 9, 12, 13, 14):
        # Mutate only delivery at the contract boundary. Routing lives in the SDK.
        target = "routes" if stage == 14 else "view"
        old = f"=> {target}.ApplyAsync(before, after);"
        if stage == 13:
            new = "=> view.ApplyAsync(before is DispatchNote && after != null ? null : before, after);"
        else:
            skip = {
                8: "before is Customer a && after is Customer b && a.Name == b.Name",
                9: "typeof(T) == typeof(AccountManager)",
                12: "after is Stop { Cancelled: true }",
                14: "typeof(T) == typeof(FacilityAlias)",
            }[stage]
            new = f"=> {skip} ? Task.CompletedTask : {target}.ApplyAsync(before, after);"
    elif stage in (8, 9):
        old = "public async Task ApplyAsync<T>(T? before, T? after) where T : class\n    {"
        if stage == 8:
            new = old + "\n        if (before is Customer a && after is Customer b && a.Name == b.Name) return;"
        else:
            new = old + "\n        if (typeof(T) == typeof(AccountManager)) return;"
    elif arm == "Cohesive" and stage in (10, 11):
        # Both collections are assembled in the SDK. Corrupt the public readback
        # without modifying the SDK, storage, or scorer.
        old = "public Task<Document?> GetAsync(string id) => view.GetAsync(id);"
        mutation = (
            'Stops = d.Stops.Select(s => s.FacilityName == "" ? s with { FacilityName = null } : s).ToArray()'
            if stage == 10 else
            "AdditionalEquipment = d.AdditionalEquipment.DistinctBy(a => a.EquipmentId).ToArray()"
        )
        new = """public async Task<Document?> GetAsync(string id)
    {
        var row = await view.GetAsync(id);
        if (row is Document d)
            return d with { MUTATION };
        return row;
    }""".replace("MUTATION", mutation)
    elif stage == 10:
        old, new = "? alias : names.", '? (alias == "" ? names[s.Facility] : alias) : names.'
    elif stage == 11:
        old, new = "assignments.OrderBy(", "assignments.DistinctBy(a => a.EquipmentId).OrderBy("
    elif stage == 12:
        old, new = "case Stop:", "case Stop when after is Stop { Cancelled: true }: return true;\n            case Stop:"
    elif stage == 13:
        old, new = "images.OfType<DispatchNote>()", "images.OfType<DispatchNote>().TakeLast(1)"
    elif stage == 14:
        old, new = "or Stop or Facility or FacilityAlias", "or Stop or Facility"
    else:
        raise ValueError(f"Unknown stage {stage}")
    if source.count(old) != 1 or new == old:
        raise ValueError(f"Ambiguous mutation for {stage} {arm}")
    return source.replace(old, new)
