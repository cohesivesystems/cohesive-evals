using Cohesive.Relations.Authoring;
using System.Text.Json;

var probes = new (string owner, string equipment, string? market, long? time)[] {
("A","e","W",9), ("B","e","W",15), ("C","e","W",20),
("D","e","W",25), ("E","e","W",30), ("F","e","W",35),
("G","e","W",38), ("H","e","W",45), ("I","g","W",10),
("J","g","W",12), ("K","e","E",27), ("L","e",null,23),
("M","e","W",null), ("N","g","E",23), ("O","g","W",31),
("P","e","W",24), ("P","e","E",26), ("Q","g",null,11)
};
var assignments = probes.Select((p,i) => new EquipmentAssignment(i.ToString(),p.owner,p.equipment,p.market,p.time)).ToArray();
var loads = probes.Select(p => p.owner).Distinct().Select(id => new Load(id,id,null,null,null)).ToArray();
var pair = new EquipmentName("pair","e","W",10,"Pair",20);
var empty = new EquipmentName("empty","e","W",40,"");
var unit = new UnitName("unit","e",15,"Unit",25);
var ghost = new UnitName("ghost","g",8,"Ghost",12);
var west = new MarketName("west","W",5,"West",30);
var again = new MarketName("again","W",45,"Again");
var type = new EquipmentType("live","Live");
var samples = new RootedSamples().Add(assignments)
    .Add(new Equipment("e","live")).Add(type).Add(pair,empty);
#if STAGE22
samples.Add(new UnitName("early","e",5,"Early"),unit,new UnitName("late","e",35,"Late",38),ghost)
    .Add(west,again,new MarketName("east","E",10,"East"));
#endif
samples.EmptyRemaining();
var page = await LoadSearch.Plan.PreviewAsync(loads,samples);
var names = assignments.Select(a => page.Rows.Single(r => r.Id == a.LoadId).AdditionalEquipment.Single(x => x.AssignmentId == a.Id).TypeName).ToArray();
string Owners<T>(T? before,T? after) where T:class
{
#if STAGE21
    if (typeof(T) == typeof(UnitName) || typeof(T) == typeof(MarketName)) return "";
#endif
    return string.Concat(page.AffectedRoots(before,after).Distinct().OrderBy(x=>x,StringComparer.Ordinal));
}
var owners = new string[] {
Owners(pair with { Name = "old" },pair),
Owners(unit with { Name = "old" },unit),
Owners(unit with { ExpiresAt = 31 },unit),
Owners(new UnitName("deleted","e",22,"Deleted",24),null),
Owners(west with { Name = "old" },west),
Owners(null,west),
Owners(again with { Market = "E", EffectiveFrom = 12, ExpiresAt = 15 },again),
Owners(type with { Name = "Old" },type),
Owners(ghost with { Name = "old" },ghost),
Owners(empty with { Name = "old" },empty)
};
#if STAGE21
Console.Write($"{{\"names\":{JsonSerializer.Serialize(names)},\"owners\":{JsonSerializer.Serialize(owners)},");
#else
Console.WriteLine($"\"future\":{JsonSerializer.Serialize(names)},\"refresh\":{JsonSerializer.Serialize(owners)}}}");
#endif
