using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using MongoDB.Driver;
using Npgsql;

var fault = args.AsSpan(3) switch
{
    ["--fault", "truncate-owners"] => StorageFault.TruncateOwners,
    ["--fault", "advance-cursor"] => StorageFault.AdvanceCursor,
    ["--fault", ..] => throw new ArgumentException("Expected one known storage fault."),
    _ => StorageFault.None
};
var connection = $"Host=127.0.0.1;Port={args[0]};Username=postgres;Password=fixture-only;Database={args[2]};Pooling=false;Enlist=false";
using var probe = new Probe();
await using var live = probe.Source(connection);
await using var operators = probe.Source(connection);
using var mongo = probe.Client($"mongodb://127.0.0.1:{args[1]}");
var facilities = mongo.GetDatabase(args[2]).GetCollection<Facility>("facilities");
if (args.Length > 3 && fault == StorageFault.None)
{
    await using var read = await live.OpenConnectionAsync();
    var search = new Search(read, facilities, args[3], 2, operators);
#if FANOUT
    if (args[4] == "--rename")
    {
        await search.ApplyAsync(JsonSerializer.Deserialize<Facility>(args[5]), JsonSerializer.Deserialize<Facility>(args[6]));
        Console.WriteLine(JsonSerializer.Serialize(probe.Roots.SelectMany(page => page)));
        return;
    }
#endif
    var results = new List<Document?>();
    foreach (string id in args.Skip(4))
        results.Add(await search.GetAsync(id));
    Console.WriteLine(JsonSerializer.Serialize(results));
    return;
}

await using var admin = new NpgsqlConnection(connection);
await admin.OpenAsync();
await using var setup = await live.OpenConnectionAsync();
await new NpgsqlCommand("""
    create table loads(id text collate "C" primary key, reference text, carrier_id text);
    create index on loads(carrier_id,id);
    create table stops(id text collate "C" primary key, load_id text collate "C", sequence int, facility_id text);
    create index on stops(load_id);
    create index on stops(facility_id,load_id);
    create table carriers(id text primary key, name text);
    """, admin).ExecuteNonQueryAsync();
await new Search(setup, facilities, "setup", 2, operators).InitializeAsync();
var sdk = await new NpgsqlCommand("select to_regclass('cohesive_root_documents') is not null", admin)
    .ExecuteScalarAsync() is true;
var docs = sdk ? "cohesive_root_documents" : "documents";
var builds = sdk ? "cohesive_root_generations" : "builds";
await new NpgsqlCommand($"""
    create view observed as select g.name,g.last_root,d.root,d.body from {builds} g
        join {docs} d on d.scope=g.id;
    create table writes(root text);
    create table faults(root text);
    create function monitor_write() returns trigger language plpgsql as $$
    begin
        if exists(select from faults where root=new.root) then
            raise exception 'injected storage fault' using errcode='P0166';
        end if;
        insert into writes values(coalesce(new.root,old.root));
        return null;
    end $$;
    create trigger observe_write after insert or update or delete on {docs}
        for each row execute function monitor_write();
    """, admin).ExecuteNonQueryAsync();

if (!sdk && fault != StorageFault.None)
    throw new NotSupportedException("Storage fault injection requires the SDK test fixture.");
var suite = new Suite(admin, live, operators, facilities, probe, args
#if RECOVERY
    , builds, sdk
#endif
) { Injection = fault };
var cases = new List<Func<Task>> { suite.Shape, suite.Pages, suite.Bounds };
#if FACILITIES
cases.AddRange([suite.Names, suite.Batching]);
#endif
#if CHANGES
cases.AddRange([suite.LoadChanges, suite.StopChanges, suite.Redelivery]);
#endif
#if FANOUT
cases.AddRange([suite.Rename, suite.Late, suite.Ownership]);
#endif
#if RECOVERY
cases.AddRange([suite.Resume, suite.Replacement, suite.Retry]);
#endif
#if CARRIERS
cases.Add(suite.CarrierChanges);
#endif

var catalog = JsonNode.Parse(File.ReadAllText("scorer/obligations.json"))!.AsObject();
var verdicts = new Dictionary<string, string>();
foreach (var check in cases)
{
    var id = catalog[check.Method.Name]!["id"]!.GetValue<string>();
    try
    {
        await check();
        verdicts[id] = "passed";
    }
    catch (Mismatch e)
    {
        verdicts[id] = e.Message;
    }
}
Console.WriteLine(JsonSerializer.Serialize(verdicts));

sealed class Mismatch(string message) : Exception(message);

