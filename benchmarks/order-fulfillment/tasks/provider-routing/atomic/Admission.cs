using Cohesive.Adapters.AspNet.Services;
using Cohesive.Adapters.Postgres;
using Cohesive.Adapters.Postgres.Services;
using Cohesive.Api.Execution.Services;
using Cohesive.Api.Services;
using Cohesive.Execution;
using Cohesive.Integrations.Authoring;
using Cohesive.Model;
using Cohesive.Processes.Authoring;
using Cohesive.Transitions.Authoring;
using System.Text;
using System.Text.Json.Serialization;

namespace Fulfillment.Application;

internal enum PartnerAdmission { Accepted, Missing, Conflict }

internal sealed partial class ReservationCommands
{
    readonly DomainEntity<Order> orders;
    readonly DomainEntity<PartnerReservation> reservations;
    readonly Transition<PartnerReservation, PartnerReservation, bool> create;

    public ReservationCommands(FulfillmentDomain domain, DomainEntity<PartnerReservation> reservations)
    {
        orders = domain.Orders;
        this.reservations = reservations;
        create = reservations.Transition<PartnerReservation, bool>(new("partner/request"), new("1"), t => t
            .CreatesFrom(new("initial"), i => new PartnerReservation(
                i.OrderId, i.Partition, i.Sku, i.Quantity, i.DeliveryIdentity, ""))
            .Return(true));
    }

    void Declare()
    {
        Process.Atomic<PartnerReservation, PartnerAdmission>("Reserve", async (process, input) =>
        {
            var order = await process.PointRead(orders, input.OrderId);
            if (order.Entity == null) return PartnerAdmission.Missing;
            var prior = await process.PointRead(reservations, input.OrderId);
            if (prior.Entity != null)
            {
                if (prior.Entity.Quantity != input.Quantity || prior.Entity.Sku != input.Sku)
                    return PartnerAdmission.Conflict;
                return PartnerAdmission.Accepted;
            }
            await process.Transition(create, input.OrderId, input);
            return PartnerAdmission.Accepted;
        }, id: "partner/reserve", revision: "1");
    }

    sealed record Request(string Sku, [property: JsonNumberHandling(JsonNumberHandling.Strict)] int Quantity);
    sealed record Status(string State, string? Reference, int Revision);

    public void Map(WebApplication app)
    {
        const string route = "/orders/{id}/partner-reservation";
        const string partition = FulfillmentStoragePolicy.LocalPartition;
        var destination = app.Services.GetRequiredService<RequestDestination>();
        var storage = app.Services.GetRequiredService<PostgresPersistenceRegistration>();
        var service = Service.Define(new("partner/reservations"), new("1"), Reserve.Provenance)
            .Subjects<PartnerAdmission>(new("fulfillment.write"), TimeSpan.FromSeconds(5),
                r => r.Accepted(PartnerAdmission.Accepted).NotFound(PartnerAdmission.Missing).Conflict(PartnerAdmission.Conflict),
                read: new("fulfillment.read"), access: new IdentityServiceInvocationAuthorization("demo", new("partition")))
            .Post("reserve", route, Reserve, (string id, Request body) =>
                new PartnerReservation(id, partition, Convert.ToHexStringLower(Encoding.UTF8.GetBytes(body.Sku)), body.Quantity,
                    destination.Pin(Guid.NewGuid().ToString("D")), ""),
                validate: body => !string.IsNullOrWhiteSpace(body.Sku) && body.Quantity > 0)
            .Get("status", route, reservations, row => row.Reference.Length == 0
                ? new Status("Pending", null, 0) : new Status("Reserved", row.Reference, 1))
            .Build();
        app.MapServices(service, storage.ForServices(), new("partner", partition));
    }
}
