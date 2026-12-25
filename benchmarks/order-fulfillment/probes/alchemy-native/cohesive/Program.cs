using System.Text.Json;
using Cohesive.Adapters.Postgres;
using Cohesive.Adapters.Sql;
using Cohesive.Execution;
using Cohesive.Model;
using Cohesive.Model.Serialization;
using Cohesive.Prelude;
using Cohesive.Storage;
using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.Compilation;
using Cohesive.Transitions.Execution;
using Cohesive.Transitions.IR;
using Cohesive.Transitions.Model;
using Npgsql;

var builder = WebApplication.CreateBuilder();
builder.Logging.ClearProviders().AddConsole(o => o.LogToStandardErrorThreshold = LogLevel.Trace);
builder.Logging.SetMinimumLevel(LogLevel.Warning);
builder.WebHost.UseUrls("http://127.0.0.1:0");
var app = builder.Build();
var database = new Uri(Environment.GetEnvironmentVariable("CLUSTER_DATABASE_URL")!);
await using var db = NpgsqlDataSource.Create(new NpgsqlConnectionStringBuilder {
    Host = database.Host, Port = database.Port, Database = database.AbsolutePath[1..],
    Username = database.UserInfo.Split(':')[0], Password = database.UserInfo.Split(':')[1]
}.ConnectionString);
var entity = ObjectEntityDefinition.For<Order>(new("shipping/order"));
var mapping = new PostgresEntityRepositoryMapping(new SqlQualifiedTable("public", "orders"), [
    new("Id", "id", PostgresRelationQueryScalarType.Text),
    new("Tenant", "tenant", PostgresRelationQueryScalarType.Text),
    new("Remaining", "remaining", PostgresRelationQueryScalarType.Int64)
], identityField: "Id", partitionField: "Tenant");
var options = new PostgresEntityOutboxOptions("public", "shipping");
if (args[0] == "start")
{
    await using var create = db.CreateCommand("""
        CREATE TABLE orders (tenant text NOT NULL, id text NOT NULL, remaining bigint NOT NULL,
          observation_version bigint NOT NULL, PRIMARY KEY (tenant,id));
        CREATE TABLE delivered (subscriber text, seq bigint, PRIMARY KEY (subscriber,seq));
        """ + options.SchemaSql);
    await create.ExecuteNonQueryAsync();
}
var repository = new PostgresEntityRepository(entity, new(new("shipping"), db, "shipping"), mapping);
var store = new PostgresEntityOutboxRepository(repository, await options.BindAsync(db));
var version = Environment.GetEnvironmentVariable("EVENT_VERSION")!;
var provenance = new ExecutionProvenance(new("shipping", version), new("shipping/order"), DocumentOrigin.Generated);
var document = InteractionContractDocuments.Create(new("shipping/shipped"), new(version),
    new DomainEventContractDefinition(new(new ValueContract(new ScalarTypeRef(ScalarTypeKind.String)),
        new($"shipped/v{version}"))), provenance);
var contract = new ExecutionDefinitionReference(document.Metadata.DefinitionId,
    document.Metadata.RevisionId, document.Metadata.Fingerprint);
InteractionContractCatalog.TryCreate([document], out var contracts);
var transition = TransitionAuthoring.Create<Order, Ship, string>(entity.Shape,
    new(new("shipping/ship"), new(version), new("body"), provenance), t => t
        .Requires(new("available"), (o, s) => s.Quantity > 0 && s.Quantity <= o.Remaining, (o, s) => "denied")
        .Set(new("subtract"), o => o.Remaining, (o, s) => o.Remaining - s.Quantity)
        .Emit(new("shipped"), contract, (o, s) => s.Payload)
        .Return(new("accepted"), TransitionOutcomeDisposition.Applied, (o, s) => "ok"));
var plan = transition.Compile().Plan!;

// The probe retains all receipts. Read through the SDK cursor, including gaps.
async Task<List<Delivery>> History(long after = 0)
{
    var entries = new List<Delivery>();
    while (true)
    {
        var page = await store.ReadOutbox(OperationContext.Create(), after);
        if (page.IsEmpty) return entries;
        foreach (var entry in page)
        {
            var envelope = (DomainEventEnvelope)entry.Commit.Envelopes.Single();
            entries.Add(new(entry.Sequence, JsonSerializer.Deserialize<Shipment>(
                envelope.Payload.Value!.Value.GetRequiredString())!));
            after = entry.Sequence;
        }
    }
}

