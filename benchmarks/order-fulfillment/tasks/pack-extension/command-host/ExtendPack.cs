using Cohesive.Adapters.AspNet.Services;
using Cohesive.Processes.Authoring;
using Cohesive.Processes.IR;
using Cohesive.Relations.Authoring;
using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.Model;

namespace Fulfillment.Application;

public enum ExtendPackOutcome
{
    Missing,
    Ineligible,
    NoReservation,
    AmbiguousReservation,
    StockUnavailable,
    Accepted
}

internal sealed record ExtendedPack(string Id, string Sku, int Quantity, int Remaining, int AvailableStock);
internal sealed record PackReservation(string Id, string Sku, int Quantity);

public sealed partial class ExtendPack : QueryModel
{
    public const int Target = 5;

    readonly FulfillmentDomain domain;
    public Transition<InventoryItem, StockQuantity, bool> Stock { get; }
    readonly Transition<Order, StockQuantity, bool> extendOrder;
    readonly Transition<Reservation, StockQuantity, bool> extendReservation;
    internal readonly ProcessQuery<string, QueryMatch<PackReservation>> ByOrder;

    public ExtendPack(FulfillmentDomain domain)
    {
        this.domain = domain;
        var rows = Queries.WithInput<string>("orderId").Array("fulfillment/extend-pack/reservations", (q, input) =>
            q.Source(domain.Reservations)
                .Where(r => r.Partition == OrderCommands.Partition && r.OrderId == input.Value)
                .Select(r => new PackReservation(r.Id, r.Sku, r.Quantity)));
        ByOrder = ProcessQuery.Match(rows, new("1"), maximumBytes: int.MaxValue);

        Stock = domain.Inventory.Transition<StockQuantity, bool>(new("fulfillment/extend-pack/stock"), new("1"), t => t
            .Requires((item, input) => item.MaxPerOrder >= ExtendPack.Target && input.Quantity > 0
                && item.Available >= input.Quantity, (_, _) => false)
            .Set(new("available"), item => item.Available, (item, input) => item.Available - input.Quantity)
            .Return(true));
        extendOrder = domain.Orders.Transition<StockQuantity, bool>(new("fulfillment/extend-pack/order"), new("1"), t => t
            .Requires((order, input) => order.Status == OrderStatus.Packed && !order.ShippingHold
                && order.Remaining == input.Quantity && input.Quantity > 0 && input.Quantity < Target, (_, _) => false)
            .Set(new("remaining"), order => order.Remaining, Target)
            .Return(true));
        extendReservation = domain.Reservations.Transition<StockQuantity, bool>(new("fulfillment/extend-pack/reservation"), new("1"), t => t
            .Requires((r, input) => r.Quantity == input.Quantity && input.Quantity > 0 && input.Quantity < Target, (_, _) => false)
            .Set(new("quantity"), r => r.Quantity, Target)
            .Return(true));
    }

    void Declare()
    {
        Process.Atomic<string, ExtendPackOutcome>("Command", async (process, id) =>
        {
            var order = await process.PointRead(domain.Orders, id);
            if (order.Entity == null) return ExtendPackOutcome.Missing;
            if (order.Entity.Status != OrderStatus.Packed || order.Entity.ShippingHold)
                return ExtendPackOutcome.Ineligible;

            var reservations = await process.Query(ByOrder, id);
            if (reservations.IsAmbiguous) return ExtendPackOutcome.AmbiguousReservation;
            if (reservations.Row == null) return ExtendPackOutcome.NoReservation;
            var quantity = reservations.Row.Quantity;
            if (quantity <= 0 || quantity != order.Entity.Remaining || quantity > Target)
                return ExtendPackOutcome.Ineligible;
            if (quantity == Target) return ExtendPackOutcome.Accepted;

            var needed = Target - quantity;
            var stock = await process.PointRead(domain.Inventory, reservations.Row.Sku);
            if (stock.Entity == null) return ExtendPackOutcome.StockUnavailable;
            if (stock.Entity.MaxPerOrder < Target || stock.Entity.Available < needed)
                return ExtendPackOutcome.StockUnavailable;

            await process.Transition(Stock, reservations.Row.Sku, new StockQuantity(needed));
            await process.Transition(extendOrder, id, new StockQuantity(quantity));
            await process.Transition(extendReservation, reservations.Row.Id, new StockQuantity(quantity));
            return ExtendPackOutcome.Accepted;
        }, id: "fulfillment/extend-pack", isolation: ProcessIsolation.Serializable);
    }
}

internal sealed partial class OrderCommands
{
    partial void Map(WebApplication app)
    {
        var pack = new ExtendPack(Domain);
        var extendPack = Prepare(pack.Command, pack.ByOrder.Reference);
        app.MapGroup("").AddEndpointFilter(async (invocation, next) =>
        {
            var headers = invocation.HttpContext.Request.Headers["X-Warehouse-Role"];
            if (headers.Count != 1 || headers[0] != "supervisor")
                return Results.Json(new ErrorResponse("Forbidden"), statusCode: StatusCodes.Status403Forbidden);
            return await next(invocation);
        }).MapAtomicPost<ExtendPackOutcome>("/orders/{id}/extend-pack", extendPack.ExecuteAsync,
            (context, _) => ValueTask.FromResult(CanWrite(context)),
            responses => responses.NotFound(ExtendPackOutcome.Missing)
                .On(ExtendPackOutcome.Ineligible, () => Results.Conflict(new ErrorResponse("Ineligible")))
                .On(ExtendPackOutcome.NoReservation, () => Results.Conflict(new ErrorResponse("NoReservation")))
                .On(ExtendPackOutcome.AmbiguousReservation, () => Results.Conflict(new ErrorResponse("AmbiguousReservation")))
                .On(ExtendPackOutcome.StockUnavailable, () => Results.Conflict(new ErrorResponse("StockUnavailable")))
                .OnSuccess(async (id, token) =>
                {
                    var order = await ReadDetails(id, token);
                    var reservation = order!.Reservations.Single();
                    return Results.Ok(new ExtendedPack(id, reservation.Sku, ExtendPack.Target,
                        ExtendPack.Target, reservation.AvailableStock));
                }, ExtendPackOutcome.Accepted));
    }
}
