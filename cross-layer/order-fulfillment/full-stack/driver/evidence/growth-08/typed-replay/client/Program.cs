using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;
using Cohesive.Authoring;
using Fulfillment.Application;

// Built in a disposable replay with the original PickList.Page and its identical PickListEntry.
var fixtures = JsonSerializer.Deserialize<Fixture[]>(File.ReadAllText(args[0]), JsonSerializerOptions.Web)!;
var query = new FulfillmentQueries(new FulfillmentDomain()).EligiblePicks;
var clr = new ClrAuthoringContext();
var cases = new List<object>();
const int rounds = 12;
foreach (var fixture in fixtures)
{
    var orders = fixture.Assignments.Select(a => new Order(a.OrderId, FulfillmentStoragePolicy.LocalPartition,
        OrderStatus.Packed, Remaining: fixture.Remaining)).ToArray();
    var eligible = query.EvaluateInMemory("A", sources => sources.Bind(orders)
        .BindRows(clr.Shape<Assignment>(), fixture.Assignments, a => a.OrderId)
        .BindRows(clr.Shape<TicketLine>(), fixture.Lines, l => l.Id)
        .BindRows(clr.Shape<LocationStock>(), fixture.Stock, s => new { s.Location, s.Sku }), 100_000);

    // Reconstruct the frozen view's output for this all-packed, unheld cohort.
    var assignments = fixture.Assignments.ToDictionary(a => a.OrderId);
    var stock = fixture.Stock.ToDictionary(s => (s.Location, s.Sku), s => s.Units);
    var rows = fixture.Lines.Where(l => assignments[l.OrderId].Location == "A")
        .Select(l => new PickTicketLine(l.OrderId, assignments[l.OrderId].Priority, fixture.Remaining,
            l.Sku, (int)l.Quantity, stock.GetValueOrDefault(("A", l.Sku)))).ToArray();

    PickListEntry[] Frozen() => PickList.Page(rows);
    PickListEntry[] Typed() => eligible.OrderByDescending(entry => entry.Priority)
        .ThenBy(entry => entry.OrderId, StringComparer.Ordinal).Take(50).ToArray();

    if (!eligible.OrderBy(e => e.OrderId, StringComparer.Ordinal).SequenceEqual(fixture.AllEligible))
        throw new InvalidDataException(fixture.Name + ": wrong eligible orders");
    Check(Frozen(), fixture);
    Check(Typed(), fixture);

    int iterations = Math.Max(10, 100_000 / rows.Length);
    for (int i = 0; i < iterations; i++)
    {
        Frozen();
        Typed();
    }
    var frozen = new Sample[rounds];
    var typed = new Sample[rounds];
    for (int i = 0; i < rounds; i++)
    {
        if (i % 2 == 0)
        {
            frozen[i] = Measure(Frozen, fixture, iterations);
            typed[i] = Measure(Typed, fixture, iterations);
        }
        else
        {
            typed[i] = Measure(Typed, fixture, iterations);
            frozen[i] = Measure(Frozen, fixture, iterations);
        }
    }
    cases.Add(new { fixture.Name, orders = orders.Length, lines = rows.Length, eligible = eligible.Length,
        page = fixture.Expected.Length, iterations, frozen, typed });
}
Console.WriteLine(JsonSerializer.Serialize(new { runtime = RuntimeInformation.FrameworkDescription,
    platform = RuntimeInformation.RuntimeIdentifier, rounds, cases }, JsonSerializerOptions.Web));

static void Check(PickListEntry[] actual, Fixture fixture)
{
    if (!actual.SequenceEqual(fixture.Expected))
        throw new InvalidDataException(fixture.Name + ": wrong ranked page");
}

static Sample Measure(Func<PickListEntry[]> page, Fixture fixture, int iterations)
{
    PickListEntry[] result = [];
    long baseline = GC.GetAllocatedBytesForCurrentThread();
    long start = Stopwatch.GetTimestamp();
    for (int i = 0; i < iterations; i++)
        result = page();
    var elapsed = Stopwatch.GetElapsedTime(start);
    long allocated = GC.GetAllocatedBytesForCurrentThread() - baseline;
    Check(result, fixture);
    return new(Math.Round(elapsed.TotalMicroseconds / iterations, 3), allocated / iterations);
}

record Sample(double Microseconds, long Bytes);
record Fixture(string Name, int Remaining, Assignment[] Assignments, TicketLine[] Lines,
    LocationStock[] Stock, PickListEntry[] Expected, PickListEntry[] AllEligible);
