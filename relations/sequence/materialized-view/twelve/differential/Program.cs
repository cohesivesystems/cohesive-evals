using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using Cohesive.Relations.Authoring;
using MongoDB.Driver;
using Npgsql;

var connection = $"Host=127.0.0.1;Port={args[0]};Username=postgres;Password=fixture-only;Database={args[2]};Pooling=false;Enlist=false";
await using var operators = NpgsqlDataSource.Create(connection);
await using var sql = await operators.OpenConnectionAsync();
using var client = new MongoClient($"mongodb://127.0.0.1:{args[1]}");
var db = client.GetDatabase(args[2]);
string arm = args[3];
int size = int.Parse(args[4]), samples = int.Parse(args[5]);
Task Exec(string text) => new NpgsqlCommand(text, sql).ExecuteNonQueryAsync();
await Exec(Schema.Sources);
await Exec($"""
    insert into loads values ('l','Ref','x','x','unit');
    insert into stops select lpad(i::text,3,'0'),'l',i,'f' from generate_series(1,{size}) i;
    insert into dispatch_notes select id,load_id,'Note' from stops;
    insert into shipments values('s','l','Shipment');
    insert into tracking_events values('t','l','Event');
    create table published(id text primary key, doc jsonb);
    """);
await db.GetCollection<Facility>("facilities").InsertOneAsync(new("f","Port"));
await db.GetCollection<Preferences>("preferences").InsertOneAsync(new("x","Morning"));
await db.GetCollection<Profile>("profiles").InsertOneAsync(new("x","Trusted"));

var root = new Load("l","Ref","x","x","unit");
var sources = new RootedPageSources();
int reads = 0;
void Table<T>(string table, string key, string columns, Func<NpgsqlDataReader,T> map) where T : class =>
    sources.Bind<T>(async (keys, ct) =>
    {
        reads++;
        await using var command = new NpgsqlCommand($"select {columns} from {table} where {key}=any($1) limit 101", sql);
        command.Parameters.AddWithValue(keys.ToArray());
        await using var reader = await command.ExecuteReaderAsync(ct);
        List<T> rows = [];
        while (await reader.ReadAsync(ct)) rows.Add(map(reader));
        return rows.ToArray();
    });
void Mongo<T>(string collection) where T : class =>
    sources.Bind<T>(async (keys, ct) =>
    {
        reads++;
        return (await db.GetCollection<T>(collection).Find(Builders<T>.Filter.In("_id", keys)).Limit(101).ToListAsync(ct)).ToArray();
    });
Table<Carrier>("carriers","id","id,name", r => new(r.GetString(0),r.GetString(1)));
Table<Customer>("customers","id","id,name", r => new(r.GetString(0),r.GetString(1)));
Table<Equipment>("equipment","id","id,type_id", r => new(r.GetString(0),r.GetString(1)));
Table<EquipmentType>("equipment_types","id","id,name", r => new(r.GetString(0),r.GetString(1)));
Table<Stop>("stops","load_id","id,load_id,sequence,facility_id", r => new(r.GetString(0),r.GetString(1),r.GetInt32(2),r.GetString(3)));
Table<Shipment>("shipments","load_id","id,load_id,name", r => new(r.GetString(0),r.GetString(1),r.GetString(2)));
Table<TrackingEvent>("tracking_events","load_id","id,load_id,name", r => new(r.GetString(0),r.GetString(1),r.GetString(2)));
Table<DispatchNote>("dispatch_notes","load_id","id,load_id,name", r => new(r.GetString(0),r.GetString(1),r.GetString(2)));
Mongo<Facility>("facilities");
Mongo<Preferences>("preferences");
Mongo<Profile>("profiles");

ISearch? view = arm switch
{
    "conventional" => new Conventional(sql, db, "bench", 1, operators),
    "adapter" or "ordered" => new Search(sql, db, "bench", 1, operators),
    "fresh" or "retained" or "flat" or "previous" => null,
    _ => throw new ArgumentException(arm)
};
var empty = Search.Build().Differentiate<Load>(new(1,100,1200));
var state = empty;
#if PHASES
double evaluationUs = 0, jsonUs = 0, writeUs = 0;
#endif
if (view is not null)
{
    await view.InitializeAsync();
    await view.BackfillAsync();
}
else
    await Publish<Load>(null, root);

