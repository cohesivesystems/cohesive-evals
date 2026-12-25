using System.Diagnostics;
using System.Text.Json;
using Cohesive.Adapters.Postgres;
using MongoDB.Driver;
using Npgsql;

var connection = $"Host=127.0.0.1;Port={args[0]};Username=postgres;Password=fixture-only;Database={args[2]};Pooling=false;Enlist=false";
await using var operators = NpgsqlDataSource.Create(connection);
await using var sql = await operators.OpenConnectionAsync();
using var client = new MongoClient($"mongodb://127.0.0.1:{args[1]}");
var db = client.GetDatabase(args[2]);
string arm = args[3];
int count = int.Parse(args[4]), window = int.Parse(args[5]);
int capacity = arm switch { "conventional" or "refresh" => 0, _ => int.Parse(arm) };
ISearch Bind() => arm == "conventional"
    ? new Conventional(sql, db, "bench", 40, operators)
    : new Search(sql, db, "bench", 40, operators,
        capacity == 0 ? RootedChangeSource.Invalidations : RootedChangeSource.Ordered(capacity));

async Task Exec(string text)
{
    await using var cmd = new NpgsqlCommand(text, sql);
    await cmd.ExecuteNonQueryAsync();
}

await Exec(Schema.Sources);
await Exec($"""
    insert into loads select i::text,'Load'||i,'c'||i,'x','unit' from generate_series(0,{count - 1}) i;
    insert into carriers select carrier_id,'Rail' from loads;
    insert into stops select id||'a',id,1,'f' from loads;
    insert into stops select id||'b',id,2,'g' from loads;
    insert into dispatch_notes select id,load_id,'Note' from stops;
    insert into shipments select id,id,'Shipment' from loads;
    insert into tracking_events select id,id,'Event' from loads;
    analyze;
    """);
await db.GetCollection<Facility>("facilities").InsertManyAsync([new("f","Port"), new("g","Dock")]);
await db.GetCollection<Preferences>("preferences").InsertOneAsync(new("x","Morning"));
await db.GetCollection<Profile>("profiles").InsertManyAsync(
    Enumerable.Range(0, count).Select(i => new Profile($"c{i}", $"Profile{i}")));

var view = Bind();
await view.InitializeAsync();
await view.BackfillAsync();
var stats = new List<Sample>(count * 3);
var changes = new int[count];

async Task Check(int index)
{
    string id = index.ToString();
    int flags = changes[index];
    Visit first = new(id+"a", (flags & 2) == 0 ? 1 : 3, "Port");
    Visit second = new(id+"b", 2, "Dock");
    var expected = new Document(id, "Load"+id, (flags & 4) == 0 ? "Rail" : "Road",
        "Retail", "Box", "Morning", "Profile"+id,
        first.Sequence == 1 ? [first,second] : [second,first],
        [new(id,"Shipment")], [new(id,"Event")],
        [new(id+"a", (flags & 1) == 0 ? "Note" : "Edited"), new(id+"b","Note")]);
    var actual = await view.GetAsync(id);
    if (JsonSerializer.Serialize(expected) != JsonSerializer.Serialize(actual))
        throw new Mismatch($"Unexpected document for {id} after change mask {flags}");
}

async Task Apply<T>(int index, int phase, int kind, string update, T before, T after) where T : class
{
    await Exec(update);
    long? prior = (view as Search)?.view.CacheStatistics.Patched;
    long allocated = GC.GetTotalAllocatedBytes(precise: true);
    long start = Stopwatch.GetTimestamp();
    await view.ApplyAsync(before, after);
    double us = Stopwatch.GetElapsedTime(start).TotalMicroseconds;
    long bytes = GC.GetTotalAllocatedBytes(precise: true) - allocated;
    bool hit = (view as Search)?.view.CacheStatistics.Patched > prior;
    changes[index] ^= 1 << kind;
    await Check(index);
    if (phase >= 0) stats.Add(new(index, phase, kind, us, bytes, hit));
}

Task Edit(int index, int phase, int kind)
{
    string id = index.ToString();
    bool undo = (changes[index] & (1 << kind)) != 0;
    return kind switch
    {
        0 => Apply(index, phase, kind,
            $"update dispatch_notes set name='{(undo ? "Note" : "Edited")}' where id='{id}a'",
            new DispatchNote(id+"a", id, undo ? "Edited" : "Note"),
            new DispatchNote(id+"a", id, undo ? "Note" : "Edited")),
        1 => Apply(index, phase, kind,
            $"update stops set sequence={(undo ? 1 : 3)} where id='{id}a'",
            new Stop(id+"a", id, undo ? 3 : 1, "f"), new Stop(id+"a", id, undo ? 1 : 3, "f")),
        _ => Apply(index, phase, kind,
            $"update carriers set name='{(undo ? "Rail" : "Road")}' where id='c{id}'",
            new Carrier("c"+id, undo ? "Road" : "Rail"), new Carrier("c"+id, undo ? "Rail" : "Road"))
    };
}

try
{
    // Warm all handlers, undo the edits, then bind a worker with an empty cache.
    for (int i = 0; i < 12; i++) await Edit(0, -1, i % 3);
    view = Bind();
    long baseline = GC.GetTotalMemory(forceFullCollection: true);
    var order = Enumerable.Range(0, count).ToArray();
    new Random(166).Shuffle(order);
    foreach (var group in order.Chunk(window))
        for (int phase = 0; phase < 2; phase++)
            foreach (int index in group)
                await Edit(index, phase, (index + phase) % 3);
    foreach (int index in order)
        await Edit(index, 2, (index + 2) % 3);
    foreach (int index in order) await Check(index);
    var cache = (view as Search)?.view.CacheStatistics;
    long live = GC.GetTotalMemory(forceFullCollection: true);
    GC.KeepAlive(view);
    Console.WriteLine(JsonSerializer.Serialize(new { stats, cache, baseline, live }));
}
catch (Mismatch error)
{
    Console.WriteLine(JsonSerializer.Serialize(new { failure = error.Message }));
}

record Sample(int Root, int Phase, int Kind, double Us, long Bytes, bool Hit);
sealed class Mismatch(string message) : Exception(message);

