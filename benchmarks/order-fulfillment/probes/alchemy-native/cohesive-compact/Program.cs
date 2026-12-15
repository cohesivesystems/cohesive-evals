using System.Text.Json;
using Cohesive.Adapters.AspNet.Entities;
using Cohesive.Adapters.Postgres;
using Cohesive.Execution;
using Cohesive.Prelude;
using Cohesive.Storage;
using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.IR;
using Npgsql;

var builder = WebApplication.CreateBuilder();
builder.Logging.ClearProviders().AddConsole(o => o.LogToStandardErrorThreshold = LogLevel.Trace);
builder.Logging.SetMinimumLevel(LogLevel.Warning);
builder.WebHost.UseUrls("http://127.0.0.1:0");
var app = builder.Build();
var url = new Uri(Environment.GetEnvironmentVariable("CLUSTER_DATABASE_URL")!);
await using var db = NpgsqlDataSource.Create(new NpgsqlConnectionStringBuilder {
    Host = url.Host, Port = url.Port, Database = url.AbsolutePath[1..],
    Username = url.UserInfo.Split(':')[0], Password = url.UserInfo.Split(':')[1]
}.ConnectionString);
var orders = new DomainModelBuilder().Version("1").Entity<Order>("orders");
var store = await PostgresCommandStore.OpenAsync(orders, app.Services, db, "orders", "shipping", "local",
    args[0] == "start" ? PostgresSchemaInitialization.CreateIfMissing : PostgresSchemaInitialization.ValidateOnly);
var version = Environment.GetEnvironmentVariable("EVENT_VERSION")!;
EntityCommand<Order, Ship, string> Build(string revision) => orders.Command<Ship, string>(t =>
{
    t.Requires((o, c) => c.Quantity > 0 && c.Quantity <= o.Remaining, (_, _) => "NotShippable")
        .Set(o => o.Remaining, (o, c) => o.Remaining - c.Quantity);
    if (revision == "1") t.Emit((_, c) => new Shipped(c.Key, c.Quantity));
    else t.Emit(InteractionContractAuthoring.CreateDomainEvent<ShippedV2>(
        new($"{orders.Definition.Shape.Id.Value}/events/shipped"), new("2")),
        (_, c) => new ShippedV2(c.Key, c.Quantity, "each"));
    t.Return("ok");
}, revision: revision);
var authority = new InteractionAuthorityScope("shipping", "local");
var command = new PreparedEntityCommand<Order, Ship, string>(Build(version), store.Repository, authority,
    (_, request) => ValueTask.FromResult(request.AuthorityScope == authority),
    replayFrom: version == "2" ? Build("1").Transition.Reference : null);
var states = new TypedEntityRepository<Order>(store.Repository);
app.Use(async (http, next) =>
{
    if (http.Request.Headers.ContainsKey("x-drop-response"))
        http.Response.OnStarting(() => { http.Abort(); return Task.CompletedTask; });
    await next();
});
var api = app.MapGroup("/orders");
api.MapCommand(command, c => c.Key, (id, c, result) =>
{
    if (result.Operation?.Disposition == EntityTransitionOperationDisposition.IdentityConflict)
        return Results.Conflict(new { code = "KeyReused" });
    return result.Receipt?.Commit.DecisionKind switch {
        TransitionDecisionKind.Applied => Results.Ok(new { id, c.Key, c.Quantity }),
        TransitionDecisionKind.AdmissionRejected => Results.Conflict(new { code = "NotShippable" }),
        _ => Results.StatusCode(500)
    };
}, retryConflicts: 4);
api.MapPost("/{id}/pack", async (string id) =>
{
    await states.Upsert(OperationContext.Create(), new Order(id, "local", 3));
    return new { id };
});
api.MapGet("/{id}/shipping", async (string id) =>
{
    var order = await states.TryGetEntity(OperationContext.Create(), id, new(partitionKey: "local"));
    var remaining = order!.Remaining;
    return new { id, remaining, held = false, status = remaining == 0 ? "Shipped" : "Packed" };
});
static ShippedV2 Decode(PostgresEntityOutboxEntry row) =>
    ((DomainEventEnvelope)row.Commit.Envelopes.Single()).Payload.Value!.Value.Deserialize<ShippedV2>()!;
api.MapGet("/{id}/history", async (string id) =>
{
    var quantities = new List<long>();
    long after = 0;
    while (true)
    {
        var page = await store.Repository.ReadOutbox(OperationContext.Create(), after);
        if (page.IsEmpty) return new { quantities };
        quantities.AddRange(page.Where(r => r.Commit.Entity.Entity.EntityId.Value == id).Select(r => Decode(r).Quantity));
        after = page[^1].Sequence;
    }
});

using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(4) };
var receiver = Environment.GetEnvironmentVariable("RECEIVER");
async Task<bool> Deliver(string name, PostgresEntityOutboxEntry row, CancellationToken ct)
{
    var id = row.Commit.Entity.Entity.EntityId.Value;
    var e = Decode(row);
    object body = name == "analytics" ? new { id, e.Key, e.Quantity, e.Unit } : new { id, e.Key, e.Quantity };
    try
    {
        using var response = await client.PostAsJsonAsync($"{receiver}/{name}", body, ct);
        return response.IsSuccessStatusCode;
    }
    catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException) { return false; }
}
await app.StartAsync();
Console.WriteLine(app.Urls.Single());
var subscribers = JsonSerializer.Deserialize<string[]>(Environment.GetEnvironmentVariable("SUBSCRIBERS")!)!;
var parallelism = int.Parse(Environment.GetEnvironmentVariable("SUBSCRIBER_PARALLELISM") ?? "4");
var workers = subscribers.Select(name => store.SubscribeAsync(name, (row, ct) => Deliver(name, row, ct),
    app.Lifetime.ApplicationStopping, parallelism));
var completed = await Task.WhenAny(workers.Append(app.WaitForShutdownAsync()));
await completed;

record Order(string Id, string Tenant, long Remaining);
record Ship(string Key, long Quantity);
record Shipped(string Key, long Quantity);
record ShippedV2(string Key, long Quantity, string? Unit);
