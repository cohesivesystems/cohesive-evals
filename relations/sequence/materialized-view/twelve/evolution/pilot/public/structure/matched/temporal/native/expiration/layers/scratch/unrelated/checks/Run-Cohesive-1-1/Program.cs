using Cohesive.Relations.Authoring;
using System.Text.Json;

EquipmentAssignment[] assignments = [
    new("01","A","e","W",9),
    new("02","B","e","W",15),
    new("03","C","e","W",20),
    new("04","D","e","W",25),
    new("05","E","e","W",30),
    new("06","F","e","W",35),
    new("07","G","e","W",38),
    new("08","H","e","W",45),
    new("09","I","g","W",10),
    new("10","J","g","W",12),
    new("11","K","e","E",27),
    new("12","L","e",null,23),
    new("13","M","e","W",null),
    new("14","N","g","E",23),
    new("15","O","g","W",31),
    new("16","P","e","W",24),
    new("17","P","e","E",26),
    new("18","Q","g",null,11)
];
var roots = assignments.Select(a => a.LoadId).Distinct().Select(id => new Load(id,id,null,null,null)).ToArray();
var pair = new EquipmentName("pair","e","W",10,"Pair",20);
var empty = new EquipmentName("empty","e","W",40,"");
var unit = new UnitName("unit","e",15,"Unit",25);
var ghost = new UnitName("ghost","g",8,"Ghost",12);
var west = new MarketName("west","W",5,"West",30);
var again = new MarketName("again","W",45,"Again");
var live = new EquipmentType("type","Live");
var samples = new RootedSamples()
    .Add(assignments)
    .Add(new Equipment("e","type"))
    .Add(live)
    .Add(pair,empty);
#if STAGE22
samples.Add(new UnitName("early","e",5,"Early"),unit,new UnitName("late","e",35,"Late",38),ghost)
    .Add(west,again,new MarketName("east","E",10,"East"));
#endif
var page = await LoadSearch.Plan.PreviewAsync(roots,samples.EmptyRemaining());
var names = assignments.Select(a => page.Rows.Single(r => r.Id == a.LoadId)
    .AdditionalEquipment.Single(u => u.AssignmentId == a.Id).TypeName).ToArray();
string Owners<T>(T? before,T? after) where T : class =>
    string.Concat(page.AffectedRoots(before,after).Distinct().OrderBy(id => id,StringComparer.Ordinal));
string[] owners = [
    Owners(pair with { Name = "Old pair" },pair),
    Owners(unit with { Name = "Old unit" },unit),
    Owners(unit with { ExpiresAt = 31 },unit),
    Owners(new UnitName("deleted","e",22,"Deleted",24),null),
    Owners(west with { Name = "Old west" },west),
    Owners(null,west),
    Owners(new MarketName(again.Id,"E",12,"Old again",15),again),
    Owners(live with { Name = "Old live" },live),
    Owners(ghost with { Name = "Old ghost" },ghost),
    Owners(empty with { Name = "Old empty" },empty)
];
Console.WriteLine(JsonSerializer.Serialize(names));
Console.WriteLine(JsonSerializer.Serialize(owners));
