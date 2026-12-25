using System.Text.Json;
using Npgsql;
using MongoDB.Driver;

if (args[0] == "combine")
{
    using var a = JsonDocument.Parse(File.ReadAllText(args[1]));
    using var b = JsonDocument.Parse(File.ReadAllText(args[2]));
    Console.WriteLine(JsonSerializer.Serialize(new { names = a.RootElement.GetProperty("names"), future = b.RootElement.GetProperty("names"), owners = a.RootElement.GetProperty("owners"), refresh = b.RootElement.GetProperty("owners") }));
    return;
}
var stage = int.Parse(args[0]);
var cs = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var connection = new NpgsqlConnection(cs);
await connection.OpenAsync();
var schema = "verify_" + Guid.NewGuid().ToString("N");
async Task Sql(string sql, params object[] values)
{
    await using var cmd = new NpgsqlCommand(sql, connection);
    foreach (var value in values) cmd.Parameters.AddWithValue(value);
    await cmd.ExecuteNonQueryAsync();
}
await Sql($"create schema {schema}");
try
{
    await Sql($"set search_path to {schema},public");
    await Sql(Schema.Sources);
    await SchemaChanges.Apply(s => Sql(s));
    await using var operators = NpgsqlDataSource.Create(cs + ";Search Path=" + schema + ",public");
    var search = new Search(connection, new MongoClient("mongodb://127.0.0.1:27017").GetDatabase("unused"), "check", 2, operators);
    await search.InitializeAsync();
    await Sql("insert into equipment_types values ('type','Live'); insert into equipment values ('e','type')");
    await Sql("insert into equipment_names values ('pair','e','W',10,'Pair',20),('blank','e','W',40,'',null)");
    if (stage == 22)
    {
        await Sql("insert into unit_names values ('early','e',5,'Early',null),('unit','e',15,'Unit',25),('late','e',35,'Late',38),('ghost','g',8,'Ghost',12)");
        await Sql("insert into market_names values ('west','W',5,'West',30),('again','W',45,'Again',null),('east','E',10,'East',null)");
    }
    (string Owner,string Equipment,string? Market,long? Time)[] probes = [
        ("A","e","W",9),("B","e","W",15),("C","e","W",20),("D","e","W",25),
        ("E","e","W",30),("F","e","W",35),("G","e","W",38),("H","e","W",45),
        ("I","g","W",10),("J","g","W",12),("K","e","E",27),("L","e",null,23),
        ("M","e","W",null),("N","g","E",23),("O","g","W",31),("P","e","W",24),
        ("P","e","E",26),("Q","g",null,11)];
    foreach (var owner in probes.Select(p => p.Owner).Distinct())
        await Sql("insert into loads(id,reference) values ($1,$1)", owner);
    for (int i=0;i<probes.Length;i++)
    {
        var p=probes[i];
        await Sql("insert into equipment_assignments(id,load_id,equipment_id,market,assigned_at) values ($1,$2,$3,$4::text,$5::bigint)",
            $"a{i:D2}",p.Owner,p.Equipment,(object?)p.Market ?? DBNull.Value,(object?)p.Time ?? DBNull.Value);
    }
    await search.BackfillAsync();
    var names = new List<string?>();
    for (int i=0;i<probes.Length;i++)
    {
        var document = await search.GetAsync(probes[i].Owner) ?? throw new Exception("Missing document");
        names.Add(document.AdditionalEquipment.Single(a=>a.AssignmentId==$"a{i:D2}").TypeName);
    }
    // Log actual document writes, including refreshes whose projected value is unchanged.
    await Sql("""
        create table touched(root text);
        create function log_touch() returns trigger language plpgsql as $$
        begin insert into touched values(new.root); return new; end $$;
        create trigger touch after insert or update on documents for each row execute function log_touch();
        """);
    var owners = new List<string>();
    async Task Event<T>(T? before,T? after,bool newHistory=false) where T:class
    {
        await Sql("truncate touched");
        if (!newHistory || stage==22) await search.ApplyAsync(before,after);
        await using var cmd = new NpgsqlCommand("select distinct root from touched order by root",connection);
        await using var reader = await cmd.ExecuteReaderAsync();
        var roots = new List<string>();
        while(await reader.ReadAsync()) roots.Add(reader.GetString(0));
        owners.Add(string.Concat(roots));
    }
    await Event(new EquipmentName("pair","e","W",10,"Old",20),new EquipmentName("pair","e","W",10,"Pair",20));
    await Event(new UnitName("unit","e",15,"Old",25),new UnitName("unit","e",15,"Unit",25),true);
    await Event(new UnitName("unit","e",15,"Unit",31),new UnitName("unit","e",15,"Unit",25),true);
    await Event(new UnitName("deleted","e",22,"Deleted",24),null,true);
    await Event(new MarketName("west","W",5,"Old",30),new MarketName("west","W",5,"West",30),true);
    await Event<MarketName>(null,new MarketName("west","W",5,"West",30),true);
    await Event(new MarketName("again","E",12,"Again",15),new MarketName("again","W",45,"Again"),true);
    await Event(new EquipmentType("type","Old"),new EquipmentType("type","Live"));
    await Event(new UnitName("ghost","g",8,"Old",12),new UnitName("ghost","g",8,"Ghost",12),true);
    await Event(new EquipmentName("blank","e","W",40,"Old"),new EquipmentName("blank","e","W",40,""));
    Console.WriteLine(JsonSerializer.Serialize(new {names,owners}));
}
finally
{
    await Sql("set search_path to public");
    await Sql($"drop schema {schema} cascade");
}
