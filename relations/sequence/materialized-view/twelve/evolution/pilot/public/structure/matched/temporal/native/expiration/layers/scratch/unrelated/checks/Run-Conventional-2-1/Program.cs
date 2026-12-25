using Npgsql;
using MongoDB.Driver;
using System.Text.Json;

if (args.Length == 2)
{
    using var current = JsonDocument.Parse(File.ReadAllText(args[0]));
    using var proposed = JsonDocument.Parse(File.ReadAllText(args[1]));
    Console.WriteLine(JsonSerializer.Serialize(new { names = current.RootElement.GetProperty("names"), future = proposed.RootElement.GetProperty("names"), owners = current.RootElement.GetProperty("owners"), refresh = proposed.RootElement.GetProperty("owners") }));
    return;
}
const string cs = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var sql = new NpgsqlConnection(cs);
await sql.OpenAsync();
var schema = "verify_" + Guid.NewGuid().ToString("N");
await Exec($"create schema {schema}");
try
{
    await Exec($"set search_path to {schema}");
    await using var operators = NpgsqlDataSource.Create(cs + ";Search Path=" + schema);
    await Exec(Schema.Sources);
    await SchemaChanges.Apply(s => Exec(s));
    await Exec("""
        insert into equipment values ('e','t');
        insert into equipment_types values ('t','Live');
        insert into equipment_names values ('pair','e','W',10,'Pair',20),('blank','e','W',40,'',null);
        """);
#if STAGE22
    await Exec("""
        insert into unit_names values ('early','e',5,'Early',null),('unit','e',15,'Unit',25),
            ('late','e',35,'Late',38),('ghost','g',8,'Ghost',12);
        insert into market_names values ('west','W',5,'West',30),('again','W',45,'Again',null),
            ('east','E',10,'East',null);
        """);
#endif
    (string Owner,string Equipment,string? Market,long? Time)[] probes = [
        ("A","e","W",9),("B","e","W",15),("C","e","W",20),("D","e","W",25),
        ("E","e","W",30),("F","e","W",35),("G","e","W",38),("H","e","W",45),
        ("I","g","W",10),("J","g","W",12),("K","e","E",27),("L","e",null,23),
        ("M","e","W",null),("N","g","E",23),("O","g","W",31),("P","e","W",24),
        ("P","e","E",26),("Q","g",null,11)
    ];
    foreach (var owner in probes.Select(p => p.Owner).Distinct())
        await Exec("insert into loads(id,reference) values($1,$1)",owner);
    for (int i=0;i<probes.Length;i++)
    {
        var p=probes[i];
        await Exec("insert into equipment_assignments values($1,$2,$3,$4::text,$5::bigint)",
            i.ToString("D2"),p.Owner,p.Equipment,(object?)p.Market ?? DBNull.Value,(object?)p.Time ?? DBNull.Value);
    }
    var search = new Search(sql, null!, "check", 2, operators);
    await search.InitializeAsync();
    await search.BackfillAsync();
    List<string?> names = [];
    for(int i=0;i<probes.Length;i++)
        names.Add((await search.GetAsync(probes[i].Owner))!.AdditionalEquipment.Single(a=>a.AssignmentId==i.ToString("D2")).TypeName);
    // Record every document written, even when its JSON is unchanged.
    await Exec("""
        create table writes(root text);
        create function capture_write() returns trigger language plpgsql as $$
        begin insert into writes values(new.root); return new; end $$;
        create trigger capture after insert on documents for each row execute function capture_write();
        """);
    List<string> owners = [];
    async Task Event<T>(T? before,T? after) where T:class
    {
        await Exec("truncate writes");
        await search.ApplyAsync(before,after);
        await using var cmd = new NpgsqlCommand("select coalesce(string_agg(distinct root,'' order by root),'') from writes",sql);
        owners.Add((string)(await cmd.ExecuteScalarAsync())!);
    }
    await Event(new EquipmentName("pair","e","W",10,"Old pair",20),new EquipmentName("pair","e","W",10,"Pair",20));
#if STAGE22
    var unit = new UnitName("unit","e",15,"Unit",25);
    var west = new MarketName("west","W",5,"West",30);
    await Event(unit with {Name="Old unit"},unit);
    await Event(unit with {ExpiresAt=31},unit);
    await Event(new UnitName("deleted","e",22,"Deleted",24),null);
    await Event(west with {Name="Old west"},west);
    await Event(null,west);
    await Event(new MarketName("again","E",12,"Old again",15),new MarketName("again","W",45,"Again"));
#else
    for(int i=0;i<6;i++) owners.Add("");
#endif
    await Event(new EquipmentType("t","Old live"),new EquipmentType("t","Live"));
#if STAGE22
    await Event(new UnitName("ghost","g",8,"Old ghost",12),new UnitName("ghost","g",8,"Ghost",12));
#else
    owners.Add("");
#endif
    await Event(new EquipmentName("blank","e","W",40,"Old blank"),new EquipmentName("blank","e","W",40,""));
    Console.WriteLine(JsonSerializer.Serialize(new {names,owners}));
}
finally
{
    await Exec("set search_path to public");
    await Exec($"drop schema {schema} cascade");
}
async Task Exec(string statement,params object[] values)
{
    await using var cmd = new NpgsqlCommand(statement,sql);
    foreach(var value in values)
        cmd.Parameters.AddWithValue(value is DBNull ? NpgsqlTypes.NpgsqlDbType.Unknown : value is long ? NpgsqlTypes.NpgsqlDbType.Bigint : NpgsqlTypes.NpgsqlDbType.Text,value);
    await cmd.ExecuteNonQueryAsync();
}
