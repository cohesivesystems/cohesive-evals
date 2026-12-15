using System.Diagnostics;
using System.Text.Json;
using Cohesive.Relations.Authoring;

var plan = Search.Plan;
var output = new List<object>();
foreach (var count in new[] { 1, 20 })
{
    var roots = Enumerable.Range(1, count).Select(i => new Load($"{i:D4}", "Ref", "x", "x", "x")).ToArray();
    var keys = roots.SelectMany(r => new[] { (r.Id, "b"), (r.Id, "a") }).ToArray();
    var sources = new RootedPageSources();
    void Bind<T>(params T[] rows) where T : notnull
    {
        var result = Task.FromResult(rows);
        sources.Bind<T>((_, _) => result);
    }
    Bind<Carrier>(new Carrier("x", "Rail"));
    Bind<Customer>(new Customer("x", "Retail"));
    Bind<Equipment>(new Equipment("x", "unit"));
    Bind<EquipmentType>(new EquipmentType("unit", "Box"));
    Bind<Profile>(new Profile("x", "Trusted"));
    Bind<Preferences>(new Preferences("x", "Morning"));
    Bind<Facility>(new("group", "G"), new("single", "S"));
    Bind(keys.Select(k => new Stop(k.Id + k.Item2, k.Id, k.Item2 == "a" ? 1 : 2,
        k.Item2 == "a" ? "group" : "single")).ToArray());
    Bind(keys.Select(k => new Shipment(k.Id + k.Item2, k.Id, k.Item2)).ToArray());
    Bind(keys.Select(k => new TrackingEvent(k.Id + k.Item2, k.Id, k.Item2)).ToArray());
    Bind(keys.Select(k => new DispatchNote(k.Id + k.Item2, k.Id, k.Item2)).ToArray());

    var limits = new RootedPageLimits(20, 100, 1200);
    void Verify(RootedPage<Document> page)
    {
        if (page.Dependencies.Count != 12 * count || page.Rows.Count != count)
            throw new InvalidOperationException("Unexpected page counts");
        for (int i = 0; i < count; i++)
        {
            var id = roots[i].Id;
            Item[] items = [new(id + "a", "a"), new(id + "b", "b")];
            var expected = new Document(id, "Ref", "Rail", "Retail", "Box", "Morning", "Trusted",
                [new(id + "a", 1, "G"), new(id + "b", 2, "S")], items, items, items);
            if (JsonSerializer.Serialize(page.Rows[i]) != JsonSerializer.Serialize(expected))
                throw new InvalidOperationException($"Unexpected document {id}");
        }
    }

    var page = await plan.ReadPageAsync(roots, sources, limits);
    Verify(page);
    for (int i = 0; i < 500; i++) await plan.ReadPageAsync(roots, sources, limits);
    const int pages = 2000;
    var timer = new Stopwatch();
    var start = GC.GetTotalAllocatedBytes(true);
    timer.Start();
    for (int i = 0; i < pages; i++) page = await plan.ReadPageAsync(roots, sources, limits);
    timer.Stop();
    var allocated = GC.GetTotalAllocatedBytes(true) - start;
    Verify(page);
    output.Add(new { count, pages, ms = timer.Elapsed.TotalMilliseconds, allocated });
}
Console.WriteLine(JsonSerializer.Serialize(output));
