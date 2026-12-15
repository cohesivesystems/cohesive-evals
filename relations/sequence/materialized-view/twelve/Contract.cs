public sealed record Load(string Id, string Reference, string? CarrierId, string? CustomerId, string? EquipmentId);
public sealed record Carrier(string Id, string Name);
public sealed record Customer(string Id, string Name);
public sealed record Equipment(string Id, string TypeId);
public sealed record EquipmentType(string Id, string Name);
public sealed record Stop(string Id, string LoadId, int Sequence, string FacilityId);
public sealed record Shipment(string Id, string LoadId, string Name);
public sealed record TrackingEvent(string Id, string LoadId, string Name);
public sealed record DispatchNote(string Id, string LoadId, string Name);

// MongoDB collections keyed by facility, customer and carrier ID respectively.
public sealed record Facility(string Id, string Name);
public sealed record Preferences(string Id, string Name);
public sealed record Profile(string Id, string Name);

public sealed record Visit(string Id, int Sequence, string? FacilityName);
public sealed record Item(string Id, string Name);
public sealed record Document(string Id, string Reference, string? CarrierName, string? CustomerName,
    string? EquipmentType, string? Preferences, string? Profile, IReadOnlyList<Visit> Stops,
    IReadOnlyList<Item> Shipments, IReadOnlyList<Item> Events, IReadOnlyList<Item> Notes);

public interface ISearch
{
    Task InitializeAsync();
    Task BackfillAsync();
    Task<Document?> GetAsync(string id);
    Task ApplyAsync<T>(T? before, T? after) where T : class;
}
