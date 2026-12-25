using Cohesive.Adapters.Postgres;
using Cohesive.Adapters.Postgres.Services;
using Cohesive.Execution;
using Cohesive.Identity;
using Cohesive.Prelude;
using Cohesive.Processes.Authoring;
using Cohesive.Storage;

namespace Fulfillment.Application;

// Implement Map in another partial declaration. Keep command-specific admission and HTTP results there.
// Domain.Orders, Domain.Reservations and Domain.Inventory use the records in OrderState.cs.
internal sealed partial class OrderCommands(
    FulfillmentDomain domain,
    PostgresPersistenceRegistration storage,
    PostgresQueryReader<string, OrderDetails?> details)
{
    internal void Register(WebApplication app) => Map(app);
    partial void Map(WebApplication app);

    internal const string Partition = FulfillmentStoragePolicy.LocalPartition;
    FulfillmentDomain Domain => domain;

    // Fresh projection outside the command transaction.
    async Task<OrderDetails?> ReadDetails(string id, CancellationToken token) =>
        await details.ReadAsync(id, token);

    // Local state-only writes. Each command explicitly selects its permitted queries.
    PreparedAtomicProcess<string, TResult> Prepare<TResult>(
        ProcessModel<string, TResult> model, params ExecutionDefinitionReference[] queries) =>
        storage.PrepareAtomic(model, new("fulfillment", Partition),
            (context, row) => ValueTask.FromResult(CanWrite(context) && row.PartitionKey == Partition),
            TimeSpan.FromSeconds(10),
            authorizeQuery: (context, query, _) => ValueTask.FromResult(CanWrite(context) && queries.Contains(query)),
            receipts: AtomicReceiptPolicy.StateOnly).WithConflictRetries(5);

    static bool CanWrite(OperationContext context) =>
        context.GetIdentityContextOrDefault() is { } identity
        && identity.Actor == FulfillmentDemoIdentity.Context.Actor
        && identity.TryGetSingleEffectiveScope("demo", out var scope)
        && scope is not null && scope.Id == Partition && scope.PartitionKey == Partition
        && identity.GetScopeGrants("demo").Any(grant => grant.Scope == scope
            && grant.Grantee == identity.Actor
            && grant.Capabilities.Contains("fulfillment.write", StringComparer.Ordinal)
            && (grant.ExpiresAtUtc is null || grant.ExpiresAtUtc > context.TimeProvider.GetUtcNow()));
}
