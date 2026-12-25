using Npgsql;
using System.Text.Json;

if (args[0] == "merge")
{
    using var current = JsonDocument.Parse(File.ReadAllText(args[1]));
    using var future = JsonDocument.Parse(File.ReadAllText(args[2]));
    Console.WriteLine(JsonSerializer.Serialize(new { names=current.RootElement.GetProperty("names"), future=future.RootElement.GetProperty("names"), owners=current.RootElement.GetProperty("owners"), refresh=future.RootElement.GetProperty("owners") }));
    return;
}
var proposed = args[0] == "22";
const string cs = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var operators = NpgsqlDataSource.Create(cs);
await using var sql = await operators.OpenConnectionAsync();
var schema = "check_" + Guid.NewGuid().ToString("N");
async Task Execute(string query, params object[] values)
{
    await using var cmd = new NpgsqlCommand(query, sql);
    foreach (var value in values) cmd.Parameters.AddWithValue(value);
    await cmd.ExecuteNonQueryAsync();
}
await Execute($"create schema {schema}; set search_path to {schema},public");
try
{
    await Execute(Schema.Sources);
    await SchemaChanges.Apply(query => Execute(query));
    var probes = new (string Owner,string Equipment,string? Market,long? Time)[] {
        ("A","e","W",9),("B","e","W",15),("C","e","W",20),("D","e","W",25),
        ("E","e","W",30),("F","e","W",35),("G","e","W",38),("H","e","W",45),
        ("I","g","W",10),("J","g","W",12),("K","e","E",27),("L","e",null,23),
        ("M","e","W",null),("N","g","E",23),("O","g","W",31),("P","e","W",24),
        ("P","e","E",26),("Q","g",null,11)
    };
    foreach (var owner in probes.Select(p=>p.Owner).Distinct())
        await Execute("insert into loads(id,reference) values($1,$1)",owner);
    for (int i=0;i<probes.Length;i++)
    {
        var p=probes[i];
        await using var cmd=new NpgsqlCommand("insert into equipment_assignments(id,load_id,equipment_id,market,assigned_at) values($1,$2,$3,$4,$5)",sql);
        cmd.Parameters.AddWithValue(NpgsqlTypes.NpgsqlDbType.Text,i.ToString());
        cmd.Parameters.AddWithValue(p.Owner);
        cmd.Parameters.AddWithValue(p.Equipment);
        cmd.Parameters.AddWithValue(NpgsqlTypes.NpgsqlDbType.Text,(object?)p.Market??DBNull.Value);
        cmd.Parameters.AddWithValue(NpgsqlTypes.NpgsqlDbType.Bigint,(object?)p.Time??DBNull.Value);
        await cmd.ExecuteNonQueryAsync();
    }
    await Execute("""
        insert into equipment_types values ('t','Live');
        insert into equipment values ('e','t');
        insert into equipment_names values ('p','e','W',10,'Pair',20),('z','e','W',40,'',null);
        """);
    if(proposed) await Execute("""
        insert into unit_names values ('early','e',5,'Early',null),('unit','e',15,'Unit',25),
            ('late','e',35,'Late',38),('ghost','g',8,'Ghost',12);
        insert into market_names values ('west','W',5,'West',30),('again','W',45,'Again',null),('east','E',10,'East',null);
        """);
    var search=new Search(sql,null!,"verification",2,operators);
    await search.InitializeAsync();
    await search.BackfillAsync();
    var names=new List<string?>();
    for(int i=0;i<probes.Length;i++)
        names.Add((await search.GetAsync(probes[i].Owner))!.AdditionalEquipment.Single(a=>a.AssignmentId==i.ToString()).TypeName);
    // Observe actual document insertions even when values are identical.
    await Execute("""
        create table observed(root text);
        create function observe() returns trigger language plpgsql as $$
        begin insert into observed values(new.root); return new; end $$;
        create trigger observe_insert after insert on documents for each row execute function observe();
        """);
    var owners=new List<string>();
    async Task Event<T>(T? before,T? after,bool available=true) where T:class
    {
        await Execute("truncate observed");
        if(available) await search.ApplyAsync(before,after);
        await using var cmd=new NpgsqlCommand("select coalesce(string_agg(distinct root,'' order by root),'') from observed",sql);
        owners.Add((string)(await cmd.ExecuteScalarAsync())!);
    }
    var pair=new EquipmentName("p","e","W",10,"Pair",20);
    var unit=new UnitName("unit","e",15,"Unit",25);
    var west=new MarketName("west","W",5,"West",30);
    var again=new MarketName("again","W",45,"Again");
    var ghost=new UnitName("ghost","g",8,"Ghost",12);
    var empty=new EquipmentName("z","e","W",40,"");
    await Event(pair with {Name="Old"},pair);
    await Event(unit with {Name="Old"},unit,proposed);
    await Event(unit with {ExpiresAt=31},unit,proposed);
    await Event(new UnitName("deleted","e",22,"Deleted",24),null,proposed);
    await Event(west with {Name="Old"},west,proposed);
    await Event(null,west,proposed);
    await Event(new MarketName("again","E",12,"Old",15),again,proposed);
    await Event(new EquipmentType("t","Old"),new EquipmentType("t","Live"));
    await Event(ghost with {Name="Old"},ghost,proposed);
    await Event(empty with {Name="Old"},empty);
    Console.WriteLine(JsonSerializer.Serialize(new {names,owners}));
}
finally
{
    await Execute($"drop schema {schema} cascade");
}