app.MapPost("/orders/{id}/pack", async (string id) =>
{
    var state = entity.CreateState(id, ObservationValue.FromObject(new Order(id, "local", 3)).Fields!, 0);
    await store.Upsert(OperationContext.Create(), new(state.Snapshot));
    return new { id };
});
app.MapGet("/orders/{id}/history", async (string id) => new {
    quantities = (await History()).Where(x => x.Event.Id == id).Select(x => x.Event.Quantity)
});
app.MapGet("/orders/{id}/shipping", async (string id) =>
{
    var snapshot = await store.TryGet(OperationContext.Create(), id, new(partitionKey: "local"));
    var remaining = snapshot!.Entity.Observation.GetField("Remaining").GetInt64();
    return new { id, status = remaining == 0 ? "Shipped" : "Packed", held = false, remaining };
});
app.MapPost("/orders/{id}/ship", async Task<IResult> (string id, Request input, HttpContext http) =>
{
    var context = OperationContext.Create();
    var receipt = new { id, input.Key, input.Quantity };
    var shipment = new Shipment(id, input.Key, input.Quantity, version == "2" ? "each" : null);
    var payload = version == "2" ? JsonSerializer.Serialize(shipment)
        : JsonSerializer.Serialize(new { shipment.Id, shipment.Key, shipment.Quantity });
    var command = PortableValue.Concrete(plan.Definition.Input, ObservationValue.FromObject(new Ship(input.Quantity, payload)));
    while (true)
    {
        var before = (await store.TryGet(context, id, new(partitionKey: "local")))!;
        var prior = (await History()).SingleOrDefault(x => x.Event.Id == id && x.Event.Key == input.Key);
        if (prior != null) return prior.Event.Quantity == input.Quantity ? Results.Ok(receipt)
            : Results.Conflict(new { code = "KeyReused" });
        var identity = $"shipment/{id.Length}:{id}/{input.Key}";
        var decision = TransitionReferenceInterpreter.DecideFullState(plan, new(identity), command,
            PortableValue.Concrete(plan.Definition.Observation, ObservationValue.FromObject(before.Entity.Observation.Fields)));
        if (decision.Kind == TransitionDecisionKind.AdmissionRejected) return Results.Conflict(new { code = "NotShippable" });
        var outcome = decision.Evidence.Trace.Last(x => x.Kind == TransitionTraceEventKind.OutcomeReturned).Node;
        var policy = new TransitionEmissionLoweringPolicy((intent, _) => new(new(identity),
            new TransitionInteractionOrigin(plan.DefinitionReference, intent.Node,
                new(new(entity.Shape.Id.Value), before.Entity.EntityId), outcome),
            new(identity), null, new("shipping", "local"), new(identity), null,
            new(InteractionDurabilityDemand.Durable, InteractionVisibilityDemand.AfterOriginCommit), provenance));
        var validation = TransitionEmissionEnvelopeLowerer.TryLower(decision, contracts!, policy, out var envelopes);
        if (!validation.IsValid) throw new InvalidOperationException(string.Join(",", validation.Diagnostics));
        var next = TransitionStateProjector.ApplyToEntity(entity, id, decision, before.Entity).Snapshot;
        try
        {
            await store.UpsertWithOutbox(context, new(new(next, before.ConcurrencyToken), envelopes));
            if (http.Request.Headers.ContainsKey("x-drop-response")) http.Abort();
            return Results.Ok(receipt);
        }
        catch (ObservationConcurrencyConflictException) { /* Reload state and receipt together on contention. */ }
    }
});

await app.StartAsync();
Console.WriteLine(app.Urls.Single());
var subscribers = JsonSerializer.Deserialize<string[]>(Environment.GetEnvironmentVariable("SUBSCRIBERS")!)!;
using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(4) };
var receiver = Environment.GetEnvironmentVariable("RECEIVER");
var dispatch = subscribers.Length == 0 ? Task.Delay(Timeout.Infinite) : Dispatch();
var completed = await Task.WhenAny(app.WaitForShutdownAsync(), dispatch);
await completed;

// One application process. Chain work only for the same subscriber and order.
// After a crash, replay the retained cursor from zero and skip durable acknowledgements.
async Task Dispatch()
{
    var tails = new Dictionary<(string subscriber, string id), Task>();
    long cursor = 0;
    while (true)
    {
        foreach (var row in await History(cursor))
        {
            foreach (var subscriber in subscribers)
            {
                var key = (subscriber, row.Event.Id);
                tails[key] = Send(tails.GetValueOrDefault(key, Task.CompletedTask), subscriber, row);
            }
            cursor = row.Sequence;
        }
        foreach (var task in tails.Values.Where(x => x.IsFaulted)) await task;
        await Task.Delay(50);
    }
}

async Task Send(Task previous, string subscriber, Delivery row)
{
    await previous;
    await using var check = db.CreateCommand("SELECT 1 FROM delivered WHERE subscriber=$1 AND seq=$2");
    check.Parameters.AddWithValue(subscriber);
    check.Parameters.AddWithValue(row.Sequence);
    if (await check.ExecuteScalarAsync() != null) return;
    var e = row.Event;
    object body = subscriber == "analytics" ? e : new { e.Id, e.Key, e.Quantity };
    while (true)
    {
        try
        {
            using var response = await client.PostAsJsonAsync($"{receiver}/{subscriber}", body);
            if (response.IsSuccessStatusCode) break;
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException) { }
        await Task.Delay(250);
    }
    await using var ack = db.CreateCommand("INSERT INTO delivered VALUES ($1,$2)");
    ack.Parameters.AddWithValue(subscriber);
    ack.Parameters.AddWithValue(row.Sequence);
    await ack.ExecuteNonQueryAsync();
}

record Order(string Id, string Tenant, long Remaining);
record Request(string Key, long Quantity);
record Ship(long Quantity, string Payload);
record Shipment(string Id, string Key, long Quantity, string? Unit);
record Delivery(long Sequence, Shipment Event);
