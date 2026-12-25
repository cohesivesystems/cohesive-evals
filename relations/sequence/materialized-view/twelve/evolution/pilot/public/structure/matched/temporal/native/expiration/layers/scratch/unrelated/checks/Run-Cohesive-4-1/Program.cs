using Cohesive.Relations.Authoring;
using System.Text.Json;

(string owner,string equipment,string? market,long? time)[] probes = [
 ("A","e","W",9),("B","e","W",15),("C","e","W",20),("D","e","W",25),
 ("E","e","W",30),("F","e","W",35),("G","e","W",38),("H","e","W",45),
 ("I","g","W",10),("J","g","W",12),("K","e","E",27),("L","e",null,23),
 ("M","e","W",null),("N","g","E",23),("O","g","W",31),
 ("P","e","W",24),("P","e","E",26),("Q","g",null,11)
];
var assignments = probes.Select((p,i) => new EquipmentAssignment(i.ToString(),p.owner,p.equipment,p.market,p.time)).ToArray();
var loads = probes.Select(p => p.owner).Distinct().Select(id => new Load(id,id,null,null,null)).ToArray();
var pair = new EquipmentName("pair","e","W",10,"Pair",20);
var blank = new EquipmentName("blank","e","W",40,"");
var unit = new UnitName("unit","e",15,"Unit",25);
var ghost = new UnitName("ghost","g",8,"Ghost",12);
var west = new MarketName("west","W",5,"West",30);
var again = new MarketName("again","W",45,"Again");
var type = new EquipmentType("t","Live");
var samples = new RootedSamples().Add(assignments).Add(new Equipment("e","t"))
    .Add(type).Add(pair,blank);
#if FUTURE
samples.Add(new UnitName("early","e",5,"Early"),unit,new UnitName("late","e",35,"Late",38),ghost)
    .Add(west,again,new MarketName("east","E",10,"East"));
#endif
var page = await LoadSearch.Plan.PreviewAsync(loads,samples.EmptyRemaining());
var byId = page.Rows.SelectMany(r => r.AdditionalEquipment).ToDictionary(a => a.AssignmentId);
var names = assignments.Select(a => byId[a.Id].TypeName).ToArray();
string Owners<T>(T? before,T? after) where T:class =>
    string.Concat(page.AffectedRoots(before,after).Distinct().OrderBy(x=>x,StringComparer.Ordinal));
var owners = new[]{
 Owners(pair with { Name="Old" },pair),
 Owners(unit with { Name="Old" },unit),
 Owners(unit with { ExpiresAt=31 },unit),
 Owners(new UnitName("deleted","e",22,"Deleted",24),null),
 Owners(west with { Name="Old" },west),
 Owners(null,west),
 Owners(again with { Market="E",EffectiveFrom=12,ExpiresAt=15 },again),
 Owners(type with { Name="Old" },type),
 Owners(ghost with { Name="Old" },ghost),
 Owners(blank with { Name="Old" },blank)
};
Console.WriteLine(JsonSerializer.Serialize(new {names,owners}));
