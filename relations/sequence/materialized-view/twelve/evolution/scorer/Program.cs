using System.Text.Json;
using System.Text.Json.Nodes;
using MongoDB.Driver;
using Npgsql;

#if COHESIVE
AppContext.SetSwitch("Cohesive.Experiment.TypedPages", true);
#endif
var connection = $"Host=127.0.0.1;Port={args[0]};Username=postgres;Password=fixture-only;Database={args[2]};Pooling=false;Enlist=false";
using var probe = new Probe();
await using var live = probe.Source(connection);
await using var operators = probe.Source(connection);
await using var admin = new NpgsqlConnection(connection);
await admin.OpenAsync();
using var mongo = probe.Client($"mongodb://127.0.0.1:{args[1]}");
var db = mongo.GetDatabase(args[2]);
if (args[3] == "reopen")
{
    var ok = await Reopen.Check(admin, live, operators, mongo.GetDatabase(args[2] + "_empty"), probe);
    Console.WriteLine(JsonSerializer.Serialize(new { reopened = ok }));
    return;
}
var facilities = db.GetCollection<Facility>("facilities");
var profiles = db.GetCollection<Profile>("profiles");
var preferences = db.GetCollection<Preferences>("preferences");
Task Sql(string text) => new NpgsqlCommand(text, admin).ExecuteNonQueryAsync();
await Sql(Schema.Sources);
#if REFERENCE
await SchemaChanges.Apply(Sql);
#endif
await Sql("""
    insert into loads select id,id,'x','x','unit' from unnest(array['A','B','C','D','E']) id;
    insert into loads values ('Z','Z',null,null,null);
    insert into stops select id,id,3,'x' from loads where id!='Z';
    insert into stops values('a','A',1,'late'),('b','A',1,'x'),('orphan','gone',1,'x');
    insert into shipments values ('2','A','two'),('1','A','one');
    insert into tracking_events values ('2','A','late'),('1','A','early');
    insert into dispatch_notes values ('2','A','right'),('1','A','left');
    """);
#if SHIPMENT_NOTES
await Sql("update dispatch_notes set shipment_id='1'");
#endif
await facilities.InsertOneAsync(new("x", "Dock"));
await preferences.InsertOneAsync(new("x", "Morning"));
await profiles.InsertOneAsync(new("x", "Trusted"));

static Document Original(string id, string reference, string? carrier, string? customer, string? type,
    string? prefs, string? profile, Visit[] visits, Item[] shipments, Item[] events, Item[] notes) =>
    new(id, reference, carrier, customer, type, prefs, profile, visits, shipments, events, notes
#if REFERENCE
        , null
#endif
#if MANAGERS
        , null
#endif
#if ASSIGNMENTS
        , []
#endif
    );
var shared = new[] { "A", "B", "C", "D", "E" };
var expected = shared.ToDictionary(id => id, id => Original(id, id, "Rail", "Retail", "Box",
    "Morning", "Trusted", [new(id, 3, "Dock")], [], [], []));
expected["Z"] = Original("Z", "Z", null, null, null, null, null, [], [], [], []);
expected["A"] = expected["A"] with
{
    Stops = [new("a", 1, null), new("b", 1, "Dock"), new("A", 3, "Dock")],
    Shipments = [new("1", "one"), new("2", "two")],
    Events = [new("1", "early"), new("2", "late")],
    Notes = [new("1", "left"), new("2", "right")]
};
var mainName = "wide";
Search Open(NpgsqlConnection sql, string? name = null) => new(sql, db, name ?? mainName, 2, operators);
await using (var setup = await live.OpenConnectionAsync())
    await Open(setup).InitializeAsync();
#if COHESIVE
const string table = "cohesive_root_documents", builds = "cohesive_root_generations";
#else
const string table = "documents", builds = "builds";
#endif
await Sql($"""
    create view observed as select g.name,g.last_root,d.root,d.body from {builds} g join {table} d on d.scope=g.id;
    create table writes(root text, operation text);
    create table faults(root text);
    create function monitor() returns trigger language plpgsql as $$
    begin
        if exists(select from faults where root=new.root) then
            raise exception 'injected' using errcode='P0166';
        end if;
        insert into writes values(coalesce(new.root,old.root),tg_op);
        return null;
    end $$;
    create trigger monitor after insert or update or delete on {table} for each row execute function monitor();
    """);

