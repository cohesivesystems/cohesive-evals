using Npgsql;
using System.Text.Json;

if (args[0] == "combine")
{
    using var a = JsonDocument.Parse(File.ReadAllText(args[1]));
    using var b = JsonDocument.Parse(File.ReadAllText(args[2]));
    Console.WriteLine(JsonSerializer.Serialize(new { names = a.RootElement.GetProperty("names"), future = b.RootElement.GetProperty("names"), owners = a.RootElement.GetProperty("owners"), refresh = b.RootElement.GetProperty("owners") }));
    return;
}

var proposed = args[0] == "22";
const string connection = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var sql = new NpgsqlConnection(connection);
await sql.OpenAsync();
var schema = "check_" + Guid.NewGuid().ToString("N");
async Task Run(string query, params object[] values)
{
    await using var command = new NpgsqlCommand(query, sql);
    foreach (var value in values) command.Parameters.AddWithValue(value);
    await command.ExecuteNonQueryAsync();
}
await Run($"create schema {schema}");
try
{
    await Run($"set search_path to {schema}");
    await using var operators = NpgsqlDataSource.Create(connection + ";Search Path=" + schema);
    await Run(Schema.Sources);
    await SchemaChanges.Apply(q => Run(q));
    await Run("""
        insert into equipment_types values ('type','Live');
        insert into equipment values ('e','type');
        insert into equipment_names values ('pair','e','W',10,'Pair',20),('empty','e','W',40,'',null);
        """);
    if (proposed)
        await Run("""
            insert into unit_names values ('early','e',5,'Early',null),('unit','e',15,'Unit',25),
                ('late','e',35,'Late',38),('ghost','g',8,'Ghost',12);
            insert into market_names values ('west','W',5,'West',30),('again','W',45,'Again',null),
                ('east','E',10,'East',null);
            """);
    (string Owner, string Equipment, string? Market, long? Time)[] probes =
    [
        ("A","e","W",9),("B","e","W",15),("C","e","W",20),("D","e","W",25),
        ("E","e","W",30),("F","e","W",35),("G","e","W",38),("H","e","W",45),
        ("I","g","W",10),("J","g","W",12),("K","e","E",27),("L","e",null,23),
        ("M","e","W",null),("N","g","E",23),("O","g","W",31),("P","e","W",24),
        ("P","e","E",26),("Q","g",null,11)
    ];
    foreach (var owner in probes.Select(p => p.Owner).Distinct())
        await Run("insert into loads(id,reference) values ($1,$1)", owner);
    for (int i = 0; i < probes.Length; i++)
    {
        var p = probes[i];
        await Run("insert into equipment_assignments values ($1,$2,$3,$4::text,$5::bigint)",
            $"a{i}", p.Owner, p.Equipment, (object?)p.Market ?? DBNull.Value, (object?)p.Time ?? DBNull.Value);
    }
    var search = new Search(sql, null!, "search", 2, operators);
    await search.InitializeAsync();
    await search.BackfillAsync();
    var names = new List<string?>();
    for (int i = 0; i < probes.Length; i++)
        names.Add((await search.GetAsync(probes[i].Owner))!.AdditionalEquipment.Single(a => a.AssignmentId == $"a{i}").TypeName);

    // Capture actual document writes, including refreshes whose resulting body is identical.
    await Run("""
        create table refreshed(root text);
        create function track_refresh() returns trigger language plpgsql as $$
        begin insert into refreshed values (new.root); return new; end $$;
        create trigger track_refresh after insert on documents for each row execute function track_refresh();
        """);
    var owners = new List<string>();
    async Task Event<T>(T? before, T? after) where T : class
    {
        await Run("truncate refreshed");
        if (proposed || (before ?? after) is not (UnitName or MarketName))
            await search.ApplyAsync(before, after);
        await using var command = new NpgsqlCommand("select distinct root from refreshed order by root", sql);
        await using var reader = await command.ExecuteReaderAsync();
        var roots = new List<string>();
        while (await reader.ReadAsync()) roots.Add(reader.GetString(0));
        owners.Add(string.Concat(roots));
    }
    var pair = new EquipmentName("pair","e","W",10,"Pair",20);
    var unit = new UnitName("unit","e",15,"Unit",25);
    var west = new MarketName("west","W",5,"West",30);
    var ghost = new UnitName("ghost","g",8,"Ghost",12);
    var empty = new EquipmentName("empty","e","W",40,"");
    await Event(pair with { Name = "Old pair" }, pair);
    await Event(unit with { Name = "Old unit" }, unit);
    await Event(unit with { ExpiresAt = 31 }, unit);
    await Event(new UnitName("deleted","e",22,"Deleted",24), null);
    await Event(west with { Name = "Old west" }, west);
    await Event(null, west);
    await Event(new MarketName("again","E",12,"Again",15), new MarketName("again","W",45,"Again"));
    await Event(new EquipmentType("type","Old"), new EquipmentType("type","Live"));
    await Event(ghost with { Name = "Old ghost" }, ghost);
    await Event(empty with { Name = "Old empty" }, empty);
    Console.WriteLine(JsonSerializer.Serialize(new { names, owners }));
}
finally
{
    await Run($"drop schema {schema} cascade");
}
