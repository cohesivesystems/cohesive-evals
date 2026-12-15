// Appended to the independent twelve-input fixture. Stop a is the only reference
// to facility late. Commit the stop change first but deliver the facility first.
var before = new Stop("a", "A", 1, "late");
bool move = args[3] == "move";
var after = move ? before with { LoadId = "Z" } : null;
await Build();
await Verify();
await Sql(move ? "update stops set load_id='Z' where id='a'" : "delete from stops where id='a'");
await facilities.InsertOneAsync(new("late", "Pier"));

async Task<object> Observe()
{
    await using var session = await live.OpenConnectionAsync();
    var search = Open(session);
    var oldOwner = await search.GetAsync("A") ?? throw new Mismatch("Missing A");
    var newOwner = await search.GetAsync("Z") ?? throw new Mismatch("Missing Z");
    return new
    {
        writes = await Keys("select root from writes"),
        oldHasStop = oldOwner.Stops.Any(s => s.Id == "a"),
        newHasPier = newOwner.Stops.Any(s => s.Id == "a" && s.FacilityName == "Pier")
    };
}

await Sql("truncate writes");
await using (var session = await live.OpenConnectionAsync())
    await Open(session).ApplyAsync<Facility>(null, new("late", "Pier"));
var early = await Observe();

await Sql("truncate writes");
await using (var session = await live.OpenConnectionAsync())
    await Open(session).ApplyAsync(before, after);
expected["A"] = expected["A"] with { Stops = expected["A"].Stops.Skip(1).ToArray() };
if (move) expected["Z"] = expected["Z"] with { Stops = [new("a", 1, "Pier")] };
await Verify();
Console.WriteLine(JsonSerializer.Serialize(new { early, settled = await Observe() }));

sealed class Mismatch(string message) : Exception(message);
