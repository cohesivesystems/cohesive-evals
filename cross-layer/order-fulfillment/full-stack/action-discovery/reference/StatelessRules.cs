namespace Fulfillment.Application;

public sealed class DispatchRules
{
    public IReadOnlyDictionary<string, Func<Order, int, bool>> Commands { get; } =
        Enum.GetValues<OrderCommand>().ToDictionary(
            c => c == OrderCommand.ReleaseQuantity ? "release-quantity" : c.ToString().ToLowerInvariant(),
            c => (Func<Order, int, bool>)((order, quantity) => order.Apply(c, quantity) is not null));
}
