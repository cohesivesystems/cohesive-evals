using Cohesive.Adapters.Postgres;
using Cohesive.Identity;
using Cohesive.Prelude;
using Cohesive.Transitions.IR;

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

    public Task<IResult> Cancel(string id, CancellationToken cancellationToken) =>
        persistence.InTransactionAsync<IResult>(async transaction =>
        {
            // Reservation facts are immutable once created. If one is present here, its
            // quantity and SKU still apply when the transition locks the current order.
            var order = await balances.ReadAsync(transaction, id, cancellationToken);
            if (order is null) return Results.NotFound();
            if (order.Reservations.Count != 1) return CancelConflict();
            var reservation = order.Reservations[0];
            var context = OperationContext.Create(cancellationToken: cancellationToken).WithIdentityContext(FulfillmentDemoIdentity.Context);
            var result = await cancel.ApplyAsync(transaction, context, FulfillmentStoragePolicy.LocalPartition, id,
                new(reservation.Quantity), new("cancel-remainder"));
            if (result is null) return Results.NotFound();
            var state = result.State;
            if (result.Kind == TransitionDecisionKind.Applied)
            {
                var credited = await release.ApplyAsync(transaction, context, FulfillmentStoragePolicy.LocalPartition,
                    reservation.Sku, new(state.CancelledQuantity), new("credit-remainder"));
                if (credited is not { Kind: TransitionDecisionKind.Applied })
                    throw new InvalidOperationException("Could not credit cancelled stock.");
            }
            else if (state.Status != OrderStatus.Cancelled || state.CancelledQuantity == 0)
            {
                return CancelConflict();
            }

            return Balance(state.Id, state.Status, state.Remaining, state.CancelledQuantity, reservation.Quantity);
        }, cancellationToken);

    static IResult Balance(string id, OrderStatus status, int remaining, int cancelled, int quantity)
    {
        if (remaining < 0 || remaining > quantity || cancelled < 0 || cancelled > quantity - remaining)
            return BalanceConflict();
        return Results.Ok(new ReservationBalance(id, status.ToString(), quantity - remaining - cancelled, cancelled, remaining));
    }

    static IResult BalanceConflict() => Results.Conflict(new ErrorResponse("ReservationBalanceUnavailable"));
    static IResult CancelConflict() => Results.Conflict(new ErrorResponse("OrderRemainderNotCancellable"));
}
