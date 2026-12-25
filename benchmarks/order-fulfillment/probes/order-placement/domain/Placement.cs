// The domain model uses the same mapped entities, locks and change tracker as plain EF.
// A valid key identifies one resource in the local tenant. Quantity and revision are
// transition preconditions, so they must not be tested before replay detection.
static class PlacementPolicy
{
    internal const string Tenant = "local";

    internal static void ValidateRequest(Request request)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(request.Id);
        ArgumentException.ThrowIfNullOrWhiteSpace(request.Sku);
    }

    internal static void Authorize(string tenant, string id, string expected)
    {
        if (tenant != Tenant)
            throw new UnauthorizedAccessException("Placement outside the local partition");
        if (id != expected)
            throw new InvalidDataException("Entity identity differs from the requested key");
    }

    internal static void ValidateOrder(Order order, string id)
    {
        Authorize(order.Tenant, order.Id, id);
        ArgumentNullException.ThrowIfNull(order.Sku);
        ArgumentNullException.ThrowIfNull(order.Status);
    }

    internal static Outcome ExistingOrder(Order order, Request request)
    {
        ValidateOrder(order, request.Id);
        return order.Sku == request.Sku && order.Quantity == request.Quantity
            ? Outcome.Replay : Outcome.Conflict;
    }
}

// This is the tracked aggregate. Compute both next versions before changing it.
sealed partial class InventoryRow
{
    internal Outcome TryDebit(Request request)
    {
        if (request.Quantity <= 0 || Available < request.Quantity)
            return Outcome.Rejected;
        if (Revision != request.Expected)
            return Outcome.Stale;

        var nextRevision = checked(Revision + 1);
        var nextVersion = checked(ObservationVersion + 1);
        Available -= request.Quantity;
        Revision = nextRevision;
        ObservationVersion = nextVersion;
        return Outcome.Placed;
    }
}

// The only successful creation path produces the submitted order, its hold and
// its durable outbox event. EF stages them together after the debit succeeds.
readonly record struct Submission(Order Order, Reservation Hold, PlacedEvent Event)
{
    internal static Submission Create(Request request)
    {
        var order = new Order(request.Id, PlacementPolicy.Tenant, request.Sku, request.Quantity, "Submitted");
        PlacementPolicy.ValidateOrder(order, request.Id);
        var hold = new Reservation(order.Id, order.Tenant, order.Sku, order.Quantity);
        PlacementPolicy.Authorize(hold.Tenant, hold.Id, request.Id);
        var placed = new PlacedEvent(order.Id, order.Tenant, order.Sku, order.Quantity, "OrderPlaced");
        PlacementPolicy.Authorize(placed.Tenant, placed.Id, request.Id);
        return new(order, hold, placed);
    }
}
