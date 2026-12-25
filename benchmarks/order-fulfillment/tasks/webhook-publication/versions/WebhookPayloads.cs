namespace Fulfillment.Application;

// Select a wire projection only for a new notification. Operator redelivery reads retained bytes.
public sealed partial record Subscriber
{
    public object Shipment(string eventId, ShipmentNotice fact) => PayloadVersion == 1
        ? new { eventId, fact.OrderId, fact.Quantity, fact.Remaining }
        : new
        {
            eventId, version = 2, type = "shipment", fact.OrderId,
            data = new { shippedUnits = fact.Quantity, outstandingUnits = fact.Remaining }
        };

    public object Cancellation(string eventId, string orderId) => PayloadVersion == 1
        ? new { eventId, orderId, status = "Cancelled" }
        : new { eventId, version = 2, type = "draft-cancelled", orderId, data = new { status = "Cancelled" } };
}
