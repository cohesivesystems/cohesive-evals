using System.Diagnostics;
using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

int count = int.Parse(args[3]), builds = int.Parse(args[5]);
bool skew = args[4] == "skew";
var rng = new Random(166);
// Give every key a representative, then spread the remaining ranks evenly
// or square the normalized rank to concentrate demand. Shuffle each dimension.
string[] Assign(string prefix, int keys)
{
    int extra = count - keys;
    var ids = Enumerable.Range(0, count).Select(i =>
    {
        long rank = i - keys;
        long key = i < keys ? i : skew ? rank * rank * keys / ((long)extra * extra) : rank * keys / extra;
        return prefix + key;
    }).ToArray();
    rng.Shuffle(ids);
    return ids;
}

var carriers = Assign("c", 200);
var customers = Assign("b", 1000);
var equipment = Assign("e", 5000);
var origins = Assign("o", 500);
var destinations = Assign("d", 500);
var ids = Enumerable.Range(1, count).Select(i => i.ToString("D6")).ToArray();
var sizes = origins.GroupBy(x => x).OrderBy(g => g.Count()).ThenBy(g => g.Key, StringComparer.Ordinal)
    .Select(g => new { id = g.Key, owners = g.Count() }).ToArray();
var connection = $"Host=127.0.0.1;Port={args[0]};Username=postgres;Password=fixture-only;Database={args[2]};Pooling=false;Enlist=false";
await using var operators = NpgsqlDataSource.Create(connection);
await using var sql = await operators.OpenConnectionAsync();
Task Exec(string text) => new NpgsqlCommand(text, sql).ExecuteNonQueryAsync();
await Exec(Schema.Sources);
await Exec("""
    create extension pg_stat_statements;
    create extension pageinspect;
    insert into carriers select 'c'||i,'Carrier-c'||i from generate_series(0,199) i;
    insert into customers select 'b'||i,'Customer-b'||i from generate_series(0,999) i;
    insert into equipment select 'e'||i,'t'||(i%10) from generate_series(0,4999) i;
    insert into equipment_types select 't'||i,'Type-'||i from generate_series(0,9) i;
    """);
await using (var seed = new NpgsqlCommand("""
    with input as (select * from unnest($1::text[], $2::text[], $3::text[], $4::text[], $5::text[], $6::text[])
        t(id,carrier,customer,unit,origin,destination)),
    roots as (insert into loads select id,'Ref-'||id,carrier,customer,unit from input)
    insert into stops select id||'a',id,1,origin from input union all select id||'b',id,2,destination from input
    """, sql))
{
    foreach (var column in new[] {ids, carriers, customers, equipment, origins, destinations})
        seed.Parameters.AddWithValue(column);
    await seed.ExecuteNonQueryAsync();
}
await Exec("""
    insert into shipments select id||s,id,s from loads cross join unnest(array['a','b']) s;
    insert into tracking_events select * from shipments;
    insert into dispatch_notes select * from shipments;
    analyze;
    """);
using var mongo = new MongoClient($"mongodb://127.0.0.1:{args[1]}");
var db = mongo.GetDatabase(args[2]);
var facilities = db.GetCollection<Facility>("facilities");
var names = origins.Concat(destinations).Distinct().ToDictionary(x => x, x => "Facility-" + x);
await facilities.InsertManyAsync(names.Select(p => new Facility(p.Key, p.Value)));
await db.GetCollection<Profile>("profiles").InsertManyAsync(carriers.Distinct().Select(x => new Profile(x, "Profile-" + x)));
await db.GetCollection<Preferences>("preferences").InsertManyAsync(customers.Distinct().Select(x => new Preferences(x, "Pref-" + x)));
var view = new Search(sql, db, "scale", 50, operators);
await view.InitializeAsync();
await Exec("""
    create table writes(root text);
    create function monitor() returns trigger language plpgsql as $$
    begin insert into writes values(new.root); return null; end $$;
    create trigger monitor after insert or update on cohesive_root_documents for each row execute function monitor();
    """);

Document Expected(int i)
{
    string id = ids[i];
    Item[] items = [new(id+"a","a"), new(id+"b","b")];
    return new(id, "Ref-"+id, "Carrier-"+carriers[i], "Customer-"+customers[i],
        "Type-"+(int.Parse(equipment[i].AsSpan(1)) % 10), "Pref-"+customers[i], "Profile-"+carriers[i],
        [new(id+"a",1,names[origins[i]]), new(id+"b",2,names[destinations[i]])], items, items, items);
}

// Scan results once instead of paying one network round trip per assertion.
async Task Verify(string[] expected)
{
    var written = (string[]) (await new NpgsqlCommand("select array_agg(root order by root) from writes",sql)
        .ExecuteScalarAsync())!;
    if (!expected.SequenceEqual(written)) throw new InvalidDataException("Unexpected write set");
    await using var command = new NpgsqlCommand("""
        select root,body::text from cohesive_root_documents where root=any($1) order by root
        """, sql);
    command.Parameters.AddWithValue(expected);
    await using var reader = await command.ExecuteReaderAsync();
    foreach (string id in expected)
    {
        if (!await reader.ReadAsync() || reader.GetString(0) != id ||
            JsonSerializer.Serialize(JsonSerializer.Deserialize<Document>(reader.GetString(1))) !=
            JsonSerializer.Serialize(Expected(int.Parse(id)-1)))
            throw new InvalidDataException($"Document mismatch {id}");
    }
    if (await reader.ReadAsync()) throw new InvalidDataException("Extra documents");
}

var probe = new GenerationProbe(sql, false);
async Task Measure(string mode, string? key)
{
    string[] expected = ids;
    Facility? before = null, after = null;
    if (key is null) await probe.Begin();
    else
    {
        expected = ids.Where((_, i) => origins[i] == key).ToArray();
        before = new(key, names[key]);
        after = new(key, names[key] += "!");
        await facilities.ReplaceOneAsync(f => f.Id == key, after);
    }
    await Exec("truncate writes; select pg_stat_statements_reset()");
    long start = GC.GetTotalAllocatedBytes(true);
    var timer = Stopwatch.StartNew();
    if (key is null) await view.BackfillAsync();
    else await view.ApplyAsync(before, after);
    timer.Stop();
    long allocated = GC.GetTotalAllocatedBytes(true) - start;
    object trace = key is null ? await probe.End() : new { costs = await RebuildCosts.Read(sql) };
    await Verify(expected);
    Console.WriteLine(JsonSerializer.Serialize(new { mode, key, roots = expected.Length,
        ms = timer.Elapsed.TotalMilliseconds, allocated, trace }));
}
Console.WriteLine(JsonSerializer.Serialize(new { sizes }));
for (int i = 0; i < builds; i++)
{
    await Measure("rebuild", null);
    await Measure("rare", sizes[0].id);
    await Measure("median", sizes[sizes.Length/2].id);
    await Measure("hot", sizes[^1].id);
}
