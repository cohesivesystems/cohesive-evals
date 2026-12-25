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
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Infrastructure;
using Npgsql;
using static Shop;
using static BasketRules;

static class BasketRules
{
    internal static readonly Transition<Stock, Request, bool> Take = Inventory.Transition<Request, bool>(
        new("shop/take"), new("1"), t => t
            .Requires((s, line) => line.Quantity > 0 && s.Available >= line.Quantity, (_, _) => false)
            .Set(new("take"), s => s.Available, (s, line) => s.Available - line.Quantity)
            .Set(new("advance"), s => s.Revision, (s, _) => s.Revision + 1).Return(true));
}

sealed record Basket(Request Header, Request[] Lines, object Payload)
{
    // Materialize all input representations before timing.
    internal static Basket Create(int i, int count, int width, bool shared)
    {
        string id = $"o{i}";
        var lines = Enumerable.Range(0, width).Select(j =>
        {
            int key = j * count + (shared && j == width - 1 ? i / RunPairs.Clients : i);
            return new Request($"{id}/{j}", $"sku{key}", j == width - 1 ? 2 : 1, 0);
        }).ToArray();
        var header = new Request(id, string.Join('+', lines.Select(line => line.Sku)), width + 1, 0);
        object payload = width switch
        {
            2 => new Items2(header, lines[0], lines[1]),
            5 => new Items5(header, lines[0], lines[1], lines[2], lines[3], lines[4]),
            6 => new Items6(header, lines[0], lines[1], lines[2], lines[3], lines[4], lines[5]),
            7 => new Items7(header, lines[0], lines[1], lines[2], lines[3], lines[4], lines[5], lines[6]),
            8 => new Items8(header, lines[0], lines[1], lines[2], lines[3], lines[4], lines[5], lines[6], lines[7]),
            9 => new Items9(header, lines[0], lines[1], lines[2], lines[3], lines[4], lines[5], lines[6], lines[7], lines[8]),
            10 => new Items10(header, lines[0], lines[1], lines[2], lines[3], lines[4],
                lines[5], lines[6], lines[7], lines[8], lines[9]),
            _ => throw new ArgumentOutOfRangeException(nameof(width))
        };
        return new(header, lines, payload);
    }
}

abstract class BasketStore
{
    // Only populated by the successful SDK preflight, outside measured calls.
    internal List<string>? TraceOrder { get; set; }
    internal string[]? DefinitionOrder { get; set; }
    internal abstract Task<bool> Place(Basket input, bool inspect = false);

    internal static BasketStore Create(NpgsqlDataSource db, string arm, int width) => arm switch
    {
        "sdk" => width switch
        {
            2 => new AtomicStore<Items2>(db, new Place2(), width),
            5 => new AtomicStore<Items5>(db, new Place5(), width),
            6 => new AtomicStore<Items6>(db, new Place6(), width),
            7 => new AtomicStore<Items7>(db, new Place7(), width),
            8 => new AtomicStore<Items8>(db, new Place8(), width),
            9 => new AtomicStore<Items9>(db, new Place9(), width),
            10 => new AtomicStore<Items10>(db, new Place10(), width),
            _ => throw new ArgumentOutOfRangeException(nameof(width))
        },
        "ef" => new TrackedStore(db),
        "csharp" => new SqlStore(db, width),
        _ => throw new ArgumentOutOfRangeException(nameof(arm))
    };
}

sealed class AtomicStore<T> : BasketStore
{
    readonly ProcessModel<T, bool> model;
    readonly EphemeralProcessExecutor executor;
    readonly int width;

    internal AtomicStore(NpgsqlDataSource db, ProcessModel<T, bool> model, int width)
    {
        this.model = model;
        this.width = width;
        var storage = SdkStore.BindStorage(db);
        executor = EphemeralProcessExecutor.BindAtomic(storage.BindAtomic(model.Definition,
            new("shop", "local"), model.Dependencies,
            (_, row) => ValueTask.FromResult(row.PartitionKey == "local"),
            writeMode: PostgresAtomicWriteMode.PipelinedPrimaryKeyWrites));
    }