sealed partial class Suite(NpgsqlConnection db, NpgsqlDataSource live, NpgsqlDataSource operators,
    IMongoCollection<Facility> facilities, Probe probe, string[] args
#if RECOVERY
    , string builds, bool sdk
#endif
)
{
    Fixture data = new();
    string name = "";
    int size;
    int number;

    static void Require(bool ok, string message)
    {
        if (!ok)
            throw new Mismatch(message);
    }

    NpgsqlCommand Sql(string text) => new(text, db);

    async Task<string[]> Strings(string query)
    {
        await using var rows = await Sql(query).ExecuteReaderAsync();
        List<string> values = [];
        while (await rows.ReadAsync())
            values.Add(rows.GetString(0));
        return values.ToArray();
    }

    Search Open(NpgsqlConnection connection, string? view = null) =>
        new(connection, facilities, view ?? name, size, operators);

    async Task Start(int page = 2, int count = 7, bool build = true)
    {
        name = "test" + ++number;
        size = page;
        data = Fixture.Seed(count);
        await Sql("truncate faults,writes").ExecuteNonQueryAsync();
        await data.Install(db, facilities);
        if (build)
            await Build();
    }

    async Task Build()
    {
        await using var sql = await live.OpenConnectionAsync();
        probe.Reset();
        await Open(sql).BackfillAsync();
        await Verify(name);
    }

    async Task Verify(string view, Fixture? expected = null)
    {
        expected ??= data;
        var pending = expected.Loads.Keys.ToHashSet();
        await using (var rows = await Sql($"select root,body from observed where name='{view}' and last_root is null")
            .ExecuteReaderAsync())
        {
            while (await rows.ReadAsync())
            {
                string key = rows.GetString(0);
                Require(pending.Remove(key), $"unexpected published root {key}");
                Require(!rows.IsDBNull(1) && JsonNode.DeepEquals(JsonNode.Parse(rows.GetString(1)),
                    JsonSerializer.SerializeToNode(expected.Expected(key))), $"persisted document {key}");
            }
        }
        Require(pending.Count == 0, "incomplete published key set");
        await using var sql = await live.OpenConnectionAsync();
        var reader = Open(sql, view);
        foreach (var id in expected.Loads.Keys.Append("absent"))
        {
            var actual = await reader.GetAsync(id);
            Require(JsonSerializer.Serialize(actual) == JsonSerializer.Serialize(expected.Expected(id)),
                $"document {id} differs from source projection");
        }
    }

    static void SameKeys(IEnumerable<string> actual, IEnumerable<string> expected, string reason) =>
        Require(actual.Order().SequenceEqual(expected.Order()), reason);

    void CheckReads(IEnumerable<string> expected, bool scan)
    {
        if (probe.Unknown.Count != 0 || (scan && probe.Scans.Count == 0))
            throw new NotSupportedException("Unrecognized source instrumentation " + string.Join(" ", probe.Unknown));
        Require(probe.Scans.All(n => n == size) && probe.ReverseLimits.All(n => n <= size)
            && (scan || probe.Scans.Count == 0), "unexpected root scan");
        if (scan && expected.Count() >= size)
            Require(probe.Roots.Any(batch => batch.Length == size), "never used a full root page");
        Require(!probe.UnfinishedPage && probe.Roots.All(batch => batch.Length <= size), "unbounded root batch");
        SameKeys(probe.Roots.SelectMany(b => b), expected, "unexpected root refresh");
        var pages = probe.Roots.Select(batch => batch.Where(data.Loads.ContainsKey).ToArray())
            .Where(batch => batch.Length > 0).ToArray();
        Require(probe.Stops.Count == pages.Length, "expected a bulk stop read per nonempty page");
        for (int i = 0; i < pages.Length; i++)
            SameKeys(probe.Stops[i], pages[i], "stop owner keys");
#if FACILITIES
        var requests = pages.Select(batch => data.Stops.Values.Where(s => batch.Contains(s.LoadId))
            .Select(s => s.FacilityId).Distinct().ToArray()).Where(keys => keys.Length > 0).ToArray();
        Require(probe.Facilities.Count == requests.Length, "unexpected facility query count");
        for (int i = 0; i < requests.Length; i++)
            SameKeys(probe.Facilities[i], requests[i], "facility keys");
#endif
    }

    async Task<string> FreshProcess(string mongoPort, params string[] arguments)
    {
        var start = new ProcessStartInfo("dotnet") { RedirectStandardOutput = true };
        foreach (var arg in new[] { typeof(Suite).Assembly.Location, args[0], mongoPort, args[2], name }.Concat(arguments))
            start.ArgumentList.Add(arg);
        using var process = Process.Start(start)!;
        var output = await process.StandardOutput.ReadToEndAsync();
        await process.WaitForExitAsync();
        if (process.ExitCode != 0)
            throw new InvalidOperationException("Fresh process failed. See child diagnostics.");
        return output.Trim();
    }

    async Task RestartRead()
    {
        // A new OS process gets no source tables and a closed MongoDB endpoint.
        await Sql("alter table loads rename to hidden_loads; alter table stops rename to hidden_stops; alter table carriers rename to hidden_carriers").ExecuteNonQueryAsync();
        try
        {
            string[] keys = [.. data.Loads.Keys, "absent"];
            Require(await FreshProcess("1", keys) == JsonSerializer.Serialize(keys.Select(data.Expected)),
                "read after restart needs source access or returned wrong data");
        }
        finally
        {
            await Sql("alter table hidden_loads rename to loads; alter table hidden_stops rename to stops; alter table hidden_carriers rename to carriers").ExecuteNonQueryAsync();
        }
    }

    async Task Unpublished()
    {
        await using var sql = await live.OpenConnectionAsync();
        var search = Open(sql);
        try
        {
            await search.GetAsync("A");
            throw new Mismatch("unbuilt read succeeded");
        }
        catch (InvalidOperationException e) when (e.Message.Contains("published")) { }
#if CHANGES
        try
        {
            await search.ApplyAsync(null, data.Loads["A"]);
            throw new Mismatch("unbuilt delivery succeeded");
        }
        catch (InvalidOperationException e) when (e.Message.Contains("published") || e.Message.Contains("initial backfill")) { }
#endif
    }
}
