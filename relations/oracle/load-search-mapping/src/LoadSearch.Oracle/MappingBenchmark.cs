using System.Diagnostics;
using System.Runtime;
using System.Runtime.InteropServices;
using System.Text.Json;
using LoadSearch.Application;

namespace LoadSearch.Oracle;

static class MappingBenchmark
{
    const int WarmupSamples = 5;
    const int Samples = 9;

    public static int Run()
    {
        var service = new LoadSearchService();
        var workloads = new[] { 1, 64, 512 }.Select(size => Measure(service, size)).ToArray();
        Console.WriteLine(JsonSerializer.Serialize(new
        {
            runtime = RuntimeInformation.FrameworkDescription,
            operatingSystem = RuntimeInformation.OSDescription,
            architecture = RuntimeInformation.ProcessArchitecture.ToString(),
            processors = Environment.ProcessorCount,
            serverGc = GCSettings.IsServerGC,
            stopwatchFrequency = Stopwatch.Frequency,
            warmupSamples = WarmupSamples,
            workloads
        }));
        return 0;
    }

    static object Measure(LoadSearchService service, int size)
    {
        var input = CreateInput(size);
        Verify(service.Execute(input), size);
        var iterations = Math.Max(2, 512 / size);
        for (var sample = 0; sample < WarmupSamples; sample++)
            Execute(service, input, iterations);

        var elapsedTicks = new long[Samples];
        for (var sample = 0; sample < Samples; sample++)
        {
            var start = Stopwatch.GetTimestamp();
            Execute(service, input, iterations);
            elapsedTicks[sample] = Stopwatch.GetTimestamp() - start;
        }
        Verify(service.Execute(input), size);
        return new { size, iterations, elapsedTicks };
    }

    static void Execute(LoadSearchService service, LoadSearchInput input, int iterations)
    {
        for (var iteration = 0; iteration < iterations; iteration++)
            GC.KeepAlive(service.Execute(input));
    }

    static LoadSearchInput CreateInput(int size)
    {
        var loads = Enumerable.Range(0, size).Select(index => new Load
        {
            Id = $"L{size - index:D4}", CustomerId = index % 2 == 0 ? "A" : "B",
            EquipmentId = index % 3 == 0 ? null : "E"
        }).ToArray();
        var stops = loads.Where((_, index) => index % 2 == 0)
            .SelectMany(load => new[] { new Stop("later", load.Id, 3), new Stop("first", load.Id, 1) })
            .Reverse().ToArray();
        return new(loads,
            [new() { Id = "B", Name = "Barlow" }, new() { Id = "A", Name = "Acadia" }],
            [new() { Id = "E", Number = "777", EquipmentType = "Van" }]) { Stops = stops };
    }

    static void Verify(LoadSearchOutcome outcome, int size)
    {
        if (!outcome.Succeeded || outcome.Results.Count != size)
            throw new InvalidOperationException("Unexpected benchmark result count or failure.");
        for (var index = 0; index < size; index++)
        {
            var row = outcome.Results[index];
            var hasEquipment = index % 3 != 0;
            var stops = index % 2 == 0 ? new[] { new LoadSearchStop("first", 1), new LoadSearchStop("later", 3) } : [];
            if (row.LoadId != $"L{size - index:D4}" || row.CustomerName != (index % 2 == 0 ? "Acadia" : "Barlow")
                || row.EquipmentNumber != (hasEquipment ? "777" : null)
                || row.EquipmentType != (hasEquipment ? "Van" : null)
                || !row.Stops.SequenceEqual(stops))
                throw new InvalidOperationException($"Invalid mapping at benchmark row {index}.");
        }
    }
}
