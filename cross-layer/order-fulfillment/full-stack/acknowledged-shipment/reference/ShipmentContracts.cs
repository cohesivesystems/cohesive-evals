namespace Fulfillment.Application;

public sealed record ShipmentRequest(string RequestId, string OrderId, int Quantity)
{
    public bool Valid => !string.IsNullOrWhiteSpace(RequestId) && !string.IsNullOrWhiteSpace(OrderId) && Quantity > 0;
}

public sealed record ShipmentReceipt(string OperationId, string ResultUrl);
public sealed record ShipmentResult(string OrderId, int Quantity, string Status);
