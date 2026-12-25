using System.Collections.Immutable;
using System.Text.Json.Serialization;
using Cohesive.Api.Execution.Services;
using Cohesive.Model;
using Cohesive.Processes.Authoring;
using Cohesive.Processes.Compilation;
using Cohesive.Processes.Execution;
using Cohesive.Processes.IR;

// A successful execution has 11 node entries, 10 advances, four choices,
// six typed operation results and one terminal. Array position is sequence.
[JsonConverter(typeof(JsonStringEnumConverter<Mark>))]
enum Mark { Enter, Stock, Order, Debit, Submit, Hold, Enqueue, Yes, No, Advance, Terminal }

sealed record PlacementRecord(string Id, string Attempt, Stock? Before, Order? Prior,
    string? Debit, bool? Submit, bool? Hold, bool? Enqueue, string? Failure, string Outcome,
    ImmutableArray<Mark> Events);

sealed record Example(Request Input, PlacementRecord Execution, Stock? After);

// This journal belongs to one EF attempt. Never retain the context or a tracked row.
sealed class EfJournal(Request request)
{
    readonly ImmutableArray<Mark>.Builder events = ImmutableArray.CreateBuilder<Mark>(32);
    readonly string attempt = $"attempt-{request.Expected}";
    Stock? before;
    Order? prior;
    Outcome? debit;
    Mark? failed;
    PlacementRecord? result;
    internal ImmutableArray<Mark> RolledBackSteps { get; private set; }

    internal PlacementRecord Result => result ?? throw new InvalidDataException("Unfinished EF attempt");

    void Step(Mark mark)
    {
        events.Add(Mark.Enter);
        events.Add(mark);
        events.Add(Mark.Advance);
    }

    void Choice(bool selected) => Step(selected ? Mark.Yes : Mark.No);

    internal void ReadStock(InventoryRow? row)
    {
        if (row != null)
            before = new(row.Id, row.Tenant, row.Available, row.Revision);
        Step(Mark.Stock);
        Choice(row == null);
    }

    internal void ReadOrder(Order? order)
    {
        prior = order;
        Step(Mark.Order);
        Choice(order != null);
    }

    internal void Existing(Outcome decision) => Choice(decision == Outcome.Replay);

    internal void Debited(Outcome decision, InventoryRow row)
    {
        debit = decision;
        Step(Mark.Debit);
        Choice(decision == Outcome.Rejected);
        if (decision != Outcome.Rejected)
            Choice(decision == Outcome.Stale);
        ProposedStock = new(row.Id, row.Tenant, row.Available, row.Revision);
    }

    internal Stock? ProposedStock { get; private set; }
    internal void Staged(Mark operation, bool added)
    {
        if (!added) throw new InvalidDataException("Creation was not staged");
        Step(operation);
    }

    internal void ConcurrencyFailure() => failed = Mark.Debit;

    // SaveChanges reports the offending table for the whole batch. Only the
    // logical prefix through the conflicting operation is comparable to the SDK.
    internal void Conflict(string? table)
    {
        failed = table switch
        {
            "orders" => Mark.Submit,
            "reservations" => Mark.Hold,
            "outbox" => Mark.Enqueue,
            _ => throw new InvalidDataException("Unknown conflict target")
        };
    }

    internal void Finish(Outcome outcome)
    {
        if (result != null) throw new InvalidDataException("Duplicate EF publication");
        if (failed is { } conflict)
        {
            int index = events.IndexOf(conflict);
            var expected = conflict == Mark.Debit ? Outcome.Stale : Outcome.Conflict;
            if (index < 0 || outcome != expected)
                throw new InvalidDataException("Conflict without a staged operation");
            // Preserve the actual staged suffix even when it is outside the
            // comparable logical prefix. No creation is durable on rollback.
            RolledBackSteps = events.ToImmutable();
            events.Count = index + 1;
        }
        else
            events.Add(Mark.Enter);
        events.Add(Mark.Terminal);
        // A logical result is not a commit receipt. All effects of a failed
        // transaction are rolled back, including previously staged operations.
        bool? Created(Mark operation) => events.IndexOf(operation) < 0 || operation == failed ? null : true;
        result = new(request.Id, attempt, before, prior, debit?.ToString(),
            Created(Mark.Submit), Created(Mark.Hold), Created(Mark.Enqueue),
            failed switch { null => null, Mark.Debit => "Concurrency", _ => "WriteConflict" },
            outcome.ToString(), events.DrainToImmutable());
    }
}

