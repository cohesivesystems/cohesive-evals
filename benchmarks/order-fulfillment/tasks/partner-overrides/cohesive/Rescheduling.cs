using Cohesive.Adapters.Postgres;
using Cohesive.Api.Execution.Services;
using Cohesive.Model;
using Cohesive.Adapters.Postgres.Services;
using Cohesive.Prelude;
using Cohesive.Processes.Authoring;
using Cohesive.Storage;
using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.Model;
using System.Text.Json.Serialization;

namespace Fulfillment.Application;

[DomainEntity(typeof(FulfillmentDomain), "example/skipped-date")]
internal sealed record SkippedDate(
    [property: JsonPropertyName("id")] string Id,
    [property: JsonPropertyName("partition")] string Partition,
    string Requested, string Retained, string ProtectedBy);

internal sealed partial class PartnerOrders
{
    internal sealed record Edit(string Id, string Date, string Operator);
    internal sealed record Submission(AcceptedOrder Order, string DecisionId);

    static string DecisionKey(string id, int revision) => FormattableString.Invariant($"{id}/{revision}");

    readonly Transition<AcceptedOrder, Edit, bool> protect =
        domain.Intake.Transition<Edit, bool>(new("intake/protect"), new("1"), t => t
            .Set(x => x.RequestedShipDate, (_, edit) => edit.Date)
            .Set(x => x.ProtectedBy, (_, edit) => edit.Operator)
            .Return(true));

    readonly Transition<SkippedDate, SkippedDate, bool> explain =
        domain.Decisions.Transition<SkippedDate, bool>(new("intake/skip-date"), new("1"), t => t
            .CreatesFrom(new("decision"), x => new SkippedDate(x.Id, x.Partition, x.Requested, x.Retained, x.ProtectedBy))
            .Return(true));

    void MapDelivery(WebApplication app, PostgresPersistenceRegistration persistence)
    {
        var orders = persistence.Repository(domain.Intake);
        var decisions = persistence.Repository(domain.Decisions);
        var reschedule = persistence.PrepareAtomic(RescheduleOrder, new("fulfillment", Partition),
            (context, row) => ValueTask.FromResult(row.PartitionKey == Partition
                && context.GetAuditAttribution()?.Source == "console"), TimeSpan.FromSeconds(5));

        app.MapPost("/orders/{id}/delivery", async (string id, Reschedule input, OperationContext context) =>
        {
            if (context.GetAuditAttribution() is not { Source: "console" } actor) return Results.StatusCode(403);
            var result = await reschedule.ExecuteAsync(context, new Edit(id, input.RequestedShipDate, actor.Actor));
            return result.RequireResult() ? Results.NoContent() : Results.NotFound();
        });
        app.MapGet("/orders/{id}/delivery", async (string id, HttpContext http, OperationContext context) =>
        {
            if (!http.User.HasClaim("origin", "console")) return Results.StatusCode(403);
            var order = await orders.TryGetEntity(context, id, new(partitionKey: Partition));
            return order is null ? Results.NotFound()
                : Results.Ok(new Delivery(order.RequestedShipDate, order.DeliveryNote, order.ProtectedBy));
        });
        app.MapGet("/orders/{id}/decisions/{revision:int}", async (string id, int revision, HttpContext http,
            OperationContext context) =>
        {
            if (!http.User.HasClaim("origin", "console")) return Results.StatusCode(403);
            var row = await decisions.TryGetEntity(context, DecisionKey(id, revision), new(partitionKey: Partition));
            return row is null ? Results.NotFound()
                : Results.Ok(new DateDecision(row.Requested, row.Retained, row.ProtectedBy, app.Configuration["DeliveryLabel"] ?? "Ship date"));
        });
    }
}
