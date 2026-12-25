using Cohesive.Adapters.AspNet;
using Cohesive.Identity;
using Cohesive.Prelude;
using Fulfillment.Application;
using Microsoft.AspNetCore.Authorization;
using Npgsql;

// Run only in an empty, disposable database. No external payment worker is registered.
await using var db = NpgsqlDataSource.Create(Environment.GetEnvironmentVariable("CHECK_DB")
    ?? throw new InvalidOperationException("Set CHECK_DB to an empty PostgreSQL database."));
await using var setup = db.CreateCommand("""
    CREATE TABLE cohesive_orders (
        order_id text, partition_key text, status text, shipping_hold bool,
        remaining integer, released integer, cancelled_units integer,
        observation_version bigint, PRIMARY KEY(partition_key, order_id));
    CREATE TABLE cohesive_payment_settlements (
        order_id text, partition_key text, authorization_reference text, capture_key text,
        refund_key text, refund_requested bool, capture_reference text, refund_reference text,
        observation_version bigint, PRIMARY KEY(partition_key, order_id));
    INSERT INTO cohesive_orders VALUES ('probe','local','Draft',false,1,0,0,1);
    INSERT INTO cohesive_payment_settlements VALUES ('probe','local','auth','c','r',false,'','',1);
    """);
await setup.ExecuteNonQueryAsync();

foreach (var (tenant, partition, permission, expected) in new[]
{
    ("local", "local", "fulfillment.write", 202),
    ("other", "other", "fulfillment.write", 403),
    ("local", "other", "fulfillment.write", 403),
    ("local", "local", "fulfillment.read", 403),
    ("local", "local", null, 403)
})
{
    await using var reset = db.CreateCommand("""
        UPDATE cohesive_payment_settlements SET refund_requested=false, observation_version=1
        """);
    await reset.ExecuteNonQueryAsync();
    var actor = new PrincipalRef("tester", PrincipalKind.User);
    var scope = new ScopeRef(tenant, "demo", PartitionKey: partition);
    var identity = new IdentityContext(actor,
        EffectiveScope: new([scope], ScopeSelectionMode.Single, ScopeSelectionSource.Ambient),
        Grants: permission is null ? [] : [new(actor, scope, [permission], "test")]);

    var builder = WebApplication.CreateSlimBuilder();
    builder.Logging.ClearProviders();
    builder.Services.AddSingleton(db);
    builder.Services.AddPaymentSettlements();
    builder.Services.AddRequestOperationContext();
    builder.Services.AddFixedRequestIdentity(identity);
    await using var app = builder.Build();
    HostSetup.Configure(app);
    app.MapPaymentSettlements();
    app.Urls.Add("http://127.0.0.1:0");
    await app.StartAsync();
    var endpoint = ((IEndpointRouteBuilder)app).DataSources.SelectMany(s => s.Endpoints)
        .OfType<RouteEndpoint>().Single(e => e.RoutePattern.RawText == "/orders/{id}/refund");
    if (endpoint.Metadata.GetMetadata<IAuthorizeData>()?.Policy != "fulfillment.write")
        throw new InvalidOperationException("Missing refund write policy.");

    using var client = new HttpClient { BaseAddress = new Uri(app.Urls.Single()) };
    using var response = await client.PostAsync("/orders/probe/refund", null);
    var status = (int)response.StatusCode;
    var body = await response.Content.ReadAsByteArrayAsync();
    await using var read = db.CreateCommand("""
        SELECT refund_requested, observation_version FROM cohesive_payment_settlements
        WHERE order_id='probe' AND partition_key='local'
        """);
    await using var row = await read.ExecuteReaderAsync();
    if (!await row.ReadAsync()) throw new InvalidOperationException("Settlement disappeared.");
    var requested = row.GetBoolean(0);
    var version = row.GetInt64(1);
    Console.WriteLine($"{tenant} {partition} {permission ?? "none"} {status} {requested} {version}");
    if (status != expected || requested != (expected == 202) || version != (expected == 202 ? 2 : 1)
        || (expected == 202 && body.Length != 0))
        throw new InvalidOperationException("Unexpected refund admission or persisted state.");
    await app.StopAsync();
}
