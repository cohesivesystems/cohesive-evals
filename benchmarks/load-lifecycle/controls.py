"""Targeted source mutants for the conventional C# qualification build only."""

# Each case runs alone from its ordinary clean state. The current load and
# search row can remain correct even when the exclusion check goes wrong.
MUTATIONS = {
    "booking.exclusive": ("row.Start < x.End", "row.Start <= x.End"),
    "dispatch.recheck": (" && Qualified.Contains(row.Driver!)", ""),
    "receipt.partial": ("c.Units <= row.Remaining", "c.Units == row.Remaining"),
    "receipt.exact": ('x.Status != "Delivered"', '(x.Status != "Delivered" || x.Revision == 4)'),
    "interaction.release": (
        "if (Decisions.TryGetValue(c.Id, out var seen))",
        """if (Decisions.ContainsKey(c.Id) && c.Op == "RecordDelivery"
            && Loads[c.Load].Status == "Delivered")
            ReleasedByReplay = Loads[c.Load].Vehicle;
        if (Decisions.TryGetValue(c.Id, out var seen))""",
    ),
    "interaction.capacity": ('x.Status != "Delivered"', 'x.Delivered == 0'),
    "interaction.remainder": ("Delivered = row.Units", "Delivered = row.Units + row.Delivered"),
    "interaction.retry": (
        "var previous = Loads.GetValueOrDefault(c.Load);",
        """if (c.Op == "RecordDelivery" && History.Any(e => e.Load == c.Load && e.Units == c.Units))
            return new("Rejected");
        var previous = Loads.GetValueOrDefault(c.Load);""",
    ),
    "interaction.recovery": (
        "public Dictionary<string, Receipt> Decisions",
        "[System.Text.Json.Serialization.JsonIgnore] public Dictionary<string, Receipt> Decisions",
    ),
    "interaction.search": (
        "Search[c.Load] = next;",
        'if (c.Op != "RecordDelivery") Search[c.Load] = next;',
    ),
}


def mutate(source, label):
    """Seed exactly one fault and fail setup if its insertion site has drifted."""
    changes = [MUTATIONS[label]]
    if label == "interaction.release":
        changes.extend([
            ("public HashSet<string> Qualified", "string? ReleasedByReplay;\n    public HashSet<string> Qualified"),
            ("x.Vehicle == c.Vehicle", "x.Vehicle != ReleasedByReplay && x.Vehicle == c.Vehicle"),
        ])
    for old, new in changes:
        if source.count(old) != 1:
            raise ValueError(f"Stale mutation {label}: {old}")
        source = source.replace(old, new)
    return source


# Zero-based step and the first observable difference required for credit.
WITNESSES = {
    "booking.exclusive": (5, "result"),
    "dispatch.recheck": (3, "result"),
    "receipt.partial": (3, "result"),
    "receipt.exact": (7, "result"),
    "interaction.release": (10, "result"),
    "interaction.capacity": (6, "result"),
    "interaction.remainder": (5, "history"),
    "interaction.retry": (6, "result"),
    "interaction.recovery": (5, "revision"),
    "interaction.search": (4, "search"),
}
