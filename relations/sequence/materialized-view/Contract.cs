public sealed record Load(string Id, string Reference
#if CARRIERS
    , string? CarrierId = null
#endif
);
public sealed record Stop(string Id, string LoadId, int Sequence, string FacilityId);
public sealed record Facility(string Id, string Name);
public sealed record Carrier(string Id, string Name);
public sealed record Item(string Id, int Sequence
#if FACILITIES
    , string? FacilityName
#endif
);
public sealed record Document(string Id, string Reference, IReadOnlyList<Item> Stops
#if CARRIERS
    , string? CarrierName
#endif
);

public interface ISearch
{
    Task InitializeAsync();
    Task BackfillAsync();
    Task<Document?> GetAsync(string id);
#if CHANGES
    Task ApplyAsync<T>(T? before, T? after) where T : class;
#endif
}
