using System.Text.Json;
using Npgsql;

var stage = int.Parse(args[0]);
const string cs = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var source = NpgsqlDataSource.Create(cs);
await using var db = await source.OpenConnectionAsync();
async Task Sql(string sql)
{
    await using var cmd = new NpgsqlCommand(sql, db);
    await cmd.ExecuteNonQueryAsync();
}
var schema = "verify_" + Guid.NewGuid().ToString("N");
await Sql($"create schema {schema}; set search_path to {schema}");
await using var operators = NpgsqlDataSource.Create(cs + ";Search Path=" + schema);
try
{
    await Sql(Schema.Sources);
    await SchemaChanges.Apply(Sql);
    var probes = new (string Owner, string Equipment, string? Market, long? Time)[] {
        ("A","e","W",9), ("B","e","W",15), ("C","e","W",20),
        ("D","e","W",25), ("E","e","W",30), ("F","e","W",35),
        ("G","e","W",38), ("H","e","W",45), ("I","g","W",10),
        ("J","g","W",12), ("K","e","E",27), ("L","e",null,23),
        ("M","e","W",null), ("N","g","E",23), ("O","g","W",31),
        ("P","e","W",24), ("P","e","E",26), ("Q","g",null,11)
    };
    foreach (var owner in probes.Select(p => p.Owner).Distinct())
        await Sql($"insert into loads(id,reference) values ('{owner}','{owner}')");
    for (int i = 0; i < probes.Length; i++)
    {
        var p = probes[i];
        var market = p.Market is null ? "null" : $"'{p.Market}'";
        await Sql($"insert into equipment_assignments(id,load_id,equipment_id,market,assigned_at) values ('a{i}','{p.Owner}','{p.Equipment}',{market},{p.Time?.ToString() ?? "null"})");
    }
    await Sql("""
        insert into equipment_types values ('t','Live');
        insert into equipment values ('e','t');
        insert into equipment_names(id,equipment_id,market,effective_from,expires_at,name) values
        ('pair','e','W',10,20,'Pair'),('empty','e','W',40,null,'');
        """);
    if (stage == 22)
        await Sql("""
            insert into unit_names(id,equipment_id,effective_from,expires_at,name) values
            ('early','e',5,null,'Early'),('unit','e',15,25,'Unit'),
            ('late','e',35,38,'Late'),('ghost','g',8,12,'Ghost');
            insert into market_names(id,market,effective_from,expires_at,name) values
            ('west','W',5,30,'West'),('again','W',45,null,'Again'),('east','E',10,null,'East');
            """);
    var app = new Search(db, null!, "check", 2, operators);
    await app.InitializeAsync();
    await app.BackfillAsync();
    var names = new List<string?>();
    for (int i = 0; i < probes.Length; i++)
        names.Add((await app.GetAsync(probes[i].Owner))!.AdditionalEquipment.Single(a => a.AssignmentId == $"a{i}").TypeName);

    // Capture actual document writes, including refreshes that leave names unchanged.
    await Sql("""
        create table touched(root text);
        create function capture() returns trigger language plpgsql as $$
        begin insert into touched values (new.root); return new; end $$;
        create trigger capture after insert on documents for each row execute function capture();
        """);
    var owners = new List<string>();
    async Task Event<T>(T? before, T? after, bool newHistory = false) where T : class
    {
        await Sql("truncate touched");
        if (!newHistory || stage == 22) await app.ApplyAsync(before, after);
        await using var cmd = new NpgsqlCommand("select distinct root from touched order by root", db);
        await using var reader = await cmd.ExecuteReaderAsync();
        var roots = new List<string>();
        while (await reader.ReadAsync()) roots.Add(reader.GetString(0));
        owners.Add(string.Concat(roots));
    }
    await Event(new EquipmentName("pair","e","W",10,"Old",20), new EquipmentName("pair","e","W",10,"Pair",20));
    await Event(new UnitName("unit","e",15,"Old",25), new UnitName("unit","e",15,"Unit",25), true);
    await Event(new UnitName("unit","e",15,"Unit",31), new UnitName("unit","e",15,"Unit",25), true);
    await Event<UnitName>(new("deleted","e",22,"Deleted",24), null, true);
    await Event(new MarketName("west","W",5,"Old",30), new MarketName("west","W",5,"West",30), true);
    await Event<MarketName>(null, new("west","W",5,"West",30), true);
    await Event(new MarketName("again","E",12,"Again",15), new MarketName("again","W",45,"Again"), true);
    await Event(new EquipmentType("t","Old"), new EquipmentType("t","Live"));
    await Event(new UnitName("ghost","g",8,"Old",12), new UnitName("ghost","g",8,"Ghost",12), true);
    await Event(new EquipmentName("empty","e","W",40,"Old"), new EquipmentName("empty","e","W",40,""));
    Console.WriteLine(JsonSerializer.Serialize(new {names, owners}));
}
finally { await Sql($"drop schema {schema} cascade"); }
