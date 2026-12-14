using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

// The expected projection comes entirely from these records, before either reference runs.
sealed class Fixture
{
    public Dictionary<string, Load> Loads = [];
    public Dictionary<string, Stop> Stops = [];
    public Dictionary<string, Facility> Facilities = [];
    public Dictionary<string, Carrier> Carriers = [];

    public static Fixture Seed(int count = 7)
    {
        Fixture data = new();
        data.Facilities["shared"] = new("shared", "Pier");
        data.Facilities["east"] = new("east", "East");
        data.Carriers["shared"] = new("shared", "Express");
        foreach (string id in new[] { "A", "B9", "D", "F", "K", "Q", "Z" }.Take(count))
        {
            data.Loads[id] = new Load(id, "Ref " + id
#if CARRIERS
                , id == "Z" ? null : id == "Q" ? "late" : "shared"
#endif
            );
            if (id != "Z")
                data.Stops[id] = new(id, id, 4, id == "Q" ? "late" : "shared");
        }
        if (count > 0)
        {
            foreach (var id in new[] { "z", "a", "x", "y", "b", "p" })
                data.Stops[id] = new(id, "A", id == "y" ? -1 : 3, id == "x" ? "east" : "shared");
            data.Stops["orphan"] = new("orphan", "absent", 1, "shared");
        }
        return data;
    }

    public Document? Expected(string key)
    {
        if (!Loads.TryGetValue(key, out var load))
            return null;
        var children = Stops.Values.Where(s => s.LoadId == key)
            .OrderBy(s => s.Sequence).ThenBy(s => s.Id, StringComparer.Ordinal)
            .Select(stop => new Item(stop.Id, stop.Sequence
#if FACILITIES
                           , Facilities.GetValueOrDefault(stop.FacilityId)?.Name
#endif
            ));
        return new Document(key, load.Reference, children.ToArray()
#if CARRIERS
            , load.CarrierId == null ? null : Carriers.GetValueOrDefault(load.CarrierId)?.Name
#endif
        );
    }

    public async Task Install(NpgsqlConnection db, IMongoCollection<Facility> collection)
    {
        await using var write = new NpgsqlCommand("""
            truncate loads, stops, carriers;
            insert into loads select r->>'Id',r->>'Reference',r->>'CarrierId' from jsonb_array_elements(@loads::jsonb) r;
            insert into stops select r->>'Id',r->>'LoadId',(r->>'Sequence')::int,r->>'FacilityId'
                from jsonb_array_elements(@stops::jsonb) r;
            insert into carriers select r->>'Id',r->>'Name' from jsonb_array_elements(@carriers::jsonb) r;
            """, db);
        write.Parameters.AddWithValue("loads", JsonSerializer.Serialize(Loads.Values));
        write.Parameters.AddWithValue("stops", JsonSerializer.Serialize(Stops.Values));
        write.Parameters.AddWithValue("carriers", JsonSerializer.Serialize(Carriers.Values));
        await write.ExecuteNonQueryAsync();
        await collection.DeleteManyAsync(_ => true);
        if (Facilities.Count > 0)
            await collection.InsertManyAsync(Facilities.Values);
    }
}
