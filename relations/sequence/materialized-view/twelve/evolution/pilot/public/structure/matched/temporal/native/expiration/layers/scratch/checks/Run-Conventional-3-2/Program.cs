using Npgsql;
using System.Text.Json;

if (args[0] == "combine")
{
    using var a = JsonDocument.Parse(File.ReadAllText(args[1]));
    using var b = JsonDocument.Parse(File.ReadAllText(args[2]));
    Console.WriteLine(JsonSerializer.Serialize(new { names = a.RootElement.GetProperty("names"), future = b.RootElement.GetProperty("names"), owners = a.RootElement.GetProperty("owners"), refresh = b.RootElement.GetProperty("owners") }));
    return;
}
var stage = int.Parse(args[0]);
var schema = "verify_" + Guid.NewGuid().ToString("N");
var baseString = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var admin = new NpgsqlConnection(baseString);
await admin.OpenAsync();
await using (var command = new NpgsqlCommand($"create schema {schema}", admin))
    await command.ExecuteNonQueryAsync();
try
{
    var cs = baseString + ";Search Path=" + schema;
    await using var sql = new NpgsqlConnection(cs);
    await sql.OpenAsync();
    await using var operators = NpgsqlDataSource.Create(cs);
    async Task Exec(string statement)
    {
        await using var cmd = new NpgsqlCommand(statement, sql);
        await cmd.ExecuteNonQueryAsync();
    }
    await Exec(Schema.Sources);
    await SchemaChanges.Apply(Exec);
    await Exec("""
        insert into equipment_types values ('t','Live');
        insert into equipment values ('e','t');
        insert into equipment_names values ('p','e','W',10,'Pair',20),('z','e','W',40,'',null);
        """);
    if (stage == 22)
        await Exec("""
            insert into unit_names values ('early','e',5,'Early',null),('unit','e',15,'Unit',25),
                ('late','e',35,'Late',38),('ghost','g',8,'Ghost',12);
            insert into market_names values ('west','W',5,'West',30),('again','W',45,'Again',null),
                ('east','E',10,'East',null);
            """);
    var probes = new (string Owner,string Unit,string? Market,long? Time)[] {
        ("A","e","W",9),("B","e","W",15),("C","e","W",20),("D","e","W",25),
        ("E","e","W",30),("F","e","W",35),("G","e","W",38),("H","e","W",45),
        ("I","g","W",10),("J","g","W",12),("K","e","E",27),("L","e",null,23),
        ("M","e","W",null),("N","g","E",23),("O","g","W",31),("P","e","W",24),
        ("P","e","E",26),("Q","g",null,11)
    };
    foreach(var owner in probes.Select(p=>p.Owner).Distinct())
        await Exec($"insert into loads(id,reference) values ('{owner}','{owner}')");
    for(int i=0;i<probes.Length;i++)
    {
        var p=probes[i];
        await using var cmd=new NpgsqlCommand("insert into equipment_assignments(id,load_id,equipment_id,market,assigned_at) values ($1,$2,$3,$4,$5)",sql);
        cmd.Parameters.AddWithValue("a"+i);
        cmd.Parameters.AddWithValue(p.Owner);
        cmd.Parameters.AddWithValue(p.Unit);
        cmd.Parameters.Add(new NpgsqlParameter { NpgsqlDbType=NpgsqlTypes.NpgsqlDbType.Text, Value=(object?)p.Market??DBNull.Value });
        cmd.Parameters.Add(new NpgsqlParameter { NpgsqlDbType=NpgsqlTypes.NpgsqlDbType.Bigint, Value=(object?)p.Time??DBNull.Value });
        await cmd.ExecuteNonQueryAsync();
    }
    var search=new Search(sql,null!,"check",2,operators);
    await search.InitializeAsync();
    await search.BackfillAsync();
    var names=new List<string?>();
    for(int i=0;i<probes.Length;i++)
        names.Add((await search.GetAsync(probes[i].Owner))!.AdditionalEquipment.Single(a=>a.AssignmentId=="a"+i).TypeName);
    // Observe actual writes, including replacements whose JSON is unchanged.
    await Exec("""
        create table touched(root text);
        create function track() returns trigger language plpgsql as $$
        begin insert into touched values (new.root); return new; end $$;
        create trigger observe after insert on documents for each row execute function track();
        """);
    var owners=new List<string>();
    async Task Event<T>(T? before,T? after) where T:class
    {
        await Exec("delete from touched");
        await search.ApplyAsync(before,after);
        await using var cmd=new NpgsqlCommand("select coalesce(string_agg(distinct root,'' order by root),'') from touched",sql);
        owners.Add((string)(await cmd.ExecuteScalarAsync())!);
    }
    async Task NewEvent<T>(T? before,T? after) where T:class
    {
        if(stage==22) await Event(before,after);
        else owners.Add("");
    }
    await Event(new EquipmentName("p","e","W",10,"Old",20),new EquipmentName("p","e","W",10,"Pair",20));
    await NewEvent(new UnitName("unit","e",15,"Old",25),new UnitName("unit","e",15,"Unit",25));
    await NewEvent(new UnitName("unit","e",15,"Unit",31),new UnitName("unit","e",15,"Unit",25));
    await NewEvent(new UnitName("deleted","e",22,"Deleted",24),(UnitName?)null);
    await NewEvent(new MarketName("west","W",5,"Old",30),new MarketName("west","W",5,"West",30));
    await NewEvent((MarketName?)null,new MarketName("west","W",5,"West",30));
    await NewEvent(new MarketName("again","E",12,"Again",15),new MarketName("again","W",45,"Again"));
    await Event(new EquipmentType("t","Old"),new EquipmentType("t","Live"));
    await NewEvent(new UnitName("ghost","g",8,"Old",12),new UnitName("ghost","g",8,"Ghost",12));
    await Event(new EquipmentName("z","e","W",40,"Old"),new EquipmentName("z","e","W",40,""));
    Console.WriteLine(JsonSerializer.Serialize(new {names,owners}));
}
finally
{
    await using var command=new NpgsqlCommand($"drop schema {schema} cascade",admin);
    await command.ExecuteNonQueryAsync();
}
