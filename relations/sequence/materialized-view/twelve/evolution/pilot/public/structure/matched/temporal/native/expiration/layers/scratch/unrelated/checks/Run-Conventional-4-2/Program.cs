using Npgsql;
using System.Text.Json;

if (args[0] == "combine")
{
    using var current = JsonDocument.Parse(File.ReadAllText(args[1]));
    using var future = JsonDocument.Parse(File.ReadAllText(args[2]));
    Console.WriteLine(JsonSerializer.Serialize(new { names = current.RootElement.GetProperty("names"), future = future.RootElement.GetProperty("names"), owners = current.RootElement.GetProperty("owners"), refresh = future.RootElement.GetProperty("owners") }));
    return;
}
var proposed = args[0] == "22";
const string cs = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var sql = new NpgsqlConnection(cs);
await sql.OpenAsync();
await using var operators = NpgsqlDataSource.Create(cs);
var schema = "verify_" + Guid.NewGuid().ToString("N");
async Task Run(string query)
{
    await using var cmd = new NpgsqlCommand(query, sql);
    await cmd.ExecuteNonQueryAsync();
}
await Run($"create schema {schema}; set search_path to {schema},public");
try
{
    await Run(Schema.Sources);
    await SchemaChanges.Apply(Run);
    await Run("""
        insert into equipment_types values ('t','Live');
        insert into equipment values ('e','t');
        insert into equipment_names values ('pair','e','W',10,'Pair',20),('empty','e','W',40,'',null);
        insert into loads(id,reference) select chr(i),chr(i) from generate_series(65,81) i;
        insert into equipment_assignments(id,load_id,equipment_id,market,assigned_at) values
        ('01','A','e','W',9),('02','B','e','W',15),('03','C','e','W',20),
        ('04','D','e','W',25),('05','E','e','W',30),('06','F','e','W',35),
        ('07','G','e','W',38),('08','H','e','W',45),('09','I','g','W',10),
        ('10','J','g','W',12),('11','K','e','E',27),('12','L','e',null,23),
        ('13','M','e','W',null),('14','N','g','E',23),('15','O','g','W',31),
        ('16','P','e','W',24),('17','P','e','E',26),('18','Q','g',null,11);
        """);
    if (proposed)
        await Run("""
            insert into unit_names values ('early','e',5,'Early',null),('unit','e',15,'Unit',25),
                ('late','e',35,'Late',38),('ghost','g',8,'Ghost',12);
            insert into market_names values ('west','W',5,'West',30),('again','W',45,'Again',null),
                ('east','E',10,'East',null);
            """);
    // No Mongo keys exist, so the application's Mongo reads are never reached.
    var search = new Search(sql, null!, "verification", 2, operators);
    await search.InitializeAsync();
    await search.BackfillAsync();
    var units = new List<AssignedUnit>();
    foreach (var root in "ABCDEFGHIJKLMNOPQ")
        units.AddRange((await search.GetAsync(root.ToString()))!.AdditionalEquipment);
    var names = units.OrderBy(u => u.AssignmentId, StringComparer.Ordinal).Select(u => u.TypeName).ToArray();

    // Audit document inserts, including refreshes whose projected value is unchanged.
    await Run("""
        create table refreshed(root text);
        create function record_refresh() returns trigger language plpgsql as $$
        begin insert into refreshed values (new.root); return new; end $$;
        create trigger record_refresh after insert on documents for each row execute function record_refresh();
        """);
    var owners = new List<string>();
    async Task Event<T>(T? before, T? after, bool supported = true) where T:class
    {
        await Run("truncate refreshed");
        if (supported) await search.ApplyAsync(before, after);
        await using var cmd = new NpgsqlCommand("select coalesce(string_agg(distinct root,'' order by root),'') from refreshed",sql);
        owners.Add((string)(await cmd.ExecuteScalarAsync())!);
    }
    await Event(new EquipmentName("pair","e","W",10,"Old",20),new EquipmentName("pair","e","W",10,"Pair",20));
    await Event(new UnitName("unit","e",15,"Old",25),new UnitName("unit","e",15,"Unit",25),proposed);
    await Event(new UnitName("unit","e",15,"Unit",31),new UnitName("unit","e",15,"Unit",25),proposed);
    await Event(new UnitName("deleted","e",22,"Deleted",24),null,proposed);
    await Event(new MarketName("west","W",5,"Old",30),new MarketName("west","W",5,"West",30),proposed);
    await Event(null,new MarketName("west","W",5,"West",30),proposed);
    await Event(new MarketName("again","E",12,"Again",15),new MarketName("again","W",45,"Again"),proposed);
    await Event(new EquipmentType("t","Old"),new EquipmentType("t","Live"));
    await Event(new UnitName("ghost","g",8,"Old",12),new UnitName("ghost","g",8,"Ghost",12),proposed);
    await Event(new EquipmentName("empty","e","W",40,"Old"),new EquipmentName("empty","e","W",40,""));
    Console.WriteLine(JsonSerializer.Serialize(new { names, owners }));
}
finally
{
    await Run($"drop schema {schema} cascade");
}
