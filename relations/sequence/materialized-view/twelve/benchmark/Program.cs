using System.Diagnostics;
using System.Text.Json;
using MongoDB.Driver;
using MongoDB.Driver.Core.Events;
using Npgsql;

var connection = $"Host=127.0.0.1;Port={args[0]};Username=postgres;Password=fixture-only;Database={args[2]};Pooling=false;Enlist=false";
var diagnose = args is [_, _, _, "--diagnose", ..];
var analyze = diagnose && args.Length == 5 && args[4] == "--analyze";
var scale = args is [_, _, _, "--scale", _, _];
var sustained = args is [_, _, _, "--sustained"];
var traceLarge = sustained || (diagnose && args.Length == 5);
var loads = scale ? int.Parse(args[4]) : traceLarge ? 2048 : 512;
var stops = scale ? int.Parse(args[5]) : traceLarge ? 5 : 2;
if (loads is not (512 or 2048) || stops is not (2 or 5))
    throw new ArgumentException("Unsupported load or stop count.");
int calls = 0, statements = 0;
using var listener = new ActivityListener
{
    ShouldListenTo = source => source.Name == "Npgsql",
    Sample = (ref ActivityCreationOptions<ActivityContext> _) => ActivitySamplingResult.AllData
};
var builder = new NpgsqlDataSourceBuilder(connection);
if (diagnose)
{
    ActivitySource.AddActivityListener(listener);
    builder.ConfigureTracing(t => t
        .ConfigureCommandEnrichmentCallback((_, _) => { calls++; statements++; })
        .ConfigureBatchEnrichmentCallback((_, batch) => { calls++; statements += batch.BatchCommands.Count; }));
}
await using var operators = builder.Build();
await using var sql = await operators.OpenConnectionAsync();
Task Exec(string text) => new NpgsqlCommand(text, sql).ExecuteNonQueryAsync();
await Exec(Schema.Sources);
await Exec($"""
    create extension pg_stat_statements;
    insert into loads select lpad(i::text,4,'0'), 'Ref','x','x','unit' from generate_series(1,{loads}) i;
    insert into stops select id||'a',id,1,case when id<='0064' then 'group' else 'other' end from loads;
    insert into stops select id||'b',id,2,case when id='0001' then 'single' else 'other' end from loads;
    insert into shipments select id||suffix,id,suffix from loads cross join unnest(array['a','b']) suffix;
    insert into tracking_events select * from shipments;
    insert into dispatch_notes select * from shipments;
    """);
