// Application code included in both submissions. SQL readers cap each logical
// source before assembly, including when more than one path needs its keys.
public abstract class Inputs(NpgsqlConnection connection, IMongoDatabase database, int pageSize)
{
    protected readonly NpgsqlConnection sql = connection;
    protected readonly IMongoDatabase db = database;
    protected readonly int size = pageSize;

    protected NpgsqlCommand Command(string text, params object[] values)
    {
        var command = new NpgsqlCommand(text, sql);
        foreach (var value in values)
            command.Parameters.AddWithValue(value);
        return command;
    }

    protected async Task<string[]> Keys(string query, params object[] args)
    {
        await using var command = Command(query, args);
        await using var rows = await command.ExecuteReaderAsync();
        List<string> ids = [];
        while (await rows.ReadAsync())
            ids.Add(rows.GetString(0));
        return ids.ToArray();
    }

    protected async Task<T[]> Read<T>(string query, IReadOnlyList<string> keys,
        Func<NpgsqlDataReader, T> map, params object[] extra)
    {
        if (keys.Count == 0) return [];
        await using var command = Command(query + " limit 101", [keys.ToArray(), .. extra]);
        await using var rows = await command.ExecuteReaderAsync();
        List<T> result = [];
        while (await rows.ReadAsync())
        {
            if (result.Count == 100) throw new InvalidOperationException("Exceeded source row limit.");
            result.Add(map(rows));
        }
        return result.ToArray();
    }

    protected async Task<Dictionary<string, string>> Names(string collection, IEnumerable<string?> keys)
    {
        var ids = keys.OfType<string>().Distinct().ToArray();
        if (ids.Length == 0) return [];
        var rows = await db.GetCollection<Item>(collection).Find(i => ids.Contains(i.Id)).Limit(101).ToListAsync();
        if (rows.Count > 100) throw new InvalidOperationException("Exceeded source row limit.");
        return rows.ToDictionary(i => i.Id, i => i.Name);
    }

#if ALIASES
#if ACTIVE
    const string Visible = " and not s.cancelled";
#else
    const string Visible = "";
#endif
    protected sealed record VisitRow(string Id, string LoadId, int Sequence, string? FacilityName);

    protected async Task<VisitRow[]> Visits(IReadOnlyList<string> ids)
    {
        var stops = await Read("""
            select s.id,s.load_id,s.sequence,s.facility_id,c.id
            from stops s join loads l on l.id=s.load_id left join customers c on c.id=l.customer_id
            where s.load_id=any($1)
            """ + Visible + " order by s.sequence,s.id", ids,
            r => (Id:r.GetString(0), Owner:r.GetString(1), Sequence:r.GetInt32(2),
                  Facility:r.GetString(3), Customer:r[4] as string));
        var names = await Names("facilities", stops.Select(s => s.Facility));
        var pairs = stops.Where(s => s.Customer != null && names.ContainsKey(s.Facility))
            .Select(s => (Customer:s.Customer!, s.Facility)).Distinct().ToArray();
        var aliases = (await Read("""
            select a.customer_id,a.facility_id,a.name from facility_aliases a
            join unnest($1::text[], $2::text[]) p(c,f) on (a.customer_id,a.facility_id)=(p.c,p.f)
            """, pairs.Select(p => p.Customer).ToArray(), r => (Key:(r.GetString(0),r.GetString(1)), Name:r.GetString(2)),
            (object)pairs.Select(p => p.Facility).ToArray())).ToDictionary(a => a.Key, a => a.Name);
        return stops.Select(s => new VisitRow(s.Id, s.Owner, s.Sequence,
            s.Customer != null && aliases.TryGetValue((s.Customer, s.Facility), out var alias)
                ? alias : names.GetValueOrDefault(s.Facility))).ToArray();
    }

