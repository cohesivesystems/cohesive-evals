using Cohesive.Relations.Authoring;
using System.Text.Json;

if (args[0] == "combine") {
    using var a = JsonDocument.Parse(File.ReadAllText(args[1]));
    using var b = JsonDocument.Parse(File.ReadAllText(args[2]));
    Console.WriteLine(JsonSerializer.Serialize(new {
        names = a.RootElement.GetProperty("names"),
        future = b.RootElement.GetProperty("names"),
        owners = a.RootElement.GetProperty("owners"),
        refresh = b.RootElement.GetProperty("owners")
    }));
    return;
}

var proposed = args[0] == "22";
var assignments = new EquipmentAssignment[] {
    new("1","A","e","W",9),
    new("2","B","e","W",15),
    new("3","C","e","W",20),
    new("4","D","e","W",25),
    new("5","E","e","W",30),
    new("6","F","e","W",35),
    new("7","G","e","W",38),
    new("8","H","e","W",45),
    new("9","I","g","W",10),
    new("10","J","g","W",12),
    new("11","K","e","E",27),
    new("12","L","e",null,23),
    new("13","M","e","W",null),
    new("14","N","g","E",23),
    new("15","O","g","W",31),
    new("16","P","e","W",24),
    new("17","P","e","E",26),
    new("18","Q","g",null,11)
};
var roots = assignments.Select(a=>a.LoadId).Distinct().Select(id=>new Load(id,id,null,null,null)).ToArray();
var pair = new EquipmentName("p","e","W",10,"Pair",20);
var empty = new EquipmentName("z","e","W",40,"");
var unit = new UnitName("u","e",15,"Unit",25);
var ghost = new UnitName("g","g",8,"Ghost",12);
var west = new MarketName("w","W",5,"West",30);
var again = new MarketName("a","W",45,"Again");
var type = new EquipmentType("t","Live");
var samples = new RootedSamples().Add(assignments).Add(new Equipment("e","t")).Add(type).Add(pair,empty);
if (proposed)
    samples.Add(new UnitName("early","e",5,"Early"),unit,new UnitName("late","e",35,"Late",38),ghost)
        .Add(west,again,new MarketName("east","E",10,"East"));
samples.EmptyRemaining();
var page = await LoadSearch.Plan.PreviewAsync(roots,samples);
var byId = page.Rows.SelectMany(row=>row.AdditionalEquipment).ToDictionary(a=>a.AssignmentId);
var names = assignments.Select(a=>byId[a.Id].TypeName).ToArray();
string Owners<T>(T? before, T? after) where T:class =>
    string.Concat(page.AffectedRoots(before,after).Distinct().OrderBy(x=>x,StringComparer.Ordinal));
var owners = new[] {
    Owners(pair with {Name="Old pair"},pair),
    proposed ? Owners(unit with {Name="Old unit"},unit) : "",
    proposed ? Owners(unit with {ExpiresAt=31},unit) : "",
    proposed ? Owners(new UnitName("deleted","e",22,"Deleted",24),null) : "",
    proposed ? Owners(west with {Name="Old west"},west) : "",
    proposed ? Owners(null,west) : "",
    proposed ? Owners(again with {Market="E",EffectiveFrom=12,ExpiresAt=15},again) : "",
    Owners(type with {Name="Old live"},type),
    proposed ? Owners(ghost with {Name="Old ghost"},ghost) : "",
    Owners(empty with {Name="Old empty"},empty)
};
Console.WriteLine(JsonSerializer.Serialize(new { names, owners }));
