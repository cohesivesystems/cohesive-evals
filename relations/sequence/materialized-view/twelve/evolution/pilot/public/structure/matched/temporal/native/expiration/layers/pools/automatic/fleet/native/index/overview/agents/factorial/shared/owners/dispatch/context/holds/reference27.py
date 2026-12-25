"""Adapt the trial-one stage 26 applications without changing their original dashboard contracts."""
from sharing import replace


def cohesive(text):
    """Bind an independent history and filter only the dispatch input."""
    anchor = '            .Input<EquipmentPool>("equipment_pools")'
    text = replace(text, anchor, anchor + '\n            .Input<EquipmentHold>("equipment_holds")')
    start = "        var pool = extra.Optional<EquipmentPool>()"
    text = replace(text, start, """        var hold = extra.Optional<EquipmentHold>()
            .On(a => a.EquipmentId, h => h.EquipmentId)
            .AsOf(a => a.AssignedAt, h => h.EffectiveFrom, h => h.ExpiresAt);
""" + start)
    text = replace(text, "pool.Row.Name))", "pool.Row.Name, hold.Row.Name))")
    return replace(text, "current.Stops.Count >= 2 ? current.AdditionalEquipment : null",
                   "current.Stops.Count >= 2\n                ? current.AdditionalEquipment.Where(a => a.HoldReason is null).ToArray() : null")


def conventional(text):
    """Reuse the bounded temporal loader and inverse lookup, keeping separate dispatch membership."""
    anchor = "            case EquipmentPool when !useRouteVisibility:"
    text = replace(text, anchor, """            case EquipmentHold when !useRouteVisibility:
                (query, args) = SingleKeyNameOwners("equipment_holds", "equipment_id",
                    images.OfType<EquipmentHold>().Select(n => (n.EquipmentId, n.EffectiveFrom, n.ExpiresAt)));
                break;
""" + anchor)
    anchor = "        return ProjectEquipment(primary, assignments, units, types, effectiveNames, unitNames, marketNames, pools);"
    text = replace(text, anchor, """        var holds = await SingleKeyNames("equipment_holds", "equipment_id", assignments
            .Where(a => a.AssignedAt.HasValue)
            .Select(a => (a.EquipmentId, a.AssignedAt!.Value)));
""" + anchor.replace("pools);", "pools, holds);"))
    param = "IReadOnlyDictionary<(string, long), (string Name, long? ExpiresAt)> pools"
    text = replace(text, param + ")", param + ",\n        " + param.replace("pools", "holds") + ")")
    start = "        string? AssignmentPool(EquipmentAssignment assignment)"
    text = replace(text, start, """        string? Hold(EquipmentAssignment assignment) =>
            assignment.AssignedAt is long at && holds.TryGetValue((assignment.EquipmentId, at), out var row)
                && (row.ExpiresAt is null || at < row.ExpiresAt) ? row.Name : null;
""" + start)
    for before, after in (
        ("AssignmentName(a), AssignmentPool(a)", "AssignmentName(a), AssignmentPool(a), Hold(a)"),
        ("string? TypeName, string? Pool);", "string? TypeName, string? Pool, string? HoldReason);"),
        ("e.TypeName, e.Pool)", "e.TypeName, e.Pool, e.HoldReason)"),
        ("record struct Contribution(string? Pool, string EquipmentId, string? TypeName);",
         "record struct Contribution(string? Pool, string EquipmentId, string? TypeName, bool Held);"),
        ("new Contribution(assignment.Pool, assignment.EquipmentId, assignment.TypeName);",
         "new Contribution(assignment.Pool, assignment.EquipmentId, assignment.TypeName, assignment.HoldReason is not null);"),
        ("var seenPools = new HashSet<ValueTuple<string?>>();",
         "var dispatchPools = new HashSet<ValueTuple<string?>>();\n        var seenPools = new HashSet<ValueTuple<string?>>();"),
        ("seenPools.Clear();", "seenPools.Clear();\n        dispatchPools.Clear();"),
        ("if (previous.DispatchEligible)", "if (previous.DispatchEligible && !assignment.Held)"),
        ("assignment, firstPool, seenUnnamedUnits);", "assignment, dispatchPools.Add(key), seenUnnamedUnits);"),
        ("if (dispatchEligible)", "if (dispatchEligible && !contributions[i].Held)"),
        ("contributions[i], firstPool, seenUnnamedUnits);", "contributions[i], dispatchPools.Add(key), seenUnnamedUnits);"),
    ):
        text = replace(text, before, after)
    return text


def reference(text, arm):
    """Select the extension for the scheduled stack."""
    return cohesive(text) if arm == "Cohesive" else conventional(text)
