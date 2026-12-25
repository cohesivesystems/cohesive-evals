using Npgsql;
using MongoDB.Driver;
using System.Text.Json;

var stage = int.Parse(args[0]);
const string cs = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var sql = new NpgsqlConnection(cs);
await sql.OpenAsync();
await using var operators = NpgsqlDataSource.Create(cs);
async Task Execute(string statement)
{
    await using var cmd = new NpgsqlCommand(statement, sql);
    await cmd.ExecuteNonQueryAsync();
}
var schema = "verify_" + Guid.NewGuid().ToString("N");
await Execute($"create schema {schema}; set search_path to {schema}");
try
{
    await Execute(Schema.Sources);
    await SchemaChanges.Apply(Execute);
    await Execute("""
        insert into loads(id,reference) select c,c from regexp_split_to_table('ABCDEFGHIJKLMNOPQ','') c;
        insert into equipment_types values ('t','Live');
        insert into equipment values ('e','t');
        insert into equipment_assignments(id,load_id,equipment_id,market,assigned_at) values
        ('01','A','e','W',9),('02','B','e','W',15),('03','C','e','W',20),
        ('04','D','e','W',25),('05','E','e','W',30),('06','F','e','W',35),
        ('07','G','e','W',38),('08','H','e','W',45),('09','I','g','W',10),
        ('10','J','g','W',12),('11','K','e','E',27),('12','L','e',null,23),
        ('13','M','e','W',null),('14','N','g','E',23),('15','O','g','W',31),
        ('16','P','e','W',24),('17','P','e','E',26),('18','Q','g',null,11);
        insert into equipment_names values ('p','e','W',10,'Pair',20),('z','e','W',40,'',null);
        """);
    if (stage == 22)
        await Execute("""
            insert into unit_names values ('early','e',5,'Early',null),('unit','e',15,'Unit',25),
            ('late','e',35,'Late',38),('ghost','g',8,'Ghost',12);
            insert into market_names values ('west','W',5,'West',30),('again','W',45,'Again',null),
            ('east','E',10,'East',null);
            """);
    var app = new Search(sql, null!, "verification", 2, operators);
    await app.InitializeAsync();
    await app.BackfillAsync();
    var names = new List<string?>();
    foreach (var owner in "ABCDEFGHIJKLMNOPQ")
    {
        var doc = await app.GetAsync(owner.ToString()) ?? throw new Exception("Missing load");
        names.AddRange(doc.AdditionalEquipment.Select(x => x.TypeName));
    }
    // Record actual document writes, including refreshes whose body is unchanged.
    await Execute("""
        create table touched(root text);
        create function record_touch() returns trigger language plpgsql as $$
        begin insert into touched values(new.root); return new; end $$;
        create trigger watch after insert on documents for each row execute function record_touch();
        """);
    var owners = new List<string>();
    async Task Event<T>(T? before, T? after) where T:class
    {
        await Execute("truncate touched");
        if (stage == 22 || (after ?? before) is not (UnitName or MarketName))
            await app.ApplyAsync(before, after);
        await using var cmd = new NpgsqlCommand("select coalesce(string_agg(distinct root,'' order by root),'') from touched",sql);
        owners.Add((string)(await cmd.ExecuteScalarAsync())!);
    }
    var pair = new EquipmentName("p","e","W",10,"Pair",20);
    var unit = new UnitName("unit","e",15,"Unit",25);
    var west = new MarketName("west","W",5,"West",30);
    var again = new MarketName("again","W",45,"Again");
    var ghost = new UnitName("ghost","g",8,"Ghost",12);
    var empty = new EquipmentName("z","e","W",40,"");
    await Event(pair with {Name="Old"},pair);
    await Event(unit with {Name="Old"},unit);
    await Event(unit with {ExpiresAt=31},unit);
    await Event(new UnitName("deleted","e",22,"Removed",24),null);
    await Event(west with {Name="Old"},west);
    await Event(null,west);
    await Event(new MarketName("again","E",12,"Again",15),again);
    await Event(new EquipmentType("t","Old"),new EquipmentType("t","Live"));
    await Event(ghost with {Name="Old"},ghost);
    await Event(empty with {Name="Old"},empty);
    if (stage == 21) Console.WriteLine(JsonSerializer.Serialize(new {names,owners}));
    else
    {
        using var prior = JsonDocument.Parse(File.ReadAllText(args[1]));
        Console.WriteLine(JsonSerializer.Serialize(new {names = prior.RootElement.GetProperty("names"), future = names, owners = prior.RootElement.GetProperty("owners"), refresh = owners}));
    }
}
finally
{
    await Execute($"drop schema {schema} cascade");
}
