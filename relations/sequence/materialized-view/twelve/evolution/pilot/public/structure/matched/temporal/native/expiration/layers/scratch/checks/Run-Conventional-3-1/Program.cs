using Npgsql;
using System.Text.Json;

const string connection = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var sql = new NpgsqlConnection(connection);
await sql.OpenAsync();
var schema = "verify_" + Guid.NewGuid().ToString("N");
async Task Run(string statement, params object[] values)
{
    await using var cmd = new NpgsqlCommand(statement, sql);
    foreach (var value in values) cmd.Parameters.AddWithValue(value);
    await cmd.ExecuteNonQueryAsync();
}
await Run($"create schema {schema}");
try
{
    await Run($"set search_path to {schema}");
    await Run(Schema.Sources);
    await SchemaChanges.Apply(s => Run(s));
    await Run("""
        insert into equipment_types values ('t','Live');
        insert into equipment values ('e','t');
        insert into equipment_names values ('pair','e','W',10,'Pair',20), ('empty','e','W',40,'',null);
        """);
#if FUTURE
    await Run("""
        insert into unit_names values ('early','e',5,'Early',null),('unit','e',15,'Unit',25),('late','e',35,'Late',38),('ghost','g',8,'Ghost',12);
        insert into market_names values ('west','W',5,'West',30),('again','W',45,'Again',null),('east','E',10,'East',null);
        """);
#endif
    (string Owner,string Equipment,string? Market,long? Time)[] probes = [
        ("A","e","W",9),("B","e","W",15),("C","e","W",20),("D","e","W",25),
        ("E","e","W",30),("F","e","W",35),("G","e","W",38),("H","e","W",45),
        ("I","g","W",10),("J","g","W",12),("K","e","E",27),("L","e",null,23),
        ("M","e","W",null),("N","g","E",23),("O","g","W",31),("P","e","W",24),
        ("P","e","E",26),("Q","g",null,11)];
    foreach (var owner in probes.Select(p => p.Owner).Distinct())
        await Run("insert into loads(id,reference) values ($1,$1)",owner);
    for (int i=0;i<probes.Length;i++)
    {
        var p = probes[i];
        await Run("insert into equipment_assignments(id,load_id,equipment_id,market,assigned_at) values ($1,$2,$3,$4,$5)",
            i.ToString("D2"),p.Owner,p.Equipment,(object?)p.Market ?? DBNull.Value,(object?)p.Time ?? DBNull.Value);
    }
    await using var operators = NpgsqlDataSource.Create(connection + ";Search Path=" + schema);
    var search = new Search(sql,null!,"test",3,operators);
    await search.InitializeAsync();
    await search.BackfillAsync();
    var names = new List<string?>();
    for (int i=0;i<probes.Length;i++)
        names.Add((await search.GetAsync(probes[i].Owner))!.AdditionalEquipment.Single(a => a.AssignmentId == i.ToString("D2")).TypeName);
    // Record all actual output writes, even if the rebuilt document is identical.
    await Run("""
        create table writes(root text);
        create function observe_write() returns trigger language plpgsql as $$
        begin insert into writes values (new.root); return new; end $$;
        create trigger observe_write after insert on documents for each row execute function observe_write();
        """);
    var owners = new List<string>();
    async Task Event<T>(T? before,T? after) where T:class
    {
        await Run("truncate writes");
        await search.ApplyAsync(before,after);
        await using var cmd = new NpgsqlCommand("select distinct root from writes order by root",sql);
        await using var reader = await cmd.ExecuteReaderAsync();
        var roots = new List<string>();
        while(await reader.ReadAsync()) roots.Add(reader.GetString(0));
        owners.Add(string.Concat(roots));
    }
    await Event(new EquipmentName("pair","e","W",10,"Old",20),new EquipmentName("pair","e","W",10,"Pair",20));
#if FUTURE
    await Event(new UnitName("unit","e",15,"Old",25),new UnitName("unit","e",15,"Unit",25));
    await Event(new UnitName("unit","e",15,"Unit",31),new UnitName("unit","e",15,"Unit",25));
    await Event<UnitName>(new("deleted","e",22,"Deleted",24),null);
    await Event(new MarketName("west","W",5,"Old",30),new MarketName("west","W",5,"West",30));
    await Event<MarketName>(null,new("west","W",5,"West",30));
    await Event(new MarketName("again","E",12,"Again",15),new MarketName("again","W",45,"Again"));
#else
    owners.AddRange(Enumerable.Repeat("",6));
#endif
    await Event(new EquipmentType("t","Old"),new EquipmentType("t","Live"));
#if FUTURE
    await Event(new UnitName("ghost","g",8,"Old",12),new UnitName("ghost","g",8,"Ghost",12));
#else
    owners.Add("");
#endif
    await Event(new EquipmentName("empty","e","W",40,"Old"),new EquipmentName("empty","e","W",40,""));
    Console.WriteLine(JsonSerializer.Serialize(new {names,owners}));
}
finally
{
    await Run("set search_path to public");
    await Run($"drop schema {schema} cascade");
}
