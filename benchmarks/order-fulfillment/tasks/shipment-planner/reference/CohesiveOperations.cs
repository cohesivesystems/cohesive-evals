using Cohesive.Integrations.Authoring;

namespace Fulfillment.Application;

public sealed class ModelOperations : IntegrationModel<PlanRequest>, IShipmentModel
{
    readonly SingleAttemptRequest<PlanRequest,ToolIntent> select;
    readonly SingleAttemptRequest<ProposalContext,ShipmentPlan> propose;

    public ModelOperations(ProviderClient client) : base("dispatch/planner", "1")
    {
        var horizon = TimeSpan.FromMinutes(2);
        var inspection = Request<PlanRequest>("choose-tool").Result<ToolIntent>("chosen").SingleAttempt(horizon);
        var proposal = Request<ProposalContext>("propose").Result<ShipmentPlan>("plan").SingleAttempt(horizon);
        select = inspection.BindSingleAttempt(client.Select);
        propose = proposal.BindSingleAttempt(client.Propose);
    }

    public Task<ToolIntent> Select(PlanRequest input, CancellationToken token) => select.ExecuteAsync(input, token);
    public Task<ShipmentPlan> Propose(ProposalContext input, CancellationToken token) => propose.ExecuteAsync(input, token);
}
