using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using Cohesive.Adapters.Postgres;
using Cohesive.Adapters.Postgres.Integrations;
using Cohesive.Prelude;
using Cohesive.Integrations.Authoring;
using Cohesive.Model;
using Cohesive.Storage;
using Cohesive.Transitions.Authoring;
using Npgsql;

namespace Fulfillment.Application;

internal sealed record PartnerIntent(string OrderId, byte[] Sku, int Quantity);
internal sealed record PartnerReservation(string OrderId, string Partition, byte[] Sku,
    int Quantity, string DeliveryIdentity, string Reference);

internal static class PartnerReservations
{
    const string Partition = FulfillmentStoragePolicy.LocalPartition;
    sealed record Request(string Sku, [property: JsonNumberHandling(JsonNumberHandling.Strict)] int Quantity);

    public static void Register(WebApplicationBuilder builder)
    {
        var services = builder.Services;
        var site = builder.Configuration["PartnerSite"];
        var selected = builder.Configuration[$"PartnerRoutes:{site}"]
            ?? throw new InvalidOperationException("Missing warehouse assignment.");
        RegisterClient("North", 8181);
        RegisterClient("South", 8182);

        var model = new PartnerInventory();
        var orders = new DomainModelBuilder().Entity<PartnerReservation>("partner/reservation");
        var mapping = PostgresEntityRepositoryMapping.For(orders).Table("public", "partner_reservations")
            .Identity(r => r.OrderId, "order_id").Partition(r => r.Partition, "partition_key")
            .Column(r => r.Sku, "sku").Column(r => r.Quantity, "quantity")
            .Column(r => r.DeliveryIdentity, "provider_key").Column(r => r.Reference, "provider_reference").Build();
        var bindings = PostgresPersistenceBindings.Define(new("partners"), p => p.Entity(orders, mapping));
        var complete = orders.Transition<PartnerReceipt, bool>(new("partner/confirm"), new("1"), t => t
            .Requires((r, _) => r.Reference == "", (_, _) => false)
            .Set(new("record"), r => r.Reference, (_, receipt) => receipt.Reference).Return(true));
        var reserve = orders.RequestEffect(model.Reserve, key: r => r.DeliveryIdentity,
            input: r => new(r.OrderId, r.Sku, r.Quantity), record: complete,
            receipt: r => r.Reference, reference: result => result.Reference);

        services.AddSingleton(p => bindings.Bind(p.GetRequiredService<NpgsqlDataSource>(), authority: "partner"));
        services.AddSingleton(p => p.GetRequiredService<PostgresPersistenceRegistration>().Repository(orders));
        services.AddSingleton(p =>
        {
            var clients = p.GetRequiredService<IHttpClientFactory>();
            var json = new JsonSerializerOptions(JsonSerializerDefaults.Web) { Converters = { new Utf8Sku() } };
            IdempotentJsonRequest<PartnerIntent, PartnerReceipt> Bind(string name) =>
                model.Reserve.BindIdempotentJson(clients.CreateClient(name), "reservations", "reservations/by-key", json);
            return new RequestProviders<PartnerIntent, PartnerReceipt>(
                ("North", "north-v1", Bind("North")), ("South", "south-v1", Bind("South")));
        });
        services.AddSingleton(p => p.GetRequiredService<RequestProviders<PartnerIntent, PartnerReceipt>>().Select(selected));
        services.AddHostedService(p => p.GetRequiredService<PostgresPersistenceRegistration>().DeliverFrom(
            orders, Partition, p.GetRequiredService<ILogger<PartnerReservation>>(), routes =>
            {
                routes.RequireAll(model);
                routes.Bind(reserve, p.GetRequiredService<RequestProviders<PartnerIntent, PartnerReceipt>>());
            }, new() { Parallelism = 8 }));

        void RegisterClient(string name, int port) => services.AddHttpClient(name, client =>
        {
            client.BaseAddress = new Uri($"http://127.0.0.1:{port}/");
            client.Timeout = TimeSpan.FromSeconds(1);
        }).ConfigurePrimaryHttpMessageHandler(() => new HttpClientHandler { AllowAutoRedirect = false });
    }

    public static void Map(WebApplication app)
    {
        const string route = "/orders/{id}/partner-reservation";
        var repository = app.Services.GetRequiredService<IEntityRepository<PartnerReservation>>();
        var destination = app.Services.GetRequiredService<RequestDestination>();
        var read = new EntityReadOptions(partitionKey: Partition);
        app.MapPost(route, async (string id, Request request, IFulfillmentBackend backend) =>
        {
            if (string.IsNullOrWhiteSpace(request.Sku) || request.Quantity <= 0) return Results.BadRequest();
            if (await backend.GetOrder(id) is null) return Results.NotFound();
            var context = OperationContext.Create();
            var sku = Encoding.UTF8.GetBytes(request.Sku);
            var candidate = new PartnerReservation(id, Partition, sku, request.Quantity,
                destination.Pin(Guid.NewGuid().ToString("D")), "");
            try
            {
                await repository.Create(context, repository.EntityDefinition.CreateSnapshot(id, candidate),
                    EntityCreationPolicy.IfAbsent);
            }
            catch (ObservationConcurrencyConflictException)
            {
                var current = await repository.TryGetEntity(context, id, read);
                if (current is null || current.Quantity != request.Quantity || !current.Sku.SequenceEqual(sku))
                    return Results.Conflict();
            }
            return Results.StatusCode(StatusCodes.Status202Accepted);
        });
        app.MapGet(route, async (string id) =>
        {
            var current = await repository.TryGetEntity(OperationContext.Create(), id, read);
            if (current is null) return Results.NotFound();
            return current.Reference.Length == 0
                ? Results.Ok(new { state = "Pending", reference = (string?)null, revision = 0 })
                : Results.Ok(new { state = "Reserved", reference = current.Reference, revision = 1 });
        });
    }

    // v1 stores UTF-8 bytes so even embedded NULs survive PostgreSQL. Only the wire uses JSON text.
    sealed class Utf8Sku : JsonConverter<byte[]>
    {
        public override byte[] Read(ref Utf8JsonReader reader, Type type, JsonSerializerOptions options) =>
            Encoding.UTF8.GetBytes(reader.GetString() ?? throw new JsonException());
        public override void Write(Utf8JsonWriter writer, byte[] value, JsonSerializerOptions options) =>
            writer.WriteStringValue(value);
    }
}