    internal override async Task<bool> Place(Basket input, bool inspect = false)
    {
        var id = input.Header.Id;
        var result = await executor.ExecuteAtomicAsync(OperationContext.Create(),
            new(new(id), new("attempt-0")),
            PortableValue.Concrete(model.Definition.Definition.Input, ObservationValue.FromObject(input.Payload)),
            new(new("shop", "local"), new(id),
                new(InteractionDurabilityDemand.ActivationLocal, InteractionVisibilityDemand.ActivationLocal), model.Provenance),
            TimeSpan.FromSeconds(15));
        var ops = result.Evidence.CompletedOperations;
        if (result.Evidence.InterruptedOperation != null) throw new InvalidDataException("Interrupted execution");
        if (result.Decision.Disposition != ProcessActivationDisposition.Completed)
        {
            if (inspect && ops.Count == width &&
                ops.Values.Count(op => op.Failure?.Code == "processes.atomic.transitionRejected") == 1)
                return false;
            throw new InvalidDataException($"Unexpected activation {result.Decision.Disposition}");
        }
        if (ops.Count != 2 * width + 2 || !result.Decision.State.Terminal.RequireOutput<bool>())
            throw new InvalidDataException("Incomplete successful placement");
        if (inspect)
        {
            DefinitionOrder = executor.Plan.Definition.Nodes.OfType<InvokeTransitionProcessNode>()
                .Select(node => node.Id.Value).ToArray();
            TraceOrder = [];
            var expected = Enumerable.Repeat(Take.Reference, width).Append(Submit.Reference)
                .Concat(Enumerable.Repeat(Hold.Reference, width)).Append(Enqueue.Reference).ToArray();
            var trace = result.Decision.ReadTrace();
            int n = 0;
            for (int i = 0; i < trace.Count; ++i)
            {
                var item = trace[i];
                if (item.Sequence != i) throw new InvalidDataException("Discontinuous trace");
                if (item.Kind != ProcessTraceEventKind.OperationCompleted) continue;
                TraceOrder.Add(item.Node.Value);
                if (executor.Plan.GetNode(item.Node) is not InvokeTransitionProcessNode node ||
                    node.Transition != expected[n++] || !ops[item.Node].RequireValue<bool>())
                    throw new InvalidDataException("Unexpected transition order");
            }
            if (n != expected.Length || trace[trace.Count - 1].Kind != ProcessTraceEventKind.TerminalReached)
                throw new InvalidDataException("Incomplete trace");
        }
        return true;
    }
}

sealed class TrackedStore(NpgsqlDataSource db) : BasketStore
{
    readonly PooledDbContextFactory<PlacementContext> contexts = new(
        new DbContextOptionsBuilder<PlacementContext>().UseNpgsql(db).Options, poolSize: RunPairs.Clients);

    internal override async Task<bool> Place(Basket input, bool inspect = false)
    {
        await using var ctx = contexts.CreateDbContext();
        ctx.Database.AutoSavepointsEnabled = false;
        await using var tx = await ctx.Database.BeginTransactionAsync();
        foreach (var line in input.Lines)
        {
            var row = await ctx.Set<InventoryRow>()
                .FromSql($"SELECT * FROM stock WHERE tenant='local' AND id={line.Sku} FOR UPDATE").SingleAsync();
            PlacementPolicy.Authorize(row.Tenant, row.Id, line.Sku);
            if (row.TryDebit(line with { Expected = row.Revision }) != Outcome.Placed) return false;
        }
        var header = input.Header;
        var order = new Order(header.Id, "local", header.Sku, header.Quantity, "Submitted");
        PlacementPolicy.ValidateOrder(order, header.Id);
        ctx.Add(order);
        foreach (var line in input.Lines)
            ctx.Add(new Reservation(line.Id, "local", line.Sku, line.Quantity));
        ctx.Add(new PlacedEvent(header.Id, "local", header.Sku, header.Quantity, "OrderPlaced"));
        if (await ctx.SaveChangesAsync(false) != 2 * input.Lines.Length + 2)
            throw new InvalidDataException("EF partial placement");
        await tx.CommitAsync();
        return true;
    }
}

sealed class SqlStore(NpgsqlDataSource db, int width) : BasketStore
{
    static string Inserts(int count)
    {
        var values = Enumerable.Range(0, count).Select(i =>
            $"(${4 + i*3},'local',${5 + i*3},${6 + i*3},0)");
        return $"""
            WITH submitted AS (INSERT INTO orders VALUES ($1,'local',$2,$3,'Submitted',0)),
            held AS (INSERT INTO reservations VALUES {string.Join(',', values)})
            INSERT INTO outbox VALUES ($1,'local',$2,$3,'OrderPlaced',0)
            """;
    }

    readonly string inserts = Inserts(width);

    internal override async Task<bool> Place(Basket input, bool inspect = false)
    {
        await using var connection = await db.OpenConnectionAsync();
        await using var tx = await connection.BeginTransactionAsync();
        foreach (var line in input.Lines)
        {
            await using var cmd = new NpgsqlCommand("""
                UPDATE stock SET available=available-$2, revision=revision+1, observation_version=observation_version+1
                WHERE tenant='local' AND id=$1 AND $2>0 AND available>=$2
                """, connection, tx);
            cmd.Parameters.AddWithValue(line.Sku);
            cmd.Parameters.AddWithValue(line.Quantity);
            if (await cmd.ExecuteNonQueryAsync() != 1) return false;
        }
        await using var create = new NpgsqlCommand(inserts, connection, tx);
        create.Parameters.AddWithValue(input.Header.Id);
        create.Parameters.AddWithValue(input.Header.Sku);
        create.Parameters.AddWithValue(input.Header.Quantity);
        foreach (var line in input.Lines)
        {
            create.Parameters.AddWithValue(line.Id);
            create.Parameters.AddWithValue(line.Sku);
            create.Parameters.AddWithValue(line.Quantity);
        }
        if (await create.ExecuteNonQueryAsync() != 1) throw new InvalidDataException("Missing event");
        await tx.CommitAsync();
        return true;
    }
}
