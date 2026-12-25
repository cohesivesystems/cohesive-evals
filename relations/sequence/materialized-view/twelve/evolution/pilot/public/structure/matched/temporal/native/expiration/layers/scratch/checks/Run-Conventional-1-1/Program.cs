using Npgsql;
using MongoDB.Driver;
using System.Text.Json;

if (args[0] == "combine")
{
    using var current = JsonDocument.Parse(File.ReadAllText(args[1]));
    using var future = JsonDocument.Parse(File.ReadAllText(args[2]));
    Console.WriteLine(JsonSerializer.Serialize(new {
        names = current.RootElement.GetProperty("names"),
        future = future.RootElement.GetProperty("names"),
        owners = current.RootElement.GetProperty("owners"),
        refresh = future.RootElement.GetProperty("owners")
    }));
    return;
}
var proposed = args[0] == "22";
const string connectionString = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var operators = NpgsqlDataSource.Create(connectionString);
await using var sql = await operators.OpenConnectionAsync();
var schema = "verification_" + Guid.NewGuid().ToString("N");
async Task Execute(string statement, params object[] values)
{
    await using var cmd = new NpgsqlCommand(statement, sql);
    foreach (var value in values) cmd.Parameters.AddWithValue(value);
    await cmd.ExecuteNonQueryAsync();
}
await Execute($"create schema {schema}");
try
{
    await Execute($"set search_path to {schema}");
    await Execute(Schema.Sources);
    await SchemaChanges.Apply(s => Execute(s));
    var probes = new (string owner, string equipment, string? market, long? time)[] {
        ("A","e","W",9), ("B","e","W",15), ("C","e","W",20),
        ("D","e","W",25), ("E","e","W",30), ("F","e","W",35),
        ("G","e","W",38), ("H","e","W",45), ("I","g","W",10),
        ("J","g","W",12), ("K","e","E",27), ("L","e",null,23),
        ("M","e","W",null), ("N","g","E",23), ("O","g","W",31),
        ("P","e","W",24), ("P","e","E",26), ("Q","g",null,11)
    };
    foreach (var owner in probes.Select(p => p.owner).Distinct())
        await Execute("insert into loads(id,reference) values($1,$1)", owner);
    for (int i=0; i<probes.Length; i++)
    {
        var p = probes[i];
        await using var cmd = new NpgsqlCommand("insert into equipment_assignments(id,load_id,equipment_id,market,assigned_at) values($1,$2,$3,$4,$5)",sql);
        cmd.Parameters.AddWithValue(i.ToString("D2"));
        cmd.Parameters.AddWithValue(p.owner);
        cmd.Parameters.AddWithValue(p.equipment);
        cmd.Parameters.AddWithValue(NpgsqlTypes.NpgsqlDbType.Text,(object?)p.market ?? DBNull.Value);
        cmd.Parameters.AddWithValue(NpgsqlTypes.NpgsqlDbType.Bigint,(object?)p.time ?? DBNull.Value);
        await cmd.ExecuteNonQueryAsync();
    }
    await Execute("""
        insert into equipment_types values ('t','Live');
        insert into equipment values ('e','t');
        insert into equipment_names values ('pair','e','W',10,'Pair',20),('empty','e','W',40,'',null);
        """);
    if (proposed) await Execute("""
        insert into unit_names values ('early','e',5,'Early',null),('unit','e',15,'Unit',25),
            ('late','e',35,'Late',38),('ghost','g',8,'Ghost',12);
        insert into market_names values ('west','W',5,'West',30),('again','W',45,'Again',null),('east','E',10,'East',null);
        """);
    var search = new Search(sql, null!, "verification", 2, operators);
    await search.InitializeAsync();
    await search.BackfillAsync();
    var names = new List<string?>();
    for (int i=0; i<probes.Length; i++)
    {
        var doc = await search.GetAsync(probes[i].owner) ?? throw new Exception("Missing document");
        names.Add(doc.AdditionalEquipment.Single(a => a.AssignmentId == i.ToString("D2")).TypeName);
    }
    // Record every document write, including replacements with identical bodies.
    await Execute("""
        create table touched(root text);
        create function record_touch() returns trigger language plpgsql as $$
        begin
            if TG_OP = 'DELETE' then insert into touched values(old.root); return old; end if;
            insert into touched values(new.root); return new;
        end $$;
        create trigger document_touch after insert or update or delete on documents
        for each row execute function record_touch();
        """);
    var owners = new List<string>();
    async Task Event<T>(T? before, T? after) where T : class
    {
        await Execute("truncate touched");
        if (proposed || (before ?? after) is not (UnitName or MarketName))
            await search.ApplyAsync(before,after);
        await using var cmd = new NpgsqlCommand("select coalesce(string_agg(distinct root,'' order by root),'') from touched",sql);
        owners.Add((string)(await cmd.ExecuteScalarAsync())!);
    }
    var pair = new EquipmentName("pair","e","W",10,"Pair",20);
    var unit = new UnitName("unit","e",15,"Unit",25);
    var west = new MarketName("west","W",5,"West",30);
    var again = new MarketName("again","W",45,"Again");
    var ghost = new UnitName("ghost","g",8,"Ghost",12);
    var empty = new EquipmentName("empty","e","W",40,"");
    await Event(pair with {Name="Old"},pair);
    await Event(unit with {Name="Old"},unit);
    await Event(unit with {ExpiresAt=31},unit);
    await Event(new UnitName("deleted","e",22,"Deleted",24),null);
    await Event(west with {Name="Old"},west);
    await Event(null,west);
    await Event(again with {Market="E",EffectiveFrom=12,ExpiresAt=15},again);
    await Event(new EquipmentType("t","Old"),new EquipmentType("t","Live"));
    await Event(ghost with {Name="Old"},ghost);
    await Event(empty with {Name="Old"},empty);
    Console.WriteLine(JsonSerializer.Serialize(new {names,owners}));
}
finally
{
    await Execute("set search_path to public");
    await Execute($"drop schema {schema} cascade");
}