// A slot belongs to one request. Keep both native results alive until the same
// post-batch check. Expanded runs also consume the common record inside the timer.
sealed class Capture
{
    EphemeralProcessResult? sdk;
    CompiledProcessPlan? plan;
    PlacementRecord? record;
    EfJournal? journal;

    internal void Publish(EphemeralProcessResult result, CompiledProcessPlan model)
    {
        sdk = result;
        plan = model;
    }

    internal EfJournal Begin(Request input) => journal = new(input);

    internal PlacementRecord Read()
    {
        if (journal != null) return journal.Result;
        if (record != null) return record;
        if (sdk == null || plan == null) throw new InvalidDataException("Missing execution evidence");
        return record = FromSdk(sdk, plan);
    }

    // Resolve operation identities through the pinned compiled plan. No generated
    // node names, input-derived branch choices or synthetic successful results.
    static PlacementRecord FromSdk(EphemeralProcessResult result, CompiledProcessPlan plan)
    {
        var host = result.Evidence;
        var evidence = result.Decision.Evidence;
        var identity = host.Continuation;
        if (host.InterruptedOperation != null || host.Definition != evidence.Definition ||
            result.Decision.State.Continuation != identity)
            throw new InvalidDataException("Inconsistent execution identity");
        var events = ImmutableArray.CreateBuilder<Mark>(evidence.Trace.Length);
        Stock? stock = null;
        Order? prior = null;
        string? debit = null, failure = null;
        bool? submit = null, hold = null, enqueue = null;
        int operations = 0, occurrence = -1;
        foreach (var item in evidence.Trace)
        {
            if (item.Sequence != events.Count || item.Continuation != identity ||
                item.Activation != evidence.Activation || item.Definition != host.Definition)
                throw new InvalidDataException("Discontinuous process trace");
            switch (item.Kind)
            {
                case ProcessTraceEventKind.NodeEntered:
                    occurrence++;
                    events.Add(Mark.Enter);
                    break;
                case ProcessTraceEventKind.TokenAdvanced:
                    events.Add(Mark.Advance);
                    break;
                case ProcessTraceEventKind.BranchSelected:
                    if (plan.GetNode(item.Node) is not ChoiceProcessNode choice || choice.Cases.Length != 1 ||
                        item.BranchOrClause is not { } branch)
                        throw new InvalidDataException("Missing branch");
                    events.Add(branch == choice.Cases[0].Id ? Mark.Yes :
                        branch == choice.Fallback?.Id ? Mark.No : throw new InvalidDataException("Unknown branch"));
                    break;
                case ProcessTraceEventKind.OperationCompleted:
                    if (!host.CompletedOperations.TryGetValue(item.Node, out var op) ||
                        item.OperationOccurrence != occurrence || item.Detail != (op.IsSuccessful ? "completed" : "failed"))
                        throw new InvalidDataException("Unmatched operation");
                    operations++;
                    if (!op.IsSuccessful)
                        failure = op.Failure?.Code ?? throw new InvalidDataException("Missing failure code");
                    if (plan.GetNode(item.Node) is EvaluateRelationProcessNode read)
                    {
                        if (read.Relation == Shop.Inventory.PointRead().Reference)
                        {
                            stock = Value<EntityPointReadResult<Stock>>(op).Entity;
                            events.Add(Mark.Stock);
                        }
                        else if (read.Relation == Shop.Orders.PointRead().Reference)
                        {
                            prior = Value<EntityPointReadResult<Order>>(op).Entity;
                            events.Add(Mark.Order);
                        }
                        else throw new InvalidDataException("Unknown read");
                    }
                    else if (plan.GetNode(item.Node) is InvokeTransitionProcessNode node)
                    {
                        if (node.Transition == Shop.Debit.Reference)
                        {
                            debit = op.Value?.Value?.GetRequiredString() ?? throw new InvalidDataException("Missing debit");
                            events.Add(Mark.Debit);
                        }
                        else
                        {
                            bool? applied = op.IsSuccessful ? Value<bool>(op) : null;
                            if (node.Transition == Shop.Submit.Reference) { submit = applied; events.Add(Mark.Submit); }
                            else if (node.Transition == Shop.Hold.Reference) { hold = applied; events.Add(Mark.Hold); }
                            else if (node.Transition == Shop.Enqueue.Reference) { enqueue = applied; events.Add(Mark.Enqueue); }
                            else throw new InvalidDataException("Unknown transition");
                        }
                    }
                    else throw new InvalidDataException("Unknown operation");
                    break;
                case ProcessTraceEventKind.TerminalReached:
                    events.Add(Mark.Terminal);
                    break;
                default: throw new InvalidDataException("Unexpected process event");
            }
        }
        if (operations != host.CompletedOperations.Count || events.Count == 0 || events[^1] != Mark.Terminal)
            throw new InvalidDataException("Incomplete process evidence");
        var outcome = result.Decision.Disposition == ProcessActivationDisposition.Completed
            ? result.Decision.State.Terminal.RequireOutput<Outcome>()
            : failure == "processes.atomic.conflict" ? Outcome.Conflict
            : throw new InvalidDataException("Unexpected failed activation");
        return new(identity.ProcessInstanceId.Value, identity.ProcessAttemptId.Value, stock, prior,
            debit, submit, hold, enqueue, failure == "processes.atomic.conflict" ? "WriteConflict" : failure,
            outcome.ToString(), events.MoveToImmutable());
    }

