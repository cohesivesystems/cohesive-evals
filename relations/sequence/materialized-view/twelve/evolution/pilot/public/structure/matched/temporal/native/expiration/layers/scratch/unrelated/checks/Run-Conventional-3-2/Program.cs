using Npgsql;
using System.Text.Json;

var cs = "Host=127.0.0.1;Port=55432;Username=postgres;Database=postgres;Pooling=false;Enlist=false";
await using var db = new NpgsqlConnection(cs);
await db.OpenAsync();
await using var operators = NpgsqlDataSource.Create(cs);
async Task Sql(string sql) { await using var cmd = new NpgsqlCommand(sql, db); await cmd.ExecuteNonQueryAsync(); }
var schema = "verify_" + Guid.NewGuid().ToString("N");
await Sql($"create schema {schema}; set search_path to {schema}");
try {
await Sql(Schema.Sources);
await SchemaChanges.Apply(Sql);
await Sql("""
insert into equipment_types values ('t','Live');
insert into equipment values ('e','t');
insert into loads(id,reference) select x,x from unnest(string_to_array('A B C D E F G H I J K L M N O P Q',' ')) x;
insert into equipment_names values ('pair','e','W',10,'Pair',20),('empty','e','W',40,'',null);
insert into equipment_assignments(id,load_id,equipment_id,market,assigned_at) values
('01','A','e','W',9),('02','B','e','W',15),('03','C','e','W',20),
('04','D','e','W',25),('05','E','e','W',30),('06','F','e','W',35),
('07','G','e','W',38),('08','H','e','W',45),('09','I','g','W',10),
('10','J','g','W',12),('11','K','e','E',27),('12','L','e',null,23),
('13','M','e','W',null),('14','N','g','E',23),('15','O','g','W',31),
('16','P','e','W',24),('17','P','e','E',26),('18','Q','g',null,11);
""");
bool proposed = args[0] == "22";
if (proposed) await Sql("""
insert into unit_names values ('early','e',5,'Early',null),('unit','e',15,'Unit',25),('late','e',35,'Late',38),('ghost','g',8,'Ghost',12);
insert into market_names values ('west','W',5,'West',30),('again','W',45,'Again',null),('east','E',10,'East',null);
""");
var search = new Search(db, null!, "verify", 2, operators);
await search.InitializeAsync();
await search.BackfillAsync();
var names = new List<string?>();
foreach (var root in "ABCDEFGHIJKLMNOPQ") {
    var doc = await search.GetAsync(root.ToString()) ?? throw new Exception("Missing root");
    names.AddRange(doc.AdditionalEquipment.OrderBy(a => a.AssignmentId).Select(a => a.TypeName));
}
await Sql("""
create table refreshed(root text);
create function record_refresh() returns trigger language plpgsql as $$
begin insert into refreshed values (new.root); return new; end $$;
create trigger record_refresh after insert on documents for each row execute function record_refresh();
""");
var owners = new List<string>();
async Task Event<T>(T? before,T? after,bool newHistory=false) where T:class {
    await Sql("truncate refreshed");
    if (proposed || !newHistory) await search.ApplyAsync(before,after);
    await using var cmd = new NpgsqlCommand("select coalesce(string_agg(distinct root,'' order by root),'') from refreshed",db);
    owners.Add((string)(await cmd.ExecuteScalarAsync())!);
}
await Event(new EquipmentName("pair","e","W",10,"Old",20),new EquipmentName("pair","e","W",10,"Pair",20));
await Event(new UnitName("unit","e",15,"Old",25),new UnitName("unit","e",15,"Unit",25),true);
await Event(new UnitName("unit","e",15,"Unit",31),new UnitName("unit","e",15,"Unit",25),true);
await Event(new UnitName("deleted","e",22,"Removed",24),null,true);
await Event(new MarketName("west","W",5,"Old",30),new MarketName("west","W",5,"West",30),true);
await Event(null,new MarketName("west","W",5,"West",30),true);
await Event(new MarketName("again","E",12,"Again",15),new MarketName("again","W",45,"Again"),true);
await Event(new EquipmentType("t","Old"),new EquipmentType("t","Live"));
await Event(new UnitName("ghost","g",8,"Old",12),new UnitName("ghost","g",8,"Ghost",12),true);
await Event(new EquipmentName("empty","e","W",40,"Old"),new EquipmentName("empty","e","W",40,""));
Console.WriteLine(JsonSerializer.Serialize(new {names,owners}));
} finally { await Sql($"drop schema {schema} cascade"); }
