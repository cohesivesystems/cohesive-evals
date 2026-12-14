public sealed record Shipment(string Id);
public sealed record Stop(string Id, string ShipmentId, int Position);
public sealed record Visit(string Id, int Position);
public sealed record Manifest(string Id, IReadOnlyList<Visit> Visits);
