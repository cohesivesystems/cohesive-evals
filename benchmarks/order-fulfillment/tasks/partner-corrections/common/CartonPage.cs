namespace Fulfillment.Application;

internal sealed record CartonPage(CartonOrder[] Changes, string? Continuation)
{
    internal PartnerOrders.Incoming[] Normalize() => Changes.Select(row => row.Normalize()).ToArray();
}

internal sealed record CartonOrder(string Number, int Version, string Item, CartonPack Pack)
{
    internal PartnerOrders.Incoming Normalize()
    {
        long units = (long)Pack.Cartons * Pack.UnitsPerCarton;
        if (Pack.Cartons <= 0 || Pack.UnitsPerCarton <= 0 || units > int.MaxValue)
            return new(Number, Version, Item, 0) { Issue = "InvalidPack" };
        return new(Number, Version, Item, (int)units);
    }
}

internal sealed record CartonPack(int Cartons, int UnitsPerCarton);
