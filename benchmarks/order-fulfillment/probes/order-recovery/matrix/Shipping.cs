using Cohesive.Execution;
using Cohesive.Model;
using Cohesive.Model.Serialization;
using Cohesive.Processes.Authoring;
using Cohesive.Processes.Compilation;
using Cohesive.Processes.Execution;
using Cohesive.Processes.IR;
using Cohesive.Processes.Runtime;
using Cohesive.Storage.Processes;

sealed record Decisions(RequestProtocolOutcome<string> Committed, RequestProtocolOutcome<string> Refused);

[Process("orders/shipping", revision: "1")]
sealed partial class Ship(
    DurableRequestBindingCatalog bindings,
    RequestProtocol<string, Decisions> reserve, RequestProtocol<string, Decisions> release,
    RequestProtocol<string, Decisions> authorize, RequestProtocol<string, Decisions> revoke,
    RequestProtocol<string, Decisions> book, RequestProtocol<string, Decisions> unbook)
    : ProcessModel<string, string>
{
    protected override async ProcessTask<string> Execute(ProcessContext process, string order)
    {
        var shipping = process.Scope("shipping", bindings, "review").CompensateOnFailure();
        var stock = await shipping.Effect(reserve, order, release, "unavailable");
        var payment = await shipping.Effect(authorize, order, revoke, "declined");
        var booking = await shipping.Effect(book, order, unbook, "no carrier");
        await shipping.Complete();
        return "shipped";
    }
}

sealed class Shipping : IProcessReferenceHost
{
    public readonly CompiledProcessPlan Plan;
    public readonly DurableRequestBindingCatalog Bindings;

    public Shipping()
    {
        var reserve = Protocol("reserve");
        var release = Protocol("release");
        var authorize = Protocol("authorize");
        var revoke = Protocol("revoke");
        var book = Protocol("book");
        var unbook = Protocol("unbook");
        var lookup = Protocol("lookup");
        var review = Protocol("review");
        var protocols = new[] { reserve, release, authorize, revoke, book, unbook };
        Bindings = new(protocols.Select(p => p.BindDurably(3, TimeSpan.FromSeconds(3),
            DurableOperationIdempotencyEvidence.TargetDeduplication,
            reconciliationTarget: new(lookup.Request.Definition, new("lookup")),
            escalationTarget: new(review.Request.Definition, new("review")))));
        var validation = InteractionContractCatalog.TryCreate([.. protocols.SelectMany(p => p.Documents)], out var catalog);
        if (!validation.IsValid) throw new InvalidOperationException(string.Join("\n", validation.Diagnostics));
        var definition = new Ship(Bindings, reserve, release, authorize, revoke, book, unbook).Definition;
        var compiled = definition.Compile(new(interactionContracts: catalog));
        Plan = compiled.Plan ?? throw new InvalidOperationException(string.Join("\n", compiled.Validation.Diagnostics));
    }

    static RequestProtocol<string, Decisions> Protocol(string id) =>
        InteractionContractAuthoring.CreateRequestProtocol<string, Decisions>(
            new(id), new("1"), new($"{id}/input"),
            outcomes => new(outcomes.Result<string>(new("committed"), new($"{id}/receipt")),
                outcomes.Failure<string>(new("refused"), new($"{id}/reason"))),
            new(RequestOptionalTerminalSemantics.Unsupported, RequestOptionalTerminalSemantics.Unsupported,
                RequestResultDisposition.Observe, RequestResultDisposition.Reject,
                RequestResultDisposition.ReusePriorDisposition, RequestRetrySemantics.ReconcileBeforeRetry,
                RequestResolutionSemantics.Reconcile, RequestResolutionSemantics.Escalate, TimeSpan.FromDays(1)),
            new(new("order-recovery", "1"), new("order-recovery/shipping"), DocumentOrigin.User));

    public static PortableValue Text(string text) =>
        PortableValue.Concrete(new(new ScalarTypeRef(ScalarTypeKind.String)), ObservationValue.FromString(text));

    public ProcessStartReceipt Start(string order, DateTimeOffset accepted)
    {
        var continuation = new ProcessContinuationIdentity(new(order), new("attempt/1"));
        var context = new ProcessControlCommandContext(
            new($"start/{order}"), new($"start/{order}"), continuation.ProcessInstanceId,
            new("buyer", new("orders", "local"), "authorization/orders"), accepted, Plan.Document.Metadata.Provenance);
        return new(new(ProcessStartRequest.CurrentSchemaVersion, Plan.DefinitionReference,
            context, continuation, Text(order)), accepted);
    }

    public ProcessOperationResult InvokeTransition(ProcessTransitionInvocation invocation) => throw new NotSupportedException();
    public ProcessOperationResult EvaluateRelation(ProcessRelationEvaluation evaluation) => throw new NotSupportedException();
    public ProcessSignalTargetResult ResolveSignalTarget(ProcessSignalTargetResolution resolution) => throw new NotSupportedException();
}
