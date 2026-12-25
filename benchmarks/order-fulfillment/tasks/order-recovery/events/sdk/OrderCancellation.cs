using Cohesive.Processes.Authoring;
using Cohesive.Relations.Authoring;
using Cohesive.Transitions.Authoring;

namespace Fulfillment.Application;

internal enum RemainderOutcome { Missing, Conflict, Applied, Replay }
internal sealed record ReservedStock(string Sku, int Quantity);

internal sealed partial class OrderCancellation(FulfillmentDomain domain)
{
    internal readonly ProcessQuery<string, ReservedStock> Reservation = ProcessQuery.ExactlyOne(
        new QueryModelBuilder().WithInput<string>("orderId").Array("fulfillment/reserved-stock", (q, id) =>
            q.Source(domain.Reservations)
                .Where(r => r.Partition == FulfillmentStoragePolicy.LocalPartition && r.OrderId == id.Value)
                .Select(r => new ReservedStock(r.Sku, r.Quantity))),
        new("1"), maximumBytes: long.MaxValue);

    void Declare()
    {
        Process.Atomic<string, RemainderOutcome>("CancelRemainder", async (process, id) =>
        {
            var order = await process.PointRead(domain.Orders, id);
            if (order.Entity == null)
                return RemainderOutcome.Missing;
            var reservation = await process.Query(Reservation, id);
            if (order.Entity.Remaining > reservation.Quantity)
                return RemainderOutcome.Conflict;
            if (order.Entity.CancelledUnits > 0)
                return RemainderOutcome.Replay;

            // The locked balance supplies exactly the units consumed by the order transition.
            var cancelled = await process.TryTransition(domain.OrderTransitions.CancelRemainder, id);
            if (!cancelled)
                return RemainderOutcome.Conflict;
            await process.Transition(domain.InventoryTransitions.Release, reservation.Sku,
                new StockQuantity(order.Entity.Remaining));
            return RemainderOutcome.Applied;
        }, id: "fulfillment/cancel-remainder", revision: "1");
    }
}
