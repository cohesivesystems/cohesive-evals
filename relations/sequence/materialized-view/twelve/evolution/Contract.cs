public sealed record Load(string Id, string Reference, string? CarrierId, string? CustomerId, string? EquipmentId);
public sealed record Carrier(string Id, string Name);
public sealed record Customer(string Id, string Name, string? ExternalReference = null
#if MANAGERS
    , string? ManagerId = null
#endif
);
#if MANAGERS
public sealed record AccountManager(string Id, string Name);
#endif
#if ALIASES
public sealed record FacilityAlias(string Id, string CustomerId, string FacilityId, string Name);
#endif
#if ASSIGNMENTS
public sealed record EquipmentAssignment(string Id, string LoadId, string EquipmentId);
public sealed record AssignedUnit(string AssignmentId, string EquipmentId, string? TypeName);
#endif
public sealed record Equipment(string Id, string TypeId);
public sealed record EquipmentType(string Id, string Name);
public sealed record Stop(string Id, string LoadId, int Sequence, string FacilityId
#if ACTIVE
    , bool Cancelled = false
#endif
);
public sealed record Shipment(string Id, string LoadId, string Name);
public sealed record TrackingEvent(string Id, string LoadId, string Name);
#if SHIPMENT_NOTES
public sealed record DispatchNote(string Id, string ShipmentId, string Name);
#else
public sealed record DispatchNote(string Id, string LoadId, string Name);
#endif

// MongoDB collections keyed by facility, customer and carrier ID respectively.
public sealed record Facility(string Id, string Name);
public sealed record Preferences(string Id, string Name);
public sealed record Profile(string Id, string Name);

public sealed record Visit(string Id, int Sequence, string? FacilityName);
public sealed record Item(string Id, string Name);
public sealed record Document(string Id, string Reference, string? CarrierName, string? CustomerName,
    string? EquipmentType, string? Preferences, string? Profile, IReadOnlyList<Visit> Stops,
    IReadOnlyList<Item> Shipments, IReadOnlyList<Item> Events, IReadOnlyList<Item> Notes,
    string? CustomerReference
#if MANAGERS
    , string? AccountManagerName
#endif
#if ASSIGNMENTS
    , IReadOnlyList<AssignedUnit> AdditionalEquipment
#endif
);

#if ROUTES
public sealed record RouteDocument(string Id, string Reference, string? CustomerName, IReadOnlyList<Visit> Stops);
#endif

public interface ISearch
{
    Task InitializeAsync();
    Task BackfillAsync();
    Task<Document?> GetAsync(string id);
    Task ApplyAsync<T>(T? before, T? after) where T : class;
}
