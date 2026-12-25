using Npgsql;
using System.Text.Json;

var stage = args[0];
var conn = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var sql = new NpgsqlConnection(conn);
await sql.OpenAsync();
var schema = "verify_" + Guid.NewGuid().ToString("N");
async Task Execute(string query)
{
    await using var cmd = new NpgsqlCommand(query, sql);
    await cmd.ExecuteNonQueryAsync();
}
await Execute($"create schema {schema}; set search_path to {schema}");
await using var operators = NpgsqlDataSource.Create(conn + ";Search Path=" + schema);
try
{
    await Execute(Schema.Sources);
    await SchemaChanges.Apply(Execute);
    await Execute("""
        insert into equipment values ('e','t');
        insert into equipment_types values ('t','Live');
        insert into equipment_names(id,equipment_id,market,effective_from,expires_at,name) values
        ('p','e','W',10,20,'Pair'),('z','e','W',40,null,'');
        """);
    if (stage == "22")
        await Execute("""
            insert into unit_names(id,equipment_id,effective_from,expires_at,name) values
            ('early','e',5,null,'Early'),('u','e',15,25,'Unit'),('late','e',35,38,'Late'),('g','g',8,12,'Ghost');
            insert into market_names(id,market,effective_from,expires_at,name) values
            ('w','W',5,30,'West'),('a','W',45,null,'Again'),('east','E',10,null,'East');
            """);
    (string Owner,string Equipment,string? Market,long? At)[] probes = [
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
        cmd.Parameters.AddWithValue(i.ToString());
        cmd.Parameters.AddWithValue(p.Owner);
        cmd.Parameters.AddWithValue(p.Equipment);
        cmd.Parameters.AddWithValue(NpgsqlTypes.NpgsqlDbType.Text,(object?)p.Market ?? DBNull.Value);
        cmd.Parameters.AddWithValue(NpgsqlTypes.NpgsqlDbType.Bigint,(object?)p.At ?? DBNull.Value);
        await cmd.ExecuteNonQueryAsync();
    }
    var search = new Search(sql,null!,"verification",2,operators);
    await search.InitializeAsync();
    await search.BackfillAsync();
    var names = new List<string?>();
    for(int i=0;i<probes.Length;i++)
        names.Add((await search.GetAsync(probes[i].Owner))!.AdditionalEquipment.Single(x=>x.AssignmentId==i.ToString()).TypeName);
    // Instrument actual document writes, including identical replacements.
    await Execute("""
        create table observed(root text);
        create function observe() returns trigger language plpgsql as $$
        begin insert into observed values(new.root); return new; end $$;
        create trigger watch after insert on documents for each row execute function observe();
        """);
    var owners = new List<string>();
    async Task Event<T>(T? before,T? after,bool newHistory=false) where T:class
    {
        await Execute("truncate observed");
        if (!(newHistory && stage=="21"))
            await search.ApplyAsync(before,after);
        await using var cmd = new NpgsqlCommand("select coalesce(string_agg(distinct root,'' order by root),'') from observed",sql);
        owners.Add((string)(await cmd.ExecuteScalarAsync())!);
    }
    await Event(new EquipmentName("p","e","W",10,"Old",20),new EquipmentName("p","e","W",10,"Pair",20));
    await Event(new UnitName("u","e",15,"Old",25),new UnitName("u","e",15,"Unit",25),true);
    await Event(new UnitName("u","e",15,"Unit",31),new UnitName("u","e",15,"Unit",25),true);
    await Event(new UnitName("deleted","e",22,"Gone",24),null,true);
    await Event(new MarketName("w","W",5,"Old",30),new MarketName("w","W",5,"West",30),true);
    await Event<MarketName>(null,new MarketName("w","W",5,"West",30),true);
    await Event(new MarketName("a","E",12,"Again",15),new MarketName("a","W",45,"Again"),true);
    await Event(new EquipmentType("t","Old"),new EquipmentType("t","Live"));
    await Event(new UnitName("g","g",8,"Old",12),new UnitName("g","g",8,"Ghost",12),true);
    await Event(new EquipmentName("z","e","W",40,"Old"),new EquipmentName("z","e","W",40,""));
    Console.WriteLine(JsonSerializer.Serialize(names));
    Console.WriteLine(JsonSerializer.Serialize(owners));
}
finally { await Execute($"drop schema {schema} cascade"); }