    // Resolve changes whose effective keys depend on filtering, a composite
    // relationship or a union of paths. The caller owns the whole transaction.
    protected async Task<bool> RefreshDerived<T>(T? before, T? after, Func<string[], Task> refresh) where T : class
    {
        object?[] images = [before, after];
        string query;
        object[] args;
        object? change = after ?? before;
        switch (change)
        {
            case Stop:
                var owners = images.OfType<Stop>()
#if ACTIVE
                    .Where(s => !s.Cancelled)
#endif
                    .Select(s => s.LoadId).Distinct().Order(StringComparer.Ordinal);
                foreach (var page in owners.Chunk(size)) await refresh(page);
                return true;
            case Facility f:
                query = "select distinct s.load_id as root from stops s join loads l on l.id=s.load_id " +
                    "where s.facility_id=$3" + Visible;
                args = [f.Id];
                break;
            case FacilityAlias:
                var aliases = images.OfType<FacilityAlias>().Distinct().ToArray();
                var existing = await Names("facilities", aliases.Select(a => a.FacilityId));
                var pairs = aliases.Where(a => existing.ContainsKey(a.FacilityId)).ToArray();
                if (pairs.Length == 0) return true;
                query = """
                    select distinct s.load_id as root from stops s join loads l on l.id=s.load_id
                    join customers c on c.id=l.customer_id
                    join unnest($3::text[], $4::text[]) p(c,f) on (c.id,s.facility_id)=(p.c,p.f)
                    where true
                    """ + Visible;
                args = [pairs.Select(a => a.CustomerId).ToArray(), pairs.Select(a => a.FacilityId).ToArray()];
                break;
#if ASSIGNMENTS
            case EquipmentAssignment:
                foreach (var page in images.OfType<EquipmentAssignment>().Select(a => a.LoadId).Distinct().Chunk(size))
                    await refresh(page);
                return true;
            case Equipment or EquipmentType:
                var units = change is EquipmentType
                    ? "select id from equipment where type_id=$3" : "select $3::text";
                query = $"""
                    with units(id) as ({units})
                    select id as root from loads where equipment_id in (select id from units)
                    union select a.load_id from equipment_assignments a join loads l on l.id=a.load_id
                    where a.equipment_id in (select id from units)
                    """;
                args = [change is Equipment e ? e.Id : ((EquipmentType)change).Id];
                break;
#endif
#if SHIPMENT_NOTES
            case DispatchNote:
                query = "select distinct s.load_id as root from shipments s join loads l on l.id=s.load_id where s.id=any($3)";
                args = [images.OfType<DispatchNote>().Select(n => n.ShipmentId).Distinct().ToArray()];
                break;
#endif
            default:
                return false;
        }
        var cursor = "";
        while (true)
        {
            var page = await Keys($"select root from ({query}) owners where root>$1 order by root limit $2",
                [cursor, size, .. args]);
            if (page.Length == 0) return true;
            await refresh(page);
            cursor = page[^1];
        }
    }
#endif
#if ASSIGNMENTS
    protected sealed record PrimaryUnit(string Id, string? TypeName);
    protected sealed record ExtraUnit(string Id, string LoadId, string EquipmentId, string? TypeName);
    protected sealed record EquipmentPage(PrimaryUnit[] Primary, ExtraUnit[] Extra);

    protected async Task<EquipmentPage> Units(IReadOnlyList<string> ids)
    {
        // A left join keeps primary keys even for loads without assignments.
        // Limit the assignment source before the join, independently of root count.
        if (ids.Count == 0) return new([], []);
        await using var command = Command("""
            select l.id,l.equipment_id,a.id,a.equipment_id from loads l left join
              (select * from equipment_assignments where load_id=any($1) limit 101) a on a.load_id=l.id
            where l.id=any($1)
            """, (object)ids.ToArray());
        Dictionary<string,string> primary = [];
        List<EquipmentAssignment> assignments = [];
        await using (var rows = await command.ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
            {
                if (rows[1] is string unit) primary[rows.GetString(0)] = unit;
                if (rows[2] is not string id) continue;
                if (assignments.Count == 100) throw new InvalidOperationException("Exceeded source row limit.");
                assignments.Add(new(id, rows.GetString(0), rows.GetString(3)));
            }
        }
        var keys = primary.Values.Union(assignments.Select(a => a.EquipmentId)).ToArray();
        var units = (await Read("select id,type_id from equipment where id=any($1)", keys,
            r => new Equipment(r.GetString(0), r.GetString(1)))).ToDictionary(e => e.Id);
        var types = (await Read("select id,name from equipment_types where id=any($1)",
            units.Values.Select(e => e.TypeId).Distinct().ToArray(),
            r => new EquipmentType(r.GetString(0), r.GetString(1)))).ToDictionary(t => t.Id, t => t.Name);
        string? Name(string id) => units.TryGetValue(id, out var unit) ? types.GetValueOrDefault(unit.TypeId) : null;
        return new(primary.Select(p => new PrimaryUnit(p.Key, Name(p.Value))).ToArray(),
            assignments.OrderBy(a => a.Id, StringComparer.Ordinal)
                .Select(a => new ExtraUnit(a.Id, a.LoadId, a.EquipmentId, Name(a.EquipmentId))).ToArray());
    }
#endif
#if SHIPMENT_NOTES
    protected sealed record NoteRow(string Id, string LoadId, string Name);
    protected Task<NoteRow[]> Notes(IReadOnlyList<string> ids) => Read("""
        select n.id,s.load_id,n.name from dispatch_notes n join shipments s on s.id=n.shipment_id
        where s.load_id=any($1) order by n.id
        """, ids, r => new NoteRow(r.GetString(0), r.GetString(1), r.GetString(2)));
#endif
}
