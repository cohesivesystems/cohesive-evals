namespace Fulfillment.Application;

internal sealed record Reschedule(string RequestedShipDate);
internal sealed record Delivery(string RequestedShipDate, string DeliveryNote, string ProtectedBy);
internal sealed record DateDecision(string Requested, string Retained, string ProtectedBy, string Label)
{
    public string Field => "requestedShipDate";
    public string Reason => "ManualOverride";
}
