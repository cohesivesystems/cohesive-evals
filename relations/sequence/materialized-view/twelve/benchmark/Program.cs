using System.Diagnostics;
using System.Text.Json;
using MongoDB.Driver;
using MongoDB.Driver.Core.Events;
using Npgsql;

var connection = $"Host=127.0.0.1;Port={args[0]};Username=postgres;Password=fixture-only;Database={args[2]};Pooling=false;Enlist=false";
await using var operators = NpgsqlDataSource.Create(connection);
await using var sql = await operators.OpenConnectionAsync();
Task Exec(string text) => new NpgsqlCommand(text, sql).ExecuteNonQueryAsync();
await Exec(Schema.Sources);
await Exec("""
    create extension pg_stat_statements;
    insert into loads select lpad(i::text,4,'0'), 'Ref','x','x','unit' from generate_series(1,512) i;
    insert into stops select id||'a',id,1,case when id<='0064' then 'group' else 'other' end from loads;
    insert into stops select id||'b',id,2,case when id='0001' then 'single' else 'other' end from loads;
    insert into shipments select id||suffix,id,suffix from loads cross join unnest(array['a','b']) suffix;
    insert into tracking_events select * from shipments;
    insert into dispatch_notes select * from shipments;
    """);
int finds = 0, returned = 0, partial = 0;
var settings = MongoClientSettings.FromConnectionString($"mongodb://127.0.0.1:{args[1]}");
settings.ClusterConfigurator = cluster => cluster.Subscribe<CommandSucceededEvent>(e =>
{
    if (e.CommandName != "find") return;
    var cursor = e.Reply["cursor"].AsBsonDocument;
    Interlocked.Increment(ref finds);
    Interlocked.Add(ref returned, cursor["firstBatch"].AsBsonArray.Count);
    if (cursor["id"].ToInt64() != 0) Interlocked.Increment(ref partial);
});
using var client = new MongoClient(settings);
var db = client.GetDatabase(args[2]);
var facilities = db.GetCollection<Facility>("facilities");
await facilities.InsertManyAsync([new("group","G"), new("other","O"), new("single","S")]);
await db.GetCollection<Profile>("profiles").InsertOneAsync(new("x","Trusted"));
await db.GetCollection<Preferences>("preferences").InsertOneAsync(new("x","Morning"));
var view = new Search(sql, db, "bench", 20, operators);
await view.InitializeAsync();
#if COHESIVE
const string table = "cohesive_root_documents";
#else
const string table = "documents";
#endif
await Exec($"""
    create table writes(root text);
    create function monitor() returns trigger language plpgsql as $$
    begin insert into writes values(new.root); return null; end $$;
    create trigger monitor after insert or update on {table} for each row execute function monitor();
    """);

string single = "S", group = "G";
List<object> samples = [];
foreach (var warm in new[] { true, false })
foreach (var mode in new[] { "rebuild", "single", "group" })
{
    Facility before = new(mode, mode == "single" ? single : group);
    Facility after = before with { Name = before.Name + "!" };
    if (mode != "rebuild")
    {
        await facilities.ReplaceOneAsync(f => f.Id == mode, after);
        if (mode == "single") single = after.Name;
        else group = after.Name;
    }
    await Exec("truncate writes; select pg_stat_statements_reset()");
    finds = returned = 0;
    var start = GC.GetTotalAllocatedBytes(true);
    var timer = Stopwatch.StartNew();
    if (mode == "rebuild") await view.BackfillAsync();
    else await view.ApplyAsync(before, after);
    timer.Stop();
    var allocated = GC.GetTotalAllocatedBytes(true) - start;

    // Count source result rows (including key scans), excluding storage and control statements.
    await using var stats = new NpgsqlCommand("""
        select sum(calls)::bigint,sum(rows)::bigint from pg_stat_statements
        where dbid=(select oid from pg_database where datname=current_database())
          and replace(query,'"','') ~* '^\s*select\s.*\mfrom\s+(public\.)?(loads|stops|customers|equipment|equipment_types|carriers|shipments|tracking_events|dispatch_notes)\M'
        """, sql);
    await using var reader = await stats.ExecuteReaderAsync();
    await reader.ReadAsync();
    long selects = reader.GetInt64(0), rows = reader.GetInt64(1);
    await reader.CloseAsync();
    int roots = mode switch { "rebuild" => 512, "single" => 1, _ => 64 };
    var written = (string[]) (await new NpgsqlCommand("select array_agg(root order by root) from writes", sql)
        .ExecuteScalarAsync())!;
    if (partial != 0 || finds == 0 || rows < 9 * roots ||
        !written.SequenceEqual(Enumerable.Range(1, roots).Select(i => $"{i:D4}")))
        throw new InvalidOperationException($"Unexpected observations {mode}: {finds}, {rows}, {written.Length}");
    if (!warm) samples.Add(new { mode, roots, ms = timer.Elapsed.TotalMilliseconds, allocated, selects, rows, finds, returned });

    for (int i = 1; i <= 512; i++)
    {
        var id = $"{i:D4}";
        Item[] items = [new(id+"a","a"), new(id+"b","b")];
        var expected = new Document(id,"Ref","Rail","Retail","Box","Morning","Trusted",
            [new(id+"a",1,i <= 64 ? group : "O"), new(id+"b",2,i == 1 ? single : "O")], items, items, items);
        if (JsonSerializer.Serialize(expected) != JsonSerializer.Serialize(await view.GetAsync(id)))
            throw new InvalidOperationException($"Document mismatch {mode} {id}");
    }
}
Console.WriteLine(JsonSerializer.Serialize(samples));
