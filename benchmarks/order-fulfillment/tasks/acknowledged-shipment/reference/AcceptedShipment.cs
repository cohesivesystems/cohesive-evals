using Cohesive.Adapters.AspNet.Services;
using Cohesive.Adapters.DurableTask;
using Cohesive.Api.Execution.Services;
using Cohesive.Api.Services;
using Cohesive.Execution;
using Cohesive.Identity;
using Cohesive.Model;
using Cohesive.Prelude;
using Cohesive.Processes.Authoring;
using Cohesive.Processes.IR;
using Microsoft.DurableTask.Client.AzureManaged;
using Microsoft.DurableTask.Worker.AzureManaged;

namespace Fulfillment.Application;

[Process(id: "fulfillment/ship", revision: "1")]
public sealed partial class ShipOrder(FulfillmentDomain domain) : ProcessModel<ShipmentRequest, ShipmentResult>
{
    protected override async ProcessTask<ShipmentResult> Execute(ProcessContext process, ShipmentRequest input)
    {
        var order = await process.PointRead(domain.Orders, input.OrderId);
        if (order.Entity == null)
            return new ShipmentResult(input.OrderId, input.Quantity, "Rejected");
        var outcome = await process.Transition(domain.OrderTransitions.Ship, input.OrderId, new OrderQuantity(input.Quantity));
        if (outcome == ShipOutcome.Shipped)
            return new ShipmentResult(input.OrderId, input.Quantity, "Shipped");
        return new ShipmentResult(input.OrderId, input.Quantity, "Rejected");
    }
}

public sealed partial class FulfillmentBackend
{
    ServiceAcceptedProcessApi<ShipmentRequest, ShipmentResult, ShipmentReceipt> shipmentApi = null!;
    PreparedServiceProcess shipment = null!;

    public void RegisterShipping(IServiceCollection services, string scheduler)
    {
        var process = new ShipOrder(domain);
        var service = Service.Define(new("fulfillment"), new("1"), process.Provenance)
            .Use(new ServiceDependencies().Process(process))
            .Operation("ship").Require(new("fulfillment.write")).Run(process.Definition).ReturnAfterDurableAdmission()
            .Operation("shipment-result").Require(new("fulfillment.read")).ReadResultOf(process.Definition);
        shipmentApi = service.AcceptedApi<ShipmentRequest, ShipmentResult, ShipmentReceipt>(
            "ship", "shipment-result", "/shipments", "/shipments/{instanceId}",
            outcomes: AcceptedProcessResponses.Receipt(link => new ShipmentReceipt(link.ResultToken, link.ResultLocation))
                .InvalidRequest(400, new ErrorResponse("InvalidRequest"))
                .IdentityConflict(409, new ErrorResponse("RequestIdentityConflict")).Pending(202).Missing(404));
        shipment = service.PrepareProcess(process.Definition, RepositoryBindings.Resolve(orders));
        services.AddSingleton<IInteractionAuthorityOperationContextProjector, WorkerIdentity>();
        services.AddCohesiveDurableTaskServices(client => client.UseDurableTaskScheduler(scheduler),
            worker => worker.UseDurableTaskScheduler(scheduler));
    }

    public void MapShipping(WebApplication app)
    {
        var runtime = app.Services.GetRequiredService<IDurableServiceProcessProvider>().Bind(
            shipment, shipmentApi.Declaration, "fulfillment",
            new IdentityServiceInvocationAuthorization("demo", new(FulfillmentDomain.PartitionField)));
        app.MapServiceAcceptedProcess(shipmentApi, runtime, (_, request) =>
        {
            if (!request.Valid) throw new BadHttpRequestException("Invalid shipment request.");
            return AcceptedProcessIntent.FromRequestId(request.RequestId, ObservationValue.FromObject(request));
        }, value => value.Value!.Value.Deserialize<ShipmentResult>()!, (_, requirement) => requirement.Id);
    }

    sealed class WorkerIdentity : IInteractionAuthorityOperationContextProjector
    {
        public OperationContext Project(OperationContext context, InteractionAuthorityScope authority)
        {
            if (authority != new InteractionAuthorityScope("fulfillment", FulfillmentStoragePolicy.LocalPartition))
                throw new UnauthorizedAccessException("Unexpected shipment authority.");
            return context.WithIdentityContext(FulfillmentDemoIdentity.Context);
        }
    }
}
