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
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Infrastructure;

// Lines and event payload are independent of the physical lock order.
sealed record Basket(Request Header, Request Low, Request High, string First, string Second)
{
    internal Basket Ordered() => this with { First = Low.Sku, Second = High.Sku };
}

[Process("shop/two-lines", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
sealed partial class TwoLines : ProcessModel<Basket, bool>
{
    public static readonly Transition<Stock, Unit, bool> Take = Inventory.Transition<bool>(
        new("shop/take"), new("1"), t => t.Requires(s => s.Available > 0, _ => false)
            .Set(new("take"), s => s.Available, (s, _) => s.Available - 1)
            .Set(new("advance"), s => s.Revision, (s, _) => s.Revision + 1).Return(true));

    protected override async ProcessTask<bool> Execute(ProcessContext process, Basket input)
    {
        var first = await process.Transition(Take, input.First);
        var second = await process.Transition(Take, input.Second);
        await process.Transition(Submit, input.Header.Id, input.Header);
        var low = await process.Transition(Hold, input.Low.Id, input.Low);
        var high = await process.Transition(Hold, input.High.Id, input.High);
        await process.Transition(Enqueue, input.Header.Id, input.Header);
        return true;
    }
}

abstract class PairStore
{
    internal Func<string, Task>? OnLock { get; set; }
    internal abstract Task<bool> Place(Basket input, int attempt);
}

sealed class SdkPair : PairStore
{
    readonly TwoLines model = new();
    readonly EphemeralProcessExecutor executor;

    internal SdkPair(NpgsqlDataSource db)
    {
        var storage = SdkStore.BindStorage(db);
        executor = EphemeralProcessExecutor.BindAtomic(storage.BindAtomic(model.Definition,
            new("shop", "local"), model.Dependencies, async (_, row) =>
            {
                if (row.PartitionKey != "local") return false;
                if (OnLock != null) await OnLock(row.Entity.EntityId.Value);
                return true;
            }, writeMode: PostgresAtomicWriteMode.LockedUpdateAndPrimaryKeyCreations));
    }

    internal override async Task<bool> Place(Basket input, int attempt)
    {
        var id = input.Header.Id;
        var result = await executor.ExecuteAtomicAsync(OperationContext.Create(),
            new(new(id), new($"attempt-{attempt}")),
            PortableValue.Concrete(model.Definition.Definition.Input, ObservationValue.FromObject(input)),
            new(new("shop", "local"), new(id),
                new(InteractionDurabilityDemand.ActivationLocal, InteractionVisibilityDemand.ActivationLocal), model.Provenance),
            TimeSpan.FromSeconds(15));
        var ops = result.Evidence.CompletedOperations;
        if (result.Decision.Disposition != ProcessActivationDisposition.Completed)
        {
            if (ops.Count == 2 && ops.Values.Any(op => op.Failure?.Code == "processes.atomic.transitionRejected"))
                return false;
            throw new InvalidDataException($"Unexpected activation {result.Decision.Disposition}");
        }
        if (ops.Count != 6 || result.Evidence.InterruptedOperation != null ||
            !result.Decision.State.Terminal.RequireOutput<bool>())
            throw new InvalidDataException("Incomplete successful placement");
        if (OnLock != null)
        {
            var expected = new[] { TwoLines.Take.Reference, TwoLines.Take.Reference, Submit.Reference,
                Hold.Reference, Hold.Reference, Enqueue.Reference };
            var trace = result.Decision.ReadTrace();
            int n = 0;
            for (int i = 0; i < trace.Count; ++i)
            {
                var item = trace[i];
                if (item.Sequence != i) throw new InvalidDataException("Discontinuous trace");
                if (item.Kind != ProcessTraceEventKind.OperationCompleted) continue;
                if (executor.Plan.GetNode(item.Node) is not InvokeTransitionProcessNode node ||
                    node.Transition != expected[n++] || !ops[item.Node].RequireValue<bool>())
                    throw new InvalidDataException("Unexpected transition order");
            }
            if (n != 6 || trace.Count != 20 || trace[19].Kind != ProcessTraceEventKind.TerminalReached)
                throw new InvalidDataException($"Incomplete trace {n}/{trace.Count}");
        }
        return true;
    }
}

sealed class EfPair(NpgsqlDataSource db) : PairStore
{
    readonly PooledDbContextFactory<PlacementContext> contexts = new(
        new DbContextOptionsBuilder<PlacementContext>().UseNpgsql(db).Options, poolSize: 8);
    internal override async Task<bool> Place(Basket input, int attempt)
    {
        await using var ctx = contexts.CreateDbContext();
        ctx.Database.AutoSavepointsEnabled = false;
        await using var tx = await ctx.Database.BeginTransactionAsync();
        async Task<bool> Debit(string sku)
        {
            var row = await ctx.Set<InventoryRow>()
                .FromSql($"SELECT * FROM stock WHERE tenant='local' AND id={sku} FOR UPDATE")
                .SingleAsync();
            PlacementPolicy.Authorize(row.Tenant, row.Id, sku);
            if (OnLock != null) await OnLock(sku);
            return row.TryDebit(new(input.Header.Id, sku, 1, row.Revision)) == Outcome.Placed;
        }

        if (!await Debit(input.First) || !await Debit(input.Second)) return false;
        var header = input.Header;
        var order = new Order(header.Id, "local", header.Sku, header.Quantity, "Submitted");
        PlacementPolicy.ValidateOrder(order, header.Id);
        ctx.Add(order);
        ctx.Add(new Reservation(input.Low.Id, "local", input.Low.Sku, 1));
        ctx.Add(new Reservation(input.High.Id, "local", input.High.Sku, 1));
        ctx.Add(new PlacedEvent(header.Id, "local", header.Sku, header.Quantity, "OrderPlaced"));
        if (await ctx.SaveChangesAsync(false) != 6) throw new InvalidDataException("EF partial placement");
        await tx.CommitAsync();
        return true;
    }
}

sealed class RawPair(NpgsqlDataSource db) : PairStore
{
    internal override async Task<bool> Place(Basket input, int attempt)
    {
        await using var connection = await db.OpenConnectionAsync();
        await using var tx = await connection.BeginTransactionAsync();
        async Task<bool> Debit(string sku)
        {
            await using var cmd = new NpgsqlCommand("""
                UPDATE stock SET available=available-1, revision=revision+1, observation_version=observation_version+1
                WHERE tenant='local' AND id=$1 AND available>0
                """, connection, tx);
            cmd.Parameters.AddWithValue(sku);
            if (await cmd.ExecuteNonQueryAsync() != 1) return false;
            if (OnLock != null) await OnLock(sku);
            return true;
        }

        if (!await Debit(input.First) || !await Debit(input.Second)) return false;
        await using var create = new NpgsqlCommand("""
            WITH submitted AS (INSERT INTO orders VALUES ($1,'local',$2,2,'Submitted',0)),
            held AS (INSERT INTO reservations VALUES ($3,'local',$4,1,0), ($5,'local',$6,1,0))
            INSERT INTO outbox VALUES ($1,'local',$2,2,'OrderPlaced',0)
            """, connection, tx);
        create.Parameters.AddWithValue(input.Header.Id);
        create.Parameters.AddWithValue(input.Header.Sku);
        create.Parameters.AddWithValue(input.Low.Id);
        create.Parameters.AddWithValue(input.Low.Sku);
        create.Parameters.AddWithValue(input.High.Id);
        create.Parameters.AddWithValue(input.High.Sku);
        if (await create.ExecuteNonQueryAsync() != 1) throw new InvalidDataException("Missing event");
        await tx.CommitAsync();
        return true;
    }
}