async Task<int> Publish<T>(T? before, T after) where T : class
{
    if (view is not null)
    {
#if ORDERED
        if (arm == "ordered")
        {
            if (await ((Search)view).view.ApplyOrderedAsync(before, after) != 1)
                throw new Mismatch("Expected exactly one published root");
            return 0;
        }
#else
        if (arm == "ordered") throw new InvalidOperationException("Ordered SDK required");
#endif
        await view.ApplyAsync(before, after);
        return 0;
    }

    // The two diagnostic arms share the same known root, providers and commit path.
    await using var transaction = await sql.BeginTransactionAsync();
#if PHASES
    long start = Stopwatch.GetTimestamp();
#endif
    var update = arm == "fresh" || before is null
        ? await empty.ApplyAsync(null, root, sources)
        : await state.ApplyAsync(before, after, sources);
    if (update.AffectedRoots is not ["l"]) throw new Mismatch("Unexpected affected roots");
#if PHASES
    long evaluated = Stopwatch.GetTimestamp();
    string json = update.Next.Documents["l"].GetRawText();
    long serialized = Stopwatch.GetTimestamp();
#endif
    await using var command = new NpgsqlCommand("""
        insert into published values ('l',$1::jsonb)
        on conflict(id) do update set doc=excluded.doc
        """, sql);
#if PHASES
    command.Parameters.AddWithValue(json);
#else
    command.Parameters.AddWithValue(update.Next.Documents["l"].GetRawText());
#endif
    await command.ExecuteNonQueryAsync();
    await transaction.CommitAsync();
#if PHASES
    evaluationUs = Stopwatch.GetElapsedTime(start, evaluated).TotalMicroseconds;
    jsonUs = Stopwatch.GetElapsedTime(evaluated, serialized).TotalMicroseconds;
    writeUs = Stopwatch.GetElapsedTime(serialized).TotalMicroseconds;
#endif
    state = update.Next;
    return update.ReusedChildProjections;
}

async Task Check(string kind, bool changed)
{
    var visits = Enumerable.Range(1,size).Select(i => new Visit($"{i:D3}",
        kind == "stop" && changed && i == 1 ? size+1 : i, "Port")).OrderBy(v => v.Sequence).ToArray();
    var notes = Enumerable.Range(1,size).Select(i => new Item($"{i:D3}",
        kind == "note" && changed && i == 1 ? "Edited" : "Note")).ToArray();
    var expected = new Document("l","Ref",kind == "carrier" && changed ? "Road" : "Rail",
        "Retail","Box","Morning","Trusted",visits,[new("s","Shipment")],[new("t","Event")],notes);
    var actual = view is null
        ? JsonNode.Parse((string)(await new NpgsqlCommand("select doc::text from published where id='l'", sql).ExecuteScalarAsync())!)
        : JsonSerializer.SerializeToNode(await view.GetAsync("l"));
    if (!JsonNode.DeepEquals(JsonSerializer.SerializeToNode(expected),actual))
        throw new Mismatch($"Document mismatch {arm} {kind} {changed}: {actual}");
}
// The initial row must pass, and predicting an undelivered edit must fail.
try
{
    await Check("initial",false);
    foreach (var kind in new[] { "note", "stop", "carrier" })
    {
        try { await Check(kind,true); }
        catch (Mismatch) { continue; }
        throw new Mismatch($"Missed stale {kind}");
    }
}
catch (Mismatch error)
{
    Console.WriteLine(JsonSerializer.Serialize(new { failure = error.Message }));
    return;
}
List<object> results = [];
async Task Measure<T>(string kind, T original, T edited, string set, string reset) where T : class
{
    for (int i = -12; i < samples; i++)
    {
        bool changed = i % 2 == 0;
        await Exec(changed ? set : reset);
        reads = 0;
        long bytes = GC.GetTotalAllocatedBytes(true);
        long start = Stopwatch.GetTimestamp();
        int reused = await Publish(changed ? original : edited, changed ? edited : original);
        double us = Stopwatch.GetElapsedTime(start).TotalMicroseconds;
        bytes = GC.GetTotalAllocatedBytes(true) - bytes;
        await Check(kind,changed);
        if (i >= 0) results.Add(new { kind, us, bytes, providers = view is null ? reads : (int?)null,
#if PHASES
            evaluationUs, jsonUs, writeUs,
#endif
            reusedChildren = view is null ? reused : (int?)null });
    }
}
try
{
    await Measure("note", new DispatchNote("001","l","Note"), new DispatchNote("001","l","Edited"),
        "update dispatch_notes set name='Edited' where id='001'", "update dispatch_notes set name='Note' where id='001'");
    await Measure("stop", new Stop("001","l",1,"f"), new Stop("001","l",size+1,"f"),
        $"update stops set sequence={size+1} where id='001'", "update stops set sequence=1 where id='001'");
    await Measure("carrier", new Carrier("x","Rail"), new Carrier("x","Road"),
        "update carriers set name='Road'", "update carriers set name='Rail'");
    Console.WriteLine(JsonSerializer.Serialize(results));
}
catch (Mismatch error)
{
    Console.WriteLine(JsonSerializer.Serialize(new { failure = error.Message }));
}

sealed class Mismatch(string message) : Exception(message);
