using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.Execution;

record Freight(int Start, int End, int Units, int Delivered, string Status, string Vehicle, string Driver)
{
    public static Freight Empty => new(0, 0, 0, 0, "Missing", "", "");
}
record Input(int Start, int End, int Units, string Vehicle, string Driver, bool Eligible);
// BEGIN PARTIAL
record DeliveredUnits(int Units);
// END PARTIAL
record Decision(Request Command, Reply Reply);

class Application
{
    static readonly DomainEntity<Freight> Loads = new DomainModelBuilder().Entity<Freight>("loads");
    static readonly OfflineTransition<Freight, Input, bool> Create = OfflineTransition.Prepare(
        Loads.Transition<Input, bool>(new("create"), new("1"), t => t
            .Requires((s, c) => s.Status == "Missing" && c.Start < c.End && c.Units > 0 && c.Units <= 1000000,
                (_, _) => false)
            .Set(s => s.Start, (_, c) => c.Start)
            .Set(s => s.End, (_, c) => c.End)
            .Set(s => s.Units, (_, c) => c.Units)
            .Set(s => s.Status, (_, _) => "Open").Return(true)));
    static readonly OfflineTransition<Freight, Input, bool> Assign = OfflineTransition.Prepare(
        Loads.Transition<Input, bool>(new("assign"), new("1"), t => t
            .Requires((s, c) => s.Status == "Open" && c.Eligible, (_, _) => false)
            .Set(s => s.Vehicle, (_, c) => c.Vehicle)
            .Set(s => s.Driver, (_, c) => c.Driver)
            .Set(s => s.Status, (_, _) => "Assigned").Return(true)));
    static readonly OfflineTransition<Freight, Input, bool> Dispatch = OfflineTransition.Prepare(
        Loads.Transition<Input, bool>(new("dispatch"), new("1"), t => t
            .Requires((s, c) => s.Status == "Assigned" && c.Eligible, (_, _) => false)
            .Set(s => s.Status, (_, _) => "InTransit").Return(true)));
    static readonly OfflineTransition<Freight, Input, bool> Complete = OfflineTransition.Prepare(
        Loads.Transition<Input, bool>(new("complete"), new("1"), t => t
            .Requires((s, _) => s.Status == "InTransit", (_, _) => false)
            .Set(s => s.Status, (_, _) => "Delivered")
            .Set(s => s.Delivered, (s, _) => s.Units)
            .Return(true)));
    // BEGIN PARTIAL
    static readonly OfflineTransition<Freight, Input, bool> Deliver = OfflineTransition.Prepare(
        Loads.Transition<Input, bool>(new("deliver"), new("1"), t => t
            .Requires((s, c) => s.Status == "InTransit" && c.Units > 0 && c.Units <= s.Units - s.Delivered,
                (_, _) => false)
            .Set(s => s.Status, (s, c) => s.Delivered + c.Units == s.Units ? "Delivered" : "InTransit")
            .Set(s => s.Delivered, (s, c) => s.Delivered + c.Units)
            .Emit(Loads.Event<DeliveredUnits>()).Return(true)));

    // END PARTIAL
    public Dictionary<string, Decision> Decisions { get; init; } = [];
    public Dictionary<string, Freight> States { get; init; } = [];
    public List<Entry> History { get; init; } = [];
    public Dictionary<string, Row> Search { get; init; } = [];
    public HashSet<string> Drivers { get; init; } = ["D"];

    public Reply Handle(Request c)
    {
        if (c.Op == "Qualify")
        {
            if (c.Enabled) Drivers.Add(c.Driver);
            else Drivers.Remove(c.Driver);
            return new("OK");
        }
        if (Decisions.TryGetValue(c.Id, out var prior))
            return prior.Command == c ? prior.Reply : new("Conflict");
        var reply = Decide(c);
        Decisions.Add(c.Id, new(c, reply));
        return reply;
    }

    Reply Decide(Request c)
    {
        var state = States.GetValueOrDefault(c.Load, Freight.Empty);
        var eligible = Drivers.Contains(c.Op == "Dispatch" ? state.Driver : c.Driver);
        if (c.Op == "Assign" && States.Values.Any(s => s.Vehicle == c.Vehicle
            && s.Status != "Delivered" && s.Start < state.End && state.Start < s.End))
            eligible = false;
        var plan = c.Op switch
        {
            "Create" => Create,
            "Assign" => Assign,
            "Dispatch" => Dispatch,
            "Complete" => Complete,
            // BEGIN PARTIAL
            "RecordDelivery" => Deliver,
            // END PARTIAL
            _ => throw new ArgumentException(c.Op)
        };
        var change = plan.Execute(state, new(c.Start, c.End, c.Units, c.Vehicle, c.Driver, eligible), new(c.Id));
        if (!change.IsAccepted) return new("Rejected");
        States[c.Load] = change.State;
        int revision = History.Count(e => e.Load == c.Load) + 1;
        int increment = change.State.Delivered - state.Delivered;
        // BEGIN PARTIAL
        if (plan == Deliver)
            increment = change.Decision.Emissions.Single().Payload.Value?.Deserialize<DeliveredUnits>()?.Units
                ?? throw new InvalidOperationException("Missing delivery event");
        // END PARTIAL
        History.Add(new(c.Load, revision, c.Id, c.Op, increment));
        Search[c.Load] = Project(c.Load, change.State, revision);
        return new("Accepted", revision);
    }

    static Row Project(string id, Freight s, int revision) =>
        new(id, s.Start, s.End, s.Units, s.Delivered, s.Status, revision,
            s.Vehicle == "" ? null : s.Vehicle, s.Driver == "" ? null : s.Driver);

    public object Observe() => new
    {
        loads = States.OrderBy(p => p.Key, StringComparer.Ordinal)
            .Select(p => Project(p.Key, p.Value, History.Count(e => e.Load == p.Key))),
        search = Search.Values.OrderBy(l => l.Load, StringComparer.Ordinal),
        history = History.OrderBy(e => e.Load, StringComparer.Ordinal)
    };
}
