namespace Fulfillment.Application;

internal sealed record CartonPage(CartonOrder[] Changes, string? Continuation)
{
    internal PartnerOrders.Incoming[] Normalize() =>
        Changes.Select(row => new PartnerOrders.Incoming(row.Number, row.Version, row.Item,
            checked(row.Pack.Cartons * row.Pack.UnitsPerCarton))).ToArray();
}

internal sealed record CartonOrder(string Number, int Version, string Item, CartonPack Pack);
internal sealed record CartonPack(int Cartons, int UnitsPerCarton);
