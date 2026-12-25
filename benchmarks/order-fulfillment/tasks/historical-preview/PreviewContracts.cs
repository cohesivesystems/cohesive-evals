namespace Fulfillment.Application;

internal sealed record PreviewCommand(string Operation, int Quantity)
{
    public bool IsValid => Quantity > 0 && Operation is "release-quantity" or "ship";
}

internal sealed record PreviewDecision(bool Accepted, ShippingState State);
