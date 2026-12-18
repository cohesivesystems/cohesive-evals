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
const string connectionString = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var connection = new NpgsqlConnection(connectionString);
await connection.OpenAsync();
var schema = "check_" + Guid.NewGuid().ToString("N");
async Task Sql(string sql)
{
    await using var command = new NpgsqlCommand(sql, connection);
    await command.ExecuteNonQueryAsync();
}
await Sql($"create schema {schema}; set search_path to {schema}");
try
{
    await Sql(Schema.Sources);
    await SchemaChanges.Apply(Sql);
    await using var operators = NpgsqlDataSource.Create(connectionString + ";Search Path=" + schema);
    await Sql("""
        insert into loads(id,reference) select chr(i),chr(i) from generate_series(65,81) i;
        insert into equipment values ('e','t');
        insert into equipment_types values ('t','Live');
        insert into equipment_names values ('pair','e','W',10,'Pair',20),('empty','e','W',40,'',null);
        insert into equipment_assignments(id,load_id,equipment_id,market,assigned_at) values
        ('01','A','e','W',9),('02','B','e','W',15),('03','C','e','W',20),
        ('04','D','e','W',25),('05','E','e','W',30),('06','F','e','W',35),
        ('07','G','e','W',38),('08','H','e','W',45),('09','I','g','W',10),
        ('10','J','g','W',12),('11','K','e','E',27),('12','L','e',null,23),
        ('13','M','e','W',null),('14','N','g','E',23),('15','O','g','W',31),
        ('16','P','e','W',24),('17','P','e','E',26),('18','Q','g',null,11);
        """);
    if (proposed)
        await Sql("""
            insert into unit_names values ('early','e',5,'Early',null),('unit','e',15,'Unit',25),
            ('late','e',35,'Late',38),('ghost','g',8,'Ghost',12);
            insert into market_names values ('west','W',5,'West',30),('again','W',45,'Again',null),
            ('east','E',10,'East',null);
            """);
    var search = new Search(connection, null!, "verification", 2, operators);
    await search.InitializeAsync();
    await search.BackfillAsync();
    var names = new List<string?>();
    foreach (var owner in "ABCDEFGHIJKLMNOPPQ")
    {
        var document = await search.GetAsync(owner.ToString()) ?? throw new Exception("Missing load");
        var index = owner == 'P' && names.Count == 16 ? 1 : 0;
        names.Add(document.AdditionalEquipment[index].TypeName);
    }
    // Observe actual document writes, including replacements whose output is identical.
    await Sql("""
        create table observed(root text not null);
        create function observe_write() returns trigger language plpgsql as $$
        begin insert into observed values(new.root); return new; end $$;
        create trigger observe after insert on documents for each row execute function observe_write();
        """);
    var owners = new List<string>();
    async Task Event<T>(T? before, T? after, bool newHistory = false) where T : class
    {
        await Sql("truncate observed");
        if (proposed || !newHistory)
            await search.ApplyAsync(before, after);
        await using var command = new NpgsqlCommand("select distinct root from observed order by root", connection);
        await using var rows = await command.ExecuteReaderAsync();
        var roots = new List<string>();
        while (await rows.ReadAsync()) roots.Add(rows.GetString(0));
        owners.Add(string.Concat(roots));
    }
    await Event(new EquipmentName("pair","e","W",10,"Old",20),new EquipmentName("pair","e","W",10,"Pair",20));
    await Event(new UnitName("unit","e",15,"Old",25),new UnitName("unit","e",15,"Unit",25),true);
    await Event(new UnitName("unit","e",15,"Unit",31),new UnitName("unit","e",15,"Unit",25),true);
    await Event<UnitName>(new("deleted","e",22,"Deleted",24),null,true);
    await Event(new MarketName("west","W",5,"Old",30),new MarketName("west","W",5,"West",30),true);
    await Event<MarketName>(null,new("west","W",5,"West",30),true);
    await Event(new MarketName("again","E",12,"Again",15),new MarketName("again","W",45,"Again"),true);
    await Event(new EquipmentType("t","Old"),new EquipmentType("t","Live"));
    await Event(new UnitName("ghost","g",8,"Old",12),new UnitName("ghost","g",8,"Ghost",12),true);
    await Event(new EquipmentName("empty","e","W",40,"Old"),new EquipmentName("empty","e","W",40,""));
    Console.WriteLine(JsonSerializer.Serialize(new { names, owners }));
}
finally
{
    await Sql($"set search_path to public; drop schema {schema} cascade");
}
