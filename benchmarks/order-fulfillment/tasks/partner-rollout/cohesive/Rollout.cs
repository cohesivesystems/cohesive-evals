using Cohesive.Adapters.Postgres;
using Cohesive.Adapters.Postgres.Services;
using Cohesive.Api.Execution.Services;
using Cohesive.Prelude;
using Cohesive.Storage;
using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.Model;


namespace Fulfillment.Application;

internal sealed partial class PartnerOrders
{
    internal sealed record PolicyChange(string Id, string Rule);

    readonly Transition<AcceptedOrder, PolicyChange, bool> selectPolicy =
        domain.Intake.Transition<PolicyChange, bool>(new("intake/select-policy"), new("1"), t => t
            .Set(s => s.DatePolicy, (_, c) => c.Rule)
            .Return(true));

    void MapRollout(WebApplication app, PostgresPersistenceRegistration persistence)
    {
        var ids = WarehouseRoster.North(app.Configuration);
        var apply = persistence.PrepareAtomic(ApplyPreference, new("fulfillment", Partition),
            (context, row) => ValueTask.FromResult(row.PartitionKey == Partition
                && context.GetAuditAttribution()?.Source == "console"), TimeSpan.FromSeconds(5));

        app.MapPost("/warehouses/{warehouse}/delivery-policy", async (string warehouse, OperationContext context) =>
        {
            if (context.GetAuditAttribution()?.Source != "console") return Results.StatusCode(403);
            if (warehouse != "north" || ids.Length == 0) return Results.NotFound();
            foreach (var id in ids)
            {
                var result = await apply.ExecuteAsync(context, new PolicyChange(id, DeliveryPolicy.Preferred.Rule));
                if (!result.RequireResult()) return Results.Conflict();
            }
            return Results.NoContent();
        });
    }
}
