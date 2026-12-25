using System.Security.Claims;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Serialization;
using Cohesive.Adapters.Postgres;
using Cohesive.Adapters.Postgres.Services;
using Cohesive.Execution;
using Cohesive.Model;
using Cohesive.Prelude;
using Cohesive.Processes.Authoring;
using Cohesive.Storage;
using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.Model;

namespace Fulfillment.Application;

[DomainEntity(typeof(FulfillmentDomain), "example/intake")]
internal sealed record AcceptedOrder(
    [property: JsonPropertyName("id")] string Id,
    [property: JsonPropertyName("partition")] string Partition,
    string Partner, string ExternalId, int Revision, string Sku, int Quantity);

internal enum Acceptance { Accepted, Replay, Conflict }

internal sealed partial class PartnerOrders(FulfillmentDomain domain)
{
    const string Partition = FulfillmentStoragePolicy.LocalPartition;
    internal sealed record Incoming(string ExternalId, int Revision, string Sku, int Quantity);
    internal sealed record Receipt(string OrderId, string Partner, string ExternalId, int Revision);

    readonly Transition<AcceptedOrder, AcceptedOrder, bool> remember =
        domain.Intake.Transition<AcceptedOrder, bool>(new("intake/remember"), new("1"), t => t
            .CreatesFrom(new("receipt"), x => new AcceptedOrder(x.Id, x.Partition, x.Partner, x.ExternalId,
                x.Revision, x.Sku, x.Quantity))
            .Return(true));

    void Declare()
    {
        Process.Atomic<AcceptedOrder, Acceptance>("Accept", async (process, input) =>
        {
            // Lock this SKU before reading the receipt. A waiting duplicate sees the winner,
            // even if the first order consumed the last available unit.
            var stock = await process.PointRead(domain.Inventory, input.Sku);
            if (stock.Entity == null) return Acceptance.Conflict;
            var prior = await process.PointRead(domain.Intake, input.Id);
            if (prior.Entity != null)
            {
                if (prior.Entity.Partner == input.Partner && prior.Entity.ExternalId == input.ExternalId
                    && prior.Entity.Revision == input.Revision && prior.Entity.Sku == input.Sku
                    && prior.Entity.Quantity == input.Quantity)
                    return Acceptance.Replay;
                return Acceptance.Conflict;
            }

            await process.Transition(domain.InventoryTransitions.Reserve, input.Sku, new StockQuantity(input.Quantity));
            await process.Transition(domain.OrderTransitions.OpenSubmitted, input.Id, input);
            await process.Transition(domain.ReservationTransitions.Create, input.Id,
                new Reservation(input.Id, input.Partition, input.Id, input.Sku, input.Quantity));
            await process.Transition(remember, input.Id, input);
            return Acceptance.Accepted;
        }, id: "intake/accept", revision: "1");
    }

    public void Map(WebApplication app, PostgresPersistenceRegistration persistence)
    {
        var receipts = persistence.Repository(domain.Intake);
        var accept = persistence.PrepareAtomic(Accept, new("fulfillment", Partition),
            (context, row) => ValueTask.FromResult(row.PartitionKey == Partition
                && context.GetAuditAttribution()?.Source == "partner"), TimeSpan.FromSeconds(5));

        app.Use(async (http, next) =>
        {
            if (http.User.HasClaim("origin", "partner") && http.Request.Path != "/partner/submit-order")
                http.Response.StatusCode = 403;
            else
                await next(http);
        });
        app.MapGet("/orders/{id}/origin", async (string id, ClaimsPrincipal user, OperationContext context) =>
        {
            if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
            var prior = await receipts.TryGetEntity(context, id, new(partitionKey: Partition));
            return prior is null ? Results.NotFound() : Results.Ok(ToReceipt(prior));
        });
        app.MapPost("/partner/submit-order", async (Incoming input, HttpContext http, OperationContext context) =>
        {
            if (!http.User.HasClaim("origin", "partner")) return Results.StatusCode(403);
            if (input.Revision != 1 || input.Quantity <= 0 || string.IsNullOrWhiteSpace(input.ExternalId)
                || input.ExternalId.Length > 128 || string.IsNullOrWhiteSpace(input.Sku) || input.Sku.Length > 128
                || input.ExternalId.Contains('\0') || input.Sku.Contains('\0'))
                return Results.BadRequest();

            var partner = http.User.FindFirstValue(ClaimTypes.NameIdentifier)!;
            var key = JsonSerializer.SerializeToUtf8Bytes(new { partner, input.ExternalId, input.Revision });
            var id = Convert.ToHexString(SHA256.HashData(key));
            var order = new AcceptedOrder(id, Partition, partner, input.ExternalId, input.Revision, input.Sku, input.Quantity);
            var result = await accept.ExecuteAsync(context, order);
            if (result.IsTransitionRejected) return Results.Conflict();
            // Different SKUs may race under distinct stock locks. The creation fence picks one.
            if (result.Execution.Evidence.CompletedOperations.Values.Any(op => op.Failure?.Code == "processes.atomic.conflict"))
                return Results.Conflict();
            var outcome = result.RequireResult();
            if (outcome == Acceptance.Conflict) return Results.Conflict();
            return Results.Ok(ToReceipt(order));
        });
    }

    static Receipt ToReceipt(AcceptedOrder order) => new(order.Id, order.Partner, order.ExternalId, order.Revision);
}