    static T Value<T>(ProcessOperationResult operation) =>
        operation.Value?.Value is { } value && value.Deserialize<T>() is { } result
            ? result : throw new InvalidDataException("Missing operation payload");

    static readonly Mark[] Placed =
    [
        Mark.Enter, Mark.Stock, Mark.Advance, Mark.Enter, Mark.No, Mark.Advance,
        Mark.Enter, Mark.Order, Mark.Advance, Mark.Enter, Mark.No, Mark.Advance,
        Mark.Enter, Mark.Debit, Mark.Advance, Mark.Enter, Mark.No, Mark.Advance,
        Mark.Enter, Mark.No, Mark.Advance, Mark.Enter, Mark.Submit, Mark.Advance,
        Mark.Enter, Mark.Hold, Mark.Advance, Mark.Enter, Mark.Enqueue, Mark.Advance,
        Mark.Enter, Mark.Terminal
    ];

    internal Stock CheckPlaced(Request input)
    {
        var value = Read();
        if (value.Id != input.Id || value.Attempt != $"attempt-{input.Expected}" ||
            value.Before is not { } stock || stock.Id != input.Sku || stock.Tenant != "local" ||
            stock.Revision != input.Expected || stock.Available < input.Quantity ||
            value.Prior != null || value.Debit != "Placed" || value.Submit != true ||
            value.Hold != true || value.Enqueue != true || value.Failure != null ||
            value.Outcome != "Placed" || !value.Events.AsSpan().SequenceEqual(Placed))
            throw new InvalidDataException("Invalid placement evidence");
        var proposed = journal?.ProposedStock;
        if (sdk == null && (proposed == null || proposed.Revision != stock.Revision + 1 ||
            proposed.Available != stock.Available - input.Quantity || proposed.Id != stock.Id ||
            proposed.Tenant != stock.Tenant))
            throw new InvalidDataException("Incorrect tracked inventory transition");
        return stock;
    }
}

static partial class Fixture
{
    // Concurrent completion order is arbitrary. Reconstruct each SKU by the
    // observed revision and check every before-image against its predecessor.
    internal static void VerifyChain(Capture[] captures, Request[] requests, int skus)
    {
        var rows = new Dictionary<(string, int), (Stock Before, int Quantity)>();
        for (int i = 0; i < captures.Length; i++)
        {
            var before = captures[i].CheckPlaced(requests[i]);
            if (!rows.TryAdd((before.Id, before.Revision), (before, requests[i].Quantity)))
                throw new InvalidDataException("Duplicate inventory revision");
        }
        for (int sku = 0; sku < skus; sku++)
        {
            int available = captures.Length * 3;
            for (int revision = 0; revision < captures.Length / skus; revision++)
            {
                if (!rows.TryGetValue(($"sku{sku}", revision), out var row) || row.Before.Available != available)
                    throw new InvalidDataException("Missing or divergent stock observation");
                available -= row.Quantity;
            }
        }
    }
}
