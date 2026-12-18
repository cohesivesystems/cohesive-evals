using Cohesive.Relations.Authoring;
using System.Text.Json;

if (args[0] == "merge")
{
    using var current = JsonDocument.Parse(File.ReadAllText(args[1]));
    using var future = JsonDocument.Parse(File.ReadAllText(args[2]));
    Console.WriteLine(JsonSerializer.Serialize(new { names = current.RootElement.GetProperty("names"), future = future.RootElement.GetProperty("names"), owners = current.RootElement.GetProperty("owners"), refresh = future.RootElement.GetProperty("owners") }));
    return;
}
var proposed = args[0] == "22";
var assignments = new EquipmentAssignment[] {
    new("01","A","e","W",9), new("02","B","e","W",15),
    new("03","C","e","W",20), new("04","D","e","W",25),
    new("05","E","e","W",30), new("06","F","e","W",35),
    new("07","G","e","W",38), new("08","H","e","W",45),
    new("09","I","g","W",10), new("10","J","g","W",12),
    new("11","K","e","E",27), new("12","L","e",null,23),
    new("13","M","e","W",null), new("14","N","g","E",23),
    new("15","O","g","W",31), new("16","P","e","W",24),
    new("17","P","e","E",26), new("18","Q","g",null,11)
};
var loads = assignments.Select(a => a.LoadId).Distinct()
    .Select(id => new Load(id,id,null,null,null)).ToArray();
var pair = new EquipmentName("pair","e","W",10,"Pair",20);
var empty = new EquipmentName("empty","e","W",40,"",null);
var unit = new UnitName("unit","e",15,"Unit",25);
var ghost = new UnitName("ghost","g",8,"Ghost",12);
var west = new MarketName("west","W",5,"West",30);
var again = new MarketName("again","W",45,"Again");
var live = new EquipmentType("type","Live");
var samples = new RootedSamples()
    .Add(assignments).Add(new Equipment("e","type")).Add(live)
    .Add(pair,empty);
if (proposed)
    samples.Add(new UnitName("early","e",5,"Early"),unit,
        new UnitName("late","e",35,"Late",38),ghost)
        .Add(west,again,new MarketName("east","E",10,"East"));
samples.EmptyRemaining();
var page = await LoadSearch.Plan.PreviewAsync(loads,samples);
var names = assignments.Select(a => page.Rows.Single(r => r.Id == a.LoadId)
    .AdditionalEquipment.Single(u => u.AssignmentId == a.Id).TypeName).ToArray();
string Roots<T>(T? before,T? after) where T : class =>
    string.Concat(page.AffectedRoots(before,after).Distinct().Order());
string History<T>(T? before,T? after) where T : class =>
    proposed ? Roots(before,after) : "";
var owners = new[] {
    Roots(pair with { Name = "Old" },pair),
    History(unit with { Name = "Old" },unit),
    History(unit with { ExpiresAt = 31 },unit),
    History(new UnitName("deleted","e",22,"Deleted",24),null),
    History(west with { Name = "Old" },west),
    History(null,west),
    History(again with { Market = "E", EffectiveFrom = 12, ExpiresAt = 15 },again),
    Roots(live with { Name = "Old" },live),
    History(ghost with { Name = "Old" },ghost),
    Roots(empty with { Name = "Old" },empty)
};
Console.WriteLine(JsonSerializer.Serialize(new { names,owners }));
