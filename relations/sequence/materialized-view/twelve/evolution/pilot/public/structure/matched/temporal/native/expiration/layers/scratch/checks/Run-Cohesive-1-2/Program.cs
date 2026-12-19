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
var loads = assignments.Select(a => a.LoadId).Distinct()
    .Select(id => new Load(id,id,null,null,null)).ToArray();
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
var page = await LoadSearch.Plan.PreviewAsync(loads,samples.EmptyRemaining());
var byAssignment = page.Rows.SelectMany(r => r.AdditionalEquipment).ToDictionary(a => a.AssignmentId);
var names = assignments.Select(a => byAssignment[a.Id].TypeName).ToArray();
string Owners<T>(T? before,T? after) where T : class =>
    string.Concat(page.AffectedRoots(before,after).Distinct().Order(StringComparer.Ordinal));
var owners = new[] {
    Owners(pair with { Name = "Old Pair" },pair),
#if STAGE22
    Owners(unit with { Name = "Old Unit" },unit),
    Owners(unit with { ExpiresAt = 31 },unit),
    Owners(new UnitName("deleted","e",22,"Deleted",24),null),
    Owners(west with { Name = "Old West" },west),
    Owners(null,west),
    Owners(again with { Market = "E", EffectiveFrom = 12, ExpiresAt = 15 },again),
#else
    "", "", "", "", "", "",
#endif
    Owners(live with { Name = "Old Live" },live),
#if STAGE22
    Owners(ghost with { Name = "Old Ghost" },ghost),
#else
    "",
#endif
    Owners(empty with { Name = "Old Empty" },empty)
};
Console.WriteLine(JsonSerializer.Serialize(new { names, owners }));
