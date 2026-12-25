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
var assignments = probes.Select((p,i) => new EquipmentAssignment(
    i.ToString("D2"), p.Owner, p.Equipment, p.Market, p.Time)).ToArray();
var loads = probes.Select(p => p.Owner).Distinct()
    .Select(id => new Load(id,id,null,null,null)).ToArray();
var pair = new EquipmentName("pair","e","W",10,"Pair",20);
var blank = new EquipmentName("blank","e","W",40,"");
var unit = new UnitName("unit","e",15,"Unit",25);
var ghost = new UnitName("ghost","g",8,"Ghost",12);
var west = new MarketName("west","W",5,"West",30);
var again = new MarketName("move","W",45,"Again");
var type = new EquipmentType("type","Live");
var samples = new RootedSamples().Add(assignments)
    .Add(new Equipment("e","type")).Add(type).Add(pair,blank);
if (args[0] == "22")
    samples.Add(new UnitName("early","e",5,"Early"),unit,
        new UnitName("late","e",35,"Late",38),ghost)
    .Add(west,again,new MarketName("east","E",10,"East"));
samples.EmptyRemaining();
var page = await LoadSearch.Plan.PreviewAsync(loads,samples);
var names = assignments.Select(a => page.Rows.Single(r => r.Id == a.LoadId)
    .AdditionalEquipment.Single(u => u.AssignmentId == a.Id).TypeName).ToArray();
string HistoryOwners<T>(T? before, T? after) where T : class =>
    args[0] == "21" ? "" : string.Concat(page.AffectedRoots(before,after));
var owners = new string[] {
    string.Concat(page.AffectedRoots(pair with { Name = "Old pair" },pair)),
    HistoryOwners(unit with { Name = "Old unit" },unit),
    HistoryOwners(unit with { ExpiresAt = 31 },unit),
    HistoryOwners(new UnitName("deleted","e",22,"Deleted",24), (UnitName?)null),
    HistoryOwners(west with { Name = "Old west" },west),
    HistoryOwners(null,west),
    HistoryOwners(new MarketName("move","E",12,"Again",15),again),
    string.Concat(page.AffectedRoots(type with { Name = "Old live" },type)),
    HistoryOwners(ghost with { Name = "Old ghost" },ghost),
    string.Concat(page.AffectedRoots(blank with { Name = "Old blank" },blank))
};
if (args[0] == "21")
    Console.WriteLine(JsonSerializer.Serialize(new object[] { names, owners }));
else
{
    var previous = JsonSerializer.Deserialize<JsonElement[]>(File.ReadAllText(args[1]))!;
    Console.WriteLine(JsonSerializer.Serialize(new {
        names = previous[0], future = names, owners = previous[1], refresh = owners
    }));
}
