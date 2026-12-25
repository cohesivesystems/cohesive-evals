using Cohesive.Adapters.Postgres;
using Cohesive.Api.Execution.Services;
using Cohesive.Adapters.Postgres.Services;
using Cohesive.Prelude;
using Cohesive.Storage;
using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.Model;

namespace Fulfillment.Application;

internal sealed partial class PartnerOrders
{
    internal sealed record Plan(string Id, string Partner, string ExternalId, int Revision, string Patch,
        string Date, string Note, bool WithdrawDate, bool WithdrawNote);
    internal enum PlanResult { Applied, Replay, Missing, Conflict }

    readonly Transition<AcceptedOrder, Plan, PlanResult> propose =
        domain.Intake.Transition<Plan, PlanResult>(new("intake/plan"), new("1"), t => t
            .Requires((s, p) => s.Partner == p.Partner && s.ExternalId == p.ExternalId, (_, _) => PlanResult.Conflict)
            .Requires((s, p) => s.PlanRevision != p.Revision || s.PlanPatch == p.Patch, (_, _) => PlanResult.Conflict)
            .Requires((s, p) => p.Revision > s.PlanRevision, (_, _) => PlanResult.Replay)
            .Set(s => s.PlanRevision, (_, p) => p.Revision)
            .Set(s => s.PlanPatch, (_, p) => p.Patch)
            .Set(s => s.PlanDate, (s, p) => p.WithdrawDate ? "" : p.Date != "" ? p.Date : s.PlanDate)
            .Set(s => s.PlanNote, (s, p) => p.WithdrawNote ? "" : p.Note != "" ? p.Note : s.PlanNote)
            .Return(PlanResult.Applied));

    void MapPlanning(WebApplication app, PostgresPersistenceRegistration persistence)
    {
        var plan = persistence.PrepareAtomic(PlanOrder, new("fulfillment", Partition),
            (context, row) => ValueTask.FromResult(row.PartitionKey == Partition
                && context.GetAuditAttribution()?.Source == "planning"), TimeSpan.FromSeconds(5));

        app.MapPost("/orders/{id}/planning", async (string id, PlanningUpdate input, OperationContext context) =>
        {
            if (context.GetAuditAttribution()?.Source != "planning") return Results.StatusCode(403);
            if (!input.Valid) return Results.BadRequest();
            var result = await plan.ExecuteAsync(context, new Plan(id, input.Partner, input.ExternalId,
                input.Revision, input.Patch(), input.RequestedShipDate ?? "", input.DeliveryNote ?? "",
                input.WithdrawDate, input.WithdrawNote));
            return result.RequireResult() switch
            {
                PlanResult.Missing => Results.NotFound(),
                PlanResult.Conflict => Results.Conflict(),
                _ => Results.NoContent()
            };
        });
    }
}