static void Require(bool ok, string reason)
{
    if (!ok) throw new Mismatch(reason);
}
async Task<string[]> Keys(string query)
{
    await using var reader = await new NpgsqlCommand(query, admin).ExecuteReaderAsync();
    List<string> ids = [];
    while (await reader.ReadAsync()) ids.Add(reader.GetString(0));
    return ids.Order(StringComparer.Ordinal).ToArray();
}
static void Equal<T>(T expected, T? actual, string reason)
{
    var wanted = JsonSerializer.SerializeToNode(expected);
    var got = JsonSerializer.SerializeToNode(actual);
    Require(JsonNode.DeepEquals(wanted, got), $"{reason} expected {wanted} got {got}");
}
async Task Persisted<T>(string name, string key, T wanted)
{
    await using var command = new NpgsqlCommand(
        "select body::text from observed where name=$1 and root=$2 and last_root is null", admin);
    command.Parameters.AddWithValue(name);
    command.Parameters.AddWithValue(key);
    var raw = await command.ExecuteScalarAsync();
    Require(raw is string json && JsonNode.DeepEquals(JsonNode.Parse(json),JsonSerializer.SerializeToNode(wanted)),
        $"persisted document {name}/{key}");
}
async Task Verify(string? name = null)
{
    name ??= mainName;
    var keys = await Keys($"select root from observed where name='{name}' and last_root is null");
    Require(keys.SequenceEqual(expected.Keys.Order(StringComparer.Ordinal)), "published keys");
    await using var sql = await live.OpenConnectionAsync();
    var view = Open(sql, name);
    foreach (var (id, doc) in expected)
    {
        Equal(doc, await view.GetAsync(id), $"document {id}");
        await Persisted(name,id,doc);
    }
}
void CheckProbe()
{
    Require(probe.Facilities.All(keys => keys.Length > 0 && keys.Distinct().Count() == keys.Length),
        "empty or duplicate Mongo request");
    Require(probe.MongoLimits.All(limit => limit == 101), "Mongo overflow probe");
    Require(probe.AssignmentPages.All(page => page.Length <= 2 && page.Length > 0), "assignment page size");
    if (probe.Unknown.Count > 0)
        throw new NotSupportedException("Unrecognized source instrumentation");
}
async Task Build(string? name = null)
{
    probe.Reset();
    await using var sql = await live.OpenConnectionAsync();
    await Open(sql, name).BackfillAsync();
    CheckProbe();
}
async Task Change<T>(T? before, T? after, params string[] affected) where T : class
{
    await Sql("truncate writes");
    probe.Reset();
    await using var sql = await live.OpenConnectionAsync();
    await Open(sql).ApplyAsync(before, after);
    CheckProbe();
    await CheckRefresh(affected);
    await Verify();
}
async Task CheckRefresh(string[] affected)
{
    // Observe both committed writes and root reads, even for superficially unchanged rows.
    var actual = await Keys("select distinct root from writes");
    Require(actual.SequenceEqual(affected),
        $"affected roots expected [{string.Join(",",affected)}] got [{string.Join(",",actual)}]");
    Require((await Keys("select root from writes where operation!='DELETE' group by root having count(*)>1")).Length == 0,
        "duplicate document writes");
    Require(probe.Scans.Count == 0 && probe.ReverseLimits.All(n => n <= 2)
        && probe.Roots.All(r => r.Length <= 2) &&
        probe.Roots.SelectMany(r => r).Order(StringComparer.Ordinal).SequenceEqual(affected), "refresh bounds");
}
void CheckPages(string after, string[] ids, string reason)
{
    Require(!probe.UnfinishedPage && probe.Scans.Count > 0 && probe.Scans.All(n => n == 2), reason);
    // Require every cursor including the terminal empty scan. When the scan
    // returns full rows, the Stop lookup independently exposes the page IDs.
    var cursors = ids.Chunk(2).Select(page => page[^1]).Prepend(after);
    Require(probe.ScanCursors.SequenceEqual(cursors), reason);
    var pages = probe.Roots.Count == 0 ? probe.Stops : probe.Roots;
    Require(pages.Count == ids.Length / 2 && pages.All(page => page.Length == 2)
        && pages.SelectMany(page => page).SequenceEqual(ids), reason);
}
List<string> passed = [];
var check = "page";
void Next(string next)
{
    passed.Add(check);
    check = next;
}
try
{
    await Build();
    CheckPages("", expected.Keys.ToArray(), "root page");
    Require(probe.Stops.Count == 3 && probe.Facilities.Count == 9 &&
        probe.Facilities.All(keys => keys.Length == keys.Distinct().Count()), "bulk lookups");
    Next("collections");
    await Verify();
    Next("shared");
    await facilities.ReplaceOneAsync(f => f.Id == "x", new Facility("x", "Yard"));
    foreach (var id in shared)
        expected[id] = expected[id] with { Stops = expected[id].Stops.Select(s =>
            s.Id == "a" ? s : s with { FacilityName = "Yard" }).ToArray() };
    await Change(new Facility("x", "Dock"), new Facility("x", "Yard"), shared);
    Next("late");
    await facilities.InsertOneAsync(new("late", "Pier"));
    expected["A"] = expected["A"] with { Stops = [new("a", 1, "Pier"), ..expected["A"].Stops.Skip(1)] };
    await Change<Facility>(null, new("late", "Pier"), "A");
    Next("chain");
    await Sql("update equipment_types set name='Reefer' where id='x'");
    foreach (var id in shared) expected[id] = expected[id] with { EquipmentType = "Reefer" };
    await Change(new EquipmentType("x", "Box"), new EquipmentType("x", "Reefer"), shared);
    await profiles.DeleteOneAsync(p => p.Id == "x");
    foreach (var id in shared) expected[id] = expected[id] with { Profile = null };
    await Change(new Profile("x", "Trusted"), null, shared);
    Next("reassign");
    await Sql("update loads set equipment_id='other' where id='B'");
    expected["B"] = expected["B"] with { EquipmentType = "Van" };
    var prior = new Load("B", "B", "x", "x", "unit");
    await Change(prior, prior with { EquipmentId = "other" }, "B");
    await Sql("update equipment_types set name='Chilled' where id='x'");
    var remaining = shared.Where(id => id != "B").ToArray();
    foreach (var id in remaining) expected[id] = expected[id] with { EquipmentType = "Chilled" };
    await Change(new EquipmentType("x", "Reefer"), new EquipmentType("x", "Chilled"), remaining);
    await Sql("update equipment_types set name='Truck' where id='y'");
    expected["B"] = expected["B"] with { EquipmentType = "Truck" };
    await Change(new EquipmentType("y", "Van"), new EquipmentType("y", "Truck"), "B");
    Next("move");
    await Sql("update shipments set load_id='Z' where id='2'");
    expected["A"] = expected["A"] with { Shipments = [new("1", "one")] };
    expected["Z"] = expected["Z"] with { Shipments = [new("2", "two")] };
    await Change(new Shipment("2", "A", "two"), new Shipment("2", "Z", "two"), "A", "Z");
    Next("retry");
    await Sql("insert into faults values('D'); truncate writes");
    await preferences.ReplaceOneAsync(p => p.Id == "x", new Preferences("x", "Afternoon"));
    await using (var sql = await live.OpenConnectionAsync())
    {
        try
        {
            await Open(sql).ApplyAsync(new Preferences("x", "Morning"), new Preferences("x", "Afternoon"));
            throw new Mismatch("missing incremental fault");
        }
        catch (PostgresException e) when (e.SqlState == "P0166") { }
    }
    Require((await Keys("select root from writes")).Length == 0, "partial delivery");
    await Verify();
    await Sql("truncate faults");
    foreach (var id in shared) expected[id] = expected[id] with { Preferences = "Afternoon" };
    await Change(new Preferences("x", "Morning"), new Preferences("x", "Afternoon"), shared);
    Next("recovery");
    await Sql("insert into faults values('D')");
    try
    {
        await Build();
        throw new Mismatch("missing fault");
    }
    catch (PostgresException e) when (e.SqlState == "P0166") { }
    await Verify();
    Require((await Keys("select root from observed where last_root is not null")).SequenceEqual(["A", "B"]), "rollback");
    await Sql("truncate faults");
    await Build();
    CheckPages("B", ["C", "D", "E", "Z"], "resume");
    await Verify();
    Next("overflow");
#if SHIPMENT_NOTES
    await Sql("insert into shipments values('D','D','overflow')");
#endif
    await Sql("insert into dispatch_notes select 'n'||i,'D','extra' from generate_series(1,101) i");
    try
    {
        await Build();
        throw new Mismatch("overflow published");
    }
    catch (InvalidOperationException e) when (e.Message.Contains("source row limit")) { }
    await Verify();
#if SHIPMENT_NOTES
    await Sql("delete from dispatch_notes where shipment_id='D'; delete from shipments where id='D'");
#else
    await Sql("delete from dispatch_notes where load_id='D'");
#endif
    await Build();
    Next("rebuild");
    await Sql("delete from loads where id='D'");
    expected.Remove("D");
    await Change(new Load("D", "D", "x", "x", "unit"), null, "D");
    await Build("fresh");
    await Verify("fresh");
    await Verify();
    // HOLDOUT
    // EVOLUTION
    passed.Add(check);
    Console.WriteLine(JsonSerializer.Serialize(new { passed, failed = (string?)null }));
}
catch (Mismatch e)
{
    Console.WriteLine(JsonSerializer.Serialize(new { passed, failed = check, reason = e.Message }));
}

sealed class Mismatch(string message) : Exception(message);
