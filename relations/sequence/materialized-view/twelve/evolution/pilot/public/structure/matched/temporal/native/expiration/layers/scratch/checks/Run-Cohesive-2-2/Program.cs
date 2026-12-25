using Cohesive.Relations.Authoring;
using System.Text.Json;

var probes = new (string Owner, string Equipment, string? Market, long? Time)[] {
    ("A","e","W",9), ("B","e","W",15), ("C","e","W",20),
    ("D","e","W",25), ("E","e","W",30), ("F","e","W",35),
    ("G","e","W",38), ("H","e","W",45), ("I","g","W",10),
    ("J","g","W",12), ("K","e","E",27), ("L","e",null,23),
    ("M","e","W",null), ("N","g","E",23), ("O","g","W",31),
    ("P","e","W",24), ("P","e","E",26), ("Q","g",null,11)
};
var assignments = probes.Select((p,i) =>
    new EquipmentAssignment($"assignment-{i:D2}",p.Owner,p.Equipment,p.Market,p.Time)).ToArray();
var loads = probes.Select(p => p.Owner).Distinct().Select(id => new Load(id,id,null,null,null)).ToArray();
var pair = new EquipmentName("pair","e","W",10,"Pair",20);
var empty = new EquipmentName("empty","e","W",40,"");
var live = new EquipmentType("type","Live");
var equipment = new Equipment("e",live.Id);
var unit = new UnitName("unit","e",15,"Unit",25);
var ghost = new UnitName("ghost","g",8,"Ghost",12);
var west = new MarketName("west","W",5,"West",30);
var again = new MarketName("again","W",45,"Again");
var samples = new RootedSamples()
    .Add(assignments).Add(equipment).Add(live).Add(pair,empty);
#if STAGE22
samples.Add(new UnitName("early","e",5,"Early"),unit,
    new UnitName("late","e",35,"Late",38),ghost)
    .Add(west,again,new MarketName("east","E",10,"East"));
#endif
samples.EmptyRemaining();
var page = await LoadSearch.Plan.PreviewAsync(loads,samples);
var byAssignment = page.Rows.SelectMany(row => row.AdditionalEquipment)
    .ToDictionary(a => a.AssignmentId,a => a.TypeName);
var names = assignments.Select(a => byAssignment[a.Id]).ToArray();
string Owners<T>(T? before,T? after) where T : class =>
#if STAGE21
    typeof(T) == typeof(UnitName) || typeof(T) == typeof(MarketName) ? "" :
#endif
    string.Concat(page.AffectedRoots(before,after).Distinct().OrderBy(id => id,StringComparer.Ordinal));
var owners = new[] {
    Owners(pair with { Name = "Previous" },pair),
    Owners(unit with { Name = "Previous" },unit),
    Owners(unit with { ExpiresAt = 31 },unit),
    Owners(new UnitName("deleted","e",22,"Deleted",24),null),
    Owners(west with { Name = "Previous" },west),
    Owners(null,west),
    Owners(again with { Market = "E", EffectiveFrom = 12, ExpiresAt = 15 },again),
    Owners(live with { Name = "Previous" },live),
    Owners(ghost with { Name = "Previous" },ghost),
    Owners(empty with { Name = "Previous" },empty)
};
Console.WriteLine(JsonSerializer.Serialize(new { names, owners }));
