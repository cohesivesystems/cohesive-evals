using System.Text.Json;
using Npgsql;
using MongoDB.Driver;

if (args[0] == "combine") {
    using var a = JsonDocument.Parse(File.ReadAllText(args[1]));
    using var b = JsonDocument.Parse(File.ReadAllText(args[2]));
    Console.WriteLine(JsonSerializer.Serialize(new { names=a.RootElement.GetProperty("names"), future=b.RootElement.GetProperty("names"), owners=a.RootElement.GetProperty("owners"), refresh=b.RootElement.GetProperty("owners") }));
    return;
}
var stage = int.Parse(args[0]);
const string connection = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var operators = NpgsqlDataSource.Create(connection);
await using var sql = await operators.OpenConnectionAsync();
var schema = "verify_" + Guid.NewGuid().ToString("N");
async Task Execute(string statement)
{
    await using var cmd = new NpgsqlCommand(statement, sql);
    await cmd.ExecuteNonQueryAsync();
}
await Execute($"create schema {schema}; set search_path to {schema}");
try
{
    await Execute(Schema.Sources);
    await SchemaChanges.Apply(Execute);
    await Execute("""
        insert into equipment values ('e','t');
        insert into equipment_types values ('t','Live');
        insert into equipment_names values ('pair','e','W',10,'Pair',20),('empty','e','W',40,'',null);
        """);
    if (stage == 22)
        await Execute("""
            insert into unit_names values ('early','e',5,'Early',null),('unit','e',15,'Unit',25),
                ('late','e',35,'Late',38),('ghost','g',8,'Ghost',12);
            insert into market_names values ('west','W',5,'West',30),('again','W',45,'Again',null),
                ('east','E',10,'East',null);
            """);
    (string Owner,string Equipment,string? Market,long? Time)[] probes = [
        ("A","e","W",9),("B","e","W",15),("C","e","W",20),("D","e","W",25),
        ("E","e","W",30),("F","e","W",35),("G","e","W",38),("H","e","W",45),
        ("I","g","W",10),("J","g","W",12),("K","e","E",27),("L","e",null,23),
        ("M","e","W",null),("N","g","E",23),("O","g","W",31),("P","e","W",24),
        ("P","e","E",26),("Q","g",null,11)];
    foreach (var owner in probes.Select(p=>p.Owner).Distinct())
        await Execute($"insert into loads(id,reference) values ('{owner}','{owner}')");
    for (int i=0;i<probes.Length;i++)
    {
        var p=probes[i];
        await using var cmd = new NpgsqlCommand("insert into equipment_assignments(id,load_id,equipment_id,market,assigned_at) values ($1,$2,$3,$4,$5)",sql);
        cmd.Parameters.AddWithValue($"a{i:D2}");
        cmd.Parameters.AddWithValue(p.Owner);
        cmd.Parameters.AddWithValue(p.Equipment);
        cmd.Parameters.Add(new NpgsqlParameter { NpgsqlDbType=NpgsqlTypes.NpgsqlDbType.Text, Value=(object?)p.Market??DBNull.Value });
        cmd.Parameters.Add(new NpgsqlParameter { NpgsqlDbType=NpgsqlTypes.NpgsqlDbType.Bigint, Value=(object?)p.Time??DBNull.Value });
        await cmd.ExecuteNonQueryAsync();
    }
    ISearch search = new Search(sql, null!, "check", 3, operators);
    await search.InitializeAsync();
    await search.BackfillAsync();
    var names = new List<string?>();
    for (int i=0;i<probes.Length;i++)
        names.Add((await search.GetAsync(probes[i].Owner))!.AdditionalEquipment.Single(a=>a.AssignmentId==$"a{i:D2}").TypeName);
    await Execute("""
        create table touched(root text);
        create function track() returns trigger language plpgsql as $$
        begin insert into touched values (new.root); return new; end $$;
        create trigger track_insert after insert on documents for each row execute function track();
        """);
    var owners = new List<string>();
    async Task Event<T>(T? before,T? after) where T:class
    {
        await Execute("truncate touched");
        await search.ApplyAsync(before,after);
        await using var cmd = new NpgsqlCommand("select coalesce(string_agg(distinct root,'' order by root),'') from touched",sql);
        owners.Add((string)(await cmd.ExecuteScalarAsync())!);
    }
    async Task History<T>(T? before,T? after) where T:class
    {
        if(stage==22) await Event(before,after);
        else owners.Add("");
    }
    var pair=new EquipmentName("pair","e","W",10,"Pair",20);
    var unit=new UnitName("unit","e",15,"Unit",25);
    var west=new MarketName("west","W",5,"West",30);
    var ghost=new UnitName("ghost","g",8,"Ghost",12);
    var empty=new EquipmentName("empty","e","W",40,"");
    await Event(pair with {Name="Old"},pair);
    await History(unit with {Name="Old"},unit);
    await History(unit with {ExpiresAt=31},unit);
    await History(new UnitName("deleted","e",22,"Deleted",24),null);
    await History(west with {Name="Old"},west);
    await History(null,west);
    await History(new MarketName("again","E",12,"Old",15),new MarketName("again","W",45,"Again"));
    await Event(new EquipmentType("t","Old"),new EquipmentType("t","Live"));
    await History(ghost with {Name="Old"},ghost);
    await Event(empty with {Name="Old"},empty);
    Console.WriteLine(JsonSerializer.Serialize(new {names,owners}));
}
finally
{
    await Execute($"drop schema {schema} cascade");
}
