using Cohesive.Adapters.Postgres;
using Cohesive.Api.Execution.Services;
using Cohesive.Execution;
using Cohesive.Model;
using Cohesive.Model.Serialization;
using Cohesive.Prelude;
using Cohesive.Processes.Authoring;
using Cohesive.Processes.Execution;
using Cohesive.Processes.IR;
using Cohesive.Storage;
using Cohesive.Transitions.Authoring;
using Npgsql;
using static Shop;

record Reservation(string Id, string Tenant, string Sku, int Quantity);
record PlacedEvent(string Id, string Tenant, string Sku, int Quantity, string Kind);

static class Shop
{
    static readonly DomainModelBuilder Domain = new();
    public static readonly DomainEntity<Stock> Inventory = Domain.Entity<Stock>("shop/stock");
    public static readonly DomainEntity<Order> Orders = Domain.Entity<Order>("shop/order");
    public static readonly DomainEntity<Reservation> Holds = Domain.Entity<Reservation>("shop/reservation");
    public static readonly DomainEntity<PlacedEvent> Events = Domain.Entity<PlacedEvent>("shop/outbox");

    public static readonly Transition<Stock, Request, Outcome> Debit = Inventory.Transition<Request, Outcome>(
        new("shop/debit"), new("1"), t => t
            .Requires((s, r) => r.Quantity > 0 && s.Available >= r.Quantity, (_, _) => Outcome.Rejected)
            .Requires((s, r) => s.Revision == r.Expected, (_, _) => Outcome.Stale)
            .Set(new("reserve"), s => s.Available, (s, r) => s.Available - r.Quantity)
            .Set(new("advance"), s => s.Revision, (s, _) => s.Revision + 1).Return(Outcome.Placed));

    public static readonly Transition<Order, Request, bool> Submit = Orders.Transition<Request, bool>(
        new("shop/submit"), new("1"), t => t
            .CreatesFrom(new("initial"), r => new Order(r.Id, "local", r.Sku, r.Quantity, "Submitted"))
            .Return(true));

    public static readonly Transition<Reservation, Request, bool> Hold = Holds.Transition<Request, bool>(
        new("shop/hold"), new("1"), t => t
            .CreatesFrom(new("initial"), r => new Reservation(r.Id, "local", r.Sku, r.Quantity))
            .Return(true));

    // One durable event per order. No broker or relay runs in the measured path.
    public static readonly Transition<PlacedEvent, Request, bool> Enqueue = Events.Transition<Request, bool>(
        new("shop/enqueue"), new("1"), t => t
            .CreatesFrom(new("initial"), r => new PlacedEvent(r.Id, "local", r.Sku, r.Quantity, "OrderPlaced"))
            .Return(true));
}

[Process("shop/place", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class Place : ProcessModel<Request, Outcome>
{
    protected override async ProcessTask<Outcome> Execute(ProcessContext process, Request input)
    {
        var stock = await process.PointRead(Inventory, input.Sku);
        if (stock.Entity == null)
            return Outcome.Missing;
        var order = await process.PointRead(Orders, input.Id);
        if (order.Entity != null)
        {
            if (order.Entity.Sku == input.Sku && order.Entity.Quantity == input.Quantity)
                return Outcome.Replay;
            return Outcome.Conflict;
        }
        var decision = await process.TryTransition(Debit, input.Sku, input);
        if (decision == Outcome.Rejected)
            return Outcome.Rejected;
        if (decision == Outcome.Stale)
            return Outcome.Stale;
        await process.Transition(Submit, input.Id, input);
        await process.Transition(Hold, input.Id, input);
        await process.Transition(Enqueue, input.Id, input);
        return Outcome.Placed;
    }
}

sealed class SdkStore : IStore
{
    readonly Place model = new();
    readonly EphemeralProcessExecutor executor;
    readonly IEntityRepository<Stock> inventory;
    readonly IEntityRepository<Order> orders;
    static readonly EntityReadOptions Local = new(partitionKey: "local");

    public SdkStore(NpgsqlDataSource db)
    {
        var storage = PostgresPersistenceBindings.Define(new("shop"), b =>
        {
            b.Entity(Inventory, PostgresEntityRepositoryMapping.For(Inventory).Table("public", "stock")
                .Identity(x => x.Id, "id").Partition(x => x.Tenant, "tenant")
                .Column(x => x.Available, "available").Column(x => x.Revision, "revision").Build());
            b.Entity(Orders, PostgresEntityRepositoryMapping.For(Orders).Table("public", "orders")
                .Identity(x => x.Id, "id").Partition(x => x.Tenant, "tenant")
                .Column(x => x.Sku, "sku").Column(x => x.Quantity, "quantity").Column(x => x.Status, "status").Build());
            b.Entity(Holds, PostgresEntityRepositoryMapping.For(Holds).Table("public", "reservations")
                .Identity(x => x.Id, "id").Partition(x => x.Tenant, "tenant")
                .Column(x => x.Sku, "sku").Column(x => x.Quantity, "quantity").Build());
            b.Entity(Events, PostgresEntityRepositoryMapping.For(Events).Table("public", "outbox")
                .Identity(x => x.Id, "id").Partition(x => x.Tenant, "tenant")
                .Column(x => x.Sku, "sku").Column(x => x.Quantity, "quantity").Column(x => x.Kind, "kind").Build());
        }).Bind(db, "shop");
        inventory = storage.Repository(Inventory);
        orders = storage.Repository(Orders);
        executor = EphemeralProcessExecutor.BindAtomic(storage.BindAtomic(model.Definition,
            new("shop", "local"), model.Dependencies, (_, row) => ValueTask.FromResult(row.PartitionKey == "local")));
    }

    public Task<Stock?> ReadStock(string sku) => inventory.TryGetEntity(OperationContext.Create(), sku, Local);
    public Task<Order?> ReadOrder(string id) => orders.TryGetEntity(OperationContext.Create(), id, Local);

    public async Task<Outcome> Commit(Request input)
    {
        var result = await executor.ExecuteAtomicAsync(OperationContext.Create(),
            new(new(input.Id), new($"attempt-{input.Expected}")),
            PortableValue.Concrete(model.Definition.Definition.Input, ObservationValue.FromObject(input)),
            new(new("shop", "local"), new(input.Id),
                new(InteractionDurabilityDemand.ActivationLocal, InteractionVisibilityDemand.ActivationLocal), model.Provenance),
            TimeSpan.FromSeconds(15));
        if (result.Decision.Disposition == ProcessActivationDisposition.Completed)
            return result.Decision.State.Terminal.RequireOutput<Outcome>();
        if (result.Evidence.CompletedOperations.Values.Any(op => op.Failure?.Code == "processes.atomic.conflict"))
            return Outcome.Conflict;
        throw new InvalidDataException($"Atomic process failed: {result.Decision.Disposition}");
    }
}