// Additional stops each use a distinct facility. Preserve the original
// single, group and other memberships, including repeated visits to other.
if (stops > 2)
    await Exec($"""
        insert into stops
        select id||'-'||n, id, n, 'extra-'||id||'-'||n
        from loads cross join generate_series(3,{stops}) n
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
if (stops > 2)
    await facilities.InsertManyAsync(
        from i in Enumerable.Range(1, loads)
        from n in Enumerable.Range(3, stops - 2)
        select new Facility($"extra-{i:D4}-{n}", $"Extra {i}/{n}"));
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

if (sustained)
{
    await new Sustained(sql, facilities, view, loads).Run();
    return;
}

string single = "S", group = "G", other = "O";
string[] modes = scale || traceLarge ? ["rebuild", "single", "group", "other"] : ["rebuild", "single", "group"];
List<object> samples = [];
foreach (var warm in new[] { true, false })
foreach (var mode in modes)
{
    Facility before = new(mode, mode switch { "single" => single, "group" => group, _ => other });
    Facility after = before with { Name = before.Name + "!" };
    if (mode != "rebuild")
    {
        await facilities.ReplaceOneAsync(f => f.Id == mode, after);
        if (mode == "single") single = after.Name;
        else if (mode == "group") group = after.Name;
        else other = after.Name;
    }
    // Only the paired diagnostic refreshes planner statistics. Exclude the
    // maintenance itself from the counters and never use this for client timings.
    if (!warm && analyze)
        await Exec("analyze cohesive_root_dependencies");
    await Exec("truncate writes; select pg_stat_statements_reset()");
    finds = returned = 0;
    calls = statements = 0;
    var start = GC.GetTotalAllocatedBytes(true);
    var timer = Stopwatch.StartNew();
    if (mode == "rebuild") await view.BackfillAsync();
    else await view.ApplyAsync(before, after);
    timer.Stop();
    var allocated = GC.GetTotalAllocatedBytes(true) - start;

    // Snapshot before the observer issues its own SQL. One batch is one driver call.
    var driver = new { calls, statements };
    // Count source result rows (including key scans), excluding storage and control statements.
    await using var stats = new NpgsqlCommand("""
        with work as (
            select calls, rows, total_plan_time, total_exec_time,
                replace(query,'"','') ~* '^\s*select\s.*\mfrom\s+(public\.)?(loads|stops|customers|equipment|equipment_types|carriers|shipments|tracking_events|dispatch_notes)\M' as source,
                replace(query,'"','') ~* '\minsert\s+into\s+(public\.)?cohesive_root_dependencies\M' as dependency,
                replace(query,'"','') ~* '^\s*select\s.*\mfrom\s+(public\.)?cohesive_root_dependencies\M' as reverse_read
            from pg_stat_statements
            where toplevel and dbid=(select oid from pg_database where datname=current_database())
        )
        select sum(calls) filter (where source)::bigint, sum(rows) filter (where source)::bigint,
            sum(total_plan_time) filter (where source), sum(total_exec_time) filter (where source),
            sum(calls) filter (where dependency)::bigint, sum(rows) filter (where dependency)::bigint,
            sum(total_plan_time) filter (where dependency), sum(total_exec_time) filter (where dependency),
            coalesce(sum(calls) filter (where reverse_read),0)::bigint,
            coalesce(sum(rows) filter (where reverse_read),0)::bigint,
            coalesce(sum(total_exec_time) filter (where reverse_read),0)
        from work
        """, sql);
    await using var reader = await stats.ExecuteReaderAsync();
    await reader.ReadAsync();
    long selects = reader.GetInt64(0), rows = reader.GetInt64(1);
    if (diagnose && !warm)
    {
        if (driver.calls == 0 || reader.IsDBNull(4) || reader.GetDouble(2) <= 0)
            throw new NotSupportedException("Missing driver, dependency or planning statistics.");
        var source = new { selects, rows, planMs = reader.GetDouble(2), execMs = reader.GetDouble(3) };
        var dependency = new { calls = reader.GetInt64(4), inserted = reader.GetInt64(5),
            planMs = reader.GetDouble(6), execMs = reader.GetDouble(7) };
        var reverse = new { calls = reader.GetInt64(8), rows = reader.GetInt64(9), execMs = reader.GetDouble(10) };
        samples.Add(new { mode, driver, source, dependency, reverse });
    }
    await reader.CloseAsync();
    int roots = mode switch { "rebuild" => loads, "single" => 1, "group" => 64, _ => loads - 1 };
    var written = (string[]) (await new NpgsqlCommand("select array_agg(root order by root) from writes", sql)
        .ExecuteScalarAsync())!;
    if (partial != 0 || finds == 0 || rows < 9 * roots ||
        !written.SequenceEqual(Enumerable.Range(mode == "other" ? 2 : 1, roots).Select(i => $"{i:D4}")))
        throw new InvalidOperationException($"Unexpected observations {mode}: {finds}, {rows}, {written.Length}");
    if (!warm && !diagnose) samples.Add(new { mode, roots, ms = timer.Elapsed.TotalMilliseconds, allocated, selects, rows, finds, returned });

    for (int i = 1; i <= loads; i++)
    {
        var id = $"{i:D4}";
        Item[] items = [new(id+"a","a"), new(id+"b","b")];
        var expected = new Document(id,"Ref","Rail","Retail","Box","Morning","Trusted",
            [new(id+"a",1,i <= 64 ? group : other), new(id+"b",2,i == 1 ? single : other),
             .. Enumerable.Range(3, stops - 2).Select(n => new Visit($"{id}-{n}",n,$"Extra {i}/{n}"))], items, items, items);
        if (JsonSerializer.Serialize(expected) != JsonSerializer.Serialize(await view.GetAsync(id)))
            throw new InvalidOperationException($"Document mismatch {mode} {id}");
    }
}
Console.WriteLine(JsonSerializer.Serialize(samples));
