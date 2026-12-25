using Cohesive.Adapters.Postgres;
using Cohesive.Identity;
using Cohesive.Prelude;

namespace Fulfillment.Application;

internal sealed class RemainderCancellation(PostgresPersistenceRegistration persistence, FulfillmentDomain domain,
    FulfillmentQueries queries)
{
    readonly PostgresQueryReader<string, OrderReservationState?> balances =
        persistence.Query(queries.ReservationBalance, maximumRows: int.MaxValue - 1, maximumBytes: long.MaxValue);
    readonly PostgresLocalTransition<Order, StockQuantity, bool> cancel =
        persistence.PrepareStateOnlyTransition(domain.Orders, domain.OrderTransitions.CancelRemainder);
    readonly PostgresLocalTransition<InventoryItem, StockQuantity, StockResult> release =
        persistence.PrepareStateOnlyTransition(domain.Inventory, domain.InventoryTransitions.Release);

    public async Task<IResult> GetBalance(string id, CancellationToken cancellationToken)
    {
        var order = await balances.ReadAsync(id, cancellationToken);
        if (order is null) return Results.NotFound();
        if (order.Reservations.Count != 1) return BalanceConflict();
        return Balance(order.Id, order.Status, order.Remaining, order.CancelledQuantity, order.Reservations[0].Quantity);
    }

    readonly LocalCommands commands = new(persistence, FulfillmentStoragePolicy.LocalPartition,
        token => OperationContext.Create(cancellationToken: token).WithIdentityContext(FulfillmentDemoIdentity.Context));

    public Task<IResult> Cancel(string id, CancellationToken token) =>
        commands.Execute(balances, id, token, CancelConflict, async (tx, order) =>
        {
            if (order.Reservations.Count != 1) return CancelConflict();
            var reservation = order.Reservations[0];
            var (state, applied) = await tx.ApplyOrReplay(cancel, id, new StockQuantity(reservation.Quantity),
                replayWhen: o => o.Status == OrderStatus.Cancelled && o.CancelledQuantity > 0);
            if (applied)
                await tx.RequireApplied(release, reservation.Sku, new StockQuantity(state.CancelledQuantity));

            return Balance(state.Id, state.Status, state.Remaining, state.CancelledQuantity, reservation.Quantity);
        });

    static IResult Balance(string id, OrderStatus status, int remaining, int cancelled, int quantity)
    {
        if (remaining < 0 || remaining > quantity || cancelled < 0 || cancelled > quantity - remaining)
            return BalanceConflict();
        return Results.Ok(new ReservationBalance(id, status.ToString(), quantity - remaining - cancelled, cancelled, remaining));
    }

    static IResult BalanceConflict() => Results.Conflict(new ErrorResponse("ReservationBalanceUnavailable"));
    static IResult CancelConflict() => Results.Conflict(new ErrorResponse("OrderRemainderNotCancellable"));
}
