record Receipt(Request Command, Reply Reply);

class Application
{
    public HashSet<string> Qualified { get; init; } = ["D"];
    public Dictionary<string, Receipt> Decisions { get; init; } = [];
    public Dictionary<string, Row> Loads { get; init; } = [];
    public Dictionary<string, Row> Search { get; init; } = [];
    public List<Entry> History { get; init; } = [];

    public Reply Handle(Request c)
    {
        if (c.Op == "Qualify")
        {
            if (c.Enabled) Qualified.Add(c.Driver);
            else Qualified.Remove(c.Driver);
            return new("OK");
        }
        if (Decisions.TryGetValue(c.Id, out var seen))
            return seen.Command == c ? seen.Reply : new("Conflict");

        var previous = Loads.GetValueOrDefault(c.Load);
        var next = Change(previous, c);
        Reply reply = new("Rejected");
        if (next != null)
        {
            reply = new("Accepted", next.Revision);
            Loads[c.Load] = next;
            Search[c.Load] = next;
            History.Add(new(c.Load, next.Revision, c.Id, c.Op, next.Delivered - (previous?.Delivered ?? 0)));
        }
        Decisions.Add(c.Id, new(c, reply));
        return reply;
    }

    Row? Change(Row? row, Request c)
    {
        if (row is null)
            return c.Op == "Create" && c.Units is > 0 and <= 1_000_000 && c.Start < c.End
                ? new(c.Load, c.Start, c.End, c.Units, 0, "Open", 1) : null;
        var next = row with { Revision = row.Revision + 1 };
        switch (c.Op)
        {
            case "Assign" when row.Status == "Open" && Qualified.Contains(c.Driver):
                if (Loads.Values.Any(x => x.Vehicle == c.Vehicle && x.Status != "Delivered"
                    && row.Start < x.End && x.Start < row.End)) return null;
                return next with { Status = "Assigned", Vehicle = c.Vehicle, Driver = c.Driver };
            case "Dispatch" when row.Status == "Assigned" && Qualified.Contains(row.Driver!):
                return next with { Status = "InTransit" };
            case "Complete" when row.Status == "InTransit":
                return next with { Status = "Delivered", Delivered = row.Units };
            // BEGIN PARTIAL
            case "RecordDelivery" when row.Status == "InTransit" && c.Units > 0 && c.Units <= row.Remaining:
                return next with { Delivered = row.Delivered + c.Units,
                    Status = c.Units == row.Remaining ? "Delivered" : "InTransit" };
            // END PARTIAL
            default:
                return null;
        }
    }

    public object Observe() => new
    {
        loads = Loads.Values.OrderBy(l => l.Load, StringComparer.Ordinal),
        search = Search.Values.OrderBy(l => l.Load, StringComparer.Ordinal),
        history = History.OrderBy(e => e.Load, StringComparer.Ordinal)
    };
}
