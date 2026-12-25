using Cohesive.Relations.Authoring;
using System.Text.Json;

var stage = int.Parse(args[0]);
var probes = new (string Owner, string Equipment, string? Market, long? Time)[] {
    ("A","e","W",9), ("B","e","W",15), ("C","e","W",20),
    ("D","e","W",25), ("E","e","W",30), ("F","e","W",35),
    ("G","e","W",38), ("H","e","W",45), ("I","g","W",10),
    ("J","g","W",12), ("K","e","E",27), ("L","e",null,23),
    ("M","e","W",null), ("N","g","E",23), ("O","g","W",31),
    ("P","e","W",24), ("P","e","E",26), ("Q","g",null,11)
};
var assignments = probes.Select((p,i) => new EquipmentAssignment(i.ToString("D2"),p.Owner,p.Equipment,p.Market,p.Time)).ToArray();
var loads = probes.Select(p => p.Owner).Distinct().Select(id => new Load(id,id,null,null,null)).ToArray();
var pair = new EquipmentName("pair","e","W",10,"Pair",20);
var blank = new EquipmentName("blank","e","W",40,"");
var early = new UnitName("early","e",5,"Early");
var unit = new UnitName("unit","e",15,"Unit",25);
var late = new UnitName("late","e",35,"Late",38);
var ghost = new UnitName("ghost","g",8,"Ghost",12);
var west = new MarketName("west","W",5,"West",30);
var again = new MarketName("again","W",45,"Again");
var east = new MarketName("east","E",10,"East");
var live = new EquipmentType("type","Live");
var equipment = new Equipment("e",live.Id);
var samples = new RootedSamples().Add(assignments).Add(pair,blank).Add(equipment).Add(live);
if (stage == 22) samples.Add(early,unit,late,ghost).Add(west,again,east);
samples.EmptyRemaining();
var page = await LoadSearch.Plan.PreviewAsync(loads,samples);
var byAssignment = page.Rows.SelectMany(d => d.AdditionalEquipment).ToDictionary(a => a.AssignmentId,a => a.TypeName);
var names = assignments.Select(a => byAssignment[a.Id]).ToArray();
string Owners<T>(T? before,T? after) where T : class =>
    stage == 21 && (typeof(T) == typeof(UnitName) || typeof(T) == typeof(MarketName))
        ? "" : string.Concat(page.AffectedRoots(before,after).Distinct().OrderBy(x => x,StringComparer.Ordinal));
var owners = new[] {
    Owners(pair with { Name = "Old pair" },pair),
    Owners(unit with { Name = "Old unit" },unit),
    Owners(unit with { ExpiresAt = 31 },unit),
    Owners(new UnitName("deleted","e",22,"Deleted",24),null),
    Owners(west with { Name = "Old west" },west),
    Owners(null,west),
    Owners(again with { Market = "E", EffectiveFrom = 12, ExpiresAt = 15 },again),
    Owners(live with { Name = "Old type" },live),
    Owners(ghost with { Name = "Old ghost" },ghost),
    Owners(blank with { Name = "Old blank" },blank)
};
Console.WriteLine(JsonSerializer.Serialize(new { names, owners }));
