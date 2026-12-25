using Npgsql;
using System.Text.Json;

const string cs = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var sql = new NpgsqlConnection(cs);
await sql.OpenAsync();
await using var operators = NpgsqlDataSource.Create(cs);
var schema = "verify_" + Guid.NewGuid().ToString("N");
async Task Execute(string query)
{
    await using var command = new NpgsqlCommand(query, sql);
    await command.ExecuteNonQueryAsync();
}
await Execute($"create schema {schema}; set search_path to {schema},public");
try
{
    await Execute(Schema.Sources);
    await SchemaChanges.Apply(Execute);
    await Execute("""
        insert into loads(id,reference) select chr(i),chr(i) from generate_series(65,81) i;
        insert into equipment values ('e','t');
        insert into equipment_types values ('t','Live');
        insert into equipment_assignments(id,load_id,equipment_id,market,assigned_at) values
        ('01','A','e','W',9),('02','B','e','W',15),('03','C','e','W',20),
        ('04','D','e','W',25),('05','E','e','W',30),('06','F','e','W',35),
        ('07','G','e','W',38),('08','H','e','W',45),('09','I','g','W',10),
        ('10','J','g','W',12),('11','K','e','E',27),('12','L','e',null,23),
        ('13','M','e','W',null),('14','N','g','E',23),('15','O','g','W',31),
        ('16','P','e','W',24),('17','P','e','E',26),('18','Q','g',null,11);
        insert into equipment_names values ('p','e','W',10,'Pair',20),('z','e','W',40,'',null);
        """);
#if STAGE22
    await Execute("""
        insert into unit_names values ('u1','e',5,'Early',null),('u2','e',15,'Unit',25),
        ('u3','e',35,'Late',38),('u4','g',8,'Ghost',12);
        insert into market_names values ('m1','W',5,'West',30),('m2','W',45,'Again',null),
        ('m3','E',10,'East',null);
        """);
#endif
    var search = new Search(sql, null!, "check", 2, operators);
    await search.InitializeAsync();
    await search.BackfillAsync();
    var names = new List<string?>();
    for (char owner = 'A'; owner <= 'Q'; owner++)
    {
        var doc = await search.GetAsync(owner.ToString()) ?? throw new Exception("Missing document");
        names.AddRange(doc.AdditionalEquipment.Select(a => a.TypeName));
    }
    await Execute("""
        create table touched(root text);
        create function capture() returns trigger language plpgsql as $$
        begin insert into touched values(new.root); return new; end $$;
        create trigger capture after insert on documents for each row execute function capture();
        """);
    var owners = new List<string>();
    async Task Event<T>(T? before, T? after) where T : class
    {
        await Execute("truncate touched");
        await search.ApplyAsync(before, after);
        await using var command = new NpgsqlCommand("select distinct root from touched order by root",sql);
        await using var reader = await command.ExecuteReaderAsync();
        var result = "";
        while (await reader.ReadAsync()) result += reader.GetString(0);
        owners.Add(result);
    }
    await Event(new EquipmentName("p","e","W",10,"old",20),new EquipmentName("p","e","W",10,"Pair",20));
#if STAGE22
    var unit = new UnitName("u2","e",15,"Unit",25);
    await Event(unit with {Name="old"},unit);
    await Event(unit with {ExpiresAt=31},unit);
    await Event<UnitName>(new("deleted","e",22,"deleted",24),null);
    var market = new MarketName("m1","W",5,"West",30);
    await Event(market with {Name="old"},market);
    await Event<MarketName>(null,market);
    await Event(new MarketName("m2","E",12,"Again",15),new MarketName("m2","W",45,"Again"));
#else
    for (int i=0;i<6;i++) owners.Add("");
#endif
    await Event(new EquipmentType("t","old"),new EquipmentType("t","Live"));
#if STAGE22
    await Event(new UnitName("u4","g",8,"old",12),new UnitName("u4","g",8,"Ghost",12));
#else
    owners.Add("");
#endif
    await Event(new EquipmentName("z","e","W",40,"old"),new EquipmentName("z","e","W",40,""));
    Console.WriteLine(JsonSerializer.Serialize(new {names,owners}));
}
finally
{
    await Execute($"drop schema {schema} cascade");
}
